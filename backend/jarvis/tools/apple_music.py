"""Apple Music Windows search-card playback using UI Automation."""
import re
import subprocess
import time
import unicodedata

APP_ID = "AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"


def norm(s):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", s).casefold()))


def _parse_song_card(label):
    text = label.strip()
    m = re.match(r"^(.*?)[\s,·•]+Song(?:\s*[·•,|–—-]\s*(.*))?$", text, re.I)
    if m:
        return norm(m[1]), norm(m[2] or "")
    m = re.match(r"^(.*?)\s*[·•,|–—-]\s*(.*?)\s*[·•,|–—-]\s*Song(?:\s*[·•,|–—-].*)?$", text, re.I)
    if m:
        return norm(m[1]), norm(m[2])
    return None


def card_match(label, title, artist, exact=True):
    parsed = _parse_song_card(label)
    if not parsed:
        return False
    card_title, card_artist = parsed
    if artist and not (set(artist.split()) <= set(card_artist.split())):
        return False
    if exact:
        return card_title == title
    return card_title.startswith(title) or title in card_title


def score_song_card(label, title, artist, raw_query=""):
    """Score a visible Apple Music song card (higher = better, 0 = no match)."""
    parsed = _parse_song_card(label)
    if not parsed:
        return 0
    card_title, card_artist = parsed
    if not card_title:
        return 0
    if artist:
        if card_title == title and set(artist.split()) <= set(card_artist.split()):
            return 4
        if (card_title.startswith(title) or title in card_title) and set(artist.split()) <= set(card_artist.split()):
            return 2
        return 0
    if card_title == title:
        return 4
    q_words = norm(raw_query or title).split()
    t_words = card_title.split()
    a_words = set(card_artist.split())
    # Handle queries like "295 Sidhu Moose Wala" or "Sidhu Moose Wala 295" without "by".
    if len(q_words) > len(t_words) and len(t_words) >= 1 and a_words:
        if q_words[:len(t_words)] == t_words and set(q_words[len(t_words):]) <= a_words:
            return 3
        if q_words[-len(t_words):] == t_words and set(q_words[:-len(t_words)]) <= a_words:
            return 3
    if card_title.startswith(title) or (len(title) >= 3 and title in card_title):
        return 1
    return 0


def _find_search_box(w):
    for aid in ("TextBox", "QueryText"):
        box = w.EditControl(AutomationId=aid)
        if box.Exists(0.8):
            return box
    for c in walk(w, max_depth=14):
        try:
            if c.ControlTypeName != "EditControl" or c.IsOffscreen or not c.IsEnabled:
                continue
            aid = (c.AutomationId or "").lower()
            name = (c.Name or "").lower()
            if "search" in aid or "search" in name or aid in ("textbox", "querytext"):
                return c
        except Exception:
            continue
    return None


def _open_search_sidebar(w):
    for c in walk(w, max_depth=12):
        try:
            if c.ControlTypeName in ("ListItemControl", "TreeItemControl", "ButtonControl") and not c.IsOffscreen:
                if norm(c.Name or "") == "search":
                    inv = c.GetInvokePattern()
                    if inv:
                        inv.Invoke(waitTime=0.2)
                        return True
        except Exception:
            continue
    return False


def walk(parent, max_depth=24):
    pending = [(parent, 0)]
    while pending:
        c, depth = pending.pop()
        if depth:
            yield c
        if depth < max_depth:
            try:
                pending.extend((x, depth + 1) for x in reversed(c.GetChildren()))
            except Exception:
                pass


def ensure_apple_music_window(auto):
    from .. import winapi

    def _find_am():
        wins = [
            win for win in winapi.list_windows()
            if win.process.lower() == "applemusic.exe"
            and "mini player" not in win.title.lower()
            and "miniplayer" not in win.title.lower()
        ]
        return wins[0] if wins else None

    win = _find_am()
    fresh_launch = False
    if win is None:
        fresh_launch = True
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + APP_ID])
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            win = _find_am()
            if win is not None:
                break
            time.sleep(0.4)
    if win is None:
        return None, "Open Apple Music's main window and retry."

    if win.minimized:
        winapi.show_window(win.hwnd, "restore")
    if not win.maximized:
        winapi.show_window(win.hwnd, "maximize")
    winapi.activate_and_verify(win.hwnd)
    ctrl = auto.ControlFromHandle(win.hwnd)
    if fresh_launch:
        settle = time.monotonic() + 6.0
        while time.monotonic() < settle:
            if ctrl.EditControl(AutomationId="TextBox").Exists(0.3):
                break
            time.sleep(0.3)
    else:
        time.sleep(0.35)
    return ctrl, ""


