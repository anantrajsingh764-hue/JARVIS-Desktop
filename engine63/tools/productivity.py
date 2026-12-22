"""Timers, alarms, reminders, lists, notes and long-term memory."""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import uuid
from typing import Literal

from .. import config, memory_store, runtime
from ..textnum import next_time, parse_clock, say_duration, say_time
from .registry import tool

log = logging.getLogger("tools.productivity")

# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------


class Scheduler:
    """Keeps timers/alarms/reminders in data/reminders.json and fires them on time."""

    def __init__(self):
        self.items: list[dict] = config.load_json("reminders.json", [])
        self.lock = threading.RLock()
        self.on_due = None          # callback(item) set by the app
        self.on_change = None       # callback() for HUD/phone refresh
        self._due_hooks = []
        self._remove_hooks = []
        self._stop = threading.Event()
        self.missed: list[dict] = []

    def register_due_hook(self, fn) -> None:
        with self.lock:
            if fn not in self._due_hooks:
                self._due_hooks.append(fn)

    def register_remove_hook(self, fn) -> None:
        with self.lock:
            if fn not in self._remove_hooks:
                self._remove_hooks.append(fn)

    def start(self) -> None:
        now = time.time()
        with self.lock:
            keep = []
            for it in self.items:
                if it["due"] < now - 60:
                    if it.get("repeat"):
                        it["due"] = self._next_repeat(it, now)
                        keep.append(it)
                    elif it["kind"] == "reminder":
                        self.missed.append(it)
                else:
                    keep.append(it)
            self.items = keep
            self._save()
        threading.Thread(target=self._loop, daemon=True, name="scheduler").start()

    def stop(self) -> None:
        self._stop.set()

    def _save(self) -> None:
        config.save_json("reminders.json", self.items)
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def add(self, kind: str, due: float, label: str = "", repeat: str | None = None, **extra) -> dict:
        it = {"id": uuid.uuid4().hex[:6], "kind": kind, "due": due, "label": label.strip(),
              "repeat": repeat or None, "created": time.time(), **extra}
        with self.lock:
            self.items.append(it)
            self.items.sort(key=lambda x: x["due"])
            self._save()
        return it

    def upcoming(self) -> list[dict]:
        with self.lock:
            return sorted(self.items, key=lambda x: x["due"])

    def retime(self, item_id, due):
        """Move an existing timer without firing its removal/expiry callbacks."""
        with self.lock:
            for item in self.items:
                if item["id"] == item_id:
                    item["due"] = due
                    self.items.sort(key=lambda x: x["due"])
                    self._save()
                    return True
        return False

    def remove(self, pred) -> list[dict]:
        with self.lock:
            gone = [i for i in self.items if pred(i)]
            self.items = [i for i in self.items if not pred(i)]
            if gone:
                self._save()
            hooks = list(self._remove_hooks)
        if gone:
            for hook in hooks:
                try:
                    hook(gone)
                except Exception:
                    log.debug("remove hook failed", exc_info=True)
        return gone

    @staticmethod
    def _next_repeat(it: dict, now: float) -> float:
        due = dt.datetime.fromtimestamp(it["due"])
        nowd = dt.datetime.fromtimestamp(now)
        while due.timestamp() <= now:
            due += dt.timedelta(days=1)
            if it["repeat"] == "weekdays":
                while due.weekday() >= 5:
                    due += dt.timedelta(days=1)
            elif it["repeat"] == "weekly":
                due += dt.timedelta(days=6)
        if due < nowd:  # pragma: no cover
            due = nowd + dt.timedelta(minutes=1)
        return due.timestamp()

    def _dispatch_due(self, it: dict) -> None:
        with self.lock:
            hooks = list(self._due_hooks)
        for hook in hooks:
            try:
                hook(it)
            except Exception:
                log.debug("due hook failed", exc_info=True)
        if self.on_due:
            threading.Thread(target=self.on_due, args=(it,), daemon=True).start()

    def _loop(self) -> None:
        while not self._stop.wait(0.5):
            now = time.time()
            fired = []
            with self.lock:
                for it in list(self.items):
                    if it["due"] <= now:
                        fired.append(dict(it))
                        if it.get("repeat"):
                            it["due"] = self._next_repeat(it, now)
                        else:
                            self.items.remove(it)
                if fired:
                    self._save()
            for it in fired:
                log.info("Due: %s %s", it["kind"], it["label"])
                self._dispatch_due(it)


