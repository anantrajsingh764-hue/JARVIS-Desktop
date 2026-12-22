"""AI providers. Both are called over plain HTTPS/REST (no SDK), so SDK updates can't break JARVIS.

* Gemini (cloud): fast and smart, uses function calling for tools.
* Ollama (local): offline fallback.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time

import requests

from .api_tracker import TRACKER, estimate_tokens

log = logging.getLogger("llm")


class LLMError(Exception):
    """Base error."""


class Offline(LLMError):
    """Provider unreachable (no internet, VPN off, region blocked, server down)."""


class QuotaError(LLMError):
    """Rate limit / quota reached."""


class AuthError(LLMError):
    """Bad or missing API key."""


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

def _quota_info(resp) -> tuple[float, str]:
    """(seconds to wait, short reason) from a Gemini 429 response."""
    wait, what = 60.0, "quota or rate limit reached"
    try:
        err = resp.json().get("error", {})
        for d in err.get("details", []):
            t = d.get("@type", "")
            if t.endswith("RetryInfo") and d.get("retryDelay"):
                wait = float(str(d["retryDelay"]).rstrip("s") or 60)
            if t.endswith("QuotaFailure"):
                for v in d.get("violations", []):
                    qid = v.get("quotaId", "")
                    val = v.get("quotaValue", "")
                    if "PerDay" in qid:
                        what = f"daily free quota used up ({val}/day)" if val else "daily quota used up"
                        wait = max(wait, _seconds_to_pacific_midnight())
                    elif "PerMinute" in qid:
                        what = f"per-minute limit ({val}/min)" if val else "per-minute limit"
        if "limit: 0" in err.get("message", ""):
            what, wait = "no free quota for this model", 6 * 3600
    except Exception:
        pass
    return wait, what


def _seconds_to_pacific_midnight() -> float:
    import datetime as _dt
    try:
        from zoneinfo import ZoneInfo
        now = _dt.datetime.now(ZoneInfo("America/Los_Angeles"))
    except Exception:  # no tz database: assume UTC-8
        now = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=-8)))
    tomorrow = (now + _dt.timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
    return (tomorrow - now).total_seconds()


class Gemini:
    BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: str, model: str, fallbacks: list[str], thinking_level: str = "low",
                 timeout: float = 25):
        self.key = api_key
        self.models = [m for m in [model, *fallbacks] if m]
        self.thinking_level = thinking_level
        self.timeout = timeout
        self.http = requests.Session()
        self.no_thinking: set[str] = set()
        self.bad_models: set[str] = set()
        self.cooldown: dict[str, float] = {}
        self.active_model = self.models[0] if self.models else ""
        self.down_until = 0.0
        self.last_error = ""
        self.vision_ok = True

    @property
    def configured(self) -> bool:
        return bool(self.key)

    @property
    def available(self) -> bool:
        return self.configured and time.time() >= self.down_until

    def mark_down(self, seconds: float, why: str) -> None:
        self.fails = getattr(self, "fails", 0) + 1
        seconds = min(900, seconds * 2 ** min(self.fails - 1, 4))  # back off more after repeated failures
        self.down_until = time.time() + seconds
        self.last_error = why
        log.warning("Gemini unavailable for %ds: %s", seconds, why)

    def generate(self, contents: list, system: str | None = None, tools: list | None = None,
                 tool_mode: str = "AUTO", json_mode: bool = False, timeout: float | None = None) -> dict:
        """Returns the raw response JSON. Tries fallback models on 404/5xx."""
        if not self.key:
            raise AuthError("No Gemini API key")
        last: Exception | None = None
        now = time.time()
        usable = [m for m in self.models if m not in self.bad_models and self.cooldown.get(m, 0) <= now]
        if not usable:
            raise QuotaError("every Gemini model is out of quota for now")
        for model in usable:
            body: dict = {"contents": contents}
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
            if tools:
                body["tools"] = tools
                if any("functionDeclarations" in t for t in tools):
                    body["toolConfig"] = {"functionCallingConfig": {"mode": tool_mode}}
            gen: dict = {}
            if self.thinking_level and model not in self.no_thinking:
                gen["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
            if json_mode:
                gen["responseMimeType"] = "application/json"
            if gen:
                body["generationConfig"] = gen
            for attempt in range(2):
                t0 = time.perf_counter()
                try:
                    r = self.http.post(f"{self.BASE}/models/{model}:generateContent",
                                       headers={"x-goog-api-key": self.key}, json=body,
                                       timeout=(5, timeout or self.timeout))
                except (requests.ConnectionError, requests.Timeout) as e:
                    # can't connect (VPN off / no internet): don't keep paying the wait for a while
                    connect_fail = isinstance(e, (requests.ConnectTimeout, requests.ConnectionError))
                    TRACKER.record_error("gemini", model, str(e)[:120])
                    self.mark_down(120 if connect_fail else 30, f"can't reach Google ({type(e).__name__}) - VPN off?")
                    raise Offline(str(e)) from e
                txt = r.text[:600]
                if r.status_code == 200:
                    prev_fails = getattr(self, "fails", 0)
                    self.active_model = model
                    self.fails = 0
                    self.last_error = ""
                    data = r.json()
                    um = data.get("usageMetadata") or {}
                    p_tok = um.get("promptTokenCount")
                    c_tok = um.get("candidatesTokenCount")
                    TRACKER.record_success(
                        "gemini", model, (time.perf_counter() - t0) * 1000.0,
                        prompt_tokens=p_tok, completion_tokens=c_tok,
                        prompt_est_fallback=estimate_tokens(body),
                        completion_est_fallback=estimate_tokens(data),
                        recovered=prev_fails > 0,
                    )
                    return data
                low = txt.lower()
                if r.status_code == 400 and "thinking" in low and "generationConfig" in body:
                    self.no_thinking.add(model)
                    body["generationConfig"].pop("thinkingConfig", None)
                    if not body["generationConfig"]:
                        body.pop("generationConfig")
                    continue
                if "location is not supported" in low or "user location" in low:
                    self.mark_down(300, "Gemini is not available from your current location (VPN off?)")
                    raise Offline("region not supported")
                if r.status_code in (401, 403) or "api key not valid" in low or "api_key_invalid" in low:
                    self.mark_down(600, "API key rejected")
                    raise AuthError(txt)
                if r.status_code == 429:
                    wait, what = _quota_info(r)
                    self.cooldown[model] = time.time() + wait
                    log.warning("Gemini %s: %s; trying the next model", model, what)
                    self.last_error = f"{model}: {what}"
                    last = QuotaError(f"{model}: {what}")
                    break  # next model has its own quota
                if r.status_code == 404:
                    log.warning("Gemini model %s not found, trying the next one", model)
                    self.bad_models.add(model)
                    last = LLMError(txt)
                    break
                if r.status_code >= 500:
                    last = Offline(f"{r.status_code}: {txt}")
                    break  # try next model
                raise LLMError(f"{r.status_code}: {txt}")
        if isinstance(last, QuotaError):
            TRACKER.record_error("gemini", self.active_model, str(last))
            soonest = min((self.cooldown.get(m, 0) for m in self.models if m not in self.bad_models), default=0)
            self.down_until = max(self.down_until, soonest)
        if isinstance(last, Offline):
            TRACKER.record_error("gemini", self.active_model, str(last))
            self.mark_down(30, "Gemini server errors")
        raise last or LLMError("No Gemini model worked")

    @staticmethod
    def first_content(resp: dict) -> dict:
        cands = resp.get("candidates") or []
        if not cands:
            reason = (resp.get("promptFeedback") or {}).get("blockReason", "no answer")
            return {"role": "model", "parts": [{"text": f"(blocked: {reason})"}]}
        content = cands[0].get("content") or {"parts": []}
        content.setdefault("role", "model")
        content.setdefault("parts", [])
        return content

    @staticmethod
    def text_of(content: dict) -> str:
        return "".join(p.get("text", "") for p in content.get("parts", [])
                       if "text" in p and not p.get("thought")).strip()

    def simple(self, prompt: str, image_jpeg: bytes | None = None, system: str | None = None,
               json_mode: bool = False, tools: list | None = None, timeout: float = 30) -> str:
        parts: list = []
        if image_jpeg:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image_jpeg).decode()}})
        parts.append({"text": prompt})
        resp = self.generate([{"role": "user", "parts": parts}], system=system, json_mode=json_mode,
                             tools=tools, timeout=timeout)
        return self.text_of(self.first_content(resp))


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------

class Ollama:
    def __init__(self, url: str, model: str, vision_model: str = ""):
        self.url = url.rstrip("/")
        self.wanted = model
        self.vision_model = vision_model
        self.http = requests.Session()
        self.http.trust_env = False  # never send local traffic through a VPN proxy
        self._checked = 0.0
        self._ok = False
        self.model = ""
        self.models: list[str] = []
        self.tools_ok = True
        self.no_think = False

    def check(self, force: bool = False) -> bool:
        if not force and time.time() - self._checked < 30:
            return self._ok
        self._checked = time.time()
        try:
            r = self.http.get(f"{self.url}/api/tags", timeout=1.5)
            self.models = [m["name"] for m in r.json().get("models", [])]
            self._ok = bool(self.models)
        except Exception:
            self._ok, self.models = False, []
        if self._ok:
            self.model = self._pick()
        return self._ok

    def _caps(self, name: str) -> list[str]:
        try:
            r = self.http.post(f"{self.url}/api/show", json={"model": name}, timeout=5)
            return r.json().get("capabilities", []) or []
        except Exception:
            return []

    def _pick(self) -> str:
        wanted = self.wanted
        for m in self.models:
            if m == wanted or m.split(":")[0] == wanted or m == wanted + ":latest":
                self.tools_ok = "tools" in self._caps(m) or not self._caps(m)
                return m
        for m in self.models:
            caps = self._caps(m)
            if "tools" in caps and "embedding" not in caps:
                self.tools_ok = True
                return m
        self.tools_ok = False
        return next((m for m in self.models if "embed" not in m), self.models[0])

    @property
    def available(self) -> bool:
        return self.check()

    def chat(self, messages: list, tools: list | None = None, model: str | None = None, timeout: float = 120) -> dict:
        body = {"model": model or self.model, "messages": messages, "stream": False,
                "keep_alive": "30m", "options": {"num_ctx": 8192, "temperature": 0.4}}
        if tools and self.tools_ok:
            body["tools"] = tools
        if not self.no_think:
            body["think"] = False
        for _ in range(2):
            t0 = time.perf_counter()
            try:
                r = self.http.post(f"{self.url}/api/chat", json=body, timeout=timeout)
            except (requests.ConnectionError, requests.Timeout) as e:
                self._ok = False
                TRACKER.record_error("ollama", body["model"], str(e)[:120])
                raise Offline(str(e)) from e
            if r.status_code == 200:
                data = r.json()
                msg = data.get("message", {})
                TRACKER.record_success(
                    "ollama", body["model"], (time.perf_counter() - t0) * 1000.0,
                    prompt_tokens=data.get("prompt_eval_count"),
                    completion_tokens=data.get("eval_count"),
                    prompt_est_fallback=estimate_tokens(messages),
                    completion_est_fallback=estimate_tokens(msg),
                )
                return msg
            low = r.text.lower()
            if "think" in low and "think" in body:
                self.no_think = True
                body.pop("think")
                continue
            if "does not support tools" in low and "tools" in body:
                self.tools_ok = False
                body.pop("tools")
                continue
            raise LLMError(f"Ollama {r.status_code}: {r.text[:300]}")
        raise LLMError("Ollama request failed")

    # unified chat-provider interface (shared with OpenAICompat)
    name = "ollama"

    def tool_list(self, query: str = "") -> list:
        from ..tools import registry
        return registry.ollama_tools(core_only=True, query=query)

    @staticmethod
    def _repair_args(raw_args) -> dict:
        if isinstance(raw_args, dict):
            return raw_args
        if not isinstance(raw_args, str):
            return {}
        s = raw_args.strip()
        if not s:
            return {}
        try:
            v = json.loads(s)
            return v if isinstance(v, dict) else {}
        except Exception:
            pass
        # Repair trailing commas or single quotes commonly emitted by smaller models
        cleaned = re.sub(r",\s*([}\]])", r"\1", s)
        try:
            v = json.loads(cleaned)
            return v if isinstance(v, dict) else {}
        except Exception:
            pass
        try:
            import ast
            v = ast.literal_eval(cleaned)
            if isinstance(v, dict):
                return v
        except Exception:
            pass
        # Key=value fallback inside pseudo-call strings
        out: dict = {}
        for km in re.finditer(r"([A-Za-z_]\w*)\s*=\s*(?:'([^']*)'|\"([^\"]*)\"|(-?\d+(?:\.\d+)?|true|false))", s, re.I):
            val = km.group(2) if km.group(2) is not None else (km.group(3) if km.group(3) is not None else km.group(4))
            if str(val).lower() == "true":
                val = True
            elif str(val).lower() == "false":
                val = False
            elif re.fullmatch(r"-?\d+", str(val)):
                val = int(val)
            out[km.group(1)] = val
        return out

    @staticmethod
    def parse_calls(msg: dict) -> list[tuple[str, str, dict]]:
        out = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function", {})
            args = Ollama._repair_args(fn.get("arguments") or {})
            out.append((c.get("id") or f"call_{i}", fn.get("name", ""), args))
        if out:
            return out
        # Fallback: recover structured calls if model emitted <tool_call>{...}</tool_call> or <function=name>...</function>
        content = msg.get("content") or ""
        if content:
            from ..tools import registry
            for m_tc in re.finditer(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", content, re.S):
                try:
                    obj = json.loads(m_tc.group(1))
                    nm = str(obj.get("name", "")).strip()
                    if nm in registry.TOOLS:
                        args = Ollama._repair_args(obj.get("arguments") or obj.get("args") or {})
                        out.append((f"recovered_{len(out)}", nm, args))
                except Exception:
                    continue
            if not out:
                for m_fn in re.finditer(r"<function=([A-Za-z_]\w*)>(.*?)</function>", content, re.S):
                    nm = m_fn.group(1).strip()
                    if nm in registry.TOOLS:
                        out.append((f"recovered_{len(out)}", nm, Ollama._repair_args(m_fn.group(2))))
        return out

    @staticmethod
    def tool_message(call_id: str, name: str, result: str) -> dict:
        return {"role": "tool", "content": result, "tool_name": name}

    @staticmethod
    def assistant_message(msg: dict, content: str) -> dict:
        return {"role": "assistant", "content": content, "tool_calls": msg.get("tool_calls")}

    def ensure_running(self) -> bool:
        """Start the Ollama server in the background if it's installed but not running."""
        if self.check(force=True):
            return True
        if not self.url.startswith(("http://127.0.0.1", "http://localhost")):
            return False
        import os
        import shutil
        import subprocess
        exe = shutil.which("ollama") or os.path.expandvars(r"%LocalAppData%\Programs\Ollama\ollama.exe")
        if not exe or not os.path.isfile(exe):
            return False
        log.info("Starting Ollama (offline brain)...")
        try:
            subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=0x08000000 if os.name == "nt" else 0)
        except Exception as e:
            log.warning("Couldn't start Ollama: %s", e)
            return False
        for _ in range(15):
            time.sleep(1)
            if self.check(force=True):
                return True
        return False

    def vision(self, prompt: str, image_jpeg: bytes) -> str:
        model = self.vision_model if self.vision_model in self.models or any(
            m.startswith(self.vision_model) for m in self.models) else ""
        if not model:
            raise LLMError("No local vision model installed (try: ollama pull qwen2.5vl:3b)")
        msg = self.chat([{"role": "user", "content": prompt,
                          "images": [base64.b64encode(image_jpeg).decode()]}], model=model)
        return (msg.get("content") or "").strip()


