"""
Sound modes per app, the center-channel announcer trim and the volume buttons.

Run: python3 tests/test_theater_audio.py   (setup and mocks: tests/theater_harness.py)
"""
from theater_harness import (  # importing it installs the pyscript mocks
    setup_clean_environment,
    spy,
    theater,
    run_tests,
)


def test_batocera_audio_sound_mode_selection():
    setup_clean_environment()
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current", "0.40")
    state.set("sensor.batocera_system", "nes")
    theater.configure_batocera_audio()
    call = spy.last_call_for("media_player", "select_sound_mode")
    assert call and call["kwargs"].get("sound_mode") == "Straight", "FAIL: NES did not select Straight stereo!"

    state.set("sensor.batocera_system", "psx")
    theater.configure_batocera_audio()
    call = spy.last_call_for("media_player", "select_sound_mode")
    assert call and call["kwargs"].get("sound_mode") == "Surround Decoder", "FAIL: PSX did not select Surround Decoder!"

    # Moonlight / PC Streaming uses Surround Decoder (plays true 5.1 natively, matrixes stereo)
    state.set("sensor.batocera_system", "moonlight")
    theater.configure_batocera_audio()
    call = spy.last_call_for("media_player", "select_sound_mode")
    assert call and call["kwargs"].get("sound_mode") == "Surround Decoder", "FAIL: Moonlight did not select Surround Decoder!"
    print("  ✓ [Batocera] test_batocera_audio_sound_mode_selection PASSED")


def test_audio_routing_youtube_engages_surround_decoder():
    """Verify launching YouTube on HDMI1 automatically sets Yamaha to Surround Decoder."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.google.android.youtube.tv"

    theater.route_app_audio_mode()
    call = spy.last_call_for("media_player", "select_sound_mode")
    assert call and call["kwargs"].get("sound_mode") == "Surround Decoder", "FAIL: YouTube did not set Surround Decoder!"
    print("  ✓ [AudioRouter] test_audio_routing_youtube_engages_surround_decoder PASSED")


def test_audio_routing_stremio_engages_standard_surround():
    """Verify launching Stremio on HDMI1 automatically sets Yamaha to Standard surround."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"

    theater.route_app_audio_mode()
    call = spy.last_call_for("media_player", "select_sound_mode")
    assert call and call["kwargs"].get("sound_mode") == "Standard", "FAIL: Stremio did not set Standard surround!"
    print("  ✓ [AudioRouter] test_audio_routing_stremio_engages_standard_surround PASSED")


def test_audio_routing_spotify_engages_7ch_stereo():
    """Verify launching Spotify on HDMI1 automatically sets Yamaha to 7ch Stereo."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.spotify.tv.android"

    theater.route_app_audio_mode()
    call = spy.last_call_for("media_player", "select_sound_mode")
    assert call and call["kwargs"].get("sound_mode") == "7ch Stereo", "FAIL: Spotify did not set 7ch Stereo!"
    print("  ✓ [AudioRouter] test_audio_routing_spotify_engages_7ch_stereo PASSED")


def test_audio_routing_ignored_when_on_hdmi2_gaming():
    """Verify HDMI1 app changes do NOT alter audio if the AVR is tuned to HDMI2 (Batocera)."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI2"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.google.android.youtube.tv"

    theater.route_app_audio_mode()
    assert not spy.was_called("media_player", "select_sound_mode"), \
        "FAIL: Audio routing altered sound mode while on HDMI2 gaming input!"
    print("  ✓ [AudioRouter] test_audio_routing_ignored_when_on_hdmi2_gaming PASSED")


