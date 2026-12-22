"""Contextual Intelligence Engine & Priority Application Router.

Maintains unified session objectives, active/previous application state, recent
searches, visible results context, and resolves follow-up references without
over-eager keyword routing to unrelated applications (such as Apple Music).
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from . import memory_store, winapi
from .screen_context import AWARENESS, ScreenSnapshot, extract_browser_tab, infer_app_name

EXPLICIT_SERVICE_RE = re.compile(
    r"\b(?:on|in|from|using|with|pe|par|mein|me)\s+(?P<svc>youtube|apple\s*music|spotify|chrome|edge|brave|firefox|"
    r"file\s*explorer|explorer|notepad|vs\s*code|vscode|settings|word|excel|powerpoint|bilibili|local)\b",
    re.I,
)

REFERENTIAL_RE = re.compile(
    r"\b(?:"
    r"(?:the\s+)?(?:first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|sixth|6th|last|top|bottom|next|previous|"
    r"pehla|pahla|dusra|doosra|dusri|doosri|teesra|tisra|teesri|chautha|chauthi|panchwa|panchva|agla|pichla)\s+"
    r"(?:one|result|video|lecture|link|folder|file|item|option|tab|song|track|playlist|album|card|wala|wali)|"
    r"(?:one|the\s+one)\s+(?:below|under|above|after|before)\s+(?:it|that|this)|"
    r"(?:click|open|select|choose|play|close|kholo|chalao)\s+(?:that|this|isko|usko)(?:\s+(?:one|wala))?|"
    r"(?:go\s+back|scroll\s+(?:down|up|left|right)|continue\s+from\s+where\s+we\s+left\s+off)"
    r")\b",
    re.I,
)

ORDINAL_ONLY_PLAY_OPEN_RE = re.compile(
    r"^(?:play|open|select|choose|click|kholo|chalao)\s+(?:the\s+)?"
    r"(?:1st|first|2nd|second|3rd|third|4th|fourth|5th|fifth|last|top|bottom|that|this|next|previous|"
    r"pehla|pahla|dusra|doosra|teesra|tisra|chautha|agla|pichla)"
    r"(?:\s+(?:one|result|video|lecture|link|folder|file|item|option|wala|wali))?$",
    re.I,
)

BY_CREATOR_RE = re.compile(
    r"^(?:play|open|watch|choose|select)\s+(?:the\s+)?(?:video|lecture|song|file|one|result)\s+(?:by|from|titled|called|named)\s+.+",
    re.I,
)


@dataclass
class AppRouteDecision:
    target_app: str         # e.g. "youtube", "explorer", "apple music", "screen_context", ""
    route_kind: str         # "explicit" | "objective" | "active_screen" | "recent_action" | "history" | "default_pref" | "brain"
    is_referential: bool
    reason: str
    snapshot_app: str = ""
    hwnd: int = 0


class SessionContextEngine:
    """Thread-safe structured contextual intelligence manager."""

    def __init__(self):
        self._lock = threading.RLock()
        self.current_objective: str = ""
        self.active_app: str = ""
        self.active_hwnd: int = 0
        self.active_title: str = ""
        self.active_url: str = ""
        self.app_stack: list[dict[str, Any]] = []
        self.recent_commands: deque[str] = deque(maxlen=12)
        self.recent_actions: deque[str] = deque(maxlen=12)
        self.last_search: dict[str, Any] = {}
        self.pending_objectives: list[dict[str, Any]] = []
        self.last_successful_action: str = ""
        self.updated_at: float = 0.0

    def reset(self) -> None:
        with self._lock:
            self.current_objective = ""
            self.active_app = ""
            self.active_hwnd = 0
            self.active_title = ""
            self.active_url = ""
            self.app_stack.clear()
            self.recent_commands.clear()
            self.recent_actions.clear()
            self.last_search = {}
            self.pending_objectives.clear()
            self.last_successful_action = ""
            self.updated_at = time.time()

    def observe_foreground(self, snap: ScreenSnapshot | None = None) -> None:
        """Synchronize active window/app stack from live foreground or ScreenSnapshot."""
        now = time.time()
        if snap is not None:
            app = snap.app_name
            hwnd = snap.hwnd
            title = snap.window_title
            url = snap.browser_url
        else:
            fg = winapi.foreground_window()
            if not fg or not getattr(fg, "hwnd", 0) or winapi.is_jarvis_window(fg) or winapi.is_shell_window(fg):
                return
            hwnd = int(fg.hwnd)
            title = str(getattr(fg, "title", "") or "")
            url = ""
            app = infer_app_name(getattr(fg, "process", ""), title, "")

        if not app or app == "jarvis":
            return
        with self._lock:
            self.active_app = app
            self.active_hwnd = hwnd
            self.active_title = title
            if url:
                self.active_url = url
            self.updated_at = now
            entry = {"app": app, "hwnd": hwnd, "title": title[:120], "url": url[:160], "ts": now}
            self.app_stack = [a for a in self.app_stack if a.get("hwnd") != hwnd and a.get("app") != app]
            self.app_stack.append(entry)
            self.app_stack = self.app_stack[-10:]

    def record_user_command(self, raw_text: str) -> None:
        t = (raw_text or "").strip()
        if not t:
            return
        with self._lock:
            self.recent_commands.append(t)
            low = t.lower()
            # Track explicit search/navigation objectives
            if m_exp := EXPLICIT_SERVICE_RE.search(low):
                svc = re.sub(r"\s+", " ", m_exp.group("svc").lower()).replace("applemusic", "apple music")
                if any(w in low for w in ("search", "find", "look up", "open", "watch", "show", "play", "browse")):
                    self.current_objective = t
                    if "search" in low or "find" in low or "lectures" in low or "videos" in low:
                        self.last_search = {"service": svc, "query": t, "ts": time.time()}
                    elif "youtube" in svc or svc in ("chrome", "edge", "explorer"):
                        self.last_search = {"service": svc, "query": t, "ts": time.time()}
            elif "search" in low or "open " in low:
                self.current_objective = t
            self.updated_at = time.time()

    def record_action(self, action_name: str, summary: str, target_app: str = "", success: bool = True) -> None:
        with self._lock:
            line = f"{action_name}: {summary[:100]}"
            self.recent_actions.append(line)
            if success:
                self.last_successful_action = line
            if target_app:
                self.active_app = target_app
                memory_store.STORE.record_app(target_app, self.active_title)
            self.updated_at = time.time()

    def previous_app(self, exclude_app: str = "") -> dict[str, Any] | None:
        ex = (exclude_app or self.active_app or "").lower().strip()
        with self._lock:
            for item in reversed(self.app_stack):
                if item.get("app", "").lower() != ex:
                    return item
        m_prev = memory_store.STORE.last_app(exclude=ex)
        if m_prev:
            return {"app": m_prev.get("name", ""), "title": m_prev.get("window", "")}
        return None

    @staticmethod
    def is_referential_command(raw_text: str) -> bool:
        t = (raw_text or "").strip()
        if not t:
            return False
        if ORDINAL_ONLY_PLAY_OPEN_RE.fullmatch(t):
            return True
        if REFERENTIAL_RE.search(t):
            return True
        if BY_CREATOR_RE.match(t):
            return True
        return False

    def resolve_app_route(self, raw_text: str, default_music_service: str = "apple music",
                          snapshot: ScreenSnapshot | None = None) -> AppRouteDecision:
        """Determine intended target application using strict 6-tier priority."""
        t = (raw_text or "").strip()
        low = t.lower()
        is_ref = self.is_referential_command(t)
        snap = snapshot or AWARENESS.latest()
        snap_app = snap.app_name if snap else ""
        snap_hwnd = snap.hwnd if snap else 0

        # 1. Explicit application/service mentioned by the user
        if m_exp := EXPLICIT_SERVICE_RE.search(low):
            svc = re.sub(r"\s+", " ", m_exp.group("svc").lower()).replace("applemusic", "apple music")
            if svc == "vs code":
                svc = "vscode"
            if svc == "file explorer":
                svc = "explorer"
            return AppRouteDecision(svc, "explicit", is_ref, f"Explicit app '{svc}' mentioned by user.", snap_app, snap_hwnd)

        # Standalone explicit app mention like "open YouTube" or "on YouTube"
        for app_kw in ("youtube", "apple music", "spotify", "file explorer", "chrome", "edge", "notepad", "vs code", "settings"):
            if re.search(rf"\b{re.escape(app_kw)}\b", low):
                norm = {"file explorer": "explorer", "vs code": "vscode"}.get(app_kw, app_kw)
                return AppRouteDecision(norm, "explicit", is_ref, f"User named '{norm}'.", snap_app, snap_hwnd)

        with self._lock:
            obj_service = self.last_search.get("service", "") if (time.time() - self.last_search.get("ts", 0) < 600) else ""
            ctx_app = self.active_app
            last_act = self.last_successful_action.lower()

        # Check live foreground if snapshot wasn't passed
        fg_app = snap_app
        fg_hwnd = snap_hwnd
        if not fg_app:
            fg = winapi.foreground_window()
            if fg and getattr(fg, "hwnd", 0) and not winapi.is_jarvis_window(fg) and not winapi.is_shell_window(fg):
                fg_app = infer_app_name(getattr(fg, "process", ""), getattr(fg, "title", ""), "")
                fg_hwnd = int(fg.hwnd)

        # 2. Current conversational objective & search context
        if is_ref:
            if obj_service and (not fg_app or fg_app in ("chrome", "edge", "brave", "firefox", obj_service)):
                return AppRouteDecision(
                    obj_service, "objective", True,
                    f"Referential follow-up resolved to current objective '{obj_service}'.",
                    fg_app or obj_service, fg_hwnd,
                )
            # 3. Active application & visible screen content
            if fg_app:
                return AppRouteDecision(
                    fg_app, "active_screen", True,
                    f"Referential follow-up resolved against active screen '{fg_app}'.",
                    fg_app, fg_hwnd,
                )
            # 4. Recent actions / context app
            if ctx_app:
                return AppRouteDecision(
                    ctx_app, "recent_action", True,
                    f"Referential follow-up routed to recent active app '{ctx_app}'.",
                    ctx_app, fg_hwnd,
                )

        # For media transport ("next", "previous") without an explicit target:
        # check active screen before blindly firing global/Apple Music media keys!
        if re.fullmatch(r"(?:play\s+)?(?:the\s+)?(?:next|previous|last)\s*(?:song|track|video|one)?", low):
            if fg_app in ("apple music", "spotify", "vlc"):
                return AppRouteDecision(fg_app, "active_screen", True, f"Media player '{fg_app}' is active.", fg_app, fg_hwnd)
            if obj_service in ("youtube", "explorer", "chrome", "edge") or fg_app in ("youtube", "explorer", "chrome", "edge"):
                tgt_a = fg_app or obj_service
                return AppRouteDecision(tgt_a, "active_screen", True, f"Active screen '{tgt_a}' holds navigable items.", tgt_a, fg_hwnd)

        # 5. Relevant application history
        if is_ref:
            prev_mem = memory_store.STORE.last_app()
            if prev_mem and prev_mem.get("name"):
                return AppRouteDecision(prev_mem["name"], "history", True, "Resolved via persisted app history.", fg_app, fg_hwnd)

        # 6. Default application preferences ONLY for non-referential explicit play requests
        if low.startswith("play ") and not is_ref:
            return AppRouteDecision(
                default_music_service or "apple music", "default_pref", False,
                "Non-referential music request using user default music_service.",
                fg_app, fg_hwnd,
            )

        target = fg_app or obj_service or ctx_app or ""
        kind = "active_screen" if fg_app else ("objective" if obj_service else "brain")
        return AppRouteDecision(target, kind, is_ref, "General contextual routing.", fg_app, fg_hwnd)

    def prompt_summary(self, max_chars: int = 750) -> str:
        with self._lock:
            parts = []
            if self.current_objective:
                parts.append(f"objective={self.current_objective[:90]}")
            if self.active_app:
                title_part = f" ({self.active_title[:60]})" if self.active_title else ""
                parts.append(f"active_app={self.active_app}{title_part}")
            if self.active_url:
                parts.append(f"active_url={self.active_url[:100]}")
            if self.last_search.get("service"):
                parts.append(f"recent_search={self.last_search['service']}: {self.last_search.get('query', '')[:60]}")
            if self.app_stack:
                stack_names = [a["app"] for a in self.app_stack[-4:]]
                parts.append(f"app_history={' -> '.join(stack_names)}")
            if self.last_successful_action:
                parts.append(f"last_success={self.last_successful_action[:90]}")
            snap = AWARENESS.latest()
            if snap and snap.organic_items:
                preview = ", ".join(f"#{e.list_position}:{e.text[:32]}" for e in snap.organic_items[:4])
                parts.append(f"visible_results=[{preview}]")
            return "; ".join(parts)[:max_chars]


CTX = SessionContextEngine()

