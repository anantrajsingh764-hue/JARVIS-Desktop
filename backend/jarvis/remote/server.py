"""Local web server: the phone remote, the HUD, live events (SSE) and the control API.

Security: every /api call needs the pairing token (shown as a QR code). The token lives in
data/secret.json; delete that file (or run main.py --new-token) to unlink all phones.
"""
from __future__ import annotations

import asyncio
import hmac
import io
import json
import logging
import socket
import threading
import time

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

from .. import config, winapi
from ..tools import registry

log = logging.getLogger("remote")
NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}


def lan_ips() -> list[str]:
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        import psutil
        for name, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family == socket.AF_INET and a.address.startswith("100.") and a.address not in ips:
                    second = int(a.address.split(".")[1])
                    if 64 <= second <= 127:  # Tailscale range
                        ips.append(a.address)
    except Exception:
        pass
    return ips or ["127.0.0.1"]


def create_app(j) -> Starlette:
    token = j.token

    def authed(request: Request) -> bool:
        t = request.headers.get("x-jarvis-token") or request.query_params.get("token") or ""
        return bool(t) and hmac.compare_digest(t, token)

    def deny() -> Response:
        return JSONResponse({"error": "not paired"}, status_code=401)

    # ---------------- pages ----------------
    async def index(request):
        return RedirectResponse("/remote")

    async def remote_page(request):
        return FileResponse(config.WEB / "remote.html", headers=NO_CACHE)

    async def hud_page(request):
        return FileResponse(config.WEB / "hud.html", headers=NO_CACHE)

    async def orb_page(request):
        return FileResponse(config.WEB / "orb.html", headers=NO_CACHE)

    async def icon(request):
        return FileResponse(config.WEB / "icon.svg", media_type="image/svg+xml")

    async def manifest(request):
        return JSONResponse({
            "name": "JARVIS Remote", "short_name": "JARVIS", "start_url": "/remote", "display": "standalone",
            "background_color": "#03080d", "theme_color": "#03080d",
            "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
        }, media_type="application/manifest+json")

    # ---------------- state & events ----------------
    async def state(request):
        if not authed(request):
            return deny()
        return JSONResponse(await run_in_threadpool(j.snapshot), headers=NO_CACHE)

    async def events(request: Request):
        if not authed(request):
            return deny()
        kind = "hud" if request.query_params.get("client") == "hud" else "phone"
        device = request.query_params.get("device", "")[:64]
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=300)
        sub = j.bus.subscribe(loop, q, levels=(kind == "hud" or request.query_params.get("levels") == "1"), kind=kind)
        if kind == "phone":
            ua = request.headers.get("user-agent", "")
            remote = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")
            threading.Thread(target=j.on_phone_connected, args=(device, ua, remote), daemon=True).start()

        async def gen():
            try:
                yield "retry: 2000\n\n"
                yield f"data: {json.dumps({'type': 'hello', 'state': j.bus.state}, default=str)}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                j.bus.unsubscribe(sub)
                if kind == "phone":
                    j.bus.publish("phones", count=j.bus.count("phone"))

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={**NO_CACHE, "X-Accel-Buffering": "no", "Connection": "keep-alive"})

    # ---------------- commands ----------------
    async def command(request: Request):
        if not authed(request):
            return deny()
        body = await request.json()
        text = str(body.get("text", "")).strip()[:2000]
        if not text:
            return JSONResponse({"reply": ""})
        source = body.get("source") if body.get("source") in ("phone", "hud") else "phone"
        speak = body.get("speak")
        reply = await run_in_threadpool(j.handle, text, source, speak if isinstance(speak, bool) else None)
        return JSONResponse({"reply": reply})

    async def action(request: Request):
        if not authed(request):
            return deny()
        body = await request.json()
        name = str(body.get("name", ""))
        args = body.get("args") or {}
        result = await run_in_threadpool(j.quick_action, name, args)
        return JSONResponse({"result": result})

    async def user_input(request: Request):
        if not authed(request):
            return deny()
        ev = await request.json()
        try:
            await run_in_threadpool(_do_input, j, ev)
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse({"ok": True})

    async def screen(request: Request):
        if not authed(request):
            return deny()
        from ..tools import screens
        n = int(request.path_params["n"])
        w = int(request.query_params.get("w", j.settings.remote.stream_width))
        q = int(request.query_params.get("q", j.settings.remote.stream_quality))
        try:
            data = await run_in_threadpool(screens.screen_jpeg, n, max(320, min(w, 2560)), max(20, min(q, 90)))
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=404)
        return Response(data, media_type="image/jpeg", headers=NO_CACHE)

    async def qr(request: Request):
        if not authed(request):
            return deny()
        import qrcode
        img = qrcode.make(j.pairing_url(), box_size=8, border=2)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png", headers=NO_CACHE)

    async def pair(request: Request):
        if not authed(request):
            return deny()
        return JSONResponse({"url": j.pairing_url(), "lan": j.lan_url(), "public": j.public_url}, headers=NO_CACHE)

    return Starlette(routes=[
        Route("/", index), Route("/remote", remote_page), Route("/hud", hud_page), Route("/orb", orb_page),
        Route("/icon.svg", icon), Route("/manifest.webmanifest", manifest),
        Route("/api/state", state), Route("/api/events", events),
        Route("/api/command", command, methods=["POST"]), Route("/api/action", action, methods=["POST"]),
        Route("/api/input", user_input, methods=["POST"]), Route("/api/screen/{n:int}.jpg", screen),
        Route("/api/qr.png", qr), Route("/api/pair", pair),
    ])


