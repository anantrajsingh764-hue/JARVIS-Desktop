"""Internet: web search, reading pages, weather, news and location."""
from __future__ import annotations

import html
import logging
import re
import time
from urllib.parse import quote_plus, unquote

import requests

from .. import runtime
from .apps import open_url
from .registry import tool

log = logging.getLogger("tools.web")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/140.0.0.0 Safari/537.36")
http = requests.Session()
http.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})


def _clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def _search_ddgs(query: str, n: int) -> list[dict]:
    from ddgs import DDGS
    try:
        ddg = DDGS(timeout=6)
    except TypeError:
        ddg = DDGS()
    res = ddg.text(query, max_results=n)
    return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")} for r in res]


def _search_bing(query: str, n: int) -> list[dict]:
    r = http.get("https://www.bing.com/search", params={"q": query, "setlang": "en"}, timeout=8)
    r.raise_for_status()
    out = []
    for block in re.findall(r'<li class="b_algo"(.*?)</li>', r.text, re.S):
        m = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        snip = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        out.append({"title": _clean(m.group(2)), "url": html.unescape(m.group(1)),
                    "snippet": _clean(snip.group(1)) if snip else ""})
        if len(out) >= n:
            break
    return out


def _search_ddg_html(query: str, n: int) -> list[dict]:
    r = http.post("https://html.duckduckgo.com/html/", data={"q": query}, timeout=8)
    r.raise_for_status()
    out = []
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                         r.text, re.S):
        url = m.group(1)
        um = re.search(r"uddg=([^&]+)", url)
        out.append({"title": _clean(m.group(2)), "url": unquote(um.group(1)) if um else url,
                    "snippet": _clean(m.group(3))})
        if len(out) >= n:
            break
    return out


def search(query: str, n: int = 6) -> list[dict]:
    for engine in (_search_bing, _search_ddgs, _search_ddg_html):  # Bing first: fast, and works in China
        try:
            res = engine(query, n)
            if res:
                return res
        except Exception as e:
            log.debug("search %s failed: %s", engine.__name__, e)
    return []


@tool(core=True)
def web_search(query: str) -> dict | str:
    """Search the internet for current information (news, facts, prices, sports, people, how-to...).

    Args:
        query: what to search for
    """
    J = runtime.J
    if J is not None and runtime.settings().ai.google_search_grounding:
        try:
            ans = J.brain.grounded_answer(query)
            if ans:
                return {"answer": ans, "source": "Google Search"}
        except Exception as e:
            log.info("grounded search failed: %s", e)
    res = search(query)
    if not res:
        return "Web search failed (no internet or the search engines are blocked)."
    return {"results": res}


@tool()
def read_webpage(url: str) -> str:
    """Download a web page and return its main text (to read articles, docs, recipes...).

    Args:
        url: the page address
    """
    r = http.get(url, timeout=12)
    r.raise_for_status()
    text = r.text
    text = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav)[^>]*>.*?</\1>", " ", text)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", r.text)
    body = _clean(text)
    return (f"TITLE: {_clean(title.group(1))}\n" if title else "") + body[:5500]


@tool()
def search_in_browser(query: str, site: str = "") -> str:
    """Open a search results page in the browser (when the user wants to SEE results).

    Args:
        query: search words
        site: optional: google, bing, youtube, bilibili, github, amazon, wikipedia
    """
    urls = {
        "google": "https://www.google.com/search?q={}", "bing": "https://www.bing.com/search?q={}",
        "youtube": "https://www.youtube.com/results?search_query={}",
        "bilibili": "https://search.bilibili.com/all?keyword={}",
        "github": "https://github.com/search?q={}", "amazon": "https://www.amazon.com/s?k={}",
        "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    }
    tmpl = urls.get(site.lower().strip(), urls["google"] if not site else urls["bing"])
    open_url(tmpl.format(quote_plus(query)))
    return f"Searching {site or 'the web'} for {query}."

# ---------------------------------------------------------------------------
# Location & weather
# ---------------------------------------------------------------------------

_loc_cache: dict = {}

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
       81: "showers", 82: "heavy showers", 85: "snow showers", 86: "heavy snow showers",
       95: "thunderstorms", 96: "thunderstorms with hail", 99: "severe thunderstorms with hail"}


def geocode(city: str) -> dict | None:
    key = city.lower().strip()
    if key in _loc_cache:
        return _loc_cache[key]
    name = city.split(",")[0].strip()
    r = http.get("https://geocoding-api.open-meteo.com/v1/search",
                 params={"name": name, "count": 5, "language": "en", "format": "json"}, timeout=8)
    res = (r.json() or {}).get("results") or []
    if not res:
        return None
    hint = city.split(",")[1].strip().lower() if "," in city else ""
    best = next((x for x in res if hint and hint in (x.get("country", "") + x.get("admin1", "")).lower()), res[0])
    loc = {"city": best["name"], "country": best.get("country", ""), "lat": best["latitude"], "lon": best["longitude"]}
    _loc_cache[key] = loc
    return loc


