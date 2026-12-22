"""Settings, paths, secrets and logging for JARVIS."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import secrets
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(os.environ.get("FUSION632_PROFILE") or Path(__file__).resolve().parent.parent)
DATA = ROOT / "data"
LOGS = ROOT / "logs"
WEB = Path(__file__).resolve().parent / "web"
SETTINGS_FILE = ROOT / "settings.toml"
ENV_FILE = ROOT / ".env"

IS_WINDOWS = sys.platform == "win32"

# Defaults. settings.toml only needs to contain what you want to change.
DEFAULTS: dict = {
    "user": {
        "name": "",               # what JARVIS calls you ("sir", "boss", your name...)
        "city": "",               # empty = detect from your internet connection
        "units": "metric",        # metric | imperial
        "browser": "",            # "" = Windows default, or brave / chrome / edge / firefox
        "music_service": "youtube",  # youtube | spotify | bilibili | local
        "music_folders": [],      # extra folders with music files (your Music folder is always included)
    },
    "ai": {
        "gemini_model": "gemini-flash-latest",
        "gemini_fallback_models": ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
        "thinking_level": "low",
        "google_search_grounding": False,   # paid Gemini tier only
        "providers": ["gemini", "openrouter", "deepseek", "qwen", "openai", "ollama"],  # tried in order
        "openrouter_model": "",             # "" = OPENROUTER_MODEL from .env, else openrouter/auto
        "deepseek_model": "",
        "qwen_model": "",
        "openai_model": "",
        "timeout_seconds": 15,
        "max_tool_steps": 20,
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_model": "qwen3:8b",
        "ollama_vision_model": "qwen2.5vl:3b",
        "history_turns": 10,
    },
    "voice": {
        "enabled": True,
        "wake_word": "hey_jarvis",          # built-in model name or path to your own .onnx model
        "wake_sensitivity": 0.5,            # 0.3 = very sensitive ... 0.8 = strict
        "wake_assist": True,                # near-misses are double-checked by speech recognition
        "wake_assist_threshold": 0.15,
        "barge_in": True,                   # say "Hey Jarvis" while it's talking to interrupt
        "push_to_talk_hotkey": "ctrl+alt+j",
        "stop_hotkey": "ctrl+alt+s",
        "mic_device": "",                   # "" = Windows default, or part of the mic's name
        "stt_model": "large-v3-turbo",
        "stt_cpu_model": "small",        # multilingual local model (English, Hindi & Hinglish) with CPU fallback
        "stt_device": "auto",               # auto | cuda | cpu
        "stt_beam_size": 1,
        "gemini_stt": False,                # optional cloud STT disabled by default (uses local Whisper)
        "end_silence_seconds": 1.0,         # pause that ends a command (longer pauses allowed early on)
        "max_command_seconds": 20,
        "listen_timeout_seconds": 6,
        "follow_up_seconds": 5,             # keep listening this long after a reply (0 = off)
        "conversation_window_seconds": 10,  # active multi-turn voice conversation window without wake word
        "tts_voice": "en-GB-RyanNeural",
        "tts_rate": "+6%",
        "chimes": True,
    },
    "hud": {
        "enabled": True,
        "style": "orb",                     # orb = small glowing dot | panel = the big HUD
        "orb_size": 130,                    # room for the glow; the dot itself is much smaller
        "idle_color": "#2f8cff",            # standby
        "listen_color": "#1fe08f",          # listening to you
        "think_color": "#ffb02e",           # thinking
        "speak_color": "#a45cff",           # talking
        "position": "top-right",            # top-right | top-left | bottom-right | bottom-left
        "screen": 1,
        "width": 390,
        "height": 640,
        "hotkey": "ctrl+alt+h",
        "hide_from_screenshots": True,
    },
    "remote": {
        "enabled": True,
        "port": 8765,
        "tunnel": "none",                   # none | cloudflared
        "public_url": "",                   # your own fixed address (named tunnel, ngrok domain...)
        "speak_phone_replies": False,
        "announce_phone": True,
        "stream_width": 1280,
        "stream_quality": 60,
    },
    "screens": {
        "order": "primary-first",           # primary-first | left-to-right | windows
    },
    "alerts": {
        "enabled": True,
        "dnd": False,                       # Do Not Disturb: suppresses non-alarm proactive speech/push alerts
        "battery_alerts": True,
        "cpu_alerts": True,
        "network_alerts": True,
        "study_reminders": True,
        "battery_low": 20,
        "battery_full": 98,
        "cpu_high": 90,
        "disk_low_gb": 5,
        "quiet_hours": "23:00-07:00",
        "daily_briefing_time": "08:00",     # "" = off
        "briefing_on_startup": True,        # first start of the day (5am-noon) gives a briefing
        "ntfy_topic": "",                   # phone push via ntfy.sh (optional)
        "ntfy_server": "https://ntfy.sh",
        "bark_url": "",                     # iPhone push via Bark (optional), e.g. https://api.day.app/KEY
    },
    "news": {
        "feeds": [
            "https://www.bing.com/news/search?q=top+stories&format=rss",
            "https://feeds.bbci.co.uk/news/world/rss.xml",
        ],
        "headlines": 3,
    },
    "network": {
        "proxy": "",                        # e.g. http://127.0.0.1:7890 if you use a VPN client
    },
    "safety": {
        "allow_shell": False,               # let the AI run PowerShell commands (always asks first)
    },
}


def _ns(obj):
    if isinstance(obj, dict):
        return SimpleNamespace(**{k: _ns(v) for k, v in obj.items()})
    return obj


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def read_env(path: Path = ENV_FILE) -> dict:
    env = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def load_settings(path: Path = SETTINGS_FILE) -> SimpleNamespace:
    user = {}
    if path.exists():
        try:
            with open(path, "rb") as f:
                user = tomllib.load(f)
        except Exception as e:  # keep running with defaults, but say why
            print(f"[JARVIS] settings.toml has an error, using defaults: {e}")
    merged = _merge(DEFAULTS, user)
    env = read_env()
    key_names = ("NVIDIA_API_KEY", "NVIDIA_MODEL", "GROQ_API_KEY", "GROQ_MODEL", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "OPENAI_API_KEY",
                "OPENROUTER_MODEL", "DEEPSEEK_MODEL", "QWEN_MODEL", "OPENAI_MODEL",
"CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_MODEL")
    keys = {k: (os.environ.get(k) or env.get(k, "")) for k in key_names}
    merged["secrets"] = {"gemini_api_key": keys["GEMINI_API_KEY"]}
    if env.get("GEMINI_MODEL") and "gemini_model" not in user.get("ai", {}):
        merged["ai"]["gemini_model"] = env["GEMINI_MODEL"]
    s = _ns(merged)
    s.secrets.keys = keys
    s.raw = merged
    proxy = s.network.proxy
    if proxy:
        os.environ.setdefault("HTTPS_PROXY", proxy)
        os.environ.setdefault("HTTP_PROXY", proxy)
    return s


def toml_set(text: str, section: str, key: str, value) -> str:
    """Change `key = ...` inside [section] of settings text, keeping its comment (adds it if missing)."""
    import re
    if isinstance(value, bool):
        lit = "true" if value else "false"
    elif isinstance(value, (int, float)):
        lit = str(value)
    else:
        lit = '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'
    m = re.search(rf"^\[{re.escape(section)}\]\s*$", text, re.M)
    if not m:
        return text.rstrip("\n") + f"\n\n[{section}]\n{key} = {lit}\n"
    start = m.end()
    nxt = re.search(r"^\[", text[start:], re.M)
    end = start + (nxt.start() if nxt else len(text[start:]))
    block = text[start:end]
    pat = re.compile(rf'^({re.escape(key)}\s*=\s*)("[^"\n]*"|[^\s#]+)(.*)$', re.M)
    if pat.search(block):
        block = pat.sub(lambda mm: mm.group(1) + lit + mm.group(3), block, count=1)
    else:
        block = f"\n{key} = {lit}" + block
    return text[:start] + block + text[end:]


def save_setting(section: str, key: str, value, settings=None) -> None:
    """Permanently change one setting in settings.toml (and in the running settings object)."""
    text = SETTINGS_FILE.read_text(encoding="utf-8") if SETTINGS_FILE.exists() else ""
    new = toml_set(text, section, key, value)
    tomllib.loads(new)  # never write a broken file
    tmp = SETTINGS_FILE.with_suffix(".toml.tmp")
    tmp.write_text(new, encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)
    if settings is not None:
        setattr(getattr(settings, section), key, value)


def remote_token() -> str:
    """Random secret that pairs phones. Delete data/secret.json to unpair every phone."""
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / "secret.json"
    try:
        tok = json.loads(f.read_text())["token"]
        if len(tok) >= 24:
            return tok
    except Exception:
        pass
    tok = secrets.token_urlsafe(24)
    f.write_text(json.dumps({"token": tok}))
    return tok


def reset_token() -> str:
    try:
        (DATA / "secret.json").unlink()
    except FileNotFoundError:
        pass
    return remote_token()


def load_json(name: str, default):
    f = DATA / name
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(name: str, value) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / name
    tmp = f.with_suffix(f.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, f)


def setup_logging(verbose: bool = False) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    fh = logging.handlers.RotatingFileHandler(LOGS / "jarvis.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.DEBUG if verbose else logging.INFO)
    ch.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    root.handlers[:] = [fh, ch]
    for noisy in ("urllib3", "asyncio", "faster_whisper", "httpx", "PIL", "comtypes", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:  # Windows consoles: avoid crashes on non-ASCII text
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

