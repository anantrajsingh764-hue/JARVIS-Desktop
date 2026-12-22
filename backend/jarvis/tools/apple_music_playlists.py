"""Optional Apple Music library actions. English Windows UI, accessibility based."""
from __future__ import annotations
import asyncio
import json
import re
import subprocess
import time
from pathlib import Path
from .apple_music import norm, walk, APP_ID

ALIASES = Path(__file__).resolve().with_name('apple_music_aliases.json')
LAST_PLAYLIST = None
TYPES = {'ListItemControl','TreeItemControl','ButtonControl','MenuItemControl','CustomControl','HyperlinkControl','DataItemControl'}


def aliases():
    try:
        data = json.loads(ALIASES.read_text(encoding='utf-8'))
        return {str(k):str(v) for k,v in data.items()} if isinstance(data,dict) else {}
    except (OSError, ValueError):
        return {}


def app_window(auto):
    from .apple_music import ensure_apple_music_window
    w, err = ensure_apple_music_window(auto)
    if w is None:
        raise RuntimeError(err or "Apple Music window not detected.")
    return w


def controls(w, max_depth=20):
    for c in walk(w, max_depth):
        try:
            if c.IsOffscreen or not c.Name:
                continue
            yield c, c.Name, c.ControlTypeName, c.AutomationId or ''
        except Exception:
            continue


def hit_click(auto, w, c, right=False, foreground=True):
    """Click only if the exact control is under the cursor in Apple Music."""
    if foreground: w.SetActive()
    r = c.BoundingRectangle
    x,y = (r.left+r.right)//2, (r.top+r.bottom)//2
    if r.right <= r.left or r.bottom <= r.top:
        return False
    hit = auto.ControlFromPoint(x,y)
    for _ in range(16):
        if hit is None or hit.ProcessId != w.ProcessId:
            break
        if hit.Name == c.Name and hit.ControlTypeName == c.ControlTypeName and (hit.BoundingRectangle.left,hit.BoundingRectangle.top,hit.BoundingRectangle.right,hit.BoundingRectangle.bottom) == (r.left,r.top,r.right,r.bottom):
            (auto.RightClick if right else auto.Click)(x,y,waitTime=.3)
            return True
        hit = hit.GetParentControl()
    return False


def activate(auto,w,c):
    try:
        if c.ProcessId != w.ProcessId or not c.IsEnabled or c.IsOffscreen:
            return False
        p = c.GetInvokePattern()
        if p:
            p.Invoke(waitTime=.2)
            return True
    except Exception:
        pass
    return hit_click(auto,w,c)


def named(w, names, kinds=TYPES):
    wanted = {norm(n) for n in names}
    return [c for c,n,t,a in controls(w) if t in kinds and norm(n) in wanted]


def playlist_entries(w):
    """Use playlist-marked controls, not every sidebar item or catalog result."""
    found = {}
    reserved = {'all playlists','playlists','new playlist','create playlist','add playlist','playlist folder','add to playlist','show in playlist','delete playlist'}
    for c,n,t,a in controls(w):
        if t not in TYPES:
            continue
        # Explicit accessible card label, playlist identifier, or named playlist container.
        m = re.match(r'^(.*?)\s+Playlist(?:\s*[·•].*)?$', n.strip(), re.I)
        title = m[1].strip() if m else n.strip()
        marked = bool(m) or ('playlist' in a.lower() and not any(x in a.lower() for x in ('header','create','add','delete','allplaylist','menu','folder','button','search')))
        if not marked:
            try:
                p = c.GetParentControl()
                for _ in range(5):
                    if not p: break
                    if norm(p.Name or '') in ('playlists','all playlists','playlist list'):
                        marked = True; break
                    p = p.GetParentControl()
            except Exception:
                pass
        if marked and norm(title) and norm(title) not in reserved and t not in ('MenuItemControl',):
            found.setdefault(title, c)
    return found


