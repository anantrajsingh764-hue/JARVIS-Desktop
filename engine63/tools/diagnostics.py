"""Self-diagnostics and safe reversible recovery for JARVIS 5.2.3.

Inspects AI provider availability, credential presence (never exposing secret
values), Python dependencies, microphone/audio output devices, bridge status,
CPU/RAM usage, and stalled tasks.
"""
from __future__ import annotations

import importlib
import time
from typing import Any

from .. import memory_store, runtime
from ..brain.api_tracker import TRACKER
from ..voice import audio
from .registry import tool

REQUIRED_MODULES = (
    ("numpy", "Core audio math"),
    ("PIL", "Screen capture processing"),
    ("mss", "Multi-monitor screen grab"),
    ("psutil", "System telemetry"),
    ("requests", "AI provider HTTPS calls"),
    ("sounddevice", "Microphone & speaker I/O"),
)


@tool()
def run_diagnostics(auto_recover: bool = True) -> dict[str, Any]:
    """Run JARVIS self-diagnostics covering AI providers, credentials, dependencies, audio, CPU/RAM, and tasks.

    Args:
        auto_recover: safely recover expired cooldowns, audio playback buffers, and stalled streaks
    """
    issues: list[dict[str, str]] = []
    recovered: list[str] = []
    j = runtime.J

    # 1. Dependency checks
    missing_deps = []
    for mod, desc in REQUIRED_MODULES:
        try:
            importlib.import_module(mod)
        except Exception:
            missing_deps.append(f"{mod} ({desc})")
    if missing_deps:
        issues.append({
            "area": "dependencies",
            "severity": "error",
            "detail": f"Missing modules: {', '.join(missing_deps)}",
            "suggestion": "Run pip install inside the project .venv.",
        })

    # 2. Provider & credential presence (NEVER expose actual secret keys!)
    providers_info: dict[str, Any] = {}
    if j and getattr(j, "brain", None):
        b = j.brain
        now = time.time()
        # Clear an expired client even if the configured provider order excludes it.
        if auto_recover:
            for name, c in getattr(b, "clouds", {}).items():
                if name in b.order:continue
                if 0 < getattr(c,"down_until",0) <= now and getattr(c,"fails",0)>0:
                    c.fails=0
                    c.down_until=0.0
                    c.last_error=""
                    recovered.append(f"Cleared expired cooldown for {name}")
        for name in b.order:
            c = b._client(name)
            if c is None:
                continue
            down_until = float(getattr(c, "down_until", 0.0) or 0.0)
            if auto_recover and down_until > 0 and down_until <= now and getattr(c, "fails", 0) > 0:
                c.fails = 0
                c.down_until = 0.0
                c.last_error = ""
                recovered.append(f"Cleared expired cooldown for {name}")
            configured = bool(getattr(c, "configured", True)) if name != "ollama" else bool(c.check())
            usable = bool(b._usable(name))
            last_err = "Recent provider error" if getattr(c, "last_error", "") else ""
            providers_info[name] = {
                "configured": configured,
                "usable": usable,
                "cooldown_s": max(0, int(round(down_until - now))),
                "last_error": last_err,
            }
            if name != "ollama" and not configured:
                issues.append({
                    "area": f"provider:{name}",
                    "severity": "warning",
                    "detail": f"{name} API credentials not configured.",
                    "suggestion": "Check .env configuration (never paste keys in chat).",
                })
            elif not usable:
                issues.append({
                    "area": f"provider:{name}",
                    "severity": "warning",
                    "detail": last_err or f"{name} temporarily unavailable",
                    "suggestion": f"Wait for cooldown or fall back to another configured provider in settings.toml.",
                })
        if auto_recover and b._fail_streak > 0:
            b._last_fail_sig = None
            b._fail_streak = 0
            recovered.append("Reset consecutive tool failure streak")

    # 3. Audio devices
    mic_ok = False
    spk_ok = False
    audio_note = ""
    try:
        import sounddevice as sd
        devs = sd.query_devices()
        mic_ok = any(d.get("max_input_channels", 0) > 0 for d in devs)
        spk_ok = any(d.get("max_output_channels", 0) > 0 for d in devs)
        if auto_recover and j and getattr(j, "tts", None) and not j.tts.speaking:
            audio.PLAYBACK_REF.clear()
    except Exception as e:
        audio_note = str(e)
    if not mic_ok:
        issues.append({
            "area": "microphone",
            "severity": "warning",
            "detail": audio_note or "No active audio input device detected.",
            "suggestion": "Verify Windows microphone permissions and default recording device.",
        })
    if not spk_ok:
        issues.append({
            "area": "audio_output",
            "severity": "warning",
            "detail": audio_note or "No active audio output device detected.",
            "suggestion": "Check Windows default playback device.",
        })

    # 4. System resource pressure & bridge listeners
    cpu_pct = None
    ram_pct = None
    try:
        import psutil
        cpu_pct = round(psutil.cpu_percent(interval=0.05), 1)
        ram_pct = round(psutil.virtual_memory().percent, 1)
        if cpu_pct >= 90:
            issues.append({
                "area": "cpu",
                "severity": "warning",
                "detail": f"High CPU usage ({cpu_pct}%).",
                "suggestion": "Switch Stark HUD to Background/Performance mode or close heavy background apps.",
            })
    except Exception:
        pass

    hud_clients = j.bus.count("hud") if (j and getattr(j, "bus", None)) else 0
    stalled_task = memory_store.STORE.last_incomplete_task()
    if stalled_task:
        issues.append({
            "area": "tasks",
            "severity": "info",
            "detail": f"Unfinished task: {stalled_task.get('goal')}",
            "suggestion": "Say 'continue what we were doing' or clear tasks in Memory Controls.",
        })

    healthy = not any(i["severity"] == "error" for i in issues) and (
        not providers_info or any(p["usable"] for p in providers_info.values())
    )
    cortex_info = {}
    try:
        from ..cortex.runtime_core import get_cortex
        c = get_cortex()
        cortex_info = {
            "reasoning": c.db.reasoning_stats(),
            "memory_counts": c.db.counts(),
            "capabilities": c.capabilities.snapshot(),
            "emergency_stopped": c.security.is_emergency_stopped(),
            "permissions": c.security.permissions_snapshot(),
        }
    except Exception:
        pass
    return {
        "healthy": healthy,
        "issues": issues,
        "recovered": recovered,
        "providers": providers_info,
        "audio": {"microphone_ok": mic_ok, "speaker_ok": spk_ok},
        "resources": {"cpu_percent": cpu_pct, "ram_percent": ram_pct, "hud_clients": hud_clients},
        "api_usage": TRACKER.snapshot(),
        "cortex": cortex_info,
    }

