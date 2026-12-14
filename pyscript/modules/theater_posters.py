# ==============================================================================
# THEATER POSTERS: which poster and box art to show
# ==============================================================================
# Writes sensor.theater_current_poster and sensor.theater_current_boxart with
# state.set; the dashboard's Now Playing cards read them. theater.py redraws
# them from its triggers and when a session starts or ends.
#
# Sections, in order:
#   FALLBACK ART         local pictures and app brand cards
#   POSTER AND BOX ART SENSORS, WHAT'S PLAYING
#   SPORTS SCOREBOARD AND THE MOVIE/MUSIC POSTER
#   GAMING PC WINDOW AND THE GAME POSTER
#
# The online lookups (TMDB, Cinemeta, TVMaze, SteamGridDB, RAWG, libretro) are
# in theater_art.py; this file decides which picture to use. Saving it reloads
# theater.py (edit it with the theater idle).
# ==============================================================================
import re

from shared_entities import (  # pyscript/modules/shared_entities.py
    FEATURED_TEAM,
    ONN_ADB,
    ONN_PLAYBACK,
    ONN_PRO,
    PC_ACTIVE_WINDOW,
    SPOTIFY_PLAYER,
    THEATER_BOXART,
    THEATER_MODE,
)
from theater_common import (  # app lists and safe state helpers
    ANNOUNCER_VOLUME,
    BATOCERA_GAME,
    BATOCERA_SYSTEM,
    batocera_theater_state,
    GAME_APPS,
    get_active_app_id,
    MUSIC_APPS,
    NETFLIX_APP,
    ONN_PRO_2,
    PC_GPU_TEMP,
    PC_ONLINE,
    PC_SWITCH,
    PRIME_VIDEO_APPS,
    safe_state_get,
    safe_state_getattr,
    SPORTS_APPS,
    STREMIO_APP,
    THEATER_POSTER,
    YOUTUBE_APPS,
)
from theater_art import (  # online poster and box art lookups
    _fetch_game_art_from_secrets,
    _fetch_movie_or_tv_art,
    get_search_candidates,
)
from pc_window import (  # is the PC in a game?
    parse_pc_active_window,
)

# ------------------------------------------------------------------------------
# FALLBACK ART
# ------------------------------------------------------------------------------
# Fallback art, used when no lookup succeeds. It is served by HA itself (www/theater/fallback/ is /local/theater/fallback/),
# so a poster still shows when the internet or an image host is down.
FALLBACK_ART_DIR = "/local/theater/fallback"
MOVIE_FALLBACK_POSTER = f"{FALLBACK_ART_DIR}/movie_poster.jpg"
MOVIE_FALLBACK_BACKDROP = f"{FALLBACK_ART_DIR}/movie_backdrop.jpg"
MUSIC_FALLBACK_ART = f"{FALLBACK_ART_DIR}/music.jpg"
SPORTS_BACKDROP = f"{FALLBACK_ART_DIR}/sports_backdrop.svg"
EAGLES_LOGO_FALLBACK = "https://a.espncdn.com/i/teamlogos/nfl/500/phi.png"

APP_BRAND_ART = {
    "prime_video": {
        "title": "Prime Video",
        "subtitle": "▶ Streaming on Prime Video",
        # Own card: it used to share the Netflix photo (a TV showing the Netflix logo)
        "poster": f"{FALLBACK_ART_DIR}/prime_video_poster.svg",
        "backdrop": f"{FALLBACK_ART_DIR}/prime_video_backdrop.svg",
        "badge_icon": "mdi:video",
        "badge_color": "teal",
    },
    "netflix": {
        "title": "Netflix",
        "subtitle": "▶ Streaming on Netflix",
        "poster": f"{FALLBACK_ART_DIR}/netflix.jpg",
        "backdrop": MOVIE_FALLBACK_BACKDROP,
        "badge_icon": "mdi:netflix",
        "badge_color": "red",
    },
    "stremio": {
        "title": "Stremio",
        "subtitle": "▶ Streaming on Stremio",
        "poster": MOVIE_FALLBACK_POSTER,
        "backdrop": MOVIE_FALLBACK_BACKDROP,
        "badge_icon": "mdi:movie-open",
        "badge_color": "blue",
    },
    "youtube": {
        "title": "YouTube",
        "subtitle": "▶ Streaming on YouTube",
        "poster": f"{FALLBACK_ART_DIR}/youtube.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/youtube.jpg",
        "badge_icon": "mdi:youtube",
        "badge_color": "red",
    },
}

