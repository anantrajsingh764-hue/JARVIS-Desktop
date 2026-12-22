"""The JARVIS orb: a small glowing dot drawn straight onto the desktop (true transparency, no window box).

It's a Windows "layered" window updated with per-pixel alpha, so only the glow is visible, clicks on the
see-through parts go to whatever is underneath, and nothing else is needed (no browser engine).

    blue = standby (tiny, breathing)   green = listening (ripples)   amber = thinking (spinning arc)
    violet = talking (biggest, pulses with the voice)               red blink = alarm ringing
Click: talk / interrupt.   Double-click: full panel.   Right-click: stop.   Drag: move it.
"""
from __future__ import annotations

import ctypes
import logging
import math
import sys
import threading
import time

import numpy as np

log = logging.getLogger("orb")

BASE_RADIUS = {"idle": 7.0, "listening": 12.0, "thinking": 10.0, "speaking": 15.0, "ringing": 12.0}


def _rgb(hex_color: str, fallback=(47, 140, 255)) -> np.ndarray:
    h = str(hex_color or "").lstrip("#")
    try:
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)
    except Exception:
        return np.array(fallback, dtype=np.float32)


class OrbRenderer:
    """Draws one animation frame as premultiplied BGRA (what Windows layered windows want)."""

    def __init__(self, size_px: int, scale: float, colors: dict[str, str]):
        self.S = int(size_px)
        self.scale = float(scale)
        self.colors = {
            "idle": _rgb(colors.get("idle", "#2f8cff")),
            "listening": _rgb(colors.get("listen", "#1fe08f")),
            "thinking": _rgb(colors.get("think", "#ffb02e")),
            "speaking": _rgb(colors.get("speak", "#a45cff")),
            "ringing": _rgb("#ff4d5e"),
        }
        c = (self.S - 1) / 2.0
        y, x = np.mgrid[0:self.S, 0:self.S].astype(np.float32)
        self.dx, self.dy = x - c, y - c
        self.dist = np.sqrt(self.dx ** 2 + self.dy ** 2)
        self.angle = np.arctan2(self.dy, self.dx)
        # fade everything out near the window edge so the glow never shows a hard cut
        edge = np.clip((c - self.dist) / (0.18 * self.S), 0, 1)
        self.edge = edge * edge * (3 - 2 * edge)
        self.r = BASE_RADIUS["idle"] * scale
        self.col = self.colors["idle"].copy()
        self._idle_cache: dict[int, bytes] = {}

    def frame(self, state: str, level: float, t: float) -> bytes:
        sc = self.scale
        target_col = self.colors.get(state, self.colors["idle"])
        target_r = BASE_RADIUS.get(state, 7.0) * sc
        settled = float(np.abs(target_col - self.col).max()) < 0.5 and abs(target_r - self.r) < 0.05
        self.col += (target_col - self.col) * 0.25                     # smooth colour change
        self.r += (target_r - self.r) * 0.22                           # smooth size change
        lvl = float(min(1.0, max(0.0, level)))
        r = self.r * (1 + 0.35 * lvl)
        col = self.col / 255.0
        breathe = 0.82 + 0.18 * math.sin(t * 2 * math.pi / 3.2) if state == "idle" else 1.0
        if state == "ringing" and int(t * 4) % 2:
            breathe = 0.35
        # standby frames only differ by the breathing: cache them so the idle orb costs ~no CPU
        cache_key = int(round(breathe * 60)) if state == "idle" and settled else None
        if cache_key is not None and cache_key in self._idle_cache:
            return self._idle_cache[cache_key]
        if state != "idle":
            self._idle_cache.clear()

        dist = self.dist
        out_a = np.zeros_like(dist)
        out_c = np.zeros(dist.shape + (3,), dtype=np.float32)

        def over(alpha, rgb):
            nonlocal out_a, out_c
            alpha = np.clip(alpha, 0, 1)
            src = alpha[..., None] * rgb
            out_c = src + out_c * (1 - alpha[..., None])
            out_a = alpha + out_a * (1 - alpha)

        # soft wide halo + tighter glow (gaussian falloff outside the core)
        halo_s = r * 2.0 + 6 * sc * lvl
        over(0.33 * breathe * np.exp(-(dist ** 2) / (2 * halo_s ** 2)), col)
        glow_s = r * 0.75 + 5 * sc * lvl + 1.5 * sc
        out_dist = np.maximum(dist - r * 0.85, 0)
        over((0.85 + 0.15 * lvl) * breathe * np.exp(-(out_dist ** 2) / (2 * glow_s ** 2)), col)

        w = max(0.9, 1.0 * sc)
        if state == "listening":  # two rings rippling outwards
            for k in (0.0, 0.5):
                p = ((t / 1.3) + k) % 1.0
                R = r + 3 * sc + p * 20 * sc
                over(0.7 * (1 - p) * np.exp(-((dist - R) ** 2) / (2 * w ** 2)), col)
        elif state == "thinking":  # rotating arc
            R = r + 6 * sc
            a0 = (t * 2 * math.pi / 0.9) % (2 * math.pi)
            da = np.angle(np.exp(1j * (self.angle - a0)))
            arc = np.clip(1 - np.abs(da) / (math.pi / 3.2), 0, 1)
            over(0.9 * arc * np.exp(-((dist - R) ** 2) / (2 * w ** 2)), col)

        # the core: white-hot highlight top-left, full colour, darker rim; anti-aliased edge
        inside = np.clip(r - dist + 0.7, 0, 1)
        hx, hy = -0.30 * r, -0.32 * r
        k = np.clip(np.sqrt((self.dx - hx) ** 2 + (self.dy - hy) ** 2) / (1.15 * r), 0, 1)[..., None]
        white = np.ones(3, dtype=np.float32)
        rim = col * 0.78
        core_rgb = np.where(k < 0.45, white + (col - white) * (k / 0.45), col + (rim - col) * ((k - 0.45) / 0.55))
        over(inside * min(1.0, 0.75 + 0.25 * breathe), core_rgb)

        a = out_a * self.edge
        c = out_c * self.edge[..., None]
        bgra = np.empty(dist.shape + (4,), dtype=np.uint8)
        bgra[..., 0] = np.clip(c[..., 2] * 255, 0, 255)
        bgra[..., 1] = np.clip(c[..., 1] * 255, 0, 255)
        bgra[..., 2] = np.clip(c[..., 0] * 255, 0, 255)
        bgra[..., 3] = np.clip(a * 255, 0, 255)
        data = bgra.tobytes()
        if cache_key is not None:
            self._idle_cache[cache_key] = data
        return data


