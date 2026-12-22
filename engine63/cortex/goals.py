"""Persistent Goal-Oriented Intelligence Manager for JARVIS 6.1.1 CORTEX."""
from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from .memory_db import CortexMemoryDB, is_sensitive

VALID_STATUSES = ("active", "paused", "completed", "abandoned")


class GoalManager:
    """Manages persistent user goals, milestones, dependencies, real evidence, and progress."""

    def __init__(self, db: CortexMemoryDB):
        self.db = db

    def create_goal(
        self,
        title: str,
        description: str = "",
        success_criteria: str = "",
        priority: int = 2,
        deadline: str = "",
        milestones: list[dict[str, Any]] | list[str] | None = None,
        dependencies: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()[:180]
        if not clean_title or is_sensitive(clean_title):
            raise ValueError("Goal title is invalid or contains sensitive data.")
        gid = uuid.uuid4().hex[:8]
        ms_norm: list[dict[str, Any]] = []
        for idx, m in enumerate(milestones or []):
            if isinstance(m, str):
                ms_norm.append({"id": f"m{idx+1}", "title": m.strip()[:120], "done": False})
            elif isinstance(m, dict) and m.get("title"):
                ms_norm.append({
                    "id": str(m.get("id") or f"m{idx+1}"),
                    "title": str(m["title"])[:120],
                    "done": bool(m.get("done", False)),
                })
        done_cnt = sum(1 for m in ms_norm if m.get("done"))
        pct = round((done_cnt / len(ms_norm)) * 100.0, 1) if ms_norm else 0.0
        now = time.time()
        with self.db._lock, self.db._connect() as conn:
            conn.execute(
                "INSERT INTO goals "
                "(id, title, description, success_criteria, priority, deadline, milestones_json, dependencies_json, "
                "progress_pct, evidence_json, next_action, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, 'active', ?, ?)",
                (
                    gid,
                    clean_title,
                    (description or clean_title)[:300],
                    (success_criteria or clean_title)[:240],
                    max(1, min(5, int(priority or 2))),
                    (deadline or "").strip()[:40],
                    json.dumps(ms_norm, ensure_ascii=False),
                    json.dumps(list(dependencies or []), ensure_ascii=False),
                    pct,
                    ms_norm[0]["title"] if ms_norm else "Define first milestone",
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_goal(gid) or {}

    def get_goal(self, goal_id: str) -> dict[str, Any] | None:
        with self.db._lock, self.db._connect() as conn:
            row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
        return self._decode(row) if row else None

    def list_goals(self, status: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self.db._lock, self.db._connect() as conn:
            if status and status != "all":
                rows = conn.execute(
                    "SELECT * FROM goals WHERE status=? ORDER BY priority ASC, updated_at DESC LIMIT ?",
                    (status, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM goals ORDER BY (CASE status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 WHEN 'completed' THEN 2 ELSE 3 END), priority ASC, updated_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [self._decode(r) for r in rows]

    def set_status(self, goal_id: str, status: str) -> dict[str, Any] | None:
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid goal status: {status}")
        with self.db._lock, self.db._connect() as conn:
            cur = conn.execute(
                "UPDATE goals SET status=?, updated_at=? WHERE id=?",
                (status, time.time(), goal_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_goal(goal_id)

    def complete_milestone(self, goal_id: str, milestone_id_or_title: str) -> dict[str, Any] | None:
        g = self.get_goal(goal_id)
        if not g:
            return None
        q = (milestone_id_or_title or "").strip().lower()
        ms = list(g.get("milestones", []))
        changed = False
        for m in ms:
            if m.get("id", "").lower() == q or q in m.get("title", "").lower():
                m["done"] = True
                changed = True
                break
        if not changed and ms:
            for m in ms:
                if not m.get("done"):
                    m["done"] = True
                    changed = True
                    break
        if not changed:
            return g
        done_cnt = sum(1 for m in ms if m.get("done"))
        pct = round((done_cnt / len(ms)) * 100.0, 1) if ms else g.get("progress_pct", 0.0)
        next_m = next((m["title"] for m in ms if not m.get("done")), "All milestones complete")
        new_status = "completed" if ms and done_cnt == len(ms) else g.get("status", "active")
        with self.db._lock, self.db._connect() as conn:
            conn.execute(
                "UPDATE goals SET milestones_json=?, progress_pct=?, next_action=?, status=?, updated_at=? WHERE id=?",
                (json.dumps(ms, ensure_ascii=False), pct, next_m, new_status, time.time(), goal_id),
            )
            conn.commit()
        return self.get_goal(goal_id)

    def add_milestone(self, goal_id: str, milestone_title: str) -> dict[str, Any] | None:
        g = self.get_goal(goal_id)
        if not g or not milestone_title.strip():
            return g
        ms = list(g.get("milestones", []))
        ms.append({"id": f"m{len(ms)+1}", "title": milestone_title.strip()[:120], "done": False})
        done_cnt = sum(1 for m in ms if m.get("done"))
        pct = round((done_cnt / len(ms)) * 100.0, 1)
        next_m = next((m["title"] for m in ms if not m.get("done")), "")
        with self.db._lock, self.db._connect() as conn:
            conn.execute(
                "UPDATE goals SET milestones_json=?, progress_pct=?, next_action=?, updated_at=? WHERE id=?",
                (json.dumps(ms, ensure_ascii=False), pct, next_m, time.time(), goal_id),
            )
            conn.commit()
        return self.get_goal(goal_id)

    def record_progress(
        self,
        goal_id: str,
        evidence_note: str,
        progress_pct: float | None = None,
        next_action: str | None = None,
    ) -> dict[str, Any] | None:
        g = self.get_goal(goal_id)
        if not g:
            return None
        ev = list(g.get("evidence", []))
        clean_note = (evidence_note or "").strip()[:220]
        if clean_note and not is_sensitive(clean_note):
            ev.append({"note": clean_note, "ts": time.time()})
            ev = ev[-20:]
        pct = g.get("progress_pct", 0.0) if progress_pct is None else max(0.0, min(100.0, float(progress_pct)))
        nxt = g.get("next_action", "") if next_action is None else next_action.strip()[:160]
        st = "completed" if pct >= 100.0 and g.get("status") == "active" else g.get("status", "active")
        with self.db._lock, self.db._connect() as conn:
            conn.execute(
                "UPDATE goals SET evidence_json=?, progress_pct=?, next_action=?, status=?, updated_at=? WHERE id=?",
                (json.dumps(ev, ensure_ascii=False), round(pct, 1), nxt, st, time.time(), goal_id),
            )
            conn.commit()
        return self.get_goal(goal_id)

    def delete_goal(self, goal_id: str) -> bool:
        with self.db._lock, self.db._connect() as conn:
            cur = conn.execute("DELETE FROM goals WHERE id=?", (goal_id,))
            conn.commit()
            return cur.rowcount > 0

    def evaluate_jee_goal_evidence(self, goal_id: str, study_snapshot: dict[str, Any]) -> dict[str, Any] | None:
        """Update a JEE score goal from REAL study mock records & sessions (never fabricates data)."""
        g = self.get_goal(goal_id)
        if not g:
            return None
        mocks = list(study_snapshot.get("recent_mocks") or [])
        weak = list(study_snapshot.get("weak_chapters") or [])
        today_m = int(study_snapshot.get("today_minutes", 0))

        m_target = re.search(r"(\d{2,3})\s*(?:marks|/ ?300)?", g["title"] + " " + g["success_criteria"], re.I)
        target_score = float(m_target.group(1)) if m_target else 180.0
        target_score = max(100.0, min(300.0, target_score))

        if not mocks:
            return self.record_progress(
                goal_id,
                f"Verified study data: 0 mock tests logged yet ({today_m} min studied today).",
                progress_pct=g.get("progress_pct", 0.0),
                next_action=f"Take or log a mock test to benchmark progress toward {int(target_score)}/300.",
            )

        latest = mocks[-1]
        latest_score = float(latest.get("score", 0.0))
        prev_score = float(mocks[-2].get("score", latest_score)) if len(mocks) >= 2 else latest_score
        delta = round(latest_score - prev_score, 1)
        pct = round(max(0.0, min(100.0, (latest_score / target_score) * 100.0)), 1)
        gap = round(target_score - latest_score, 1)
        trend = f" (+{delta} vs previous mock)" if len(mocks) >= 2 and delta >= 0 else (f" ({delta} vs previous mock)" if len(mocks) >= 2 else "")
        weak_str = ", ".join(weak[:3]) if weak else "core syllabus gaps"
        next_act = (
            f"Target met ({int(latest_score)} >= {int(target_score)}): maintain accuracy with timed mixed sets."
            if gap <= 0
            else f"Close {gap:.0f}-mark gap to {int(target_score)}/300 by revising {weak_str}."
        )
        ev_note = f"Latest mock '{latest.get('name', 'Mock')}': {latest_score}/{latest.get('max_score', 300)}{trend}; weak: {weak_str}."
        return self.record_progress(goal_id, ev_note, progress_pct=pct, next_action=next_act)

    @staticmethod
    def _decode(row) -> dict[str, Any]:
        d = dict(row)
        for key, out_key in (("milestones_json", "milestones"), ("dependencies_json", "dependencies"), ("evidence_json", "evidence")):
            try:
                d[out_key] = json.loads(d.pop(key) or "[]")
            except Exception:
                d[out_key] = []
        return d