SCHED = Scheduler()


def _describe(it: dict) -> str:
    when = dt.datetime.fromtimestamp(it["due"])
    left = it["due"] - time.time()
    label = f" '{it['label']}'" if it["label"] else ""
    if it["kind"] == "timer":
        return f"{it['label'] + ' ' if it['label'] else ''}timer, {say_duration(max(0, left))} left"
    day = "today" if when.date() == dt.date.today() else (
        "tomorrow" if when.date() == dt.date.today() + dt.timedelta(days=1) else when.strftime("%A %d %B"))
    rep = f", {it['repeat']}" if it.get("repeat") else ""
    return f"{it['kind']}{label} at {say_time(when)} {day}{rep}"


@tool(core=True)
def set_timer(minutes: float = 0, seconds: int = 0, hours: float = 0, label: str = "") -> str:
    """Start a countdown timer.

    Args:
        minutes: minutes
        seconds: seconds
        hours: hours
        label: optional name, e.g. "pasta"
    """
    total = int(hours * 3600 + minutes * 60 + seconds)
    if total <= 0:
        return "How long should the timer be?"
    SCHED.add("timer", time.time() + total, label, duration=total)
    return f"{label.strip().capitalize() + ' timer' if label.strip() else 'Timer'} set for {say_duration(total)}."


@tool(core=True)
def set_alarm(time_of_day: str, label: str = "", repeat: Literal["none", "daily", "weekdays", "weekly"] = "none",
              date: str = "") -> str:
    """Set an alarm that rings until the user says stop.

    Args:
        time_of_day: e.g. "07:30" (24h) or "7:30 am"
        label: optional name
        repeat: none, daily, weekdays or weekly
        date: optional YYYY-MM-DD (default: the next time that clock time comes)
    """
    hm = parse_clock(time_of_day)
    if not hm:
        return f"I didn't understand the time '{time_of_day}'."
    if date:
        d = dt.datetime.strptime(date, "%Y-%m-%d").replace(hour=hm[0], minute=hm[1])
    else:
        ambiguous = not any(x in time_of_day.lower() for x in ("am", "pm", "a.m", "p.m")) and ":" not in time_of_day \
            and hm[0] < 12
        d = next_time(*hm, ambiguous_12h=ambiguous)
    it = SCHED.add("alarm", d.timestamp(), label, None if repeat == "none" else repeat)
    return f"Alarm set: {_describe(it)}."


@tool(core=True)
def set_reminder(text: str, at: str = "", in_minutes: float = 0,
                 repeat: Literal["none", "daily", "weekdays", "weekly"] = "none") -> str:
    """Remind the user about something later (spoken + phone notification).

    Args:
        text: what to remind about, e.g. "call mum"
        at: when, as local date-time "YYYY-MM-DDTHH:MM" (use this OR in_minutes)
        in_minutes: minutes from now
        repeat: none, daily, weekdays or weekly
    """
    if in_minutes:
        due = time.time() + in_minutes * 60
    elif at:
        try:
            due = dt.datetime.fromisoformat(at.replace("Z", "")).timestamp()
        except ValueError:
            hm = parse_clock(at)
            if not hm:
                return f"I didn't understand the time '{at}'."
            due = next_time(*hm).timestamp()
    else:
        return "When should I remind you?"
    if due < time.time():
        return "That time has already passed. When should I remind you?"
    it = SCHED.add("reminder", due, text, None if repeat == "none" else repeat)
    return f"Okay, I'll remind you to {text} at {say_time(dt.datetime.fromtimestamp(it['due']))}" + (
        "" if dt.datetime.fromtimestamp(due).date() == dt.date.today() else
        " " + dt.datetime.fromtimestamp(due).strftime("on %A")) + "."


