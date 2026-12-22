"""Multi-monitor control: count/identify screens, move & snap windows, screenshots, and AI vision."""
from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from typing import Literal

from .. import config, runtime, winapi
from .registry import tool

log = logging.getLogger("tools.screens")

_tls = threading.local()

WORD_NUM = {"one": 1, "first": 1, "1st": 1, "two": 2, "second": 2, "2nd": 2, "to": 2, "too": 2,
            "three": 3, "third": 3, "3rd": 3, "four": 4, "fourth": 4, "4th": 4, "five": 5, "fifth": 5}


def monitors() -> list[winapi.Monitor]:
    return winapi.list_monitors(runtime.settings().screens.order)


def get_monitor(n: int | None, mons: list[winapi.Monitor] | None = None) -> winapi.Monitor:
    mons = mons or monitors()
    if not mons:
        raise RuntimeError("No screens detected.")
    if n is None:
        return mons[0]
    if n < 1 or n > len(mons):
        raise ValueError(f"There {'is only 1 screen' if len(mons) == 1 else f'are only {len(mons)} screens'}.")
    return mons[n - 1]


def resolve_screen(spec, current: winapi.Monitor | None = None,
                   mons: list[winapi.Monitor] | None = None) -> int | None:
    """Turn '2', 'two', 'second', 'main', 'other', 'left', 'external' into a screen number."""
    mons = mons or monitors()
    if spec is None or not mons:
        return None
    s = str(spec).lower().strip().removeprefix("the ").strip()
    s = re.sub(r"\s*(screen|monitor|display)s?\s*", " ", s).strip()
    if s.isdigit():
        return int(s)
    if s in WORD_NUM:
        return WORD_NUM[s]
    if s in ("main", "primary", "laptop", "built-in", "builtin", "internal"):
        return next((m.index for m in mons if m.primary), 1)
    if s in ("other", "next", "external", "secondary", "big", "second"):
        others = [m for m in mons if not current or m.index != current.index]
        if s == "external":
            others = [m for m in mons if not m.primary] or others
        return others[0].index if others else None
    if s in ("left", "leftmost", "right", "rightmost"):
        ordered = sorted(mons, key=lambda m: m.left)
        if current and len(mons) > 2:
            ordered = [m for m in ordered if m.index != current.index] or ordered
            ordered = [m for m in ordered if (m.left < current.left if s.startswith("left") else m.left > current.left)] or ordered
        return (ordered[0] if s.startswith("left") else ordered[-1]).index
    if s in ("last",):
        return mons[-1].index
    return None


def active_screen(mons=None) -> winapi.Monitor | None:
    mons = mons or monitors()
    w = winapi.foreground_window()
    if w:
        return winapi.monitor_of_window(w.hwnd, mons)
    return winapi.monitor_at(*winapi.cursor_pos(), mons)

# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------

def _sct():
    if not hasattr(_tls, "sct"):
        import mss
        _tls.sct = mss.mss()
    return _tls.sct


def grab(m: winapi.Monitor | None = None, cursor: bool = True):
    from PIL import Image, ImageDraw
    sct = _sct()
    if m is None:
        box = sct.monitors[0]
        region = {"left": box["left"], "top": box["top"], "width": box["width"], "height": box["height"]}
    else:
        region = {"left": m.left, "top": m.top, "width": m.width, "height": m.height}
    shot = sct.grab(region)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if cursor:
        x, y = winapi.cursor_pos()
        x -= region["left"]
        y -= region["top"]
        if 0 <= x < img.width and 0 <= y < img.height:
            d = ImageDraw.Draw(img)
            r = max(6, img.width // 220)
            d.ellipse((x - r, y - r, x + r, y + r), outline=(0, 229, 255), width=max(2, r // 3))
            d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 255, 255))
    return img


def to_jpeg(img, max_width: int = 1280, quality: int = 60) -> bytes:
    if img.width > max_width:
        h = int(img.height * max_width / img.width)
        img = img.resize((max_width, h))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=False)
    return buf.getvalue()


def screen_jpeg(n: int, max_width: int = 1280, quality: int = 60) -> bytes:
    return to_jpeg(grab(get_monitor(n)), max_width, quality)

# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool(core=True)
def list_screens() -> dict:
    """How many screens/monitors are connected, their numbers, sizes and which is the main one."""
    mons = monitors()
    act = active_screen(mons)
    return {
        "count": len(mons),
        "screens": [m.as_dict() for m in mons],
        "active_window_on_screen": act.index if act else None,
        "summary": ", ".join(m.describe() for m in mons),
    }


