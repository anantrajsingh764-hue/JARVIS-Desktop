"""Shared desktop-control lock preventing simultaneous JARVIS and Opensky input."""
from __future__ import annotations

from contextlib import contextmanager
import threading
import time


class DesktopLockBusy(RuntimeError):
    """Raised when another engine currently holds desktop keyboard/mouse control."""


class DesktopControlLock:
    """Thread-safe mutual exclusion lock for physical keyboard and mouse automation."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._owner: str | None = None
        self._reason: str = ""
        self._since: float = 0.0
        self._depth: int = 0

    def acquire(self, owner: str, reason: str = "", timeout: float = 0.0) -> bool:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            with self._lock:
                if self._owner is None or (self._owner == owner and self._thread == threading.get_ident()):
                    self._thread = threading.get_ident()
                    self._owner = owner
                    if reason:
                        self._reason = reason[:120]
                    if self._depth == 0:
                        self._since = time.time()
                    self._depth += 1
                    return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)

    def release(self, owner: str | None = None) -> None:
        with self._lock:
            if self._owner is None:
                return
            if owner is not None and self._owner != owner:
                return
            self._depth = max(0, self._depth - 1)
            if self._depth == 0:
                self._owner = None
                self._reason = ""
                self._since = 0.0

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "locked": self._owner is not None,
                "owner": self._owner or "",
                "reason": self._reason,
                "held_s": round(max(0.0, time.time() - self._since), 2) if self._owner else 0.0,
            }

    @contextmanager
    def hold(self, owner: str, reason: str = "", timeout: float = 0.0):
        if not self.acquire(owner, reason=reason, timeout=timeout):
            snap = self.snapshot()
            raise DesktopLockBusy(
                f"Desktop control is currently held by {snap['owner'] or 'another task'}."
            )
        try:
            yield self
        finally:
            self.release(owner)


DESKTOP_LOCK = DesktopControlLock()

