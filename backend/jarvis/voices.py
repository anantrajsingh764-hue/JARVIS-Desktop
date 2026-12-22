"""JARVIS's voices: a short list of good natural voices, a spoken voice picker, and the tools to switch.

The chosen voice is saved in settings.toml ([voice] tts_voice) and stays until you change it again.
Say "change your voice", "list your voices", "use Sonia's voice", or pick one on the phone (Controls).
"""
from __future__ import annotations

import logging
import re
import threading

from . import config, runtime
from .textnum import digits
from .tools.registry import tool

log = logging.getLogger("voices")

CATALOG = [
    {"id": "en-GB-RyanNeural", "name": "Ryan", "desc": "British man (the classic JARVIS)"},
    {"id": "en-GB-ThomasNeural", "name": "Thomas", "desc": "British man, calm"},
    {"id": "en-GB-SoniaNeural", "name": "Sonia", "desc": "British woman"},
    {"id": "en-US-AndrewNeural", "name": "Andrew", "desc": "American man, warm"},
    {"id": "en-US-GuyNeural", "name": "Guy", "desc": "American man, news style"},
    {"id": "en-US-AvaNeural", "name": "Ava", "desc": "American woman, friendly"},
    {"id": "en-US-JennyNeural", "name": "Jenny", "desc": "American woman, assistant style"},
    {"id": "en-NG-AbeoNeural", "name": "Abeo", "desc": "Nigerian man"},
    {"id": "en-NG-EzinneNeural", "name": "Ezinne", "desc": "Nigerian woman"},
    {"id": "en-AU-WilliamNeural", "name": "William", "desc": "Australian man"},
    {"id": "en-AU-NatashaNeural", "name": "Natasha", "desc": "Australian woman"},
    {"id": "en-IE-ConnorNeural", "name": "Connor", "desc": "Irish man"},
]
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
            "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "last": len(CATALOG)}
ACCENTS = {"british": "en-GB", "english": "en-GB", "uk": "en-GB", "american": "en-US", "us": "en-US",
           "nigerian": "en-NG", "naija": "en-NG", "australian": "en-AU", "aussie": "en-AU", "irish": "en-IE"}
MALE = {"man", "male", "guy", "boy", "gentleman", "masculine"}
FEMALE = {"woman", "female", "lady", "girl", "feminine"}
_edge_list: list[dict] = []


def current_voice() -> dict:
    vid = runtime.settings().voice.tts_voice
    for v in CATALOG:
        if v["id"] == vid:
            return v
    name = re.sub(r"^[a-z]{2}-[A-Z]{2}-|Neural$|Multilingual", "", vid)
    return {"id": vid, "name": name or vid, "desc": vid}


def _online_voices() -> list[dict]:
    """Every English voice Microsoft offers (fetched once), for names outside the short list."""
    global _edge_list
    if _edge_list:
        return _edge_list
    try:
        import asyncio

        import edge_tts
        allv = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), timeout=10))
        _edge_list = [{"id": v["ShortName"], "name": re.sub(r"^[a-z]{2}-[A-Z]{2}-|Neural$|Multilingual", "",
                                                            v["ShortName"]),
                       "desc": f"{v.get('Gender', '')} {v.get('Locale', '')}"}
                      for v in allv if str(v.get("Locale", "")).startswith("en-")]
    except Exception as e:
        log.debug("voice list failed: %s", e)
    return _edge_list


def find_voice(query: str) -> dict | None:
    """'Sonia', 'number 3', 'the third one', 'British woman', 'en-GB-SoniaNeural' -> a voice."""
    q = digits((query or "").lower()).strip()
    if not q:
        return None
    for v in CATALOG:
        if v["id"].lower() == q:
            return v
    for w, n in ORDINALS.items():  # before numbers: "the second one" must not read as "1"
        if re.search(rf"\b{w}\b", q):
            return CATALOG[n - 1]
    m = re.search(r"\b(\d{1,2})\b", q)
    if m and 1 <= int(m.group(1)) <= len(CATALOG):
        return CATALOG[int(m.group(1)) - 1]
    for v in CATALOG:
        if re.search(rf"\b{v['name'].lower()}\b", q):
            return v
    words = set(re.findall(r"[a-z]+", q))
    loc = next((ACCENTS[w] for w in words if w in ACCENTS), None)
    gender = "m" if words & MALE else ("f" if words & FEMALE else None)
    if loc or gender:
        for v in CATALOG:
            is_m = " man" in " " + v["desc"]
            if (loc is None or v["id"].startswith(loc)) and (gender is None or (gender == "m") == is_m):
                return v
    for v in _online_voices():  # any other Microsoft English voice by name
        if v["name"].lower() in words or v["id"].lower() == q:
            return v
    return None


