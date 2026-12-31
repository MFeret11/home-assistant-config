# Future Roadmap

## Karaoke (set up 2026-12-31, runs outside Home Assistant)

A MacBook Air handles both the video and the live vocals, so the Onn and the Batocera NUC aren't involved and there is no Karaoke theater mode.

- **Signal path**: XLR microphone > Focusrite Scarlett 2i2 > Logic Pro on the MacBook > HDMI > Yamaha RX-V673. YouTube karaoke videos play on the same Mac, over the same HDMI cable.
- **Mac settings**: 48 kHz on both the Scarlett and the HDMI output, 64-sample buffer (Logic reports 8.9 ms round trip), Natural Vocal preset with the compressor's limiter at -6 dB.
- **Receiver**: the MacBook's HDMI input in `Straight`, not `7ch Stereo`. Vocals in every speaker would feed back into the microphone more easily.

## Backlog

### Dead-man's-switch heartbeat (healthchecks.io)
ntfy alerts come from HA itself, so nothing reports when the Pi, power or the `homeassistant` container dies. Plan:
- Create a free healthchecks.io check (period 5 min, grace 10 min) with a phone integration (healthchecks app, email or ntfy).
- Put the ping URL in `secrets.yaml` as `healthchecks_ping_url` (never inline it).
- Add a 5-minute `@time_trigger("cron(*/5 * * * *)")` ping in `pyscript/watchdog.py` that reads the URL from secrets and fails quietly on network errors; mock any new HA domains in the tests.
