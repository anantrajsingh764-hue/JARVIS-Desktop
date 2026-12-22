"""Centralised Priority Request Scheduler, Concurrency Controller, Cache & 429 Circuit Breaker."""
from __future__ import annotations

import hashlib
import heapq
import itertools
import json
import logging
import random
import threading
import time
import weakref
from typing import Any, Callable

from .meter61 import BudgetExhaustedError, Ledger, PolicyError, _norm_model_id, seconds_to_pacific_midnight

log = logging.getLogger("brain.scheduler")

PRIORITY_VOICE = 0
PRIORITY_INTERACTIVE = 1
PRIORITY_BACKGROUND = 2


def parse_retry_after(resp) -> tuple[float, str, str]:
    """Classify 429 / 5xx HTTP response cleanly into (wait_seconds, error_code, concise_reason)."""
    wait = 0.0
    code = "MODEL_RPM_LIMIT"
    reason = "Provider quota / RPM rate limit reached"

    # Respect Retry-After HTTP header when supplied
    try:
        ra = resp.headers.get("Retry-After") if getattr(resp, "headers", None) else None
        if ra:
            try:
                wait = max(wait, float(str(ra).strip()))
            except ValueError:
                from email.utils import parsedate_to_datetime
                wait = max(wait, parsedate_to_datetime(str(ra)).timestamp()-time.time())
    except Exception:
        pass

    try:
        err = (resp.json() or {}).get("error", {})
        msg = str(err.get("message", "") or "")
        low = msg.lower()
        for d in err.get("details", []):
            t = d.get("@type", "")
            if t.endswith("RetryInfo") and d.get("retryDelay"):
                try:
                    wait = max(wait, float(str(d["retryDelay"]).rstrip("s") or 0.0))
                except Exception:
                    pass
            if t.endswith("QuotaFailure"):
                for v in d.get("violations", []):
                    qid = str(v.get("quotaId", "") or "")
                    val = str(v.get("quotaValue", "") or "")
                    if "PerDay" in qid or "daily" in qid.lower():
                        code = "PROVIDER_DAILY_QUOTA"
                        reason = f"Daily provider quota exhausted ({val}/day)" if val else "Daily provider quota exhausted"
                        wait = max(wait, seconds_to_pacific_midnight())
                    elif "TokensPerMinute" in qid or "TPM" in qid or "token" in qid.lower():
                        code = "PROVIDER_TPM_LIMIT"
                        reason = f"Provider TPM limit reached ({val}/min)" if val else "Provider TPM limit reached"
                        wait = max(wait, 20.0)
                    elif "PerMinute" in qid or "RequestsPerMinute" in qid or "RPM" in qid:
                        code = "PROVIDER_RPM_LIMIT"
                        reason = f"Provider RPM limit reached ({val}/min)" if val else "Provider RPM limit reached"
                        wait = max(wait, 15.0)
        if "tokens per minute" in low or "tpm" in low:
            code = "PROVIDER_TPM_LIMIT"
            wait = max(wait, 20.0)
        elif "per day" in low or "daily" in low or "limit: 0" in low:
            code = "PROVIDER_DAILY_QUOTA"
            reason = "Daily provider quota unavailable for this model"
            wait = max(wait, seconds_to_pacific_midnight() if "per day" in low or "daily" in low else 6 * 3600.0)
    except Exception:
        pass

    if wait <= 0.0:
        wait = 20.0
    return wait, code, reason


