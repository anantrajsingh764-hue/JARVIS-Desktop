"""Local ADB control for the verified YPT Day and Timer screens."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
from threading import Lock, Timer
from typing import Callable
from time import sleep
import xml.etree.ElementTree as ET

PACKAGE = "com.pallo.passiontimerscoped"
DUMP = "/data/local/tmp/jarvis-ypt.xml"
CLOCK = r"\d+:[0-5]\d:[0-5]\d"
SUBJECTS = {
    "physics": ("Physics",),
    "chemistry": ("Chemistry",),
    "math": ("Mathamatics", "Mathematics", "Maths"),
    "maths": ("Mathamatics", "Mathematics", "Maths"),
    "mathematics": ("Mathamatics", "Mathematics", "Maths"),
    "mathamatics": ("Mathamatics", "Mathematics", "Maths"),
}
_CONTROL = Lock()


class YPTError(Exception):
    pass


def parse_command(text: str) -> tuple[str, str] | None:
    text = re.sub(r"[,.!?]+", " ", text.lower())
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^(?:(?:hey|okay|ok) )?jarvis ", "", text)
    text = re.sub(r"^please | please$", "", text)
    if text == "stop ypt and turn off the light":
        return ("stop_study", "")
    if match := re.fullmatch(r"start (.+) in ypt with study lighting", text):
        return ("start_study", match[1])
    if text in ("stop ypt", "end ypt", "ypt band kar do", "ypt stop"):
        return ("stop", "")
    if text in ("ypt status", "check ypt", "is ypt running"):
        return ("status", "")
    match = re.fullmatch(r"start (?:ypt (.+)|(.+) in ypt)", text)
    if match:
        return ("start", match[1] or match[2])
    return None


def _adb_path() -> str:
    configured = os.environ.get("JARVIS_ADB_PATH")
    default = Path.home() / "Downloads/platform-tools-latest-windows/platform-tools/adb.exe"
    candidate = configured or shutil.which("adb") or str(default)
    if not Path(candidate).is_file():
        raise YPTError("ADB was not found. Set JARVIS_ADB_PATH to your adb.exe.")
    return candidate


def _run(adb: str, *args: str) -> str:
    try:
        result = subprocess.run(
            [adb, *args], capture_output=True, encoding="utf-8", errors="replace",
            timeout=14, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise YPTError("ADB did not respond. Check the tablet connection.") from exc
    if result.returncode:
        raise YPTError("ADB could not reach the tablet. Check USB debugging and authorization.")
    return result.stdout


# YPT wireless reconnect v1
def _our_tablet(serial):
    from hashlib import sha256
    expected = os.environ.get("JARVIS_YPT_DEVICE_SHA256", "").strip().lower()
    if not serial.strip() or not re.fullmatch(r"[0-9a-f]{64}", expected):
        return False
    return sha256(serial.strip().encode()).hexdigest() == expected


def _local_endpoint(endpoint):
    from ipaddress import IPv4Address
    host, sep, port = endpoint.partition(":")
    if not sep or not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        return False
    try:
        a,b,*_ = IPv4Address(host).packed
    except ValueError:
        return False
    return a == 10 or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)


def _find_transport(adb):
    for row in _run(adb, "devices").splitlines():
        parts = row.split()
        if len(parts) < 2 or parts[1] != "device":
            continue
        name = parts[0]
        if _our_tablet(name):
            return name
        service = re.fullmatch(r"adb-([A-Za-z0-9]+)-[\w-]+\._adb-tls-connect\._tcp\.?", name)
        if not _local_endpoint(name) and not (service and _our_tablet(service[1])):
            continue
        try:
            if _our_tablet(_run(adb, "-s", name, "shell", "getprop", "ro.serialno")):
                return name
        except YPTError:
            continue
    return None


def _discover_target(adb):
    found = set()
    for row in _run(adb, "mdns", "services").splitlines():
        parts = row.split()
        if len(parts) != 3 or parts[1].rstrip(".") != "_adb-tls-connect._tcp":
            continue
        match = re.fullmatch(r"adb-([A-Za-z0-9]+)-[\w-]+", parts[0])
        if match and _our_tablet(match[1]) and _local_endpoint(parts[2]):
            found.add(parts[2])
    return next(iter(found)) if len(found) == 1 else None


def _serial(adb: str) -> str:
    tried = False
    for attempt in range(4):
        if name := _find_transport(adb):
            return name
        if not tried and attempt in (0, 2):
            try:
                if endpoint := _discover_target(adb):
                    tried = True
                    _run(adb, "connect", endpoint)
            except YPTError:
                pass
        if attempt < 3:
            sleep(0.8)
    raise YPTError("Tablet offline.")


@dataclass(frozen=True)
class Node:
    label: str
    clickable: bool
    bounds: tuple[int, int, int, int]

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.bounds
        return ((left + right) // 2, (top + bottom) // 2)


def _nodes(raw: str) -> list[Node]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise YPTError("Could not read the current YPT screen.") from exc
    if any(e.get("package") not in (PACKAGE, "com.android.systemui") for e in root.iter("node")):
        return []
    items = []
    for element in root.iter("node"):
        if element.get("package") != PACKAGE:
            continue
        box = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", element.get("bounds", ""))
        if box:
            label = " ".join((element.get("content-desc") or element.get("text") or "").split())
            items.append(Node(label, element.get("clickable") == "true", tuple(map(int, box.groups()))))
    return items


def _read(adb: str, serial: str) -> list[Node]:
    base = ("-s", serial)
    result = _run(adb, *base, "shell", "uiautomator", "dump", DUMP)
    if "dumped to:" not in result.lower():
        raise YPTError("The tablet did not provide a fresh screen. Unlock it and open YPT.")
    try:
        return _nodes(_run(adb, *base, "exec-out", "cat", DUMP))
    finally:
        try:
            _run(adb, *base, "shell", "rm", "-f", DUMP)
        except YPTError:
            pass


def _wake_tablet(adb: str, serial: str) -> None:
    base = ("-s", serial, "shell")
    _run(adb, *base, "input", "keyevent", "KEYCODE_WAKEUP")
    sleep(0.7)
    # Android retains responsibility for authentication if the device is locked.
    _run(adb, *base, "wm", "dismiss-keyguard")


def _open_ypt(adb: str, serial: str) -> list[Node]:
    base = ("-s", serial, "shell")
    activity = _run(
        adb, *base, "cmd", "package", "resolve-activity", "--brief",
        "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", "-p", PACKAGE,
    )
    component = next(
        (line.strip() for line in activity.splitlines()
         if re.fullmatch(re.escape(PACKAGE) + r"/[.A-Za-z0-9_$]+", line.strip())),
        "",
    )
    if not component:
        raise YPTError("Could not find the YPT launcher on this tablet.")
    result = _run(adb, *base, "am", "start", "-W", "-n", component)
    if re.search(r"(?im)^(?:error|exception|status:\s*timeout)", result):
        raise YPTError("Android could not open YPT.")
    for attempt in range(2):
        nodes = _read(adb, serial)
        if nodes:
            return nodes
        if attempt == 0:
            sleep(0.7)
    return []


def _subject_match(label: str, subject: str) -> bool:
    return label.casefold() in {name.casefold() for name in SUBJECTS[subject]}


def _running(nodes: list[Node]) -> tuple[str, Node] | None:
    labels = [n for n in nodes if n.label == "Current focus time"]
    if len(labels) != 1 or not any(n.label == "Timer" for n in nodes):
        return None
    focus = labels[0]
    subjects = [
        n for n in nodes if not n.clickable and n.bounds[3] <= focus.bounds[1]
        and any(n.label.casefold() == name.casefold() for names in SUBJECTS.values() for name in names)
    ]
    clocks = [
        n for n in nodes if n.clickable and re.fullmatch(CLOCK, n.label)
        and -8 <= n.bounds[1] - focus.bounds[3] <= 2 * (focus.bounds[3] - focus.bounds[1])
        and (abs(n.bounds[0] - focus.bounds[0]) <= focus.bounds[3] - focus.bounds[1]
             or abs(n.center[0] - focus.center[0]) <= 100)
    ]
    # In landscape the focus clock can shift away from the label.
    # Require the adjacent pause button and a unique clock in the focus card.
    if not clocks and len(subjects) == 1:
        for n in nodes:
            if not (n.clickable and re.fullmatch(CLOCK, n.label)
                    and focus.bounds[1] <= n.center[1] <= focus.bounds[3] + 150):
                continue
            try:
                _stop_button(nodes, n)
            except YPTError:
                continue
            clocks.append(n)
    if len(subjects) != 1 or len(clocks) != 1:
        return None
    return subjects[0].label, clocks[0]


def _day_rows(nodes: list[Node]) -> list[Node]:
    if not any(n.label == "Day" and n.clickable for n in nodes):
        return []
    return [n for n in nodes if n.clickable and re.fullmatch(r".+ " + CLOCK, n.label)]


def _stop_button(nodes: list[Node], clock: Node) -> Node:
    width = clock.bounds[3] - clock.bounds[1]
    candidates = [
        n for n in nodes if n.clickable and not n.label
        and 0 <= n.bounds[0] - clock.bounds[2] <= width
        and abs(n.center[1] - clock.center[1]) <= width // 4
        and 0 < n.bounds[2] - n.bounds[0] <= width * 2
    ]
    if len(candidates) != 1:
        raise YPTError("Could not identify the YPT pause button. No tap sent.")
    return candidates[0]


def _tap(adb: str, serial: str, node: Node, *, subject_play: bool = False) -> None:
    x, y = node.center
    if subject_play:
        # The play triangle sits near the leading edge even on a wide tablet row.
        left, top, right, bottom = node.bounds
        x = left + min((right - left) // 2, round((bottom - top) * 0.6))
    _run(adb, "-s", serial, "shell", "input", "tap", str(x), str(y))


_pending = None


def _log_dialog(nodes):
    return any(re.match(r"^break log\b", n.label, re.I) for n in nodes)


def _clear_log(adb, serial, nodes):
    if not _log_dialog(nodes):
        return nodes
    options = [n for n in nodes if n.label.casefold() == "no log"]
    if len(options) != 1:
        raise YPTError("YPT break log detected. Select No log manually.")
    button = options[0]
    x, y = button.center
    if not (button.bounds[0] < x < button.bounds[2] and button.bounds[1] < y < button.bounds[3]):
        raise YPTError("No log is not visible. No tap sent.")
    _tap(adb, serial, button)
    sleep(0.5)
    fresh = _read(adb, serial)
    if _log_dialog(fresh):
        raise YPTError("YPT still shows the break log. Select No log manually.")
    return fresh


def _schedule_log_check(adb, serial):
    global _pending
    def check():
        with _CONTROL:
            if _pending is not task:
                return
            try:
                _clear_log(adb, serial, _read(adb, serial))
            except YPTError:
                pass  # The next stop or break checks again.
    task = Timer(18, check)
    task.daemon = True
    _pending = task
    task.start()


def _wait_for_counting(
    adb: str, serial: str, subject: str, initial: tuple[str, Node] | None = None,
) -> str | None:
    previous = initial
    for _ in range(3):
        sleep(1.1)
        current = _running(_clear_log(adb, serial, _read(adb, serial)))
        if current is None:
            continue
        if not _subject_match(current[0], subject):
            return None
        if previous and current[1].label != previous[1].label:
            before, after = (
                tuple(map(int, node.label.split(":")))
                for node in (previous[1], current[1])
            )
            if after > before:
                return current[0]
        previous = current
    return None


def _observe_day(nodes):
    # A storage issue must never interrupt the timer or the lighting callback.
    try:
        from . import ypt_daily
        ypt_daily.observe(nodes)
    except Exception:
        pass


def execute(
    command: tuple[str, str],
    *,
    after_verified: Callable[[], str] | None = None,
) -> str:
    action, subject = command

    def verified(message: str) -> str:
        return f"{message} {after_verified()}" if after_verified else message

    if action == "start" and subject not in SUBJECTS:
        return "Choose Physics, Chemistry, or Mathematics in YPT."
    try:
        global _pending
        with _CONTROL:
            if action != "status" and _pending is not None:
                _pending.cancel()
                _pending = None
            adb = _adb_path()
            serial = _serial(adb)
            if action == "start" or (action == "stop" and subject):
                _wake_tablet(adb, serial)
            nodes = _read(adb, serial)
            if not nodes and (action == "start" or (action == "stop" and subject)):
                nodes = _open_ypt(adb, serial)
            if action != "status":
                nodes = _clear_log(adb, serial, nodes)
            elif _log_dialog(nodes):
                return "YPT is showing the break log."
            if not nodes:
                return "Unlock the tablet and open YPT. No tap sent."
            running = _running(nodes)
            rows = _day_rows(nodes)
            if rows:
                _observe_day(nodes)

            if action == "status":
                if running:
                    return f"YPT is tracking {running[0]}. Current focus time is {running[1].label}."
                return "YPT is on Day view with no active timer." if rows else "Could not verify YPT's timer status."

            if action == "stop":
                if not running:
                    return "YPT is already on Day view." if rows else "Could not verify a running YPT timer. No tap sent."
                if subject and not _subject_match(running[0], subject):
                    return f"YPT is tracking {running[0]}. No tap sent."
                _tap(adb, serial, _stop_button(nodes, running[1]))
                for _ in range(2 if subject else 1):
                    sleep(0.7)
                    after = _clear_log(adb, serial, _read(adb, serial))
                    if _day_rows(after) and not _running(after):
                        _observe_day(after)
                        return verified(f"Stopped the {running[0]} timer. YPT returned to Day view.")
                return "Tapped YPT's pause button, but could not verify that the timer stopped."

            if running:
                if after_verified and _subject_match(running[0], subject):
                    if name := _wait_for_counting(adb, serial, subject, running):
                        return verified(f"YPT is already tracking {name} (verified).")
                    return "YPT shows the requested subject, but its clock did not advance during verification."
                return f"YPT is already tracking {running[0]}."
            matches = [n for n in rows if _subject_match(n.label.rsplit(" ", 1)[0], subject)]
            if len(matches) != 1:
                return "Could not find one matching subject on YPT's Day view. No tap sent."
            _tap(adb, serial, matches[0], subject_play=True)
            _schedule_log_check(adb, serial)
            if name := _wait_for_counting(adb, serial, subject):
                return verified(f"Started the {name} timer in YPT (verified).")
            return "Tapped the YPT subject, but could not verify the timer started."
    except YPTError as exc:
        return str(exc)

