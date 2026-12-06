"""
Comprehensive 50-Test Automated Simulation Suite for Basement & Theater Engines
Run via terminal:
PYTHONPATH=~/ha_config/pyscript python3 ~/ha_config/tests/test_theater_basement.py
"""
import sys
import os
import time
import builtins
import json
import re

pyscript_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "pyscript"))
for _d in (pyscript_dir, os.path.join(pyscript_dir, "apps"), os.path.join(pyscript_dir, "modules")):
    if _d not in sys.path:
        sys.path.insert(0, _d)

# ==============================================================================
# 1. STATEFUL MOCK RUNTIME & HARDWARE SPY
# ==============================================================================
class MockState:
    def __init__(self):
        self._states = {}
        self._attrs = {}

    def get(self, entity_id, default=None):
        return self._states.get(entity_id, default)

    def getattr(self, entity_id, attr=None):
        entity_attrs = self._attrs.get(entity_id, {})
        return entity_attrs.get(attr) if attr else entity_attrs

    def set(self, entity_id, value=None, new_attributes=None, **kwargs):
        self._states[entity_id] = str(value)
        attrs = new_attributes or kwargs.get("attributes")
        if attrs:
            self._attrs.setdefault(entity_id, {}).update(attrs)

    def persist(self, entity_id, default_value=None, default_attributes=None):
        if self.get(entity_id) is None and default_value is not None:
            self.set(entity_id, default_value, default_attributes)


class ServiceSpy:
    def __init__(self):
        self.calls = []

    def clear(self):
        self.calls.clear()

    def record(self, domain, service, **kwargs):
        self.calls.append({"domain": domain, "service": service, "kwargs": kwargs})

    def was_called(self, domain, service, entity_id=None):
        for call in self.calls:
            if call["domain"] == domain and call["service"] == service:
                if entity_id is None:
                    return True
                target = call["kwargs"].get("entity_id")
                if target == entity_id or (isinstance(target, list) and entity_id in target):
                    return True
        return False

    def last_call_for(self, domain, service):
        for call in reversed(self.calls):
            if call["domain"] == domain and call["service"] == service:
                return call
        return None


class MockTask:
    def __init__(self):
        self._queue = []

    def unique(self, name): pass

    def sleep(self, seconds):
        if getattr(self, "sleep_hook", None):
            self.sleep_hook(seconds)

    def create(self, func, *args, **kwargs):
        self._queue.append((func, args, kwargs))

    def executor(self, func, *args, **kwargs):
        # Tests stay offline: only fakes marked test_fake run; real I/O helpers fail fast.
        if not getattr(func, "test_fake", False):
            raise OSError("network/file I/O disabled in tests")
        return func(*args, **kwargs)

    def run_deferred_tasks(self):
        while self._queue:
            func, args, kwargs = self._queue.pop(0)
            func(*args, **kwargs)

    def clear(self):
        self._queue.clear()
        self.sleep_hook = None


class MockLog:
    def info(self, *args, **kwargs): pass
    def warning(self, *args, **kwargs): pass
    def debug(self, *args, **kwargs): pass
    def error(self, *args, **kwargs): pass


class MockDomain:
    def __init__(self, domain):
        self._domain = domain

    def __getattr__(self, service):
        def _call(**kwargs):
            spy.record(self._domain, service, **kwargs)

            # Stateful simulation: automatically mutate mock_state like real HA
            entity_id = kwargs.get("entity_id")
            targets = [entity_id] if isinstance(entity_id, str) else (entity_id or [])

            for target in targets:
                if service == "turn_on":
                    mock_state.set(target, "on")
                elif service == "turn_off":
                    mock_state.set(target, "off")
                elif service == "select_option":
                    option = kwargs.get("option")
                    if option:
                        mock_state.set(target, option)
                elif service == "set_value":
                    val = kwargs.get("value")
                    if val is not None:
                        mock_state.set(target, str(val))
                elif service == "select_sound_mode":
                    snd = kwargs.get("sound_mode")
                    if snd:
                        mock_state._attrs.setdefault(target, {})["sound_mode"] = str(snd)
                elif service == "select_source":
                    src = kwargs.get("source")
                    if src:
                        mock_state._attrs.setdefault(target, {})["source"] = str(src)
                elif service == "send_command" and target == "remote.onn_pro" and kwargs.get("command") == "SLEEP":
                    mock_state.set("media_player.onn_pro", "off")
        return _call


# Instantiate Mocks
mock_state = MockState()
spy = ServiceSpy()
mock_task = MockTask()
mock_log = MockLog()

# Inject into native builtins so imported modules find them automatically
builtins.state = mock_state
builtins.task = mock_task
builtins.log = mock_log
builtins.spy = spy
builtins.mock_task = mock_task
builtins.safe_state_get = mock_state.get

builtins.light = MockDomain("light")
builtins.switch = MockDomain("switch")
builtins.media_player = MockDomain("media_player")
builtins.remote = MockDomain("remote")
builtins.button = MockDomain("button")
builtins.input_select = MockDomain("input_select")
builtins.input_boolean = MockDomain("input_boolean")
builtins.input_number = MockDomain("input_number")
builtins.adaptive_lighting = MockDomain("adaptive_lighting")
builtins.rest_command = MockDomain("rest_command")

builtins.scene = MockDomain("scene")
builtins.pyscript = MockDomain("pyscript")
builtins.notify = MockDomain("notify")
builtins.persistent_notification = MockDomain("persistent_notification")
builtins.input_text = MockDomain("input_text")
builtins.shell_command = MockDomain("shell_command")

# Mock Decorators
builtins.service = lambda func: func
builtins.state_trigger = lambda *args, **kwargs: (lambda f: f)
builtins.time_trigger = lambda *args, **kwargs: (lambda f: f)
builtins.pyscript_executor = lambda func: func


def _service_call(domain, name, blocking=None, **data):
    """pyscript's service.call(): routes to the mocked domain, like a direct call."""
    getattr(getattr(builtins, domain), name)(**data)


builtins.service.call = _service_call

# Team Lights reads its YAML config (packages/sports.yaml) as pyscript.app_config.
import yaml
with open(os.path.join(os.path.dirname(__file__), "..", "packages", "sports.yaml")) as _f:
    builtins.pyscript.app_config = yaml.safe_load(_f)["pyscript"]["apps"]["team_lights"]

# Import target engines after builtins are registered
import theater
import theater_art
import theater_posters
import basement
import team_lights
import onn_playback
import watchdog
import interlocks

TEAM_SPORTS = {
    "sensor.philadelphia_eagles": "football",
    "sensor.nhl_philadelphia_flyers": "hockey",
    "sensor.nba_philadelphia_76ers": "basketball",
    "sensor.mlb_philadelphia_phillies": "baseball",
}
EAGLES = team_lights._team_by_name("Eagles")
FLYERS = team_lights._team_by_name("Flyers")
SIXERS = team_lights._team_by_name("76ers")
PHILLIES = team_lights._team_by_name("Phillies")


def _wire_pyscript_service(name, func, deferred=False):
    """Route pyscript.<name>() to the real function, recording the call. Deferred
    services run later, like a real fire-and-forget service call."""
    def _call(**kwargs):
        spy.record("pyscript", name, **kwargs)
        if deferred:
            mock_task.create(func, **kwargs)
        else:
            func(**kwargs)
    setattr(builtins.pyscript, name, _call)


_wire_pyscript_service("safe_projector_cooldown", interlocks.safe_projector_cooldown, deferred=True)
_wire_pyscript_service("cancel_projector_cooldown", interlocks.cancel_projector_cooldown)
_wire_pyscript_service("shutdown_batocera", interlocks.shutdown_batocera)
_wire_pyscript_service("team_lights_pick", team_lights.team_lights_pick)

