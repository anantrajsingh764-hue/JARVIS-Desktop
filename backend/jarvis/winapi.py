"""Low-level Windows helpers built on ctypes: monitors, windows, keyboard and mouse.

Everything here is a no-op (or returns empty data) on non-Windows systems so the
rest of JARVIS can be imported and tested anywhere.
"""
from __future__ import annotations

import ctypes
import logging
import math
import re
import sys
import threading
import time
from dataclasses import dataclass, field

log = logging.getLogger("winapi")
IS_WIN = sys.platform == "win32"
_input_lock = threading.Lock()
_pressed_mouse_buttons: set[str] = set()
_pressed_keys: set[int] = set()

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:  # pragma: no cover
        dwmapi = None

    def _sig(fn, restype, *argtypes):
        fn.restype = restype
        fn.argtypes = list(argtypes)
        return fn

    HWND, LPARAM, BOOL, UINT, INT = wintypes.HWND, wintypes.LPARAM, wintypes.BOOL, wintypes.UINT, ctypes.c_int
    _sig(user32.GetForegroundWindow, HWND)
    _sig(user32.SetForegroundWindow, BOOL, HWND)
    _sig(user32.BringWindowToTop, BOOL, HWND)
    _sig(user32.ShowWindow, BOOL, HWND, INT)
    _sig(user32.IsWindowVisible, BOOL, HWND)
    _sig(user32.IsWindow, BOOL, HWND)
    _sig(user32.IsZoomed, BOOL, HWND)
    _sig(user32.IsIconic, BOOL, HWND)
    _sig(user32.GetWindowTextLengthW, INT, HWND)
    _sig(user32.GetWindowTextW, INT, HWND, wintypes.LPWSTR, INT)
    _sig(user32.GetClassNameW, INT, HWND, wintypes.LPWSTR, INT)
    _sig(user32.GetWindowLongW, ctypes.c_long, HWND, INT)
    _sig(user32.GetWindow, HWND, HWND, UINT)
    _sig(user32.GetWindowRect, BOOL, HWND, ctypes.POINTER(wintypes.RECT))
    _sig(user32.SetWindowPos, BOOL, HWND, HWND, INT, INT, INT, INT, UINT)
    _sig(user32.PostMessageW, BOOL, HWND, UINT, wintypes.WPARAM, LPARAM)
    _sig(user32.GetWindowThreadProcessId, wintypes.DWORD, HWND, ctypes.POINTER(wintypes.DWORD))
    _sig(user32.AttachThreadInput, BOOL, wintypes.DWORD, wintypes.DWORD, BOOL)
    _sig(user32.MonitorFromWindow, wintypes.HANDLE, HWND, wintypes.DWORD)
    _sig(user32.FindWindowW, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
    _sig(user32.SetCursorPos, BOOL, INT, INT)
    _sig(user32.GetCursorPos, BOOL, ctypes.POINTER(wintypes.POINT))
    _sig(user32.GetSystemMetrics, INT, INT)
    _sig(user32.GetAsyncKeyState, ctypes.c_short, INT)
    _sig(user32.LockWorkStation, BOOL)
    _sig(kernel32.GetCurrentThreadId, wintypes.DWORD)
    try:
        _sig(user32.SetWindowDisplayAffinity, BOOL, HWND, wintypes.DWORD)
    except AttributeError:  # pragma: no cover
        pass

# --------------------------------------------------------------------------
# DPI
# --------------------------------------------------------------------------

def enable_dpi_awareness() -> None:
    """Use real pixels on every monitor (needed for correct multi-screen maths)."""
    if not IS_WIN:
        return
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.restype = wintypes.BOOL
        fn.argtypes = [ctypes.c_void_p]
        if fn(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

# --------------------------------------------------------------------------
# Monitors
# --------------------------------------------------------------------------

@dataclass
class Monitor:
    index: int
    handle: int
    device: str
    name: str
    left: int
    top: int
    right: int
    bottom: int
    work: tuple
    primary: bool

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.width // 2, self.top + self.height // 2)

    def describe(self) -> str:
        tag = " (main)" if self.primary else ""
        return f"Screen {self.index}{tag}: {self.width}x{self.height}"

    def as_dict(self) -> dict:
        return {
            "index": self.index, "name": self.name, "primary": self.primary,
            "width": self.width, "height": self.height,
            "left": self.left, "top": self.top,
        }


def _device_number(device: str) -> int:
    m = re.search(r"(\d+)$", device or "")
    return int(m.group(1)) if m else 99


def list_monitors(order: str = "primary-first") -> list[Monitor]:
    if not IS_WIN:
        return []

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                    ("szDevice", wintypes.WCHAR * 32)]

    class DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                    ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                    ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

    handles: list[int] = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
                              ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def _cb(hmon, hdc, rect, data):
        handles.append(int(hmon or 0))
        return True

    cb = PROC(_cb)
    user32.EnumDisplayMonitors(None, None, cb, 0)
    getinfo = user32.GetMonitorInfoW
    getinfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFOEXW)]
    getinfo.restype = wintypes.BOOL
    mons = []
    for h in handles:
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not getinfo(h, ctypes.byref(mi)):
            continue
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(DISPLAY_DEVICEW)
        name = ""
        try:
            if user32.EnumDisplayDevicesW(mi.szDevice, 0, ctypes.byref(dd), 0):
                name = dd.DeviceString
        except Exception:
            pass
        r, w = mi.rcMonitor, mi.rcWork
        mons.append(Monitor(0, h, mi.szDevice, name or mi.szDevice, r.left, r.top, r.right, r.bottom,
                            (w.left, w.top, w.right, w.bottom), bool(mi.dwFlags & 1)))
    if order == "windows":
        mons.sort(key=lambda m: _device_number(m.device))
    elif order == "left-to-right":
        mons.sort(key=lambda m: (m.left, m.top))
    else:
        mons.sort(key=lambda m: (not m.primary, m.left, m.top))
    for i, m in enumerate(mons, 1):
        m.index = i
    return mons


