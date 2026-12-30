"""
The basement lighting state machine: modes, the theater glow and blackout,
stairs direction of travel, walkouts, vacancy (mmWave), curtain call, the
nightly reset and the power-restoration sweep.

Run: python3 tests/test_basement_lighting.py   (setup and mocks: tests/theater_harness.py)
"""
import builtins
import time
from datetime import datetime, timedelta, timezone

from theater_harness import (  # importing it installs the pyscript mocks
    basement,
    mock_task,
    setup_clean_environment,
    spy,
    theater,
    _boot_time_iso,
    _FailingDomain,
    _light_calls,
    _power_button_setup,
    run_tests,
)
import bedroom  # noqa: E402  (after the mocks are in place)


def test_cinema_shield_blackout():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.theater_onn_pro_adb", "playing")

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Dimmer not off!"
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Zigbee not off!"
    assert spy.was_called("switch", "turn_on", "switch.bias_lights"), "FAIL: Bias not on!"
    print("  ✓ [Core] test_cinema_shield_blackout PASSED")


def test_theater_pauses_adaptive_lighting():
    """Game menu glow must not be overridden by Adaptive Lighting (came up at 30%)."""
    al = "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"
    setup_clean_environment()
    basement.ADAPTIVE_PAUSED_BY_THEATER = False
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set(al, "on")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "idle")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("switch", "turn_off", al), "FAIL: Adaptive Lighting not paused for theater!"

    # Session ends without Curtain Call: Adaptive Lighting comes back
    state.set(al, "off")
    state.set("binary_sensor.theater_in_use", "off")
    state.set("sensor.theater_mode", "off")
    spy.clear()
    basement.theater_lighting_sync()
    assert spy.was_called("switch", "turn_on", al), "FAIL: Adaptive Lighting not restored after theater!"
    print("  ✓ [Core] test_theater_pauses_adaptive_lighting PASSED")


def test_movie_intermission_glow():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_onn_pro_adb", "paused")

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()

    intermission_called = any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.theater_dimmer" and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT
        for c in spy.calls
    )
    assert intermission_called, "FAIL: intermission glow not applied!"
    assert spy.was_called("switch", "turn_on", "switch.bias_lights"), "FAIL: Bias not on during pause!"
    print("  ✓ [Core] test_movie_intermission_glow PASSED")


def _glow_sent():
    return any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.theater_dimmer" and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT
        for c in spy.calls
    )


def test_batocera_quit_to_menu_glows_before_box_art_updates():
    """2026-12-02: Batocera went idle while the box art still said "playing" (theater.py
    updates it about a second later). The menu must glow; that box art isn't a PC game."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "idle")
    state.set("sensor.gaming_pc_active_game", "Idle / Desktop")
    state.set("sensor.theater_current_boxart", "art.png")
    state._attrs["sensor.theater_current_boxart"] = {"state": "playing", "system": "PS2"}

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert _glow_sent(), "FAIL: Batocera menu stayed dark while the box art caught up!"

    # A PC game's box art still counts as playing: no glow.
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "idle")
    state.set("sensor.theater_current_boxart", "art.png")
    state._attrs["sensor.theater_current_boxart"] = {"state": "playing", "system": "PC"}

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert not _glow_sent(), "FAIL: Glowed during a PC game!"
    print("  ✓ [Core] test_batocera_quit_to_menu_glows_before_box_art_updates PASSED")


def test_adb_off_blip_does_not_flash_glow_mid_movie():
    """ADB reads 'off' for one poll while the Onn is on: the movie stays dark."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_onn_pro_adb", "playing")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()

    spy.calls.clear()
    adb = "media_player.theater_onn_pro_adb"
    state.set(adb, "off")
    basement.theater_lighting_sync(var_name=adb, value="off", old_value="playing")
    state.set(adb, "playing")
    basement.theater_lighting_sync(var_name=adb, value="playing", old_value="off")
    # Another trigger during a blip still sees "playing".
    state.set(adb, "off")
    basement.theater_lighting_sync(var_name="binary_sensor.theater_in_use", value="on", old_value="on")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_on", "light.theater_dimmer"), "FAIL: ADB blip flashed the glow!"

    # The Onn really sleeping (remote player off too) is not a blip.
    state.set("media_player.onn_pro", "off")
    assert not basement._adb_blip("off"), "FAIL: real Onn sleep treated as a blip!"
    print("  ✓ [Core] test_adb_off_blip_does_not_flash_glow_mid_movie PASSED")


def test_adb_player_drives_movie_lighting():
    # The ADB player alone must drive blackout and pause glow.
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_onn_pro_adb", "playing")

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: ADB playing did not black out the dimmer!"
    assert not any(
        c["domain"] == "light" and c["service"] == "turn_on" and c["kwargs"].get("entity_id") == "light.theater_dimmer"
        for c in spy.calls
    ), "FAIL: dimmer glow applied while ADB reports playing!"

    spy.clear()
    state.set("media_player.theater_onn_pro_adb", "paused")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.theater_dimmer" and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT
        for c in spy.calls
    ), "FAIL: ADB paused did not apply the glow!"
    print("  ✓ [Core] test_adb_player_drives_movie_lighting PASSED")


def test_stair_stealth_red_in_movie_mode():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")

    basement.stair_door_opened("off")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("adaptive_lighting", "apply"), "FAIL: Adaptive lighting applied during Movie Mode!"
    stealth_called = any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.stairlights" and
        c["kwargs"].get("color_temp_kelvin") == 2000 and c["kwargs"].get("brightness_pct") == 2
        for c in spy.calls
    )
    assert stealth_called, "FAIL: Stairs not commanded to 2% Warm Candlelight!"
    print("  ✓ [Core] test_stair_stealth_candlelight_in_movie_mode PASSED")


def test_stair_daily_driver_entry():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    basement.stair_door_opened("off")
    mock_task.run_deferred_tasks()
    assert spy.was_called("adaptive_lighting", "apply"), "FAIL: Adaptive Lighting not applied during Daily Driver entry!"
    print("  ✓ [Core] test_stair_daily_driver_entry PASSED")


def _stairs_turned_off():
    return any(
        c["domain"] == "light" and c["service"] == "turn_off"
        and "light.stairlights" in (c["kwargs"].get("entity_id") if isinstance(c["kwargs"].get("entity_id"), list) else [c["kwargs"].get("entity_id")])
        for c in spy.calls
    )


def test_stairs_stay_on_with_lit_room():
    """Daily Driver: stairs stay on while the room is lit (2026-11-30)."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")
    state.set("light.theater_dimmer", "on")
    state.set("light.stairlights", "on")
    state.set("binary_sensor.bottom_stairs", "off")

    basement.stair_door_opened("off")       # 3-minute peek ends
    basement.motion_at_foot_of_stairs("off")
    mock_task.run_deferred_tasks()
    assert not _stairs_turned_off(), "FAIL: Stairs went off while the room was lit!"
    assert not spy.was_called("light", "turn_on", "light.theater_dimmer"), \
        "FAIL: Walking past reset the room lights!"
    print("  ✓ [Core] test_stairs_stay_on_with_lit_room PASSED")


def test_stairs_come_on_with_lit_room():
    """Room lit, stairs off: motion lights the stairs and leaves them on."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")
    state.set("light.zigbee_basement_lights", "on")
    state.set("light.stairlights", "off")
    basement.motion_at_foot_of_stairs("off")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on", "light.stairlights"), "FAIL: Stairs didn't come on!"
    assert not _stairs_turned_off(), "FAIL: Stairs timed out with the room lit!"
    print("  ✓ [Core] test_stairs_come_on_with_lit_room PASSED")


