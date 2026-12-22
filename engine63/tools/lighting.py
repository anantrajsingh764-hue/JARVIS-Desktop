"""Deterministic local voice control for the configured study-room Wipro smart batten.

Supports zero-cost LAN control via Tuya protocol (pure Python + cryptography, or
optional tinytuya) and optional local Home Assistant REST API without any UI or
keyboard automation. All credentials stay strictly out of source, logs, and outputs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
from typing import Any
import uuid
import zlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
import requests

from .. import config
from ..textnum import digits as _digits, parse_duration as _parse_duration, say_duration as _say_duration
from . import ypt
from .registry import tool

log = logging.getLogger("tools.lighting")

DEFAULT_TARGET_ID = "study_tube_light"
DEFAULT_TARGET_NAME = "study-room tube light"

_music_lock = threading.Lock()
_music_previous_modes: dict[str, str] = {}

# Tuya LAN constants
_PREFIX_55AA = 0x000055AA
_SUFFIX_AA55 = 0x0000AA55
_CMD_CONTROL = 0x07
_CMD_STATUS = 0x08
_CMD_DP_QUERY = 0x0A
_CMD_CONTROL_NEW = 0x0D
_V33_HEADER = b"3.3" + b"\x00" * 12

# Standard Wipro Next / Tuya Smart Batten presets and color HSV map (H: 0..360, S/V: 0..1000)
COLOR_HSV: dict[str, tuple[int, int, int]] = {
    "red": (0, 1000, 1000),
    "orange": (30, 1000, 1000),
    "yellow": (60, 1000, 1000),
    "green": (120, 1000, 1000),
    "cyan": (180, 1000, 1000),
    "aqua": (180, 1000, 1000),
    "blue": (240, 1000, 1000),
    "purple": (275, 1000, 1000),
    "violet": (275, 1000, 1000),
    "magenta": (300, 1000, 1000),
    "pink": (325, 850, 1000),
}

LIGHT_PRESETS: dict[str, dict[str, Any]] = {
    "study": {
        "label": "study lighting",
        "power": True,
        "work_mode": "white",
        "brightness": 100,
        "color_temp": 100,
        "desc": "bright cool white",
    },
    "night": {
        "label": "night lighting",
        "power": True,
        "work_mode": "white",
        "brightness": 15,
        "color_temp": 0,
        "desc": "dim warm white",
    },
}

DEFAULT_DP_MAP: dict[str, str] = {
    "switch": "20",
    "work_mode": "21",
    "brightness": "22",
    "color_temp": "23",
    "colour_data": "24",
}

_ROOM_REJECT_RE = re.compile(
    r"\b(bedroom|living ?room|drawing ?room|hall|kitchen|bathroom|balcony|dining|guest ?room|garage|corridor)\b",
    re.I,
)
_STUDY_TARGET_RE = re.compile(
    r"\b(?:(?:the|my|this)\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)\b",
    re.I,
)


@dataclass
class LightCommand:
    action: str  # power | brightness | preset | color | white_tone | status | invalid_brightness | wrong_target
    power: bool | None = None
    brightness: int | None = None
    preset: str = ""
    color: str = ""
    color_temp: int | None = None
    target_hint: str = ""
    error: str = ""


@dataclass
class TransportOutcome:
    ok: bool
    confirmed: bool = False
    ack_only: bool = False
    reachable: bool = True
    state: dict[str, Any] = field(default_factory=dict)
    error: str = ""


def _redact_secret_text(msg: str, secret: str = "") -> str:
    s = str(msg or "")
    if secret and len(secret) >= 4:
        s = s.replace(secret, "[hidden]")
    s = re.sub(r"(?i)(?:local_key|token|secret|key)\s*[:=]\s*\S+", "[hidden]", s)
    return s


def _encode_tuya_hsv(hue: int, sat: int = 1000, val: int = 1000) -> str:
    h = max(0, min(360, int(hue)))
    s = max(0, min(1000, int(sat)))
    v = max(0, min(1000, int(val)))
    return f"{h:04x}{s:04x}{v:04x}"


def _tuya_aes_ecb_encrypt(key: bytes, data: bytes) -> bytes:
    padder = PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(padded) + enc.finalize()


def _tuya_aes_ecb_decrypt(key: bytes, data: bytes) -> bytes:
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    raw = dec.update(data) + dec.finalize()
    unpadder = PKCS7(128).unpadder()
    return unpadder.update(raw) + unpadder.finalize()


def _pack_55aa(cmd: int, seqno: int, payload: bytes) -> bytes:
    length = len(payload) + 8  # +4 crc +4 suffix
    header = struct.pack(">IIII", _PREFIX_55AA, seqno, cmd, length)
    crc = zlib.crc32(header + payload) & 0xFFFFFFFF
    return header + payload + struct.pack(">II", crc, _SUFFIX_AA55)


def _unpack_55aa(buf: bytes) -> tuple[int, int, int, bytes] | None:
    if len(buf) < 24:
        return None
    prefix, seqno, cmd, length = struct.unpack(">IIII", buf[:16])
    if prefix != _PREFIX_55AA or length < 8 or len(buf) < 16 + length:
        return None
    retcode = struct.unpack(">I", buf[16:20])[0]
    payload = buf[20 : 16 + length - 8]
    return seqno, cmd, retcode, payload


class TuyaLocalTransport:
    """Minimal zero-dependency Tuya LAN v3.3 controller (falls back to tinytuya if v3.4)."""

    def __init__(self, device: dict[str, Any], timeout: float = 3.0):
        self.device = device
        self.timeout = max(0.5, float(timeout))
        self.ip = str(device.get("ip") or "").strip()
        self.device_id = str(device.get("device_id") or "").strip()
        self.local_key = str(device.get("local_key") or "").strip()
        self.version = str(device.get("protocol_version") or "3.3").strip()

    def _validated_key(self) -> bytes:
        kb = self.local_key.encode("utf-8")
        if len(kb) != 16:
            raise ValueError("Invalid local key length (expected 16 characters).")
        return kb

    def _v33_request(self, sock: socket.socket, cmd: int, seqno: int, obj: dict[str, Any], key: bytes) -> tuple[int, dict[str, Any] | None]:
        raw_json = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        enc = _tuya_aes_ecb_encrypt(key, raw_json)
        payload = (_V33_HEADER + enc) if cmd != _CMD_DP_QUERY else enc
        sock.sendall(_pack_55aa(cmd, seqno, payload))
        data = sock.recv(4096)
        unpacked = _unpack_55aa(data)
        if not unpacked:
            raise ValueError("Malformed response packet from light.")
        _, resp_cmd, retcode, body = unpacked
        if not body:
            return retcode, None
        if body.startswith(b"3.3"):
            body = body[15:]
        plain = _tuya_aes_ecb_decrypt(key, body).decode("utf-8", errors="replace")
        return retcode, json.loads(plain)

    @staticmethod
    def _dps_match(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
        if not actual:
            return False
        for k, v in expected.items():
            if k not in actual:
                return False
            if actual[k] != v:
                return False
        return True

    @staticmethod
    def _import_tinytuya():
        try:
            import tinytuya  # type: ignore
        except ImportError:
            site = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python311", "Lib", "site-packages")
            if os.path.isdir(site) and site not in sys.path:
                sys.path.append(site)
            import tinytuya  # type: ignore
        return tinytuya

    def read_dps(self) -> TransportOutcome:
        try:
            tinytuya = self._import_tinytuya()
            device = tinytuya.Device(self.device_id, self.ip, self.local_key, version=float(self.version))
            device.set_socketTimeout(self.timeout)
            reply = device.status()
        except ImportError:
            return TransportOutcome(ok=False, error="Music Sync requires TinyTuya in the JARVIS Python environment.")
        except Exception as exc:
            return TransportOutcome(ok=False, error=_redact_secret_text(str(exc), self.local_key))
        if isinstance(reply, dict) and isinstance(reply.get("dps"), dict):
            return TransportOutcome(ok=True, confirmed=True, state=reply["dps"])
        return TransportOutcome(ok=False, error="Could not read the tube light's current mode.")

    def send_dps(self, dps: dict[str, Any]) -> TransportOutcome:
        if self.version in ("3.4", "3.5"):
            try:
                tinytuya = self._import_tinytuya()
                for attempt in range(2):
                    try:
                        bulb = tinytuya.BulbDevice(self.device_id, self.ip, self.local_key, version=float(self.version))
                        bulb.set_socketTimeout(self.timeout)
                        ack = bulb.set_multiple_values(dps)
                        st = bulb.status()
                        if isinstance(st, dict) and isinstance(st.get("dps"), dict):
                            if self._dps_match(dps, st["dps"]):
                                return TransportOutcome(ok=True, confirmed=True, state=st["dps"])
                        if any(isinstance(r, dict) and str(r.get("Err")) == "914" for r in (ack, st)):
                            return TransportOutcome(ok=False, error="Check the saved light key and protocol version.")
                    except (OSError, TimeoutError):
                        if attempt:
                            raise
                    if not attempt:
                        time.sleep(0.5)
                return TransportOutcome(ok=False, error="Could not verify the light after reconnecting. Check power and the saved IP.")
            except ImportError:
                return TransportOutcome(
                    ok=False,
                    error=f"Wipro/Tuya protocol v{self.version} requires the optional tinytuya package in .venv.",
                )
            except Exception as e:
                return TransportOutcome(ok=False, reachable=False, error=_redact_secret_text(str(e), self.local_key))

        try:
            key = self._validated_key()
        except Exception as e:
            return TransportOutcome(ok=False, error=_redact_secret_text(str(e), self.local_key))

        try:
            with socket.create_connection((self.ip, 6668), timeout=self.timeout) as sock:
                sock.settimeout(self.timeout)
                ts = int(time.time())
                body = {"gwId": self.device_id, "devId": self.device_id, "uid": self.device_id, "t": str(ts), "dps": dps}
                retcode, reply = self._v33_request(sock, _CMD_CONTROL, 1, body, key)
                if retcode != 0:
                    return TransportOutcome(ok=False, error=f"Device rejected command (code {retcode}).")
                if isinstance(reply, dict) and isinstance(reply.get("dps"), dict) and self._dps_match(dps, reply["dps"]):
                    return TransportOutcome(ok=True, confirmed=True, state=reply["dps"])

                # Attempt explicit DP_QUERY readback to distinguish verified state vs bare ACK
                try:
                    q_body = {"gwId": self.device_id, "devId": self.device_id, "uid": self.device_id, "t": str(int(time.time()))}
                    q_ret, q_reply = self._v33_request(sock, _CMD_DP_QUERY, 2, q_body, key)
                    if q_ret == 0 and isinstance(q_reply, dict) and isinstance(q_reply.get("dps"), dict):
                        if self._dps_match(dps, q_reply["dps"]):
                            return TransportOutcome(ok=True, confirmed=True, state=q_reply["dps"])
                        return TransportOutcome(ok=True, confirmed=False, ack_only=True, state=q_reply["dps"])
                except Exception:
                    pass
                return TransportOutcome(ok=True, confirmed=False, ack_only=True)
        except socket.timeout:
            return TransportOutcome(ok=False, reachable=False, error="Timed out waiting for the study-room tube light.")
        except OSError as e:
            return TransportOutcome(ok=False, reachable=False, error=f"Could not reach the study-room tube light ({e.strerror or type(e).__name__}).")
        except Exception as e:
            return TransportOutcome(ok=False, error=_redact_secret_text(str(e), self.local_key))


class HomeAssistantTransport:
    """Optional zero-cost local Home Assistant REST API transport."""

    def __init__(self, device: dict[str, Any], timeout: float = 4.0):
        self.url = str(device.get("ha_url") or os.environ.get("JARVIS_HA_URL") or "").rstrip("/")
        self.token = str(device.get("ha_token") or os.environ.get("JARVIS_HA_TOKEN") or "").strip()
        self.entity_id = str(device.get("entity_id") or os.environ.get("JARVIS_HA_ENTITY_ID") or "").strip()
        self.timeout = max(0.5, float(timeout))

    def send_action(self, turn_on: bool, attrs: dict[str, Any]) -> TransportOutcome:
        if not (self.url and self.token and self.entity_id):
            return TransportOutcome(ok=False, error="Home Assistant URL, token, or entity_id is missing.")
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        service = "turn_on" if turn_on else "turn_off"
        payload: dict[str, Any] = {"entity_id": self.entity_id}
        if turn_on:
            payload.update(attrs)
        try:
            r = requests.post(
                f"{self.url}/api/services/light/{service}",
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
            if r.status_code >= 400:
                return TransportOutcome(ok=False, error=f"Home Assistant returned HTTP {r.status_code}.")
            st = requests.get(f"{self.url}/api/states/{self.entity_id}", headers=headers, timeout=self.timeout)
            want_state = "on" if turn_on else "off"
            if st.status_code == 200:
                data = st.json()
                if data.get("state") == want_state:
                    return TransportOutcome(ok=True, confirmed=True, state=data)
            return TransportOutcome(ok=True, confirmed=False, ack_only=True)
        except requests.Timeout:
            return TransportOutcome(ok=False, reachable=False, error="Timed out waiting for Home Assistant.")
        except requests.RequestException as e:
            return TransportOutcome(ok=False, reachable=False, error=_redact_secret_text(str(e), self.token))


def _config_path() -> Path:
    return config.DATA / "smart_lights.json"


def load_study_light_config(cfg_override: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Load study-room tube light config from smart_lights.json or env overrides."""
    if cfg_override is not None:
        devs = cfg_override.get("devices") if "devices" in cfg_override else {DEFAULT_TARGET_ID: cfg_override}
        return dict((devs or {}).get(DEFAULT_TARGET_ID) or {})

    data: dict[str, Any] = {}
    p = _config_path()
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                devs = raw.get("devices")
                if isinstance(devs, dict):
                    data = dict(devs.get(DEFAULT_TARGET_ID) or {})
                elif "ip" in raw or "device_id" in raw or "ha_url" in raw:
                    data = dict(raw)
        except Exception as e:
            log.warning("Invalid smart_lights.json: %s", e)

    env_ip = os.environ.get("JARVIS_STUDY_LIGHT_IP", "").strip()
    env_id = os.environ.get("JARVIS_STUDY_LIGHT_DEVICE_ID", "").strip()
    env_key = os.environ.get("JARVIS_STUDY_LIGHT_LOCAL_KEY", "").strip()
    env_ver = os.environ.get("JARVIS_STUDY_LIGHT_VERSION", "").strip()
    env_rgb = os.environ.get("JARVIS_STUDY_LIGHT_RGB", "").strip().lower()
    env_ha = os.environ.get("JARVIS_HA_URL", "").strip()
    env_ha_entity = os.environ.get("JARVIS_HA_ENTITY_ID", "").strip()

    if env_ip:
        data["ip"] = env_ip
    if env_id:
        data["device_id"] = env_id
    if env_key:
        data["local_key"] = env_key
    if env_ver:
        data["protocol_version"] = env_ver
    if env_ha:
        data["backend"] = "home_assistant"
        data["ha_url"] = env_ha
    if env_ha_entity:
        data["entity_id"] = env_ha_entity
    if env_rgb in ("1", "true", "yes"):
        caps = dict(data.get("capabilities") or {})
        caps["rgb"] = True
        data["capabilities"] = caps
    elif env_rgb in ("0", "false", "no"):
        caps = dict(data.get("capabilities") or {})
        caps["rgb"] = False
        data["capabilities"] = caps
    return data


