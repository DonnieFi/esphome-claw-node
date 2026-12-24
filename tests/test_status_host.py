"""Compile the status handler against pinned headers and host-only stubs."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
ADAPTER = TESTS.parent / "components/openclaw_node"

STUBS = {
    "esp_err.h": """#pragma once
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERR_NO_MEM 0x101
#define ESP_ERR_INVALID_ARG 0x102
""",
    "esp_timer.h": """#include <cstdint>
extern int64_t clock_us;
inline int64_t esp_timer_get_time() { return clock_us; }
""",
    "esp_heap_caps.h": """#include <cstddef>
const unsigned MALLOC_CAP_INTERNAL = 1, MALLOC_CAP_SPIRAM = 2;
inline size_t heap_caps_get_free_size(unsigned caps) { return caps == MALLOC_CAP_INTERNAL ? 50000 : 5000000; }
inline size_t heap_caps_get_minimum_free_size(unsigned) { return 45000; }
inline size_t heap_caps_get_largest_free_block(unsigned) { return 20000; }
""",
    "esphome/core/log.h": """#define ESP_LOGE(...)
#define ESP_LOGW(...)
#define ESP_LOGCONFIG(...)
""",
    "esphome/components/network/util.h": """namespace esphome::network {
extern bool online;
inline bool is_connected() { return online; }
}
""",
    "esphome/core/component.h": """namespace esphome {
namespace setup_priority { inline constexpr float AFTER_WIFI = 1; }
class PollingComponent {
 public:
  virtual ~PollingComponent() = default;
  virtual float get_setup_priority() const = 0;
  virtual void setup() = 0;
  virtual void update() = 0;
  virtual void dump_config() = 0;
  virtual void on_shutdown() = 0;
  void mark_failed() {}
};
}
""",
}


class HostStatusTest(unittest.TestCase):
    def test_compiled_registration_and_handler(self):
        if not all(os.environ.get(key) for key in ("ESP_OPENCLAW_NODE_SRC", "CJSON_SRC")):
            self.skipTest("set ESP_OPENCLAW_NODE_SRC and CJSON_SRC for the host C++ test")
        native = Path(os.environ["ESP_OPENCLAW_NODE_SRC"])
        cjson = Path(os.environ["CJSON_SRC"])
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            for filename, content in STUBS.items():
                path = tmp / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            subprocess.run(["cc", "-std=c99", "-c", cjson / "cJSON.c",
                            "-o", tmp / "cJSON.o"], check=True)
            subprocess.run(["c++", "-std=c++20", "-I", tmp, "-I", ADAPTER, "-I", cjson,
                            "-I", native / "components/esp-openclaw-node/include",
                            ADAPTER / "openclaw_node.cpp", TESTS / "status_host.cpp",
                            tmp / "cJSON.o", "-o", tmp / "status-test"], check=True)
            subprocess.run([tmp / "status-test"], check=True)


if __name__ == "__main__":
    unittest.main()