@tool(core=True)
def identify_screens(seconds: int = 3) -> str:
    """Flash a big number on every screen so the user can see which is screen 1, 2, 3...

    Args:
        seconds: how long to show the numbers
    """
    mons = monitors()
    payload = json.dumps([[m.index, m.left, m.top, m.width, m.height, m.primary] for m in mons])
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        alt = exe[:-10] + "pythonw.exe"
        exe = alt if os.path.exists(alt) else exe
    subprocess.Popen([exe, "-m", "jarvis.identify", payload, str(seconds)], cwd=str(config.ROOT),
                     creationflags=0x08000000 if sys.platform == "win32" else 0)
    n = len(mons)
    return f"You have {n} screen{'s' if n != 1 else ''}. I'm showing their numbers now."


@tool(core=True)
def move_window_to_screen(screen: int, window: str = "this") -> str:
    """Move a window to another screen (keeps maximized windows maximized).

    Args:
        screen: target screen number
        window: app/window name, or "this" for the active window
    """
    from .apps import find_windows
    mons = monitors()
    target = get_monitor(screen, mons)
    wins = find_windows(window)
    if not wins:
        return f"I can't find a window matching '{window}'."
    w = wins[0]
    winapi.move_window_to_monitor(w.hwnd, target, mons)
    winapi.focus_window(w.hwnd)
    return f"Moved {w.label()} to screen {screen}."


@tool(core=True)
def snap_window(position: Literal["left", "right", "top", "bottom", "top-left", "top-right",
                                  "bottom-left", "bottom-right", "center", "full"],
                window: str = "this", screen: int | None = None) -> str:
    """Snap a window to half/quarter of a screen, center it, or make it full screen.

    Args:
        position: where to put it
        window: app/window name, or "this" for the active window
        screen: screen number (default: the screen it is on now)
    """
    from .apps import find_windows
    mons = monitors()
    wins = find_windows(window)
    if not wins:
        return f"I can't find a window matching '{window}'."
    w = wins[0]
    target = get_monitor(screen, mons) if screen else (winapi.monitor_of_window(w.hwnd, mons) or mons[0])
    winapi.snap_window(w.hwnd, target, position)
    winapi.focus_window(w.hwnd)
    return f"Snapped {w.label()} to the {position} of screen {target.index}."


@tool()
def side_by_side(window_a: str, window_b: str, screen: int | None = None) -> str:
    """Put two windows side by side (left and right halves) on one screen.

    Args:
        window_a: app for the left half
        window_b: app for the right half
        screen: screen number (default: the active screen)
    """
    a = snap_window("left", window_a, screen)
    b = snap_window("right", window_b, screen)
    return a + " " + b


@tool(core=True)
def move_mouse_to_screen(screen: int) -> str:
    """Move the mouse pointer to the center of a screen.

    Args:
        screen: screen number
    """
    m = get_monitor(screen)
    winapi.set_cursor(*m.center)
    return f"Mouse is on screen {screen}."


@tool(core=True)
def take_screenshot(screen: int | None = None, allow_private: bool = False) -> str:
    """Save a screenshot to Pictures/JARVIS Screenshots. screen omitted = all screens together.

    Args:
        screen: screen number, or omit for every screen
        allow_private: set true only after explicit user confirmation on a private/sensitive window
    """
    fg = winapi.foreground_window()
    if block := _privacy_block(fg, allow_private):
        return block
    from .files import known_folders
    folder = os.path.join(known_folders().get("pictures", str(config.DATA)), "JARVIS Screenshots")
    os.makedirs(folder, exist_ok=True)
    img = grab(get_monitor(screen) if screen else None, cursor=False)
    name = f"Screenshot {datetime.now():%Y-%m-%d %H-%M-%S}{f' screen {screen}' if screen else ''}.png"
    path = os.path.join(folder, name)
    img.save(path)
    runtime.J and runtime.J.bus.publish("screenshot", path=path)
    return f"Screenshot saved to {path}"


_PRIVATE_WINDOW_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|dashlane|incognito|inprivate|private browsing|"
    r"\.env\b|windows security|credential manager|netbanking|online banking|authenticator)",
    re.I,
)


def is_private_window(w) -> bool:
    if not w:
        return False
    blob = f"{getattr(w, 'title', '') or ''} {getattr(w, 'process', '') or ''}"
    return bool(_PRIVATE_WINDOW_RE.search(blob))


