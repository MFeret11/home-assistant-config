# ==============================================================================
# THEATER: modes, receiver and sound, posters, sessions, live TV tuners
# ==============================================================================
# Sections, in order (search for the capitalised heading):
#   ENTITY IDS
#   SMALL HELPERS        sound modes, Spotify, Onn apps, projector state
#   POSTERS              the triggers that redraw them
#   DASHBOARD MODE PICKER, AND POSTERS AT STARTUP
#   WORKING OUT THE THEATER MODE; RECEIVER AND ONN POWER BUTTONS
#   SOUND MODES, VOLUME AND THE ANNOUNCER LEVEL
#   HARDWARE INTERLOCK CALLS (the interlocks themselves live in interlocks.py)
#   STARTING SESSIONS: movie, game, PC game, music
#   HDHOMERUN TUNER CONTROL
#   SPORTS, CURTAIN CALL AND MANUAL SERVICES
#   MOVIE SEARCH (Stremio deep link)
#
# Modules this file uses (in pyscript/modules/):
#   theater_common.py    app lists and the safe_* state helpers
#   theater_posters.py   which poster and box art to show, and the fallback art
#   theater_art.py       the online poster and box art lookups, their cache and
#                        the outage backoff
#
# Background and rules: AGENTS.md and docs/theater-audio.md.
# ==============================================================================
import time
import urllib.parse

BOOT_TIMESTAMP = time.time()

from theater_art import (  # pyscript/modules/theater_art.py: the art cache and outage backoff, for the status service and Stremio search
    _ART_CACHE,
    _CIRCUIT_STATE,
    _fetch_json,
    _is_circuit_open,
)

try:
    pyscript_compile
except NameError:
    def pyscript_compile(func):
        return func

# ------------------------------------------------------------------------------
# ENTITY IDS (the app lists are in modules/theater_common.py, the fallback art
# in modules/theater_posters.py)
# ------------------------------------------------------------------------------
from shared_entities import (  # pyscript/modules/shared_entities.py
    RECEIVER,
    RECEIVER_ZONE_2,
    ONN_PRO,
    ONN_ADB,
    ONN_PLAYBACK,
    ONN_REMOTE,
    PROJECTOR_SWITCH,
    PROJECTOR_CURRENT,
    BATOCERA_SWITCH,
    BATOCERA_CURRENT,
    BATOCERA_STATE,
    PC_ACTIVE_WINDOW,
    THEATER_MODE,
    THEATER_IN_USE,
    THEATER_BOXART,
    SOCIAL_SOURCE,
    MODE_SOCIAL,
    MODE_DAILY,
    LIGHTING_MODE_SELECT,
    CURTAIN_CALL,
    SPOTIFY_PLAYER,
    FEATURED_TEAM,
    MMWAVE_PRESENCE,
)
from theater_common import (  # pyscript/modules/theater_common.py: app lists, safe state helpers
    ANNOUNCER_BAR,
    ANNOUNCER_BAR_APPS,
    ANNOUNCER_PRESET,
    ANNOUNCER_VOLUME,
    APP_AUDIO_MODES,
    BATOCERA_GAME,
    BATOCERA_ON_AMPS,
    BATOCERA_SYSTEM,
    batocera_theater_state,
    GAME_APPS,
    get_active_app_id,
    HDHOMERUN_APP,
    _is_launcher,
    MOONLIGHT_APP,
    MOVIE_APPS,
    MUSIC_APPS,
    NETFLIX_APP,
    NUC_AUTOMATION,
    ONN_PRO_2,
    PC_GPU_TEMP,
    PC_ONLINE,
    PC_SWITCH,
    PRIME_VIDEO_PACKAGE,
    RETRO_2CH_SYSTEMS,
    safe_float,
    safe_service,
    safe_state_get,
    safe_state_getattr,
    SPORTS_APPS,
    SPOTIFY_TV_APP,
    STREMIO_APP,
    THEATER_POSTER,
    THEATER_SELECT,
    YOUTUBE_TV_APP,
)
from theater_posters import (  # pyscript/modules/theater_posters.py: which poster to show
    EAGLES_SENSOR,
    is_pc_game_playing,
    MOVIE_FALLBACK_BACKDROP,
    MOVIE_FALLBACK_POSTER,
    reset_boxart_idle,
    reset_poster_idle,
    _set_sports_poster,
    set_theater_poster,
    update_game_poster,
    update_theater_media_art,
)


# ------------------------------------------------------------------------------
# SMALL HELPERS: sound modes, Spotify, Onn apps, projector state
# (the safe_* state reads and service calls are in modules/theater_common.py)
# ------------------------------------------------------------------------------
SOUND_MODE_FALLBACKS = {
    "Surround Decoder": ["Action Game", "Standard"],
    "Action Game": ["Roleplaying Game", "Surround Decoder", "Standard"],
    "7ch Stereo": ["Surround Decoder", "Standard"],
}


def set_receiver_sound_mode(mode):
    """Select a Yamaha DSP program that actually exists on the receiver.
    The Yamaha integration asserts the name is in sound_mode_list, so check it first."""
    available = safe_state_getattr(RECEIVER, "sound_mode_list") or []
    candidates = [mode] + SOUND_MODE_FALLBACKS.get(mode, [])
    for cand in candidates:
        if not available or cand in available:
            safe_service(media_player.select_sound_mode, entity_id=RECEIVER, sound_mode=cand)
            return cand
    log.warning(f"[Theater] No valid sound mode for {mode!r}. Receiver offers: {available}")
    return None


def pause_spotify_if_playing():
    """Only pause when Spotify is actually playing or active (the entity rejects pause when idle/paused)."""
    st = safe_state_get(SPOTIFY_PLAYER)
    feats = int(safe_float(safe_state_getattr(SPOTIFY_PLAYER, "supported_features"), 0))
    if st in ["playing", "on"] and (feats & 1):  # 1 = PAUSE
        safe_service(media_player.media_pause, entity_id=SPOTIFY_PLAYER)


def launch_onn_app(package_name):
    """Open an app on the Onn by package name. Uses the Android TV Remote integration
    (deep link first where the app has one), or ADB if that integration is offline."""
    if not package_name:
        return
    # Map deep links / URI schemes (per Google TV Remote protocol recommendation)
    scheme = None
    if "stremio" in package_name:
        scheme = "stremio://"
    # No scheme for HDHomeRun: the app doesn't register hdhomerun://, and the
    # Onn's rejection drops the remote connection, losing the package launch.
    elif "limelight" in package_name or "moonlight" in package_name:
        scheme = "moonlight://"

    # The Android TV Remote integration is the normal path: deep link first, then package.
    if not _onn_remote_down():
        if scheme:
            safe_service(remote.turn_on, entity_id=ONN_REMOTE, activity=scheme)
        safe_service(remote.turn_on, entity_id=ONN_REMOTE, activity=package_name)
        return

    # Remote integration offline: launch through ADB instead.
    _onn_adb_command(f"monkey -p {package_name} -c android.intent.category.LAUNCHER 1")


def _onn_remote_down() -> bool:
    """True when the Onn's Android TV Remote integration is offline."""
    return safe_state_get(ONN_REMOTE) == "unavailable"


def _onn_adb_command(command):
    """Send a shell command over the ADB integration, if it's online."""
    if safe_state_get(ONN_ADB) in [None, "unavailable"]:
        return
    try:
        service.call("androidtv", "adb_command", entity_id=ONN_ADB, command=command)
    except Exception as e:
        log.warning(f"[Theater] ADB command failed ({command!r}): {e}")


def is_booting(grace_seconds=30) -> bool:
    """True for the first grace_seconds after this file loaded (HA start or a pyscript
    reload), so triggers firing on restored states are ignored."""
    return (time.time() - BOOT_TIMESTAMP) < grace_seconds


def is_projector_cold() -> bool:
    """True when the projector lamp is off and cool (current at or under 0.06 A). If the
    current sensor has no reading, falls back to the mains switch being off."""
    current = safe_float(safe_state_get(PROJECTOR_CURRENT), default=None)
    if current is not None:
        return current <= 0.06
    return safe_state_get(PROJECTOR_SWITCH) == "off"


# ------------------------------------------------------------------------------
# POSTERS: when to redraw them
# The poster and box art code is in modules/theater_posters.py; these
# triggers redraw it when what's playing changes.
# ------------------------------------------------------------------------------


