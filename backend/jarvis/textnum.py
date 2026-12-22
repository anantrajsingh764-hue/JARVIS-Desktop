"""Spoken numbers, durations and clock times ("seventy five", "half an hour", "7:30 pm")."""
from __future__ import annotations

import datetime as dt
import re

UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}


def words_to_int(s: str) -> int | None:
    s = s.lower().strip().replace("-", " ")
    if re.fullmatch(r"\d+", s):
        return int(s)
    total, cur, seen = 0, 0, False
    for w in s.split():
        if w in ("and",):
            continue
        if w in ("a", "an") and not seen:
            cur, seen = 1, True
        elif w in UNITS:
            cur += UNITS[w]
            seen = True
        elif w in TENS:
            cur += TENS[w]
            seen = True
        elif w == "hundred":
            cur = (cur or 1) * 100
            seen = True
        elif w == "thousand":
            total += (cur or 1) * 1000
            cur, seen = 0, True
        elif re.fullmatch(r"\d+", w):
            cur += int(w)
            seen = True
        else:
            return None
    return total + cur if seen else None


def digits(text: str) -> str:
    """'set volume to seventy five' -> 'set volume to 75';  'seven thirty' -> '7 30'."""
    out, nums, cur = [], [], None
    tokens = re.split(r"(\s+|-)", text)

    def flush():
        nonlocal cur
        if cur is not None:
            nums.append(str(cur))
            cur = None

    pending_sep = []
    result = []
    for tok in tokens:
        w = tok.lower()
        if w.strip() == "" or w == "-":
            pending_sep.append(tok)
            continue
        val_u, val_t = UNITS.get(w), TENS.get(w)
        if val_u is not None or val_t is not None or (w == "hundred" and cur is not None):
            if w == "hundred":
                cur = cur * 100 if cur < 100 else cur
                pending_sep = []
                continue
            v = val_u if val_u is not None else val_t
            if cur is None:
                if result and pending_sep:
                    result.extend(pending_sep)
                pending_sep = []
                cur = v
            elif val_u is not None and val_u < 10 and cur >= 20 and cur % 10 == 0:
                cur += v
                pending_sep = []
            elif cur >= 100 and cur % 100 == 0:
                cur += v
                pending_sep = []
            else:
                result.append(str(cur))
                result.extend(pending_sep or [" "])
                pending_sep = []
                cur = v
            continue
        if cur is not None:
            result.append(str(cur))
            cur = None
        result.extend(pending_sep)
        pending_sep = []
        result.append(tok)
    if cur is not None:
        result.append(str(cur))
    result.extend(pending_sep)
    return "".join(result)


UNIT_SECONDS = {"second": 1, "sec": 1, "s": 1, "minute": 60, "min": 60, "m": 60, "hour": 3600, "hr": 3600,
                "h": 3600, "day": 86400}


def parse_duration(text: str) -> int | None:
    """'5 minutes', 'an hour and a half', '1.5 hours', '2 hours 30 minutes', 'half an hour' -> seconds."""
    t = digits(text.lower()).replace("-", " ")
    total = 0.0
    found = False
    if re.search(r"\bhalf (an|a) hour\b", t):
        total += 1800
        found = True
        t = re.sub(r"\bhalf (an|a) hour\b", " ", t)
    if re.search(r"\bquarter (of )?(an|a) hour\b", t):
        total += 900
        found = True
        t = re.sub(r"\bquarter (of )?(an|a) hour\b", " ", t)
    t = re.sub(r"\ban?\b(?=\s+(second|sec|minute|min|hour|hr|day))", "1", t)
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|[smh])\b", t):
        u = unit.rstrip("s") if len(unit) > 1 else unit
        total += float(num) * UNIT_SECONDS.get(u, UNIT_SECONDS.get(unit, 60))
        found = True
    if re.search(r"\band a half\b", t):
        m = re.search(r"(\d+(?:\.\d+)?)\s*(hours?|minutes?)\s+and a half", t)
        if m:
            total += 0.5 * UNIT_SECONDS[m.group(2).rstrip("s")]
    if not found:
        return None
    return int(round(total))


def parse_clock(text: str) -> tuple[int, int] | None:
    """'7', '7:30 am', '19:45', '7 30 pm', 'noon', 'half past 6', 'quarter to 8' -> (hour, minute) 24h."""
    t = digits(text.lower()).replace(".", "").strip()
    t = re.sub(r"\b(o'?clock|oclock)\b", "", t).strip()
    if "noon" in t or "midday" in t:
        return (12, 0)
    if "midnight" in t:
        return (0, 0)
    m = re.search(r"half past (\d{1,2})", t)
    if m:
        h, mi = int(m.group(1)), 30
    else:
        m = re.search(r"quarter past (\d{1,2})", t)
        if m:
            h, mi = int(m.group(1)), 15
        else:
            m = re.search(r"quarter to (\d{1,2})", t)
            if m:
                h, mi = (int(m.group(1)) - 1) % 24, 45
            else:
                m = re.search(r"\b(\d{1,2})(?:[:\s](\d{2}))?\s*(a\s?m|p\s?m)?\b", t)
                if not m:
                    return None
                h, mi = int(m.group(1)), int(m.group(2) or 0)
    ampm = re.search(r"\b(a\s?m|p\s?m)\b|in the (morning|evening|afternoon)|at night|tonight", t)
    if ampm:
        g = ampm.group(0).replace(" ", "")
        if g.startswith("p") or "evening" in g or "afternoon" in g or "night" in g:
            if h < 12:
                h += 12
        elif (g.startswith("a") or "morning" in g) and h == 12:
            h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return (h, mi)


def next_time(h: int, m: int, now: dt.datetime | None = None, tomorrow: bool = False,
              ambiguous_12h: bool = False) -> dt.datetime:
    """Next occurrence of h:m. With ambiguous_12h (no am/pm said) picks the sooner of h and h+12."""
    now = now or dt.datetime.now()
    cands = [(h, m)]
    if ambiguous_12h and 1 <= h <= 11:
        cands.append((h + 12, m))
    best = None
    for hh, mm in cands:
        t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if tomorrow:
            t = t.replace(day=now.day) + dt.timedelta(days=1)
        elif t <= now:
            t += dt.timedelta(days=1)
        if best is None or t < best:
            best = t
    return best


def say_duration(seconds: int) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m != 1 else ''}")
    if s and not h:
        parts.append(f"{s} second{'s' if s != 1 else ''}")
    return " and ".join(parts) or "0 seconds"


def say_time(t: dt.datetime) -> str:
    s = t.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return s