def open_library_playlists(auto, w):
    deadline = time.monotonic() + 25

    while time.monotonic() < deadline:
        items = named(
            w,
            ['All Playlists'],
            {'ListItemControl', 'TreeItemControl',
             'ButtonControl', 'HyperlinkControl'}
        )

        if len(items) == 1:
            if activate(auto, w, items[0]):
                return True

        time.sleep(0.8)

    return False

def find_playlist(auto, w, name):
    wanted = norm(name)

    if not open_library_playlists(auto, w):
        return None

    deadline = time.monotonic() + 30

    while time.monotonic() < deadline:
        entries = playlist_entries(w)

        matches = [
            (n, c) for n, c in entries.items()
            if norm(n) == wanted
        ]

        if len(matches) == 1:
            return matches[0]

        content = w.GroupControl(Name='Content')

        if content.Exists(0.3):
            candidates = named(
                content,
                [name],
                {'ListItemControl', 'TreeItemControl',
                 'DataItemControl', 'ButtonControl'}
            )

            if len(candidates) == 1:
                return name, candidates[0]

        time.sleep(0.8)

    return None

def open_playlist(auto,w,name):
    item = find_playlist(auto,w,name)
    if not item:
        return None, 'Could not uniquely locate your library playlist: ' + name + '. Try Show my playlists or open All Playlists manually.'
    label,c = item
    if not activate(auto,w,c):
        return None, 'Found the playlist but could not safely open it.'
    # Only use Play/Shuffle inside Content, with a matching page title.
    deadline=time.monotonic()+25
    while time.monotonic()<deadline:
        content=w.GroupControl(Name='Content')
        if content.Exists(.3):
            if any(norm(n)==norm(label) and t in ('TextControl','HeaderControl','GroupControl','CustomControl') for _,n,t,_ in controls(content)):
                return content,label
        time.sleep(.3)
    return None, 'Opened a playlist candidate but could not verify the playlist page title. No playback action sent.'


