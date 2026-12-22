"""Microphone input, playback, acoustic echo suppression, and chimes."""
from __future__ import annotations

import collections
import logging
import queue
import threading
import time

import numpy as np

log = logging.getLogger("audio")
SR = 16000
FRAME = 1280  # 80 ms, what openWakeWord expects


class PlaybackReference:
    """Thread-safe rolling 16 kHz speaker playback reference buffer for echo cancellation."""

    def __init__(self, max_samples: int = SR * 2):
        self._lock = threading.Lock()
        self._buf: collections.deque = collections.deque(maxlen=max_samples)
        self.active_until = 0.0
        self.last_rms = 0.0

    def push(self, samples: np.ndarray, sr: int) -> None:
        if samples is None or len(samples) == 0:
            return
        arr = np.asarray(samples, dtype=np.float32)
        if sr != SR and len(arr) >= 2:
            n = max(1, int(round(len(arr) * SR / sr)))
            arr = np.interp(np.linspace(0, len(arr) - 1, n), np.arange(len(arr)), arr).astype(np.float32)
        r = float(np.sqrt(np.mean(arr * arr))) if len(arr) else 0.0
        with self._lock:
            self._buf.extend(arr.tolist())
            self.last_rms = r
            self.active_until = time.monotonic() + (len(arr) / SR) + 0.16

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()
            self.last_rms = 0.0
            self.active_until = 0.0

    def recent(self, n_samples: int = SR // 2) -> np.ndarray:
        with self._lock:
            if not self._buf or time.monotonic() > self.active_until:
                return np.zeros(0, dtype=np.float32)
            data = list(self._buf)
        if len(data) > n_samples:
            data = data[-n_samples:]
        return np.asarray(data, dtype=np.float32)


PLAYBACK_REF = PlaybackReference()


def highpass_rumble(frame: np.ndarray) -> np.ndarray:
    """Remove DC offset and sub-80 Hz rumble while preserving unity gain across speech bands."""
    if frame is None or len(frame) < 4:
        return frame
    f = frame.astype(np.float32)
    f -= float(np.mean(f))
    # Boxcar moving-average subtraction (N=201 @ 16 kHz -> ~80 Hz high-pass with zero speech attenuation)
    n = min(len(f), 201)
    if n >= 32:
        k = np.ones(n, dtype=np.float32) / n
        low = np.convolve(f, k, mode="same")
        f = f - low
    return f


def aec_suppress(mic_frame: np.ndarray, ref_samples: np.ndarray | None = None) -> tuple[np.ndarray, float, float]:
    """Lag-aligned normalized echo cancellation against current playback reference.

    Returns (cleaned_int16_frame, peak_echo_correlation, reference_rms).
    When no speaker echo is correlated (e.g. headphones or pure user speech), mic audio
    passes through with minimal attenuation and corr remains small.
    """
    ref = PLAYBACK_REF.recent(SR) if ref_samples is None else np.asarray(ref_samples, dtype=np.float32)
    mic = highpass_rumble(mic_frame)
    n = len(mic)
    if len(ref) < n + 64:
        return np.clip(mic, -32768, 32767).astype(np.int16), 0.0, 0.0

    ref_hp = highpass_rumble(ref)
    ref_rms = float(np.sqrt(np.mean(ref_hp[-n:] * ref_hp[-n:])))
    mic_energy = float(np.dot(mic, mic)) + 1e-6
    if ref_rms < 40.0 or mic_energy < 1e3:
        return np.clip(mic, -32768, 32767).astype(np.int16), 0.0, ref_rms

    # Coarse-then-fine lag search across 0..2400 samples (~150 ms max speaker-to-mic delay)
    start_off = max(0, len(ref_hp) - n - 2400)
    end_off = len(ref_hp) - n
    best_corr = 0.0
    best_alpha = 0.0
    best_off = end_off
    mic_norm = float(np.sqrt(mic_energy))
    for off in range(start_off, end_off + 1, 16):
        seg = ref_hp[off:off + n]
        seg_e = float(np.dot(seg, seg)) + 1e-6
        dot = float(np.dot(mic, seg))
        c = abs(dot) / (mic_norm * float(np.sqrt(seg_e)))
        if c > best_corr:
            best_corr = c
            best_alpha = dot / seg_e
            best_off = off

    # 1-sample refinement around coarse peak
    for off in range(max(start_off, best_off - 16), min(end_off, best_off + 16) + 1):
        seg = ref_hp[off:off + n]
        seg_e = float(np.dot(seg, seg)) + 1e-6
        dot = float(np.dot(mic, seg))
        c = abs(dot) / (mic_norm * float(np.sqrt(seg_e)))
        if c > best_corr:
            best_corr = c
            best_alpha = dot / seg_e
            best_off = off

    best_seg = ref_hp[best_off:best_off + n]
    if best_corr >= 0.30:
        gain = max(-2.5, min(2.5, best_alpha))
        cleaned = mic - gain * best_seg
        return np.clip(cleaned, -32768, 32767).astype(np.int16), float(best_corr), float(ref_rms)
    return np.clip(mic, -32768, 32767).astype(np.int16), float(best_corr), float(ref_rms)


def _sd():
    import sounddevice as sd
    return sd


def find_input_device(hint: str):
    if not hint:
        return None
    sd = _sd()
    if str(hint).isdigit():
        return int(hint)
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and hint.lower() in d["name"].lower():
            return i
    log.warning("Microphone '%s' not found, using the default one", hint)
    return None


class Mic:
    """Always-on 16 kHz mono microphone stream delivering 80 ms int16 frames."""

    def __init__(self, device_hint: str = ""):
        self.hint = device_hint
        self.q: queue.Queue = queue.Queue(maxsize=400)
        self.stream = None
        self.native_sr = SR
        self._buf = np.zeros(0, dtype=np.int16)
        self.level = 0.0
        self.error = ""

    def start(self) -> None:
        if self.stream is not None:
            if self.stream.active:
                return
            self.stop()
        sd = _sd()
        dev = find_input_device(self.hint)
        try:
            self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=FRAME,
                                         device=dev, callback=self._cb)
            self.native_sr = SR
        except Exception as e:  # some mics refuse 16 kHz: record natively and resample
            info = sd.query_devices(dev, "input")
            self.native_sr = int(info["default_samplerate"])
            log.info("Mic doesn't do 16 kHz (%s); recording at %d Hz and resampling", e, self.native_sr)
            self.stream = sd.InputStream(samplerate=self.native_sr, channels=1, dtype="int16",
                                         blocksize=int(FRAME * self.native_sr / SR), device=dev, callback=self._cb)
        try:
            self.stream.start()
        except Exception:
            self.stop()
            raise
        name = sd.query_devices(dev if dev is not None else sd.default.device[0])["name"]
        log.info("Microphone: %s", name)

    def stop(self) -> None:
        try:
            if self.stream:
                self.stream.stop()
                self.stream.close()
        except Exception:
            pass
        self.stream = None

    def _cb(self, indata, frames, time_info, status):
        data = indata[:, 0].copy()
        if self.native_sr != SR:
            n = int(len(data) * SR / self.native_sr)
            data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.int16)
            self._buf = np.concatenate([self._buf, data])
            while len(self._buf) >= FRAME:
                self._push(self._buf[:FRAME])
                self._buf = self._buf[FRAME:]
        else:
            self._push(data)

    def _push(self, frame):
        try:
            self.q.put_nowait(frame)
        except queue.Full:
            try:
                self.q.get_nowait()
                self.q.put_nowait(frame)
            except Exception:
                pass

    def read(self, timeout: float = 1.0):
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain(self) -> None:
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return