# Poster label and badge for each video app: (label, badge icon, badge color).
# _stream_app() says which key an app id belongs to.
STREAM_APP_BADGES = {
    "prime_video": ("Prime Video", "mdi:video", "teal"),
    "netflix": ("Netflix", "mdi:netflix", "red"),
    "stremio": ("Stremio", "mdi:movie-open", "blue"),
    "theatrical_stream": ("Theatrical Stream", "mdi:movie-open", "blue"),
}

IDLE_BOXART = {
    "value": f"{FALLBACK_ART_DIR}/retro.jpg",
    "backdrop": f"{FALLBACK_ART_DIR}/retro.jpg",
}

_GENESIS_ART = {
    "poster": f"{FALLBACK_ART_DIR}/genesis.jpg",
    "backdrop": f"{FALLBACK_ART_DIR}/genesis.jpg",
}
_ARCADE_ART = {
    "poster": f"{FALLBACK_ART_DIR}/arcade.jpg",
    "backdrop": f"{FALLBACK_ART_DIR}/arcade.jpg",
}

SYSTEM_ART_MAP = {
    "snes": {
        "poster": f"{FALLBACK_ART_DIR}/retro.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/retro.jpg",
    },
    "nes": {
        "poster": f"{FALLBACK_ART_DIR}/nes.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/nes.jpg",
    },
    "n64": {
        "poster": f"{FALLBACK_ART_DIR}/n64.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/n64.jpg",
    },
    "psx": {
        "poster": f"{FALLBACK_ART_DIR}/psx.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/psx.jpg",
    },
    "ps2": {
        "poster": f"{FALLBACK_ART_DIR}/ps2.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/ps2.jpg",
    },
    "dreamcast": {
        "poster": f"{FALLBACK_ART_DIR}/dreamcast_poster.svg",
        "backdrop": f"{FALLBACK_ART_DIR}/dreamcast_backdrop.svg",
    },
    "pc": {
        "poster": f"{FALLBACK_ART_DIR}/pc.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/retro.jpg",
    },
    "windows": {
        "poster": f"{FALLBACK_ART_DIR}/pc.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/retro.jpg",
    },
    "steam": {
        "poster": f"{FALLBACK_ART_DIR}/pc.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/steam_backdrop.jpg",
    },
    "moonlight": {
        "poster": f"{FALLBACK_ART_DIR}/moonlight.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/arcade.jpg",
    },
    "genesis": _GENESIS_ART,
    "megadrive": _GENESIS_ART,
    "arcade": _ARCADE_ART,
    "mame": _ARCADE_ART,
    "neogeo": _ARCADE_ART,
    "gba": {
        "poster": f"{FALLBACK_ART_DIR}/gba.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/gba.jpg",
    },
    "default": {
        "poster": f"{FALLBACK_ART_DIR}/retro.jpg",
        "backdrop": f"{FALLBACK_ART_DIR}/retro.jpg",
    },
}


# ------------------------------------------------------------------------------
# POSTER AND BOX ART SENSORS, WHAT'S PLAYING
# ------------------------------------------------------------------------------
def set_theater_poster(value, title, subtitle, backdrop_url="", media_type="movie",
                       source="unknown", badge_icon="mdi:movie-open", badge_color="blue",
                       raw_title="", **extra_attrs):
    """Write sensor.theater_current_poster, which the Now Playing card shows. Extra
    keyword arguments become extra attributes (the sports scoreboard uses these)."""
    attrs = {
        "friendly_name": "Theater Poster",
        "title": title,
        "subtitle": subtitle,
        "raw_title": raw_title,
        "backdrop_url": backdrop_url,
        "media_type": media_type,
        "source": source,
        "badge_icon": badge_icon,
        "badge_color": badge_color,
    }
    attrs.update(extra_attrs)
    state.set(THEATER_POSTER, value=value, new_attributes=attrs)


