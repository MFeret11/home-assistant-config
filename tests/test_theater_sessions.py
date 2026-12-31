"""
Starting and ending theater sessions: modes, the projector and its cooldown,
the receiver, the Onn, Batocera, the gaming PC, the power button, the
interlocks and the HDHomeRun tuners.

Run: python3 tests/test_theater_sessions.py   (setup and mocks: tests/theater_harness.py)
"""
import builtins
import os
import re
import time

from theater_harness import (  # importing it installs the pyscript mocks
    basement,
    interlocks,
    mock_task,
    onn_playback,
    setup_clean_environment,
    spy,
    theater,
    theater_art,
    _FailingDomain,
    _power_button_setup,
    run_tests,
)


def test_play_music_projector_cold_start():
    setup_clean_environment()
    state.set("switch.projector", "off")
    theater.play_music()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_on", "switch.projector"), "FAIL: Turned on projector!"
    assert spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Did not ensure projector was off!"
    assert state.get("sensor.theater_mode") == "music", "FAIL: theater_mode not music!"
    assert spy.was_called("media_player", "select_sound_mode"), "FAIL: Sound mode not set!"
    print("  ✓ [Core] test_play_music_projector_cold_start PASSED")


def test_play_music_cuts_live_plug_before_onn_wake():
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.02")
    theater.play_music()
    mock_task.run_deferred_tasks()

    plug_cut_index = -1
    onn_wake_index = -1
    for idx, call in enumerate(spy.calls):
        if call["domain"] == "switch" and call["service"] == "turn_off" and call["kwargs"].get("entity_id") == "switch.projector":
            if plug_cut_index == -1: plug_cut_index = idx
        # Nothing on HDMI may wake before the plug is cut (the receiver passes CEC through)
        if call["domain"] == "media_player" and call["service"] == "turn_on" and call["kwargs"].get("entity_id") == "media_player.theater_receiver":
            if onn_wake_index == -1: onn_wake_index = idx

    assert plug_cut_index != -1, "FAIL: switch.projector was never turned off!"
    assert onn_wake_index != -1, "FAIL: receiver was never turned on!"
    assert plug_cut_index < onn_wake_index, "FAIL: HDMI chain woke before projector plug cut! CEC will strike bulb!"
    print("  ✓ [Core] test_play_music_cuts_live_plug_before_onn_wake PASSED")


def test_simulated_movie_night_with_onn_poller():
    """A movie night with no hardware: the ADB player is stuck on 'off' (the androidtv
    bug), and the Onn's media-session answers, as onn_playback.py gets them from
    androidtv.adb_command, go playing -> paused -> playing -> theater off. The lights
    must follow the poller: blackout, pause glow, blackout, and the sensor ends 'off'."""
    setup_clean_environment()
    stremio = "com.stremio.one"
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on", {"app_id": stremio})
    state.set("media_player.theater_onn_pro_adb", "off")  # the bug the poller works around
    answers = [f"P {stremio}\nA true\nS 3", f"P {stremio}\nA true\nS 2",
               f"P {stremio}\nA true\nS 3"]
    seen = []

    class FakeService:
        @staticmethod
        def call(domain, name, return_response=False, **kwargs):
            assert (domain, name) == ("androidtv", "adb_command")
            return {kwargs["entity_id"]: {"adb_response": answers[len(seen)]}}

    def dimmer_glow():
        return any(c["service"] == "turn_on" and c["kwargs"].get("entity_id") == "light.theater_dimmer"
                   and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT for c in spy.calls)

    def dimmer_off():
        return spy.was_called("light", "turn_off", "light.theater_dimmer")

    def each_poll(seconds):
        if seconds != onn_playback.POLL_S:
            return  # a sleep inside the lighting code
        mock_task.sleep_hook = None
        basement.theater_lighting_sync(var_name=onn_playback.ONN_PLAYBACK)  # the sensor's trigger
        mock_task.run_deferred_tasks()
        seen.append((state.get("sensor.theater_onn_playback"), dimmer_off(), dimmer_glow()))
        spy.clear()
        if len(seen) == len(answers):
            state.set("binary_sensor.theater_in_use", "off")  # movie over
        mock_task.sleep_hook = each_poll

    onn_playback.service = FakeService
    mock_task.sleep_hook = each_poll
    try:
        onn_playback.onn_playback_poller()
    finally:
        del onn_playback.service  # back to the shared mock
        mock_task.sleep_hook = None
    assert [s[0] for s in seen] == ["playing", "paused", "playing"], f"FAIL: sensor didn't follow the Onn: {seen}"
    assert seen[0][1] and not seen[0][2], f"FAIL: playing didn't black out: {seen[0]}"
    assert seen[1][2], f"FAIL: paused didn't glow: {seen[1]}"
    assert seen[2][1] and not seen[2][2], f"FAIL: playing again didn't black out: {seen[2]}"
    assert state.get("sensor.theater_onn_playback") == "off", "FAIL: sensor not off after the movie!"
    print("  ✓ [Core] test_simulated_movie_night_with_onn_poller PASSED")


def test_onn_poller_falls_back_when_onn_has_no_answer():
    """No usable answer (app without a media session, or ADB down) leaves 'unknown',
    and the lighting uses the ADB player as before."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("media_player.onn_pro", "on", {"app_id": "com.silicondust.view"})
    state.set("media_player.theater_onn_pro_adb", "playing")

    class FakeService:
        @staticmethod
        def call(domain, name, return_response=False, **kwargs):
            return {kwargs["entity_id"]: {"adb_response": "P com.stremio.one\nA true\nS 3"}}

    onn_playback.service = FakeService
    try:
        assert onn_playback.read_playback() == "unknown"
        state.set("media_player.theater_onn_pro_adb", "unavailable")
        assert onn_playback.read_playback() == "unknown"
        state.set("media_player.onn_pro", "off")
        assert onn_playback.read_playback() == "off"
    finally:
        del onn_playback.service  # back to the shared mock
    state.set("media_player.theater_onn_pro_adb", "playing")
    state.set("sensor.theater_onn_playback", "unknown")
    state.set("media_player.onn_pro", "on")
    assert basement.get_media_state() == "playing", "FAIL: lighting didn't fall back to the ADB player!"
    print("  ✓ [Core] test_onn_poller_falls_back_when_onn_has_no_answer PASSED")


def test_pause_debounce_not_triggering_on_quick_seek():
    """Verify skipping forward in Stremio (< 4s) keeps cans in 0% blackout."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_onn_pro_adb", "playing")

    basement.theater_lighting_sync()
    spy.clear()

    state.set("media_player.theater_onn_pro_adb", "playing")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()

    turned_on = any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.theater_dimmer"
        for c in spy.calls
    )
    assert not turned_on, "FAIL: Quick seek turned on lights during movie!"
    print("  ✓ [Temporal] test_pause_debounce_not_triggering_on_quick_seek PASSED")


def test_projector_cooldown_fan_timeout_keeps_mains_on():
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.18")
    state.set("sensor.theater_mode", "off")

    interlocks.safe_projector_cooldown()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), \
        "FAIL: Projector plug cut while fan was still spinning! Thermal hazard!"
    print("  ✓ [Thermal] test_projector_cooldown_fan_timeout_keeps_mains_on PASSED")


def test_projector_cooldown_double_low_reads_requirement():
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.03")
    state.set("sensor.theater_mode", "off")

    interlocks.safe_projector_cooldown()
    mock_task.run_deferred_tasks()
    assert spy.was_called("switch", "turn_off", "switch.projector"), \
        "FAIL: Projector plug not cut after verified double low reads!"
    print("  ✓ [Thermal] test_projector_cooldown_double_low_reads_requirement PASSED")


def test_projector_cooldown_aborts_on_movie_resumed():
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.03")
    state.set("sensor.theater_mode", "movie")

    interlocks.safe_projector_cooldown()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), \
        "FAIL: Cooldown power-cut executed despite movie resuming!"
    print("  ✓ [Thermal] test_projector_cooldown_aborts_on_movie_resumed PASSED")


def test_telemetry_receiver_off_sets_theater_mode_off():
    setup_clean_environment()
    state.set("media_player.theater_receiver", "off")
    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") == "off", "FAIL: theater_mode not 'off' when receiver off!"
    print("  ✓ [Telemetry] test_telemetry_receiver_off_sets_theater_mode_off PASSED")


def test_telemetry_hdmi2_sets_game_mode():
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI2"
    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") == "game", "FAIL: HDMI2 did not evaluate to 'game'!"
    print("  ✓ [Telemetry] test_telemetry_hdmi2_sets_game_mode PASSED")


def test_telemetry_hdmi1_spotify_sets_music_mode():
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.spotify.tv.android"
    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") == "music", "FAIL: Spotify on HDMI1 did not evaluate to 'music'!"
    print("  ✓ [Telemetry] test_telemetry_hdmi1_spotify_sets_music_mode PASSED")