def _is_configured(dev: dict[str, Any] | None) -> tuple[bool, str]:
    if not dev:
        return (
            False,
            "Study-room tube light is not configured yet. Link the batten via Smart Life / Tuya Developer "
            "or Home Assistant, then save its device_id, local IP, local_key, and model capabilities in data/smart_lights.json.",
        )
    backend = str(dev.get("backend") or "tuya_local").lower()
    if backend == "home_assistant":
        ha_url = dev.get("ha_url") or os.environ.get("JARVIS_HA_URL")
        ha_tok = dev.get("ha_token") or os.environ.get("JARVIS_HA_TOKEN")
        ent = dev.get("entity_id") or os.environ.get("JARVIS_HA_ENTITY_ID")
        if ha_url and ha_tok and ent:
            return True, ""
        return False, "Home Assistant light settings are incomplete in data/smart_lights.json or environment variables."
    if dev.get("ip") and dev.get("device_id") and dev.get("local_key"):
        return True, ""
    return (
        False,
        "Study-room tube light setup is incomplete. Your Wipro batten is still paired only in Wipro Next Smart Home; "
        "add its Tuya device_id, local IP, local_key, and model capabilities (RGB vs CCT) to data/smart_lights.json.",
    )


def parse_lighting_command(raw_text: str) -> LightCommand | None:
    """Deterministically parse English and Hinglish commands for the study-room tube light."""
    t = (raw_text or "").lower().strip()
    t = re.sub(r"[\"“”!?;,]", " ", t)
    t = re.sub(r"\.(?=\s|$)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:(?:hey|ok|okay|hi|yo)\s+)?jarvis\b", "", t).strip()
    for p in ("please ", "can you ", "could you ", "kindly ", "just ", "now "):
        if t.startswith(p):
            t = t[len(p):].strip()
    for s in (" please", " for me", " right now", " now", " jarvis"):
        if t.endswith(s) and len(t) > len(s) + 2:
            t = t[: -len(s)].strip()
    t = re.sub(r"(\d+)\s*(%|per ?cent)", r"\1 percent", t)

    if not t:
        return None
    music_target = r"(?:\s+(?:on|for)\s+(?:the\s+|my\s+)?(?:(?:[a-z]+\s+){0,3})(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light))?"
    music = re.fullmatch(
        r"(?:(?P<verb>start|stop|enable|disable|turn on|turn off)\s+music\s+sync"
        r"|music\s+sync\s+(?P<hinglish>band|off|on|chalu)\s+(?:kar\s*do|karo))"
        + music_target, t,
    )
    if music:
        if room := _ROOM_REJECT_RE.search(t):
            return LightCommand(action="wrong_target", target_hint=room.group(1))
        if re.search(r"\b(screen|laptop|monitor|display|computer|pc)\b", t):
            return None
        start = (music.group("verb") or music.group("hinglish")) in ("start", "enable", "turn on", "on", "chalu")
        return LightCommand(action="music_start" if start else "music_stop")

    # Never hijack laptop screen/monitor brightness or computer power commands
    if re.search(r"\b(screen|laptop|monitor|display|computer|pc|system|music|song|video|timer|alarm|night light mode windows|night light windows)\b", t):
        return None

    # Presets: "study lighting", "night lighting"
    if re.fullmatch(
        r"(?:(?:turn on|start|set|switch to|enable|activate|apply|lagao|laga do)\s+)?(?:the\s+)?(?:study\s+lighting|padhai\s+(?:wali|ki)\s+light)(?:\s+(?:mode|on|karo|kar do|on karo|on kar do))?",
        t,
    ):
        return LightCommand(action="preset", preset="study")
    if re.fullmatch(
        r"(?:(?:turn on|start|set|switch to|enable|activate|apply|lagao|laga do)\s+)?(?:the\s+)?(?:night\s+lighting|raat\s+(?:wali|ki)\s+light)(?:\s+(?:mode|on|karo|kar do|on karo|on kar do))?",
        t,
    ):
        return LightCommand(action="preset", preset="night")

    # Reject explicit other-room lighting targets rather than touching the study tube light
    if m_room := _ROOM_REJECT_RE.search(t):
        if any(w in t for w in ("light", "lamp", "batten", "batti", "tube", "bulb")):
            return LightCommand(action="wrong_target", target_hint=m_room.group(1))

    # Jarvis white mode shortcuts v1
    mode = re.fullmatch(
        r"(?:(?:change|switch|set|make|put|turn|activate|enable|apply|go|start|use) )?"
        r"(?:(?:it|this|isse|isko|(?:the |my )?(?:study(?:[ -]?room)? )?"
        r"(?:tube ?lights?|lights?|lighting|smart batten|batten|batti))(?: ko)? )?"
        r"(?:(?:to|on|into|in|back to) )?(?:the )?"
        r"(cool|warm)(?: white)? mode"
        r"(?: (?:on|mein|me|pe|par))?(?: (?:kar ?do|kr ?do|karo|laga ?do|lagao|switch karo|on karo))?", t)
    if mode:
        if mode[1] == "cool":
            return LightCommand(action="preset", preset="study")
        return LightCommand(action="white_tone", color_temp=0)

    has_light_noun = bool(re.search(r"\b(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light|lighting)\b", t))
    if not has_light_noun:
        return None

    # Power ON / OFF (English + Hinglish)
    if re.fullmatch(
        r"(?:turn|switch|power)\s+(?P<st>on|off)\s+(?:the\s+|my\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)",
        t,
    ):
        st = re.search(r"\b(on|off)\b", t).group(1)
        return LightCommand(action="power", power=(st == "on"))

    if m := re.fullmatch(
        r"(?:the\s+|my\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)\s+(?:ko\s+)?"
        r"(?P<st>on|off|chalu|band|bund|jala|bujha)(?:\s+(?:karo|kar\s*do|kr\s*do|kardo|do|karna))?",
        t,
    ):
        st = m.group("st")
        return LightCommand(action="power", power=(st in ("on", "chalu", "jala")))

    # Brightness ("light 30 percent kar do", "set tube light to 30%", "tube light brightness -10")
    if m := re.fullmatch(
        r"(?:set|change|put|make|dim|brighten)?\s*(?:the\s+|my\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)"
        r"(?:\s+brightness)?(?:\s+ko)?(?:\s+to|\s+at)?\s+(?P<pct>-?\d+)\s*(?:percent)?(?:\s+(?:karo|kar\s*do|kr\s*do|kardo|par\s+karo|pe\s+karo))?",
        t,
    ):
        pct = int(m.group("pct"))
        if pct < 1 or pct > 100:
            return LightCommand(action="invalid_brightness", brightness=pct)
        return LightCommand(action="brightness", brightness=pct)

    # White tone presets ("warm white", "cool white", "daylight")
    if m := re.fullmatch(
        r"(?:set|change|make)?\s*(?:the\s+|my\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)"
        r"(?:\s+ko)?(?:\s+to|\s+in)?\s+(?P<tone>warm\s*white|cool\s*white|daylight|white)(?:\s+(?:karo|kar\s*do|kr\s*do|kardo))?",
        t,
    ):
        tone = m.group("tone").replace(" ", "")
        temp = 0 if "warm" in tone else 100
        return LightCommand(action="white_tone", color_temp=temp)

    # RGB Color ("light blue kar do", "set tube light to red", "make the light green")
    colors_alt = "|".join(sorted(COLOR_HSV.keys(), key=len, reverse=True))
    if m := re.fullmatch(
        r"(?:set|change|make|turn)?\s*(?:the\s+|my\s+)?(?:study(?:\s*room)?\s+)?(?:tube\s*light|tubelight|smart\s*batten|batten|batti|light)"
        r"(?:\s+(?:color|colour))?(?:\s+ko)?(?:\s+to|\s+in)?\s+(?P<col>" + colors_alt + r")(?:\s+(?:karo|kar\s*do|kr\s*do|kardo|rakhna))?",
        t,
    ):
        return LightCommand(action="color", color=m.group("col"))

    return None


