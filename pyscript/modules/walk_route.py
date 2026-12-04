# /config/pyscript/modules/walk_route.py
#
# Turns Google's walking route (rest_command.google_walking_route) into one
# short line for the "Trains home" card, such as
# "North on S 15th St → right on Market St". The card shows the total walk
# time separately, so steps have no minutes.
# Saving this file reloads city_trains.py. Tests: tests/test_walk_route.py

import math
import re

MAX_STEPS = 3  # steps shown on the card; "…" means there are more
ARROW = " → "
COMPASS = r"(?:North|South|East|West)(?:east|west)?"


def _seconds(duration):
    """Google's "245s" as a number of seconds (0 if missing or unreadable)."""
    try:
        return float(str(duration).rstrip("s"))
    except ValueError:
        return 0.0


def _shorten(instruction):
    """Google's step as a few words:
    "Head north on S 15th St toward Market St" -> "North on S 15th St"
    "Turn left onto N 16th St/State Rte 3027"  -> "Left on N 16th St"
    "Head west toward N 16th St"               -> "West"
    Google puts notes such as "Destination will be on the right" on later
    lines, and a second name for the same road after "/"."""
    text = str(instruction or "").strip().split("\n")[0].strip()
    text = re.sub(r"^(Head|Turn) ", "", text)
    text = re.sub(r" onto ", " on ", text)
    text = re.sub(r"( on .*?) toward .*$", r"\1", text)
    text = re.sub(r"^(" + COMPASS + r") toward .*$", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"/.*?(?= toward |$)", "", text)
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

    shown = [text for text, _ in steps[:MAX_STEPS]]
    line = ARROW.join([shown[0]] + [t[:1].lower() + t[1:] for t in shown[1:]])
    if len(steps) > MAX_STEPS:
        line += ARROW + "…"
    return line, max(1, math.ceil(total / 60))