class CloudScheduler:
    """Central admission controller, priority queue, cache, dedup, and circuit breaker for all cloud requests."""

    def __init__(self, ledger: Ledger, max_queue: int = 16, cache_ttl_s: float = 45.0):
        self.ledger = ledger
        self.max_queue = max(4, int(max_queue))
        self.cache_ttl_s = max(0.0, float(cache_ttl_s))
        self._cond = threading.Condition(threading.RLock())
        self._seq = itertools.count()
        self._active = 0
        self._queue: list[tuple[int, int, threading.Event, bool]] = []  # (priority, seq, wakeup_ev, alive)
        self._circuits: dict[tuple[str, str], dict[str, Any]] = {}
        self._scope_refs: dict[str, weakref.ref] = {}
        self._inflight: dict[str, dict[str, Any]] = {}
        self._cache: dict[str, tuple[float, Any]] = {}
        self._last_rate_status = "Ready"
        self._ledger_hook()

    def _ledger_hook(self) -> None:
        self.ledger.set_runtime_stats_provider(self.stats_snapshot)

    @staticmethod
    def signature(provider: str, model: str, payload: Any) -> str:
        raw = json.dumps([provider, _norm_model_id(model), payload], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:24]

    def _drop_scope(self, scope: str) -> None:
        with self._cond:
            self._scope_refs.pop(scope, None)
            dead = [k for k in self._circuits if k[0] == scope]
            for k in dead:
                self._circuits.pop(k, None)

    def _register_owner(self, scope: str, owner: Any) -> None:
        if owner is None or not scope or scope == "global" or scope in self._scope_refs:
            return
        try:
            self._scope_refs[scope] = weakref.ref(owner, lambda _r, sc=scope: self._drop_scope(sc))
        except TypeError:
            pass

    def _circuit(self, model: str, circuit_scope: str | None = None) -> dict[str, Any]:
        nm = _norm_model_id(model)
        key = (circuit_scope or "global", nm)
        with self._cond:
            c = self._circuits.get(key)
            if c is None:
                c = {"state": "CLOSED", "fails": 0, "open_until": 0.0, "reason": "", "code": ""}
                self._circuits[key] = c
            return c

    def record_model_success(self, model: str, circuit_scope: str | None = None) -> None:
        nm = _norm_model_id(model)
        with self._cond:
            for (sc, m), c in list(self._circuits.items()):
                if m == nm and (circuit_scope is None or sc == circuit_scope):
                    c["state"] = "CLOSED"
                    c["fails"] = 0
                    c["open_until"] = 0.0
                    c["reason"] = ""
                    c["code"] = ""
            self._last_rate_status = "Ready"

    def record_model_failure(self, model: str, wait_s: float, code: str, reason: str, circuit_scope: str | None = None, owner: Any = None) -> float:
        nm = _norm_model_id(model)
        now = time.time()
        with self._cond:
            self._register_owner(circuit_scope or "global", owner)
            c = self._circuit(nm, circuit_scope=circuit_scope)
            c["fails"] = int(c.get("fails", 0)) + 1
            if code in ("PROVIDER_DAILY_QUOTA", "AUTH_ERROR", "MODEL_UNAVAILABLE"):
                cooldown = float(wait_s)
            else:
                # Bounded jittered exponential backoff
                jitter = random.uniform(0.05, 0.45)
                cooldown = max(float(wait_s), 5.0 * (2 ** min(c["fails"] - 1, 4))) + jitter
            c["state"] = "OPEN"
            c["open_until"] = now + cooldown
            c["code"] = code
            c["reason"] = reason[:120]
            self._last_rate_status = f"{code}: {nm} ({int(round(cooldown))}s)"
            return cooldown

    def model_circuit_open(self, model: str, circuit_scope: str | None = None) -> tuple[bool, float, str, str]:
        nm = _norm_model_id(model)
        now = time.time()
        with self._cond:
            c = self._circuit(nm, circuit_scope=circuit_scope)
            open_until = float(c.get("open_until", 0.0))
            if c.get("state") == "OPEN":
                if now < open_until:
                    return True, round(open_until - now, 2), str(c.get("code", "")), str(c.get("reason", ""))
                c["state"] = "HALF_OPEN"
            return False, 0.0, "", ""

    def clear_circuits(self) -> None:
        with self._cond:
            for c in self._circuits.values():
                c["state"] = "CLOSED"
                c["fails"] = 0
                c["open_until"] = 0.0
                c["reason"] = ""
                c["code"] = ""
            self._last_rate_status = "Ready"

    def cache_get(self, sig: str) -> Any | None:
        if not sig or self.cache_ttl_s <= 0:
            return None
        now = time.monotonic()
        with self._cond:
            entry = self._cache.get(sig)
            if not entry:
                return None
            exp, val = entry
            if now >= exp:
                self._cache.pop(sig, None)
                return None
            try:
                self.ledger.bump_metric("cache_hits", 1)
            except Exception:
                pass
            return val

    def cache_put(self, sig: str, value: Any) -> None:
        if not sig or self.cache_ttl_s <= 0 or value is None:
            return
        with self._cond:
            if len(self._cache) >= 64:
                now = time.monotonic()
                self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
                if len(self._cache) >= 64:
                    oldest = min(self._cache.items(), key=lambda kv: kv[1][0])[0]
                    self._cache.pop(oldest, None)
            self._cache[sig] = (time.monotonic() + self.cache_ttl_s, value)

    def acquire_slot(
        self,
        priority: int = PRIORITY_INTERACTIVE,
        timeout_s: float = 20.0,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        """Priority-queued bounded semaphore preventing background starvation and UI freezing."""
        deadline = time.monotonic() + max(0.2, float(timeout_s))
        seq = next(self._seq)
        ev = threading.Event()
        item = [int(priority), seq, ev, True]
        with self._cond:
            max_c = max(1, int(self.ledger.policy().get("max_concurrent", 1) or 1))
            active_waiters = sum(1 for q in self._queue if q[3])
            if active_waiters >= self.max_queue:
                if priority >= PRIORITY_BACKGROUND:
                    return False
                # Evict lowest-priority background waiter so user voice commands are never starved
                bg_items = [q for q in self._queue if q[3] and q[0] >= PRIORITY_BACKGROUND]
                if bg_items:
                    victim = max(bg_items, key=lambda q: (q[0], q[1]))
                    victim[3] = False
                    victim[2].set()
                    self._cond.notify_all()
                else:
                    return False

            if self._active < max_c and active_waiters == 0:
                self._active += 1
                return True

            heapq.heappush(self._queue, item)
            while True:
                if not item[3]:
                    return False
                if cancel_event is not None and cancel_event.is_set():
                    item[3] = False
                    return False
                rem = deadline - time.monotonic()
                if rem <= 0:
                    item[3] = False
                    return False
                # Prune cancelled heads
                while self._queue and not self._queue[0][3]:
                    heapq.heappop(self._queue)
                max_c = max(1, int(self.ledger.policy().get("max_concurrent", 1) or 1))
                if self._active < max_c and self._queue and self._queue[0] is item:
                    heapq.heappop(self._queue)
                    self._active += 1
                    return True
                self._cond.wait(timeout=min(0.25, rem))

    def release_slot(self) -> None:
        with self._cond:
            self._active = max(0, self._active - 1)
            self._cond.notify_all()

    def execute(
        self,
        provider: str,
        model: str,
        send: Callable[..., Any],
        body: dict[str, Any],
        priority: int = PRIORITY_INTERACTIVE,
        timeout_s: float = 25.0,
        cancel_event: threading.Event | None = None,
        pace_wait_s: float = 0.0,
        cacheable: bool = False,
        circuit_scope: str | None = None,
        owner: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Single centralised gateway for every cloud request: priority + concurrency + dedup + RPM/RPD + backoff."""
        self._register_owner(circuit_scope or "global", owner)
        is_open, open_rem, code, reason = self.model_circuit_open(model, circuit_scope=circuit_scope)
        if is_open:
            raise BudgetExhaustedError(f"{model}: {reason or code} (retry in {open_rem:.0f}s)", code=code or "MODEL_RPM_LIMIT", retry_after_s=open_rem)

        sig = self.signature(provider, model, body)
        if cacheable:
            cached = self.cache_get(sig)
            if cached is not None:
                return cached

        # Check concurrent identical in-flight call coalescing (for idempotent non-streaming POSTs)
        owner = False
        inflight_entry: dict[str, Any] | None = None
        if cacheable:
            with self._cond:
                cur_inf = self._inflight.get(sig)
                if cur_inf is not None:
                    inflight_entry = cur_inf
                else:
                    inflight_entry = {"done": threading.Event(), "resp": None, "err": None}
                    self._inflight[sig] = inflight_entry
                    owner = True
            if not owner and inflight_entry is not None:
                if inflight_entry["done"].wait(timeout=max(1.0, float(timeout_s))):
                    try:
                        self.ledger.bump_metric("dedup_hits", 1)
                    except Exception:
                        pass
                    if inflight_entry["err"] is not None:
                        raise inflight_entry["err"]
                    return inflight_entry["resp"]

        resp = None
        err_caught: Exception | None = None
        try:
            if not self.acquire_slot(priority=priority, timeout_s=timeout_s, cancel_event=cancel_event):
                raise BudgetExhaustedError(
                    "Cloud request queue busy or timed out waiting for slot.",
                    code="QUEUE_TIMEOUT",
                    retry_after_s=2.0,
                )
            try:
                # Pace briefly if model is temporarily at rolling RPM and reset is imminent
                deadline = time.monotonic() + max(0.0, float(pace_wait_s))
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise PolicyError("Cancelled.", code="POLICY_RESTRICTION")
                    try:
                        resp = self.ledger.post(provider, model, send, body, **kwargs)
                        if cacheable and getattr(resp, "status_code", 0) == 200:
                            self.cache_put(sig, resp)
                        break
                    except BudgetExhaustedError as be:
                        if be.code in ("MODEL_RPM_LIMIT", "MODEL_TPM_LIMIT") and pace_wait_s > 0 and be.retry_after_s <= pace_wait_s:
                            wait_step = min(be.retry_after_s + random.uniform(0.05, 0.25), deadline - time.monotonic())
                            if wait_step > 0.05:
                                if cancel_event is not None:
                                    cancel_event.wait(wait_step)
                                else:
                                    time.sleep(wait_step)
                                continue
                        raise
            finally:
                self.release_slot()
        except Exception as exc:
            err_caught = exc
            raise
        finally:
            if owner and inflight_entry is not None:
                inflight_entry["err"] = err_caught
                inflight_entry["resp"] = resp
                inflight_entry["done"].set()
                with self._cond:
                    self._inflight.pop(sig, None)
        return resp

    def stats_snapshot(self) -> dict[str, Any]:
        now = time.time()
        with self._cond:
            qlen = sum(1 for q in self._queue if q[3])
            circuits_out: dict[str, Any] = {}
            max_cd = 0.0
            for (_sc, nm), c in self._circuits.items():
                rem = max(0.0, float(c.get("open_until", 0.0)) - now) if c.get("state") == "OPEN" else 0.0
                max_cd = max(max_cd, rem)
                prev = circuits_out.get(nm)
                st = "CLOSED" if (c.get("state") == "OPEN" and rem <= 0) else c.get("state", "CLOSED")
                if prev is None or rem > float(prev.get("cooldown_s", 0.0)):
                    circuits_out[nm] = {
                        "state": st,
                        "cooldown_s": round(rem, 1),
                        "code": c.get("code", ""),
                        "reason": c.get("reason", ""),
                    }
            return {
                "active": self._active,
                "queue_len": qlen,
                "circuits": circuits_out,
                "rate_status": self._last_rate_status if (max_cd > 0 or self._active > 0 or qlen > 0) else "Ready",
                "recovery_s": round(max_cd, 1),
            }


def get_scheduler(ledger: Ledger) -> CloudScheduler:
    sched = getattr(ledger, "_scheduler62", None)
    if sched is None or sched.ledger is not ledger:
        sched = CloudScheduler(ledger)
        ledger._scheduler62 = sched
    return sched