def test_telemetry_bluetooth_native_sets_music_mode():
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "Bluetooth"
    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") == "music", "FAIL: Bluetooth did not evaluate to 'music'!"
    print("  ✓ [Telemetry] test_telemetry_bluetooth_native_sets_music_mode PASSED")


def test_batocera_relay_never_cut():
    """The theater NUC stays on mains (Wake-on-LAN), so nothing in interlocks.py opens its relay."""
    setup_clean_environment()
    assert not hasattr(interlocks, "batocera_auto_power_off"), "FAIL: Batocera relay auto-cut is back!"
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.40")
    interlocks.shutdown_batocera()
    assert not spy.was_called("switch", "turn_off", "switch.batocera"), "FAIL: Batocera plug cut!"
    print("  ✓ [Batocera] test_batocera_relay_never_cut PASSED")


def test_pc_gaming_active_window_detection_and_sanitization():
    """Verify active game window on ASUS ROG PC resolves title, boxart, and sets playing state."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "game")
    state.set("switch.gaming_pc", "on")
    state.set("sensor.gaming_pc_active_game", "Cyberpunk 2077 (C) 2020 by CD Projekt RED")

    theater.update_game_poster()

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert "Cyberpunk 2077" in attrs.get("title", ""), f"FAIL: Title not sanitized correctly, got '{attrs.get('title')}'!"
    assert attrs.get("system") == "PC", f"FAIL: System not 'PC', got '{attrs.get('system')}'!"
    assert attrs.get("state") == "playing", f"FAIL: State not 'playing', got '{attrs.get('state')}'!"
    print("  ✓ [PC Gaming] test_pc_gaming_active_window_detection_and_sanitization PASSED")


def test_steam_big_picture_mode_carousel():
    """Verify Steam Big Picture Mode resolves as ready launcher with STEAM system badge."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "game")
    state.set("switch.gaming_pc", "on")
    state.set("sensor.gaming_pc_active_game", "Steam Big Picture Mode")

    theater.update_game_poster()

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert attrs.get("title") == "Steam Big Picture Mode", f"FAIL: Expected Steam Big Picture Mode, got '{attrs.get('title')}'!"
    assert attrs.get("system") == "STEAM", f"FAIL: System not 'STEAM', got '{attrs.get('system')}'!"
    assert attrs.get("state") == "idle", f"FAIL: State not 'idle', got '{attrs.get('state')}'!"
    print("  ✓ [PC Gaming] test_steam_big_picture_mode_carousel PASSED")


def test_pc_gaming_gpu_temp_telemetry_in_subtitle():
    """Verify GPU temperature from HASS.Agent is included in boxart and subtitle attributes."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "game")
    state.set("switch.gaming_pc", "on")
    state.set("sensor.gaming_pc_active_game", "Elden Ring")
    state.set("sensor.desktop_rspn8nu_gputemperature", "68.4")

    theater.update_game_poster()

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert attrs.get("gpu_temperature") == "68°C", f"FAIL: GPU temp attribute mismatch, got '{attrs.get('gpu_temperature')}'!"
    poster_attrs = state._attrs.get("sensor.theater_current_poster", {})
    assert "68°C" in poster_attrs.get("subtitle", ""), f"FAIL: GPU temp missing from poster subtitle, got '{poster_attrs.get('subtitle')}'!"
    print("  ✓ [PC Gaming] test_pc_gaming_gpu_temp_telemetry_in_subtitle PASSED")


def test_moonlight_app_triggers_game_mode():
    """Verify Moonlight app on HDMI1 automatically switches theater mode to 'game'."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.limelight"

    theater.update_theater_mode()

    assert state.get("sensor.theater_mode") == "game", f"FAIL: Moonlight app on HDMI1 did not resolve to 'game', got '{state.get('sensor.theater_mode')}'!"
    print("  ✓ [PC Gaming] test_moonlight_app_triggers_game_mode PASSED")


def test_steam_shortcut_title_sanitization():
    """Verify steam shortcut titles like '1794680_Vampire_Survivors' have AppID dropped and underscores replaced."""
    raw = "1794680_Vampire_Survivors.exe"
    clean = theater_art.RE_ROM_EXT.sub("", raw)
    clean = theater_art.RE_ROM_TAGS.sub("", clean).strip()
    import re
    clean = re.sub(r"^\d+_", "", clean).replace("_", " ").strip()
    assert clean == "Vampire Survivors", f"FAIL: Expected 'Vampire Survivors', got '{clean}'!"
    print("  ✓ [PC Gaming] test_steam_shortcut_title_sanitization PASSED")


def test_play_pc_game_target_routing():
    """Verify play_pc_game supports explicit routing between Batocera (HDMI2, Straight 5.1 PCM) and Onn (HDMI1, Surround Decoder)."""
    setup_clean_environment()

    # Case 1: Route to the Batocera NUC
    state.set("sensor.batocera_current", "0.032")  # off, plugged in here
    theater.play_pc_game(target="batocera")
    assert spy.was_called("switch", "turn_on", "switch.gaming_pc"), "FAIL: PC not turned on!"
    assert spy.was_called("switch", "turn_on", "switch.batocera"), "FAIL: Batocera PC not turned on!"
    assert spy.was_called("wake_on_lan", "send_magic_packet"), "FAIL: No Wake-on-LAN packet for the NUC!"
    src_call = spy.last_call_for("media_player", "select_source")
    assert src_call and src_call["kwargs"].get("source") == "HDMI2", f"FAIL: Source not HDMI2, got {src_call}!"
    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Surround Decoder", f"FAIL: Batocera 5.1 PCM did not select Surround Decoder, got {snd_call}!"

    # Case 2: Route to Onn 4K Pro client
    setup_clean_environment()
    theater.play_pc_game(target="onn")
    src_call = spy.last_call_for("media_player", "select_source")
    assert src_call and src_call["kwargs"].get("source") == "HDMI1", f"FAIL: Source not HDMI1, got {src_call}!"
    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Surround Decoder", f"FAIL: Onn 5.1 did not select Surround Decoder, got {snd_call}!"
    print("  ✓ [PC Gaming] test_play_pc_game_target_routing PASSED")


def test_session_end_waits_for_a_striking_lamp():
    """2026-11-29: the theater was ended 10 s after the projector's mains came on. The lamp
    still read 0.1 A, so session end took it as dark, sent standby too early, and the
    projector stayed lit. Standby must go out only once the lamp has lit and its
    90 s standby lockout has passed."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state.set("media_player.onn_pro", "on")
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.1")
    theater._projector_mains_on_at = time.monotonic() - 10
    lit_at = []
    waits = []

    def hook(seconds):
        waits.append((seconds, len(spy.calls)))
        if not lit_at and seconds == 2:  # only a 2 s poll waits for the lamp
            state.set("sensor.projector_current", "1.2")  # lamp strikes
            lit_at.append(len(spy.calls))
        elif lit_at and any(c["service"] == "send_command" and c["kwargs"].get("command") == "SLEEP"
                 for c in spy.calls[lit_at[0]:]):
            state.set("sensor.projector_current", "0.0")  # standby took
    mock_task.sleep_hook = hook

    try:
        theater.session_end_house_lights()
    finally:
        theater._projector_mains_on_at = 0.0
    sleeps = [i for i, c in enumerate(spy.calls)
              if c["service"] == "send_command" and c["kwargs"].get("command") == "SLEEP"]
    assert lit_at, "FAIL: session end didn't wait for the striking lamp!"
    assert sleeps and sleeps[0] >= lit_at[0], "FAIL: Onn SLEEP sent before the lamp lit!"
    lockout = [s for s, at in waits if at <= sleeps[0] and s >= 60]
    assert lockout and abs(lockout[0] - theater.PROJECTOR_STANDBY_LOCKOUT_S) <= 2, \
        f"FAIL: SLEEP didn't wait out the 90 s standby lockout: {waits}"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Mains cut at session end!"
    print("  ✓ [Thermal] test_session_end_waits_for_a_striking_lamp PASSED")


def test_new_session_during_shutdown_wait_wins():
    """Ending the theater right after startup holds standby for the 90 s lockout. A movie
    started during that wait must win: no SLEEP, receiver left on, mode not reset."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state.set("media_player.onn_pro", "on")
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "1.2")
    theater._projector_mains_on_at = time.monotonic() - 20

    def hook(seconds):
        if seconds >= 60:  # the lockout wait: someone presses Movie
            theater._begin_session("movie")
            state.set("sensor.theater_mode", "movie")
            spy.clear()
    mock_task.sleep_hook = hook
    try:
        theater.session_end_house_lights()
    finally:
        theater._projector_mains_on_at = 0.0
    assert not any(c["service"] == "send_command" and c["kwargs"].get("command") == "SLEEP"
                   for c in spy.calls), "FAIL: standby sent after a new session started!"
    assert not spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), \
        "FAIL: receiver turned off under the new session!"
    assert state.get("sensor.theater_mode") == "movie", "FAIL: session end reset the new mode!"
    print("  ✓ [Thermal] test_new_session_during_shutdown_wait_wins PASSED")


