"""Speech-to-text with faster-whisper (local CUDA / CPU multilingual support)."""
from __future__ import annotations

import importlib.util
import logging
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

log = logging.getLogger("stt")
_DLL_DIR_HANDLES: list = []
_STRIP_PUNCT_RE = re.compile(r"[^\w\s'\u0900-\u097F]+")

HALLUCINATIONS = {
    "you", "thank you", "thanks for watching", "thank you for watching", "bye", ".", "okay",
    "thanks", "thank you for listening", "subtitles", "subtitles by the amara.org community",
    "i'm sorry", "so", "um", "uh", "hmm", "thank you so much for watching",
    "please subscribe", "see you next time", "सदस्यता लें",
}
HOTWORDS = ""
DOMAIN_PROMPT = ""

_PHONETIC_FIXES = (
    (re.compile(r"\b(play|track|song)\s+(?:to|two)\s+([1-9]\d)\b(?=\s+(?:by|from|on|in|for)\b|\s*$)", re.I), r"\1 2\2"),
    (re.compile(r"\bsid+h?u\s+m(?:o+[sz][ea]?|u[sz])\s*wa+l+a+h?\b", re.I), "Sidhu Moose Wala"),
    (re.compile(r"(?:से\s*दूमूस\s*वाला|सिद्धू\s*मूसे\s*वाला)", re.I), "सिद्धू मूसे वाला"),
    (re.compile(r"\bkaran\s+(?:a+[ou]?j[ie]?l+a+|o+[jz]l+a+)\b", re.I), "Karan Aujla"),
    (re.compile(r"\bphysics\s+w[ao]ll+a+[ch]*\b", re.I), "Physics Wallah"),
    (re.compile(r"\b(physics\s+wallah|lecture|notes|one[- ]?shot)\s+g\b", re.I), r"\1 JEE"),
    (re.compile(r"\bg\s+(electrostatics|physics|chemistry|math(?:ematic)?s|mains?|advanced|lecture)\b", re.I), r"JEE \1"),
    (re.compile(r"\bap+le\s+music\b", re.I), "Apple Music"),
    (re.compile(r"\b(?:apple\s+music\s+)?you\s*tube\b", re.I), lambda m: m.group(0).replace("You Tube", "YouTube").replace("you tube", "YouTube")),
    (re.compile(r"\belectro\s*(?:striats?|strats?|stats?|static[sz]?)\b", re.I), "electrostatics"),
    (re.compile(r"\b(?:jhe|g\s*e\s*e|j\s+e\s+e)\b", re.I), "JEE"),
    (re.compile(r"\bnext\s+tap\b", re.I), "next tab"),
    (re.compile(r"(?:ये\s*जारवेस|हे\s*जार्विस|हे\s*जारवेस)", re.I), "Hey Jarvis"),
)


def normalize_transcript(text: str) -> str:
    """Apply lightweight post-decode spelling fixes for recurring Indian/music/JEE homophones."""
    out = (text or "").strip()
    if not out:
        return ""
    for pat, rep in _PHONETIC_FIXES:
        out = pat.sub(rep, out)
    return re.sub(r"\s+", " ", out).strip()


def _resolve_model_alias(model_name: str) -> list[str]:
    short = (model_name or "").strip().lower()
    if not short:
        return []
    aliases = [short]
    if short == "turbo":
        aliases.append("large-v3-turbo")
    elif short == "large-v3-turbo":
        aliases.append("turbo")
    return aliases


def _is_cached_locally(model_name: str) -> bool:
    """Return True if a complete HuggingFace faster-whisper snapshot (model.bin + config) exists locally."""
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    if not model_name:
        return False
    if os.path.isdir(model_name):
        return (
            os.path.isfile(os.path.join(model_name, "model.bin"))
            and os.path.isfile(os.path.join(model_name, "config.json"))
        )
    if not hub.is_dir():
        return False
    aliases = _resolve_model_alias(model_name)
    for d in hub.glob("models--*"):
        nm = d.name.lower()
        if any(nm.endswith(f"--faster-whisper-{a}") or nm.endswith(f"--{a}") for a in aliases):
            snaps = d / "snapshots"
            for snap in snaps.glob("*"):
                mb = snap / "model.bin"
                cfg = snap / "config.json"
                if mb.is_file() and cfg.is_file() and mb.stat().st_size > 1_000_000:
                    return True
    return False


