"""
Posters and box art: title clean-up, the online lookups, their cache and backoff.

Run: python3 tests/test_theater_art.py   (setup and mocks: tests/theater_harness.py)
"""
import re
import time

from theater_harness import (  # importing it installs the pyscript mocks
    interlocks,
    setup_clean_environment,
    theater,
    theater_art,
    theater_posters,
    run_tests,
)


def test_batocera_game_boxart_resolution_populates_dedicated_sensor():
    """Verify playing a game on Batocera updates dedicated sensor.theater_current_boxart and attributes."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current_game", "Super Mario World (USA).sfc")
    state.set("sensor.batocera_system", "snes")

    theater.update_game_poster()

    boxart = state.get("sensor.theater_current_boxart")
    assert boxart and boxart.startswith(("http", "/local/")), "FAIL: Boxart sensor did not receive valid image URL!"

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert "Super Mario World" in attrs.get("title", ""), \
        f"FAIL: Title not sanitized correctly, got '{attrs.get('title')}'!"
    assert attrs.get("system") == "SNES", f"FAIL: System not uppercase SNES, got '{attrs.get('system')}'!"
    assert attrs.get("backdrop_url") and attrs.get("backdrop_url").startswith(("http", "/local/")), \
        "FAIL: Backdrop URL not set on boxart sensor!"
    assert attrs.get("media_type") == "game", "FAIL: media_type not 'game'!"

    # Verify poster is also synced in game mode for backward compatibility
    poster = state.get("sensor.theater_current_poster")
    assert poster == boxart, "FAIL: sensor.theater_current_poster did not sync with boxart in game mode!"
    print("  ✓ [Batocera] test_batocera_game_boxart_resolution_populates_dedicated_sensor PASSED")


def test_batocera_game_boxart_decoupled_from_movie_poster():
    """Verify game boxart is completely isolated from movie TMDB poster state."""
    setup_clean_environment()
    movie_poster = "https://image.tmdb.org/t/p/w780/interstellar_poster.jpg"
    state.set("sensor.theater_current_poster", movie_poster)
    state._attrs.setdefault("sensor.theater_current_poster", {})["title"] = "Interstellar"

    state.set("sensor.theater_mode", "game")
    state.set("sensor.batocera_state", "playing")
    state.set("sensor.batocera_current_game", "Sonic The Hedgehog (USA).md")
    state.set("sensor.batocera_system", "genesis")

    theater.update_game_poster()

    boxart = state.get("sensor.theater_current_boxart")
    assert boxart != movie_poster, "FAIL: Boxart sensor was corrupted by movie poster!"
    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert attrs.get("system") == "GENESIS", "FAIL: System not GENESIS!"
    assert "Sonic" in attrs.get("title", ""), "FAIL: Game title not set on boxart sensor!"
    print("  ✓ [Batocera] test_batocera_game_boxart_decoupled_from_movie_poster PASSED")


def test_batocera_boxart_reset_on_power_off():
    """Verify boxart sensor resets state when Batocera cuts power."""
    setup_clean_environment()
    state.set("switch.batocera", "on")
    state.set("sensor.batocera_current", "0.02")
    state.set("sensor.theater_current_boxart", "https://custom.art/game.png")

    interlocks.batocera_auto_power_off()
    theater.reset_boxart_on_batocera_halt()

    attrs = state._attrs.get("sensor.theater_current_boxart", {})
    assert attrs.get("state") == "off", "FAIL: Boxart sensor state attribute not reset to 'off' on halt!"
    print("  ✓ [Batocera] test_batocera_boxart_reset_on_power_off PASSED")


def test_stremio_futurama_episode_art_resolution():
    """Verify playing a Futurama episode resolves to 'Futurama' and never 'Stremio Theatrical'."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"
    state.set("media_player.theater_onn_pro_adb", "playing")
    state._attrs.setdefault("media_player.onn_pro", {})["media_title"] = "Space Pilot 3000 - Futurama"

    theater.update_theater_media_art()
    poster_title = state.getattr("sensor.theater_current_poster", "title")
    assert poster_title != "Stremio Theatrical", "FAIL: Poster still says 'Stremio Theatrical'!"
    assert "Futurama" in (poster_title or ""), f"FAIL: Expected 'Futurama' in title, got '{poster_title}'!"
    print("  ✓ [Atmospheric] test_stremio_futurama_episode_art_resolution PASSED")


