"""Open/close apps and manage windows. Apps are found through the Start menu, so any
installed program (desktop or Microsoft Store) can be opened by name."""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.parse import quote_plus

from .. import config, context_engine, runtime, screen_context, winapi
from .registry import tool

log = logging.getLogger("tools.apps")
IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0

# What people say -> Start-menu names / commands to try (in order)
ALIASES: dict[str, list[str]] = {
    "chrome": ["Google Chrome"], "google chrome": ["Google Chrome"],
    "edge": ["Microsoft Edge"], "microsoft edge": ["Microsoft Edge"],
    "brave": ["Brave"], "firefox": ["Firefox"], "opera": ["Opera Browser", "Opera GX Browser"],
    "vs code": ["Visual Studio Code"], "vscode": ["Visual Studio Code"], "code": ["Visual Studio Code"],
    "visual studio": ["Visual Studio 2022", "Visual Studio"],
    "word": ["Word"], "microsoft word": ["Word"], "excel": ["Excel"], "powerpoint": ["PowerPoint"],
    "outlook": ["Outlook (new)", "Outlook"], "onenote": ["OneNote"], "teams": ["Microsoft Teams"],
    "wechat": ["Weixin", "WeChat", "微信"], "weixin": ["Weixin", "WeChat", "微信"],
    "qq": ["QQ"], "whatsapp": ["WhatsApp"], "telegram": ["Telegram Desktop", "Telegram"],
    "discord": ["Discord"], "zoom": ["Zoom Workplace", "Zoom"], "spotify": ["Spotify"],
    "steam": ["Steam"], "pycharm": ["PyCharm"], "intellij": ["IntelliJ IDEA"],
    "unity": ["Unity Hub"], "android studio": ["Android Studio"], "anaconda": ["Anaconda Navigator"],
    "jupyter": ["Jupyter Notebook"], "obs": ["OBS Studio"], "vlc": ["VLC media player"],
    "photos": ["Photos"], "camera": ["Camera"], "clock": ["Clock"], "alarms": ["Clock"],
    "calendar": ["Calendar", "Outlook (new)"], "mail": ["Mail", "Outlook (new)"],
    "store": ["Microsoft Store"], "microsoft store": ["Microsoft Store"], "maps": ["Maps"],
    "xbox": ["Xbox"], "armoury crate": ["Armoury Crate"], "myasus": ["MyASUS"],
    "snipping tool": ["Snipping Tool"], "sticky notes": ["Sticky Notes"], "copilot": ["Copilot"],
    "apple music": ["Apple Music"], "music": ["Apple Music"],
}
# Built-in programs that are not always in the Start menu index
COMMANDS = {
    "notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe", "paint": "mspaint.exe",
    "command prompt": "cmd.exe", "cmd": "cmd.exe", "powershell": "powershell.exe",
    "terminal": "wt.exe", "windows terminal": "wt.exe", "task manager": "taskmgr.exe",
    "file explorer": "explorer.exe", "explorer": "explorer.exe", "files": "explorer.exe",
    "control panel": "control.exe", "settings": "ms-settings:", "registry editor": "regedit.exe",
    "on screen keyboard": "osk.exe", "on-screen keyboard": "osk.exe", "keyboard": "osk.exe",
    "magnifier": "magnify.exe", "narrator": "narrator.exe", "device manager": "devmgmt.msc",
    "disk management": "diskmgmt.msc", "snipping tool": "snippingtool.exe", "wordpad": "write.exe",
    "character map": "charmap.exe", "remote desktop": "mstsc.exe", "resource monitor": "resmon.exe",
}
# Process names used when closing apps
PROCESS_NAMES = {
    "chrome": ["chrome.exe"], "edge": ["msedge.exe"], "brave": ["brave.exe"], "firefox": ["firefox.exe"],
    "vs code": ["Code.exe"], "vscode": ["Code.exe"], "word": ["WINWORD.EXE"], "excel": ["EXCEL.EXE"],
    "powerpoint": ["POWERPNT.EXE"], "wechat": ["Weixin.exe", "WeChat.exe"], "spotify": ["Spotify.exe"],
    "notepad": ["notepad.exe"], "calculator": ["CalculatorApp.exe"], "discord": ["Discord.exe"],
    "telegram": ["Telegram.exe"], "whatsapp": ["WhatsApp.exe"], "teams": ["ms-teams.exe"],
    "zoom": ["Zoom.exe"], "steam": ["steam.exe"], "pycharm": ["pycharm64.exe"], "vlc": ["vlc.exe"],
    "qq": ["QQ.exe"], "obs": ["obs64.exe"], "task manager": ["Taskmgr.exe"],
    "apple music": ["AppleMusic.exe"],
}
PROTECTED = {"explorer.exe", "python.exe", "pythonw.exe", "csrss.exe", "winlogon.exe", "lsass.exe",
             "services.exe", "svchost.exe", "dwm.exe", "System", "smss.exe", "wininit.exe",
             "msedgewebview2.exe", "conhost.exe", "WindowsTerminal.exe", "OpenConsole.exe"}

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "gemini": "https://gemini.google.com", "netflix": "https://www.netflix.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "twitter": "https://x.com", "x": "https://x.com", "linkedin": "https://www.linkedin.com",
    "reddit": "https://www.reddit.com", "wikipedia": "https://www.wikipedia.org",
    "amazon": "https://www.amazon.com", "bilibili": "https://www.bilibili.com", "baidu": "https://www.baidu.com",
    "bing": "https://www.bing.com", "zhihu": "https://www.zhihu.com", "taobao": "https://www.taobao.com",
    "weibo": "https://weibo.com", "google maps": "https://maps.google.com", "baidu maps": "https://map.baidu.com",
    "whatsapp web": "https://web.whatsapp.com", "outlook web": "https://outlook.live.com",
    "google drive": "https://drive.google.com", "stack overflow": "https://stackoverflow.com",
    "tiktok": "https://www.tiktok.com", "douyin": "https://www.douyin.com", "kaggle": "https://www.kaggle.com",
    "hugging face": "https://huggingface.co", "roboflow": "https://roboflow.com",
}

