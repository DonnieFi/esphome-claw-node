# Provenance

ESPHome Claw Node is available under the [MIT License](LICENSE). The upstream projects below retain their own terms.

- The ESPHome adapter and board separation come from DonnieFi’s Sovereign Voice hybrid experiment.
- [ESPHome](https://github.com/esphome/esphome) owns the device runtime and networking. [OpenClaw’s ESP-IDF node](https://github.com/openclaw/esp-openclaw-node) owns the native transport, identity, and pairing. It is a pinned external dependency, not bundled here.
- [Michał Zaniewicz’s Waveshare voice firmware](https://github.com/MichalZaniewicz/esphome-waveshare-esp32-s3-audio-va) provided the parent hybrid’s AUDIO-board baseline. This repository contains an overlay for an existing board config, not a redistributed copy of that firmware.
- Vito / VACInc supplied the separate server-side speaker-ID and Wyoming tee foundation to Sovereign Voice. Marvin shared an audio and interaction reference. Seth Ratner supplied the basis for the separate Home Assistant conversation bridge. None of those components is bundled here.

The banner is conceptual artwork generated for this preview. Existing upstream licenses and notices continue to apply to their own projects.
