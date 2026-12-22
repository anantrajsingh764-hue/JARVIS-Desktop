"""Real-Time Unified Desktop Awareness, Dynamic Screen Element Registry & Adaptive Change Detection.

Combines Windows UI Automation (including browser tab/URL inspection and list/result
ordering), lightweight screen-change detection, sponsored/ad vs organic separation,
optional local OCR fallback, and strict timestamp/window freshness verification.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import re
import struct
import subprocess
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import winapi

log = logging.getLogger("screen_context")

BROWSER_PROCS = frozenset({
    "chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe",
})

SPONSORED_RE = re.compile(
    r"(?:\bsponsored\b|\bad\b\s*[·•|]|^\s*ad\s*$|promoted|advertisement|paid partnership)",
    re.I,
)

CHROME_UI_NOISE = frozenset({
    "minimize", "maximize", "restore", "close", "back", "forward", "reload", "refresh",
    "address and search bar", "search with google", "new tab", "extensions", "profile",
    "customize and control google chrome", "settings and more", "more actions", "all bookmarks",
    "home", "shorts", "subscriptions", "library", "history", "sign in", "create",
    "notifications", "skip navigation", "search", "search with your voice", "filters",
    "new", "radio", "browse", "pins", "recently added", "artists", "albums", "songs",
    "playlists", "all playlists", "favourite songs", "recently searched", "top results",
    "videos", "all", "unwatched", "watched", "recently uploaded", "live", "you",
})

ORDINAL_WORDS = {
    "first": 1, "1st": 1, "top": 1, "pehla": 1, "pahla": 1,
    "second": 2, "2nd": 2, "dusra": 2, "doosra": 2, "doosri": 2, "dusri": 2,
    "third": 3, "3rd": 3, "teesra": 3, "tisra": 3, "teesri": 3,
    "fourth": 4, "4th": 4, "chautha": 4, "chauthi": 4,
    "fifth": 5, "5th": 5, "panchwa": 5, "panchva": 5,
    "sixth": 6, "6th": 6,
    "seventh": 7, "7th": 7,
    "eighth": 8, "8th": 8,
    "ninth": 9, "9th": 9,
    "tenth": 10, "10th": 10,
}


def infer_app_name(process: str = "", title: str = "", url: str = "") -> str:
    p = (process or "").lower().removesuffix(".exe").strip()
    t = (title or "").lower()
    u = (url or "").lower()
    if "youtube.com" in u or "youtu.be" in u or " - youtube" in t or t.startswith("youtube"):
        return "youtube"
    if "applemusic" in p or "apple music" in t:
        return "apple music"
    if "spotify" in p or "spotify" in t or "open.spotify.com" in u:
        return "spotify"
    if p in ("chrome", "msedge", "brave", "firefox", "opera", "vivaldi"):
        if "bing.com" in u:
            return "bing"
        if "google.com/search" in u:
            return "google"
        return {"chrome": "chrome", "msedge": "edge"}.get(p, p)
    if p == "explorer" or "file explorer" in t:
        return "explorer"
    if p in ("code",):
        return "vscode"
    if p in ("systemsettings",):
        return "settings"
    if p in ("notepad",):
        return "notepad"
    if p in ("winword", "excel", "powerpnt", "onenote"):
        return {"winword": "word", "excel": "excel", "powerpnt": "powerpoint", "onenote": "onenote"}[p]
    return p or "desktop"


def is_browser_process(process: str = "") -> bool:
    return (process or "").lower().strip() in BROWSER_PROCS


def extract_browser_tab(title: str = "") -> str:
    t = (title or "").strip()
    for suffix in (" - Google Chrome", " - Microsoft\u200b Edge", " - Microsoft Edge", " - Brave", " - Mozilla Firefox"):
        if t.endswith(suffix):
            t = t[: -len(suffix)].strip()
    return t


@dataclass
class ScreenElement:
    id: str
    text: str
    element_type: str
    x: int
    y: int
    bbox: tuple[int, int, int, int]
    parent_app: str
    hwnd: int
    visible: bool = True
    list_position: int | None = None
    is_sponsored: bool = False
    is_nav_or_chrome: bool = False
    confidence: float = 0.9
    captured_at: float = 0.0
    screen: int = 1
    aid: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "type": self.element_type,
            "x": self.x,
            "y": self.y,
            "bbox": list(self.bbox),
            "parent_app": self.parent_app,
            "visible": self.visible,
            "list_position": self.list_position,
            "is_sponsored": self.is_sponsored,
            "confidence": round(self.confidence, 2),
            "captured_at": round(self.captured_at, 3),
            "screen": self.screen,
        }


@dataclass
class ScreenSnapshot:
    hwnd: int
    window_title: str
    process: str
    app_name: str
    browser_tab: str = ""
    browser_url: str = ""
    screen: int = 1
    window_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    elements: list[ScreenElement] = field(default_factory=list)
    dialogs: list[str] = field(default_factory=list)
    screen_hash: str = ""
    captured_at: float = 0.0
    source: str = "uia"

    @property
    def organic_items(self) -> list[ScreenElement]:
        items = [e for e in self.elements if e.list_position is not None and not e.is_sponsored and not e.is_nav_or_chrome]
        return sorted(items, key=lambda e: int(e.list_position or 999))

    def is_fresh(self, max_age_s: float = 2.5, current_fg=None) -> bool:
        if time.time() - self.captured_at > max_age_s:
            return False
        fg = current_fg or winapi.foreground_window()
        if not fg or not getattr(fg, "hwnd", 0):
            return False
        if self.hwnd and fg.hwnd != self.hwnd:
            return False
        if getattr(fg, "title", "") != self.window_title:
            return False
        if tuple(getattr(fg, "rect", (0, 0, 0, 0)) or (0, 0, 0, 0)) != self.window_rect:
            return False
        return True

    def summary_for_llm(self, max_elements: int = 24) -> dict[str, Any]:
        org = self.organic_items[:10]
        other = [e for e in self.elements if e not in org][: max(4, max_elements - len(org))]
        return {
            "app": self.app_name,
            "window_title": self.window_title[:140],
            "browser_tab": self.browser_tab[:120],
            "browser_url": self.browser_url[:180],
            "screen": self.screen,
            "captured_at": round(self.captured_at, 2),
            "source": self.source,
            "dialogs": self.dialogs[:4],
            "ordered_results": [
                {"pos": e.list_position, "id": e.id, "text": e.text[:100], "type": e.element_type, "x": e.x, "y": e.y}
                for e in org
            ],
            "other_elements": [
                {"id": e.id, "text": e.text[:70], "type": e.element_type, "sponsored": e.is_sponsored, "x": e.x, "y": e.y}
                for e in other
            ],
        }


def _classify_element(name: str, ctype: str, aid: str, bbox: tuple[int, int, int, int],
                      win_rect: tuple[int, int, int, int], app_name: str, process: str) -> tuple[str, bool, bool]:
    """Return (element_type, is_sponsored, is_nav_or_chrome)."""
    low = (name or "").lower().strip()
    is_sp = bool(SPONSORED_RE.search(low))
    wx1, wy1, wx2, wy2 = win_rect if len(win_rect) == 4 else (0, 0, 1920, 1080)
    win_h = max(1, wy2 - wy1)
    cx = (bbox[0] + bbox[2]) // 2
    cy = (bbox[1] + bbox[3]) // 2
    rel_y = (cy - wy1) / win_h
    rel_x = (cx - wx1) / max(1, wx2 - wx1)

    in_top_chrome = rel_y < 0.148
    in_left_sidebar = (is_browser_process(process) or app_name in ("apple music", "spotify", "explorer")) and rel_x < 0.175 and len(low) < 32
    is_nav = (
        in_top_chrome
        or in_left_sidebar
        or ctype in ("TabItem", "MenuItem", "ScrollBar", "Thumb")
        or low in CHROME_UI_NOISE
    )

    if is_sp:
        etype = "sponsored"
    elif app_name == "explorer" and ctype in ("ListItem", "DataItem", "TreeItem"):
        etype = "folder" if "." not in low else "file"
    elif ctype in ("Edit", "ComboBox"):
        etype = "input"
    elif ctype == "TabItem":
        etype = "tab"
    elif ctype == "MenuItem":
        etype = "menu_item"
    elif ctype in ("Hyperlink",):
        etype = "video_result" if app_name == "youtube" and len(low) >= 8 and not is_nav else "link"
    elif ctype in ("ListItem", "DataItem"):
        etype = "search_result"
    elif ctype == "Button":
        etype = "button"
    else:
        etype = "text"
    return etype, is_sp, is_nav


def _assign_list_positions(elements: list[ScreenElement], app_name: str) -> None:
    """Number genuine organic main-content result items 1..N while skipping sponsored/chrome items."""
    # Propagate small inline 'Sponsored'/'Ad' badge labels onto the card link immediately beneath them
    sponsored_badges = [(s.y, s.x) for s in elements if s.is_sponsored and len((s.text or "").strip()) < 26]
    candidates: list[ScreenElement] = []
    seen_y_groups: list[tuple[int, str]] = []
    for el in elements:
        if el.is_sponsored or el.is_nav_or_chrome or el.element_type in ("input", "tab", "menu_item"):
            continue
        if any(0 <= (el.y - sy) <= 55 and abs(el.x - sx) < 300 for sy, sx in sponsored_badges):
            el.is_sponsored = True
            el.element_type = "sponsored"
            continue
        txt = (el.text or "").strip()
        if len(txt) < 3 or txt.lower().startswith(("http://", "https://")):
            continue
        # Skip tiny controls or metadata lines like "12:34" or "1.2M views"
        if re.fullmatch(r"[\d:., ]+(?:views?|watching|ago|subscribers?|k|m)?", txt, re.I):
            continue
        is_candidate = (
            el.element_type in ("video_result", "search_result", "folder", "file", "link")
            or (el.element_type == "button" and len(txt) >= 12 and (el.bbox[2] - el.bbox[0]) >= 140)
            or (app_name == "youtube" and el.element_type == "text" and len(txt) >= 18)
        )
        if not is_candidate:
            continue
        dup = False
        norm_t = txt[:24].lower()
        for sy, st in seen_y_groups:
            if abs(el.y - sy) < 36 and (st in norm_t or norm_t in st):
                dup = True
                break
        if not dup:
            seen_y_groups.append((el.y, norm_t))
            candidates.append(el)
    candidates.sort(key=lambda e: (e.y, e.x))
    for idx, el in enumerate(candidates, start=1):
        el.list_position = idx


def _find_ocr_exe() -> str | None:
    env_exe = os.environ.get("ORB_DESKTOP_EXE", "")
    if env_exe and os.path.isfile(env_exe):
        return env_exe
    base = Path(__file__).resolve().parent.parent.parent
    for cand in (
        base / "Jarvis-Stark-5.2.4.exe",
        base / "Jarvis-Stark-5.2.3.exe",
        base / "Jarvis-Orb-5.0-Source" / "Jarvis-Stark-5.2.4.exe",
        base / "Jarvis-Orb-5.0-Source" / "Jarvis-Stark-5.2.3.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


class _LocalOcrPipe:
    """Persistent sub-200ms local Windows.Media.Ocr pipe backed by --music-ocr."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None

    def close(self) -> None:
        with self._lock:
            p, self._proc = self._proc, None
        if p is not None:
            for m in ("stdin", "stdout"):
                try:
                    getattr(p, m).close()
                except Exception:
                    pass
            try:
                p.terminate()
                p.wait(timeout=1.0)
            except Exception:
                pass

    def recognize_region(self, left: int, top: int, width: int, height: int) -> list[tuple[int, str, int, int, int, int]]:
        if width < 40 or height < 40:
            return []
        exe = _find_ocr_exe()
        if not exe:
            return []
        with self._lock:
            try:
                import mss
                with mss.mss() as sct:
                    shot = sct.grab({"left": int(left), "top": int(top), "width": int(width), "height": int(height)})
                for _attempt in (0, 1):
                    if self._proc is None or self._proc.poll() is not None:
                        cf = 0x08000000 if os.name == "nt" else 0
                        self._proc = subprocess.Popen(
                            [exe, "--music-ocr"],
                            stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL,
                            creationflags=cf,
                        )
                    try:
                        self._proc.stdin.write(struct.pack("<ii", shot.width, shot.height) + shot.bgra)
                        self._proc.stdin.flush()
                        raw = self._proc.stdout.readline().decode("utf-8", errors="replace").strip()
                        if not raw:
                            raise EOFError("empty OCR response")
                        return json.loads(raw)
                    except Exception:
                        try:
                            self._proc.kill()
                        except Exception:
                            pass
                        self._proc = None
            except Exception as e:
                log.debug("Local OCR failed: %s", e)
            return []


