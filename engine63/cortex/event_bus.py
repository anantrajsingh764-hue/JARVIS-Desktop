"""Cognitive event bus connecting perception, memory, planning, verification, and UI telemetry."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import hashlib
import json
import logging
import threading
import time
from typing import Any, Callable

log = logging.getLogger("cortex.events")


@dataclass(frozen=True)
class CognitiveEvent:
    seq: int
    kind: str
    source: str
    timestamp: float
    confidence: float
    payload: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "kind": self.kind,
            "source": self.source,
            "timestamp": round(self.timestamp, 3),
            "confidence": round(float(self.confidence), 3),
            "payload": dict(self.payload),
        }


class CognitiveEventBus:
    """Thread-safe typed event bus with bounded history and short-window deduplication."""

    def __init__(self, maxlen: int = 250):
        self._lock = threading.RLock()
        self._seq = 0
        self._history: deque[CognitiveEvent] = deque(maxlen=max(32, int(maxlen)))
        self._subscribers: list[tuple[str | None, Callable[[CognitiveEvent], None]]] = []
        self._dedup: dict[str, float] = {}
        self._forwarder: Callable[[CognitiveEvent], None] | None = None

    def set_forwarder(self, fn: Callable[[CognitiveEvent], None] | None) -> None:
        with self._lock:
            self._forwarder = fn

    def subscribe(self, fn: Callable[[CognitiveEvent], None], kind: str | None = None) -> Callable[[], None]:
        entry = (kind, fn)
        with self._lock:
            self._subscribers.append(entry)

        def _unsub() -> None:
            with self._lock:
                if entry in self._subscribers:
                    self._subscribers.remove(entry)

        return _unsub

    def publish(
        self,
        kind: str,
        source: str = "cortex",
        confidence: float = 1.0,
        dedup_window_s: float = 0.0,
        **payload: Any,
    ) -> CognitiveEvent | None:
        now = time.time()
        clean_kind = str(kind or "event").strip()
        clean_source = str(source or "cortex").strip()
        conf = max(0.0, min(1.0, float(confidence)))

        if dedup_window_s > 0:
            sig_raw = json.dumps([clean_kind, clean_source, payload], sort_keys=True, default=str)
            sig = hashlib.sha256(sig_raw.encode("utf-8", errors="ignore")).hexdigest()
            with self._lock:
                prev = self._dedup.get(sig, 0.0)
                if now - prev < dedup_window_s:
                    return None
                self._dedup[sig] = now
                if len(self._dedup) > 512:
                    cutoff = now - 60.0
                    self._dedup = {k: v for k, v in self._dedup.items() if v >= cutoff}

        with self._lock:
            self._seq += 1
            ev = CognitiveEvent(
                seq=self._seq,
                kind=clean_kind,
                source=clean_source,
                timestamp=now,
                confidence=conf,
                payload=dict(payload),
            )
            self._history.append(ev)
            subs = [fn for k, fn in self._subscribers if k is None or k == clean_kind]
            fwd = self._forwarder

        for fn in subs:
            try:
                fn(ev)
            except Exception:
                log.debug("Cognitive subscriber failed for %s", clean_kind, exc_info=True)
        if fwd is not None:
            try:
                fwd(ev)
            except Exception:
                log.debug("Cognitive forwarder failed for %s", clean_kind, exc_info=True)
        return ev

    def recent(self, kind: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            items = [e for e in self._history if kind is None or e.kind == kind]
            return [e.as_dict() for e in items[-max(1, int(limit)):]]

    def clear(self) -> None:
        with self._lock:
            self._history.clear()
            self._dedup.clear()