def _build_tuya_dps(dev: dict[str, Any], cmd: LightCommand) -> tuple[dict[str, Any] | None, str, str]:
    dp_map = dict(DEFAULT_DP_MAP)
    dp_map.update(dev.get("dp_map") or {})
    caps = dict(dev.get("capabilities") or {})
    bright_scale = max(100, int(dev.get("brightness_scale") or 1000))
    temp_scale = max(100, int(dev.get("color_temp_scale") or 1000))

    if cmd.action == "power":
        return {dp_map["switch"]: bool(cmd.power)}, ("turn on" if cmd.power else "turn off"), ""

    if cmd.action == "brightness":
        if not caps.get("brightness", True):
            return None, "", "This study-room light configuration does not support brightness control."
        pct = int(cmd.brightness or 0)
        if pct < 1 or pct > 100:
            return None, "", "Brightness must be between 1 and 100 percent."
        scaled = max(10 if bright_scale == 1000 else 1, round(pct * bright_scale / 100))
        return {dp_map["switch"]: True, dp_map["brightness"]: scaled}, f"set to {pct}%", ""

    if cmd.action == "preset":
        preset = LIGHT_PRESETS[cmd.preset]
        dps: dict[str, Any] = {dp_map["switch"]: True}
        if caps.get("brightness", True):
            dps[dp_map["brightness"]] = round(preset["brightness"] * bright_scale / 100)
        if caps.get("color_temp", True):
            if dp_map.get("work_mode"):
                dps[dp_map["work_mode"]] = preset["work_mode"]
            dps[dp_map["color_temp"]] = round(preset["color_temp"] * temp_scale / 100)
        return dps, f"set to {preset['label']} ({preset['desc']})", ""

    if cmd.action == "white_tone":
        if not caps.get("color_temp", True):
            return None, "", "This light does not support color temperature changes."
        dps = {dp_map["switch"]: True, dp_map["color_temp"]: round(int(cmd.color_temp or 0) * temp_scale / 100)}
        if dp_map.get("work_mode"):
            dps[dp_map["work_mode"]] = "white"
        label = "warm white" if (cmd.color_temp or 0) == 0 else "cool white"
        return dps, f"set to {label}", ""

    if cmd.action == "color":
        if not caps.get("rgb", False):
            return (
                None,
                "",
                "The configured study-room tube light model does not support RGB colors (or RGB capability is disabled in smart_lights.json).",
            )
        hue, sat, val = COLOR_HSV[cmd.color]
        dps = {dp_map["switch"]: True, dp_map["colour_data"]: _encode_tuya_hsv(hue, sat, val)}
        if dp_map.get("work_mode"):
            dps[dp_map["work_mode"]] = "colour"
        return dps, f"set to {cmd.color}", ""

    return None, "", "Unsupported lighting action."


