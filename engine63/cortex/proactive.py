"""Proactive Intelligence Engine & Attention Manager for JARVIS 6.1.1 CORTEX.

Evaluates authorized local signals (upcoming commitments, unfinished tasks, study revision
gaps, mock trends, system health, provider cooldowns) with strict respect for:
  - Quiet hours
  - Category enable flags & global disable switch
  - Cooldowns, duplicate suppression, dismissal & snoozing
  - Active study protection (no non-urgent interruptions during focus sessions)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import datetime as dt
import hashlib
import logging
import threading
import time
from typing import Any

from .event_bus import CognitiveEventBus
from .memory_db import CortexMemoryDB

log = logging.getLogger("cortex.proactive")

DELIVERY_MODES = (
    "SILENT",
    "PASSIVE_NOTIFICATION",
    "DASHBOARD_SUGGESTION",
    "SPEAK_NOTIFICATION",
    "REQUEST_CLARIFICATION",
    "REQUEST_CONFIRMATION",
)


def in_quiet_window(spec: str, now_dt: dt.datetime | None = None) -> bool:
    try:
        a, b = (spec or "").split("-", 1)
        cur = (now_dt or dt.datetime.now()).time()
        start = dt.time(*map(int, a.strip().split(":")))
        end = dt.time(*map(int, b.strip().split(":")))
        return (start <= cur or cur < end) if start > end else (start <= cur < end)
    except Exception:
        return False


@dataclass
class AttentionDecision:
    mode: str          # one of DELIVERY_MODES
    speak: bool
    notify: bool
    dashboard: bool
    reason: str


class AttentionManager:
    """Determines whether and how a proactive suggestion or prompt should surface."""

    def decide(
        self,
        urgency: str,                 # low | normal | high | critical
        world_snap: dict[str, Any],
        quiet_hours: str = "23:00-07:00",
        dnd: bool = False,
        speaking_now: bool = False,
        now_dt: dt.datetime | None = None,
    ) -> AttentionDecision:
        u = (urgency or "normal").lower()
        quiet = in_quiet_window(quiet_hours, now_dt)
        study_active = bool((world_snap.get("study") or {}).get("session_active", False))

        if u == "critical":
            if speaking_now or quiet or dnd:
                return AttentionDecision("PASSIVE_NOTIFICATION", False, True, True, "Critical alert shown passively during speech/quiet/DND.")
            return AttentionDecision("SPEAK_NOTIFICATION", True, True, True, "Critical alert delivered aloud and visually.")

        if dnd:
            return AttentionDecision("SILENT", False, False, u == "high", "Do Not Disturb active.")

        if quiet and u in ("low", "normal"):
            return AttentionDecision("DASHBOARD_SUGGESTION", False, False, True, "Quiet hours active; queued quietly in dashboard.")

        if study_active and u == "low":
            return AttentionDecision("SILENT", False, False, True, "Suppressing low-urgency suggestion during active study session.")

        if study_active and u == "normal":
            return AttentionDecision("DASHBOARD_SUGGESTION", False, False, True, "Active study session protected; shown passively on dashboard.")

        if speaking_now:
            return AttentionDecision("PASSIVE_NOTIFICATION", False, True, True, "Avoiding overlapping speech while TTS is active.")

        if u == "high":
            return AttentionDecision("PASSIVE_NOTIFICATION", False, True, True, "High-relevance notification surfaced cleanly.")

        return AttentionDecision("DASHBOARD_SUGGESTION", False, False, True, "Normal suggestion placed on dashboard.")


class OpportunityEvaluator:
    """Event-driven background opportunity evaluator with dismissal, snooze, cooldown, and frequency limits."""

    def __init__(self, db: CortexMemoryDB, bus: CognitiveEventBus):
        self.db = db
        self.bus = bus
        self.attention = AttentionManager()
        self._lock = threading.RLock()
        self.enabled: bool = True
        self.quiet_hours: str = "23:00-07:00"
        self.cooldown_s: float = 900.0
        self.max_per_hour: int = 4
        self.categories: dict[str, bool] = {
            "commitments": True,
            "study": True,
            "system": True,
            "briefing": True,
        }
        self._dismissed_until: dict[str, float] = {}
        self._shown_at: list[float] = []
        self._active_suggestions: list[dict[str, Any]] = []
        self._last_eval_at: float = 0.0
        self._load_prefs()

    def _load_prefs(self) -> None:
        try:
            with self.db._connect() as conn:
                rows = conn.execute("SELECT key, value FROM cortex_meta WHERE key LIKE 'proact:%'").fetchall()
                for r in rows:
                    k, v = str(r["key"]).split(":", 1)[1], str(r["value"])
                    if k == "enabled":
                        self.enabled = v == "1"
                    elif k == "quiet_hours":
                        self.quiet_hours = v or "23:00-07:00"
                    elif k == "cooldown_s":
                        self.cooldown_s = max(60.0, float(v))
                    elif k.startswith("cat:"):
                        cname = k.split(":", 1)[1]
                        if cname in self.categories:
                            self.categories[cname] = v == "1"
        except Exception:
            pass

    def _save_pref(self, k: str, v: str) -> None:
        try:
            with self.db._lock, self.db._connect() as conn:
                conn.execute("INSERT OR REPLACE INTO cortex_meta(key, value) VALUES (?, ?)", (f"proact:{k}", v))
                conn.commit()
        except Exception:
            pass

    def configure(
        self,
        enabled: bool | None = None,
        quiet_hours: str | None = None,
        cooldown_s: float | None = None,
        category_updates: dict[str, bool] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if enabled is not None:
                self.enabled = bool(enabled)
                self._save_pref("enabled", "1" if self.enabled else "0")
                if not self.enabled:
                    self._active_suggestions.clear()
            if quiet_hours is not None:
                self.quiet_hours = quiet_hours.strip() or "23:00-07:00"
                self._save_pref("quiet_hours", self.quiet_hours)
            if cooldown_s is not None:
                self.cooldown_s = max(60.0, min(86400.0, float(cooldown_s)))
                self._save_pref("cooldown_s", str(int(self.cooldown_s)))
            for ck, cv in (category_updates or {}).items():
                if ck in self.categories:
                    self.categories[ck] = bool(cv)
                    self._save_pref(f"cat:{ck}", "1" if cv else "0")
            return self.status()

    def dismiss(self, suggestion_id_or_sig: str) -> bool:
        with self._lock:
            now = time.time()
            target = next(
                (s for s in self._active_suggestions if s["id"] == suggestion_id_or_sig or s["sig"] == suggestion_id_or_sig),
                None,
            )
            sig = target["sig"] if target else suggestion_id_or_sig
            self._dismissed_until[sig] = now + max(self.cooldown_s, 3600.0)
            self._active_suggestions = [s for s in self._active_suggestions if s["sig"] != sig and s["id"] != suggestion_id_or_sig]
            return True

    def snooze(self, suggestion_id_or_sig: str, minutes: int = 30) -> bool:
        with self._lock:
            now = time.time()
            target = next(
                (s for s in self._active_suggestions if s["id"] == suggestion_id_or_sig or s["sig"] == suggestion_id_or_sig),
                None,
            )
            sig = target["sig"] if target else suggestion_id_or_sig
            self._dismissed_until[sig] = now + max(60.0, float(minutes) * 60.0)
            self._active_suggestions = [s for s in self._active_suggestions if s["sig"] != sig and s["id"] != suggestion_id_or_sig]
            return True

    def evaluate(
        self,
        world_snap: dict[str, Any],
        study_snap: dict[str, Any] | None = None,
        capabilities: dict[str, Any] | None = None,
        dnd: bool = False,
        speaking_now: bool = False,
        now_ts: float | None = None,
        now_dt: dt.datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate authorized signals cleanly with cooldowns & frequency bounds."""
        now = float(now_ts or time.time())
        with self._lock:
            if not self.enabled:
                self._active_suggestions.clear()
                return []
            self._shown_at = [t for t in self._shown_at if now - t < 3600.0]
            candidates: list[dict[str, Any]] = []

            # 1. Upcoming or due commitments (Prospective memory)
            if self.categories.get("commitments", True):
                for item in self.db.get_prospective("pending", limit=8):
                    due = float(item.get("due_at", 0.0) or 0.0)
                    if due > 0 and due - now <= 1800.0:
                        mins = max(0, int(round((due - now) / 60.0)))
                        title = item["title"]
                        urg = "high" if mins <= 5 else "normal"
                        candidates.append({
                            "category": "commitments",
                            "urgency": urg,
                            "title": f"Upcoming commitment in {mins} min: {title}" if mins > 0 else f"Due now: {title}",
                            "evidence": "Scheduled in Prospective Memory",
                            "requires_confirmation": bool(item.get("requires_confirmation")),
                            "key": f"prosp:{item['id']}",
                        })

            # 2. Revision / Weak chapter suggestions from real study records (outside active focus timer unless urgent)
            if self.categories.get("study", True) and study_snap:
                weak = list(study_snap.get("weak_chapters") or [])
                pending = list(study_snap.get("pending_tasks") or [])
                if weak and pending:
                    ch = weak[0]
                    candidates.append({
                        "category": "study",
                        "urgency": "low",
                        "title": f"Suggested revision: {ch}",
                        "evidence": "Identified as priority weak chapter across recent mock/revision records",
                        "requires_confirmation": False,
                        "key": f"study:weak:{ch.lower()}",
                    })

                overdue=[t for t in pending if t.get("due_date") and t["due_date"]<(now_dt or dt.datetime.now()).date().isoformat()]
                if overdue:
                    item=min(overdue,key=lambda x:x["due_date"])
                    candidates.append(dict(category="study",urgency="normal",
                       title="Overdue revision: "+str(item.get("chapter","Study task"))[:90],
                       evidence="Due "+str(item["due_date"]),requires_confirmation=False,
                       key="study:due:"+str(item.get("id",item["due_date"]))))
            # 3. System / Provider degradation alerts
            if self.categories.get("system", True) and capabilities:
                gem = capabilities.get("gemini_reasoning", {})
                if gem.get("status") == "degraded":
                    candidates.append({
                        "category": "system",
                        "urgency": "normal",
                        "title": "Gemini in cooldown; local reasoning & tools remain active.",
                        "evidence": str(gem.get("detail", "")),
                        "requires_confirmation": False,
                        "key": "sys:gemini_cooldown",
                    })

            emitted: list[dict[str, Any]] = []
            for cand in candidates:
                if len(self._shown_at) >= self.max_per_hour:
                    break
                sig = hashlib.sha256(cand["key"].encode("utf-8", errors="ignore")).hexdigest()[:12]
                if now < float(self._dismissed_until.get(sig, 0.0)):
                    continue
                att = self.attention.decide(
                    cand["urgency"],
                    world_snap,
                    quiet_hours=self.quiet_hours,
                    dnd=dnd,
                    speaking_now=speaking_now,
                    now_dt=now_dt,
                )
                if att.mode == "SILENT":
                    continue
                entry = {
                    "id": sig,
                    "sig": sig,
                    "category": cand["category"],
                    "urgency": cand["urgency"],
                    "title": cand["title"],
                    "evidence": cand["evidence"],
                    "requires_confirmation": cand["requires_confirmation"],
                    "delivery_mode": att.mode,
                    "speak": att.speak,
                    "notify": att.notify,
                    "reason": att.reason,
                    "created_at": now,
                }
                self._dismissed_until[sig] = now + self.cooldown_s
                self._shown_at.append(now)
                emitted.append(entry)

            if emitted:
                existing_sigs = {x["sig"] for x in self._active_suggestions}
                for e in emitted:
                    if e["sig"] not in existing_sigs:
                        self._active_suggestions.append(e)
                        self.bus.publish("proactive.suggestion", source="proactive", confidence=0.85, **e)
                self._active_suggestions = self._active_suggestions[-8:]
            self._last_eval_at = now
            return list(self._active_suggestions)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.enabled,
                "quiet_hours": self.quiet_hours,
                "cooldown_s": int(self.cooldown_s),
                "max_per_hour": self.max_per_hour,
                "categories": dict(self.categories),
                "active_suggestions": list(self._active_suggestions),
            }

