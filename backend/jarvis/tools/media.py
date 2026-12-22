"""Music and media: YouTube, Spotify, Bilibili, local music files, and play/pause/next keys."""
from __future__ import annotations

import difflib
import logging
import os
import random
import re
from typing import Literal
from urllib.parse import quote_plus

from .. import context_engine, runtime, winapi
from .apps import find_app, open_url
from .registry import tool

log = logging.getLogger("tools.media")
AUDIO_EXT = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".aac", ".wma", ".opus"}


def youtube_first_video(query: str) -> str | None:
    from .web import http
    r = http.get("https://www.youtube.com/results", params={"search_query": query}, timeout=8)
    r.raise_for_status()
    m = re.search(r'"videoId":"([\w-]{11})"', r.text)
    return m.group(1) if m else None


def _music_folders() -> list[str]:
    from .files import known_folders
    s = runtime.settings().user
    folders = [known_folders().get("music", "")] + list(s.music_folders or [])
    return [f for f in folders if f and os.path.isdir(f)]


def local_tracks(limit: int = 5000) -> list[str]:
    out = []
    for root in _music_folders():
        for dirpath, _, files in os.walk(root):
            for f in files:
                if os.path.splitext(f)[1].lower() in AUDIO_EXT:
                    out.append(os.path.join(dirpath, f))
                    if len(out) >= limit:
                        return out
    return out


def play_local(query: str) -> str | None:
    tracks = local_tracks()
    if not tracks:
        return None
    if not query or query in ("music", "some music", "something", "anything"):
        pick = random.choice(tracks)
    else:
        q = query.lower()
        scored = []
        for t in tracks:
            name = os.path.splitext(os.path.basename(t))[0].lower()
            folder = os.path.basename(os.path.dirname(t)).lower()
            s = 1.0 if q in name else (0.85 if q in folder else difflib.SequenceMatcher(None, q, name).ratio())
            scored.append((s, t))
        scored.sort(reverse=True)
        if scored[0][0] < 0.55:
            return None
        pick = scored[0][1]
    os.startfile(pick)
    return f"Playing {os.path.splitext(os.path.basename(pick))[0]}."


@tool(core=True)
def play_music(query: str = "", service: str = "") -> str:
    """Play a song, artist, album, playlist, podcast or video.

    Args:
        query: what to play, e.g. "Burna Boy", "lofi beats", "Bohemian Rhapsody"
        service: apple music, youtube, spotify, bilibili or local (omit to use the user's default)
        For Apple Music personal playlists, use explicit queries: playlist: NAME;
        shuffle: NAME; restart playlist: NAME; show my playlists; my favourites;
        shuffle my playlist (last successfully requested playlist);
        add current to playlist: NAME (only on explicit user request);
        save playlist alias: SHORTCUT = EXACT PLAYLIST NAME (only on explicit user request);
        album: NAME; artist: NAME; catalog playlist: NAME; now playing.
        For personal playlists and saved playlist shortcuts choose apple music, not youtube.
        Use a normal song title by artist for songs. Do not invent playlist names.
    """
    svc = (service or runtime.settings().user.music_service or "youtube").lower().strip()
    if not service and context_engine.CTX.is_referential_command(query):
        return (
            "DEFER_TO_SCREEN: That refers to an item on screen, not a song title. "
            "Use act_on_screen_reference on the active window instead of Apple Music."
        )
    q = query.strip() or "relaxing music mix"
    if svc in ("apple music", "apple_music", "applemusic"):
        from .apple_music import play_apple_music
        from .apple_music_playlists import dispatch
        if not query.strip():
            res = apple_music_media_control("play")
            if res:
                return res
            from .apps import open_app
            return open_app("apple music")
        result = dispatch(query)
        return result if result is not None else play_apple_music(query)
    if svc == "local":
        return play_local(query) or f"I couldn't find '{query}' in your music folders."
    if svc == "spotify":
        app, score = find_app("spotify")
        if app and score > 0.8:
            os.startfile(f"spotify:search:{quote_plus(q)}")
            return f"Searching Spotify for {q}. Spotify can't auto-play from search, so pick the top result."
        open_url(f"https://open.spotify.com/search/{quote_plus(q)}")
        return f"Opened Spotify web search for {q}."
    if svc == "bilibili":
        open_url(f"https://search.bilibili.com/all?keyword={quote_plus(q)}")
        return f"Searching Bilibili for {q}."
    try:
        vid = youtube_first_video(q)
    except Exception as e:
        log.info("YouTube search failed: %s", e)
        vid = None
    if vid:
        open_url(f"https://www.youtube.com/watch?v={vid}")
        return f"Playing {q} on YouTube."
    local = play_local(query) if query else None
    if local:
        return local + " (YouTube wasn't reachable, so I used your music folder.)"
    open_url(f"https://www.youtube.com/results?search_query={quote_plus(q)}")
    return f"I opened YouTube results for {q}."