def test_stairs_path_light_times_out_with_dark_room():
    """Room off, stairs off: motion is a 45 s path light, as before."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")
    state.set("light.theater_dimmer", "off")
    state.set("light.zigbee_basement_lights", "off")
    state.set("light.stairlights", "off")
    basement.motion_at_foot_of_stairs("off")
    mock_task.run_deferred_tasks()
    assert _stairs_turned_off(), "FAIL: Path light didn't time out in a dark room!"
    print("  ✓ [Core] test_stairs_path_light_times_out_with_dark_room PASSED")


def test_theater_turns_stairs_off_unless_someone_is_on_them():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("media_player.theater_onn_pro_adb", "playing")
    state.set("light.stairlights", "on")
    basement.STEALTH_STAIRS_UNTIL = 0.0

    state.set("binary_sensor.bottom_stairs", "on")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert not _stairs_turned_off(), "FAIL: Stairs went dark under someone's feet!"

    spy.clear()
    state.set("binary_sensor.bottom_stairs", "off")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert _stairs_turned_off(), "FAIL: Stairs stayed on during the movie!"
    print("  ✓ [Core] test_theater_turns_stairs_off_unless_someone_is_on_them PASSED")


def test_stair_social_mode_entry_leaves_stairs_on():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    basement.stair_door_opened("off")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on", "light.stairlights"), "FAIL: Stairs not turned on during Social Mode entry!"

    # Door closes afterwards (even with upward travel)
    basement.DIRECTION_OF_TRAVEL = "up"
    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Stairs turned off in Social Mode!"
    print("  ✓ [Core] test_stair_social_mode_entry_leaves_stairs_on PASSED")


def test_instant_walkout_shutoff():
    setup_clean_environment()
    basement.DIRECTION_OF_TRAVEL = "up"
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")

    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Dimmer not off on exit!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Stairs not off on exit!"
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Zigbee not off on exit!"
    print("  ✓ [Core] test_instant_walkout_shutoff PASSED")


def test_transition_daily_to_social():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    basement.on_lighting_mode_changed("Social Mode", "Daily Driver")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.basement_social_source") == "manual", "FAIL: Social source not recorded as manual!"
    assert spy.was_called("switch", "turn_off", "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"), \
        "FAIL: Adaptive Lighting switch was not disabled!"
    print("  ✓ [Matrix] test_transition_daily_to_social PASSED")


def test_transition_social_to_movie():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("pyscript.basement_social_source", "manual")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.theater_onn_pro_adb", "playing")

    basement.on_lighting_mode_changed("Movie Mode", "Social Mode")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.basement_social_source") == "none", "FAIL: Social source not cleared!"
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Did not sync to showtime blackout!"
    print("  ✓ [Matrix] test_transition_social_to_movie PASSED")


def test_transition_movie_to_daily():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    basement.on_lighting_mode_changed("Daily Driver", "Movie Mode")
    mock_task.run_deferred_tasks()
    assert spy.was_called("switch", "turn_on", "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"), \
        "FAIL: Adaptive Lighting switch not restored!"
    assert spy.was_called("adaptive_lighting", "apply"), "FAIL: Adaptive Lighting not applied to loads!"
    print("  ✓ [Matrix] test_transition_movie_to_daily PASSED")


def test_transition_social_to_daily():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("pyscript.basement_social_source", "manual")
    basement.on_lighting_mode_changed("Daily Driver", "Social Mode")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.basement_social_source") == "none", "FAIL: Social source not cleared!"
    assert spy.was_called("switch", "turn_on", "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"), \
        "FAIL: Adaptive Lighting not enabled!"
    print("  ✓ [Matrix] test_transition_social_to_daily PASSED")


def test_transition_movie_to_social():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    basement.on_lighting_mode_changed("Social Mode", "Movie Mode")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.basement_social_source") == "manual", "FAIL: Social source not recorded!"
    print("  ✓ [Matrix] test_transition_movie_to_social PASSED")


def test_transition_daily_to_movie():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    basement.on_lighting_mode_changed("Movie Mode", "Daily Driver")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.basement_social_source") == "none", "FAIL: Social source set in Movie Mode!"
    print("  ✓ [Matrix] test_transition_daily_to_movie PASSED")


def test_stair_downward_entry_does_not_cut_lights_on_door_close():
    setup_clean_environment()
    basement.DIRECTION_OF_TRAVEL = "down"
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("light.stairlights", "on")

    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_off", "light.stairlights"), \
        "FAIL: Stairs turned off when door closed on downward entry! Traps slow walkers!"
    print("  ✓ [Temporal] test_stair_downward_entry_does_not_cut_lights_on_door_close PASSED")


def test_curtain_call_instant_walkout():
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: Curtain call not reset!"
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Curtain call walkout did not kill cans!"
    assert spy.was_called("switch", "turn_off", "switch.bias_lights"), "FAIL: Curtain call walkout did not kill bias!"
    print("  ✓ [Temporal] test_curtain_call_instant_walkout PASSED")


def test_open_door_vacancy_guard():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")

    basement.basement_door_open_vacancy_guard()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Vacancy guard did not turn off cans!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Vacancy guard did not turn off stairs!"
    print("  ✓ [Temporal] test_open_door_vacancy_guard PASSED")


def test_pc_gaming_blackout_in_theater_lighting_sync():
    """Verify actively playing a PC game triggers full cinema blackout and bias lights."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("switch.gaming_pc", "on")
    state.set("sensor.gaming_pc_active_game", "Cyberpunk 2077")
    state.set("light.theater_dimmer", "on")

    basement.theater_lighting_sync()

    call = spy.last_call_for("light", "turn_off")
    assert call is not None, "FAIL: light.turn_off not called during active PC gaming!"
    bias_call = spy.last_call_for("switch", "turn_on")
    assert bias_call and bias_call["kwargs"].get("entity_id") == "switch.bias_lights", "FAIL: switch.bias_lights not turned on!"
    print("  ✓ [PC Gaming] test_pc_gaming_blackout_in_theater_lighting_sync PASSED")


def test_lobby_browsing_android_launcher():
    """Verify sitting on Google TV launcher caps cans at 1% and bias ON (Never above 1%)."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on")
    state.set("media_player.theater_onn_pro_adb", "idle")
    state._attrs.setdefault("remote.onn_pro", {})["current_activity"] = "com.google.android.apps.tv.launcherx"

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()

    assert any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.theater_dimmer" and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT
        for c in spy.calls
    ), "FAIL: Lobby browsing did not set cans to 1%!"
    assert spy.was_called("switch", "turn_on", "switch.bias_lights"), "FAIL: Bias not on in lobby!"
    print("  ✓ [Atmospheric] test_lobby_browsing_android_launcher PASSED")


def test_lobby_browsing_batocera_carousel():
    """Verify Batocera EmulationStation carousel sets cans to 1% and bias ON."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "idle")

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()

    assert any(
        c["domain"] == "light" and c["service"] == "turn_on" and
        c["kwargs"].get("entity_id") == "light.theater_dimmer" and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT
        for c in spy.calls
    ), "FAIL: Batocera carousel did not set cans to 1%!"
    print("  ✓ [Atmospheric] test_lobby_browsing_batocera_carousel PASSED")