def reset_boxart_idle(source="idle", boxart_state="idle"):
    """Put the game box art sensor back to the idle EmulationStation picture."""
    state.set(
        THEATER_BOXART,
        value=IDLE_BOXART["value"],
        new_attributes={
            "friendly_name": "Theater Box Art",
            "title": "EmulationStation",
            "raw_title": "",
            "system": "ARCADE",
            "backdrop_url": IDLE_BOXART["backdrop"],
            "media_type": "game",
            "source": source,
            "state": boxart_state,
        },
    )


def reset_poster_idle(source="idle"):
    """Clear the theater poster (nothing playing)."""
    state.set(
        THEATER_POSTER,
        value="none",
        new_attributes={
            "friendly_name": "Theater Poster",
            "title": "",
            "raw_title": "",
            "backdrop_url": "",
            "media_type": "none",
            "source": source,
        },
    )


def _stream_app(app_id):
    """Which video app is on screen, as a key of STREAM_APP_BADGES. No app id counts as Stremio."""
    if app_id in PRIME_VIDEO_APPS:
        return "prime_video"
    if app_id == NETFLIX_APP:
        return "netflix"
    if app_id == STREMIO_APP or not app_id:
        return "stremio"
    return "theatrical_stream"


def _stream_status_label(play_state, app_label):
    """Poster subtitle such as '▶ Streaming on Netflix', '⏸ Paused on Netflix' or
    'Netflix Idle'."""
    if play_state in ["playing", "on"]:
        return f"▶ Streaming on {app_label}"
    elif play_state == "paused":
        return f"⏸ Paused on {app_label}"
    return f"{app_label} Idle"


def _is_stale_music_session(mp):
    """True when a player's media info belongs to Spotify/music, not the video on screen."""
    app = str(safe_state_getattr(mp, "app_name") or "").lower()
    if "spotify" in app:
        return True
    if str(safe_state_getattr(mp, "media_content_type") or "").lower() == "music":
        return True
    title = safe_state_getattr(mp, "media_title")
    spotify_title = safe_state_getattr(SPOTIFY_PLAYER, "media_title")
    return bool(title and spotify_title and str(title).strip() == str(spotify_title).strip())


def get_active_media_info():
    """What the Onn is showing: {title, artist, app_id, play_state}. Generic titles such
    as 'Netflix' come back as None, and a Spotify session left open in the background
    is ignored while another app is on screen."""
    title = None
    artist = None
    play_state = None

    app_id = get_active_app_id()

    # A Spotify session left open on the Onn keeps reporting its last song after
    # another app takes the screen; skip those players so the song isn't looked
    # up as a movie.
    players = [ONN_PRO, ONN_PRO_2]
    if app_id not in MUSIC_APPS:
        players = [mp for mp in players if not _is_stale_music_session(mp)]

    if not title:
        for mp in players:
            for attr in ["media_title", "media_series_title", "title"]:
                val = safe_state_getattr(mp, attr)
                if val and str(val).strip() not in ["unknown", "unavailable", "None", ""]:
                    title = str(val).strip()
                    break
            if title:
                break

    if not artist:
        for mp in players:
            for a_attr in ["media_series_title", "media_artist", "artist"]:
                val = safe_state_getattr(mp, a_attr)
                if val and str(val).strip() not in ["unknown", "unavailable", "None", ""]:
                    artist = str(val).strip()
                    break
            if artist:
                break

    # The media-session poller (onn_playback.py) tracks the foreground app's playback,
    # so it wins when it has an answer; then the ADB player.
    for player_state in (safe_state_get(ONN_PLAYBACK), safe_state_get(ONN_ADB)):
        if player_state in ["playing", "paused", "idle"]:
            play_state = player_state
            break
    if not play_state:
        play_state = safe_state_get(ONN_PRO)

    generic_titles = {
        "unknown", "unavailable", "none", "",
        "stremio", "stremio theatrical", "ready to stream",
        "prime video", "amazon prime video", "netflix", "youtube", "android tv"
    }
    if title and title.lower().strip() in generic_titles:
        title = None

    if artist and artist.lower().strip() in generic_titles:
        artist = None

    return {
        "title": title,
        "artist": artist,
        "app_id": app_id,
        "play_state": play_state or "idle",
    }


