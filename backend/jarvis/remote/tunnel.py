"""Optional internet access for the phone remote via a free Cloudflare quick tunnel.

Install once:  winget install --id Cloudflare.cloudflared
Then set  remote.tunnel = "cloudflared"  in settings.toml. The address changes every start
(the QR code on the HUD always shows the current one). For a fixed address use Tailscale,
or a named Cloudflare tunnel and put its URL in remote.public_url.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading

log = logging.getLogger("tunnel")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def find_cloudflared() -> str | None:
    exe = shutil.which("cloudflared")
    if exe:
        return exe
    for p in (r"%ProgramFiles(x86)%\cloudflared\cloudflared.exe", r"%ProgramFiles%\cloudflared\cloudflared.exe",
              r"%LocalAppData%\Microsoft\WinGet\Links\cloudflared.exe"):
        p = os.path.expandvars(p)
        if os.path.isfile(p):
            return p
    return None


class Tunnel:
    def __init__(self, port: int, on_url):
        self.port = port
        self.on_url = on_url
        self.proc: subprocess.Popen | None = None

    def start(self) -> bool:
        exe = find_cloudflared()
        if not exe:
            log.warning("cloudflared not installed. Run: winget install --id Cloudflare.cloudflared")
            return False
        self.proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self.port}"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        threading.Thread(target=self._read, daemon=True, name="tunnel").start()
        return True

    def _read(self) -> None:
        found = False
        for line in self.proc.stdout:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m and not found:
                found = True
                log.info("Internet remote: %s", m.group(0))
                self.on_url(m.group(0))
        log.warning("cloudflared stopped")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