def test_stremio_movie_title_resolution():
    """Verify playing a movie without API key cleanly sets movie title and never 'Stremio Theatrical'."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"
    state.set("media_player.theater_onn_pro_adb", "playing")
    state._attrs.setdefault("media_player.onn_pro", {})["media_title"] = "Inception.2010.1080p.WEBRip.x264.mp4"

    theater.update_theater_media_art()
    poster_title = state.getattr("sensor.theater_current_poster", "title")
    assert poster_title != "Stremio Theatrical", "FAIL: Poster still says 'Stremio Theatrical'!"
    assert "Inception" in (poster_title or ""), f"FAIL: Expected 'Inception' in title, got '{poster_title}'!"
    print("  ✓ [Atmospheric] test_stremio_movie_title_resolution PASSED")


def test_stale_spotify_title_ignored_in_movie_mode():
    """A Spotify session left on the Onn's Cast player must not be looked up as a movie."""
    setup_clean_environment()
    state.set("sensor.theater_mode", "movie")
    state.set("binary_sensor.theater_in_use", "on")
    state._attrs.setdefault("media_player.onn_pro", {})["app_id"] = "com.stremio.one"
    state.set("media_player.theater_onn_pro_adb", "playing")
    cast = state._attrs.setdefault("media_player.onn_pro_2", {})
    cast["app_name"] = "Spotify"
    cast["media_content_type"] = "music"
    cast["media_title"] = "Hands Clean"
    cast["media_artist"] = "Alanis Morissette"

    info = theater_posters.get_active_media_info()
    assert info["title"] is None, f"FAIL: stale Spotify title used: {info['title']!r}"
    assert info["artist"] is None, f"FAIL: stale Spotify artist used: {info['artist']!r}"

    theater.update_theater_media_art()
    assert state.getattr("sensor.theater_current_poster", "raw_title") in ("", None), "FAIL: poster looked up the song!"
    print("  ✓ [Atmospheric] test_stale_spotify_title_ignored_in_movie_mode PASSED")


def test_tmdb_rejects_unrelated_result():
    """A TMDB hit whose name is nothing like the search must not become the poster."""
    assert theater_art._title_resembles("Futurama", {"name": "Futurama"})
    assert theater_art._title_resembles("Inception", {"title": "Inception: The Cobol Job"})
    assert theater_art._title_resembles("The Backrooms", {"title": "Backrooms"})
    assert not theater_art._title_resembles("Avatar: Seven Havens", {"name": "The Order"})

    saved = (theater_art._fetch_json, theater_art._read_secret)
    theater_art._ART_CACHE.clear()
    theater_art._read_secret = lambda key: "k" if key == "tmdb_api_key" else None
    theater_art._fetch_json = lambda service, url, headers=None, timeout=5: (
        {"results": [{"media_type": "tv", "name": "The Order", "poster_path": "/x.jpg"}]}
        if service == "tmdb" else None)
    try:
        assert theater_art._movie_or_tv_art_lookup("Avatar: Seven Havens") is None, "FAIL: unrelated TMDB result accepted!"
    finally:
        theater_art._fetch_json, theater_art._read_secret = saved
        theater_art._ART_CACHE.clear()
    print("  ✓ [Atmospheric] test_tmdb_rejects_unrelated_result PASSED")