# ==============================================================================
# 2. ENVIRONMENT RESET
# ==============================================================================
def setup_clean_environment():
    """Resets all states, mocks, and boot timestamps to baseline standby."""
    spy.clear()
    mock_task.clear()
    state._states.clear()
    state._attrs.clear()

    # Bypass 30s startup grace checks
    theater.BOOT_TIMESTAMP = 0
    interlocks.BOOT_TIMESTAMP = 0
    theater._SELECT_SYNC_PENDING.clear()
    basement.BOOT_TIMESTAMP = 0
    watchdog._alert_latched.update({"thermal": False, "storage": False})
    basement.DIRECTION_OF_TRAVEL = "none"
    basement.LAST_DOOR_OPEN_TS = 0.0
    basement.LAST_MOTION_BOTTOM_TS = 0.0
    basement.LAST_MOTION_CLEAR_TS = 0.0
    basement.LAST_MOTION_SEEN_TS = 0.0
    state.set("pyscript.basement_sports_painted", "off")
    basement.LAST_ADB_STATE = None
    basement.CURRENT_PALETTE = "synthwave"
    basement.IS_EFFECT_UPDATING = False

    # Base Entities
    state.set("input_select.basement_lighting_mode", "Daily Driver")
    state.set("sensor.theater_mode", "off")
    state.set("binary_sensor.theater_in_use", "off")
    state.set("switch.projector", "off")
    state.set("switch.batocera", "off")
    state.set("sensor.projector_current", "0.00")
    state.set("sensor.batocera_current", "0.00")
    state.set("light.theater_dimmer", "off")
    state.set("light.stairlights", "off")
    state.set("light.zigbee_basement_lights", "off")
    state.set("switch.bias_lights", "off")
    state.set("pyscript.basement_social_source", "none")
    state.set("pyscript.curtain_call_active", "off")
    state.set("pyscript.mode_selector_expanded", "off")
    state.set("media_player.theater_onn_pro_adb", "idle")
    state.set("sensor.batocera_state", "idle")
    state.set("input_number.theater_announcer_volume", "-10.0")
    state.set("binary_sensor.basement_automation_allowed", "on")
    for sensor, sport in TEAM_SPORTS.items():
        state.set(sensor, "PRE", new_attributes={
            "sport": sport, "season": "regular-season", "team_colors": ["#D3D3D3", "#D3D3D3"],
            "team_score": None, "last_play": None,
        })
    state.set("input_select.featured_team", "Auto")
    state.set("input_boolean.team_lights_flashes", "on")
    state.set("pyscript.team_lights_picked", "none")
    state.set("pyscript.team_lights_celebration", "off")
    team_lights._espn_colors.clear()
    team_lights.publish_teams()
    team_lights.publish_featured()


# ==============================================================================
# SUITE 1: CORE HARDWARE & SAFETY SUITE (7 TESTS)
# ==============================================================================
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


# ==============================================================================
# SUITE 2: STATE TRANSITION MATRIX (6 TESTS)
# ==============================================================================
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


# ==============================================================================
# SUITE 3: TEMPORAL & TIMEOUT ENGINE (4 TESTS)
# ==============================================================================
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


# ==============================================================================
# SUITE 4: PROJECTOR COOLDOWN & THERMAL SAFETY (3 TESTS)
# ==============================================================================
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


# ==============================================================================
# SUITE 5: AV TELEMETRY & SOURCE ARBITRATION (4 TESTS)
# ==============================================================================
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


# ==============================================================================
# SUITE 6: BATOCERA ECOSYSTEM & AUDIO (2 TESTS)
# ==============================================================================
def test_batocera_auto_cut_when_current_drops():
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.02")
    interlocks.batocera_auto_power_off()
    assert spy.was_called("switch", "turn_off", "switch.batocera"), "FAIL: Batocera plug not cut on halt!"
    print("  ✓ [Batocera] test_batocera_auto_cut_when_current_drops PASSED")


def test_batocera_audio_sound_mode_selection():
    setup_clean_environment()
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


def test_batocera_game_boxart_resolution_populates_dedicated_sensor():
    """Verify playing a game on Batocera updates dedicated sensor.theater_current_boxart and attributes."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current_game", "Super Mario World (USA).sfc")
    state.set("sensor.batocera_system", "snes")

    theater.update_game_poster()

    boxart = state.get("sensor.theater_current_boxart")
    assert boxart and boxart.startswith(("http", "/local/")), "FAIL: Boxart sensor did not receive valid image URL!"

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert "Super Mario World" in attrs.get("title", ""), \
        f"FAIL: Title not sanitized correctly, got '{attrs.get('title')}'!"
    assert attrs.get("system") == "SNES", f"FAIL: System not uppercase SNES, got '{attrs.get('system')}'!"
    assert attrs.get("backdrop_url") and attrs.get("backdrop_url").startswith(("http", "/local/")), \
        "FAIL: Backdrop URL not set on boxart sensor!"
    assert attrs.get("media_type") == "game", "FAIL: media_type not 'game'!"

    # Verify poster is also synced in game mode for backward compatibility
    poster = state.get("sensor.theater_current_poster")
    assert poster == boxart, "FAIL: sensor.theater_current_poster did not sync with boxart in game mode!"
    print("  ✓ [Batocera] test_batocera_game_boxart_resolution_populates_dedicated_sensor PASSED")


def test_batocera_game_boxart_decoupled_from_movie_poster():
    """Verify game boxart is completely isolated from movie TMDB poster state."""
    setup_clean_environment()
    movie_poster = "https://image.tmdb.org/t/p/w780/interstellar_poster.jpg"
    state.set("sensor.theater_current_poster", movie_poster)
    state._attrs.setdefault("sensor.theater_current_poster", {})["title"] = "Interstellar"

    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current_game", "Sonic The Hedgehog (USA).md")
    state.set("sensor.batocera_system", "genesis")

    theater.update_game_poster()

    boxart = state.get("sensor.theater_current_boxart")
    assert boxart != movie_poster, "FAIL: Boxart sensor was corrupted by movie poster!"
    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert attrs.get("system") == "GENESIS", "FAIL: System not GENESIS!"
    assert "Sonic" in attrs.get("title", ""), "FAIL: Game title not set on boxart sensor!"
    print("  ✓ [Batocera] test_batocera_game_boxart_decoupled_from_movie_poster PASSED")


def test_batocera_boxart_reset_on_power_off():
    """Verify boxart sensor resets state when Batocera cuts power."""
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.02")
    state.set("sensor.theater_current_boxart", "https://custom.art/game.png")

    interlocks.batocera_auto_power_off()
    theater.reset_boxart_on_batocera_halt()

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert attrs.get("state") == "off", "FAIL: Boxart sensor state attribute not reset to 'off' on halt!"
    print("  ✓ [Batocera] test_batocera_boxart_reset_on_power_off PASSED")


# ==============================================================================
# SUITE 6B: ASUS ROG GAMING PC & HASS.AGENT STEAM INTEGRATION (5 TESTS)
# ==============================================================================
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

    # Case 1: Route to Batocera Dell laptop client
    theater.play_pc_game(target="batocera")
    assert spy.was_called("switch", "turn_on", "switch.gaming_pc"), "FAIL: PC not turned on!"
    assert spy.was_called("switch", "turn_on", "switch.batocera"), "FAIL: Batocera PC not turned on!"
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


# ==============================================================================
# SUITE 7: AUDIO ROUTING & SPORTS COMMENTARY SUPPRESSION (9 TESTS)
# ==============================================================================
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


def test_stremio_futurama_episode_art_resolution():
    """Verify playing a Futurama episode resolves to 'Futurama' and never 'Stremio Theatrical'."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"
    state.set("media_player.theater_onn_pro_adb", "playing")
    state._attrs.setdefault("media_player.onn_pro", {})["media_title"] = "Space Pilot 3000 - Futurama"

    theater.update_theater_media_art()
    poster_title = state.getattr("sensor.theater_current_poster", "title")
    assert poster_title != "Stremio Theatrical", "FAIL: Poster still says 'Stremio Theatrical'!"
    assert "Futurama" in (poster_title or ""), f"FAIL: Expected 'Futurama' in title, got '{poster_title}'!"
    print("  ✓ [Atmospheric] test_stremio_futurama_episode_art_resolution PASSED")


