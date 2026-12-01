"""
Onn media-session parsing (pyscript/modules/onn_media_session.py).

sensor.theater_onn_playback comes from this parser, and the basement lighting reads it
first. Run: python3 tests/test_onn_media_session.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "pyscript", "modules")))
from onn_media_session import MEDIA_SESSION_COMMAND, parse_sessions, playback_state  # noqa: E402

STREMIO = "com.stremio.one"
YOUTUBE = "com.google.android.youtube.tv"

# What MEDIA_SESSION_COMMAND prints: newest session first.
TWO_SESSIONS = f"""P {STREMIO}
A true
S 3
P {YOUTUBE}
A false
S 2
"""


def test_parse():
    assert parse_sessions(TWO_SESSIONS) == [(STREMIO, True, 3), (YOUTUBE, False, 2)]
    assert parse_sessions("") == []
    assert parse_sessions(None) == []
    # A stray active/state line before any package is ignored
    assert parse_sessions("A true\nS 3\nP x\n") == [("x", False, None)]


def test_foreground_app_decides():
    assert playback_state(TWO_SESSIONS, STREMIO) == "playing"
    assert playback_state(TWO_SESSIONS, YOUTUBE) == "paused"


def test_states():
    for code, expected in [(3, "playing"), (6, "playing"), (2, "paused"), (1, "idle"), (0, "idle"), (7, "idle")]:
        out = f"P {STREMIO}\nA true\nS {code}\n"
        assert playback_state(out, STREMIO) == expected, (code, expected)


def test_active_session_wins():
    out = f"P {STREMIO}\nA false\nS 2\nP {STREMIO}\nA true\nS 3\n"
    assert playback_state(out, STREMIO) == "playing"


def test_no_answer_falls_back():
    assert playback_state("", STREMIO) is None
    assert playback_state(TWO_SESSIONS, None) is None
    assert playback_state(TWO_SESSIONS, "com.silicondust.view") is None  # no session
    assert playback_state(f"P {STREMIO}\nA true\n", STREMIO) is None      # no state line


def test_real_onn_output():
    # Captured from the Onn (Android 14) on 2026-12-01, Spotify paused.
    out = ("P com.spotify.tv.android\nA true\nS 2\nP com.android.bluetooth\nA false\nS 7\n"
           "P com.android.bluetooth\nA false\nS 7")
    assert playback_state(out, "com.spotify.tv.android") == "paused"
    assert playback_state(out, "com.android.bluetooth") == "idle"


def test_command_reads_named_states():
    # Android 14 prints "state=PAUSED(2)"; the first version of the command only
    # matched "state=2" and returned empty codes on the Onn.
    assert "[A-Z_(]*" in MEDIA_SESSION_COMMAND


def test_command_never_closes_the_pipe_early():
    # grep -q / grep -m / head close the pipe early, and dumpsys then prints the
    # broken-pipe line this module exists to avoid.
    for early in ["grep -q", "grep -m", "head", "-m 1"]:
        assert early not in MEDIA_SESSION_COMMAND, early
    assert "2>/dev/null" in MEDIA_SESSION_COMMAND


def main():
    tests = [test_parse, test_foreground_app_decides, test_states, test_active_session_wins,
             test_no_answer_falls_back, test_real_onn_output, test_command_reads_named_states,
             test_command_never_closes_the_pipe_early]
    for t in tests:
        t()
        print(f"  ✓ {t.__name__}")
    print(f"All {len(tests)} Onn media-session tests passed.")


if __name__ == "__main__":
    main()