def monitor_of_window(hwnd: int, monitors: list[Monitor]) -> Monitor | None:
    if not IS_WIN or not monitors:
        return None
    h = int(user32.MonitorFromWindow(hwnd, 2) or 0)  # MONITOR_DEFAULTTONEAREST
    for m in monitors:
        if m.handle == h:
            return m
    return monitors[0]


def monitor_at(x: int, y: int, monitors: list[Monitor]) -> Monitor | None:
    for m in monitors:
        if m.left <= x < m.right and m.top <= y < m.bottom:
            return m
    return monitors[0] if monitors else None

# --------------------------------------------------------------------------
# Windows (application windows)
# --------------------------------------------------------------------------

SKIP_TITLES = {"Program Manager", "Windows Input Experience", "Microsoft Text Input Application",
               "Settings", "NVIDIA GeForce Overlay", "JARVIS HUD"}
SKIP_CLASSES = {"Shell_TrayWnd", "Progman", "WorkerW", "Windows.UI.Core.CoreWindow"}


@dataclass
class Window:
    hwnd: int
    title: str
    process: str = ""
    pid: int = 0
    cls: str = ""
    rect: tuple = field(default_factory=tuple)

    @property
    def maximized(self) -> bool:
        return bool(IS_WIN and user32.IsZoomed(self.hwnd))

    @property
    def minimized(self) -> bool:
        return bool(IS_WIN and user32.IsIconic(self.hwnd))

    def is_alive(self) -> bool:
        return is_window_alive(self.hwnd)

    def label(self) -> str:
        app = self.process.removesuffix(".exe").removesuffix(".EXE") if self.process else ""
        return f"{self.title} [{app}]" if app else self.title


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _cloaked(hwnd) -> bool:
    if dwmapi is None:
        return False
    val = ctypes.c_int(0)
    try:
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        return False
    return val.value != 0


def _pid(hwnd) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _proc_name(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:
        return ""


def window_rect(hwnd: int) -> tuple:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def _frame_rect(hwnd: int) -> tuple:
    """Visible frame (without Windows 10/11's invisible resize borders)."""
    if dwmapi is not None:
        r = wintypes.RECT()
        try:
            if dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
                return (r.left, r.top, r.right, r.bottom)
        except Exception:
            pass
    return window_rect(hwnd)


def list_windows() -> list[Window]:
    if not IS_WIN:
        return []
    out: list[Window] = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _):
        h = int(hwnd or 0)
        try:
            if not user32.IsWindowVisible(h) or user32.GetWindow(h, 4):  # GW_OWNER
                return True
            title = _title(h)
            if not title or title in SKIP_TITLES:
                return True
            ex = user32.GetWindowLongW(h, -20)  # GWL_EXSTYLE
            if ex & 0x80 and not ex & 0x40000:  # tool window, not app window
                return True
            cls = _class(h)
            if cls in SKIP_CLASSES or _cloaked(h):
                return True
            pid = _pid(h)
            out.append(Window(h, title, _proc_name(pid), pid, cls, window_rect(h)))
        except Exception:
            pass
        return True

    user32.EnumWindows(PROC(_cb), 0)
    return out


