"""API usage, latency, cooldown, and provider recovery telemetry.

Clearly distinguishes provider-reported (measured) token counts from local
estimates (char/4 token approximations and estimated Cloudflare neurons).
"""
from __future__ import annotations

import datetime as dt
import threading
import time
from typing import Any

from .. import config

from .meter61 import Ledger, PolicyError
from .scheduler62 import get_scheduler
USAGE_FILE = "api_usage61.json"

# Approximate Workers AI neuron multiplier for @cf/zai-org/glm-4.7-flash when billing metadata isn't returned.
# Always flagged as estimated=True in outputs so estimated neurons are never misreported as exact.
CF_NEURONS_PER_1K_INPUT = 5.5
CF_NEURONS_PER_1K_OUTPUT = 18.0


def _today() -> str:
    return dt.date.today().isoformat()


def estimate_tokens(text_or_obj: Any) -> int:
    if text_or_obj is None:
        return 0
    s = text_or_obj if isinstance(text_or_obj, str) else str(text_or_obj)
    return max(1, (len(s) + 3) // 4) if s else 0


class ApiTracker:
    def __init__(self):
        self.ledger = Ledger()
        self.scheduler = get_scheduler(self.ledger)
        self._lock = threading.RLock()
        self._data: dict[str, Any] | None = None

    def _default(self) -> dict[str, Any]:
        return {
            "date": _today(),
            "today": {
                "calls": 0,
                "errors": 0,
                "measured_calls": 0,
                "estimated_calls": 0,
                "measured_prompt_tokens": 0,
                "measured_completion_tokens": 0,
                "estimated_prompt_tokens": 0,
                "estimated_completion_tokens": 0,
                "cloudflare_neurons_est": 0.0,
                "by_provider": {},
            },
            "lifetime": {
                "calls": 0,
                "errors": 0,
                "measured_prompt_tokens": 0,
                "measured_completion_tokens": 0,
                "estimated_prompt_tokens": 0,
                "estimated_completion_tokens": 0,
                "cloudflare_neurons_est": 0.0,
            },
            "recoveries": 0,
            "last_latency_ms": 0.0,
        }

    def _ensure_loaded(self) -> dict[str, Any]:
        if self._data is None:
            loaded = config.load_json(USAGE_FILE, None)
            base = self._default()
            if isinstance(loaded, dict):
                base.update({k: v for k, v in loaded.items() if k in base})
            self._data = base
        if self._data.get("date") != _today():
            self._data["date"] = _today()
            self._data["today"] = self._default()["today"]
        return self._data

    def _save(self) -> None:
        if self._data is not None:
            config.save_json(USAGE_FILE, self._data)

    def record_success(
        self,
        provider: str,
        model: str,
        latency_ms: float,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        prompt_est_fallback: int = 0,
        completion_est_fallback: int = 0,
        recovered: bool = False,
    ) -> dict[str, Any]:
        measured = prompt_tokens is not None or completion_tokens is not None
        p_tok = int(prompt_tokens or 0) if measured else int(prompt_est_fallback)
        c_tok = int(completion_tokens or 0) if measured else int(completion_est_fallback)
        cf_neurons = 0.0
        if "cloudflare" in (provider or "").lower():
            cf_neurons = round((p_tok / 1000.0) * CF_NEURONS_PER_1K_INPUT + (c_tok / 1000.0) * CF_NEURONS_PER_1K_OUTPUT, 3)

        with self._lock:
            d = self._ensure_loaded()
            d["last_latency_ms"] = round(float(latency_ms), 1)
            if recovered:
                d["recoveries"] = int(d.get("recoveries", 0)) + 1

            for bucket_name in ("today", "lifetime"):
                b = d[bucket_name]
                b["calls"] = int(b.get("calls", 0)) + 1
                if measured:
                    if bucket_name == "today":
                        b["measured_calls"] = int(b.get("measured_calls", 0)) + 1
                    b["measured_prompt_tokens"] = int(b.get("measured_prompt_tokens", 0)) + p_tok
                    b["measured_completion_tokens"] = int(b.get("measured_completion_tokens", 0)) + c_tok
                else:
                    if bucket_name == "today":
                        b["estimated_calls"] = int(b.get("estimated_calls", 0)) + 1
                    b["estimated_prompt_tokens"] = int(b.get("estimated_prompt_tokens", 0)) + p_tok
                    b["estimated_completion_tokens"] = int(b.get("estimated_completion_tokens", 0)) + c_tok
                b["cloudflare_neurons_est"] = round(float(b.get("cloudflare_neurons_est", 0.0)) + cf_neurons, 3)

            prov_map = d["today"].setdefault("by_provider", {})
            ps = prov_map.setdefault(provider, {
                "model": model,
                "calls": 0,
                "errors": 0,
                "avg_latency_ms": 0.0,
                "last_latency_ms": 0.0,
                "measured_tokens": 0,
                "estimated_tokens": 0,
                "cloudflare_neurons_est": 0.0,
            })
            ps["model"] = model
            n = ps["calls"]
            ps["avg_latency_ms"] = round(((ps["avg_latency_ms"] * n) + float(latency_ms)) / (n + 1), 1)
            ps["last_latency_ms"] = round(float(latency_ms), 1)
            ps["calls"] = n + 1
            if measured:
                ps["measured_tokens"] = int(ps.get("measured_tokens", 0)) + p_tok + c_tok
            else:
                ps["estimated_tokens"] = int(ps.get("estimated_tokens", 0)) + p_tok + c_tok
            ps["cloudflare_neurons_est"] = round(float(ps.get("cloudflare_neurons_est", 0.0)) + cf_neurons, 3)
            self._save()
            return self.snapshot()

    def record_error(self, provider: str, model: str, error: str) -> None:
        with self._lock:
            d = self._ensure_loaded()
            d["today"]["errors"] = int(d["today"].get("errors", 0)) + 1
            d["lifetime"]["errors"] = int(d["lifetime"].get("errors", 0)) + 1
            ps = d["today"].setdefault("by_provider", {}).setdefault(provider, {
                "model": model,
                "calls": 0,
                "errors": 0,
                "avg_latency_ms": 0.0,
                "last_latency_ms": 0.0,
                "measured_tokens": 0,
                "estimated_tokens": 0,
                "cloudflare_neurons_est": 0.0,
            })
            ps["errors"] = int(ps.get("errors", 0)) + 1
            ps["last_error"] = "Provider request failed. See API usage."
            self._save()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            d = self._ensure_loaded()
            t = d["today"]
            m_tot = int(t.get("measured_prompt_tokens", 0)) + int(t.get("measured_completion_tokens", 0))
            e_tot = int(t.get("estimated_prompt_tokens", 0)) + int(t.get("estimated_completion_tokens", 0))
            return {
                "date": d["date"],
                "today": {
                    "calls": t.get("calls", 0),
                    "errors": t.get("errors", 0),
                    "measured_calls": t.get("measured_calls", 0),
                    "estimated_calls": t.get("estimated_calls", 0),
                    "measured_tokens": m_tot,
                    "measured_prompt_tokens": t.get("measured_prompt_tokens", 0),
                    "measured_completion_tokens": t.get("measured_completion_tokens", 0),
                    "estimated_tokens": e_tot,
                    "cloudflare_neurons_est": t.get("cloudflare_neurons_est", 0.0),
                    "neurons_estimated": True,
                    "by_provider": dict(t.get("by_provider", {})),
                },
                "lifetime": dict(d["lifetime"]),
                "recoveries": d.get("recoveries", 0),
                "last_latency_ms": d.get("last_latency_ms", 0.0),
                "ledger": self.ledger.report(),
                "ts": time.time(),
            }

    def reset_today(self) -> dict[str, Any]:
        with self._lock:
            d = self._ensure_loaded()
            d["date"] = _today()
            d["today"] = self._default()["today"]
            self._save()
            return self.snapshot()


TRACKER = ApiTracker()

