"""Daily briefing: greeting, weather, reminders, headlines, battery."""
from __future__ import annotations

import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor

from .. import runtime
from .registry import tool

log = logging.getLogger("tools.briefing")


def greeting(now: dt.datetime | None = None) -> str:
    h = (now or dt.datetime.now()).hour
    part = "Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 17 else "Good evening"
    name = runtime.settings().user.name
    return f"{part}{', ' + name if name else ''}."


def build_briefing() -> str:
    from .productivity import SCHED, _describe
    from .system import battery
    from .web import fetch_headlines, weather_data, weather_sentence
    now = dt.datetime.now()
    parts = [greeting(now), f"It's {now:%A}, {now.day} {now:%B}, {now.strftime('%I:%M %p').lstrip('0')}."]
    n = runtime.settings().news.headlines
    with ThreadPoolExecutor(2) as ex:
        fw = ex.submit(weather_data, None, 1)
        fn = ex.submit(fetch_headlines, None, n)
        try:
            parts.append(weather_sentence(fw.result(timeout=12)))
        except Exception as e:
            log.info("briefing weather failed: %s", e)
        try:
            news = fn.result(timeout=12)
        except Exception:
            news = []
    today = [i for i in SCHED.upcoming() if dt.datetime.fromtimestamp(i["due"]).date() == now.date()]
    if today:
        parts.append(f"You have {len(today)} thing{'s' if len(today) != 1 else ''} scheduled today: "
                     + "; ".join(_describe(i) for i in today[:4]) + ".")
    if news:
        parts.append("Top headlines: " + " ... ".join(h["title"].rstrip(".") for h in news[:n]) + ".")
    b = battery()
    if b and not b["plugged"] and b["percent"] < 50:
        parts.append(f"Battery is at {b['percent']} percent, you may want to plug in.")
    parts.append("That's your briefing.")
    return " ".join(parts)


@tool(core=True)
def daily_briefing() -> str:
    """The user's daily briefing: time, weather, today's reminders and top news. Read it out as-is."""
    return build_briefing()

