# ==============================================================================
# ONN PLAYBACK POLLER
# ==============================================================================
# While the theater is in use, asks the Onn every POLL_S seconds whether the
# foreground app is playing or paused and writes the answer to
# sensor.theater_onn_playback: playing, paused, idle, unknown, or off.
#
# It exists because the ADB media player (media_player.theater_onn_pro_adb)
# reads "off" while the Onn plays (androidtv library bug, see
# modules/onn_media_session.py). The basement lighting, the Now Playing art and
# the dashboard play/pause chip read this sensor first and fall back to the ADB
# player when it says unknown or off.
#
# It reuses HA's own ADB connection (androidtv.adb_command), so it needs no
# separate ADB key. The command's answer only changes on play/pause, so it adds
# no steady database writes.
# ==============================================================================

from onn_media_session import MEDIA_SESSION_COMMAND, playback_state
from shared_entities import ONN_ADB, ONN_PLAYBACK, ONN_PRO, THEATER_IN_USE

POLL_S = 5
SENSOR_ATTRS = {"friendly_name": "Theater Onn Playback", "icon": "mdi:play-pause"}


def _get(entity_id):
    try:
        return state.get(entity_id)
    except NameError:  # pyscript raises NameError for an entity that doesn't exist
        return None


def _set_playback(value):
    """Write the sensor only when the answer changes."""
    if _get(ONN_PLAYBACK) != value:
        state.set(ONN_PLAYBACK, value, SENSOR_ATTRS)


def _ask_onn():
    """One poll: the command's output, or None if the ADB player couldn't answer."""
    if _get(ONN_ADB) in [None, "unavailable"]:
        return None
    try:
        response = service.call("androidtv", "adb_command", entity_id=ONN_ADB,
                                command=MEDIA_SESSION_COMMAND, return_response=True)
    except Exception as e:  # ADB dropped or timed out; the next poll tries again
        log.debug(f"[Onn playback] adb_command failed: {e}")
        return None
    if not isinstance(response, dict):
        return None
    return (response.get(ONN_ADB) or {}).get("adb_response")


def read_playback():
    """playing / paused / idle from the Onn, 'off' when it sleeps, 'unknown' when
    there is no answer."""
    if _get(ONN_PRO) != "on":
        return "off"
    app_id = (state.getattr(ONN_PRO) or {}).get("app_id")
    return playback_state(_ask_onn(), app_id) or "unknown"


@time_trigger("startup")
@state_trigger(f"{THEATER_IN_USE} == 'on'")
def onn_playback_poller():
    """Poll while the theater is in use; 'off' once it isn't."""
    task.unique("onn_playback_poller")
    while _get(THEATER_IN_USE) == "on":
        _set_playback(read_playback())
        task.sleep(POLL_S)
    _set_playback("off")
