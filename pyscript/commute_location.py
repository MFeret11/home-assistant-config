# /config/pyscript/commute_location.py
#
# Sends the commuter's position to the transit service (:8000) during the
# commute hours on their office days (packages/private_work_schedule.yaml),
# and at any hour while they're on the way home
# (binary_sensor.partner_heading_home, packages/commute.yaml), so it can tell
# which train they are actually on and follow that train instead of the one
# nearest the usual time. Each post says whether they're heading home, so the
# service shows the next train they can still make once they've left work.
#
# The position comes from sensor.partner_location, a neutral copy of the
# location tracker defined in a private (gitignored) package. It goes only to
# the service on this machine, which keeps it in memory; nothing is logged.
#
# A second feed goes to the service's trip tracker (/api/trip/location) from
# 5 AM to 11 PM on office days. The tracker follows each trip door to door and,
# for now, only logs its stages (docker logs good-morning-dashboard); the cards
# and pushes still use the first feed alone.

LOCATION = "sensor.partner_location"
HEADING_HOME = "binary_sensor.partner_heading_home"  # left work, not home yet
OFFICE_DAYS = "schedule.partner_office_days"  # on all day on office days
ENDPOINT = "http://127.0.0.1:8000/api/location"
TRIP_ENDPOINT = "http://127.0.0.1:8000/api/trip/location"
AT_STATION = "binary_sensor.partner_at_station"  # beside the station near work (private package)


@pyscript_compile
def _post_json(url, body, timeout=5):
    """Blocking POST. Returns the HTTP status, or -1 on a network error."""
    import json
    import urllib.request
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except Exception:
        return -1


def _in_commute_hours():
    """The transit service's own windows (5-9 AM, 2-7 PM), on the commuter's
    office days only (schedule.partner_office_days, packages/private_work_schedule.yaml)."""
    from datetime import datetime
    now = datetime.now()
    return state.get(OFFICE_DAYS) == "on" and (5 <= now.hour < 9 or 14 <= now.hour < 19)


def _position():
    """The commuter's position as the service takes it, or None without one."""
    attrs = state.getattr(LOCATION) or {}
    try:
        body = {"latitude": float(attrs.get("latitude")), "longitude": float(attrs.get("longitude")),
                "zone": state.get(LOCATION)}
    except (TypeError, ValueError):
        return None  # tracker has no position right now
    try:
        body["accuracy"] = float(attrs.get("gps_accuracy"))
    except (TypeError, ValueError):
        pass
    if attrs.get("last_seen"):
        body["last_seen"] = str(attrs.get("last_seen"))
    return body


def _send_location():
    body = _position()
    if body is None:
        return
    body["heading_home"] = state.get(HEADING_HOME) == "on"
    status = task.executor(_post_json, ENDPOINT, body)
    if status != 200:
        log.warning(f"commute_location: transit service answered {status}")


@state_trigger(LOCATION, f"{LOCATION}.latitude", f"{LOCATION}.longitude", f"{LOCATION}.last_seen")
def commute_location_changed():
    # On the way home the service needs the position at any hour, not only in
    # the usual afternoon window.
    if _in_commute_hours() or state.get(HEADING_HOME) == "on":
        _send_location()


@state_trigger(LOCATION, f"{LOCATION}.latitude", f"{LOCATION}.longitude", f"{LOCATION}.last_seen", AT_STATION)
def commute_trip_position_changed():
    """The trip tracker's own feed: all day on office days, so it sees late
    mornings and early departures too."""
    from datetime import datetime
    if state.get(OFFICE_DAYS) != "on" or not 5 <= datetime.now().hour < 23:
        return
    body = _position()
    if body is None:
        return
    body["at_station"] = state.get(AT_STATION) == "on"
    status = task.executor(_post_json, TRIP_ENDPOINT, body)
    if status != 200:
        log.warning(f"commute_location: trip tracker answered {status}")


@state_trigger(HEADING_HOME)
def commute_heading_home_changed(value=None, old_value=None):
    """Tell the service at once when the commuter leaves work or gets home,
    rather than at the next position update."""
    if value in ("on", "off") and old_value in ("on", "off"):
        _send_location()


@time_trigger("cron(0 5,14 * * *)")
def commute_location_window_opened():
    """Send the current position as each window opens, so the service isn't
    waiting for the next move."""
    if _in_commute_hours():
        _send_location()