def rms(frame) -> float:
    if frame is None or len(frame) == 0:
        return 0.0
    f = frame.astype(np.float32)
    return float(np.sqrt(np.mean(f * f)))


def spectrum_bands(frame, sr: int = SR, n_bands: int = 32) -> list[float]:
    """Compute lightweight log-spaced FFT spectrum magnitudes (0.0..1.0) for real-time orb waveform."""
    if frame is None or len(frame) < 32:
        return [0.0] * n_bands
    try:
        arr = np.asarray(frame, dtype=np.float32).reshape(-1)
        if len(arr) > 1024:
            arr = arr[-1024:]
        win = np.hanning(len(arr)).astype(np.float32)
        spec = np.abs(np.fft.rfft(arr * win))
        freqs = np.fft.rfftfreq(len(arr), 1.0 / max(8000, int(sr)))
        # Speech & music energy lies predominantly in 80 Hz .. 7200 Hz
        edges = np.geomspace(80.0, min(7200.0, sr * 0.45), n_bands + 1)
        bands: list[float] = []
        norm = max(1.0, len(arr) * 1400.0)
        for i in range(n_bands):
            mask = (freqs >= edges[i]) & (freqs < edges[i + 1])
            val = float(np.mean(spec[mask])) / norm if np.any(mask) else 0.0
            bands.append(round(min(1.0, val ** 0.65), 3))
        return bands
    except Exception:
        return [0.0] * n_bands


