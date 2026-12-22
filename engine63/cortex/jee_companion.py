"""Intelligent JEE Study Companion extending local study tracking with adaptive analytics."""
from __future__ import annotations

import datetime as dt
import threading
import uuid
from typing import Any

from .. import config

JEE_FILE = "cortex_jee.json"
_LOCK = threading.RLock()

MISTAKE_CATEGORIES = (
    "conceptual",
    "calculation",
    "misreading",
    "formula_recall",
    "time_management",
    "unattempted",
)


def _norm_subject(s: str) -> str:
    low = (s or "").strip().lower()
    if low.startswith("phy"):
        return "Physics"
    if low.startswith("chem"):
        return "Chemistry"
    if low.startswith("math") or low == "maths":
        return "Mathematics"
    return (s or "Physics").strip().title()


def _norm_category(cat: str) -> str:
    c = (cat or "").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "concept": "conceptual",
        "calc": "calculation",
        "silly": "calculation",
        "arithmetic": "calculation",
        "read": "misreading",
        "formula": "formula_recall",
        "memory": "formula_recall",
        "time": "time_management",
        "speed": "time_management",
        "skipped": "unattempted",
        "unsolved": "unattempted",
    }
    c = aliases.get(c, c)
    return c if c in MISTAKE_CATEGORIES else "conceptual"