def add_cuda_dll_paths() -> None:
    """faster-whisper on Windows needs cuBLAS/cuDNN DLLs; check venv nvidia packages and local Jarvis runtime."""
    dirs: list[str] = []
    for mod in ("nvidia.cublas", "nvidia.cudnn", "nvidia.cuda_nvrtc", "nvidia.cuda_runtime"):
        try:
            spec = importlib.util.find_spec(mod)
        except Exception:
            spec = None
        if spec and spec.submodule_search_locations:
            for loc in spec.submodule_search_locations:
                b = os.path.join(loc, "bin")
                if os.path.isdir(b):
                    dirs.append(b)
    rt_nv = Path(os.path.expandvars(r"%LOCALAPPDATA%\Jarvis-5.2.1-Runtime\.venv\Lib\site-packages\nvidia"))
    if rt_nv.is_dir():
        for b in rt_nv.glob("*/bin"):
            if b.is_dir():
                dirs.append(str(b))
    seen: set[str] = set()
    for b in dirs:
        if b in seen:
            continue
        seen.add(b)
        try:
            h = os.add_dll_directory(b)
            _DLL_DIR_HANDLES.append(h)
        except Exception:
            pass
        os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")


def _cuda_runtime_ready() -> bool:
    """Pre-flight check for cublas64_12.dll before touching ctranslate2 CUDA (avoids hang on missing DLL)."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        ctypes.WinDLL("cublas64_12.dll")
        return True
    except OSError:
        return False


def _compute_types_for_model(model_name: str) -> tuple[str, ...]:
    low = (model_name or "").lower()
    # Large / Medium models fit safely in 4 GB VRAM with int8_float16 -> int8 (avoid float16 OOM).
    if any(k in low for k in ("large", "turbo", "medium")):
        return ("int8_float16", "int8")
    return ("int8_float16", "float16", "int8")


class STT:
    def __init__(self, model: str = "large-v3-turbo", device: str = "auto", cpu_model: str = "small",
                 beam_size: int = 1):
        t0 = time.perf_counter()
        log.info("STT init started (model=%s, device=%s, cpu_model=%s, cached=%s)",
                 model, device, cpu_model, _is_cached_locally(model))
        add_cuda_dll_paths()
        from faster_whisper import WhisperModel

        self.beam = max(1, int(beam_size))
        self.model = None
        self.device = "cpu"
        self.compute_type = "int8"
        self.name = ""
        self.fallback_reason = ""
        self._infer_lock = threading.Lock()

        # Ordered CUDA fallback hierarchy among cached models: large-v3-turbo CUDA -> small CUDA -> cpu_model.
        raw_cands = [model, "large-v3-turbo", "small", cpu_model]
        deduped: list[str] = []
        for c in raw_cands:
            if c and c not in deduped:
                deduped.append(c)
        cached_cands = [c for c in deduped if _is_cached_locally(c)]
        cuda_candidates = cached_cands if cached_cands else deduped

        if device in ("auto", "cuda"):
            try:
                import ctranslate2
                gpu_cnt = ctranslate2.get_cuda_device_count()
                dll_ok = _cuda_runtime_ready() if gpu_cnt > 0 else False
                log.debug("STT CUDA probe: gpus=%d, cublas64_12=%s, candidates=%s",
                          gpu_cnt, dll_ok, cuda_candidates)
                if gpu_cnt > 0 and dll_ok:
                    for cand in cuda_candidates:
                        local_only = _is_cached_locally(cand)
                        for ctype in _compute_types_for_model(cand):
                            m = None
                            try:
                                t_cand = time.perf_counter()
                                m = WhisperModel(cand, device="cuda", compute_type=ctype, local_files_only=local_only)
                                self._warmup(m)
                                self.model, self.device, self.name, self.compute_type = m, "cuda", cand, ctype
                                log.debug("STT CUDA model %s (%s) loaded in %.2fs",
                                          cand, ctype, time.perf_counter() - t_cand)
                                break
                            except Exception as e:
                                self.fallback_reason = f"{cand}/{ctype}: {str(e)[:120]}"
                                log.warning("CUDA load failed for %s (%s): %s", cand, ctype, str(e)[:140])
                                del m
                        if self.model is not None:
                            break
                elif gpu_cnt > 0 and not dll_ok:
                    self.fallback_reason = "cublas64_12.dll unavailable"
            except Exception as e:
                self.fallback_reason = str(e)[:140]
                log.warning("GPU speech recognition unavailable (%s); falling back to CPU", str(e)[:160])

        if self.model is None:
            cpu_cands = [c for c in (cpu_model, "small", "base", "small.en") if c]
            cpu_pick = next((c for c in cpu_cands if _is_cached_locally(c)), cpu_model or "small")
            log.info("STT loading CPU fallback model %s (local_files_only=%s)",
                     cpu_pick, _is_cached_locally(cpu_pick))
            self.model = WhisperModel(
                cpu_pick,
                device="cpu",
                compute_type="int8",
                cpu_threads=max(2, (os.cpu_count() or 4) // 2),
                local_files_only=_is_cached_locally(cpu_pick),
            )
            self.name = cpu_pick
            self.compute_type = "int8"
            self._warmup(self.model)
        self.lang = "en" if self.name.endswith(".en") else None
        self.load_seconds = round(time.perf_counter() - t0, 3)
        log.info("Speech recognition ready: %s on %s/%s (multilingual=%s, %.2fs)",
                 self.name, self.device.upper(), self.compute_type, self.lang is None, self.load_seconds)

    def _warmup(self, m) -> None:
        segs, _ = m.transcribe(np.zeros(16000, dtype=np.float32), beam_size=1, language="en")
        list(segs)

    def transcribe(self, audio_int16: np.ndarray) -> str:
        t0 = time.time()
        arr = np.asarray(audio_int16)
        if len(arr) < 1600:
            return ""
        max_abs = int(np.max(np.abs(arr))) if arr.dtype.kind in ("i", "u") else float(np.max(np.abs(arr))) * 32768.0
        if max_abs < 12:
            return ""
        audio = arr.astype(np.float32) / 32768.0
        kwargs = dict(
            language=self.lang,
            beam_size=self.beam,
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            no_speech_threshold=0.6,
        )
        with self._infer_lock:
            segs, info = self.model.transcribe(audio, **kwargs)
            parts = []
            for seg in segs:
                if seg.no_speech_prob > 0.72 or seg.avg_logprob < -1.15:
                    continue
                parts.append(seg.text.strip())
        text = " ".join(parts).strip()
        log.debug("STT %.2fs (%s/%s/%s lang=%s): %r",
                  time.time() - t0, self.name, self.device, self.compute_type,
                  getattr(info, "language", "?"), text)
        clean = _STRIP_PUNCT_RE.sub("", text.lower()).strip()
        if clean in HALLUCINATIONS or not clean:
            return ""
        return normalize_transcript(text)

    def quick(self, audio_int16: np.ndarray, non_blocking: bool = False) -> str:
        """Fast, greedy transcription of a short clip (wake double-check / live partial)."""
        arr = np.asarray(audio_int16)
        if len(arr) < 1600:
            return ""
        if non_blocking:
            if not self._infer_lock.acquire(blocking=False):
                return ""
            try:
                audio = arr.astype(np.float32) / 32768.0
                segs, _ = self.model.transcribe(audio, language=self.lang, beam_size=1, vad_filter=False,
                                                condition_on_previous_text=False, without_timestamps=True,
                                                no_speech_threshold=0.62)
                raw = " ".join(seg.text.strip() for seg in segs if seg.no_speech_prob <= 0.72)
            finally:
                self._infer_lock.release()
        else:
            with self._infer_lock:
                audio = arr.astype(np.float32) / 32768.0
                segs, _ = self.model.transcribe(audio, language=self.lang, beam_size=1, vad_filter=False,
                                                condition_on_previous_text=False, without_timestamps=True,
                                                no_speech_threshold=0.62)
                raw = " ".join(seg.text.strip() for seg in segs if seg.no_speech_prob <= 0.72)
        clean = _STRIP_PUNCT_RE.sub("", raw.lower()).strip()
        if clean in HALLUCINATIONS or not clean:
            return ""
        return normalize_transcript(raw)

