"""Generate real ESPHome projects using synthetic pairing data and the pinned SDK."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
GATEWAY = "wss://gateway.example.invalid/"


@unittest.skipUnless(os.environ.get("ESP_OPENCLAW_NODE_SRC"), "set ESP_OPENCLAW_NODE_SRC for code generation")
class PairingTest(unittest.TestCase):
    def generate(self, field=None, credential=None):
        # Work from the public example in isolation, never a developer's secrets.yaml.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            example = (ROOT / "examples/esp32-s3.yaml").read_text()
            example = example.replace("../components", str(ROOT / "components"))
            secrets = {
                "wifi_ssid": "test-only",
                "wifi_password": "test-only",
                "openclaw_gateway_url": GATEWAY,
                "openclaw_source": str(Path(os.environ["ESP_OPENCLAW_NODE_SRC"]).resolve()),
            }
            if field:
                example = example.replace(f"# {field}:", f"{field}:")
                secrets[f"openclaw_{field}"] = credential
            example += """
binary_sensor:
  - platform: template
    name: OpenClaw connected
    device_class: connectivity
    lambda: return id(claw_node).is_connected();
"""
            config = folder / "preview.yaml"
            config.write_text(example)
            (folder / "secrets.yaml").write_text(json.dumps(secrets))
            build = folder / "build"
            subprocess.run(
                [sys.executable, "-m", "esphome", "compile", str(config), "--only-generate"],
                cwd=folder, check=True, timeout=60,
                env={**os.environ, "ESPHOME_BUILD_PATH": str(build), "ESPHOME_DATA_DIR": str(folder / "data")},
            )
            source = (build / "esphome-claw-preview/src/main.cpp").read_text()
            self.assertIn("claw_node->is_connected()", source)
            self.assertIn(f'claw_node->set_gateway_url("{GATEWAY}")', source)
            for name in ("setup_code", "device_token"):
                setter = f"claw_node->set_{name}("
                if name == field:
                    self.assertIn(f'{setter}"{credential}")', source)
                else:
                    self.assertNotIn(setter, source)

    def test_bootstrap(self):
        payload = json.dumps({"url": GATEWAY, "bootstrapToken": "fixture"}).encode()
        self.generate("setup_code", base64.urlsafe_b64encode(payload).decode().rstrip("="))

    def test_device_token(self):
        self.generate("device_token", "fixture-token")

    def test_paired_restart(self):
        self.generate()
