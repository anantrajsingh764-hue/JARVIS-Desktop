"""Instant commands: common requests handled locally in milliseconds, without the AI.

This is what makes JARVIS feel as fast as Alexa for everyday commands, and keeps the
basics working when the internet (and Gemini) is down. Anything not matched here
goes to the AI brain.
"""
from __future__ import annotations

import datetime as dt
import logging
import random
import re
import threading
import time

from .. import context_engine, memory_store, runtime, screen_context
from ..textnum import digits, next_time, parse_clock, parse_duration, say_duration, say_time
from .. import voices
from ..tools import apps, briefing, lighting, media, productivity, routines, screen_agent, screens, system, web
from . import compound

log = logging.getLogger("fastpath")

YES = r"(yes|yeah|yep|yup|sure|do it|go ahead|confirm|confirmed|affirmative|absolutely|ok do it|okay do it|please do|of course)"
NO = r"(no|nope|nah|don't|do not|cancel|stop|never ?mind|abort|forget it)"
SCREEN_REF = r"(?:(?:screen|monitor|display) (?P<n>\w+)|(?P<word>\w+(?:-\w+)?) (?:screen|monitor|display))"
THIS = {"this", "it", "this window", "the window", "that", "that window", "current window", "this app",
        "the active window", "active window", ""}

PREFIXES = ("please ", "can you ", "could you ", "would you ", "will you ", "can u ", "i want you to ",
            "i need you to ", "go ahead and ", "kindly ", "just ", "quickly ", "now ", "hey ", "ok ", "okay ",
            "actually ")
SUFFIXES = (" please", " for me", " right now", " now", " thanks", " thank you", " jarvis", " quickly", " instead")


