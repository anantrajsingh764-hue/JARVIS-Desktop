"""Intelligent Task Planner & Execution Lifecycle State Machine for JARVIS 6.1.1 CORTEX.

Lifecycle:
    RECEIVED -> CONTEXT_RESOLUTION -> PLANNING -> VALIDATION -> EXECUTION
    -> VERIFICATION -> REFLECTION -> COMPLETED (or PARTIAL / CANCELLED / FAILED / AWAITING_CONFIRMATION)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import secrets
import threading
import time
from typing import Any, Callable

from .event_bus import CognitiveEventBus
from .security import SecurityEngine

LIFECYCLE_STATES = (
    "RECEIVED",
    "CONTEXT_RESOLUTION",
    "PLANNING",
    "VALIDATION",
    "EXECUTION",
    "VERIFICATION",
    "REFLECTION",
    "COMPLETED",
    "PARTIAL",
    "CANCELLED",
    "FAILED",
    "AWAITING_CONFIRMATION",
)


@dataclass
class PlanStep:
    step_id: str
    objective: str
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    expected_result: str = ""
    preconditions: dict[str, Any] = field(default_factory=dict)
    timeout_s: float = 20.0
    risk: str = "safe_local"
    verification_method: str = "result_check"
    recovery_policy: str = "bounded_retry"   # bounded_retry | abort | ask_user | none
    depends_on: list[str] = field(default_factory=list)
    max_retries: int = 1
    confirmed: bool = False
    status: str = "pending"                  # pending | running | completed | failed | blocked | skipped
    result: str = ""
    verified: bool = False
    attempts: int = 0

    def signature(self) -> str:
        raw = json.dumps([self.tool, self.args], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]

    def as_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "objective": self.objective,
            "tool": self.tool,
            "risk": self.risk,
            "verification_method": self.verification_method,
            "recovery_policy": self.recovery_policy,
            "status": self.status,
            "verified": self.verified,
            "attempts": self.attempts,
            "result": self.result[:160],
        }


@dataclass
class TaskExecution:
    task_id: str
    goal: str
    level: str
    state: str = "RECEIVED"
    generation: int = 0
    steps: list[PlanStep] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    nav_actions_used: int = 0
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal[:140],
            "level": self.level,
            "state": self.state,
            "generation": self.generation,
            "nav_actions_used": self.nav_actions_used,
            "steps": [s.as_dict() for s in self.steps],
            "error": self.error[:160],
        }


class TaskPlanner:
    """Manages structured multi-step plans with safety gates, bounded retries, and cancellation."""

    def __init__(self, bus: CognitiveEventBus, security: SecurityEngine, nav_budget: int = 15):
        self.bus = bus
        self.security = security
        self.nav_budget = max(1, int(nav_budget))
        self._lock = threading.RLock()
        self._generation = 0
        self._active: TaskExecution | None = None
        self._recent_exec_sigs: dict[str, float] = {}
        self._history: list[dict[str, Any]] = []

    def current_generation(self) -> int:
        with self._lock:
            return self._generation

    def is_stale(self, generation: int) -> bool:
        with self._lock:
            return int(generation) != self._generation

    def start_task(self, goal: str, level: str = "L2") -> TaskExecution:
        with self._lock:
            t = TaskExecution(
                task_id=secrets.token_hex(6),
                goal=(goal or "").strip()[:240],
                level=level,
                state="RECEIVED",
                generation=self._generation,
            )
            self._active = t
        self._emit_stage(t, "RECEIVED")
        return t

    def transition(self, task: TaskExecution, state: str, error: str = "") -> None:
        if state not in LIFECYCLE_STATES:
            return
        with self._lock:
            task.state = state
            task.updated_at = time.time()
            if error:
                task.error = error[:200]
        self._emit_stage(task, state)

    def cancel_active(self, reason: str = "Cancelled by user") -> int:
        with self._lock:
            self._generation += 1
            if self._active and self._active.state not in ("COMPLETED", "FAILED", "CANCELLED"):
                self._active.state = "CANCELLED"
                self._active.error = reason
                self._active.updated_at = time.time()
                t = self._active
            else:
                t = None
        if t is not None:
            self._emit_stage(t, "CANCELLED")
        return self._generation

    def _emit_stage(self, task: TaskExecution, stage: str) -> None:
        self.bus.publish(
            "cognition.stage",
            source="planner",
            confidence=1.0,
            task_id=task.task_id,
            goal=task.goal[:120],
            level=task.level,
            stage=stage,
            steps_total=len(task.steps),
            steps_done=sum(1 for s in task.steps if s.status == "completed"),
        )

    def validate_plan(self, task: TaskExecution, steps: list[PlanStep]) -> tuple[bool, str]:
        self.transition(task, "VALIDATION")
        task.steps = list(steps)
        ids = {s.step_id for s in steps}
        gui_count = 0
        for step in steps:
            if not step.risk or step.risk == "safe_local":
                step.risk = self.security.classify_risk(step.tool, step.args)
            # Never retry destructive actions automatically
            if step.risk == "destructive_or_sensitive":
                step.max_retries = 0
                if step.recovery_policy == "bounded_retry":
                    step.recovery_policy = "abort"
            for dep in step.depends_on:
                if dep not in ids:
                    task.error = f"Invalid dependency '{dep}' in step '{step.step_id}'"
                    self.transition(task, "FAILED", task.error)
                    return False, task.error
            if step.risk == "gui_input" or step.tool in ("describe_screen", "click_on_screen", "act_on_screen_reference"):
                gui_count += 1
        if gui_count > self.nav_budget:
            task.error = f"Plan exceeds the {self.nav_budget}-action desktop navigation safety limit."
            self.transition(task, "FAILED", task.error)
            return False, task.error
        return True, "Validated"

    def execute_plan(
        self,
        task: TaskExecution,
        executor: Callable[[str, dict[str, Any]], str],
        verifier: Any = None,
        duplicate_window_s: float = 1.0,
    ) -> TaskExecution:
        """Execute validated steps respecting dependencies, safety gates, cancellation, and verification."""
        self.transition(task, "EXECUTION")
        completed_ids: set[str] = set()
        any_failed = False

        for step in task.steps:
            if self.is_stale(task.generation):
                self.transition(task, "CANCELLED", "Stale or cancelled generation")
                return task

            if any(dep not in completed_ids for dep in step.depends_on):
                step.status = "skipped"
                step.result = "Skipped because prerequisite step did not complete."
                any_failed = True
                continue

            # Duplicate action suppression inside tight loops
            sig = step.signature()
            now = time.time()
            with self._lock:
                prev_ts = self._recent_exec_sigs.get(sig, 0.0)
                if step.risk == "destructive_or_sensitive" and now - prev_ts < max(2.0, duplicate_window_s):
                    step.status = "blocked"
                    step.result = "Duplicate irreversible action suppressed."
                    any_failed = True
                    continue

            ok_auth, reason = self.security.authorize_action(
                step.tool,
                step.args,
                risk=step.risk,
                target_app=str(step.preconditions.get("target_app", "")),
                confirmed=step.confirmed,
                expected_hwnd=step.preconditions.get("expected_hwnd"),
                live_hwnd=step.preconditions.get("live_hwnd"),
            )
            if not ok_auth:
                step.status = "blocked"
                step.result = reason
                if reason.startswith("NEEDS_CONFIRMATION"):
                    self.transition(task, "AWAITING_CONFIRMATION", reason)
                    self._finish_record(task)
                    return task
                any_failed = True
                continue

            allowed_retries = 0 if step.risk == "destructive_or_sensitive" else max(0, min(2, int(step.max_retries)))
            for attempt in range(allowed_retries + 1):
                if self.is_stale(task.generation):
                    self.transition(task, "CANCELLED", "Cancelled during step execution")
                    return task
                step.status = "running"
                step.attempts = attempt + 1
                self.bus.publish("plan.step", source="planner", step=step.as_dict())
                try:
                    raw_res = executor(step.tool, step.args)
                except Exception as exc:
                    raw_res = f"Tool error: {exc}"
                step.result = str(raw_res or "")

                if verifier is not None:
                    v_ok, v_msg = verifier.verify_step(step, step.result)
                else:
                    v_ok, v_msg = (not _looks_failed(step.result), step.result)

                step.verified = bool(v_ok)
                if v_ok:
                    step.status = "completed"
                    completed_ids.add(step.step_id)
                    with self._lock:
                        self._recent_exec_sigs[sig] = time.time()
                    break
                if attempt >= allowed_retries:
                    step.status = "failed"
                    if v_msg:
                        step.result = v_msg
                    any_failed = True
                else:
                    # Wait briefly before bounded retry
                    time.sleep(0.15)
            self.bus.publish("plan.step", source="planner", step=step.as_dict())

        self.transition(task, "VERIFICATION")
        if self.is_stale(task.generation):
            self.transition(task, "CANCELLED", "Cancelled before completion")
            return task

        if not task.steps:
            self.transition(task, "COMPLETED")
        elif len(completed_ids) == len(task.steps):
            self.transition(task, "COMPLETED")
        elif completed_ids:
            self.transition(task, "PARTIAL", "Some steps did not complete cleanly.")
        elif any_failed:
            self.transition(task, "FAILED", "All planned steps failed or were blocked.")
        else:
            self.transition(task, "COMPLETED")

        self._finish_record(task)
        return task

    def _finish_record(self, task: TaskExecution) -> None:
        with self._lock:
            self._history.append(task.as_dict())
            self._history = self._history[-40:]
            if self._active and self._active.task_id == task.task_id:
                self._active = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active": self._active.as_dict() if self._active else None,
                "generation": self._generation,
                "recent": list(self._history[-8:]),
            }


def _looks_failed(result: str) -> bool:
    low = (result or "").lower()
    return any(
        tok in low
        for tok in (
            "failed",
            "blocked:",
            "error:",
            "could not",
            "unable to",
            "did not confirm",
            "active window changed",
            "needs_confirmation",
        )
    )

