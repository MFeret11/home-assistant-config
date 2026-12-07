"""
Team Lights: score celebrations per team and sport, the featured team, the
TV gate, sports themes and the sports stair light.

Run: python3 tests/test_team_lights.py   (setup and mocks: tests/theater_harness.py)
"""
import os
import re

from theater_harness import (  # importing it installs the pyscript mocks
    basement,
    EAGLES,
    FLYERS,
    mock_task,
    PHILLIES,
    pyscript_dir,
    setup_clean_environment,
    SIXERS,
    spy,
    team_lights,
    _fake_themes_file,
    _slot_ids,
    run_tests,
)


def test_overturned_touchdown_negative_delta_is_ignored():
    """Verify official review / stat correction (delta < 0) does not flash lights."""
    setup_clean_environment()
    state.set("sensor.philadelphia_eagles", "IN")
    
    # Score drops from 21 to 14 after review
    team_lights.on_score(EAGLES, "14", "21")
    mock_task.run_deferred_tasks()

    assert not spy.was_called("scene", "create"), "FAIL: Overturned touchdown triggered scene snapshot!"
    assert not spy.was_called("pyscript", "effect_eagles_chant"), "FAIL: Overturned touchdown fired chant!"
    print("  ✓ [Sports] test_overturned_touchdown_negative_delta_is_ignored PASSED")


