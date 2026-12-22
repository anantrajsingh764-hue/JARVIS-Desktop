"""Unified CORTEX Cognitive Runtime Coordinator for JARVIS 6.1.1."""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

from .capabilities import CapabilityRegistry
from .consolidation import MemoryConsolidator
from .context_builder import CognitiveContext, ContextBuilder
from .event_bus import CognitiveEventBus
from .goals import GoalManager
from .jee_companion import JeeCompanion
from .knowledge import KnowledgeEngine
from .memory_db import CortexMemoryDB
from .perception import PerceptionEngine
from .proactive import OpportunityEvaluator
from .planner import TaskPlanner
from .router import (
    AdaptiveReasoningRouter,
    FORGET_CMD_RE,
    REMEMBER_CMD_RE,
    RouteDecision,
    WHAT_REMEMBER_RE,
)
from .security import SecurityEngine
from .verification import ReflectionEngine, ResultVerifier
from .world_model import DynamicWorldModel

log = logging.getLogger("cortex.runtime")

_GLOBAL_LOCK = threading.RLock()
_INSTANCE: "CortexRuntime | None" = None


class CortexRuntime:
    """Orchestrates Perception -> World Model -> Context -> Router -> Planner -> Verification -> Reflection -> Memory."""

    def __init__(self, db_path: str | None = None):
        self.bus = CognitiveEventBus()
        self.db = CortexMemoryDB(db_path=db_path)
        self.capabilities = CapabilityRegistry()
        self.perception = PerceptionEngine(self.bus)
        self.world = DynamicWorldModel(self.bus)
        self.security = SecurityEngine(self.db)
        self.consolidator = MemoryConsolidator(self.db, self.bus)
        self.goals = GoalManager(self.db)
        self.context_builder = ContextBuilder(self.db, self.world, self.goals)
        self.router = AdaptiveReasoningRouter(self.db)
        self.planner = TaskPlanner(self.bus, self.security)
        self.verifier = ResultVerifier()
        self.reflection = ReflectionEngine(self.db)
        self.proactive = OpportunityEvaluator(self.db, self.bus)
        self.knowledge = KnowledgeEngine(self.db)
        self.jee = JeeCompanion()
        self._jarvis: Any = None
        self._started = False
        self._listeners61=None
        self._next_suggest61=0.
        self.bus.subscribe(self._suggest61,kind="perception.system")
        self._last_decision: dict[str, Any] = {}
        self._last_reflection: dict[str, Any] = {}
        self._last_stage: str = "IDLE"
        self.bus.subscribe(self._track_stage, kind="cognition.stage")

    def _suggest61(self,ev):
        # Piggyback on an existing local observation. No additional polling thread.
        if not self._started or time.monotonic()<self._next_suggest61:return
        self._next_suggest61=time.monotonic()+60
        if not self.proactive.enabled or self.security.is_emergency_stopped() or not self.security.has_permission("proactive_alerts"):return
        from ..tools import study
        from .proactive import in_quiet_window
        j=self._jarvis
        if in_quiet_window(self.proactive.quiet_hours) or getattr(getattr(getattr(j,"settings",None),"alerts",None),"dnd",False):return
        self.proactive.evaluate(self.world.snapshot(),study.snapshot(),self.capabilities.snapshot(),
                                speaking_now=getattr(getattr(j,"bus",None),"state","") in ("listening","speaking"))
    def _track_stage(self, ev) -> None:
        st = ev.payload.get("stage")
        if st:
            self._last_stage = str(st)

    def attach(self, jarvis: Any, start_loops: bool = True) -> None:
        self._jarvis = jarvis
        self.perception.attach(jarvis, self.security)
        self.capabilities.refresh_from_runtime(jarvis, self.security, self.world)
        if jarvis is not None and getattr(jarvis, "bus", None) is not None:
            def _fwd(ev) -> None:
                try:
                    if ev.kind == "cognition.stage":
                        jarvis.bus.publish("cortex_stage", **ev.payload)
                    elif ev.kind == "proactive.suggestion":
                        jarvis.bus.publish("cortex_suggestion", **ev.payload)
                except Exception:
                    pass
            self.bus.set_forwarder(_fwd)
            try:
                if jarvis.bus is not self._listeners61:
                    jarvis.bus.on(self._on_jarvis_event)
                    self._listeners61=jarvis.bus
            except Exception:
                pass
        if start_loops and not self._started:
            self._started = True
            self.perception.start_background(jarvis)
            self.consolidator.start_background(interval_s=300.0)

    def stop(self) -> None:
        self.perception.stop()
        self.consolidator.stop()
        self._started = False

    def _on_jarvis_event(self, ev: dict[str, Any]) -> None:
        kind = ev.get("type")
        if kind == "music":
            self.perception.observe_media_state(
                app=str(ev.get("app") or "Apple Music"),
                title=str(ev.get("title") or ""),
                artist=str(ev.get("artist") or ""),
                playing=bool(ev.get("playing", False)),
                shuffle=ev.get("shuffle"),
            )
        elif kind == "ai":
            self.capabilities.refresh_from_runtime(self._jarvis, self.security, self.world)

    # ------------------------------------------------------------------
    # Turn cognition hooks called by Brain.process
    # ------------------------------------------------------------------
    def prepare_turn(self, query: str) -> tuple[CognitiveContext, RouteDecision]:
        self.perception.observe_foreground_once()
        ws = self.world.snapshot()
        ctx = self.context_builder.build(query)
        sys_info = ws.get("system", {})
        dec = self.router.classify(
            query,
            ctx=ctx,
            provider_available=bool(sys_info.get("provider_available", True)),
            network_available=bool(sys_info.get("network_available", True)),
        )
        self._last_decision = dec.as_dict()
        self.bus.publish("cognition.stage", source="router", stage="CONTEXT_RESOLUTION", level=dec.level, goal=query[:100])
        self.db.set_working("last_query", query, category="turn", source="user", ttl_s=1800.0)
        return ctx, dec

    def try_local_cognitive_answer(self, query: str, ctx: CognitiveContext, dec: RouteDecision) -> str | None:
        """Handle unambiguous L1 cognitive/memory/capability/JEE queries locally without cloud latency."""
        low = re.sub(r"^(?:hey\s+)?jarvis[, ]+", "", (query or "").strip(), flags=re.I).strip(" .!?")

        if self.security.is_emergency_stopped():
            return "Emergency stop is active. Reset it in CORTEX Privacy Centre before running actions."

        if dec.intent_kind in ("subject_preference","study_minutes","personal_fact"):
            from .recall import answer
            result,dec.evidence=answer(self.db,query,dec.intent_kind,self.goals)
            dec.evidence["expected"]=result
            return result
        # Explicit user clarification when consequential ambiguity detected
        if dec.clarification:
            return dec.clarification

        # Capability awareness question
        if dec.intent_kind == "capability_query":
            self.capabilities.refresh_from_runtime(self._jarvis, self.security, self.world)
            snap = self.capabilities.snapshot()
            if "cloud calendar" in low:
                st = snap["cloud_calendar"]
                return f"{st['label']} ({st['status'].replace('_', ' ')}): {st['detail']}."
            if "screen" in low:
                st = snap["screen_inspection"]
                return f"{st['label']}: {st['status'].replace('_', ' ')}. {st['detail']}"
            lines = [f"{v['label']}: {v['status'].replace('_', ' ')}" for v in list(snap.values())[:7]]
            return "Current capabilities — " + "; ".join(lines) + "."

        # Explicit remember / forget / inspect preference commands
        m_rem = REMEMBER_CMD_RE.match(low)
        if m_rem:
            fact = m_rem.group(1).strip()
            cat = "preference" if any(w in fact.lower() for w in ("prefer", "favorite", "favourite", "like", "always", "never", "theme", "app")) else "fact"
            from .recall import subject_value
            if subject_value(fact):cat="preference"
            kname = "" if subject_value(fact) else _extract_pref_key(fact)
            ok, msg, rid = self.db.add_semantic(fact, category=cat, key_name=kname, provenance="explicit_user", confidence=1.0, source="user_command")
            if rid and cat=="preference":self.db.set_working("pref61",str(rid),ttl_s=900)
            return msg if ok or "Sensitive" in msg or "disabled" in msg else "I already have that noted."

        m_fgt = FORGET_CMD_RE.match(low)
        if m_fgt:
            about = m_fgt.group(1).strip()
            if about.lower()=="preference":
                rid=self.db.get_working_value("pref61")
                if not rid:return "Which preference? Select one in Cortex Memory."
                return "Confirm deletion in Cortex Memory for the recent preference."
            if about.lower() in ("everything","all","all memories") or any(ch in about for ch in "%_"):
                return "For bulk removal use the confirmation in Cortex Memory."
            matches=[x for x in self.db.query_semantic(about) if about.lower() in x["fact_text"].lower()]
            if len(matches)>1:return "Multiple records match. Select one in Cortex Memory."
            removed = self.db.delete_semantic(matches[0]["id"]) if matches else 0
            return f"Removed {removed} matching memory record(s)." if removed else f"I didn't find any saved memory matching '{about}'."

        if WHAT_REMEMBER_RE.search(low):
            low=low.lower()
            if "what was i doing earlier" in low or "earlier" in low:
                eps = self.db.query_episodes("", limit=4)
                if eps:
                    return "Earlier you were working on: " + "; ".join(e["summary"] for e in eps[:3]) + "."
                return "I don't have recent completed activities recorded yet."
            if "song i listened to" in low or "music" in low:
                eps = self.db.query_episodes("music play song", kind="music", limit=4)
                if eps:
                    return "Recent music from memory: " + "; ".join(e["summary"] for e in eps[:3]) + "."
                return "I don't have previous song playback logged in episodic memory yet."
            topic = re.search(r"about (?:my )?(.+)$",low,re.I)
            sem = self.db.query_semantic(topic[1] if topic else "", limit=6)
            if topic and not sem:return "No saved memory about that topic."
            if sem:
                return "Here is what I remember: " + "; ".join(s["fact_text"] for s in sem[:5]) + "."
            return "I don't have any saved preferences or facts right now."

        # Context resolution for "resume my study session" / "continue yesterday's work" / "what should i study today"
        if "what should i study today" in low:
            from ..tools import study
            snap = study.snapshot()
            raw = study._load()
            goals = self.goals.list_goals("active", limit=5)
            rec = self.jee.recommend_today(snap, raw, goals)
            return rec["summary"]

        if ctx.resolved_action:
            kind = ctx.resolved_action.get("kind")
            if kind == "resume_prospective":
                it = ctx.resolved_action["item"]
                return f"Your pending task is '{it['title']}'. Say 'start' or tell me what step to do next."
            if kind == "resume_study":
                from ..tools import study
                return str(study.study_timer("status"))
            if kind == "target_window":
                hwnd = int(ctx.resolved_action.get("hwnd") or 0)
                t_app = ctx.resolved_action.get("target_app") or ""
                # Handle "open that window" / "switch to that window" / "close that window" cleanly
                if hwnd and re.match(r"^(?:open|focus|switch\s+to|go\s+back\s+to|show)\s+", low):
                    try:
                        from .. import winapi
                        if winapi.activate_and_verify(hwnd):
                            return f"Switched back to {t_app or 'that window'}."
                        return f"Could not focus {t_app or 'that window'}; bring it forward manually."
                    except Exception:
                        pass

        # Offline graceful degradation for local knowledge queries
        if "in my notes" in low or "from my notes" in low or "from my documents" in low:
            hits = self.knowledge.search(low, limit=3)
            if hits:
                top = hits[0]
                return f"From '{top['title']}' (chunk {top['chunk_index']+1}): {top['snippet']}"
            return "I didn't find a matching passage in your imported knowledge documents."

        return None

    def finish_turn(
        self,
        query: str,
        reply: str,
        dec: RouteDecision,
        tools_used: list[str],
        local_handled: bool,
        t0_mono: float,
        cloud_calls: int = 0,
    ) -> None:
        latency_s = max(0.0, time.monotonic() - t0_mono)
        evidence=dict(dec.evidence or {})
        expected=evidence.pop("expected",None)
        verified=bool(evidence.get("answer_verified") and expected==reply)
        correctness=evidence.get("factual_correctness","unknown")
        if expected and expected!=reply:correctness="unverified"
        if dec.intent_kind=="subject_preference":
            from .recall import answer,norm,SCIENCE
            _,fresh=answer(self.db,query,dec.intent_kind)
            value=fresh.get("subject")
            if not value or evidence.get("subject")!=value:verified=False
            contradicted=value and ((set(norm(reply or "").split())&SCIENCE)-{value} or re.search(r"not enough|haven.t logged enough|don.t know|no saved|no record|can.t determine",reply or "",re.I))
            if contradicted:
                verified=False
                correctness="contradicted_by_explicit_memory"
        if not verified and correctness=="supported_by_records":correctness="unverified"
        results=getattr(getattr(self._jarvis,"brain",None),"_results61",[])
        tool_ok=(not any(failed for _,failed in results)) if tools_used and [x[0] for x in results]==tools_used else None
        success=bool(reply and not any(x in reply.lower() for x in ("failed","could not","unable to","blocked:","offline","timed out","budget exhausted")))
        visual = getattr(getattr(self._jarvis,"brain",None),"_last_visual_result",None)
        if tools_used == ["opensky_fusion"] and isinstance(visual,dict):
            success = bool(visual.get("ok"))
            tool_ok = "Executed" in visual["events"] if "Attempted" in visual["events"] else None
            evidence.update(action_status=visual["status"],action_verified=visual["verified"],
                            action_events=visual["events"],action_count=visual["action_count"])
        failure_note="" if success else "Execution incomplete"
        if correctness=="contradicted_by_explicit_memory":failure_note="Conflict with explicit memory"
        evidence.update(execution_success=success,tool_success=tool_ok,answer_verified=verified,factual_correctness=correctness)
        self.router.record_outcome(dec, local_handled=local_handled, success=success, verified=verified, t0_monotonic=t0_mono)

        if self.db.enabled:
            ep_kind = "conversation"
            if any("music" in t or "play_music" in t for t in tools_used):
                ep_kind = "music"
            elif tools_used:
                ep_kind = "task"
            self.db.record_episode(
                kind=ep_kind,
                summary=f"{query[:120]} -> {reply[:140]}",
                detail={"tools": tools_used[-6:], "level": dec.level, "intent":dec.intent_kind, **evidence},
                outcome="success" if success else "failed",
                source="cortex.turn",
                confidence=0.92 if verified else 0.65,
                verified=verified,
            )

        if tools_used or failure_note or latency_s > 10.0:
            self._last_reflection = self.reflection.reflect(
                task_name=tools_used[-1] if tools_used else dec.intent_kind,
                outcome="success" if success else "failed",
                tools_used=tools_used,
                result_verified=verified,
                initial_failure=failure_note,
                latency_s=latency_s,
                cloud_calls=cloud_calls,
                trigger_pattern=query[:80],
            )
        self.world.update_conversation(command=query)
        self.bus.publish(
            "cognition.stage",
            source="reflection",
            stage="COMPLETED" if success else "FAILED",
            level=dec.level,
            goal=query[:100],
            verified=verified,
        )

    def ui_snapshot(self, search_q: str = "", tab: str = "all") -> dict[str, Any]:
        """Structured real-telemetry payload for STARK CORTEX Intelligence Centre UI."""
        self.capabilities.refresh_from_runtime(self._jarvis, self.security, self.world)
        world = self.world.snapshot()
        counts = self.db.counts()
        r_stats = self.db.reasoning_stats()
        sem = self.db.query_semantic(search_q, limit=16)
        ep = self.db.query_episodes(search_q, limit=8)
        procs = self.db.find_procedure("", "")
        prosp = self.db.get_prospective("pending", limit=8)
        goals = self.goals.list_goals("all", limit=12)
        docs = self.knowledge.list_documents()
        refls = self.reflection.recent_reflections(limit=6)
        audit = self.security.recent_audit(limit=10)
        return {
            "tab": tab,
            "world": world,
            "stage": self._last_stage,
            "last_decision": dict(self._last_decision),
            "last_reflection": dict(self._last_reflection),
            "plan": self.planner.snapshot(),
            "memory": {
                "counts": counts,
                "semantic": sem,
                "episodic": ep,
                "working": self.db.get_working()[:6],
                "procedural": procs,
                "prospective": prosp,
                "consolidation": self.consolidator.last_report,
            },
            "goals": goals,
            "diagnostics": r_stats,
            "capabilities": self.capabilities.snapshot(),
            "reflections": refls,
            "proactive": self.proactive.status(),
            "knowledge": docs,
            "permissions": self.security.permissions_snapshot(),
            "emergency_stopped": self.security.is_emergency_stopped(),
            "excluded_apps": self.perception.get_excluded_apps(),
            "observation_history": self.perception.recent_history(limit=10),
            "audit": audit,
        }


def _extract_pref_key(fact: str) -> str:
    low = fact.lower()
    if "apple music" in low or "spotify" in low or "youtube music" in low:
        return "pref:music_app"
    if "chrome" in low or "edge" in low or "brave" in low or "firefox" in low:
        return "pref:browser"
    m = re.match(r"^(?:i\s+prefer|my\s+favorite|my\s+favourite|always\s+use)\s+([a-z0-9 _-]{2,28})\s+(?:is|for|as)\b", low)
    if m:
        return "pref:" + re.sub(r"\s+", "_", m.group(1).strip())
    return ""


def get_cortex() -> CortexRuntime:
    global _INSTANCE
    with _GLOBAL_LOCK:
        if _INSTANCE is None:
            _INSTANCE = CortexRuntime()
        return _INSTANCE


def reset_cortex_for_tests(db_path: str | None = None) -> CortexRuntime:
    global _INSTANCE
    with _GLOBAL_LOCK:
        if _INSTANCE is not None:
            _INSTANCE.stop()
        _INSTANCE = CortexRuntime(db_path=db_path)
        return _INSTANCE