_drag = {"down": False}


def _do_input(j, ev: dict) -> None:
    t = ev.get("t")
    if t == "move":
        sp = float(ev.get("speed", 1.6))
        winapi.move_cursor_by(float(ev.get("dx", 0)) * sp, float(ev.get("dy", 0)) * sp)
    elif t == "click":
        winapi.click(ev.get("button", "left"), bool(ev.get("double")))
    elif t in ("down", "up"):
        winapi.mouse_button(ev.get("button", "left"), t == "down")
    elif t == "scroll":
        dy, dx = float(ev.get("dy", 0)), float(ev.get("dx", 0))
        if dy:
            winapi.scroll(dy)
        if dx:
            winapi.scroll(dx, horizontal=True)
    elif t == "key":
        winapi.press_keys(str(ev.get("keys", "")))
    elif t == "text":
        winapi.type_text(str(ev.get("text", ""))[:5000])
    elif t in ("tap", "point"):
        from ..tools import screens
        m = screens.get_monitor(int(ev.get("screen", 1)))
        x = m.left + int(min(max(float(ev.get("x", 0.5)), 0), 0.9999) * m.width)
        y = m.top + int(min(max(float(ev.get("y", 0.5)), 0), 0.9999) * m.height)
        winapi.set_cursor(x, y)
        if t == "tap":
            time.sleep(0.03)
            winapi.click(ev.get("button", "left"), bool(ev.get("double")))
    else:
        raise ValueError(f"unknown input type {t}")


class RemoteServer:
    def __init__(self, j):
        self.j = j
        self.port = int(j.settings.remote.port)
        self.server = None

    def start(self) -> None:
        import uvicorn
        app = create_app(self.j)
        cfg = uvicorn.Config(app, host="0.0.0.0", port=self.port, log_level="warning", access_log=False,
                             lifespan="off", timeout_keep_alive=30)
        self.server = uvicorn.Server(cfg)
        threading.Thread(target=self.server.run, daemon=True, name="remote-server").start()
        log.info("Remote control on http://%s:%d/remote", lan_ips()[0], self.port)

    def stop(self) -> None:
        if self.server:
            self.server.should_exit = True

