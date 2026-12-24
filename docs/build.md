# Build the preview

The verified toolchain is ESPHome **2026.11.2**, ESP-IDF **5.5.6**, and the [OpenClaw ESP-IDF node at `9d905d30`](https://github.com/openclaw/esp-openclaw-node/tree/9d905d30e5499e7d0d42a566b0f6bbf5c08c42f6). Keep the node component and its WebSocket submodule at their pinned revisions. This preview targets ESP32-S3 with ESP-IDF, not other ESP32 variants or Arduino.

## Generate an example

Copy [the sample secrets](../examples/secrets.example.yaml) to `examples/secrets.yaml` and point `openclaw_source` at your pinned upstream checkout. For a build-only test, keep the placeholder network and Gateway values. Do not flash that image.

```sh
esphome compile examples/esp32-s3.yaml --only-generate
```

The standalone example does not require audio or Home Assistant. To test coexistence with a voice device, include the [Waveshare overlay](../examples/waveshare-s3-audio.overlay.yaml) alongside your existing AUDIO-board config. Keep the main YAML beside your existing firmware files so local wake-word paths still resolve. The overlay intentionally does not include the board firmware or audio pin configuration.

## Link with cached dependencies

The verified build used cached source with the ESP-IDF component manager off. A stock managed build of the combined firmware has not been validated. The offline helper stages only the dependencies required by the generated YAML, leaving the upstream and the caches unchanged.

Set `APP` to the generated project directory, `MANAGED_COMPONENTS` to a local ESPHome managed-component cache, `OPENCLAW_SOURCE` to the upstream checkout, and `CJSON_COMPONENT` to the local cJSON 1.7.19~2 component directory. Use the ESPHome ESP-IDF 5.5.6 environment for `IDF_PATH`, the IDF virtual environment and the matching Xtensa compiler. The IDF checkout needs ESPHome’s discovered ESP32-S3 component list, populated by a normal ESPHome ESP32-S3 build.

The cache needs the exact versions listed in the generated `src/idf_component.yml` and ESPHome libsodium `1.10021.12`, even for the example that omits HA API encryption. The helper adds Ed25519 signing from that same source and uses one sodium provider for both protocols. For the audio example it also preserves the TFLite Micro to ESP-NN dependency that the manager would normally supply.

```sh
python tools/prepare_offline.py "$APP" --idf-path "$IDF_PATH" \
  --managed-components "$MANAGED_COMPONENTS" --upstream "$OPENCLAW_SOURCE" \
  --cjson "$CJSON_COMPONENT"

# SDKCONFIG is the generated sdkconfig.<device-name> file inside APP.
IDF_COMPONENT_MANAGER=0 cmake -S "$APP" -B "$APP/build" -G Ninja \
  -DIDF_TARGET=esp32s3 -DSDKCONFIG="$SDKCONFIG" \
  -DPYTHON="$IDF_PYTHON_ENV_PATH/bin/python" -DPYTHON_DEPS_CHECKED=1
cmake --build "$APP/build" --parallel
```

## Verification status

- The standalone ESP32-S3 source generated, linked and fit its app partition using synthetic settings. Its app binary was 915,680 bytes after the refactor (915,664 bytes at `5f91ad4`).
- The Waveshare overlay linked with an external audio configuration, a synthetic setup code and the optional ESPHome connectivity sensor. Its 2,169,328-byte app left 73% of the smallest OTA slot free. Both app images passed the ESP32-S3 checksum and validation hash checks.
- Twelve host checks passed using ESPHome’s Python environment, pinned upstream headers and cJSON. They generate real ESPHome projects with a setup code, a device token and no explicit credential. They exercise configuration and the compiled read-only `device.status` handler plus simulated network loss, callback ordering, retry timing, authentication rejection and Gateway mismatch against host stubs.
- No preview image was flashed. Hardware pairing, TLS and reconnect behavior, and simultaneous audio and node operation remain unverified. The implementation does not register microphone, playback or Talk commands.

Run the host checks with `python -m unittest discover -s tests -v`. Set `ESP_OPENCLAW_NODE_SRC` and `CJSON_SRC` (the directory containing `cJSON.c` and `cJSON.h`) to include the code generation and compiled handler checks.
