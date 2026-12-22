"""'Hey Jarvis' wake word with openWakeWord (runs locally, no internet)."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

log = logging.getLogger("wake")

RELEASE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
MIRRORS = ("", "https://ghfast.top/", "https://gh-proxy.com/")
_PREIMPORT_DONE = False


def preimport_wake_runtime() -> bool:
    """Import openWakeWord runtime (numpy/scipy/onnx) on the caller thread before spawning voice threads.

    Prevents Windows OS Loader Lock contention when sibling threads start asyncio/TTS/audio simultaneously.
    """
    global _PREIMPORT_DONE
    if _PREIMPORT_DONE:
        return True
    t0 = time.perf_counter()
    try:
        from openwakeword.model import Model  # noqa: F401
        _PREIMPORT_DONE = True
        log.debug("Wake word runtime pre-imported in %.2fs", time.perf_counter() - t0)
        return True
    except Exception as e:
        log.warning("Wake word runtime pre-import failed (%.2fs): %s", time.perf_counter() - t0, e)
        return False


def _models_dir() -> Path:
    import openwakeword
    return Path(openwakeword.__file__).parent / "resources" / "models"


def ensure_models(word: str = "hey_jarvis") -> list[str]:
    """Download any missing model file (uses the Windows/VPN proxy automatically). Returns what's still missing."""
    import requests
    d = _models_dir()
    d.mkdir(parents=True, exist_ok=True)
    need = ["melspectrogram.onnx", "embedding_model.onnx", "silero_vad.onnx"]
    if not os.path.isfile(word) and not list(d.glob(f"{word}*.onnx")):
        need.append(f"{word}_v0.1.onnx")
    missing = []
    for name in need:
        target = d / name
        if target.exists() and target.stat().st_size > 10_000:
            continue
        ok = False
        for mirror in MIRRORS:
            try:
                log.info("Downloading wake word file %s%s", name, f" via {mirror}" if mirror else "")
                r = requests.get(mirror + RELEASE + name, timeout=(8, 60))
                if r.status_code == 200 and len(r.content) > 10_000:
                    tmp = target.with_suffix(".part")
                    tmp.write_bytes(r.content)
                    os.replace(tmp, target)
                    ok = True
                    break
            except Exception as e:
                log.debug("download %s failed: %s", name, e)
        if not ok:
            missing.append(name)
    return missing


class WakeWord:
    def __init__(self, name_or_path: str = "hey_jarvis"):
        t0 = time.perf_counter()
        log.debug("WakeWord init started (%s)", name_or_path)
        from openwakeword.model import Model

        self.name = name_or_path
        missing = ensure_models(name_or_path)
        if missing:
            log.warning("Wake word files still missing: %s", ", ".join(missing))
        else:
            log.debug("Wake word models verified cached (%s)", Path(name_or_path).stem)
        self.model = Model(wakeword_models=[name_or_path], inference_framework="onnx")
        log.info("Wake word ready: %s (%.2fs)", Path(name_or_path).stem, time.perf_counter() - t0)

    def score(self, frame) -> float:
        preds = self.model.predict(frame)
        return max(preds.values()) if preds else 0.0

    def reset(self) -> None:
        try:
            self.model.reset()
        except Exception:
            pass