def _execute_music_sync(dev: dict[str, Any], start: bool, transport=None) -> tuple[bool, str]:
    version = str(dev.get("protocol_version") or "3.3")
    if str(dev.get("backend") or "tuya_local").lower() != "tuya_local" or version not in ("3.4", "3.5"):
        return False, "Music Sync requires the local Tuya 3.4 or 3.5 light connection."

    mode_dp = str((dev.get("dp_map") or {}).get("work_mode") or DEFAULT_DP_MAP["work_mode"])
    device_id = str(dev["device_id"])
    tuya = transport or TuyaLocalTransport(dev)
    with _music_lock:
        current = tuya.read_dps()
        mode = current.state.get(mode_dp)
        if not current.ok or not isinstance(mode, str):
            return False, current.error or "Could not verify the tube light's current mode."

        if start:
            if mode == "music":
                return False, "Music Sync is already on (verified)."
            _music_previous_modes[device_id] = mode
            desired = "music"
        else:
            if mode != "music":
                _music_previous_modes.pop(device_id, None)
                return False, "Music Sync is off (verified). The current light mode is unchanged."
            desired = _music_previous_modes.get(device_id)
            if desired is None:
                return False, "Music Sync is on, but I don't have the previous mode. Ask for study lighting or a colour to switch modes."

        result = tuya.send_dps({mode_dp: desired})
        if not result.confirmed:
            return result.ok, result.error or "I could not verify the Music Sync mode change."
        if start:
            return True, "Music Sync is on (verified)."
        _music_previous_modes.pop(device_id, None)
        return True, "Music Sync is off and the previous light mode is restored (verified)."


def _dispatch_light_cmd(
    cmd: LightCommand,
    *,
    cfg_override: dict[str, Any] | None = None,
    transport=None,
) -> tuple[bool, str]:
    """Execute a validated LightCommand returning (succeeded, user_facing_message)."""
    if cmd.action == "wrong_target":
        return False, f"Only the configured {DEFAULT_TARGET_NAME} is supported. {cmd.target_hint.title()} lights are not configured."
    if cmd.action == "invalid_brightness":
        if cmd.brightness == 0:
            return False, "Choose brightness between 1 and 100 percent, or ask me to turn off the tube light."
        return False, "Brightness must be between 1 and 100 percent."

    dev = load_study_light_config(cfg_override)
    ok_cfg, cfg_msg = _is_configured(dev)
    if not ok_cfg:
        return False, cfg_msg
    assert dev is not None

    if cmd.action in ("music_start", "music_stop"):
        return _execute_music_sync(dev, cmd.action == "music_start", transport)

    name = str(dev.get("name") or DEFAULT_TARGET_NAME)
    backend = str(dev.get("backend") or "tuya_local").lower()

    if backend == "home_assistant":
        caps = dict(dev.get("capabilities") or {})
        attrs: dict[str, Any] = {}
        turn_on = True
        desc = ""
        if cmd.action == "power":
            turn_on = bool(cmd.power)
            desc = "turned on" if turn_on else "turned off"
        elif cmd.action == "brightness":
            if not caps.get("brightness", True):
                return False, f"This {name} does not support brightness control."
            attrs["brightness_pct"] = int(cmd.brightness or 100)
            desc = f"set to {attrs['brightness_pct']}%"
        elif cmd.action == "preset":
            p = LIGHT_PRESETS[cmd.preset]
            attrs["brightness_pct"] = p["brightness"]
            if caps.get("color_temp", True):
                attrs["kelvin"] = 6500 if cmd.preset == "study" else 2700
            desc = f"set to {p['label']} ({p['desc']})"
        elif cmd.action == "white_tone":
            attrs["kelvin"] = 2700 if (cmd.color_temp or 0) == 0 else 6500
            desc = "set to warm white" if (cmd.color_temp or 0) == 0 else "set to cool white"
        elif cmd.action == "color":
            if not caps.get("rgb", False):
                return False, f"The configured {name} model does not support RGB colors."
            hue, sat, _ = COLOR_HSV[cmd.color]
            attrs["hs_color"] = [hue, round(sat / 10)]
            desc = f"set to {cmd.color}"
        ha = transport or HomeAssistantTransport(dev)
        res = ha.send_action(turn_on, attrs)
    else:
        dps, action_phrase, err = _build_tuya_dps(dev, cmd)
        if err or dps is None:
            return False, err
        tuya = transport or TuyaLocalTransport(dev)
        res = tuya.send_dps(dps)
        desc = action_phrase.replace("turn on", "turned on").replace("turn off", "turned off")

    if not res.ok:
        return False, res.error or f"Could not control the {name}."
    if res.confirmed:
        return True, f"The {name} has been {desc} (verified)."
    if res.ack_only:
        return True, f"Sent command to {desc.replace('turned ', 'turn ').replace('set ', 'set ')} on the {name}; the device acknowledged it, though state readback was unavailable."
    return True, f"Requested {desc} on the {name}."