def test_audio_routing_hdhomerun_engages_sports_mode_and_ducks_center():
    """Verify launching HDHomeRun sets Sports DSP and commands Center trim to slider level."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.silicondust.view"
    state.set("input_number.theater_announcer_volume", "-8.5")

    theater.route_app_audio_mode()
    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    trim_call = spy.last_call_for("rest_command", "yamaha_set_center_trim")

    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Sports", "FAIL: HDHomeRun did not set Sports DSP!"
    assert trim_call and trim_call["kwargs"].get("level") == -8.5, "FAIL: HDHomeRun did not duck center channel to -8.5 dB!"
    print("  ✓ [SportsAudio] test_audio_routing_hdhomerun_engages_sports_mode_and_ducks_center PASSED")


def test_audio_routing_televizio_defaults_center_to_minus_10_if_slider_missing():
    """Verify missing/unset slider falls back safely to -10 dB."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.armata.televizio"
    state._states.pop("input_number.theater_announcer_volume", None)

    theater.route_app_audio_mode()
    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    trim_call = spy.last_call_for("rest_command", "yamaha_set_center_trim")

    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Sports", "FAIL: Televizio did not set Sports DSP!"
    assert trim_call and trim_call["kwargs"].get("level") == -10.0, "FAIL: Center trim did not default to -10.0 dB!"
    print("  ✓ [SportsAudio] test_audio_routing_televizio_defaults_center_to_minus_10_if_slider_missing PASSED")


def test_audio_routing_exiting_sports_to_stremio_restores_flat_center():
    """Verify moving from sports back to movies restores 0.0 dB flat center trim."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"

    theater.route_app_audio_mode()
    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    trim_call = spy.last_call_for("rest_command", "yamaha_set_center_trim")

    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Standard", "FAIL: Stremio did not set Standard surround!"
    assert trim_call and trim_call["kwargs"].get("level") == 0.0, "FAIL: Stremio did not restore flat 0.0 dB center trim!"
    print("  ✓ [SportsAudio] test_audio_routing_exiting_sports_to_stremio_restores_flat_center PASSED")


def test_session_end_turns_off_zone_2_and_resets_center_trim():
    """Verify session_end cuts Zone 2 vampire power and restores 0.0 dB center trim."""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state.set("media_player.theater_receiver_zone_2", "on")

    theater.session_end_house_lights()
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver_zone_2"), \
        "FAIL: session_end_house_lights did not turn off Yamaha Zone 2!"
    trim_call = spy.last_call_for("rest_command", "yamaha_set_center_trim")
    assert trim_call and trim_call["kwargs"].get("level") == 0.0, \
        "FAIL: session_end_house_lights did not reset center trim to 0.0 dB!"
    print("  ✓ [SportsAudio] test_session_end_turns_off_zone_2_and_resets_center_trim PASSED")


def test_play_movie_resets_center_trim():
    """Verify initiating movie playback restores flat 0.0 dB center trim and launches Stremio."""
    setup_clean_environment()
    theater.play_movie()
    trim_call = spy.last_call_for("rest_command", "yamaha_set_center_trim")
    assert trim_call and trim_call["kwargs"].get("level") == 0.0, \
        "FAIL: play_movie did not reset center trim to 0.0 dB!"
    assert any(
        c["domain"] == "remote" and c["service"] == "turn_on" and
        c["kwargs"].get("activity") in ["com.stremio.one", "com.stremio.one/.MainActivity"]
        for c in spy.calls
    ), "FAIL: play_movie did not launch com.stremio.one via remote.turn_on!"
    print("  ✓ [SportsAudio] test_play_movie_resets_center_trim PASSED")


def test_audio_routing_ignores_android_launcher():
    """Verify returning to Google TV launcher does NOT reset audio mode to Standard."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state.set("sensor.theater_mode", "sports")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.google.android.apps.tv.launcherx"

    spy.clear()
    theater.route_app_audio_mode()
    assert not spy.was_called("media_player", "select_sound_mode"), \
        "FAIL: Audio router reset DSP while on launcher screen!"
    print("  ✓ [AudioRouter] test_audio_routing_ignores_android_launcher PASSED")