def test_session_end_skips_strike_wait_long_after_mains_on():
    """A projector in standby for a while (mains on long ago) reads dark right away."""
    setup_clean_environment()
    state.set("sensor.projector_current", "0.01")
    theater._projector_mains_on_at = time.monotonic() - 600
    sleeps = []
    mock_task.sleep_hook = sleeps.append
    try:
        theater._wait_until_projector_takes_standby()
    finally:
        theater._projector_mains_on_at = 0.0
    assert sleeps == [], f"FAIL: waited for a strike that wasn't happening: {sleeps}"
    print("  ✓ [Thermal] test_session_end_skips_strike_wait_long_after_mains_on PASSED")


def test_drawer_collapse_on_mode_select():
    setup_clean_environment()
    state.set("pyscript.mode_selector_expanded", "on")
    basement.select_lighting_mode_ui("Social Mode")
    mock_task.run_deferred_tasks()
    assert state.get("input_select.basement_lighting_mode") == "Social Mode", "FAIL: Mode not updated!"
    assert state.get("pyscript.mode_selector_expanded") == "off", "FAIL: Drawer not collapsed!"
    print("  ✓ [Utility] test_drawer_collapse_on_mode_select PASSED")


def test_projector_corrupted_current_fails_safe():
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "unavailable")
    is_cold = theater.is_projector_cold()
    assert not is_cold, "FAIL: Corrupted sensor evaluated as cold! Dangerous thermal cut!"
    print("  ✓ [Chaos] test_projector_corrupted_current_fails_safe PASSED")


def test_projector_negative_or_none_current():
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", None)
    is_cold = theater.is_projector_cold()
    assert not is_cold, "FAIL: None current reading evaluated as cold!"
    print("  ✓ [Chaos] test_projector_negative_or_none_current PASSED")


def test_force_projector_off_emergency_sequence():
    """Verify force_projector_off wakes devices for CEC, cuts them, and shuts off Zone 2."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "off")
    state.set("media_player.theater_receiver_zone_2", "on")
    theater.force_projector_off()

    assert spy.was_called("media_player", "turn_on", "media_player.theater_receiver"), "FAIL: AVR not woken!"
    assert spy.was_called("media_player", "turn_on", "media_player.onn_pro"), "FAIL: Onn not woken!"

    cec_call = spy.last_call_for("remote", "send_command")
    assert cec_call and cec_call["kwargs"].get("command") == "SLEEP", "FAIL: CEC Sleep command not blasted!"

    assert not spy.was_called("media_player", "turn_off", "media_player.onn_pro"), "FAIL: POWER toggle sent after SLEEP!"
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), "FAIL: AVR Main not turned off!"
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver_zone_2"), "FAIL: Zone 2 not cut!"
    print("  ✓ [Chaos] test_force_projector_off_emergency_sequence PASSED")


def test_theater_in_use_flips_daily_driver_to_movie_mode():
    """Verify AVR power-on marks theater_in_use on without mutating lighting select."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state.set("input_select.basement_lighting_mode", "Daily Driver")

    theater.update_theater_in_use()

    assert state.get("binary_sensor.theater_in_use") == "on", "FAIL: theater_in_use not set to on!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Daily Driver changed unexpectedly!"
    print("  ✓ [Chaos] test_theater_in_use_flips_daily_driver_to_movie_mode PASSED")


def test_yamaha_rest_timeout_fails_gracefully():
    """Verify receiver network drops/timeouts do not crash the Pyscript audio router."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.silicondust.view"

    # Simulate network timeout on the rest_command
    original_call = builtins.rest_command.yamaha_set_center_trim
    def timeout_mock(**kwargs):
        raise TimeoutError("504 Gateway Timeout: Yamaha AVR unreachable")
    builtins.rest_command.yamaha_set_center_trim = timeout_mock

    try:
        theater.route_app_audio_mode()
    except Exception as err:
        assert False, f"FAIL: Network timeout crashed the audio router: {err}"
    finally:
        builtins.rest_command.yamaha_set_center_trim = original_call

    print("  ✓ [Chaos] test_yamaha_rest_timeout_fails_gracefully PASSED")


def test_play_sports_orchestration():
    """Verify play_sports sets 'sports' mode, powers hardware, ducks center, and sets green."""
    setup_clean_environment()
    theater.play_sports()
    mock_task.run_deferred_tasks()

    assert state.get("sensor.theater_mode") == "sports", "FAIL: theater_mode not 'sports'!"
    assert state.get("binary_sensor.theater_in_use") == "on", "FAIL: theater_in_use not 'on'!"
    assert spy.was_called("switch", "turn_on", "switch.projector"), "FAIL: Projector not energized!"
    assert state.get("input_select.basement_lighting_mode") == "Social Mode", "FAIL: Social Mode not engaged!"

    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Sports", "FAIL: Sports DSP not engaged!"
    assert any(
        c["domain"] == "remote" and c["service"] == "turn_on" and
        c["kwargs"].get("activity") in ["com.silicondust.view", "com.silicondust.view/.MainActivity"]
        for c in spy.calls
    ), "FAIL: play_sports did not launch com.silicondust.view via remote.turn_on!"
    print("  ✓ [SportsEngine] test_play_sports_orchestration PASSED")


def test_telemetry_hdmi1_sports_app_resolves_to_sports_mode():
    """Verify launching HDHomeRun on HDMI1 updates theater_mode to 'sports'."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.silicondust.view"

    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") == "sports", "FAIL: HDHomeRun on HDMI1 did not resolve to 'sports'!"
    print("  ✓ [SportsEngine] test_telemetry_hdmi1_sports_app_resolves_to_sports_mode PASSED")


def test_projector_cooldown_aborts_on_sports_active():
    """Verify Optoma thermal cut aborts if user is watching sports."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.03")
    state.set("sensor.theater_mode", "sports")

    interlocks.safe_projector_cooldown()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), \
        "FAIL: Projector cut power while watching sports!"
    print("  ✓ [SportsEngine] test_projector_cooldown_aborts_on_sports_active PASSED")


def test_play_music_cooling_projector_leaves_onn_asleep():
    """Music right after a movie, lamp still cooling (warm, not lit): waking the Onn could wake
    the projector again, so leave it asleep."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.3")
    theater.play_music()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Warm projector mains cut!"
    assert not spy.was_called("media_player", "turn_on", "media_player.onn_pro"), "FAIL: Woke the Onn!"
    assert not any(c["domain"] == "remote" for c in spy.calls), "FAIL: Sent something to the Onn!"
    print("  ✓ [Core] test_play_music_cooling_projector_leaves_onn_asleep PASSED")


def test_unmanaged_exit_receiver_power_off_triggers_safe_teardown():
    """Verify external/unmanaged AVR power-off triggers session_end_house_lights and safe cooldown."""
    setup_clean_environment()
    state.set("media_player.whole_house_spotify", "playing")
    state._attrs.setdefault("media_player.whole_house_spotify", {})["supported_features"] = 1
    state.set("media_player.theater_receiver", "off")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("switch.projector", "on")
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current", "0.40")
    state.set("pyscript.curtain_call_active", "off")

    theater.handle_receiver_power_off()

    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: Curtain call not activated on unmanaged exit!"
    assert state.get("sensor.theater_mode") == "off", "FAIL: Theater mode not set to off!"
    assert state.get("binary_sensor.theater_in_use") == "off", "FAIL: Theater in use not cleared!"
    assert state.get("input_select.basement_theater_mode") == "Off", "FAIL: Theater select not synced to Off!"
    assert spy.was_called("media_player", "media_pause", "media_player.whole_house_spotify"), "FAIL: Spotify not paused!"
    assert spy.was_called("button", "press", "button.batocera_shutdown_2") or spy.was_called("button", "press", "button.batocera_shutdown"), "FAIL: Batocera graceful shutdown not triggered!"
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver_zone_2"), "FAIL: Zone 2 not shut down!"
    print("  ✓ [Teardown] test_unmanaged_exit_receiver_power_off_triggers_safe_teardown PASSED")