def _window_from_hwnd(hwnd: int) -> Window:
    pid = _pid(hwnd)
    return Window(hwnd, _title(hwnd), _proc_name(pid), pid, _class(hwnd), window_rect(hwnd))


def is_window_alive(hwnd: int) -> bool:
    if not hwnd:
        return False
    if not IS_WIN:
        return True
    return bool(user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd))


def is_jarvis_window(win: Window | None) -> bool:
    if not win:
        return False
    raw = getattr(win, "title", None)
    if not isinstance(raw, str):
        return False
    t = raw.strip()
    return t in ("JARVIS HUD", "JARVIS Orb · Mini") or t.startswith("JARVIS Orb")


def is_shell_window(win: Window | None) -> bool:
    if not win:
        return False
    cls = getattr(win, "cls", None)
    title = getattr(win, "title", None)
    return (isinstance(cls, str) and cls in SKIP_CLASSES) or (
        isinstance(title, str) and title in (
            "Program Manager", "Windows Input Experience", "Microsoft Text Input Application"
        )
    )


def foreground_window() -> Window | None:
    if not IS_WIN:
        return None
    h = int(user32.GetForegroundWindow() or 0)
    if not h:
        return None
    return _window_from_hwnd(h)


def resolve_target_window(target: str = "", expected_hwnd: int | None = None) -> Window | None:
    """Resolve an explicit window name, hwnd, or the current foreground window."""
    if expected_hwnd:
        return _window_from_hwnd(expected_hwnd) if is_window_alive(expected_hwnd) else None
    q = (target or "").strip()
    if q and q.lower() not in ("this", "it", "this window", "the window", "current", "active",
                              "current window", "active window"):
        from .tools.apps import find_windows
        wins = find_windows(q)
        return wins[0] if wins else None
    return foreground_window()


def activate_and_verify(hwnd: int, timeout: float = 1.5) -> bool:
    """Focus hwnd and verify it actually becomes the foreground window."""
    if not hwnd:
        return False
    if not IS_WIN:
        return True
    if not user32.IsWindow(hwnd):
        return False
    if focus_window(hwnd):
        return True
    deadline = time.monotonic() + timeout
    retried = False
    while time.monotonic() < deadline:
        if int(user32.GetForegroundWindow() or 0) == hwnd:
            return True
        if not retried and deadline - time.monotonic() < timeout * 0.5:
            focus_window(hwnd)
            retried = True
        time.sleep(0.05)
    return int(user32.GetForegroundWindow() or 0) == hwnd


def verify_foreground(expected_hwnd: int | None = None, allow_jarvis: bool = False) -> tuple[bool, Window | None, str]:
    """Check that a real application window (and optionally expected_hwnd) is in front."""
    fg = foreground_window()
    if not fg:
        return False, None, "No active application window."
    if not allow_jarvis and is_jarvis_window(fg):
        return False, fg, f"Focus is on {fg.label()} instead of the target application."
    if is_shell_window(fg):
        return False, fg, f"Focus is on desktop/shell ({fg.label()}) instead of an application."
    if expected_hwnd is not None and fg.hwnd != expected_hwnd:
        return False, fg, f"Active window changed to {fg.label()}."
    return True, fg, ""


def focus_window(hwnd: int) -> bool:
    if not IS_WIN:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = user32.GetForegroundWindow()
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    try:
        if other and other != me:
            user32.AttachThreadInput(other, me, True)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    finally:
        if other and other != me:
            user32.AttachThreadInput(other, me, False)
    if int(user32.GetForegroundWindow() or 0) != hwnd:
        # Windows blocks focus stealing unless a key was just pressed: tap Alt.
        _key(0x12, False)
        _key(0x12, True)
        user32.SetForegroundWindow(hwnd)
    return int(user32.GetForegroundWindow() or 0) == hwnd


def show_window(hwnd: int, how: str) -> None:
    codes = {"minimize": 6, "maximize": 3, "restore": 9, "show": 5, "hide": 0}
    if IS_WIN:
        user32.ShowWindow(hwnd, codes[how])