def test_music_lounge_lighting_sync():
    """Verify music mode sets blackout cans, bias ON, and shuts off basement Zigbees."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Movie Mode")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "music")

    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()

    assert any(
        c["domain"] == "light" and c["service"] == "turn_off" and
        ("light.theater_dimmer" in (c["kwargs"].get("entity_id") if isinstance(c["kwargs"].get("entity_id"), list) else [c["kwargs"].get("entity_id")]))
        for c in spy.calls
    ), "FAIL: Music mode did not turn off dimmer!"
    assert spy.was_called("switch", "turn_on", "switch.bias_lights"), "FAIL: Bias not on in music lounge!"
    assert any(
        c["domain"] == "light" and c["service"] == "turn_off" and
        ("light.zigbee_basement_lights" in (c["kwargs"].get("entity_id") if isinstance(c["kwargs"].get("entity_id"), list) else [c["kwargs"].get("entity_id")]))
        for c in spy.calls
    ), "FAIL: Zigbee not off in music lounge!"
    print("  ✓ [Atmospheric] test_music_lounge_lighting_sync PASSED")


def test_nightly_social_reset_clears_modes():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("pyscript.basement_social_source", "manual")
    state.set("pyscript.curtain_call_active", "on")

    basement.safe_nightly_social_reset()
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Not reset to Daily Driver!"
    assert state.get("pyscript.basement_social_source") == "none", "FAIL: Social source not cleared!"
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: Curtain call not cleared!"
    print("  ✓ [Atmospheric] test_nightly_social_reset_clears_modes PASSED")


def test_social_mode_lock_blocks_exit_shutoff():
    setup_clean_environment()
    basement.DIRECTION_OF_TRAVEL = "up"
    state.set("input_select.basement_lighting_mode", "Social Mode")

    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_off", "light.theater_dimmer"), \
        "FAIL: Walk-out turned off lights despite Social Mode lock!"
    print("  ✓ [Utility] test_social_mode_lock_blocks_exit_shutoff PASSED")


def test_master_basement_all_off_service():
    setup_clean_environment()
    state.set("light.theater_dimmer", "on")
    state.set("light.stairlights", "on")
    state.set("switch.bias_lights", "on")
    state.set("pyscript.curtain_call_active", "on")

    basement.basement_all_off()
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: Curtain call not cleared!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Not set to Daily Driver!"
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Dimmer not off!"
    assert spy.was_called("switch", "turn_off", "switch.bias_lights"), "FAIL: Bias not off!"
    print("  ✓ [Utility] test_master_basement_all_off_service PASSED")


def test_toggle_all_basement_lights_when_loads_active():
    setup_clean_environment()
    state.set("light.theater_dimmer", "on")
    basement.toggle_all_basement_lights()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Toggle didn't shut down active loads!"
    print("  ✓ [Utility] test_toggle_all_basement_lights_when_loads_active PASSED")


def test_full_evening_story_simulation():
    setup_clean_environment()

    # --- 1. Arrival (6:00 PM) ---
    basement.stair_door_opened("off")
    mock_task.run_deferred_tasks()
    assert spy.was_called("adaptive_lighting", "apply"), "Story Fail: Step 1 Stairs didn't turn on!"

    basement.motion_at_foot_of_stairs("off")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on", "light.theater_dimmer"), "Story Fail: Step 1 Cans didn't turn on!"

    # --- 2. Cocktail Hour (7:00 PM) ---
    basement.select_palette("speakeasy")
    mock_task.run_deferred_tasks()
    assert state.get("input_select.basement_lighting_mode") == "Social Mode", "Story Fail: Step 2 Not in Social Mode!"

    # --- 3. Movie Night Transition & Showtime (8:30 PM) ---
    basement.select_lighting_mode_ui("Daily Driver")
    theater.play_movie()
    theater.update_theater_in_use()
    mock_task.run_deferred_tasks()
    assert spy.was_called("switch", "turn_on", "switch.projector"), "Story Fail: Step 3 Projector plug didn't energize!"

    state.set("media_player.theater_onn_pro_adb", "playing")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "Story Fail: Step 3 Theater didn't blackout!"
    assert spy.was_called("switch", "turn_on", "switch.bias_lights"), "Story Fail: Step 3 Bias light didn't turn on!"

    # --- 4. Bathroom Break (9:15 PM) ---
    spy.clear()
    basement.motion_at_foot_of_stairs("off")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_on", "light.theater_dimmer"), "Story Fail: Step 4 Room cans breached during movie!"
    stealth_active = any(c["domain"] == "light" and c["kwargs"].get("color_temp_kelvin") == 2000 and c["kwargs"].get("brightness_pct") == 2 for c in spy.calls)
    assert stealth_active, "Story Fail: Step 4 Stairs were not 2% candlelight!"

    # --- 5. Intermission (9:45 PM) ---
    spy.clear()
    state.set("media_player.theater_onn_pro_adb", "paused")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert any(c["domain"] == "light" and c["kwargs"].get("brightness_pct") == basement.GLOW_PCT for c in spy.calls), \
        "Story Fail: Step 5 Intermission 1% glow didn't activate!"

    # --- 6. Curtain Call & Exit (10:30 PM) ---
    spy.clear()
    theater.session_end_house_lights()
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.curtain_call_active") == "on", "Story Fail: Step 6 Curtain call not active!"

    basement.DIRECTION_OF_TRAVEL = "up"
    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "Story Fail: Step 6 Instant shutoff failed on walkout!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "Story Fail: Step 6 Stairs stayed on after walkout!"

    print("  ★ [E2E] test_full_evening_story_simulation (5-Hour Real Life Story) PASSED")


def test_snack_runner_walkout_does_not_cut_movie_lights():
    """Verify someone walking upstairs does not kill theater lights for viewers on couch."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("switch.bias_lights", "on")
    basement.DIRECTION_OF_TRAVEL = "up"

    # Snack runner ascends stairs and closes the top door
    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()

    # Bias lights and Daily Driver MUST stay intact for the couch viewer
    assert not spy.was_called("switch", "turn_off", "switch.bias_lights"), \
        "FAIL: Snack runner ascending stairs killed bias lights for couch viewer!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", \
        "FAIL: Walkout reverted Daily Driver while theater was still in use!"
    print("  ✓ [Concurrency] test_snack_runner_walkout_does_not_cut_movie_lights PASSED")


def test_session_end_restores_adaptive_lighting_and_clears_party():
    """Verify shutting down the theater unsets party mode and re-enables Adaptive Lighting."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("pyscript.basement_social_source", "manual")
    state.set("switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting", "off")

    theater.session_end_house_lights()
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Social Mode not ended on session end!"
    # Adaptive Lighting comes back when the house-lights window ends, not during it
    assert not spy.was_called("switch", "turn_on", "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"), \
        "FAIL: Adaptive Lighting turned on during curtain call (pulls the house lights down at night)!"
    basement.handle_curtain_call_lighting()
    assert spy.was_called("switch", "turn_on", "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"), \
        "FAIL: Adaptive lighting switch not restored after curtain call!"
    print("  ✓ [Shutdown] test_session_end_restores_adaptive_lighting_and_clears_party PASSED")


AL_SWITCH = "switch.basement_adaptive_lighting_adaptive_lighting_basement_adaptive_lighting"


def test_curtain_call_keeps_house_lights_from_adaptive_lighting():
    """2026-11-14: curtain call raised the lights, then Adaptive Lighting (turned on by session
    end, the switch to Daily Driver, and stairs motion on the way out) pulled them down to
    its night level, which the cans can't show. During curtain call nothing else may touch them."""
    setup_clean_environment()
    state.set(AL_SWITCH, "on")
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("pyscript.basement_social_source", "manual")
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")

    theater.session_end_house_lights()
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: Curtain call not on!"
    # What HA would run next: the lighting-mode change and someone walking past the stairs sensor
    basement.on_lighting_mode_changed(value="Daily Driver", old_value="Social Mode")
    basement.motion_at_foot_of_stairs(old_value="off")
    basement.stair_door_opened(old_value="off")
    mock_task.run_deferred_tasks()

    assert not spy.was_called("adaptive_lighting", "apply"), "FAIL: Adaptive Lighting applied during curtain call!"
    assert not spy.was_called("switch", "turn_on", AL_SWITCH), "FAIL: Adaptive Lighting on during curtain call!"
    assert state.get("sensor.basement_palette") != "normal", "FAIL: mood_reset_normal ran during curtain call!"

    spy.clear()
    mock_task.sleep_hook = lambda s: None
    state.set("binary_sensor.theater_mmwave_sensor", "off")
    basement.handle_curtain_call_lighting()
    assert spy.was_called("switch", "turn_off", AL_SWITCH), "FAIL: Adaptive Lighting not paused for curtain call!"
    assert spy.was_called("light", "turn_on", "light.theater_dimmer"), "FAIL: House lights not raised!"
    assert spy.was_called("switch", "turn_on", AL_SWITCH), "FAIL: Adaptive Lighting not back on after curtain call!"
    print("  ✓ [CurtainCall] test_curtain_call_keeps_house_lights_from_adaptive_lighting PASSED")


def test_curtain_call_holds_lights_while_someone_is_there():
    """People staying after the movie keep the house lights past 10 minutes. A short
    mmWave dropout (people sitting still, 2026-12-13 4:28 AM) doesn't end it; the lights
    go off only once the mmWave has seen nobody for CURTAIN_EMPTY_S straight."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    sleeps = []
    # mmWave seen after each sleep: the 10-minute window, then two checks with people,
    # one 30-second dropout, one more with people, then the room empties for good.
    after_sleep = ["on", "on", "off", "on"]

    def hook(seconds):
        sleeps.append(seconds)
        n = len(sleeps)
        if n <= len(after_sleep):
            assert not spy.was_called("light", "turn_off", "light.theater_dimmer"), \
                f"FAIL: House lights went off with someone still downstairs (check {n})!"
            state.set("binary_sensor.theater_mmwave_sensor", after_sleep[n - 1])
        else:
            state.set("binary_sensor.theater_mmwave_sensor", "off")
    mock_task.sleep_hook = hook

    basement.handle_curtain_call_lighting()
    assert sleeps[0] == basement.CURTAIN_CALL_S, "FAIL: House-lights window changed!"
    holds = sleeps[1:-1]
    assert all(s == basement.CURTAIN_HOLD_CHECK_S for s in holds), f"FAIL: odd hold sleeps {sleeps}"
    # The last sleep is the wait for the fade-out before Adaptive Lighting comes back on.
    assert sleeps[-1] == basement.CURTAIN_FADE_S + basement.CURTAIN_FADE_SETTLE_S, f"FAIL: no fade wait: {sleeps}"
    empty_checks = basement.CURTAIN_EMPTY_S // basement.CURTAIN_HOLD_CHECK_S
    assert len(holds) == len(after_sleep) - 1 + empty_checks, \
        f"FAIL: expected the room to be empty {basement.CURTAIN_EMPTY_S}s straight first, got {sleeps}"
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Lights not off once the room emptied!"
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: Curtain call not ended!"
    print("  ✓ [CurtainCall] test_curtain_call_holds_lights_while_someone_is_there PASSED")


def test_nightly_reset_leaves_a_running_session_alone():
    """A movie at 4 AM: the nightly reset mustn't turn Adaptive Lighting on (it raised the
    3% glow) or switch the lighting mode mid-session."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("binary_sensor.basement_lights_active", "on")
    basement.safe_nightly_social_reset()
    assert not spy.was_called("switch", "turn_on", AL_SWITCH), "FAIL: Adaptive Lighting on mid-session!"
    assert state.get("input_select.basement_lighting_mode") == "Social Mode", "FAIL: Lighting mode changed mid-session!"

    # Nothing running: the reset happens, and the palette in use matches the dashboard
    setup_clean_environment()
    basement.CURRENT_PALETTE = "christmas"
    basement.safe_nightly_social_reset()
    assert state.get("sensor.basement_palette") == "speakeasy"
    assert basement.CURRENT_PALETTE == "speakeasy", "FAIL: Palette in use differs from the dashboard's!"
    print("  ✓ [Nightly] test_nightly_reset_leaves_a_running_session_alone PASSED")


