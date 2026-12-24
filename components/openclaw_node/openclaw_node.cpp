#include "openclaw_node.h"
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esphome/components/network/util.h"
#include "esphome/core/log.h"

namespace esphome::openclaw_node {
static const char *const TAG = "openclaw_node";
static uint32_t now_ms() { return static_cast<uint32_t>(esp_timer_get_time() / 1000); }

void NativeNode::setup() {
  // The status response can interpolate this validated identifier without JSON escaping.
  constexpr auto allowed = "abcdefghijklmnopqrstuvwxyz0123456789_-";
  if (device_family_.empty() || device_family_.size() > 64 ||
      device_family_.front() == '-' || device_family_.front() == '_' ||
      std::strspn(device_family_.c_str(), allowed) != device_family_.size()) {
    mark_failed();
    return;
  }
  // ESPHome owns NVS, esp_netif, default event loop, Wi-Fi and ALL audio.
  esp_openclaw_node_config_t config;
  esp_openclaw_node_config_init_default(&config);
  config.display_name = display_name_.c_str();
  config.device_family = device_family_.c_str();
  config.event_cb = event_;
  config.event_user_ctx = this;
  if (!tls_ca_pem_.empty()) {
    config.tls_cert_pem = tls_ca_pem_.c_str();
    config.use_cert_bundle = false;
  }
  esp_err_t err = esp_openclaw_node_create(&config, &node_);
  if (err == ESP_OK) err = esp_openclaw_node_register_capability(node_, "device");
  const esp_openclaw_node_command_t command = {"device.status", status_, this};
  if (err == ESP_OK) err = esp_openclaw_node_register_command(node_, &command);
  if (err != ESP_OK) {
    ESP_LOGE(TAG, "Native setup failed: %s (HA/audio not changed)", esp_err_to_name(err));
    if (node_ != nullptr) { esp_openclaw_node_destroy(node_); node_ = nullptr; }
    mark_failed();
  }
}

void NativeNode::event_(esp_openclaw_node_handle_t, esp_openclaw_node_event_t event, const void *data, void *ctx) {
  auto *self = static_cast<NativeNode *>(ctx);
  // Official callbacks run on its worker, never call ESPHome scheduler/audio here.
  if (event == ESP_OPENCLAW_NODE_EVENT_CONNECTED) {
    self->state_.store(READY);
    return;
  }
  if (event == ESP_OPENCLAW_NODE_EVENT_CONNECT_FAILED && data != nullptr) {
    const auto *failure = static_cast<const esp_openclaw_node_connect_failed_event_t *>(data);
    if (failure->reason == ESP_OPENCLAW_NODE_CONNECT_FAILURE_AUTH_REJECTED ||
        failure->reason == ESP_OPENCLAW_NODE_CONNECT_FAILURE_SESSION_FINALIZATION_FAILED) {
      self->state_.store(BLOCKED);
      return;
    }
  }
  self->last_terminal_ms_.store(now_ms());
  self->state_.store(IDLE);
}

void NativeNode::update() {
  if (node_ == nullptr) return;
  auto state = state_.load();
  if (!network::is_connected()) {
    // A worker callback may complete before request_disconnect returns.
    if ((state == READY || state == CONNECTING) && state_.compare_exchange_strong(state, DISCONNECTING)) {
      if (esp_openclaw_node_request_disconnect(node_) != ESP_OK) {
        State pending = DISCONNECTING;
        state_.compare_exchange_strong(pending, state);
      }
    }
    return;
  }
  if (state != IDLE || (attempted_ && now_ms() - last_terminal_ms_.load() < 30000)) return;

  esp_openclaw_node_connect_request_t request{};
  if (!prepare_request_(request)) {
    state_.store(BLOCKED);
    return;
  }
  attempted_ = true;
  last_terminal_ms_.store(now_ms());
  state_.store(CONNECTING);  // A terminal callback can run immediately.
  const esp_err_t err = esp_openclaw_node_request_connect(node_, &request);
  if (err != ESP_OK) {
    state_.store(IDLE);
    ESP_LOGW(TAG, "Connect submission failed: %s", esp_err_to_name(err));
  }
}

bool NativeNode::prepare_request_(esp_openclaw_node_connect_request_t &request) {
  if (esp_openclaw_node_has_saved_session(node_)) {
    char *saved_url = esp_openclaw_node_dup_gateway_uri(node_);
    bool matches = saved_url != nullptr && gateway_url_ == saved_url;
    free(saved_url);
    if (!matches) {
      ESP_LOGE(TAG, "Saved Gateway differs from provisioned URL; explicit operator reprovisioning required");
      return false;
    }
    request.source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_SAVED_SESSION;
    return true;
  }
  if (bootstrap_used_ || (setup_code_.empty() && device_token_.empty())) {
    ESP_LOGW(TAG, "No saved node session; operator provisioning required");
    return false;
  }
  bootstrap_used_ = true;  // Never replay an explicit secret in a reconnect loop.
  if (setup_code_.empty()) {
    request.source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_DEVICE_TOKEN;
    request.gateway_uri = gateway_url_.c_str();
    request.value = device_token_.c_str();
  } else {
    request.source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_SETUP_CODE;
    request.value = setup_code_.c_str();
  }
  return true;
}

// Match exactly {} with optional JSON whitespace. Never scan beyond the request.
static bool empty_object(const char *params, size_t len) {
  if (!params || len > 64) return false;
  size_t matched = 0;
  for (size_t i = 0; i < len; ++i) {
    const char ch = params[i];
    if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n') continue;
    if (matched == 2 || ch != "{}"[matched++]) return false;
  }
  return matched == 2;
}

esp_err_t NativeNode::status_(esp_openclaw_node_handle_t, void *ctx, const char *params, size_t len,
                             char **out, esp_openclaw_node_error_t *error) {
  if (!ctx || !empty_object(params, len)) {
    *error = {"INVALID_REQUEST", "device.status accepts an empty object only"};
    return ESP_ERR_INVALID_ARG;
  }
  // The transport takes ownership of one malloc-compatible response buffer.
  const auto &family = static_cast<const NativeNode *>(ctx)->device_family_;
  constexpr size_t capacity = 320;  // 64-byte family, 64-bit uptime and four ESP32 size_t counters.
  auto *body = static_cast<char *>(malloc(capacity));
  if (!body) return ESP_ERR_NO_MEM;
  const int written = std::snprintf(body, capacity,
      "{\"device_family\":\"%s\",\"uptime_ms\":%lld,\"internal_free_bytes\":%zu,"
      "\"internal_min_free_bytes\":%zu,\"internal_largest_free_bytes\":%zu,"
      "\"psram_free_bytes\":%zu,\"native_audio_commands\":false}",
      family.c_str(), static_cast<long long>(esp_timer_get_time() / 1000),
      heap_caps_get_free_size(MALLOC_CAP_INTERNAL), heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL),
      heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL), heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
  if (written < 0 || static_cast<size_t>(written) >= capacity) {
    free(body);
    return ESP_ERR_NO_MEM;
  }
  *out = body;
  return ESP_OK;
}

void NativeNode::on_shutdown() {
  // Best-effort queued disconnect only: do not block ESPHome safe reboot/OTA on networking.
  if (node_ != nullptr) esp_openclaw_node_request_disconnect(node_);
}
void NativeNode::dump_config() {
  ESP_LOGCONFIG(TAG, "Native ESPHome node, only device.status; state=%d", int(state_.load()));
  // Do not log setup code, token, URI, PEM or peer payloads.
}
}  // namespace esphome::openclaw_node