def close_window(hwnd: int) -> None:
    if IS_WIN:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE


def set_window_rect(hwnd: int, x: int, y: int, w: int, h: int) -> None:
    """Place a window so its *visible* frame lands exactly on x, y, w, h."""
    if not IS_WIN:
        return
    wr, fr = window_rect(hwnd), _frame_rect(hwnd)
    dl, dt = fr[0] - wr[0], fr[1] - wr[1]
    dr, db = wr[2] - fr[2], wr[3] - fr[3]
    user32.SetWindowPos(hwnd, None, x - dl, y - dt, w + dl + dr, h + dt + db, 0x0004 | 0x0010 | 0x0040)


def move_window_to_monitor(hwnd: int, target: Monitor, monitors: list[Monitor]) -> None:
    if not IS_WIN:
        return
    was_max = bool(user32.IsZoomed(hwnd))
    if was_max or user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.05)
    src = monitor_of_window(hwnd, monitors) or target
    l, t, r, b = _frame_rect(hwnd)
    w, h = r - l, b - t
    sl, st, sr, sb = src.work
    tl, tt, tr, tb = target.work
    tw, th = tr - tl, tb - tt
    w, h = min(w, tw), min(h, th)
    # keep the same relative position on the new screen
    fx = (l - sl) / max(1, (sr - sl) - w) if (sr - sl) > w else 0.5
    fy = (t - st) / max(1, (sb - st) - h) if (sb - st) > h else 0.5
    fx, fy = min(max(fx, 0.0), 1.0), min(max(fy, 0.0), 1.0)
    x = tl + int((tw - w) * fx)
    y = tt + int((th - h) * fy)
    set_window_rect(hwnd, x, y, w, h)
    if was_max:
        time.sleep(0.05)
        user32.ShowWindow(hwnd, 3)


def snap_window(hwnd: int, target: Monitor, position: str) -> None:
    if not IS_WIN:
        return
    if position in ("full", "maximize", "maximized", "fullscreen"):
        if int(user32.MonitorFromWindow(hwnd, 2) or 0) != target.handle:
            user32.ShowWindow(hwnd, 9)
            l, t, r, b = target.work
            set_window_rect(hwnd, l + 50, t + 50, (r - l) // 2, (b - t) // 2)
        user32.ShowWindow(hwnd, 3)
        return
    if user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.05)
    l, t, r, b = target.work
    w, h = r - l, b - t
    hw, hh = w // 2, h // 2
    boxes = {
        "left": (l, t, hw, h), "right": (l + hw, t, w - hw, h),
        "top": (l, t, w, hh), "bottom": (l, t + hh, w, h - hh),
        "top-left": (l, t, hw, hh), "top-right": (l + hw, t, w - hw, hh),
        "bottom-left": (l, t + hh, hw, h - hh), "bottom-right": (l + hw, t + hh, w - hw, h - hh),
        "center": (l + w // 6, t + h // 8, w * 2 // 3, h * 3 // 4),
    }
    set_window_rect(hwnd, *boxes.get(position, boxes["center"]))


def hide_from_capture(hwnd: int) -> bool:
    """Exclude one of OUR windows from screenshots / screen sharing (Windows 10 2004+)."""
    if not IS_WIN or not hwnd:
        return False
    try:
        return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))  # WDA_EXCLUDEFROMCAPTURE
    except Exception:
        return False


def find_window(title: str) -> int:
    if not IS_WIN:
        return 0
    return int(user32.FindWindowW(None, title) or 0)

# --------------------------------------------------------------------------
# Keyboard & mouse (SendInput)
# --------------------------------------------------------------------------

if IS_WIN:
    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    _sig(user32.SendInput, UINT, UINT, ctypes.POINTER(INPUT), INT)

VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B, "cmd": 0x5B,
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "printscreen": 0x2C, "capslock": 0x14, "menu": 0x5D, "apps": 0x5D,
    "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD, "mute": 0xAD,
    "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1, "stop": 0xB2,
    "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
}
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B, 0x5D,
            0xAF, 0xAE, 0xAD, 0xB3, 0xB0, 0xB1, 0xB2}


def _send(inputs) -> None:
    if not IS_WIN or not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _kbd(vk=0, scan=0, flags=0):
    i = INPUT()
    i.type = 1
    i.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