# ------------------------------------------------------------------------------
# SPORTS SCOREBOARD AND THE MOVIE/MUSIC POSTER
# ------------------------------------------------------------------------------
EAGLES_SENSOR = "sensor.philadelphia_eagles"
SPORT_BADGES = {
    "football": "mdi:football",
    "basketball": "mdi:basketball",
    "hockey": "mdi:hockey-puck",
    "baseball": "mdi:baseball",
    "soccer": "mdi:soccer",
}


def _period_label(sport, period, clock):
    """'Q3 4:12', 'P2 10:05', or the clock alone for baseball ('Top 5th')."""
    if sport == "baseball":
        return clock
    if period and clock:
        return f"{'P' if sport == 'hockey' else 'Q'}{period} {clock}"
    return None


def _set_sports_poster(source_label=None):
    """Writes the featured team's scoreboard to the theater poster. source_label
    (e.g. "HDHomeRun") is shown in the pre-game subtitle when given."""
    team_sensor = safe_state_getattr(FEATURED_TEAM, "sensor") or EAGLES_SENSOR
    try:
        team = state.getattr(team_sensor) or {}
    except Exception:
        team = {}
    attr = team.get
    sport = attr("sport") or "football"

    opp_name = attr("opponent_name")
    opp_abbr = attr("opponent_abbr") or opp_name or "OPP"
    team_abbr = attr("team_abbr") or "PHI"
    team_score = attr("team_score")
    opp_score = attr("opponent_score")
    quarter = attr("quarter")
    clock = attr("clock")
    down_dist = attr("down_distance_text")
    team_logo = attr("team_logo") or EAGLES_LOGO_FALLBACK
    team_name = attr("team_name") or "Eagles"
    game_state = safe_state_get(team_sensor)
    trim = safe_state_get(ANNOUNCER_VOLUME) or "0.0"

    if game_state == "IN" and team_score is not None and opp_score is not None:
        sports_title = f"{team_abbr} {team_score} - {opp_score} {opp_abbr}"
        sub_parts = []
        period = _period_label(sport, quarter, clock)
        if period:
            sub_parts.append(period)
        if down_dist:
            sub_parts.append(down_dist)
        sub_parts.append(f"Booth Trim: {trim} dB")
        sports_subtitle = " • ".join(sub_parts)
    elif game_state == "POST" and team_score is not None and opp_score is not None:
        sports_title = f"FINAL: {team_abbr} {team_score} - {opp_score} {opp_abbr}"
        sports_subtitle = f"Final Score • Stadium Surround • Booth Trim: {trim} dB"
    else:
        sports_title = f"{team_name} vs {opp_name}" if opp_name else "Live Sports Broadcast"
        sub_parts = ["Stadium Surround"] + ([source_label] if source_label else []) + [f"Booth Trim: {trim} dB"]
        sports_subtitle = " • ".join(sub_parts)

    set_theater_poster(
        team_logo, sports_title, sports_subtitle,
        backdrop_url=SPORTS_BACKDROP, media_type="sports",
        source="sports", badge_icon=SPORT_BADGES.get(sport, "mdi:scoreboard"), badge_color="green",
        team_logo=team_logo,
        opponent_logo=attr("opponent_logo"),
        team_score=team_score,
        opponent_score=opp_score,
        team_abbr=team_abbr,
        opponent_abbr=opp_abbr,
        quarter=quarter,
        clock=clock,
        down_distance_text=down_dist,
        last_play=attr("last_play"),
        possession=attr("possession"),
        game_state=game_state,
    )


