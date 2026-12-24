#include <cassert>
#include <cstdlib>
#include <cstring>
#include <string>
#include "cJSON.h"
#include "openclaw_node.h"

int64_t clock_us = 123456000;
namespace esphome::network { bool online = false; }
struct esp_openclaw_node {};
static esp_openclaw_node node;
static esp_openclaw_node_command_t command{};
static esp_openclaw_node_event_cb_t callback;
static void *context;
static unsigned connects = 0;
static auto expected_source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_SETUP_CODE;
static esp_err_t submit_result = ESP_OK;
static const char *saved_url = nullptr;
static unsigned capabilities = 0, commands = 0;

void esp_openclaw_node_config_init_default(esp_openclaw_node_config_t *config) { *config = {}; }
esp_err_t esp_openclaw_node_create(const esp_openclaw_node_config_t *config, esp_openclaw_node_handle_t *out) {
  assert(std::strcmp(config->device_family, "example-s3-board") == 0);
  callback = config->event_cb;
  context = config->event_user_ctx;
  *out = &node;
  return ESP_OK;
}
esp_err_t esp_openclaw_node_register_capability(esp_openclaw_node_handle_t, const char *capability) {
  ++capabilities;
  assert(std::strcmp(capability, "device") == 0);
  return ESP_OK;
}
esp_err_t esp_openclaw_node_register_command(esp_openclaw_node_handle_t, const esp_openclaw_node_command_t *value) {
  ++commands;
  command = *value;
  return ESP_OK;
}
esp_err_t esp_openclaw_node_destroy(esp_openclaw_node_handle_t) { return ESP_OK; }
esp_err_t esp_openclaw_node_request_connect(esp_openclaw_node_handle_t, const esp_openclaw_node_connect_request_t *req) {
  ++connects;
  assert(req->source == expected_source);
  if (expected_source == ESP_OPENCLAW_NODE_CONNECT_SOURCE_SAVED_SESSION) {
    assert(!req->value && !req->gateway_uri);
  } else if (expected_source == ESP_OPENCLAW_NODE_CONNECT_SOURCE_SETUP_CODE) {
    assert(!req->gateway_uri && std::strcmp(req->value, "fixture") == 0);
  } else {
    assert(std::strcmp(req->gateway_uri, "wss://example/") == 0);
    assert(std::strcmp(req->value, "fixture-device-token") == 0);
  }
  if (submit_result != ESP_OK) return submit_result;
  callback(&node, ESP_OPENCLAW_NODE_EVENT_CONNECTED, nullptr, context);
  return ESP_OK;
}
esp_err_t esp_openclaw_node_request_disconnect(esp_openclaw_node_handle_t) {
  // The worker finished disconnecting just before the queue rejected our redundant request.
  callback(&node, ESP_OPENCLAW_NODE_EVENT_DISCONNECTED, nullptr, context);
  return ESP_ERR_INVALID_ARG;
}
bool esp_openclaw_node_has_saved_session(esp_openclaw_node_handle_t) { return saved_url != nullptr; }
char *esp_openclaw_node_dup_gateway_uri(esp_openclaw_node_handle_t) { return strdup(saved_url); }

