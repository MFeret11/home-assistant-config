"""
On-demand train cards (custom_templates/trains.jinja): what the card says as
leave-by passes. Draws the real macro with a fixed clock; never calls SEPTA.

Run: python3 tests/test_trains_card.py
"""
import os
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jinja2

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NOW = datetime(2026, 12, 22, 8, 0, tzinfo=timezone(timedelta(hours=-5)))
SENSOR = "sensor.city_trains"


def _card(minutes_to_leave, walk=12):
    """The card for one train whose leave-by is this many minutes away."""
    leave_by = NOW + timedelta(minutes=minutes_to_leave)
    attrs = {
        "walk_minutes": walk,
        "looked_up_at": NOW.isoformat(),
        "trains": [{"train": "1", "depart": "8:12AM", "arrive": "8:40AM", "delay": 0,
                    "status": "ok", "change_train": None, "leave_by": leave_by.isoformat()}],
    }
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(REPO, "custom_templates")))
    env.filters["regex_replace"] = lambda text, find, replace: re.sub(find, replace, text)
    env.globals.update(
        states={SENSOR: SimpleNamespace(attributes=attrs)},
        is_state=lambda entity, value: value == "ready",
        as_datetime=datetime.fromisoformat,
        now=lambda: NOW,
    )
    return env.get_template("trains.jinja").module.trains_card(SENSOR, "To the city")


def test_leave_now_stops_once_the_walk_is_too_long():
    """2026-12-22: it said "Leave now" until the train left, however far the walk."""
    for minutes, says in [(75, "Leave at 9:15 AM"), (10, "Leave in 10 min"), (0, "Leave now"),
                          (-2, "Leave now"), (-3, "Too late"), (-11, "Too late"), (-30, "Too late")]:
        card = _card(minutes)
        assert f"**{says}**" in card, f"FAIL: leave-by {minutes} min away should say {says!r}:\n{card}"
    print("  ✓ [Trains] test_leave_now_stops_once_the_walk_is_too_long PASSED")


def test_a_short_walk_gets_no_extra_grace():
    """With a 1-minute walk, 2 minutes past leave-by means the train has already left."""
    assert "**Too late**" in _card(-2, walk=1), "FAIL: told to leave for a train that has left!"
    print("  ✓ [Trains] test_a_short_walk_gets_no_extra_grace PASSED")


if __name__ == "__main__":
    test_leave_now_stops_once_the_walk_is_too_long()
    test_a_short_walk_gets_no_extra_grace()
