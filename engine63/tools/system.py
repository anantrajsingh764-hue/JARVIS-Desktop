"""Laptop system control: volume, brightness, power, status, keyboard/mouse, clipboard."""
from __future__ import annotations

import datetime as dt
import logging
import os
import subprocess
import sys
import time
from typing import Literal

from .. import runtime, winapi
from .registry import tool

log = logging.getLogger("tools.system")
IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0


def _run(cmd: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          creationflags=NO_WINDOW, encoding="utf-8", errors="replace")

# ---------------------------------------------------------------------------
# Volume
# ---------------------------------------------------------------------------

def _endpoint():
    import comtypes
    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    from pycaw.pycaw import AudioUtilities
    dev = AudioUtilities.GetSpeakers()
    ep = getattr(dev, "EndpointVolume", None)  # pycaw >= 2024
    if ep is None:  # older pycaw
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import IAudioEndpointVolume
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        ep = cast(iface, POINTER(IAudioEndpointVolume))
    return ep


def get_volume() -> tuple[int | None, bool | None]:
    try:
        ep = _endpoint()
        return int(round(ep.GetMasterVolumeLevelScalar() * 100)), bool(ep.GetMute())
    except Exception as e:
        log.debug("volume read failed: %s", e)
        return None, None


@tool(core=True)
def set_volume(level: int | None = None, change: int | None = None, mute: bool | None = None) -> str:
    """Set, raise, lower, mute or unmute the laptop speaker volume.

    Args:
        level: exact volume from 0 to 100
        change: relative change in percent, e.g. 10 for louder or -10 for quieter
        mute: true to mute, false to unmute
    """
    try:
        ep = _endpoint()
        if mute is not None:
            ep.SetMute(1 if mute else 0, None)
            if mute:
                return "Muted."
        cur = ep.GetMasterVolumeLevelScalar() * 100
        new = cur
        if level is not None:
            new = level
        elif change is not None:
            new = cur + change
        new = max(0, min(100, new))
        if level is not None or change is not None:
            ep.SetMasterVolumeLevelScalar(new / 100.0, None)
            if new > 0:
                ep.SetMute(0, None)
        return f"Volume {int(round(new))} percent." if mute is None else f"Unmuted, volume {int(round(new))} percent."
    except Exception as e:
        log.info("pycaw unavailable (%s), using volume keys", e)
        if mute is not None:
            winapi.tap(0xAD)
            return "Toggled mute."
        steps = 5
        if change is not None:
            steps = max(1, abs(change) // 2)
            key = 0xAF if change > 0 else 0xAE
        elif level is not None:
            for _ in range(50):
                winapi.tap(0xAE)
            steps, key = level // 2, 0xAF
        else:
            key = 0xAF
        for _ in range(steps):
            winapi.tap(key)
        return "Volume adjusted."

# ---------------------------------------------------------------------------
# Brightness
# ---------------------------------------------------------------------------

@tool(core=True)
def set_brightness(level: int | None = None, change: int | None = None, screen: int | None = None) -> str:
    """Set or change screen brightness (works on the laptop screen; external monitors need DDC/CI).

    Args:
        level: exact brightness 0-100
        change: relative change, e.g. 20 or -20
        screen: screen number (omit for all screens)
    """
    import screen_brightness_control as sbc
    displays = [screen - 1] if screen else None
    results = []
    targets = displays if displays is not None else list(range(len(sbc.list_monitors()) or 1))
    for d in targets:
        try:
            cur = sbc.get_brightness(display=d)
            cur = cur[0] if isinstance(cur, list) else cur
            new = level if level is not None else (cur + (change or 0))
            new = max(0, min(100, int(new)))
            sbc.set_brightness(new, display=d)
            results.append(new)
        except Exception as e:
            log.debug("brightness display %s: %s", d, e)
    if not results:
        return "I couldn't change the brightness on that screen. External monitors need DDC/CI enabled."
    return f"Brightness {results[0]} percent."

# ---------------------------------------------------------------------------
# Power
# ---------------------------------------------------------------------------

@tool(core=True)
def lock_computer() -> str:
    """Lock the laptop (Windows lock screen)."""
    winapi.lock_workstation()
    return "Locked."


@tool()
def turn_off_screen() -> str:
    """Turn the display off without sleeping (move the mouse to wake it)."""
    threading_delay(0.6, winapi.screen_off)
    return "Turning the screen off."


def threading_delay(seconds: float, fn) -> None:
    import threading
    threading.Timer(seconds, fn).start()


@tool(core=True)
def power_action(action: Literal["sleep", "shutdown", "restart", "sign_out", "hibernate"],
                 confirmed: bool = False, delay_seconds: int = 15) -> str:
    """Sleep, shut down, restart, sign out or hibernate the laptop. Ask the user to confirm first.

    Args:
        action: what to do
        confirmed: must be true, only after the user clearly said yes
        delay_seconds: countdown before shutdown/restart so it can be cancelled
    """
    if not confirmed:
        return f"NEEDS_CONFIRMATION: ask the user to confirm they want to {action.replace('_', ' ')}."
    delay = max(0, min(int(delay_seconds), 600))
    if action == "sleep":
        def _sleep():
            import ctypes
            ctypes.windll.powrprof.SetSuspendState(False, True, False)
        threading_delay(2.5, _sleep)
        return "Going to sleep."
    if action == "hibernate":
        _run(["shutdown", "/h"])
        return "Hibernating."
    if action == "sign_out":
        threading_delay(2.5, lambda: _run(["shutdown", "/l"]))
        return "Signing out."
    flag = "/s" if action == "shutdown" else "/r"
    _run(["shutdown", flag, "/t", str(delay)])
    return f"{action.title()} in {delay} seconds. Say 'cancel shutdown' to stop it."


@tool(core=True)
def cancel_shutdown() -> str:
    """Cancel a pending shutdown or restart."""
    r = _run(["shutdown", "/a"])
    return "Shutdown cancelled." if r.returncode == 0 else "There was no shutdown pending."

# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

def battery() -> dict | None:
    try:
        import psutil
        b = psutil.sensors_battery()
    except Exception:
        return None
    if b is None:
        return None
    left = None
    if b.secsleft not in (None, -1, -2) and b.secsleft > 0 and not b.power_plugged:
        left = int(b.secsleft // 60)
    return {"percent": int(round(b.percent)), "plugged": bool(b.power_plugged), "minutes_left": left}


def quick_stats() -> dict:
    import psutil
    vm = psutil.virtual_memory()
    out = {"cpu": psutil.cpu_percent(interval=None), "ram": vm.percent, "battery": battery()}
    return out


@tool(core=True)
def get_system_status() -> dict:
    """Battery, CPU, memory, disk space, uptime and the busiest apps on the laptop."""
    import psutil
    vm = psutil.virtual_memory()
    st = {
        "cpu_percent": psutil.cpu_percent(interval=0.3),
        "memory_used_percent": vm.percent,
        "memory_free_gb": round(vm.available / 1e9, 1),
        "battery": battery(),
        "uptime_hours": round((time.time() - psutil.boot_time()) / 3600, 1),
    }
    disks = {}
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
            disks[p.mountpoint] = f"{u.free / 1e9:.0f} GB free of {u.total / 1e9:.0f} GB"
        except Exception:
            pass
    st["disks"] = disks
    procs = []
    for pr in psutil.process_iter(["name", "memory_info"]):
        try:
            procs.append((pr.info["memory_info"].rss, pr.info["name"]))
        except Exception:
            pass
    procs.sort(reverse=True)
    seen, top = set(), []
    for rss, name in procs:
        if name and name not in seen:
            seen.add(name)
            top.append(f"{name} ({rss / 1e6:.0f} MB)")
        if len(top) == 5:
            break
    st["top_memory_apps"] = top
    return st


@tool()
def get_battery() -> str:
    """Battery level and charging state."""
    b = battery()
    if not b:
        return "This computer doesn't report a battery."
    s = f"Battery at {b['percent']} percent"
    if b["plugged"]:
        s += ", plugged in" + (" and fully charged" if b["percent"] >= 99 else " and charging")
    elif b["minutes_left"]:
        h, m = divmod(b["minutes_left"], 60)
        s += f", about {h} hours {m} minutes left" if h else f", about {m} minutes left"
    return s + "."

# ---------------------------------------------------------------------------
# Keyboard, mouse, clipboard
# ---------------------------------------------------------------------------

GLOBAL_SHORTCUT_KEYS = frozenset({
    "win", "windows", "cmd", "printscreen",
    "volumeup", "volumedown", "volumemute", "mute",
    "playpause", "nexttrack", "prevtrack", "stop",
})


def _is_global_shortcut(keys: str) -> bool:
    parts = [p.strip().lower().replace(" ", "") for p in keys.split("+") if p.strip()]
    if not parts:
        return False
    if any(p in GLOBAL_SHORTCUT_KEYS for p in parts):
        return True
    return set(parts) == {"alt", "tab"} or set(parts) == {"alt", "shift", "tab"}


def _prepare_input_target(window: str = "") -> tuple[winapi.Window | None, str]:
    """Resolve and verify the foreground window before sending keyboard or mouse input."""
    wname = (window or "").strip()
    if wname:
        tgt = winapi.resolve_target_window(wname)
        if not tgt:
            return None, f"I can't find a window matching '{window}'."
        if not winapi.activate_and_verify(tgt.hwnd):
            return None, f"Could not focus {tgt.label()} before acting."
        ok, fg, err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
        return (fg, "") if ok else (None, err)

    ok, fg, err = winapi.verify_foreground()
    if not ok and fg is not None and winapi.is_jarvis_window(fg):
        brain = getattr(runtime.J, "brain", None) if runtime.J else None
        last_hwnd = getattr(brain, "last_target_hwnd", None)
        if last_hwnd and winapi.is_window_alive(last_hwnd) and winapi.activate_and_verify(last_hwnd):
            ok, fg, err = winapi.verify_foreground(last_hwnd)
    if not ok or fg is None:
        return None, (err or "No active application window.") + " Focus the target window or specify window."
    return fg, ""


@tool(core=True)
def type_text(text: str, press_enter: bool = False, window: str = "") -> str:
    """Type text into the verified foreground (or named) window/field (any language).

    Args:
        text: the text to type
        press_enter: press Enter afterwards
        window: optional target app/window name to focus and verify before typing
    """
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    brain=getattr(getattr(runtime,"J",None),"brain",None)
    if getattr(brain,"_typing61",None) and brain._typing61!=(tgt.hwnd,tgt.pid):
        return "Did not type: target changed."
    time.sleep(0.08)
    ok, fg, v_err = winapi.verify_foreground(tgt.hwnd)
    if not ok or not fg or fg.pid!=tgt.pid:
        return f"Did not type: {v_err or 'Target process changed.'}"
    try:
        winapi.type_text(text, abort_if_changed_hwnd=tgt.hwnd)
    except RuntimeError as e:
        return f"Typing aborted: {e}"
    if press_enter:
        ok2, _, v_err2 = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
        if not ok2:
            return f"Typed into {tgt.label()}, but did not press Enter: {v_err2}"
        winapi.tap(0x0D)
    return f"Typed into {tgt.label()}."


def _normalize_keys_arg(keys: str) -> list[str]:
    """Normalize key specs, accepting JSON/bracket lists like '["alt", "space"]' or '["ctrl+a", "delete"]'."""
    text = str(keys or "").strip()
    if text.startswith("[") and text.endswith("]"):
        import json as _json
        parts: list[str] = []
        try:
            parsed = _json.loads(text)
            if isinstance(parsed, (list, tuple)):
                parts = [str(p).strip() for p in parsed if str(p).strip()]
        except Exception:
            inner = text[1:-1].strip()
            parts = [p.strip().strip("\"'") for p in inner.split(",") if p.strip().strip("\"'")]
        if parts:
            # If any element is already a multi-key chord (e.g. "ctrl+a"), execute sequentially.
            if len(parts) > 1 and any("+" in p for p in parts):
                return parts
            return ["+".join(parts)]
    return [text] if text else []


@tool(core=True)
def press_keys(keys: str, window: str = "") -> str:
    """Press a keyboard shortcut, e.g. 'ctrl+c', 'alt+tab', 'win+d', 'enter', 'ctrl+shift+esc', 'f5'.

    Args:
        keys: keys joined with '+'
        window: optional target app/window name to focus and verify first
    """
    chords = _normalize_keys_arg(keys)
    if not chords:
        return "Specify keys to press."
    if not window and len(chords) == 1 and _is_global_shortcut(chords[0]):
        return f"Pressed {winapi.press_keys(chords[0])}."
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    pressed = []
    for i, chord in enumerate(chords):
        ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
        if not ok:
            return f"Did not press {chord}: {v_err}"
        pressed.append(winapi.press_keys(chord))
        if i < len(chords) - 1:
            time.sleep(0.05)
    return f"Pressed {', '.join(pressed)} in {tgt.label()}."


def _resolve_screen_xy(x: float, y: float, screen: int | None, tgt: winapi.Window,
                       coords: str = "pixels") -> tuple[tuple[int, int] | None, str]:
    """Convert pixel or 0-1000 normalized screen coordinates into virtual-desktop pixels."""
    from .screens import get_monitor, monitors
    mons = monitors()
    if screen is not None:
        m = get_monitor(screen, mons)
    elif getattr(tgt, "hwnd", 0) and mons:
        m = winapi.monitor_of_window(tgt.hwnd, mons) or mons[0]
    else:
        m = get_monitor(1, mons)
    fx, fy = float(x), float(y)
    if coords == "normalized":
        if not (0 <= fx <= 1000 and 0 <= fy <= 1000):
            return None, "Invalid target coordinates (normalized must be 0-1000)."
        px = m.left + min(m.width - 1, int(fx / 1000.0 * m.width))
        py = m.top + min(m.height - 1, int(fy / 1000.0 * m.height))
        return (px, py), ""
    if not (0 <= fx < m.width and 0 <= fy < m.height):
        return None, f"Invalid target coordinates (screen {m.index} size is {m.width}x{m.height})."
    return (m.left + int(round(fx)), m.top + int(round(fy))), ""


def _screen_pixel_snapshot(screen_idx: int):
    """Lightweight fast screen grab array for local pixel-change verification (no AI call)."""
    try:
        import numpy as np
        from .screens import get_monitor, grab
        m = get_monitor(screen_idx)
        return np.asarray(grab(m, cursor=False))
    except Exception:
        return None


def _count_pixel_diff(before, after) -> int | None:
    if before is None or after is None or before.shape != after.shape:
        return None
    try:
        import numpy as np
        return int(np.sum(np.any(np.abs(after.astype(np.int16) - before.astype(np.int16)) > 12, axis=2)))
    except Exception:
        return None


def _cancel_event():
    brain = getattr(runtime.J, "brain", None) if runtime.J else None
    return getattr(brain, "cancel_event", None)


@tool(core=True)
def move_mouse(x: int = 0, y: int = 0, relative: bool = False, screen: int | None = None,
               window: str = "", coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Move the mouse cursor to an absolute screen coordinate or by a relative pixel offset.

    Args:
        x: horizontal coordinate (or dx offset when relative=true)
        y: vertical coordinate (or dy offset when relative=true)
        relative: true to move relative to current cursor position, false for absolute position
        screen: screen number for absolute coordinates (default: target window's screen)
        window: optional target app/window name to verify/focus first
        coords: "pixels" (within screen) or "normalized" (0-1000 within screen)
    """
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
    if not ok:
        return f"Did not move mouse: {v_err}"
    if relative:
        nx, ny = winapi.move_cursor_by(x, y)
        return f"Moved cursor by ({x}, {y}) to ({nx}, {ny}) over {tgt.label()}."
    pt, cerr = _resolve_screen_xy(x, y, screen, tgt, coords)
    if cerr or pt is None:
        return cerr
    winapi.set_cursor(*pt)
    return f"Moved cursor to ({pt[0]}, {pt[1]}) over {tgt.label()}."


@tool(core=True)
def click_at(x: int, y: int, button: Literal["left", "right", "middle"] = "left",
             double: bool = False, screen: int | None = None, window: str = "",
             coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Click at exact (x, y) coordinates (from inspect_window_ui or locate_on_screen) in the verified window.

    Args:
        x: required horizontal coordinate
        y: required vertical coordinate
        button: mouse button
        double: double-click
        screen: screen number for x/y
        window: optional target app/window name to focus and verify first
        coords: "pixels" (within screen) or "normalized" (0-1000 within screen)
    """
    return mouse_click(button=button, double=double, x=x, y=y, screen=screen, window=window, coords=coords)


@tool(core=True)
def mouse_click(button: Literal["left", "right", "middle"] = "left", double: bool = False,
                x: int | None = None, y: int | None = None, screen: int | None = None,
                window: str = "", coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Click the mouse in the verified foreground window, optionally at x/y inside a screen.

    Args:
        button: mouse button
        double: double-click
        x: horizontal position within the screen (optional)
        y: vertical position within the screen (optional)
        screen: screen number for x/y
        window: optional target app/window name to focus and verify first
        coords: "pixels" (within screen) or "normalized" (0-1000 within screen)
    """
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    if x is not None and y is not None:
        pt, cerr = _resolve_screen_xy(x, y, screen, tgt, coords)
        if cerr or pt is None:
            return cerr
        winapi.set_cursor(*pt)
        time.sleep(0.05)
    elif window:
        return "Provide both x and y coordinates when clicking a target window, or use click_on_screen."
    ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
    if not ok:
        return f"Did not click: {v_err}"
    from ..fusion.verification import check_click
    try:
        px,py = pt if x is not None and y is not None else winapi.cursor_pos()
        check_click(tgt,px,py)
    except Exception:
        return "Did not click. Pointer, focus or window changed."
    winapi.click(button, double)
    return f"Clicked in {tgt.label()}. Outcome not verified. Re-observe before reporting success."


@tool(core=True)
def mouse_button(button: Literal["left", "right", "middle"] = "left",
                 action: Literal["down", "up"] = "down",
                 x: int | None = None, y: int | None = None, screen: int | None = None,
                 window: str = "", coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Press and hold ('down') or release ('up') a mouse button in the verified target window.

    Args:
        button: mouse button
        action: "down" to press and hold, "up" to release
        x: optional horizontal coordinate before pressing/releasing
        y: optional vertical coordinate before pressing/releasing
        screen: screen number for x/y
        window: optional target app/window name to verify first
        coords: "pixels" or "normalized" (0-1000)
    """
    if action == "up":
        winapi.mouse_button(button, False)
        return f"Released {button} mouse button."
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    if x is not None and y is not None:
        pt, cerr = _resolve_screen_xy(x, y, screen, tgt, coords)
        if cerr or pt is None:
            return cerr
        winapi.set_cursor(*pt)
        time.sleep(0.04)
    ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
    if not ok:
        return f"Did not press mouse button: {v_err}"
    winapi.mouse_button(button, True)
    return f"Pressed {button} mouse button in {tgt.label()}."


@tool(core=True)
def mouse_drag(start_x: int, start_y: int, end_x: int, end_y: int,
               button: Literal["left", "right"] = "left", screen: int | None = None,
               window: str = "", step_delay: float = 0.012,
               coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Press and drag smoothly from (start_x, start_y) to (end_x, end_y) in the verified window.

    Args:
        start_x: drag start horizontal coordinate
        start_y: drag start vertical coordinate
        end_x: drag end horizontal coordinate
        end_y: drag end vertical coordinate
        button: mouse button to hold while dragging
        screen: screen number (default: target window's screen)
        window: optional target app/window name to focus and verify first
        step_delay: delay in seconds per movement step
        coords: "pixels" (within screen) or "normalized" (0-1000 within screen)
    """
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    p1, err1 = _resolve_screen_xy(start_x, start_y, screen, tgt, coords)
    if err1 or p1 is None:
        return err1
    p2, err2 = _resolve_screen_xy(end_x, end_y, screen, tgt, coords)
    if err2 or p2 is None:
        return err2
    ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
    if not ok:
        return f"Did not drag: {v_err}"
    from .screens import monitors
    mons = monitors()
    scr_idx = screen or (winapi.monitor_of_window(tgt.hwnd, mons).index if getattr(tgt, "hwnd", 0) and mons else 1)
    snap_before = _screen_pixel_snapshot(scr_idx)
    try:
        done, reason = winapi.drag_path(
            [p1, p2], button=button, press_button=True,
            step_delay=max(0.0, min(0.05, float(step_delay))),
            expected_hwnd=tgt.hwnd, cancel_event=_cancel_event(),
        )
    finally:
        winapi.release_all_inputs()
    if not done:
        return f"Drag aborted in {tgt.label()}: {reason}"
    time.sleep(0.08)
    diff = _count_pixel_diff(snap_before, _screen_pixel_snapshot(scr_idx))
    diff_note = f" (visual change: ~{diff} px)" if diff is not None else ""
    return f"Dragged {button} mouse from ({start_x}, {start_y}) to ({end_x}, {end_y}) in {tgt.label()}.{diff_note}"


@tool(core=True)
def mouse_path(points: list[list[int]], press_button: bool = True,
               button: Literal["left", "right"] = "left", screen: int | None = None,
               window: str = "", step_delay: float = 0.012,
               coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Move the cursor continuously along a sequence of [x, y] points (e.g. shapes, polygons, curves).

    Args:
        points: list of [x, y] coordinates, at least 2 points (e.g. [[300,300],[500,300],[400,200],[300,300]])
        press_button: true to hold mouse button (drawing/selecting), false to hover/move only
        button: mouse button when press_button=true
        screen: screen number (default: target window's screen)
        window: optional target app/window name to focus and verify first
        step_delay: delay in seconds per movement step
        coords: "pixels" (within screen) or "normalized" (0-1000 within screen)
    """
    if not isinstance(points, list) or len(points) < 2:
        return "Provide at least 2 [x, y] points for mouse_path."
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    resolved: list[tuple[int, int]] = []
    for pt in points[:200]:
        if isinstance(pt, dict):
            px, py = pt.get("x"), pt.get("y")
        elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
            px, py = pt[0], pt[1]
        else:
            return f"Invalid point format: {pt}"
        rp, perr = _resolve_screen_xy(px, py, screen, tgt, coords)
        if perr or rp is None:
            return perr
        resolved.append(rp)
    ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
    if not ok:
        return f"Did not run mouse_path: {v_err}"
    from .screens import monitors
    mons = monitors()
    scr_idx = screen or (winapi.monitor_of_window(tgt.hwnd, mons).index if getattr(tgt, "hwnd", 0) and mons else 1)
    snap_before = _screen_pixel_snapshot(scr_idx) if press_button else None
    try:
        done, reason = winapi.drag_path(
            resolved, button=button, press_button=bool(press_button),
            step_delay=max(0.0, min(0.05, float(step_delay))),
            expected_hwnd=tgt.hwnd, cancel_event=_cancel_event(),
        )
    finally:
        winapi.release_all_inputs()
    if not done:
        return f"Path aborted in {tgt.label()}: {reason}"
    diff_note = ""
    if press_button:
        time.sleep(0.08)
        diff = _count_pixel_diff(snap_before, _screen_pixel_snapshot(scr_idx))
        if diff is not None:
            diff_note = f" (visual change: ~{diff} px)"
    return f"Completed {'drag ' if press_button else 'cursor '}path across {len(resolved)} points in {tgt.label()}.{diff_note}"


@tool(core=True)
def scroll(direction: Literal["up", "down", "left", "right"] = "down", amount: int = 5,
           window: str = "", x: int | None = None, y: int | None = None,
           screen: int | None = None, coords: Literal["pixels", "normalized"] = "pixels") -> str:
    """Scroll the verified foreground window, optionally positioning the cursor at (x, y) first.

    Args:
        direction: scroll direction
        amount: number of wheel notches
        window: optional target app/window name to focus and verify first
        x: optional horizontal coordinate before scrolling
        y: optional vertical coordinate before scrolling
        screen: screen number for x/y
        coords: "pixels" or "normalized" (0-1000)
    """
    tgt, err = _prepare_input_target(window)
    if err or tgt is None:
        return err
    if x is not None and y is not None:
        pt, cerr = _resolve_screen_xy(x, y, screen, tgt, coords)
        if cerr or pt is None:
            return cerr
        winapi.set_cursor(*pt)
        time.sleep(0.04)
    ok, _, v_err = winapi.verify_foreground(tgt.hwnd, allow_jarvis=winapi.is_jarvis_window(tgt))
    if not ok:
        return f"Did not scroll: {v_err}"
    sign = 1 if direction in ("up", "right") else -1
    winapi.scroll(sign * amount, horizontal=direction in ("left", "right"))
    return f"Scrolled {direction} in {tgt.label()}."


@tool()
def get_clipboard() -> str:
    """Read the text currently copied to the clipboard."""
    import pyperclip
    text = pyperclip.paste() or ""
    return text if text else "The clipboard is empty."


@tool()
def set_clipboard(text: str) -> str:
    """Copy text to the clipboard.

    Args:
        text: text to copy
    """
    import pyperclip
    pyperclip.copy(text)
    return "Copied to the clipboard."

# ---------------------------------------------------------------------------
# Windows settings
# ---------------------------------------------------------------------------

SETTINGS_PAGES = {
    "bluetooth": "bluetooth", "wifi": "network-wifi", "wi-fi": "network-wifi", "network": "network",
    "display": "display", "sound": "sound", "battery": "batterysaver", "power": "powersleep",
    "update": "windowsupdate", "windows update": "windowsupdate", "apps": "appsfeatures",
    "storage": "storagesense", "personalization": "personalization", "background": "personalization-background",
    "privacy": "privacy", "notifications": "notifications", "mouse": "mousetouchpad",
    "touchpad": "devices-touchpad", "keyboard": "keyboard", "language": "regionlanguage",
    "date": "dateandtime", "time": "dateandtime", "accounts": "yourinfo", "vpn": "network-vpn",
    "hotspot": "network-mobilehotspot", "night light": "nightlight", "accessibility": "easeofaccess",
    "magnifier": "easeofaccess-magnifier", "narrator": "easeofaccess-narrator", "camera": "privacy-webcam",
    "microphone": "privacy-microphone", "default apps": "defaultapps", "printers": "printers",
    "focus": "quiethours", "multitasking": "multitasking", "about": "about",
}


@tool()
def open_settings(page: str = "") -> str:
    """Open a Windows Settings page, e.g. bluetooth, wifi, display, sound, battery, update, apps, storage, night light.

    Args:
        page: which settings page
    """
    key = page.lower().strip()
    target = SETTINGS_PAGES.get(key) or next((v for k, v in SETTINGS_PAGES.items() if k in key), "")
    os.startfile(f"ms-settings:{target}")
    return f"Opened {page or 'Settings'} settings."


@tool()
def set_dark_mode(enabled: bool) -> str:
    """Switch Windows between dark mode and light mode.

    Args:
        enabled: true for dark mode, false for light mode
    """
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 0 if enabled else 1)
    return "Dark mode on." if enabled else "Light mode on."


@tool()
def empty_recycle_bin(confirmed: bool = False) -> str:
    """Permanently empty the Recycle Bin. Ask the user to confirm first.

    Args:
        confirmed: true only after the user said yes
    """
    if not confirmed:
        return "NEEDS_CONFIRMATION: ask the user to confirm emptying the Recycle Bin (this is permanent)."
    import ctypes
    ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)
    return "Recycle Bin emptied."


@tool()
def run_powershell(command: str, confirmed: bool = False) -> str:
    """Run a PowerShell command and return its output. Only for things no other tool can do. Ask the user first.

    Args:
        command: the PowerShell command
        confirmed: true only after the user approved this exact command
    """
    if not runtime.settings().safety.allow_shell:
        return "Shell commands are disabled. The user can enable them with allow_shell in settings.toml."
    if not confirmed:
        return f"NEEDS_CONFIRMATION: read the command to the user and ask for approval: {command}"
    r = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], timeout=60)
    out = (r.stdout or "") + (("\nERROR: " + r.stderr) if r.stderr.strip() else "")
    return out.strip()[:4000] or f"Done (exit code {r.returncode})."


@tool(core=True)
def get_time_and_date() -> str:
    """Current local time and date."""
    now = dt.datetime.now()
    return now.strftime("%A %d %B %Y, %I:%M %p").replace(" 0", " ")