def play_apple_music(query):
    import uiautomation as auto
    from .apple_music_playlists import current_track, playback_started, verify_playing_track

    parts = re.split(r"\s+by\s+|\s+-\s+", query.strip(), maxsplit=1, flags=re.I)
    title = norm(parts[0])
    artist = norm(parts[1]) if len(parts) > 1 else ""
    if not title:
        return "Tell me which song to play in Apple Music."
    try:
        with auto.UIAutomationInitializerInThread():
            w, err = ensure_apple_music_window(auto)
            if w is None:
                return err
            w.SetActive()
            box = _find_search_box(w)
            if box is None:
                _open_search_sidebar(w)
                time.sleep(0.4)
                box = _find_search_box(w)
            if box is None:
                return "Apple Music search box not found. Maximize Apple Music and expand its sidebar."
            before = current_track()
            search_text = parts[0].strip() if artist else query.strip()
            box.SetFocus()
            time.sleep(0.1)
            pat = box.GetValuePattern()
            if pat:
                pat.SetValue("", waitTime=0.05)
                pat.SetValue(search_text, waitTime=0.1)
                if norm(getattr(pat, "Value", "") or "") != norm(search_text):
                    auto.SendKeys("{Ctrl}a{BackSpace}", waitTime=0.05)
                    auto.SendKeys(search_text, waitTime=0.1)
            else:
                auto.SendKeys("{Ctrl}a{BackSpace}", waitTime=0.05)
                auto.SendKeys(search_text, waitTime=0.1)
            submit = w.ButtonControl(AutomationId="QueryButton")
            if submit.Exists(0.6):
                submit.GetInvokePattern().Invoke(waitTime=0)
            else:
                auto.SendKeys("{Enter}", waitTime=0.2)
            time.sleep(1.8)
            seen = []
            card = None
            best_score = 0
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline and best_score < 3:
                content = w.GroupControl(Name="Content")
                scope = content if content.Exists(0.3) else w
                for c in walk(scope):
                    try:
                        if c.ControlTypeName not in ("ListItemControl", "ButtonControl", "GroupControl") or c.IsOffscreen:
                            continue
                        name = c.Name or ""
                        if _parse_song_card(name) and name not in seen:
                            seen.append(name)
                        sc = score_song_card(name, title, artist, query)
                        if sc > best_score:
                            best_score = sc
                            card = c
                            if sc >= 4:
                                break
                    except Exception:
                        continue
                if best_score < 3:
                    time.sleep(0.4)
            if card is None:
                return "No matching visible song card. Detected song cards: " + ("; ".join(seen[:12]) or "none")
            name = card.Name
            parsed = _parse_song_card(name)
            matched_title = parsed[0] if parsed else title
            # Bring the app forward and verify that the card is not covered.
            w.SetActive()
            rect = card.BoundingRectangle
            x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
            hit = auto.ControlFromPoint(x, y)
            on_card = False
            for _ in range(15):
                if hit is None:
                    break
                if hit.ProcessId != w.ProcessId:
                    break
                if hit.Name == name and hit.ControlTypeName in ("ListItemControl", "ButtonControl", "GroupControl"):
                    on_card = True
                    break
                hit = hit.GetParentControl()
            if not on_card:
                return "Matched " + name + " but its card is covered or moved. Keep Apple Music visible."
            acted = False
            # Step 1: Hover card (including thumbnail area) to expose inline Play button (TopSearchPlayButton).
            hx = min(rect.right - 8, rect.left + min(60, max(18, (rect.right - rect.left) // 4)))
            hy = (rect.top + rect.bottom) // 2
            for mx, my in ((hx, hy), (x, y)):
                auto.MoveTo(mx, my, waitTime=0.25)
                for child in walk(card, max_depth=5):
                    try:
                        if child.ControlTypeName == "ButtonControl" and not child.IsOffscreen and child.IsEnabled:
                            cname = norm(child.Name or "")
                            caid = (child.AutomationId or "").lower()
                            if caid in ("topsearchplaybutton", "playbutton") or cname == "play" or cname.startswith("play "):
                                cr = child.BoundingRectangle
                                if cr.right > cr.left and cr.bottom > cr.top:
                                    auto.Click((cr.left + cr.right) // 2, (cr.top + cr.bottom) // 2, waitTime=0.25)
                                else:
                                    child.GetInvokePattern().Invoke(waitTime=0.25)
                                acted = True
                                break
                    except Exception:
                        continue
                if acted:
                    break
            seen_menu = set()
            if not acted:
                # Step 2: Right-click context menu.
                card.RightClick(waitTime=0.35)
                import ctypes
                from ctypes import wintypes
                pt = wintypes.POINT()
                ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                ax, ay = pt.x, pt.y
                expected = {"play " + matched_title, "play song " + matched_title, "play"}

                def named_play(hit):
                    for _ in range(8):
                        if hit is None:
                            break
                        try:
                            label = norm(hit.Name or "")
                            typ = hit.ControlTypeName
                            if hit.Name and typ in ("MenuItemControl", "TextControl", "ButtonControl", "ListItemControl", "CustomControl"):
                                seen_menu.add(typ + ": " + hit.Name)
                            if (label in expected or label == "play") and typ in ("MenuItemControl", "TextControl", "ButtonControl", "ListItemControl", "CustomControl") and hit.ProcessId == w.ProcessId:
                                return hit
                            hit = hit.GetParentControl()
                        except Exception:
                            break
                    return None

                # Inspect WinUI MenuControl items directly if exposed under window tree
                try:
                    for mc in walk(w, max_depth=8):
                        if mc.ControlTypeName == "MenuItemControl" and not mc.IsOffscreen:
                            target = named_play(mc)
                            if target is not None:
                                mr = target.BoundingRectangle
                                if mr.right > mr.left and mr.bottom > mr.top:
                                    auto.Click((mr.left + mr.right) // 2, (mr.top + mr.bottom) // 2, waitTime=0.25)
                                else:
                                    target.GetInvokePattern().Invoke(waitTime=0.25)
                                acted = True
                                break
                except Exception:
                    pass

                if not acted:
                    try:
                        foc = auto.GetFocusedControl()
                    except Exception:
                        foc = None
                    in_menu = bool(foc and foc.ControlTypeName in ("MenuItemControl", "MenuBarItemControl", "MenuControl"))
                    if in_menu:
                        for _ in range(12):
                            try:
                                target = named_play(auto.GetFocusedControl())
                                if target is not None:
                                    auto.SendKeys("{Enter}", waitTime=0.3)
                                    acted = True
                                    break
                                auto.SendKeys("{Down}", waitTime=0.1)
                            except Exception:
                                break
                    if not acted:
                        vx = ctypes.windll.user32.GetSystemMetrics(76)
                        vy = ctypes.windll.user32.GetSystemMetrics(77)
                        vw = ctypes.windll.user32.GetSystemMetrics(78) or ctypes.windll.user32.GetSystemMetrics(0)
                        vh = ctypes.windll.user32.GetSystemMetrics(79) or ctypes.windll.user32.GetSystemMetrics(1)
                        offsets_y = [40, 120, 136, 152, 104, 88, 72, 168, 56, 184, 24, 200]
                        from itertools import product
                        for dx, dy in product((85, 35, -85, -35), offsets_y + [-v for v in offsets_y]):
                            px, py = ax + dx, ay + dy
                            if not (vx <= px < vx + vw and vy <= py < vy + vh):
                                continue
                            try:
                                target = named_play(auto.ControlFromPoint(px, py))
                                if target is not None:
                                    auto.Click(px, py, waitTime=0.3)
                                    acted = True
                                    break
                            except Exception:
                                continue

            if not acted:
                # Step 3: Dismiss flyout without scrolling and double-click fresh card bounds.
                auto.SendKeys("{Esc}", waitTime=0.15)
                w.SetActive()
                try:
                    r2 = card.BoundingRectangle
                    x2, y2 = (r2.left + r2.right) // 2, (r2.top + r2.bottom) // 2
                except Exception:
                    x2, y2 = x, y
                hit2 = auto.ControlFromPoint(x2, y2)
                still_on_card = False
                for _ in range(15):
                    if hit2 is None or hit2.ProcessId != w.ProcessId:
                        break
                    if hit2.Name == name and hit2.ControlTypeName in ("ListItemControl", "ButtonControl", "GroupControl"):
                        still_on_card = True
                        break
                    hit2 = hit2.GetParentControl()
                if still_on_card:
                    auto.DoubleClick(x2, y2, waitTime=0.3)
                    acted = True
            if acted:
                ok, detail = verify_playing_track(before, matched_title, timeout=5.5)
                if ok:
                    return detail
                return f"Selected {name} in Apple Music, but did not confirm playback started. Check Apple Music."
            return "Matched " + name + " but the Play action was not exposed to UI Automation. Detected: " + ("; ".join(sorted(seen_menu)[:30]) or "none")
    except Exception as e:
        return f"Apple Music control failed: {type(e).__name__}: {e}"


if __name__ == "__main__":
    import sys
    print(play_apple_music(" ".join(sys.argv[1:])))