def apple_music_media_control(action: str) -> str | None:
    """Control Apple Music directly via its Windows media session when available."""
    import asyncio
    import time
    from concurrent.futures import ThreadPoolExecutor

    async def _act():
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        mgr = await Manager.request_async()
        sessions = [
            s for s in mgr.get_sessions()
            if "applemusic" in re.sub(r"[^a-z0-9]", "", (s.source_app_user_model_id or "").lower())
        ]
        if len(sessions) != 1:
            return None
        s = sessions[0]
        info = s.get_playback_info()
        st = info.playback_status if info else None
        is_playing = getattr(st, "name", "").upper() == "PLAYING" or getattr(st, "value", st) == 4
        if action == "play":
            if is_playing:
                p = await s.try_get_media_properties_async()
                return f"Already playing {p.title}." if p and p.title else "Apple Music is already playing."
            ok = await s.try_play_async()
        elif action == "pause":
            if not is_playing:
                return "Apple Music is already paused."
            ok = await s.try_pause_async()
        elif action == "play_pause":
            ok = await s.try_toggle_play_pause_async()
        elif action == "next":
            ok = await s.try_skip_next_async()
        elif action == "previous":
            ok = await s.try_skip_previous_async()
        elif action == "stop":
            ok = await s.try_stop_async()
        else:
            return None
        if not ok:
            return None
        await asyncio.sleep(0.35)
        p = await s.try_get_media_properties_async()
        info2 = s.get_playback_info()
        st2 = info2.playback_status if info2 else None
        now_playing = getattr(st2, "name", "").upper() == "PLAYING" or getattr(st2, "value", st2) == 4
        title = p.title if p and p.title else ""
        if action in ("next", "previous"):
            return (f"{'Next' if action == 'next' else 'Previous'} track"
                    + (f": {title}." if title else "."))
        if action == "stop":
            return "Stopped Apple Music."
        state_word = "Playing" if now_playing else "Paused"
        return f"{state_word} {title}." if title else f"{state_word}."

    def _run():
        return asyncio.run(asyncio.wait_for(_act(), timeout=4))

    try:
        try:
            asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(_run).result()
        except RuntimeError:
            return _run()
    except Exception:
        return None


def browser_media_control(action: str, target_hint: str = "") -> str | None:
    """Control active browser media playback (YouTube, web video) via its own Windows SMTC session, never Apple Music."""
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    browser_ids = ("chrome", "msedge", "edge", "brave", "firefox", "opera")

    async def _act():
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        mgr = await Manager.request_async()
        sessions = []
        for s in mgr.get_sessions():
            src = re.sub(r"[^a-z0-9]", "", (s.source_app_user_model_id or "").lower())
            if any(b in src for b in browser_ids):
                if target_hint and target_hint in ("chrome", "edge", "msedge", "brave", "firefox") and target_hint not in src:
                    continue
                sessions.append(s)
        if not sessions:
            return None
        s = sessions[0]
        info = s.get_playback_info()
        st = info.playback_status if info else None
        is_playing = getattr(st, "name", "").upper() == "PLAYING" or getattr(st, "value", st) == 4
        if action == "play":
            if is_playing:
                p = await s.try_get_media_properties_async()
                return f"Already playing {p.title}." if p and p.title else "Video is already playing."
            ok = await s.try_play_async()
        elif action == "pause":
            if not is_playing:
                return "Already paused."
            ok = await s.try_pause_async()
        elif action == "play_pause":
            ok = await s.try_toggle_play_pause_async()
        elif action == "next":
            ok = await s.try_skip_next_async()
        elif action == "previous":
            ok = await s.try_skip_previous_async()
        elif action == "stop":
            ok = await s.try_pause_async()
        else:
            return None
        if not ok:
            return None
        await asyncio.sleep(0.3)
        p = await s.try_get_media_properties_async()
        info2 = s.get_playback_info()
        st2 = info2.playback_status if info2 else None
        now_playing = getattr(st2, "name", "").upper() == "PLAYING" or getattr(st2, "value", st2) == 4
        title = (p.title if p and p.title else "").strip()
        short_t = title[:60] if title else "the video"
        if action in ("next", "previous"):
            return f"{'Next' if action == 'next' else 'Previous'} video: {short_t}."
        return f"{'Playing' if now_playing else 'Paused'} {short_t}."

    def _run():
        return asyncio.run(asyncio.wait_for(_act(), timeout=4))

    try:
        try:
            asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(_run).result()
        except RuntimeError:
            return _run()
    except Exception:
        return None