def test_onn_power_button_ignored_when_gaming_or_idle():
    """The Onn sleeping in game mode, or with the theater idle, is not a power-button press."""
    _power_button_setup("game")
    theater.onn_power_button_curtain_call(old_value="on")
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: Curtain call ran in game mode!"
    _power_button_setup("movie")
    state.set("binary_sensor.theater_in_use", "off")
    theater.onn_power_button_curtain_call(old_value="on")
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: Curtain call ran with the theater idle!"
    _power_button_setup("movie")
    theater.onn_power_button_curtain_call(old_value="unavailable")
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: An unavailable flicker ran curtain call!"
    print("  ✓ [PowerButton] test_onn_power_button_ignored_when_gaming_or_idle PASSED")


def _adb_spy():
    """Capture ADB shell commands sent through theater._onn_adb_command."""
    from types import SimpleNamespace
    sent = []
    theater.service = SimpleNamespace(call=lambda d, s, **k: sent.append(k.get("command")))
    return sent


def _idle_theater_onn_just_woke():
    setup_clean_environment()
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_receiver", "off")
    state.set("media_player.theater_onn_pro_adb", "idle")
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    state.set("switch.projector", "on")  # standby, mains on
    state.set("sensor.projector_current", "0.02")


def test_onn_power_button_wakes_whole_theater():
    """Power button with someone in the theater: receiver on HDMI1, projector woken over CEC."""
    sent = _adb_spy()
    _idle_theater_onn_just_woke()
    theater.onn_power_button_wake(old_value="off")
    assert state.get("media_player.theater_receiver") == "on", "FAIL: Receiver not woken!"
    assert state.getattr("media_player.theater_receiver", "source") == "HDMI1", "FAIL: Receiver not on HDMI1!"
    assert state.get("binary_sensor.theater_in_use") == "on", "FAIL: Theater not marked in use!"
    mock_task.run_deferred_tasks()
    assert _mains_cycled(), "FAIL: Projector mains not cycled to start it!"
    assert state.get("switch.projector") == "on", "FAIL: Projector mains left off!"
    assert state.get("sensor.theater_mode") == "movie", "FAIL: Power button didn't start movie mode!"
    rx = state.getattr("media_player.theater_receiver") or {}
    assert rx.get("sound_mode") == "Standard", "FAIL: Movie audio not set!"
    launch = spy.last_call_for("remote", "turn_on")
    assert launch and "stremio" in str(launch["kwargs"]), "FAIL: Stremio not opened!"
    theater.__dict__.pop("service", None)
    print("  ✓ [PowerButton] test_onn_power_button_wakes_whole_theater PASSED")


def test_onn_power_button_wake_backs_off():
    """No wake for an app-button mode already starting, nobody present, curtain call, or a flicker."""
    cases = [
        ("app button", lambda: state.set("binary_sensor.theater_in_use", "on"), "off"),
        ("receiver already on", lambda: state.set("media_player.theater_receiver", "on"), "off"),
        ("nobody present", lambda: state.set("binary_sensor.theater_mmwave_sensor", "off"), "off"),
        ("session end running", lambda: setattr(theater, "_session_ending", True), "off"),
        ("Onn went back to sleep", lambda: state.set("media_player.onn_pro", "off"), "off"),
        ("unavailable flicker", lambda: None, "unavailable"),
    ]
    for name, tweak, old in cases:
        sent = _adb_spy()
        _idle_theater_onn_just_woke()
        tweak()
        rx_before = state.get("media_player.theater_receiver")
        theater.onn_power_button_wake(old_value=old)
        assert not spy.was_called("media_player", "turn_on", "media_player.theater_receiver"), f"FAIL: woke receiver ({name})!"
        assert state.get("media_player.theater_receiver") == rx_before, f"FAIL: receiver changed ({name})!"
        mock_task.run_deferred_tasks()
        assert not spy.was_called("switch", "turn_off", "switch.projector"), f"FAIL: mains cycled ({name})!"
        theater._session_ending = False
    theater.__dict__.pop("service", None)
    print("  ✓ [PowerButton] test_onn_power_button_wake_backs_off PASSED")


def _mains_cycled():
    """switch.projector went off, then on again."""
    seq = [c["service"] for c in spy.calls if c["domain"] == "switch" and c["kwargs"].get("entity_id") == "switch.projector"]
    return "turn_off" in seq and "turn_on" in seq[seq.index("turn_off"):]


def test_modes_wake_cold_projector_except_music():
    """Movie/game/sports start a cold projector by cycling mains; music never does."""
    for svc in ["play_movie", "play_game", "play_sports"]:
        _idle_theater_onn_just_woke()
        state.set("sensor.tuner0", "none")
        state.set("sensor.tuner1", "none")
        getattr(theater, svc)()
        mock_task.run_deferred_tasks()
        assert _mains_cycled(), f"FAIL: {svc} didn't start the projector!"
        assert state.get("switch.projector") == "on", f"FAIL: {svc} left projector mains off!"

    _idle_theater_onn_just_woke()
    theater.play_music()
    mock_task.run_deferred_tasks()
    assert state.get("switch.projector") == "off", "FAIL: Music didn't keep a cold projector off!"
    assert not spy.was_called("switch", "turn_on", "switch.projector"), "FAIL: Music powered the projector!"

    # Mains already off (after music): just switch on, no extra cycle
    _idle_theater_onn_just_woke()
    state.set("switch.projector", "off")
    theater.play_movie()
    mock_task.run_deferred_tasks()
    assert state.get("switch.projector") == "on", "FAIL: Mains not switched on!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Cut mains that were already off!"
    print("  ✓ [PowerButton] test_modes_wake_cold_projector_except_music PASSED")


def test_projector_wake_never_cuts_a_warm_lamp():
    """Lit: nothing. Cooling: wait, cycle only once cold. Unavailable sensor: never cut."""
    _idle_theater_onn_just_woke()
    state.set("sensor.projector_current", "1.20")
    theater.play_movie()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Cut mains on a lit lamp!"

    _idle_theater_onn_just_woke()
    state.set("sensor.projector_current", "0.30")  # fans still cooling
    reads = {"n": 0}
    def cool_down(seconds):
        reads["n"] += 1
        if reads["n"] >= 2:
            state.set("sensor.projector_current", "0.02")
    mock_task.sleep_hook = cool_down
    theater.play_movie()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Cut mains while cooling!"
    mock_task.run_deferred_tasks()
    mock_task.sleep_hook = None
    assert _mains_cycled(), "FAIL: Didn't start the projector once it cooled!"

    _idle_theater_onn_just_woke()
    state.set("sensor.projector_current", "unavailable")
    theater.play_movie()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Cut mains with no current reading!"
    print("  ✓ [PowerButton] test_projector_wake_never_cuts_a_warm_lamp PASSED")


def test_projector_wake_stops_when_session_changes():
    """Switching to music or ending the session mid-cycle leaves mains off."""
    _idle_theater_onn_just_woke()
    theater.play_movie()
    def go_music(seconds):
        if seconds == theater.PROJECTOR_MAINS_OFF_S:
            state.set("sensor.theater_mode", "music")
    mock_task.sleep_hook = go_music
    mock_task.run_deferred_tasks()
    mock_task.sleep_hook = None
    assert state.get("switch.projector") == "off", "FAIL: Mains back on after switching to music!"
    print("  ✓ [PowerButton] test_projector_wake_stops_when_session_changes PASSED")


def test_power_button_works_during_house_lights_window():
    """Curtain call's 10-min house-lights flag must not block the next power-button press."""
    _idle_theater_onn_just_woke()
    state.set("pyscript.curtain_call_active", "on")
    theater.onn_power_button_wake(old_value="off")
    assert state.get("binary_sensor.theater_in_use") == "on", "FAIL: Power button blocked after curtain call!"
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: House-lights window not ended!"
    print("  ✓ [PowerButton] test_power_button_works_during_house_lights_window PASSED")


def test_youtube_press_from_off_keeps_youtube():
    """A YouTube press wakes the Onn into YouTube: theater starts, Stremio is not opened over it."""
    _idle_theater_onn_just_woke()
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.google.android.youtube.tv"
    theater.onn_power_button_wake(old_value="off")
    assert state.get("media_player.theater_receiver") == "on", "FAIL: Theater not started!"
    launches = [c for c in spy.calls if c["domain"] == "remote" and c["service"] == "turn_on" and "stremio" in str(c["kwargs"])]
    assert not launches, "FAIL: Stremio opened over YouTube!"
    print("  ✓ [PowerButton] test_youtube_press_from_off_keeps_youtube PASSED")


def test_onn_sleeps_with_sleep_key_only():
    """media_player.turn_off sends POWER (a toggle) and re-woke the Onn right after SLEEP.
    Session end, movie or game, must only send SLEEP."""
    for mode in ["movie", "game"]:
        _power_button_setup(mode)
        state.set("media_player.onn_pro", "on")
        theater.session_end_house_lights()
        assert spy.was_called("remote", "send_command", "remote.onn_pro"), f"FAIL: no SLEEP ({mode})!"
        assert not spy.was_called("media_player", "turn_off", "media_player.onn_pro"), f"FAIL: POWER toggle sent ({mode})!"
    print("  ✓ [PowerButton] test_onn_sleeps_with_sleep_key_only PASSED")


