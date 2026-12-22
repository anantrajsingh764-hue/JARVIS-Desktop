"""The voice loop: wake word -> record -> transcribe -> brain -> speak -> follow-up listening.

States:
  idle       waiting for "Hey Jarvis" (or the push-to-talk hotkey)
  recording  capturing your command until you've clearly finished talking
  busy       transcribing / thinking / speaking (say "Hey Jarvis" to interrupt the speech)

End-of-speech detection uses the Silero voice-activity model (ships with openWakeWord), so
short pauses between words don't cut you off, and background noise doesn't keep it recording.
"""
from __future__ import annotations

import collections
import logging
import re
import threading
import time

import numpy as np

from .audio import FRAME, SR, Mic, aec_suppress, chime, rms, spectrum_bands

log = logging.getLogger("voice")

FRAME_S = FRAME / SR  # 0.08 s
WAKE_PREFIX = re.compile(r"^\W*((hey|hi|okay|ok|a|yo)[\s,]+)?(jarvis|jervis|javis|jarvi|jarves)\b[\s,.!?]*", re.I)
WAKE_WORD_IN_TEXT = re.compile(r"\b(jarvis|jervis|javis|jarvi|jarves|charvis|jarvie|jarvas)\b", re.I)
CONVERSATION_EXIT_RE = re.compile(
    r"^\W*(?:stop listening|that's all|thats all|go to sleep|sleep now|never ?mind|"
    r"thank you jarvis|thanks jarvis|bas itna hi|band karo|mute yourself)\W*$",
    re.I,
)


class SpeechDetector:
    """Speech probability per 80 ms frame: Silero VAD when available, otherwise energy vs. noise floor."""

    def __init__(self):
        self.vad = None
        try:
            from openwakeword.vad import VAD
            self.vad = VAD()
            self.vad.predict(np.zeros(FRAME, dtype=np.int16), frame_size=640)
            log.info("Speech detection: Silero VAD")
        except Exception as e:
            log.info("Silero VAD unavailable (%s); using loudness-based speech detection", e)
            self.vad = None
        self.levels: collections.deque = collections.deque(maxlen=120)  # ~10 s of quiet-time levels
        self.floor = 250.0

    def observe_quiet(self, level: float) -> None:
        """Feed levels while nobody is expected to talk, to learn the room's noise floor."""
        self.levels.append(level)
        if len(self.levels) >= 20:
            self.floor = float(np.percentile(self.levels, 25))

    def reset(self) -> None:
        if self.vad is not None:
            try:
                self.vad.reset_states()
            except Exception:
                pass

    def prob(self, frame, level: float) -> float:
        thr = max(340.0, self.floor * 3.8)
        low_gate = max(self.floor * 1.8, 120.0)
        snr_p = float(min(1.0, max(0.0, (level - low_gate) / max(120.0, thr - low_gate))))
        if self.vad is not None:
            try:
                p = float(self.vad.predict(frame, frame_size=640))
                if level <= max(80.0, self.floor * 1.25):
                    return min(p, 0.18)
                # Blend high-SNR energy when speaker clearly exceeds ambient noise so soft/unvoiced
                # Hinglish/Indian-English consonants and test bursts aren't mis-scored as silence.
                if level >= max(500.0, self.floor * 4.5):
                    return float(max(p, 0.78 * snr_p))
                return p
            except Exception:
                self.vad = None
        return snr_p