def playback_started(before, timeout=6.0):
    """Confirm Windows reports an Apple Music track after a play/shuffle action.

    Returns (confirmed, detail). Never claims success the media session cannot back up.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = current_track()
        if now and (before is None or now != before):
            return True, 'Playing ' + now[0] + (' by ' + now[1] if now[1] else '') + '.'
        time.sleep(0.5)
    now = current_track()
    if now and (before is None or now != before):
        return True, 'Playing ' + now[0] + (' by ' + now[1] if now[1] else '') + '.'
    return False, ''


def verify_playing_track(before, expected_title='', timeout=5.5):
    """Confirm Windows SMTC reports Apple Music is actively PLAYING (even if resuming same track)."""
    from .apple_music_now_playing import pick, snapshot
    exp = norm(expected_title) if expected_title else ''
    deadline = time.monotonic() + timeout
    while True:
        try:
            row = pick(snapshot())
        except Exception:
            row = None
        if row:
            _, t, a, st, _ = row
            playing = st.upper().endswith('PLAYING')
            nt = norm(t)
            if playing and nt not in ('', 'connecting', 'loading', 'buffering'):
                cur = (t, a)
                if before is None or cur != before or (exp and exp in nt):
                    return True, 'Playing ' + t + (' by ' + a if a else '') + ' in Apple Music.'
        if time.monotonic() >= deadline:
            break
        time.sleep(0.45)
    return playback_started(before, timeout=0.2)


def play_playlist(auto,w,name,shuffle=False):
    global LAST_PLAYLIST
    before = current_track()
    content,label=open_playlist(auto,w,name)
    if content is None: return label
    names=['Shuffle','Shuffle '+label,'Shuffle Play'] if shuffle else ['Play','Play '+label,'Play All']
    items=named(content,names,{'ButtonControl','MenuItemControl'})
    if len(items)==1 and activate(auto,w,items[0]):
        LAST_PLAYLIST = label
        if shuffle:
            time.sleep(1.0)
            ok, detail = verify_shuffle(True)
            return ('Shuffle confirmed for ' + label + '. ' if ok else 'Sent the playlist Shuffle command for ' + label + ', but could not confirm shuffle. ') + detail
        started, playing = playback_started(before)
        if started:
            return 'Started ' + label + '. ' + playing
        return 'Sent Play from the beginning for ' + label + ', but Apple Music did not confirm playback. Check the Now Playing bar.'
    if shuffle:
        # If this build has no exposed playlist Shuffle button, start the verified
        # playlist using its unique Play button, then explicitly enable shuffle.
        play = named(content,['Play','Play '+label,'Play All'],{'ButtonControl','MenuItemControl'})
        if len(play)==1 and activate(auto,w,play[0]):
            LAST_PLAYLIST = label
            time.sleep(1.2)
            ok, detail = verify_shuffle(True)
            return ('Shuffle confirmed for ' + label + '. ' if ok else 'Started ' + label + ', but shuffle is not confirmed. ') + detail
    return 'Opened '+label+' but could not uniquely verify its '+('Shuffle' if shuffle else 'Play')+' button. No playback action sent.'


async def current_track_async():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await Manager.request_async()
    sessions=[s for s in manager.get_sessions() if 'applemusic' in s.source_app_user_model_id.lower().replace(' ','')]
    if len(sessions)!=1:
        return None
    p=await sessions[0].try_get_media_properties_async()
    return (p.title,p.artist) if p.title else None


def current_track():
    try:
        from .apple_music_now_playing import pick, snapshot
        row = pick(snapshot())
        return (row[1], row[2]) if row else None
    except Exception:
        return None


def menu_target(auto,w,names):
    """Find exact menu item via popup accessibility or verified keyboard focus."""
    wanted={norm(n) for n in names}
    def match(c):
        for _ in range(8):
            if not c: break
            try:
                if c.ProcessId==w.ProcessId and c.ControlTypeName in ('MenuItemControl','ListItemControl','ButtonControl','TextControl','CustomControl') and norm(c.Name or '') in wanted:
                    return c
                c=c.GetParentControl()
            except Exception: break
        return None
    import ctypes
    from ctypes import wintypes
    pt=wintypes.POINT(); ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    for dx in (50,100,-50,-100):
        for dy in (0,30,60,90,120,150,180,210,240,270,-30,-60,-90,-120,-150,-180,-210,-240,-270):
            try:
                c=match(auto.ControlFromPoint(pt.x+dx,pt.y+dy))
                if c is not None: return c
            except Exception: pass
    for _ in range(18):
        try:
            c=match(auto.GetFocusedControl())
            if c is not None: return c
            focused=auto.GetFocusedControl()
            if not focused or focused.ProcessId!=w.ProcessId: break
            auto.SendKeys('{Down}',waitTime=.1)
        except Exception: break
    return None


def add_current(auto,w,name):
    track=current_track()
    if not track:
        return 'Cannot verify the currently playing Apple Music track. Install the optional Windows media-session packages and play a song first.'
    title,artist=track
    from .apple_music import card_match
    box=w.EditControl(AutomationId='TextBox'); submit=w.ButtonControl(AutomationId='QueryButton')
    if not box.Exists(2) or not submit.Exists(2): return 'Apple Music search controls not found.'
    box.GetValuePattern().SetValue(title,waitTime=0); submit.GetInvokePattern().Invoke(waitTime=0)
    deadline=time.monotonic()+10; card=None
    while time.monotonic()<deadline and card is None:
        for c,n,t,a in controls(w):
            if t=='ListItemControl' and card_match(n,norm(title),norm(artist or '')):
                card=c; break
        if card is None: time.sleep(.4)
    if card is None or not hit_click(auto,w,card,right=True): return 'Could not verify the current song card. Nothing added.'
    target=menu_target(auto,w,['Add to Playlist'])
    if target is None: return 'Add to Playlist was not exposed. Nothing added.'
    # Open submenu by hover, not an unverified click. Verify target geometry first.
    r=target.BoundingRectangle
    x,y=(r.left+r.right)//2,(r.top+r.bottom)//2
    h=auto.ControlFromPoint(x,y)
    if not h or h.ProcessId!=w.ProcessId: return 'Playlist submenu not verified. Nothing added.'
    auto.MoveTo(x,y,waitTime=.5)
    dest=menu_target(auto,w,[name])
    if dest is None or not hit_click(auto,w,dest,foreground=False): return 'Could not safely select playlist '+name+'. Nothing added by this tool.'
    return 'Selected Add to Playlist → '+name+' for '+title+'. Check Apple Music to confirm it was added.'


def catalog(auto,w,kind,name):
    # Artist/album/catalog playlist must be an exact typed card, never a song.
    box=w.EditControl(AutomationId='TextBox'); submit=w.ButtonControl(AutomationId='QueryButton')
    if not box.Exists(2) or not submit.Exists(2): return 'Apple Music search controls not found.'
    box.GetValuePattern().SetValue(name,waitTime=0); submit.GetInvokePattern().Invoke(waitTime=0)
    deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        for c,n,t,a in controls(w):
            m=re.match(r'^(.*?)\s+'+re.escape(kind)+r'(?:\s*[·•].*)?$',n.strip(),re.I)
            if t=='ListItemControl' and m and norm(m[1])==norm(name):
                if not activate(auto,w,c): return 'Matched '+kind+' but could not open it.'
                time.sleep(1.3)
                content=w.GroupControl(Name='Content')
                if content.Exists(1) and any(norm(v)==norm(name) and typ in ('TextControl','HeaderControl','GroupControl','CustomControl') for _,v,typ,_ in controls(content)):
                    items=named(content,['Play','Play '+name,'Play All'],{'ButtonControl'})
                    if len(items)==1 and activate(auto,w,items[0]): return 'Sent Play for '+kind+' '+name+'. Check playback.'
                return 'Opened '+kind+' '+name+' but did not verify a unique Play button.'
        time.sleep(.4)
    return 'No exact '+kind+' card found for '+name+'.'


def dispatch(query):
    """Return None for normal song requests to preserve the working V4 code."""
    q=query.strip(); lower=q.casefold()
    # V7 natural-language shuffle routing; keep ordinary song queries unchanged.
    if lower in ('shuffle', 'shuffle music', 'shuffle current playlist', 'shuffle the current playlist', 'turn on shuffle', 'enable shuffle'):
        return shuffle_current()
    if lower == 'shuffle my playlist' and not LAST_PLAYLIST:
        return shuffle_current()
    m = re.fullmatch(r'(?:play\s+)?(?:shuffle\s+|shuffle:\s*)(.+)', q, re.I)
    if m and lower != 'shuffle my playlist':
        name = re.sub(r'^(?:my|the)\s+', '', m[1].strip(), flags=re.I)
        name = re.sub(r'^playlist\s+|\s+playlist$', '', name, flags=re.I).strip()
        if name:
            q='shuffle: '+name; lower=q.casefold()
    m = re.fullmatch(r'play\s+(?:my\s+)?(.+?)\s+(?:on shuffle|shuffled|in shuffle mode)', q, re.I)
    if m:
        name=re.sub(r'\s+playlist$', '', m[1], flags=re.I).strip()
        q='shuffle: '+name; lower=q.casefold()
    if lower in ('shuffle my playlist','restart my playlist','play this playlist from the beginning'):
        if not LAST_PLAYLIST: return 'Tell me the exact playlist name first.'
        action,name=('shuffle' if lower.startswith('shuffle') else 'restart playlist'),LAST_PLAYLIST
    elif lower in ('show my playlists','list playlists','show playlists','playlists'):
        action,name='list',''
    elif lower in ('what is playing', "what's playing", 'now playing', 'what song is this', 'what song is playing', 'what am i listening to'):
        track=current_track()
        return ('Apple Music: '+track[0]+' — '+track[1]) if track else 'Could not verify an Apple Music media session.'
    elif lower in ('my favourites','my favorites','play my favourites','play my favorites'):
        action,name='playlist','Favourite Songs'
    else:
        m=re.fullmatch(r'(playlist|shuffle|restart playlist|add current to playlist|album|artist|catalog playlist|save playlist alias)\s*:\s*(.+)',q,re.I)
        if m: action,name=m[1].casefold(),m[2].strip()
        else:
            m=re.fullmatch(r'(?:(?:play|open|start|show)\s+)?(?:my\s+|the\s+)?playlist\s+(.+)',q,re.I) or re.fullmatch(r'(?:(?:play|open|start|show)\s+)?(?:my\s+|the\s+)?(.+?)\s+playlist',q,re.I)
            if m: action,name='playlist',m[1].strip()
            elif norm(q) in aliases(): action,name='playlist',aliases()[norm(q)]
            else: return None
    if action=='save playlist alias':
        alias,sep,target=name.partition('=')
        if not sep or not norm(alias) or not target.strip(): return 'Use save playlist alias: shortcut = exact playlist name.'
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            w=app_window(auto)
            if not find_playlist(auto,w,target.strip()): return 'Could not verify that playlist; shortcut not saved.'
        data=aliases(); data[norm(alias)]=target.strip(); ALIASES.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        return 'Saved playlist shortcut '+alias.strip()+' → '+target.strip()+'.'
    name=aliases().get(norm(name),name)
    import uiautomation as auto
    try:
        with auto.UIAutomationInitializerInThread():
            w=app_window(auto)
            if action=='list':
                if not open_library_playlists(auto,w): return 'Could not verify the All Playlists navigation control. Open it manually and retry.'
                names=list(playlist_entries(w))
                return 'Visible library playlist candidates: '+ '; '.join(names) if names else 'No named playlist controls found. Open All Playlists and expand the sidebar.'
            if action in ('playlist','shuffle','restart playlist'):
                if name == 'Favourite Songs':
                    for candidate in ('Favourite Songs','Favorite Songs','Favourites','Favorites'):
                        if find_playlist(auto,w,candidate): return play_playlist(auto,w,candidate,action=='shuffle')
                    return 'Could not locate the favourites playlist. Use its exact library name.'
                return play_playlist(auto,w,name,action=='shuffle')
            if action=='add current to playlist': return add_current(auto,w,name)
            if action in ('album','artist','catalog playlist'):
                return catalog(auto,w,'playlist' if action=='catalog playlist' else action,name)
    except Exception as e:
        return 'Apple Music playlist action failed: '+type(e).__name__+': '+str(e)
    return 'Unsupported playlist action.'


# V7: Apple Music-only shuffle state, never blindly toggle global media.
async def _shuffle_state_async(enable=True):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    sessions = [s for s in manager.get_sessions()
                if 'applemusic' in re.sub(r'[^a-z0-9]', '', (s.source_app_user_model_id or '').lower())]
    if len(sessions) != 1:
        return False, 'Windows did not report a unique Apple Music media session.'
    session = sessions[0]
    def state():
        info = session.get_playback_info()
        return info.is_shuffle_active if info is not None else None
    before = state()
    if before is True:
        return True, 'Apple Music reports Shuffle is ON.'
    if not enable:
        return False, 'Apple Music reports Shuffle is OFF.' if before is False else 'Apple Music does not report a shuffle state.'
    try:
        accepted = await session.try_change_shuffle_active_async(True)
    except Exception as e:
        return False, 'Windows could not enable shuffle: ' + type(e).__name__ + '.'
    for _ in range(8):
        if state() is True:
            return True, 'Apple Music reports Shuffle is ON.'
        await asyncio.sleep(.35)
    return False, 'Shuffle could not be verified (request accepted: ' + str(accepted) + '). Check Apple Music’s shuffle icon and Up Next queue.'


def verify_shuffle(enable=True):
    from concurrent.futures import ThreadPoolExecutor
    def run():
        return asyncio.run(asyncio.wait_for(_shuffle_state_async(enable), timeout=12))
    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return run()
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(run).result()
    except Exception as e:
        return False, 'Shuffle verification failed: ' + type(e).__name__ + '. Check that Apple Music is playing and Windows media support is installed.'


def shuffle_current():
    return verify_shuffle(True)[1]