def _key(vk: int, up: bool) -> None:
    if not IS_WIN:
        return
    flags = (0x0002 if up else 0) | (0x0001 if vk in EXTENDED else 0)
    _send([_kbd(vk, 0, flags)])


def vk_for(name: str) -> int | None:
    name = name.strip().lower().replace(" ", "")
    if name in VK:
        return VK[name]
    if len(name) == 1 and (name.isalpha() or name.isdigit()):
        return ord(name.upper())
    return None


def press_keys(combo: str) -> str:
    """Press a key combination like 'ctrl+shift+esc' or 'alt+tab' or 'enter'."""
    parts = [p for p in re.split(r"\s*\+\s*", combo.strip()) if p]
    vks = []
    for p in parts:
        v = vk_for(p)
        if v is None:
            raise ValueError(f"Unknown key '{p}'")
        vks.append(v)
    down: list[int] = []
    try:
        for v in vks:
            with _input_lock:
                _pressed_keys.add(v)
            _key(v, False)
            down.append(v)
            time.sleep(0.01)
    finally:
        for v in reversed(down):
            _key(v, True)
            with _input_lock:
                _pressed_keys.discard(v)
            time.sleep(0.01)
    return "+".join(parts)


def tap(vk: int) -> None:
    _key(vk, False)
    _key(vk, True)


def type_text(text: str, abort_if_changed_hwnd: int | None = None) -> None:
    """Type any text (any language / emoji) into the focused window."""
    if not IS_WIN:
        return

    def _check_fg():
        if abort_if_changed_hwnd is not None and int(user32.GetForegroundWindow() or 0) != abort_if_changed_hwnd:
            raise RuntimeError("Active window changed while typing.")

    _check_fg()
    # Send small per-character batches with a short yield so modern WinUI 3 controls
    # (e.g. Windows 11 Notepad) do not drop characters from rapid SendInput bursts.
    sent_chars = 0
    for ch in text:
        if sent_chars % 5 == 0:
            _check_fg()
        if ch == "\n":
            _send([_kbd(0x0D, 0, 0), _kbd(0x0D, 0, 2)])
        elif ch == "\t":
            _send([_kbd(0x09, 0, 0), _kbd(0x09, 0, 2)])
        else:
            data = ch.encode("utf-16-le")
            events = []
            for k in range(0, len(data), 2):
                unit = int.from_bytes(data[k:k + 2], "little")
                events += [_kbd(0, unit, 0x0004), _kbd(0, unit, 0x0004 | 0x0002)]
            _send(events)
        sent_chars += 1
        time.sleep(0.008)


def virtual_screen_bounds() -> tuple[int, int, int, int]:
    """Return (left, top, width, height) covering all connected monitors."""
    if not IS_WIN:
        return (0, 0, 1920, 1080)
    vx = int(user32.GetSystemMetrics(76))
    vy = int(user32.GetSystemMetrics(77))
    vw = int(user32.GetSystemMetrics(78)) or int(user32.GetSystemMetrics(0))
    vh = int(user32.GetSystemMetrics(79)) or int(user32.GetSystemMetrics(1))
    return (vx, vy, max(1, vw), max(1, vh))


def clamp_to_virtual_screen(x: int, y: int) -> tuple[int, int]:
    vx, vy, vw, vh = virtual_screen_bounds()
    return max(vx, min(vx + vw - 1, int(x))), max(vy, min(vy + vh - 1, int(y)))


def cursor_pos() -> tuple[int, int]:
    if not IS_WIN:
        return (0, 0)
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return (p.x, p.y)


def set_cursor(x: int, y: int) -> None:
    if not IS_WIN:
        return
    cx, cy = clamp_to_virtual_screen(int(x), int(y))
    vx, vy, vw, vh = virtual_screen_bounds()
    ax = int(round((cx - vx) * 65535 / max(1, vw - 1)))
    ay = int(round((cy - vy) * 65535 / max(1, vh - 1)))
    i = INPUT()
    i.type = 0
    i.u.mi = MOUSEINPUT(ax, ay, 0, 0x0001 | 0x8000 | 0x4000, 0, 0)
    _send([i])
    px, py = cursor_pos()
    if abs(px - cx) > 1 or abs(py - cy) > 1:
        user32.SetCursorPos(cx, cy)


