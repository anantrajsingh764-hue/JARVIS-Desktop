"""Contextual Intelligence Engine & Cognitive Context Builder for JARVIS 6.1.1 CORTEX.

Resolves ambiguous follow-ups and pronoun/ordinal references by synthesizing:
  - Working memory & recent tool outcomes
  - Dynamic World Model state
  - Top-K retrieved Semantic, Episodic, and Prospective memories
  - Ordered on-screen search results / active application state
Refuses to guess silently when consequential ambiguity exists.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Any

from .memory_db import CortexMemoryDB
from .world_model import DynamicWorldModel

ORDINAL_MAP = {
    "1st": 1, "first": 1, "top": 1, "pehla": 1, "pahla": 1,
    "2nd": 2, "second": 2, "dusra": 2, "doosra": 2, "doosri": 2, "dusri": 2,
    "3rd": 3, "third": 3, "teesra": 3, "tisra": 3, "teesri": 3,
    "4th": 4, "fourth": 4, "chautha": 4, "chauthi": 4,
    "5th": 5, "fifth": 5, "panchwa": 5, "panchva": 5,
    "6th": 6, "sixth": 6,
    "last": -1,
}

ORDINAL_CMD_RE = re.compile(
    r"^(?:play|open|click|select|choose|watch|start|chalao|kholo)\s+(?:the\s+)?"
    r"(?P<ord>1st|first|top|pehla|pahla|2nd|second|dusra|doosra|doosri|dusri|"
    r"3rd|third|teesra|tisra|teesri|4th|fourth|chautha|chauthi|5th|fifth|panchwa|panchva|6th|sixth|last)"
    r"(?:\s+(?P<noun>one|result|video|lecture|link|folder|file|item|option|song|track|tab|wala|wali))?$",
    re.I,
)

WINDOW_REF_RE = re.compile(
    r"\b(?:(?:focus|switch\s+to|open|close|minimize|maximize|go\s+back\s+to|type\s+.+\s+(?:in|into)|write\s+.+\s+(?:in|into))\s+)?"
    r"(?P<ref>that\s+(?:window|app|application)|previous\s+(?:window|app|application)|pichla\s+(?:app|window)|the\s+app\s+we\s+(?:discussed|used))\b",
    re.I,
)

CONTINUE_WORK_RE = re.compile(
    r"^(?:continue|resume)\s+(?:yesterday'?s?\s+work|where\s+we\s+left\s+off|that\s+task|my\s+work|unfinished\s+task|my\s+study(?:\s+session)?)\s*[.!?]*$",
    re.I,
)


@dataclass
class CognitiveContext:
    query: str
    world_summary: str
    relevant_semantic: list[dict[str, Any]] = field(default_factory=list)
    relevant_episodes: list[dict[str, Any]] = field(default_factory=list)
    pending_prospective: list[dict[str, Any]] = field(default_factory=list)
    active_goals: list[dict[str, Any]] = field(default_factory=list)
    resolved_action: dict[str, Any] | None = None
    clarification_prompt: str = ""
    confidence: float = 0.0

    def prompt_block(self, max_chars: int = 1600) -> str:
        lines = []
        if self.world_summary:
            lines.append(f"World: {self.world_summary}")
        if self.relevant_semantic:
            sem = "; ".join(
                f"{r['fact_text']} [{r['provenance']}, c={r['confidence']:.2f}]"
                for r in self.relevant_semantic[:5]
            )
            lines.append(f"Memories: {sem}")
        if self.relevant_episodes:
            ep = "; ".join(f"{r['summary']} ({r['outcome']})" for r in self.relevant_episodes[:4])
            lines.append(f"Recent experience: {ep}")
        if self.pending_prospective:
            pr = "; ".join(r["title"] for r in self.pending_prospective[:3])
            lines.append(f"Pending commitments: {pr}")
        if self.active_goals:
            gl = "; ".join(f"{g['title']} ({g['progress_pct']:.0f}%)" for g in self.active_goals[:3])
            lines.append(f"Active goals: {gl}")
        if self.resolved_action:
            lines.append(f"Resolved reference: {self.resolved_action}")
        return "\n".join(lines)[:max_chars]


class ContextBuilder:
    """Combines working memory, world model, recent searches, and SQLite memory for reference resolution."""

    def __init__(self, db: CortexMemoryDB, world: DynamicWorldModel, goal_mgr: Any = None):
        self.db = db
        self.world = world
        self.goal_mgr = goal_mgr

    def build(self, query: str) -> CognitiveContext:
        q = (query or "").strip()
        world_snap = self.world.snapshot()
        sem = self.db.query_semantic(q, limit=6)
        ep = self.db.query_episodes(q, limit=5)
        prosp = self.db.get_prospective("pending", limit=4)
        goals = self.goal_mgr.list_goals("active", limit=3) if self.goal_mgr is not None else []

        resolved, clarify, conf = self._resolve_references(q, world_snap, ep, prosp)
        return CognitiveContext(
            query=q,
            world_summary=self.world.prompt_brief(),
            relevant_semantic=sem,
            relevant_episodes=ep,
            pending_prospective=prosp,
            active_goals=goals,
            resolved_action=resolved,
            clarification_prompt=clarify,
            confidence=conf,
        )

    def _resolve_references(
        self,
        q: str,
        world_snap: dict[str, Any],
        episodes: list[dict[str, Any]],
        prospective: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, str, float]:
        low = q.lower().strip(" .!?")

        # 1. Explicit ordinal search result ("play the second one", "open the third result", "dusra wala chalao")
        m_ord = ORDINAL_CMD_RE.match(low)
        if m_ord:
            ord_word = m_ord.group("ord").lower()
            idx = ORDINAL_MAP.get(ord_word, 1)
            noun = (m_ord.group("noun") or "result").lower()
            conv = world_snap.get("conversation", {})
            search_q = conv.get("last_search_query", "")
            results = conv.get("last_search_results") or []
            active_app = world_snap.get("active_application", "")
            ref_app = conv.get("referenced_application", "")
            if "jarvis" in active_app.lower() or "cortex" in active_app.lower():
                import time
                prev=next((r for r in reversed(world_snap.get("recent_applications",[])) if time.time()-r.get("ts",0)<180 and not re.search("jarvis|cortex",r.get("app",""),re.I)),{})
                active_app="youtube" if "youtube" in prev.get("title","").lower() else prev.get("app","").lower()

            # Also consult working memory & existing context_engine search state if fresh
            wm_search_app = self.db.get_working_value("last_search_app", "")
            wm_search_q = self.db.get_working_value("last_search_query", "")
            target_app = ""
            if noun in ("song", "track"):
                target_app = "apple music" if active_app == "apple music" or ref_app == "apple music" else (ref_app or active_app or "apple music")
            elif noun in ("video", "lecture"):
                target_app = "youtube"
            else:
                if wm_search_app in ("youtube", "explorer", "chrome", "edge"):
                    target_app = wm_search_app
                elif ref_app in ("youtube", "explorer", "chrome", "edge", "google", "bing"):
                    target_app = ref_app
                elif active_app in ("youtube", "explorer", "chrome", "edge", "apple music"):
                    target_app = active_app

            if target_app:
                return ({
                    "kind": "ordinal_select",
                    "target_app": target_app,
                    "ordinal": idx,
                    "search_query": search_q or wm_search_q,
                    "candidates_count": len(results),
                }, "", 0.90)
            return (None, "Which app or list do you want me to select that result from?", 0.35)

        # 2. "that window" / "previous app" resolution
        m_win = WINDOW_REF_RE.search(low)
        if m_win:
            recent_apps = world_snap.get("recent_applications", [])
            wm_app = self.db.get_working_value("last_target_app", "")
            wm_hwnd = self.db.get_working_value("last_target_hwnd", "")
            ref_phrase = m_win.group("ref").lower()

            if "previous" in ref_phrase or "pichla" in ref_phrase:
                if len(recent_apps) >= 2:
                    prev_entry = recent_apps[-2]
                    return ({
                        "kind": "target_window",
                        "target_app": prev_entry.get("app", ""),
                        "hwnd": prev_entry.get("hwnd", 0),
                        "title": prev_entry.get("title", ""),
                    }, "", 0.88)
            if wm_app or recent_apps:
                chosen = recent_apps[-1] if recent_apps else {"app": wm_app, "hwnd": int(wm_hwnd or 0)}
                return ({
                    "kind": "target_window",
                    "target_app": wm_app or chosen.get("app", ""),
                    "hwnd": int(wm_hwnd or chosen.get("hwnd", 0) or 0),
                    "title": chosen.get("title", ""),
                }, "", 0.86)
            return (None, "Which application or window are you referring to?", 0.25)

        # 3. "Continue yesterday's work" / "Resume unfinished task"
        if CONTINUE_WORK_RE.match(low):
            if "study" in low:
                return ({"kind": "resume_study"}, "", 0.92)
            tasks = [p for p in prospective if p.get("kind") in ("task", "unfinished_task", "study_task")]
            if len(tasks) == 1:
                return ({
                    "kind": "resume_prospective",
                    "item": tasks[0],
                }, "", 0.88)
            if len(tasks) > 1:
                # If titles are distinct and ask was broad ("yesterday's work"), ask clarification rather than guessing wrong task
                names = ", ".join(t["title"][:45] for t in tasks[:3])
                return (
                    {"kind": "ambiguous_tasks", "items": tasks[:3]},
                    f"You have multiple unfinished tasks: {names}. Which one would you like to continue?",
                    0.50,
                )
            if episodes:
                return ({"kind": "resume_episode", "episode": episodes[0]}, "", 0.72)

        return (None, "", 0.0)