def test_session_end_waits_for_projector_before_dropping_receiver():
    """The receiver stays up until the projector acts on CEC standby; no retry needed."""
    _power_button_setup("movie")
    state.set("media_player.onn_pro", "on")
    state.set("sensor.projector_current", "2.3")
    sleeps = []
    def hook(secs):
        sleeps.append(secs)
        if len(sleeps) == 4:
            # The lamp only goes out after several seconds, and only if the receiver is still on HDMI.
            assert not spy.was_called("media_player", "select_source", "media_player.theater_receiver"), \
                "FAIL: Receiver dropped to AUDIO1 before the projector went dark!"
            state.set("sensor.projector_current", "0.04")
    mock_task.sleep_hook = hook
    theater.session_end_house_lights()
    mock_task.sleep_hook = None
    assert not spy.was_called("media_player", "turn_on", "media_player.onn_pro"), "FAIL: Woke the Onn though standby took!"
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), "FAIL: Receiver not turned off!"
    print("  ✓ [PowerButton] test_session_end_waits_for_projector_before_dropping_receiver PASSED")


def test_session_end_resends_standby_once_when_lamp_stays_lit():
    """Lamp still lit after the wait: wake the Onn once and resend standby. Never cut mains."""
    _power_button_setup("movie")
    state.set("media_player.onn_pro", "on")
    state.set("sensor.projector_current", "2.3")
    theater.session_end_house_lights()
    wakes = [c for c in spy.calls if c["domain"] == "media_player" and c["service"] == "turn_on"
             and c["kwargs"].get("entity_id") == "media_player.onn_pro"]
    assert len(wakes) == 1, f"FAIL: Expected one Onn wake, got {len(wakes)}!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Session end cut projector mains!"
    print("  ✓ [PowerButton] test_session_end_resends_standby_once_when_lamp_stays_lit PASSED")


def test_session_end_gaming_leaves_onn_alone_when_lamp_goes_dark():
    """Exiting game mode with the lamp already out: no Onn wake, no HOME, no HDMI1."""
    _power_button_setup("game")
    state._attrs["media_player.theater_receiver"]["source"] = "HDMI2"
    state.set("sensor.projector_current", "0.1")
    theater.session_end_house_lights()
    assert not spy.was_called("media_player", "turn_on", "media_player.onn_pro"), "FAIL: Woke the Onn after gaming!"
    hdmi1 = [c for c in spy.calls if c["service"] == "select_source" and c["kwargs"].get("source") == "HDMI1"]
    assert not hdmi1, "FAIL: Switched to HDMI1 with the lamp already out!"
    homes = [c for c in spy.calls if c["service"] == "send_command" and c["kwargs"].get("command") == "HOME"]
    assert not homes, "FAIL: Sent HOME when exiting gaming!"
    print("  ✓ [PowerButton] test_session_end_gaming_leaves_onn_alone_when_lamp_goes_dark PASSED")


def test_session_end_gaming_retries_standby_on_hdmi1_when_lamp_stays_lit():
    """Exiting game mode with the lamp still lit (2026-12-02): receiver to HDMI1, then one
    Onn wake and SLEEP, like a movie. Never cut mains, never send HOME."""
    _power_button_setup("game")
    state._attrs["media_player.theater_receiver"]["source"] = "HDMI2"
    state.set("media_player.onn_pro", "on")
    state.set("sensor.projector_current", "2.3")
    theater.session_end_house_lights()
    order = [i for i, c in enumerate(spy.calls)
             if (c["service"] == "select_source" and c["kwargs"].get("source") == "HDMI1")
             or (c["service"] == "turn_on" and c["kwargs"].get("entity_id") == "media_player.onn_pro")]
    assert len(order) == 2, f"FAIL: Expected one HDMI1 switch and one Onn wake, got {len(order)} calls!"
    assert spy.calls[order[0]]["service"] == "select_source", "FAIL: Woke the Onn before moving to HDMI1!"
    homes = [c for c in spy.calls if c["service"] == "send_command" and c["kwargs"].get("command") == "HOME"]
    assert not homes, "FAIL: Sent HOME when exiting gaming!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Session end cut projector mains!"
    print("  ✓ [PowerButton] test_session_end_gaming_retries_standby_on_hdmi1_when_lamp_stays_lit PASSED")


def test_stale_batocera_state_ignored_when_relay_off():
    """batocera_state stuck on 'idle' after power-off doesn't count as Batocera on."""
    setup_clean_environment()
    state.set("switch.batocera", "off")
    state.set("sensor.batocera_state", "idle")
    state.set("sensor.batocera_current", "0.0")
    assert not theater.is_batocera_on(), "FAIL: Stale state counted with the relay off!"
    assert not interlocks.is_batocera_on(), "FAIL: Interlocks counted stale state with the relay off!"
    state.set("sensor.batocera_current", "unavailable")
    assert not theater.is_batocera_on(), "FAIL: Stale state counted with the relay off and no current!"
    state.set("switch.batocera", "unavailable")
    assert theater.is_batocera_on(), "FAIL: State ignored while the plug is unavailable!"
    assert interlocks.is_batocera_on(), "FAIL: Interlocks ignored state while the plug is unavailable!"
    print("  ✓ [Batocera] test_stale_batocera_state_ignored_when_relay_off PASSED")


def test_batocera_on_follows_draw_with_relay_always_on():
    """The NUC's relay stays on, so its draw decides: ~0.03A off (Wake-on-LAN standby), 0.1A+ running."""
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_state", "idle")  # stale after shutdown
    state.set("sensor.batocera_current", "0.032")
    assert not theater.is_batocera_on(), "FAIL: NUC in standby counted as on!"
    assert not interlocks.is_batocera_on(), "FAIL: Interlocks counted the NUC in standby as on!"
    assert not theater._gaming_on_hdmi2("movie"), "FAIL: Movie session treated as gaming with the NUC off!"
    state.set("sensor.batocera_current", "0.114")
    assert theater.is_batocera_on() and interlocks.is_batocera_on(), "FAIL: Running NUC not counted as on!"
    print("  ✓ [Batocera] test_batocera_on_follows_draw_with_relay_always_on PASSED")


def test_play_game_wakes_batocera_over_lan():
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.032")  # off, plugged in here
    theater.play_game()
    assert spy.was_called("wake_on_lan", "send_magic_packet"), "FAIL: No Wake-on-LAN packet for the NUC!"
    assert not spy.was_called("switch", "turn_on", "switch.batocera"), "FAIL: Relay toggled although it was on!"
    print("  ✓ [Batocera] test_play_game_wakes_batocera_over_lan PASSED")


def test_nuc_automation_off_leaves_nuc_alone():
    """With the Theater NUC Automation switch off (the karaoke MacBook is on HDMI2), nothing
    touches the NUC or its plug, and the game button gives HDMI2 in Straight."""
    def _running_nuc():
        setup_clean_environment()
        state.set("input_boolean.theater_nuc_automation", "off")
        state.set("switch.batocera", "on")
        state.set("sensor.batocera_current", "0.15")

    def _shutdown_sent():
        return (spy.was_called("button", "press", "button.batocera_shutdown_2")
                or spy.was_called("button", "press", "button.batocera_shutdown"))

    # Karaoke night: the Onn's power button starts movie mode, then the game button
    setup_clean_environment()
    state.set("input_boolean.theater_nuc_automation", "off")
    state.set("sensor.batocera_current", "0.032")
    state._attrs.setdefault("media_player.theater_receiver", {})["sound_mode_list"] = [
        "Standard", "Surround Decoder", "Straight"]
    theater.play_movie()
    theater.play_game()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("wake_on_lan", "send_magic_packet"), "FAIL: Woke the NUC!"
    assert not spy.was_called("switch", "turn_on", "switch.batocera"), "FAIL: Turned on the NUC's plug!"
    source = spy.last_call_for("media_player", "select_source")
    assert source and source["kwargs"].get("source") == "HDMI2", "FAIL: Game button didn't end on HDMI2!"
    sound = spy.last_call_for("media_player", "select_sound_mode")
    assert sound and sound["kwargs"].get("sound_mode") == "Straight", f"FAIL: Expected Straight, got {sound}!"

    setup_clean_environment()
    state.set("input_boolean.theater_nuc_automation", "off")
    theater.play_pc_game()
    assert not spy.was_called("switch", "turn_on"), "FAIL: PC streaming started without the NUC!"

    _running_nuc()
    theater.play_movie()
    mock_task.run_deferred_tasks()
    assert not _shutdown_sent(), "FAIL: Movie mode shut the NUC down!"

    _running_nuc()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI2"
    state.set("sensor.theater_mode", "game")
    theater.session_end_house_lights()
    mock_task.run_deferred_tasks()
    assert not _shutdown_sent(), "FAIL: Session end shut the NUC down!"
    assert state.get("sensor.theater_mode") == "off", "FAIL: Session end did not finish!"

    _running_nuc()
    state.set("sensor.batocera_state", "playing")
    theater.configure_batocera_audio()
    assert not spy.was_called("media_player", "select_sound_mode"), "FAIL: Sound mode changed!"

    # Switched back on: normal again
    setup_clean_environment()
    state.set("input_boolean.theater_nuc_automation", "on")
    state.set("sensor.batocera_current", "0.032")
    theater.play_game()
    assert spy.was_called("wake_on_lan", "send_magic_packet"), "FAIL: NUC not woken with the switch on!"
    print("  ✓ [Batocera] test_nuc_automation_off_leaves_nuc_alone PASSED")


