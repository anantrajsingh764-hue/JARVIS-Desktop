"""Background Memory Consolidation Service for JARVIS 6.1.1 CORTEX.

Runs during idle periods without unnecessary cloud API calls to:
  - Expire stale working memory
  - Deduplicate & normalize semantic facts
  - Detect/resolve contradictions while strictly preserving explicit_user records
  - Promote repeated verified task episodes into durable procedural/semantic insights
  - Maintain clear provenance and audit stats
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .event_bus import CognitiveEventBus
from .memory_db import CortexMemoryDB

log = logging.getLogger("cortex.consolidation")


class MemoryConsolidator:
    """Idle-window local memory consolidator (zero LLM calls required)."""

    def __init__(self, db: CortexMemoryDB, bus: CognitiveEventBus):
        self.db = db
        self.bus = bus
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_run: float = 0.0
        self.last_report: dict[str, Any] = {}

    def consolidate_once(self) -> dict[str, Any]:
        """Run one deterministic consolidation cycle safely."""
        if not self.db.enabled:
            return {"skipped": True, "reason": "memory_disabled"}
        now = time.time()
        expired_working = 0
        deduped_semantic = 0
        contradictions_resolved = 0
        promoted_semantic = 0

        with self.db._lock, self.db._connect() as conn:
            # 1. Remove expired working memory
            cur = conn.execute("DELETE FROM working_memory WHERE expires_at < ?", (now,))
            expired_working = int(cur.rowcount or 0)

            # 2. Detect & resolve semantic contradictions or duplicates by key_name
            rows = conn.execute(
                "SELECT * FROM semantic_memory WHERE superseded_by IS NULL ORDER BY updated_at DESC"
            ).fetchall()
            seen_keys: dict[tuple[str, str], dict[str, Any]] = {}
            for r in rows:
                kname = (r["key_name"] or "").strip().lower()
                if not kname:
                    continue
                k = (r["category"].lower(), kname)
                if k not in seen_keys:
                    seen_keys[k] = dict(r)
                    continue
                keeper = seen_keys[k]
                other = dict(r)
                # Explicit user correction ALWAYS beats inferred preference regardless of minor age
                if other["provenance"] == "explicit_user" and keeper["provenance"] != "explicit_user":
                    conn.execute("UPDATE semantic_memory SET superseded_by=? WHERE id=?", (other["id"], keeper["id"]))
                    seen_keys[k] = other
                else:
                    conn.execute("UPDATE semantic_memory SET superseded_by=? WHERE id=?", (keeper["id"], other["id"]))
                contradictions_resolved += 1

            # 3. Merge near-identical lowercase semantic facts without key_name
            free_rows = conn.execute(
                "SELECT id, fact_text, provenance FROM semantic_memory WHERE superseded_by IS NULL AND key_name='' ORDER BY updated_at DESC"
            ).fetchall()
            seen_text: dict[str, int] = {}
            for r in free_rows:
                norm = " ".join(str(r["fact_text"] or "").lower().split())
                if norm in seen_text:
                    conn.execute("UPDATE semantic_memory SET superseded_by=? WHERE id=?", (seen_text[norm], r["id"]))
                    deduped_semantic += 1
                else:
                    seen_text[norm] = int(r["id"])

            # 4. Promote frequent verified app patterns from episodes (3+ times) to inferred preference
            ep_rows = conn.execute(
                "SELECT summary, COUNT(*) AS cnt FROM episodic_memory "
                "WHERE kind='app_use' AND verified=1 GROUP BY summary HAVING cnt >= 3 LIMIT 10"
            ).fetchall()
            conn.commit()

        for er in ep_rows:
            added, _, _ = self.db.add_semantic(
                fact_text=f"Frequently used workflow: {er['summary']}",
                category="routine",
                key_name=f"freq:{er['summary'][:40].lower()}",
                provenance="inferred",
                confidence=0.72,
                source="consolidation",
            )
            if added:
                promoted_semantic += 1

        report = {
            "timestamp": now,
            "expired_working": expired_working,
            "deduped_semantic": deduped_semantic,
            "contradictions_resolved": contradictions_resolved,
            "promoted_semantic": promoted_semantic,
        }
        with self._lock:
            self.last_run = now
            self.last_report = report
        self.bus.publish("memory.consolidated", source="consolidator", confidence=1.0, **report)
        return report

    def start_background(self, interval_s: float = 300.0) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def _loop() -> None:
            while not self._stop.wait(max(30.0, float(interval_s))):
                try:
                    self.consolidate_once()
                except Exception:
                    log.debug("consolidation pass failed", exc_info=True)

        self._thread = threading.Thread(target=_loop, daemon=True, name="cortex-consolidate")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