@service
def theater_resilience_status():
    """Debug: how many art lookups are cached, and which services are being skipped after failures."""
    open_circuits = [s for s, state_dict in _CIRCUIT_STATE.items() if time.time() < state_dict.get("tripped_until", 0)]
    return {
        "cache_entries": len(_ART_CACHE),
        "open_circuits": open_circuits,
        "circuit_states": _CIRCUIT_STATE,
    }


@state_trigger(
    f"{ONN_PRO}, "
    f"{ONN_ADB}, "
    f"{ONN_PLAYBACK}, "
    f"{ONN_PRO}.media_title, "
    f"{ONN_PRO}.media_series_title, "
    f"{ONN_PRO}.entity_picture, "
    f"{ONN_PRO}.app_id, "
    f"{ONN_PRO}.app_name, "
    f"{ONN_PRO_2}.media_title, "
    f"{ONN_PRO_2}.entity_picture, "
    f"{ONN_REMOTE}, "
    f"{ONN_REMOTE}.current_activity, "
    f"{ANNOUNCER_VOLUME}, "
    f"{FEATURED_TEAM}, "
    # Team Tracker sensors: a score change redraws the scoreboard
    f"{EAGLES_SENSOR}, "
    f"{EAGLES_SENSOR}.team_score, "
    f"{EAGLES_SENSOR}.opponent_score, "
    "sensor.nhl_philadelphia_flyers.team_score, "
    "sensor.nhl_philadelphia_flyers.opponent_score, "
    "sensor.nba_philadelphia_76ers.team_score, "
    "sensor.nba_philadelphia_76ers.opponent_score, "
    "sensor.mlb_philadelphia_phillies.team_score, "
    "sensor.mlb_philadelphia_phillies.opponent_score, "
    f"{THEATER_MODE}, "
    f"{THEATER_IN_USE}"
)
def on_theater_media_changed():
    """Redraw the poster when what's playing changes. Waits 0.5 s so a burst of changes
    draws once."""
    # Debounce: a newer trigger cancels this run, so only the last burst event renders.
    task.unique("theater_media_art")
    task.sleep(0.5)
    update_theater_media_art()


@state_trigger(
    f"{BATOCERA_GAME}, "
    f"{BATOCERA_STATE}, "
    f"{BATOCERA_SYSTEM}, "
    f"{PC_ACTIVE_WINDOW}, "
    f"{PC_GPU_TEMP}, "
    f"{PC_SWITCH}, "
    f"{PC_ONLINE}, "
    f"{THEATER_MODE}"
)
def on_theater_game_changed():
    """Redraw the game poster when the game, system or PC window changes. Waits 0.5 s so
    a burst of changes draws once."""
    # Debounce: a newer trigger cancels this run, so only the last burst event renders.
    task.unique("theater_game_art")
    task.sleep(0.5)
    update_game_poster()


# ------------------------------------------------------------------------------
# DASHBOARD MODE PICKER, AND POSTERS AT STARTUP
# input_select.basement_theater_mode mirrors sensor.theater_mode, and picking a
# mode on it starts that mode.
# ------------------------------------------------------------------------------
THEATER_MODE_TO_SELECT = {
    "movie": "Movie",
    "game": "Game",
    "music": "Music",
    "sports": "Sports",
    "off": "Off",
}

_SELECT_SYNC_PENDING = {}  # option.lower() -> expiry timestamp (changes we made ourselves)


def sync_theater_select(mode_str: str):
    """Syncs sensor.theater_mode -> input_select.basement_theater_mode."""
    target_option = THEATER_MODE_TO_SELECT.get(str(mode_str).lower(), "Off")
    if safe_state_get(THEATER_SELECT) != target_option:
        _SELECT_SYNC_PENDING[target_option.lower()] = time.time() + 5
        safe_service(input_select.select_option, entity_id=THEATER_SELECT, option=target_option)


@state_trigger(THEATER_SELECT)
def on_theater_select_changed(value=None, old_value=None):
    """Someone picked a mode on the dashboard picker: start that mode (Off runs curtain call).
    Changes made by sync_theater_select itself are ignored."""
    if is_booting() or value == old_value or not value:
        return
    val_norm = str(value).strip().lower()
    # Ignore changes we made ourselves via sync_theater_select
    if _SELECT_SYNC_PENDING.pop(val_norm, 0) > time.time():
        return
    cur_mode = str(safe_state_get(THEATER_MODE, "off")).strip().lower()
    if val_norm == cur_mode:
        return

    if val_norm == "movie":
        play_movie()
    elif val_norm == "game":
        play_game()
    elif val_norm == "music":
        play_music()
    elif val_norm == "sports":
        play_sports()
    elif val_norm == "off":
        session_end_house_lights()


@time_trigger("startup")
def init_theater_poster_entity():
    """At startup: create the poster, box art and mode picker states if they're missing,
    then draw the current poster."""
    if not safe_state_get(THEATER_POSTER):
        reset_poster_idle(source="initialization")
    if not safe_state_get(THEATER_BOXART):
        reset_boxart_idle(source="initialization")
    if not safe_state_get(THEATER_SELECT):
        sync_theater_select(safe_state_get(THEATER_MODE, "off"))

    task.sleep(2.0)
    mode = safe_state_get(THEATER_MODE)
    if mode == "game":
        update_game_poster()
    elif mode in ["movie", "music", "sports"]:
        update_theater_media_art()


# ------------------------------------------------------------------------------
# WORKING OUT THE THEATER MODE; RECEIVER AND ONN POWER BUTTONS
# ------------------------------------------------------------------------------
@time_trigger("startup")
@state_trigger(
    f"{RECEIVER}, {ONN_PRO}, {ONN_REMOTE}, "
    f"{BATOCERA_STATE}, {BATOCERA_SWITCH}, "
    f"{PC_ACTIVE_WINDOW}, {PC_SWITCH}, {PC_ONLINE}"
)
def update_theater_mode():
    """Work out sensor.theater_mode (off, movie, music, sports or game) and mirror it to
    the dashboard picker. Receiver off means off. On HDMI1 the Onn's foreground app
    decides; HDMI2/HDMI3 or a game running means game."""
    receiver_state = state.get(RECEIVER)
    rx_attrs = state.getattr(RECEIVER) or {}
    source = rx_attrs.get("source")

    if receiver_state != "on":
        mode = "off"
    elif source == "HDMI1":
        onn_app = get_active_app_id()
        cur_mode = safe_state_get(THEATER_MODE, "movie")

        if onn_app in MUSIC_APPS:
            mode = "music"
        elif onn_app in SPORTS_APPS:
            mode = "sports"
        elif onn_app in GAME_APPS:
            mode = "game"
        elif onn_app in MOVIE_APPS:
            mode = "movie"
        else:
            # launcher / unknown: keep what we had
            mode = cur_mode if cur_mode in ["movie", "sports", "music"] else "movie"
    elif source in ["HDMI2", "HDMI3"] or batocera_theater_state() == "playing" or is_pc_game_playing():
        mode = "game"
    elif source in ["Bluetooth", "SERVER", "NET", "TUNER", "AirPlay", "Spotify"]:
        mode = "music"
    else:
        mode = "movie"

    state.set(
        THEATER_MODE,
        value=mode,
        new_attributes={
            "device_class": "enum",
            "friendly_name": "Theater Mode",
            "icon": "mdi:theater",
            "active_source": source,
        },
    )
    sync_theater_select(mode)


@time_trigger("startup")
@state_trigger(RECEIVER)
def update_theater_in_use():
    """binary_sensor.theater_in_use follows the receiver: on straight away, off once the
    receiver has been off for 5 s."""
    task.unique("theater_in_use_debounce")
    receiver_on = state.get(RECEIVER) == "on"

    if receiver_on:
        state.set(THEATER_IN_USE, value="on")
    else:
        task.sleep(5)
        if state.get(RECEIVER) != "on":
            state.set(THEATER_IN_USE, value="off")