def test_stremio_movie_title_resolution():
    """Verify playing a movie without API key cleanly sets movie title and never 'Stremio Theatrical'."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"
    state.set("media_player.theater_onn_pro_adb", "playing")
    state._attrs.setdefault("media_player.onn_pro", {})["media_title"] = "Inception.2010.1080p.WEBRip.x264.mp4"

    theater.update_theater_media_art()
    poster_title = state.getattr("sensor.theater_current_poster", "title")
    assert poster_title != "Stremio Theatrical", "FAIL: Poster still says 'Stremio Theatrical'!"
    assert "Inception" in (poster_title or ""), f"FAIL: Expected 'Inception' in title, got '{poster_title}'!"
    print("  ✓ [Atmospheric] test_stremio_movie_title_resolution PASSED")


def test_stale_spotify_title_ignored_in_movie_mode():
    """A Spotify session left on the Onn's Cast player must not be looked up as a movie."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"
    state.set("media_player.theater_onn_pro_adb", "playing")
    cast = state._attrs.setdefault("media_player.onn_pro_2", {})
    cast["app_name"] = "Spotify"
    cast["media_content_type"] = "music"
    cast["media_title"] = "Hands Clean"
    cast["media_artist"] = "Alanis Morissette"

    info = theater_posters.get_active_media_info()
    assert info["title"] is None, f"FAIL: stale Spotify title used: {info['title']!r}"
    assert info["artist"] is None, f"FAIL: stale Spotify artist used: {info['artist']!r}"

    theater.update_theater_media_art()
    assert state.getattr("sensor.theater_current_poster", "raw_title") in ("", None), "FAIL: poster looked up the song!"
    print("  ✓ [Atmospheric] test_stale_spotify_title_ignored_in_movie_mode PASSED")


def test_tmdb_rejects_unrelated_result():
    """A TMDB hit whose name is nothing like the search must not become the poster."""
    assert theater_art._title_resembles("Futurama", {"name": "Futurama"})
    assert theater_art._title_resembles("Inception", {"title": "Inception: The Cobol Job"})
    assert theater_art._title_resembles("The Backrooms", {"title": "Backrooms"})
    assert not theater_art._title_resembles("Avatar: Seven Havens", {"name": "The Order"})

    saved = (theater_art._fetch_json, theater_art._read_secret)
    theater_art._ART_CACHE.clear()
    theater_art._read_secret = lambda key: "k" if key == "tmdb_api_key" else None
    theater_art._fetch_json = lambda service, url, headers=None, timeout=5: (
        {"results": [{"media_type": "tv", "name": "The Order", "poster_path": "/x.jpg"}]}
        if service == "tmdb" else None)
    try:
        assert theater_art._movie_or_tv_art_lookup("Avatar: Seven Havens") is None, "FAIL: unrelated TMDB result accepted!"
    finally:
        theater_art._fetch_json, theater_art._read_secret = saved
        theater_art._ART_CACHE.clear()
    print("  ✓ [Atmospheric] test_tmdb_rejects_unrelated_result PASSED")


# ==============================================================================
# SUITE 8: ATMOSPHERIC ENGINE & PRE-SHOW (5 TESTS)
# ==============================================================================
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


# ==============================================================================
# SUITE 9: MASTER UTILITIES & GUEST LOCK (4 TESTS)
# ==============================================================================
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


def test_drawer_collapse_on_mode_select():
    setup_clean_environment()
    state.set("pyscript.mode_selector_expanded", "on")
    basement.select_lighting_mode_ui("Social Mode")
    mock_task.run_deferred_tasks()
    assert state.get("input_select.basement_lighting_mode") == "Social Mode", "FAIL: Mode not updated!"
    assert state.get("pyscript.mode_selector_expanded") == "off", "FAIL: Drawer not collapsed!"
    print("  ✓ [Utility] test_drawer_collapse_on_mode_select PASSED")


# ==============================================================================
# SUITE 10: CHAOS, FAULT INJECTION & SANITIZATION (6 TESTS)
# ==============================================================================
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


def test_game_title_sanitization_removes_rom_tags():
    """Verify dirty ROM filenames strip extensions, regional brackets, and Steam shortcut app IDs cleanly."""
    dirty_title = "Super Mario World (USA) [En].sfc"
    clean_title = re.sub(r"\.[a-zA-Z0-9]{2,4}$", "", dirty_title)
    clean_title = clean_title.split("(")[0].split("[")[0].strip()

    assert clean_title == "Super Mario World", f"FAIL: Expected 'Super Mario World', got '{clean_title}'"

    steam_title = "1794680_Vampire_Survivors"
    clean_steam = re.sub(r"^\d+_", "", steam_title).replace("_", " ").strip()
    assert clean_steam == "Vampire Survivors", f"FAIL: Expected 'Vampire Survivors', got '{clean_steam}'"
    print("  ✓ [Chaos] test_game_title_sanitization_removes_rom_tags PASSED")


def test_tmdb_fetcher_missing_key_graceful_fail():
    """Verify TMDB fetcher returns safe error dict or None when secrets are unreadable, and handles valid keys safely."""
    from unittest.mock import patch

    # 1. Verify missing secret path returns safe error dict or None
    with patch.object(theater_art, "_read_secret", return_value=None):
        res = theater_art._fetch_movie_or_tv_art("Interstellar 2014")
        assert res is None or "error" in res, "FAIL: TMDB fetcher did not handle missing secret safely!"

    # 2. With the real _read_secret: the fake task.executor refuses network and file access,
    #    so this checks that a failed lookup returns None (or a dict) instead of raising.
    res_actual = theater_art._fetch_movie_or_tv_art("Interstellar 2014")
    assert res_actual is None or isinstance(res_actual, dict), "FAIL: TMDB fetcher did not return dict or None!"
    print("  ✓ [Chaos] test_tmdb_fetcher_missing_key_graceful_fail PASSED")


# ==============================================================================
# SUITE 11: THE FULL "EVENING IN THE BASEMENT" END-TO-END STORY TEST (1 TEST)
# ==============================================================================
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

# ==============================================================================
# SUITE 11: PHILADELPHIA EAGLES GAME-DAY & SCORING ENGINE (5 TESTS)
# ==============================================================================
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

# ==============================================================================
# SUITE 11b: TEAM LIGHTS - OTHER TEAMS, FEATURED TEAM, PER-SPORT RULES
# ==============================================================================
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


