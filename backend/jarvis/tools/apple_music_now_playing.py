"""Read Apple Music metadata from Windows media sessions (no screenshots)."""
import asyncio
import re
from concurrent.futures import ThreadPoolExecutor

async def read_sessions():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    rows = []
    for session in manager.get_sessions():
        source = session.source_app_user_model_id or ""
        if "applemusic" not in re.sub(r"[^a-z0-9]", "", source.lower()):
            rows.append((source, "", "", "", False))
            continue
        props = await session.try_get_media_properties_async()
        info = session.get_playback_info()
        status = info.playback_status if info else None
        state = getattr(status, "name", "") or str(status)
        if state == "4": state = "PLAYING"
        if state == "5": state = "PAUSED"
        rows.append((source, props.title if props else "", props.artist if props else "", state, True))
    return rows

def snapshot():
    def run():
        return asyncio.run(asyncio.wait_for(read_sessions(), timeout=12))
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return run()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(run).result()

def pick(rows):
    apple = [r for r in rows if r[4] and r[1]]
    active = [r for r in apple if r[3].upper().endswith("PLAYING")]
    if len(active) == 1: return active[0]
    if len(apple) == 1: return apple[0]
    return None

def now_playing():
    try:
        rows = snapshot()
    except ImportError as e:
        return "Windows media support is missing: " + str(e)
    except Exception as e:
        return "Apple Music media-session read failed: " + type(e).__name__ + ": " + str(e)
    row = pick(rows)
    if not row:
        return "No unique Apple Music track was reported by Windows. Start a song in Apple Music and try again."
    _,title,artist,state,_ = row
    prefix = "Playing" if state.upper().endswith("PLAYING") else "Paused" if state.upper().endswith("PAUSED") else "Current track"
    return prefix + " in Apple Music: " + title + (" by " + artist if artist else "") + "."

if __name__ == "__main__":
    try:
        rows = snapshot()
        for source,title,artist,state,is_apple in rows:
            print("Session:", source, "|", (title + " | " + artist + " | " + state) if is_apple else "not Apple Music")
        row = pick(rows)
        if row:
            print("Apple Music track:", row[1], "by", row[2], "|", row[3])
        else:
            print("No unique Apple Music track was reported by Windows.")
    except Exception as e:
        print(type(e).__name__ + ": " + str(e))

