"""Persistent structured contextual memory for JARVIS 5.2.3.

Stores facts, preferences, conversation summaries, recent apps, music history,
and ongoing/interrupted tasks locally under config.DATA with secret filtering,
relevance-based retrieval, and user inspection/deletion/disable controls.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from typing import Any

from . import config

STORE_FILE = "memory_store.json"
LEGACY_FACTS_FILE = "memory.json"

SENSITIVE_PATTERNS = (
    r"\b(?:sk-[a-zA-Z0-9_-]{12,}|AIza[0-9A-Za-z_-]{16,}|gsk_[0-9A-Za-z]{16,}|nvapi-[0-9A-Za-z_-]{12,}|ghp_[0-9A-Za-z]{16,}|cf_[a-zA-Z0-9_-]{16,})\b",
    r"\b(?:password|passcode|pin\s*(?:is|code)|otp|one[- ]time[- ]pass|cvv|cvc|ssn|social security|secret\s*key|api\s*key|auth(?:entication)?\s*code|bearer\s+token|private\s*key)\b",
    r"\b(?:\d[ -]?){13,19}\b",
)

STOP_WORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "to", "for", "of", "in", "on", "at",
    "and", "or", "but", "what", "when", "where", "who", "how", "i", "me", "my", "you",
    "your", "it", "this", "that", "we", "our", "can", "could", "would", "please", "jarvis",
    "do", "did", "have", "has", "had", "be", "with", "about", "from", "earlier", "before",
})


def is_sensitive_text(text: str) -> bool:
    s = text or ""
    return any(re.search(pat, s, re.I) for pat in SENSITIVE_PATTERNS)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{2,}", (text or "").lower())
    return {w for w in words if w not in STOP_WORDS}


def _today_str(ts: float | None = None) -> str:
    return dt.datetime.fromtimestamp(ts or time.time()).strftime("%Y-%m-%d")


class MemoryStore:
    """Thread-safe local memory manager backed by memory_store.json."""

    def __init__(self):
        self._lock = threading.RLock()

    @staticmethod
    def _default_data() -> dict[str, Any]:
        return {
            "enabled": True,
            "facts": [],
            "preferences": {},
            "conversations": [],
            "recent_apps": [],
            "music_history": [],
            "ongoing_tasks": [],
        }

    def _load(self) -> dict[str, Any]:
        data = config.load_json(STORE_FILE, None)
        if not isinstance(data, dict):
            data = self._default_data()
            legacy = config.load_json(LEGACY_FACTS_FILE, [])
            if isinstance(legacy, list):
                data["facts"] = [m for m in legacy if isinstance(m, dict) and m.get("fact")]
            config.save_json(STORE_FILE, data)
            return data
        base = self._default_data()
        base.update(data)
        # Merge any legacy facts added directly to memory.json.
        legacy = config.load_json(LEGACY_FACTS_FILE, [])
        if isinstance(legacy, list) and legacy:
            existing = {m.get("fact", "").lower() for m in base["facts"] if isinstance(m, dict)}
            merged = False
            for m in legacy:
                if isinstance(m, dict) and m.get("fact") and m["fact"].lower() not in existing:
                    if not is_sensitive_text(m["fact"]):
                        base["facts"].append(m)
                        existing.add(m["fact"].lower())
                        merged = True
            if merged:
                config.save_json(STORE_FILE, base)
        return base

    def _save(self, data: dict[str, Any], sync_legacy: bool = False) -> None:
        config.save_json(STORE_FILE, data)
        if sync_legacy:
            config.save_json(LEGACY_FACTS_FILE, data.get("facts", []))

    @property
    def enabled(self) -> bool:
        with self._lock:
            return bool(self._load().get("enabled", True))

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            data["enabled"] = bool(enabled)
            self._save(data)
            return self.summary()

    # --- Facts & preferences -----------------------------------------------

    def facts(self) -> list[str]:
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return []
            return [m["fact"] for m in data.get("facts", []) if isinstance(m, dict) and m.get("fact")]

    def add_fact(self, fact: str) -> tuple[bool, str]:
        clean = (fact or "").strip()
        if not clean:
            return False, "Nothing to remember."
        if is_sensitive_text(clean):
            return False, "I won't store sensitive credentials, API keys, passwords, auth codes, or payment details."
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return False, "Memory is currently disabled."
            items = data.setdefault("facts", [])
            if any(m.get("fact", "").lower() == clean.lower() for m in items):
                return False, "I already know that."
            items.append({"fact": clean, "added": dt.datetime.now().isoformat(timespec="minutes"), "ts": time.time()})
            data["facts"] = items[-250:]
            self._save(data, sync_legacy=True)
            return True, "I'll remember that."

    def forget_fact(self, about: str) -> int:
        q = (about or "").strip().lower()
        with self._lock:
            data = self._load()
            items = data.get("facts", [])
            if q in ("everything", "all"):
                keep = []
            else:
                keep = [m for m in items if q not in m.get("fact", "").lower()]
            removed = len(items) - len(keep)
            data["facts"] = keep
            if q in ("everything", "all"):
                data["preferences"] = {}
                data["conversations"] = []
                data["recent_apps"] = []
                data["music_history"] = []
                data["ongoing_tasks"] = []
            self._save(data, sync_legacy=True)
            return removed

    def set_preference(self, key: str, value: str) -> bool:
        k, v = (key or "").strip(), (value or "").strip()
        if not k or not v or is_sensitive_text(k) or is_sensitive_text(v):
            return False
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return False
            data.setdefault("preferences", {})[k] = v
            self._save(data)
            return True

    # --- Activity streams --------------------------------------------------

    def record_turn(self, user: str, reply: str, tools: list[str] | None = None) -> None:
        u, r = (user or "").strip(), (reply or "").strip()
        if not u or is_sensitive_text(u) or is_sensitive_text(r):
            return
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return
            convs = data.setdefault("conversations", [])
            convs.append({
                "ts": time.time(),
                "date": _today_str(),
                "user": u[:240],
                "reply": r[:240],
                "tools": list(tools or [])[:8],
            })
            data["conversations"] = convs[-80:]
            self._save(data)

    def record_app(self, app_name: str, window_title: str = "") -> None:
        name = (app_name or "").strip()
        win = (window_title or "").strip()
        if not name or is_sensitive_text(name) or is_sensitive_text(win):
            return
        if name.lower() in ("jarvis", "jarvis stark", "jarvis orb"):
            return
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return
            apps = [a for a in data.get("recent_apps", []) if a.get("name", "").lower() != name.lower()]
            apps.append({"name": name[:80], "window": win[:120], "ts": time.time(), "date": _today_str()})
            data["recent_apps"] = apps[-25:]
            self._save(data)

    def last_app(self, exclude: str = "") -> dict | None:
        ex = (exclude or "").strip().lower()
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return None
            for item in reversed(data.get("recent_apps", [])):
                if ex and item.get("name", "").lower() == ex:
                    continue
                return item
        return None

    def record_music(self, query: str, title: str = "", artist: str = "", service: str = "") -> None:
        q = (query or "").strip()
        t = (title or q).strip()
        a = (artist or "").strip()
        if not t and not q:
            return
        if is_sensitive_text(t) or is_sensitive_text(a):
            return
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return
            hist = data.setdefault("music_history", [])
            entry = {
                "query": q[:120],
                "title": t[:120],
                "artist": a[:80],
                "service": (service or "")[:40],
                "ts": time.time(),
                "date": _today_str(),
            }
            if hist and hist[-1].get("title", "").lower() == entry["title"].lower() and time.time() - hist[-1].get("ts", 0) < 30:
                hist[-1] = entry
            else:
                hist.append(entry)
            data["music_history"] = hist[-50:]
            self._save(data)

    def find_music(self, when_hint: str = "last") -> dict | None:
        hint = (when_hint or "last").lower()
        today = _today_str()
        yesterday = _today_str(time.time() - 86400)
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return None
            hist = data.get("music_history", [])
            if not hist:
                return None
            if "yesterday" in hint:
                for item in reversed(hist):
                    if item.get("date") == yesterday:
                        return item
            if "previous" in hint or "before" in hint:
                return hist[-2] if len(hist) >= 2 else hist[-1]
            # Prefer a non-today entry only if user asked about earlier days; otherwise most recent.
            if "today" not in hint and "earlier" in hint:
                for item in reversed(hist):
                    if item.get("date") == today:
                        return item
            return hist[-1]

    def record_task(self, goal: str, steps: list[str] | None = None, completed: list[str] | None = None, status: str = "in_progress") -> None:
        g = (goal or "").strip()
        if not g or is_sensitive_text(g):
            return
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return
            tasks = [t for t in data.get("ongoing_tasks", []) if t.get("goal", "").lower() != g.lower()]
            tasks.append({
                "goal": g[:200],
                "steps": list(steps or [])[:12],
                "completed": list(completed or [])[:12],
                "status": status,
                "ts": time.time(),
                "date": _today_str(),
            })
            data["ongoing_tasks"] = tasks[-15:]
            self._save(data)

    def last_incomplete_task(self) -> dict | None:
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return None
            for t in reversed(data.get("ongoing_tasks", [])):
                if t.get("status") in ("in_progress", "paused", "partial", "interrupted"):
                    return t
        return None

    # --- Relevance retrieval ----------------------------------------------

    def retrieve_context(self, query: str, limit: int = 8) -> dict[str, list[str]]:
        """Retrieve relevant persisted facts, recent conversations, apps, music, and tasks."""
        with self._lock:
            data = self._load()
            if not data.get("enabled", True):
                return {"facts": [], "memories": []}
            q_low = (query or "").lower()
            q_toks = _tokens(query)
            scored_facts: list[tuple[float, str]] = []
            now = time.time()
            for idx, m in enumerate(data.get("facts", [])):
                fact = m.get("fact", "")
                if not fact:
                    continue
                f_toks = _tokens(fact)
                overlap = len(q_toks & f_toks)
                recency = (idx + 1) / max(1, len(data.get("facts", [])))
                score = overlap * 3.0 + recency * 0.5
                scored_facts.append((score, fact))
            scored_facts.sort(key=lambda x: x[0], reverse=True)
            top_facts = [f for _, f in scored_facts[:limit]]

            ctx_lines: list[str] = []
            # Ongoing task cues
            if any(w in q_low for w in ("continue", "resume", "doing", "task", "earlier", "plan", "tomorrow", "remind", "yesterday")):
                for t in reversed(data.get("ongoing_tasks", [])[-3:]):
                    ctx_lines.append(f"task[{t.get('status')}]: {t.get('goal')}")
            # App cues
            if any(w in q_low for w in ("app", "application", "window", "earlier", "previous", "before", "switch", "back", "open")):
                apps = data.get("recent_apps", [])[-3:]
                if apps:
                    ctx_lines.append("persisted apps: " + ", ".join(a["name"] for a in reversed(apps)))
            # Music cues
            if any(w in q_low for w in ("song", "music", "track", "play", "yesterday", "earlier", "previous", "last", "artist", "playlist")):
                mh = data.get("music_history", [])[-4:]
                if mh:
                    ctx_lines.append("persisted music: " + " | ".join(
                        f"{m.get('title') or m.get('query')} ({m.get('date')})" for m in reversed(mh)
                    ))
            # Relevant past conversations
            conv_scored: list[tuple[float, dict]] = []
            for idx, c in enumerate(data.get("conversations", [])):
                txt = f"{c.get('user', '')} {c.get('reply', '')}"
                c_toks = _tokens(txt)
                overlap = len(q_toks & c_toks)
                age_h = max(0.1, (now - c.get("ts", now)) / 3600.0)
                temporal_boost = 2.0 if ("yesterday" in q_low and c.get("date") == _today_str(now - 86400)) else 0.0
                score = overlap * 2.5 + temporal_boost + (1.0 / (1.0 + age_h))
                if overlap > 0 or temporal_boost > 0 or idx >= len(data.get("conversations", [])) - 2:
                    conv_scored.append((score, c))
            conv_scored.sort(key=lambda x: x[0], reverse=True)
            for _, c in conv_scored[:3]:
                ctx_lines.append(f"past[{c.get('date')}]: {c.get('user', '')[:70]} -> {c.get('reply', '')[:70]}")

            # Include preferences concisely
            prefs = data.get("preferences", {})
            if prefs:
                ctx_lines.append("preferences: " + ", ".join(f"{k}={v}" for k, v in list(prefs.items())[:6]))

            return {"facts": top_facts, "memories": ctx_lines[:limit]}

    # --- UI / inspection & cleanup ----------------------------------------

    def summary(self) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            return {
                "enabled": bool(data.get("enabled", True)),
                "facts_count": len(data.get("facts", [])),
                "conversations_count": len(data.get("conversations", [])),
                "recent_apps_count": len(data.get("recent_apps", [])),
                "music_history_count": len(data.get("music_history", [])),
                "ongoing_tasks_count": len(data.get("ongoing_tasks", [])),
                "facts": [m.get("fact", "") for m in data.get("facts", [])[-25:]],
                "preferences": dict(data.get("preferences", {})),
                "recent_apps": data.get("recent_apps", [])[-8:],
                "music_history": data.get("music_history", [])[-8:],
                "ongoing_tasks": data.get("ongoing_tasks", [])[-5:],
            }

    def clear_category(self, category: str) -> str:
        cat = (category or "").strip().lower()
        with self._lock:
            data = self._load()
            if cat in ("all", "everything"):
                data = self._default_data()
                data["enabled"] = True
                self._save(data, sync_legacy=True)
                return "Cleared all persisted memory."
            mapping = {
                "facts": ("facts", []),
                "conversations": ("conversations", []),
                "apps": ("recent_apps", []),
                "recent_apps": ("recent_apps", []),
                "music": ("music_history", []),
                "music_history": ("music_history", []),
                "tasks": ("ongoing_tasks", []),
                "ongoing_tasks": ("ongoing_tasks", []),
                "preferences": ("preferences", {}),
            }
            if cat not in mapping:
                return f"Unknown memory category '{category}'."
            key, empty_val = mapping[cat]
            data[key] = empty_val
            self._save(data, sync_legacy=(key == "facts"))
            return f"Cleared {key} memory."


STORE = MemoryStore()

