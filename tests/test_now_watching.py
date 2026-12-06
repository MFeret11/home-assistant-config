"""
Now Watching checks: pyscript/now_watching.py reads xTeVe's guide, finds the
Philly game a program shows, and turns /proc/net/tcp lines into xTeVe viewers.
Uses sample data only; never calls xTeVe.

Run: python3 tests/test_now_watching.py
"""
import builtins
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "pyscript"))


class Anything:
    def __getattr__(self, name):
        return Anything()

    def __call__(self, *args, **kwargs):
        if len(args) == 1 and callable(args[0]) and not kwargs:
            return args[0]
        return Anything()


for name in ("state", "task", "log"):
    setattr(builtins, name, Anything())
for name in ("state_trigger", "time_trigger"):
    setattr(builtins, name, lambda *a, **k: (lambda fn: fn))
builtins.pyscript_compile = lambda fn: fn
import now_watching as nw  # noqa: E402

GUIDE = b"""<?xml version="1.0" encoding="UTF-8"?>
<tv>
  <channel id="1025"><display-name>29.1 WTXFDT</display-name></channel>
  <channel id="1012"><display-name>3.1 KYW-TV</display-name></channel>
  <programme channel="1025" start="20261206210000 +0000" stop="20261207000000 +0000">
    <title lang="en">Live: NFL Football</title>
    <desc lang="en">The Cardinals host the Eagles in NFL regular-season play at State Farm Stadium.</desc>
  </programme>
  <programme channel="1012" start="20261206212500 +0000" stop="20261207000000 +0000">
    <title lang="en">Live: NFL Football</title>
    <desc lang="en">The Patriots host the Bills in AFC East play.</desc>
  </programme>
</tv>"""

EAGLES = {"team_name": "Eagles", "team_long_name": "Philadelphia Eagles",
          "opponent_name": "Cardinals", "opponent_long_name": "Arizona Cardinals",
          "date": "2026-12-06T21:05Z"}
FIVE_PM = 1796594400                # 2026-12-06 22:00 UTC (5 PM Eastern)


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}: {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    return ok


def main():
    results = []
    channels = nw._parse_guide(GUIDE)
    fox = nw.program_at(channels, "29.1 WTXFDT", FIVE_PM)
    cbs = nw.program_at(channels, "3.1 KYW-TV", FIVE_PM)
    results.append(check("program on Fox 29 at 5 PM", fox[2] if fox else None, "Live: NFL Football"))
    results.append(check("nothing on an unknown channel", nw.program_at(channels, "6.1 WPVI-HD", FIVE_PM), None))
    games = [("sensor.philadelphia_eagles", "IN", EAGLES)]
    results.append(check("Eagles game found on Fox", nw.game_on_program(fox, games), "sensor.philadelphia_eagles"))
    results.append(check("no Philly game on the Bills game", nw.game_on_program(cbs, games), None))
    next_week = dict(EAGLES, date="2026-12-13T18:00Z")
    results.append(check("next week's Eagles game isn't this program",
                         nw.game_on_program(fox, [("sensor.philadelphia_eagles", "PRE", next_week)]), None))

    # /proc/net/tcp style rows: xTeVe on :34400 (0x8660) serving two devices, and
    # xTeVe's own stream from the HDHomeRun (:5004 = 0x138C).
    conns = [("100.64.0.1", 34400, "100.64.0.11", 51000),
             ("192.168.1.203", 34400, "192.168.1.50", 52000),
             ("192.168.1.203", 40000, "192.168.1.221", 5004),
             ("127.0.0.1", 34400, "127.0.0.1", 53000)]
    clients, pi_ip = nw.xteve_clients(conns)
    results.append(check("xTeVe clients", clients, {"100.64.0.11", "192.168.1.50"}))
    results.append(check("Pi address toward the HDHomeRun", pi_ip, "192.168.1.203"))
    people = {"100.64.0.11": "Dad"}
    results.append(check("known Tailscale device", nw.viewer_name("100.64.0.11", people), "Dad"))
    results.append(check("unknown Tailscale device", nw.viewer_name("100.64.0.99", people), "Tailscale 100.64.0.99"))
    results.append(check("device in the house", nw.viewer_name("192.168.1.50", people), "In the house (192.168.1.50)"))

    # Game leaders from a cut-down ESPN summary.
    def leader(name, value, line, who):
        return {"name": name, "leaders": [{"value": value, "displayValue": line,
                                           "athlete": {"shortName": who}}]}
    football = {"leaders": [
        {"team": {"id": "21", "abbreviation": "PHI"}, "leaders": [
            leader("passingYards", 180, "15/22, 180 YDS", "J. Hurts"),
            leader("rushingYards", 142, "24 CAR, 142 YDS, 2 TD", "S. Barkley"),
            leader("sacks", 2, "2", "N. Smith Jr.")]},
        {"team": {"id": "22", "abbreviation": "ARI"}, "leaders": [
            leader("rushingYards", 38, "10 CAR, 38 YDS", "T. Allgeier")]}]}
    rows, big = nw.game_leaders(football, "football", "21", nw.LEADER_ROWS, nw.BASEBALL_BIG)
    results.append(check("football table rows", [r["label"] for r in rows], ["Pass", "Rush"]))
    results.append(check("our leader on our side", (rows[1]["us"], rows[1]["them"]), ("S. Barkley", "T. Allgeier")))
    results.append(check("big games", big, ["S. Barkley (PHI) · 24 CAR, 142 YDS, 2 TD",
                                            "N. Smith Jr. (PHI) · 2 sacks"]))
    baseball = {"players": [{"team": {"id": "22", "abbreviation": "PHI"}, "statistics": [
        {"labels": ["H-AB", "H", "RBI", "HR"], "athletes": [
            {"athlete": {"shortName": "K. Schwarber"}, "stats": ["2-4", "2", "4", "2"]},
            {"athlete": {"shortName": "B. Harper"}, "stats": ["1-3", "1", "0", "0"]}]},
        {"labels": ["IP", "ER", "K"], "athletes": [
            {"athlete": {"shortName": "C. Sanchez"}, "stats": ["7.0", "1", "11"]}]}]}]}
    rows, big = nw.game_leaders(baseball, "baseball", "22", nw.LEADER_ROWS, nw.BASEBALL_BIG)
    results.append(check("baseball best hitter", (rows[0]["us"], rows[0]["us_line"]),
                         ("K. Schwarber", "2-4, 2 HR, 4 RBI")))
    results.append(check("baseball big games", big, ["K. Schwarber (PHI) · 2-4, 2 HR, 4 RBI",
                                                     "C. Sanchez (PHI) · 7.0 IP, 11 K, 1 ER"]))

    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
