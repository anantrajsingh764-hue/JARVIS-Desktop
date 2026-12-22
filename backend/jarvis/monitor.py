"""Proactive JARVIS: battery/charger, CPU, disk, internet and screen changes, daily briefing,
plus live stats for the HUD and phone."""
from __future__ import annotations

import datetime as dt
import logging
import socket
import threading
import time

from . import config, context_engine, screen_context, winapi

log = logging.getLogger("monitor")


def in_quiet_hours(spec: str, now: dt.datetime | None = None) -> bool:
    try:
        a, b = spec.split("-")
        now = now or dt.datetime.now()
        start = dt.time(*map(int, a.strip().split(":")))
        end = dt.time(*map(int, b.strip().split(":")))
        t = now.time()
        return (start <= t or t < end) if start > end else (start <= t < end)
    except Exception:
        return False


def internet_ok() -> bool:
    for host, port in (("www.bing.com", 443), ("www.baidu.com", 443), ("1.1.1.1", 443), ("8.8.8.8", 53)):
        try:
            with socket.create_connection((host, port), timeout=2.5):
                return True
        except OSError:
            continue
    return False


class Monitor(threading.Thread):
    def __init__(self, jarvis):
        super().__init__(daemon=True, name="monitor")
        self.j = jarvis
        self._stop = threading.Event()
        self.state = config.load_json("state.json", {})
        self.flags: dict = {}
        self.online: bool | None = None
        self.screen_count: int | None = None
        self.cpu_high_since = 0.0

    def stop(self) -> None:
        self._stop.set()

    def _save(self) -> None:
        config.save_json("state.json", self.state)

    # ------------------------------------------------------------------
    def run(self) -> None:
        try:
            import psutil
            psutil.cpu_percent(interval=None)
        except Exception:
            psutil = None
        tick = 0
        while not self._stop.wait(2):
            tick += 1
            try:
                if screen_context.AWARENESS.signature_changed():
                    context_engine.CTX.observe_foreground()
                if psutil and (self.j.bus.count("hud") or self.j.bus.count("phone")):
                    self._stats(psutil)
                if tick % 5 == 1:
                    self._screens()
                if tick % 15 == 0 and psutil:
                    self._checks(psutil)
                if tick % 30 == 3:
                    self._internet()
                if tick % 15 == 7:
                    self._briefing_schedule()
                if tick % 30 == 14:
                    self._study_check()
            except Exception:
                log.debug("monitor tick failed", exc_info=True)

    def _stats(self, psutil) -> None:
        from .tools.system import battery
        b = battery()
        self.j.bus.publish("stats", cpu=psutil.cpu_percent(interval=None), ram=psutil.virtual_memory().percent,
                           battery=b, time=dt.datetime.now().strftime("%H:%M"),
                           ai=self.j.brain.provider, phones=self.j.bus.count("phone"))

    def _screens(self) -> None:
        mons = winapi.list_monitors(self.j.settings.screens.order)
        n = len(mons)
        if self.screen_count is not None and n != self.screen_count and n > 0:
            word = "connected" if n > self.screen_count else "disconnected"
            self.j.alert(f"A screen was {word}. You now have {n} screen{'s' if n != 1 else ''}.", "info")
        if n != self.screen_count:
            self.j.bus.publish("screens", screens=[m.as_dict() for m in mons])
        self.screen_count = n

    def _alert_once(self, key: str, text: str, level: str = "warning", **alert_options: bool) -> None:
        if not self.flags.get(key):
            self.flags[key] = True
            self.j.alert(text, level, **alert_options)

    def _checks(self, psutil) -> None:
        a = self.j.settings.alerts
        if not a.enabled or getattr(a, "dnd", False):
            return
        from .tools.system import battery
        b = battery()
        if b and getattr(a, "battery_alerts", True):
            if not b["plugged"] and b["percent"] <= a.battery_low:
                self._alert_once("bat_low", f"Battery is at {b['percent']} percent. You should plug in the charger.")
            if b["plugged"] or b["percent"] > a.battery_low + 5:
                self.flags["bat_low"] = False
            if b["plugged"] and b["percent"] >= a.battery_full:
                self._alert_once("bat_full", "The battery is fully charged. You can unplug the charger.",
                                 "info", speak=False, play_chime=True)
            if not b["plugged"]:
                self.flags["bat_full"] = False
            was = self.flags.get("plugged")
            if was is not None and was != b["plugged"]:
                self.j.bus.publish("alert", text="Charger connected." if b["plugged"] else "Running on battery.",
                                   level="info")
            self.flags["plugged"] = b["plugged"]
        cpu = psutil.cpu_percent(interval=None)
        if getattr(a, "cpu_alerts", True) and cpu >= a.cpu_high:
            self.cpu_high_since = self.cpu_high_since or time.time()
            if time.time() - self.cpu_high_since > 120:
                top = self._top_cpu(psutil)
                self._alert_once("cpu", f"CPU has been above {a.cpu_high} percent for two minutes"
                                 + (f", mostly {top}." if top else "."))
        else:
            self.cpu_high_since = 0
            self.flags["cpu"] = False
        today = dt.date.today().isoformat()
        if self.state.get("disk_alert") != today:
            try:
                free = psutil.disk_usage("C:\\").free / 1e9
                if free < a.disk_low_gb:
                    self.state["disk_alert"] = today
                    self._save()
                    self.j.alert(f"Drive C is almost full: only {free:.1f} gigabytes free.")
            except Exception:
                pass

    @staticmethod
    def _top_cpu(psutil) -> str:
        procs = list(psutil.process_iter(["name"]))
        for p in procs:
            try:
                p.cpu_percent(None)
            except Exception:
                pass
        time.sleep(0.6)
        best, name = 0.0, ""
        for p in procs:
            try:
                c = p.cpu_percent(None)
                if c > best and p.info["name"] not in ("System Idle Process", "Idle"):
                    best, name = c, p.info["name"]
            except Exception:
                pass
        return name.removesuffix(".exe")

    def _internet(self) -> None:
        ok = internet_ok()
        a = self.j.settings.alerts
        if self.online is not None and ok != self.online and a.enabled and not getattr(a, "dnd", False) and getattr(a, "network_alerts", True):
            self.j.alert("Internet connection restored." if ok else
                         "Internet connection lost. I'll use offline mode.", "info" if ok else "warning")
        self.online = ok
        self.j.bus.publish("net", online=ok)

    def _study_check(self) -> None:
        a = self.j.settings.alerts
        if not a.enabled or getattr(a, "dnd", False) or not getattr(a, "study_reminders", True):
            return
        try:
            from .tools import study
            snap = study.snapshot()
            today = dt.date.today().isoformat()
            pending = snap.get("pending_tasks") or []
            if pending and dt.datetime.now().hour >= 17 and self.state.get("last_study_nudge") != today:
                self.state["last_study_nudge"] = today
                self._save()
                top = ", ".join(f"{t['subject']} ({t['chapter']})" for t in pending[:2])
                self.j.alert(f"Study reminder: pending revision items include {top}.", "info")
        except Exception:
            pass

    # ------------------------------------------------------------------
    def briefing_due_on_startup(self) -> bool:
        a = self.j.settings.alerts
        if getattr(a, "dnd", False):
            return False
        now = dt.datetime.now()
        return bool(a.briefing_on_startup and 5 <= now.hour < 12
                    and self.state.get("last_briefing") != now.date().isoformat())

    def mark_briefed(self) -> None:
        self.state["last_briefing"] = dt.date.today().isoformat()
        self._save()

    def _briefing_schedule(self) -> None:
        a = self.j.settings.alerts
        if getattr(a, "dnd", False):
            return
        spec = a.daily_briefing_time
        if not spec:
            return
        try:
            h, m = map(int, spec.split(":"))
        except ValueError:
            return
        now = dt.datetime.now()
        target = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if target <= now < target + dt.timedelta(hours=2) and self.state.get("last_briefing") != now.date().isoformat():
            self.mark_briefed()
            self.j.deliver_briefing()