def execute_lighting_command(
    raw_text: str,
    *,
    cfg_override: dict[str, Any] | None = None,
    transport=None,
    notify_manual: bool = True,
) -> str | None:
    """Parse and execute a study-room tube light command deterministically (zero Gemini)."""
    cmd = parse_lighting_command(raw_text)
    if cmd is None:
        return None
    from .lighting_plus import PLUS
    with PLUS.lock:
        if PLUS.ready and notify_manual and cmd.action not in ("status","wrong_target","invalid_brightness"):
            PLUS.clear()
        ok, msg = _dispatch_light_cmd(cmd, cfg_override=cfg_override, transport=transport)
    if ok and notify_manual and cmd.action not in ("status","wrong_target","invalid_brightness"):
        STUDY_ROUTINE.note_manual_light_change()
    return msg


# ---------------------------------------------------------------------------
# Study & Break Lighting Routines
# ---------------------------------------------------------------------------

def _clean_routine_text(raw_text: str) -> str:
    t = (raw_text or "").lower().strip()
    t = re.sub(r"[\"“”!?;,]", " ", t)
    t = re.sub(r"\.(?=\s|$)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:(?:hey|ok|okay|hi|yo)\s+)?jarvis\b", "", t).strip()
    for p in ("please ", "can you ", "could you ", "kindly ", "just ", "now "):
        if t.startswith(p):
            t = t[len(p):].strip()
    for s in (" please", " for me", " right now", " now", " jarvis"):
        if t.endswith(s) and len(t) > len(s) + 2:
            t = t[: -len(s)].strip()
    t = _digits(t)
    return re.sub(r"\s+", " ", t).strip()


def parse_study_session_command(raw_text: str) -> tuple[bool, int, str] | None:
    """Return (valid, duration_seconds, subject) if raw_text requests starting a study session."""
    t = _clean_routine_text(raw_text)
    if not t:
        return None
    m = re.fullmatch(
        r"(?:(?:start|begin|set)\s+)?(?:a\s+|an\s+)?(?P<dur>(?:-?\d+(?:\.\d+)?|[a-z]+)[-\s]+(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s))\s+"
        r"(?P<subj>[a-z][a-z0-9 &_-]{0,40}?)\s+(?:study\s+)?session(?:\s+(?:shuru\s+karo|start\s+karo|laga\s+do))?",
        t,
    )
    if not m:
        m = re.fullmatch(
            r"(?:(?:start|begin|set)\s+)?(?:a\s+|an\s+)?(?P<subj>[a-z][a-z0-9 &_-]{0,40}?)\s+(?:study\s+)?session\s+(?:for|of)\s+"
            r"(?P<dur>(?:-?\d+(?:\.\d+)?|[a-z]+)[-\s]+(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s))(?:\s+(?:shuru\s+karo|start\s+karo|laga\s+do))?",
            t,
        )
    if not m:
        return None
    dur_str = m.group("dur").replace("-", " ")
    secs = _parse_duration(dur_str) or 0
    subj_raw = re.sub(r"\bstudy\b$", "", (m.group("subj") or "").strip(), flags=re.I).strip()
    subject = subj_raw.title() if subj_raw else "Study"
    return (secs > 0, secs, subject)


_BREAK_PREFIX = re.compile(r"^(?:stop|pause) (?:it|ypt|my session|the timer) and (?:then )?")


def _linked_start(raw_text):
    text = _clean_routine_text(raw_text)
    match = re.fullmatch(r"(?:start|begin) (?:my |a |the )?(physics|chemistry|maths?|mathematics) (?:study )?session(?: in ypt)?", text)
    if match:
        return match[1]
    text = text.replace("’", "'")
    match = re.fullmatch(
        r"(?:(?:i am|i'm|im) (?:going to |gonna |about to |ready to )?(?:study|studying|revise|revising)|"
        r"i (?:will|want to) (?:study|revise)|let's (?:study|revise)|start studying|study|revise) "
        r"(physics|chemistry|maths?|mathematics|phy|chem)(?: now)?", text)
    if not match:
        match = re.fullmatch(r"(?:main |mai )?(physics|chemistry|maths?|mathematics|phy|chem) "
                             r"(?:padhne ja raha (?:hu|hoon|hun)|padhna hai|shuru karo|start karo)", text)
    if match:
        return {"phy": "physics", "chem": "chemistry"}.get(match[1], match[1])


def parse_break_command(raw_text: str) -> tuple[bool, int] | None:
    """Return (valid, duration_seconds) if raw_text requests starting a study break."""
    t = _clean_routine_text(raw_text)
    t = _BREAK_PREFIX.sub("", t)
    t = re.sub(r"^he['’]s always (?=set a timer for (?:timer )?break )", "", t)
    t = re.sub(r"^(?:set |start |take )?(?:a )?(?:timer for (?:a )?)?(?:timer )?break(?: timer)? (?:for |of )?(?=\d|five |ten |twenty )", "break for ", t)
    t = re.sub(r"\bten\b", "10", t)
    t = re.sub(r"\btwenty\b", "20", t)
    t = re.sub(r"\bfive\b", "5", t)
    if not t:
        return None
    m = re.fullmatch(
        r"(?:(?:take|start|set|give\s+me)\s+)?(?:a\s+|an\s+)?(?P<dur>(?:-?\d+(?:\.\d+)?|[a-z]+)[-\s]+(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s))\s+"
        r"(?:ka\s+)?break(?:\s+(?:laga\s*do|lagao|start\s*karo|shuru\s*karo|karo|kar\s*do|timer))?",
        t,
    )
    if not m:
        m = re.fullmatch(
            r"(?:(?:take|start|set)\s+)?(?:a\s+)?break\s+(?:for|of)\s+"
            r"(?P<dur>(?:-?\d+(?:\.\d+)?|[a-z]+)[-\s]+(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s))(?:\s+(?:laga\s*do|karo))?",
            t,
        )
    if not m:
        return None
    secs = _parse_duration(m.group("dur").replace("-", " ")) or 0
    return (secs > 0, secs)


def is_cancel_study_session(raw_text: str) -> bool:
    t = _clean_routine_text(raw_text)
    return bool(
        re.fullmatch(
            r"(?:(?:cancel|stop|end|abort|quit|finish)\s+(?:the\s+|my\s+|current\s+)?study\s+session|"
            r"(?:the\s+|my\s+)?study\s+session\s+(?:cancel|stop|end|band)\s*(?:karo|kar\s*do)?)",
            t,
        )
    )