# ---------------------------------------------------------------------------
# OpenAI-compatible clouds: OpenRouter, DeepSeek, Qwen (DashScope), OpenAI
# ---------------------------------------------------------------------------

PRESETS = {
    "nvidia": ("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", "qwen/qwen4-35b-a3b"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    # name: (base url, API-key variable in .env, default model)
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "openrouter/free"),
    "deepseek": ("https://api.deepseek.com", "DEEPSEEK_API_KEY", "deepseek-flash"),
    "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY", "qwen-plus"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", ""),
}


class OpenAICompat:
    def __init__(self, name: str, base_url: str, key: str, model: str, timeout: float = 20):
        self.name = name
        self.base = base_url.rstrip("/")
        self.key = key
        self.model = model
        self.timeout = timeout
        self.http = requests.Session()
        self.down_until = 0.0
        self.last_error = ""
        self.vision_ok = True
        # extra request options per provider; dropped automatically if the API rejects them
        self.extra: dict = {"reasoning_effort": "low"} if name == "deepseek" else {}

    @property
    def configured(self) -> bool:
        return bool(self.key and self.model)

    @property
    def available(self) -> bool:
        return self.configured and time.time() >= self.down_until

    def check(self, force: bool = False) -> bool:
        return self.available

    def mark_down(self, seconds: float, why: str) -> None:
        self.fails = getattr(self, "fails", 0) + 1
        seconds = min(900, seconds * 2 ** min(self.fails - 1, 4))
        self.down_until = time.time() + seconds
        self.last_error = why
        log.warning("%s unavailable for %ds: %s", self.name, seconds, why)

    def tool_list(self, query: str = "") -> list:
        from ..tools import registry
        return registry.ollama_tools(core_only=False, query=query)

    parse_calls = staticmethod(Ollama.parse_calls)

    @staticmethod
    def tool_message(call_id: str, name: str, result: str) -> dict:
        return {"role": "tool", "tool_call_id": call_id, "content": result}

    def assistant_message(self, msg: dict, content: str) -> dict:
        out = {"role": "assistant", "content": content, "tool_calls": msg.get("tool_calls")}
        if msg.get("reasoning_content") and self.name == "deepseek":
            out["reasoning_content"] = msg["reasoning_content"]  # DeepSeek wants it back during a tool loop
        return out

    def chat(self, messages: list, tools: list | None = None, model: str | None = None, timeout: float | None = None) -> dict:
        body: dict = {"model": model or self.model, "messages": messages, "max_tokens": 1500, **self.extra}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        headers = {"Authorization": f"Bearer {self.key}"}
        if self.name == "openrouter":
            headers.update({"HTTP-Referer": "https://github.com/jarvis-mark-ii", "X-Title": "JARVIS Mark II"})
        t0 = time.perf_counter()
        try:
            r = self.http.post(f"{self.base}/chat/completions", headers=headers, json=body,
                               timeout=(5, timeout or self.timeout))
        except (requests.ConnectionError, requests.Timeout) as e:
            TRACKER.record_error(self.name, body["model"], str(e)[:120])
            self.mark_down(120 if isinstance(e, requests.ConnectionError) else 30, f"network: {type(e).__name__}")
            raise Offline(str(e)) from e
        txt = r.text[:500]
        if r.status_code in (401, 403):
            TRACKER.record_error(self.name, body["model"], f"{r.status_code}: API key rejected")
            self.mark_down(600, "API key rejected")
            raise AuthError(txt)
        if r.status_code == 402 and self.name == "openrouter" and body["model"] != "openrouter/free":
            log.warning("OpenRouter credits are too low for %s; switching to free models (openrouter/free)", body["model"])
            self.model = "openrouter/free"
            return self.chat(messages, tools, "openrouter/free", timeout)
        if r.status_code in (402, 429):
            TRACKER.record_error(self.name, body["model"], f"{r.status_code}: quota/rate limit")
            self.mark_down(60, "no credits left" if r.status_code == 402 else "rate limit / quota")
            raise QuotaError(txt)
        if r.status_code >= 500:
            TRACKER.record_error(self.name, body["model"], f"server error {r.status_code}")
            self.mark_down(30, f"server error {r.status_code}")
            raise Offline(txt)
        if r.status_code == 400 and any(k in txt for k in self.extra):
            log.info("%s doesn't accept %s; retrying without it", self.name, ", ".join(self.extra))
            self.extra = {}
            return self.chat(messages, tools, model, timeout)
        if r.status_code != 200:
            TRACKER.record_error(self.name, body["model"], f"{r.status_code}: {txt[:120]}")
            raise LLMError(f"{self.name} {r.status_code}: {txt}")
        prev_fails = getattr(self, "fails", 0)
        self.fails = 0
        self.last_error = ""
        data = r.json()
        choices = data.get("choices") or []
        if not choices:
            TRACKER.record_error(self.name, body["model"], "empty choices")
            raise LLMError(f"{self.name}: empty answer {txt}")
        msg = choices[0].get("message") or {}
        usage = data.get("usage") or {}
        p_tok = usage.get("prompt_tokens")
        c_tok = usage.get("completion_tokens")
        TRACKER.record_success(
            self.name, body["model"], (time.perf_counter() - t0) * 1000.0,
            prompt_tokens=p_tok, completion_tokens=c_tok,
            prompt_est_fallback=estimate_tokens(messages) + estimate_tokens(tools),
            completion_est_fallback=estimate_tokens(msg),
            recovered=prev_fails > 0,
        )
        return msg

    def vision(self, prompt: str, image_jpeg: bytes) -> str:
        if not self.vision_ok:
            raise LLMError(f"{self.name} does not support vision")
        try:
            msg = self.chat([{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image_jpeg).decode()}},
            ]}], timeout=40)
        except LLMError as e:
            low = str(e).lower()
            if "400" in low and ("must be a string" in low or "image" in low or "multimodal" in low or "vision" in low):
                self.vision_ok = False
            raise
        return (msg.get("content") or "").strip()


def build_cloud_providers(settings) -> dict:
    out = {}
    keys = settings.secrets.keys

    for name, (base, key_var, default_model) in PRESETS.items():
        key = keys.get(key_var, "")
        model = getattr(settings.ai, f"{name}_model", "") or keys.get(f"{name.upper()}_MODEL", "") or default_model
        if key:
            out[name] = OpenAICompat(name, base, key, model, settings.ai.timeout_seconds)

    cf_token = keys.get("CLOUDFLARE_API_TOKEN", "")
    cf_account = keys.get("CLOUDFLARE_ACCOUNT_ID", "")
    cf_model = keys.get("CLOUDFLARE_MODEL", "") or "@cf/zai-org/glm-4.7-flash"

    if cf_token and cf_account:
        cf_base = f"https://api.cloudflare.com/client/v4/accounts/{cf_account}/ai/v1"
        out["cloudflare"] = OpenAICompat(
            "cloudflare",
            cf_base,
            cf_token,
            cf_model,
            settings.ai.timeout_seconds
        )
        out["cloudflare"].vision_ok = False

    return out