def test_batocera_away_in_office_is_ignored():
    """The NUC sometimes runs in the office with its plug left in the theater (draw ~0A):
    no Wake-on-LAN from the theater, and its games don't drive theater mode or sound."""
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.0")
    theater.play_game()
    assert not spy.was_called("wake_on_lan", "send_magic_packet"), "FAIL: Woke the NUC in the office!"

    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.0")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_system", "nes")
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "AUDIO1"
    theater.configure_batocera_audio()
    assert not spy.was_called("media_player", "select_sound_mode"), "FAIL: Office game changed the theater sound!"
    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") != "game", "FAIL: Office game put the theater in game mode!"
    print("  ✓ [Batocera] test_batocera_away_in_office_is_ignored PASSED")


def test_cross_mode_session_teardown_game_to_movie():
    """Verify switching from Game to Movie initiates Batocera shutdown and wipes game state."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current", "0.40")

    theater.play_movie()

    assert spy.was_called("button", "press", "button.batocera_shutdown_2") or spy.was_called("button", "press", "button.batocera_shutdown"), "FAIL: Batocera shutdown not triggered when switching to movie!"
    assert state.get("sensor.theater_mode") == "movie", "FAIL: Mode not set to movie!"
    assert state.get("input_select.basement_theater_mode") == "Movie", "FAIL: Theater select not synced to Movie!"
    print("  ✓ [Teardown] test_cross_mode_session_teardown_game_to_movie PASSED")


def test_cross_mode_session_teardown_music_and_sports():
    """Verify switching modes pauses Spotify and releases HDHomeRun tuner."""
    setup_clean_environment()
    # 1. Music to Movie pauses Spotify
    state.set("media_player.whole_house_spotify", "playing")
    state._attrs.setdefault("media_player.whole_house_spotify", {})["supported_features"] = 1
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "music")
    theater.play_movie()
    assert spy.was_called("media_player", "media_pause", "media_player.whole_house_spotify"), "FAIL: Spotify Connect not paused!"

    # 2. Sports to Game sends HOME to release ATSC tuner
    spy.clear()
    state.set("sensor.theater_mode", "sports")
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("pyscript.basement_social_source", "sports")
    theater.play_game()
    assert spy.was_called("remote", "send_command", "remote.onn_pro"), "FAIL: Onn remote command not blasted!"
    home_call = spy.last_call_for("remote", "send_command")
    assert home_call and home_call["kwargs"].get("command") == "HOME", "FAIL: HOME command not sent to release tuner!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Sports Social not released when leaving sports!"
    print("  ✓ [Teardown] test_cross_mode_session_teardown_music_and_sports PASSED")


def test_game_holds_receiver_on_hdmi2():
    """Remote press wakes the Onn; CEC pulls the receiver to HDMI1 a few seconds later.
    The game guard must switch it back, and must not fight a session end."""
    setup_clean_environment()
    theater.play_game()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state.set("switch.batocera", "on")
    spy.clear()
    mock_task.run_deferred_tasks()
    calls = [c for c in spy.calls if c["service"] == "select_source"]
    assert calls and calls[-1]["kwargs"].get("source") == "HDMI2", "FAIL: guard didn't restore HDMI2!"

    # Session end cancels the guard
    mock_task.clear()
    theater.play_game()
    theater._session_seq += 1
    spy.clear()
    mock_task.run_deferred_tasks()
    assert not any(c["service"] == "select_source" for c in spy.calls), "FAIL: guard ran after session ended!"
    mock_task.clear()
    print("  ✓ [Game] test_game_holds_receiver_on_hdmi2 PASSED")


def test_pc_on_without_stream_does_not_claim_moonlight():
    """Gaming PC on but nothing streaming: poster must not say Moonlight."""
    setup_clean_environment()
    state.set("switch.gaming_pc", "on")
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.40")
    state.set("sensor.batocera_state", "idle")
    state.set("sensor.batocera_current_game", "")
    state.set("sensor.theater_mode", "game")
    theater.update_game_poster()
    sub = (state.getattr("sensor.theater_current_poster") or {}).get("subtitle", "")
    assert sub and "Moonlight" not in sub, f"FAIL: idle PC shown as Moonlight: {sub}"

    # Moonlight running on Batocera reads as a stream
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current_game", "Desktop")
    state.set("sensor.batocera_system", "moonlight")
    theater.update_game_poster()
    sub = (state.getattr("sensor.theater_current_poster") or {}).get("subtitle", "")
    assert "Moonlight" in sub, f"FAIL: Batocera Moonlight stream not labeled: {sub}"
    print("  ✓ [Game] test_pc_on_without_stream_does_not_claim_moonlight PASSED")


def test_bidirectional_theater_select_sync():
    """Verify input_select and sensor.theater_mode two-way synchronization."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "off")
    state.set("input_select.basement_theater_mode", "Off")

    # User picks Movie from UI
    theater.on_theater_select_changed(value="Movie", old_value="Off")
    assert state.get("sensor.theater_mode") == "movie", "FAIL: UI select didn't engage movie mode!"
    assert state.get("input_select.basement_theater_mode") == "Movie", "FAIL: input_select didn't sync!"

    # User picks Off from UI
    theater.on_theater_select_changed(value="Off", old_value="Movie")
    assert state.get("sensor.theater_mode") == "off", "FAIL: UI Off didn't engage session end!"
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: Curtain call not engaged by Off select!"
    print("  ✓ [TwoWaySync] test_bidirectional_theater_select_sync PASSED")


def test_unified_media_transport_routing():
    """Verify that unified transport controls dynamically route between whole_house_spotify and onn_pro."""
    setup_clean_environment()

    # Scenario A: Theater in Music Mode -> Route to whole_house_spotify
    state.set("sensor.theater_mode", "music")

    spy.clear()
    basement.theater_media_play_pause()
    assert spy.was_called("media_player", "media_play_pause", "media_player.whole_house_spotify"), \
        "FAIL: Music play_pause did not target whole_house_spotify!"

    spy.clear()
    basement.theater_media_next()
    assert spy.was_called("media_player", "media_next_track", "media_player.whole_house_spotify"), \
        "FAIL: Music next_track did not target whole_house_spotify!"

    spy.clear()
    basement.theater_media_previous()
    assert spy.was_called("media_player", "media_previous_track", "media_player.whole_house_spotify"), \
        "FAIL: Music previous_track did not target whole_house_spotify!"

    # Scenario B: Theater in Movie Mode -> Route to media_player.onn_pro
    state.set("sensor.theater_mode", "movie")

    spy.clear()
    basement.theater_media_play_pause()
    assert spy.was_called("media_player", "media_play_pause", "media_player.onn_pro"), \
        "FAIL: Movie play_pause did not target onn_pro!"

    spy.clear()
    basement.theater_media_next()
    assert spy.was_called("media_player", "media_next_track", "media_player.onn_pro"), \
        "FAIL: Movie next_track did not target onn_pro!"

    spy.clear()
    basement.theater_media_previous()
    assert spy.was_called("media_player", "media_previous_track", "media_player.onn_pro"), \
        "FAIL: Movie previous_track did not target onn_pro!"

    print("  ✓ [TransportRouter] test_unified_media_transport_routing PASSED (Spotify vs Onn routing verified)")


def test_batocera_shutdown_failure_is_reported():
    """If Batocera can't be told to shut down, say so; never cut its relay."""
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.40")
    original = builtins.button
    builtins.button = _FailingDomain("button")
    try:
        spy.clear()
        interlocks.shutdown_batocera()
    finally:
        builtins.button = original
    assert spy.was_called("persistent_notification", "create"), "FAIL: Failed Batocera shutdown not reported!"
    assert not spy.was_called("switch", "turn_off", "switch.batocera"), "FAIL: Relay cut on a running Batocera!"
    print("  ✓ [Interlocks] test_batocera_shutdown_failure_is_reported PASSED")


