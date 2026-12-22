"""Text-to-speech: natural Microsoft neural voice (edge-tts, online) with an offline Windows voice fallback.

Sentences are synthesised in a pipeline (the next one is prepared while the current one
plays), so JARVIS starts talking quickly even for long answers. Speech can be cut off at
any moment (stop hotkey, "Hey Jarvis" barge-in, phone stop button).
"""
from __future__ import annotations

import asyncio
import io
import logging
import queue
import re
import threading
import time

import numpy as np

from .audio import PLAYBACK_REF, play_pcm

log = logging.getLogger("tts")
EDGE_SR = 24000
HINDI_NEURAL_VOICE = "hi-IN-MadhurNeural"
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def _clean_spoken_text(text: str) -> str:
    """Make phrasing natural for speech while stripping debug artifacts and technical noise."""
    t = (text or "").strip()
    if not t:
        return ""
    t = re.sub(r"\(\s*verified[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"\b\w+_?\w*\s*=\s*[^;\n]{1,60}(?:;|$)", " ", t)
    t = re.sub(r"\bJ\s*E\s*E\b|\bJEE\b", "J E E", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ;")
    return t


def _select_voice_for_text(text: str, default_voice: str) -> str:
    if _DEVANAGARI_RE.search(text or ""):
        return HINDI_NEURAL_VOICE
    return default_voice or "en-GB-RyanNeural"


def split_sentences(text: str, max_len: int = 165) -> list[str]:
    clean = _clean_spoken_text(text)
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?।])\s+|\n+", clean)
    out: list[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if out and len(out[-1]) < 20:   # glue tiny fragments ("Done.") to the next sentence
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    final = []
    # Keep first chunk snappy (<=110 chars) if comma break exists so speech begins quickly
    for idx, p in enumerate(out):
        limit = 110 if idx == 0 else max_len
        while len(p) > limit:
            cut = p.rfind(", ", 0, limit)
            cut = cut if cut > 32 else limit
            final.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
            limit = max_len
        if p:
            final.append(p)
    return final


def decode_mp3(data: bytes, sr: int = EDGE_SR) -> np.ndarray:
    """MP3 bytes -> mono int16 samples. Uses PyAV directly (works with every PyAV version)."""
    errors = []
    try:
        import av
        chunks = []
        with av.open(io.BytesIO(data)) as container:
            stream = container.streams.audio[0]
            resampler = av.AudioResampler(format="s16", layout="mono", rate=sr)
            for frame in container.decode(stream):
                for out in resampler.resample(frame) or []:
                    chunks.append(out.to_ndarray().reshape(-1))
            for out in resampler.resample(None) or []:
                chunks.append(out.to_ndarray().reshape(-1))
        if chunks:
            return np.concatenate(chunks).astype(np.int16)
        errors.append("PyAV decoded nothing")
    except Exception as e:
        errors.append(f"PyAV: {e}")
    try:  # older PyAV versions
        from faster_whisper.audio import decode_audio
        pcm = decode_audio(io.BytesIO(data), sampling_rate=sr)
        return (np.clip(pcm, -1, 1) * 32767).astype(np.int16)
    except Exception as e:
        errors.append(f"faster-whisper: {e}")
    try:
        import miniaudio
        dec = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=sr)
        return np.array(dec.samples, dtype=np.int16)
    except Exception as e:
        errors.append(f"miniaudio: {e}")
    raise RuntimeError("could not decode speech audio (" + "; ".join(errors) + ")")


