"""General compound-intent detection, clause splitting, and local verified execution helpers."""
from __future__ import annotations

import asyncio
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .. import context_engine, runtime
from ..textnum import digits

_WAKE_RE = re.compile(r"^(?:(?:hey|ok|okay|hi|yo)\s+)?jarvis\b[, ]*", re.I)

# Genuine second-intent openings (after optional linker words).
# Carefully avoids matching artist/song titles or noun pairs ("Simon and Garfunkel",
# "Florence and the Machine", "Rock and Roll", "Beauty and a Beat", "Now and Then").
_LINK_PREFIX = r"(?:(?:then|also|after\s+that|afterwards|please|just)\s+)*"
_SECOND_ACTION_RE = re.compile(
    r"^" + _LINK_PREFIX + r"(?:"
    r"tell\s+(?:me|us)\s+(?:what(?:'s|\s+is|\s+song|\s+track)|which|how|the\s+time)\b"
    r"|tell\s+the\s+time\b"
    r"|what(?:'s|\s+is)\s+(?:currently\s+)?playing\b"
    r"|what\s+(?:song|track)\s+is\s+(?:this|playing|on)\b"
    r"|which\s+(?:song|track)\s+is\s+(?:this|playing)\b"
    r"|what\s+am\s+i\s+listening\s+to\b"
    r"|now\s+playing\b"
    r"|kaunsa\s+gaana(?:\s+chal\s+raha\s+hai)?\b"
    r"|abhi\s+kya\s+chal\s+raha\s+hai\b"
    r"|what(?:'s|\s+is)\s+(?:the\s+time|today'?s?\s+date|my\s+battery|the\s+battery|the\s+weather|on\s+my\s+.+?\s+list)\b"
    r"|how\s+(?:much\s+(?:time\s+is\s+left|battery|have\s+i\s+studied)|long\s+is\s+left)\b"
    r"|check\s+(?:the\s+|my\s+)?(?:timer|timers|alarm|alarms|reminder|reminders|battery|weather|status|system|apple\s+music|music|playback|what'?s\s+playing|.+?\s+list)\b"
    r"|read\s+(?:the\s+|my\s+|out\s+)?(?:list|.+?\s+list|notifications|briefing|notes|memories)\b"
    r"|show\s+(?:me\s+)?(?:the\s+|my\s+)?(?:diagnostics|api|memories|memory|settings|study|briefing|calendar|desktop|cortex|playlists?|weather|battery)\b"
    r"|open\s+(?:up\s+)?[a-z0-9\"']"
    r"|launch\s+[a-z0-9\"']"
    r"|(?:close|quit|exit|kill|terminate|focus|minimi[sz]e|maximi[sz]e|restore)\s+(?:the\s+|my\s+|this\b|all\b|[a-z0-9])"
    r"|switch\s+(?:to|back\s+to)\s+[a-z0-9]"
    r"|go\s+(?:back|to\s+[a-z0-9])"
    r"|search\s+(?:for\s+|youtube|google|apple\s+music|[a-z0-9]+\s+for\b)"
    r"|find\s+(?:the|a|an|my|out|videos?|songs?|lectures?)\b"
    r"|play\s+(?!and\s+shuffle\b)[a-z0-9\"']"
    r"|shuffle(?:\s+(?:my|the|all|current)\b|\s*$)"
    r"|pause(?:\s+(?:the\s+|my\s+)?(?:music|song|track|video|playback|it|this|timer|session)|\s*$)"
    r"|resume(?:\s+(?:the\s+|my\s+)?(?:music|song|track|video|playback|it|timer|session)|\s*$)"
    r"|unpause\b|skip\s+(?:this|it|the\s+(?:song|track|video)|to\b)|\bnext\s+(?:song|track|video|one|result)\b|previous\s+(?:song|track|video|one)\b"
    r"|mute(?:\s+(?:the\s+|my\s+)?(?:sound|volume|audio|mic|microphone|laptop|computer|speakers?|it)|\s*$)"
    r"|unmute(?:\s+(?:the\s+|my\s+)?(?:sound|volume|audio|mic|microphone|laptop|computer|speakers?|it)|\s*$)"
    r"|set\s+(?:a|an|the|my)\s+|start\s+(?:a|an|the|my|studying)\s+|cancel\s+(?:the|my|all)\s+|stop\s+(?:the|my|talking|music|playback|timer|alarm)\b"
    r"|(?:turn|bring|crank)\s+(?:the\s+|it\s+)?(?:volume|sound|brightness|up|down|off|on)\b"
    r"|(?:lower|raise|increase|decrease|adjust|reduce)\s+(?:the\s+|my\s+|it\s+)?(?:volume|sound|brightness|music)"
    r"|volume\s+(?:up|down|to|\d+|max)|(?:make\s+it\s+)?(?:louder|quieter|softer|brighter|dimmer|darker)\b"
    r"|brightness\s+(?:\d+|up|down|to)\b"
    r"|remind\s+me\s+|lock\s+(?:the|my)\b|(?:take|grab)\s+(?:a\s+)?screenshot\b"
    r"|type\s+|write\s+|draw\s+|click\s+|scroll\s+|press\s+"
    r"|explain\s+|summari[sz]e\s+|calculate\s+|answer\s+|remember\s+(?:that\s+)?|forget\s+|select\s+|choose\s+"
    r"|(?:study|night)\s+lighting\b"
    r"|(?:start|stop|enable|disable|turn\s+on|turn\s+off)\s+music\s+sync\b"
    r"|music\s+sync\s+(?:band|off|on|chalu)\s+(?:kar\s*do|karo)\b"
    r"|(?:start|begin|take|set)?\s*(?:a\s+|an\s+)?\d+[-\s]+(?:minute|min|hour|hr)s?\s+(?:[a-z]+\s+)?(?:study\s+)?(?:session|break)\b"
    r"|(?:cancel|stop|end)\s+(?:the\s+|my\s+)?study\s+session\b"
    r"|(?:the\s+|my\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)\b.*?(?:\bon\b|\boff\b|\bchalu\b|\bband\b|\bbund\b|\bpercent\b|%|\bkar\b)"
    r"|(?:kholo|chalao|roko|band\s+karo)\b"
    r")",
    re.I,
)