@time_trigger("startup")
@state_trigger(
    f"{ONN_PRO}.app_id, {ONN_REMOTE}.current_activity, "
    f"{THEATER_MODE}, {THEATER_IN_USE}"
)
def update_announcer_bar():
    """Shows the booth announcer bar for sports and for Prime Video (Thursday Night Football)."""
    show = safe_state_get(THEATER_IN_USE) == "on" and (
        safe_state_get(THEATER_MODE) == "sports"
        or (safe_state_get(THEATER_MODE) == "movie" and get_active_app_id() in ANNOUNCER_BAR_APPS)
    )
    value = "on" if show else "off"
    if safe_state_get(ANNOUNCER_BAR) != value:
        state.set(ANNOUNCER_BAR, value=value, new_attributes={
            "friendly_name": "Theater Announcer Bar",
            "icon": "mdi:account-voice",
        })


@state_trigger(f"{RECEIVER} == 'off'")
def handle_receiver_power_off():
    """The receiver was turned off outside HA (its own remote or front button) during a
    session: run curtain call so everything else shuts down too."""
    if is_booting():
        return
    if safe_state_get(CURTAIN_CALL) == "on":
        return

    was_active = (
        safe_state_get(THEATER_IN_USE) == "on"
        or safe_state_get(PROJECTOR_SWITCH) == "on"
        or is_batocera_on()
        or safe_state_get(THEATER_MODE) in ["movie", "game", "music", "sports"]
    )
    if was_active:
        log.info("[Theater] Unmanaged receiver shutdown detected! Initiating clean session teardown...")
        session_end_house_lights()


@state_trigger(f"{ONN_PRO} == 'off'", state_hold=4)
def onn_power_button_curtain_call(old_value=None):
    """The Onn remote's power button (sleeping the Onn mid-session) runs curtain call.
    CEC alone often leaves the receiver and projector on. Waking is handled by
    onn_power_button_wake."""
    if is_booting() or old_value != "on":
        return
    if safe_state_get(CURTAIN_CALL) == "on":
        return  # session end is already running (it sleeps the Onn itself)
    if safe_state_get(THEATER_IN_USE) != "on" or safe_state_get(RECEIVER) != "on":
        return  # nothing running; a receiver that went off is handled above
    if _gaming_on_hdmi2():
        return  # the Onn sleeps normally while Batocera is on HDMI2
    log.info("[Theater] Onn powered off mid-session. Running curtain call.")
    session_end_house_lights()


# ------------------------------------------------------------------------------
# SOUND MODES, VOLUME AND THE ANNOUNCER LEVEL
# "Announcer" is the receiver's center-channel trim: turned down it leaves
# mostly crowd noise, turned up it boosts commentary. Hardware range -10 to +10 dB.
# ------------------------------------------------------------------------------
@state_trigger(f"{BATOCERA_STATE} == 'playing'")
def configure_batocera_audio():
    """A Batocera game started: Straight for 2-channel retro systems, Surround Decoder
    for the rest, announcer back to 0 dB."""
    if is_booting() or batocera_theater_state() != "playing":
        return  # booting, or the game is on the NUC away from the theater
    if not _nuc_automation_on():
        return
    system_id = (safe_state_get(BATOCERA_SYSTEM) or "").lower()
    snd = "Straight" if system_id in RETRO_2CH_SYSTEMS else "Surround Decoder"
    set_receiver_sound_mode(snd)
    safe_service(rest_command.yamaha_set_center_trim, level=0.0)


@service
def apply_sports_audio_mode():
    """Sports sound program, with the announcer at the slider's level. Only while the
    theater is in use."""
    if safe_state_get(THEATER_IN_USE) != "on":
        return
    set_receiver_sound_mode("Sports")
    level_float = safe_float(safe_state_get(ANNOUNCER_VOLUME), -10.0)
    safe_service(rest_command.yamaha_set_center_trim, level=level_float)


@service
def reset_standard_audio_mode(target_dsp="Standard"):
    """Set a sound program (Standard unless given) and put the announcer back to 0 dB."""
    set_receiver_sound_mode(target_dsp)
    safe_service(rest_command.yamaha_set_center_trim, level=0.0)


ANNOUNCER_PRESET_LEVELS = {
    "Stadium Crowd": -10.0,
    "Broadcast Ref": 0.0,
    "Dialogue Boost": 3.0,
}


def _announcer_zone(level):
    """Returns the preset whose range contains this level, or None between ranges."""
    if level is None:
        return None
    if level <= -8.0:
        return "Stadium Crowd"
    if -2.0 <= level <= 1.5:
        return "Broadcast Ref"
    if level >= 2.0:
        return "Dialogue Boost"
    return None


@state_trigger(ANNOUNCER_VOLUME)
def sync_announcer_volume_to_hardware(value=None):
    """The announcer slider moved: send the level to the receiver (sports and Prime
    Video only) and keep the preset picker in step."""
    if safe_state_get(THEATER_IN_USE) != "on":
        return
    if safe_state_get(THEATER_MODE) == "sports" or get_active_app_id() in ANNOUNCER_BAR_APPS:
        level_float = safe_float(value, default=None)
        if level_float is not None:
            safe_service(rest_command.yamaha_set_center_trim, level=level_float)
            # Sync 3-way toggle state
            zone = _announcer_zone(level_float)
            if zone and zone != safe_state_get(ANNOUNCER_PRESET):
                input_select.select_option(entity_id=ANNOUNCER_PRESET, option=zone)


@service
def theater_set_announcer_preset(preset=None):
    """Pick an announcer preset (Stadium Crowd, Broadcast Ref, Dialogue Boost): sets the
    picker and the slider, and the receiver if the theater is on."""
    if not preset:
        return
    if preset in ANNOUNCER_PRESET_LEVELS:
        input_select.select_option(entity_id=ANNOUNCER_PRESET, option=preset)
        new_val = ANNOUNCER_PRESET_LEVELS[preset]
        input_number.set_value(entity_id=ANNOUNCER_VOLUME, value=new_val)
        if safe_state_get(THEATER_IN_USE) == "on":
            safe_service(rest_command.yamaha_set_center_trim, level=new_val)


@state_trigger(ANNOUNCER_PRESET)
def sync_announcer_preset_to_hardware(value=None):
    """The preset picker changed: move the slider to that preset's level (unless it's
    already inside the preset's range) and send it to the receiver."""
    if not value:
        return
    if value in ANNOUNCER_PRESET_LEVELS:
        cur_vol = safe_float(safe_state_get(ANNOUNCER_VOLUME), None)
        # The level slider already lies in this preset's range (it selected the
        # preset itself), so keep the user's exact level instead of snapping.
        if _announcer_zone(cur_vol) == value:
            return
        new_val = ANNOUNCER_PRESET_LEVELS[value]
        if cur_vol != new_val:
            input_number.set_value(entity_id=ANNOUNCER_VOLUME, value=new_val)
        if safe_state_get(THEATER_IN_USE) == "on":
            safe_service(rest_command.yamaha_set_center_trim, level=new_val)


def _step_avr_volume(direction: str, step_db: float):
    """One volume write per tap. The Yamaha integration maps volume_level = dB / 100 + 1,
    so 1 dB is 0.01. (A second YNC "Up 1 dB" step used to follow, doubling some taps.)"""
    vol_float = safe_float(safe_state_getattr(RECEIVER, "volume_level"), 0.5)
    step_val = safe_float(step_db, 1.0)
    delta = step_val / 100.0
    new_vol = min(1.0, max(0.0, vol_float + delta if direction == "Up" else vol_float - delta))
    safe_service(media_player.volume_set, entity_id=RECEIVER, volume_level=round(new_vol, 3))


@service
def theater_volume_up(step_db=1.0):
    """Receiver volume up by step_db."""
    _step_avr_volume("Up", step_db)


@service
def theater_volume_down(step_db=1.0):
    """Receiver volume down by step_db."""
    _step_avr_volume("Down", step_db)


@service
def theater_announcer_up(step=1.0):
    """Announcer level up by step dB (at most +10)."""
    cur_val = safe_float(safe_state_get(ANNOUNCER_VOLUME), -10.0)
    step_val = safe_float(step, 1.0)
    new_val = min(10.0, round(cur_val + step_val, 1))
    input_number.set_value(entity_id=ANNOUNCER_VOLUME, value=new_val)


@service
def theater_announcer_down(step=1.0):
    """Announcer level down by step dB (at least -10)."""
    cur_val = safe_float(safe_state_get(ANNOUNCER_VOLUME), 0.0)
    step_val = safe_float(step, 1.0)
    new_val = max(-10.0, round(cur_val - step_val, 1))
    input_number.set_value(entity_id=ANNOUNCER_VOLUME, value=new_val)


