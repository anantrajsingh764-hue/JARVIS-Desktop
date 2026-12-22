"""Thread-safe event bus. Voice, brain and tools publish; the HUD and phones listen over SSE."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

log = logging.getLogger("events")

CHAT_TYPES = {"heard", "reply", "alert"}


class _Sub:
    __slots__ = ("loop", "queue", "levels", "kind")

    def __init__(self, loop, queue, levels: bool, kind: str):
        self.loop, self.queue, self.levels, self.kind = loop, queue, levels, kind


def _put(queue, ev):
    try:
        queue.put_nowait(ev)
    except Exception:  # queue full: drop the oldest event, keep the newest
        try:
            queue.get_nowait()
            queue.put_nowait(ev)
        except Exception:
            pass


class EventBus:
    def __init__(self):
        self._subs: list[_Sub] = []
        self._callbacks = []
        self._lock = threading.Lock()
        self.history: deque = deque(maxlen=80)
        self.state = "idle"
        self.last: dict[str, dict] = {}

    # --- subscribers -------------------------------------------------------
    def subscribe(self, loop, queue, levels: bool = False, kind: str = "phone") -> _Sub:
        sub = _Sub(loop, queue, levels, kind)
        with self._lock:
            self._subs.append(sub)
        return sub

    def unsubscribe(self, sub) -> None:
        with self._lock:
            if sub in self._subs:
                self._subs.remove(sub)

    def count(self, kind: str) -> int:
        with self._lock:
            return sum(1 for s in self._subs if s.kind == kind)

    def on(self, callback) -> None:
        """Register a plain Python callback(event_dict)."""
        self._callbacks.append(callback)

    # --- publishing --------------------------------------------------------
    def publish(self, type: str, **data) -> dict:
        ev = {"type": type, "ts": time.time(), **data}
        if type in CHAT_TYPES:
            self.history.append(ev)
        if type == "state":
            self.state = data.get("state", "idle")
        if type not in ("level",):
            self.last[type] = ev
        with self._lock:
            subs = list(self._subs)
        for s in subs:
            if type == "level" and not s.levels:
                continue
            try:
                s.loop.call_soon_threadsafe(_put, s.queue, ev)
            except RuntimeError:  # loop closed
                self.unsubscribe(s)
        for cb in list(self._callbacks):
            try:
                cb(ev)
            except Exception:
                log.debug("event callback failed", exc_info=True)
        return ev

    def set_state(self, state: str, **extra) -> None:
        if state != self.state or extra:
            self.publish("state", state=state, **extra)