# Plain function (no trigger): called directly by the play_* services and by the
# debounced trigger wrapper below.
def update_theater_media_art():
    """Set the theater poster in movie, music and sports modes. In order: the sports
    scoreboard; Spotify album art; YouTube; then for other video apps an art lookup
    by title, the Onn's own cover art, a generic poster with the title, and finally
    the app's brand card."""
    mode = safe_state_get(THEATER_MODE)
    if mode not in ["movie", "music", "sports"]:
        return

    media_info = get_active_media_info()
    raw_title = media_info["title"]
    artist = media_info["artist"]
    app_id = media_info["app_id"]
    play_state = media_info["play_state"]

    onn_art = (
        safe_state_getattr(ONN_PRO, "entity_picture")
        or safe_state_getattr(ONN_PRO_2, "entity_picture")
    )
    if onn_art and mode != "music" and app_id not in MUSIC_APPS:
        if "spotifycdn.com" in str(onn_art) or "spotify" in str(onn_art).lower():
            onn_art = None

    if mode == "sports" or app_id in SPORTS_APPS:
        _set_sports_poster()
        return

    # In movie mode, ignore any lingering background Spotify sessions
    if mode == "movie":
        if app_id in MUSIC_APPS:
            app_id = STREMIO_APP
            raw_title = None
            artist = None
            onn_art = None

    if mode == "music" or app_id in MUSIC_APPS:
        album_art = (
            onn_art
            or safe_state_getattr(SPOTIFY_PLAYER, "entity_picture")
            or MUSIC_FALLBACK_ART
        )
        music_title = (
            raw_title
            or safe_state_getattr(SPOTIFY_PLAYER, "media_title")
            or "Spotify Music"
        )
        artist_val = artist or safe_state_getattr(SPOTIFY_PLAYER, "media_artist") or "Spotify"
        album = safe_state_getattr(SPOTIFY_PLAYER, "media_album_name") or "Hi-Fi Audio"
        set_theater_poster(
            album_art, music_title, f"{artist_val} • {album}",
            backdrop_url=album_art, media_type="music",
            source="spotify", badge_icon="mdi:spotify", badge_color="green",
        )
        return

    if app_id in YOUTUBE_APPS:
        yt_art = onn_art or APP_BRAND_ART["youtube"]["poster"]
        set_theater_poster(
            yt_art, raw_title or "YouTube", _stream_status_label(play_state, "YouTube"),
            backdrop_url=yt_art, media_type="youtube",
            source="youtube", badge_icon="mdi:youtube", badge_color="red",
        )
        return

    stream_src = _stream_app(app_id)
    app_label, badge_icon, badge_color = STREAM_APP_BADGES[stream_src]

    subtitle_val = _stream_status_label(play_state, app_label)

    # 1. Art lookup by title (TMDB, then Cinemeta, then TVMaze)
    data = _fetch_movie_or_tv_art(raw_title, artist=artist) if (raw_title or artist) else None
    if data and isinstance(data, dict) and data.get("poster"):
        set_theater_poster(
            data["poster"], data.get("title") or raw_title or artist, subtitle_val,
            raw_title=raw_title or artist or "", backdrop_url=data.get("backdrop", ""),
            media_type=data.get("media_type", "movie"),
            source=data.get("source", stream_src), badge_icon=badge_icon, badge_color=badge_color,
        )
        return

    # 2. The Onn's own cover art
    if onn_art and onn_art not in ["unknown", "unavailable", "None", ""]:
        set_theater_poster(
            onn_art, raw_title or artist or "Now Playing", subtitle_val,
            raw_title=raw_title or artist or "", backdrop_url=onn_art,
            media_type="movie", source="androidtv_stream",
            badge_icon=badge_icon, badge_color=badge_color,
        )
        return

    # 3. No image found, but there is a title: generic poster with the title
    if raw_title or artist:
        candidates = get_search_candidates(raw_title, artist=artist)
        best_title = artist if (artist and artist not in ["Stremio", "Prime Video", "Netflix", "None"]) else (candidates[0] if candidates else raw_title)
        fallback_poster = MOVIE_FALLBACK_POSTER
        set_theater_poster(
            fallback_poster, best_title,
            subtitle_val,
            raw_title=raw_title or "",
            backdrop_url=MOVIE_FALLBACK_BACKDROP,
            media_type="movie", source=f"{stream_src}_title_match",
            badge_icon=badge_icon, badge_color=badge_color,
        )
        return

    # 4. Nothing at all: the app's brand card (APP_BRAND_ART)
    brand = APP_BRAND_ART.get(stream_src)
    if brand:
        fallback_poster = brand["poster"]
        fallback_backdrop = brand["backdrop"]
        fallback_title = brand["title"]
        badge_icon = brand.get("badge_icon", badge_icon)
        badge_color = brand.get("badge_color", badge_color)
        if play_state in ["playing", "on"]:
            fallback_sub = brand["subtitle"]
        else:
            fallback_sub = f"Ready to Stream • {fallback_title}"
    else:
        fallback_poster = MOVIE_FALLBACK_POSTER
        fallback_backdrop = MOVIE_FALLBACK_BACKDROP
        fallback_title = app_label
        fallback_sub = subtitle_val

    set_theater_poster(
        fallback_poster, fallback_title,
        fallback_sub,
        raw_title="",
        backdrop_url=fallback_backdrop,
        media_type="movie", source=f"{stream_src}_stream",
        badge_icon=badge_icon, badge_color=badge_color,
    )