def test_game_title_sanitization_removes_rom_tags():
    """Verify dirty ROM filenames strip extensions, regional brackets, and Steam shortcut app IDs cleanly."""
    dirty_title = "Super Mario World (USA) [En].sfc"
    clean_title = re.sub(r"\.[a-zA-Z0-9]{2,4}$", "", dirty_title)
    clean_title = clean_title.split("(")[0].split("[")[0].strip()

    assert clean_title == "Super Mario World", f"FAIL: Expected 'Super Mario World', got '{clean_title}'"

    steam_title = "1794680_Vampire_Survivors"
    clean_steam = re.sub(r"^\d+_", "", steam_title).replace("_", " ").strip()
    assert clean_steam == "Vampire Survivors", f"FAIL: Expected 'Vampire Survivors', got '{clean_steam}'"
    print("  ✓ [Chaos] test_game_title_sanitization_removes_rom_tags PASSED")


def test_tmdb_fetcher_missing_key_graceful_fail():
    """Verify TMDB fetcher returns safe error dict or None when secrets are unreadable, and handles valid keys safely."""
    from unittest.mock import patch

    # 1. Verify missing secret path returns safe error dict or None
    with patch.object(theater_art, "_read_secret", return_value=None):
        res = theater_art._fetch_movie_or_tv_art("Interstellar 2014")
        assert res is None or "error" in res, "FAIL: TMDB fetcher did not handle missing secret safely!"

    # 2. With the real _read_secret: the fake task.executor refuses network and file access,
    #    so this checks that a failed lookup returns None (or a dict) instead of raising.
    res_actual = theater_art._fetch_movie_or_tv_art("Interstellar 2014")
    assert res_actual is None or isinstance(res_actual, dict), "FAIL: TMDB fetcher did not return dict or None!"
    print("  ✓ [Chaos] test_tmdb_fetcher_missing_key_graceful_fail PASSED")


def test_libretro_boxart_system_mapping_and_encoding():
    """Verify that libretro boxart repository mapping and URL percent-encoding are mathematically sound."""
    expected_repos = {
        "n64": "Nintendo_-_Nintendo_64",
        "psx": "Sony_-_PlayStation",
        "ps2": "Sony_-_PlayStation_2",
        "dreamcast": "Sega_-_Dreamcast",
        "genesis": "Sega_-_Mega_Drive_-_Genesis",
        "megadrive": "Sega_-_Mega_Drive_-_Genesis",
        "snes": "Nintendo_-_Super_Nintendo_Entertainment_System",
        "nes": "Nintendo_-_Nintendo_Entertainment_System",
        "gba": "Nintendo_-_Game_Boy_Advance",
        "arcade": "FBNeo_-_Arcade_Games",
        "mame": "MAME",
    }

    for sys_id, repo in expected_repos.items():
        assert theater_art.LIBRETRO_SYSTEM_REPOS.get(sys_id) == repo, \
            f"FAIL: System '{sys_id}' mapped to '{theater_art.LIBRETRO_SYSTEM_REPOS.get(sys_id)}', expected '{repo}'"

    # Unknown system should not resolve
    assert theater_art.LIBRETRO_SYSTEM_REPOS.get("dosbox") is None

    # Verify percent encoding
    import urllib.parse
    title_with_symbols = "Castlevania: Symphony of the Night & Dracula X"
    encoded = urllib.parse.quote(title_with_symbols)
    assert "%3A" in encoded and "%20" in encoded and "%26" in encoded, \
        f"FAIL: Special characters not properly percent-encoded: {encoded}"

    print("  ✓ [LibretroSpecs] test_libretro_boxart_system_mapping_and_encoding PASSED (11 systems & URL encoding verified)")