static void check_reconnect() {
  using esphome::network::online;
  esphome::openclaw_node::NativeNode adapter;
  adapter.set_device_family("example-s3-board");
  adapter.set_gateway_url("wss://example/");
  adapter.set_setup_code("fixture");
  adapter.setup();
  adapter.update();
  assert(connects == 0 && !adapter.is_connected());
  online = true;
  adapter.update();
  assert(connects == 1 && adapter.is_connected());
  expected_source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_SAVED_SESSION;
  saved_url = "wss://example/";
  online = false;
  adapter.update();
  online = true;
  clock_us += 29999000;
  adapter.update();
  assert(connects == 1 && !adapter.is_connected());
  clock_us += 1000;
  adapter.update();
  assert(connects == 2 && adapter.is_connected());

  esp_openclaw_node_connect_failed_event_t failure{};
  failure.reason = ESP_OPENCLAW_NODE_CONNECT_FAILURE_AUTH_REJECTED;
  callback(&node, ESP_OPENCLAW_NODE_EVENT_CONNECT_FAILED, &failure, context);
  clock_us += 30000000;
  adapter.update();
  assert(connects == 2);

  esphome::openclaw_node::NativeNode mismatch;
  mismatch.set_device_family("example-s3-board");
  mismatch.set_gateway_url("wss://different/");
  mismatch.setup();
  mismatch.update();
  assert(connects == 2);

  saved_url = nullptr;
  esphome::openclaw_node::NativeNode unpaired;
  unpaired.set_device_family("example-s3-board");
  unpaired.set_setup_code("fixture");
  expected_source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_SETUP_CODE;
  submit_result = ESP_ERR_NO_MEM;
  unpaired.setup();
  unpaired.update();
  clock_us += 30000000;
  unpaired.update();
  assert(connects == 3 && !unpaired.is_connected());

  expected_source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_DEVICE_TOKEN;
  submit_result = ESP_OK;
  esphome::openclaw_node::NativeNode token;
  token.set_device_family("example-s3-board");
  token.set_gateway_url("wss://example/");
  token.set_device_token("fixture-device-token");
  token.setup();
  token.update();
  assert(connects == 4 && token.is_connected());

  saved_url = "wss://example/";
  expected_source = ESP_OPENCLAW_NODE_CONNECT_SOURCE_SAVED_SESSION;
  esphome::openclaw_node::NativeNode rebooted;
  rebooted.set_device_family("example-s3-board");
  rebooted.set_gateway_url(saved_url);
  rebooted.setup();
  rebooted.update();
  assert(connects == 5 && rebooted.is_connected());
}

int main() {
  for (const auto *family : {"-invalid", "_invalid", "quote\"", ""}) {
    esphome::openclaw_node::NativeNode invalid;
    invalid.set_device_family(family);
    invalid.setup();
    assert(commands == 0);
  }
  esphome::openclaw_node::NativeNode adapter;
  adapter.set_device_family("example-s3-board");
  adapter.setup();
  assert(capabilities == 1 && commands == 1);
  assert(std::strcmp(command.name, "device.status") == 0 && command.context == &adapter);

  auto invoke = [&](const std::string &params, char **out, esp_openclaw_node_error_t *error) {
    return command.handler(&node, command.context, params.c_str(), params.size(), out, error);
  };
  for (const std::string params : {"{}", " { } ", "\t{\r\n} "}) {
    char *out = nullptr;
    esp_openclaw_node_error_t error{};
    assert(invoke(params, &out, &error) == ESP_OK);
    auto *payload = cJSON_Parse(out);
    assert(payload != nullptr && cJSON_GetArraySize(payload) == 7);
    auto field = [&](const char *name) { return cJSON_GetObjectItemCaseSensitive(payload, name); };
    assert(std::strcmp(cJSON_GetStringValue(field("device_family")), "example-s3-board") == 0);
    assert(cJSON_GetNumberValue(field("uptime_ms")) == 123456);
    assert(cJSON_GetNumberValue(field("internal_free_bytes")) == 50000);
    assert(cJSON_GetNumberValue(field("internal_min_free_bytes")) == 45000);
    assert(cJSON_GetNumberValue(field("internal_largest_free_bytes")) == 20000);
    assert(cJSON_GetNumberValue(field("psram_free_bytes")) == 5000000);
    assert(cJSON_IsFalse(field("native_audio_commands")));
    cJSON_Delete(payload);
    std::free(out);
  }

  for (const auto &params : {std::string(), std::string("[]"), std::string("{\"led\":true}"),
                             std::string("{"), std::string("{}!"), std::string("{}\0x", 4), std::string("{\v}"), std::string(65, ' ') + "{}"}) {
    char *out = nullptr;
    esp_openclaw_node_error_t error{};
    assert(invoke(params, &out, &error) == ESP_ERR_INVALID_ARG);
    assert(out == nullptr && std::strcmp(error.code, "INVALID_REQUEST") == 0);
  }
  check_reconnect();
}
