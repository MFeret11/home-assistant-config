# ==============================================================================
# NOW WATCHING
# ==============================================================================
# While an HDHomeRun tuner is in use (sensor.tuner0 / sensor.tuner1), looks up
# the program on its channel in xTeVe's guide and writes:
#   sensor.now_watching       the program title ("Live: NFL Football"), or
#                             "off" with no tuner in use. Attributes: channel,
#                             description, start/end, viewer (the IP the
#                             tuner streams to), game (see below).
#   sensor.now_watching_game  the Team Tracker sensor of the game on screen
#                             (sensor.philadelphia_eagles), or "none".
#                             Attributes leaders and big_games: each team's
#                             top player per stat and anyone having a big
#                             game (see "Game leaders" below).
#   sensor.tv_remote_viewers who is watching through xTeVe (family over
#                             Tailscale): their names ("Dad, Brother") or
#                             "none". Attribute viewers: name, channel,
#                             program and since, for each.
# A game counts as on screen when the guide's text names both of its teams and
# the game starts within the program (or up to PREGAME_S before it). The Home
# dashboard's game-stats card shows while sensor.now_watching_game isn't "none".
#
# xTeVe viewers: HA shares the Pi's network, so it reads the Pi's open
# connections (/proc/net/tcp). Each device connected to xTeVe's port is a
# viewer; the gitignored pyscript/private/tv_viewers.yaml says whose device
# each Tailscale address is (copy tv_viewers.yaml.example). xTeVe's tuner is
# the one streaming to the Pi's own address (the local end of xTeVe's
# connection to the HDHomeRun).
#
# Game leaders: while the game is live (and once more at the final), it reads
# ESPN's game summary at most every LEADERS_EVERY_S and keeps each team's top
# player per stat in LEADER_ROWS. A player at or past a row's "big game" mark
# is listed in big_games. Baseball has no leader list, so it reads the box
# score instead: each team's best hitter and starting pitcher (BASEBALL_BIG).
#
# It reads the guide xTeVe already serves (the nightly filtered file, see
# docs/network.md), at most once an hour while watching, and keeps it in
# memory. Both sensors change only when the channel or program changes, so
# they add few database writes.
# ==============================================================================

import time

GUIDE_URL = "http://127.0.0.1:34400/xmltv/xteve.xml"
GUIDE_MAX_AGE_S = 3600   # fetch the guide again after this long
CHECK_EVERY_S = 30       # re-check while watching (viewers, program changes)
SETTLE_S = 3             # wait for a channel change to settle
PREGAME_S = 3600         # a game can start up to this long before its program
GONE_AFTER_S = 90        # a viewer counts as gone after this long unseen
                         # (a channel change drops the connection for a moment)
XTEVE_PORT = 34400
HDHOMERUN_STREAM_PORT = 5004
VIEWERS_FILE = "/config/pyscript/private/tv_viewers.yaml"

SUMMARY_URL = ("https://site.api.espn.com/apis/site/v2/sports/"
               "{sport}/{league}/summary?event={event}")
LEADERS_EVERY_S = 60     # read the game summary at most this often

# Rows of the leaders table, per sport: (ESPN leader name, row label, big game
# at or past this number). A row with label None counts only for big games.
LEADER_ROWS = {
    "football": [
        ("passingYards", "Pass", 300),     # yards
        ("rushingYards", "Rush", 100),
        ("receivingYards", "Rec", 100),
        ("sacks", None, 2),
    ],
    "basketball": [
        ("points", "Pts", 30),
        ("rebounds", "Reb", 15),
        ("assists", "Ast", 12),
    ],
    "hockey": [
        ("goals", "Goals", 2),
        ("assists", "Ast", 3),
        ("points", "Pts", 3),
    ],
}
# Baseball big game: a hitter at or past any of these, or a pitcher's strikeouts.
BASEBALL_BIG = {"HR": 2, "H": 4, "RBI": 4, "K": 10}