def test_onn_power_button_runs_curtain_call():
    """Sleeping the Onn mid-session (remote power button) runs curtain call."""
    _power_button_setup("movie")
    theater.onn_power_button_curtain_call(old_value="on")
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: Power button didn't run curtain call!"
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), "FAIL: Receiver not turned off!"
    print("  ✓ [PowerButton] test_onn_power_button_runs_curtain_call PASSED")


def test_curtain_call_warm_white_lighting_restoration():
    """Verify curtain call brings up warm white 2700K lights at 20% to clear sports green."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    state.set("input_select.basement_lighting_mode", "Daily Driver")

    basement.handle_curtain_call_lighting()

    stair_call = spy.last_call_for("light", "turn_on")
    assert spy.was_called("light", "turn_on", "light.theater_dimmer"), "FAIL: Theater dimmer not turned on for curtain call!"
    assert spy.was_called("light", "turn_on", "light.stairlights"), "FAIL: Stairlights not turned on for curtain call!"
    assert spy.was_called("light", "turn_on", "light.zigbee_basement_lights"), "FAIL: Zigbee master group not turned on!"
    assert spy.was_called("switch", "turn_off", "switch.bias_lights"), "FAIL: Bias lights not extinguished!"
    print("  ✓ [CurtainCall] test_curtain_call_warm_white_lighting_restoration PASSED")


def test_curtain_call_after_gaming_never_wakes_onn_or_leaks_hdmi1():
    """Curtain call after gaming, lamp already out: shuts down Batocera, never wakes the Onn or
    moves to HDMI1, and isolates the AVR via AUDIO1. (Lamp still lit: see
    test_session_end_gaming_retries_standby_on_hdmi1_when_lamp_stays_lit.)"""
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI2"
    state.set("sensor.theater_mode", "game")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current", "1.20")
    state.set("media_player.onn_pro", "off")

    theater.session_end_house_lights()
    mock_task.run_deferred_tasks()

    # 1. Batocera shutdown button pressed
    assert spy.was_called("button", "press", "button.batocera_shutdown_2") or spy.was_called("button", "press", "button.batocera_shutdown"), \
        "FAIL: Batocera shutdown button not pressed during curtain call after gaming!"

    # 2. Never selected HDMI1
    assert not any(
        c["domain"] == "media_player" and c["service"] == "select_source" and c["kwargs"].get("source") == "HDMI1"
        for c in spy.calls
    ), "FAIL: AVR source was switched to HDMI1 during curtain call after gaming!"

    # 3. Never sent HOME to Onn
    assert not any(
        c["domain"] == "remote" and c["service"] == "send_command" and c["kwargs"].get("command") == "HOME"
        for c in spy.calls
    ), "FAIL: Sent HOME command to Onn remote during curtain call after gaming!"

    # 4. AVR isolated via AUDIO1 to stop HDMI Standby Through
    assert any(
        c["domain"] == "media_player" and c["service"] == "select_source" and c["kwargs"].get("source") == "AUDIO1"
        for c in spy.calls
    ), "FAIL: AVR was not isolated to AUDIO1 to prevent HDMI Standby Through leakage!"

    # 5. Receiver turned off and curtain call active
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), \
        "FAIL: Receiver was not turned off!"
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: Curtain call not active!"
    assert state.get("sensor.theater_mode") == "off", "FAIL: Theater mode not set to off!"
    assert state.get("binary_sensor.theater_in_use") == "off", "FAIL: Theater in use not off!"

    print("  ✓ [CurtainCall] test_curtain_call_after_gaming_never_wakes_onn_or_leaks_hdmi1 PASSED")


def test_slow_upward_stair_exit_real_telemetry_protected():
    """Verify an ascent taking 18-24s (like the real 18.76s event in telemetry_48h.json) triggers upward walkout shutoff."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")

    # Step 1: Bottom motion trips as occupant begins ascent
    basement.LAST_MOTION_BOTTOM_TS = 1000.0
    
    # Step 2: Occupant takes 19.5s to reach top of stairs and open door
    import time
    orig_time = time.time
    time.time = lambda: 1019.5
    try:
        basement.stair_door_opened("off")
        assert basement.DIRECTION_OF_TRAVEL == "up", f"FAIL: 19.5s ascent evaluated as '{basement.DIRECTION_OF_TRAVEL}', not 'up'!"
    finally:
        time.time = orig_time

    # Step 3: Top door closes 1.5s later
    spy.clear()
    basement.stair_door_closed("on")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Dimmer not extinguished on slow ascent walkout!"
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Zigbee cans not extinguished on slow ascent walkout!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Stairlights not extinguished on slow ascent walkout!"
    print("  ✓ [TelemetryProof] test_slow_upward_stair_exit_real_telemetry_protected (18.76s real curve) PASSED")


def test_walkout_detected_when_door_sensor_drops_events():
    """Replay of 2026-10-22: door 'closed' on entry was never reported, so the exit 'open' never fired.
    A close shortly after bottom-stairs motion must still count as a walk-out."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    orig_time = time.time
    try:
        # Entry: door opens (close never arrives), motion at the bottom -> direction "down"
        time.time = lambda: 1000.0
        basement.stair_door_opened("off")
        assert basement.DIRECTION_OF_TRAVEL == "down"
        time.time = lambda: 1007.0
        basement.motion_at_foot_of_stairs("off")
        mock_task.run_deferred_tasks()

        # Exit: motion at the bottom, then the only door event is the close, 12s later
        time.time = lambda: 1390.0
        state.set("binary_sensor.bottom_stairs", "on")
        basement.motion_at_foot_of_stairs("off")
        mock_task.run_deferred_tasks()
        time.time = lambda: 1402.0
        state.set("binary_sensor.bottom_stairs", "off")
        basement.motion_cleared_at_foot_of_stairs("on")
        spy.clear()
        basement.stair_door_closed("on")
        mock_task.run_deferred_tasks()
    finally:
        time.time = orig_time
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Walk-out missed when door sensor dropped events!"
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Room cans left on after walk-out!"
    print("  ✓ [Temporal] test_walkout_detected_when_door_sensor_drops_events PASSED")


def test_entry_door_close_without_recent_motion_keeps_lights():
    """Door close on entry comes before bottom-stairs motion, so it must not be read as a walk-out."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    orig_time = time.time
    try:
        basement.LAST_MOTION_BOTTOM_TS = 1000.0
        basement.LAST_MOTION_CLEAR_TS = 1010.0
        time.time = lambda: 5000.0
        basement.stair_door_opened("off")
        time.time = lambda: 5004.0
        spy.clear()
        basement.stair_door_closed("on")
        mock_task.run_deferred_tasks()
    finally:
        time.time = orig_time
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Entry door close cut room lights!"
    print("  ✓ [Temporal] test_entry_door_close_without_recent_motion_keeps_lights PASSED")


def test_walkout_cancelled_when_someone_still_downstairs():
    """Door closes after bottom-stairs motion, but motion re-trips during the confirm window: lights stay on."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")
    orig_time = time.time
    try:
        time.time = lambda: 2000.0
        basement.LAST_MOTION_BOTTOM_TS = 1990.0
        basement.DIRECTION_OF_TRAVEL = "up"

        def someone_moves(_seconds):
            mock_task.sleep_hook = None
            time.time = lambda: 2008.0
            state.set("binary_sensor.bottom_stairs", "on")
            basement.motion_at_foot_of_stairs("off")

        mock_task.sleep_hook = someone_moves
        spy.clear()
        basement.stair_door_closed("on")
    finally:
        time.time = orig_time
        mock_task.sleep_hook = None
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Walk-out blacked out a basement that still had someone in it!"
    print("  ✓ [Temporal] test_walkout_cancelled_when_someone_still_downstairs PASSED")


def test_walkout_cancelled_when_door_reopens():
    """Someone else opens the door during the confirm window: no shutoff."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")
    orig_time = time.time
    try:
        time.time = lambda: 3000.0
        basement.LAST_MOTION_BOTTOM_TS = 2990.0
        basement.DIRECTION_OF_TRAVEL = "up"

        def door_reopens(_seconds):
            mock_task.sleep_hook = None
            time.time = lambda: 3010.0
            basement.stair_door_opened("off")

        mock_task.sleep_hook = door_reopens
        spy.clear()
        basement.stair_door_closed("on")
    finally:
        time.time = orig_time
        mock_task.sleep_hook = None
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Walk-out fired even though the door reopened!"
    print("  ✓ [Temporal] test_walkout_cancelled_when_door_reopens PASSED")