_OCR = _LocalOcrPipe()
atexit.register(_OCR.close)

_META_LINE_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*[KMB]?\s*(?:views?|watching)\b|"
    r"\b\d+\s*(?:sec(?:ond)?|min(?:ute)?|hr|hour|day|wk|week|mo|month|yr|year)s?\s*ago\b|"
    r"\b\d+(?:\.\d+)?[kmb]\s*[•·|]\s*\d+|"
    r"\b\d+\s+chapters?\b|\bsubscribers?\b|\bstreamed\b|^\s*\d{1,2}:\d{2}(?::\d{2})?\s*$|"
    r"unwatched|recently\s*uploaded|under\s*\d+\s*min|https?://|bit\.ly/|t\.me/|"
    r"^(?:summary\b|key\s+moments?\b|chapters?\b|ai\s+overview\b|transcript\b|show\s+more\b))",
    re.I,
)


def _ocr_browser_elements(tgt, mon, wrect: tuple[int, int, int, int], doc_top: int,
                          app_name: str, now: float) -> list[ScreenElement]:
    """Local Windows OCR fallback for browser search/video viewports where Chromium DOM UIA is sparse."""
    m_left = mon.left if mon else 0
    m_top = mon.top if mon else 0
    m_right = m_left + (mon.width if mon else 1920)
    m_bot = m_top + (mon.height if mon else 1080)
    m_idx = mon.index if mon else 1

    wx1, wy1, wx2, wy2 = wrect if len(wrect) == 4 else (m_left, m_top, m_right, m_bot)
    w_w = max(200, wx2 - wx1)
    w_h = max(200, wy2 - wy1)

    c_left = max(m_left, wx1 + int(w_w * 0.16))
    # Skip below Chrome address/bookmarks + YouTube search filter chips row
    c_top = max(m_top, doc_top + 115 if doc_top > wy1 + 40 else wy1 + int(w_h * 0.25))
    c_right = min(m_right, wx2 - 20)
    c_bot = min(m_bot, wy2 - 24)
    words = _OCR.recognize_region(c_left, c_top, c_right - c_left, c_bot - c_top)
    if not words:
        return []

    by_line: dict[int, list[tuple[str, int, int, int, int, int]]] = defaultdict(list)
    for lidx, txt, x, y, w, h in words:
        ax1 = int(round(x)) + (c_left - m_left)
        ay1 = int(round(y)) + (c_top - m_top)
        ax2 = ax1 + max(1, int(round(w)))
        ay2 = ay1 + max(1, int(round(h)))
        by_line[int(lidx)].append((str(txt), ax1, ay1, ax2, ay2, max(1, int(round(h)))))

    raw_lines: list[dict[str, Any]] = []
    for lidx in sorted(by_line):
        ws = by_line[lidx]
        text = re.sub(r"\s+", " ", " ".join(w[0] for w in ws)).strip()
        if len(text) < 4:
            continue
        x1 = min(w[1] for w in ws)
        y1 = min(w[2] for w in ws)
        x2 = max(w[3] for w in ws)
        y2 = max(w[4] for w in ws)
        avg_h = sum(w[5] for w in ws) / len(ws)
        raw_lines.append({"text": text, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "h": avg_h})

    raw_lines.sort(key=lambda r: (r["y1"], r["x1"]))
    is_yt_search = app_name == "youtube"
    # On YouTube search results thumbnails sit on the left (~15%..43%), clickable titles start around x >= 43%
    title_col_min_x = (wx1 - m_left) + int(w_w * (0.42 if is_yt_search else 0.22))

    # Group card titles vs channel/description body rows (~165 px below each video title)
    merged: list[dict[str, Any]] = []
    card_body_until_y = -1
    for ln in raw_lines:
        low = ln["text"].lower()
        is_sp = bool(SPONSORED_RE.search(low))
        is_meta = bool(_META_LINE_RE.search(low)) or low in CHROME_UI_NOISE or len(ln["text"]) < 10
        if is_sp:
            merged.append({**ln, "sponsored": True})
            card_body_until_y = ln["y2"] + 150
            continue
        if is_meta:
            continue
        # Merge 2nd wrapped line of the same video title
        if merged and not merged[-1].get("sponsored") and abs(ln["y1"] - merged[-1]["y2"]) <= 18 and abs(ln["x1"] - merged[-1]["x1"]) <= 40:
            prev = merged[-1]
            prev["text"] = (prev["text"] + " " + ln["text"]).strip()
            prev["y2"] = ln["y2"]
            prev["x2"] = max(prev["x2"], ln["x2"])
            continue
        # Skip channel / description / badge lines belonging to the active video card above
        if ln["y1"] < card_body_until_y:
            continue
        if is_yt_search and ln["x1"] < title_col_min_x:
            continue
        merged.append({**ln, "sponsored": False})
        card_body_until_y = ln["y1"] + 165

    elements: list[ScreenElement] = []
    for idx, item in enumerate(merged, start=1):
        txt = item["text"]
        if not item.get("sponsored") and len(txt) < 12:
            continue
        cx = (item["x1"] + min(item["x2"], item["x1"] + 340)) // 2
        cy = (item["y1"] + item["y2"]) // 2
        elements.append(ScreenElement(
            id=f"ocr_{idx}",
            text=txt[:140],
            element_type="sponsored" if item.get("sponsored") else ("video_result" if app_name == "youtube" else "search_result"),
            x=cx,
            y=cy,
            bbox=(item["x1"], item["y1"], item["x2"], item["y2"]),
            parent_app=app_name,
            hwnd=int(tgt.hwnd),
            visible=True,
            is_sponsored=bool(item.get("sponsored")),
            is_nav_or_chrome=False,
            confidence=0.86,
            captured_at=now,
            screen=m_idx,
        ))
    return elements


