"""
Shared test harness for the theater, basement and Team Lights test files
(test_theater_*.py, test_basement_*.py, test_team_lights.py,
test_watchdog_and_contracts.py).

Pyscript's globals (state, task, log, light, switch, ...) don't exist in plain
Python, so this module puts mocks for them into builtins and then imports the
real pyscript files. Any new HA domain a pyscript file calls must be mocked in
section 1. Every test starts with setup_clean_environment() (section 2).

Run one file:  python3 tests/test_theater_sessions.py
Run them all:  python3 tests/run_all_tests.py   (or pytest tests/test_theater_*.py ...)
"""
import sys
import os
import time
import builtins
import json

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
builtins.wake_on_lan = MockDomain("wake_on_lan")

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

# Import the pyscript files after the mocks are in builtins. The test files
# import these modules from here.
import theater
import theater_art  # noqa: F401  (used by the test files)
import theater_posters  # noqa: F401  (used by the test files)
import basement
import team_lights
import onn_playback  # noqa: F401  (used by the test files)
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
    basement.LAST_COMMAND.clear()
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
# 3. HELPERS SHARED BY SEVERAL TEST FILES
# ==============================================================================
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


class _FailingDomain:
    """A service domain whose every call raises, like an offline device."""
    def __init__(self, domain):
        self._domain = domain

    def __getattr__(self, service):
        def _call(**kwargs):
            spy.record(self._domain, service, **kwargs)
            raise RuntimeError(f"{self._domain}.{service} failed (device offline)")
        return _call


def _boot_time_iso(seconds_ago):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


def _light_calls(service="turn_on"):
    return [c for c in spy.calls if c["domain"] == "light" and c["service"] == service]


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


# ==============================================================================
# 4. RUNNER (python3 tests/<file>.py; pytest finds the same test_ functions)
# ==============================================================================
def run_tests(namespace, title):
    """Run every test_ function in a test file, in the order they are written,
    and exit 1 if any fails, so run_all_tests.py, ha-check and commit-guard see it."""
    import traceback
    tests = [f for name, f in namespace.items() if name.startswith("test_") and callable(f)]
    print("\n==================================================")
    print(f"RUNNING {title.upper()} ({len(tests)} TESTS)")
    print("==================================================")
    start = time.time()
    failed = []
    for test in tests:
        try:
            test()
        except Exception:
            failed.append(test.__name__)
            print(f"\n❌ {test.__name__}")
            traceback.print_exc()
    elapsed = (time.time() - start) * 1000
    print("==================================================")
    if failed:
        print(f"{len(failed)} OF {len(tests)} TESTS FAILED: {', '.join(failed)}")
        sys.exit(1)
    print(f"ALL {len(tests)}/{len(tests)} SIMULATION TESTS PASSED in {elapsed:.2f} ms")
    print("==================================================\n")
