"""Optional phone push notifications (for alerts while the JARVIS phone page is closed).

* ntfy  (Android/iPhone app "ntfy", free): set alerts.ntfy_topic to a long random word.
* Bark  (iPhone): set alerts.bark_url to the URL the Bark app shows you.
"""
from __future__ import annotations

import logging
import threading
from urllib.parse import quote

import requests

log = logging.getLogger("notify")


def push(settings, title: str, body: str, priority: str = "default") -> None:
    a = settings.alerts

    def run():
        if a.ntfy_topic:
            try:
                requests.post(f"{a.ntfy_server.rstrip('/')}/{a.ntfy_topic}", data=body.encode("utf-8"),
                              headers={"Title": title.encode("utf-8"), "Priority": priority, "Tags": "robot"},
                              timeout=8)
            except Exception as e:
                log.debug("ntfy failed: %s", e)
        if a.bark_url:
            try:
                requests.get(f"{a.bark_url.rstrip('/')}/{quote(title)}/{quote(body)}", params={"group": "JARVIS"},
                             timeout=8)
            except Exception as e:
                log.debug("bark failed: %s", e)

    if a.ntfy_topic or a.bark_url:
        threading.Thread(target=run, daemon=True).start()