def test_walkout_cancelled_when_mmwave_sees_someone():
    """One person leaves, another sits still on the couch: mmWave keeps the lights on."""
    import time
    setup_clean_environment()
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    orig_time = time.time
    try:
        time.time = lambda: 4000.0
        basement.LAST_MOTION_BOTTOM_TS = 3990.0
        basement.DIRECTION_OF_TRAVEL = "up"
        spy.clear()
        basement.stair_door_closed("on")
    finally:
        time.time = orig_time
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Walk-out blacked out someone the mmWave could see!"
    print("  ✓ [Temporal] test_walkout_cancelled_when_mmwave_sees_someone PASSED")


def test_walkout_waits_for_lingering_mmwave():
    """The mmWave still holds 'on' for the person who just left, then clears: lights off
    then, not 15 minutes later (2026-12-11)."""
    import time
    setup_clean_environment()
    state.set("binary_sensor.mmwave_sensor_bar", "on")
    orig_time = time.time
    sleeps = []

    def mmwave_times_out(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 6:  # confirm wait + 5 polls (~25 s): the sensor's own timeout runs out
            state.set("binary_sensor.mmwave_sensor_bar", "off")

    try:
        time.time = lambda: 5000.0
        basement.LAST_MOTION_BOTTOM_TS = 4990.0
        basement.DIRECTION_OF_TRAVEL = "up"
        mock_task.sleep_hook = mmwave_times_out
        spy.clear()
        basement.stair_door_closed("on")
    finally:
        time.time = orig_time
        mock_task.sleep_hook = None
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Walk-out gave up while the mmWave was only holding its timeout!"
    print("  ✓ [Temporal] test_walkout_waits_for_lingering_mmwave PASSED")


def test_walkout_mmwave_wait_cancelled_by_stairs_motion():
    """While waiting on the mmWave, someone comes back down: no shutoff."""
    import time
    setup_clean_environment()
    state.set("binary_sensor.mmwave_sensor_bar", "on")
    orig_time = time.time
    sleeps = []

    def someone_returns(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            basement.LAST_MOTION_BOTTOM_TS = 5100.0
            state.set("binary_sensor.mmwave_sensor_bar", "off")

    try:
        time.time = lambda: 5000.0
        basement.LAST_MOTION_BOTTOM_TS = 4990.0
        basement.DIRECTION_OF_TRAVEL = "up"
        mock_task.sleep_hook = someone_returns
        spy.clear()
        basement.stair_door_closed("on")
    finally:
        time.time = orig_time
        mock_task.sleep_hook = None
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Walk-out ignored someone coming back down during the mmWave wait!"
    print("  ✓ [Temporal] test_walkout_mmwave_wait_cancelled_by_stairs_motion PASSED")


def test_walkout_ignores_unavailable_mmwave():
    """A dead mmWave sensor must not block the normal walk-out shutoff."""
    setup_clean_environment()
    state.set("binary_sensor.theater_mmwave_sensor", "unavailable")
    basement.DIRECTION_OF_TRAVEL = "up"
    basement.stair_door_closed("on")
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Unavailable mmWave blocked the walk-out!"
    print("  ✓ [Temporal] test_walkout_ignores_unavailable_mmwave PASSED")


def test_vacancy_guard_skipped_when_mmwave_occupied():
    """4h of no stairs motion, but someone is sitting still: leave the lights on."""
    setup_clean_environment()
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    basement.basement_door_open_vacancy_guard()
    assert not spy.was_called("light", "turn_off", "light.theater_dimmer"), \
        "FAIL: Vacancy guard turned off lights on someone sitting still!"
    print("  ✓ [Temporal] test_vacancy_guard_skipped_when_mmwave_occupied PASSED")


def test_mmwave_vacancy_turns_off_quiet_room():
    """mmWave and stairs both quiet for 15+ min in Daily Driver: lights off."""
    import time
    setup_clean_environment()
    state.set("binary_sensor.theater_mmwave_sensor", "off")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.basement_lights_active", "on")
    basement.LAST_MOTION_SEEN_TS = time.time() - 2400
    basement.basement_mmwave_vacancy()
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Quiet room left lit!"
    print("  ✓ [Temporal] test_mmwave_vacancy_turns_off_quiet_room PASSED")


def test_mmwave_vacancy_waits_for_recent_stairs_motion():
    """Someone just walked past the stairs (out of mmWave range): no shutoff yet."""
    import time
    setup_clean_environment()
    state.set("binary_sensor.theater_mmwave_sensor", "off")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.basement_lights_active", "on")
    basement.LAST_MOTION_SEEN_TS = time.time() - 300
    basement.basement_mmwave_vacancy()
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: mmWave vacancy ignored recent stairs motion!"
    print("  ✓ [Temporal] test_mmwave_vacancy_waits_for_recent_stairs_motion PASSED")


def test_mmwave_vacancy_respects_bar_sensor():
    """Someone sitting at the bar keeps the lights on; a dead bar sensor doesn't block vacancy."""
    setup_clean_environment()
    state.set("binary_sensor.basement_lights_active", "on")
    state.set("binary_sensor.theater_mmwave_sensor", "off")
    state.set("binary_sensor.bottom_stairs", "off")
    basement.LAST_MOTION_SEEN_TS = time.time() - 3600
    state.set("binary_sensor.mmwave_sensor_bar", "on")
    basement.basement_mmwave_vacancy()
    assert not spy.was_called("light", "turn_off"), "FAIL: Lights off with someone at the bar!"
    state.set("binary_sensor.mmwave_sensor_bar", "unavailable")
    basement.basement_mmwave_vacancy()
    assert spy.was_called("light", "turn_off"), "FAIL: Dead bar sensor blocked vacancy!"
    print("  ✓ [Temporal] test_mmwave_vacancy_respects_bar_sensor PASSED")


def _stuck_gym_sensor(gym_h=2.5, theater_min=60, stairs_min=60, lights_min=60):
    """The gym mmWave on for gym_h hours; the other sensors quiet, and the lights on, this long."""
    setup_clean_environment()
    now = datetime.now(timezone.utc)
    for entity, value, minutes in (
        ("binary_sensor.mmwave_sensor_bar", "on", gym_h * 60),
        ("binary_sensor.theater_mmwave_sensor", "off", theater_min),
        ("binary_sensor.basement_lights_active", "on", lights_min),
    ):
        state.set(entity, value)
        state._states[f"{entity}.last_changed"] = now - timedelta(minutes=minutes)
    state.set("binary_sensor.bottom_stairs", "off")
    basement.LAST_MOTION_SEEN_TS = time.time() - stairs_min * 60


def test_stuck_gym_sensor_does_not_keep_lights_on():
    """2026-12-29: the gym mmWave read occupied for 3 hours and the lights stayed on for
    over an hour after everyone left. Past 2 hours it no longer counts."""
    _stuck_gym_sensor()
    basement.stuck_gym_sensor_vacancy()
    for entity in ("light.stairlights", "light.zigbee_basement_lights", "light.theater_dimmer"):
        assert spy.was_called("light", "turn_off", entity), f"FAIL: stuck gym sensor kept {entity} on!"
    print("  ✓ [Temporal] test_stuck_gym_sensor_does_not_keep_lights_on PASSED")


def test_stuck_gym_sensor_waits_for_a_quiet_basement():
    """No shutoff under 2 hours, or with the other sensors or the lights changed in the last
    15 minutes, or in Social Mode, a theater session or curtain call."""
    for quiet_for in ({"gym_h": 1.9}, {"theater_min": 5}, {"stairs_min": 5}, {"lights_min": 5}):
        _stuck_gym_sensor(**quiet_for)
        basement.stuck_gym_sensor_vacancy()
        assert not spy.was_called("light", "turn_off"), f"FAIL: lights off too early with {quiet_for}!"
    for entity, value in (
        ("binary_sensor.mmwave_sensor_bar", "off"),
        ("binary_sensor.theater_mmwave_sensor", "on"),
        ("input_select.basement_lighting_mode", "Social Mode"),
        ("binary_sensor.theater_in_use", "on"),
        (basement.CURTAIN_CALL, "on"),
    ):
        _stuck_gym_sensor()
        state.set(entity, value)
        basement.stuck_gym_sensor_vacancy()
        assert not spy.was_called("light", "turn_off"), f"FAIL: lights off with {entity} = {value}!"
    print("  ✓ [Temporal] test_stuck_gym_sensor_waits_for_a_quiet_basement PASSED")


def test_mmwave_vacancy_never_touches_theater_or_social():
    import time
    for mode, in_use in (("Social Mode", "off"), ("Daily Driver", "on")):
        setup_clean_environment()
        state.set("input_select.basement_lighting_mode", mode)
        state.set("binary_sensor.theater_in_use", in_use)
        state.set("binary_sensor.theater_mmwave_sensor", "off")
        state.set("binary_sensor.bottom_stairs", "off")
        state.set("binary_sensor.basement_lights_active", "on")
        basement.LAST_MOTION_SEEN_TS = time.time() - 7200
        basement.basement_mmwave_vacancy()
        assert not spy.was_called("light", "turn_off"), f"FAIL: mmWave vacancy fired in {mode} / theater {in_use}!"
    print("  ✓ [Temporal] test_mmwave_vacancy_never_touches_theater_or_social PASSED")


def test_nightly_reset_ignores_stuck_mmwave():
    """4 AM: a stuck mmWave "occupied" must not keep forgotten lights on all night."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("binary_sensor.basement_lights_active", "on")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    basement.LAST_MOTION_SEEN_TS = time.time() - 3 * 3600
    spy.clear()
    basement.safe_nightly_social_reset()
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Stuck mmWave kept forgotten lights on at 4 AM!"
    print("  ✓ [Atmospheric] test_nightly_reset_ignores_stuck_mmwave PASSED")


def test_nightly_reset_turns_off_forgotten_social_lights():
    """4 AM: Social left on, no stairs motion for 2h+, theater idle -> everything off."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("binary_sensor.basement_lights_active", "on")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.theater_in_use", "off")
    basement.LAST_MOTION_SEEN_TS = time.time() - 3 * 3600
    spy.clear()
    basement.safe_nightly_social_reset()
    assert spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Forgotten lights left on at 4 AM!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver"
    print("  ✓ [Atmospheric] test_nightly_reset_turns_off_forgotten_social_lights PASSED")


def test_nightly_reset_keeps_lights_with_recent_motion():
    """4 AM: someone walked by within 2h -> reset to Daily without killing the lights."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("binary_sensor.basement_lights_active", "on")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.theater_in_use", "off")
    basement.LAST_MOTION_SEEN_TS = time.time() - 30 * 60
    spy.clear()
    basement.safe_nightly_social_reset()
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Occupied room turned off at 4 AM!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver"
    print("  ✓ [Atmospheric] test_nightly_reset_keeps_lights_with_recent_motion PASSED")


def test_manual_social_survives_movie_but_sports_social_does_not():
    """Manual Social (cards night) survives play_movie; game-day Social drops back to Daily."""
    setup_clean_environment()
    basement.set_lighting_mode("Social Mode")
    assert state.get("pyscript.basement_social_source") == "manual"
    theater.play_movie()
    assert state.get("input_select.basement_lighting_mode") == "Social Mode", "FAIL: Manual Social dropped by play_movie!"

    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    basement.theater_lighting_sync()
    assert state.get("pyscript.basement_social_source") == "sports"
    # Automation never downgrades: sports sync while Social is already sports keeps it sports
    basement.set_lighting_mode("Social Mode", source="sports")
    theater.play_movie()
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Sports Social survived play_movie!"

    # A palette pick during the game takes ownership, so it survives switching to a movie
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    basement.theater_lighting_sync()
    basement.select_palette("speakeasy")
    assert state.get("pyscript.basement_social_source") == "manual"
    theater.play_movie()
    assert state.get("input_select.basement_lighting_mode") == "Social Mode"
    print("  ✓ [Matrix] test_manual_social_survives_movie_but_sports_social_does_not PASSED")


def test_post_power_restoration_sweep_vacant():
    """Verify that if power restores while vacant, smart bulbs defaulting to ON are swept OFF across basement & bedroom."""
    setup_clean_environment()
    # Basement loads
    state.set("light.zigbee_basement_lights", "on")
    state.set("light.theater_dimmer", "on")
    state.set("light.stairlights", "on")
    state.set("switch.bias_lights", "on")
    # Bedroom loads
    state.set("light.zigbee_bedroom_lights", "on")
    state.set("light.bedroom_lamp_1", "on")
    state.set("light.bedroom_light_2", "on")

    state.set("binary_sensor.theater_in_use", "off")
    state.set("media_player.theater_receiver", "off")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.basement_stairs_door_sensor", "off")
    spy.clear()
    basement.post_power_restoration_sweep()

    assert spy.was_called("light", "turn_off"), "FAIL: Post-power-restore sweep failed to turn off lights!"
    assert spy.was_called("switch", "turn_off", "switch.bias_lights"), "FAIL: Bias lights not turned off on sweep!"
    # Verify bedroom lights were included in turn_off
    turn_offs = [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_off"]
    all_turned_off = []
    for c in turn_offs:
        e = c["kwargs"].get("entity_id")
        if isinstance(e, list):
            all_turned_off.extend(e)
        elif e:
            all_turned_off.append(e)

    assert "light.zigbee_bedroom_lights" in all_turned_off or "light.bedroom_lamp_1" in all_turned_off, \
        f"FAIL: Bedroom lights missing from power sweep: {all_turned_off}"

    assert spy.was_called("notify", "ntfy"), "FAIL: ntfy alert not sent on power restoration sweep!"
    call = next(c for c in spy.calls if c["domain"] == "notify" and c["service"] == "ntfy")
    assert "Power Restored" in call["kwargs"].get("title", ""), f"FAIL: Wrong alert title: {call['kwargs'].get('title')}"
    assert "Bedroom" in call["kwargs"].get("message", ""), f"FAIL: Bedroom not mentioned in alert: {call['kwargs'].get('message')}"
    print("  ✓ [PowerOutageSweep] test_post_power_restoration_sweep_vacant PASSED (basement & bedroom swept, ntfy alert sent)")


def test_post_power_restoration_sweep_occupied_suppressed():
    """Verify that if someone is downstairs or theater is active when power restores, lights are NOT cut."""
    setup_clean_environment()
    state.set("light.zigbee_basement_lights", "on")
    state.set("binary_sensor.bottom_stairs", "on")

    spy.clear()
    basement.post_power_restoration_sweep()

    swept = _swept_lights()
    assert not set(swept) & {"light.zigbee_basement_lights", "light.theater_dimmer", "light.stairlights"}, \
        f"FAIL: Basement lights turned off despite occupant present! {swept}"
    print("  ✓ [PowerOutageSweep] test_post_power_restoration_sweep_occupied_suppressed PASSED (occupancy respected)")


def test_power_restoration_skipped_on_ha_restart():
    """HA restarts and pyscript reloads fire 'startup' too; only a fresh host boot should sweep."""
    setup_clean_environment()
    original = basement._host_uptime_s
    try:
        for uptime, expect_sweep in [(86400.0, False), (120.0, True)]:
            state.set("light.zigbee_bedroom_lights", "on")
            state.set("binary_sensor.bottom_stairs", "off")
            basement._host_uptime_s = lambda u=uptime: u
            spy.clear()
            basement.power_restoration_on_boot()
            assert spy.was_called("light", "turn_off") == expect_sweep, \
                f"FAIL: uptime {uptime}s should {'sweep' if expect_sweep else 'skip'}"
    finally:
        basement._host_uptime_s = original
    print("  ✓ [PowerOutageSweep] test_power_restoration_skipped_on_ha_restart PASSED (restart skips, fresh boot sweeps)")


def _swept_lights():
    """Every light entity the spy saw turned off."""
    out = []
    for c in spy.calls:
        if c["domain"] == "light" and c["service"] == "turn_off":
            e = c["kwargs"].get("entity_id")
            out.extend(e if isinstance(e, list) else [e])
    return out


def _vacant_after_outage():
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "off")
    state.set("media_player.theater_receiver", "off")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.basement_stairs_door_sensor", "off")


def test_power_sweep_turns_off_bulbs_ha_still_shows_off():
    """After a cut, HA can still show a bulb as off (restored from before the outage)
    while it is really on. The sweep must send off anyway."""
    _vacant_after_outage()
    for e in ["light.zigbee_basement_lights", "light.theater_dimmer", "light.stairlights",
              "light.zigbee_bedroom_lights", "light.bedroom_lamp_1", "light.bedroom_light_2"]:
        state.set(e, "off")
    spy.clear()
    basement.post_power_restoration_sweep()
    swept = _swept_lights()
    for e in ["light.zigbee_basement_lights", "light.theater_dimmer", "light.stairlights",
              "light.zigbee_bedroom_lights"]:
        assert e in swept, f"FAIL: {e} not swept because HA showed it off: {swept}"
    assert spy.was_called("notify", "ntfy"), "FAIL: No power-cut notification!"
    print("  ✓ [PowerOutageSweep] test_power_sweep_turns_off_bulbs_ha_still_shows_off PASSED")


def test_power_sweep_survives_an_offline_device():
    """Right after an outage the receiver may be unreachable. Its failed call must not
    stop the bedroom sweep or the notification."""
    _vacant_after_outage()
    state.set("media_player.theater_receiver_zone_2", "on")
    original = builtins.media_player
    builtins.media_player = _FailingDomain("media_player")
    try:
        spy.clear()
        basement.post_power_restoration_sweep()
    finally:
        builtins.media_player = original
    assert "light.zigbee_bedroom_lights" in _swept_lights(), "FAIL: Bedroom skipped after a failed call!"
    assert spy.was_called("notify", "ntfy"), "FAIL: Notification skipped after a failed call!"
    print("  ✓ [PowerOutageSweep] test_power_sweep_survives_an_offline_device PASSED")


def test_power_sweep_second_pass_rechecks_vacancy():
    """The second pass catches bulbs that rejoined late, but not if someone came down meanwhile."""
    _vacant_after_outage()
    passes = {"basement": 0}

    def someone_arrives(secs):
        if secs == basement.POWER_RESTORE_SECOND_PASS_S:
            state.set("binary_sensor.bottom_stairs", "on")
    mock_task.sleep_hook = someone_arrives
    spy.clear()
    basement.post_power_restoration_sweep()
    for c in spy.calls:
        if c["domain"] == "light" and c["service"] == "turn_off" \
                and "light.zigbee_basement_lights" in (c["kwargs"].get("entity_id") or []):
            passes["basement"] += 1
    assert passes["basement"] == 1, f"FAIL: Basement swept {passes['basement']} times; second pass ignored the arrival!"
    bedroom = [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_off"
               and "light.zigbee_bedroom_lights" in (c["kwargs"].get("entity_id") or [])]
    assert len(bedroom) == 2, f"FAIL: Bedroom should get both passes, got {len(bedroom)}"
    print("  ✓ [PowerOutageSweep] test_power_sweep_second_pass_rechecks_vacancy PASSED")


def test_stairs_still_turn_off_when_adaptive_lighting_fails():
    """Adaptive Lighting reloading (or erroring) must not skip the timer that turns the
    path-light stairs back off."""
    original = builtins.adaptive_lighting
    builtins.adaptive_lighting = _FailingDomain("adaptive_lighting")
    try:
        for trigger in ("door", "motion"):
            setup_clean_environment()
            state.set("binary_sensor.bottom_stairs", "off")
            state.set("binary_sensor.basement_stairs_door_sensor", "off")
            spy.clear()
            if trigger == "door":
                basement.stair_door_opened(old_value="off")
            else:
                basement.motion_at_foot_of_stairs(old_value="off")
                state.set("binary_sensor.bottom_stairs", "off")
            assert spy.was_called("light", "turn_off", "light.stairlights"), \
                f"FAIL: Stairs left on after a failed Adaptive Lighting call ({trigger})!"
    finally:
        builtins.adaptive_lighting = original
    print("  ✓ [Stairs] test_stairs_still_turn_off_when_adaptive_lighting_fails PASSED")


def test_reload_with_people_downstairs_never_sweeps():
    """Regression 2026-11-30: a pyscript reload ran the power-cut sweep and cut the
    basement lights on someone. A long uptime, or an unknown one, must skip it."""
    setup_clean_environment()
    for boot in [_boot_time_iso(21 * 86400), "unavailable"]:
        state.set("sensor.system_monitor_uptime", boot)
        state.set("input_select.basement_lighting_mode", "Daily Driver")
        state.set("light.zigbee_basement_lights", "on")
        state.set("light.theater_dimmer", "on")
        state.set("light.stairlights", "on")
        state.set("binary_sensor.bottom_stairs", "off")
        state.set("binary_sensor.basement_stairs_door_sensor", "off")
        spy.clear()
        basement.power_restoration_on_boot()
        mock_task.run_deferred_tasks()
        assert not spy.was_called("light", "turn_off"), f"FAIL: reload swept the lights (boot={boot})"
    print("  ✓ [PowerOutageSweep] test_reload_with_people_downstairs_never_sweeps PASSED")


def test_fresh_boot_still_sweeps():
    setup_clean_environment()
    state.set("sensor.system_monitor_uptime", _boot_time_iso(120))
    state.set("light.zigbee_basement_lights", "on")
    state.set("binary_sensor.bottom_stairs", "off")
    state.set("binary_sensor.basement_stairs_door_sensor", "off")
    spy.clear()
    basement.power_restoration_on_boot()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_off"), "FAIL: a real power cut no longer sweeps"
    print("  ✓ [PowerOutageSweep] test_fresh_boot_still_sweeps PASSED")


def test_live_scenario_quick_mood_ribbon_during_active_movie():
    """Live Scenario: Verifies Quick Mood Ribbon palette shifts during active movie playback without AV disruption."""
    setup_clean_environment()
    # 1. Start in movie mode
    theater.play_movie()
    assert state.get("input_select.basement_theater_mode") == "Movie"
    assert state.get("media_player.theater_receiver") == "on"
    assert state.get("sensor.theater_mode") == "movie"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver"
    assert state.getattr("media_player.theater_receiver", "source") == "HDMI1"

    # 2. Operator taps 'Synthwave' on Quick Mood Ribbon
    basement.select_palette("synthwave")
    assert state.get("input_select.basement_lighting_mode") == "Social Mode"
    assert state.get("sensor.basement_palette") == "synthwave"
    # AV playback stays completely undisturbed
    assert state.get("media_player.theater_receiver") == "on"
    assert state.get("sensor.theater_mode") == "movie"

    # 3. Operator switches to 'Christmas'
    basement.select_palette("christmas")
    assert state.get("sensor.basement_palette") == "christmas"
    assert state.get("input_select.basement_lighting_mode") == "Social Mode"

    # 4. Operator resets to circadian normal
    basement.mood_reset_normal()
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver"
    assert state.get("sensor.theater_mode") == "movie"

    print("  ✓ [LiveScenario] test_live_scenario_quick_mood_ribbon_during_active_movie PASSED (Quick Mood color shifts preserved AV)")


def test_two_person_entry_door_close_keeps_lights():
    """Replay of 2026-10-23 20:51: door opens, the first person trips bottom-stairs motion 12s later,
    the second closes the door 2s after that. That is an entry, so the room must stay lit."""
    import time
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("binary_sensor.theater_in_use", "off")
    orig_time = time.time
    try:
        time.time = lambda: 3000.0
        basement.stair_door_opened("off")
        assert basement.DIRECTION_OF_TRAVEL == "down"
        time.time = lambda: 3012.0
        state.set("binary_sensor.bottom_stairs", "on")
        basement.motion_at_foot_of_stairs("off")
        mock_task.run_deferred_tasks()
        time.time = lambda: 3014.0
        spy.clear()
        basement.stair_door_closed("on")
        mock_task.run_deferred_tasks()
    finally:
        time.time = orig_time
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), \
        "FAIL: Two-person entry was read as a walk-out and blacked out the room!"
    assert not spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: Dimmer cut on two-person entry!"
    print("  ✓ [Temporal] test_two_person_entry_door_close_keeps_lights PASSED")


def test_social_door_leaves_lit_stairs_alone():
    """Social Mode: opening the door must not repaint stairs that are already lit (the
    hand-set Christmas stairs kept going back to Synthwave pink)."""
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    basement.CURRENT_PALETTE = "synthwave"
    state.set("light.stairlights", "on")
    state.set("binary_sensor.basement_stairs_door_sensor", "on")
    spy.clear()
    basement.stair_door_opened(old_value="off")
    assert not [c for c in _light_calls() if c["kwargs"].get("entity_id") == "light.stairlights"], \
        "FAIL: Social door open repainted lit stairs!"

    # Off stairs still come on, in the palette's stair color
    state.set("light.stairlights", "off")
    spy.clear()
    basement.stair_door_opened(old_value="off")
    call = spy.last_call_for("light", "turn_on")
    assert call and call["kwargs"]["entity_id"] == "light.stairlights", "FAIL: Off stairs not lit on door open!"
    assert call["kwargs"]["hs_color"] == [300, 95]
    print("  ✓ [Palettes] test_social_door_leaves_lit_stairs_alone PASSED")


def _held():
    return state.getattr("pyscript.theater_lights_held_by_hand", "entities") or []


def test_lights_changed_by_hand_are_left_alone_for_the_session():
    """2026-12-13: bias lights turned off by hand mid-movie kept coming back each time the
    sync re-ran (Onn updates, not play/pause). Any watched light changed by hand is left
    alone by the theater until the session ends."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.theater_onn_pro_adb", "playing")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("switch", "turn_on", "switch.bias_lights"), "FAIL: Bias not on at showtime!"

    # Our own commands land: not hand changes.
    state.set("switch.bias_lights", "on")
    basement.theater_light_changed_by_hand(var_name="switch.bias_lights", value="on", old_value="off")
    state.set("light.zigbee_basement_lights", "off")
    basement.theater_light_changed_by_hand(var_name="light.zigbee_basement_lights", value="off", old_value="on")
    assert _held() == [], f"FAIL: our own commands taken for hand changes: {_held()}"

    # Someone turns the bias lights off and the room lights on from the dashboard.
    state.set("switch.bias_lights", "off")
    basement.theater_light_changed_by_hand(var_name="switch.bias_lights", value="off", old_value="on")
    state.set("light.zigbee_basement_lights", "on")
    basement.theater_light_changed_by_hand(var_name="light.zigbee_basement_lights", value="on", old_value="off")
    assert set(_held()) == {"switch.bias_lights", "light.zigbee_basement_lights"}, f"FAIL: held {_held()}"

    # The sync re-runs (an Onn update, then a pause): it leaves both alone.
    spy.clear()
    basement.theater_lighting_sync()
    state.set("media_player.theater_onn_pro_adb", "paused")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("switch", "turn_on", "switch.bias_lights"), "FAIL: sync turned hand-off bias back on!"
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: sync turned hand-on room lights off!"

    # Unavailable (lights cut at the mains) is not a hand change.
    state.set("light.theater_dimmer", "unavailable")
    basement.theater_light_changed_by_hand(var_name="light.theater_dimmer", value="unavailable", old_value="on")
    assert "light.theater_dimmer" not in _held(), "FAIL: power cut taken for a hand change!"

    # Session ends: the next session's lights follow the theater again.
    state.set("binary_sensor.theater_in_use", "off")
    state.set("sensor.theater_mode", "off")
    basement.theater_lighting_sync()
    assert _held() == [], "FAIL: hand holds outlived the session!"
    print("  ✓ [Core] test_lights_changed_by_hand_are_left_alone_for_the_session PASSED")