@tool(core=True)
def list_timers_and_reminders() -> list | str:
    """Active timers, alarms and reminders."""
    items = SCHED.upcoming()
    if not items:
        return "No timers, alarms or reminders."
    return [{"id": i["id"], "what": _describe(i)} for i in items]


@tool(core=True)
def cancel_timer_or_reminder(which: str = "all") -> str:
    """Cancel timers/alarms/reminders.

    Args:
        which: "all", "timers", "alarms", "reminders", an id, or words from its label
    """
    w = which.lower().strip()
    kinds = {"timers": "timer", "timer": "timer", "alarms": "alarm", "alarm": "alarm",
             "reminders": "reminder", "reminder": "reminder"}
    if w in ("all", "everything", ""):
        gone = SCHED.remove(lambda i: True)
    elif w in kinds:
        gone = SCHED.remove(lambda i: i["kind"] == kinds[w])
    else:
        gone = SCHED.remove(lambda i: i["id"] == w or (w in i["label"].lower()))
    if not gone:
        return "Nothing matched."
    return f"Cancelled {len(gone)} item{'s' if len(gone) != 1 else ''}."


@tool()
def stop_alarm() -> str:
    """Stop a ringing alarm or timer sound."""
    if runtime.J:
        runtime.J.stop_alarm()
    return "Stopped."


@tool()
def snooze_alarm(minutes: int = 9) -> str:
    """Snooze the alarm that just rang.

    Args:
        minutes: snooze length
    """
    label = runtime.J.stop_alarm() if runtime.J else ""
    SCHED.add("alarm", time.time() + minutes * 60, label or "snooze")
    return f"Snoozing for {minutes} minutes."

# ---------------------------------------------------------------------------
# Lists & notes
# ---------------------------------------------------------------------------

def _lists() -> dict:
    return config.load_json("lists.json", {})


@tool(core=True)
def add_to_list(items: list[str], list_name: str = "shopping") -> str:
    """Add items to a list (shopping list, to-do list, or any named list).

    Args:
        items: things to add
        list_name: e.g. shopping, to-do, packing
    """
    name = list_name.lower().replace("todo", "to-do").strip() or "shopping"
    data = _lists()
    cur = data.setdefault(name, [])
    added = [i.strip() for i in items if i.strip() and i.strip().lower() not in [c.lower() for c in cur]]
    cur.extend(added)
    config.save_json("lists.json", data)
    if not added:
        return f"Those are already on your {name} list."
    return f"Added {', '.join(added)} to your {name} list."


@tool(core=True)
def read_list(list_name: str = "shopping") -> str:
    """Read out a list.

    Args:
        list_name: which list (omit to hear the shopping list); "all" for the names of every list
    """
    data = _lists()
    name = list_name.lower().replace("todo", "to-do").strip()
    if name == "all":
        return "Your lists: " + ", ".join(f"{k} ({len(v)})" for k, v in data.items()) if data else "You have no lists."
    items = data.get(name, [])
    if not items:
        return f"Your {name} list is empty."
    return f"Your {name} list has {len(items)} item{'s' if len(items) != 1 else ''}: " + ", ".join(items) + "."


@tool()
def remove_from_list(items: list[str], list_name: str = "shopping") -> str:
    """Remove items from a list (or tick them off).

    Args:
        items: things to remove
        list_name: which list
    """
    data = _lists()
    name = list_name.lower().replace("todo", "to-do").strip()
    cur = data.get(name, [])
    low = [i.lower().strip() for i in items]
    keep = [c for c in cur if not any(x in c.lower() for x in low)]
    removed = len(cur) - len(keep)
    data[name] = keep
    config.save_json("lists.json", data)
    return f"Removed {removed} item{'s' if removed != 1 else ''} from your {name} list."