@tool(core=True)
def media_control(action: Literal["play_pause", "play", "pause", "next", "previous", "stop"], target: str = "") -> str:
    """Control active media playback (YouTube/browser video, Apple Music, Spotify) based on current context.

    Args:
        action: play_pause, play, pause, next, previous or stop
        target: optional explicit app hint such as 'youtube' or 'apple music'
    """
    explicit_hint = (target or "").lower().strip()
    hint = explicit_hint
    route_kind = ""
    if not hint:
        try:
            route = context_engine.CTX.resolve_app_route(
                f"media {action}", default_music_service=runtime.settings().user.music_service or "apple music"
            )
            hint = (route.target_app or route.snapshot_app or "").lower()
            route_kind = route.route_kind
        except Exception:
            hint = ""

    browser_names = ("youtube", "chrome", "edge", "msedge", "brave", "firefox", "bing", "google")
    # 1. Explicit YouTube/browser target OR active YouTube objective -> try browser SMTC first; never hijack YouTube with Apple Music
    if explicit_hint in browser_names or hint == "youtube":
        res_b = browser_media_control(action, explicit_hint or hint)
        if res_b:
            return res_b
        # If target wasn't explicit and a non-browser app has no Chrome SMTC session, allow default Apple Music if active
        if explicit_hint in browser_names or context_engine.CTX.active_app == "youtube":
            if action in ("play", "pause", "play_pause"):
                fg = winapi.foreground_window()
                if fg and any(b in (fg.process or "").lower() for b in ("chrome", "msedge", "brave", "firefox")):
                    winapi.press_keys("k")
                    return {
                        "play": "Resumed playback.",
                        "pause": "Paused playback.",
                        "play_pause": "Toggled playback.",
                    }[action]
            vk = {"play_pause": 0xB3, "play": 0xB3, "pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}[action]
            winapi.tap(vk)
            return {
                "play_pause": "Toggled playback.", "play": "Resumed playback.", "pause": "Paused playback.",
                "next": "Next.", "previous": "Previous.", "stop": "Stopped.",
            }[action]

    # 2. If a non-YouTube browser window happens to be open, check if it has an active browser SMTC media session
    if hint in browser_names and route_kind == "active_screen":
        res_b = browser_media_control(action, hint)
        if res_b:
            return res_b

    # 3. Default music service / Apple Music session when not explicitly targeting browser/YouTube
    svc = hint if hint not in browser_names else (runtime.settings().user.music_service or "").lower().strip()
    if svc in ("apple music", "apple_music", "applemusic") or (
        not explicit_hint and (runtime.settings().user.music_service or "").lower().strip() in ("apple music", "apple_music", "applemusic")
    ):
        res = apple_music_media_control(action)
        if res:
            return res
    res_b = browser_media_control(action)
    if res_b:
        return res_b
    vk = {"play_pause": 0xB3, "play": 0xB3, "pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}[action]
    winapi.tap(vk)
    return {
        "play_pause": "Okay.", "play": "Playing.", "pause": "Paused.",
        "next": "Next track.", "previous": "Previous track.", "stop": "Stopped.",
    }[action]

@tool(core=True)
def apple_music_now_playing() -> str:
    """Get the current song title, artist and playback state directly from Apple Music.

    Use this tool for what is playing, what song is this, current track, now playing,
    or what am I listening to when the user uses Apple Music. No screenshot needed.
    """
    from .apple_music_now_playing import now_playing
    return now_playing()

@tool(core=True)
def apple_music_shuffle(playlist: str = "") -> str:
    """Enable shuffle in Apple Music. Use for any shuffle, random order, or shuffled playlist request.

    Args:
        playlist: exact library playlist name, or empty to enable shuffle for current Apple Music playback.
    """
    from .apple_music_playlists import dispatch, shuffle_current
    name = playlist.strip()
    return dispatch('shuffle: '+name) if name else shuffle_current()


