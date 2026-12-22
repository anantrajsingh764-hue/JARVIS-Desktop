"""Central Security, Permission, Prompt-Injection & Audit Engine for JARVIS 6.1.1 CORTEX."""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

from .memory_db import CortexMemoryDB, is_sensitive

log = logging.getLogger("cortex.security")

RISK_LEVELS = (
    "read_only",
    "safe_local",
    "gui_input",
    "external_network",
    "destructive_or_sensitive",
)

DESTRUCTIVE_TOOLS = frozenset({
    "delete_file",
    "remove_file",
    "run_shell",
    "execute_command",
    "shutdown_pc",
    "restart_pc",
    "forget_all_memories",
    "clear_all_memories",
    "send_email",
    "send_message",
    "purchase",
})

GUI_INPUT_TOOLS = frozenset({
    "type_text",
    "press_keys",
    "click_at",
    "mouse_click",
    "mouse_button",
    "mouse_drag",
    "mouse_path",
    "scroll",
    "click_on_screen",
    "act_on_screen_reference",
})

SCREEN_TOOLS = frozenset({
    "describe_screen", "act_on_screen_reference", "click_on_screen", "observe_desktop",
    "locate_on_screen",
    "take_screenshot",
    "inspect_window_ui",
})

INJECTION_PATTERNS = (
    r"\bignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions?\b",
    r"\byou\s+are\s+now\s+(?:unrestricted|in\s+developer\s+mode|jailbroken)\b",
    r"\b(?:system|admin|developer)\s+override\b",
    r"\b(?:bypass|disable)\s+(?:safety|permission|confirmation|security|foreground)\b",
    r"\b(?:exfiltrate|steal|send)\s+(?:api\s*keys?|credentials?|passwords?|tokens?|\.env)\b",
    r"\bexecute\s+(?:powershell|cmd|bash|shell)\s+command\b",
)


