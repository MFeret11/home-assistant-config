# ==============================================================================
# THEATER COMMON: the app lists and safe state helpers that theater.py and
# modules/theater_posters.py both use.
# ==============================================================================
# The safe_* helpers return a default or log a warning instead of raising, so
# one offline device can't stop a whole sequence. Saving this file reloads
# theater.py (edit it with the theater idle).
# ==============================================================================
from shared_entities import (  # pyscript/modules/shared_entities.py
    BATOCERA_CURRENT,
    BATOCERA_STATE,
    ONN_PRO,
    ONN_REMOTE,
)

# ------------------------------------------------------------------------------
# ENTITY IDS AND APP LISTS
# ------------------------------------------------------------------------------
ONN_PRO_2 = "media_player.onn_pro_2"

BATOCERA_SYSTEM = "sensor.batocera_system"
BATOCERA_GAME = "sensor.batocera_current_game"

# ASUS ROG Gaming PC (HASS.Agent & Moonlight)
PC_SWITCH = "switch.gaming_pc"
PC_ONLINE = "binary_sensor.gaming_pc_online"
PC_GPU_TEMP = "sensor.desktop_rspn8nu_gputemperature"

THEATER_SELECT = "input_select.basement_theater_mode"
THEATER_POSTER = "sensor.theater_current_poster"

ANNOUNCER_VOLUME = "input_number.theater_announcer_volume"
ANNOUNCER_PRESET = "input_select.theater_announcer_preset"

# Onn apps, by Android package name
STREMIO_APP = "com.stremio.one"
NETFLIX_APP = "com.netflix.ninja"
YOUTUBE_TV_APP = "com.google.android.youtube.tv"
YOUTUBE_APPS = {YOUTUBE_TV_APP, "com.google.android.youtube"}
SPOTIFY_TV_APP = "com.spotify.tv.android"
HDHOMERUN_APP = "com.silicondust.view"
MOONLIGHT_APP = "com.limelight"
PRIME_VIDEO_PACKAGE = "com.amazon.amazonvideo.livingroom"

PRIME_VIDEO_APPS = {
    "com.amazon.amazonvideo.livingroom",
    "com.amazon.avod.thirdpartyclient",
    "com.amazon.aiv.eu",
    "com.amazon.primevideo.tv",
    "com.amazon.video",
}

# Which theater mode an app on the Onn means (see update_theater_mode)
MOVIE_APPS = {
    STREMIO_APP,
    *YOUTUBE_APPS,
    NETFLIX_APP,
    *PRIME_VIDEO_APPS,
}

MUSIC_APPS = {
    SPOTIFY_TV_APP,
    "com.spotify.music",
}

SPORTS_APPS = {
    HDHOMERUN_APP,              # HDHomeRun
    "com.armata.televizio",     # Televizio
    "ar.tvplayer.tv",           # TiviMate
    "com.espn.score_center",    # ESPN
    "com.foxsports.videogo",    # Fox Sports
    "com.cbs.app",              # Paramount+ / CBS Sports
}

# Apps that get the booth announcer bar (center-channel trim). Prime carries TNF.
ANNOUNCER_BAR_APPS = SPORTS_APPS | PRIME_VIDEO_APPS
ANNOUNCER_BAR = "binary_sensor.theater_announcer_bar"

GAME_APPS = {
    MOONLIGHT_APP,              # Moonlight Game Streaming
    "com.limelight.android",    # Moonlight Variant
    "com.valvesoftware.steamlink", # Steam Link
}

RETRO_2CH_SYSTEMS = {
    "nes", "snes", "gb", "gba", "gbc", "genesis", "megadrive",
    "mastersystem", "gamegear", "atari2600", "atari7800", "pce",
}

# Receiver sound program per app (route_app_audio_mode). Sports apps get the sports
# program instead, and an app missing here gets Standard.
APP_AUDIO_MODES = {
    "com.google.android.youtube.tv": "Surround Decoder",
    "com.google.android.youtube": "Surround Decoder",
    "com.stremio.one": "Standard",
    "com.netflix.ninja": "Standard",
    "com.amazon.amazonvideo.livingroom": "Standard",
    "com.amazon.avod.thirdpartyclient": "Standard",
    "com.amazon.aiv.eu": "Standard",
    "com.amazon.primevideo.tv": "Standard",
    "com.amazon.video": "Standard",
    "com.spotify.tv.android": "7ch Stereo",
    "com.spotify.music": "7ch Stereo",
    "com.limelight": "Surround Decoder",
    "com.limelight.android": "Surround Decoder",
    "com.valvesoftware.steamlink": "Surround Decoder",
}


# ------------------------------------------------------------------------------
# SAFE STATE READS AND SERVICE CALLS; THE ONN'S FOREGROUND APP
# ------------------------------------------------------------------------------
def safe_state_get(entity_id, default=None):
    """An entity's state, or default if it's missing or the read fails."""
    try:
        val = state.get(entity_id)
        return val if val is not None else default
    except Exception:
        return default


# The Batocera NUC draws about 0.03A off and 0.1A or more running. Its relay stays on.
BATOCERA_ON_AMPS = 0.05
NUC_AUTOMATION = "input_boolean.theater_nuc_automation"  # off: leave the NUC alone


def batocera_theater_state():
    """sensor.batocera_state ('playing', 'idle'), but 'off' unless the NUC is drawing
    power on the theater plug. The NUC sometimes runs in the office with the plug left
    here, and a game there must not drive the theater. The state also keeps its last
    value after a power-off. With no current reading, the reported state stands."""
    amps = safe_float(safe_state_get(BATOCERA_CURRENT), None)
    if amps is not None and amps < BATOCERA_ON_AMPS:
        return "off"
    return safe_state_get(BATOCERA_STATE)


def safe_state_getattr(entity_id, attr, default=None):
    """One attribute of an entity, or default if it's missing or the read fails."""
    try:
        attrs = state.getattr(entity_id) or {}
        return attrs.get(attr, default)
    except Exception:
        return default


def safe_service(service_func, **kwargs):
    """Call a service, logging a warning instead of raising if it fails (for example, an
    offline device)."""
    try:
        service_func(**kwargs)
    except Exception as e:
        name = getattr(service_func, "__name__", str(service_func))
        log.warning(f"[Theater] safe_service failed: {name} {kwargs}: {e}")


def safe_float(value, default=0.0):
    """value as a float, or default if it isn't a number."""
    try:
        return float(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def normalize_app_id(app_id):
    """Drop an activity suffix: 'com.app/.MainActivity' becomes 'com.app'."""
    if app_id and "/" in app_id:
        return app_id.split("/")[0]
    return app_id


LAUNCHER_APPS = {"com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher"}


def _is_launcher(app_id):
    """True for the Google TV home screen, or when no app is reported."""
    return not app_id or app_id in LAUNCHER_APPS


def get_active_app_id():
    """Single source of truth for the foreground app (Android TV Remote entities)."""
    app_id = (
        safe_state_getattr(ONN_PRO, "app_id")
        or safe_state_getattr(ONN_PRO, "app_name")
        or safe_state_getattr(ONN_REMOTE, "current_activity")
    )
    if app_id:
        return normalize_app_id(app_id)
    return None
