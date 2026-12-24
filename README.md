![ESPHome Claw Node — Native OpenClaw connectivity for ESPHome](assets/banner.png)

# ESPHome Claw Node

**Build-tested preview. No hardware pairing yet.**

An ESPHome external component for compiling the official OpenClaw node transport into the same ESP32-S3 firmware. ESPHome still owns Wi-Fi and any Home Assistant Assist or audio features you configure. The adapter adds one read-only node command, `device.status`. It does not put OpenClaw voice or Talk on the device.

- [Minimal ESP32-S3 example](examples/esp32-s3.yaml) · no audio required
- [Waveshare AUDIO-board overlay](examples/waveshare-s3-audio.overlay.yaml) · add to an existing voice configuration
- [Build and test notes](docs/build.md) · ESPHome 2026.11.2 and ESP-IDF 5.5.6
- [MIT License](LICENSE) · [Acknowledgments and source provenance](NOTICE.md)

Both the standalone example and the Waveshare voice hybrid linked offline with placeholder settings. Pairing, reconnect and simultaneous voice and node operation on hardware are still unverified. There is no flash-ready release.

## Speaker-ring feedback on the AUDIO board

For [name-first replies and speaker colours](https://github.com/DonnieFi/sovereign-voice/blob/main/docs/speaker-replies.md),
use the standard Sovereign Voice firmware and its Home Assistant adapter.
The optional node overlay does not own the ring or recognize voices. Do not
add a second LED driver or use `device.status` as a speaker signal. The
standalone voice test does not qualify the hybrid build on hardware.

## Configuration and reconnects

Use a clean checkout of the [pinned native dependency](docs/build.md) for `official_source`. Set a nonblank `display_name` and a `wss://` Gateway URL without embedded credentials, query strings or fragments. The default `device_family` is `esphome-esp32-s3`. A custom identifier can contain up to 64 lowercase letters, digits, underscores or hyphens and must start with a letter or digit.

- For initial provisioning, use either a bootstrap `setup_code` or a node `device_token` from your private secrets file. A setup code must encode only the matching `url` and a nonempty `bootstrapToken`. Use `tls_ca_pem` for a private CA.
- A saved session takes precedence. Omit both credentials when building for a paired node. If the saved Gateway URL differs, the adapter stops until you reprovision it.
- The adapter checks connectivity every second by default. It waits 30 seconds after a disconnect before retrying a saved session. It submits explicit credentials at most once per boot and stops retrying after authentication rejection or session finalization failure.

The only command, `device.status`, accepts an empty JSON object up to 64 bytes including whitespace. It reports the device family, uptime, heap statistics and the disabled native audio flag.

### Pair a board and check its connection

1. Start with the [standalone example](examples/esp32-s3.yaml) or include the [overlay](examples/waveshare-s3-audio.overlay.yaml) in an existing ESPHome device. Follow the [build guide](docs/build.md) for the pinned SDK and toolchain. ESPHome manages Wi-Fi, networking and the rest of the board.
2. In your private `secrets.yaml`, set `openclaw_gateway_url` to the exact lowercase `wss://` URL in the Gateway setup code, including any port and trailing slash. Set `openclaw_setup_code` and uncomment the matching `setup_code` line. An existing node token can be used instead. The examples ship with both lines commented out, so an unpaired device will wait for provisioning.
3. For a hardware trial, use a private build with your board settings. Complete any required approval on the Gateway. Confirm the node is connected and invoke `device.status` with `{}`. Verify the reported device family matches the board.
4. After successful pairing, remove the initial credential from the build and update the firmware while preserving NVS. The native SDK reuses its stored device identity and session. Check that a reboot and Wi-Fi interruption both recover without a new pairing request. Keep provisioning images private because they contain the supplied credential.

To show Gateway connectivity in ESPHome, add this optional sensor to either example. It reads the native session state without making a network request. If your device already has an ESPHome API connection to Home Assistant, you can monitor the sensor there.

```yaml
binary_sensor:
  - platform: template
    name: OpenClaw connected
    device_class: connectivity
    lambda: return id(claw_node).is_connected();
```

An offline sensor with working Wi-Fi can indicate missing provisioning, a rejected credential or a different saved Gateway URL. Check the Gateway and ESPHome logs before provisioning again. The device does not erase the saved session on its own.
