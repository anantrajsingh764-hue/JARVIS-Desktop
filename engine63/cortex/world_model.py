"""Dynamic World Model for JARVIS 6.1.1 CORTEX.

Synthesizes structured environmental state from perception observations, tracks
observed vs inferred activity explicitly, resolves conflicting inputs by freshness
and source reliability, and expires stale inferences automatically.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .event_bus import CognitiveEventBus

log = logging.getLogger("cortex.world")

SOURCE_RELIABILITY = {
    "user_explicit": 1.0,
    "verified_tool": 0.96,
    "smtc.media_session": 0.95,
    "tools.study": 0.95,
    "winapi.foreground": 0.92,
    "screen.uia": 0.90,
    "screen.ocr": 0.72,
    "heuristic": 0.55,
}


class DynamicWorldModel:
    """Thread-safe synthesized representation of JARVIS's current desktop/task state."""

    def __init__(self, bus: CognitiveEventBus):
        self.bus = bus
        self._lock = threading.RLock()
        self._slots: dict[str, dict[str, Any]] = {}
        self._activity: dict[str, Any] = {
            "type": "idle",
            "subject": "",
            "topic": "",
            "confidence": 0.0,
            "classification": "unknown",
            "source": "init",
            "timestamp": time.time(),
            "expires_at": time.time() + 60.0,
        }
        self._recent_apps: list[dict[str, Any]] = []
        self._conversation: dict[str, Any] = {
            "active_topic": "",
            "referenced_application": "",
            "last_search_query": "",
            "last_search_results": [],
            "last_command": "",
            "updated_at": 0.0,
        }
        self._media: dict[str, Any] = {
            "application": "Apple Music",
            "title": "",
            "artist": "",
            "state": "idle",
            "updated_at": 0.0,
        }
        self._study: dict[str, Any] = {
            "session_active": False,
            "subject": "",
            "topic": "",
            "today_minutes": 0,
            "daily_goal_minutes": 360,
            "updated_at": 0.0,
        }
        self._system: dict[str, Any] = {
            "backend_healthy": True,
            "network_available": True,
            "provider_available": False,
            "active_provider": "offline",
            "updated_at": 0.0,
        }
        self._wire_bus()

    def _wire_bus(self) -> None:
        self.bus.subscribe(self._on_event)

    def _on_event(self, ev) -> None:
        if ev.kind == "perception.foreground":
            self._ingest_foreground(ev.payload, ev.source, ev.confidence, ev.timestamp)
        elif ev.kind == "perception.media":
            self._ingest_media(ev.payload, ev.source, ev.confidence, ev.timestamp)
        elif ev.kind == "perception.study":
            self._ingest_study(ev.payload, ev.source, ev.confidence, ev.timestamp)
        elif ev.kind == "perception.system":
            self._ingest_system(ev.payload, ev.source, ev.confidence, ev.timestamp)

    def update_slot(
        self,
        key: str,
        value: Any,
        source: str,
        confidence: float = 0.85,
        ttl_s: float = 120.0,
        classification: str = "observation",
    ) -> bool:
        """Update a dot-path slot using reliability + freshness conflict resolution."""
        now = time.time()
        rel = SOURCE_RELIABILITY.get(source, 0.75) * max(0.0, min(1.0, float(confidence)))
        with self._lock:
            cur = self._slots.get(key)
            if cur is not None:
                cur_fresh = now < float(cur.get("expires_at", 0.0))
                cur_rel = float(cur.get("score", 0.0))
                # Reject stale/low-reliability override when an equal/stronger fresh observation exists unless newer by > 2s
                if cur_fresh and rel + 0.08 < cur_rel and (now - float(cur.get("timestamp", 0.0))) < 5.0:
                    return False
            self._slots[key] = {
                "value": value,
                "source": source,
                "confidence": round(max(0.0, min(1.0, float(confidence))), 3),
                "score": round(rel, 3),
                "classification": classification,
                "timestamp": now,
                "expires_at": now + max(1.0, float(ttl_s)),
            }
            return True

    def get(self, key: str, default: Any = None) -> Any:
        now = time.time()
        with self._lock:
            slot = self._slots.get(key)
            if slot is not None and now <= float(slot.get("expires_at", 0.0)):
                return slot.get("value", default)
            # Direct structured fallback lookups
            if key == "system.network_available":
                return self._system.get("network_available", default)
            if key == "active_application":
                return (self._slots.get("active_application") or {}).get("value", default)
            return default

    def _ingest_foreground(self, p: dict[str, Any], source: str, conf: float, ts: float) -> None:
        if p.get("excluded"):
            self.update_slot("active_application", "private_window", source, 1.0, ttl_s=30.0, classification="observation")
            self.update_slot("active_title", "[Excluded]", source, 1.0, ttl_s=30.0, classification="observation")
            return
        app = str(p.get("app_name") or "").strip()
        title = str(p.get("window_title") or "").strip()
        hwnd = int(p.get("hwnd") or 0)
        if not app:
            return
        with self._lock:
            self.update_slot("active_application", app, source, conf, ttl_s=60.0, classification="observation")
            self.update_slot("active_title", title, source, conf, ttl_s=60.0, classification="observation")
            self.update_slot("active_hwnd", hwnd, source, conf, ttl_s=60.0, classification="observation")
            if not self._recent_apps or self._recent_apps[-1].get("app") != app:
                self._recent_apps.append({"app": app, "title": title[:100], "hwnd": hwnd, "ts": ts})
                self._recent_apps = self._recent_apps[-10:]
            self._infer_activity_locked()

    def _ingest_media(self, p: dict[str, Any], source: str, conf: float, ts: float) -> None:
        with self._lock:
            self._media = {
                "application": p.get("application", "Apple Music"),
                "title": p.get("title", ""),
                "artist": p.get("artist", ""),
                "state": p.get("state", "idle"),
                "shuffle": p.get("shuffle"),
                "source": source,
                "confidence": round(conf, 3),
                "updated_at": ts,
            }
            if p.get("state") == "playing":
                self._infer_activity_locked()

    def _ingest_study(self, p: dict[str, Any], source: str, conf: float, ts: float) -> None:
        with self._lock:
            self._study = {
                "session_active": bool(p.get("session_active")),
                "subject": p.get("subject", ""),
                "topic": p.get("topic", ""),
                "today_minutes": int(p.get("today_minutes", 0)),
                "daily_goal_minutes": int(p.get("daily_goal_minutes", 360)),
                "pending_count": int(p.get("pending_count", 0)),
                "remaining_s": int(p.get("remaining_s", 0)),
                "source": source,
                "confidence": round(conf, 3),
                "updated_at": ts,
            }
            self._infer_activity_locked()

    def _ingest_system(self, p: dict[str, Any], source: str, conf: float, ts: float) -> None:
        with self._lock:
            self._system = {
                "backend_healthy": bool(p.get("backend_healthy", True)),
                "network_available": bool(p.get("network_available", True)),
                "provider_available": bool(p.get("provider_available", False)),
                "active_provider": str(p.get("active_provider", "offline")),
                "source": source,
                "confidence": round(conf, 3),
                "updated_at": ts,
            }

    def update_conversation(
        self,
        command: str = "",
        topic: str = "",
        referenced_app: str = "",
        search_query: str = "",
        search_results: list[str] | None = None,
    ) -> None:
        with self._lock:
            now = time.time()
            if command:
                self._conversation["last_command"] = command[:200]
            if topic:
                self._conversation["active_topic"] = topic[:120]
            if referenced_app:
                self._conversation["referenced_application"] = referenced_app[:60]
            if search_query:
                self._conversation["last_search_query"] = search_query[:140]
            if search_results is not None:
                self._conversation["last_search_results"] = list(search_results[:10])
            self._conversation["updated_at"] = now
            self._infer_activity_locked()

    def _infer_activity_locked(self) -> None:
        """Infer user activity strictly tagged as observed vs inferred (never claiming unverified facts)."""
        now = time.time()
        fg_app = str((self._slots.get("active_application") or {}).get("value", "") or "")
        fg_title = str((self._slots.get("active_title") or {}).get("value", "") or "")
        low_title = fg_title.lower()

        if self._study.get("session_active"):
            sub = self._study.get("subject", "")
            top = self._study.get("topic", "")
            self._activity = {
                "type": "studying",
                "subject": sub,
                "topic": top,
                "confidence": 0.94,
                "classification": "observed",
                "source": "tools.study",
                "timestamp": now,
                "expires_at": now + 180.0,
            }
            return

        # Heuristic inference from window title (tagged 'inference', lower confidence)
        study_kw = {
            "Physics": ("physics", "electrostatics", "rotational", "mechanics", "optics", "kinematics", "thermodynamics"),
            "Chemistry": ("chemistry", "organic", "inorganic", "equilibrium", "electrochemistry", "bonding"),
            "Mathematics": ("maths", "mathematics", "calculus", "integration", "matrices", "probability", "vectors"),
        }
        for subj, kws in study_kw.items():
            matched = next((kw for kw in kws if kw in low_title), "")
            if matched or ("jee" in low_title and any(w in low_title for w in ("lecture", "one shot", "pyq", "mock"))):
                self._activity = {
                    "type": "studying",
                    "subject": subj if matched else "",
                    "topic": matched.title() if matched else fg_title[:48],
                    "confidence": 0.78 if matched else 0.65,
                    "classification": "inference",
                    "source": "heuristic",
                    "timestamp": now,
                    "expires_at": now + 90.0,
                }
                return

        if fg_app in ("vscode", "pycharm", "devenv"):
            self._activity = {
                "type": "coding",
                "subject": fg_app,
                "topic": fg_title[:60],
                "confidence": 0.80,
                "classification": "inference",
                "source": "heuristic",
                "timestamp": now,
                "expires_at": now + 90.0,
            }
        elif fg_app in ("youtube", "apple music", "spotify") or self._media.get("state") == "playing":
            self._activity = {
                "type": "media",
                "subject": self._media.get("application", fg_app),
                "topic": self._media.get("title") or fg_title[:60],
                "confidence": 0.85,
                "classification": "observation" if self._media.get("state") == "playing" else "inference",
                "source": self._media.get("source", "winapi.foreground"),
                "timestamp": now,
                "expires_at": now + 90.0,
            }
        elif fg_app:
            self._activity = {
                "type": "desktop_work",
                "subject": fg_app,
                "topic": fg_title[:60],
                "confidence": 0.75,
                "classification": "observation",
                "source": "winapi.foreground",
                "timestamp": now,
                "expires_at": now + 60.0,
            }

    def snapshot(self) -> dict[str, Any]:
        """Return complete structured world state with freshness annotations."""
        now = time.time()
        with self._lock:
            act = dict(self._activity)
            if now > float(act.get("expires_at", 0.0)):
                act = {
                    "type": "idle",
                    "subject": "",
                    "topic": "",
                    "confidence": 0.0,
                    "classification": "unknown",
                    "source": "expired",
                    "timestamp": now,
                    "expires_at": now + 30.0,
                }
            app_slot = self._slots.get("active_application") or {}
            title_slot = self._slots.get("active_title") or {}
            hwnd_slot = self._slots.get("active_hwnd") or {}
            app_ts = float(app_slot.get("timestamp", 0.0))
            return {
                "active_application": app_slot.get("value", ""),
                "active_title": title_slot.get("value", ""),
                "active_hwnd": int(hwnd_slot.get("value", 0) or 0),
                "active_source": app_slot.get("source", "unknown"),
                "active_confidence": float(app_slot.get("confidence", 0.0)),
                "freshness_s": round(max(0.0, now - app_ts), 1) if app_ts else -1.0,
                "current_activity": act,
                "conversation": dict(self._conversation),
                "media": dict(self._media),
                "study": dict(self._study),
                "system": dict(self._system),
                "recent_applications": list(self._recent_apps[-5:]),
            }

    def prompt_brief(self) -> str:
        snap = self.snapshot()
        parts = []
        if snap["active_application"]:
            parts.append(
                f"active_app={snap['active_application']} (conf={snap['active_confidence']:.2f}, age={snap['freshness_s']}s)"
            )
        act = snap["current_activity"]
        if act.get("type") and act["type"] != "idle":
            tag = "observed" if act.get("classification") == "observed" else "inferred"
            subj = f"{act.get('subject', '')} {act.get('topic', '')}".strip()
            parts.append(f"activity={act['type']}:{subj} [{tag}, conf={act['confidence']:.2f}]")
        conv = snap["conversation"]
        if conv.get("referenced_application"):
            parts.append(f"ref_app={conv['referenced_application']}")
        if conv.get("last_search_query"):
            parts.append(f"search_ctx='{conv['last_search_query']}'")
        if snap["media"].get("title"):
            parts.append(f"media={snap['media']['application']}:{snap['media']['state']} '{snap['media']['title']}'")
        if snap["study"].get("session_active"):
            parts.append(f"study_active={snap['study']['subject']}")
        return "; ".join(parts)