# ---------------------------------------------------------------------------
# Sounds
# ---------------------------------------------------------------------------

def _tone(freqs, dur=0.09, sr=24000, vol=0.22, gap=0.015):
    out = []
    for f in freqs:
        t = np.arange(int(sr * dur)) / sr
        env = np.minimum(1, t / 0.008) * np.exp(-t * 18)
        out.append(np.sin(2 * np.pi * f * t) * env * vol)
        out.append(np.zeros(int(sr * gap)))
    return (np.concatenate(out) * 32767).astype(np.int16)


SOUNDS = {
    "wake": lambda: _tone([660, 990], 0.085),
    "follow": lambda: _tone([880], 0.06, vol=0.12),
    "done": lambda: _tone([990, 660], 0.07, vol=0.14),
    "error": lambda: _tone([300, 220], 0.12),
    "alert": lambda: _tone([880, 1175, 880], 0.11, vol=0.25),
    "alarm": lambda: _tone([1047, 1319, 1568, 1319] * 2, 0.12, vol=0.35, gap=0.03),
    "timer": lambda: _tone([1568, 1568, 1568], 0.14, vol=0.3, gap=0.09),
}
_cache: dict = {}


def chime(name: str, block: bool = False) -> None:
    try:
        sd = _sd()
        if name not in _cache:
            _cache[name] = SOUNDS[name]()
        sd.play(_cache[name], 24000, blocking=block)
    except Exception as e:
        log.debug("chime failed: %s", e)


def play_pcm(samples: np.ndarray, sr: int, stop: threading.Event, level_cb=None) -> bool:
    """Play int16 mono audio in 25 ms blocks for <200 ms interruption. Returns False if stopped."""
    sd = _sd()
    block = max(256, sr // 40)  # 25 ms blocks for snappy barge-in stop
    aborted = False
    with sd.OutputStream(samplerate=sr, channels=1, dtype="int16") as out:
        for i in range(0, len(samples), block):
            if stop.is_set():
                aborted = True
                try:
                    out.abort()
                except Exception:
                    pass
                PLAYBACK_REF.clear()
                return False
            chunk = samples[i:i + block]
            PLAYBACK_REF.push(chunk, sr)
            if level_cb:
                v = min(1.0, rms(chunk) / 7000)
                if getattr(level_cb, "__code__", None) and level_cb.__code__.co_argcount >= 2:
                    level_cb(v, spectrum_bands(chunk, sr, 32))
                else:
                    try:
                        level_cb(v, spectrum_bands(chunk, sr, 32))
                    except TypeError:
                        level_cb(v)
            out.write(chunk.reshape(-1, 1))
    if not aborted and stop.is_set():
        PLAYBACK_REF.clear()
        return False
    return True