# ------------------------------------------------------------------------------
# GAMING PC WINDOW AND THE GAME POSTER
# HASS.Agent on the PC reports the foreground window; the "Gaming PC Active
# Game" template in configuration.yaml filters it into sensor.gaming_pc_active_game,
# and pyscript/modules/pc_window.py reads it.
# ------------------------------------------------------------------------------
RE_CAMEL_GAP = re.compile(r"(?<=[a-z])(?=[A-Z])")


def _spaced_title(title):
    """Process names like "ApeOut" -> "Ape Out" so art lookups match. Titles with spaces are left alone."""
    t = str(title or "").strip()
    return t if " " in t else RE_CAMEL_GAP.sub(" ", t)


def is_pc_game_playing():
    """Returns True if a PC game is actively running on the ROG Gaming PC."""
    win = safe_state_get(PC_ACTIVE_WINDOW)
    title, state_val, _ = parse_pc_active_window(win)
    return state_val == "playing"


# Plain function (no trigger): called directly by play_pc_game and by the
# debounced trigger wrapper below.
def _game_now_showing(gpu_temp_str):
    """Work out what game mode is showing. The first match wins:
      1. Batocera playing a game
      2. The PC playing a game
      3. Steam Big Picture menu on the PC
      4. Batocera in its game menu
      5. The PC on and a Moonlight app open on the Onn
      6. Nothing: the EmulationStation idle card
    Returns a dict:
      title        the game's name ("" for none); also sent as raw_title
      display      the title to show if the art lookup finds nothing better
      state        "playing" or "idle"
      system       the system label on the poster (SNES, PC, STEAM...)
      subtitle     the line under the title
      art_system   which system to look up box art for; None skips the lookup
      defaults     SYSTEM_ART_MAP entry to use when there is no box art
      badge_icon, badge_color
    """
    batocera_title = safe_state_get(BATOCERA_GAME)
    batocera_sys = (safe_state_get(BATOCERA_SYSTEM) or "").lower()
    batocera_st = batocera_theater_state()  # 'off' while the NUC is away from the theater
    batocera_has_title = batocera_title and batocera_title not in ["None", "unknown", "unavailable", ""]

    # sensor.gaming_pc_active_game, filtered from HASS.Agent's active window
    pc_title, pc_st, is_steam = parse_pc_active_window(safe_state_get(PC_ACTIVE_WINDOW))
    is_pc_playing = pc_st == "playing" and bool(pc_title)

    # 1. Batocera playing a game
    if batocera_st == "playing" and batocera_has_title:
        title = batocera_title
        art_system = batocera_sys
        if batocera_sys == "moonlight" and is_pc_playing:
            # Batocera only knows it launched Moonlight/Big Picture; the PC knows the game
            title = _spaced_title(pc_title)
            art_system = "pc"
        if batocera_sys == "moonlight":
            subtitle = "🎮 Streaming • PC via Moonlight"
        else:
            subtitle = f"🎮 Playing • {(batocera_sys.upper() or 'RETRO')} Gaming"
        return {
            "title": title, "display": title, "state": "playing",
            "system": batocera_sys.upper() or "RETRO", "subtitle": subtitle,
            "art_system": art_system if title else None,
            "defaults": SYSTEM_ART_MAP.get(batocera_sys, SYSTEM_ART_MAP["default"]),
            "badge_icon": "mdi:gamepad-variant", "badge_color": "green",
        }

    # 2. The PC playing a game
    if is_pc_playing:
        temp_suffix = f" (GPU: {gpu_temp_str})" if gpu_temp_str else ""
        return {
            "title": pc_title, "display": pc_title, "state": "playing",
            "system": "STEAM" if is_steam else "PC",
            "subtitle": f"🎮 Playing • ASUS ROG Gaming PC{temp_suffix}",
            "art_system": "pc", "defaults": SYSTEM_ART_MAP["pc"],
            "badge_icon": "mdi:steam" if is_steam else "mdi:desktop-tower", "badge_color": "purple",
        }

    temp_suffix = f" • GPU {gpu_temp_str}" if gpu_temp_str else ""

    # 3. Steam Big Picture menu on the PC
    if pc_st == "idle" and is_steam:
        return {
            "title": "Steam Big Picture Mode", "display": "Steam Big Picture Mode", "state": "idle",
            "system": "STEAM", "subtitle": f"🕹️ Ready • Steam Library & Carousel{temp_suffix}",
            "art_system": None, "defaults": SYSTEM_ART_MAP["steam"],
            "badge_icon": "mdi:steam", "badge_color": "blue",
        }

    # 4. Batocera in its game menu
    if batocera_has_title:
        return {
            "title": batocera_title, "display": batocera_title, "state": batocera_st or "idle",
            "system": batocera_sys.upper() or "ARCADE",
            "subtitle": "🕹️ Ready • EmulationStation System Menu",
            "art_system": batocera_sys,
            "defaults": SYSTEM_ART_MAP.get(batocera_sys, SYSTEM_ART_MAP["default"]),
            "badge_icon": "mdi:gamepad-variant", "badge_color": "green",
        }

    # 5. The PC on, and a Moonlight/Steam Link app open on the Onn. A PC that is
    #    just switched on (or Batocera between games) doesn't count.
    pc_on = safe_state_get(PC_SWITCH) == "on" or safe_state_get(PC_ONLINE) == "on"
    if pc_on and get_active_app_id() in GAME_APPS:
        return {
            "title": "ASUS ROG Gaming PC", "display": "ASUS ROG Gaming PC", "state": "idle",
            "system": "PC", "subtitle": f"🕹️ Ready • PC Gaming via Moonlight{temp_suffix}",
            "art_system": None, "defaults": SYSTEM_ART_MAP["pc"],
            "badge_icon": "mdi:desktop-tower", "badge_color": "purple",
        }

    # 6. Nothing: the EmulationStation idle card
    return {
        "title": "", "display": "EmulationStation Carousel", "state": "idle",
        "system": "ARCADE", "subtitle": "🕹️ Ready • EmulationStation System Menu",
        "art_system": None, "defaults": SYSTEM_ART_MAP["default"],
        "badge_icon": "mdi:gamepad-variant", "badge_color": "green",
    }