class TTS:
    def __init__(self, voice: str = "en-GB-RyanNeural", rate: str = "+0%", proxy: str = "", bus=None):
        self.voice = voice
        self.rate = rate
        self.proxy = proxy or None
        self.bus = bus
        self.stop_event = threading.Event()
        self.generation = 0
        self.lock = threading.Lock()
        self.speaking = False
        self.edge_down_until = 0.0
        self._cache: dict[str, np.ndarray] = {}
        self._sapi_voice = None

    # ------------------------------------------------------------------
    def _level(self, v: float, bands: list[float] | None = None) -> None:
        if self.bus:
            if bands is not None:
                self.bus.publish("level", value=round(v, 3), source="tts", bands=bands)
            else:
                self.bus.publish("level", value=round(v, 3), source="tts")

    async def _edge_bytes(self, text: str, voice: str | None = None) -> bytes:
        import edge_tts
        comm = edge_tts.Communicate(text, voice or self.voice, rate=self.rate, proxy=self.proxy)
        buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    def synth_edge(self, text: str, voice: str | None = None) -> np.ndarray:
        voice = _select_voice_for_text(text, voice or self.voice)
        key = voice + "|" + self.rate + "|" + text.strip().lower()
        if key in self._cache:
            return self._cache[key]
        mp3 = asyncio.run(asyncio.wait_for(self._edge_bytes(text, voice), timeout=6.5))
        if not mp3:
            raise RuntimeError("edge-tts returned no audio")
        arr = decode_mp3(mp3, EDGE_SR)
        if len(text) <= 75:
            if len(self._cache) > 250:
                self._cache.clear()
            self._cache[key] = arr
        return arr

    def _synth(self, text: str, voice: str | None = None):
        chosen_voice = _select_voice_for_text(text, voice or self.voice)
        if time.time() >= self.edge_down_until:
            try:
                return ("pcm", self.synth_edge(text, chosen_voice))
            except Exception as e:
                log.warning("Online voice unavailable (%s); using the offline Windows voice", str(e)[:120])
                self.edge_down_until = time.time() + 15
        return ("sapi", text)

    def _speak_sapi(self, text: str) -> None:
        try:
            import pythoncom
            import win32com.client
        except ImportError:
            log.error("No voice available (install pywin32 for the offline voice)")
            return
        pythoncom.CoInitialize()
        v = win32com.client.Dispatch("SAPI.SpVoice")
        try:
            voices = v.GetVoices()
            for pref in ("George", "Ryan", "Hazel", "Daniel", "David"):
                matched = False
                for i in range(voices.Count):
                    d = voices.Item(i).GetDescription()
                    if pref in d:
                        v.Voice = voices.Item(i)
                        matched = True
                        break
                if matched:
                    break
            v.Rate = 0
        except Exception:
            pass
        v.Speak(text, 1)  # async
        t = 0.0
        while not v.WaitUntilDone(25):
            if self.stop_event.is_set():
                v.Speak("", 3)  # purge
                PLAYBACK_REF.clear()
                break
            t += 0.025
            self._level(0.35 + 0.3 * abs(np.sin(t * 9)))
        self._level(0)

    # ------------------------------------------------------------------
    def set_voice(self, voice: str) -> None:
        self.voice = voice

    def speak(self, text: str, voice: str | None = None) -> bool:
        """Speak and block until finished. Returns False if interrupted."""
        text = (text or "").strip()
        if not text:
            return True
        return self.speak_many([(voice, p) for p in split_sentences(text)])

    def speak_many(self, items: list[tuple[str | None, str]]) -> bool:
        """Speak several (voice, text) pieces in a row, preparing the next while one plays."""
        items = [(v, t) for v, t in items if t and t.strip()]
        if not items:
            return True
        generation = self.generation
        with self.lock:
            if generation != self.generation:
                return False
            self.stop_event.clear()
            if generation != self.generation:
                return False
            self.speaking = True
            q: queue.Queue = queue.Queue(maxsize=3)

            abandoned = threading.Event()

            def producer():
                try:
                    for v,phrase in items:
                        if abandoned.is_set() or generation != self.generation:
                            break
                        try:
                            result = self._synth(phrase,v)
                        except Exception:
                            result = ("sapi",phrase)
                        while not abandoned.is_set():
                            try:
                                q.put(result,timeout=.06)
                                break
                            except queue.Full:
                                continue
                finally:
                    while not abandoned.is_set():
                        try:
                            q.put(None,timeout=.06)
                            break
                        except queue.Full:
                            continue

            threading.Thread(target=producer, daemon=True, name="tts-synth").start()
            completed = True
            try:
                while True:
                    if self.stop_event.is_set():
                        return False
                    try:
                        item = q.get(timeout=.05)
                    except queue.Empty:
                        continue
                    if item is None:
                        break
                    if self.stop_event.is_set():
                        completed = False
                        continue
                    kind, data = item
                    if kind == "pcm":
                        completed = play_pcm(data, EDGE_SR, self.stop_event, self._level) and completed
                    else:
                        self._speak_sapi(data)
            except Exception as e:
                completed = False
                log.error("Speech playback failed: %s", type(e).__name__)
            finally:
                abandoned.set()
                self.speaking = False
                self._level(0)
            return completed and not self.stop_event.is_set()

    def stop(self) -> None:
        self.generation += 1
        self.stop_event.set()
        PLAYBACK_REF.clear()

    def prewarm(self, phrases=("Yes?", "Done.", "Okay.", "On it.")) -> None:
        def run():
            for p in phrases:
                try:
                    self.synth_edge(p)
                except Exception:
                    return
        threading.Thread(target=run, daemon=True).start()

