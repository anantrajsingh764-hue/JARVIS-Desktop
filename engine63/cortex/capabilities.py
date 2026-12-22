"""Metacognition & Capability Registry for JARVIS 6.1.1 CORTEX.

Tracks live runtime capabilities, permission gates, epistemic provenance types,
and honest limitation explanations when an action cannot be completed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
from typing import Any

EPISTEMIC_TYPES = frozenset({
    "confirmed_fact",
    "observation",
    "inference",
    "prediction",
    "unknown",
})


@dataclass
class EpistemicClaim:
    statement: str
    classification: str  # confirmed_fact | observation | inference | prediction | unknown
    source: str
    confidence: float
    verified: bool = False
    timestamp: float = field(default_factory=time.time)

    def __post_init__(self):
        if self.classification not in EPISTEMIC_TYPES:
            self.classification = "unknown"
        self.confidence = max(0.0, min(1.0, float(self.confidence)))


@dataclass
class CapabilityState:
    key: str
    label: str
    status: str         # available | permission_required | unavailable | not_connected | degraded
    detail: str = ""
    local_only: bool = True
    requires_permission: bool = False
    updated_at: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "detail": self.detail,
            "local_only": self.local_only,
            "requires_permission": self.requires_permission,
            "updated_at": round(self.updated_at, 3),
        }


class CapabilityRegistry:
    """Maintains an honest runtime model of what JARVIS can and cannot currently do."""

    from .interface import interface as _match
    resolve_panel = staticmethod(_match)

    def __init__(self):
        self._lock = threading.RLock()
        self._items: dict[str, CapabilityState] = {
            "interface61": CapabilityState("interface61","CORTEX 6.2 desktop","available","STARK, Aurora, Compact, local command palette"),
            "apple_music": CapabilityState("apple_music", "Apple Music control", "available", "SMTC + foreground-guarded UI"),
            "screen_inspection": CapabilityState(
                "screen_inspection",
                "Screen inspection",
                "permission_required",
                "Requires authorized screen permission",
                requires_permission=True,
            ),
            "gemini_reasoning": CapabilityState("gemini_reasoning", "Gemini reasoning", "unavailable", "Waiting for status check", local_only=False),
            "local_timers": CapabilityState("local_timers", "Local timers", "available", "Works offline"),
            "cloud_calendar": CapabilityState("cloud_calendar", "Cloud calendar", "not_connected", "No live cloud account linked", local_only=False),
            "local_calendar": CapabilityState("local_calendar", "Local calendar (.ics/.csv)", "available", "Read-only local import"),
            "desktop_automation": CapabilityState("desktop_automation", "Desktop automation", "available", "Available with foreground verification and 15-step budget"),
            "knowledge_index": CapabilityState("knowledge_index", "Personal knowledge index", "available", "Local SQLite document retrieval"),
            "jee_companion": CapabilityState("jee_companion", "JEE study companion", "available", "Local study & mock analytics"),
            "voice_pipeline": CapabilityState("voice_pipeline", "Local voice STT/TTS", "unavailable", "Initializing"),
        }

    def set_status(self, key: str, status: str, detail: str = "", **extra: Any) -> CapabilityState:
        with self._lock:
            cur = self._items.get(key)
            if cur is None:
                cur = CapabilityState(
                    key=key,
                    label=extra.get("label", key.replace("_", " ").title()),
                    status=status,
                    detail=detail,
                    local_only=bool(extra.get("local_only", True)),
                    requires_permission=bool(extra.get("requires_permission", False)),
                )
                self._items[key] = cur
            else:
                cur.status = status
                if detail:
                    cur.detail = detail
                if "local_only" in extra:
                    cur.local_only = bool(extra["local_only"])
                if "requires_permission" in extra:
                    cur.requires_permission = bool(extra["requires_permission"])
                cur.updated_at = time.time()
            return cur

    def refresh_from_runtime(self, jarvis: Any = None, security: Any = None, world: Any = None) -> dict[str, dict[str, Any]]:
        """Sync capabilities from live runtime state without blocking."""
        with self._lock:
            # Screen inspection permission state
            if security is not None:
                screen_allowed = bool(security.has_permission("screen_inspection"))
                if screen_allowed:
                    self.set_status("screen_inspection", "available", "Authorized UI Automation & on-demand OCR/vision")
                else:
                    self.set_status("screen_inspection", "permission_required", "Permission required for visual screen capture")

                auto_allowed = bool(security.has_permission("desktop_automation"))
                if security.is_emergency_stopped():
                    self.set_status("desktop_automation", "unavailable", "Paused by Emergency Stop")
                elif auto_allowed:
                    self.set_status("desktop_automation", "available", "Available with foreground verification and safeguards")
                else:
                    self.set_status("desktop_automation", "permission_required", "Desktop automation permission disabled")

            if jarvis is not None:
                brain = getattr(jarvis, "brain", None)
                if brain is not None:
                    st = brain.status()
                    prov = st.get("provider", "offline")
                    gem_cfg = bool(getattr(getattr(brain, "gemini", None), "configured", False))
                    gem_ok = bool(st.get("health", {}).get("gemini", {}).get("usable", False))
                    if gem_ok:
                        self.set_status("gemini_reasoning", "available", f"Active ({st.get('gemini_model') or 'Gemini'})", local_only=False)
                    elif gem_cfg:
                        cool = st.get("health", {}).get("gemini", {}).get("cooldown_s", 0)
                        msg = f"Cooldown ({cool}s remaining)" if cool else (st.get("issues", {}).get("gemini") or "Temporarily unavailable")
                        self.set_status("gemini_reasoning", "degraded", msg[:100], local_only=False)
                    else:
                        self.set_status("gemini_reasoning", "unavailable", "No Gemini API key configured", local_only=False)

                    net_up = True
                    if world is not None:
                        net_up = bool(world.get("system.network_available", True))
                    if prov == "offline" or not net_up:
                        self.set_status("web_search", "unavailable", "Network/cloud provider offline", local_only=False)
                    else:
                        self.set_status("web_search", "available", "Web search available", local_only=False)

                v = getattr(jarvis, "voice", None)
                if v is not None:
                    vst = str(getattr(v, "status", "") or "").split(":")[0]
                    if vst == "ready":
                        self.set_status("voice_pipeline", "available", "Faster-Whisper STT + TTS ready")
                    elif vst in ("error", "stopped", "disabled"):
                        self.set_status("voice_pipeline", "unavailable", str(getattr(v, "stage_detail", "") or vst))
                    else:
                        self.set_status("voice_pipeline", "degraded", f"State: {vst or 'starting'}")

            return self.snapshot()

    def get(self, key: str) -> CapabilityState | None:
        with self._lock:
            return self._items.get(key)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: v.as_dict() for k, v in self._items.items()}

    def report_text(self) -> str:
        snap = self.snapshot()
        lines = []
        for item in snap.values():
            st = item["status"].replace("_", " ").title()
            lines.append(f"{item['label']}: {st}" + (f" ({item['detail']})" if item.get("detail") else ""))
        return "\n".join(lines)

    @staticmethod
    def check_gap_for_intent(intent_kind: str, snap: dict[str, dict[str, Any]] | None = None) -> str | None:
        """Return an honest explanation if a requested capability is unavailable/missing."""
        if snap is None:
            return None
        if intent_kind == "cloud_calendar":
            st = snap.get("cloud_calendar", {})
            if st.get("status") != "available":
                return "Cloud calendar is not connected. You can import a local .ics or .csv calendar in Settings."
        elif intent_kind == "screen_capture":
            st = snap.get("screen_inspection", {})
            if st.get("status") == "permission_required":
                return "Screen inspection requires authorization in Privacy Centre before capturing screen contents."
        return None