TUNERS = ["sensor.tuner0", "sensor.tuner1"]
# Same teams as custom_templates/sports.jinja games_panel().
TEAM_SENSORS = [
    "sensor.philadelphia_eagles",
    "sensor.nba_philadelphia_76ers",
    "sensor.mlb_philadelphia_phillies",
    "sensor.nhl_philadelphia_flyers",
]
NOW_WATCHING = "sensor.now_watching"
NOW_WATCHING_GAME = "sensor.now_watching_game"
WATCHING_ATTRS = {"friendly_name": "Now Watching", "icon": "mdi:television-classic"}
GAME_ATTRS = {"friendly_name": "Now Watching Game", "icon": "mdi:scoreboard"}
TV_REMOTE_VIEWERS = "sensor.tv_remote_viewers"
VIEWERS_ATTRS = {"friendly_name": "TV Remote Viewers", "icon": "mdi:account-eye"}

_guide = {"fetched": 0, "channels": {}}
_people = {"by_ip": None}   # Tailscale address → name, read once from VIEWERS_FILE
_viewers = {}               # name → {"since": ts, "seen": ts, "channel": ..., "program": ...}
_leaders = {"event": None, "fetched": 0, "final": False, "rows": [], "big": []}


@pyscript_compile
def _download(url, timeout=10):
    """Blocking GET of the guide; the body as bytes, or None on any error."""
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        return None


@pyscript_compile
def _parse_guide(xml_bytes):
    """XMLTV → {"29.1 WTXFDT": [(start_ts, stop_ts, title, description), ...]}.
    Keyed by xTeVe's display name, which is the tuner's "number name"."""
    import datetime
    import xml.etree.ElementTree as ET

    def ts(text):
        return datetime.datetime.strptime(text, "%Y%m%d%H%M%S %z").timestamp()

    root = ET.fromstring(xml_bytes)
    names = {}
    for ch in root.findall("channel"):
        names[ch.get("id")] = (ch.findtext("display-name") or "").strip()
    channels = {}
    for p in root.findall("programme"):
        name = names.get(p.get("channel"))
        if not name:
            continue
        try:
            start, stop = ts(p.get("start")), ts(p.get("stop"))
        except (TypeError, ValueError):
            continue
        channels.setdefault(name, []).append(
            (start, stop, (p.findtext("title") or "").strip(), (p.findtext("desc") or "").strip()))
    return channels