# Standalone verb commands that need no object to be a valid left-hand clause before "and".
_STANDALONE_LEFT_VERBS = frozenset({
    "pause", "resume", "unpause", "mute", "unmute", "skip", "next", "previous",
    "lock", "stop", "copy", "paste", "undo", "clear", "refresh", "reload",
    "louder", "quieter", "softer", "brighter", "dimmer", "darker", "screenshot",
})

# Single-intent phrases containing "and" that must remain intact.
_SINGLE_IDIOM_RE = (
    re.compile(r"^(?:please )?(?:stop|pause) (?:it|ypt|my session|the timer)[, ]+and (?:then )?(?:set|take|start) (?:a )?(?:break for [a-z0-9]+[- ](?:minutes?|mins?|seconds?|secs?)|[a-z0-9]+[- ](?:minutes?|mins?|seconds?|secs?) break)(?: please)?$", re.I),
    re.compile(r"^(?:add|put|remove|delete|take|tick off|cross off)\s+.+?\s+(?:to|on|onto|from|off)\s+(?:my\s+|the\s+)?(?:(?!\band\b)[a-z-])+(?:\s+(?:(?!\band\b)[a-z-])+){0,2}\s+list$", re.I),
    re.compile(r"^press\s+(?:the\s+)?(?:(?!\bthen\b)[a-z0-9 +])+$", re.I),
    re.compile(r"^(?:play\s+and\s+shuffle|shuffle\s+and\s+play)\s+(?:(?!\band\s+(?:tell|what|open|set|pause|check|mute)\b).)+$", re.I),
    re.compile(r"^(?:play|shuffle|start)\s+(?:(?!\band\s+(?:tell|what|open|set|pause|check|mute)\b).)+?\s+and\s+shuffle(?:\s+it)?$", re.I),
    re.compile(r"^(?:close|quit)\s+(?:this|the\s+current|active)(?:\s+window|\s+app)?\s+and\s+(?:open|switch\s+to|go\s+back\s+to|reopen)\s+(?:the\s+)?(?:previous|last)(?:\s+(?:one|1|app|application|window))?$", re.I),
    re.compile(r"^open\s+apple\s+music\s+and\s+resume\s+the\s+last\s+song$", re.I),
)

NOW_PLAYING_RE = re.compile(
    r"^(?:"
    r"(?:tell\s+me\s+)?what(?:'s|\s+is)(?:\s+currently)?\s+playing"
    r"|tell\s+me\s+(?:the\s+)?(?:current|playing)\s+(?:song|track)"
    r"|(?:what|which)\s+(?:song|track)\s+is\s+(?:this|playing|on)"
    r"|what\s+am\s+i\s+listening\s+to"
    r"|(?:check|show(?:\s+me)?|read)\s+(?:what(?:'s|\s+is)\s+playing|now\s+playing|the\s+current\s+(?:song|track))"
    r"|now\s+playing"
    r"|kaunsa\s+gaana(?:\s+chal\s+raha\s+hai)?"
    r"|abhi\s+kya\s+chal\s+raha\s+hai"
    r")(?:\s+(?:right\s+)?now)?(?:\s+(?:on|in)\s+(?:apple\s+music|youtube|spotify))?$",
    re.I,
)