@service
def theater_announcer_mute():
    """Toggle the announcer between -10 dB (crowd only) and 0 dB."""
    cur_val = safe_float(safe_state_get(ANNOUNCER_VOLUME), 0.0)
    new_val = 0.0 if cur_val <= -9.5 else -10.0
    input_number.set_value(entity_id=ANNOUNCER_VOLUME, value=new_val)


@state_trigger(
    f"{ONN_PRO}.app_id, "
    f"{ONN_REMOTE}.current_activity"
)
def route_app_audio_mode():
    """When the Onn's app changes on HDMI1, pick its sound program from APP_AUDIO_MODES.
    Sports apps get the sports program."""
    task.unique("theater_audio_routing")

    if is_booting() or safe_state_get(THEATER_IN_USE) != "on":
        return

    if safe_state_getattr(RECEIVER, "source") != "HDMI1":
        return

    app_id = get_active_app_id()
    if _is_launcher(app_id):
        return

    if app_id in SPORTS_APPS or safe_state_get(THEATER_MODE) == "sports":
        apply_sports_audio_mode()
        return

    target_mode = APP_AUDIO_MODES.get(app_id, "Standard")
    reset_standard_audio_mode(target_dsp=target_mode)


# ------------------------------------------------------------------------------
# HARDWARE INTERLOCK CALLS (logic lives in interlocks.py)
# ------------------------------------------------------------------------------
# The projector cooldown and the Batocera halt/relay logic run in interlocks.py
# so a reload of this file can't kill them. These wrappers call its services and
# never raise: if interlocks.py isn't loaded, nothing cuts mains (the safe side).
# The theater NUC's network card, so Wake-on-LAN can start it. Its relay stays on.
BATOCERA_MAC = "48:21:0b:3f:0b:87"
BATOCERA_BROADCAST = "192.168.1.255"
# Off but plugged into the theater plug, the NUC still draws ~0.03A for Wake-on-LAN.
# Under this, nothing is plugged in: the NUC is away (in the office), so don't wake it.
BATOCERA_PLUGGED_AMPS = 0.015


def is_batocera_on():
    """Whether the Batocera NUC is running. Its relay stays on all the time, so the draw
    decides: about 0.03A when off, 0.1A or more when running. Only when the plug's current
    reading is missing does batocera_state count; it keeps its last value after power-off
    (seen 2026-10-31), so not with the relay confirmed off."""
    amps = safe_float(safe_state_get(BATOCERA_CURRENT), None)
    if amps is not None:
        return amps >= BATOCERA_ON_AMPS
    return safe_state_get(BATOCERA_SWITCH) != "off" and safe_state_get(BATOCERA_STATE) in ["playing", "idle"]


def _nuc_automation_on():
    """The Theater NUC Automation switch. Off: leave the NUC's plug and power alone, because
    something else (the karaoke MacBook) is plugged into its HDMI2 input."""
    return safe_state_get(NUC_AUTOMATION) != "off"


def _wake_batocera():
    """Start the Batocera NUC: make sure its plug is on (HA never turns it off, but a
    hand might), then send Wake-on-LAN. Harmless when it is already running."""
    if safe_state_get(BATOCERA_SWITCH) == "off":
        switch.turn_on(entity_id=BATOCERA_SWITCH)
        task.sleep(3.0)  # let the network card get power before the packet
    amps = safe_float(safe_state_get(BATOCERA_CURRENT), None)
    if amps is not None and amps < BATOCERA_PLUGGED_AMPS:
        log.info(f"[Theater Game] Batocera plug draws {amps}A: the NUC isn't here, not waking it")
        return
    safe_service(wake_on_lan.send_magic_packet, mac=BATOCERA_MAC, broadcast_address=BATOCERA_BROADCAST)


def shutdown_batocera():
    """Ask interlocks.py for a clean Batocera shutdown. Logs instead of raising if that
    file isn't loaded."""
    try:
        pyscript.shutdown_batocera()
    except Exception as e:
        log.warning(f"[Theater] pyscript.shutdown_batocera failed (interlocks.py loaded?): {e}")


def cancel_projector_cooldown():
    """Ask interlocks.py to stop a running projector cooldown, because a new session is
    starting."""
    try:
        pyscript.cancel_projector_cooldown()
    except Exception as e:
        log.warning(f"[Theater] pyscript.cancel_projector_cooldown failed: {e}")


@state_trigger(f"float({BATOCERA_CURRENT}) < 0.05", state_hold=12)
def reset_boxart_on_batocera_halt():
    """Batocera has halted (draw under 0.05A for 12 s): reset the box art."""
    if is_booting():
        return
    reset_boxart_idle(source="idle", boxart_state="off")


def _gaming_on_hdmi2(mode=None):
    """Batocera is the source right now. Uses the receiver input and Batocera's draw,
    not sensor.batocera_state, which can stay 'idle' after Batocera powers off."""
    mode = mode if mode is not None else safe_state_get(THEATER_MODE)
    return (
        mode == "game"
        or safe_state_getattr(RECEIVER, "source") in ["HDMI2", "HDMI3"]
        or is_batocera_on()
    )


PROJECTOR_STANDBY_WAIT_S = 24
PROJECTOR_LIT_AMPS = 0.5
# After _wake_projector switches the mains on, the lamp draws under PROJECTOR_LIT_AMPS
# for about 15 s while it strikes (2026-11-29: mains on 11:23:01, 0.7 A at 11:23:16).
PROJECTOR_STRIKE_S = 15
PROJECTOR_STRIKE_WAIT_S = 30  # longest we wait for the lamp to light
# The projector ignores standby for about 90 s after its lamp lights (user, 2026-12-01).
PROJECTOR_STANDBY_LOCKOUT_S = 90
_projector_mains_on_at = 0.0  # time.monotonic() when _wake_projector last turned mains on


def _wait_until_projector_takes_standby():
    """Right after _wake_projector started the projector, hold off until it will accept
    standby: wait for the lamp to light (up to PROJECTOR_STRIKE_WAIT_S after mains on),
    then until PROJECTOR_STANDBY_LOCKOUT_S after it lit. Without this, a session ended
    during warm-up read as already dark, standby went out too early, and the projector
    stayed on (2026-11-29). Returns at once when the mains came on long ago."""
    elapsed = time.monotonic() - _projector_mains_on_at
    if elapsed >= PROJECTOR_STRIKE_WAIT_S + PROJECTOR_STANDBY_LOCKOUT_S:
        return
    if _projector_lit():
        lit_at = min(elapsed, PROJECTOR_STRIKE_S)  # lit before we looked
    else:
        lit_at = None
        while elapsed < PROJECTOR_STRIKE_WAIT_S:
            task.sleep(2)
            elapsed += 2
            if _projector_lit():
                lit_at = elapsed
                break
        if lit_at is None:
            return  # never lit, so nothing to turn off
    remaining = lit_at + PROJECTOR_STANDBY_LOCKOUT_S - elapsed
    if remaining > 0:
        log.info(f"[Theater] Projector just started. Waiting {remaining:.0f}s until it accepts standby.")
        task.sleep(remaining)


def _wait_projector_dark(timeout_s):
    """Poll the projector current until the lamp is out. True once dark.
    Returns True right away if the sensor is unavailable, so session end never hangs on it
    (the stray-wake guard still covers a lamp left lit)."""
    waited = 0
    while True:
        amps = safe_float(safe_state_get(PROJECTOR_CURRENT), -1.0)
        if amps < PROJECTOR_LIT_AMPS:
            return True
        if waited >= timeout_s:
            return False
        task.sleep(2)
        waited += 2


# Sleep the Onn with the SLEEP key only. media_player.turn_off sends POWER, a toggle,
# whenever HA still thinks the Onn is on, so right after SLEEP it woke the Onn back up
# (dark, receiver off) and the remote's power button then turned it off (2026-11-01).


_projector_standby_sent_at = -1e9  # time.monotonic() when _sleep_onn last sent standby