class ScreenAwarenessEngine:
    """Unified, adaptive desktop awareness manager with cache invalidation."""

    def __init__(self):
        self._lock = threading.RLock()
        self._cached: ScreenSnapshot | None = None
        self._last_sig: tuple[int, str, tuple[int, int, int, int]] | None = None
        self.last_selected_index: int | None = None

    def invalidate(self) -> None:
        with self._lock:
            self._cached = None
            self._last_sig = None

    def signature_changed(self) -> bool:
        fg = winapi.foreground_window()
        if not fg or not getattr(fg, "hwnd", 0):
            return False
        sig = (int(fg.hwnd), str(getattr(fg, "title", "") or ""), tuple(getattr(fg, "rect", (0, 0, 0, 0)) or (0, 0, 0, 0)))
        with self._lock:
            changed = self._last_sig is not None and sig != self._last_sig
            self._last_sig = sig
            if changed:
                self._cached = None
            return changed

    def latest(self) -> ScreenSnapshot | None:
        with self._lock:
            return self._cached

    def observe(self, window: str = "", force: bool = False, max_age_s: float = 2.0,
                max_items: int = 80) -> ScreenSnapshot | None:
        """Capture or return a verified-fresh desktop snapshot for the target/foreground window."""
        tgt = winapi.resolve_target_window(window) if window else winapi.foreground_window()
        if tgt and winapi.is_jarvis_window(tgt):
            if window:
                return None  # Exclude Jarvis's own interface from desktop navigation targets
            tgt = None
            for w in winapi.list_windows():
                if not winapi.is_jarvis_window(w) and not winapi.is_shell_window(w) and not w.minimized:
                    tgt = w
                    break
        if not tgt or not getattr(tgt, "hwnd", 0) or winapi.is_jarvis_window(tgt):
            return None

        with self._lock:
            if not force and self._cached and self._cached.is_fresh(max_age_s=max_age_s, current_fg=tgt):
                return self._cached

        snap = self._collect_uia_snapshot(tgt, max_items=max_items)
        with self._lock:
            self._cached = snap
            self._last_sig = (snap.hwnd, snap.window_title, snap.window_rect)
        return snap

    def _collect_uia_snapshot(self, tgt, max_items: int = 80) -> ScreenSnapshot:
        now = time.time()
        title = str(getattr(tgt, "title", "") or "")
        proc = str(getattr(tgt, "process", "") or "")
        wrect = tuple(getattr(tgt, "rect", (0, 0, 0, 0)) or (0, 0, 0, 0))
        mons = winapi.list_monitors()
        mon = winapi.monitor_of_window(tgt.hwnd, mons) or (mons[0] if mons else None)
        m_left = mon.left if mon else 0
        m_top = mon.top if mon else 0
        m_idx = mon.index if mon else 1
        rel_wrect = (
            wrect[0] - m_left,
            wrect[1] - m_top,
            wrect[2] - m_left,
            wrect[3] - m_top,
        )

        browser_url = ""
        browser_tab = extract_browser_tab(title) if is_browser_process(proc) else ""
        dialogs: list[str] = []
        raw_elements: list[ScreenElement] = []
        doc_top = wrect[1] if len(wrect) == 4 else 0

        try:
            import uiautomation as auto

            interesting = {
                "ButtonControl", "EditControl", "MenuItemControl", "ListItemControl",
                "DataItemControl", "TreeItemControl", "CheckBoxControl", "RadioButtonControl",
                "TabItemControl", "ComboBoxControl", "HyperlinkControl", "TextControl", "WindowControl",
            }
            chrome_aids = {"Minimize", "Maximize", "Restore", "Close", "AppName"}
            seen_pos: list[tuple[str, int, int]] = []
            with auto.UIAutomationInitializerInThread():
                root = auto.ControlFromHandle(tgt.hwnd)
                if root:
                    pending = [(root, 0)]
                    deadline = time.monotonic() + 1.4
                    cap = max(10, min(140, int(max_items)))
                    while pending and len(raw_elements) < cap and time.monotonic() < deadline:
                        ctrl, depth = pending.pop()
                        try:
                            ctype_full = ctrl.ControlTypeName
                            name = (ctrl.Name or "").strip()
                            aid = (ctrl.AutomationId or "").strip()
                            if ctype_full == "DocumentControl" and doc_top <= (wrect[1] + 40):
                                try:
                                    dr = ctrl.BoundingRectangle
                                    if dr.bottom > dr.top and dr.top > wrect[1] + 40:
                                        doc_top = dr.top
                                except Exception:
                                    pass
                            if (
                                is_browser_process(proc)
                                and not browser_url
                                and ctype_full == "EditControl"
                                and ("address" in name.lower() or "url" in name.lower() or "search" in name.lower() or "omnibox" in aid.lower())
                            ):
                                try:
                                    vp = ctrl.GetValuePattern()
                                    val = (vp.Value or "").strip() if vp else ""
                                    if val and ("." in val or val.startswith(("http", "file", "about", "edge", "chrome"))):
                                        browser_url = val
                                except Exception:
                                    pass
                            if ctype_full == "WindowControl" and depth > 0 and name:
                                dialogs.append(name[:80])
                            if depth > 0 and aid not in chrome_aids and ctype_full in interesting:
                                is_glyph = ctype_full == "TextControl" and len(name) == 1 and ord(name) >= 0xE000
                                if not is_glyph and not ctrl.IsOffscreen and ctrl.IsEnabled and (name or aid):
                                    r = ctrl.BoundingRectangle
                                    if r.right > r.left and r.bottom > r.top:
                                        bx1, by1, bx2, by2 = r.left - m_left, r.top - m_top, r.right - m_left, r.bottom - m_top
                                        cx, cy = (bx1 + bx2) // 2, (by1 + by2) // 2
                                        dup = any(abs(cx - sx) <= 10 and abs(cy - sy) <= 10 and sn == name for sn, sx, sy in seen_pos)
                                        if not dup:
                                            seen_pos.append((name, cx, cy))
                                            app_guess = infer_app_name(proc, title, browser_url)
                                            ctype = ctype_full.removesuffix("Control")
                                            etype, is_sp, is_nav = _classify_element(
                                                name, ctype, aid, (bx1, by1, bx2, by2), rel_wrect, app_guess, proc
                                            )
                                            raw_elements.append(ScreenElement(
                                                id=f"el_{len(raw_elements) + 1}",
                                                text=name[:140],
                                                element_type=etype,
                                                x=cx, y=cy,
                                                bbox=(bx1, by1, bx2, by2),
                                                parent_app=app_guess,
                                                hwnd=int(tgt.hwnd),
                                                visible=True,
                                                is_sponsored=is_sp,
                                                is_nav_or_chrome=is_nav,
                                                confidence=0.92,
                                                captured_at=now,
                                                screen=m_idx,
                                                aid=aid[:50],
                                            ))
                            if depth < 14:
                                pending.extend((ch, depth + 1) for ch in reversed(ctrl.GetChildren()))
                        except Exception:
                            continue
        except Exception as e:
            log.debug("UIA awareness fallback for %s: %s", title[:40], e)

        app_name = infer_app_name(proc, title, browser_url)
        rel_doc_top = doc_top - m_top
        for el in raw_elements:
            el.parent_app = app_name
            if is_browser_process(proc) and rel_doc_top > 40 and el.y < rel_doc_top:
                el.is_nav_or_chrome = True
        _assign_list_positions(raw_elements, app_name)

        source_mode = "uia"
        if is_browser_process(proc) and len([e for e in raw_elements if e.list_position is not None]) < 2:
            fg_live = winapi.foreground_window()
            if fg_live and getattr(fg_live, "hwnd", 0) == int(tgt.hwnd):
                ocr_els = _ocr_browser_elements(tgt, mon, wrect, doc_top, app_name, now)
                if ocr_els:
                    raw_elements.extend(ocr_els)
                    _assign_list_positions(raw_elements, app_name)
                    source_mode = "uia+ocr"

        sig_blob = f"{tgt.hwnd}|{title}|{browser_url}|{len(raw_elements)}|{'/'.join(e.text[:24] for e in raw_elements[:12])}"
        shash = hashlib.sha256(sig_blob.encode("utf-8", errors="ignore")).hexdigest()[:16]
        return ScreenSnapshot(
            hwnd=int(tgt.hwnd),
            window_title=title,
            process=proc,
            app_name=app_name,
            browser_tab=browser_tab,
            browser_url=browser_url,
            screen=m_idx,
            window_rect=wrect,
            elements=raw_elements,
            dialogs=dialogs,
            screen_hash=shash,
            captured_at=now,
            source=source_mode,
        )

    def resolve_reference(self, reference: str, snapshot: ScreenSnapshot | None = None) -> dict[str, Any]:
        """Resolve a natural-language reference ('the second one', 'one below it', 'Physics Wallah')
        against a verified ScreenSnapshot without conflating sponsored ads or chrome UI.
        """
        snap = snapshot or self.observe()
        if snap is None:
            return {"ok": False, "reason": "No active target window visible to observe."}

        q = (reference or "").strip().lower()
        if not q:
            return {"ok": False, "reason": "Empty visual reference."}

        org = snap.organic_items

        # 1. Exact element ID match (e.g., "el_4")
        if m_id := re.fullmatch(r"el_(\d+)", q):
            for el in snap.elements:
                if el.id == q:
                    self.last_selected_index = el.list_position
                    return {"ok": True, "element": el, "confidence": el.confidence}

        # 2. Relative references: "the one below it", "next one", "one above"
        if re.search(r"\b(below it|under it|next one|after that|after it)\b", q):
            if self.last_selected_index is not None:
                target_pos = self.last_selected_index + 1
                match = next((e for e in org if e.list_position == target_pos), None)
                if match:
                    self.last_selected_index = match.list_position
                    return {"ok": True, "element": match, "confidence": 0.9}
        if re.search(r"\b(above it|previous one|before it|prior one)\b", q):
            if self.last_selected_index is not None and self.last_selected_index > 1:
                target_pos = self.last_selected_index - 1
                match = next((e for e in org if e.list_position == target_pos), None)
                if match:
                    self.last_selected_index = match.list_position
                    return {"ok": True, "element": match, "confidence": 0.9}

        # 3. Last / bottom item
        if re.search(r"\b(last|bottom|final)\s+(?:one|result|video|song|track|folder|file|item|link)\b|\bthe last one\b", q) and org:
            el = org[-1]
            self.last_selected_index = el.list_position
            return {"ok": True, "element": el, "confidence": 0.88}

        # 4. Ordinal index ("first one", "2nd video", "third folder", "top result", etc.)
        ordinal = None
        if m_num := re.search(r"\b(\d+)(?:st|nd|rd|th)?\b", q):
            if any(w in q for w in ("one", "result", "video", "song", "track", "folder", "file", "item", "link", "option", "st", "nd", "rd", "th")):
                ordinal = int(m_num.group(1))
        if ordinal is None:
            for word, val in ORDINAL_WORDS.items():
                if re.search(rf"\b{re.escape(word)}\b", q):
                    ordinal = val
                    break
        if ordinal is not None:
            # Guard: don't match "top" if user explicitly asked for something descriptive unless "top one/result"
            if ordinal >= 1 and org:
                match = next((e for e in org if e.list_position == ordinal), None)
                if match is not None:
                    self.last_selected_index = match.list_position
                    return {"ok": True, "element": match, "confidence": 0.93}
            return {
                "ok": False,
                "reason": f"Could not find organic result #{ordinal} in {snap.app_name} ({len(org)} visible items).",
                "organic_count": len(org),
            }

        # 5. Semantic / text matching against visible elements (prioritizing non-sponsored, organic items)
        clean_q = re.sub(
            r"\b(?:open|play|click|select|choose|tap|press|the|a|an|one|video|song|track|folder|file|link|result|by|from|on|in|this|that)\b",
            " ", q,
        )
        tokens = [w for w in re.findall(r"[a-z0-9]{2,}", clean_q)] or [w for w in re.findall(r"[a-z0-9]{2,}", q)]
        if not tokens:
            return {"ok": False, "reason": f"Reference '{reference}' needs a clearer target name or position."}

        scored: list[tuple[float, ScreenElement]] = []
        for el in snap.elements:
            low = (el.text or "").lower()
            if not low:
                continue
            hits = sum(1 for tok in tokens if tok in low)
            if hits == 0:
                continue
            score = hits / len(tokens)
            if " ".join(tokens) in low:
                score += 0.45
            if not el.is_sponsored and not el.is_nav_or_chrome:
                score += 0.2
            if el.list_position is not None:
                score += 0.15
            if el.is_sponsored:
                score -= 0.6
            scored.append((score, el))

        scored.sort(key=lambda kv: kv[0], reverse=True)
        if not scored:
            return {"ok": False, "reason": f"No visible element in {snap.app_name} matches '{reference}'."}

        best_score, best_el = scored[0]
        if len(scored) >= 2 and abs(best_score - scored[1][0]) < 0.08 and best_el.text.lower() != scored[1][1].text.lower():
            return {
                "ok": False,
                "ambiguous": True,
                "reason": (
                    f"Multiple matches in {snap.app_name}: '{best_el.text[:55]}' and "
                    f"'{scored[1][1].text[:55]}'. Which one should I choose?"
                ),
            }
        self.last_selected_index = best_el.list_position
        return {"ok": True, "element": best_el, "confidence": min(0.99, round(best_score, 2))}


AWARENESS = ScreenAwarenessEngine()