@pyscript_compile
def _fetch_summary(url, timeout=10):
    """ESPN's game summary, cut down to the parts the leaders need:
    {"leaders": [...], "players": [...]}, or None on any error."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read())
    except Exception:
        return None
    return {"leaders": data.get("leaders") or [],
            "players": (data.get("boxscore") or {}).get("players") or []}


@pyscript_compile
def game_leaders(summary, sport, us_id, rows_by_sport, baseball_big):
    """(table rows, big games) from a cut-down summary.
    Table row: {"label", "us", "us_line", "them", "them_line"}; a side with no
    leader is "". Big game: "S. Barkley (PHI) · 24 CAR, 142 YDS, 2 TD"."""
    us_id = str(us_id)

    def side(team):
        return "us" if str(team.get("id")) == us_id else "them"

    found, big = {}, []          # found[(label, side)] = (name, line)
    if sport == "baseball":
        for team in summary.get("players") or []:
            who, abbr = side(team.get("team") or {}), (team.get("team") or {}).get("abbreviation", "")
            for group in team.get("statistics") or []:
                labels = group.get("labels") or []
                rows = []
                for a in group.get("athletes") or []:
                    stats = dict(zip(labels, a.get("stats") or []))
                    rows.append((a.get("athlete", {}).get("shortName", ""), stats))
                if not rows:
                    continue

                def num(stats, key):
                    try:
                        return float(stats.get(key) or 0)
                    except ValueError:
                        return 0.0

                if "IP" in labels:       # pitching: the starter is listed first
                    name, st = rows[0]
                    line = f"{st.get('IP', '0')} IP, {st.get('K', '0')} K, {st.get('ER', '0')} ER"
                    found[("Pitch", who)] = (name, line)
                    if num(st, "K") >= baseball_big["K"]:
                        big.append(f"{name} ({abbr}) · {line}")
                else:                    # batting: most bases and runs driven in
                    def score(row):
                        st = row[1]
                        return num(st, "H") + 3 * num(st, "HR") + num(st, "RBI")
                    best = max(rows, key=score)
                    for name, st in rows:
                        parts = [st.get("H-AB", "0-0")]
                        if num(st, "HR"):
                            parts.append(f"{st['HR']} HR" if num(st, "HR") > 1 else "HR")
                        if num(st, "RBI"):
                            parts.append(f"{st['RBI']} RBI")
                        line = ", ".join(parts)
                        if (name, st) == best:
                            found[("Bat", who)] = (name, line)
                        if any(num(st, k) >= baseball_big[k] for k in ("HR", "H", "RBI")):
                            big.append(f"{name} ({abbr}) · {line}")
        labels = ["Bat", "Pitch"]
    else:
        rows = rows_by_sport.get(sport) or []
        marks = {key: (label, mark) for key, label, mark in rows}
        for team in summary.get("leaders") or []:
            who, abbr = side(team.get("team") or {}), (team.get("team") or {}).get("abbreviation", "")
            for cat in team.get("leaders") or []:
                if cat.get("name") not in marks or not cat.get("leaders"):
                    continue
                label, mark = marks[cat["name"]]
                top = cat["leaders"][0]
                name = (top.get("athlete") or {}).get("shortName", "")
                line = str(top.get("displayValue", ""))
                if label:
                    found[(label, who)] = (name, line)
                try:
                    value = float(top.get("value"))
                except (TypeError, ValueError):
                    try:
                        value = float(line)
                    except ValueError:
                        value = 0.0
                if value >= mark:
                    shown = line if label else f"{line} {(cat.get('displayName') or cat['name']).lower()}"
                    big.append(f"{name} ({abbr}) · {shown}")
        labels = [label for _, label, _ in rows if label]

    table = []
    for label in labels:
        us, them = found.get((label, "us"), ("", "")), found.get((label, "them"), ("", ""))
        if us[0] or them[0]:
            table.append({"label": label, "us": us[0], "us_line": us[1],
                          "them": them[0], "them_line": them[1]})
    return table, list(dict.fromkeys(big))


@pyscript_compile
def _read_people(path):
    """VIEWERS_FILE as {address: name}; {} when the file is missing."""
    import yaml
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}
    by_ip = {}
    for name, addresses in data.items():
        for address in addresses or []:
            by_ip[str(address).strip()] = str(name)
    return by_ip


@pyscript_compile
def _connections():
    """The Pi's established TCP connections as (local_ip, local_port, remote_ip,
    remote_port), from /proc/net/tcp and tcp6 (IPv4-mapped addresses only)."""
    import socket
    import struct
    found = []
    for path, v6 in (("/proc/net/tcp", False), ("/proc/net/tcp6", True)):
        try:
            with open(path) as f:
                lines = f.readlines()[1:]
        except OSError:
            continue
        for line in lines:
            cols = line.split()
            if len(cols) < 4 or cols[3] != "01":   # 01 = ESTABLISHED
                continue
            ends = []
            for end in (cols[1], cols[2]):
                hex_ip, hex_port = end.split(":")
                if v6:
                    if not hex_ip.startswith("0000000000000000FFFF0000"):
                        break
                    hex_ip = hex_ip[24:]
                ip = socket.inet_ntoa(struct.pack("<I", int(hex_ip, 16)))
                ends.append((ip, int(hex_port, 16)))
            if len(ends) == 2:
                found.append((ends[0][0], ends[0][1], ends[1][0], ends[1][1]))
    return found


def xteve_clients(connections):
    """(addresses connected to xTeVe, the Pi's own address toward the HDHomeRun)."""
    clients, pi_ip = set(), None
    for local_ip, local_port, remote_ip, remote_port in connections:
        if local_port == XTEVE_PORT and remote_ip != "127.0.0.1":
            clients.add(remote_ip)
        if remote_port == HDHOMERUN_STREAM_PORT:
            pi_ip = local_ip
    return clients, pi_ip


def viewer_name(address, people):
    """Whose device this is: the name from VIEWERS_FILE, else a plain label."""
    if address in people:
        return people[address]
    if address.startswith("100."):
        return f"Tailscale {address}"
    return f"In the house ({address})"


def program_at(channels, channel_name, now_ts):
    """The (start, stop, title, description) airing on a channel, or None."""
    for prog in channels.get(channel_name, []):
        if prog[0] <= now_ts < prog[1]:
            return prog
    return None


def _names(attrs, side):
    """A team's names as the guide may write them: "Eagles", "Philadelphia Eagles"."""
    found = []
    for key in (f"{side}_name", f"{side}_long_name"):
        if attrs.get(key):
            found.append(str(attrs[key]).lower())
    return found


def _mentions(text, names):
    for name in names:
        if name in text:
            return True
    return False


def game_on_program(prog, games):
    """The Team Tracker entity whose game this program shows, or None.
    games: [(entity_id, state, attributes)]."""
    import datetime
    text = (prog[2] + " " + prog[3]).lower()
    for entity_id, game_state, attrs in games:
        if game_state not in ("PRE", "IN", "POST"):
            continue
        try:
            kickoff = datetime.datetime.fromisoformat(
                str(attrs.get("date")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        if not (prog[0] - PREGAME_S <= kickoff < prog[1]):
            continue
        if _mentions(text, _names(attrs, "team")) and _mentions(text, _names(attrs, "opponent")):
            return entity_id
    return None


def _get(entity_id):
    try:
        return state.get(entity_id)
    except Exception:
        return None


def _attrs(entity_id):
    try:
        return state.getattr(entity_id) or {}
    except Exception:
        return {}


def _active_tuners():
    """[(channel name, IP it streams to)] for tuners in use, e.g. ("29.1 WTXFDT", "192.168.1.50")."""
    active = []
    for tuner in TUNERS:
        if _get(tuner) in (None, "", "idle", "unknown", "unavailable"):
            continue
        a = _attrs(tuner)
        if a.get("vct_number") and a.get("vct_name"):
            active.append((f"{a['vct_number']} {a['vct_name']}", a.get("target_ip")))
    return active


def _load_guide(force=False):
    if not force and time.time() - _guide["fetched"] < GUIDE_MAX_AGE_S:
        return
    data = task.executor(_download, GUIDE_URL)
    if data is None:
        log.warning(f"now_watching: couldn't read the guide at {GUIDE_URL}")
        return
    try:
        _guide["channels"] = task.executor(_parse_guide, data)
        _guide["fetched"] = time.time()
    except Exception as e:
        log.warning(f"now_watching: couldn't parse the guide: {e}")


def _write(entity_id, value, attrs):
    """Write only on a change, so a steady program adds no database rows."""
    if _get(entity_id) != value or dict(_attrs(entity_id)) != attrs:
        state.set(entity_id, value, attrs)


def _update_leaders(game):
    """Refresh _leaders for the game on screen: while it is live, at most every
    LEADERS_EVERY_S, and once more after the final."""
    if not game:
        _leaders.update(event=None, rows=[], big=[])
        return
    a = _attrs(game)
    game_state = _get(game)
    if _leaders["event"] != a.get("event_id"):
        _leaders.update(event=a.get("event_id"), fetched=0, final=False, rows=[], big=[])
    if game_state == "PRE" or not a.get("event_id"):
        return
    if game_state == "POST" and _leaders["final"]:
        return
    if time.time() - _leaders["fetched"] < LEADERS_EVERY_S:
        return
    _leaders["fetched"] = time.time()
    url = SUMMARY_URL.format(sport=a.get("sport_path"), league=a.get("league_path"),
                             event=a.get("event_id"))
    summary = task.executor(_fetch_summary, url)
    if summary is None:
        return                      # keep the last good table; try again next time
    rows, big = game_leaders(summary, a.get("sport"), a.get("team_id"),
                             LEADER_ROWS, BASEBALL_BIG)
    _leaders.update(rows=rows, big=big, final=game_state == "POST")


def _update(active):
    now_ts = time.time()
    _load_guide()
    for name, _ in active:
        if name not in _guide["channels"]:
            _load_guide(force=True)   # a channel the cached guide lacks: maybe it's new
            break
    games = []
    for e in TEAM_SENSORS:
        games.append((e, _get(e), _attrs(e)))

    # Show the tuner with a Philly game on it, else the first one in use.
    pick = None
    for name, viewer in active:
        prog = program_at(_guide["channels"], name, now_ts)
        game = game_on_program(prog, games) if prog else None
        if pick is None or (game and not pick[3]):
            pick = (name, viewer, prog, game)
    name, viewer, prog, game = pick

    attrs = dict(WATCHING_ATTRS, channel=name, viewer=viewer, game=game or "none")
    if prog:
        attrs.update(description=prog[3], start=_iso(prog[0]), end=_iso(prog[1]))
    _write(NOW_WATCHING, prog[2] if prog else "Not in guide", attrs)
    _update_leaders(game)
    _write(NOW_WATCHING_GAME, game or "none",
           dict(GAME_ATTRS, channel=name, leaders=_leaders["rows"], big_games=_leaders["big"]))
    _update_viewers(active, now_ts)


def _update_viewers(active, now_ts):
    """Who is watching through xTeVe, and on which channel."""
    if _people["by_ip"] is None:
        _people["by_ip"] = task.executor(_read_people, VIEWERS_FILE)
    clients, pi_ip = xteve_clients(task.executor(_connections))
    channel = None
    for name, streams_to in active:
        if streams_to == pi_ip:
            channel = name
    prog = program_at(_guide["channels"], channel, now_ts) if channel else None
    for address in clients:
        who = viewer_name(address, _people["by_ip"])
        entry = _viewers.setdefault(who, {"since": now_ts})
        entry.update(seen=now_ts, channel=channel or "", program=prog[2] if prog else "")
    for who in list(_viewers):
        if now_ts - _viewers[who]["seen"] > GONE_AFTER_S:
            del _viewers[who]
    _write_viewers()


def _write_viewers():
    names = sorted(_viewers)
    rows = [{"name": who, "channel": _viewers[who]["channel"],
             "program": _viewers[who]["program"], "since": _iso(_viewers[who]["since"])}
            for who in names]
    value = ", ".join(names) if names else "none"
    if _get(TV_REMOTE_VIEWERS) != value or _attrs(TV_REMOTE_VIEWERS).get("viewers") != rows:
        state.set(TV_REMOTE_VIEWERS, value, dict(VIEWERS_ATTRS, viewers=rows))


def _iso(ts):
    import datetime
    return datetime.datetime.fromtimestamp(ts).astimezone().isoformat()


@time_trigger("startup")
@state_trigger("sensor.tuner0", "sensor.tuner1")
def now_watching_follow():
    """Follow the tuners while one is in use; "off" once both are idle."""
    task.unique("now_watching_follow")
    task.sleep(SETTLE_S)
    while True:
        active = _active_tuners()
        if not active:
            _write(NOW_WATCHING, "off", dict(WATCHING_ATTRS))
            _update_leaders(None)
            _write(NOW_WATCHING_GAME, "none", dict(GAME_ATTRS))
            _viewers.clear()
            _write_viewers()
            return
        _update(active)
        task.sleep(CHECK_EVERY_S)