def _sleep_onn():
    """SLEEP the Onn, which sends CEC standby to the projector. Notes the time: the lamp
    stays lit for ~15 s after it, so a new session can't take "lit" to mean "running"."""
    global _projector_standby_sent_at
    _projector_standby_sent_at = time.monotonic()
    safe_service(remote.send_command, entity_id=ONN_REMOTE, command="SLEEP")


def _cec_standby_burst(ending_seq, rounds=2):
    """Up to `rounds` tries: SLEEP the Onn if it's on, then move the receiver to AUDIO1 and
    turn it off. Stops once the lamp draws under 0.5 A, or when a new session starts.
    Never wakes an Onn that is already off, since a wake could light the projector again."""
    for _ in range(rounds):
        if safe_state_get(ONN_PRO) == "on":
            _sleep_onn()
            task.sleep(1.0)
            if _session_seq != ending_seq:
                return False
        if safe_state_get(RECEIVER) == "on":
            safe_service(media_player.select_source, entity_id=RECEIVER, source="AUDIO1")
            task.sleep(0.5)
            if _session_seq != ending_seq:
                return False
            safe_service(media_player.turn_off, entity_id=RECEIVER)
            task.sleep(2.0)
            if _session_seq != ending_seq:
                return False
        if safe_float(safe_state_get(PROJECTOR_CURRENT), 99.0) < 0.5:
            return True
    return False


# ------------------------------------------------------------------------------
# STARTING SESSIONS: movie, game, PC game, music
# Every play_* service starts with _begin_session(), which stops whatever the
# previous mode left running.
# ------------------------------------------------------------------------------
def _teardown_conflicting_sources(target_mode: str):
    """Stop what the previous mode left running: pause Spotify (unless going to music), shut
    Batocera down (unless going to game), and when leaving sports, send the Onn home to free
    the HDHomeRun tuner and drop the Social Mode that game day turned on."""
    # 1. If transitioning away from music, ensure Spotify Connect is paused
    if target_mode != "music":
        pause_spotify_if_playing()

    # 2. If transitioning away from game, initiate Batocera safe shutdown if active
    if target_mode != "game":
        if is_batocera_on() and _nuc_automation_on():
            shutdown_batocera()

    # 3. If transitioning away from sports, return to home launcher to release HDHomeRun tuner lock
    if target_mode != "sports":
        cur_app = get_active_app_id()
        if cur_app in SPORTS_APPS or safe_state_get(THEATER_MODE) == "sports":
            safe_service(remote.send_command, entity_id=ONN_REMOTE, command="HOME")

    # 4. If target is not sports, drop the Social Mode that game day engaged
    if target_mode != "sports":
        release_sports_social_mode()


def release_sports_social_mode():
    """Returns to Daily Driver only if Social was engaged by sports; a manual Social survives."""
    if safe_state_get(LIGHTING_MODE_SELECT) == MODE_SOCIAL and safe_state_get(SOCIAL_SOURCE) == "sports":
        state.set(SOCIAL_SOURCE, value="none")
        safe_service(input_select.select_option, entity_id=LIGHTING_MODE_SELECT, option=MODE_DAILY)


def end_social_mode():
    """Session end always returns the basement to Daily Driver."""
    state.set(SOCIAL_SOURCE, value="none")
    if safe_state_get(LIGHTING_MODE_SELECT) == MODE_SOCIAL:
        safe_service(input_select.select_option, entity_id=LIGHTING_MODE_SELECT, option=MODE_DAILY)


_session_seq = 0


def _begin_session(target_mode, cancel_cooldown=True):
    """Common start of every play_* service: end curtain call, stop a running projector
    cooldown (play_music keeps it so a cold projector still gets its mains cut), and
    tear down whatever the previous mode left running."""
    global _session_seq
    _session_seq += 1  # cancels a running HDMI2 guard
    state.set(CURTAIN_CALL, value="off")
    if cancel_cooldown:
        cancel_projector_cooldown()
    _teardown_conflicting_sources(target_mode)


def _mark_session_active(mode):
    """Record that a session in this mode is running: theater mode, in-use flag and the
    dashboard picker."""
    state.set(THEATER_MODE, value=mode)
    state.set(THEATER_IN_USE, value="on")
    sync_theater_select(mode)


def _wake_hdmi1_chain():
    """Receiver on HDMI1, wake the Onn, then the projector (which owns its mains)."""
    media_player.turn_on(entity_id=RECEIVER)
    media_player.select_source(entity_id=RECEIVER, source="HDMI1")
    media_player.turn_on(entity_id=ONN_PRO)
    task.sleep(1.0)
    _wake_projector()


# The projector's CEC wake doesn't work from its Eco standby (2026-11-01: One Touch
# Play times out, the lamp stays dark). Direct Power On is enabled, though: it starts
# within ~2s of mains coming on (seen 2026-10-28 and 10-31). So a cold projector is
# woken by cycling its relay. A warm lamp's mains are never cut; the wake waits for
# it to finish cooling first. play_music never calls this.
PROJECTOR_COLD_AMPS = 0.06
PROJECTOR_MAINS_OFF_S = 3
PROJECTOR_WAKE_CHECK_S = 30
PROJECTOR_WAKE_CHECKS = 6  # up to 3 min for a projector that is still cooling


def _projector_lit():
    """True while the lamp draws at least PROJECTOR_LIT_AMPS."""
    return safe_float(safe_state_get(PROJECTOR_CURRENT), 0.0) >= PROJECTOR_LIT_AMPS


def _projector_confirmed_cold():
    """Two cold reads 1s apart, like the cooldown. An unavailable sensor is never cold."""
    for i in range(2):
        amps = safe_float(safe_state_get(PROJECTOR_CURRENT), default=None)
        if amps is None or amps > PROJECTOR_COLD_AMPS:
            return False
        if i == 0:
            task.sleep(1.0)
    return True


def _wake_session_ok(session):
    """True if this projector wake still belongs to the current session, and that
    session isn't music or off."""
    return (session == _session_seq and safe_state_get(THEATER_IN_USE) == "on"
            and safe_state_get(THEATER_MODE) not in ["music", "off"])


def _cycle_projector_mains(session):
    """Mains off, 3s, on. Leaves mains off if the session ended or went to music meanwhile."""
    log.info("[Theater] Projector cold in standby. Cycling its mains to start it.")
    switch.turn_off(entity_id=PROJECTOR_SWITCH)
    task.sleep(PROJECTOR_MAINS_OFF_S)
    if not _wake_session_ok(session):
        return False
    _mark_mains_on()
    switch.turn_on(entity_id=PROJECTOR_SWITCH)
    return True


def _mark_mains_on():
    """Note when the mains came on, so session end can wait out the lamp strike."""
    global _projector_mains_on_at
    _projector_mains_on_at = time.monotonic()


def _wake_projector():
    """Start the projector for every mode except music. Runs in the background."""
    task.create(_projector_wake_task, _session_seq)


def _projector_wake_task(session):
    """Background part of _wake_projector. Mains off: turn them on (Direct Power On
    starts the projector). Mains on and lamp cold: cycle the mains. Lamp still
    cooling: check every PROJECTOR_WAKE_CHECK_S, and cycle once it's cold. Lamp lit but
    standby just sent (a session started during the last one's shutdown): wait for it to
    go out, then the same as cooling. Gives up if the session changes."""
    if _projector_lit():
        standby_due_s = _projector_standby_sent_at + PROJECTOR_STANDBY_WAIT_S - time.monotonic()
        if standby_due_s <= 0 or not _wait_projector_dark(standby_due_s):
            return  # already running, and staying on
        if not _wake_session_ok(session):
            return
        log.info("[Theater] The last session's standby put the projector out. Restarting it once it's cold.")
    if safe_state_get(PROJECTOR_SWITCH) != "on":
        _mark_mains_on()
        switch.turn_on(entity_id=PROJECTOR_SWITCH)  # Direct Power On
        cycled = True
    elif _projector_confirmed_cold():
        if not _wake_session_ok(session):
            return
        cycled = _cycle_projector_mains(session)
        if not cycled:
            return
    else:
        cycled = False  # still cooling from the last session; wait for it below

    for _ in range(PROJECTOR_WAKE_CHECKS):
        task.sleep(PROJECTOR_WAKE_CHECK_S)
        if not _wake_session_ok(session) or _projector_lit():
            return
        if not is_projector_cold():
            if cycled:
                return  # warming up
            continue  # still cooling
        if cycled:
            log.warning("[Theater] Projector didn't start after its mains came on.")
            return
        if _projector_confirmed_cold() and _wake_session_ok(session):
            cycled = _cycle_projector_mains(session)
            if not cycled:
                return
    if not cycled:
        log.warning("[Theater] Projector never cooled enough to restart.")