def _fake_hdhomerun(accept=True):
    """Stands in for the HDHomeRun control socket; records (name, value) sets."""
    sets = []
    def fake(host, name, value=None, timeout=3.0):
        sets.append((name, value))
        return value if accept else None
    fake.test_fake = True
    theater._hdhr_control = fake
    return sets


def test_hdhomerun_tuner_contention_and_preemption():
    """Verify that when both ATSC physical tuners are locked, theater kickoff preempts remote stream to guarantee broadcast."""
    original = theater._hdhr_control
    try:
        # Case A: 1 tuner idle, 1 busy -> No preemption needed
        setup_clean_environment()
        sets = _fake_hdhomerun()
        state.set("sensor.tuner0", "NBC 10.1")
        state.set("sensor.tuner1", "idle")
        spy.clear()
        theater.play_sports()
        assert not sets, f"FAIL: Tuner released when a tuner was still free: {sets}"
        assert state.get("sensor.theater_mode") == "sports"

        # Case B: Both tuners busy with remote streams -> force-release tuner 1
        setup_clean_environment()
        sets = _fake_hdhomerun()
        state.set("sensor.tuner0", "NBC 10.1")
        state.set("sensor.tuner1", "FOX 29.1")
        spy.clear()
        theater.play_sports()
        assert sets == [("/tuner1/lockkey", "force"), ("/tuner1/channel", "none")], f"FAIL: Wrong release sequence: {sets}"
        notify_call = spy.last_call_for("notify", "ntfy")
        assert notify_call and "Evicted" in notify_call["kwargs"].get("message", ""), "FAIL: Preemption success alert missing!"
        assert state.get("sensor.theater_mode") == "sports"

        # Case C: Device refuses -> alert says it failed instead of claiming success
        setup_clean_environment()
        _fake_hdhomerun(accept=False)
        state.set("sensor.tuner0", "NBC 10.1")
        state.set("sensor.tuner1", "FOX 29.1")
        spy.clear()
        assert theater.preempt_tuner_for_theater(target_tuner="1") is False
        notify_call = spy.last_call_for("notify", "ntfy")
        assert "failed" in notify_call["kwargs"].get("message", ""), "FAIL: Failed preemption reported as success!"
    finally:
        theater._hdhr_control = original

    print("  ✓ [TunerPreemption] test_hdhomerun_tuner_contention_and_preemption PASSED (force-release, success & failure alerts)")


def test_play_music_hot_projector_opens_spotify_only():
    """Music with the projector on (2026-10-23): open Spotify on the Onn and nothing else.
    Sleeping the Onn took the receiver down over CEC and ended the session."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "2.3")
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_receiver", "on")

    theater.play_music()
    mock_task.run_deferred_tasks()

    assert state.get("sensor.theater_mode") == "music", "FAIL: Mode not music!"
    assert state.get("pyscript.curtain_call_active") != "on", "FAIL: Music ended the session!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Hot projector mains cut!"
    assert not spy.was_called("media_player", "turn_off", "media_player.onn_pro"), "FAIL: Onn put to sleep!"
    assert not any(c["domain"] == "remote" and c["kwargs"].get("command") == "SLEEP" for c in spy.calls), \
        "FAIL: SLEEP sent to the Onn!"
    spotify_launch = [c for c in spy.calls if c["domain"] == "remote" and c["service"] == "turn_on"
                      and "spotify" in str(c["kwargs"].get("activity", "")).lower()]
    assert spotify_launch, "FAIL: Spotify was not opened on the Onn!"
    print("  ✓ [Core] test_play_music_hot_projector_opens_spotify_only PASSED")


def test_play_music_cold_projector_stays_off_no_onn_app():
    """Music with the projector off: keep it off and leave the Onn alone (phone streams to the AVR)."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.02")

    theater.play_music()
    mock_task.run_deferred_tasks()

    assert spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Cold projector mains left on!"
    assert not spy.was_called("media_player", "turn_on", "media_player.onn_pro"), "FAIL: Woke the Onn!"
    assert not any(c["domain"] == "remote" for c in spy.calls), "FAIL: Sent something to the Onn!"
    assert spy.was_called("media_player", "turn_on", "media_player.theater_receiver"), "FAIL: Receiver not on!"
    print("  ✓ [Core] test_play_music_cold_projector_stays_off_no_onn_app PASSED")


def test_onn_launch_falls_back_to_adb_when_remote_down():
    # Normal path: the Android TV Remote launches the app and ADB stays quiet.
    from types import SimpleNamespace
    adb_calls = []
    theater.service = SimpleNamespace(call=lambda *a, **k: adb_calls.append((a, k)))
    try:
        setup_clean_environment()
        state.set("remote.onn_pro", "on")
        state.set("media_player.theater_onn_pro_adb", "off")
        theater.launch_onn_app("com.netflix.ninja")
        assert spy.was_called("remote", "turn_on", "remote.onn_pro"), "FAIL: remote launch not sent!"
        assert not adb_calls, "FAIL: ADB fired while the remote integration was up!"

        # Remote integration offline: one ADB launch to the ADB entity, no remote calls.
        setup_clean_environment()
        state.set("remote.onn_pro", "unavailable")
        state.set("media_player.theater_onn_pro_adb", "off")
        theater.launch_onn_app("com.netflix.ninja")
        assert not spy.was_called("remote", "turn_on", "remote.onn_pro"), "FAIL: remote called while unavailable!"
        assert len(adb_calls) == 1, f"FAIL: expected one ADB launch, got {adb_calls}"
        (domain, svc), kw = adb_calls[0]
        assert (domain, svc) == ("androidtv", "adb_command")
        assert kw["entity_id"] == "media_player.theater_onn_pro_adb"
        assert "monkey -p com.netflix.ninja" in kw["command"]

        # Both integrations down: nothing is sent.
        adb_calls.clear()
        state.set("media_player.theater_onn_pro_adb", "unavailable")
        theater.launch_onn_app("com.netflix.ninja")
        assert not adb_calls, "FAIL: ADB command sent to an unavailable entity!"
    finally:
        del theater.service
    print("  ✓ [Core] test_onn_launch_falls_back_to_adb_when_remote_down PASSED")


def test_cooldown_in_music_mode_never_sleeps_onn():
    """The cooldown's lamp re-check must not sleep the Onn while it is playing the music."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "1.2")
    state.set("sensor.theater_mode", "music")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_receiver", "on")

    interlocks.safe_projector_cooldown()
    assert not spy.was_called("media_player", "turn_off", "media_player.onn_pro"), "FAIL: Cooldown slept the Onn mid-music!"
    assert not spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), "FAIL: Cooldown dropped the receiver!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Mains cut with lamp still lit!"
    print("  ✓ [Thermal] test_cooldown_in_music_mode_never_sleeps_onn PASSED")


def test_interlocks_file_stands_alone():
    """interlocks.py must not use theater.py, and theater.py must not open the
    Batocera relay or run the projector cooldown itself."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "pyscript", "interlocks.py"), encoding="utf-8") as f:
        interlocks_src = f.read()
    with open(os.path.join(here, "..", "pyscript", "theater.py"), encoding="utf-8") as f:
        theater_src = f.read()
    assert not re.search(r"^\s*(import|from)\s+theater", interlocks_src, re.M), "FAIL: interlocks.py imports theater!"
    interlocks_code = "\n".join(line.split("#")[0] for line in interlocks_src.splitlines())
    assert not re.search(r"\btheater\.(?!py\b)[A-Za-z_]+\s*\(", interlocks_code), "FAIL: interlocks.py calls into theater!"
    assert "turn_off(entity_id=BATOCERA_SWITCH" not in theater_src, "FAIL: theater.py opens the Batocera relay!"
    assert "_projector_cooldown_body" not in theater_src, "FAIL: cooldown loop is back in theater.py!"
    assert 'task.unique("projector_cooldown_worker")' not in theater_src, \
        "FAIL: theater.py uses task.unique for the cooldown (names are per file; it can't reach interlocks.py)!"
    print("  ✓ [Interlocks] test_interlocks_file_stands_alone PASSED")