@tool()
def clear_list(list_name: str = "shopping") -> str:
    """Empty a list.

    Args:
        list_name: which list
    """
    data = _lists()
    name = list_name.lower().replace("todo", "to-do").strip()
    data[name] = []
    config.save_json("lists.json", data)
    return f"Cleared your {name} list."


@tool(core=True)
def take_note(text: str) -> str:
    """Save a quick note (stored in data/notes.md).

    Args:
        text: the note
    """
    f = config.DATA / "notes.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(f"- {dt.datetime.now():%Y-%m-%d %H:%M}  {text.strip()}\n")
    return "Noted."


@tool()
def read_notes(count: int = 5) -> str:
    """Read the most recent notes.

    Args:
        count: how many
    """
    f = config.DATA / "notes.md"
    if not f.exists():
        return "You have no notes yet."
    lines = [l[2:].strip() for l in f.read_text(encoding="utf-8").splitlines() if l.startswith("- ")]
    return "\n".join(lines[-count:]) or "You have no notes yet."

# ---------------------------------------------------------------------------
# Long-term memory (backed by jarvis.memory_store.STORE)
# ---------------------------------------------------------------------------

def memories() -> list[str]:
    return memory_store.STORE.facts()


def _is_sensitive_fact(fact: str) -> bool:
    return memory_store.is_sensitive_text(fact)


@tool(core=True)
def remember(fact: str) -> str:
    """Remember a fact about the user for future conversations (preferences, names, birthdays...).

    Args:
        fact: the fact, written in third person, e.g. "User's sister is called Ada"
    """
    _, msg = memory_store.STORE.add_fact(fact)
    return msg


@tool()
def forget(about: str) -> str:
    """Forget remembered facts containing some words.

    Args:
        about: words to match, or "everything"
    """
    n = memory_store.STORE.forget_fact(about)
    return f"Forgot {n} thing{'s' if n != 1 else ''}." if n else "I didn't have anything about that."


@tool()
def list_memories() -> list | str:
    """Everything JARVIS has been asked to remember."""
    return memories() or "Nothing remembered yet."


@tool()
def recall_context(query: str = "") -> dict:
    """Recall relevant persistent memories, recent apps, music history, and ongoing tasks.

    Args:
        query: optional topic or question such as 'yesterday song', 'earlier app', or 'previous task'
    """
    q = (query or "").lower()
    out: dict = memory_store.STORE.retrieve_context(query or "", limit=8)
    if any(w in q for w in ("song", "music", "track", "listen", "yesterday", "previous")):
        m = memory_store.STORE.find_music(q)
        if m:
            out["matched_music"] = m
    if any(w in q for w in ("app", "application", "window", "earlier", "previous")):
        a = memory_store.STORE.last_app()
        if a:
            out["matched_app"] = a
    if any(w in q for w in ("continue", "resume", "task", "doing")):
        t = memory_store.STORE.last_incomplete_task()
        if t:
            out["matched_task"] = t
    return out


@tool()
def memory_control(action: Literal["status", "enable", "disable", "clear"], category: str = "all") -> dict | str:
    """Inspect, enable, disable, or clear persistent contextual memory categories.

    Args:
        action: status, enable, disable, or clear
        category: for clear: all, facts, conversations, apps, music, tasks, or preferences
    """
    act = (action or "status").lower().strip()
    if act == "status":
        return memory_store.STORE.summary()
    if act == "enable":
        return memory_store.STORE.set_enabled(True)
    if act == "disable":
        return memory_store.STORE.set_enabled(False)
    if act == "clear":
        return memory_store.STORE.clear_category(category or "all")
    return "Unknown memory_control action."