class VoiceLoop(threading.Thread):
    def __init__(self, jarvis):
        super().__init__(daemon=True, name="voice")
        self.j = jarvis
        self.s = jarvis.settings.voice
        self.mic: Mic | None = None
        self.wake = None
        self.stt = None
        self.det: SpeechDetector | None = None
        self.ptt = threading.Event()
        self._stop_ev = threading.Event()
        self.state = "idle"
        self.status = "starting"
        self.stage_detail = ""
        self.session_active = False
        self.session_turns = 0
        self.last_interrupt_latency_ms = 0
        self._barge_lock = threading.Lock()

    # ------------------------------------------------------------------
    def stop(self) -> None:
        self._stop_ev.set()
        if self.mic:
            self.mic.stop()
        if self.is_alive() and threading.current_thread() is not self:
            try:
                self.join(timeout=1.2)
            except Exception:
                pass

    def push_to_talk(self) -> None:
        self.ptt.set()

    def _pub_stage(self, status: str, stt_msg: str = "", wake: bool | None = None) -> None:
        self.status = status
        self.stage_detail = stt_msg
        self.j.bus.publish(
            "voice",
            status=status,
            stt=stt_msg,
            wake=bool(self.wake) if wake is None else bool(wake),
            session_active=self.session_active,
            session_turns=self.session_turns,
        )

    def _load(self) -> bool:
        from .wake import WakeWord
        t_start = time.perf_counter()
        self.stage_detail = ""

        # Stage 1: Microphone input stream
        log.info("Voice stage 1/4: starting microphone...")
        self._pub_stage("starting", "starting microphone", wake=False)
        t_step = time.perf_counter()
        try:
            for attempt in range(3):
                if self._stop_ev.is_set():
                    return False
                try:
                    self.mic = Mic(self.s.mic_device)
                    self.mic.start()
                    break
                except Exception:
                    if self.mic:
                        self.mic.stop()
                    if attempt==2:
                        raise
                    self._pub_stage("starting","retrying microphone",wake=False)
                    if self._stop_ev.wait(2**attempt):
                        return False
            log.info("Voice stage 1/4 complete: microphone active (%.2fs)", time.perf_counter() - t_step)
        except Exception as e:
            err_msg = f"microphone error: {e}"
            self._pub_stage("error", str(e)[:120], wake=False)
            self.status = err_msg
            log.error("Voice stage 1/4 failed (%.2fs): %s. Voice is off (you can still type commands).",
                      time.perf_counter() - t_step, e)
            return False

        # Stage 2: Wake word engine (bounded so a stuck runtime never blocks STT/hotkey mode)
        log.info("Voice stage 2/4: starting wake word engine (%s)...", self.s.wake_word)
        self._pub_stage("loading", "loading wake word engine", wake=False)
        t_step = time.perf_counter()
        wake_err: list[BaseException] = []
        wake_holder: list[object] = []

        def _init_wake():
            try:
                wake_holder.append(WakeWord(self.s.wake_word))
            except BaseException as exc:
                wake_err.append(exc)

        wt = threading.Thread(target=_init_wake, daemon=True, name="wake-init")
        wt.start()
        wt.join(timeout=20.0)
        if wt.is_alive():
            self.wake = None
            log.error("Voice stage 2/4 timed out after 20s; falling back to push-to-talk hotkey %s",
                      self.s.push_to_talk_hotkey)
            self._pub_stage("loading", "wake word timed out; hotkey active", wake=False)
        elif wake_err:
            self.wake = None
            e = wake_err[0]
            log.error("Voice stage 2/4 failed (%.2fs, %s). Use push-to-talk hotkey %s.",
                      time.perf_counter() - t_step, e, self.s.push_to_talk_hotkey)
            keys = self.s.push_to_talk_hotkey.replace("ctrl", "Control").replace("alt", "Alt").replace("+", " ")
            self.j.alert(f"My wake word isn't working right now, so press {keys} to talk to me. "
                         "Run JARVIS Doctor to fix it.", "warning")
            self._pub_stage("loading", "wake word unavailable; hotkey active", wake=False)
        else:
            self.wake = wake_holder[0] if wake_holder else None
            log.info("Voice stage 2/4 complete: wake word engine ready (%.2fs)", time.perf_counter() - t_step)

        # Stage 3: Voice activity detector (Silero VAD with loudness fallback)
        log.info("Voice stage 3/4: initializing speech detector...")
        self._pub_stage("loading", "starting speech detector")
        t_step = time.perf_counter()
        self.det = SpeechDetector()
        log.info("Voice stage 3/4 complete: speech detector ready (%.2fs)", time.perf_counter() - t_step)

        # Stage 4: Speech recognition model (async with explicit progress & watchdog fallback)
        stt_done = threading.Event()

        def load_stt():
            from .stt import STT
            t_stt = time.perf_counter()
            log.info("Voice stage 4/4: loading speech recognition model (%s/%s)...",
                     self.s.stt_model, self.s.stt_device)
            self._pub_stage("loading", f"warming up {self.s.stt_model} speech model")
            try:
                self.stt = STT(self.s.stt_model, self.s.stt_device, self.s.stt_cpu_model, self.s.stt_beam_size)
                label = f"{self.stt.name} ({self.stt.device})"
                self._pub_stage("ready", label)
                log.info("Voice stage 4/4 complete: %s in %.2fs (total voice startup %.2fs)",
                         label, time.perf_counter() - t_stt, time.perf_counter() - t_start)
            except BaseException as e:
                err_txt = str(e)[:120] or type(e).__name__
                self._pub_stage("error", f"STT failed: {err_txt}")
                self.status = f"speech recognition error: {err_txt}"
                log.exception("Voice stage 4/4 failed (%.2fs): %s", time.perf_counter() - t_stt, e)
            finally:
                stt_done.set()

        def stt_watchdog():
            if stt_done.wait(timeout=35.0) or self._stop_ev.is_set():
                return
            log.warning("Voice stage 4/4 still initializing after 35s; publishing status update")
            self._pub_stage("loading", f"still loading {self.s.stt_model} (check logs if stalled)")
            if stt_done.wait(timeout=30.0) or self._stop_ev.is_set():
                return
            if self.stt is None and self.status == "loading":
                msg = f"speech recognition startup stalled (>65s) for {self.s.stt_model}/{self.s.stt_device}"
                log.error(msg)
                self._pub_stage("error", msg[:120])
                self.status = f"speech recognition error: {msg}"

        threading.Thread(target=load_stt, daemon=True, name="stt-load").start()
        threading.Thread(target=stt_watchdog, daemon=True, name="stt-watchdog").start()
        return True

    # ------------------------------------------------------------------
    def _verify_wake(self, frames) -> bool:
        """Second opinion for a near-miss wake word: did Whisper hear 'Jarvis'?"""
        try:
            text = self.stt.quick(np.concatenate(frames))
        except Exception as e:
            log.debug("wake verify failed: %s", e)
            return False
        ok = bool(WAKE_WORD_IN_TEXT.search(text or ""))
        log.debug("wake verify: %r -> %s", text, ok)
        return ok

    def run(self) -> None:
        if not self._load():
            self.j.bus.publish("voice", status=self.status)
            return
        s = self.s
        det = self.det
        base_thr = float(s.wake_sensitivity)
        assist_thr = float(getattr(s, "wake_assist_threshold", 0.15))
        use_assist = bool(getattr(s, "wake_assist", True))
        barge_thr = min(0.95, base_thr + 0.2)
        preroll = collections.deque(maxlen=int(0.8 / FRAME_S))
        recent = collections.deque(maxlen=int(1.8 / FRAME_S))
        assist_until = 0.0

        rec: list = []
        rec_speech: list[bool] = []
        rec_n = 0                  # frames recorded so far (audio time, not wall-clock: robust to backlogs)
        rec_timeout = float(s.listen_timeout_seconds)
        ignore_frames = 0
        speech_frames = 0          # frames judged as speech since recording began
        started = False
        start_hits: collections.deque = collections.deque(maxlen=6)
        silence = 0
        worker: threading.Thread | None = None
        interrupted = threading.Event()
        follow_ok = threading.Event()
        last_level_pub = 0.0
        barge_hits = 0
        barge_preroll: list = []
        partial_busy = False
        last_partial_at = 0.0
        session_until = 0.0

        def _pub_voice(partial: str = "") -> None:
            stt_label = f"{self.stt.name} ({self.stt.device})" if getattr(self.stt, "name", "") else ""
            self.j.bus.publish(
                "voice",
                status=self.status,
                stt=stt_label,
                wake=bool(self.wake),
                partial=partial,
                session_active=self.session_active,
                session_turns=self.session_turns,
            )

        def begin_recording(timeout: float, with_preroll: bool, sound: str, seed_frames: list | None = None):
            nonlocal rec, rec_speech, rec_n, rec_timeout, ignore_frames, speech_frames, started, silence, last_partial_at
            if seed_frames:
                rec = list(seed_frames)
                rec_speech = [True] * len(rec)
            else:
                rec = list(preroll) if with_preroll else []
                rec_speech = [False] * len(rec)
            rec_n, rec_timeout = 0, timeout
            ignore_frames = int((0.35 if sound else (0.0 if seed_frames else 0.1)) / FRAME_S)
            speech_frames, started, silence = 0, False, 0
            last_partial_at = time.monotonic()
            start_hits.clear()
            det.reset()
            self.state = "recording"
            self.j.bus.set_state("listening")
            if seed_frames:
                started = True
                speech_frames = max(2, len(seed_frames) // 2)
            if s.chimes and sound:
                chime(sound)

        def finish_recording():
            nonlocal worker, barge_hits, barge_preroll
            use_frames = rec
            if rec_speech and any(rec_speech) and len(rec_speech) == len(rec):
                first = next(i for i, f in enumerate(rec_speech) if f)
                last = len(rec_speech) - 1 - next(i for i, f in enumerate(reversed(rec_speech)) if f)
                # Keep generous 400ms lead + 320ms tail padding so first/last words are never clipped,
                # while stripping dead leading/trailing silence before Whisper inference.
                a = max(0, first - 5)
                b = min(len(rec), last + 5)
                if b > a:
                    use_frames = rec[a:b]
            audio = np.concatenate(use_frames)
            speech_s = speech_frames * FRAME_S
            log.debug("Recorded %.1fs -> %.1fs trimmed (speech %.1fs, noise floor %.0f)",
                      len(rec) * FRAME_S, len(audio) / SR, speech_s, det.floor)
            self.state = "busy"
            self.j.bus.publish("level", value=0, source="mic")
            barge_hits = 0
            barge_preroll = []
            interrupted.clear()
            follow_ok.clear()
            worker = threading.Thread(target=self._process, args=(audio, speech_s, follow_ok), daemon=True,
                                      name="voice-worker")
            worker.start()

        def check_worker_done() -> bool:
            nonlocal worker, barge_hits, barge_preroll
            if worker is None or worker.is_alive():
                return False
            worker = None
            if interrupted.is_set():
                seed = list(barge_preroll) if barge_preroll else list(preroll)
                barge_hits = 0
                barge_preroll = []
                preroll.clear()
                recent.clear()
                self.session_active = True
                session_until = time.monotonic() + float(getattr(s, "conversation_window_seconds", 10.0))
                begin_recording(float(s.listen_timeout_seconds), False, "", seed_frames=seed)
                _pub_voice("")
                return True
            self.mic.drain()
            preroll.clear()
            recent.clear()
            conv_win = max(float(getattr(s, "follow_up_seconds", 0.0)),
                           float(getattr(s, "conversation_window_seconds", 0.0)) if self.session_active else 0.0)
            if follow_ok.is_set() and conv_win > 0:
                time.sleep(0.08)
                self.mic.drain()
                begin_recording(conv_win, False, "follow" if self.session_turns <= 1 else "")
                _pub_voice("")
            else:
                self.session_active = False
                self.session_turns = 0
                self.state = "idle"
                self.j.bus.set_state("idle")
                _pub_voice("")
            return True

        log.info("Voice ready. Say 'Hey Jarvis' or press %s.", s.push_to_talk_hotkey)
        mic_retries = 0
        last_frame = time.monotonic()
        wake_ready = 0.
        while not self._stop_ev.is_set():
            frame = self.mic.read(timeout=1.0)
            if self._stop_ev.is_set():
                break
            if frame is None:
                if self.state == "busy":
                    check_worker_done()
                    continue
                if self._stop_ev.is_set():
                    break
                if self.mic.stream is None or not self.mic.stream.active or time.monotonic() - last_frame > 4:
                    self.state = "idle"
                    self.j.bus.set_state("idle")
                    self.mic.stop()
                    if mic_retries >= 2:
                        self._pub_stage("error","Microphone did not return audio after two retries.",False)
                        return
                    if self._stop_ev.wait(2**mic_retries):
                        return
                    mic_retries += 1
                    last_frame = time.monotonic()
                    try:
                        self.mic.start()
                    except Exception as exc:
                        log.error("Mic retry failed: %s", type(exc).__name__)
                continue
            mic_retries = 0
            last_frame = time.monotonic()
            level = rms(frame)
            now = time.time()
            if self.state == "recording" and now - last_level_pub > 0.055:
                self.j.bus.publish("level", value=round(min(1.0, level / 3000), 3), source="mic",
                                   bands=spectrum_bands(frame, SR, 32))
                last_level_pub = now

            # ---------------- idle -----------------
            if self.state == "idle":
                if self.session_active and time.monotonic() > session_until:
                    self.session_active = False
                    self.session_turns = 0
                    _pub_voice("")
                preroll.append(frame)
                recent.append(frame)
                woke = False
                if self.ptt.is_set():
                    self.ptt.clear()
                    woke = True
                    self.j.tts.stop()
                elif self.wake is None:
                    if not self.j.tts.speaking:
                        det.observe_quiet(level)
                else:
                    sc = self.wake.score(frame) if time.monotonic() >= wake_ready else 0.
                    speaking = self.j.tts.speaking
                    if not speaking and sc < assist_thr:
                        det.observe_quiet(level)
                    if sc >= (barge_thr if speaking else base_thr):
                        log.info("Wake word (%.2f)", sc)
                        woke = True
                    elif (use_assist and not speaking and sc >= assist_thr and self.stt is not None
                          and now >= assist_until):
                        assist_until = now + 1.5
                        if self._verify_wake(list(recent)):
                            log.info("Wake word (%.2f, confirmed by speech recognition)", sc)
                            woke = True
                    if woke:
                        wake_ready = time.monotonic() + 1.2
                        self.wake.reset()
                        if speaking:
                            self.j.tts.stop()
                if woke:
                    if not self.stt:
                        threading.Thread(target=self.j.say, args=("One moment, my hearing is still warming up.",),
                                         daemon=True).start()
                        continue
                    self.j.stop_alarm()
                    self.j.bus.publish("wake_pulse", source="wake")
                    self.session_active = True
                    session_until = time.monotonic() + float(getattr(s, "conversation_window_seconds", 10.0))
                    begin_recording(float(s.listen_timeout_seconds), True, "wake")
                    _pub_voice("")
                continue

            # ---------------- recording -----------------
            if self.state == "recording":
                rec.append(frame)
                rec_n += 1
                p = det.prob(frame, level)
                is_sp = (rec_n > ignore_frames) and (p >= 0.35)
                rec_speech.append(is_sp)
                elapsed = rec_n * FRAME_S
                if rec_n <= ignore_frames:
                    continue
                if not started:
                    start_hits.append(p >= 0.5)
                    if sum(start_hits) >= 3:          # ~0.25 s of real speech starts the command
                        started = True
                        speech_frames = sum(start_hits)
                        silence = 0
                        self.session_active = True
                    elif elapsed > rec_timeout:      # nobody spoke
                        self.session_active = False
                        self.session_turns = 0
                        self.state = "idle"
                        self.j.bus.set_state("idle")
                        self.j.bus.publish("level", value=0, source="mic")
                        _pub_voice("")
                    continue
                if p >= 0.35:
                    speech_frames += 1
                    silence = 0
                else:
                    silence += 1
                speech_s = speech_frames * FRAME_S
                need = float(s.end_silence_seconds)
                if speech_s < 1.2:            # short so far: probably pausing to think, wait longer
                    need = max(need, 1.45)
                elif speech_s >= 2.8:         # fuller utterance: finalize crisply without clipping
                    need = min(need, 0.85)
                mono_now = time.monotonic()
                if (not partial_busy and self.stt is not None and len(rec) >= 14
                        and mono_now - last_partial_at >= 1.35 and getattr(self.stt, "name", "") != "fake"):
                    last_partial_at = mono_now
                    partial_busy = True
                    snap = np.concatenate(rec[-36:])

                    def _emit_partial(arr=snap):
                        nonlocal partial_busy
                        try:
                            try:
                                pt = self.stt.quick(arr, non_blocking=True)
                            except TypeError:
                                pt = self.stt.quick(arr)
                            pt = WAKE_PREFIX.sub("", pt).strip()
                            if pt and self.state == "recording":
                                _pub_voice(pt[:180])
                        except Exception:
                            pass
                        finally:
                            partial_busy = False

                    threading.Thread(target=_emit_partial, daemon=True).start()
                if silence * FRAME_S >= need or elapsed > float(s.max_command_seconds):
                    _pub_voice("")
                    finish_recording()
                continue

            # ---------------- busy -----------------
            if self.state == "busy":
                preroll.append(frame)
                if interrupted.is_set():
                    if len(barge_preroll)<40:
                        barge_preroll.append(frame)
                    if worker and worker.is_alive():
                        worker.join(.008)
                elif self.ptt.is_set():
                    self.ptt.clear()
                    self.j.tts.stop()
                    self.j.bus.set_state("interrupted")
                    barge_preroll = list(preroll)[-4:]
                    interrupted.set()
                elif self.j.tts.speaking and s.barge_in:
                    clean_frame, echo_corr, ref_level = aec_suppress(frame)
                    clean_level = rms(clean_frame)
                    self.j.bus.publish("level", value=round(min(1.0, clean_level / 3000), 3), source="mic",
                                       bands=spectrum_bands(clean_frame, SR, 32))
                    wake_hit = self.wake is not None and self.wake.score(clean_frame) >= barge_thr
                    # Natural speech barge-in via AEC + VAD (no repeat wake word required)
                    speech_gate = max(550.0, det.floor * 4.5, ref_level * 0.45)
                    vad_hit = clean_level >= speech_gate and det.prob(clean_frame, clean_level) >= 0.60
                    if vad_hit:
                        barge_hits += 1
                    else:
                        barge_hits = max(0, barge_hits - 1)
                    if wake_hit or barge_hits >= 2:
                        t_int = time.monotonic()
                        log.info("Full-duplex barge-in detected (wake=%s, hits=%d, clean=%.0f, ref=%.0f, corr=%.2f)",
                                 wake_hit, barge_hits, clean_level, ref_level, echo_corr)
                        if self.wake is not None:
                            self.wake.reset()
                        self.j.tts.stop()
                        self.last_interrupt_latency_ms = int(round((time.monotonic() - t_int) * 1000))
                        self.j.bus.set_state("interrupted", latency_ms=self.last_interrupt_latency_ms)
                        barge_preroll = [clean_frame] if len(preroll) < 2 else list(preroll)[-6:]
                        interrupted.set()
                check_worker_done()
        log.debug("Voice loop exited cleanly")

    # ------------------------------------------------------------------
    def _process(self, audio: np.ndarray, speech_s: float, follow_ok: threading.Event) -> None:
        self.j.bus.set_state("thinking")
        text = ""
        if speech_s >= 0.2:
            try:
                text = self.stt.transcribe(audio)
            except Exception as e:
                log.error("Transcription failed: %s", e)
        text = WAKE_PREFIX.sub("", text).strip()
        if not text:
            self.j.bus.set_state("idle")
            return
        if CONVERSATION_EXIT_RE.fullmatch(text):
            log.info("Conversation ended by user: %r", text)
            self.session_active = False
            self.session_turns = 0
            self.j.bus.set_state("idle")
            return
        self.session_turns += 1
        log.info("You: %s", text)
        reply = self.j.handle(text, source="voice")
        if reply and reply.strip():
            follow_ok.set()