def _privacy_block(w, allow_private: bool) -> str | None:
    if allow_private or not is_private_window(w):
        return None
    label = w.label() if hasattr(w, "label") else str(getattr(w, "title", "private window"))
    return (
        f"NEEDS_CONFIRMATION: '{label}' looks like a private or sensitive window. "
        "Ask the user to confirm before capturing or analysing this screen."
    )


def _vision(img, prompt: str, json_mode: bool = False, max_width: int = 1280, quality: int = 75) -> str:
    if runtime.J is None:
        raise RuntimeError("JARVIS is not running")
    return runtime.J.brain.vision(to_jpeg(img, max_width, quality), prompt, json_mode=json_mode)


@tool(core=True)
def describe_screen(question: str = "Describe what is on this screen.", screen: int | None = None,
                    allow_private: bool = False) -> str:
    """Look at a screen with AI vision: describe it, read text/errors, answer questions about it.

    Args:
        question: what to find out, e.g. "what does this error say?"
        screen: screen number (default: the screen with the active window)
        allow_private: set true only after explicit user confirmation on a private/sensitive window
    """
    fg = winapi.foreground_window()
    if block := _privacy_block(fg, allow_private):
        return block
    mons = monitors()
    m = get_monitor(screen, mons) if screen else (active_screen(mons) or mons[0])
    fg_note = ""
    if fg and isinstance(getattr(fg, "title", None), str) and fg.title:
        rect_info = ""
        if getattr(fg, "rect", None) and len(fg.rect) == 4:
            l, t, r, b = fg.rect
            rect_info = f", window_px=[{l - m.left},{t - m.top},{r - m.left},{b - m.top}]"
        fg_note = f"Active window: {fg.label()} (screen {m.index}, {m.width}x{m.height}{rect_info}). "
    ans = _vision(grab(m), question + " Include the visible app state and key interactive elements, concisely for a voice reply.", max_width=1600, quality=82)
    return fg_note + ans


@tool(core=True)
def locate_on_screen(targets: list[str], screen: int | None = None, window: str = "",
                     allow_private: bool = False) -> str:
    """Find multiple buttons, tools, swatches, fields or regions (with bounding boxes) in one vision call.

    Args:
        targets: list of element/region descriptions, e.g. ["Pencil tool", "red color", "drawing canvas"]
        screen: screen number (default: the screen with the target/active window)
        window: optional target app/window name to focus and verify before observing
        allow_private: set true only after explicit user confirmation on a private/sensitive window
    """
    if not targets:
        return "Provide at least one target description."
    tgt = winapi.resolve_target_window(window) if window else winapi.foreground_window()
    if block := _privacy_block(tgt, allow_private):
        return block
    if window and not tgt:
        return f"I can't find a window matching '{window}'."
    if window and tgt and not winapi.activate_and_verify(tgt.hwnd):
        return f"Could not focus {tgt.label()} before observing."
    mons = monitors()
    if screen:
        m = get_monitor(screen, mons)
    elif tgt and getattr(tgt, "hwnd", 0):
        m = winapi.monitor_of_window(tgt.hwnd, mons) or active_screen(mons) or mons[0]
    else:
        m = active_screen(mons) or mons[0]
    img = grab(m, cursor=False)
    items_txt = json.dumps(list(targets[:12]), ensure_ascii=False)
    prompt = (
        f"Locate each of these elements or regions on the screenshot: {items_txt}. "
        'Reply with ONLY a JSON object mapping each exact target string to '
        '{"found": true, "x": 500, "y": 300, "box": [x1, y1, x2, y2]} (all coordinates scaled 0-1000 '
        'relative to image width and height, where x,y is center and box is [left,top,right,bottom]) '
        'or {"found": false} if not visible.'
    )
    raw = _vision(img, prompt, json_mode=True)
    try:
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group())
    except Exception:
        return f"Vision gave an unclear answer: {raw[:200]}"
    out: dict = {"screen": m.index, "screen_size": [m.width, m.height], "results": {}}
    for t in targets[:12]:
        entry = data.get(t) if isinstance(data, dict) else None
        if not isinstance(entry, dict) or not entry.get("found"):
            out["results"][t] = {"found": False}
            continue
        try:
            nx, ny = float(entry["x"]), float(entry["y"])
        except (KeyError, TypeError, ValueError):
            out["results"][t] = {"found": False}
            continue
        if not (0 <= nx <= 1000 and 0 <= ny <= 1000):
            out["results"][t] = {"found": False}
            continue
        px = min(m.width - 1, max(0, int(nx / 1000.0 * m.width)))
        py = min(m.height - 1, max(0, int(ny / 1000.0 * m.height)))
        rec = {"found": True, "px": px, "py": py, "norm": [round(nx), round(ny)]}
        box = entry.get("box")
        if isinstance(box, (list, tuple)) and len(box) == 4:
            try:
                bx1, by1, bx2, by2 = [float(v) for v in box]
                rec["box_px"] = [
                    max(0, min(m.width - 1, int(bx1 / 1000.0 * m.width))),
                    max(0, min(m.height - 1, int(by1 / 1000.0 * m.height))),
                    max(0, min(m.width - 1, int(bx2 / 1000.0 * m.width))),
                    max(0, min(m.height - 1, int(by2 / 1000.0 * m.height))),
                ]
            except Exception:
                pass
        out["results"][t] = rec
    return json.dumps(out, ensure_ascii=False)