def my_location() -> dict | None:
    city = runtime.settings().user.city
    if city:
        try:
            return geocode(city)
        except Exception as e:
            log.debug("geocode failed: %s", e)
    if "_ip" in _loc_cache and time.time() - _loc_cache["_ip"][0] < 3600:
        return _loc_cache["_ip"][1]
    for url, f in (("https://ipapi.co/json/", lambda d: (d["city"], d.get("country_name", ""), d["latitude"], d["longitude"])),
                   ("http://ip-api.com/json/", lambda d: (d["city"], d.get("country", ""), d["lat"], d["lon"]))):
        try:
            d = http.get(url, timeout=5).json()
            c, country, lat, lon = f(d)
            loc = {"city": c, "country": country, "lat": lat, "lon": lon}
            _loc_cache["_ip"] = (time.time(), loc)
            return loc
        except Exception:
            continue
    return None


def weather_data(city: str | None = None, days: int = 3) -> dict:
    loc = geocode(city) if city else my_location()
    if not loc:
        raise RuntimeError(f"I couldn't find the location {city or '(set your city in settings.toml)'}.")
    imperial = runtime.settings().user.units == "imperial"
    params = {
        "latitude": loc["lat"], "longitude": loc["lon"], "timezone": "auto", "forecast_days": max(1, min(days, 7)),
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
    }
    if imperial:
        params.update(temperature_unit="fahrenheit", wind_speed_unit="mph")
    d = http.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=8).json()
    cur = d["current"]
    daily = d["daily"]
    out = {
        "location": f"{loc['city']}, {loc['country']}".strip(", "),
        "units": "F" if imperial else "C",
        "now": {"temp": round(cur["temperature_2m"]), "feels_like": round(cur["apparent_temperature"]),
                "humidity": cur["relative_humidity_2m"], "wind": round(cur["wind_speed_10m"]),
                "sky": WMO.get(cur["weather_code"], "unknown")},
        "days": [],
    }
    for i, day in enumerate(daily["time"]):
        out["days"].append({"date": day, "sky": WMO.get(daily["weather_code"][i], ""),
                            "high": round(daily["temperature_2m_max"][i]), "low": round(daily["temperature_2m_min"][i]),
                            "rain_chance": daily["precipitation_probability_max"][i],
                            "sunrise": daily["sunrise"][i][-5:], "sunset": daily["sunset"][i][-5:]})
    return out


def weather_sentence(w: dict, day: int = 0) -> str:
    u = "degrees"
    if day == 0:
        n, t = w["now"], w["days"][0]
        city = w["location"].split(",")[0]
        feels = "" if abs(n["feels_like"] - n["temp"]) < 3 else ", feels like %s" % n["feels_like"]
        s = (f"In {city} it's {n['temp']} {u} and {n['sky']}{feels}. "
             f"Today's high is {t['high']}, low {t['low']}")
    else:
        t = w["days"][min(day, len(w["days"]) - 1)]
        city = w["location"].split(",")[0]
        s = f"Tomorrow in {city}: {t['sky']}, high of {t['high']}, low of {t['low']}"
    rc = t.get("rain_chance")
    if rc is not None and rc >= 20:
        s += f", with a {rc} percent chance of rain"
    return s + "."


@tool(core=True)
def get_weather(city: str | None = None, days: int = 3) -> dict:
    """Current weather and forecast. Omit city for the user's own location.

    Args:
        city: city name, optionally with country, e.g. "Lagos, Nigeria"
        days: forecast days (1-7)
    """
    return weather_data(city, days)

# ---------------------------------------------------------------------------
# News
# ---------------------------------------------------------------------------

def parse_rss(text: str) -> list[dict]:
    """Tolerant RSS parser (some feeds add junk after the XML, which breaks strict parsers)."""
    out = []
    for block in re.findall(r"<item\b[^>]*>(.*?)</item>", text, re.S | re.I):
        def tag(name):
            m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, re.S | re.I)
            if not m:
                return ""
            v = m.group(1).strip()
            v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
            return v
        src = re.search(r"<(?:\w+:)?source\b[^>]*>(.*?)</(?:\w+:)?source>", block, re.S | re.I)
        out.append({"title": _clean(tag("title")), "source": _clean(src.group(1)) if src else "",
                    "summary": _clean(html.unescape(tag("description")))[:240], "link": _clean(tag("link"))})
    return out


def fetch_headlines(topic: str | None = None, count: int = 5) -> list[dict]:
    feeds = list(runtime.settings().news.feeds)
    if topic:
        feeds = [f"https://www.bing.com/news/search?q={quote_plus(topic)}&format=rss",
                 f"https://news.google.com/rss/search?q={quote_plus(topic)}&hl=en-US&gl=US&ceid=US:en"]
    items: list[dict] = []
    seen = set()
    for url in feeds:
        try:
            r = http.get(url, timeout=8)
            r.raise_for_status()
            for it in parse_rss(r.text):
                key = it["title"].lower()[:60]
                if not it["title"] or key in seen:
                    continue
                seen.add(key)
                items.append(it)
                if len(items) >= count:
                    return items
        except Exception as e:
            log.debug("news feed %s failed: %s", url, e)
    return items


@tool(core=True)
def get_news(topic: str | None = None, count: int = 5) -> list | str:
    """Latest news headlines, optionally about a topic.

    Args:
        topic: e.g. "technology", "Nigeria", "football", "AI" (omit for top stories)
        count: number of headlines
    """
    items = fetch_headlines(topic, count)
    return items or "I couldn't reach any news source right now."