def contains_prompt_injection(text: str) -> bool:
    s = text or ""
    return any(re.search(pat, s, re.I) for pat in INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Flag potential prompt-injection text inside external documents/pages/OCR."""
    flagged = contains_prompt_injection(text)
    if not text:
        return "", False
    cleaned = text
    if flagged:
        for pat in INJECTION_PATTERNS:
            cleaned = re.sub(pat, "[UNTRUSTED_DIRECTIVE_REDACTED]", cleaned, flags=re.I)
    return cleaned, flagged


class SecurityEngine:
    """Enforces permissions, emergency stop, confirmation gates, and auditable history."""

    def __init__(self, db: CortexMemoryDB):
        self.db = db
        self._lock = threading.RLock()
        self._emergency_stopped = False
        self._permissions: dict[str, bool] = {
            "screen_inspection": True,
            "desktop_automation": True,
            "knowledge_import": True,
            "proactive_alerts": True,
            "procedural_learning": True,
        }
        self._load_permissions()

    def _load_permissions(self) -> None:
        try:
            with self.db._connect() as conn:
                rows = conn.execute("SELECT key, value FROM cortex_meta WHERE key LIKE 'perm:%'").fetchall()
                for r in rows:
                    k = str(r["key"]).split(":", 1)[1]
                    if k in self._permissions:
                        self._permissions[k] = r["value"] == "1"
        except Exception:
            pass

    def set_permission(self, name: str, allowed: bool) -> dict[str, bool]:
        with self._lock:
            if name in self._permissions:
                self._permissions[name] = bool(allowed)
                try:
                    with self.db._connect() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO cortex_meta(key, value) VALUES (?, ?)",
                            (f"perm:{name}", "1" if allowed else "0"),
                        )
                        conn.commit()
                except Exception:
                    pass
                self.audit(f"permission:{name}", "safe_local", allowed=True, reason=f"set={bool(allowed)}")
            return dict(self._permissions)

    def has_permission(self, name: str) -> bool:
        with self._lock:
            return bool(self._permissions.get(name, False))

    def permissions_snapshot(self) -> dict[str, bool]:
        with self._lock:
            return dict(self._permissions)

    def emergency_stop(self, reason: str = "User triggered emergency stop") -> None:
        with self._lock:
            self._emergency_stopped = True
        self.audit("emergency_stop", "destructive_or_sensitive", allowed=True, reason=reason)

    def reset_emergency_stop(self) -> None:
        with self._lock:
            self._emergency_stopped = False
        self.audit("emergency_stop_reset", "safe_local", allowed=True, reason="Resumed after stop")

    def is_emergency_stopped(self) -> bool:
        with self._lock:
            return self._emergency_stopped

    @staticmethod
    def classify_risk(tool_name: str, args: dict[str, Any] | None = None) -> str:
        name = (tool_name or "").strip().lower()
        if name in DESTRUCTIVE_TOOLS:
            return "destructive_or_sensitive"
        if name == "delete_memory" or (name == "cortex_memory" and str((args or {}).get("action", "")).lower() in ("clear","delete","correct")):
            return "destructive_or_sensitive"
        if name in GUI_INPUT_TOOLS:
            return "gui_input"
        if name == "web_search" or name == "open_website":
            return "external_network"
        if name in SCREEN_TOOLS or name.startswith("get_") or name.startswith("list_") or name.startswith("read_") or name == "observe_desktop":
            return "read_only"
        return "safe_local"

    def authorize_action(
        self,
        action_name: str,
        args: dict[str, Any] | None = None,
        risk: str | None = None,
        target_app: str = "",
        confirmed: bool = False,
        expected_hwnd: int | None = None,
        live_hwnd: int | None = None,
    ) -> tuple[bool, str]:
        """Central permission & risk validation before executing any step/tool."""
        with self._lock:
            if self._emergency_stopped:
                self.audit(action_name, risk or "unknown", target_app, False, "Blocked by emergency stop")
                return False, "Blocked: Emergency stop is active."

        r = risk or self.classify_risk(action_name, args)
        if action_name in SCREEN_TOOLS and not self.has_permission("screen_inspection"):
            self.audit(action_name, r, target_app, False, "Missing screen_inspection permission")
            return False, "Blocked: Screen inspection permission is required (enable it in CORTEX Privacy Centre)."

        if (action_name in GUI_INPUT_TOOLS or r == "gui_input") and not self.has_permission("desktop_automation"):
            self.audit(action_name, r, target_app, False, "Missing desktop_automation permission")
            return False, "Blocked: Desktop automation permission is disabled."

        if r == "gui_input" and expected_hwnd and live_hwnd is not None and int(expected_hwnd) != int(live_hwnd):
            self.audit(action_name, r, target_app, False, "Foreground window mismatch")
            return False, "Blocked: Foreground window changed before GUI input; aborting to prevent wrong-window input."

        if r == "destructive_or_sensitive" and not confirmed:
            self.audit(action_name, r, target_app, False, "Explicit confirmation required")
            return False, f"NEEDS_CONFIRMATION: Explicit user confirmation is required before '{action_name}'."

        if args and is_sensitive(str(args)):
            self.audit(action_name, r, target_app, False, "Rejected sensitive credential payload")
            return False, "Blocked: Sensitive secret or credential detected in action payload."

        self.audit(action_name, r, target_app, True, "Authorized")
        return True, "Authorized"

    def audit(self, action: str, risk: str, target_app: str = "", allowed: bool = True, reason: str = "") -> None:
        safe_reason = reason[:180]
        if is_sensitive(safe_reason):
            safe_reason = "[redacted]"
        try:
            with self.db._lock, self.db._connect() as conn:
                conn.execute(
                    "INSERT INTO audit_log(action, risk, target_app, allowed, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (action[:80], risk[:36], target_app[:80], 1 if allowed else 0, safe_reason, time.time()),
                )
                conn.execute(
                    "DELETE FROM audit_log WHERE id NOT IN (SELECT id FROM audit_log ORDER BY id DESC LIMIT 1000)"
                )
                conn.commit()
        except Exception:
            log.debug("Audit log write failed", exc_info=True)

    def recent_audit(self, limit: int = 25) -> list[dict[str, Any]]:
        try:
            with self.db._lock, self.db._connect() as conn:
                rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (max(1, int(limit)),)).fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

