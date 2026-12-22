"""Personal Study Assistant tailored for JEE preparation.

Supports study timers, revision planning, Physics/Chemistry/Mathematics task
tracking, mock test score & accuracy logging, weak chapter identification,
daily study summaries, and local JSON/CSV progress export under config.DATA.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import threading
import time
import uuid
from typing import Any, Literal

from .. import config, runtime
from .registry import tool

STUDY_FILE = "study.json"
_LOCK = threading.RLock()

SUBJECTS = ("Physics", "Chemistry", "Mathematics")


def _norm_subject(s: str) -> str:
    low = (s or "").strip().lower()
    if low.startswith("phy"):
        return "Physics"
    if low.startswith("chem"):
        return "Chemistry"
    if low.startswith("math") or low == "maths":
        return "Mathematics"
    return (s or "General").strip().title()


def _default() -> dict[str, Any]:
    return {
        "tasks": [],
        "mocks": [],
        "sessions": [],
        "active_timer": None,
        "daily_goal_minutes": 360,
    }


def _load() -> dict[str, Any]:
    d = config.load_json(STUDY_FILE, None)
    base = _default()
    if isinstance(d, dict):
        base.update(d)
    return base


def _save(d: dict[str, Any]) -> None:
    config.save_json(STUDY_FILE, d)


def _with_ypt(d):
    from . import ypt_daily
    merged = dict(d)
    merged["sessions"] = list(d.get("sessions", [])) + ypt_daily.sessions(ypt_daily.records())
    return merged


def snapshot() -> dict[str, Any]:
    """Return full study state + computed JEE analytics (safe for UI/API)."""
    with _LOCK:
        d = _load()
        today = dt.date.today().isoformat()
        tasks = list(d.get("tasks", []))
        mocks = list(d.get("mocks", []))
        sessions = list(d.get("sessions", []))
        active = d.get("active_timer")

        # Complete expired timer automatically
        if isinstance(active, dict) and active.get("ends_at", 0) <= time.time():
            sessions.append({
                "id": active.get("id", uuid.uuid4().hex[:6]),
                "subject": active.get("subject", "General"),
                "topic": active.get("topic", ""),
                "minutes": int(active.get("minutes", 0)),
                "date": dt.datetime.fromtimestamp(active.get("started_at", time.time())).date().isoformat(),
                "ts": time.time(),
            })
            d["sessions"] = sessions[-200:]
            d["active_timer"] = None
            active = None
            _save(d)

        from . import ypt_daily
        archive = ypt_daily.records()
        record = archive.get(today, {})
        ypt_seconds = sum(record.get("seconds", {}).values())
        local_secs = sum(int(s.get("minutes", 0))*60 for s in sessions if s.get("date") == today)
        today_seconds = local_secs + ypt_seconds
        today_mins = today_seconds // 60
        sessions = sessions + ypt_daily.sessions(archive)
        by_subject: dict[str, dict[str, Any]] = {
            sub: {"minutes_total": 0, "pending_tasks": 0, "completed_tasks": 0, "mock_avg_pct": None}
            for sub in SUBJECTS
        }
        for s in sessions:
            sub = _norm_subject(s.get("subject", "General"))
            if sub in by_subject:
                by_subject[sub]["minutes_total"] += int(s.get("minutes", 0))
        for t in tasks:
            sub = _norm_subject(t.get("subject", "General"))
            if sub in by_subject:
                if t.get("done"):
                    by_subject[sub]["completed_tasks"] += 1
                else:
                    by_subject[sub]["pending_tasks"] += 1

        weak_counts: dict[str, int] = {}
        accuracies = [float(m["accuracy"]) for m in mocks if isinstance(m.get("accuracy"), (int, float)) and m["accuracy"] > 0]
        for sub, key in (("Physics", "physics"), ("Chemistry", "chemistry"), ("Mathematics", "maths")):
            vals = [float(m[key]) for m in mocks if isinstance(m.get(key), (int, float)) and m[key] >= 0]
            if vals:
                by_subject[sub]["mock_avg_pct"] = round(sum(vals) / len(vals), 1)
        for m in mocks[-10:]:
            for ch in (m.get("weak_chapters") or []):
                c = ch.strip()
                if c:
                    weak_counts[c] = weak_counts.get(c, 0) + 1
        for t in tasks:
            if not t.get("done") and t.get("revision"):
                ch = t.get("chapter", "").strip()
                if ch:
                    weak_counts[ch] = weak_counts.get(ch, 0) + 1

        weak_chapters = [k for k, _ in sorted(weak_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
        timer_remaining_s = 0
        if isinstance(active, dict):
            timer_remaining_s = max(0, int(round(active.get("ends_at", 0) - time.time())))
            if active.get("paused_remaining") is not None:
                timer_remaining_s=round(active["paused_remaining"])

        return {
            "today_minutes": today_mins,
            "study_date": today,
            "today_seconds": today_seconds,
            "today_clock": ypt_daily.clock(today_seconds),
            "ypt_seconds": ypt_seconds,
            "ypt_clock": ypt_daily.clock(ypt_seconds),
            "ypt_last_sync": record.get("at", "Waiting for today"),
            "daily_goal_minutes": int(d.get("daily_goal_minutes", 360)),
            "avg_accuracy": round(sum(accuracies) / len(accuracies), 1) if accuracies else 0.0,
            "mocks_count": len(mocks),
            "recent_mocks": mocks[-6:],
            "pending_tasks": [t for t in tasks if not t.get("done")][-12:],
            "completed_today": [t for t in tasks if t.get("done") and t.get("done_date") == today][-10:],
            "weak_chapters": weak_chapters,
            "by_subject": by_subject,
            "active_timer": active,
            "timer_remaining_seconds": timer_remaining_s,
        }


def adjust_routine_timer(token, due=None, paused=None):
    """Apply a scheduler change only to the dashboard timer that created it."""
    with _LOCK:
        data=_load()
        active=data.get("active_timer")
        if not active or active.get("routine_token")!=token:
            return
        if due is None:
            data["active_timer"]=None
        else:
            active["ends_at"]=due
            active["paused_remaining"]=paused
        _save(data)


@tool()
def study_timer(action: Literal["start", "stop", "status"] = "start",
                subject: str = "Physics", topic: str = "", minutes: int = 45) -> dict | str:
    """Start, check, or stop a JEE study/revision timer.

    Args:
        action: start, stop, or status
        subject: Physics, Chemistry, or Mathematics
        topic: chapter or topic name
        minutes: duration in minutes (default 45)
    """
    act = (action or "start").lower().strip()
    sub = _norm_subject(subject)
    from . import lighting, lighting_plus
    routine=lighting.STUDY_ROUTINE
    # Keep the same lock order as the scheduler when it changes the dashboard.
    with routine._lock, _LOCK:
        d = _load()
        if act == "status":
            snap = snapshot()
            act_t = snap.get("active_timer")
            if not act_t:
                return f"No study timer active. Studied {snap['today_minutes']} minutes today."
            mins = max(1, snap["timer_remaining_seconds"] // 60)
            return f"{act_t['subject']} ({act_t.get('topic') or 'general'}) study timer: {mins} minutes left."
        if act == "stop":
            cur = d.get("active_timer")
            if not cur:
                return "No study timer was running."
            elapsed = max(1, int(round((time.time() - cur.get("started_at", time.time())) / 60.0)))
            if cur.get("routine_token") and cur["routine_token"]==routine._session_token:
                remaining=cur.get("paused_remaining")
                if remaining is None:
                    remaining=max(0,cur["ends_at"]-time.time())
                elapsed=max(0,round(cur["minutes"]-remaining/60))
                routine.cancel_study_session()
            d.setdefault("sessions", []).append({
                "id": cur.get("id", uuid.uuid4().hex[:6]),
                "subject": cur.get("subject", sub),
                "topic": cur.get("topic", ""),
                "minutes": min(int(cur.get("minutes", elapsed)), elapsed),
                "date": dt.date.today().isoformat(),
                "ts": time.time(),
            })
            d["active_timer"] = None
            _save(d)
            return f"Logged {elapsed} minutes of {cur.get('subject')} study."
        mins = max(5, min(240, int(minutes or 45)))
        now = time.time()
        d["active_timer"] = {
            "id": uuid.uuid4().hex[:6],
            "subject": sub,
            "topic": (topic or "").strip(),
            "minutes": mins,
            "started_at": now,
            "ends_at": now + mins * 60,
        }
        if lighting_plus.PLUS.ready:
            result=routine.start_study_session(mins*60,sub)
            d["active_timer"]["routine_token"]=routine._session_token
            _save(d)
            return result
        _save(d)
        if runtime.J and getattr(runtime.J,"scheduler",None):
            runtime.J.scheduler.add("timer",now+mins*60,f"Study session: {sub}"+(f" ({topic})" if topic else ""))
        return f"Started a {mins}-minute {sub} study timer" + (f" for {topic}." if topic else ".")


@tool()
def study_add_task(subject: str, chapter: str, revision: bool = False, due_date: str = "", notes: str = "") -> str:
    """Add a JEE subject/chapter task or revision item.

    Args:
        subject: Physics, Chemistry, or Mathematics
        chapter: chapter or topic name, e.g. 'Rotational Motion'
        revision: true if this is a weak chapter / revision priority
        due_date: optional YYYY-MM-DD target date
        notes: optional short study notes
    """
    sub = _norm_subject(subject)
    ch = (chapter or "").strip()
    if not ch:
        return "Specify a chapter or topic name."
    with _LOCK:
        d = _load()
        item = {
            "id": uuid.uuid4().hex[:6],
            "subject": sub,
            "chapter": ch,
            "revision": bool(revision),
            "due_date": (due_date or dt.date.today().isoformat()).strip(),
            "notes": (notes or "").strip(),
            "done": False,
            "created": dt.date.today().isoformat(),
        }
        d.setdefault("tasks", []).append(item)
        d["tasks"] = d["tasks"][-200:]
        _save(d)
    return f"Added {sub} {'revision ' if revision else ''}task: {ch}."


@tool()
def study_complete_task(chapter_or_id: str) -> str:
    """Mark a study/revision task complete by chapter name or task id.

    Args:
        chapter_or_id: task id or partial chapter name
    """
    q = (chapter_or_id or "").strip().lower()
    if not q:
        return "Tell me which chapter or task ID you completed."
    with _LOCK:
        d = _load()
        for t in reversed(d.get("tasks", [])):
            if t.get("done"):
                continue
            if t.get("id", "").lower() == q or q in t.get("chapter", "").lower():
                t["done"] = True
                t["done_date"] = dt.date.today().isoformat()
                _save(d)
                return f"Marked {t['subject']} task '{t['chapter']}' complete."
    return f"No pending study task matching '{chapter_or_id}'."


@tool()
def study_log_mock(test_name: str, score: float, max_score: float = 300.0,
                   physics: float = -1.0, chemistry: float = -1.0, maths: float = -1.0,
                   accuracy: float = 0.0, weak_chapters: str = "") -> dict | str:
    """Log a JEE mock test score, accuracy, and weak chapters.

    Args:
        test_name: name of mock test, e.g. 'NTA Abhyas #12'
        score: total score achieved
        max_score: maximum possible score (default 300)
        physics: Physics score or -1 if omitted
        chemistry: Chemistry score or -1 if omitted
        maths: Mathematics score or -1 if omitted
        accuracy: accuracy percentage (0-100)
        weak_chapters: comma-separated chapters needing revision
    """
    if max_score <= 0:
        return "max_score must be positive."
    weak_list = [w.strip() for w in (weak_chapters or "").split(",") if w.strip()]
    pct = round((float(score) / float(max_score)) * 100.0, 1)
    entry = {
        "id": uuid.uuid4().hex[:6],
        "name": (test_name or "JEE Mock").strip(),
        "score": float(score),
        "max_score": float(max_score),
        "percent": pct,
        "physics": float(physics) if physics >= 0 else None,
        "chemistry": float(chemistry) if chemistry >= 0 else None,
        "maths": float(maths) if maths >= 0 else None,
        "accuracy": round(float(accuracy), 1) if accuracy > 0 else pct,
        "weak_chapters": weak_list,
        "date": dt.date.today().isoformat(),
    }
    with _LOCK:
        d = _load()
        d.setdefault("mocks", []).append(entry)
        d["mocks"] = d["mocks"][-100:]
        _save(d)
    return entry


@tool()
def study_summary() -> dict:
    """Get daily study summary, mock test accuracy analysis, subject stats, and weak chapters."""
    return snapshot()


@tool()
def study_export(fmt: Literal["json", "csv"] = "json") -> str:
    """Export JEE study progress locally under JARVIS data/exports.

    Args:
        fmt: json or csv
    """
    with _LOCK:
        d = _with_ypt(_load())
    out_dir = config.DATA / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    if (fmt or "json").lower() == "csv":
        path = out_dir / f"study_progress_{stamp}.csv"
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["type", "date", "subject_or_test", "detail", "value", "accuracy_or_status"])
        for t in d.get("tasks", []):
            w.writerow(["task", t.get("created", ""), t.get("subject", ""), t.get("chapter", ""),
                        "revision" if t.get("revision") else "study", "done" if t.get("done") else "pending"])
        for m in d.get("mocks", []):
            w.writerow(["mock", m.get("date", ""), m.get("name", ""),
                        "; ".join(m.get("weak_chapters") or []), f"{m.get('score')}/{m.get('max_score')}",
                        f"{m.get('accuracy')}%"])
        for s in d.get("sessions", []):
            w.writerow(["session", s.get("date", ""), s.get("subject", ""), s.get("topic", ""),
                        f"{s.get('minutes', 0)}m", "logged"])
        path.write_text(buf.getvalue(), encoding="utf-8")
        return f"Exported study progress CSV to {path}"
    path = out_dir / f"study_progress_{stamp}.json"
    path.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"Exported study progress JSON to {path}"


@tool()
def study_log_pyq(subject: str, chapter: str, attempted: int, correct: int, mastery_pct: float = -1.0) -> dict | str:
    """Log JEE Previous Year Question (PYQ) practice count and accuracy for a chapter.

    Args:
        subject: Physics, Chemistry, or Mathematics
        chapter: chapter name, e.g. 'Electrostatics'
        attempted: total PYQs attempted
        correct: PYQs solved correctly
        mastery_pct: optional self-assessed mastery (0-100)
    """
    from ..cortex.runtime_core import get_cortex
    try:
        return get_cortex().jee.record_pyq(subject, chapter, attempted, correct, None if mastery_pct < 0 else mastery_pct)
    except ValueError as e:
        return str(e)


@tool()
def study_log_mistake(subject: str, chapter: str, category: str = "conceptual", count: int = 1, note: str = "") -> dict | str:
    """Record mistake categories for mock tests or PYQ practice to track recurring error trends.

    Args:
        subject: Physics, Chemistry, or Mathematics
        chapter: chapter name
        category: conceptual, calculation, misreading, formula_recall, time_management, or unattempted
        count: number of mistakes in this category
        note: optional brief note on what went wrong
    """
    from ..cortex.runtime_core import get_cortex
    try:
        return get_cortex().jee.log_mistake(subject, chapter, category, count=count, note=note)
    except ValueError as e:
        return str(e)


@tool()
def study_weekly_report() -> dict[str, Any]:
    """Get a 7-day JEE study analytics report covering subject hours, PYQ accuracy, and mistake trends."""
    from ..cortex.runtime_core import get_cortex
    with _LOCK:
        snap = snapshot()
        raw = _with_ypt(_load())
    return get_cortex().jee.weekly_report(snap, raw)


@tool()
def study_recommend_today(available_minutes: int = 180) -> dict[str, Any]:
    """Get evidence-based study recommendations for today from recorded mocks, weak chapters, goals, and pending tasks.

    Args:
        available_minutes: study time available today in minutes
    """
    from ..cortex.runtime_core import get_cortex
    c = get_cortex()
    with _LOCK:
        raw = _with_ypt(_load())
    return c.jee.recommend_today(snapshot(), raw, c.goals.list_goals("active", limit=5), available_minutes=available_minutes)

