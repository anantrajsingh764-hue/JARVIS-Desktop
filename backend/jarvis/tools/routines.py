"""Reusable natural-language Personal Routines (Good Morning, Study Mode, Good Night, custom).

Routines are stored locally in routines.json so users can inspect, create,
edit, enable/disable, and delete them cleanly.
"""
from __future__ import annotations

import datetime as dt
import threading
from typing import Any

from .. import config, memory_store, runtime
from . import apps, briefing, productivity, study, web
from .registry import tool

ROUTINES_FILE = "routines.json"
_LOCK = threading.RLock()

DEFAULT_ROUTINES: dict[str, dict[str, Any]] = {
    "good morning": {
        "name": "good morning",
        "description": "Time/date, weather, pending tasks/reminders, news headlines, and morning briefing.",
        "enabled": True,
        "actions": ["time_date", "weather", "news", "tasks", "briefing"],
        "apps": [],
        "enable_dnd": False,
        "study_minutes": 0,
    },
    "study mode": {
        "name": "study mode",
        "description": "Start a JEE study timer, summarize today's revision plan, optionally enable DND.",
        "enabled": True,
        "actions": ["study_timer", "revision_plan", "dnd_on"],
        "apps": [],
        "enable_dnd": True,
        "study_minutes": 45,
        "study_subject": "Physics",
    },
    "good night": {
        "name": "good night",
        "description": "Summarize completed tasks and study progress, preview tomorrow's schedule, and offer alarm setup.",
        "enabled": True,
        "actions": ["completed_summary", "tomorrow_preview", "ask_alarm"],
        "apps": [],
        "enable_dnd": True,
        "study_minutes": 0,
    },
}


def _load() -> dict[str, dict[str, Any]]:
    data = config.load_json(ROUTINES_FILE, None)
    if not isinstance(data, dict) or not data:
        seeded = {k: dict(v) for k, v in DEFAULT_ROUTINES.items()}
        config.save_json(ROUTINES_FILE, seeded)
        return seeded
    return data


def _save(data: dict[str, dict[str, Any]]) -> None:
    config.save_json(ROUTINES_FILE, data)


@tool()
def list_routines() -> list[dict]:
    """List saved personal routines with their enabled state and actions."""
    with _LOCK:
        return list(_load().values())


@tool()
def save_routine(name: str, description: str = "", actions: str = "",
                 apps_to_open: str = "", enable_dnd: bool = False,
                 study_minutes: int = 0, enabled: bool = True) -> dict:
    """Create or update a reusable personal routine.

    Args:
        name: routine name, e.g. 'study mode', 'good morning', or 'evening focus'
        description: human description of what the routine does
        actions: comma-separated steps (e.g. 'time_date, weather, tasks, dnd_on')
        apps_to_open: optional comma-separated app names to launch safely
        enable_dnd: whether running the routine enables Do Not Disturb
        study_minutes: optional study timer duration in minutes (0 = none)
        enabled: whether the routine is active
    """
    key = (name or "").strip().lower()
    if not key:
        return {"error": "Routine name is required."}
    act_list = [a.strip() for a in (actions or "").split(",") if a.strip()]
    app_list = [a.strip() for a in (apps_to_open or "").split(",") if a.strip()]
    with _LOCK:
        data = _load()
        prev = dict(data.get(key, {}))
        entry = {
            "name": key,
            "description": (description or prev.get("description") or f"Custom routine '{key}'").strip(),
            "enabled": bool(enabled),
            "actions": act_list or prev.get("actions") or [],
            "apps": app_list if apps_to_open else prev.get("apps", []),
            "enable_dnd": bool(enable_dnd),
            "study_minutes": max(0, int(study_minutes or 0)),
            "study_subject": prev.get("study_subject", "Physics"),
        }
        data[key] = entry
        _save(data)
        return entry