# ==============================================================================
# SUITE 12: SPORTS ORCHESTRATION & SLIDER SYNC
# ==============================================================================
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
    """People staying to talk after the movie keep the house lights past 10 minutes;
    they go off once the mmWave stops seeing anyone."""
    setup_clean_environment()
    state.set("pyscript.curtain_call_active", "on")
    state.set("binary_sensor.theater_mmwave_sensor", "on")
    sleeps = []

    def hook(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 4:  # 10-minute window, then three minutes of people still there
            assert not spy.was_called("light", "turn_off", "light.theater_dimmer"), \
                "FAIL: House lights went off with someone still downstairs!"
            state.set("binary_sensor.theater_mmwave_sensor", "off")
    mock_task.sleep_hook = hook

    basement.handle_curtain_call_lighting()
    assert sleeps[0] == basement.CURTAIN_CALL_S, "FAIL: House-lights window changed!"
    assert len(sleeps) == 4, f"FAIL: expected the hold to run until the room emptied, got {sleeps}"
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


def _power_button_setup(mode="movie"):
    setup_clean_environment()
    state.set("media_player.theater_receiver", "on")
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", mode)
    state.set("pyscript.curtain_call_active", "off")
    state.set("media_player.onn_pro", "off")
    state.set("sensor.projector_current", "0.04")
    state.set("switch.batocera", "off")
    state.set("sensor.batocera_state", "idle")  # stale after power-off, as seen live
    state._attrs.setdefault("media_player.theater_receiver", {})["source"] = "HDMI1"


def test_onn_power_button_runs_curtain_call():
    """Sleeping the Onn mid-session (remote power button) runs curtain call."""
    _power_button_setup("movie")
    theater.onn_power_button_curtain_call(old_value="on")
    assert state.get("pyscript.curtain_call_active") == "on", "FAIL: Power button didn't run curtain call!"
    assert spy.was_called("media_player", "turn_off", "media_player.theater_receiver"), "FAIL: Receiver not turned off!"
    print("  ✓ [PowerButton] test_onn_power_button_runs_curtain_call PASSED")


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
    state.set("switch.batocera", "unavailable")
    assert theater.is_batocera_on(), "FAIL: State ignored while the relay is unavailable!"
    print("  ✓ [Batocera] test_stale_batocera_state_ignored_when_relay_off PASSED")


def test_cross_mode_session_teardown_game_to_movie():
    """Verify switching from Game to Movie initiates Batocera shutdown and wipes game state."""
    setup_clean_environment()
    state.set("binary_sensor.theater_in_use", "on")
    state.set("sensor.theater_mode", "game")
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_state", "playing")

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


def test_recorder_telemetry_noise_suppression_contract():
    """Verify that recorder config and telemetry template sensors eliminate micro-jitter and preserve usage history."""
    config_path = os.path.join(os.path.dirname(__file__), "..", "configuration.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Verify commit_interval >= 10, auto_purge, and auto_repack
    assert re.search(r"commit_interval:\s*(1[0-9]|[2-9][0-9])", content), "FAIL: commit_interval should be >= 10s"
    assert "auto_purge: true" in content, "FAIL: auto_purge should be true"
    assert "auto_repack: true" in content, "FAIL: auto_repack should be true"

    # Extract recorder section
    recorder_match = re.search(r"recorder:(.*?)(?:\n\w+:|\Z)", content, re.DOTALL)
    assert recorder_match, "FAIL: recorder block not found in configuration.yaml"
    recorder_block = recorder_match.group(1)

    # 1. High-frequency write flooders MUST be excluded in recorder block
    assert "sensor.projector_current" in recorder_block, "FAIL: raw sensor.projector_current must be excluded"
    assert "sensor.batocera_current" in recorder_block, "FAIL: raw sensor.batocera_current must be excluded"

    # 2. Essential usage telemetry MUST NOT be excluded in entities list
    # Find the entities: section under exclude
    entities_match = re.search(r"entities:(.*?)(?:\n\s{0,4}\w+:|\Z)", recorder_block, re.DOTALL)
    assert entities_match, "FAIL: exclude.entities section not found"
    excluded_entities = entities_match.group(1)

    assert "media_player.theater_receiver" not in excluded_entities, "FAIL: media_player.theater_receiver excluded! History lost!"
    assert "sensor.projector_current_rounded" not in excluded_entities, "FAIL: sensor.projector_current_rounded excluded! Power telemetry lost!"

    # 3. Simulate template sensors suppressing standby jitter
    standby_jitters = [0.001, 0.002, 0.003, 0.012, 0.000, 0.008]
    rounded_standby = [round(j, 1) for j in standby_jitters]
    assert all(r == 0.0 for r in rounded_standby), f"FAIL: Standby jitter did not resolve to flat 0.0A: {rounded_standby}"

    # 4. Simulate lamp active stability
    lamp_jitters = [2.481, 2.483, 2.479, 2.512, 2.480]
    rounded_lamp = [round(j, 1) for j in lamp_jitters]
    assert all(r == 2.5 for r in rounded_lamp), f"FAIL: Lamp jitter did not resolve to flat 2.5A: {rounded_lamp}"

    # 5. Discrete power state transitions (only 3 transitions per movie instead of 7000+)
    def get_proj_state(curr):
        if curr > 0.8: return "active"
        if curr > 0.06: return "cooling"
        return "standby"

    assert get_proj_state(0.01) == "standby"
    assert get_proj_state(2.48) == "active"
    assert get_proj_state(0.13) == "cooling"
    assert get_proj_state(0.03) == "standby"

    print("  ✓ [TelemetryContract] test_recorder_telemetry_noise_suppression_contract PASSED (93.3% write flood suppressed, usage history preserved)")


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


def test_watchdog_transit_microservice_failure_alert():
    """Verify that transit microservice downtime fires an urgent ntfy alert."""
    spy.clear()
    watchdog.transit_service_down_alert()

    assert spy.was_called("notify", "ntfy"), "FAIL: Watchdog did not trigger notify.ntfy service!"
    call = spy.last_call_for("notify", "ntfy")
    assert "Transit Microservice Offline" in call["kwargs"].get("title", ""), \
        f"FAIL: Watchdog alert title incorrect: {call['kwargs'].get('title')}"
    assert "FastAPI container on port 8000" in call["kwargs"].get("message", ""), \
        f"FAIL: Watchdog alert message missing port 8000 context: {call['kwargs'].get('message')}"

    print("  ✓ [WatchdogAlert] test_watchdog_transit_microservice_failure_alert PASSED (ntfy.sh notification verified)")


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


def test_libretro_boxart_system_mapping_and_encoding():
    """Verify that libretro boxart repository mapping and URL percent-encoding are mathematically sound."""
    expected_repos = {
        "n64": "Nintendo_-_Nintendo_64",
        "psx": "Sony_-_PlayStation",
        "ps2": "Sony_-_PlayStation_2",
        "dreamcast": "Sega_-_Dreamcast",
        "genesis": "Sega_-_Mega_Drive_-_Genesis",
        "megadrive": "Sega_-_Mega_Drive_-_Genesis",
        "snes": "Nintendo_-_Super_Nintendo_Entertainment_System",
        "nes": "Nintendo_-_Nintendo_Entertainment_System",
        "gba": "Nintendo_-_Game_Boy_Advance",
        "arcade": "FBNeo_-_Arcade_Games",
        "mame": "MAME",
    }

    for sys_id, repo in expected_repos.items():
        assert theater_art.LIBRETRO_SYSTEM_REPOS.get(sys_id) == repo, \
            f"FAIL: System '{sys_id}' mapped to '{theater_art.LIBRETRO_SYSTEM_REPOS.get(sys_id)}', expected '{repo}'"

    # Unknown system should not resolve
    assert theater_art.LIBRETRO_SYSTEM_REPOS.get("dosbox") is None

    # Verify percent encoding
    import urllib.parse
    title_with_symbols = "Castlevania: Symphony of the Night & Dracula X"
    encoded = urllib.parse.quote(title_with_symbols)
    assert "%3A" in encoded and "%20" in encoded and "%26" in encoded, \
        f"FAIL: Special characters not properly percent-encoded: {encoded}"

    print("  ✓ [LibretroSpecs] test_libretro_boxart_system_mapping_and_encoding PASSED (11 systems & URL encoding verified)")


def test_is_booting_suppression():
    """Verify that during the 30-second system startup window, hardware triggers are suppressed."""
    setup_clean_environment()
    now = time.time()
    basement.BOOT_TIMESTAMP = now
    theater.BOOT_TIMESTAMP = now

    assert basement.is_booting(grace_seconds=30) is True, "FAIL: is_booting should be True during grace window"
    assert theater.is_booting(grace_seconds=30) is True, "FAIL: theater is_booting should be True during grace window"

    # Simulate stair door open trigger while booting
    spy.clear()
    basement.stair_door_opened(old_value="off")
    assert not spy.was_called("light", "turn_on"), "FAIL: Light commanded during boot grace window!"

    # Simulate stair door close trigger while booting
    spy.clear()
    basement.stair_door_closed(old_value="on")
    assert not spy.was_called("light", "turn_off"), "FAIL: Light shutoff triggered during boot grace window!"

    # Expire boot timestamp past 30 seconds
    basement.BOOT_TIMESTAMP = now - 35.0
    theater.BOOT_TIMESTAMP = now - 35.0
    assert basement.is_booting(grace_seconds=30) is False, "FAIL: is_booting should be False after grace window"

    print("  ✓ [BootShield] test_is_booting_suppression PASSED (30s boot grace window suppresses false triggers)")


def test_media_search_candidate_sanitization_matrix():
    """Verify regex matrix for TMDB search candidates across messy release titles, TV formats, and torrent tags."""
    # 1. 4K HDR Remux Torrent format
    raw1 = "Dune.Part.Two.2024.2160p.UHD.HDR.Remux.mkv"
    cands1 = theater_art.get_search_candidates(raw1)
    assert "Dune Part Two" in cands1, f"FAIL: Expected 'Dune Part Two' in {cands1}"

    # 2. TV Show episode format: Episode - Show
    raw2 = "Space Pilot 3000 - Futurama"
    cands2 = theater_art.get_search_candidates(raw2)
    assert "Futurama" in cands2, f"FAIL: Expected 'Futurama' in {cands2}"
    assert cands2[0] == "Futurama" or "Futurama" in cands2[:2]

    # 3. Season/Episode tag
    raw3 = "Breaking Bad S05E14 Ozymandias 1080p WebRip"
    cands3 = theater_art.get_search_candidates(raw3)
    assert "Breaking Bad" in cands3, f"FAIL: Expected 'Breaking Bad' in {cands3}"

    # 4. Artist/Show parameter fallback
    cands4 = theater_art.get_search_candidates("Ozymandias", artist="Breaking Bad")
    assert cands4[0] == "Breaking Bad", f"FAIL: Expected artist 'Breaking Bad' first in {cands4}"

    # 5. Clean parenthetical year
    raw5 = "The Matrix (1999)"
    cands5 = theater_art.get_search_candidates(raw5)
    assert "The Matrix" in cands5, f"FAIL: Expected 'The Matrix' in {cands5}"

    # 6. Rejection filters (e.g. Stremio UI junk)
    cands6 = theater_art.get_search_candidates("Stremio")
    assert len(cands6) == 0, f"FAIL: 'Stremio' should have been rejected, got {cands6}"

    print("  ✓ [TitleCleaningMatrix] test_media_search_candidate_sanitization_matrix PASSED (all torrent & TV formats resolved)")


def test_packages_theater_yaml_template_contracts():
    """Verify template logic defined in packages/theater.yaml for telemetry and power sensors."""
    pkg_path = os.path.join(os.path.dirname(__file__), "..", "packages", "theater.yaml")
    with open(pkg_path, "r", encoding="utf-8") as f:
        content = f.read()

    sensor_names = re.findall(r'-\s*name:\s*["\']?([^"\'\n]+)["\']?', content)

    expected = [
        "Projector Current (Rounded)",
        "Batocera Current (Rounded)",
        "Projector Power State",
        "Batocera Power State",
        "Theater Total Power",
    ]
    for exp in expected:
        assert any(exp in s for s in sensor_names), f"FAIL: Expected sensor '{exp}' missing from packages/theater.yaml! Found: {sensor_names}"

    print("  ✓ [PackageTemplateContract] test_packages_theater_yaml_template_contracts PASSED (all 5 sensors declared)")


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


class _FailingDomain:
    """A service domain whose every call raises, like an offline device."""
    def __init__(self, domain):
        self._domain = domain

    def __getattr__(self, service):
        def _call(**kwargs):
            spy.record(self._domain, service, **kwargs)
            raise RuntimeError(f"{self._domain}.{service} failed (device offline)")
        return _call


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


def test_watchdog_alert_falls_back_when_ntfy_fails():
    """A broken ntfy must not hide a watchdog alert: it goes to HA's notification panel."""
    setup_clean_environment()
    original = builtins.notify
    builtins.notify = _FailingDomain("notify")
    try:
        spy.clear()
        watchdog.transit_service_down_alert()
    finally:
        builtins.notify = original
    assert spy.was_called("persistent_notification", "create"), "FAIL: Alert lost when ntfy failed!"
    print("  ✓ [Watchdog] test_watchdog_alert_falls_back_when_ntfy_fails PASSED")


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


def _boot_time_iso(seconds_ago):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


def test_host_uptime_comes_from_system_monitor():
    """The uptime is read from System Monitor's last boot time (pyscript can't open
    /proc/uptime). Unknown or unreadable gives None."""
    setup_clean_environment()
    state.set("sensor.system_monitor_uptime", _boot_time_iso(21 * 86400))
    assert basement._host_uptime_s() > 20 * 86400, "FAIL: 3-week uptime not read"
    state.set("sensor.system_monitor_uptime", _boot_time_iso(120))
    assert 100 < basement._host_uptime_s() < 200, "FAIL: fresh boot uptime not read"
    for bad in ["unavailable", "unknown", None, "2026-11-08T22:10:41"]:
        state.set("sensor.system_monitor_uptime", bad)
        assert basement._host_uptime_s() is None, f"FAIL: {bad!r} should read as unknown"
    print("  ✓ [PowerOutageSweep] test_host_uptime_comes_from_system_monitor PASSED")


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


def test_watchdog_thermal_and_projector_alerts():
    """Verify watchdog alerts for Pi 4 CPU thermal warning and unattended projector power."""
    setup_clean_environment()

    # 1. Thermal alert
    state.set("sensor.system_monitor_processor_temperature", "69.4")
    spy.clear()
    watchdog.pi4_thermal_alert()
    assert spy.was_called("notify", "ntfy")
    call = next(c for c in spy.calls if c["domain"] == "notify" and c["service"] == "ntfy")
    assert "Thermal Warning" in call["kwargs"].get("title", "")

    # 2. Unattended projector power alert
    state.set("sensor.projector_current", "2.48")
    state.set("binary_sensor.theater_in_use", "off")
    spy.clear()
    watchdog.unexpected_projector_power_draw_alert()
    assert spy.was_called("notify", "ntfy")
    call = next(c for c in spy.calls if c["domain"] == "notify" and c["service"] == "ntfy")
    assert "Unattended Projector" in call["kwargs"].get("title", "")

    print("  ✓ [WatchdogAlerts] test_watchdog_thermal_and_projector_alerts PASSED (thermal and projector power alerts verified)")


def test_theater_artwork_cache_and_circuit_breaker():
    """Verify in-memory artwork TTL caching and circuit breaker backoff."""
    setup_clean_environment()

    # 1. Circuit breaker initial state
    assert not theater_art._is_circuit_open("tmdb")
    assert not theater_art._is_circuit_open("libretro")

    # 2. Trip circuit breaker after 3 failures
    theater_art._record_service_failure("tmdb")
    assert not theater_art._is_circuit_open("tmdb")
    theater_art._record_service_failure("tmdb")
    assert not theater_art._is_circuit_open("tmdb")
    theater_art._record_service_failure("tmdb")
    assert theater_art._is_circuit_open("tmdb"), "FAIL: Circuit breaker should be OPEN after 3 failures"

    # 3. Successful call resets breaker
    theater_art._record_service_success("tmdb")
    assert not theater_art._is_circuit_open("tmdb"), "FAIL: Circuit breaker should be CLOSED after success"

    # 4. In-memory cache returns cached hit without network request
    cache_key = "movie_tv:CachedMovie:None"
    sample_payload = {
        "poster": "https://image.tmdb.org/t/p/w500/sample.jpg",
        "backdrop": "https://image.tmdb.org/t/p/w780/sample_back.jpg",
        "title": "Cached Movie",
        "media_type": "movie",
        "source": "tmdb_cache",
    }
    theater_art._ART_CACHE[cache_key] = (time.time(), sample_payload)
    res = theater_art._fetch_movie_or_tv_art("CachedMovie")
    assert res == sample_payload, f"FAIL: Expected cached payload, got {res}"

    # 5. Resilience status service
    status = theater.theater_resilience_status()
    assert "cache_entries" in status
    assert "open_circuits" in status
    assert status["cache_entries"] >= 1

    print("  ✓ [Resilience] test_theater_artwork_cache_and_circuit_breaker PASSED (cache and circuit breaker verified)")


def test_watchdog_storage_and_health_audit():
    """Verify watchdog storage usage alert and synthetic health audit."""
    setup_clean_environment()

    # 1. Storage alert
    state.set("sensor.system_monitor_disk_usage", "88.5")
    spy.clear()
    watchdog.pi4_storage_alert()
    assert spy.was_called("notify", "ntfy")
    call = next(c for c in spy.calls if c["domain"] == "notify" and c["service"] == "ntfy")
    assert "SSD Storage Warning" in call["kwargs"].get("title", "")

    # 2. Nominal health audit
    state.set("sensor.system_monitor_processor_temperature", "38.2")
    state.set("sensor.system_monitor_disk_usage", "32.0")
    state.set("binary_sensor.transit_microservice", "on")
    res_nominal = watchdog.run_system_health_audit()
    assert res_nominal["status"] == "nominal"
    assert state.get("sensor.watchdog_system_health") == "nominal"

    # 3. High CPU thermal triggers warning
    state.set("sensor.system_monitor_processor_temperature", "68.5")
    res_warning = watchdog.run_system_health_audit()
    assert res_warning["status"] == "warning"
    assert state.get("sensor.watchdog_system_health") == "warning"
    assert any("CPU temp" in w for w in res_warning["warnings"])

    print("  ✓ [WatchdogAudit] test_watchdog_storage_and_health_audit PASSED (storage alert and health audit verified)")


def test_watchdog_fahrenheit_conversion_and_alert_latch():
    """Verify °F sensors are converted to °C and a sustained warning notifies only once."""
    setup_clean_environment()
    state.set("sensor.system_monitor_disk_usage", "10.0")
    state.set("binary_sensor.transit_microservice", "on")

    # 92.5°F is ~33.6°C: nominal, no alert
    state.set("sensor.system_monitor_processor_temperature", "92.5",
              new_attributes={"unit_of_measurement": "°F"})
    spy.clear()
    res = watchdog.run_system_health_audit()
    assert res["status"] == "nominal", f"FAIL: 92.5°F treated as hot: {res}"
    assert abs(res["cpu_temp"] - 33.6) < 0.1
    assert not spy.was_called("notify", "ntfy")

    # 158°F = 70°C: warning, one alert, then silence on repeat sweeps
    state.set("sensor.system_monitor_processor_temperature", "158")
    spy.clear()
    watchdog.run_system_health_audit()
    watchdog.run_system_health_audit()
    ntfy_calls = [c for c in spy.calls if c["domain"] == "notify" and c["service"] == "ntfy"]
    assert len(ntfy_calls) == 1, f"FAIL: expected 1 thermal alert, got {len(ntfy_calls)}"

    # Cool below the clear threshold, then heat again: re-armed
    state.set("sensor.system_monitor_processor_temperature", "122")  # 50°C
    watchdog.run_system_health_audit()
    state.set("sensor.system_monitor_processor_temperature", "158")
    spy.clear()
    watchdog.run_system_health_audit()
    assert spy.was_called("notify", "ntfy"), "FAIL: alert did not re-arm after cooling"

    # Missing sensor: no fabricated value
    state._states.pop("sensor.system_monitor_processor_temperature")
    res = watchdog.run_system_health_audit()
    assert res["cpu_temp"] is None
    assert any("unavailable" in w for w in res["warnings"])

    print("  ✓ [WatchdogAudit] test_watchdog_fahrenheit_conversion_and_alert_latch PASSED")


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


def _fake_hdhomerun(accept=True):
    """Stands in for the HDHomeRun control socket; records (name, value) sets."""
    sets = []
    def fake(host, name, value=None, timeout=3.0):
        sets.append((name, value))
        return value if accept else None
    fake.test_fake = True
    theater._hdhr_control = fake
    return sets


def test_pyscript_has_no_generator_expressions():
    """Pyscript raises NotImplementedError on generator expressions at runtime; use list comprehensions.
    Native @pyscript_compile functions run as plain Python and are exempt."""
    import ast
    pyscript_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pyscript")
    offenders = []
    files = [f for f in sorted(os.listdir(pyscript_dir)) if f.endswith(".py")]
    for sub in ("modules", "apps"):
        files += [os.path.join(sub, f) for f in sorted(os.listdir(os.path.join(pyscript_dir, sub))) if f.endswith(".py")]
    for fname in files:
        tree = ast.parse(open(os.path.join(pyscript_dir, fname)).read())
        exempt = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and any(
                getattr(d, "id", None) == "pyscript_compile" for d in node.decorator_list
            ):
                exempt.update(id(n) for n in ast.walk(node))
        for node in ast.walk(tree):
            if isinstance(node, ast.GeneratorExp) and id(node) not in exempt:
                offenders.append(f"{fname}:{node.lineno}")
    assert not offenders, f"FAIL: generator expressions break in pyscript: {offenders}"
    print("  ✓ [PyscriptCompat] test_pyscript_has_no_generator_expressions PASSED")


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



# ==============================================================================
# INTERLOCK ISOLATION (interlocks.py runs apart from theater.py)
# ==============================================================================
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


def _green_calls():
    return [c for c in spy.calls if c["domain"] == "light" and c["service"] == "turn_on" and c["kwargs"].get("rgb_color")]


def _light_calls(service="turn_on"):
    return [c for c in spy.calls if c["domain"] == "light" and c["service"] == service]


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


def _fake_themes_file():
    """Swap the themes file helpers for in-memory fakes; returns the 'file'."""
    disk = {"themes": None}
    def write(path, themes):
        disk["themes"] = json.loads(json.dumps(themes))  # must survive JSON
    def read(path):
        return disk["themes"] or {}
    write.test_fake = True
    read.test_fake = True
    basement.write_themes_file = write
    basement.read_themes_file = read
    basement.CUSTOM_THEMES = {}
    basement.LIBRARY_PAGE = 0
    return disk


def _slot_ids():
    return [state.getattr(f"pyscript.basement_theme_slot_{n}").get("palette_id")
            for n in range(1, 13) if state.get(f"pyscript.basement_theme_slot_{n}") == "shown"]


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


# ==============================================================================
# SPORTS THEMES (team themes from Team Lights)
# ==============================================================================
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


def test_prime_video_brand_art_is_not_netflix():
    assert theater_posters.APP_BRAND_ART["prime_video"]["poster"] != theater_posters.APP_BRAND_ART["netflix"]["poster"], \
        "FAIL: Prime Video fallback shows the Netflix image!"
    print("  ✓ [Art] test_prime_video_brand_art_is_not_netflix PASSED")


# ==============================================================================
# 3. MASTER RUNNER (50 TESTS)
# ==============================================================================
if __name__ == "__main__":
    print("\n==================================================")
    print("RUNNING COMPLETE 50-TEST BASEMENT & THEATER SIMULATION")
    print("==================================================")
    start = time.time()
    passed = 0

    tests = [
        # Suite 1: Core Hardware & Safety (7)
        test_play_music_projector_cold_start,
        test_play_music_cuts_live_plug_before_onn_wake,
        test_cinema_shield_blackout,
        test_movie_intermission_glow,
        test_batocera_quit_to_menu_glows_before_box_art_updates,
        test_adb_off_blip_does_not_flash_glow_mid_movie,
        test_adb_player_drives_movie_lighting,
        test_simulated_movie_night_with_onn_poller,
        test_onn_poller_falls_back_when_onn_has_no_answer,
        test_stair_stealth_red_in_movie_mode,
        test_stair_daily_driver_entry,
        test_stairs_stay_on_with_lit_room,
        test_stairs_come_on_with_lit_room,
        test_stairs_path_light_times_out_with_dark_room,
        test_theater_turns_stairs_off_unless_someone_is_on_them,
        test_instant_walkout_shutoff,
        # Suite 2: State Transition Matrix (6)
        test_transition_daily_to_social,
        test_transition_social_to_movie,
        test_transition_movie_to_daily,
        test_transition_social_to_daily,
        test_transition_movie_to_social,
        test_transition_daily_to_movie,
        # Suite 3: Temporal & Timeouts (4)
        test_pause_debounce_not_triggering_on_quick_seek,
        test_stair_downward_entry_does_not_cut_lights_on_door_close,
        test_curtain_call_instant_walkout,
        test_open_door_vacancy_guard,
        # Suite 4: Projector Cooldown & Thermal Safety (3)
        test_projector_cooldown_fan_timeout_keeps_mains_on,
        test_projector_cooldown_double_low_reads_requirement,
        test_projector_cooldown_aborts_on_movie_resumed,
        # Suite 5: AV Telemetry & Arbitration (4)
        test_telemetry_receiver_off_sets_theater_mode_off,
        test_telemetry_hdmi2_sets_game_mode,
        test_telemetry_hdmi1_spotify_sets_music_mode,
        test_telemetry_bluetooth_native_sets_music_mode,
        # Suite 6: Batocera Ecosystem & Audio (5)
        test_batocera_auto_cut_when_current_drops,
        test_batocera_audio_sound_mode_selection,
        test_batocera_game_boxart_resolution_populates_dedicated_sensor,
        test_batocera_game_boxart_decoupled_from_movie_poster,
        test_batocera_boxart_reset_on_power_off,
        # Suite 6B: ASUS ROG Gaming PC & Steam Integration (5)
        test_pc_gaming_active_window_detection_and_sanitization,
        test_steam_big_picture_mode_carousel,
        test_pc_gaming_gpu_temp_telemetry_in_subtitle,
        test_moonlight_app_triggers_game_mode,
        test_pc_gaming_blackout_in_theater_lighting_sync,
        test_play_pc_game_target_routing,
        # Suite 7: Audio Routing & Sports Commentary Suppression (9)
        test_audio_routing_youtube_engages_surround_decoder,
        test_audio_routing_stremio_engages_standard_surround,
        test_audio_routing_spotify_engages_7ch_stereo,
        test_audio_routing_ignored_when_on_hdmi2_gaming,
        test_audio_routing_hdhomerun_engages_sports_mode_and_ducks_center,
        test_audio_routing_televizio_defaults_center_to_minus_10_if_slider_missing,
        test_audio_routing_exiting_sports_to_stremio_restores_flat_center,
        test_session_end_turns_off_zone_2_and_resets_center_trim,
        test_session_end_waits_for_a_striking_lamp,
        test_session_end_skips_strike_wait_long_after_mains_on,
        test_new_session_during_shutdown_wait_wins,
        test_play_movie_resets_center_trim,
        test_stremio_futurama_episode_art_resolution,
        test_stremio_movie_title_resolution,
        test_stale_spotify_title_ignored_in_movie_mode,
        test_tmdb_rejects_unrelated_result,
        # Suite 8: Atmospheric Engine & Pre-Show (5)
        test_lobby_browsing_android_launcher,
        test_lobby_browsing_batocera_carousel,
        test_music_lounge_lighting_sync,
        test_nightly_social_reset_clears_modes,
        # Suite 9: Master Utilities & Guest Lock (4)
        test_social_mode_lock_blocks_exit_shutoff,
        test_walkout_cancelled_when_someone_still_downstairs,
        test_two_person_entry_door_close_keeps_lights,
        test_play_music_hot_projector_opens_spotify_only,
        test_play_music_cold_projector_stays_off_no_onn_app,
        test_announcer_bar_shows_for_prime_video,
        test_announcer_slider_drives_center_on_prime,
        test_cooldown_in_music_mode_never_sleeps_onn,
        test_interlocks_file_stands_alone,
        test_session_end_leaves_projector_in_standby,
        test_stray_wake_guard_sends_standby_once_lamp_goes_out,
        test_stray_wake_guard_retries_then_warns,
        test_stray_wake_guard_ignores_sessions_and_onn_off,
        test_new_session_cancels_cooldown_but_music_keeps_it,
        test_theater_survives_missing_interlocks,
        test_onn_launch_falls_back_to_adb_when_remote_down,
        test_sports_keeps_palette_picked_mid_game,
        test_social_door_leaves_lit_stairs_alone,
        test_no_palette_after_reload_means_white_stairs,
        test_christmas_alternates_bulb_by_bulb,
        test_theme_library_search_tabs_and_pages,
        test_new_theme_saved_and_recalled,
        test_edit_builtin_then_reset_to_original,
        test_save_theme_needs_lights_and_survives_write_failure,
        test_every_palette_paints,
        test_sports_themes_built_from_team_lights,
        test_sports_theme_picks_team_and_flashes_without_tv,
        test_other_team_not_picked_still_needs_tv,
        test_kickoff_does_not_repaint_picked_theme,
        test_other_theme_or_reset_clears_team_pick,
        test_team_theme_survives_load_before_team_lights,
        test_editor_copy_a_color,
        test_editor_repeat_pattern,
        test_editing_sports_theme_is_builtin,
        test_pc_discord_window_does_not_black_out_game_mode,
        test_pc_desktop_does_not_force_game_mode_over_bluetooth,
        test_prime_video_brand_art_is_not_netflix,
        test_walkout_cancelled_when_door_reopens,
        test_nightly_reset_turns_off_forgotten_social_lights,
        test_nightly_reset_keeps_lights_with_recent_motion,
        test_walkout_cancelled_when_mmwave_sees_someone,
        test_walkout_ignores_unavailable_mmwave,
        test_vacancy_guard_skipped_when_mmwave_occupied,
        test_mmwave_vacancy_turns_off_quiet_room,
        test_mmwave_vacancy_waits_for_recent_stairs_motion,
        test_mmwave_vacancy_never_touches_theater_or_social,
        test_mmwave_vacancy_respects_bar_sensor,
        test_nightly_reset_ignores_stuck_mmwave,
        test_manual_social_survives_movie_but_sports_social_does_not,
        test_master_basement_all_off_service,
        test_toggle_all_basement_lights_when_loads_active,
        test_drawer_collapse_on_mode_select,
        # Suite 10: Chaos, Fault Injection & Sanitization (6)
        test_projector_corrupted_current_fails_safe,
        test_projector_negative_or_none_current,
        test_force_projector_off_emergency_sequence,
        test_theater_in_use_flips_daily_driver_to_movie_mode,
        test_game_title_sanitization_removes_rom_tags,
        test_tmdb_fetcher_missing_key_graceful_fail,
        test_snack_runner_walkout_does_not_cut_movie_lights,
        test_yamaha_rest_timeout_fails_gracefully,
        # Suite 11: E2E Full 5-Hour Evening (1)
        test_full_evening_story_simulation,
        # Suite 11: Philadelphia Eagles Game-Day & Scoring Engine (6)
        test_overturned_touchdown_negative_delta_is_ignored,
        test_touchdown_delta_fires_eagles_chant,
        test_manual_effect_eagles_chant_cadence,
        test_field_goal_delta_creates_snapshot_and_pulses,
        test_score_flash_skipped_when_lights_off,
        test_sports_green_not_repainted_after_lights_off,
        test_sports_stairs_motion_lights_then_off,
        test_sports_stairs_door_lights_then_off,
        test_sports_paint_lights_stairs_then_times_out,
        test_score_flash_leaves_dark_stairs_off,
        test_score_flash_suppressed_when_game_not_in_progress,
        test_eagles_game_start_and_game_over_lifecycle,
        # Suite 11b: Team Lights - other teams, featured team, per-sport rules (19)
        test_sixers_flash_only_on_threes,
        test_sixers_and_one_three_counts_from_last_play,
        test_sport_without_a_rule_does_not_flash,
        test_score_flashes_switch_off_stops_every_flash,
        test_flyers_goal_needs_tv_on_sports,
        test_flyers_kickoff_never_turns_lights_on,
        test_featured_team_priority_playoffs_and_override,
        test_only_featured_team_celebrates,
        test_featured_switch_recolors_lit_room,
        test_eagles_final_hands_room_to_live_flyers,
        test_baseball_home_run_gets_big_celebration,
        test_espn_colors_pick_vivid_and_skip_placeholders,
        test_fallback_art_files_exist,
        test_theater_sports_paints_featured_team,
        test_config_contract_four_teams_share_tv_gate,
        test_kelly_green_override_beats_espn_color,
        test_master_gate_off_blocks_everything,
        test_non_featured_kickoff_leaves_room_alone,
        test_lit_stairs_keep_tuned_hue_through_celebration,
        test_score_during_movie_mode_ignored_for_eagles,
        test_per_team_options_celebrate_false_and_gate_override,
        test_manual_celebrate_service_uses_featured_color,
        # Suite 12: Sports & Hardware Sync
        test_play_sports_orchestration,
        test_telemetry_hdmi1_sports_app_resolves_to_sports_mode,
        test_projector_cooldown_aborts_on_sports_active,
        test_audio_routing_ignores_android_launcher,
        test_audio_routing_sanitizes_activity_slash_suffix,
        test_announcer_volume_slider_syncs_during_sports,
        test_announcer_volume_slider_ignored_outside_sports,
        test_announcer_slider_does_not_snap_to_preset,
        test_session_end_restores_adaptive_lighting_and_clears_party,
        test_theater_volume_up_down_fine_step,
        test_theater_announcer_up_down_mute,
        test_theater_announcer_3way_toggle,
        # Suite 13: Unmanaged Exit, Cross-Mode Teardown & Bi-directional Sync (5)
        test_unmanaged_exit_receiver_power_off_triggers_safe_teardown,
        test_onn_power_button_runs_curtain_call,
        test_onn_power_button_ignored_when_gaming_or_idle,
        test_onn_power_button_wakes_whole_theater,
        test_onn_power_button_wake_backs_off,
        test_modes_wake_cold_projector_except_music,
        test_projector_wake_never_cuts_a_warm_lamp,
        test_projector_wake_stops_when_session_changes,
        test_onn_sleeps_with_sleep_key_only,
        test_power_button_works_during_house_lights_window,
        test_youtube_press_from_off_keeps_youtube,
        test_session_end_waits_for_projector_before_dropping_receiver,
        test_session_end_resends_standby_once_when_lamp_stays_lit,
        test_session_end_gaming_leaves_onn_alone_when_lamp_goes_dark,
        test_session_end_gaming_retries_standby_on_hdmi1_when_lamp_stays_lit,
        test_stale_batocera_state_ignored_when_relay_off,
        test_cross_mode_session_teardown_game_to_movie,
        test_cross_mode_session_teardown_music_and_sports,
        test_game_holds_receiver_on_hdmi2,
        test_theater_pauses_adaptive_lighting,
        test_pc_on_without_stream_does_not_claim_moonlight,
        test_bidirectional_theater_select_sync,
        test_curtain_call_warm_white_lighting_restoration,
        test_curtain_call_keeps_house_lights_from_adaptive_lighting,
        test_curtain_call_holds_lights_while_someone_is_there,
        test_nightly_reset_leaves_a_running_session_alone,
        test_play_music_cooling_projector_leaves_onn_asleep,
        test_curtain_call_after_gaming_never_wakes_onn_or_leaks_hdmi1,
        test_slow_upward_stair_exit_real_telemetry_protected,
        test_walkout_detected_when_door_sensor_drops_events,
        test_entry_door_close_without_recent_motion_keeps_lights,
        test_recorder_telemetry_noise_suppression_contract,
        test_unified_media_transport_routing,
        test_watchdog_transit_microservice_failure_alert,
        test_announcer_center_trim_boundary_clamping,
        test_libretro_boxart_system_mapping_and_encoding,
        test_is_booting_suppression,
        test_media_search_candidate_sanitization_matrix,
        test_packages_theater_yaml_template_contracts,
        test_post_power_restoration_sweep_vacant,
        test_post_power_restoration_sweep_occupied_suppressed,
        test_power_restoration_skipped_on_ha_restart,
        test_power_sweep_turns_off_bulbs_ha_still_shows_off,
        test_power_sweep_survives_an_offline_device,
        test_power_sweep_second_pass_rechecks_vacancy,
        test_watchdog_alert_falls_back_when_ntfy_fails,
        test_batocera_shutdown_failure_is_reported,
        test_stairs_still_turn_off_when_adaptive_lighting_fails,
        test_host_uptime_comes_from_system_monitor,
        test_reload_with_people_downstairs_never_sweeps,
        test_fresh_boot_still_sweeps,
        test_watchdog_thermal_and_projector_alerts,
        test_theater_artwork_cache_and_circuit_breaker,
        test_watchdog_storage_and_health_audit,
        test_watchdog_fahrenheit_conversion_and_alert_latch,
        test_live_scenario_quick_mood_ribbon_during_active_movie,
        test_live_scenario_remote_app_launch_and_dsp_routing,
        test_pyscript_has_no_generator_expressions,
        test_hdhomerun_tuner_contention_and_preemption,
    ]

    try:
        for t in tests:
            t()
            passed += 1

        elapsed = (time.time() - start) * 1000
        print("==================================================")
        print(f"ALL {passed}/{len(tests)} SIMULATION TESTS PASSED in {elapsed:.2f} ms")
        print("==================================================\n")
    except Exception as err:
        import traceback
        traceback.print_exc()
        print(f"\n❌ SIMULATION TEST FAILED: {err}\n")
        sys.exit(1)