def _strip_quotes_mask(s: str) -> list[bool]:
    """Return per-character boolean mask: True if index is inside single or double quotes."""
    masked = [False] * len(s)
    quote_char = ""
    for i, ch in enumerate(s):
        if ch in ('"', "'", "“", "”"):
            cur = '"' if ch in ('"', "“", "”") else "'"
            # Ignore apostrophes inside contractions/possessives ("what's", "karan's")
            if ch == "'" and i > 0 and s[i - 1].isalpha():
                continue
            if not quote_char:
                quote_char = cur
                masked[i] = True
                continue
            elif quote_char == cur:
                masked[i] = True
                quote_char = ""
                continue
        if quote_char:
            masked[i] = True
    return masked


def _clean_edge(s: str) -> str:
    s = " ".join((s or "").strip(" \t\r\n.,;!?").split())
    s = re.sub(r"^(?:and\s+)?(?:then|also|after\s+that|afterwards)\s+", "", s, flags=re.I)
    return s.strip(" ,.")


def _left_is_complete(left: str) -> bool:
    lw = _WAKE_RE.sub("", left.strip()).strip().casefold()
    words = lw.split()
    if not words:
        return False
    if len(words) == 1:
        return words[0] in _STANDALONE_LEFT_VERBS
    # Avoid breaking bare two-word auxiliary/verb chains like "please play" / "open up"
    if lw in ("please play", "can you play", "could you play", "go ahead", "start playing", "open up", "fire up", "switch to", "go back", "go to"):
        return False
    # Never split mid-clause inside "search for X" or "tell me what's"
    if words[-1] in ("for", "to", "on", "in", "by", "from", "with", "called", "named"):
        return False
    return True


def split_compound_clauses(raw: str, max_clauses: int = 4) -> list[str]:
    """Split multi-intent requests cleanly while preserving titles/lists containing 'and'."""
    text = " ".join((raw or "").strip().split())
    if not text:
        return []
    body = _WAKE_RE.sub("", text).strip(" .!?")
    if not body:
        return []

    for pat in _SINGLE_IDIOM_RE:
        if pat.fullmatch(body):
            return [text]

    clauses: list[str] = []
    cur = body
    for _ in range(max_clauses - 1):
        masked = _strip_quotes_mask(cur)
        split_at: tuple[int, int] | None = None

        # Prefer explicit strong sequential linkers before bare " and "
        for sep_pat in (
            r"\s*;\s+",
            r"\s*,\s*then\s+",
            r"\s+\band\s+then\s+",
            r"\s+\band\s+",
        ):
            for m in re.finditer(sep_pat, cur, re.I):
                s_idx, e_idx = m.start(), m.end()
                if masked[s_idx] or masked[min(e_idx, len(masked) - 1)]:
                    continue
                left = cur[:s_idx].strip(" ,.")
                right = cur[e_idx:].strip(" ,.")
                if not left or not right:
                    continue
                if not _left_is_complete(left):
                    continue
                if not _SECOND_ACTION_RE.match(right):
                    continue
                split_at = (s_idx, e_idx)
                break
            if split_at is not None:
                break

        if split_at is None:
            break
        left_c = _clean_edge(cur[:split_at[0]])
        right_c = _clean_edge(cur[split_at[1]:])
        if not left_c or not right_c:
            break
        clauses.append(left_c)
        cur = right_c

    clauses.append(_clean_edge(cur))
    if len(clauses) <= 1:
        return [text]
    return [c for c in clauses if c]


def is_compound_command(raw: str) -> bool:
    return len(split_compound_clauses(raw)) >= 2


def is_now_playing_query(clause: str) -> bool:
    t = digits(_clean_edge(_WAKE_RE.sub("", clause or "").lower()))
    t = re.sub(r"^(?:please |can you |could you |would you |just )+", "", t).strip(" ?.")
    return bool(NOW_PLAYING_RE.fullmatch(t))


def is_failure_reply(reply: str | None) -> bool:
    low = (reply or "").strip().lower()
    if not low:
        return True
    if low.startswith(("stopped apple music", "stopped the ", "stopped your ", "timer stopped")):
        return False
    return any(p in low for p in (
        "could not ", "couldn't ", "unable to", "not found", "did not verify",
        "did not confirm", "did not type", "did not click", "did not move", "did not drag",
        "no unique ", "cancelled", "canceled", "disabled", "emergency stop",
        "navigation stopped", "stopped at the configured", "stopped before", "stopped repeating",
        "failed", "permission", "kept apple music", "not reachable",
        "not_found", "deferred", "unverified", "error:",
    ))


