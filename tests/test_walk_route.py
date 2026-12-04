"""
Walking directions checks: pyscript/modules/walk_route.py turns sample Google
Routes API answers into the line on the "Trains home" card. Never calls Google.

Run: python3 tests/test_walk_route.py
"""
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "pyscript", "modules"))
import walk_route  # noqa: E402


def answer(duration, *steps):
    """A Google answer with (instruction, seconds) steps."""
    return {"routes": [{"duration": duration, "legs": [{"steps": [
        {"staticDuration": f"{seconds}s",
         **({"navigationInstruction": {"instructions": text}} if text else {})}
        for text, seconds in steps]}]}]}


CASES = {
    "two steps, street names kept, extra notes dropped": (
        answer("350s", ("Head north on S 15th St toward Market St", 240),
               ("Turn right onto Market St\nDestination will be on the right", 110)),
        ("North on S 15th St → right on Market St", 6)),
    "Google's real answer, City Hall to Suburban Station (2026-11-29)": (
        answer("402s", ("Head west toward N 15th St", 107), ("Turn right onto N 15th St", 102),
               ("Turn left onto John F Kennedy Blvd\nDestination will be on the left", 194)),
        ("West → right on N 15th St → left on John F Kennedy Blvd", 7)),
    "a step with no instruction counts toward the one before": (
        answer("180s", ("Head east on Arch St", 60), (None, 120)),
        ("East on Arch St", 3)),
    "more than three steps ends with …": (
        answer("301s", ("Head west on Vine St", 60), ("Turn left onto N 16th St", 60),
               ("Slight right", 10), ("Turn left", 171)),
        ("West on Vine St → left on N 16th St → slight right → …", 6)),
    "a second road name after / is dropped (2026-12-03 card)": (
        answer("250s", ("Head west toward N 16th St/State Rte 3027", 40),
               ("Turn left onto N 16th St/State Rte 3027", 50),
               ("Turn right onto John F Kennedy Blvd\nDestination will be on the right", 160)),
        ("West → left on N 16th St → right on John F Kennedy Blvd", 5)),
    "a turn toward a street keeps it": (
        answer("120s", ("Head south on S 17th St", 60), ("Slight left toward Market St", 60)),
        ("South on S 17th St → slight left toward Market St", 2)),
    "no route": ({}, None),
    "empty routes": ({"routes": []}, None),
    "an error answer": ({"error": {"code": 403, "status": "PERMISSION_DENIED"}}, None),
    "not JSON": ("Bad gateway", None),
    "no answer": (None, None),
    "no duration": (answer(None, ("Head north", 60)), None),
    "no instructions": (answer("60s", (None, 60)), None),
}


def main():
    failures = []
    for name, (google, want) in CASES.items():
        got = walk_route.summarize(google)
        if got != want:
            failures.append(f"{name}: got {got!r}, expected {want!r}")
    if failures:
        print("FAIL: walking directions")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print(f"PASS: {len(CASES)} sample Google answers read correctly")


if __name__ == "__main__":
    main()