# ---------------------------------------------------------------------------
# Windows layered window
# ---------------------------------------------------------------------------

class NativeOrb:
    TITLE = "JARVIS HUD"

    def __init__(self, j, geometry: tuple[int, int, int, int, float], colors: dict[str, str]):
        self.j = j
        self.x, self.y, w, h, self.scale = geometry
        self.S = int(min(w, h))
        self.renderer = OrbRenderer(self.S, self.scale, colors)
        self.state = "idle"
        self.level_target = 0.0
        self.level = 0.0
        self.ringing = False
        self.hwnd = 0
        self.visible = True
        self._drag = None
        self._ignore_up = False
        self._last = None
        self.t0 = time.time()
        j.bus.on(self._on_event)

    # events arrive from other threads: just store them
    def _on_event(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "state":
            self.state = ev.get("state", "idle")
        elif t == "level" and self.state in ("listening", "speaking"):
            self.level_target = max(self.level_target, min(1.0, float(ev.get("value", 0)) * 1.6))
        elif t == "ringing":
            self.ringing = bool(ev.get("on"))

    def _act(self, name: str) -> None:
        threading.Thread(target=self.j.quick_action, args=(name, {}), daemon=True).start()

    def set_visible(self, show: bool) -> None:
        self.visible = show
        if self.hwnd:
            self.user32.PostMessageW(self.hwnd, 0x8001, 1 if show else 0, 0)

    def run_blocking(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("the native orb needs Windows")
        from ctypes import wintypes as wt
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user32 = user32
        LRESULT = wt.LPARAM
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE),
                        ("hIcon", wt.HICON), ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                        ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                        ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                        ("biClrImportant", wt.DWORD)]

        class BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                        ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

        user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW.restype = wt.ATOM
        user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        user32.CreateWindowExW.restype = wt.HWND
        user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
        user32.GetMessageW.restype = wt.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
        user32.DispatchMessageW.restype = LRESULT
        user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        user32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]
        user32.SetTimer.restype = ctypes.c_size_t
        user32.KillTimer.argtypes = [wt.HWND, ctypes.c_size_t]
        user32.SetCapture.argtypes = [wt.HWND]
        user32.SetCapture.restype = wt.HWND
        user32.GetCapture.restype = wt.HWND
        user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        wt.UINT]
        user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
        user32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
        user32.LoadCursorW.restype = wt.HANDLE
        user32.GetDC.argtypes = [wt.HWND]
        user32.GetDC.restype = wt.HDC
        user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                               wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF,
                                               ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
        user32.UpdateLayeredWindow.restype = wt.BOOL
        gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
        gdi32.CreateCompatibleDC.restype = wt.HDC
        gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(BITMAPINFO), wt.UINT, ctypes.POINTER(ctypes.c_void_p),
                                           wt.HANDLE, wt.DWORD]
        gdi32.CreateDIBSection.restype = wt.HBITMAP
        gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
        gdi32.SelectObject.restype = wt.HGDIOBJ
        kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wt.HMODULE

        S = self.S
        hinst = kernel32.GetModuleHandleW(None)

        # ---- off-screen bitmap we draw into ----
        screen_dc = user32.GetDC(None)
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = S
        bmi.bmiHeader.biHeight = -S  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not hbmp or not bits.value:
            raise OSError("CreateDIBSection failed")
        gdi32.SelectObject(mem_dc, hbmp)
        blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, per-pixel alpha
        size = wt.SIZE(S, S)
        src_pt = wt.POINT(0, 0)

        def paint():
            now = time.time()
            self.level += (self.level_target - self.level) * 0.35
            self.level_target *= 0.88
            state = "ringing" if self.ringing else self.state
            if state not in BASE_RADIUS:
                state = "idle"
            data = self.renderer.frame(state, self.level if state in ("listening", "speaking") else 0.0, now - self.t0)
            if data is self._last:
                return  # nothing changed (cached standby frame)
            self._last = data
            ctypes.memmove(bits.value, data, len(data))
            user32.UpdateLayeredWindow(self.hwnd, screen_dc, None, ctypes.byref(size), mem_dc,
                                       ctypes.byref(src_pt), 0, ctypes.byref(blend), 2)  # ULW_ALPHA

        def cursor():
            p = wt.POINT()
            user32.GetCursorPos(ctypes.byref(p))
            return p.x, p.y

        def wndproc(hwnd, msg, wparam, lparam):
            try:
                if msg == 0x0113:  # WM_TIMER
                    if wparam == 1:
                        paint()
                    elif wparam == 2:  # single click confirmed (no double-click followed)
                        user32.KillTimer(hwnd, 2)
                        self._act("stop" if self.state == "speaking" else "listen")
                    return 0
                if msg == 0x0021:  # WM_MOUSEACTIVATE: never steal focus from your apps
                    return 3
                if msg == 0x0201:  # WM_LBUTTONDOWN
                    r = wt.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(r))
                    self._drag = (cursor(), (r.left, r.top), False)
                    user32.SetCapture(hwnd)
                    return 0
                if msg == 0x0200 and self._drag:  # WM_MOUSEMOVE while pressed
                    (cx, cy), (wx, wy), moving = self._drag
                    x, y = cursor()
                    if moving or abs(x - cx) + abs(y - cy) > 4:
                        self._drag = ((cx, cy), (wx, wy), True)
                        user32.SetWindowPos(hwnd, None, wx + x - cx, wy + y - cy, 0, 0, 0x0001 | 0x0004 | 0x0010)
                    return 0
                if msg == 0x0202:  # WM_LBUTTONUP
                    user32.ReleaseCapture()
                    moved = bool(self._drag and self._drag[2])
                    self._drag = None
                    if self._ignore_up:
                        self._ignore_up = False
                    elif not moved:
                        user32.SetTimer(hwnd, 2, 280, None)
                    return 0
                if msg == 0x0203:  # WM_LBUTTONDBLCLK
                    user32.KillTimer(hwnd, 2)
                    self._ignore_up = True
                    self._act("panel")
                    return 0
                if msg == 0x0205:  # WM_RBUTTONUP
                    self._act("stop")
                    return 0
                if msg == 0x8001:  # our show/hide request
                    user32.ShowWindow(hwnd, 4 if wparam else 0)
                    return 0
                if msg == 0x0002:  # WM_DESTROY
                    user32.PostQuitMessage(0)
                    return 0
            except Exception:
                log.exception("orb window error")
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = WNDPROC(wndproc)  # keep a reference or Windows calls freed memory
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = 0x0008  # CS_DBLCLKS
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32649))  # hand
        wc.lpszClassName = "JarvisOrb"
        if not user32.RegisterClassExW(ctypes.byref(wc)):
            raise OSError(f"RegisterClassEx failed ({ctypes.get_last_error()})")
        ex = 0x00080000 | 0x00000008 | 0x00000080 | 0x08000000  # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE
        self.hwnd = user32.CreateWindowExW(ex, "JarvisOrb", self.TITLE, 0x80000000, self.x, self.y, S, S,
                                           None, None, hinst, None)
        if not self.hwnd:
            raise OSError(f"CreateWindowEx failed ({ctypes.get_last_error()})")
        paint()
        user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        user32.SetTimer(self.hwnd, 1, 33, None)  # ~30 fps
        from . import winapi
        if getattr(self.j.settings.hud, "hide_from_screenshots", True) and winapi.hide_from_capture(self.hwnd):
            log.info("Orb hidden from screenshots and screen sharing")
        log.info("Orb ready at (%d, %d), %dpx", self.x, self.y, S)

        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