POWER_WAKE_SETTLE_S = 2
STREMIO_DEFER_S = 1.5


@state_trigger(f"{ONN_PRO} == 'on'")
def onn_power_button_wake(old_value=None):
    """The Onn remote's power button works like the movie button. CEC wakes the Onn
    and sometimes the projector, but never the receiver, so HA runs play_movie.
    App buttons also wake the Onn; their webhook starts its own mode within about
    0.5s, well inside the settle time, so this backs off. Needs someone in the theater, because
    scrcpy, casting and updates wake the Onn too."""
    if is_booting() or old_value not in ["off", "standby"]:
        return
    task.unique("onn_power_button_wake")
    task.sleep(POWER_WAKE_SETTLE_S)
    if safe_state_get(ONN_PRO) != "on" or _session_ending:
        return  # session end wakes the Onn itself to resend standby
    if safe_state_get(THEATER_IN_USE) == "on" or safe_state_get(RECEIVER) == "on":
        return  # a mode is already starting or running
    if safe_state_get(MMWAVE_PRESENCE) != "on":
        return
    # YouTube's single press isn't caught by Button Mapper: it wakes the Onn and opens
    # YouTube. Keep whatever app is up; open Stremio only from the home screen.
    showing_app = not _is_launcher(get_active_app_id())
    log.info("[Theater] Onn woke from its power button. Starting movie mode.")
    play_movie(open_stremio=False)
    if showing_app:
        return
    session = _session_seq
    task.sleep(STREMIO_DEFER_S)  # an app opened by the wake press shows up by now
    if session == _session_seq and _is_launcher(get_active_app_id()):
        launch_onn_app(STREMIO_APP)
        task.sleep(0.5)
        update_theater_media_art()


@service
def play_movie(open_stremio=True):
    """Movie mode: receiver on HDMI1, Onn and projector on, Stremio opened (unless
    open_stremio is false), Standard sound, announcer 0 dB."""
    _begin_session("movie")
    _mark_session_active("movie")
    release_sports_social_mode()

    # Immediately wipe any stale Spotify art from the marquee
    set_theater_poster(
        MOVIE_FALLBACK_POSTER,
        "Stremio",
        "Ready to Stream • Stremio",
        backdrop_url=MOVIE_FALLBACK_BACKDROP,
        media_type="movie", source="stremio", badge_icon="mdi:movie-open", badge_color="blue",
    )

    _wake_hdmi1_chain()

    if open_stremio:
        launch_onn_app(STREMIO_APP)
    task.sleep(0.5)
    update_theater_media_art()

    set_receiver_sound_mode("Standard")

    safe_service(rest_command.yamaha_set_center_trim, level=0.0)


@service
def play_game():
    """Batocera game mode: Batocera and the receiver on, projector on, receiver on HDMI2
    with Surround Decoder. Keeps the receiver on HDMI2 for 30 s in case CEC pulls it
    back. With the Theater NUC Automation switch off, the NUC stays as it is and the sound
    is Straight, for the karaoke MacBook on HDMI2."""
    _begin_session("game")

    nuc_connected = _nuc_automation_on()
    if nuc_connected:
        _wake_batocera()
    media_player.turn_on(entity_id=RECEIVER)
    task.sleep(2.0)
    _wake_projector()
    media_player.select_source(entity_id=RECEIVER, source="HDMI2")
    set_receiver_sound_mode("Surround Decoder" if nuc_connected else "Straight")

    safe_service(rest_command.yamaha_set_center_trim, level=0.0)

    _mark_session_active("game")
    release_sports_social_mode()
    task.create(_hold_receiver_on_hdmi2, _session_seq)


HDMI2_GUARD_SECONDS = 30
HDMI2_GUARD_STEP = 3


