"""Unified Event-Driven Perception Engine for JARVIS 6.1.1 CORTEX.

Collects environmental signals from foreground windows, running apps, media sessions,
conversation state, active tasks, study timer state, local time/date, system vitals,
network, and AI providers while enforcing privacy exclusions and staleness bounds.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

from .event_bus import CognitiveEventBus

log = logging.getLogger("cortex.perception")

DEFAULT_EXCLUDED_PROCESSES = frozenset({
    "keepass.exe",
    "keepassxc.exe",
    "1password.exe",
    "bitwarden.exe",
    "dashlane.exe",
    "lastpass.exe",
    "credentialuibroker.exe",
    "consent.exe",
})

SENSITIVE_TITLE_RE = re.compile(
    r"(?:inprivate|incognito|private browsing|password\s*manager|1password|bitwarden|keepass|"
    r"bank\s+login|netbanking|credit\s+card|one[- ]time\s+password|\botp\b|authenticator|"
    r"windows\s+security|\.env\s*-|api\s*keys?|credentials?\s*-)",
    re.I,
)


def is_sensitive_window(process: str = "", title: str = "", extra_exclusions: set[str] | frozenset[str] | None = None) -> bool:
    p = (process or "").lower().strip()
    t = (title or "").strip()
    if p and (p in DEFAULT_EXCLUDED_PROCESSES or (extra_exclusions and p in {x.lower().strip() for x in extra_exclusions})):
        return True
    if extra_exclusions:
        t_low = t.lower()
        for ex in extra_exclusions:
            e = ex.lower().strip().removesuffix(".exe")
            if e and (e == p.removesuffix(".exe") or (len(e) >= 3 and e in t_low)):
                return True
    if t and SENSITIVE_TITLE_RE.search(t):
        return True
    return False


class PerceptionEngine:
    """Collects validated, deduplicated observations without continuous screenshot polling."""

    def __init__(self, bus: CognitiveEventBus, interval_s: float = 2.0):
        self.bus = bus
        self.interval_s = max(0.5, min(30.0, float(interval_s)))
        self._lock = threading.RLock()
        self._excluded_apps: set[str] = set()
        self._last_fg_sig: tuple[int, str, str] | None = None
        self._last_media_sig: tuple[Any, ...] | None = None
        self._observations: dict[str, dict[str, Any]] = {}
        self._history: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._jarvis: Any = None
        self._security: Any = None

    def attach(self, jarvis: Any = None, security: Any = None) -> None:
        with self._lock:
            self._jarvis = jarvis
            self._security = security

    def set_excluded_apps(self, apps: list[str] | set[str]) -> None:
        with self._lock:
            self._excluded_apps = {str(a).strip().lower() for a in (apps or []) if str(a).strip()}

    def get_excluded_apps(self) -> list[str]:
        with self._lock:
            return sorted(self._excluded_apps)

    def is_window_excluded(self, process: str = "", title: str = "") -> bool:
        with self._lock:
            return is_sensitive_window(process, title, self._excluded_apps)

    def set_frequency(self, interval_s: float) -> None:
        with self._lock:
            self.interval_s = max(0.5, min(30.0, float(interval_s)))

    def record_observation(
        self,
        channel: str,
        data: dict[str, Any],
        source: str,
        confidence: float = 0.9,
        ttl_s: float = 60.0,
        dedup_window_s: float = 1.5,
    ) -> dict[str, Any]:
        now = time.time()
        obs = {
            "channel": channel,
            "data": dict(data),
            "source": source,
            "confidence": max(0.0, min(1.0, float(confidence))),
            "timestamp": now,
            "expires_at": now + max(1.0, float(ttl_s)),
            "classification": "observation",
        }
        with self._lock:
            self._observations[channel] = obs
            self._history.append({
                "channel": channel,
                "source": source,
                "summary": _summarize_obs(channel, data),
                "confidence": obs["confidence"],
                "timestamp": now,
            })
            if len(self._history) > 120:
                self._history = self._history[-120:]
        self.bus.publish(
            f"perception.{channel}",
            source=source,
            confidence=obs["confidence"],
            dedup_window_s=dedup_window_s,
            channel=channel,
            **data,
        )
        return obs

    def observe_foreground_once(self) -> dict[str, Any] | None:
        """Read current foreground window safely, skipping Jarvis and private/excluded windows."""
        if self._security and not self._security.has_permission("screen_inspection"):return None
        try:
            from .. import winapi, screen_context
            fg = winapi.foreground_window()
        except Exception:
            fg = None
        if not fg or not getattr(fg, "hwnd", 0):
            return None
        try:
            from .. import winapi, screen_context
            if winapi.is_jarvis_window(fg) or winapi.is_shell_window(fg):
                return None
            proc = str(getattr(fg, "process", "") or "")
            title = str(getattr(fg, "title", "") or "")
            hwnd = int(fg.hwnd)
        except Exception:
            return None

        with self._lock:
            excl = set(self._excluded_apps)
        if is_sensitive_window(proc, title, excl):
            sig = (hwnd, proc.lower(), "[excluded]")
            if self._last_fg_sig != sig:
                self._last_fg_sig = sig
                return self.record_observation(
                    "foreground",
                    {
                        "app_name": "private_window",
                        "process": proc,
                        "window_title": "[Excluded sensitive window]",
                        "hwnd": hwnd,
                        "excluded": True,
                    },
                    source="winapi.foreground",
                    confidence=1.0,
                    ttl_s=30.0,
                )
            return None

        app = screen_context.infer_app_name(proc, title, "")
        sig = (hwnd, app, title[:140])
        if self._last_fg_sig == sig:
            return None
        self._last_fg_sig = sig
        return self.record_observation(
            "foreground",
            {
                "app_name": app,
                "process": proc,
                "window_title": title[:180],
                "hwnd": hwnd,
                "excluded": False,
            },
            source="winapi.foreground",
            confidence=0.95,
            ttl_s=45.0,
        )

    def observe_media_state(
        self,
        app: str,
        title: str = "",
        artist: str = "",
        playing: bool = False,
        shuffle: bool | None = None,
    ) -> dict[str, Any] | None:
        state = "playing" if playing else ("paused" if title else "idle")
        sig = (app, title[:80], artist[:60], state, shuffle)
        if self._last_media_sig == sig:
            return None
        self._last_media_sig = sig
        return self.record_observation(
            "media",
            {
                "application": app or "Apple Music",
                "title": title[:120],
                "artist": artist[:80],
                "state": state,
                "playing": bool(playing),
                "shuffle": shuffle,
            },
            source="smtc.media_session",
            confidence=0.96,
            ttl_s=30.0,
        )

    def observe_runtime_snapshot(self, jarvis: Any = None) -> dict[str, Any]:
        """Collect structured low-cost local observations from Study, Providers, Network & System."""
        j = jarvis or self._jarvis
        now = time.time()
        out: dict[str, Any] = {}

        # Foreground (event-deduped)
        fg = self.observe_foreground_once()
        if fg:
            out["foreground"] = fg

        # Study status
        try:
            from ..tools import study
            st = study.snapshot()
            active = st.get("active_timer")
            study_payload = {
                "session_active": bool(active),
                "subject": (active or {}).get("subject", ""),
                "topic": (active or {}).get("topic", ""),
                "today_minutes": int(st.get("today_minutes", 0)),
                "daily_goal_minutes": int(st.get("daily_goal_minutes", 360)),
                "pending_count": len(st.get("pending_tasks", [])),
                "remaining_s": int(st.get("timer_remaining_seconds", 0)),
            }
            out["study"] = self.record_observation("study", study_payload, source="tools.study", confidence=1.0, ttl_s=30.0, dedup_window_s=4.0)
        except Exception:
            pass

        # System & provider health
        if j is not None:
            mon = getattr(j, "monitor", None)
            net_ok = True if mon is None or getattr(mon, "online", None) is None else bool(mon.online)
            brain = getattr(j, "brain", None)
            prov = "unknown"
            prov_ok = False
            if brain is not None:
                prov = str(getattr(brain, "provider", "") or "offline")
                prov_ok = prov != "offline"
            sys_payload = {
                "backend_healthy": True,
                "network_available": net_ok,
                "provider_available": prov_ok,
                "active_provider": prov,
                "observed_at": now,
            }
            out["system"] = self.record_observation("system", sys_payload, source="runtime.health", confidence=0.95, ttl_s=20.0, dedup_window_s=4.0)
        return out

    def inspect_screen_uia(self, query: str = "", force: bool = False) -> dict[str, Any]:
        """Permission-aware UI Automation inspection (falls back to snapshot metadata only)."""
        with self._lock:
            sec = self._security
            excl = set(self._excluded_apps)
        if sec is not None and not sec.has_permission("screen_inspection"):
            return {
                "ok": False,
                "permission_required": True,
                "error": "Screen inspection permission is currently disabled in Privacy Centre.",
                "elements": [],
            }
        try:
            from ..screen_context import AWARENESS
            snap = AWARENESS.capture_snapshot(force=force, allow_ocr=True, max_age=2.0)
            if is_sensitive_window(snap.process, snap.window_title, excl):
                return {
                    "ok": False,
                    "excluded": True,
                    "error": "Current window is excluded from screen inspection for privacy.",
                    "elements": [],
                }
            elements = [
                {
                    "index": el.index,
                    "name": el.name,
                    "kind": el.kind,
                    "rect": list(el.rect),
                    "confidence": el.confidence,
                    "is_result": el.is_result,
                }
                for el in snap.elements[:20]
            ]
            data = {
                "ok": True,
                "app_name": snap.app_name,
                "window_title": snap.window_title,
                "browser_url": snap.browser_url,
                "results_count": len(snap.result_items()),
                "elements_count": len(elements),
                "source": snap.source,
                "elements": elements,
                "timestamp": snap.captured_at,
            }
            self.record_observation(
                "screen",
                {
                    "app_name": snap.app_name,
                    "window_title": snap.window_title[:160],
                    "browser_url": snap.browser_url[:180],
                    "results_count": data["results_count"],
                    "elements_count": data["elements_count"],
                },
                source=f"screen.{snap.source}",
                confidence=0.92,
                ttl_s=15.0,
                dedup_window_s=0.5,
            )
            return data
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:180], "elements": []}

    def start_background(self, jarvis: Any = None) -> None:
        if jarvis is not None:
            self.attach(jarvis)
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="cortex-perception")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            try:
                self.observe_runtime_snapshot()
            except Exception:
                log.debug("perception loop error", exc_info=True)

    def get_latest(self, channel: str) -> dict[str, Any] | None:
        with self._lock:
            obs = self._observations.get(channel)
            if not obs:
                return None
            out = dict(obs)
            out["stale"] = time.time() > float(obs.get("expires_at", 0.0))
            return out

    def recent_history(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history[-max(1, int(limit)):])


def _summarize_obs(channel: str, data: dict[str, Any]) -> str:
    if channel == "foreground":
        return f"{data.get('app_name', '?')}: {str(data.get('window_title', ''))[:70]}"
    if channel == "media":
        return f"{data.get('application', 'Media')} ({data.get('state', 'idle')}): {data.get('title', '')[:50]}"
    if channel == "study":
        if data.get("session_active"):
            return f"Study active: {data.get('subject', '')} ({data.get('topic', '')})"
        return f"Study today: {data.get('today_minutes', 0)}/{data.get('daily_goal_minutes', 360)} min"
    if channel == "system":
        return f"Provider={data.get('active_provider', '?')} Net={data.get('network_available', '?')}"
    return str(data)[:80]