def normalize(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[\"“”!?;,]", " ", t)
    t = re.sub(r"\.(?=\s|$)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^((hey|ok|okay|hi|yo) )?jarvis\b", "", t).strip()
    changed = True
    while changed:
        changed = False
        for p in PREFIXES:
            if t.startswith(p):
                t, changed = t[len(p):].strip(), True
        for s in SUFFIXES:
            if t.endswith(s) and len(t) > len(s) + 2:
                t, changed = t[: -len(s)].strip(), True
    t = digits(t)
    t = re.sub(r"(\d+)\s*(%|per ?cent)", r"\1 percent", t)
    return re.sub(r"\s+", " ", t).strip()


def you(text: str) -> str:
    """'call my mum' -> 'call your mum' (for speaking back)."""
    return re.sub(r"\b(my|me|i|i'm|mine)\b",
                  lambda m: {"my": "your", "me": "you", "i": "you", "i'm": "you're", "mine": "yours"}[m.group(1)],
                  text)


class FastPath:
    def __init__(self, jarvis=None):
        self.j = jarvis
        self.pending: tuple[str, callable, float] | None = None
        self.pending_voice = False          # set by the voice picker: next answer chooses a voice
        self.pending_voice_until = 0.0

    def _screen(self, m) -> int | None:
        if not m:
            return None
        n = m.groupdict().get("n")
        w = m.groupdict().get("word")
        spec = n or w
        if not spec:
            return None
        cur = screens.active_screen()
        return screens.resolve_screen(spec, cur)

    def _confirm(self, question: str, fn) -> str:
        self.pending = (question, fn, time.time() + 25)
        return question

    def handle(self, raw: str) -> str | None:
        if re.search(r"\b(shut ?down|close|exit|quit|turn off|switch off|deactivate)\s+(jarvis|yourself)\b|"
                     r"^\W*(good ?bye|bye),?\s+jarvis\W*$", raw.lower()):
            if self.j:
                threading.Thread(target=self.j.quit, daemon=True).start()
            return ""
        self._raw = raw
        try:
            c=getattr(getattr(self.j,"brain",None),"cortex",None)
            if c is None or c.security.has_permission("screen_inspection"):
                context_engine.CTX.observe_foreground()
            context_engine.CTX.record_user_command(raw)
        except Exception:
            pass
        t = normalize(raw)
        if not t:
            return None
        try:
            return self._route(t)
        except (ValueError, RuntimeError) as e:  # e.g. "There are only 2 screens."
            return str(e)
        except Exception:
            log.exception("fast path failed for %r; handing to AI", t)
            return None

    # ------------------------------------------------------------------
    def _route(self, t: str) -> str | None:
        J = self.j
        c=getattr(getattr(J,"brain",None),"cortex",None)
        if c and c.security.is_emergency_stopped():return "Emergency stop active. Reset in Privacy."
        if c and not c.security.has_permission("desktop_automation") and re.match(r"(open|launch|switch|move|close|click|type|press|play|search|shuffle|resume music|pause music|minimize|maximize|snap|restore|show desktop)\b",t):
            return "Desktop automation is disabled in Privacy."
        # --- pending yes/no --------------------------------------------
        if self.pending:
            question, fn, exp = self.pending
            if time.time() < exp:
                if re.fullmatch(YES + r"( please)?( i'm sure| i am sure)?", t):
                    self.pending = None
                    return fn()
                if re.fullmatch(NO + r".*", t):
                    self.pending = None
                    return "Okay, cancelled."
            self.pending = None

        # --- answer to "which voice would you like?" ------------------
        if self.pending_voice:
            if time.time() < self.pending_voice_until:
                if re.fullmatch(r"(keep|stay with|stick with) (this|the current|your current|that|it|the same)( one| 1| voice)?|"
                                r"(the )?(current|same) (one|1|voice)|this (one|1)|no( thanks| thank you)?|never ?mind|"
                                r"(it's|that's|this is) (fine|good|ok|okay|perfect)|don't change( it)?", t):
                    self.pending_voice = False
                    voices.mark_chosen()
                    return "Okay, I'll keep this voice. Say change your voice any time."
                if re.fullmatch(r"(play|say|list|read) (them|the voices|it) again|again|repeat( that| them)?|one more time", t):
                    return voices.run_picker("Here they are again.")
                v = voices.find_voice(t)
                if v:
                    self.pending_voice = False
                    voices.apply_voice(v)
                    return f"Hello, I'm {v['name']}. I'll use this voice from now on."
            self.pending_voice = False

        # --- voices -------------------------------------------------------
        if re.fullmatch(r"(change|switch|pick|choose|select|set|update) (your|the|a|my|jarvis|jarvis's|jarvis') ?voice"
                        r"( please| again)?|(list|show|what are|tell me|read) (me )?(your|the|all|all your|available) voices|"
                        r"what voices (do you have|can you (use|do|speak with))|voice (options|settings|picker|list)|"
                        r"(let me|can i|i want to) (hear|choose|pick|change) (your|the|a|my|jarvis) voices?|"
                        r"(use|try) a different voice|different voice|new voice", t):
            return voices.run_picker()
        if re.fullmatch(r"what voice (are you using|is this|do you have)|who('s| is) (speaking|talking)|"
                        r"what('s| is) your (voice|name now)", t):
            v = voices.current_voice()
            return f"I'm using {v['name']}, {v['desc']}. Say change your voice to pick another."
        if m := re.fullmatch(r"(?:use|switch to|change (?:your |the )?voice to|set (?:your |the )?voice to|sound like|"
                             r"talk like|speak like|speak as|be) (?:the )?(?P<v>.+?)(?:'s)?(?: voice)?", t):
            want = m.group("v")
            named = any(re.search(rf"\b{c['name'].lower()}\b", want) for c in voices.CATALOG)
            if named or "voice" in t:
                v = voices.find_voice(want)
                if v:
                    voices.apply_voice(v)
                    return f"Hello, I'm {v['name']}. I'll use this voice from now on."
                if "voice" in t:
                    return "I don't know that voice. Say change your voice to hear the ones I have."

        # --- compound multi-intent pipeline --------------------------
        if not getattr(self, "_in_compound", False):
            clauses = compound.split_compound_clauses(getattr(self, "_raw", t))
            if len(clauses) >= 2:
                if all(self.can_handle_local_clause(c_item) for c_item in clauses):
                    return self._execute_compound(clauses)
                return None

        # --- stop / silence -------------------------------------------
        if re.fullmatch(r"(stop|stop it|cancel|never ?mind|be quiet|shut up|quiet|silence|enough|stop talking|"
                        r"that's all|that is all|nothing|forget it|stop the alarm|turn off the alarm|alarm off|dismiss)", t):
            if J:
                J.stop_all()
            return ""
        if m := re.fullmatch(r"snooze(?: (?:for )?(\d+) minutes?)?", t):
            return productivity.snooze_alarm(int(m.group(1) or 9))

        # --- time & date ----------------------------------------------
        if re.fullmatch(r"(what('s| is) the time|what time is it|time|tell me the time|current time|what's the time now|the time)", t):
            return f"It's {say_time(dt.datetime.now())}."
        if re.fullmatch(r"(what('s| is) (the |today's )?date|what day is (it|today)|what's today|today's date|what is today|date)", t):
            now = dt.datetime.now()
            return f"It's {now:%A}, {now.day} {now:%B} {now.year}."

        # --- now playing (Apple Music / active browser SMTC) ----------
        if compound.is_now_playing_query(t):
            cancel_ev = getattr(getattr(J, "brain", None), "cancel_event", None)
            pref_svc = getattr(self, "_compound_music_service", "") or ""
            if not pref_svc:
                pref_svc = getattr(getattr(getattr(J, "settings", None), "user", None), "music_service", "") or ""
            return compound.query_now_playing(
                prefer_service=pref_svc,
                media_mod=media,
                wait_s=2.0 if getattr(self, "_compound_music_started", False) else 0.0,
                cancelled=cancel_ev.is_set if cancel_ev else None,
            )

        # --- media keys & context-aware navigation --------------------
        raw_text = getattr(self, "_raw", t)
        if re.fullmatch(r"go back(?: a page)?", t):
            route = context_engine.CTX.resolve_app_route(raw_text)
            if route.target_app in ("apple music", "spotify", "vlc"):
                return media.media_control("previous")
            if route.target_app in ("youtube", "chrome", "edge", "brave", "firefox", "bing", "google", "explorer"):
                system.press_keys("alt+left")
                screen_context.AWARENESS.invalidate()
                return "Went back."
            return None
        if re.fullmatch(r"(pause (the )?video|(?:video|playback|music) roko)", t):
            return media.media_control("pause", target="youtube" if "video" in t else "")
        if re.fullmatch(r"(resume (the )?video|(?:video|playback|music) chalao)", t):
            return media.media_control("play", target="youtube" if "video" in t else "")
        if re.fullmatch(r"(pause|pause (the )?(music|song|it|playback|this)|resume|resume (the )?(music|song|playback)|"
                        r"play|unpause|continue playing|stop (the )?(music|song|video|playback))", t):
            return media.media_control("play_pause")
        if re.fullmatch(r"((play )?(the )?next|skip(?: to)?(?: the)? next)( (song|track|video|one|1))?|skip( (this|it)( song| track)?)?", t):
            if not any(w in t for w in ("song", "track")):
                route = context_engine.CTX.resolve_app_route(raw_text)
                if route.target_app in ("youtube", "explorer", "chrome", "edge", "brave", "firefox"):
                    return None  # Next visible item on screen -> AI / screen_agent
            return media.media_control("next")
        if re.fullmatch(r"((play )?(the )?previous|go back|last)( (song|track|video|one|1))", t) or t == "previous":
            if not any(w in t for w in ("song", "track")):
                route = context_engine.CTX.resolve_app_route(raw_text)
                if route.target_app in ("youtube", "explorer", "chrome", "edge", "brave", "firefox"):
                    return None
            return media.media_control("previous")

        # --- volume ---------------------------------------------------
        if re.fullmatch(r"(mute|mute (the )?(sound|volume|audio|laptop|computer|speakers?|it))", t):
            return system.set_volume(mute=True)
        if re.fullmatch(r"unmute( (the )?(sound|volume|audio|laptop|computer|speakers?|it))?", t):
            return system.set_volume(mute=False)
        if re.fullmatch(r"(max(imum)?|full) volume|volume (to )?(max(imum)?|full)|turn (it|the volume) all the way up", t):
            return system.set_volume(level=100)
        if m := re.fullmatch(r"(?:set |change |put |turn )?(?:the )?(?:volume|sound)(?: level)? (?:to |at )?(\d+)(?: percent)?", t):
            return system.set_volume(level=int(m.group(1)))
        if m := re.fullmatch(r"(?:turn |crank |bring )?(?:the )?(?:volume|sound|it|music) (up|down)(?: (?:by|to) (\d+)(?: percent)?)?"
                             r"|(?:turn |crank )(?:the )?(?:volume|sound|it) (up|down)(?: a (?:bit|little))?", t):
            direction = m.group(1) or m.group(3)
            amount = int(m.group(2) or 10)
            return system.set_volume(change=amount if direction == "up" else -amount)
        if re.fullmatch(r"(louder|(a (bit|little) )?louder|increase (the )?volume|raise (the )?volume|volume up|turn it up a (bit|little))", t):
            return system.set_volume(change=10)
        if re.fullmatch(r"(quieter|softer|(a (bit|little) )?(quieter|softer)|decrease (the )?volume|lower (the )?volume|volume down|reduce (the )?volume)", t):
            return system.set_volume(change=-10)

        # --- study/break lighting routines & study-room tube light (0-cloud) --
        light_res = lighting.execute_study_or_light_command(getattr(self, "_raw", t) or t)
        if light_res is not None:
            return light_res

        # --- brightness -----------------------------------------------
        if m := re.fullmatch(r"(?:set |change |put |turn )?(?:the )?(?:screen )?brightness (?:to |at )?(\d+)(?: percent)?(?: on " + SCREEN_REF + ")?", t):
            return system.set_brightness(level=int(m.group(1)), screen=self._screen(m))
        if m := re.fullmatch(r"(?:turn |make )?(?:the )?(?:screen |brightness )?(up|down|brighter|dimmer|darker)(?: the)?(?: brightness)?(?: by (\d+)(?: percent)?)?", t):
            if "bright" in t or m.group(1) in ("brighter", "dimmer", "darker"):
                up = m.group(1) in ("up", "brighter")
                amt = int(m.group(2) or 20)
                return system.set_brightness(change=amt if up else -amt)
        if re.fullmatch(r"(brightness (up|down)|(increase|raise|decrease|lower|reduce) (the )?brightness|(make )?(the )?screen (brighter|dimmer|darker))", t):
            up = any(w in t for w in ("up", "increase", "raise", "brighter"))
            return system.set_brightness(change=20 if up else -20)

        # --- power ----------------------------------------------------
        if re.fullmatch(r"lock( (the |my )?(computer|laptop|pc|screen|device|system))?", t):
            return system.lock_computer()
        if re.fullmatch(r"(turn|switch) off (the )?(screen|display|monitor)s?", t):
            return system.turn_off_screen()
        if re.fullmatch(r"(cancel|abort|stop) (the )?(shutdown|restart|reboot)", t):
            return system.cancel_shutdown()
        if re.fullmatch(r"(go to sleep|sleep|put (the |my )?(computer|laptop|pc) to sleep|sleep mode)", t):
            return self._confirm("Should I put the laptop to sleep?",
                                 lambda: system.power_action("sleep", confirmed=True))
        if re.fullmatch(r"(shut ?down|shut (it )?down|shut down (the |my )?(computer|laptop|pc)|power off|"
                        r"turn off (the |my )?(computer|laptop|pc))", t):
            return self._confirm("Are you sure you want me to shut down?",
                                 lambda: system.power_action("shutdown", confirmed=True))
        if re.fullmatch(r"(restart|reboot)( (the |my )?(computer|laptop|pc))?", t):
            return self._confirm("Restart the laptop now?",
                                 lambda: system.power_action("restart", confirmed=True))

        # --- screenshots ----------------------------------------------
        if m := re.fullmatch(r"(?:take|grab|capture|make) (?:a )?screen ?shot(?: of (?:the )?" + SCREEN_REF + r")?|screen ?shot", t):
            n = self._screen(m)
            screens.take_screenshot(n)
            return f"Screenshot of screen {n} saved." if n else "Screenshot saved to your Pictures folder."

        # --- screens --------------------------------------------------
        if re.fullmatch(r"how many (screens|monitors|displays).*|(list|what are) (my |the )?(screens|monitors|displays)", t):
            info = screens.list_screens()
            n = info["count"]
            detail = info["summary"].replace("x", " by ")
            return f"You have {n} screen{'s' if n != 1 else ''}." + (f" {detail}." if detail else "")
        if re.fullmatch(r"(identify|show|number|label) (the |my )?(screens|monitors|displays)( numbers)?|which (screen|monitor) is which|"
                        r"show (me )?(the )?(screen|monitor) numbers", t):
            return screens.identify_screens()
        if m := re.fullmatch(r"(?:go to|switch to|jump to) " + SCREEN_REF, t):
            return screens.move_mouse_to_screen(self._screen(m))
        if m := re.fullmatch(r"(?:move|put|send|throw|shift|drag|take) (?P<what>.+?) (?:to|onto|on|over to|into) (?:the )?" + SCREEN_REF, t):
            n = self._screen(m)
            if n is None:
                return None
            what = re.sub(r"^(the|my) ", "", m.group("what")).removesuffix(" window").strip()
            return screens.move_window_to_screen(n, "this" if what in THIS else what)
        if m := re.fullmatch(r"(?:snap|put|move) (?P<what>.+?) (?:to )?(?:the )?(?P<pos>left|right|top|bottom)(?: half| side)?"
                             r"(?: of (?:the )?" + SCREEN_REF + ")?", t):
            what = re.sub(r"^(the|my) ", "", m.group("what")).removesuffix(" window").strip()
            return screens.snap_window(m.group("pos"), "this" if what in THIS else what, self._screen(m))
        if re.fullmatch(r"(minimi[sz]e (all|everything|all windows)|show (me )?(the )?desktop|clear (the |my )?screen)", t):
            return apps.minimize_all_windows()
        if m := re.fullmatch(r"(maximi[sz]e|minimi[sz]e|restore|full ?screen) (?P<what>.+?)(?: window)?", t):
            act = m.group(1).replace("ise", "ize").replace("fullscreen", "maximize").replace("full screen", "maximize")
            what = re.sub(r"^(the|my) ", "", m.group("what")).strip()
            return apps.window_action("this" if what in THIS else what, act)

        # --- timers / alarms / reminders -------------------------------
        if m := re.fullmatch(r"(?:set |start )?(?:a |an )?(?:timer|countdown) (?:for |of )?(?P<dur>.+?)(?: (?:called|named|for) (?P<label>[a-z ]+))?"
                             r"|(?:set |start )?(?:a |an )?(?P<dur2>.+?) timer(?: (?:for|called) (?P<label2>.+))?", t):
            secs = parse_duration(m.group("dur") or m.group("dur2") or "")
            if secs:
                return productivity.set_timer(seconds=secs, label=(m.group("label") or m.group("label2") or "").strip())
        if re.fullmatch(r"(how much time is left|how long is left|time left|how long left|check (the |my )?timers?)( on (the |my )?timer)?", t):
            items = [i for i in productivity.SCHED.upcoming() if i["kind"] == "timer"]
            if not items:
                return "You don't have any timers running."
            return " ".join(productivity._describe(i).capitalize() + "." for i in items[:3])
        if m := re.fullmatch(r"(?:cancel|stop|delete|remove|clear) (?:the |my |all )?(?:(?:all )?(?:my )?)?(timers?|alarms?|reminders?)", t):
            return productivity.cancel_timer_or_reminder(m.group(1))
        if m := re.fullmatch(r"(?:set (?:an |the |my )?alarm|wake me(?: up)?) (?:for |at )?(?P<t>.+?)", t):
            tt = m.group("t")
            hm = parse_clock(tt)
            if hm:
                amb = not re.search(r"\b(am|pm|a m|p m|morning|evening|afternoon|night|tonight)\b", tt) and hm[0] < 12
                if "wake" in t and amb:
                    amb = False  # "wake me up at 7" means 7 am
                when = next_time(*hm, tomorrow="tomorrow" in tt, ambiguous_12h=amb)
                it = productivity.SCHED.add("alarm", when.timestamp(), "")
                return f"Alarm set for {say_time(when)}" + (" tomorrow." if when.date() != dt.date.today() else ".")
        if m := (re.fullmatch(r"remind me (?:to )?(?P<what>.+?) in (?P<dur>.+)", t)
                 or re.fullmatch(r"remind me in (?P<dur>.+?) (?:to |about )(?P<what>.+)", t)):
            secs = parse_duration(m.group("dur"))
            if secs:
                productivity.SCHED.add("reminder", time.time() + secs, m.group("what"))
                return f"Okay, in {say_duration(secs)} I'll remind you to {you(m.group('what'))}."
        if m := (re.fullmatch(r"remind me (?:to )?(?P<what>.+?) at (?P<t>[\d: ]+(?:am|pm|a m|p m)?|noon|midnight)(?P<tom> tomorrow)?", t)
                 or re.fullmatch(r"remind me at (?P<t>[\d: ]+(?:am|pm|a m|p m)?|noon|midnight)(?P<tom> tomorrow)? (?:to |about )(?P<what>.+)", t)):
            hm = parse_clock(m.group("t"))
            if hm:
                amb = not re.search(r"(am|pm|a m|p m)", m.group("t")) and hm[0] < 12
                when = next_time(*hm, tomorrow=bool(m.group("tom")), ambiguous_12h=amb)
                productivity.SCHED.add("reminder", when.timestamp(), m.group("what"))
                day = "" if when.date() == dt.date.today() else " tomorrow"
                return f"Okay, I'll remind you to {you(m.group('what'))} at {say_time(when)}{day}."

        # --- weather --------------------------------------------------
        if m := re.fullmatch(r"(?:what's|what is|how's|how is|tell me)?\s?(?:the )?weather(?: like)?(?: forecast)?"
                             r"(?: (?P<when>today|tomorrow|now|right now|outside))?(?: (?:in|for|at) (?P<city>[a-z .'-]+?))?"
                             r"(?: (?P<when2>today|tomorrow))?|weather", t):
            when = (m.group("when") or m.group("when2") or "") if m.lastindex else ""
            city = m.group("city") if m.lastindex else None
            try:
                w = web.weather_data(city, 2)
            except RuntimeError as e:
                return str(e)
            except Exception:
                return "I can't reach the weather service right now."
            return web.weather_sentence(w, 1 if when == "tomorrow" else 0)

        # --- status, briefing, routines, DND --------------------------
        if re.fullmatch(r"(what's |what is |how's |how is |check )?(my |the )?battery( level| status| percentage| life)?|how much battery.*|am i charging", t):
            return system.get_battery()
        if m := re.fullmatch(r"(?:turn on|enable|activate|start) (?:do not disturb|dnd)|do not disturb on", t):
            if J and hasattr(J, "set_dnd"):
                J.set_dnd(True)
            return "Do Not Disturb enabled."
        if m := re.fullmatch(r"(?:turn off|disable|stop) (?:do not disturb|dnd)|do not disturb off", t):
            if J and hasattr(J, "set_dnd"):
                J.set_dnd(False)
            return "Do Not Disturb disabled."
        if re.fullmatch(r"(?:start |enable |run |activate )?study mode(?: routine)?", t):
            return routines.run_routine("study mode")
        if re.fullmatch(r"(?:good ?night(?: routine)?|run good ?night(?: routine)?)", t):
            return routines.run_routine("good night")
        if m := re.fullmatch(r"(?:run|start|activate) (?:the )?(?P<rname>[a-z0-9 _-]+?) routine", t):
            return routines.run_routine(m.group("rname"))
        if re.fullmatch(r"(good morning|morning|(daily |morning )?briefing|brief me|my briefing|what's my briefing|"
                        r"give me (my |the |a )?(daily |morning )?briefing|what did i miss)", t):
            return briefing.build_briefing()

        # --- lists ----------------------------------------------------
        if m := re.fullmatch(r"(?:add|put) (?P<items>.+?) (?:to|on|onto) (?:my |the )?(?P<list>[a-z -]+?) list", t):
            items = [i.strip() for i in re.split(r",| and ", m.group("items")) if i.strip()]
            return productivity.add_to_list(items, m.group("list"))
        if m := re.fullmatch(r"(?:remove|delete|take|tick off|cross off) (?P<items>.+?) (?:from|off) (?:my |the )?(?P<list>[a-z -]+?) list", t):
            items = [i.strip() for i in re.split(r",| and ", m.group("items")) if i.strip()]
            return productivity.remove_from_list(items, m.group("list"))
        if m := re.fullmatch(r"(?:what's|what is|whats) on (?:my |the )?(?P<list>[a-z -]+?) list|(?:read|show me|check) (?:my |the )?(?P<list2>[a-z -]+?) list", t):
            return productivity.read_list(m.group("list") or m.group("list2"))

        # --- contextual app / task recall -----------------------------
        if re.fullmatch(r"(?:close|quit) (?:this|the current|active)(?: window| app)? and (?:open|switch to|go back to|reopen) (?:the )?(?:previous|last)(?: one| 1| app| application| window)?", t):
            return screen_agent.switch_to_previous_app(close_current=True)
        if re.fullmatch(r"(?:open|launch|switch back to|switch to|go back to|reopen) (?:the )?(?:app|application|program|window) (?:i was using |we used )?(?:earlier|before|last)|"
                        r"(?:switch back to|go back to|open) (?:the )?(?:previous|last) (?:app|application|window)", t):
            prev = memory_store.STORE.last_app()
            if prev and prev.get("name"):
                return apps.open_app(prev["name"])
            return None
        if re.fullmatch(r"(?:continue|resume) (?:what we were doing|that task|the task|my task|last task)", t):
            task = memory_store.STORE.last_incomplete_task()
            if task and task.get("goal"):
                return None  # Let Brain resume with the injected ongoing_task context

        # --- YouTube / browser search & lightweight contextual screen execution --
        if m := re.fullmatch(r"(?:search (?:for )?(?P<q>.+?) on youtube|search youtube for (?P<q2>.+)|youtube (?:pe|par|mein|me) (?P<q3>.+?) search(?: karo)?)", t):
            from urllib.parse import quote_plus
            q = (m.group("q") or m.group("q2") or m.group("q3") or "").strip()
            if re.search(r"\band (?:then )?(?:play|open|click|select)\b",q):return None
            apps.open_url(f"https://www.youtube.com/results?search_query={quote_plus(q)}")
            context_engine.CTX.record_action("open_url", f"Searched YouTube for {q}", target_app="youtube", success=True)
            context_engine.CTX.last_search = {"service": "youtube", "query": q, "ts": time.time()}
            screen_context.AWARENESS.invalidate()
            return f"Opened YouTube search results for {q}."

        # Confident deterministic execution for referential commands when a live window & visible results exist
        raw_text = getattr(self, "_raw", t)
        if re.fullmatch(
            r"(?:play|open|select|choose|click|kholo|chalao) (?:the )?(?:1st|first|2nd|second|3rd|third|4th|fourth|5th|fifth|last|top|"
            r"pehla|pahla|dusra|doosra|teesra|tisra|chautha)(?: (?:one|1|result|video|lecture|folder|file|item|link|option|wala|wali))?|"
            r"(?:open|play|click|kholo) (?:the )?one (?:below|under|above) (?:it|that|this)",
            t,
        ):
            from .. import runtime
            core=getattr(getattr(getattr(runtime,"J",None),"brain",None),"cortex",None)
            if core and (core.security.is_emergency_stopped() or not core.security.has_permission("desktop_automation") or not core.security.has_permission("screen_inspection")):
                return "Check screen and automation permissions in Cortex Privacy."
            fg = screen_context.winapi.foreground_window()
            if fg and getattr(fg, "hwnd", 0) and not screen_context.winapi.is_jarvis_window(fg) and not screen_context.winapi.is_shell_window(fg):
                # Only execute deterministically if live UIA observation has a clear match; otherwise return None so Brain + Vision can assist
                try:
                    snap = screen_context.AWARENESS.observe(force=True, max_age_s=0.0)
                    if snap and snap.organic_items:
                        res_ref = screen_context.AWARENESS.resolve_reference(raw_text, snap)
                        if res_ref.get("ok") or res_ref.get("organic_count", 0) >= 1:
                            act_out = screen_agent.act_on_screen_reference(raw_text)
                            return act_out
                except Exception:
                    pass
            return None

        # --- music ----------------------------------------------------
        if m := re.fullmatch(r"play (?P<q>.+?)(?: (?:on|from|in) (?P<svc>apple ?music|youtube|spotify|bilibili|my computer|my music|local))?", t):
            if not getattr(self, "_in_compound", False) and compound.is_compound_command(getattr(self, "_raw", t)):
                return None
            q = m.group("q")
            explicit_svc = (m.group("svc") or "").strip()
            if any(w in q for w in ("yesterday", "listened to earlier", "played earlier", "played last")):
                hist = memory_store.STORE.find_music(q)
                if hist and (hist.get("title") or hist.get("query")):
                    target_q = f"{hist['title']} {hist['artist']}".strip() if hist.get("artist") else (hist.get("title") or hist.get("query"))
                    return media.play_music(target_q, explicit_svc or hist.get("service") or "")
            # CRITICAL FIX: Never hijack referential / ordinal / on-screen requests ("play the second one",
            # "play the video by Physics Wallah", "play the next result") into Apple Music!
            if not explicit_svc:
                raw_text = getattr(self, "_raw", t)
                if context_engine.CTX.is_referential_command(raw_text) or re.search(
                    r"\b(1st|first|2nd|second|3rd|third|4th|fourth|5th|fifth|1|2|3|4|5|one|result|video|lecture|link|folder|file|item|option|below|above|previous|last|earlier|before|again|that|this|it|same|another)\b",
                    q,
                ):
                    return None
                route = context_engine.CTX.resolve_app_route(raw_text)
                if route.is_referential and route.target_app in ("youtube", "explorer", "chrome", "edge", "brave", "firefox"):
                    return None
            svc = explicit_svc.replace("applemusic", "apple music").replace("my computer", "local").replace("my music", "local")
            if q in ("music", "some music", "something", "anything", "a song", "some songs", "my music"):
                q = ""
                if "my music" in t:
                    svc = "local"
            res = media.play_music(q, svc)
            try:
                tgt_svc = svc or getattr(getattr(getattr(J, "settings", None), "user", None), "music_service", "") or runtime.settings().user.music_service or "apple music"
                self._last_music_svc = tgt_svc
                context_engine.CTX.record_action("play_music", str(res)[:100], target_app=tgt_svc, success=not compound.is_failure_reply(res))
            except Exception:
                pass
            return res

        # --- HUD & phone ----------------------------------------------
        if m := re.fullmatch(r"(hide|close|show|open) (the )?(hud|heads up display|interface)", t):
            if J:
                J.hud_visible(m.group(1) in ("show", "open"))
            return "HUD on." if m.group(1) in ("show", "open") else "HUD hidden."
        if re.fullmatch(r"((link|connect|pair) (my |a |the )?phone|show (the )?(qr|qr code|phone link|pairing code)|phone link)", t):
            if J:
                J.show_pairing()
            return "Scan the QR code on the HUD with your phone's camera to link it."

        # --- keyboard & mouse -----------------------------------------
        if m := re.fullmatch(r"scroll (up|down|left|right)( a lot| more| a bit)?", t):
            amt = {" a lot": 15, " more": 10, " a bit": 3}.get(m.group(2) or "", 6)
            return system.scroll(m.group(1), amt)
        if m := re.fullmatch(r"(left |right |double )?click( it| that| here)?", t):
            b = (m.group(1) or "left ").strip()
            return system.mouse_click("left" if b == "double" else b, double=b == "double")
        if m := re.fullmatch(r"press (?:the )?(?P<k>[a-z0-9 +]+?)(?: key| button| keys)?", t):
            keys = re.sub(r"\s*(\+|plus|and)\s*", "+", m.group("k").replace("control", "ctrl").replace("windows", "win")
                          .replace("escape", "esc").replace("page up", "pageup").replace("page down", "pagedown"))
            keys = "+".join(k for k in re.split(r"[+ ]", keys) if k)
            try:
                return system.press_keys(keys)
            except ValueError:
                return None
        if re.fullmatch(r"(copy|copy that|copy this)", t):
            return system.press_keys("ctrl+c")
        if re.fullmatch(r"(paste|paste it|paste that)", t):
            return system.press_keys("ctrl+v")
        if re.fullmatch(r"(undo|undo that)", t):
            return system.press_keys("ctrl+z")
        if re.fullmatch(r"(select all)", t):
            return system.press_keys("ctrl+a")
        if re.fullmatch(r"(save|save it|save this|save the file)", t):
            return system.press_keys("ctrl+s")
        if re.fullmatch(r"(new tab|open (a )?new tab)", t):
            return system.press_keys("ctrl+t")
        if re.fullmatch(r"(close (the |this )?tab)", t):
            return system.press_keys("ctrl+w")
        if re.fullmatch(r"(refresh|reload)( (the |this )?page)?", t):
            return system.press_keys("f5")
        if re.fullmatch(r"(switch (windows|apps)|alt tab)", t):
            return system.press_keys("alt+tab")

        # --- open / close / switch ------------------------------------
        if m := re.fullmatch(r"(?:open|launch|start|run|fire up|bring up|load) (?:up )?(?P<what>.+?)(?: (?:on|in|to) (?:the )?" + SCREEN_REF + ")?", t):
            what = m.group("what")
            raw_text = getattr(self, "_raw", t)
            if context_engine.CTX.is_referential_command(raw_text) or re.search(
                r"\b(and|then|file|document|called|named|that|this|which|last|recent|latest|1st|first|2nd|second|3rd|third|4th|fourth|one|result|video|folder|link|item|option|below|above|previous|by)\b",
                what,
            ):
                return None  # multi-step or visual/screen reference: let Brain + ScreenAwareness handle it
            n = self._screen(m)
            res = apps.open_app(what, n)
            if res.startswith("NOT_FOUND"):
                return None
            c=getattr(getattr(self.j,"brain",None),"cortex",None)
            if c is None or c.security.has_permission("screen_inspection"):
                context_engine.CTX.observe_foreground()
            context_engine.CTX.record_action("open_app", res[:100], target_app=what, success=True)
            return res
        if m := re.fullmatch(r"(?:close|quit|exit|kill|terminate) (?P<what>.+)", t):
            what = re.sub(r"^(the|my) ", "", m.group("what")).removesuffix(" window").removesuffix(" app").strip()
            if re.search(r"\b(and|then)\b", what):
                return None
            if what in THIS or what in ("window",):
                return apps.close_app("this")
            res = apps.close_app(what)
            return None if res.startswith("I couldn't find") else res
        if m := re.fullmatch(r"(?:switch back to|go back to|switch to|go to|show me|focus( on)?|bring up) (?P<what>.+)", t):
            wins = apps.find_windows(m.group("what"))
            if wins:
                res = apps.window_action(m.group("what"), "focus")
                c = getattr(getattr(self.j, "brain", None), "cortex", None)
                if c is None or c.security.has_permission("screen_inspection"):
                    context_engine.CTX.observe_foreground()
                return res
            return None

        # --- small talk -----------------------------------------------
        if re.fullmatch(r"(thanks|thank you|cheers|thank you very much|thanks a lot|nice|great job|good job|well done)", t):
            return random.choice(["Anytime.", "You're welcome.", "Happy to help.", "Always a pleasure."])
        return None

    # ------------------------------------------------------------------
    # Side-effect-free local eligibility + sequential verified execution
    # ------------------------------------------------------------------
    def can_handle_local_clause(self, raw_clause: str) -> bool:
        """Return True only when a clause is an unambiguous deterministic local command."""
        ct = normalize(raw_clause)
        if not ct:
            return False
        if compound.is_now_playing_query(ct):
            return True
        if re.fullmatch(r"(what('s| is) the time|what time is it|time|tell me the time|current time|what's the time now|the time)", ct):
            return True
        if re.fullmatch(r"(what('s| is) (the |today's )?date|what day is (it|today)|what's today|today's date|what is today|date)", ct):
            return True
        if re.fullmatch(r"(what's |what is |how's |how is |check )?(my |the )?battery( level| status| percentage| life)?|how much battery.*|am i charging", ct):
            return True
        if re.fullmatch(r"(?:what's|what is|how's|how is|tell me)?\s?(?:the )?weather(?: like)?(?: forecast)?(?: (?:today|tomorrow|now|right now|outside))?(?: (?:in|for|at) [a-z .'-]+?)?(?: (?:today|tomorrow))?|weather", ct):
            return True
        if re.fullmatch(r"(pause (the )?video|resume (the )?video|(?:video|playback|music) (?:roko|chalao)|pause|pause (the )?(music|song|it|playback|this)|resume|resume (the )?(music|song|playback)|play|unpause|continue playing|stop (the )?(music|song|video|playback)|(?:(?:play |skip to )?(?:the )?next|(?:play )?(?:the )?previous|skip) (?:song|track)|skip|previous)", ct):
            return True
        if re.fullmatch(
            r"(?:mute|unmute)(?: (?:the )?(?:sound|volume|audio|laptop|computer|speakers?|it))?|"
            r"(?:max(?:imum)?|full) volume|volume (?:to )?(?:max(?:imum)?|full)|"
            r"(?:set |change |put |turn )?(?:the )?(?:volume|sound)(?: level)? (?:to |at )?\d+(?: percent)?|"
            r"(?:turn |crank |bring )?(?:the )?(?:volume|sound|it|music) (?:up|down)(?: (?:by|to) \d+(?: percent)?)?(?: a (?:bit|little))?|"
            r"(?:louder|quieter|softer|(?:a (?:bit|little) )?(?:louder|quieter|softer)|(?:increase|raise|decrease|lower|reduce) (?:the )?volume|volume (?:up|down))",
            ct,
        ):
            return True
        if lighting.is_study_or_light_command(raw_clause):
            return True
        if re.fullmatch(
            r"(?:set |change |put |turn )?(?:the )?(?:screen )?brightness (?:to |at )?\d+(?: percent)?|"
            r"(?:brightness (?:up|down)|(?:increase|raise|decrease|lower|reduce) (?:the )?brightness|(?:make )?(?:the )?screen (?:brighter|dimmer|darker))",
            ct,
        ):
            return True
        if re.fullmatch(r"(?:turn on|enable|activate|start|turn off|disable|stop) (?:do not disturb|dnd)|do not disturb (?:on|off)", ct):
            return True
        if m := re.fullmatch(r"(?:set |start )?(?:a |an )?(?:timer|countdown) (?:for |of )?(?P<dur>.+?)(?: (?:called|named|for) [a-z ]+)?|(?:set |start )?(?:a |an )?(?P<dur2>.+?) timer(?: (?:for|called) .+)?", ct):
            if parse_duration(m.group("dur") or m.group("dur2") or ""):
                return True
        if re.fullmatch(r"(?:how much time is left|how long is left|time left|how long left|check (?:the |my )?timers?)(?: on (?:the |my )?timer)?|(?:cancel|stop|delete|remove|clear) (?:the |my |all )?(?:(?:all )?(?:my )?)?(?:timers?|alarms?|reminders?)", ct):
            return True
        if re.fullmatch(r"(?:set (?:an |the |my )?alarm|wake me(?: up)?) (?:for |at )?(?:[\d: ]+(?:am|pm|a m|p m)?(?:\s+tomorrow)?)|remind me (?:to .+? in .+|in .+? (?:to|about) .+)", ct):
            return True
        if re.fullmatch(r"(?:add|put|remove|delete|take|tick off|cross off) .+? (?:to|on|onto|from|off) (?:my |the )?[a-z -]+? list|(?:what's|what is|whats|read|show me|check) (?:on )?(?:my |the )?[a-z -]+? list", ct):
            return True
        if re.fullmatch(r"(?:take|grab|capture|make) (?:a )?screen ?shot|screen ?shot|(?:minimi[sz]e (?:all|everything|all windows)|show (?:me )?(?:the )?desktop|clear (?:the |my )?screen)", ct):
            return True
        if re.fullmatch(r"(?:hide|close|show|open) (?:the )?(?:hud|heads up display|interface)", ct):
            return True
        if re.fullmatch(r"(?:search (?:for )?.+? on youtube|search youtube for .+|youtube (?:pe|par|mein|me) .+? search(?: karo)?)", ct):
            return not bool(re.search(r"\band (?:then )?(?:play|open|click|select)\b", ct))
        if m := re.fullmatch(r"(?:open|launch|start|run|fire up|bring up|load) (?:up )?(?P<what>.+?)(?: (?:on|in|to) (?:the )?" + SCREEN_REF + ")?", ct):
            what = (m.group("what") or "").strip()
            if context_engine.CTX.is_referential_command(raw_clause) or re.search(
                r"\b(and|then|file|document|called|named|that|this|which|last|recent|latest|1st|first|2nd|second|3rd|third|4th|fourth|one|result|video|folder|link|item|option|below|above|previous|by)\b",
                what,
            ):
                return False
            if what in apps.COMMANDS or what in apps.ALIASES or what in apps.SITES:
                return True
            try:
                found, score = apps.find_app(what)
                return bool(found and score >= 0.72)
            except Exception:
                return False
        if m := re.fullmatch(r"play (?P<q>.+?)(?: (?:on|from|in) (?P<svc>apple ?music|youtube|spotify|bilibili|my computer|my music|local))?", ct):
            q = (m.group("q") or "").strip()
            explicit_svc = (m.group("svc") or "").strip()
            if not explicit_svc and (
                context_engine.CTX.is_referential_command(raw_clause)
                or re.search(
                    r"\b(1st|first|2nd|second|3rd|third|4th|fourth|5th|fifth|1|2|3|4|5|one|result|video|lecture|link|folder|file|item|option|below|above|previous|last|earlier|before|again|that|this|it|same|another)\b",
                    q,
                )
            ):
                return False
            return True
        if re.fullmatch(r"(?:close|quit|exit|kill|terminate) (?P<what>.+)", ct):
            return not bool(re.search(r"\b(?:and|then)\b", ct))
        return False

    def _execute_compound(self, clauses: list[str]) -> str | None:
        cancel_ev = getattr(getattr(self.j, "brain", None), "cancel_event", None)
        results: list[str] = []
        started_music = False
        music_svc = ""
        self._in_compound = True
        self._compound_music_started = False
        self._compound_music_service = ""
        self._last_music_svc = ""
        try:
            for idx, cl in enumerate(clauses):
                if cancel_ev is not None and cancel_ev.is_set():
                    results.append("Cancelled.")
                    break
                ct = normalize(cl)
                self._raw = cl
                self._compound_music_started = started_music
                self._compound_music_service = music_svc
                res = self._route(ct)
                if res is None:
                    if idx == 0:
                        return None
                    results.append(f"Could not complete '{cl}'.")
                    break
                results.append(res)
                if ct.startswith("play "):
                    started_music = True
                    music_svc = self._last_music_svc or getattr(getattr(getattr(self.j, "settings", None), "user", None), "music_service", "") or "apple music"
                # Verify step succeeded unless next step explicitly performs playback verification
                next_is_np = (idx + 1 < len(clauses)) and compound.is_now_playing_query(clauses[idx + 1])
                clicked_play_unverified = "clicked play on " in res.lower() and "could not verify a new track" in res.lower()
                if compound.is_failure_reply(res) and not (next_is_np and clicked_play_unverified):
                    break
        finally:
            self._in_compound = False
            self._compound_music_started = False
            self._compound_music_service = ""
        return compound.merge_compound_replies(clauses[: len(results)], results)