def _hold_receiver_on_hdmi2(session):
    """A remote press also wakes the Onn, and about 8s later CEC pulls the receiver
    back to HDMI1. Keep putting it back on HDMI2 for a while. Starting any other
    mode cancels this (_begin_session), and it stops if the session ends."""
    for _ in range(HDMI2_GUARD_SECONDS // HDMI2_GUARD_STEP):
        task.sleep(HDMI2_GUARD_STEP)
        if session != _session_seq or safe_state_get(RECEIVER) != "on":
            return
        if safe_state_getattr(RECEIVER, "source") != "HDMI2":
            log.info("[Theater Game] Receiver left HDMI2, switching back")
            media_player.select_source(entity_id=RECEIVER, source="HDMI2")


@service
def play_pc_game(app="moonlight", target="batocera"):
    """PC game mode: turn the gaming PC on, then play it through Moonlight on Batocera
    (receiver HDMI2; target="batocera", the default, or "auto" when Batocera is already on),
    or on the Onn (HDMI1) for any other target. Surround Decoder sound. The Batocera route
    does nothing while the Theater NUC Automation switch is off."""
    target_clean = str(target).lower().strip()
    if target_clean == "batocera" and not _nuc_automation_on():
        log.info("[Theater Game] Theater NUC Automation is off: PC streaming on the NUC not started")
        return
    _begin_session("game")

    switch.turn_on(entity_id=PC_SWITCH)
    media_player.turn_on(entity_id=RECEIVER)
    task.sleep(2.0)
    _wake_projector()

    # Route to Batocera (HDMI2) if explicitly targeted or if Batocera is already on
    if target_clean == "batocera" or (
        target_clean == "auto" and is_batocera_on() and _nuc_automation_on()
    ):
        _wake_batocera()
        media_player.select_source(entity_id=RECEIVER, source="HDMI2")
        # Moonlight client on Batocera: Surround Decoder handles stereo (matrixed) or native 5.1
        set_receiver_sound_mode("Surround Decoder")
    else:
        # Moonlight streams from Onn 4K Pro over HDMI1 with Surround Decoder soundstage (native 5.1 or matrixed stereo)
        media_player.select_source(entity_id=RECEIVER, source="HDMI1")
        set_receiver_sound_mode("Surround Decoder")
        # Wake Onn and launch Moonlight app
        launch_onn_app(MOONLIGHT_APP)

    safe_service(rest_command.yamaha_set_center_trim, level=0.0)

    _mark_session_active("game")
    release_sports_social_mode()
    update_game_poster()


@service
def play_music():
    """Projector off: keep it off; music comes from the phone to the AVR.
    Projector on: open Spotify on the Onn and leave the projector alone."""
    _begin_session("music", cancel_cooldown=False)
    _mark_session_active("music")

    projector_cold = is_projector_cold()
    if projector_cold:
        # Cut mains before anything wakes over HDMI, so CEC can't strike the lamp
        switch.turn_off(entity_id=PROJECTOR_SWITCH)
        task.sleep(0.5)

    media_player.turn_on(entity_id=RECEIVER)
    media_player.select_source(entity_id=RECEIVER, source="HDMI1")
    set_receiver_sound_mode("7ch Stereo")
    safe_service(rest_command.yamaha_set_center_trim, level=0.0)

    # Only while the lamp is lit: waking the Onn can wake a projector that is still
    # cooling down from the last session.
    if _projector_lit() and get_active_app_id() not in MUSIC_APPS:
        media_player.turn_on(entity_id=ONN_PRO)
        task.sleep(1.0)
        launch_onn_app(SPOTIFY_TV_APP)

    update_theater_media_art()


@service
def theater_play_spotify_playlist(uri="spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"):
    """Music mode, then play a Spotify playlist (uri) on the whole-house Spotify player."""
    play_music()
    task.sleep(1.0)
    try:
        media_player.play_media(
            entity_id=SPOTIFY_PLAYER,
            media_content_id=uri,
            media_content_type="playlist",
        )
    except Exception as e:
        log.warning(f"Spotify playlist start failed: {e}")


# ------------------------------------------------------------------------------
# HDHOMERUN TUNER CONTROL
# The FLEX DUO has no HTTP endpoint for releasing a tuner; it only takes
# control commands over its TCP protocol on port 65001 (what hdhomerun_config uses).
# ------------------------------------------------------------------------------
HDHOMERUN_HOST = "192.168.1.221"
TUNER_IDLE_STATES = ["idle", "off", "unavailable", "unknown", "none", ""]


@pyscript_compile
def _hdhr_control(host, name, value=None, timeout=3.0):
    """Blocking get/set over the HDHomeRun control protocol. Returns the reply value, or None on error."""
    import socket
    import struct
    import zlib

    def tag(t, data):
        n = len(data)
        ln = bytes([n]) if n < 128 else bytes([(n & 0x7F) | 0x80, n >> 7])
        return bytes([t]) + ln + data

    payload = tag(0x03, name.encode() + b"\0")
    if value is not None:
        payload += tag(0x04, value.encode() + b"\0")
    pkt = struct.pack(">HH", 0x0004, len(payload)) + payload
    pkt += struct.pack("<I", zlib.crc32(pkt) & 0xFFFFFFFF)
    try:
        with socket.create_connection((host, 65001), timeout=timeout) as sock:
            sock.sendall(pkt)
            resp = sock.recv(4096)
        plen = struct.unpack(">H", resp[2:4])[0]
        body, i, out = resp[4:4 + plen], 0, {}
        while i < len(body):
            t, n = body[i], body[i + 1]
            i += 2
            if n & 0x80:
                n = (n & 0x7F) | (body[i] << 7)
                i += 1
            out[t] = body[i:i + n].rstrip(b"\0").decode(errors="replace")
            i += n
        if 0x05 in out:  # error message tag
            return None
        return out.get(0x04)
    except (OSError, struct.error, IndexError):  # tuner offline, or a short or garbled reply
        return None


def _release_hdhomerun_tuner(tuner):
    """Force-releases a tuner (drops whatever stream holds it). Returns True if the device accepted it."""
    t = str(tuner)
    task.executor(_hdhr_control, HDHOMERUN_HOST, f"/tuner{t}/lockkey", "force")
    return task.executor(_hdhr_control, HDHOMERUN_HOST, f"/tuner{t}/channel", "none") is not None


@service
def preempt_tuner_for_theater(target_tuner="1"):
    """Evicts the remote Tailscale/xTeVe stream on a tuner so the basement Onn can lock it."""
    ok = _release_hdhomerun_tuner(target_tuner)
    if ok:
        msg = f"🏈 Theater Priority Preemption: Evicted remote stream on Tuner {target_tuner} for the basement broadcast."
        log.info(msg)
    else:
        msg = f"⚠️ Theater Preemption failed: HDHomeRun did not release Tuner {target_tuner}. Basement live TV may not get a tuner."
        log.error(msg)
    try:
        notify.ntfy(
            title="HDHomeRun Stream Preemption",
            message=msg,
            data={"priority": "high", "tags": ["football", "tv", "warning"]}
        )
    except Exception as e:
        log.warning(f"[Theater] ntfy failed: {e}")

    task.sleep(0.6)
    return ok


def ensure_hdhomerun_tuner_available():
    """Interlock 5: if both HDHomeRun tuners are busy, free tuner 1 for the theater by
    dropping the remote (xTeVe) stream on it. Returns True when a tuner is free."""
    t0 = (safe_state_get("sensor.tuner0") or "idle").lower().strip()
    t1 = (safe_state_get("sensor.tuner1") or "idle").lower().strip()
    if t0 not in TUNER_IDLE_STATES and t1 not in TUNER_IDLE_STATES:
        log.warning("HDHomeRun Contention: Both tuners busy. Preempting remote stream on Tuner 1 for basement theater.")
        return preempt_tuner_for_theater(target_tuner="1")
    return True


# ------------------------------------------------------------------------------
# SPORTS, CURTAIN CALL AND MANUAL SERVICES
# ------------------------------------------------------------------------------
@service
def play_sports(app=None):
    """Sports mode. Default source is HDHomeRun; pass app="prime" to watch sports on Prime Video instead."""
    _begin_session("sports")

    use_prime = str(app or "").lower().strip() in ("prime", "prime_video", "amazon")
    source_label = "Prime Video" if use_prime else "HDHomeRun"

    _mark_session_active("sports")

    # Set the scoreboard right away so stale Spotify art is wiped
    _set_sports_poster(source_label)

    _wake_hdmi1_chain()

    if not use_prime:
        # Guarantee an ATSC tuner is unblocked before launching broadcast app
        ensure_hdhomerun_tuner_available()

    apply_sports_audio_mode()
    launch_onn_app(PRIME_VIDEO_PACKAGE if use_prime else HDHOMERUN_APP)
    task.sleep(0.5)
    update_theater_media_art()

    if safe_state_get(LIGHTING_MODE_SELECT) != MODE_SOCIAL:
        state.set(SOCIAL_SOURCE, value="sports")
        input_select.select_option(entity_id=LIGHTING_MODE_SELECT, option=MODE_SOCIAL)


_session_ending = False


def _new_session_started(ending_seq):
    """True when a play_* service started a new session while this one was ending (it
    bumps _session_seq and ends curtain call). The new session wins: session end stops
    before it sends standby or turns the receiver off."""
    if _session_seq != ending_seq:
        log.info("[Theater] A new session started during shutdown. Leaving it running.")
        return True
    return False


@service
def session_end_house_lights():
    """Curtain call. _session_ending is true only while this runs; CURTAIN_CALL
    stays on afterwards for the house-lights window."""
    global _session_ending
    _session_ending = True
    try:
        _session_end_sequence()
    finally:
        _session_ending = False


def _session_end_sequence():
    """The steps of curtain call, in order. AGENTS.md (interlock 3) lists them too; keep
    both in step."""
    global _session_seq
    _session_seq += 1  # stop the HDMI2 guard so it can't undo the AUDIO1 switch
    ending_seq = _session_seq
    state.set(CURTAIN_CALL, value="on")

    # 1. House lights: CURTAIN_CALL on makes basement.py raise them
    #    (handle_curtain_call_lighting), which also turns Adaptive Lighting back on
    #    once the house-lights window ends. Turning it on here let it pull the lights
    #    down to its night level, which the cans can't show (2026-11-14).

    # 2-4. Pause Spotify, shut Batocera down cleanly, free the HDHomeRun tuner
    _teardown_conflicting_sources("off")

    prior_mode = safe_state_get(THEATER_MODE)
    rx_source = safe_state_getattr(RECEIVER, "source")
    is_gaming = (prior_mode == "game") or (rx_source in ["HDMI2", "HDMI3"]) or is_batocera_on()

    # 5. Isolate video and manage Onn without triggering HDMI passthrough wake.
    # A projector started moments ago won't take standby yet, so SLEEP waits for it
    # (_wait_until_projector_takes_standby, up to about 2 min).
    if is_gaming:
        # No HOME and no HDMI1 here; only the retry in 5b moves to HDMI1, once Batocera is going down.
        _wait_until_projector_takes_standby()
        if _new_session_started(ending_seq):
            return
        if safe_state_get(ONN_PRO) == "on":
            _sleep_onn()
    else:
        # Non-gaming: release foreground apps/tuner only if Onn is currently on
        if safe_state_get(ONN_PRO) == "on":
            safe_service(remote.send_command, entity_id=ONN_REMOTE, command="HOME")
            task.sleep(0.5)
        _wait_until_projector_takes_standby()
        if _new_session_started(ending_seq):
            return
        if safe_state_get(ONN_PRO) == "on":
            _sleep_onn()

    # 5b. Keep the receiver up until the projector acts on the Onn's CEC standby.
    # The projector takes ~15s; dropping the receiver sooner breaks the CEC path
    # (2026-10-31: receiver off 2s after SLEEP left the lamp lit).
    if not _wait_projector_dark(PROJECTOR_STANDBY_WAIT_S):
        # One retry: wake the Onn and sleep it again. Gaming too (2026-12-02): after a
        # long game session the Onn sat awake on HDMI1, ignored SLEEP and the lamp
        # stayed lit. By now Batocera is shutting down, so the receiver moves to HDMI1
        # first and the Onn's wake and standby reach the projector.
        # A movie started during that wait keeps the lamp lit too: leave it alone.
        if _new_session_started(ending_seq):
            return
        if safe_state_get(RECEIVER) == "on":
            log.warning("[Theater] Projector still lit after CEC standby. Waking the Onn to resend it.")
            if _gaming_on_hdmi2(prior_mode):
                safe_service(media_player.select_source, entity_id=RECEIVER, source="HDMI1")
                task.sleep(1.0)
            safe_service(media_player.turn_on, entity_id=ONN_PRO)
            task.sleep(10)
            if _new_session_started(ending_seq):
                return
            _sleep_onn()
            _wait_projector_dark(PROJECTOR_STANDBY_WAIT_S)

    if _new_session_started(ending_seq):
        return

    # 6. Switch AVR to AUDIO1 to completely cut HDMI pass-through signal before turning off AVR
    if safe_state_get(RECEIVER) == "on":
        safe_service(media_player.select_source, entity_id=RECEIVER, source="AUDIO1")
        task.sleep(0.5)

    _cec_standby_burst(ending_seq)
    if _new_session_started(ending_seq):
        return

    safe_service(media_player.turn_off, entity_id=RECEIVER)
    safe_service(media_player.turn_off, entity_id=RECEIVER_ZONE_2)
    safe_service(rest_command.yamaha_set_center_trim, level=0.0)

    state.set(THEATER_MODE, value="off")
    state.set(THEATER_IN_USE, value="off")
    sync_theater_select("off")
    end_social_mode()

    reset_boxart_idle(source="idle", boxart_state="off")
    reset_poster_idle(source="session_end")
    # The projector stays in standby with mains on (2026-10-29). Mains are cut only
    # when the lamp is cold: by play_music(), and briefly by _wake_projector() to start it.
    # interlocks.projector_stray_wake_guard covers a standby that didn't take.


@service
def force_projector_off():
    """Manual: put the projector into standby over CEC (wake the Onn, send SLEEP), then
    turn the receiver off. Never cuts the projector's mains."""
    media_player.turn_on(entity_id=RECEIVER)
    media_player.turn_on(entity_id=ONN_PRO)
    task.sleep(2.0)
    remote.send_command(entity_id=ONN_REMOTE, command="SLEEP")
    task.sleep(2.5)
    media_player.turn_off(entity_id=RECEIVER)
    safe_service(media_player.turn_off, entity_id=RECEIVER_ZONE_2)


@service
def theater_force_reconcile():
    """Manual fix-up: recompute the theater mode, in-use flag, dashboard picker and poster from
    the receiver's current state. Doesn't change any hardware."""
    rx_state = safe_state_get(RECEIVER)
    if rx_state == "on":
        state.set(THEATER_IN_USE, value="on")
        update_theater_mode()
        cur_mode = safe_state_get(THEATER_MODE, "movie")
        sync_theater_select(cur_mode)
        if cur_mode == "game":
            update_game_poster()
        elif cur_mode in ["movie", "music", "sports"]:
            update_theater_media_art()
    else:
        state.set(THEATER_IN_USE, value="off")
        state.set(THEATER_MODE, value="off")
        sync_theater_select("off")
        reset_poster_idle(source="reconcile")
        reset_boxart_idle(source="reconcile", boxart_state="off")


@service
def launch_app(app=None):
    """Start a mode or open an app by short name: stremio/movie, hdhomerun/sports/tv,
    prime_sports, spotify/music, batocera/game, moonlight/pc/steam, youtube, netflix, prime.
    Anything else is treated as an Android package name and opened on the Onn."""
    if not app:
        return
    app_lower = str(app).lower().strip()
    if app_lower in ["stremio", "movie", "cinema"]:
        play_movie()
    elif app_lower in ["prime_sports", "sports_prime"]:
        play_sports(app="prime")
    elif app_lower in ["hdhomerun", "sports", "tv", "live_tv"]:
        play_sports()
    elif app_lower in ["spotify", "music"]:
        play_music()
    elif app_lower in ["batocera", "game", "arcade"]:
        play_game()
    elif app_lower in ["moonlight", "pc", "steam", "bpm"]:
        play_pc_game()
    elif app_lower in ["moonlight_batocera", "batocera_moonlight", "pc_batocera"]:
        play_pc_game(target="batocera")
    elif app_lower in ["youtube"]:
        launch_onn_app(YOUTUBE_TV_APP)
    elif app_lower in ["netflix"]:
        launch_onn_app(NETFLIX_APP)
    elif app_lower in ["prime", "prime_video", "amazon"]:
        launch_onn_app(PRIME_VIDEO_PACKAGE)
    else:
        launch_onn_app(app)


# ------------------------------------------------------------------------------
# MOVIE SEARCH (Stremio deep link)
# ------------------------------------------------------------------------------
def fetch_cinemeta_movie(query):
    """Queries Stremio's Cinemeta catalog to resolve IMDb ID, Title, Year, and artwork."""
    if not query:
        return None
    clean_q = str(query).strip()
    if _is_circuit_open("cinemeta"):
        return None
    # Runs off the event loop via _fetch_json, which also feeds the cinemeta circuit breaker.
    try:
        data = _fetch_json(
            "cinemeta",
            f"https://v3-cinemeta.strem.io/catalog/movie/top/search={urllib.parse.quote(clean_q)}.json",
            timeout=3.5,
        )
    except Exception:
        data = None
    metas = (data or {}).get("metas") or []
    if not metas:
        if data is None:
            log.warning(f"[Theater] Cinemeta query for '{query}' failed or timed out")
        return None
    m = metas[0]
    return {
        "id": m.get("id"),
        "name": m.get("name") or clean_q.title(),
        "year": m.get("year"),
        "poster": m.get("poster"),
        "background": m.get("background") or m.get("poster"),
    }


@service
def search_and_play_movie(query=None):
    """Find a movie and start it in Stremio. Looks the title up in Cinemeta for its IMDb ID
    and poster, starts movie mode (receiver on HDMI1, Onn and projector on, Standard sound),
    then deep-links Stremio straight to the movie with autoplay, or to a search if there was
    no match. With no query it reads input_text.theater_movie_search; with neither, it runs
    plain play_movie."""
    search_term = query
    if not search_term or not str(search_term).strip():
        search_term = safe_state_get("input_text.theater_movie_search")

    if not search_term or not str(search_term).strip():
        play_movie()
        return

    clean_term = str(search_term).strip()
    log.info(f"[Theater] Instant Stremio Launch initiated for query: '{clean_term}'")

    # 1. Resolve Cinemeta metadata (IMDb ID, poster, backdrop)
    meta = fetch_cinemeta_movie(clean_term)
    imdb_id = meta.get("id") if meta else None
    movie_title = meta.get("name") if meta else clean_term.title()
    year = meta.get("year") if meta else None
    poster_url = (
        meta.get("poster")
        if meta and meta.get("poster")
        else MOVIE_FALLBACK_POSTER
    )
    backdrop_url = (
        meta.get("background")
        if meta and meta.get("background")
        else MOVIE_FALLBACK_BACKDROP
    )

    # 2. Start movie mode and show the poster right away
    _begin_session("movie")
    _mark_session_active("movie")
    release_sports_social_mode()

    subtitle_str = f"{year} • Stremio AutoPlay" if year else "Stremio AutoPlay"
    set_theater_poster(
        poster_url,
        movie_title,
        subtitle_str,
        backdrop_url=backdrop_url,
        media_type="movie",
        source="stremio",
        badge_icon="mdi:movie-open",
        badge_color="blue",
    )

    # 3. Projector, receiver on HDMI1, Onn awake; then audio
    _wake_hdmi1_chain()
    set_receiver_sound_mode("Standard")
    safe_service(rest_command.yamaha_set_center_trim, level=0.0)

    # 4. Build the Stremio deep link (the movie itself, or a search)
    if imdb_id and str(imdb_id).startswith("tt"):
        deep_link = f"stremio:///detail/movie/{imdb_id}/{imdb_id}?autoPlay=true"
    else:
        encoded_query = urllib.parse.quote(clean_term)
        deep_link = f"stremio:///search?search={encoded_query}"

    log.info(f"[Theater] Sending Stremio deep link: {deep_link}")

    # Send the deep link through the Android TV Remote; ADB only if that integration is down.
    if not _onn_remote_down():
        safe_service(remote.turn_on, entity_id=ONN_REMOTE, activity=deep_link)
    else:
        _onn_adb_command(f'am start -a android.intent.action.VIEW -d "{deep_link}" com.stremio.one')