class JeeCompanion:
    """Adaptive JEE analytics built strictly on real user-recorded study data."""

    def _load(self) -> dict[str, Any]:
        d = config.load_json(JEE_FILE, None)
        base: dict[str, Any] = {
            "chapters": {},    # "Physics::Rotational Motion" -> {subject, chapter, mastery_pct, pyq_attempted, pyq_correct, hours, updated}
            "mistakes": [],    # [{id, date, subject, chapter, category, count, note}]
        }
        if isinstance(d, dict):
            base.update(d)
        return base

    def _save(self, d: dict[str, Any]) -> None:
        config.save_json(JEE_FILE, d)

    def record_pyq(self, subject: str, chapter: str, attempted: int, correct: int, mastery_pct: float | None = None) -> dict[str, Any]:
        sub = _norm_subject(subject)
        ch = (chapter or "").strip()
        if not ch or attempted <= 0 or correct < 0 or correct > attempted:
            raise ValueError("Specify valid chapter name, positive attempted count, and 0 <= correct <= attempted.")
        with _LOCK:
            d = self._load()
            key = f"{sub}::{ch.lower()}"
            row = d["chapters"].get(key) or {
                "subject": sub,
                "chapter": ch,
                "pyq_attempted": 0,
                "pyq_correct": 0,
                "mastery_pct": 0.0,
            }
            row["chapter"] = ch
            row["pyq_attempted"] = int(row.get("pyq_attempted", 0)) + int(attempted)
            row["pyq_correct"] = int(row.get("pyq_correct", 0)) + int(correct)
            row["accuracy_pct"] = round((row["pyq_correct"] / max(1, row["pyq_attempted"])) * 100.0, 1)
            row["mastery_pct"] = round(float(mastery_pct), 1) if mastery_pct is not None else row["accuracy_pct"]
            today=dt.date.today()
            # Advance at most once per due day, based on this practice result.
            stage=int(row.get("stage",0))
            if correct/attempted < .7:
                stage=0
            elif row.get("next_revision") and row["next_revision"]<=today.isoformat():
                stage=min(4,stage+1)
            if not row.get("next_revision") or row["next_revision"]<=today.isoformat() or correct/attempted<.7:
                row["next_revision"]=(today+dt.timedelta(days=(1,3,7,14,30)[stage])).isoformat()
            row["stage"]=stage
            row["updated"] = today.isoformat()
            d["chapters"][key] = row
            self._save(d)
            return dict(row)

    def log_mistake(self, subject: str, chapter: str, category: str, count: int = 1, note: str = "") -> dict[str, Any]:
        sub = _norm_subject(subject)
        ch = (chapter or "").strip()
        if not ch:
            raise ValueError("Specify chapter name for mistake tracking.")
        cat = _norm_category(category)
        entry = {
            "id": uuid.uuid4().hex[:6],
            "date": dt.date.today().isoformat(),
            "subject": sub,
            "chapter": ch,
            "category": cat,
            "count": max(1, min(100, int(count or 1))),
            "note": (note or "").strip()[:160],
        }
        with _LOCK:
            d = self._load()
            d["mistakes"].append(entry)
            d["mistakes"] = d["mistakes"][-400:]
            self._save(d)
        return entry

    def delete_mistake(self, entry_id: str) -> bool:
        with _LOCK:
            d = self._load()
            before = len(d.get("mistakes", []))
            d["mistakes"] = [m for m in d.get("mistakes", []) if m.get("id") != entry_id]
            if len(d["mistakes"]) < before:
                self._save(d)
                return True
            return False

    def weekly_report(self, study_snap: dict[str, Any], study_raw: dict[str, Any]) -> dict[str, Any]:
        cutoff = (dt.date.today() - dt.timedelta(days=6)).isoformat()
        sessions = [s for s in study_raw.get("sessions", []) if str(s.get("date", "")) >= cutoff]
        mocks = [m for m in study_raw.get("mocks", []) if str(m.get("date", "")) >= cutoff]
        week_mins = sum(int(s.get("minutes", 0)) for s in sessions)
        by_sub_mins: dict[str, int] = {"Physics": 0, "Chemistry": 0, "Mathematics": 0}
        for s in sessions:
            sub = _norm_subject(s.get("subject", "Physics"))
            if sub in by_sub_mins:
                by_sub_mins[sub] += int(s.get("minutes", 0))

        with _LOCK:
            d = self._load()
        mistakes_week = [m for m in d.get("mistakes", []) if str(m.get("date", "")) >= cutoff]
        mistake_totals: dict[str, int] = {k: 0 for k in MISTAKE_CATEGORIES}
        chapter_mistakes: dict[str, int] = {}
        for m in mistakes_week:
            cat = m.get("category", "conceptual")
            cnt = int(m.get("count", 1))
            if cat in mistake_totals:
                mistake_totals[cat] += cnt
            ch_key = f"{m.get('subject', '')}: {m.get('chapter', '')}"
            chapter_mistakes[ch_key] = chapter_mistakes.get(ch_key, 0) + cnt

        chapters = sorted(d.get("chapters", {}).values(), key=lambda x: x.get("accuracy_pct", 100.0))
        return {
            "window_days": 7,
            "weekly_minutes": week_mins,
            "by_subject_minutes": by_sub_mins,
            "mocks_this_week": mocks,
            "total_mocks": int(study_snap.get("mocks_count", 0)),
            "avg_accuracy_pct": float(study_snap.get("avg_accuracy", 0.0)),
            "mistake_breakdown": mistake_totals,
            "top_mistake_chapters": [k for k, _ in sorted(chapter_mistakes.items(), key=lambda kv: -kv[1])[:6]],
            "weak_chapters": list(study_snap.get("weak_chapters") or []),
            "tracked_chapters": chapters[:25],
            "mistakes_week_count": len(mistakes_week),
        }

    def recommend_today(
        self,
        study_snap: dict[str, Any],
        study_raw: dict[str, Any],
        goals: list[dict[str, Any]] | None = None,
        available_minutes: int = 180,
    ) -> dict[str, Any]:
        """Evidence-based recommendation for 'What should I study today?' with healthy sleep bounds."""
        report = self.weekly_report(study_snap, study_raw)
        avail = max(30, min(600, int(available_minutes or 180)))
        wellness_note = ""
        hour_now = dt.datetime.now().hour
        if hour_now >= 23 or hour_now < 5:
            wellness_note = "It's late; prioritize rest and keep any revision light (30-45 min max) rather than sacrificing sleep."
            avail = min(avail, 60)
        elif available_minutes > 600:
            wellness_note = "Daily focus recommendation is capped to preserve sustainable rest and recovery."

        plan_items: list[dict[str, Any]] = []
        weak = list(study_snap.get("weak_chapters") or [])
        pending = list(study_snap.get("pending_tasks") or [])

        due=sorted((c for c in report["tracked_chapters"] if c.get("next_revision") and
                    c["next_revision"]<=dt.date.today().isoformat()),key=lambda c:c["next_revision"])
        if due:
            chapter=due[0]
            plan_items.append(dict(focus=chapter["subject"]+" · "+chapter["chapter"],minutes=25,
                                   evidence="Spaced revision due "+chapter["next_revision"]))
        if weak and (not due or weak[0]!=due[0]["chapter"]):
            plan_items.append({
                "focus": weak[0],
                "minutes": min(avail, 75),
                "evidence": f"Recurring weak chapter from your logged mock tests/revision queue",
            })
        for t in sorted(pending,key=lambda task:task.get("due_date") or "9999")[:2]:
            ch = f"{t.get('subject', '')}: {t.get('chapter', '')}"
            if weak and t.get("chapter") == weak[0]:
                continue
            plan_items.append({
                "focus": ch,
                "minutes": min(60, max(25, avail // 3)),
                "evidence": f"Pending task due {t.get('due_date', 'soon')}",
            })

        # Add PYQ accuracy gap if tracked
        low_pyq = [c for c in report.get("tracked_chapters", []) if c.get("pyq_attempted", 0) >= 10 and c.get("accuracy_pct", 100) < 70]
        if low_pyq and len(plan_items) < 3:
            c0 = low_pyq[0]
            plan_items.append({
                "focus": f"{c0['subject']}: {c0['chapter']} PYQs",
                "minutes": 45,
                "evidence": f"Recorded PYQ accuracy {c0['accuracy_pct']}% ({c0['pyq_correct']}/{c0['pyq_attempted']})",
            })

        # Highlight top mistake type if recorded
        mb = report.get("mistake_breakdown", {})
        top_cat = max(mb.items(), key=lambda kv: kv[1])[0] if any(mb.values()) else ""
        goal_hint = ""
        for g in (goals or []):
            if "jee" in str(g.get("title", "")).lower():
                goal_hint = f"Aligned with goal '{g['title']}' ({g.get('progress_pct', 0)}%): {g.get('next_action', '')}"
                break

        if not plan_items:
            # No fabricated data: honestly report sparse records and offer balanced start
            sub_mins = report.get("by_subject_minutes", {})
            least_sub = min(sub_mins.items(), key=lambda kv: kv[1])[0] if sub_mins else "Physics"
            plan_items.append({
                "focus": f"{least_sub} (choose a chapter or log a recent mock)",
                "minutes": min(avail, 60),
                "evidence": f"Lowest logged study time this week ({sub_mins.get(least_sub, 0)} min); no weak chapters recorded yet.",
            })

        remaining=avail
        for item in plan_items:
            item["minutes"]=min(item["minutes"],remaining)
            remaining-=item["minutes"]
        plan_items=[item for item in plan_items if item["minutes"]]
        summary_parts = [f"Based on your saved study records, I recommend: " + "; ".join(f"{x['focus']} ({x['minutes']} min — {x['evidence']})" for x in plan_items) + "."]
        if top_cat:
            summary_parts.append(f"Watch out for {top_cat.replace('_', ' ')} mistakes (your most frequent logged error category).")
        if goal_hint:
            summary_parts.append(goal_hint)
        if wellness_note:
            summary_parts.append(wellness_note)

        return {
            "items": plan_items,
            "top_mistake_category": top_cat,
            "wellness_note": wellness_note,
            "summary": " ".join(summary_parts),
        }

