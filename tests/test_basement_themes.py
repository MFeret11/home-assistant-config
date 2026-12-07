"""
Palettes and saved themes: the theme library, the editor, holiday patterns.

Run: python3 tests/test_basement_themes.py   (setup and mocks: tests/theater_harness.py)
"""
from theater_harness import (  # importing it installs the pyscript mocks
    basement,
    setup_clean_environment,
    spy,
    _fake_themes_file,
    _light_calls,
    _slot_ids,
    run_tests,
)


def _green_calls():
    return [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_on" and c["kwargs"].get("rgb_color")]


def test_no_palette_after_reload_means_white_stairs():
    """A reload with no painted palette must not fall back to Synthwave (pink stairs)."""
    setup_clean_environment()
    basement.restore_current_palette()
    assert basement.CURRENT_PALETTE == "normal", "FAIL: Reload picked a palette nobody chose!"
    state.set("input_select.basement_lighting_mode", "Social Mode")
    state.set("light.stairlights", "off")
    spy.clear()
    basement.stair_door_opened(old_value="off")
    assert not [c for c in _light_calls() if "hs_color" in c["kwargs"]], "FAIL: Stairs painted a color with no palette!"
    print("  ✓ [Palettes] test_no_palette_after_reload_means_white_stairs PASSED")


def test_christmas_alternates_bulb_by_bulb():
    """Holiday patterns paint each room bulb in turn (red, green, red...) and each stair bulb."""
    setup_clean_environment()
    spy.clear()
    basement.select_palette("christmas")
    assert state.get("input_select.basement_lighting_mode") == "Social Mode"
    assert state.get("sensor.basement_palette") == "christmas"
    hues = {c["kwargs"]["entity_id"]: c["kwargs"]["hs_color"][0] for c in _light_calls() if "hs_color" in c["kwargs"]}
    from basement_palettes import ROOM_BULBS, STAIR_BULBS
    for i, bulb in enumerate(ROOM_BULBS):
        assert hues.get(bulb) == (0 if i % 2 == 0 else 120), f"FAIL: {bulb} wrong Christmas color: {hues.get(bulb)}"
    assert [hues.get(b) for b in STAIR_BULBS] == [0, 120, 0], "FAIL: Stairs not red/green/red!"
    assert state.getattr("sensor.basement_palette", "label") == "Christmas"
    print("  ✓ [Palettes] test_christmas_alternates_bulb_by_bulb PASSED")


def _set_bulbs_for_save():
    state.set("light.bar_light_1", "on", {"color_mode": "hs", "hs_color": [0, 100], "brightness": 255})
    state.set("light.bar_light_2", "on", {"color_mode": "color_temp", "color_temp_kelvin": 2700, "brightness": 128})
    state.set("light.lounge_light_1", "off")
    state.set("light.stairlight_1", "on", {"color_mode": "hs", "hs_color": [120, 100], "brightness": 102})


def test_theme_library_search_tabs_and_pages():
    """The pop-up pills show the themes for the tab and search text, 12 per page."""
    setup_clean_environment()
    _fake_themes_file()
    # Enough of our own themes (listed after the built-ins, by name) to need two pages
    mine = {f"my_{n}": {"name": f"Party {n}", "bulbs": {"light.bar_light_1": {"hs_color": [n * 40, 80], "brightness_pct": 60}}}
            for n in range(1, 7)}
    basement.CUSTOM_THEMES = mine
    state.set("pyscript.basement_theme_tab", "all")
    basement._refresh_library()
    from basement_palettes import PALETTES
    teams = ["team_eagles", "team_flyers", "team_76ers", "team_phillies"]
    every = list(PALETTES.keys()) + teams + [f"my_{n}" for n in range(1, 7)]
    assert _slot_ids() == every[:12], "FAIL: First page isn't the first 12 themes!"
    assert state.get("pyscript.basement_theme_pager") == "on"
    basement.theme_page(1)
    assert _slot_ids() == every[12:], "FAIL: Second page wrong!"
    basement.theme_page(1)
    assert _slot_ids()[0] == "speakeasy", "FAIL: Paging doesn't wrap!"

    basement.select_theme_tab("holidays")
    assert _slot_ids()[0] == "christmas" and "speakeasy" not in _slot_ids()
    assert state.get("pyscript.basement_theme_pager") == "off"

    basement.CUSTOM_THEMES = {}
    basement.select_theme_tab("all")
    state.set("input_text.basement_theme_search", "MAS")
    basement.theme_search_changed()
    assert _slot_ids() == ["christmas"], f"FAIL: Search found {_slot_ids()}"
    state.set("input_text.basement_theme_search", "zzz")
    basement.theme_search_changed()
    assert state.get("pyscript.basement_theme_library") == "none"
    assert _slot_ids() == []

    state.set("input_text.basement_theme_search", "")
    basement.theme_search_changed()
    spy.clear()
    basement.select_theme_slot(1)
    assert state.get("sensor.basement_palette") == "speakeasy"
    assert state.get("input_select.basement_lighting_mode") == "Social Mode"
    print("  ✓ [Themes] test_theme_library_search_tabs_and_pages PASSED")


def test_new_theme_saved_and_recalled():
    """New from current lights: every bulb (color, white, off) saved to the file and painted back."""
    setup_clean_environment()
    disk = _fake_themes_file()
    _set_bulbs_for_save()
    basement.new_theme()
    assert state.get("pyscript.basement_theme_editor") == "new"
    state.set("input_text.basement_theme_name", "Movie Night")
    basement.save_theme()
    theme = disk["themes"]["my_1"]
    assert theme["name"] == "Movie Night"
    assert theme["bulbs"]["light.bar_light_1"] == {"hs_color": [0, 100], "brightness_pct": 100}
    assert theme["bulbs"]["light.bar_light_2"] == {"color_temp_kelvin": 2700, "brightness_pct": 50}
    assert theme["bulbs"]["light.lounge_light_1"] == {"off": True}
    assert "light.lounge_light_2" not in theme["bulbs"], "FAIL: Saved a bulb that isn't reporting!"
    assert theme["swatch"][0] == "255, 0, 0"
    assert state.get("sensor.basement_palette") == "my_1"
    assert state.get("pyscript.basement_theme_editor") == "off"

    # A reload reads it back from the file
    basement.CUSTOM_THEMES = {}
    basement.load_theme_library()
    assert "my_1" in basement.CUSTOM_THEMES
    basement.select_theme_tab("mine")
    assert _slot_ids() == ["my_1"]

    spy.clear()
    basement.select_palette("my_1")
    on = {c["kwargs"]["entity_id"]: c["kwargs"] for c in _light_calls()}
    assert on["light.bar_light_1"]["hs_color"] == [0, 100]
    assert on["light.bar_light_2"]["color_temp_kelvin"] == 2700
    assert on["light.stairlight_1"]["hs_color"] == [120, 100]
    assert spy.was_called("light", "turn_off", "light.lounge_light_1"), "FAIL: Saved-off bulb not turned off!"

    # Edit it, save as new: a copy, original untouched
    basement.edit_theme_slot(1)
    assert state.get("pyscript.basement_theme_editor") == "mine"
    basement.save_theme(as_new=True)
    assert disk["themes"]["my_2"]["name"] == "Movie Night (copy)"

    # Delete the copy
    basement.select_theme_tab("mine")
    slot = _slot_ids().index("my_2") + 1
    basement.edit_theme_slot(slot)
    basement.delete_theme()
    assert "my_2" not in disk["themes"] and "my_1" in disk["themes"]
    assert basement.CURRENT_PALETTE == "normal"
    print("  ✓ [Themes] test_new_theme_saved_and_recalled PASSED")


def test_edit_builtin_then_reset_to_original():
    """Editing Christmas saves an edited copy under the same id; Reset brings the original back."""
    setup_clean_environment()
    disk = _fake_themes_file()
    basement.select_theme_tab("holidays")
    basement.edit_theme_slot(1)  # Christmas
    assert state.get("pyscript.basement_theme_editor") == "builtin"
    _set_bulbs_for_save()  # changed by hand
    basement.save_theme()
    assert disk["themes"]["christmas"]["name"] == "Christmas"
    assert disk["themes"]["christmas"]["icon"] == "mdi:pine-tree"
    assert state.getattr("pyscript.basement_theme_slot_1")["edited"] is True
    spy.clear()
    basement.select_palette("christmas")
    on = {c["kwargs"]["entity_id"]: c["kwargs"] for c in _light_calls()}
    assert on["light.bar_light_2"].get("color_temp_kelvin") == 2700, "FAIL: Edited Christmas not used!"

    basement.edit_theme_slot(1)
    assert state.get("pyscript.basement_theme_editor") == "edited"
    spy.clear()
    basement.delete_theme()
    assert "christmas" not in disk["themes"]
    hues = {c["kwargs"]["entity_id"]: c["kwargs"].get("hs_color") for c in _light_calls()}
    assert hues["light.bar_light_2"] == [120, 100], "FAIL: Reset didn't repaint the original Christmas!"
    print("  ✓ [Themes] test_edit_builtin_then_reset_to_original PASSED")


def test_save_theme_needs_lights_and_survives_write_failure():
    setup_clean_environment()
    _fake_themes_file()
    basement.new_theme()
    basement.save_theme()
    assert spy.was_called("persistent_notification", "create"), "FAIL: Saved with every light off!"
    assert basement.CUSTOM_THEMES == {}

    def broken(path, themes):
        raise OSError("disk full")
    broken.test_fake = True
    basement.write_themes_file = broken
    _set_bulbs_for_save()
    spy.clear()
    basement.save_theme()
    assert basement.CUSTOM_THEMES == {}, "FAIL: Kept a theme the file never got!"
    assert spy.was_called("persistent_notification", "create")
    print("  ✓ [Themes] test_save_theme_needs_lights_and_survives_write_failure PASSED")


def test_every_palette_paints():
    """Every palette in the table produces commands and a dashboard swatch."""
    from basement_palettes import PALETTES, room_plan, stair_plan, swatch
    for pid, pal in PALETTES.items():
        assert room_plan(pal), f"FAIL: {pid} paints no room lights"
        assert stair_plan(pal), f"FAIL: {pid} has no stair color"
        assert swatch(pal), f"FAIL: {pid} has no swatch"
        assert pal["group"] in ("moods", "holidays"), f"FAIL: {pid} has no tab"
    print("  ✓ [Palettes] test_every_palette_paints PASSED")


def _bulb_calls(entity_id):
    return [c for c in spy.calls if c["domain"] == "light" and c["kwargs"].get("entity_id") == entity_id]


def test_editor_copy_a_color():
    """Copy a color: the first tap picks up a bulb's color; later taps paint it on
    bulbs and groups; Done (or closing the editor) stops it."""
    setup_clean_environment()
    basement.new_theme()
    state.set("light.bar_light_1", "on", {"color_mode": "hs", "hs_color": [300, 90], "brightness": 255})
    basement.theme_copy_start()
    assert state.get("pyscript.basement_theme_copy") == "pick"
    spy.clear()
    basement.theme_copy_tap(light="light.bar_light_1")
    assert state.get("pyscript.basement_theme_copy") == "paint"
    assert not _bulb_calls("light.bar_light_1"), "FAIL: picking a color changed the bulb"
    basement.theme_copy_tap(light="light.lounge_light_4")
    basement.theme_copy_tap(light="light.stairlights")
    for target in ("light.lounge_light_4", "light.stairlights"):
        call = _bulb_calls(target)[-1]
        assert call["kwargs"].get("hs_color") == [300, 90] and call["kwargs"].get("brightness_pct") == 100, \
            f"FAIL: {target} didn't get the copied color: {call}"
    spy.clear()
    basement.theme_copy_tap(light="light.theater_dimmer")
    assert not spy.calls, "FAIL: copy tool painted a light outside the basement themes"
    basement.close_theme_editor()
    assert state.get("pyscript.basement_theme_copy") == "off", "FAIL: closing the editor left the copy tool on"
    print("  ✓ [Themes] test_editor_copy_a_color PASSED")


def test_editor_repeat_pattern():
    """Repeat 2: Bar L and Bar R's colors alternate along the rest of the room."""
    setup_clean_environment()
    from basement_palettes import ROOM_BULBS
    state.set("light.bar_light_1", "on", {"color_mode": "hs", "hs_color": [0, 100], "brightness": 255})
    state.set("light.bar_light_2", "on", {"color_mode": "color_temp", "color_temp_kelvin": 3000, "brightness": 51})
    spy.clear()
    basement.theme_repeat_pattern(count=2)
    for i, bulb in enumerate(ROOM_BULBS[2:], start=2):
        call = _bulb_calls(bulb)[-1]["kwargs"]
        if i % 2 == 0:
            assert call.get("hs_color") == [0, 100], f"FAIL: {bulb} should be Bar L's red"
        else:
            assert call.get("color_temp_kelvin") == 3000 and call.get("brightness_pct") == 20, f"FAIL: {bulb} should be Bar R's white"
    assert not _bulb_calls("light.bar_light_1"), "FAIL: repeat changed the pattern's own bulbs"
    print("  ✓ [Themes] test_editor_repeat_pattern PASSED")


def test_sports_keeps_palette_picked_mid_game():
    """Team green lands once; a palette picked during the game survives later theater updates."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "off")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "sports")
    state.set("input_select.basement_lighting_mode", "Daily Driver")

    basement.theater_lighting_sync()
    assert _green_calls(), "FAIL: Sports did not paint team green!"

    basement.select_palette("synthwave")
    spy.clear()
    basement.theater_lighting_sync()
    assert not _green_calls(), "FAIL: Sports repainted green over the user's palette!"
    print("  ✓ [SportsEngine] test_sports_keeps_palette_picked_mid_game PASSED")


if __name__ == "__main__":
    run_tests(globals(), "Basement themes")
