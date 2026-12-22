"""The HUD: a small glowing orb that floats on top of everything (default), or the full panel.

Orb colours: blue = standby, green = listening, amber = thinking, violet = speaking (bigger, pulses
with the voice). Click it to talk, double-click for the full panel (chat, stats, phone QR), right-click
to stop. Drag it anywhere.

Uses pywebview (Edge WebView2, built into Windows 10/11); falls back to an Edge app window.
"""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
import time

from . import winapi

log = logging.getLogger("hud")
TITLE = "JARVIS HUD"
PANEL_SIZE = (390, 640)


def monitor_scale(m) -> float:
    """Windows display scaling of a monitor (1.0 = 100%, 1.5 = 150%...)."""
    if sys.platform != "win32" or m is None:
        return 1.0
    try:
        x, y = ctypes.c_uint(), ctypes.c_uint()
        ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(m.handle), 0, ctypes.byref(x), ctypes.byref(y))
        return max(1.0, x.value / 96.0)
    except Exception:
        return 1.0


def edge_exe() -> str | None:
    for p in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
              r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"):
        p = os.path.expandvars(p)
        if os.path.isfile(p):
            return p
    return None


class HUD:
    def __init__(self, j):
        self.j = j
        self.s = j.settings.hud
        self.orb = getattr(self.s, "style", "orb") != "panel"
        self.window = None
        self.native = None
        self.visible = True
        self.mode = "none"
        self.placed = False

    # ---------------- URLs ----------------
    def _base(self) -> str:
        return f"http://127.0.0.1:{self.j.settings.remote.port}"

    def url(self) -> str:
        if not self.orb:
            return f"{self._base()}/hud#token={self.j.token}"
        c = self.s
        colors = "".join(f"&{k}={str(getattr(c, k + '_color', '')).lstrip('#')}"
                         for k in ("idle", "listen", "think", "speak") if getattr(c, k + "_color", ""))
        return f"{self._base()}/orb#token={self.j.token}{colors}"

    def panel_url(self, pair: bool = False) -> str:
        return f"{self._base()}/hud#token={self.j.token}&panel=1" + ("&pair=1" if pair else "")

    # ---------------- geometry ----------------
    def _monitor(self):
        try:
            mons = winapi.list_monitors(self.j.settings.screens.order)
            return mons[min(max(int(self.s.screen), 1), len(mons)) - 1]
        except Exception:
            return None

    def _geometry(self, size: tuple[int, int] | None = None) -> tuple[int, int, int, int, float]:
        """Physical-pixel rectangle on the chosen screen, plus that screen's scale."""
        if size is None:
            size = (int(getattr(self.s, "orb_size", 130)),) * 2 if self.orb else (int(self.s.width), int(self.s.height))
        w, h = size
        m = self._monitor()
        if m is not None:
            l, t, r, b = m.work
            scale = monitor_scale(m)
        else:
            l, t, r, b, scale = 0, 0, 1920, 1080, 1.0
        pw, ph = int(w * scale), min(int(h * scale), (b - t) - 20)
        pad = int((6 if self.orb else 16) * scale)
        pos = self.s.position
        x = r - pw - pad if "right" in pos else l + pad
        y = b - ph - pad if "bottom" in pos else t + pad
        return x, y, pw, ph, scale

    # ---------------- main window ----------------
    def run_blocking(self) -> None:
        """Must run on the main thread. Returns when the HUD window is closed."""
        if self.orb and sys.platform == "win32":
            from .orb import NativeOrb
            c = self.s
            colors = {k: getattr(c, k + "_color", "") for k in ("idle", "listen", "think", "speak")}
            try:
                self.native = NativeOrb(self.j, self._geometry(), colors)
                self.mode = "native"
                self.native.run_blocking()
                self.mode = "closed"
                return
            except Exception as e:
                log.error("Glowing orb failed (%s); using the browser-based orb instead", e, exc_info=True)
                self.native = None
        x, y, pw, ph, scale = self._geometry()
        try:
            import webview
        except Exception as e:
            log.info("pywebview not available (%s); opening the HUD in an Edge app window", e)
            self._edge_app(self.url(), (x, y, pw, ph, scale))
            return
        lx, ly, lw, lh = int(x / scale), int(y / scale), int(pw / scale), int(ph / scale)
        if self.orb:
            kwargs = dict(width=lw, height=lh, x=lx, y=ly, frameless=True, on_top=True, easy_drag=False,
                          transparent=True, focus=False, resizable=False, min_size=(40, 40))
        else:
            kwargs = dict(width=lw, height=lh, x=lx, y=ly, frameless=True, on_top=True, easy_drag=False,
                          background_color="#03080d", resizable=True, min_size=(300, 360))
        try:
            self.window = webview.create_window(TITLE, self.url(), **kwargs)
        except TypeError:
            self.window = webview.create_window(TITLE, self.url(), width=lw, height=lh, x=lx, y=ly, on_top=True)
        self.mode = "webview"
        try:
            webview.start(self._after_start)
        except Exception as e:
            log.error("HUD window failed (%s); using an Edge app window", e)
            self.window = None
            self._edge_app(self.url(), (x, y, pw, ph, scale))
            return
        self.window = None
        self.mode = "closed"

    def _find(self) -> int:
        for _ in range(24):
            hwnd = winapi.find_window(TITLE)
            if hwnd:
                return hwnd
            time.sleep(0.25)
        return 0

    def _place(self) -> int:
        hwnd = self._find()
        if not hwnd:
            log.warning("HUD window not found")
            return 0
        x, y, pw, ph, scale = self._geometry()
        if sys.platform == "win32":
            winapi.user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), x, y, pw, ph, 0x0040 | 0x0010)  # topmost, no activate
        self.placed = True
        log.info("HUD %s at %s (display scale %.0f%%)", "orb" if self.orb else "panel", winapi.window_rect(hwnd),
                 scale * 100)
        return hwnd

    def _after_start(self) -> None:
        time.sleep(0.8)
        hwnd = self._place()
        if hwnd and self.s.hide_from_screenshots and winapi.hide_from_capture(hwnd):
            log.info("HUD hidden from screenshots and screen sharing")

    # ---------------- panel (chat, stats, QR) ----------------
    def _edge_app(self, url: str, geo: tuple) -> bool:
        if sys.platform != "win32":
            return False
        x, y, pw, ph, scale = geo
        exe = edge_exe()
        args = [f"--app={url}", f"--window-size={int(pw / scale)},{int(ph / scale)}",
                f"--window-position={int(x / scale)},{int(y / scale)}"]
        try:
            if exe:
                subprocess.Popen([exe, *args])
            else:
                import webbrowser
                webbrowser.open(url)
            return True
        except Exception as e:
            log.warning("Couldn't open the panel: %s", e)
            return False

    def open_panel(self, pair: bool = False) -> None:
        geo = self._geometry(PANEL_SIZE)
        if self.orb:  # open the panel just beside the orb
            ox, oy, opw, oph, scale = self._geometry()
            x, y, pw, ph, _ = geo
            x = ox - pw - int(8 * scale) if "right" in self.s.position else ox + opw + int(8 * scale)
            geo = (x, y, pw, ph, scale)
        self._edge_app(self.panel_url(pair), geo)

    # ---------------- show / hide ----------------
    def set_visible(self, show: bool) -> None:
        self.visible = show
        if self.native is not None:
            self.native.set_visible(show)
            return
        if self.window is not None:
            try:
                self.window.show() if show else self.window.hide()
            except Exception as e:
                log.debug("HUD show/hide failed: %s", e)
        elif show and self.mode in ("closed", "none"):
            self._edge_app(self.url() if not self.orb else self.panel_url(), self._geometry())

    def toggle(self) -> None:
        self.set_visible(not self.visible)

