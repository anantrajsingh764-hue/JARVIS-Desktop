"""Find, open and organise files and folders."""
from __future__ import annotations

import difflib
import logging
import os
import re
import sys
import time
from functools import lru_cache
from pathlib import Path

from .registry import tool

log = logging.getLogger("tools.files")
IS_WIN = sys.platform == "win32"

SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "AppData", "site-packages",
             ".idea", ".vscode", "$RECYCLE.BIN", "Windows", ".cache", ".conda", "anaconda3"}
KINDS = {
    "document": {".doc", ".docx", ".pdf", ".txt", ".md", ".rtf", ".odt", ".pages"},
    "spreadsheet": {".xls", ".xlsx", ".csv", ".ods"},
    "presentation": {".ppt", ".pptx", ".key", ".odp"},
    "image": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".svg"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"},
    "audio": {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".wma"},
    "code": {".py", ".js", ".ts", ".java", ".cpp", ".c", ".cs", ".html", ".css", ".ipynb"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz"},
}


@lru_cache(maxsize=1)
def known_folders() -> dict[str, str]:
    home = Path.home()
    out = {
        "home": str(home), "desktop": str(home / "Desktop"), "documents": str(home / "Documents"),
        "downloads": str(home / "Downloads"), "pictures": str(home / "Pictures"),
        "music": str(home / "Music"), "videos": str(home / "Videos"),
    }
    if IS_WIN:
        try:
            import winreg
            keys = {"desktop": "Desktop", "documents": "Personal", "pictures": "My Pictures",
                    "music": "My Music", "videos": "My Video",
                    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                for name, val in keys.items():
                    try:
                        p = os.path.expandvars(winreg.QueryValueEx(k, val)[0])
                        if os.path.isdir(p):
                            out[name] = p
                    except OSError:
                        pass
        except Exception:
            pass
        out["this pc"] = "shell:MyComputerFolder"
        out["recycle bin"] = "shell:RecycleBinFolder"
        out["startup"] = "shell:startup"
    for alias, real in {"document": "documents", "download": "downloads", "picture": "pictures",
                        "photos": "pictures", "video": "videos", "my computer": "this pc",
                        "computer": "this pc", "trash": "recycle bin"}.items():
        out[alias] = out[real]
    return out


def _roots(folder: str | None) -> list[str]:
    kf = known_folders()
    if folder:
        f = folder.lower().strip()
        if f in kf:
            return [kf[f]]
        if os.path.isdir(folder):
            return [folder]
    return [kf[k] for k in ("desktop", "documents", "downloads", "pictures", "videos", "music")
            if os.path.isdir(kf[k])]


def search_files(name: str, folder: str | None = None, kind: str | None = None,
                 max_depth: int = 5, limit: int = 15, time_budget: float = 4.0) -> list[dict]:
    q = name.lower().strip()
    q_noext = os.path.splitext(q)[0] if "." in q[-6:] else q
    exts = KINDS.get((kind or "").lower().rstrip("s"), set()) if kind else set()
    found = []
    t0 = time.time()
    for root in _roots(folder):
        base_depth = root.rstrip("\\/").count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() - t0 > time_budget:
                break
            depth = dirpath.count(os.sep) - base_depth
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
                           and depth < max_depth]
            for entry in filenames + [d + os.sep for d in dirnames]:
                low = entry.lower().rstrip("\\/")
                if exts and os.path.splitext(low)[1] not in exts:
                    continue
                stem = os.path.splitext(low)[0]
                if q in low or q_noext == stem:
                    score = 1.0 if (q == low or q_noext == stem) else 0.9
                elif all(w in low for w in q_noext.split()):
                    score = 0.8
                else:
                    r = difflib.SequenceMatcher(None, q_noext, stem).ratio()
                    if r < 0.72:
                        continue
                    score = r * 0.8
                full = os.path.join(dirpath, entry.rstrip("\\/"))
                try:
                    mtime = os.path.getmtime(full)
                except OSError:
                    mtime = 0
                found.append((score, mtime, full, entry.endswith(os.sep)))
    found.sort(key=lambda x: (-x[0], -x[1]))
    return [{"path": p, "folder": isdir,
             "modified": time.strftime("%Y-%m-%d", time.localtime(m))} for s, m, p, isdir in found[:limit]]


@tool(core=True)
def find_files(name: str, folder: str | None = None, kind: str | None = None) -> list | str:
    """Search the user's Desktop, Documents, Downloads, Pictures, Videos and Music for files or folders.

    Args:
        name: part of the file name
        folder: limit to one folder (desktop, documents, downloads... or a full path)
        kind: document, spreadsheet, presentation, image, video, audio, code or archive
    """
    res = search_files(name, folder, kind)
    return res or f"No files matching '{name}' found."


@tool(core=True)
def open_path(path_or_name: str) -> str:
    """Open a file or folder with its default app. Accepts a full path, a known folder name, or a file name to search for.

    Args:
        path_or_name: e.g. "C:\\Users\\me\\report.docx", "downloads", or "budget.xlsx"
    """
    kf = known_folders()
    key = path_or_name.lower().strip().removeprefix("my ").removesuffix(" folder")
    if key in kf:
        os.startfile(kf[key])
        return f"Opened {key.title()}."
    p = os.path.expandvars(os.path.expanduser(path_or_name.strip('"')))
    if os.path.exists(p):
        os.startfile(p)
        return f"Opened {os.path.basename(p) or p}."
    hits = search_files(path_or_name, limit=3)
    if hits:
        os.startfile(hits[0]["path"])
        return f"Opened {os.path.basename(hits[0]['path'])} from {os.path.dirname(hits[0]['path'])}."
    return f"I couldn't find '{path_or_name}'."


@tool()
def list_folder(folder: str = "downloads", newest_first: bool = True, limit: int = 20) -> list | str:
    """List what is inside a folder (newest first by default).

    Args:
        folder: known folder name (desktop, downloads...) or full path
        newest_first: sort by date
        limit: max items
    """
    roots = _roots(folder)
    if not roots or not os.path.isdir(roots[0]):
        return f"Folder '{folder}' not found."
    root = roots[0]
    items = []
    for e in os.scandir(root):
        try:
            items.append((e.stat().st_mtime, e.name + ("/" if e.is_dir() else "")))
        except OSError:
            pass
    items.sort(reverse=newest_first)
    return [n for _, n in items[:limit]]


@tool()
def create_folder(name: str, location: str = "desktop") -> str:
    """Create a new folder.

    Args:
        name: folder name
        location: known folder (desktop, documents...) or full path
    """
    base = _roots(location)[0]
    safe = re.sub(r'[<>:"/\\|?*]', "", name).strip() or "New folder"
    path = os.path.join(base, safe)
    os.makedirs(path, exist_ok=True)
    return f"Created folder {path}"


@tool()
def get_recent_downloads(count: int = 5) -> list:
    """The most recently downloaded files.

    Args:
        count: how many
    """
    return list_folder("downloads", True, count)

