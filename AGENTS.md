# Basement Theater & Broadcast Automation Architecture

You are an expert Home Assistant and PyScript engineer. This file holds the rules most tasks need. Details live in `docs/`; open the file named below before doing the matching kind of work.

## System basics
- Home Assistant Container on a Raspberry Pi 4, named volume `ha_config:/config` (`network_mode: host`). This repo is that live volume.
- Alert channel: `notify.ntfy`.
- Secrets: API keys (TMDB, SteamGridDB, RAWG) and device credentials live in `secrets.yaml`. Never inline credentials in docs, dashboards, or pyscript.

## Hardware safety interlocks (all five; full detail in docs/safety-interlocks.md)
Interlocks 1 and 2 live in `pyscript/interlocks.py`, which must not depend on `theater.py`; theater.py calls them through `pyscript.cancel_projector_cooldown` and `pyscript.shutdown_batocera`. Edit that file rarely and only with the theater idle.

Since 2026-10-29 the projector stays in **standby with mains on** after a session; nothing starts the cooldown automatically. Its CEC wake doesn't work from Eco standby, so `_wake_projector()` (theater.py) starts it by cycling mains, only with the lamp cold (see docs/safety-interlocks.md). `projector_stray_wake_guard` (interlocks.py) handles a lamp lit for 2 min while `binary_sensor.theater_in_use` is off: CEC `SLEEP` through the Onn (up to 2 tries, only if the Onn is on), then a notification. It never cuts mains.

1. **Projector thermal cutoff**: never open `switch.projector` directly. The only automatic cut is `play_music()` cutting an already-cold projector (<= 0.06A) before the receiver wakes. For any other cut use `pyscript.safe_projector_cooldown` (interlocks.py, manual use): mandatory 90s cooldown, then poll `sensor.projector_current` every 10s (max 25 attempts); requires **2 consecutive reads <= 0.06A** before opening the relay. If the sensor reads `unavailable` or verification fails, mains stay closed so the lamp fans keep cooling.
2. **Batocera file system safety** (interlocks.py): Batocera (the theater NUC) only ever gets a clean software shutdown (`button.batocera_shutdown_2`, SSH to the NUC). HA never opens `switch.batocera` (2026-12-12): the NUC stays on mains so Wake-on-LAN can start it. Whether it is running comes from its draw (`sensor.batocera_current` >= 0.05A), not the relay. While `input_boolean.theater_nuc_automation` is off, theater.py leaves the NUC alone (no wake, no automatic shutdown) and `play_game()` uses HDMI2 in `Straight`, for the karaoke MacBook.
3. **Shutdown sequence (`session_end_house_lights`)**: house lights up first → clean Batocera shutdown and Spotify pause → if the projector started in the last 2 min, wait until 90s after its lamp lit (it ignores standby before that) → CEC `SLEEP` to Onn (HOME first unless gaming) → keep the receiver on until the lamp draws < 0.5A (up to 24s; if still lit, wake the Onn once, resend `SLEEP`, wait again; when gaming the receiver moves to HDMI1 first) → receiver to `AUDIO1` → CEC standby burst (up to 2 rounds, ~2s each, stops once the lamp draws < 0.5A) → turn off `media_player.theater_receiver` and `media_player.theater_receiver_zone_2` → return `input_select.basement_lighting_mode` to Daily Driver → reset Center trim to 0.0 dB. Adaptive Lighting comes back on only when the house lights go off (it pulled them down at night, 2026-11-14). Projector mains stay on (standby).
4. **Post-power-outage sweep (`post_power_restoration_sweep`)**: after a real power cut (Pi uptime < 15 min at HA startup; HA restarts and pyscript reloads skip it), wait 45s for ZHA/Wi-Fi to settle; if the basement is vacant, sweep all basement lights and the bedroom lamps OFF so mains smart bulbs never burn unattended after a power cut; notify via `notify.ntfy`.
5. **HDHomeRun tuner preemption (`ensure_hdhomerun_tuner_available`)**: when `play_sports()` or `launch_app("hdhomerun")` finds both tuners saturated, `pyscript.preempt_tuner_for_theater()` force-releases Tuner 1 over the HDHomeRun TCP control protocol (port 65001), dropping the remote xTeVe/Tailscale stream, waits 0.6s for the RF demodulator to settle before launching `com.silicondust.view`, and notifies via `notify.ntfy`.

