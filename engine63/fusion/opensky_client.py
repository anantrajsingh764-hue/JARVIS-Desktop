"""Authenticated local IPC client for the Opensky 0.9.2 headless worker."""
from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import queue
import secrets
import shutil
import subprocess
import threading
import time
from typing import Callable

log = logging.getLogger("jarvis.fusion.opensky")

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class OpenskyConfig:
    node_exe: str = ""
    source_dir: str = ""
    worker_js: str = ""
    timeout_s: float = 25.0


def _discover_config() -> OpenskyConfig:
    node = shutil.which("node") or ""
    if not node:
        cand = Path(r"C:\Program Files\nodejs\node.exe")
        if cand.is_file():
            node = str(cand)
    src = os.environ.get("OPENSKY_SOURCE_DIR") or str(Path.home() / "Opensky-source")
    if not Path(src).is_dir():
        unpacked = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "opensky" / "resources" / "app.asar.unpacked"
        if unpacked.is_dir():
            src = str(unpacked)
    worker = str(Path(__file__).resolve().with_name("opensky_worker.js"))
    return OpenskyConfig(node_exe=node, source_dir=src, worker_js=worker)


class OpenskyClient:
    """Thread-safe JSON-RPC stdio client for Opensky's authenticated worker."""

    def __init__(
        self,
        config: OpenskyConfig | None = None,
        approval_cb: Callable[[list[dict]], bool] | None = None,
        transport=None,
    ) -> None:
        self.config = config or _discover_config()
        self.approval_cb = approval_cb
        self.verify_cb = None
        self._transport = transport  # Optional in-process mock for isolated tests
        self._token = secrets.token_hex(24)
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._restarted = False
        self._write_lock = threading.Lock()
        self._next_id = 1
        self._waiters: dict[int, queue.Queue] = {}
        self._reader: threading.Thread | None = None
        self._ready = False
        self._version = "0.9.2"
        self._pre_held_keys: list[int] = []
        self._last_error = ""

    @property
    def available(self) -> bool:
        if self._transport is not None:
            return bool(getattr(self._transport, "available", True))
        return bool(
            self.config.node_exe
            and Path(self.config.node_exe).is_file()
            and Path(self.config.source_dir).is_dir()
            and Path(self.config.worker_js).is_file()
        )

    @property
    def connected(self) -> bool:
        if self._transport is not None:
            return bool(getattr(self._transport, "connected", True))
        return self._proc is not None and self._proc.poll() is None and self._ready

    def status(self) -> dict:
        return {
            "available": self.available,
            "connected": self.connected,
            "version": self._version,
            "pre_held_keys": list(self._pre_held_keys),
            "last_error": self._last_error,
        }

    def ensure_started(self) -> bool:
        if self._transport is not None:
            self._ready = bool(getattr(self._transport, "available", True))
            if not self._ready:
                self._last_error = "Opensky transport unavailable."
            return self._ready
        with self._lock:
            if self._proc is not None and self._proc.poll() is None and self._ready:
                return True
            if not self.available:
                self._last_error = "Opensky source or Node.js runtime not found."
                return False
            if self._proc is not None:
                if self._restarted:
                    self._last_error = "Opensky restart limit reached. Restart the backend."
                    return False
                self._restarted = True
                log.warning("Recovering Opensky worker once. No action replay.")
            env = os.environ.copy()
            env["OPENSKY_FUSION_TOKEN"] = self._token
            env["OPENSKY_SOURCE_DIR"] = self.config.source_dir
            try:
                self._proc = subprocess.Popen(
                    [self.config.node_exe, self.config.worker_js],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env,
                    creationflags=_CREATE_NO_WINDOW,
                )
            except Exception as e:
                self._last_error = f"Failed to start Opensky worker: {e}"
                self._proc = None
                return False
            ready_q: queue.Queue = queue.Queue(maxsize=1)
            self._reader = threading.Thread(
                target=self._read_loop, args=(self._proc, ready_q), daemon=True
            )
            self._reader.start()
            try:
                first = ready_q.get(timeout=5.0)
                self._ready = bool(first.get("type") == "ready")
                self._version = str(first.get("opensky_version") or "0.9.2")
                self._last_error = "" if self._ready else "Opensky exited before the ready signal."
                return self._ready
            except Exception:
                self._last_error = "Opensky worker did not signal ready in time."
                self.close()
                return False

    def _read_loop(self, proc: subprocess.Popen, ready_q: queue.Queue) -> None:
        assert proc.stdout is not None
        signaled_ready = False
        try:
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if not signaled_ready and msg.get("type") == "ready":
                    signaled_ready = True
                    try:
                        ready_q.put_nowait(msg)
                    except queue.Full:
                        pass
                    continue
                if msg.get("type") in ("approval_request","verify_target"):
                    threading.Thread(
                        target=self._handle_approval_request, args=(msg,), daemon=True
                    ).start()
                    continue
                rid = msg.get("id")
                if rid is not None:
                    with self._lock:
                        waiter = self._waiters.pop(int(rid), None)
                    if waiter is not None:
                        waiter.put_nowait(msg)
        finally:
            if not signaled_ready:
                try: ready_q.put_nowait({})
                except queue.Full: pass
            with self._lock:
                if self._proc is not proc:
                    return
                self._ready = False
                waiters = list(self._waiters.values())
                self._waiters.clear()
            for w in waiters:
                try:
                    w.put_nowait({"ok": False, "error": "Opensky worker exited."})
                except Exception:
                    pass

    def _handle_approval_request(self, msg: dict) -> None:
        approval_id = msg.get("approval_id", "")
        steps = msg.get("steps") or []
        approved = False
        callback = self.verify_cb if msg.get("type")=="verify_target" else self.approval_cb
        if callback is not None:
            try:
                approved = bool(callback(steps))
            except Exception:
                approved = False
        try:
            self._send_raw(
                {
                    "id": self._alloc_id(),
                    "token": self._token,
                    "method": "approve_reply",
                    "params": {"approval_id": approval_id, "approved": approved},
                }
            )
        except Exception:
            pass

    def _alloc_id(self) -> int:
        with self._lock:
            rid = self._next_id
            self._next_id += 1
            return rid

    def _send_raw(self, payload: dict) -> None:
        if self._proc is None or self._proc.stdin is None or self._proc.poll() is not None:
            raise RuntimeError("Opensky worker is not running.")
        data = json.dumps(payload, separators=(",", ":")) + "\n"
        with self._write_lock:
            self._proc.stdin.write(data)
            self._proc.stdin.flush()

    def call(self, method: str, params: dict | None = None, timeout: float | None = None) -> dict:
        if self._transport is not None:
            res = self._transport.call(method, params or {})
            if "pre_held_keys" in res:
                self._pre_held_keys = list(res["pre_held_keys"])
            if not res.get("ok"):
                self._last_error = str(res.get("error") or "")
            return res

        if method in ("execute_steps","cancel") and not self.connected:
            return {"ok":False,"error":"Opensky disconnected. Re-observe before input."}
        if method not in ("execute_steps","cancel") and not self.ensure_started():
            return {"ok": False, "error": self._last_error or "Opensky unavailable."}
        rid = self._alloc_id()
        waiter: queue.Queue = queue.Queue(maxsize=1)
        with self._lock:
            self._waiters[rid] = waiter
        try:
            self._send_raw(
                {
                    "id": rid,
                    "token": self._token,
                    "method": method,
                    "params": params or {},
                }
            )
            res = waiter.get(timeout=float(timeout or self.config.timeout_s))
            if "pre_held_keys" in res:
                self._pre_held_keys = list(res["pre_held_keys"])
            if not res.get("ok"):
                self._last_error = str(res.get("error") or "")
            else:
                self._last_error = ""
            return res
        except queue.Empty:
            with self._lock:
                self._waiters.pop(rid, None)
            if method == "execute_steps":
                self.close()
            self._last_error = f"Opensky {method} timed out."
            return {"ok": False, "error": self._last_error}
        except Exception as e:
            with self._lock:
                self._waiters.pop(rid, None)
            self._last_error = str(e)
            return {"ok": False, "error": self._last_error}

    def ping(self) -> dict:
        return self.call("ping", timeout=5.0)

    def observe(self, include_image: bool = True) -> dict:
        return self.call("observe", {"include_image": include_image}, timeout=18.0)

    def execute_steps(self, steps: list[dict], pre_approved: bool = False, expected=None) -> dict:
        return self.call(
            "execute_steps",
            {"steps": steps, "pre_approved": bool(pre_approved),
             "target": {k:expected[k] for k in ("identity","rect","bounds","cursor")} if expected else None},
            timeout=max(self.config.timeout_s, 30.0),
        )

    def cancel(self) -> dict:
        if self._transport is not None:
            return self._transport.call("cancel", {})
        if not self.connected:
            return {"ok": True, "cancelled": True}
        return self.call("cancel", timeout=3.0)

    def close(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._ready = False
        if proc is None:
            return
        try:
            if proc.stdin and proc.poll() is None:
                proc.stdin.write(
                    json.dumps(
                        {"id": 0, "token": self._token, "method": "shutdown"}
                    )
                    + "\n"
                )
                proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=1)
            except Exception:
                pass