def test_dimmer_level_set_by_hand_is_kept():
    """Dimming the cans by hand during a movie holds; a paused movie doesn't reset it to the glow."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("light.theater_dimmer", "on", {"brightness": 120})
    basement.theater_light_changed_by_hand(var_name="light.theater_dimmer.brightness", value=120, old_value=20)
    assert _held() == ["light.theater_dimmer"], f"FAIL: hand dimming not held: {_held()}"
    spy.clear()
    basement._theater_glow()
    assert not spy.was_called("light", "turn_on", "light.theater_dimmer"), "FAIL: glow overrode the hand level!"
    print("  ✓ [Core] test_dimmer_level_set_by_hand_is_kept PASSED")


def test_curtain_call_waits_for_fade_before_adaptive_lighting():
    """2026-12-13 4:28 AM: Adaptive Lighting came back on mid-fade and relit the room.
    It must come back on only after the fade-out."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    mock_task.sleep_hook = lambda seconds: spy.calls.append(
        {"domain": "task", "service": "sleep", "kwargs": {"seconds": seconds}})
    basement.handle_curtain_call_lighting()
    steps = [(c["domain"], c["service"], c["kwargs"]) for c in spy.calls]
    fade = max(i for i, (d, sv, kw) in enumerate(steps)
               if d == "light" and sv == "turn_off" and "light.zigbee_basement_lights" in kw.get("entity_id", []))
    al_on = max(i for i, (d, sv, kw) in enumerate(steps)
                if d == "switch" and sv == "turn_on" and kw.get("entity_id") == basement.ADAPTIVE_SWITCH)
    waited = sum(kw["seconds"] for d, sv, kw in steps[fade:al_on] if d == "task")
    assert al_on > fade and waited >= basement.CURTAIN_FADE_S, \
        f"FAIL: Adaptive Lighting back on {waited}s after the fade started (fade is {basement.CURTAIN_FADE_S}s)"
    print("  ✓ [Core] test_curtain_call_waits_for_fade_before_adaptive_lighting PASSED")


