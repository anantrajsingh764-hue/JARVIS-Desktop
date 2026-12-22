"""Wires everything together: brain, voice, HUD, phone remote, scheduler and alerts."""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time

from . import config, notify, runtime, tools
from .events import EventBus
from .monitor import Monitor, in_quiet_hours
from .tools import productivity, registry

log = logging.getLogger("jarvis")
_EXCEPTHOOK_INSTALLED = False


def install_thread_excepthook(bus=None) -> None:
    """Capture unhandled exceptions in background threads into jarvis.log and event bus."""
    global _EXCEPTHOOK_INSTALLED
    prev = threading.excepthook
    if _EXCEPTHOOK_INSTALLED:
        return
    _EXCEPTHOOK_INSTALLED = True

    def _hook(args) -> None:
        tname = getattr(args.thread, "name", "unknown") if args.thread else "unknown"
        log.error("Unhandled exception in background thread %s", tname,
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        try:
            j = runtime.J
            if j and getattr(j, "bus", None):
                if tname in ("voice", "stt-load", "wake-init"):
                    msg = f"{tname}: {args.exc_value}"[:120]
                    j.bus.publish("voice", status="error", stt=msg, wake=False)
                elif bus is not None:
                    bus.publish("alert", text=f"Background task {tname} failed: {args.exc_value}", level="warning")
        except Exception:
            pass
        if prev is not None and prev is not threading.__excepthook__:
            try:
                prev(args)
            except Exception:
                pass

    threading.excepthook = _hook


class Jarvis:
    def __init__(self, settings, args=None):
        self.settings = settings
        self.args = args
        try:
            from . import winapi
            winapi.enable_dpi_awareness()
        except Exception:
            pass
        runtime.J = self
        self.bus = EventBus()
        tools.load_all()
        self.token = config.remote_token()
        self.public_url = settings.remote.public_url or ""
        from .brain.brain import Brain
        from .voice.tts import TTS
        self.tts = TTS(settings.voice.tts_voice, settings.voice.tts_rate, settings.network.proxy, self.bus)
        self.brain = Brain(self)
        self.scheduler = productivity.SCHED
        self.scheduler.on_due = self._on_due
        self.scheduler.on_change = lambda: self.bus.publish("timers", items=self.timer_list())
        self.monitor = Monitor(self)
        self.voice = None
        self.server = None
        self.tunnel = None
        self.hud = None
        self._alarm_stop = threading.Event()
        self._alarm_label = ""
        self._alarm_ringing = False
        self._phones_seen: dict[str, float] = {}
        self._handle_lock = threading.Lock()
        self.started = time.time()

    # ------------------------------------------------------------------
    # Startup / shutdown
    # ------------------------------------------------------------------
    def start(self, voice: bool = True, remote: bool = True) -> None:
        install_thread_excepthook(self.bus)
        from .tools import apps
        apps.load_app_index()
        self.scheduler.start()
        if remote and self.settings.remote.enabled:
            from .remote.server import RemoteServer
            self.server = RemoteServer(self)
            self.server.start()
            if self.settings.remote.tunnel == "cloudflared" and not self.public_url:
                from .remote.tunnel import Tunnel
                self.tunnel = Tunnel(self.server.port, self._on_tunnel_url)
                self.tunnel.start()
        self.monitor.start()
        if voice and self.settings.voice.enabled:
            from .voice.wake import preimport_wake_runtime
            from .voice.listener import VoiceLoop
            # Load openWakeWord/scipy C-extensions synchronously before spawning concurrent threads
            # so Windows OS Loader Lock cannot deadlock with asyncio/TTS thread startup.
            preimport_wake_runtime()
            self.voice = VoiceLoop(self)
            self.voice.start()
        self._hotkeys()
        self.tts.prewarm()
        threading.Thread(target=self._check_ai, daemon=True, name="check-ai").start()
        threading.Thread(target=self._greet, daemon=True, name="greeting").start()

    def _check_ai(self) -> None:
        if "ollama" in self.brain.order:
            self.brain.ollama.ensure_running()
        st = self.brain.status()
        self.brain.provider = st["provider"]
        self.bus.publish("ai", **st)
        parts = []
        for name in self.brain.order:
            if name == "gemini":
                parts.append("Gemini " + ("ready" if self.brain.gemini.configured else "NO KEY"))
            elif name == "ollama":
                parts.append("Ollama " + (self.brain.ollama.model or "not running"))
            else:
                parts.append(f"{name} ({self.brain.clouds[name].model})")
        log.info("AI brains, in order: %s", " -> ".join(parts))
        if st["provider"] == "offline" and not self.brain.gemini.configured and not self.brain.clouds:
            self.alert("I don't have an AI brain yet, so I can only do basic commands like volume, apps and timers. "
                       "Double-click JARVIS Setup in my folder to add a free API key, or install Ollama.", "warning")

    def _hotkeys(self) -> None:
        try:
            import keyboard
        except Exception as e:
            log.info("Global hotkeys unavailable: %s", e)
            return
        s = self.settings
        pairs = [(s.voice.stop_hotkey, self.stop_all), (s.hud.hotkey, self.toggle_hud)]
        if self.voice:
            pairs.append((s.voice.push_to_talk_hotkey, self.voice.push_to_talk))
        for combo, fn in pairs:
            if combo:
                try:
                    keyboard.add_hotkey(combo, fn)
                except Exception as e:
                    log.warning("Hotkey %s failed: %s", combo, e)

    def _greet(self) -> None:
        time.sleep(1.5)
        missed = self.scheduler.missed
        if self.monitor.briefing_due_on_startup():
            self.monitor.mark_briefed()
            self.deliver_briefing()
        else:
            from .tools.briefing import greeting
            self.say(f"{greeting()} JARVIS online. All systems operational.")
        if missed:
            self.alert("While I was offline you missed: " + "; ".join(i["label"] for i in missed[:5]) + ".", "info")
            self.scheduler.missed = []
        self._ask_voice_once()

    def _ask_voice_once(self) -> None:
        """Until the user has picked a voice, offer the voice picker at startup (at most twice)."""
        st = self.monitor.state
        if st.get("voice_chosen") or st.get("voice_asked", 0) >= 2 or not self.settings.voice.enabled:
            return
        st["voice_asked"] = st.get("voice_asked", 0) + 1
        self.monitor._save()
        from . import voices
        self.bus.publish("reply", text="You can choose my voice. Listen to the options, then say a name.", source="voice")
        question = voices.run_picker("Before we start, let's choose my voice. Here are the options.")
        self.say(question)
        if self.voice:
            self.voice.push_to_talk()  # listen for the answer without needing "Hey Jarvis"

    def quit(self) -> None:
        """'Goodbye Jarvis' / power button: say goodbye and exit the whole program."""
        import os
        self.bus.publish("state", state="offline")
        self.say("Goodbye. Shutting down.")
        self.shutdown()
        time.sleep(0.3)
        os._exit(0)

    def shutdown(self) -> None:
        log.info("Shutting down...")
        self.tts.stop()
        self.stop_alarm()
        for part in (self.voice, self.monitor, self.server, self.tunnel):
            try:
                part and part.stop()
            except Exception:
                pass
        self.scheduler.stop()

    # ------------------------------------------------------------------
    # Talking
    # ------------------------------------------------------------------
    def handle(self, text: str, source: str = "voice", speak: bool | None = None) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        self.bus.publish("heard", text=text, source=source)
        self.bus.set_state("thinking")
        t0 = time.time()
        try:
            reply = self.brain.process(text, source)
        except Exception:
            log.exception("brain crashed")
            reply = "Sorry, something went wrong on my side. The details are in the log."
        log.info("JARVIS (%.1fs): %s", time.time() - t0, reply)
        if reply:
            self.bus.publish("reply", text=reply, source=source)
        if speak is None:
            speak = source in ("voice", "hud", "console") or bool(self.settings.remote.speak_phone_replies)
        if reply and speak:
            self.say(reply)
        else:
            self.bus.set_state("idle")
        return reply

    def say(self, text: str) -> None:
        if not text:
            return
        self.bus.set_state("speaking")
        try:
            self.tts.speak(text)
        finally:
            self.bus.set_state("idle")

    def stop_all(self) -> None:
        self.tts.stop()
        self.stop_alarm()
        try:
            self.brain.cancel()
        except Exception:
            pass
        try:
            from . import winapi
            winapi.release_all_inputs()
        except Exception:
            pass
        self.bus.set_state("idle")

    def set_dnd(self, enabled: bool) -> bool:
        self.settings.alerts.dnd = bool(enabled)
        try:
            config.update_settings({"alerts": {"dnd": bool(enabled)}})
        except Exception:
            pass
        self.bus.publish("dnd", enabled=bool(enabled))
        return bool(enabled)

    def alert(self, text: str, level: str = "warning", speak: bool = True, push: bool = True,
              *, play_chime: bool | None = None) -> None:
        log.info("ALERT: %s", text)
        self.bus.publish("alert", text=text, level=level)
        dnd = bool(getattr(self.settings.alerts, "dnd", False))
        if dnd and level not in ("alarm",):
            return
        if push and self.bus.count("phone") == 0:
            notify.push(self.settings, "JARVIS", text, "high" if level in ("alarm", "warning") else "default")
        quiet = in_quiet_hours(self.settings.alerts.quiet_hours) and level not in ("alarm", "reminder")
        if quiet:
            return
        # By default, silent alerts stay silent. The monitor can keep just the tone.
        if play_chime is None:
            play_chime = speak
        if play_chime and self.settings.voice.chimes:
            from .voice.audio import chime
            chime("alert", block=True)
        if speak:
            threading.Thread(target=self.say, args=(text,), daemon=True).start()

    # ------------------------------------------------------------------
    # Timers, alarms, reminders
    # ------------------------------------------------------------------
    def timer_list(self) -> list:
        return [{"id": i["id"], "kind": i["kind"], "label": i["label"], "due": i["due"]}
                for i in self.scheduler.upcoming()]

    def _on_due(self, item: dict) -> None:
        from .voice.audio import chime
        kind, label = item["kind"], item.get("label") or ""
        if kind == "reminder":
            self.bus.publish("alert", text=f"Reminder: {label}", level="reminder")
            notify.push(self.settings, "Reminder", label, "high")
            chime("alert", block=True)
            self.say(f"Reminder: {label}.")
            return
        if (item.get("routine_meta") or {}).get("kind")=="study_break":
            text="Break over. Time to resume studying."
            self.bus.publish("alert",text=text,level="reminder")
            notify.push(self.settings,"JARVIS",text,"high")
            self.say(text)
            return
        text = (f"Your {label + ' ' if label else ''}timer is done." if kind == "timer"
                else f"It's {dt.datetime.now().strftime('%I:%M %p').lstrip('0')}." + (f" {label}." if label else ""))
        self.bus.publish("alert", text=text, level="alarm")
        notify.push(self.settings, "JARVIS " + kind, text, "high")
        self._alarm_stop.clear()
        self._alarm_label = label
        self._alarm_ringing = True
        self.bus.publish("ringing", on=True, kind=kind, label=label)
        end = time.time() + (60 if kind == "alarm" else 25)
        spoke = False
        while time.time() < end and not self._alarm_stop.is_set():
            chime("alarm" if kind == "alarm" else "timer", block=True)
            if not spoke and not self._alarm_stop.is_set():
                spoke = True
                self.say(text + " Say stop to silence it.")
            self._alarm_stop.wait(0.6)
        self._alarm_ringing = False
        self.bus.publish("ringing", on=False)

    def stop_alarm(self) -> str:
        if self._alarm_ringing:
            self._alarm_stop.set()
            try:
                import sounddevice as sd
                sd.stop()
            except Exception:
                pass
        return self._alarm_label

    def deliver_briefing(self) -> None:
        from .tools.briefing import build_briefing
        try:
            text = build_briefing()
        except Exception as e:
            log.warning("briefing failed: %s", e)
            return
        self.bus.publish("reply", text=text, source="briefing")
        notify.push(self.settings, "Daily briefing", text[:900])
        self.say(text)

    # ------------------------------------------------------------------
    # HUD, phone, remote
    # ------------------------------------------------------------------
    def toggle_hud(self) -> None:
        if self.hud:
            self.hud.toggle()

    def hud_visible(self, show: bool) -> None:
        if self.hud:
            self.hud.set_visible(show)

    def lan_url(self) -> str:
        from .remote.server import lan_ips
        return f"http://{lan_ips()[0]}:{self.settings.remote.port}"

    def pairing_url(self) -> str:
        base = (self.public_url or self.lan_url()).rstrip("/")
        return f"{base}/remote#token={self.token}"

    def show_pairing(self) -> None:
        if self.hud and self.hud.orb:
            self.hud.open_panel(pair=True)
        else:
            self.hud_visible(True)
        self.bus.publish("pair", show=True, url=self.pairing_url())

    def _on_tunnel_url(self, url: str) -> None:
        self.public_url = url
        self.bus.publish("pair", show=False, url=self.pairing_url())

    def on_phone_connected(self, device: str, user_agent: str, remote: str) -> None:
        self.bus.publish("phones", count=self.bus.count("phone"))
        if not self.monitor.state.get("ever_paired"):
            self.monitor.state["ever_paired"] = True
            self.monitor._save()
        key = device or user_agent
        last = self._phones_seen.get(key, 0)
        self._phones_seen[key] = time.time()
        if time.time() - last > 600 and self.settings.remote.announce_phone:
            kind = "iPhone" if "iPhone" in user_agent else ("Android phone" if "Android" in user_agent else "device")
            self.bus.publish("alert", text=f"Remote linked: {kind} ({remote}).", level="info")
            if not last:
                threading.Thread(target=self.say, args=(f"Your {kind} is now linked.",), daemon=True).start()

    def quick_action(self, name: str, args: dict) -> str:
        """Buttons on the phone/HUD. Unknown names fall through to any tool."""
        if name == "stop":
            self.stop_all()
            return "stopped"
        if name == "listen":
            if self.voice:
                self.voice.push_to_talk()
                return "listening"
            return "Voice is off."
        if name == "briefing":
            threading.Thread(target=self.deliver_briefing, daemon=True).start()
            return "Briefing on its way."
        if name == "new_chat":
            self.brain.reset()
            return "Fresh conversation."
        if name == "hud":
            self.toggle_hud()
            return "ok"
        if name == "panel":
            if self.hud:
                self.hud.open_panel()
            return "ok"
        if name == "quit":
            threading.Thread(target=self.quit, daemon=True).start()
            return "Shutting down JARVIS."
        if name in registry.TOOLS:
            return registry.call(name, args)
        return f"Unknown action {name}"

    def snapshot(self) -> dict:
        from . import voices
        from .tools import screens
        from .tools.system import quick_stats
        try:
            scr = [m.as_dict() for m in screens.monitors()]
        except Exception:
            scr = []
        try:
            stats = quick_stats()
        except Exception:
            stats = {}
        v = self.voice
        return {
            "name": self.settings.user.name, "state": self.bus.state, "screens": scr, "stats": stats,
            "history": list(self.bus.history)[-40:], "timers": self.timer_list(), "ai": self.brain.status(),
            "voice": {"status": v.status if v else "off", "ptt": self.settings.voice.push_to_talk_hotkey},
            "pair_url": self.pairing_url(), "phones": self.bus.count("phone"),
            "ever_paired": bool(self.monitor.state.get("ever_paired")),
            "lists": config.load_json("lists.json", {}),
            "voice": self.settings.voice.tts_voice,
            "voices": voices.CATALOG,
        }