def update_game_poster():
    """Set the box art and theater poster in game mode, from Batocera or the gaming PC.
    _game_now_showing() decides what is showing; this looks up the box art and sets it."""
    if safe_state_get(THEATER_MODE) != "game":
        return

    gpu_temp = safe_state_get(PC_GPU_TEMP)
    gpu_temp_str = f"{round(float(gpu_temp))}°C" if (gpu_temp and str(gpu_temp).replace('.', '', 1).isdigit()) else ""

    show = _game_now_showing(gpu_temp_str)
    data = None
    if show["art_system"] is not None:
        data = _fetch_game_art_from_secrets(show["title"], show["art_system"])

    poster_val = data.get("poster") if (data and data.get("poster")) else show["defaults"]["poster"]
    backdrop_val = data.get("backdrop") if (data and data.get("backdrop")) else show["defaults"]["backdrop"]
    source_val = data.get("source", "system_art") if data else "system_art"
    final_title = data.get("title", show["display"]) if data else show["display"]

    state.set(
        THEATER_BOXART,
        value=poster_val,
        new_attributes={
            "friendly_name": "Theater Box Art",
            "title": final_title,
            "raw_title": show["title"],
            "system": show["system"],
            "backdrop_url": backdrop_val,
            "media_type": "game",
            "source": source_val,
            "state": show["state"],
            "gpu_temperature": gpu_temp_str,
        },
    )

    set_theater_poster(
        poster_val, final_title, show["subtitle"],
        raw_title=show["title"], backdrop_url=backdrop_val, media_type="game",
        source=source_val, badge_icon=show["badge_icon"], badge_color=show["badge_color"],
        system=show["system"], gpu_temperature=gpu_temp_str,
    )