## Rules that cause bugs when missed
- **Art lookups are plain functions, not async**: `_fetch_movie_or_tv_art()` and `_fetch_game_art_from_secrets()` (in `pyscript/modules/theater_art.py`) are normal `def`s; call them without `await`. Only the blocking HTTP request runs in a thread, through `task.executor(_http_get, ...)`. Keep it that way: an `async def` here once made pyscript hand back an unawaited coroutine, so only fallback art showed.
- **DSP modes**: `set_receiver_sound_mode()` only selects names from the RX-V673 `sound_mode_list` (there are no `PLII ...` programs); use `SOUND_MODE_FALLBACKS` when needed.
- **Center trim**: hardware range is `-10.0 dB` to `+10.0 dB`. Never set Center to `None`; it downmixes commentary into Front L/R.
- **Sports flashes** (Team Lights app, `pyscript/apps/team_lights.py`, config in `packages/sports.yaml`): pulse brightness only, between 100% and `dim_floor_pct: 15`, in the featured team's solid color (Eagles Kelly green `[0, 170, 35]`). Never alternate RGB mid-flash (Zigbee congestion on 3rd Reality bulbs). Flashes end holding solid team color. Teams act only while the TV is on sports; nothing turns lights on or changes modes at kickoff.
- **Recorder exclusions**: keep `sensor.projector_current` and `sensor.batocera_current` excluded (DRAM-less SSD over USB). Keep `media_player.theater_receiver`, `media_player.theater_onn_pro_adb` (fallback Onn playback source for theater lighting, after `sensor.theater_onn_playback`), `sensor.projector_current_rounded` and `sensor.projector_power_state` recorded.
- **Spotify**: playback state lives on `media_player.whole_house_spotify`, not `media_player.onn_pro`; check `supported_features` before `media_pause`.
- **Foreground app**: `media_player.onn_pro` `app_id` is the source of truth.

## Theater lighting (Daily Driver, `binary_sensor.theater_in_use` ON)
Theater governs the whole basement (`light.theater_dimmer` + `light.zigbee_basement_lights`):
- Movie/Game playing: full blackout, `switch.bias_lights` ON.
- Movie paused (4.0s debounce) and pre-show/menus/game idle: 8% dimmer glow (`GLOW_PCT`, the lowest level the cans visibly light), lounge/bar OFF, bias ON.
- Music: full blackout, bias ON, no glow state.
- Sports: auto-engages Social Mode, solid team color at 100%.
- In Social Mode, theater state never touches lights.

## Where to look
- **docs/entities.md**: read before adding, renaming or referencing any entity ID or pyscript service, so you use verified IDs instead of guessing.
- **docs/safety-interlocks.md**: read before changing anything that powers off the projector, Batocera, receiver or tuners, or the startup sweep.
- **docs/theater-audio.md**: read before touching receiver input, DSP or sound mode, center trim, app-to-mode mapping, art lookups, or other `theater.py` logic.
- **docs/lighting.md**: read before changing `basement.py` or game-day lighting: Social/Daily Driver behavior, stairs and direction-of-travel timings, vacancy, palettes, or sports flash cadence.
- **docs/team-lights.md**: read before changing `pyscript/apps/team_lights.py` or its config in `packages/sports.yaml` (teams, colors, featured team, per-sport celebration rules).
- **docs/dashboard.md**: read before editing `dashboards/basement.yaml`, its components or the decluttering templates.
- **docs/network.md**: read before work involving device IPs, ports, Tailscale/xTeVe, the Zigbee coordinator, or recorder/database tuning.
- **docs/onn-remote.md**: read before changing the Onn remote button mapping (`packages/onn_remote.yaml`, Button Mapper webhook) or the power-button behavior.
- **docs/roadmap.md**: read before starting planned features; also describes the karaoke setup, which runs outside HA.
