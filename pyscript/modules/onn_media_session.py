# ==============================================================================
# PYSCRIPT MODULE: ONN PLAYBACK FROM ITS MEDIA SESSIONS
# ==============================================================================
# Works out whether the Onn is playing or paused from `dumpsys media_session`,
# for pyscript/onn_playback.py. Plain Python, no pyscript globals, so
# tests/test_onn_media_session.py can run it directly.
#
# Why not the ADB media player's own state: androidtv 0.0.75 checks the screen
# with `dumpsys display | grep -q`, and on this Onn that grep closes the pipe
# early, dumpsys prints "Failed to write ... Broken pipe" first, and the
# library reads that as screen off. So the player reads "off" while a movie
# plays (2026-11-21).
#
# Saving this file reloads onn_playback.py.
# ==============================================================================

# Runs on the Onn through androidtv.adb_command. sed reads the whole dump (no
# early pipe close, so no broken-pipe noise), and keeps only three kinds of line,
# so the answer changes only when playback does:
#   P <package>   a media session's app
#   A true|false  whether that session is active
#   S <number>    its PlaybackState code. Android 14 prints it as a name with
#                 the number after it ("state=PAUSED(2)"); older Android as
#                 "state=2". Both give "S 2".
MEDIA_SESSION_COMMAND = (
    "dumpsys media_session 2>/dev/null | sed -n"
    " -e 's/^ *package=\\(.*\\)$/P \\1/p'"
    " -e 's/^ *active=\\(.*\\)$/A \\1/p'"
    " -e 's/.*state=PlaybackState {state=[A-Z_(]*\\([0-9][0-9]*\\).*/S \\1/p'"
)

# Android PlaybackState codes
# (developer.android.com/reference/android/media/session/PlaybackState).
PAUSED_CODES = {2}
# Playing, fast forward, rewind, buffering, connecting, skipping: the movie is
# still on screen, so the lights stay dark.
PLAYING_CODES = {3, 4, 5, 6, 8, 9, 10}


def parse_sessions(output):
    """List of (package, active, code) from MEDIA_SESSION_COMMAND output.
    code is None when a session showed no PlaybackState line."""
    sessions = []
    for line in (output or "").splitlines():
        kind, _, value = line.strip().partition(" ")
        value = value.strip()
        if kind == "P":
            sessions.append([value, False, None])
        elif kind == "A" and sessions:
            sessions[-1][1] = value == "true"
        elif kind == "S" and sessions and value.isdigit():
            sessions[-1][2] = int(value)
    return [tuple(s) for s in sessions]


def playback_state(output, foreground_app):
    """'playing', 'paused' or 'idle' for the foreground app's media session.
    None when there is no answer: no output, no foreground app, or the app has no
    session with a state (some apps never publish one). Callers then fall back
    to the ADB media player."""
    if not output or not foreground_app:
        return None
    mine = [s for s in parse_sessions(output) if s[0] == foreground_app and s[2] is not None]
    if not mine:
        return None
    active = [s for s in mine if s[1]]
    code = (active or mine)[0][2]
    if code in PLAYING_CODES:
        return "playing"
    if code in PAUSED_CODES:
        return "paused"
    return "idle"
