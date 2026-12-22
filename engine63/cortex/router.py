"""Six-Level Adaptive Reasoning Router (L0-L5) for JARVIS 6.1.1 CORTEX."""
from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Any

from .context_builder import CognitiveContext
from .memory_db import CortexMemoryDB

L0_PATTERNS = re.compile(
    r"^(?:"
    r"(?:pause|resume|play|stop|next|previous|skip)\s+(?:music|song|track|the\s+music)|"
    r"(?:mute|unmute|volume\s+(?:up|down|to\s+\d+)|increase\s+volume|decrease\s+volume|awaz\s+(?:kam|zyada)\s+karo)|"
    r"(?:what\s+time\s+is\s+it|time|date|today'?s?\s+date|battery(?:\s+status|\s+percentage)?|kitni\s+battery)|"
    r"(?:start\s+(?:a\s+)?\d+\s*min(?:ute)?\s+timer)|"
    r"(?:stark|aurora|compact)\s+mode"
    r")\b",
    re.I,
)

L4_ANALYSIS_RE = re.compile(
    r"\b(?:analy[sz]e\s+my\s+(?:mocks?|performance|scores?|mistakes?)|weak\s+chapters?\s+trend|"
    r"recurring\s+mistakes?|evaluate\s+my\s+progress|goal\s+trajectory|how\s+am\s+i\s+doing\s+(?:towards|in)\s+jee)\b",
    re.I,
)

L3_PLANNING_RE = re.compile(
    r"\b(?:organi[sz]e\s+(?:a\s+)?study\s+schedule|plan\s+my\s+(?:week|revision|day|study)|"
    r"open\s+.+\s+and\s+.+|first\s+.+\s+then\s+.+|compare\s+(?:multiple|several|these)\s+documents|"
    r"what\s+should\s+i\s+study\s+today)\b",
    re.I,
)

REMEMBER_CMD_RE = re.compile(r"^(?:remember\s+(?:that\s+)?|please\s+remember\s+|yaad\s+rakhna\s+)(.+)$", re.I)
FORGET_CMD_RE = re.compile(r"^(?:forget\s+(?:about\s+|that\s+)?|delete\s+memory\s+(?:about\s+)?)(.+)$", re.I)
WHAT_REMEMBER_RE = re.compile(r"\b(?:what\s+do\s+you\s+remember|my\s+preferences|what\s+did\s+i\s+(?:say|tell\s+you)|what\s+was\s+i\s+doing\s+earlier|song\s+i\s+listened\s+to)\b", re.I)
CAPABILITY_Q_RE = re.compile(r"\b(?:what\s+can\s+you\s+do|your\s+capabilities|can\s+you\s+(?:access\s+cloud\s+calendar|see\s+my\s+screen|control\s+apple\s+music))\b", re.I)


@dataclass
class RouteDecision:
    level: str            # L0 | L1 | L2 | L3 | L4 | L5
    label: str
    local_preferred: bool
    intent_kind: str
    reason: str
    confidence: float = 0.85
    context_resolution: dict[str, Any] | None = None
    clarification: str = ""
    evidence: dict | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "label": self.label,
            "local_preferred": self.local_preferred,
            "intent_kind": self.intent_kind,
            "reason": self.reason,
            "confidence": round(self.confidence, 3),
        }


class AdaptiveReasoningRouter:
    """Routes each turn across L0..L5 according to complexity, context certainty, latency & API availability."""

    def __init__(self, db: CortexMemoryDB):
        self.db = db

    def classify(
        self,
        query: str,
        ctx: CognitiveContext | None = None,
        provider_available: bool = True,
        network_available: bool = True,
    ) -> RouteDecision:
        q = (query or "").strip()
        low = re.sub(r"^(?:hey\s+)?jarvis[, ]+", "", q, flags=re.I).strip(" .!?")

        # L0: Deterministic local reflex
        from .interface import interface, reflex
        if interface(q) or reflex(q):
            return RouteDecision("L0","Local registry",True,interface(q) or reflex(q),"Exact local capability match",0.99)
        from .recall import kind
        intent=kind(q)
        if intent:return RouteDecision("L1","Local records",True,intent,"Recorded duration comparison" if intent=="study_minutes" else "Look up explicit personal records before inference",.99)
        if L0_PATTERNS.fullmatch(low):
            return RouteDecision(
                level="L0",
                label="Reflex",
                local_preferred=True,
                intent_kind="reflex",
                reason="Deterministic local command; zero cloud call needed.",
                confidence=0.95,
            )

        # L1: Explicit memory/capability/contextual reference resolution
        if ctx is not None and (ctx.clarification_prompt or ctx.resolved_action is not None):
            return RouteDecision(
                level="L1",
                label="Contextual interpretation",
                local_preferred=True,
                intent_kind="context_resolution",
                reason="Resolved against active world model and working memory.",
                confidence=max(0.55, ctx.confidence),
                context_resolution=ctx.resolved_action,
                clarification=ctx.clarification_prompt,
            )

        if REMEMBER_CMD_RE.match(low) or FORGET_CMD_RE.match(low) or WHAT_REMEMBER_RE.search(low):
            return RouteDecision(
                level="L1",
                label="Contextual memory",
                local_preferred=True,
                intent_kind="memory_query",
                reason="Handled directly against SQLite semantic/episodic store.",
                confidence=0.90,
            )

        if CAPABILITY_Q_RE.search(low):
            return RouteDecision(
                level="L1",
                label="Metacognitive capability check",
                local_preferred=True,
                intent_kind="capability_query",
                reason="Answered directly from live CapabilityRegistry.",
                confidence=0.92,
            )

        # L4: Extended analysis (mock trends, mistakes, long-term goal progress)
        if L4_ANALYSIS_RE.search(low):
            return RouteDecision(
                level="L4",
                label="Extended analysis",
                local_preferred=not provider_available or not network_available,
                intent_kind="extended_analysis",
                reason="Requires longitudinal evaluation over study/mock/goal history.",
                confidence=0.88,
            )

        # L3: Multi-step planning
        try:
            from ..brain.compound import is_compound_command
            has_multi = is_compound_command(q)
        except Exception:
            has_multi = False
        if L3_PLANNING_RE.search(low) or has_multi or low.count(" and then ") > 0 or len(low.split()) > 22:
            return RouteDecision(
                level="L3",
                label="Planning",
                local_preferred="what should i study today" in low.lower() or not (provider_available and network_available),
                intent_kind="multi_step_plan",
                reason="Multi-step objective requiring validation and verification.",
                confidence=0.84,
            )

        # L2: Standard AI reasoning / explanation / knowledge synthesis
        return RouteDecision(
            level="L2",
            label="Standard reasoning",
            local_preferred=not (provider_available and network_available),
            intent_kind="standard_reasoning",
            reason="General question, explanation, or tool-assisted request.",
            confidence=0.80,
        )

    def record_outcome(
        self,
        decision: RouteDecision,
        local_handled: bool,
        success: bool,
        verified: bool,
        t0_monotonic: float,
    ) -> None:
        ms = max(0.0, (time.monotonic() - t0_monotonic) * 1000.0)
        try:
            self.db.log_reasoning_decision(
                level=decision.level,
                local_handled=local_handled,
                intent_kind=decision.intent_kind,
                success=success,
                verified=verified,
                latency_ms=ms,
            )
        except Exception:
            pass