def test_session_end_leaves_projector_in_standby():
    """Session end leaves projector mains on (standby, so CEC can wake it) and starts no cooldown."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.03")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.theater_receiver", "on")

    theater.session_end_house_lights()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("pyscript", "safe_projector_cooldown"), "FAIL: Session end started a cooldown!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Session end cut projector mains!"
    assert state.get("sensor.theater_mode") == "off", "FAIL: Session did not end!"
    print("  ✓ [Interlocks] test_session_end_leaves_projector_in_standby PASSED")


def _stray_wake_setup(onn="on"):
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "2.4")
    state.set("binary_sensor.theater_in_use", "off")
    state.set("media_player.theater_receiver", "off")
    state.set("media_player.onn_pro", onn)


def _sleep_commands():
    return [c for c in spy.calls if c["domain"] == "remote" and c["kwargs"].get("command") == "SLEEP"]


def test_stray_wake_guard_sends_standby_once_lamp_goes_out():
    """Lamp lit with the theater idle and the Onn awake: CEC standby, never a mains cut."""
    _stray_wake_setup()
    mock_task.sleep_hook = lambda secs: state.set("sensor.projector_current", "0.04")
    interlocks.projector_stray_wake_guard()
    assert len(_sleep_commands()) == 1, "FAIL: Expected exactly one CEC standby!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Guard cut projector mains!"
    assert spy.was_called("persistent_notification", "create"), "FAIL: No notification about the stray wake!"
    print("  ✓ [Interlocks] test_stray_wake_guard_sends_standby_once_lamp_goes_out PASSED")


def test_stray_wake_guard_retries_then_warns():
    """If standby doesn't take, retry once, then warn and leave mains on."""
    _stray_wake_setup()
    mock_task.sleep_hook = lambda secs: state.set("media_player.onn_pro", "on")  # keeps waking
    interlocks.projector_stray_wake_guard()
    assert len(_sleep_commands()) == 2, "FAIL: Expected two CEC standby tries!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Guard cut hot projector mains!"
    msg = spy.last_call_for("persistent_notification", "create")["kwargs"]["message"]
    assert "didn't turn it off" in msg, "FAIL: Wrong notification when standby failed!"
    print("  ✓ [Interlocks] test_stray_wake_guard_retries_then_warns PASSED")


def test_stray_wake_guard_ignores_sessions_and_onn_off():
    """In use: do nothing. Onn off (woken some other way, someone may be there): only notify."""
    _stray_wake_setup()
    state.set("binary_sensor.theater_in_use", "on")
    interlocks.projector_stray_wake_guard()
    assert not _sleep_commands() and not spy.was_called("persistent_notification", "create"), \
        "FAIL: Guard acted during a session!"

    _stray_wake_setup(onn="off")
    interlocks.projector_stray_wake_guard()
    assert not _sleep_commands(), "FAIL: Guard slept the Onn when it wasn't the source!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Guard cut projector mains!"
    assert spy.was_called("persistent_notification", "create"), "FAIL: No warning for a lamp it can't turn off!"
    print("  ✓ [Interlocks] test_stray_wake_guard_ignores_sessions_and_onn_off PASSED")


def test_new_session_cancels_cooldown_but_music_keeps_it():
    """play_movie cancels a running cooldown via the interlocks service; play_music leaves it running."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "1.5")
    theater.play_movie()
    assert spy.was_called("pyscript", "cancel_projector_cooldown"), "FAIL: play_movie did not cancel the cooldown!"

    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "1.5")
    theater.play_music()
    assert not spy.was_called("pyscript", "cancel_projector_cooldown"), "FAIL: play_music cancelled the cooldown!"
    print("  ✓ [Interlocks] test_new_session_cancels_cooldown_but_music_keeps_it PASSED")


def test_theater_survives_missing_interlocks():
    """If interlocks.py isn't loaded the wrappers log and carry on, and nothing cuts mains."""
    setup_clean_environment()
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.03")
    state.set("switch.batocera", "on")
    saved = {n: builtins.pyscript.__dict__.pop(n) for n in
             ("safe_projector_cooldown", "cancel_projector_cooldown", "shutdown_batocera")}

    def _missing(**kwargs):
        raise NameError("service not found")
    try:
        for n in saved:
            setattr(builtins.pyscript, n, _missing)
        theater.play_movie()
        theater.session_end_house_lights()
        mock_task.run_deferred_tasks()
    finally:
        for n, f in saved.items():
            setattr(builtins.pyscript, n, f)
    assert state.get("sensor.theater_mode") == "off", "FAIL: Session end did not finish!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: Mains cut without the interlock!"
    print("  ✓ [Interlocks] test_theater_survives_missing_interlocks PASSED")


def test_pc_discord_window_does_not_black_out_game_mode():
    """Discord in the PC foreground is not a game: game mode keeps the glow, not a blackout."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "off")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("sensor.gaming_pc_active_game", "Discord")
    state.set("sensor.theater_current_boxart", "x", {"state": "idle"})

    basement.theater_lighting_sync()
    glow = spy.last_call_for("light", "turn_on")
    assert glow and glow["kwargs"].get("entity_id") == "light.theater_dimmer", "FAIL: Discord blacked out the room!"
    print("  ✓ [Lighting] test_pc_discord_window_does_not_black_out_game_mode PASSED")


def test_pc_desktop_does_not_force_game_mode_over_bluetooth():
    """PC on the desktop (template reports "Idle / Desktop") must not turn Bluetooth music into game mode."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "Bluetooth"
    state.set("switch.gaming_pc", "on")
    state.set("sensor.gaming_pc_active_game", "Idle / Desktop")
    assert not theater.is_pc_game_playing(), "FAIL: Idle / Desktop counted as a PC game!"
    theater.update_theater_mode()
    assert state.get("sensor.theater_mode") == "music", f"FAIL: expected music, got '{state.get('sensor.theater_mode')}'!"
    print("  ✓ [PC Gaming] test_pc_desktop_does_not_force_game_mode_over_bluetooth PASSED")


def _end_session_then_press_movie(lamp_out_at):
    """End a movie, then press Movie 6 s into the wait for the lamp. The lamp goes out
    lamp_out_at seconds in (None: it ignores standby). Returns once everything has run."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state.set("media_player.onn_pro", "on")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "1.9")
    theater._projector_mains_on_at = -1e9  # it has been on for a long time
    clock = {"s": 0.0, "pressed": False}

    def hook(seconds):
        clock["s"] += seconds
        if lamp_out_at is not None and clock["s"] >= lamp_out_at + 60:
            state.set("sensor.projector_current", "0.01")  # cooled down
        elif lamp_out_at is not None and clock["s"] >= lamp_out_at:
            state.set("sensor.projector_current", "0.3")   # lamp out, fans cooling it
        if clock["s"] >= 6 and not clock["pressed"]:
            clock["pressed"] = True
            spy.clear()
            theater.play_movie()
            mock_task.run_deferred_tasks()  # the projector wake starts while the lamp still reads lit

    mock_task.sleep_hook = hook
    try:
        theater.session_end_house_lights()
        mock_task.run_deferred_tasks()
    finally:
        mock_task.sleep_hook = None
        theater._projector_mains_on_at = 0.0
    assert clock["pressed"], "FAIL: the test never pressed Movie!"


def test_movie_during_shutdown_restarts_the_projector():
    """Standby was already sent when Movie was pressed: the lamp still read as lit, so
    nothing restarted the projector once it went out (2026-12-22)."""
    _end_session_then_press_movie(lamp_out_at=15)
    assert spy.was_called("switch", "turn_on", "switch.projector"), \
        "FAIL: the projector went to standby under the new movie and nothing restarted it!"
    assert state.get("sensor.theater_mode") == "movie", "FAIL: session end reset the new mode!"
    print("  ✓ [Thermal] test_movie_during_shutdown_restarts_the_projector PASSED")


def test_movie_during_shutdown_is_not_put_to_sleep():
    """The lamp ignored the first standby: the retry must not sleep the Onn (or turn the
    receiver off) under a movie started meanwhile (2026-12-22)."""
    _end_session_then_press_movie(lamp_out_at=None)
    assert not any(c["service"] == "send_command" and c["kwargs"].get("command") == "SLEEP"
                   for c in spy.calls), "FAIL: standby resent under the new movie!"
    assert not spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), \
        "FAIL: receiver turned off under the new movie!"
    assert not spy.was_called("switch", "turn_off", "switch.projector"), "FAIL: mains cut with the lamp lit!"
    print("  ✓ [Thermal] test_movie_during_shutdown_is_not_put_to_sleep PASSED")


def test_movie_during_the_last_shutdown_steps_keeps_the_receiver():
    """Movie pressed while the receiver is already being turned off."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("switch.projector", "on")
    state.set("sensor.projector_current", "0.2")  # already dark

    def hook(seconds):
        if state._attrs.get("media_player.theater_receiver", {}).get("source") == "AUDIO1":
            mock_task.sleep_hook = None
            spy.clear()
            theater.play_movie()
    mock_task.sleep_hook = hook
    theater.session_end_house_lights()
    assert not spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), \
        "FAIL: receiver turned off under the new movie!"
    assert state.get("sensor.theater_mode") == "movie", "FAIL: session end reset the new mode!"
    print("  ✓ [Thermal] test_movie_during_the_last_shutdown_steps_keeps_the_receiver PASSED")


if __name__ == "__main__":
    run_tests(globals(), "Theater sessions")
