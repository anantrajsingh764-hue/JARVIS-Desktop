"""Durable 6.2 API budget ledger & per-model safety tracker.

Upgrades 6.1/6.1.1 defaults (session=450, hour=150, day=450, max_concurrent=1, fallback=True),
adds per-model RPM/TPM/RPD safety limits aligned to Pacific midnight (America/Los_Angeles),
loads optional external JSON config from <config.DATA>/api_budget_config.json, and tracks
cache/dedup savings without persisting raw prompts, request bodies, or API credentials.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid
from typing import Any

from .. import config

DEFAULT = dict(
    mode="Balanced",
    session=450,
    hour=150,
    day=450,
    max_concurrent=1,
    context=16000,
    tokens=20000,
    provider="configured",
    model="",
    fallback=True,
    background=False,
    alert=80,
    vision=True,
    actions=8,
    input_rate=0.0,
    output_rate=0.0,
    dollars=0.0,
    personal=False,
)

# Configurable per-model safety defaults matching Google AI Studio free-tier envelopes cleanly.
DEFAULT_MODEL_LIMITS: dict[str, dict[str, int]] = {
    "gemini-3.1-flash-lite": {"tier": 1, "safe_rpm": 12, "safe_rpd": 450, "tpm_limit": 250000, "provider_rpm": 15, "provider_rpd": 500},
    "gemini-3.8-flash": {"tier": 2, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20},
    "gemini-3.6-flash": {"tier": 3, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20},
    "gemini-helium": {"tier": 3, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20},
}

ERROR_CODES = frozenset({
    "INTERNAL_SESSION_LIMIT",
    "INTERNAL_HOUR_LIMIT",
    "INTERNAL_DAY_LIMIT",
    "MODEL_RPD_LIMIT",
    "MODEL_RPM_LIMIT",
    "MODEL_TPM_LIMIT",
    "PROVIDER_RPM_LIMIT",
    "PROVIDER_TPM_LIMIT",
    "PROVIDER_DAILY_QUOTA",
    "NETWORK_ERROR",
    "AUTH_ERROR",
    "MODEL_UNAVAILABLE",
    "QUEUE_TIMEOUT",
    "POLICY_RESTRICTION",
})


class PolicyError(Exception):
    def __init__(self, message: str, code: str = "POLICY_RESTRICTION", retry_after_s: float = 0.0):
        super().__init__(message)
        self.code = code
        self.retry_after_s = max(0.0, float(retry_after_s or 0.0))


class BudgetExhaustedError(PolicyError):
    """Raised when an internal or per-model safety cap prevents dispatching cleanly."""


def _pacific_offset_for_utc(utc_dt: dt.datetime) -> dt.timezone:
    """Pure-stdlib US Pacific DST offset (-7h PDT / -8h PST) when tzdata/ZoneInfo is unavailable."""
    y = utc_dt.year
    mar1 = dt.datetime(y, 3, 1, tzinfo=dt.timezone.utc)
    dst_start_day = 1 + ((6 - mar1.weekday()) % 7) + 7  # 2nd Sunday of March
    nov1 = dt.datetime(y, 11, 1, tzinfo=dt.timezone.utc)
    dst_end_day = 1 + ((6 - nov1.weekday()) % 7)        # 1st Sunday of November
    dst_start = dt.datetime(y, 3, dst_start_day, 10, 0, tzinfo=dt.timezone.utc)
    dst_end = dt.datetime(y, 11, dst_end_day, 9, 0, tzinfo=dt.timezone.utc)
    hours = -7 if dst_start <= utc_dt < dst_end else -8
    return dt.timezone(dt.timedelta(hours=hours))


def pacific_day_start_ts(now_ts: float | None = None) -> float:
    """Midnight America/Los_Angeles timestamp (DST-aware) matching Gemini daily reset."""
    ts = time.time() if now_ts is None else float(now_ts)
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("America/Los_Angeles")
        now_pt = dt.datetime.fromtimestamp(ts, tz=tz)
        midnight_pt = now_pt.replace(hour=0, minute=0, second=0, microsecond=0)
        return midnight_pt.timestamp()
    except Exception:
        utc_dt = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
        tz = _pacific_offset_for_utc(utc_dt)
        now_pt = utc_dt.astimezone(tz)
        # Re-evaluate offset at calendar midnight on transition days
        approx_mid_utc = utc_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        mid_tz = _pacific_offset_for_utc(dt.datetime(now_pt.year, now_pt.month, now_pt.day, 12, 0, tzinfo=dt.timezone.utc))
        midnight_pt = dt.datetime(now_pt.year, now_pt.month, now_pt.day, 0, 0, 0, tzinfo=mid_tz)
        if midnight_pt.timestamp() > ts:
            prev_day = now_pt.date() - dt.timedelta(days=1)
            mid_tz = _pacific_offset_for_utc(dt.datetime(prev_day.year, prev_day.month, prev_day.day, 12, 0, tzinfo=dt.timezone.utc))
            midnight_pt = dt.datetime(prev_day.year, prev_day.month, prev_day.day, 0, 0, 0, tzinfo=mid_tz)
        _ = approx_mid_utc
        return midnight_pt.timestamp()


def seconds_to_pacific_midnight(now_ts: float | None = None) -> float:
    ts = time.time() if now_ts is None else float(now_ts)
    return max(5.0, (pacific_day_start_ts(ts) + 86405.0) - ts)


def estimate(obj: Any) -> int:
    """Estimate token count without storing images or prompt contents."""
    if isinstance(obj, dict):
        return sum((len(k) + 3) // 4 + estimate(v) if k not in ("inlineData", "inline_data") else 1100 for k, v in obj.items()) + 2
    if isinstance(obj, list):
        return sum(estimate(x) + 1 for x in obj)
    if isinstance(obj, str) and obj.startswith("data:image/"):
        return 1100
    return (len(str(obj)) + 3) // 4


def counts(data: dict, body: dict, gem: bool):
    u = data.get("usageMetadata" if gem else "usage") or {}
    a = u.get("promptTokenCount" if gem else "prompt_tokens")
    b = u.get("candidatesTokenCount" if gem else "completion_tokens")
    cache = u.get("cachedContentTokenCount") if gem else (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    think = u.get("thoughtsTokenCount") if gem else (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    tool = u.get("toolUsePromptTokenCount", 0) if gem else 0
    return (
        int(a if a is not None else estimate(body)),
        int(b if b is not None else estimate(data.get("candidates" if gem else "choices", []))),
        int(cache or 0),
        int(think or 0),
        int(tool or 0),
        int(a is None),
        int(b is None),
    )


def _norm_model_id(model: str) -> str:
    return (model or "").strip().lower().removeprefix("models/")


class Ledger:
    def __init__(self, path: Path | None = None):
        self.path = path or (config.DATA / "cortex61_usage.db")
        self.session = os.getenv("CORTEX_SESSION61") or uuid.uuid4().hex
        self.local = threading.local()
        self.init = False
        self.lock = threading.Lock()
        self._runtime_stats_cb = None

    def set_runtime_stats_provider(self, cb) -> None:
        self._runtime_stats_cb = cb

    def _external_config(self) -> dict[str, Any]:
        """Optional JSON overrides (<config.DATA>/api_budget_config.json) requiring no source edits."""
        cfg_file = Path(self.path).parent / "api_budget_config.json"
        if not cfg_file.is_file():
            return {}
        try:
            obj = json.loads(cfg_file.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    @contextlib.contextmanager
    def db(self, write: bool = False):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with contextlib.closing(sqlite3.connect(self.path, timeout=3.0)) as c:
            with self.lock:
                if not self.init:
                    c.execute("pragma journal_mode=wal")
                    c.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS prefs(v text);
                        CREATE TABLE IF NOT EXISTS calls(
                            id integer primary key, stamp real, sess text, turn text,
                            provider text, model text, purpose text, route text,
                            retry int, fallback int, status text,
                            ms real default 0, inp int default 0, outp int default 0,
                            cache int default 0, think int default 0, tool int default 0,
                            est_i int default 0, est_o int default 0, cost real, held real
                        );
                        CREATE INDEX IF NOT EXISTS bydate ON calls(stamp);
                        CREATE INDEX IF NOT EXISTS bymodel ON calls(model, stamp);
                        CREATE TABLE IF NOT EXISTS turns(stamp real, turn text, route text, ms real, cloud int);
                        CREATE TABLE IF NOT EXISTS model_limits(model text primary key, v text);
                        CREATE TABLE IF NOT EXISTS metrics62(key text primary key, val integer default 0);
                        """
                    )
                    self.init = True
            if write:
                c.execute("begin immediate")
            yield c
            if write:
                c.commit()

    def policy(self, c: sqlite3.Connection | None = None) -> dict[str, Any]:
        if c is None:
            with self.db() as db:
                return self.policy(db)
        row = c.execute("select v from prefs limit 1").fetchone()
        saved = json.loads(row[0]) if row else {}
        ext = self._external_config()
        ext_sub = ext.get("policy") if isinstance(ext.get("policy"), dict) else {}
        ext_policy = {k: v for k, v in {**ext, **ext_sub}.items() if k in DEFAULT}
        # Saved SQLite prefs > external JSON > code defaults
        return {**DEFAULT, **ext_policy, **saved}

    def model_limits(self, c: sqlite3.Connection | None = None) -> dict[str, dict[str, int]]:
        if c is None:
            with self.db() as db:
                return self.model_limits(db)
        merged = {k: dict(v) for k, v in DEFAULT_MODEL_LIMITS.items()}
        ext = self._external_config().get("models")
        if isinstance(ext, dict):
            for mk, mv in ext.items():
                if isinstance(mv, dict):
                    nm = _norm_model_id(mk)
                    cur = merged.setdefault(nm, {"tier": 3, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20})
                    for fk in cur:
                        if fk in mv and isinstance(mv[fk], (int, float)):
                            cur[fk] = max(0, int(mv[fk]))
        for r in c.execute("select model, v from model_limits").fetchall():
            try:
                mv = json.loads(r[1])
                nm = _norm_model_id(r[0])
                cur = merged.setdefault(nm, {"tier": 3, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20})
                for fk in cur:
                    if fk in mv and isinstance(mv[fk], (int, float)):
                        cur[fk] = max(0, int(mv[fk]))
            except Exception:
                pass
        return merged

    def configure_model(self, model: str, updates: dict[str, Any]) -> dict[str, int]:
        nm = _norm_model_id(model)
        if not nm or not re.fullmatch(r"[-./:_@a-z0-9]{1,80}", nm):
            raise ValueError("Invalid model ID")
        with self.db(True) as c:
            cur = self.model_limits(c).get(nm, {"tier": 3, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20})
            for k in ("safe_rpm", "safe_rpd", "tpm_limit", "tier", "provider_rpm", "provider_rpd"):
                if k in updates:
                    v = int(updates[k])
                    if v < 0 or v > 10_000_000:
                        raise ValueError(k)
                    cur[k] = v
            c.execute("insert or replace into model_limits(model, v) values (?, ?)", (nm, json.dumps(cur)))
            return cur

    def configure_models(self, updates: dict[str, dict[str, Any]]) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        if isinstance(updates, dict):
            for mk, mv in updates.items():
                if isinstance(mv, dict):
                    out[_norm_model_id(mk)] = self.configure_model(mk, mv)
        return out

    def configure(self, changes: dict[str, Any]) -> None:
        with self.db(True) as c:
            p = self.policy(c)
            for key, v in changes.items():
                if key == "models" and isinstance(v, dict):
                    for mk, mv in v.items():
                        if isinstance(mv, dict):
                            nm = _norm_model_id(mk)
                            cur = self.model_limits(c).get(nm, {"tier": 3, "safe_rpm": 4, "safe_rpd": 18, "tpm_limit": 250000, "provider_rpm": 5, "provider_rpd": 20})
                            for fk in ("safe_rpm", "safe_rpd", "tpm_limit", "tier"):
                                if fk in mv:
                                    cur[fk] = max(0, int(mv[fk]))
                            c.execute("insert or replace into model_limits(model, v) values (?, ?)", (nm, json.dumps(cur)))
                    continue
                if key not in DEFAULT:
                    raise ValueError(key)
                t = type(DEFAULT[key])
                if t is bool and type(v) != bool:
                    raise ValueError(key)
                v = t(v)
                if t in (int, float) and (not math.isfinite(v) or v < 0 or v > 1e8):
                    raise ValueError(key)
                if t is str and not re.fullmatch(r"[-./:_@a-zA-Z0-9]{0,100}", v):
                    raise ValueError(key)
                p[key] = v
            if p["mode"] not in ("Eco", "Balanced", "Intelligence") or not 1 <= p["actions"] <= 30 or not 0 <= p["alert"] <= 100:
                raise ValueError("range")
            if p["max_concurrent"] < 1 or p["max_concurrent"] > 4:
                raise ValueError("max_concurrent")
            if p["dollars"] and not (p["input_rate"] and p["output_rate"]):
                raise ValueError("rates")
            c.execute("delete from prefs")
            c.execute("insert into prefs values(?)", (json.dumps(p),))

    def bump_metric(self, key: str, delta: int = 1) -> int:
        with self.db(True) as c:
            c.execute("insert or ignore into metrics62(key, val) values (?, 0)", (key[:48],))
            c.execute("update metrics62 set val = val + ? where key = ?", (int(delta), key[:48]))
            row = c.execute("select val from metrics62 where key = ?", (key[:48],)).fetchone()
            return int(row[0] or 0) if row else 0

    def get_metrics(self, c: sqlite3.Connection | None = None) -> dict[str, int]:
        if c is None:
            with self.db() as db:
                return self.get_metrics(db)
        rows = c.execute("select key, val from metrics62").fetchall()
        return {str(r[0]): int(r[1] or 0) for r in rows}

    @contextlib.contextmanager
    def command(self, route: str):
        start = time.monotonic()
        t = self.local
        t.turn = uuid.uuid4().hex
        t.route = route
        t.last = None
        t.attempts = 0
        t.failure = ""
        try:
            yield t
        finally:
            try:
                with self.db(True) as c:
                    c.execute(
                        "insert into turns values(?,?,?,?,?)",
                        (time.time(), t.turn, t.route, round((time.monotonic() - start) * 1000), int(bool(t.attempts))),
                    )
            except sqlite3.Error:
                pass
            t.__dict__.clear()

    def limits(self, c: sqlite3.Connection, p: dict[str, Any]):
        now = time.time()
        local_day = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        args = [self.session, now - 3600.0, local_day, local_day]
        row = c.execute(
            "select total(sess=?), total(stamp>=?), total(stamp>=?), "
            "total(case when stamp>=? then coalesce(cost,held,0) else 0 end) from calls",
            args,
        ).fetchone()
        used = {"session": int(row[0]), "hour": int(row[1]), "day": int(row[2])}
        left = {k: max(0, p[k] - used[k]) for k in ("session", "hour", "day")}
        return local_day, left, float(row[3] or 0.0), used

    def model_usage_window(self, c: sqlite3.Connection, model: str, now_ts: float | None = None) -> dict[str, Any]:
        """Return rolling 60s RPM/TPM and Pacific-day RPD counts directly from SQLite calls."""
        now = time.time() if now_ts is None else float(now_ts)
        nm = _norm_model_id(model)
        min_start = now - 60.0
        pt_day = pacific_day_start_ts(now)
        # Match either raw name or normalized name cleanly
        stamps = [
            float(r[0])
            for r in c.execute(
                "select stamp from calls where lower(model)=? and stamp>=? order by stamp asc",
                (nm, min_start),
            ).fetchall()
        ]
        tok_row = c.execute(
            "select coalesce(sum(inp + outp), 0) from calls where lower(model)=? and stamp>=?",
            (nm, min_start),
        ).fetchone()
        day_row = c.execute(
            "select count(*) from calls where lower(model)=? and stamp>=?",
            (nm, pt_day),
        ).fetchone()
        oldest = stamps[0] if stamps else now
        retry_in = max(0.0, 60.2 - (now - oldest)) if stamps else 0.0
        return {
            "model": nm,
            "rpm_60s": len(stamps),
            "tpm_60s": int(tok_row[0] or 0),
            "rpd_pt": int(day_row[0] or 0),
            "retry_in_s": round(retry_in, 2),
        }

    def post(self, provider: str, model: str, send, body: dict, **kwargs):
        t = self.local
        gem = provider == "gemini"
        nm = _norm_model_id(model)
        n = estimate(body)
        with self.db(True) as c:
            p = self.policy(c)
            if not getattr(t, "turn", None) and not p["background"]:
                raise PolicyError("Background AI is disabled.", code="POLICY_RESTRICTION")
            if p["provider"] not in ("configured", provider) and not (p["fallback"] and getattr(t, "last", None) and p["provider"] != "ollama"):
                raise PolicyError("Provider restricted by API settings.", code="POLICY_RESTRICTION")
            if p["model"] and _norm_model_id(p["model"]) != nm:
                raise PolicyError("Model restricted by API settings.", code="POLICY_RESTRICTION")
            if getattr(t, "last", None) and t.last != (provider, model) and not p["fallback"]:
                raise PolicyError("Fallback disabled.", code="POLICY_RESTRICTION")

            day, left, spent, used = self.limits(c, p)
            if left["session"] <= 0:
                raise BudgetExhaustedError(
                    f"Session request limit reached ({used['session']}/{p['session']}). Reset or raise Session limit in API settings.",
                    code="INTERNAL_SESSION_LIMIT",
                )
            if left["hour"] <= 0:
                raise BudgetExhaustedError(
                    f"Hourly request limit reached ({used['hour']}/{p['hour']} in last 60m). Wait briefly or raise Hourly limit in API settings.",
                    code="INTERNAL_HOUR_LIMIT",
                    retry_after_s=120.0,
                )
            if left["day"] <= 0:
                raise BudgetExhaustedError(
                    f"Global daily request budget reached ({used['day']}/{p['day']}). Local commands remain active.",
                    code="INTERNAL_DAY_LIMIT",
                    retry_after_s=seconds_to_pacific_midnight(),
                )

            # Enforce per-model safety RPM/TPM/RPD when Gemini model limits exist
            if gem:
                mlim = self.model_limits(c).get(nm)
                if mlim:
                    musage = self.model_usage_window(c, nm)
                    if mlim["safe_rpd"] > 0 and musage["rpd_pt"] >= mlim["safe_rpd"]:
                        raise BudgetExhaustedError(
                            f"Model {nm} reached its safe daily cap ({musage['rpd_pt']}/{mlim['safe_rpd']} RPD).",
                            code="MODEL_RPD_LIMIT",
                            retry_after_s=seconds_to_pacific_midnight(),
                        )
                    if mlim["safe_rpm"] > 0 and musage["rpm_60s"] >= mlim["safe_rpm"]:
                        raise BudgetExhaustedError(
                            f"Model {nm} at safe RPM ceiling ({musage['rpm_60s']}/{mlim['safe_rpm']}); waiting {musage['retry_in_s']:.1f}s.",
                            code="MODEL_RPM_LIMIT",
                            retry_after_s=max(1.0, musage["retry_in_s"]),
                        )
                    if mlim["tpm_limit"] > 0 and musage["tpm_60s"] + n > mlim["tpm_limit"]:
                        raise BudgetExhaustedError(
                            f"Model {nm} approaching TPM safety limit ({musage['tpm_60s']}/{mlim['tpm_limit']}).",
                            code="MODEL_TPM_LIMIT",
                            retry_after_s=max(2.0, musage["retry_in_s"]),
                        )

            if n > p["context"] or n >= p["tokens"]:
                raise PolicyError(
                    "Estimated context exceeds the request limit. Shorten the request or adjust API settings.",
                    code="POLICY_RESTRICTION",
                )
            cap = p["tokens"] - n
            body_send = dict(body)
            if gem:
                opts = dict(body_send.get("generationConfig") or {})
                opts["maxOutputTokens"] = min(opts.get("maxOutputTokens", cap), cap)
                body_send["generationConfig"] = opts
            else:
                body_send["max_tokens"] = min(body_send.get("max_tokens", 1500), cap)
            held = (n * p["input_rate"] + cap * p["output_rate"]) / 1e6
            if p["dollars"] and spent + held > p["dollars"]:
                raise BudgetExhaustedError("Daily estimated cost limit reached.", code="INTERNAL_DAY_LIMIT")
            last = getattr(t, "last", None)
            purpose = "tools" if body.get("tools") else "chat"
            if "inlineData" in str(body.get("contents", [])) or "data:image/" in str(body.get("messages", [])):
                if not p["vision"]:
                    raise PolicyError("Cloud vision disabled in API settings.", code="POLICY_RESTRICTION")
                purpose = "vision"
            i = c.execute(
                "insert into calls(stamp,sess,turn,provider,model,purpose,route,retry,fallback,status,held) values(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    time.time(),
                    self.session,
                    getattr(t, "turn", ""),
                    provider,
                    model,
                    purpose,
                    getattr(t, "route", "background"),
                    int(bool(getattr(t, "failure", "")) and last == (provider, model)),
                    int(bool(last) and last != (provider, model)),
                    "pending",
                    held,
                ),
            ).lastrowid

        t.last = (provider, model)
        t.attempts = getattr(t, "attempts", 0) + 1
        start = time.monotonic()
        status = "network"
        nums = (0,) * 7
        cost = None
        try:
            r = send(json=body_send, **kwargs)
            status = "HTTP " + str(r.status_code)
            try:
                d = r.json()
                nums = counts(d, body_send, gem) if r.status_code == 200 or d.get("usageMetadata") or d.get("usage") else nums
                if r.status_code == 200:
                    cand = (d.get("candidates" if gem else "choices") or [{}])[0]
                    msg = cand.get("content" if gem else "message") or {}
                    status = "ok" if (msg.get("parts") if gem else msg.get("content") or msg.get("tool_calls")) else "empty"
            except (AttributeError, TypeError, ValueError, KeyError):
                status = "invalid" if r.status_code == 200 else status
            if p["input_rate"] and p["output_rate"] and any(nums):
                cost = ((nums[0] + nums[4]) * p["input_rate"] + (nums[1] + (nums[3] if gem else 0)) * p["output_rate"]) / 1e6
            return r
        finally:
            t.failure = "" if status == "ok" else status
            if not getattr(t, "turn", None):
                t.__dict__.clear()
            with self.db(True) as c:
                c.execute(
                    "update calls set status=?,ms=?,inp=?,outp=?,cache=?,think=?,tool=?,est_i=?,est_o=?,cost=?,held=0 where id=?",
                    (status, round(1000 * (time.monotonic() - start)), *nums, cost, i),
                )

    def alert(self) -> str:
        with self.db(True) as c:
            p = self.policy(c)
            day, left, _, _ = self.limits(c, p)
            if not p["day"] or not p["alert"] or (p["day"] - left["day"]) * 100 < p["day"] * p["alert"]:
                return ""
            c.execute("create table if not exists alerts(day real primary key)")
            if c.execute("insert or ignore into alerts values(?)", (day,)).rowcount:
                return f"Daily AI budget: {left['day']} configured requests left."
        return ""

    def report(self) -> dict[str, Any]:
        with self.db() as c:
            p = self.policy(c)
            day, left, _, used = self.limits(c, p)
            mlims = self.model_limits(c)
            now = time.time()
            rows = c.execute(
                """select provider,count(*),sum(status='ok'),sum(inp),sum(outp),sum(cache),sum(think),sum(tool),
                sum(est_i or est_o),sum(retry),sum(fallback),round(avg(ms)),sum(cost),sum(status='pending')
                from calls where stamp>=? group by provider""",
                (day,),
            ).fetchall()
            totals = {
                k: sum((r[i] or 0) for r in rows)
                for i, k in enumerate("provider attempts success input output cached thinking tool estimated retries fallback ms cost pending".split())
                if i
            }
            count, cloud, ms = c.execute("select count(*),total(cloud),round(avg(ms)) from turns where stamp>=?", (day,)).fetchone()
            errors = c.execute("select provider,status from calls where stamp>=? and status!='ok' order by id desc limit 4", (day,)).fetchall()
            last = c.execute("select provider,model from calls order by id desc limit 1").fetchone()
            rpm_all = int(c.execute("select count(*) from calls where stamp>=?", (now - 60.0,)).fetchone()[0] or 0)
            tpm_all = int(c.execute("select coalesce(sum(inp + outp), 0) from calls where stamp>=?", (now - 60.0,)).fetchone()[0] or 0)
            metrics = self.get_metrics(c)

            models_summary: dict[str, dict[str, Any]] = {}
            for mname, prof in mlims.items():
                mu = self.model_usage_window(c, mname, now)
                models_summary[mname] = {
                    **prof,
                    "used_today": mu["rpd_pt"],
                    "remaining_rpd_est": max(0, prof["safe_rpd"] - mu["rpd_pt"]),
                    "rpm_60s": mu["rpm_60s"],
                    "tpm_60s": mu["tpm_60s"],
                    "retry_in_s": mu["retry_in_s"],
                }

        rt_info = self._runtime_stats_cb() if callable(self._runtime_stats_cb) else {}
        if isinstance(rt_info, dict) and isinstance(rt_info.get("circuits"), dict):
            for mn, cinfo in rt_info["circuits"].items():
                nm = _norm_model_id(mn)
                if nm in models_summary:
                    models_summary[nm]["circuit"] = cinfo.get("state", "CLOSED")
                    models_summary[nm]["cooldown_s"] = cinfo.get("cooldown_s", 0.0)
                    models_summary[nm]["last_reason"] = cinfo.get("reason", "")
                    models_summary[nm]["last_code"] = cinfo.get("code", "")

        return dict(
            **totals,
            failed_requests=max(0,totals["attempts"]-totals["success"]-totals["pending"]),
            policy=p,
            used=used,
            left=left,
            providers={r[0]: r[1] for r in rows},
            commands=int(count or 0),
            cloud=int(cloud or 0),
            latency=ms or 0,
            errors=", ".join(" ".join(str(x) for x in e) for e in errors),
            last=" / ".join(last) if last else "",
            priced=any(r[12] is not None for r in rows),
            rpm_current=rpm_all,
            tpm_current=tpm_all,
            cache_hits=metrics.get("cache_hits", 0),
            dedup_hits=metrics.get("dedup_hits", 0),
            models=models_summary,
            queue_len=int(rt_info.get("queue_len", 0) or 0),
            active_concurrent=int(rt_info.get("active", 0) or 0),
            max_concurrent=int(p.get("max_concurrent", 1) or 1),
            rate_status=str(rt_info.get("rate_status", "Ready") or "Ready"),
            recovery_s=float(rt_info.get("recovery_s", 0.0) or 0.0),
            quota_note="Local ledger & configured safe ceilings (live Google studio balance not queried by API)",
        )

