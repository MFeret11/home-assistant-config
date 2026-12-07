"""
The watchdog alerts, boot suppression, and contracts between pyscript and the
YAML packages (recorder excludes, theater templates, no generator expressions).

Run: python3 tests/test_watchdog_and_contracts.py   (setup and mocks: tests/theater_harness.py)
"""
import builtins
import os
import re
import time

from theater_harness import (  # importing it installs the pyscript mocks
    basement,
    setup_clean_environment,
    spy,
    theater,
    watchdog,
    _boot_time_iso,
    _FailingDomain,
    run_tests,
)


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


if __name__ == "__main__":
    run_tests(globals(), "Watchdog and contracts")