def test_audio_routing_sanitizes_activity_slash_suffix():
    """Verify ADB component activity notation (com.pkg/.MainActivity) parses cleanly."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"
    state.set("remote.onn_pro", "on")
    state._attrs.setdefault("remote.onn_pro", {})["current_activity"] = "com.silicondust.view/.MainActivity"

    theater.route_app_audio_mode()
    snd_call = spy.last_call_for("media_player", "select_sound_mode")
    assert snd_call and snd_call["kwargs"].get("sound_mode") == "Sports", \
        "FAIL: App suffix not sanitized; failed to match SPORTS_APPS!"
    print("  ✓ [AudioRouter] test_audio_routing_sanitizes_activity_slash_suffix PASSED")


def test_announcer_volume_slider_syncs_during_sports():
    """Verify moving the announcer volume slider sends real-time REST trim during sports."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "sports")

    theater.sync_announcer_volume_to_hardware(value="-6.5")
    trim_call = spy.last_call_for("rest_command", "yamaha_set_center_trim")
    assert trim_call and trim_call["kwargs"].get("level") == -6.5, \
        "FAIL: Center trim not commanded to -6.5 dB!"
    print("  ✓ [HardwareSync] test_announcer_volume_slider_syncs_during_sports PASSED")


def test_announcer_volume_slider_ignored_outside_sports():
    """Verify moving the announcer volume slider during a movie does not alter center trim."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")

    theater.sync_announcer_volume_to_hardware(value="-6.5")
    assert not spy.was_called("rest_command", "yamaha_set_center_trim"), \
        "FAIL: Center trim altered outside of sports mode!"
    print("  ✓ [HardwareSync] test_announcer_volume_slider_ignored_outside_sports PASSED")


def test_announcer_slider_does_not_snap_to_preset():
    """Verify a slider move into a preset range keeps the exact level (no feedback snap)."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "sports")
    state.set("input_select.theater_announcer_preset", "Stadium Crowd")

    # Slider to +1.0 dB selects Broadcast Ref; the preset trigger must not reset it to 0.0
    state.set("input_number.theater_announcer_volume", "1.0")
    theater.sync_announcer_volume_to_hardware(value="1.0")
    assert state.get("input_select.theater_announcer_preset") == "Broadcast Ref"
    spy.clear()
    theater.sync_announcer_preset_to_hardware(value="Broadcast Ref")
    assert float(state.get("input_number.theater_announcer_volume")) == 1.0, \
        f"FAIL: slider snapped to {state.get('input_number.theater_announcer_volume')}"
    assert not spy.was_called("rest_command", "yamaha_set_center_trim")

    # Choosing a different preset from the toggle still jumps to its level
    theater.sync_announcer_preset_to_hardware(value="Dialogue Boost")
    assert float(state.get("input_number.theater_announcer_volume")) == 3.0
    print("  ✓ [HardwareSync] test_announcer_slider_does_not_snap_to_preset PASSED")


def test_theater_volume_up_down_fine_step():
    """Verify theater volume fine stepping by 1.0 dB instead of coarse 10 dB jump."""
    setup_clean_environment()
    # Set initial volume_level at 0.500 (~50%)
    state.set("media_player.theater_receiver", "on", attributes={"volume_level": 0.500})

    theater.theater_volume_up(step_db=1.0)
    vol_call = spy.last_call_for("media_player", "volume_set")
    assert vol_call and vol_call["kwargs"].get("volume_level") == 0.510, \
        f"FAIL: Fine volume up should step to 0.510, got {vol_call}!"

    # Test fine volume down
    state.set("media_player.theater_receiver", "on", attributes={"volume_level": 0.510})
    theater.theater_volume_down(step_db=1.0)
    vol_call2 = spy.last_call_for("media_player", "volume_set")
    assert vol_call2 and vol_call2["kwargs"].get("volume_level") == 0.500, \
        f"FAIL: Fine volume down should step back to 0.500, got {vol_call2}!"
    assert not spy.was_called("rest_command", "yamaha_master_volume_step"), \
        "FAIL: A second volume step was sent; each tap would move 2 dB!"

    print("  ✓ [MasterAudio] test_theater_volume_up_down_fine_step PASSED")