@tool()
def toggle_routine(name: str, enabled: bool) -> dict | str:
    """Enable or disable an existing personal routine.

    Args:
        name: routine name
        enabled: true to enable, false to disable
    """
    key = (name or "").strip().lower()
    with _LOCK:
        data = _load()
        if key not in data:
            return f"Routine '{name}' not found."
        data[key]["enabled"] = bool(enabled)
        _save(data)
        return data[key]


@tool()
def delete_routine(name: str) -> str:
    """Delete a saved personal routine.

    Args:
        name: routine name
    """
    key = (name or "").strip().lower()
    with _LOCK:
        data = _load()
        if key not in data:
            return f"Routine '{name}' not found."
        data.pop(key, None)
        _save(data)
        return f"Deleted routine '{key}'."


@tool()
def run_routine(name: str) -> str:
    """Execute a saved personal routine such as 'good morning', 'study mode', or 'good night'.

    Args:
        name: routine name
    """
    key = (name or "").strip().lower()
    with _LOCK:
        data = _load()
        r = data.get(key)
        if r is None:
            for k, v in data.items():
                if k in key or key in k:
                    r = v
                    key = k
                    break
    if r is None:
        return f"I couldn't find a routine named '{name}'."
    if not r.get("enabled", True):
        return f"The '{key}' routine is currently disabled."

    parts: list[str] = []
    actions = list(r.get("actions") or [])
    if key == "good morning" or ("briefing" in actions and "time_date" in actions):
        try:
            parts.append(briefing.build_briefing())
        except Exception:
            parts.append(f"It's {dt.datetime.now().strftime('%A %d %B, %H:%M')}.")
    else:
        if "time_date" in actions:
            parts.append(f"It is {dt.datetime.now().strftime('%A %d %B %Y, %H:%M')}.")
        if "weather" in actions:
            try:
                w = web.weather_data(None, 1)
                parts.append(web.weather_sentence(w, 0))
            except Exception:
                pass
        if "news" in actions:
            try:
                parts.append(web.get_news())
            except Exception:
                pass

    if "study_timer" in actions or int(r.get("study_minutes", 0) or 0) > 0:
        mins = int(r.get("study_minutes") or 45)
        subj = str(r.get("study_subject") or "Physics")
        parts.append(str(study.study_timer("start", subject=subj, minutes=mins)))

    if "revision_plan" in actions:
        snap = study.snapshot()
        pending = snap.get("pending_tasks") or []
        if pending:
            top = ", ".join(f"{t['subject']}: {t['chapter']}" for t in pending[:3])
            parts.append(f"Today's revision queue: {top}.")
        else:
            parts.append(f"Studied {snap.get('today_minutes', 0)} minutes today with no pending revision items.")

    if "completed_summary" in actions:
        snap = study.snapshot()
        done = snap.get("completed_today") or []
        mins = snap.get("today_minutes", 0)
        parts.append(
            f"Today you completed {len(done)} study task{'s' if len(done) != 1 else ''} and logged {mins} study minutes."
        )

    if "tomorrow_preview" in actions:
        tom = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        tom_start = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time.min).timestamp()
        tom_end = tom_start + 86400
        rems = [i for i in productivity.SCHED.upcoming() if tom_start <= i.get("due", 0) < tom_end]
        if rems:
            parts.append("Tomorrow's schedule: " + "; ".join(f"{i.get('label') or i.get('kind')}" for i in rems[:4]) + ".")
        else:
            parts.append(f"No scheduled alarms or reminders set for tomorrow ({tom}) yet.")

    for app_name in (r.get("apps") or []):
        try:
            parts.append(apps.open_app(app_name))
        except Exception:
            pass

    if r.get("enable_dnd") or "dnd_on" in actions:
        try:
            if runtime.J and hasattr(runtime.J, "set_dnd"):
                runtime.J.set_dnd(True)
                parts.append("Do Not Disturb enabled.")
        except Exception:
            pass

    if "ask_alarm" in actions:
        parts.append("Would you like me to set an alarm for tomorrow morning?")

    memory_store.STORE.record_turn(f"run routine {key}", " ".join(parts)[:200], ["run_routine"])
    return " ".join(p for p in parts if p).strip() or f"Completed routine '{key}'."