def move_cursor_by(dx: float, dy: float) -> tuple[int, int]:
    x, y = cursor_pos()
    nx, ny = clamp_to_virtual_screen(x + int(round(dx)), y + int(round(dy)))
    set_cursor(nx, ny)
    return (nx, ny)


def _mouse(flags, data=0):
    i = INPUT()
    i.type = 0
    i.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
    return i


def click(button: str = "left", double: bool = False) -> None:
    if not IS_WIN:
        return
    down, up = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[button]
    seq = [_mouse(down), _mouse(up)]
    _send(seq)
    if double:
        time.sleep(0.05)
        _send(seq)


def mouse_button(button: str, pressed: bool) -> None:
    with _input_lock:
        if pressed:
            _pressed_mouse_buttons.add(button)
        else:
            _pressed_mouse_buttons.discard(button)
    if not IS_WIN:
        return
    down, up = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[button]
    _send([_mouse(down if pressed else up)])


def release_all_inputs() -> None:
    """Release any mouse buttons or keyboard keys currently held by JARVIS."""
    with _input_lock:
        buttons = list(_pressed_mouse_buttons)
        keys = list(_pressed_keys)
        _pressed_mouse_buttons.clear()
        _pressed_keys.clear()
    for b in buttons:
        try:
            if IS_WIN:
                _, up = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[b]
                _send([_mouse(up)])
        except Exception:
            pass
    for vk in reversed(keys):
        try:
            _key(vk, True)
        except Exception:
            pass


def user_intervened(expected_hwnd: int | None = None, expected_pos: tuple[int, int] | None = None,
                    tolerance: int = 75) -> str | None:
    """Detect Escape key press, unexpected window switch, or large manual cursor jump."""
    if not IS_WIN:
        return None
    try:
        if user32.GetAsyncKeyState(0x1B) & 0x8000:
            return "Manual Escape key intervention detected."
    except Exception:
        pass
    if expected_hwnd is not None and int(user32.GetForegroundWindow() or 0) != expected_hwnd:
        return "Active window changed during input."
    if expected_pos is not None:
        ax, ay = cursor_pos()
        if abs(ax - expected_pos[0]) > tolerance or abs(ay - expected_pos[1]) > tolerance:
            return "Manual cursor movement detected."
    return None


def drag_path(points: list[tuple[int, int]], button: str = "left", press_button: bool = True,
              step_delay: float = 0.012, expected_hwnd: int | None = None,
              cancel_event=None) -> tuple[bool, str]:
    """Move cursor smoothly along points, optionally holding button, with safety checks."""
    if not points:
        return False, "No points supplied."
    clamped = [clamp_to_virtual_screen(x, y) for x, y in points]
    # Build smooth interpolated points (~6 px spacing, max 350 steps per path)
    dense: list[tuple[int, int]] = [clamped[0]]
    for (x0, y0), (x1, y1) in zip(clamped, clamped[1:]):
        dist = math.hypot(x1 - x0, y1 - y0)
        segs = max(1, min(60, int(dist // 6) or 1))
        for k in range(1, segs + 1):
            t = k / segs
            dense.append(clamp_to_virtual_screen(round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t)))

    reason = user_intervened(expected_hwnd)
    if reason:
        return False, reason
    if cancel_event is not None and cancel_event.is_set():
        return False, "Cancelled."

    set_cursor(*dense[0])
    time.sleep(0.03)
    prev_pos = cursor_pos() if IS_WIN else dense[0]
    pressed = False
    try:
        if press_button:
            mouse_button(button, True)
            pressed = True
            time.sleep(0.03)
        for pt in dense[1:]:
            if cancel_event is not None and cancel_event.is_set():
                return False, "Cancelled."
            reason = user_intervened(expected_hwnd, expected_pos=prev_pos)
            if reason:
                return False, reason
            set_cursor(*pt)
            prev_pos = pt
            if step_delay > 0:
                time.sleep(step_delay)
        return True, ""
    finally:
        if pressed:
            mouse_button(button, False)
            time.sleep(0.02)


def scroll(clicks: float, horizontal: bool = False) -> None:
    """Positive = up (or right)."""
    if not IS_WIN:
        return
    amount = int(clicks * 120)
    _send([_mouse(0x1000 if horizontal else 0x0800, amount)])


def lock_workstation() -> None:
    if IS_WIN:
        user32.LockWorkStation()


def screen_off() -> None:
    if IS_WIN:
        user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)

