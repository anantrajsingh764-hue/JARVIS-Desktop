"""J.A.R.V.I.S. Mark II - start here.

    python main.py              # everything: voice, HUD, phone remote
    python main.py --no-voice   # no microphone (type in this window, the HUD or your phone)
    python main.py --no-hud
    python main.py --doctor     # check every part and tell you what's missing
    python main.py --new-token  # unlink all phones (new QR code)
"""
from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import time

from jarvis import config, winapi


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def console_loop(j) -> None:
    """Type commands straight into the terminal window too."""
    if not sys.stdin or not sys.stdin.isatty():
        return
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            return
        line = line.strip()
        if line:
            threading.Thread(target=j.handle, args=(line, "console"), daemon=True).start()


def main() -> int:
    ap = argparse.ArgumentParser(description="JARVIS Mark II")
    ap.add_argument("--no-voice", action="store_true", help="don't use the microphone")
    ap.add_argument("--no-hud", action="store_true", help="don't show the HUD window")
    ap.add_argument("--no-remote", action="store_true", help="don't start the phone remote server")
    ap.add_argument("--doctor", action="store_true", help="check the setup and exit")
    ap.add_argument("--new-token", action="store_true", help="unlink all phones and make a new QR code")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    winapi.enable_dpi_awareness()
    config.setup_logging(args.verbose)
    log = logging.getLogger("main")

    if args.new_token:
        config.reset_token()
        print("All phones unlinked. Start JARVIS and scan the new QR code.")
        return 0
    if args.doctor:
        from jarvis.doctor import run
        return run()

    settings = config.load_settings()
    port = int(settings.remote.port)
    if not args.no_remote and settings.remote.enabled and port_in_use(port):
        print(f"JARVIS already seems to be running (port {port} is busy). Close the other one first.")
        return 1

    print(r"""
     _   _    ____  __     __ ___  ____
    | | / \  |  _ \ \ \   / /|_ _|/ ___|     Mark II
 _  | |/ _ \ | |_) | \ \ / /  | | \___ \     ----------------------------
| |_| / ___ \|  _ <   \ V /   | |  ___) |    Say "Hey Jarvis" or type below
 \___/_/   \_\_| \_\   \_/   |___||____/     Ctrl+C to quit
""")
    from jarvis.app import Jarvis
    j = Jarvis(settings, args)
    j.start(voice=not args.no_voice, remote=not args.no_remote)
    if j.server:
        print(f"  Phone remote: scan the QR code on the HUD, or open {j.pairing_url()}\n")
    threading.Thread(target=console_loop, args=(j,), daemon=True, name="console").start()

    try:
        if settings.hud.enabled and not args.no_hud and j.server:
            from jarvis.hud import HUD
            j.hud = HUD(j)
            time.sleep(0.6)  # let the web server come up
            j.hud.run_blocking()
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        j.shutdown()
        log.info("Goodbye.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