@tool(core=True)
def click_on_screen(target: str, screen: int | None = None, button: Literal["left", "right"] = "left",
                    double: bool = False, window: str = "") -> str:
    """Find a button, link, icon or text on screen with AI vision and click it.

    Args:
        target: what to click, e.g. "the Send button", "the search box", "YouTube logo"
        screen: screen number (default: the screen with the target/active window)
        button: mouse button
        double: double-click
        window: optional target app/window name to focus and verify before observing/clicking
    """
    tgt = winapi.resolve_target_window(window)
    if window and not tgt:
        return f"I can't find a window matching '{window}'."
    if not tgt or (hasattr(tgt, "is_alive") and not tgt.is_alive()):
        return "No active application window."
    if window and not winapi.activate_and_verify(tgt.hwnd):
        return f"Could not focus {tgt.label()} before clicking."
    initial = winapi.foreground_window()
    if not initial:
        return "No active application window."
    if initial.hwnd != tgt.hwnd:
        return "Active window changed. Observe again before clicking."
    if not window and winapi.is_jarvis_window(initial):
        return f"Active window is {initial.label()}, not a target application. Focus the target app or pass window."
    mons = monitors()
    if screen:
        m = get_monitor(screen, mons)
    elif window and getattr(tgt, "hwnd", 0):
        m = winapi.monitor_of_window(tgt.hwnd, mons) or active_screen(mons) or mons[0]
    else:
        m = active_screen(mons) or mons[0]
    if block := _privacy_block(initial,False):
        return block
    img = grab(m, cursor=False)
    prompt = (f'Find this on the screenshot: "{target}". Reply with ONLY JSON like '
              '{"found": true, "x": 512, "y": 300, "what": "short label"} where x and y are the CENTER '
              'of the element, scaled 0-1000 relative to the image width and height. '
              'If it is not visible reply {"found": false}.')
    raw = _vision(img, prompt, json_mode=True)
    try:
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group())
    except Exception:
        return f"Vision gave an unclear answer: {raw[:200]}"
    if not isinstance(data, dict) or not data.get("found"):
        return f"I can't see '{target}' on screen {m.index}."
    try:
        nx, ny = float(data["x"]), float(data["y"])
    except (KeyError, TypeError, ValueError):
        return "The vision answer had no usable coordinates. Observe again before clicking."
    if not (0 <= nx < 1000 and 0 <= ny < 1000):
        return "Invalid target coordinates."
    x = m.left + int(nx / 1000 * m.width)
    y = m.top + int(ny / 1000 * m.height)
    current = winapi.foreground_window()
    if not current or current.hwnd != initial.hwnd:
        return "Active window changed. Observe again before clicking."
    from ..fusion.verification import check_click, accessible, stable_frame, normalized
    try:
        check_click(initial,x,y,False)
        label = normalized(data.get("what"))
        if not label or label not in normalized(target):
            return "Did not click. The control name does not match the requested target."
        if not stable_frame(to_jpeg(img),to_jpeg(grab(m,cursor=False)),
                            dict(point=(x-m.left,y-m.top),size=(m.width,m.height))):
            return "Did not click. The layout changed."
        accessible(dict(point=(x,y),label=label),{})
    except Exception:
        return "Did not click. The current control could not be verified."
    winapi.set_cursor(x, y)
    time.sleep(0.08)
    after_move = winapi.foreground_window()
    if not after_move or after_move.hwnd != initial.hwnd:
        return "Active window changed. Observe again before clicking."
    try:
        check_click(initial,x,y)
    except Exception:
        return "Did not click. Focus or target changed."
    winapi.click(button, double)
    time.sleep(0.12)
    post = winapi.foreground_window()
    what = data.get("what") or target
    return f"Clicked {what} on screen {m.index}. Outcome not verified. Re-observe before reporting success."