def test_theater_announcer_up_down_mute():
    """Verify announcer volume fine stepping and mute/toggle functionality."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "sports")
    state.set("input_number.theater_announcer_volume", "0.0")

    # Step down 1.0 dB
    theater.theater_announcer_down(step=1.0)
    assert float(state.get("input_number.theater_announcer_volume")) == -1.0, \
        f"FAIL: Announcer down failed: {state.get('input_number.theater_announcer_volume')}"

    # Step up 1.0 dB
    theater.theater_announcer_up(step=1.0)
    assert float(state.get("input_number.theater_announcer_volume")) == 0.0, \
        f"FAIL: Announcer up failed: {state.get('input_number.theater_announcer_volume')}"

    # Complete mute (-10.0 dB)
    theater.theater_announcer_mute()
    assert float(state.get("input_number.theater_announcer_volume")) == -10.0, \
        f"FAIL: Announcer mute failed: {state.get('input_number.theater_announcer_volume')}"

    # Unmute toggle (should return to 0.0 dB)
    theater.theater_announcer_mute()
    assert float(state.get("input_number.theater_announcer_volume")) == 0.0, \
        f"FAIL: Announcer unmute failed: {state.get('input_number.theater_announcer_volume')}"

    print("  ✓ [BoothAnnouncer] test_theater_announcer_up_down_mute PASSED")


def test_theater_announcer_3way_toggle():
    """Verify 3-way toggle between Stadium Crowd (-10dB), Broadcast Ref (0dB), and Dialogue Boost (+3dB)."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "sports")

    # 1. Select Stadium Crowd
    theater.theater_set_announcer_preset(preset="Stadium Crowd")
    assert state.get("input_select.theater_announcer_preset") == "Stadium Crowd", "FAIL: Preset not set to Stadium Crowd!"
    assert float(state.get("input_number.theater_announcer_volume")) == -10.0, "FAIL: Volume not set to -10.0 dB!"

    # 2. Select Broadcast Ref
    theater.theater_set_announcer_preset(preset="Broadcast Ref")
    assert state.get("input_select.theater_announcer_preset") == "Broadcast Ref", "FAIL: Preset not set to Broadcast Ref!"
    assert float(state.get("input_number.theater_announcer_volume")) == 0.0, "FAIL: Volume not set to 0.0 dB!"

    # 3. Select Dialogue Boost
    theater.theater_set_announcer_preset(preset="Dialogue Boost")
    assert state.get("input_select.theater_announcer_preset") == "Dialogue Boost", "FAIL: Preset not set to Dialogue Boost!"
    assert float(state.get("input_number.theater_announcer_volume")) == 3.0, "FAIL: Volume not set to 3.0 dB!"

    # 4. Moving slider manually back to -10.0 syncs 3-way toggle
    theater.sync_announcer_volume_to_hardware(value="-10.0")
    assert state.get("input_select.theater_announcer_preset") == "Stadium Crowd", "FAIL: Preset not resynced to Stadium Crowd!"

    print("  ✓ [Announcer3WayToggle] test_theater_announcer_3way_toggle PASSED")


def test_announcer_center_trim_boundary_clamping():
    """Verify announcer volume stepping is strictly clamped between -10.0 dB and +10.0 dB (Yamaha RX-V673 limit)."""
    setup_clean_environment()

    # Test Upper Bound Clamping at +10.0 dB
    state.set("input_number.theater_announcer_volume", "9.5")
    theater.theater_announcer_up(step=2.0)
    assert float(state.get("input_number.theater_announcer_volume")) == 10.0, \
        f"FAIL: Upper bound not clamped at 10.0 dB! Got: {state.get('input_number.theater_announcer_volume')}"

    theater.theater_announcer_up(step=5.0)
    assert float(state.get("input_number.theater_announcer_volume")) == 10.0, \
        f"FAIL: Volume exceeded 10.0 dB hardware cap! Got: {state.get('input_number.theater_announcer_volume')}"

    # Test Lower Bound Clamping at -10.0 dB
    state.set("input_number.theater_announcer_volume", "-9.0")
    theater.theater_announcer_down(step=2.0)
    assert float(state.get("input_number.theater_announcer_volume")) == -10.0, \
        f"FAIL: Lower bound not clamped at -10.0 dB! Got: {state.get('input_number.theater_announcer_volume')}"

    theater.theater_announcer_down(step=5.0)
    assert float(state.get("input_number.theater_announcer_volume")) == -10.0, \
        f"FAIL: Volume dropped below -10.0 dB hardware cap! Got: {state.get('input_number.theater_announcer_volume')}"

    print("  ✓ [YamahaHardCap] test_announcer_center_trim_boundary_clamping PASSED ([-10.0, +10.0] hardware bounds enforced)")


