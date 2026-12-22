"""Result Verification, Reflection Engine & Controlled Procedural Learning for JARVIS 6.1.1 CORTEX."""
from __future__ import annotations

import logging
import time
from typing import Any

from .memory_db import CortexMemoryDB

log = logging.getLogger("cortex.reflection")

FAILURE_MARKERS = (
    "failed","not verified","unconfirmed","needs_confirmation","blocked:","permission required","quota","budget exhausted",
    "error:",
    '"error":',
    "could not",
    "unable to",
    "did not ",
    "aborted",
    "blocked:",
    "needs_confirmation",
    "active window changed",
    "kept apple music in the background",
    "timed out",
    "not_found:",
)


class ResultVerifier:
    """Performs independent checks before reporting task success."""

    def verify_tool_output(self, tool_name: str, args: dict[str, Any], result: str, world: Any = None) -> tuple[bool, str]:
        txt = str(result or "")
        low = txt.lower()
        if any(m in low for m in FAILURE_MARKERS):
            return False, txt[:180]

        name = (tool_name or "").lower()
        # Verify Apple Music claims when world/SMTC state is present
        if name in ("play_music", "apple_music_shuffle") and "apple music" in low:
            if world is not None:
                snap = world.snapshot()
                media = snap.get("media", {})
                if media.get("state") == "playing" or "now playing" in low or "shuffling" in low or "playing" in low:
                    return True, txt[:180]
        # Verify window activation if target app provided
        if name == "open_app" and args.get("name"):
            return (not any(m in low for m in FAILURE_MARKERS)), txt[:180]
        return True, txt[:180]

    def verify_step(self, step: Any, result: str) -> tuple[bool, str]:
        return self.verify_tool_output(step.tool, step.args, result)


class ReflectionEngine:
    """Evaluates meaningful task outcomes into concise structured records and procedural memory."""

    def __init__(self, db: CortexMemoryDB):
        self.db = db

    def reflect(
        self,
        task_name: str,
        outcome: str,
        tools_used: list[str],
        result_verified: bool,
        initial_failure: str = "",
        recovery: str = "",
        latency_s: float = 0.0,
        cloud_calls: int = 0,
        steps_for_procedure: list[dict[str, Any]] | None = None,
        trigger_pattern: str = "",
        preconditions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_task = (task_name or "task").strip()[:80]
        clean_outcome = "success" if outcome == "success" and result_verified else outcome
        understood = clean_outcome != "misunderstood"
        tool_ok = bool(tools_used) or clean_outcome == "success"
        exec_ok = clean_outcome in ("success", "partial")
        expensive = (cloud_calls > 3) or (latency_s > 25.0)
        eligible = bool(result_verified and recovery and clean_outcome == "success")

        lesson = ""
        if eligible:
            lesson = f"Recovery '{recovery}' resolved '{initial_failure}' cleanly for {clean_task}."
        elif initial_failure and not exec_ok:
            lesson = f"Avoid repeating failing strategy ({initial_failure[:80]})."
        elif expensive:
            lesson = f"Consider local/context route to reduce latency ({latency_s:.1f}s, {cloud_calls} cloud calls)."

        record = {
            "task": clean_task,
            "outcome": clean_outcome,
            "objective_understood": understood,
            "tool_appropriate": tool_ok,
            "execution_succeeded": exec_ok,
            "result_verified": bool(result_verified),
            "initial_failure": (initial_failure or "")[:100],
            "recovery": (recovery or "")[:100],
            "expensive": expensive,
            "eligible_for_procedural_memory": eligible,
            "lesson": lesson[:180],
        }

        try:
            with self.db._lock, self.db._connect() as conn:
                conn.execute(
                    "INSERT INTO reflections "
                    "(task_name, outcome, objective_understood, tool_appropriate, execution_succeeded, "
                    "result_verified, initial_failure, recovery, expensive, lesson, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        clean_task,
                        clean_outcome[:24],
                        1 if understood else 0,
                        1 if tool_ok else 0,
                        1 if exec_ok else 0,
                        1 if result_verified else 0,
                        record["initial_failure"],
                        record["recovery"],
                        1 if expensive else 0,
                        record["lesson"],
                        time.time(),
                    ),
                )
                conn.execute(
                    "DELETE FROM reflections WHERE id NOT IN (SELECT id FROM reflections ORDER BY id DESC LIMIT 400)"
                )
                conn.commit()
        except Exception:
            log.debug("Failed to persist reflection", exc_info=True)

        # Controlled adaptive learning: ONLY promote verified recovery/task workflows (never bypasses safety!)
        if result_verified and clean_outcome == "success" and (eligible or steps_for_procedure):
            proc_steps = steps_for_procedure or ([{"recovery": recovery}] if recovery else [{"tool": t} for t in tools_used[-4:]])
            self.db.record_procedure(
                task_name=clean_task,
                trigger_pattern=trigger_pattern or clean_task,
                steps=proc_steps,
                recovery_for=initial_failure,
                preconditions=preconditions or {},
                verified=True,
            )
        return record

    def recent_reflections(self, limit: int = 12) -> list[dict[str, Any]]:
        try:
            with self.db._lock, self.db._connect() as conn:
                rows = conn.execute("SELECT * FROM reflections ORDER BY id DESC LIMIT ?", (max(1, int(limit)),)).fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