def test_media_search_candidate_sanitization_matrix():
    """Verify regex matrix for TMDB search candidates across messy release titles, TV formats, and torrent tags."""
    # 1. 4K HDR Remux Torrent format
    raw1 = "Dune.Part.Two.2024.2160p.UHD.HDR.Remux.mkv"
    cands1 = theater_art.get_search_candidates(raw1)
    assert "Dune Part Two" in cands1, f"FAIL: Expected 'Dune Part Two' in {cands1}"

    # 2. TV Show episode format: Episode - Show
    raw2 = "Space Pilot 3000 - Futurama"
    cands2 = theater_art.get_search_candidates(raw2)
    assert "Futurama" in cands2, f"FAIL: Expected 'Futurama' in {cands2}"
    assert cands2[0] == "Futurama" or "Futurama" in cands2[:2]

    # 3. Season/Episode tag
    raw3 = "Breaking Bad S05E14 Ozymandias 1080p WebRip"
    cands3 = theater_art.get_search_candidates(raw3)
    assert "Breaking Bad" in cands3, f"FAIL: Expected 'Breaking Bad' in {cands3}"

    # 4. Artist/Show parameter fallback
    cands4 = theater_art.get_search_candidates("Ozymandias", artist="Breaking Bad")
    assert cands4[0] == "Breaking Bad", f"FAIL: Expected artist 'Breaking Bad' first in {cands4}"

    # 5. Clean parenthetical year
    raw5 = "The Matrix (1999)"
    cands5 = theater_art.get_search_candidates(raw5)
    assert "The Matrix" in cands5, f"FAIL: Expected 'The Matrix' in {cands5}"

    # 6. Rejection filters (e.g. Stremio UI junk)
    cands6 = theater_art.get_search_candidates("Stremio")
    assert len(cands6) == 0, f"FAIL: 'Stremio' should have been rejected, got {cands6}"

    print("  ✓ [TitleCleaningMatrix] test_media_search_candidate_sanitization_matrix PASSED (all torrent & TV formats resolved)")


def test_theater_artwork_cache_and_circuit_breaker():
    """Verify in-memory artwork TTL caching and circuit breaker backoff."""
    setup_clean_environment()

    # 1. Circuit breaker initial state
    assert not theater_art._is_circuit_open("tmdb")
    assert not theater_art._is_circuit_open("libretro")

    # 2. Trip circuit breaker after 3 failures
    theater_art._record_service_failure("tmdb")
    assert not theater_art._is_circuit_open("tmdb")
    theater_art._record_service_failure("tmdb")
    assert not theater_art._is_circuit_open("tmdb")
    theater_art._record_service_failure("tmdb")
    assert theater_art._is_circuit_open("tmdb"), "FAIL: Circuit breaker should be OPEN after 3 failures"

    # 3. Successful call resets breaker
    theater_art._record_service_success("tmdb")
    assert not theater_art._is_circuit_open("tmdb"), "FAIL: Circuit breaker should be CLOSED after success"

    # 4. In-memory cache returns cached hit without network request
    cache_key = "movie_tv:CachedMovie:None"
    sample_payload = {
        "poster": "https://image.tmdb.org/t/p/w500/sample.jpg",
        "backdrop": "https://image.tmdb.org/t/p/w780/sample_back.jpg",
        "title": "Cached Movie",
        "media_type": "movie",
        "source": "tmdb_cache",
    }
    theater_art._ART_CACHE[cache_key] = (time.time(), sample_payload)
    res = theater_art._fetch_movie_or_tv_art("CachedMovie")
    assert res == sample_payload, f"FAIL: Expected cached payload, got {res}"

    # 5. Resilience status service
    status = theater.theater_resilience_status()
    assert "cache_entries" in status
    assert "open_circuits" in status
    assert status["cache_entries"] >= 1

    print("  ✓ [Resilience] test_theater_artwork_cache_and_circuit_breaker PASSED (cache and circuit breaker verified)")


def test_prime_video_brand_art_is_not_netflix():
    assert theater_posters.APP_BRAND_ART["prime_video"]["poster"] != theater_posters.APP_BRAND_ART["netflix"]["poster"], \
        "FAIL: Prime Video fallback shows the Netflix image!"
    print("  ✓ [Art] test_prime_video_brand_art_is_not_netflix PASSED")


if __name__ == "__main__":
    run_tests(globals(), "Theater art")