def test_live_scenario_remote_app_launch_and_dsp_routing():
    """Live Scenario: Verifies Remote modal app launcher dock and Yamaha DSP sound mode switcher."""
    setup_clean_environment()
    # 1. Launch Stremio from Remote modal
    theater.launch_app("stremio")
    assert state.get("input_select.basement_theater_mode") == "Movie"
    assert state.get("media_player.theater_receiver") == "on"
    assert state.getattr("media_player.theater_receiver", "source") == "HDMI1"

    # 2. Remote switches DSP to Surround Decoder for dialogue
    media_player.select_sound_mode(entity_id="media_player.theater_receiver", sound_mode="Surround Decoder")
    assert state.getattr("media_player.theater_receiver", "sound_mode") == "Surround Decoder"

    # 3. Remote switches DSP to Sports
    media_player.select_sound_mode(entity_id="media_player.theater_receiver", sound_mode="Sports")
    assert state.getattr("media_player.theater_receiver", "sound_mode") == "Sports"

    # 4. Remote switches DSP to 7ch Stereo
    media_player.select_sound_mode(entity_id="media_player.theater_receiver", sound_mode="7ch Stereo")
    assert state.getattr("media_player.theater_receiver", "sound_mode") == "7ch Stereo"

    # 5. Remote switches DSP back to Standard bitstream
    media_player.select_sound_mode(entity_id="media_player.theater_receiver", sound_mode="Standard")
    assert state.getattr("media_player.theater_receiver", "sound_mode") == "Standard"

    # 6. Launch Batocera from Remote modal
    theater.launch_app("batocera")
    assert state.get("input_select.basement_theater_mode") == "Game"
    assert state.getattr("media_player.theater_receiver", "source") == "HDMI2"

    print("  ✓ [LiveScenario] test_live_scenario_remote_app_launch_and_dsp_routing PASSED (App launch & DSP modes verified)")


def test_announcer_bar_shows_for_prime_video():
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on", new_attributes={"app_id": "com.amazon.amazonvideo.livingroom"})
    theater.update_announcer_bar()
    assert state.get("binary_sensor.theater_announcer_bar") == "on", "FAIL: No announcer bar on Prime Video!"

    state.set("media_player.onn_pro", "on", new_attributes={"app_id": "com.stremio.one"})
    theater.update_announcer_bar()
    assert state.get("binary_sensor.theater_announcer_bar") == "off", "FAIL: Announcer bar shown on Stremio!"

    state.set("sensor.theater_mode", "sports")
    theater.update_announcer_bar()
    assert state.get("binary_sensor.theater_announcer_bar") == "on", "FAIL: No announcer bar in sports mode!"

    state.set("binary_sensor.theater_in_use", "off")
    theater.update_announcer_bar()
    assert state.get("binary_sensor.theater_announcer_bar") == "off", "FAIL: Announcer bar left on after session!"
    print("  ✓ [Announcer] test_announcer_bar_shows_for_prime_video PASSED")


def test_announcer_slider_drives_center_on_prime():
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on", new_attributes={"app_id": "com.amazon.amazonvideo.livingroom"})
    theater.sync_announcer_volume_to_hardware(value="3.0")
    assert any(c["domain"] == "rest_command" and c["kwargs"].get("level") == 3.0 for c in spy.calls), \
        "FAIL: Announcer slider did not trim the center on Prime Video!"
    print("  ✓ [Announcer] test_announcer_slider_drives_center_on_prime PASSED")


if __name__ == "__main__":
    run_tests(globals(), "Theater audio")
