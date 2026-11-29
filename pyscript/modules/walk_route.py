# /config/pyscript/modules/walk_route.py
#
# Turns Google's walking route (rest_command.google_walking_route) into one
# short line for the "Trains home" card, such as
# "North on S 15th St · 4 min, then right onto Market St · 2 min".
# Saving this file reloads city_trains.py. Tests: tests/test_walk_route.py

import math
import re

MAX_STEPS = 3  # steps shown on the card; "…" means there are more


def _seconds(duration):
    """Google's "245s" as a number of seconds (0 if missing or unreadable)."""
    try:
        return float(str(duration).rstrip("s"))
    except ValueError:
        return 0.0


def _shorten(instruction):
    """"Head north on S 15th St toward Market St" -> "North on S 15th St".
    "toward" stays when it's the only street named ("West toward N 15th St").
    Google puts notes such as "Destination will be on the right" on later lines."""
    text = str(instruction or "").strip().split("\n")[0].strip()
    text = re.sub(r"^(Head|Turn) ", "", text)
    text = re.sub(r"( (?:on|onto) .*?) toward .*$", r"\1", text)
    return text[:1].upper() + text[1:]


def summarize(answer):
    """(directions, walk minutes) from Google's answer, or None if it has no
    usable route."""
    try:
        route = answer["routes"][0]
        google_steps = route["legs"][0]["steps"]
    except (KeyError, IndexError, TypeError):
        return None
    total = _seconds(route.get("duration"))
    if total <= 0:
        return None

    steps = []  # [text, seconds]
    for step in google_steps:
        text = _shorten((step.get("navigationInstruction") or {}).get("instructions"))
        seconds = _seconds(step.get("staticDuration"))
        if text:
            steps.append([text, seconds])
        elif steps:
            steps[-1][1] += seconds  # no instruction: part of the step before
    if not steps:
        return None

    line = ""
    for text, seconds in steps[:MAX_STEPS]:
        if line:
            line += ", then " + text[:1].lower() + text[1:]
        else:
            line = text
        line += f" · {max(1, round(seconds / 60))} min"
    if len(steps) > MAX_STEPS:
        line += " …"
    return line, max(1, math.ceil(total / 60))