def _browser_now_playing(prefer_hint: str = "") -> str | None:
    """Read active browser media title/state (YouTube/web) via Windows SMTC without touching Apple Music."""
    browser_ids = ("chrome", "msedge", "edge", "brave", "firefox", "opera")

    async def _read():
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        mgr = await Manager.request_async()
        for s in mgr.get_sessions():
            src = re.sub(r"[^a-z0-9]", "", (s.source_app_user_model_id or "").lower())
            if not any(b in src for b in browser_ids):
                continue
            if prefer_hint in ("chrome", "edge", "msedge", "brave", "firefox") and prefer_hint not in src:
                continue
            props = await s.try_get_media_properties_async()
            info = s.get_playback_info()
            st = info.playback_status if info else None
            playing = getattr(st, "name", "").upper() == "PLAYING" or getattr(st, "value", st) == 4
            title = (props.title if props and props.title else "").strip()
            artist = (props.artist if props and props.artist else "").strip()
            if playing and title:
                return f"Playing in browser: {title}" + (f" by {artist}." if artist else ".")
        return None

    def _run():
        return asyncio.run(asyncio.wait_for(_read(), timeout=2.5))

    try:
        try:
            asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(_run).result()
        except RuntimeError:
            return _run()
    except Exception:
        return None


def query_now_playing(
    prefer_service: str = "",
    media_mod=None,
    wait_s: float = 0.0,
    cancelled: Callable[[], bool] | None = None,
) -> str:
    """Retrieve live verified media track & artist using existing Windows SMTC integrations."""
    if media_mod is None:
        from ..tools import media as media_mod  # noqa: F811

    pref = (prefer_service or "").lower().strip()
    if not pref:
        try:
            svc_default = (runtime.settings().user.music_service or "apple music").lower().strip()
            route = context_engine.CTX.resolve_app_route("now playing", default_music_service=svc_default)
            pref = (route.target_app or route.snapshot_app or svc_default).lower().strip()
        except Exception:
            pref = "apple music"

    if pref in ("youtube", "chrome", "edge", "msedge", "brave", "firefox"):
        b_ans = _browser_now_playing(pref)
        if b_ans:
            return b_ans
        return "No active browser media session was reported."

    def _apple_read() -> str:
        fn = getattr(media_mod, "apple_music_now_playing", None)
        if callable(fn):
            return str(fn() or "")
        from ..tools.apple_music_now_playing import now_playing
        return now_playing()

    ans = _apple_read()
    deadline = time.monotonic() + max(0.0, float(wait_s))
    while time.monotonic() < deadline and (
        "no unique apple music track" in ans.lower() or ans.lower().startswith("paused in apple music:")
    ):
        if cancelled is not None and cancelled():
            break
        time.sleep(0.4)
        ans = _apple_read()
    return ans


def merge_compound_replies(clauses: list[str], results: list[str]) -> str:
    """Merge multi-step replies cleanly while preserving verified playback/action details."""
    clean_parts = [str(r).strip() for r in results if str(r or "").strip()]
    if not clean_parts:
        return ""
    if len(clean_parts) == 1:
        return clean_parts[0]

    out: list[str] = []
    for idx, part in enumerate(clean_parts):
        if idx > 0 and idx < len(clauses) and is_now_playing_query(clauses[idx]):
            low_prev = out[-1].lower()
            low_cur = part.lower()
            if "clicked play on " in low_prev and "could not verify a new track" in low_prev:
                if low_cur.startswith("playing in ") and ":" in part:
                    # Step 1 started playback and Step 2 verified the live track right after
                    out[-1] = re.sub(r"\.\s*I could not verify a new track\.?$", ".", out[-1], flags=re.I)
                    out.append(part)
                    continue
                if "no unique apple music track" in low_cur or low_cur.startswith("paused in "):
                    out[-1] = re.sub(r"Clicked Play on ", "Attempted to play ", out[-1])
                    out.append(part)
                    continue
            # Avoid repeating the exact same "Now playing <song> by <artist>" twice
            m_cur = re.search(r":\s*(.+?)\.?$", part)
            track_frag = m_cur.group(1).strip().lower() if m_cur else ""
            if track_frag and track_frag in low_prev:
                continue
        out.append(part)

    joined = " ".join(p if p.endswith((".", "!", "?")) else (p + ".") for p in out)
    return re.sub(r"\s{2,}", " ", joined).strip()

