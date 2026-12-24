import base64
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import esphome.config_validation as cv
from esphome.core import CORE

SOURCE = Path(__file__).resolve().parents[1] / "components/openclaw_node/__init__.py"
spec = importlib.util.spec_from_file_location("candidate", SOURCE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def setup(payload):
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


class ConfigTests(unittest.TestCase):
    def test_secure_url(self):
        self.assertEqual(m.gateway_url("wss://gateway.example:18789/"), "wss://gateway.example:18789/")
        for url in ("ws://gateway/", "WSS://gateway/", "wss://user:pass@gateway/", "wss://gateway/?token=x", "wss://gateway/#x",
                    "wss://gateway:0/", "wss://gateway:/", "wss://gateway:99999/", "wss://gateway:bad/",
                    "wss://[bad", "wss://@gateway/", "wss://bad host/", "wss://gateway/\n"):
            with self.subTest(url=url), self.assertRaises(cv.Invalid):
                m.gateway_url(url)

    def test_bootstrap_not_owner(self):
        url = "wss://gateway.example/"
        m.auth_material({"gateway_url": url, "setup_code": setup({"url": url, "bootstrapToken": "fixture-not-a-secret"})})
        for payload in ({"url": url, "token": "owner"}, {"url": url, "password": "owner"},
                        {"url": url, "bootstrapToken": "x", "token": "owner"},
                        {"url": "wss://other/", "bootstrapToken": "x"}, [], {"url": url, "bootstrapToken": ""}):
            with self.subTest(payload=payload), self.assertRaises(cv.Invalid):
                m.auth_material({"gateway_url": url, "setup_code": setup(payload)})
        with self.assertRaises(cv.Invalid):
            m.auth_material({"gateway_url": url, "setup_code": "not-code"})
        with self.assertRaises(cv.Invalid):
            m.auth_material({"gateway_url": url, "setup_code": "x", "device_token": "y"})

    def test_invalid_setup_encoding_and_duplicate_keys(self):
        url = "wss://gateway.example/"
        code = setup({"url": url, "bootstrapToken": "test"})
        duplicate = b'{"url":"wss://other/","url":"wss://gateway.example/","bootstrapToken":"test"}'
        for bad in ("!!!!" + code, base64.urlsafe_b64encode(duplicate).decode(),
                    setup({"url": url, "bootstrapToken": "test\0hidden"})):
            with self.assertRaises(cv.Invalid):
                m.auth_material({"gateway_url": url, "setup_code": bad})

    def test_nonblank(self):
        self.assertEqual(m.nonblank("Board 1"), "Board 1")
        for bad in ("", "   ", "name\0suffix"):
            with self.assertRaises(cv.Invalid):
                m.nonblank(bad)

    def test_saved_session_no_secret(self):
        m.auth_material({"gateway_url": "wss://gateway.example/"})

    def test_pinned_native_source(self):
        CORE.config_path = SOURCE
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            header = root / "components/esp-openclaw-node/include/esp_openclaw_node.h"
            header.parent.mkdir(parents=True)
            header.touch()
            with patch.object(m.subprocess, "check_output", side_effect=[m.PIN, ""]):
                self.assertEqual(m.official_source(str(root)), str(root))
            with patch.object(m.subprocess, "check_output", side_effect=["wrong-pin", ""]):
                with self.assertRaises(cv.Invalid):
                    m.official_source(str(root))
            with patch.object(m.subprocess, "check_output", side_effect=[m.PIN, " M changed.c"]):
                with self.assertRaises(cv.Invalid):
                    m.official_source(str(root))

    def test_target_is_not_tied_to_a_board_profile_or_audio(self):
        config = {"device_family": "custom-esp32-s3"}
        token = m.fv.full_config.set({
            "esp32": {"variant": "ESP32S3", "board": "custom", "flash_size": "8MB"}
        })
        try:
            self.assertIs(m.validate_target(config), config)
            m.fv.full_config.set({"esp32": {"variant": "ESP32C3"}})
            with self.assertRaises(cv.Invalid):
                m.validate_target(config)
        finally:
            m.fv.full_config.reset(token)

    def test_only_status_is_registered(self):
        code = SOURCE.with_name("openclaw_node.cpp").read_text()
        self.assertIn('{"device.status", status_, this}', code)
        self.assertEqual(code.count("esp_openclaw_node_register_command("), 1)
        for unwanted in ("system.run", "register_scope", "i2s_new_channel", "nvs_flash_init", "esp_wifi_init"):
            self.assertNotIn(unwanted, code)


if __name__ == "__main__":
    unittest.main()
