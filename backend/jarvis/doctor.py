"""python main.py --doctor : checks every part of JARVIS and says how to fix what's missing."""
from __future__ import annotations

import importlib
import sys
import time

OK, WARN, BAD = "  [ OK ]", "  [WARN]", "  [FAIL]"


def _p(tag, msg):
    print(f"{tag} {msg}")


def run() -> int:
    from . import config, winapi
    print("\nJARVIS doctor\n=============")
    problems = 0
    warns = 0
    v = sys.version_info
    _p(OK if v >= (3, 11) else BAD, f"Python {v.major}.{v.minor}.{v.micro}")
    s = config.load_settings()

    mods = {
        "requests": "core", "starlette": "phone remote", "uvicorn": "phone remote", "numpy": "voice",
        "sounddevice": "microphone/speaker", "openwakeword": "'Hey Jarvis' wake word",
        "faster_whisper": "speech recognition + voice playback", "edge_tts": "natural voice",
        "psutil": "system status", "pycaw": "volume control", "comtypes": "volume control",
        "screen_brightness_control": "brightness", "mss": "screenshots / phone screen view", "PIL": "images",
        "pyperclip": "clipboard", "keyboard": "global hotkeys", "qrcode": "phone pairing QR code",
        "webview": "HUD window (pywebview)", "ddgs": "web search", "win32com": "offline voice (pywin32)",
    }
    for m, what in mods.items():
        try:
            importlib.import_module(m)
            _p(OK, f"{m:<26} {what}")
        except Exception as e:
            problems += 1
            _p(BAD, f"{m:<26} {what}  ->  pip install -r requirements.txt  ({type(e).__name__})")

    print("\nScreens")
    mons = winapi.list_monitors(s.screens.order)
    for m in mons:
        _p(OK, f"{m.describe()}  [{m.name}]")
    if not mons:
        _p(WARN, "No screens detected (not on Windows?)")

    print("\nAudio")
    try:
        import sounddevice as sd
        d = sd.query_devices(kind="input")
        _p(OK, f"Microphone: {d['name']}")
        o = sd.query_devices(kind="output")
        _p(OK, f"Speaker: {o['name']}")
    except Exception as e:
        problems += 1
        _p(BAD, f"Audio devices: {e}")

    print("\nSpeech recognition")
    try:
        from .voice.stt import add_cuda_dll_paths
        add_cuda_dll_paths()
        import ctranslate2
        n = ctranslate2.get_cuda_device_count()
        _p(OK if n else WARN, f"NVIDIA GPUs usable by faster-whisper: {n}"
           + ("" if n else "  (CPU will be used: fine, a little slower)"))
    except Exception as e:
        _p(WARN, f"GPU check: {e}")

    print("\nWake word")
    try:
        from .voice.wake import WakeWord
        WakeWord(s.voice.wake_word)
        _p(OK, "'Hey Jarvis' model loaded")
    except Exception as e:
        problems += 1
        _p(BAD, f"Wake word: {str(e)[:160]}  (push-to-talk {s.voice.push_to_talk_hotkey} still works)")

    print("\nVoice")
    try:
        from .voice.tts import TTS
        t0 = time.time()
        TTS(s.voice.tts_voice, s.voice.tts_rate, s.network.proxy).synth_edge("Systems check.")
        _p(OK, f"Natural voice {s.voice.tts_voice} ({time.time() - t0:.1f}s)")
    except Exception as e:
        _p(WARN, f"Natural voice unavailable ({str(e)[:160]}); the offline Windows voice will be used")

    print("\nAI brains (tried in this order: " + " -> ".join(s.ai.providers) + ")")
    import urllib.request
    prox = urllib.request.getproxies().get("https") or s.network.proxy
    print(f"         Internet proxy in use: {prox or 'none'}")
    from .brain.llm import Gemini, Ollama, build_cloud_providers
    key = s.secrets.gemini_api_key
    if "gemini" in s.ai.providers:
        if not key:
            _p(WARN, "Gemini: no GEMINI_API_KEY in .env  (free key: https://aistudio.google.com/apikey)")
        else:
            print("         Gemini: testing (up to 20 s)...", flush=True)
            g = Gemini(key, s.ai.gemini_model, list(s.ai.gemini_fallback_models), s.ai.thinking_level, 15)
            try:
                t0 = time.time()
                txt = g.simple("Reply with just: online", timeout=20)
                _p(OK, f"Gemini {g.active_model}: '{txt[:30]}' in {time.time() - t0:.1f}s")
            except Exception as e:
                warns += 1
                _p(WARN, f"Gemini not usable: {g.last_error or str(e)[:140]}")
                if g.cooldown:
                    print("         Free-tier quotas reset at midnight US Pacific time (15:00/16:00 in China).")
    clouds = build_cloud_providers(s)
    for name, c in clouds.items():
        if name not in s.ai.providers:
            continue
        if not c.configured:
            _p(WARN, f"{name}: key found but no model set (add {name.upper()}_MODEL=... to .env) - skipped")
            continue
        print(f"         {name}: testing...", flush=True)
        try:
            t0 = time.time()
            msg = c.chat([{"role": "user", "content": "Reply with just: online"}], timeout=20)
            _p(OK, f"{name} ({c.model}): '{(msg.get('content') or '')[:30]}' in {time.time() - t0:.1f}s")
        except Exception as e:
            warns += 1
            _p(WARN, f"{name} not working: {c.last_error or str(e)[:140]}")
    o = Ollama(s.ai.ollama_url, s.ai.ollama_model, s.ai.ollama_vision_model)
    print("         Ollama: checking / starting...", flush=True)
    if o.ensure_running():
        _p(OK, f"Ollama running. Using '{o.model}' (laptop control offline: {'yes' if o.tools_ok else 'NO'}). "
               f"Installed: {', '.join(o.models[:8])}")
        if not o.tools_ok or not any(m.split(':')[0] == s.ai.ollama_model.split(':')[0] for m in o.models):
            _p(WARN, f"For the best offline brain run:  ollama pull {s.ai.ollama_model}")
    else:
        _p(WARN, f"Ollama not installed/running (offline backup brain). Get it at ollama.com, then: ollama pull {s.ai.ollama_model}")

    print("\nPhone remote")
    from .remote.server import lan_ips
    _p(OK, f"Phone address on your Wi-Fi: http://{lan_ips()[0]}:{s.remote.port}/remote")
    if s.remote.tunnel == "cloudflared":
        from .remote.tunnel import find_cloudflared
        _p(OK if find_cloudflared() else BAD, "cloudflared " + ("found" if find_cloudflared() else
                                                               "missing -> winget install --id Cloudflare.cloudflared"))
    if problems:
        print(f"\n{problems} problem(s) to fix above.\n")
    elif warns:
        print(f"\nJARVIS will run, but {warns} AI brain(s) above aren't usable right now.\n")
    else:
        print("\nAll good!\n")
    return 0 if not problems else 1