def test_touchdown_delta_fires_eagles_chant():
    """Verify touchdown (+6 or +7 points) pulses brightness 6x and holds solid team green."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("sensor.philadelphia_eagles", "IN")
    state.set("light.zigbee_basement_lights", "on")

    # Touchdown (+7 points)
    team_lights.on_score(EAGLES, "7", "0")
    mock_task.run_deferred_tasks()

    # Verify pulsed calls occurred and ended holding solid team green at 100%
    pulse_calls = [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_on"]
    assert len(pulse_calls) >= 12, f"FAIL: Touchdown did not fire pulse sequence, got {len(pulse_calls)} calls!"
    green_calls = [c for c in pulse_calls if c["kwargs"].get("rgb_color") == EAGLES["color"]]
    assert len(green_calls) >= 12, f"FAIL: Expected Zigbee-safe solid green pulse calls, got {len(green_calls)}!"
    last_call = pulse_calls[-1]
    assert last_call["kwargs"].get("brightness_pct") == 100, "FAIL: Touchdown did not end holding 100% green!"
    assert last_call["kwargs"].get("rgb_color") == EAGLES["color"], "FAIL: Last call did not use team RGB!"
    print("  ✓ [Sports] test_touchdown_delta_fires_eagles_chant PASSED")


def test_manual_effect_eagles_chant_cadence():
    """Verify manual effect_eagles_chant service follows true cadence and holds solid green."""
    setup_clean_environment()
    basement.effect_eagles_chant()
    mock_task.run_deferred_tasks()

    pulse_calls = [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_on"]
    # 6 letter pulses (high+low = 12) + 2 syllable climax (3) + 1 final hold = 16 calls
    assert len(pulse_calls) >= 15, f"FAIL: Manual chant did not fire full cadence, got {len(pulse_calls)} calls!"
    green_calls = [c for c in pulse_calls if c["kwargs"].get("rgb_color") == basement.EAGLES_RGB]
    assert len(green_calls) >= 15, f"FAIL: Expected Zigbee-safe green pulse calls in manual chant, got {len(green_calls)}!"
    last_call = pulse_calls[-1]
    assert last_call["kwargs"].get("brightness_pct") == 100, "FAIL: Manual chant did not end holding 100% green!"
    assert last_call["kwargs"].get("rgb_color") == basement.EAGLES_RGB, "FAIL: Last call did not use team RGB!"
    print("  ✓ [Sports] test_manual_effect_eagles_chant_cadence PASSED")


def test_field_goal_delta_creates_snapshot_and_pulses():
    """Verify field goal (+3 points) pulses 3x and settles on solid team green without snapshot scene."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("sensor.philadelphia_eagles", "IN")
    state.set("light.zigbee_basement_lights", "on")

    # Field goal (+3 points)
    team_lights.on_score(EAGLES, "10", "7")
    mock_task.run_deferred_tasks()

    assert not spy.was_called("scene", "create"), "FAIL: Field goal created scene snapshot when none is expected!"
    pulse_calls = [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_on"]
    assert len(pulse_calls) >= 6, f"FAIL: Field goal did not fire pulse sequence, got {len(pulse_calls)} calls!"
    last_call = pulse_calls[-1]
    assert last_call["kwargs"].get("brightness_pct") == 100, "FAIL: Field goal did not end holding 100% green!"
    assert last_call["kwargs"].get("rgb_color") == EAGLES["color"], "FAIL: Last call did not use team RGB!"
    print("  ✓ [Sports] test_field_goal_delta_creates_snapshot_and_pulses PASSED")


def test_score_flash_skipped_when_lights_off():
    """Lights turned off by hand stay off through a touchdown, even with the TV on sports."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("sensor.philadelphia_eagles", "IN")
    state.set("light.zigbee_basement_lights", "off")

    team_lights.on_score(EAGLES, "7", "0")
    mock_task.run_deferred_tasks()

    assert not spy.was_called("light", "turn_on"), "FAIL: Touchdown turned hand-switched-off lights back on!"
    print("  ✓ [Sports] test_score_flash_skipped_when_lights_off PASSED")


def test_sports_green_not_repainted_after_lights_off():
    """Green paints once per sports session; TV updates after a manual off don't repaint."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on"), "FAIL: Sports did not paint team green!"
    assert state.get("pyscript.basement_social_source") == "sports"

    spy.calls.clear()
    state.set("light.zigbee_basement_lights", "off")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_on"), "FAIL: TV update repainted green after manual off!"
    print("  ✓ [Sports] test_sports_green_not_repainted_after_lights_off PASSED")


def _sports_game_day():
    setup_clean_environment()
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("sensor.theater_mode", "sports")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("light.stairlights", "off")


def test_sports_stairs_motion_lights_then_off():
    """Game day: motion at the foot of the stairs lights them green, then they go off."""
    _sports_game_day()
    basement.motion_at_foot_of_stairs("off")
    mock_task.run_deferred_tasks()
    on = [c for c in spy.calls if c["service"] == "turn_on" and c["kwargs"].get("entity_id") == "light.stairlights"]
    assert on and on[0]["kwargs"].get("hs_color") == EAGLES["light_colors"]["light.stairlights"]["hs_color"], "FAIL: Motion didn't light the stairs green!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Stairs stayed on after motion!"
    print("  ✓ [Sports] test_sports_stairs_motion_lights_then_off PASSED")


def test_sports_stairs_door_lights_then_off():
    """Game day: opening the door lights the stairs, and they don't stay on for good."""
    _sports_game_day()
    basement.stair_door_opened("off")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on", "light.stairlights"), "FAIL: Door didn't light the stairs!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Stairs stayed on after the door!"
    print("  ✓ [Sports] test_sports_stairs_door_lights_then_off PASSED")


def test_sports_paint_lights_stairs_then_times_out():
    """Sports start paints room and stairs green; the stairs then time out (5 min)."""
    _sports_game_day()
    state.set("pyscript.basement_sports_painted", "off")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on", "light.zigbee_basement_lights"), "FAIL: Room not painted!"
    assert spy.was_called("light", "turn_on", "light.stairlights"), "FAIL: Stairs not painted at game start!"
    assert spy.was_called("light", "turn_off", "light.stairlights"), "FAIL: Stairs never timed out!"
    assert not spy.was_called("light", "turn_off", "light.zigbee_basement_lights"), "FAIL: Room timed out in sports!"
    print("  ✓ [Sports] test_sports_paint_lights_stairs_then_times_out PASSED")


def test_score_flash_leaves_dark_stairs_off():
    """A score flash doesn't relight stairs that timed out."""
    _sports_game_day()
    state.set("sensor.philadelphia_eagles", "IN")
    state.set("light.zigbee_basement_lights", "on")
    team_lights.on_score(EAGLES, "7", "0")
    mock_task.run_deferred_tasks()
    assert spy.was_called("light", "turn_on", "light.zigbee_basement_lights"), "FAIL: Room didn't flash!"
    assert not spy.was_called("light", "turn_on", "light.stairlights"), "FAIL: Flash relit dark stairs!"
    print("  ✓ [Sports] test_score_flash_leaves_dark_stairs_off PASSED")


def test_score_flash_suppressed_when_game_not_in_progress():
    """Verify score change during PRE or POST does not flash lights."""
    setup_clean_environment()
    state.set("sensor.philadelphia_eagles", "POST")

    team_lights.on_score(EAGLES, "24", "17")
    mock_task.run_deferred_tasks()

    assert not spy.was_called("pyscript", "effect_eagles_chant"), "FAIL: Fired chant while game was POST!"
    assert not spy.was_called("scene", "create"), "FAIL: Created snapshot while game was POST!"
    print("  ✓ [Sports] test_score_flash_suppressed_when_game_not_in_progress PASSED")


def test_eagles_game_start_and_game_over_lifecycle():
    """Eagles act like every other team: nothing unless the TV is on sports, and no mode changes."""
    setup_clean_environment()

    # 1. Kickoff with the theater idle: lights and modes untouched
    state.set("sensor.philadelphia_eagles", "IN")
    team_lights.on_game_state(EAGLES, "IN", "PRE")
    team_lights.on_score(EAGLES, "7", "0")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("light", "turn_on"), "FAIL: Eagles kickoff touched lights with the theater idle!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Eagles kickoff changed the mode!"

    # 2. TV on sports with lights on: kickoff paints Kelly green
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    team_lights.on_game_state(EAGLES, "IN", "PRE")
    assert _room_calls()[-1]["kwargs"].get("rgb_color") == EAGLES["color"], "FAIL: Kickoff not Eagles green!"

    # 3. Game over: no lighting reset (the theater session end handles that)
    spy.clear()
    state.set("sensor.philadelphia_eagles", "POST")
    team_lights.on_game_state(EAGLES, "POST", "IN")
    mock_task.run_deferred_tasks()
    assert not spy.was_called("pyscript", "mood_reset_normal"), "FAIL: Game over reset the lights!"
    print("  ✓ [Sports] test_eagles_game_start_and_game_over_lifecycle PASSED")


def _go_live(team, sport_attrs=None):
    state.set(team["sensor"], "IN", new_attributes=sport_attrs or {})


def _room_calls():
    return [c for c in spy.calls if c["service"] == "turn_on"
            and c["kwargs"].get("entity_id") == "light.zigbee_basement_lights"]


def test_sixers_flash_only_on_threes():
    """Basketball: a 2 or a free throw does nothing; a 3 pulses the room in Sixers blue."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(SIXERS)
    team_lights.publish_featured()
    for new, old in (("2", "0"), ("3", "2")):
        team_lights.on_score(SIXERS, new, old)
    assert not _room_calls(), "FAIL: Sixers 2-pointer or free throw flashed the room!"
    team_lights.on_score(SIXERS, "6", "3")
    calls = _room_calls()
    assert len(calls) == 7, f"FAIL: Three-pointer should pulse 3x and settle, got {len(calls)} calls"
    assert all(c["kwargs"].get("rgb_color") == SIXERS["color"] for c in calls), "FAIL: Not Sixers color!"
    assert calls[-1]["kwargs"].get("brightness_pct") == 100
    print("  ✓ [TeamLights] test_sixers_flash_only_on_threes PASSED")


def test_sixers_and_one_three_counts_from_last_play():
    """A 4-point jump counts as a three only when ESPN's last play says so."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(SIXERS, {"last_play": "Tyrese Maxey makes free throw 1 of 1"})
    team_lights.publish_featured()
    team_lights.on_score(SIXERS, "14", "10")
    assert not _room_calls(), "FAIL: 2 + 2 flashed as a three!"
    _go_live(SIXERS, {"last_play": "Tyrese Maxey makes 26-foot three point jumper"})
    team_lights.on_score(SIXERS, "18", "14")
    assert _room_calls(), "FAIL: Three plus a quick bucket didn't flash!"
    print("  ✓ [TeamLights] test_sixers_and_one_three_counts_from_last_play PASSED")


def test_sport_without_a_rule_does_not_flash():
    """Each sport needs its own rule; an unknown sport doesn't fall back to flashing."""
    assert team_lights._celebration("lacrosse", 1) is None
    print("  ✓ [TeamLights] test_sport_without_a_rule_does_not_flash PASSED")


def test_score_flashes_switch_off_stops_every_flash():
    """Score flashes off: a touchdown with the TV on sports, or for the picked team, doesn't flash."""
    setup_clean_environment()
    state.set("input_boolean.team_lights_flashes", "off")
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(EAGLES)
    team_lights.publish_featured()
    team_lights.on_score(EAGLES, "7", "0")
    assert not _room_calls(), "FAIL: touchdown flashed with Score flashes off!"
    basement.select_palette("team_eagles")
    spy.clear()
    team_lights.on_score(EAGLES, "14", "7")
    assert not _room_calls(), "FAIL: picked team flashed with Score flashes off!"
    state.set("input_boolean.team_lights_flashes", "on")
    team_lights.on_score(EAGLES, "21", "14")
    assert _room_calls(), "FAIL: switch back on didn't bring flashes back"
    print("  ✓ [TeamLights] test_score_flashes_switch_off_stops_every_flash PASSED")


def test_flyers_goal_needs_tv_on_sports():
    """Teams stay quiet unless the theater is on sports."""
    setup_clean_environment()
    state.set("light.zigbee_basement_lights", "on")
    state.set("sensor.theater_mode", "movie")
    _go_live(FLYERS)
    team_lights.on_game_state(FLYERS, "IN", "PRE")
    team_lights.on_score(FLYERS, "1", "0")
    assert not spy.was_called("light", "turn_on"), "FAIL: Flyers recolored the room during a movie!"
    assert state.get("input_select.basement_lighting_mode") == "Daily Driver", "FAIL: Flyers took over the room!"

    state.set("sensor.theater_mode", "sports")
    team_lights.on_score(FLYERS, "2", "1")
    calls = _room_calls()
    assert len(calls) >= 15, f"FAIL: Hockey goal should get the big celebration, got {len(calls)} calls"
    assert calls[-1]["kwargs"].get("rgb_color") == FLYERS["color"]
    print("  ✓ [TeamLights] test_flyers_goal_needs_tv_on_sports PASSED")


def test_flyers_kickoff_never_turns_lights_on():
    """Kickoff recolors lit lights only; off stays off."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    _go_live(FLYERS)
    team_lights.on_game_state(FLYERS, "IN", "PRE")
    assert not spy.was_called("light", "turn_on"), "FAIL: Flyers kickoff turned lights on!"
    state.set("light.zigbee_basement_lights", "on")
    spy.clear()
    team_lights.on_game_state(FLYERS, "IN", "PRE")
    assert _room_calls()[-1]["kwargs"].get("rgb_color") == FLYERS["color"], "FAIL: Flyers kickoff not orange!"
    print("  ✓ [TeamLights] test_flyers_kickoff_never_turns_lights_on PASSED")


def test_featured_team_priority_playoffs_and_override():
    """Config order by default, playoffs first, and the dashboard pick wins while it's live."""
    setup_clean_environment()
    _go_live(SIXERS)
    _go_live(FLYERS)
    assert team_lights.pick_featured() is FLYERS, "FAIL: Flyers should outrank the Sixers by config order"
    _go_live(SIXERS, {"season": "post-season"})
    assert team_lights.pick_featured() is SIXERS, "FAIL: Playoff game should come first"
    _go_live(SIXERS, {"season": "regular-season"})
    state.set("input_select.featured_team", "76ers")
    assert team_lights.pick_featured() is SIXERS, "FAIL: Manual pick ignored"
    state.set("input_select.featured_team", "Phillies")
    assert team_lights.pick_featured() is FLYERS, "FAIL: Manual pick with no game should fall back to Auto"
    print("  ✓ [TeamLights] test_featured_team_priority_playoffs_and_override PASSED")


def test_only_featured_team_celebrates():
    """With two games on, the other team's scores don't flash."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(FLYERS)
    _go_live(PHILLIES)
    team_lights.publish_featured()
    team_lights.on_score(PHILLIES, "1", "0")
    assert not _room_calls(), "FAIL: Non-featured Phillies run flashed the room!"
    print("  ✓ [TeamLights] test_only_featured_team_celebrates PASSED")


def test_featured_switch_recolors_lit_room():
    """Picking another live team on the dashboard repaints the room in its color."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(FLYERS)
    _go_live(SIXERS)
    team_lights.publish_featured()
    state.set("input_select.featured_team", "76ers")
    team_lights._refresh_featured()
    assert state.get("pyscript.team_lights_featured") == "76ers"
    assert _room_calls()[-1]["kwargs"].get("rgb_color") == SIXERS["color"], "FAIL: Room not repainted Sixers blue!"
    print("  ✓ [TeamLights] test_featured_switch_recolors_lit_room PASSED")


def test_eagles_final_hands_room_to_live_flyers():
    """Eagles end while the Flyers play on TV: room goes Flyers orange, no lighting reset."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(EAGLES)
    _go_live(FLYERS)
    team_lights.publish_featured()
    state.set("sensor.philadelphia_eagles", "POST")
    team_lights.on_game_state(EAGLES, "POST", "IN")
    assert not spy.was_called("pyscript", "mood_reset_normal"), "FAIL: Eagles final reset the lights!"
    assert state.get("pyscript.team_lights_featured") == "Flyers"
    assert _room_calls()[-1]["kwargs"].get("rgb_color") == FLYERS["color"], "FAIL: Room not handed to Flyers!"
    print("  ✓ [TeamLights] test_eagles_final_hands_room_to_live_flyers PASSED")


def test_baseball_home_run_gets_big_celebration():
    """Baseball: a run pulses; a homer gets the big celebration."""
    assert team_lights._celebration("baseball", 1, "Bryson Stott singles to left") == "small"
    assert team_lights._celebration("baseball", 2, "Kyle Schwarber homers (31) on a fly ball") == "big"
    assert team_lights._celebration("football", 7) == "big"
    assert team_lights._celebration("football", 3) == "small"
    assert team_lights._celebration("basketball", 2) is None
    print("  ✓ [TeamLights] test_baseball_home_run_gets_big_celebration PASSED")


def test_fallback_art_files_exist():
    """Every fallback picture theater_posters.py names under FALLBACK_ART_DIR is in www/."""
    www = os.path.join(os.path.dirname(__file__), "..", "www", "theater", "fallback")
    with open(os.path.join(pyscript_dir, "modules", "theater_posters.py")) as f:
        names = set(re.findall(r"\{FALLBACK_ART_DIR\}/([\w.]+)", f.read()))
    assert names, "FAIL: no fallback art found in theater_posters.py"
    missing = sorted(n for n in names if not os.path.exists(os.path.join(www, n)))
    assert not missing, f"FAIL: fallback art missing from www/theater/fallback: {missing}"
    print("  ✓ [Theater] test_fallback_art_files_exist PASSED")


def test_espn_colors_pick_vivid_and_skip_placeholders():
    """No `color` set: use ESPN's most vivid color; gray pre-game placeholders are skipped."""
    assert team_lights.vivid_color(["#D3D3D3", "#D3D3D3"]) is None
    assert team_lights.vivid_color(["#000000", "#fe5823"]) == [255, 88, 35]
    team = {"sensor": "sensor.test_team", "name": "Test"}
    team_lights._espn_colors.clear()
    state.set("sensor.test_team", "IN", new_attributes={"team_colors": ["#fe5823", "#000000"]})
    assert team_lights.team_rgb(team) == [255, 88, 35]
    state.set("sensor.test_team", "PRE", new_attributes={"team_colors": ["#D3D3D3", "#D3D3D3"]})
    assert team_lights.team_rgb(team) == [255, 88, 35], "FAIL: Lost the real color before the next game"
    print("  ✓ [TeamLights] test_espn_colors_pick_vivid_and_skip_placeholders PASSED")


def test_config_contract_four_teams_share_tv_gate():
    """The real config: four teams in priority order, all gated on the TV being on sports,
    no team-specific behavior besides color."""
    assert [t["name"] for t in team_lights.TEAMS] == ["Eagles", "Flyers", "76ers", "Phillies"]
    assert team_lights.ONLY_WHEN == {"sensor.theater_mode": "sports"}
    for t in team_lights.TEAMS:
        assert "only_when" not in t, f"FAIL: {t['name']} has its own gate"
        assert set(t) <= {"name", "sensor", "color", "light_colors", "icon", "theme_colors", "solid_theme", "index"}, f"FAIL: {t['name']} has extra options {set(t)}"
    assert EAGLES["color"] == [0, 170, 35], "FAIL: Eagles lost Kelly green"
    print("  ✓ [TeamLights] test_config_contract_four_teams_share_tv_gate PASSED")


def test_kelly_green_override_beats_espn_color():
    """A configured color wins over ESPN's (midnight green), as RGB or hex; without one, ESPN's is used."""
    setup_clean_environment()
    espn = {"team_colors": ["#06424d", "#000000"]}
    state.set("sensor.philadelphia_eagles", "IN", new_attributes=espn)
    assert team_lights.team_rgb(EAGLES) == [0, 170, 35]
    assert team_lights.team_rgb({"sensor": "sensor.philadelphia_eagles", "color": "#00AA23"}) == [0, 170, 35]
    assert team_lights.team_rgb({"sensor": "sensor.philadelphia_eagles"}) == [20, 219, 255], "FAIL: ESPN fallback"
    print("  ✓ [TeamLights] test_kelly_green_override_beats_espn_color PASSED")


def test_master_gate_off_blocks_everything():
    """binary_sensor.basement_automation_allowed off: no kickoff paint, no celebration."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    state.set("binary_sensor.basement_automation_allowed", "off")
    _go_live(EAGLES)
    team_lights.on_game_state(EAGLES, "IN", "PRE")
    team_lights.on_score(EAGLES, "7", "0")
    assert not spy.was_called("light", "turn_on"), "FAIL: Lights changed with automation disallowed!"
    print("  ✓ [TeamLights] test_master_gate_off_blocks_everything PASSED")


def test_non_featured_kickoff_leaves_room_alone():
    """Sixers tip off during a Flyers game: room stays Flyers orange."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(FLYERS)
    team_lights.publish_featured()
    _go_live(SIXERS)
    team_lights.on_game_state(SIXERS, "IN", "PRE")
    assert not _room_calls(), "FAIL: Lower-priority kickoff repainted the room!"
    assert state.get("pyscript.team_lights_featured") == "Flyers"
    print("  ✓ [TeamLights] test_non_featured_kickoff_leaves_room_alone PASSED")


def test_lit_stairs_keep_tuned_hue_through_celebration():
    """Eagles touchdown with stairs lit: stairs pulse in their tuned hue, never the RGB."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    state.set("light.stairlights", "on")
    _go_live(EAGLES)
    team_lights.on_score(EAGLES, "7", "0")
    stairs = [c["kwargs"] for c in spy.calls if c["service"] == "turn_on" and c["kwargs"].get("entity_id") == "light.stairlights"]
    assert len(stairs) >= 15, f"FAIL: Stairs didn't pulse, got {len(stairs)}"
    assert all(k.get("hs_color") == [125, 100] and "rgb_color" not in k for k in stairs), "FAIL: Stair color changed!"
    assert all(k.get("brightness_pct") in (100, 15) for k in stairs), "FAIL: Stairs left the 15-100% range!"
    print("  ✓ [TeamLights] test_lit_stairs_keep_tuned_hue_through_celebration PASSED")


def test_score_during_movie_mode_ignored_for_eagles():
    """Eagles touchdown while a movie plays with lights on: nothing flashes."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("light.zigbee_basement_lights", "on")
    _go_live(EAGLES)
    team_lights.on_score(EAGLES, "7", "0")
    assert not spy.was_called("light", "turn_on"), "FAIL: Eagles flashed during a movie!"
    print("  ✓ [TeamLights] test_score_during_movie_mode_ignored_for_eagles PASSED")


def test_per_team_options_celebrate_false_and_gate_override():
    """celebrate: false silences a team; a team's own only_when ({} = always) replaces the shared one."""
    setup_clean_environment()
    state.set("light.zigbee_basement_lights", "on")
    quiet = dict(FLYERS, celebrate=False)
    always = dict(FLYERS, only_when={})
    _go_live(FLYERS)
    team_lights.publish_featured()
    state.set("sensor.theater_mode", "sports")
    team_lights.on_score(quiet, "1", "0")
    assert not _room_calls(), "FAIL: celebrate: false still flashed!"
    state.set("sensor.theater_mode", "off")
    assert team_lights._conditions_met(always) and not team_lights._conditions_met(FLYERS)
    print("  ✓ [TeamLights] test_per_team_options_celebrate_false_and_gate_override PASSED")


def test_manual_celebrate_service_uses_featured_color():
    """pyscript.team_lights_celebrate plays in the featured team's color."""
    setup_clean_environment()
    _go_live(PHILLIES)
    team_lights.publish_featured()
    team_lights.team_lights_celebrate(kind="small")
    calls = _room_calls()
    assert len(calls) == 7 and all(c["kwargs"].get("rgb_color") == PHILLIES["color"] for c in calls)
    print("  ✓ [TeamLights] test_manual_celebrate_service_uses_featured_color PASSED")


def test_theater_sports_paints_featured_team():
    """TV on sports during a Phillies game: room red, stairs get the RGB (no Eagles hue)."""
    setup_clean_environment()
    _go_live(PHILLIES)
    team_lights.publish_featured()
    state.set("sensor.theater_mode", "sports")
    basement.theater_lighting_sync()
    mock_task.run_deferred_tasks()
    assert _room_calls()[-1]["kwargs"].get("rgb_color") == PHILLIES["color"], "FAIL: Room not Phillies red!"
    stairs = [c for c in spy.calls if c["service"] == "turn_on" and c["kwargs"].get("entity_id") == "light.stairlights"]
    assert stairs and stairs[0]["kwargs"].get("rgb_color") == PHILLIES["color"], "FAIL: Stairs not Phillies red!"
    print("  ✓ [TeamLights] test_theater_sports_paints_featured_team PASSED")


def _room_bulb_calls():
    from basement_palettes import ROOM_BULBS
    return [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_on"
            and c["kwargs"].get("entity_id") in ROOM_BULBS]


def test_sports_themes_built_from_team_lights():
    """One Sports theme per team in sports.yaml: its colors bulb by bulb, the Eagles' stair hue."""
    setup_clean_environment()
    from basement_palettes import room_plan, stair_plan, swatch
    themes = basement._team_themes()
    assert list(themes) == ["team_eagles", "team_flyers", "team_76ers", "team_phillies"], list(themes)
    for pid, pal in themes.items():
        assert room_plan(pal) and stair_plan(pal) and swatch(pal), f"FAIL: {pid} doesn't paint"
        assert pal["group"] == "sports"
    eagles = room_plan(themes["team_eagles"])
    assert all(s["rgb_color"] == EAGLES["color"] for _, s in eagles), "FAIL: Eagles theme isn't solid Kelly green"
    assert all(s["rgb_color"] == FLYERS["color"] for _, s in room_plan(themes["team_flyers"])), "FAIL: Flyers not solid"
    phillies = room_plan(themes["team_phillies"])
    assert phillies[0][1]["rgb_color"] == PHILLIES["color"] and "color_temp_kelvin" in phillies[1][1], \
        "FAIL: team without theme_colors should alternate its color with white"
    sixers = room_plan(themes["team_76ers"])
    assert sixers[1][1]["rgb_color"] == [255, 20, 40], "FAIL: 76ers theme_colors not used"
    assert stair_plan(themes["team_eagles"])[0][1]["hs_color"] == [125, 100], "FAIL: Eagles stair hue lost"
    assert swatch(themes["team_eagles"])[0] == "0, 170, 35", "FAIL: swatch can't read rgb_color"

    state.set("pyscript.basement_theme_tab", "sports")
    basement._refresh_library()
    assert _slot_ids() == list(themes), f"FAIL: Sports tab shows {_slot_ids()}"
    print("  ✓ [SportsThemes] test_sports_themes_built_from_team_lights PASSED")


def test_sports_theme_picks_team_and_flashes_without_tv():
    """Picking the Eagles theme paints it, picks the Eagles, lets a touchdown flash
    with the TV off, and paints the theme back after."""
    setup_clean_environment()
    basement.select_palette("team_eagles")
    assert state.get("pyscript.team_lights_picked") == "Eagles", "FAIL: theme didn't pick the Eagles"
    assert state.get("input_select.featured_team") == "Eagles", "FAIL: featured_select not set"
    assert len(_room_bulb_calls()) == 9, "FAIL: theme didn't paint the room"

    state.set("sensor.theater_mode", "off")           # only_when fails...
    state.set("sensor.philadelphia_eagles", "IN")
    state.set("light.zigbee_basement_lights", "on")
    team_lights.publish_featured()
    spy.clear()
    team_lights.on_score(EAGLES, "7", "0")             # ...but the picked team still celebrates
    green = [c for c in spy.calls if c["kwargs"].get("rgb_color") == EAGLES["color"]
             and c["kwargs"].get("entity_id") == "light.zigbee_basement_lights"]
    assert len(green) >= 12, f"FAIL: picked team didn't celebrate ({len(green)} pulses)"
    assert state.get("pyscript.team_lights_celebration") == "off"

    spy.clear()
    basement.team_celebration_done()
    assert len(_room_bulb_calls()) == 9, "FAIL: theme not painted back after the flash"
    print("  ✓ [SportsThemes] test_sports_theme_picks_team_and_flashes_without_tv PASSED")


def test_other_team_not_picked_still_needs_tv():
    """With the Eagles picked, a Flyers goal with the TV off doesn't flash."""
    setup_clean_environment()
    basement.select_palette("team_eagles")
    state.set("sensor.theater_mode", "off")
    state.set("sensor.nhl_philadelphia_flyers", "IN")
    state.set("light.zigbee_basement_lights", "on")
    team_lights.publish_featured()
    spy.clear()
    team_lights.on_score(FLYERS, "1", "0")
    assert not spy.was_called("light", "turn_on"), "FAIL: unpicked team flashed without the TV on sports"
    print("  ✓ [SportsThemes] test_other_team_not_picked_still_needs_tv PASSED")


def test_kickoff_does_not_repaint_picked_theme():
    """Kickoff for the picked team leaves its two-color theme alone."""
    setup_clean_environment()
    basement.select_palette("team_eagles")
    state.set("sensor.theater_mode", "sports")
    state.set("light.zigbee_basement_lights", "on")
    spy.clear()
    state.set("sensor.philadelphia_eagles", "IN")
    team_lights.on_game_state(EAGLES, "IN", "PRE")
    assert not spy.was_called("light", "turn_on", "light.zigbee_basement_lights"), \
        "FAIL: kickoff painted solid green over the Eagles theme"
    print("  ✓ [SportsThemes] test_kickoff_does_not_repaint_picked_theme PASSED")


def test_other_theme_or_reset_clears_team_pick():
    """Leaving a Sports theme clears the pick and puts the featured team back to Auto."""
    setup_clean_environment()
    basement.select_palette("team_76ers")
    assert state.get("pyscript.team_lights_picked") == "76ers"
    basement.select_palette("speakeasy")
    assert state.get("pyscript.team_lights_picked") == "none", "FAIL: other theme kept the pick"
    assert state.get("input_select.featured_team") == "Auto"

    basement.select_palette("team_phillies")
    basement.mood_reset_normal()
    assert state.get("pyscript.team_lights_picked") == "none", "FAIL: reset kept the pick"

    # Not a team theme: a score flash ending changes nothing.
    spy.clear()
    basement.team_celebration_done()
    assert not _room_bulb_calls(), "FAIL: repainted with no team theme on"
    print("  ✓ [SportsThemes] test_other_theme_or_reset_clears_team_pick PASSED")


def test_editing_sports_theme_is_builtin():
    """Holding a Sports theme opens it as a built-in (Reset to original, not Delete)."""
    setup_clean_environment()
    _fake_themes_file()
    state.set("pyscript.basement_theme_tab", "sports")
    basement._refresh_library()
    basement.edit_theme_slot(1)
    assert state.get("pyscript.basement_theme_editor") == "builtin", state.get("pyscript.basement_theme_editor")
    print("  ✓ [Themes] test_editing_sports_theme_is_builtin PASSED")


def test_team_theme_survives_load_before_team_lights():
    """At startup basement.py may load before Team Lights publishes: the team theme
    and the pick are kept until the teams arrive."""
    setup_clean_environment()
    basement.select_palette("team_flyers")
    state._states.pop("pyscript.team_lights_teams", None)
    state._attrs.pop("pyscript.team_lights_teams", None)
    spy.clear()
    basement.restore_current_palette()
    basement._publish_palette_sensor(basement.CURRENT_PALETTE)
    assert basement.CURRENT_PALETTE == "team_flyers", "FAIL: team theme dropped at load"
    assert not spy.was_called("pyscript", "team_lights_pick"), "FAIL: pick cleared before teams arrived"
    assert state.get("pyscript.team_lights_picked") == "Flyers"

    team_lights.publish_teams()
    basement.team_list_changed()
    assert state.getattr("sensor.basement_palette").get("label") == "Flyers", "FAIL: label not filled in"
    print("  ✓ [SportsThemes] test_team_theme_survives_load_before_team_lights PASSED")


if __name__ == "__main__":
    run_tests(globals(), "Team Lights")