_apps: list[dict] = []
_apps_lock = threading.Lock()


# ---------------------------------------------------------------------------
# App index
# ---------------------------------------------------------------------------

def refresh_app_index() -> int:
    """Read every Start-menu app (desktop + Store) with PowerShell Get-StartApps."""
    global _apps
    if not IS_WIN:
        return 0
    ps = ("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
          "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, timeout=40, creationflags=NO_WINDOW)
        data = json.loads(r.stdout.decode("utf-8", errors="replace") or "[]")
        if isinstance(data, dict):
            data = [data]
        apps = [{"name": d["Name"], "id": d["AppID"]} for d in data if d.get("Name") and d.get("AppID")]
        if apps:
            with _apps_lock:
                _apps = apps
            config.save_json("apps.json", apps)
        log.info("App index: %d apps", len(apps))
        return len(apps)
    except Exception as e:
        log.warning("Could not index Start-menu apps: %s", e)
        return 0


def load_app_index() -> None:
    global _apps
    cached = config.load_json("apps.json", [])
    if cached:
        _apps = cached
    threading.Thread(target=refresh_app_index, daemon=True, name="app-index").start()


def _norm(s: str) -> str:
    return re.sub(r"[^\w\s]", " ", s.lower()).strip()


def _score(query: str, name: str) -> float:
    q, n = _norm(query), _norm(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    words = n.split()
    if q in words or n.startswith(q + " "):
        return 0.93
    if re.search(rf"\b{re.escape(q)}\b", n):
        return 0.88
    qw = q.split()
    if qw and all(any(w.startswith(x) for w in words) for x in qw):
        return 0.82
    return difflib.SequenceMatcher(None, q, n).ratio() * 0.85


def find_app(query: str) -> tuple[dict | None, float]:
    names = ALIASES.get(query.lower().strip(), []) + [query]
    best, best_score = None, 0.0
    with _apps_lock:
        apps = list(_apps)
    for cand in names:
        for a in apps:
            sc = _score(cand, a["name"])
            if cand != query:
                sc = min(1.0, sc + 0.05)
            # avoid uninstallers, help files and docs
            if re.search(r"uninstall|readme|help|documentation|website|release notes", a["name"], re.I):
                sc -= 0.3
            if sc > best_score:
                best, best_score = a, sc
    return best, best_score


def _launch_app(app: dict) -> None:
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app['id']}"], creationflags=NO_WINDOW)


# ---------------------------------------------------------------------------
# Browser helpers (also used by web.py / media.py)
# ---------------------------------------------------------------------------

BROWSER_EXES = {
    "brave": [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
              r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe"],
    "chrome": [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
               r"%LocalAppData%\Google\Chrome\Application\chrome.exe"],
    "edge": [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
             r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"],
    "firefox": [r"%ProgramFiles%\Mozilla Firefox\firefox.exe"],
}


def browser_exe() -> str | None:
    pref = (runtime.settings().user.browser or "").lower().strip()
    if not pref:
        return None
    if os.path.isfile(pref):
        return pref
    for p in BROWSER_EXES.get(pref, []):
        p = os.path.expandvars(p)
        if os.path.isfile(p):
            return p
    return None


def open_url(url: str, new_window: bool = False) -> None:
    exe = browser_exe()
    if exe:
        args = [exe] + (["--new-window"] if new_window else []) + [url]
        subprocess.Popen(args, creationflags=NO_WINDOW)
    else:
        webbrowser.open(url, new=1 if new_window else 2)
    try:
        low = (url or "").lower()
        if "youtube.com" in low:
            context_engine.CTX.last_search = {"service": "youtube", "query": url, "ts": time.time()}
            context_engine.CTX.active_app = "youtube"
            context_engine.CTX.active_url = url
        elif "bing.com/search" in low or "google.com/search" in low:
            context_engine.CTX.last_search = {"service": "bing" if "bing" in low else "google", "query": url, "ts": time.time()}
            context_engine.CTX.active_url = url
        screen_context.AWARENESS.invalidate()
    except Exception:
        pass


def known_folder(name: str) -> str | None:
    from .files import known_folders
    return known_folders().get(name.lower().strip().removeprefix("my ").removesuffix(" folder"))


# ---------------------------------------------------------------------------
# Window lookup
# ---------------------------------------------------------------------------

def find_windows(query: str) -> list[winapi.Window]:
    """Windows whose title or app name matches the query, best first."""
    q = re.sub(r"\s*\[[^\]]+\]$", "", query.lower().strip()).strip()
    if q in ("this", "it", "this window", "the window", "current", "active", "current window", "active window", ""):
        w = winapi.foreground_window()
        if w and winapi.is_jarvis_window(w) and runtime.J:
            last_hwnd = getattr(getattr(runtime.J, "brain", None), "last_target_hwnd", None)
            if last_hwnd and winapi.is_window_alive(last_hwnd):
                return [winapi._window_from_hwnd(last_hwnd)]
        return [w] if w else []
    procs = [p.lower() for p in PROCESS_NAMES.get(q, [])]
    names = [n.lower() for n in ALIASES.get(q, [])]
    scored = []
    for w in winapi.list_windows():
        title, proc = w.title.lower(), w.process.lower()
        s = 0.0
        if proc in procs:
            s = 1.0
        elif q and q in title:
            s = 0.9
        elif q and q.replace(" ", "") in proc:
            s = 0.85
        elif any(n in title for n in names):
            s = 0.85
        else:
            s = max(_score(q, w.title), _score(q, proc.removesuffix(".exe"))) * 0.9
        if s >= 0.6:
            scored.append((s, w))
    scored.sort(key=lambda x: -x[0])
    return [w for _, w in scored]


def _wait_new_window(before: set[int], hint: str, timeout: float = 10.0) -> winapi.Window | None:
    end = time.time() + timeout
    fallback = None
    while time.time() < end:
        time.sleep(0.3)
        for w in winapi.list_windows():
            if w.hwnd in before:
                continue
            if _score(hint, w.title) > 0.5 or hint.lower().split()[0] in (w.title + w.process).lower():
                return w
            fallback = fallback or w
        if fallback and time.time() > end - timeout / 2:
            return fallback
    return fallback


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool(core=True)
def open_app(name: str, screen: int | None = None) -> str:
    """Open an installed app, a built-in Windows tool, a common website or a known folder by name.

    Args:
        name: e.g. "chrome", "word", "wechat", "spotify", "calculator", "downloads", "youtube"
        screen: screen number to open it on (optional)
    """
    q = name.strip().strip(".").lower()
    q = re.sub(r"^(the|my)\s+", "", q)
    q = re.sub(r"\s+(app|application|program)$", "", q)


    # Apple Music startup without UI Automation
    if q.replace(" ", "") == "applemusic":
        try:
            def _find_am():
                wins = [
                    w for w in winapi.list_windows()
                    if w.process.lower() == "applemusic.exe"
                    and "mini player" not in w.title.lower()
                    and "miniplayer" not in w.title.lower()
                ]
                return wins[0] if wins else None

            existing = _find_am()
            if existing is not None:
                if existing.minimized:
                    winapi.show_window(existing.hwnd, "restore")
                if not existing.maximized:
                    winapi.show_window(existing.hwnd, "maximize")
                focused = winapi.activate_and_verify(existing.hwnd)
                if screen:
                    from .screens import get_monitor
                    mons = winapi.list_monitors(runtime.settings().screens.order)
                    winapi.move_window_to_monitor(existing.hwnd, get_monitor(screen, mons), mons)
                    winapi.activate_and_verify(existing.hwnd)
                time.sleep(0.4)
                if not focused:
                    return "Apple Music is open, but Windows kept it in the background. Click its window to focus it."
                return "Apple Music focused and maximized. Inspect the screen before navigating."

            subprocess.Popen([
                "explorer.exe",
                r"shell:AppsFolder\AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"
            ], creationflags=NO_WINDOW)

            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                w = _find_am()
                if w is not None:
                    winapi.show_window(w.hwnd, "maximize")
                    winapi.activate_and_verify(w.hwnd)
                    if screen:
                        from .screens import get_monitor
                        mons = winapi.list_monitors(runtime.settings().screens.order)
                        winapi.move_window_to_monitor(w.hwnd, get_monitor(screen, mons), mons)
                        winapi.activate_and_verify(w.hwnd)
                    time.sleep(2.5)
                    return (
                        "Apple Music opened and maximized. "
                        "Startup wait completed. "
                        "Inspect the fresh screen before navigating."
                    )
                time.sleep(0.4)

            return "Apple Music window was not detected within 20 seconds."

        except Exception as e:
            return "Apple Music launch failed: " + str(e)

    before = {w.hwnd for w in winapi.list_windows()}
    label, launched = name, False

    folder = known_folder(q)
    app, score = find_app(q)
    if folder:
        os.startfile(folder)
        label, launched = q.title(), True
    elif q in COMMANDS and score < 0.99:
        os.startfile(COMMANDS[q])
        label, launched = q, True
    elif app and score >= 0.72:
        _launch_app(app)
        label, launched = app["name"], True
    elif q in SITES:
        open_url(SITES[q])
        return f"Opening {q.title()}."
    elif re.match(r"^[\w-]+(\.[\w-]+)+(/.*)?$", q):
        open_url(q if q.startswith("http") else "https://" + q)
        return f"Opening {q}."
    elif app and score >= 0.6:
        _launch_app(app)
        label, launched = app["name"], True
    if not launched:
        return (f"NOT_FOUND: no installed app called '{name}'. "
                "Try find_files, open_website, or ask the user which app they mean.")
    w = _wait_new_window(before, label, timeout=8.0 if screen else 3.5)
    if not w:
        existing = find_windows(q) or find_windows(label)
        w = existing[0] if existing else None
    if screen:
        if w:
            from .screens import get_monitor
            mons = winapi.list_monitors(runtime.settings().screens.order)
            winapi.move_window_to_monitor(w.hwnd, get_monitor(screen, mons), mons)
            winapi.activate_and_verify(w.hwnd)
            return f"Opened {label} on screen {screen}."
        return f"Opened {label}, but I couldn't find its window to move it to screen {screen}."
    if w:
        winapi.activate_and_verify(w.hwnd)
        return f"Opened {label} ({w.label()})."
    return f"Opening {label}."


@tool(core=True)
def close_app(name: str) -> str:
    """Close an app or window by name ("this" = the active window). Apps may ask to save first.

    Args:
        name: app or window name, e.g. "chrome", "word", "this"
    """
    wins = find_windows(name)
    if wins:
        target_proc = wins[0].process
        closed = 0
        for w in wins:
            if name.lower() in ("this", "it", "this window") and closed:
                break
            if w.process == target_proc or name.lower() in w.title.lower():
                winapi.close_window(w.hwnd)
                closed += 1
        return f"Closed {closed} window{'s' if closed != 1 else ''} of {wins[0].label()}."
    import psutil
    procs = [p.lower() for p in PROCESS_NAMES.get(name.lower(), [])]
    q = name.lower().replace(" ", "")
    n = 0
    for p in psutil.process_iter(["name"]):
        pname = (p.info["name"] or "")
        if pname in PROTECTED:
            continue
        if pname.lower() in procs or (len(q) > 2 and q in pname.lower().removesuffix(".exe")):
            try:
                p.terminate()
                n += 1
            except Exception:
                pass
    return f"Closed {name}." if n else f"I couldn't find {name} running."


@tool(core=True)
def list_open_windows() -> list:
    """List open app windows with their screen numbers."""
    mons = winapi.list_monitors(runtime.settings().screens.order)
    out = []
    for w in winapi.list_windows()[:40]:
        m = winapi.monitor_of_window(w.hwnd, mons)
        state = "minimized" if w.minimized else ("maximized" if w.maximized else "normal")
        out.append({"window": w.label(), "screen": m.index if m else None, "state": state})
    return out


@tool(core=True)
def window_action(name: str, action: str) -> str:
    """Focus, minimize, maximize, restore or close a window.

    Args:
        name: window/app name, or "this" for the active window
        action: one of focus, minimize, maximize, restore, close
    """
    wins = find_windows(name)
    if not wins:
        return f"I can't find a window matching '{name}'."
    w = wins[0]
    action = action.lower()
    if action in ("focus", "switch", "show", "bring"):
        if winapi.activate_and_verify(w.hwnd):
            return f"Switched to {w.label()}."
        return f"Found {w.label()}, but Windows kept another window in front."
    if action == "close":
        winapi.close_window(w.hwnd)
        return f"Closed {w.label()}."
    if action in ("minimize", "maximize", "restore"):
        winapi.show_window(w.hwnd, action)
        return f"{action.title()}d {w.label()}."
    return f"Unknown window action '{action}'."


@tool(core=True)
def minimize_all_windows() -> str:
    """Show the desktop by minimizing every window (Win+D)."""
    winapi.press_keys("win+d")
    return "Showing the desktop."


@tool()
def open_website(url_or_name: str) -> str:
    """Open a website in the browser by name (youtube, gmail, github...) or URL.

    Args:
        url_or_name: site name or full URL
    """
    q = url_or_name.strip()
    url = SITES.get(q.lower())
    if not url:
        url = q if q.startswith(("http://", "https://")) else ("https://" + q if "." in q else
                                                               "https://www.bing.com/search?q=" + quote_plus(q))
    open_url(url)
    return f"Opened {q}."


@tool()
def list_installed_apps(filter: str = "") -> list:
    """List installed apps (optionally containing a word).

    Args:
        filter: word to filter by
    """
    with _apps_lock:
        names = sorted({a["name"] for a in _apps})
    if filter:
        names = [n for n in names if filter.lower() in n.lower()]
    return names[:80]


@tool(core=True)
def inspect_window_ui(window: str = "", max_items: int = 80) -> str:
    """Inspect visible accessible controls (buttons, edits, menus, list items) and their screen-relative pixel coordinates.

    Args:
        window: app/window name, or empty for the active foreground window
        max_items: maximum controls to return
    """
    tgt = winapi.resolve_target_window(window)
    if window and not tgt:
        return f"I can't find a window matching '{window}'."
    if not tgt or not getattr(tgt, "hwnd", 0):
        return "No active application window."
    if window and not winapi.activate_and_verify(tgt.hwnd):
        return f"Could not focus {tgt.label()} before inspecting."
    mons = winapi.list_monitors(runtime.settings().screens.order)
    m = winapi.monitor_of_window(tgt.hwnd, mons) or (mons[0] if mons else None)
    m_left = m.left if m else 0
    m_top = m.top if m else 0
    m_idx = m.index if m else 1
    try:
        import uiautomation as auto
    except Exception as e:
        return f"UI Automation unavailable ({e}). Use describe_screen or locate_on_screen instead."

    interactive = {
        "ButtonControl", "EditControl", "MenuItemControl", "ListItemControl",
        "TreeItemControl", "CheckBoxControl", "RadioButtonControl", "TabItemControl",
        "ComboBoxControl", "SliderControl", "HyperlinkControl", "SplitButtonControl",
    }
    chrome_aids = {"Minimize", "Maximize", "Restore", "Close", "AppName"}
    items = []
    seen_pos: list[tuple[str, int, int]] = []
    cap = max(5, min(140, int(max_items)))
    try:
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(tgt.hwnd)
            if not root:
                return f"Could not inspect {tgt.label()}."
            pending = [(root, 0)]
            deadline = time.monotonic() + 1.8
            while pending and len(items) < cap and time.monotonic() < deadline:
                ctrl, depth = pending.pop()
                try:
                    if depth:
                        ctype = ctrl.ControlTypeName
                        name = (ctrl.Name or "").strip()
                        aid = (ctrl.AutomationId or "").strip()
                        is_icon_glyph = ctype == "TextControl" and len(name) == 1 and ord(name) >= 0xE000
                        if (aid not in chrome_aids and not is_icon_glyph and not ctrl.IsOffscreen
                                and ctrl.IsEnabled and (ctype in interactive or (ctype == "TextControl" and name))):
                            r = ctrl.BoundingRectangle
                            if r.right > r.left and r.bottom > r.top and (name or aid):
                                cx = (r.left + r.right) // 2 - m_left
                                cy = (r.top + r.bottom) // 2 - m_top
                                dup = any(
                                    abs(cx - sx) <= 12 and abs(cy - sy) <= 12 and (sn == name or ctype == "TextControl")
                                    for sn, sx, sy in seen_pos
                                )
                                if not dup:
                                    seen_pos.append((name, cx, cy))
                                    row = {"type": ctype.removesuffix("Control"), "name": name[:80], "px": cx, "py": cy}
                                    if aid:
                                        row["aid"] = aid[:50]
                                    items.append(row)
                    if depth < 14:
                        pending.extend((ch, depth + 1) for ch in reversed(ctrl.GetChildren()))
                except Exception:
                    continue
    except Exception as e:
        return f"UI inspection failed for {tgt.label()}: {type(e).__name__}: {e}"
    return json.dumps({"window": tgt.label(), "screen": m_idx, "controls": items}, ensure_ascii=False)