def apply_voice(v: dict) -> None:
    J = runtime.J
    s = runtime.settings()
    try:
        config.save_setting("voice", "tts_voice", v["id"], s)
    except Exception as e:
        log.warning("Couldn't save the voice to settings.toml: %s", e)
        s.voice.tts_voice = v["id"]
    if J is not None:
        J.tts.set_voice(v["id"])
        try:
            J.monitor.state["voice_chosen"] = True
            J.monitor._save()
        except Exception:
            pass
        J.bus.publish("voice_changed", voice=v["id"], name=v["name"])
    log.info("Voice set to %s (%s)", v["name"], v["id"])


def mark_chosen() -> None:
    J = runtime.J
    if J is not None:
        J.monitor.state["voice_chosen"] = True
        J.monitor._save()


def run_picker(intro: str = "Here are the voices I can use.") -> str:
    """Speak every voice in its own sound, then ask which one. Returns the closing question."""
    J = runtime.J
    if J is None:
        return "Voices: " + ", ".join(f"{i}. {v['name']}, {v['desc']}" for i, v in enumerate(CATALOG, 1))
    items = [(None, intro)]
    for i, v in enumerate(CATALOG, 1):
        items.append((v["id"], f"Number {i}. I'm {v['name']}."))
    J.bus.set_state("speaking")
    J.tts.speak_many(items)
    if J.brain is not None:
        J.brain.fast.pending_voice = True
        J.brain.fast.pending_voice_until = __import__("time").time() + 90
    return "Which voice would you like? Say the name or the number, or say keep this one."


# ---------------------------------------------------------------------------
# Tools for the AI (and the phone's Controls tab)
# ---------------------------------------------------------------------------

@tool(core=True)
def list_voices() -> dict:
    """The voices JARVIS can speak with, and which one is in use now."""
    cur = current_voice()
    return {"current": f"{cur['name']} ({cur['desc']})",
            "voices": [{"number": i, "name": v["name"], "description": v["desc"]} for i, v in enumerate(CATALOG, 1)],
            "tip": "Call preview_voices to let the user hear them, set_voice to switch."}


@tool(core=True)
def set_voice(voice: str) -> str:
    """Change JARVIS's speaking voice permanently (until changed again).

    Args:
        voice: a name (Ryan, Sonia, Andrew, Ava, Abeo...), a number from list_voices, or a description like "British woman"
    """
    v = find_voice(voice)
    if not v:
        return f"I don't have a voice called '{voice}'. Options: " + ", ".join(x["name"] for x in CATALOG) + "."
    apply_voice(v)
    return f"Done. I'm {v['name']} now, {v['desc']}. I'll keep this voice until you change it."


@tool()
def preview_voices(voices: list[str] | None = None) -> str:
    """Let the user hear voices (each says its name in its own voice). Omit voices to play all of them.

    Args:
        voices: names or numbers to play
    """
    J = runtime.J
    chosen = [find_voice(x) for x in (voices or [])] if voices else list(CATALOG)
    chosen = [v for v in chosen if v]
    if J is not None and chosen:
        J.tts.speak_many([(v["id"], f"Hi, I'm {v['name']}.") for v in chosen])
    return "Played: " + ", ".join(v["name"] for v in chosen)


@tool()
def preview_voice(voice: str) -> str:
    """Play one voice saying a short sample.

    Args:
        voice: name or number
    """
    v = find_voice(voice)
    if not v:
        return f"No voice called '{voice}'."
    J = runtime.J
    if J is not None:
        threading.Thread(target=J.tts.speak, args=(f"Hello, I'm {v['name']}. This is how I sound as JARVIS.", v["id"]),
                         daemon=True).start()
    return f"Playing {v['name']}."