def test_curtain_call_door_close_with_people_still_there_keeps_lights():
    """2026-12-13 4:00 AM: a door swinging shut during curtain call turned every light
    off while the mmWave still saw people downstairs."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    state.set("binary_sensor.basement_stairs_door_sensor", "off")
    basement.stair_door_closed(old_value="on")
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: lights cut with people still there!"
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: curtain call ended with people still there!"
    print("  ✓ [Core] test_curtain_call_door_close_with_people_still_there_keeps_lights PASSED")


def test_theater_back_on_ends_curtain_call():
    """2026-12-13 3:59 AM: the theater was turned back on from the remote during curtain
    call; the new session must own the lights again."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    state.set("media_player.theater_receiver", "on")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.theater_onn_pro_adb", "playing")
    basement.theater_lighting_sync(var_name="sensor.theater_mode", value="movie", old_value="off")
    mock_task.run_deferred_tasks()
    assert state.get("pyscript.curtain_call_active") == "off", "FAIL: curtain call kept running into a new session!"
    assert spy.was_called("light", "turn_off", "light.theater_dimmer"), "FAIL: new session didn't take the lights!"
    print("  ✓ [Core] test_theater_back_on_ends_curtain_call PASSED")


def test_pause_then_end_session_keeps_house_lights():
    """Pausing and ending the session within the 4 s pause check: the check must not take
    the house lights down on people leaving (2026-12-22)."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "movie")
    state.set("media_player.onn_pro", "on")
    state._attrs["remote.onn_pro"] = {"current_activity": "com.stremio.one"}
    state.set("sensor.theater_onn_playback", "paused")
    house = ["light.theater_dimmer", "light.stairlights", "light.zigbee_basement_lights"]

    def hook(seconds):
        if state.get("pyscript.curtain_call_active") != "on":
            state.set("pyscript.curtain_call_active", "on")
            for entity in house:
                state.set(entity, "on")
            spy.clear()
    mock_task.sleep_hook = hook
    basement.theater_lighting_sync(var_name="sensor.theater_onn_playback", value="paused", old_value="playing")
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: the pause check never waited!"
    assert not _light_calls("turn_off") and not _light_calls("turn_on"), \
        "FAIL: the pause check changed the house lights during curtain call!"
    print("  ✓ [CurtainCall] test_pause_then_end_session_keeps_house_lights PASSED")


def test_all_off_survives_an_offline_light():
    """A light command that fails must not leave BLACKOUT_IN_PROGRESS set: the lights then
    ignored the theater until a reload (2026-12-22). The other lights still go off."""
    setup_clean_environment()
    state.set("switch.bias_lights", "on")
    real_light = builtins.light
    builtins.light = _FailingDomain("light")
    try:
        basement.basement_all_off()
    finally:
        builtins.light = real_light
    assert basement.BLACKOUT_IN_PROGRESS is False, "FAIL: all-off flag left set!"
    assert spy.was_called("switch", "turn_off", "switch.bias_lights"), "FAIL: bias lights left on!"
    print("  ✓ [Resilience] test_all_off_survives_an_offline_light PASSED")


def test_all_off_cancelled_midway_clears_its_flag():
    """Motion on the stairs can cancel all-off during its wait (it holds stair_timer)."""
    setup_clean_environment()

    class Cancelled(BaseException):
        pass

    def hook(seconds):
        raise Cancelled()
    mock_task.sleep_hook = hook
    try:
        basement.basement_all_off()
    except Cancelled:
        pass
    finally:
        mock_task.sleep_hook = None
    assert basement.BLACKOUT_IN_PROGRESS is False, "FAIL: all-off flag left set after a cancel!"
    print("  ✓ [Resilience] test_all_off_cancelled_midway_clears_its_flag PASSED")


def test_power_sweep_leaves_lights_on_for_someone_sitting_still():
    """The mmWave sees someone the stairs sensor can't: the sweep leaves the basement alone
    but still sweeps the bedroom (2026-12-22)."""
    for sensor in ("binary_sensor.theater_mmwave_sensor", "binary_sensor.mmwave_sensor_bar"):
        setup_clean_environment()
        state.set("binary_sensor.bottom_stairs", "off")
        state.set("binary_sensor.basement_stairs_door_sensor", "off")
        state.set(sensor, "on")
        basement.post_power_restoration_sweep()
        assert not spy.was_called("light", "turn_off", "light.theater_dimmer"), f"FAIL: swept with {sensor} on!"
        assert spy.was_called("light", "turn_off", "light.zigbee_bedroom_lights"), "FAIL: bedroom not swept!"
    print("  ✓ [PowerOutageSweep] test_power_sweep_leaves_lights_on_for_someone_sitting_still PASSED")


def test_goodnight_leaves_someone_in_the_basement_alone():
    """The bedroom's Goodnight button turned the basement off on someone sitting still in
    Daily Driver (2026-12-22). It still turns off a basement nobody is in."""
    real = getattr(builtins.pyscript, "basement_all_off", None)
    for sensor, stays_on in [("binary_sensor.theater_mmwave_sensor", True),
                             ("binary_sensor.mmwave_sensor_bar", True), (None, False)]:
        setup_clean_environment()
        state.set("light.zigbee_bedroom_lights", "on")
        state.set("binary_sensor.basement_lights_active", "on")
        # The bar sensor is unplugged: unavailable must not count as someone there.
        state.set("binary_sensor.mmwave_sensor_bar", "unavailable")
        if sensor:
            state.set(sensor, "on")
        called = []
        builtins.pyscript.basement_all_off = lambda: called.append(1)
        try:
            bedroom.bedroom_goodnight()
        finally:
            builtins.pyscript.basement_all_off = real
        assert bool(called) != stays_on, f"FAIL: {sensor}: basement lights {'cut' if called else 'left on'}!"
        assert spy.was_called("light", "turn_off", "light.zigbee_bedroom_lights"), "FAIL: bedroom lamps left on!"
    print("  ✓ [Bedroom] test_goodnight_leaves_someone_in_the_basement_alone PASSED")


if __name__ == "__main__":
    run_tests(globals(), "Basement lighting")