def _routine_locked(method):
    from functools import wraps
    @wraps(method)
    def run(self, *args, **kwargs):
        with self._lock:
            result=method(self, *args, **kwargs)
            self.save_session()
            return result
    return run


class StudyBreakRoutineManager:
    """Coordinates study session & break timers in SCHED with Wipro batten presets safely."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._hooks_registered = False
        self._linked_subject = ""
        self._session_active = False
        self._session_token = ""
        self._session_subject = ""
        self._session_timer_id = ""
        self._break_active = False
        self._break_token = ""
        self._break_timer_id = ""
        self._study_remaining = None
        self._break_until = 0.
        self._manual_light_override = False
        self._runtime_cfg_override: dict[str, Any] | None = None
        self._runtime_transport = None
        self.last_restore_result: tuple[bool, str] | None = None

    _saved_fields=("session_active","session_token","session_subject","session_timer_id",
                   "break_active","break_token","break_timer_id","study_remaining",
                   "break_until","manual_light_override","linked_subject")

    def save_session(self):
        try:
            config.save_json("study_recovery640.json",{k:getattr(self,"_"+k) for k in self._saved_fields})
        except OSError:
            logging.getLogger(__name__).warning("Study timer recovery checkpoint unavailable")

    def recover(self):
        """Restore matching timers only. A restart relinquishes lamp ownership."""
        data=config.load_json("study_recovery640.json",{})
        if not isinstance(data,dict) or not all(k in data for k in self._saved_fields):
            return False
        if any(type(data[k]) is not type(getattr(self,"_"+k)) for k in self._saved_fields
               if k not in ("study_remaining","break_until")):
            return False
        if any(type(data[k]) not in (int,float) or not 0<=data[k]<1e12
               for k in ("study_remaining","break_until") if k!="study_remaining" or data[k] is not None):
            return False
        from . import productivity
        with self._lock:
            items={i["id"]:i for i in productivity.SCHED.upcoming() if i["due"]>time.time()}
            def matches(kind):
                item=items.get(data[kind+"_timer_id"],{})
                return bool(item and item.get("routine_meta",{}).get(kind+"_token")==data[kind+"_token"])
            session=bool(data["session_active"] and matches("session"))
            paused=bool(data["break_active"] and matches("break"))
            if (data["session_timer_id"] and not session) or not (session or paused):
                return False
            for k in self._saved_fields:
                setattr(self,"_"+k,data[k])
            if not paused:
                self._clear_break_locked()
                self._study_remaining=None
            self._manual_light_override=True
            self._ensure_hooks()
            return True

    def _ensure_hooks(self) -> None:
        with self._lock:
            if self._hooks_registered:
                return
            from . import productivity
            productivity.SCHED.register_due_hook(self._on_sched_due)
            productivity.SCHED.register_remove_hook(self._on_sched_remove)
            self._hooks_registered = True

    def _apply_preset(self, preset_name: str, *, restoring=False, cfg_override=None, transport=None) -> tuple[bool, str]:
        from .lighting_plus import PLUS
        cfg=cfg_override if cfg_override is not None else self._runtime_cfg_override
        tr=transport if transport is not None else self._runtime_transport
        def normal():
            return _dispatch_light_cmd(LightCommand(action="preset", preset=preset_name),
                                       cfg_override=cfg, transport=tr)
        if PLUS.ready and cfg is None and tr is None:
            return PLUS.routine(preset_name,normal,restoring=restoring)
        return normal()

    def _clear_break_locked(self) -> None:
        self._break_active = False
        self._break_token = ""
        self._break_timer_id = ""
        self._manual_light_override = False

    def _clear_session_locked(self, *, completed=False) -> None:
        if self._session_token and self._session_timer_id:
            from . import study
            if completed:
                study.snapshot()
            else:
                study.adjust_routine_timer(self._session_token)
        self._study_remaining = None
        self._linked_subject = ""
        self._session_active = False
        self._session_token = ""
        self._session_subject = ""
        self._session_timer_id = ""
        self._clear_break_locked()

    def _remove_routine_timers(self, *, session_token: str = "", break_token: str = "") -> None:
        from . import productivity
        def _pred(it: dict) -> bool:
            meta = it.get("routine_meta") or {}
            if break_token and meta.get("kind") == "study_break" and meta.get("break_token") == break_token:
                return True
            if session_token and meta.get("session_token") == session_token:
                return True
            return False
        productivity.SCHED.remove(_pred)

    def note_manual_light_change(self) -> None:
        with self._lock:
            if self._break_active:
                self._manual_light_override = True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "session_active": self._session_active,
                "session_token": self._session_token,
                "session_subject": self._session_subject,
                "session_timer_id": self._session_timer_id,
                "break_active": self._break_active,
                "break_token": self._break_token,
                "break_timer_id": self._break_timer_id,
                "manual_light_override": self._manual_light_override,
            }

    def _linked_light(self, preset):
        try:
            return self._apply_preset(preset)
        except Exception:
            return False, "Light command failed. Check the batten connection."

    @_routine_locked
    def start_linked(self, subject, cfg_override=None, transport=None):
        if subject not in ypt.SUBJECTS:
            return "Choose Physics, Chemistry, or Mathematics in YPT."
        self._ensure_hooks()
        with self._lock:
            old_session, old_break = self._session_token, self._break_token
            self._clear_session_locked()
            if old_session or old_break:
                self._remove_routine_timers(session_token=old_session, break_token=old_break)
            self._runtime_cfg_override, self._runtime_transport = cfg_override, transport
            self._linked_subject = subject
            self._session_subject = subject.title()
            self._session_token = uuid.uuid4().hex
            self._session_active = True
            _, light = self._linked_light("study")
            timer = ypt.execute(("start", subject))
            if timer == "Tablet offline." and light.endswith("(verified)."):
                return "Light on. Tablet offline."
            return f"{light} {timer}"

    def linked_break(self, seconds):
        with self._lock:
            subject = self._linked_subject
            if not subject:
                return "Start a linked subject session first. No timer changed."
            if seconds <= 0:
                return "Choose a positive break duration."
            if not self._break_active:
                stopped = []
                reply = ypt.execute(("stop", subject), after_verified=lambda: stopped.append(True) or "")
                if not stopped:
                    return f"{reply} Break not scheduled. Check YPT before retrying."
            else:
                reply = "Replaced your break."
            result = self.start_break(seconds)
            return f"{reply.strip()} {result} I will try to resume {subject.title()} in YPT."

    @_routine_locked
    def _finish_linked(self, meta):
        with self._lock:
            if not (self._linked_subject and self._break_active and
                    self._session_token == meta.get("session_token") and
                    self._break_token == meta.get("break_token")):
                return
            subject = self._linked_subject
            manual = self._manual_light_override
            self._clear_break_locked()
            if not manual:
                try:
                    self.last_restore_result = self._apply_preset("study", restoring=True)
                except Exception:
                    self.last_restore_result = (False, "Light unavailable.")
            reply = ypt.execute(("start", subject))
            self.last_ypt_result = reply
            log.info("Break end: %s", reply)

    @_routine_locked
    def start_study_session(
        self,
        duration_secs: int,
        subject: str = "Study",
        *,
        cfg_override: dict[str, Any] | None = None,
        transport=None,
    ) -> str:
        if duration_secs <= 0:
            return "Choose a positive duration for your study session."
        self._ensure_hooks()
        from . import productivity

        with self._lock:
            old_tok,old_break = self._session_token,self._break_token
            self._clear_session_locked()
            self._runtime_cfg_override = cfg_override
            self._runtime_transport = transport
            tok = uuid.uuid4().hex
            subj = (subject or "Study").strip()
            label = f"{subj} study" if subj.lower() != "study" else "Study session"
            self._session_active = True
            self._session_token = tok
            self._session_subject = subj

        if old_tok or old_break:
            self._remove_routine_timers(session_token=old_tok,break_token=old_break)

        it = productivity.SCHED.add(
            "timer",
            time.time() + duration_secs,
            label,
            duration=duration_secs,
            routine_meta={"kind": "study_session", "session_token": tok, "subject": subj},
        )
        with self._lock:
            if self._session_token == tok:
                self._session_timer_id = it["id"]

        timer_msg = f"{subj} session timer set for {_say_duration(duration_secs)}."
        ok_light, light_msg = self._apply_preset("study", cfg_override=cfg_override, transport=transport)
        if ok_light and cfg_override is None and transport is None:
            from .lighting_plus import PLUS
            if PLUS.ready:
                PLUS.timer(tok,duration_secs)
        if ok_light:
            return f"{timer_msg} {light_msg}"
        return f"{timer_msg} Light update skipped: {light_msg}"

    def _retime_study(self, resume_at, paused):
        from . import productivity, study
        if self._study_remaining is None:
            return
        due=resume_at+self._study_remaining
        if productivity.SCHED.retime(self._session_timer_id,due):
            study.adjust_routine_timer(self._session_token,due,self._study_remaining if paused else None)

    @_routine_locked
    def start_break(
        self,
        duration_secs: int,
        *,
        cfg_override: dict[str, Any] | None = None,
        transport=None,
    ) -> str:
        if duration_secs <= 0:
            return "Choose a positive duration for your break."
        self._ensure_hooks()
        from . import productivity

        with self._lock:
            # Keep the session item and its id. Its due time moves past the break.
            now=time.time()
            if self._session_timer_id and self._study_remaining is None:
                study=next((x for x in productivity.SCHED.upcoming() if x["id"]==self._session_timer_id),None)
                if study:
                    self._study_remaining=max(.5,study["due"]-now)
            self._break_until=now+duration_secs
            if self._study_remaining is not None:
                self._retime_study(self._break_until,True)
            old_btok = self._break_token
            keep_override=self._break_active and self._manual_light_override
            self._clear_break_locked()
            if cfg_override is not None:
                self._runtime_cfg_override = cfg_override
            if transport is not None:
                self._runtime_transport = transport
            btok = uuid.uuid4().hex
            stok = self._session_token if self._session_active else ""
            has_session = self._session_active
            self._break_active = True
            self._break_token = btok
            self._manual_light_override=keep_override

        if old_btok:
            self._remove_routine_timers(break_token=old_btok)

        it = productivity.SCHED.add(
            "timer",
            self._break_until,
            (f"Break over - back to {self._session_subject}" if has_session else "Break over"),
            duration=duration_secs,
            routine_meta={"kind": "study_break", "linked": bool(self._linked_subject), "session_token": stok, "break_token": btok},
        )
        with self._lock:
            if self._break_token == btok:
                self._break_timer_id = it["id"]

        timer_msg = f"Break timer set for {_say_duration(duration_secs)}."
        ok_light, light_msg = (True,"Manual lighting kept.") if keep_override else self._linked_light("night") if self._linked_subject else self._apply_preset("night", cfg_override=cfg_override, transport=transport)
        restore_note = " Study lighting will restore when this break ends." if has_session else ""
        if ok_light:
            return f"{timer_msg} {light_msg}{restore_note}"
        return f"{timer_msg} Light update skipped: {light_msg}{restore_note}"

    @_routine_locked
    def extend_break(self, seconds):
        from . import productivity
        if not self._break_active or seconds <= 0:
            return "Start a break first."
        due=self._break_until+seconds
        if not productivity.SCHED.retime(self._break_timer_id,due):
            return "The break is already ending."
        self._break_until=due
        if self._study_remaining is not None:
            self._retime_study(due,True)
        return f"Break extended by {_say_duration(seconds)}."

    @_routine_locked
    def resume(self):
        from . import productivity
        if not self._break_active:
            return "Study session is active." if self._session_active else "Start a study session first."
        meta=dict(kind="study_break", linked=bool(self._linked_subject),
                  session_token=self._session_token, break_token=self._break_token)
        timer_id=self._break_timer_id
        if self._linked_subject:
            self._finish_linked(meta)
        else:
            self._on_sched_due({"routine_meta":meta})
        productivity.SCHED.remove(lambda item:item["id"]==timer_id)
        if meta["linked"]:
            return "Break ended. "+self.last_ypt_result
        return "Break ended."

    @_routine_locked
    def cancel_study_session(self) -> str:
        self._ensure_hooks()
        from . import productivity

        with self._lock:
            had_any = self._session_active or self._break_active
            stok = self._session_token
            btok = self._break_token
            sid = self._session_timer_id
            bid = self._break_timer_id
            self._clear_session_locked()

        gone = productivity.SCHED.remove(
            lambda it: (
                it["id"] in (sid, bid)
                or (stok and (it.get("routine_meta") or {}).get("session_token") == stok)
                or (btok and (it.get("routine_meta") or {}).get("break_token") == btok)
            )
        )
        if not had_any and not gone:
            return "You don't have an active study session."
        return "Cancelled your study session, active timers, and pending lighting callbacks."

    def _on_sched_remove(self, removed: list[dict]) -> None:
        with self._lock:
            for it in removed:
                meta = it.get("routine_meta") or {}
                kind = meta.get("kind")
                if it.get("id") == self._session_timer_id or (kind == "study_session" and meta.get("session_token") == self._session_token):
                    btok = self._break_token
                    self._clear_session_locked()
                    if btok:
                        # Remove any paired break timer safely outside? RLock reentrant is safe, SCHED.lock ordered inside remove
                        from . import productivity
                        productivity.SCHED.remove(lambda x: (x.get("routine_meta") or {}).get("break_token") == btok)
                elif it.get("id") == self._break_timer_id or (kind == "study_break" and meta.get("break_token") == self._break_token):
                    if self._study_remaining is not None:
                        from . import productivity
                        self._retime_study(time.time(),False)
                        self._study_remaining=None
                    self._clear_break_locked()

    @_routine_locked
    def _on_sched_due(self, item: dict) -> None:
        meta = item.get("routine_meta") or {}
        kind = meta.get("kind")
        if kind == "study_session":
            with self._lock:
                if meta.get("session_token") == self._session_token:
                    self._clear_session_locked(completed=True)
            return
        if kind != "study_break":
            return

        if not self._break_active or meta.get("break_token") != self._break_token:
            return
        if meta.get("linked"):
            # Let the scheduler deliver the reminder without waiting for ADB.
            threading.Thread(target=self._finish_linked, args=(dict(meta),), daemon=True).start()
            return
        should_restore = False
        cfg = None
        tr = None
        with self._lock:
            valid_tok = bool(
                self._session_active
                and meta.get("session_token") == self._session_token
                and meta.get("break_token") == self._break_token
                and self._break_token
            )
            manual_changed = self._manual_light_override
            if meta.get("break_token") == self._break_token:
                self._retime_study(min(time.time(),self._break_until),False)
                self._clear_break_locked()
                self._study_remaining=None
            should_restore = valid_tok and not manual_changed
            cfg = self._runtime_cfg_override
            tr = self._runtime_transport

        if should_restore:
            try:
                ok, msg = self._apply_preset("study", restoring=True, cfg_override=cfg, transport=tr)
                with self._lock:
                    self.last_restore_result = (ok, msg)
                if not ok:
                    log.warning("Break-end study lighting restore failed: %s", msg)
            except Exception as e:
                with self._lock:
                    self.last_restore_result = (False, str(e))
                log.warning("Break-end study lighting restore exception: %s", e)


STUDY_ROUTINE = StudyBreakRoutineManager()


def _study_alias(raw):
    q=_clean_routine_text(raw)
    aliases={
        "start study mode":"start a 25 minute study session",
        "padhai shuru karo":"start study mode",
        "पढ़ाई शुरू करो":"start study mode",
        "start break mode":"start a 5 minute break",
        "break shuru karo":"start break mode",
        "ब्रेक शुरू करो":"start break mode",
        "ब्रेक खत्म करो":"end my break",
        "पढ़ाई बंद करो":"cancel my study session",
        "padhai band karo":"cancel my study session",
        "end study mode":"cancel my study session",
        "resume studying":"end my break",
        "break band karo":"end my break",
    }
    q=aliases.get(q,q)
    if q in aliases:
        q=aliases[q]
    if re.fullmatch(r"start (physics|chemistry|maths?|mathematics)",q):
        return q+" session"
    return q


def is_study_or_light_command(raw_text: str) -> bool:
    raw_text=_study_alias(raw_text)
    return (
        raw_text in ("end my break","end break") or
        bool(re.fullmatch(r"extend (?:my |the )?break by (?:[\w-]+ )?(?:minutes?|mins?)",raw_text)) or
        _linked_start(raw_text) is not None
        or ypt.parse_command(raw_text) is not None
        or parse_lighting_command(raw_text) is not None
        or parse_study_session_command(raw_text) is not None
        or parse_break_command(raw_text) is not None
        or is_cancel_study_session(raw_text)
    )


def _full_study_reply(
    raw_text: str,
    *,
    cfg_override: dict[str, Any] | None = None,
    transport=None,
) -> str | None:
    """Unified deterministic router for study session, break routine, and tube light controls."""
    raw_text=_study_alias(raw_text)
    if raw_text in ("end my break","end break"):
        return STUDY_ROUTINE.resume()
    if match:=re.fullmatch(r"extend (?:my |the )?break by ([\w-]+ minutes?)",raw_text):
        duration=match[1].replace("five","5").replace("ten","10")
        return STUDY_ROUTINE.extend_break(_parse_duration(duration) or 0)
    if subject := _linked_start(raw_text):
        return STUDY_ROUTINE.start_linked(subject, cfg_override, transport)
    if ypt_command := ypt.parse_command(raw_text):
        action, subject = ypt_command
        if action == "start_study":
            return STUDY_ROUTINE.start_linked(subject, cfg_override, transport)
        if action in ("start", "stop", "stop_study") and STUDY_ROUTINE._linked_subject:
            STUDY_ROUTINE.cancel_study_session()
        if action == "stop_study":
            return ypt.execute(
                ("stop", subject),
                after_verified=lambda: execute_lighting_command(
                    "turn off the light", cfg_override=cfg_override, transport=transport,
                ) or "Could not turn off the light.",
            )
        return ypt.execute(ypt_command)
    if is_cancel_study_session(raw_text):
        with STUDY_ROUTINE._lock:
            subject = STUDY_ROUTINE._linked_subject
            paused = STUDY_ROUTINE._break_active
            message = STUDY_ROUTINE.cancel_study_session()
            if subject and not paused:
                message += " " + ypt.execute(("stop", subject))
            return message
    if sess := parse_study_session_command(raw_text):
        valid, secs, subj = sess
        if not valid:
            return "Choose a positive duration for your study session."
        return STUDY_ROUTINE.start_study_session(secs, subj, cfg_override=cfg_override, transport=transport)
    if brk := parse_break_command(raw_text):
        valid, secs = brk
        if not valid:
            return "Choose a positive duration for your break."
        if STUDY_ROUTINE._linked_subject or _BREAK_PREFIX.match(_clean_routine_text(raw_text)):
            return STUDY_ROUTINE.linked_break(secs)
        return STUDY_ROUTINE.start_break(secs, cfg_override=cfg_override, transport=transport)
    return execute_lighting_command(raw_text, cfg_override=cfg_override, transport=transport)


@tool(name="control_study_light")
def control_study_light(command: str) -> str:
    """Control the configured study-room Wipro smart tube light (power, brightness 1-100%, study/night lighting preset, or RGB color if supported).

    Args:
        command: Natural lighting instruction, e.g. 'turn on', 'off', '30 percent', 'study lighting', 'night lighting', or 'blue'.
    """
    text = (command or "").strip()
    if text and not re.search(r"\b(light|tube|batten|batti|lighting|music\s+sync)\b", text, re.I):
        text = f"tube light {text}"
    res = execute_lighting_command(text)
    return res or "Could not understand that study-room lighting command."


def short_reply(reply):
    if not isinstance(reply, str) or not reply:
        return reply
    t = " ".join(reply.split())
    if re.search(r"\?|\b(?:warning|emergency|permission|approve|confirm|reminder|alarm|battery|delete|overwrite|unsafe|danger|medical|safety)\b", t, re.I):
        return reply
    if t.endswith("Break not scheduled. Check YPT before retrying."):
        return "Break failed. Check YPT."
    if t.endswith("Tapped the YPT subject, but could not verify the timer started."):
        if t.startswith("Tapped") or "(verified)." in t:
            return "Check YPT."
        return "Check light and YPT."
    if re.search(r"could not|can't|failed|error|unavailable|not configured|skipped|not verified|unable|offline|timed out|did not|no tap|unverified|not set|not scheduled|acknowledged", t,re.I):
        return reply
    if "Break timer set for " in t and "(verified)." in t:
        return "Break started."
    m = re.search(r"(?:^|\(verified\)\. )Started the (Physics|Chemistry|Math\w*) timer in YPT \(verified\)\.$", t)
    if m: return m[1] + " started."
    if re.fullmatch(r"(?:Cancelled your study session, active timers, and pending lighting callbacks\. )?Stopped the [\w -]+ timer\. YPT returned to Day view\.(?: The [^.]+ \(verified\)\.)?",t):
        return "Stopped."
    if t == "Cancelled your study session, active timers, and pending lighting callbacks.":
        return "Cancelled."
    if t.startswith("Music Sync is ") and t.endswith("(verified)."):
        return "Sync off." if "is off" in t else "Sync on."
    if re.fullmatch(r"The [^.]+ has been [^.]+ \(verified\)\.",t):
        return "Done."
    if re.fullmatch(r"[\w -]+ session timer set for [^.]+\. The [^.]+ \(verified\)\.",t):
        return "Session started."
    if re.fullmatch(r"(?:Your |The )?[\w -]+timer (?:is |has been )?set(?: for [\w -]+)?(?:, sir)?[.!]?",t,re.I):
        return "Timer set."
    if re.fullmatch(r"(?:I(?:'ve| have) |Successfully )?(?:opened|launched|closed|paused|resumed) [\w -]{1,45}(?:, sir)?[.!]?",t,re.I):
        return "Done."
    if t.startswith("YPT is on Day view with no active timer."): return "YPT idle."
    return reply


def execute_study_or_light_command(raw_text, *, cfg_override=None, transport=None):
    return short_reply(_full_study_reply(raw_text, cfg_override=cfg_override, transport=transport))

