"""Resolve a combined search/open command using only organic videoRenderer rows.
No keyboard, pointer, eval, sponsored or arbitrary external links."""
import json,re,time
from urllib.parse import urlsplit,parse_qs

def video_ids(html):
    match=re.search(r"(?:var\s+)?ytInitialData\s*=\s*",html)
    if not match:return []
    root=json.JSONDecoder().raw_decode(html,match.end())[0]
    sections=root["contents"]["twoColumnSearchResultsRenderer"]["primaryContents"]["sectionListRenderer"]["contents"]
    ids=[]
    for section in sections:
        for item in section.get("itemSectionRenderer",{}).get("contents",[]):
            key=item.get("videoRenderer",{}).get("videoId","")
            if re.fullmatch(r"[-_a-zA-Z0-9]{11}",key) and key not in ids:ids.append(key)
    return ids

def matches(url,key):
    parts=urlsplit(url if "://" in url else "https://"+url)
    return parts.hostname in ("www.youtube.com","youtube.com","m.youtube.com") and parts.path=="/watch" and parse_qs(parts.query).get("v")==[key]

def search_open(query,idx,stage,cancelled):
    from ..tools import web,apps
    from .. import winapi,screen_context
    stage("Searching YouTube")
    try:
        r=web.http.get("https://www.youtube.com/results",params={"search_query":query},timeout=(3,7))
        r.raise_for_status()
        if urlsplit(r.url).hostname!="www.youtube.com":return "YouTube redirected the search. Please check the browser."
        ids=video_ids(r.text)
    except Exception:return "Could not read YouTube search results. Check connectivity or consent."
    if len(ids)<idx:return "Not enough identifiable YouTube video results."
    if cancelled():return "Cancelled before opening the result."
    key=ids[idx-1]
    stage("Opening video result "+str(idx))
    apps.open_url("https://www.youtube.com/watch?v="+key)
    stage("Checking browser address")
    for _ in range(4):
        time.sleep(.55)
        if cancelled():break
        fg=winapi.foreground_window()
        if not fg or fg.process.lower() not in ("chrome.exe","msedge.exe","firefox.exe","brave.exe"):continue
        snap=screen_context.AWARENESS.observe(force=True,max_age_s=0.)
        if snap and snap.hwnd==fg.hwnd and matches(snap.browser_url,key):
            return f"Verified the page for YouTube video result {idx}. Playback is unconfirmed."
    return "Requested the YouTube video. I could not verify the browser address or playback."

