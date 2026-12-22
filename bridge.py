"""JARVIS Orb: private stdin/stdout transport to the installed Mark II."""
import sys,os,threading,queue,json,asyncio,re,time
from pathlib import Path
root=Path.cwd().resolve()
sys.path.insert(0,str(root))
wire=sys.stdout
sys.stdout=sys.stderr
lock=threading.Lock()
halt=threading.Event()
test='--orb-test' in sys.argv
mic='--muted' not in sys.argv and not test
if (not test or "--isolated632" in sys.argv) and os.environ.get("ORB_DESKTOP_EXE"):
    package = Path(os.environ["ORB_DESKTOP_EXE"]).resolve().parent/"backend"
    if not (package/"jarvis/app.py").is_file():
        raise RuntimeError("Packaged FUSION backend missing.")
    os.environ["FUSION632_PROFILE"]=str(root)
    sys.path.insert(0,str(package))
def emit(kind,**data):
    try:
        with lock:
            wire.write('@orb@'+json.dumps(dict(type=kind,**data),ensure_ascii=True)+'\n')
            wire.flush()
    except (ValueError,OSError,BrokenPipeError):
        halt.set()

def duplicate():
    import psutil
    me_pids={os.getpid()}
    try:
        ppid=os.getppid()
        if ppid: me_pids.add(ppid)
    except Exception: pass
    for p in psutil.process_iter(['pid','name']):
        try:
            if not (p.info['name'] or '').lower().startswith('python') or p.pid in me_pids: continue
            args=p.cmdline()[1:]
            if '-c' in args:
                continue
            for arg in args:
                if Path(arg).name.lower() not in ('main.py','engine.py'): continue
                script=Path(arg)
                if not script.is_absolute(): script=Path(p.cwd())/script
                if script.resolve() in (root/'main.py',root/'desktop_edition'/'engine.py'): return True
        except (psutil.Error,OSError,ValueError): pass
    return False

_bridge_lock_fh=None
def _acquire_bridge_lock():
    global _bridge_lock_fh
    if test or os.name!='nt': return True
    try:
        import msvcrt
        lock_dir=root/'data'
        lock_dir.mkdir(parents=True,exist_ok=True)
        lock_path=lock_dir/'orb_bridge.lock'
        fh=open(lock_path,'a+')
        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            fh.close()
            return False
        fh.seek(0);fh.truncate();fh.write(str(os.getpid()));fh.flush()
        _bridge_lock_fh=fh
        return True
    except Exception:
        return False

def _release_bridge_lock():
    global _bridge_lock_fh
    if _bridge_lock_fh is not None:
        try:
            if os.name=='nt':
                import msvcrt
                _bridge_lock_fh.seek(0)
                try: msvcrt.locking(_bridge_lock_fh.fileno(),msvcrt.LK_UNLCK,1)
                except Exception: pass
            _bridge_lock_fh.close()
        except Exception:
            pass
        _bridge_lock_fh=None

def clean(txt):
    s=re.sub(r'(?i)(?:AIza[\w-]{25,}|sk-[\w-]{20,}|Bearer\s+[A-Za-z0-9\-_.]{12,}|(?:token|api_key|key)=[^&\s]+)','[hidden]',str(txt))
    return s[:24000]

_bridge_state={'j':None,'t0':0.0,'state':'idle','art_key':None,'art_b64':'','gpu_q':None,'gpu_c':None,'gpu_fail':False,'gpu_luids':None,'music_playing':False}
_EXEC_TOOLS={'open_app','close_app','window_action','click_at','mouse_click','mouse_drag','mouse_path','move_mouse','mouse_button','scroll','type_text','press_keys','click_on_screen','describe_screen','locate_on_screen','inspect_window_ui','play_music','media_control'}

def _active_model(j,provider_name):
    if not j or not getattr(j,'brain',None): return ''
    b=j.brain
    p=(provider_name or '').strip().lower()
    if p=='gemini': return getattr(b.gemini,'active_model','') or getattr(j.settings.ai,'gemini_model','')
    if p=='ollama': return getattr(b.ollama,'model','')
    if p=='offline': return 'offline'
    c=getattr(b,'clouds',{}).get(p)
    return getattr(c,'model','') if c else ''

def _fg_label():
    try:
        from jarvis import winapi
        fg=winapi.foreground_window()
        return fg.label() if fg else ''
    except Exception:
        return ''

def _sanitize_issues(issues):
    if not isinstance(issues,dict): return {}
    return {str(k):clean(v)[:140] for k,v in issues.items() if v}

def event(ev):
    t=ev['type']
    j=_bridge_state.get('j')
    if t=='heard':
        _bridge_state['t0']=time.monotonic()
        emit(t,text=clean(ev.get('text','')))
    elif t=='reply':
        t0=_bridge_state.get('t0',0.0)
        lat=int(round((time.monotonic()-t0)*1000)) if t0>0 else 0
        _bridge_state['t0']=0.0
        emit(t,text=clean(ev.get('text','')),latency_ms=lat)
    elif t=='alert':
        emit(t,text=clean(ev.get('text','')),level=str(ev.get('level','info')))
    elif t=='state':
        _bridge_state['state']=ev['state']
        emit(t,state=ev['state'])
    elif t=='wake_pulse':
        emit('wake_pulse',source=str(ev.get('source','wake')))
    elif t=='level':
        b=ev.get('bands')
        if b is not None: emit(t,value=float(ev['value']),source=str(ev.get('source','')),bands=list(b))
        else: emit(t,value=float(ev['value']),source=str(ev.get('source','')))
    elif t=='voice':
        if not test and str(ev.get("status","")).startswith("error"):
            emit("health632",code="Microphone or voice initialization failed")
        emit(t,status=ev['status'].split(':')[0],wake=ev.get('wake',False),stt=ev.get('stt',''),partial=clean(ev.get('partial',''))[:200],session=bool(ev.get('session_active',False)),session_turns=int(ev.get('session_turns',0) or 0))
    elif t=='ai':
        prov=ev.get('provider','')
        emit(t,provider=prov,model=_active_model(j,prov),online=(prov!='offline'),issues=_sanitize_issues(ev.get('issues')))
    elif t=='api_usage':
        emit('api_usage',today=ev.get('today',{}),recoveries=int(ev.get('recoveries',0) or 0),last_latency_ms=float(ev.get('last_latency_ms',0.0) or 0.0))
    elif t=='dnd':
        emit('dnd',enabled=bool(ev.get('enabled',False)))
    elif t=='net':
        emit(t,online=bool(ev.get('online',True)))
    elif t=='step541' and not test:
        emit(t,name=str(ev['name']),ok=bool(ev['ok']))
    elif t=='cortex_stage' and not test:
        emit('cortex_stage',stage=str(ev.get('stage','')),level=str(ev.get('level','')),goal=clean(ev.get('goal',''))[:120],verified=bool(ev.get('verified',True)))
    elif t=='cortex_suggestion' and not test:
        emit('cortex_suggestion',id=str(ev.get('id','')),category=str(ev.get('category','')),urgency=str(ev.get('urgency','low')),title=clean(ev.get('title',''))[:180],evidence=clean(ev.get('evidence',''))[:180],delivery_mode=str(ev.get('delivery_mode','DASHBOARD_SUGGESTION')))
    elif t=='tool':
        if supervisor and supervisor.active:supervisor.status(supervisor.active,'Executing')
        name=str(ev.get('name',''))
        fg=_fg_label()
        try: args_s=clean(json.dumps(ev.get('args',{}),ensure_ascii=False))[:240]
        except Exception: args_s=''
        emit('tool',name=name,args=args_s,app=fg)
        if name in _EXEC_TOOLS:
            emit('state',state='executing',tool=name,app=fg)
    elif t=='ringing': emit(t,on=ev['on'])

async def _read_thumb_b64(props):
    try:
        thumb=getattr(props,'thumbnail',None)
        if not thumb: return ''
        stream=await thumb.open_read_async()
        sz=int(getattr(stream,'size',0) or 0)
        if sz<=0 or sz>524288: return ''
        from winrt.windows.storage.streams import DataReader,InputStreamOptions
        reader=DataReader(stream.get_input_stream_at(0))
        loaded=await reader.load_async(sz)
        buf=bytearray(loaded)
        reader.read_bytes(buf)
        reader.close();stream.close()
        return base64.b64encode(bytes(buf)).decode('ascii')
    except Exception:
        return ''

def _app_label(source_id):
    s=(source_id or '').lower()
    if 'applemusic' in re.sub('[^a-z0-9]','',s): return 'Apple Music'
    if 'spotify' in s: return 'Spotify'
    if 'chrome' in s or 'msedge' in s: return 'Browser Media'
    name=source_id.split('!')[0].split('.')[-1] if source_id else 'Media'
    return name[:28]

mobile_track650=""
async def track(action):
    global mobile_track650
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    m=await M.request_async()
    all_sessions=list(m.get_sessions())
    apple=[x for x in all_sessions if 'applemusic' in re.sub('[^a-z0-9]','',x.source_app_user_model_id.lower())]
    s=None
    if len(apple)==1:
        s=apple[0]
    elif len(apple)>1:
        if action:
            emit("notice",text="Multiple Apple Music sessions. Select one in Windows.")
            return
        s=next((x for x in apple if getattr(x.get_playback_info(),'playback_status',None) in (4,'PLAYING')),apple[0])
    elif not action:
        # Fallback for read-only status display when Apple Music is closed and another player is active.
        s=next((x for x in all_sessions if getattr(x.get_playback_info(),'playback_status',None) in (4,'PLAYING')),None)
        if s is None and len(all_sessions)==1: s=all_sessions[0]
    if s is None:
        mobile_track650=''
        from jarvis.tools import lighting_plus
        lighting_plus.PLUS.apple_playing651=False
        _bridge_state['music_playing']=False
        emit('music',title='',artist='',playing=False,shuffle=False,app='',pos_s=0,dur_s=0,vol=-1,muted=False,art='')
        if action and action!='call_pause': emit('notice',text='Start a track in Apple Music first.')
        return
    def shuffled():
        return getattr(s.get_playback_info(),'is_shuffle_active',None)
    expected=None
    act_name=action.get('action','') if isinstance(action,dict) else action
    seek_s=action.get('pos_s',None) if isinstance(action,dict) else None
    if act_name:
        if act_name=='seek' and seek_s is not None:
            try: ok=await s.try_change_playback_position_async(int(max(0,float(seek_s))*10000000))
            except Exception: ok=False
        elif act_name=='call_pause':
            st=s.get_playback_info().playback_status
            if getattr(st,'name','').upper()!='PLAYING' and getattr(st,'value',st)!=4:return
            ok=await s.try_pause_async()
        elif act_name=="repeat":
            from winrt.windows.media import MediaPlaybackAutoRepeatMode
            previous=getattr(s.get_playback_info(),"auto_repeat_mode",None)
            if previous is None:
                return
            expected_repeat=MediaPlaybackAutoRepeatMode((int(previous)+1)%3)
            ok=await s.try_change_auto_repeat_mode_async(expected_repeat)
        elif act_name=='shuffle':
            expected=not bool(shuffled())
            ok=await s.try_change_shuffle_active_async(expected)
        elif act_name in ('previous','toggle','next','play','pause'):
            mth={'previous':'try_skip_previous_async','next':'try_skip_next_async','toggle':'try_toggle_play_pause_async','play':'try_play_async','pause':'try_pause_async'}
            ok=await getattr(s,mth[act_name])()
        else: return
        await asyncio.sleep(.35)
        if act_name not in ('call_pause','seek') and (not ok or (expected is not None and shuffled()!=expected)):
            emit('notice',text='Apple Music did not confirm this change.')
    p=await s.try_get_media_properties_async()
    st=s.get_playback_info().playback_status
    playing=getattr(st,'name','').upper()=='PLAYING' or getattr(st,'value',st)==4
    from jarvis.tools import lighting_plus
    lighting_plus.PLUS.apple_playing651=bool(playing and apple)
    _bridge_state['music_playing']=bool(playing)
    title=(p.title or '') if p else ''
    artist=(p.artist or '') if p else ''
    pos_s,dur_s=0,0
    try:
        tl=s.get_timeline_properties()
        if tl:
            pos_s=max(0,int(tl.position.total_seconds()))
            dur_s=max(0,int(tl.end_time.total_seconds()))
    except Exception:
        pass
    vol,muted=-1,False
    try:
        from jarvis.tools import system as sys_tools
        v,mu=sys_tools.get_volume()
        if v is not None: vol=int(v)
        if mu is not None: muted=bool(mu)
    except Exception:
        pass
    art_key=(title,artist)
    if title and art_key!=_bridge_state['art_key']:
        _bridge_state['art_key']=art_key
        _bridge_state['art_b64']=await _read_thumb_b64(p) if p else ''
    elif not title:
        _bridge_state['art_key']=None
        _bridge_state['art_b64']=''
    mobile_track650=' · '.join(filter(None,(title,artist)))
    repeat=getattr(st,"auto_repeat_mode",None)
    if act_name=="repeat" and repeat!=expected_repeat:
        emit("notice",text="Repeat change unconfirmed.")
    emit('music',title=title,artist=artist,playing=playing,shuffle=bool(shuffled()),repeat=getattr(repeat,"name",""),
         album=getattr(p,'album_title','') or '',app=_app_label(getattr(s,'source_app_user_model_id','')),pos_s=pos_s,dur_s=dur_s,
         vol=vol,muted=muted,art=_bridge_state['art_b64'])

import base64, hmac, secrets, socket, ipaddress
from datetime import datetime, timedelta
pair_file=(root if test else Path(os.environ['LOCALAPPDATA'])/'JarvisOrb')/'mobile4.dat'
stamp_format='%Y-%m-%d %H:%M'
mobile_lock=threading.RLock()
class TabletError(Exception):pass

def valid_pair(ip,key):
    try:
        addr=ipaddress.IPv4Address(ip)
        if not any(addr in ipaddress.IPv4Network(n) for n in ('192.168.0.0/16','172.16.0.0/12','10.0.0.0/8')):raise ValueError
    except ValueError:raise TabletError('Enter the private Wi-Fi IPv4 address shown on the tablet.')
    if not re.fullmatch('[0-9a-f]{20}',key):raise TabletError('Enter the 20-character code shown in Jarvis Mobile.')
    return str(addr),key

def load_pair():
    if test or not pair_file.exists():raise TabletError('Pair your tablet in the Jarvis Mobile panel first.')
    import win32crypt
    return valid_pair(*json.loads(win32crypt.CryptUnprotectData(pair_file.read_bytes(),None,None,None,1)[1]))

def write_pair(pair):
    import win32crypt
    if test:raise TabletError('Pairing disabled during self-test.')
    pair_file.parent.mkdir(parents=True,exist_ok=True)
    blob=win32crypt.CryptProtectData(json.dumps(pair).encode(),None,None,None,None,1)
    tmp=pair_file.with_suffix('.tmp')
    tmp.write_bytes(blob)
    tmp.replace(pair_file)

def exchange(pair,cmd):
    ip,key=valid_pair(*pair)
    deadline=time.monotonic()+5
    def mac(body):
        return base64.b64encode(hmac.digest(key.encode(),body.encode(),'sha256')).decode()
    with socket.create_connection((ip,43827),timeout=3) as s:
        def read(n):
            data=b''
            while len(data)<n:
                left=deadline-time.monotonic()
                if left<=0:raise TimeoutError
                s.settimeout(left)
                chunk=s.recv(n-len(data))
                if not chunk:raise OSError
                data+=chunk
            return data
        def frame():return read(int.from_bytes(read(2),'big')).decode('ascii')
        challenge=frame()
        if not re.fullmatch('[0-9a-f-]{36}',challenge):raise OSError
        nonce=secrets.token_hex(16)
        body=challenge+nonce+cmd
        s.sendall(b''.join(len(x).to_bytes(2,'big')+x.encode() for x in (nonce,cmd,mac('Q:'+body))))
        result,proof=frame(),frame()
        if not hmac.compare_digest(proof,mac('A:'+body+':'+result)):raise OSError
        if result=='PERMISSION':raise TabletError('Allow notifications and Alarms & reminders in Jarvis Mobile.')
        if result=='PAST':raise TabletError('That time has passed on the tablet. Check both clocks.')
        if result=='ERROR':raise TabletError('The tablet could not complete that request. Check Jarvis Mobile.')
        return result

def mobile_times(pair):
    raw=exchange(pair,'LIST')
    if raw=='[]':return []
    if not (raw.startswith('[') and raw.endswith(']')):raise OSError
    return sorted(datetime.strptime(t,stamp_format).strftime(stamp_format) for t in raw[1:-1].split(', '))

class TabletTimeError(TabletError):
    """Only a failed time interpretation can trigger a spoken time correction."""

def clock_text(text):
    t=text.casefold().strip()
    t=re.sub(r'\bs[\s-]*(?:10|ten)\b',' ',t)
    t=re.sub(r'\bone(?:[- ]time)?\s+(?=alarm\b)','',t)
    for i,name in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split()):
        t=re.sub(r'\b'+name+r'\b',str(i),t)
    # Recognizer output includes both "9.30am" and "9.30 a.m.".
    # Preserve numeric separators before normalizing meridiem punctuation.
    t=re.sub(r'(?<=\d)\s*[.:]\s*(?=\d)',':',t)
    t=re.sub(r'(?<![a-z])([ap])\s*\.?\s*m\b\.?',r'\1m',t)
    t=re.sub(r'\b(\d{1,2})\s+([0-5]\d)(?=\s*(?:am|pm)\b)',r'\1:\2',t)
    return t.strip(' .,!?')

def mobile_time(text,now=None):
    now=now or datetime.now()
    t=clock_text(text)
    if re.search(r'\b(?:daily|each|every\w*|week\w*|repeat\w*|mon|tue|wed|thu|fri|sat|sun|(?!today\b)\w+days?)\b',t):
        raise TabletTimeError('Tablet alarms are one-time only. Which time today or tomorrow?')
    if re.search(r'\b(?:minutes?|hours?|seconds?|next|after|tonight|noon|midnight|evening|afternoon)\b',t) or ('today' in t and 'tomorrow' in t):
        raise TabletTimeError('Please give the tablet alarm time with AM or PM and say today or tomorrow.')
    matches=list(re.finditer(r'\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b',t))
    if len(matches)!=1 or re.search(r'[\d:]',' '.join([t[:matches[0].start()],t[matches[0].end():]])):
        raise TabletTimeError('I need one tablet alarm time. Please say the time with AM or PM.')
    hour,minute,period=matches[0].groups()
    h=int(hour)
    if minute and int(minute)>59:
        raise TabletTimeError('Minutes must be between 00 and 59. What time should I use?')
    if period:
        if not 1<=h<=12:raise TabletTimeError('Use an hour from 1 to 12 with AM or PM.')
        h=h%12+(12 if period=='pm' else 0)
    elif h>23 or not minute:
        raise TabletTimeError('Include AM or PM, or use a 24-hour time such as 10:00.')
    at=now.replace(hour=h,minute=int(minute or 0),second=0,microsecond=0)
    if re.search(r'\btomorrow\b',t):at+=timedelta(days=1)
    elif at<=now:
        if re.search(r'\btoday\b',t):raise TabletTimeError('That time has passed today. What time should I use?')
        at+=timedelta(days=1)
    return at.strftime(stamp_format)

def correction_only(text):
    return bool(re.fullmatch(r'(?:(?:hey |okay |ok )?jarvis[ ,]+)?(?:actually[ ,]+|please |at |for |make it )*(?:(?:today|tomorrow) )?\d{1,2}(?::\d{2})?\s*(?:am|pm)?(?: (?:today|tomorrow))?(?: please)?',clock_text(text)))

def mobile_do(r):
    a=r['action']
    if a=='forget':
        if not test:pair_file.unlink(missing_ok=True)
        return 'Pairing removed here. Reset the tablet code to revoke access.',None
    if a=='info':
        return ('Saved tablet at '+load_pair()[0]+'. Refresh to check the link.' if pair_file.exists() and not test else 'Start the Wi-Fi link in Jarvis Mobile on your tablet.'),None
    pair=valid_pair(r['ip'].strip(),r['key'].strip().lower()) if a=='pair' else load_pair()
    if a in ('pair','list'):
        times=mobile_times(pair)
        if a=='pair':
            write_pair(pair)
            return 'Paired with the tablet at '+pair[0]+'.',times
        return (('Jarvis alarms only: '+', '.join(times)) if r.get('voice') else ('Tablet connected. '+str(len(times))+' upcoming.')) if times else 'No Jarvis alarms. Check Samsung Clock separately.',times
    if a=='battery':
        level=int(exchange(pair,'BATTERY'))
        if not 0<=level<=100:raise OSError
        return f'Tablet battery is {level}%.',None
    if a=='ring':
        if exchange(pair,'RING')!='REQUESTED':raise OSError
        return 'The tablet received the ring request.',None
    if a=='clock':
        stamp=mobile_time(r['text'])
        status=exchange(pair,'CLOCK '+stamp)
        if status=='TAP':return 'Tap the tablet notification within 45 seconds to set '+stamp+' in Samsung Clock. Check Clock afterward.',None
        if status=='SENT':return 'Requested '+stamp+' in Samsung Clock. Check Clock to confirm.',None
        if status=='RANGE':raise TabletError('Samsung Clock needs the next occurrence within 24 hours. Use the Jarvis alarm button for later dates.')
        if status=='MISSING':raise TabletError('Samsung Clock is unavailable. Check the app on your tablet.')
        raise TabletError('Samsung Clock request failed. Check Jarvis Mobile 4.3.')
    if a=='testalarm':
        a='set'
        r={'text':(datetime.now()+timedelta(minutes=2)).strftime('%H:%M')}
    if a not in ('set','cancel'):raise TabletError('Unknown tablet command.')
    if a=='cancel' and r.get('stamp'):
        stamp=datetime.strptime(r['stamp'],stamp_format).strftime(stamp_format)
    else:
        stamp=mobile_time(r['text'])
        if a=='cancel' and stamp not in mobile_times(pair):
            raise TabletError('No matching alarm. Refresh the tablet list and choose one to cancel.')
    result=exchange(pair,a.upper()+' '+stamp)
    if result=='ABSENT':raise TabletError('The tablet no longer has that alarm.')
    if result!=('SET ' if a=='set' else 'CANCELLED ')+stamp:raise OSError
    msg='Tablet alarm '+('set for ' if a=='set' else 'cancelled for ')+datetime.strptime(stamp,stamp_format).strftime('%d %b at %I:%M %p')+'.'
    return msg,None

def mobile_request(r):
    with mobile_lock:
        try:
            msg,rows=mobile_do(r)
            return dict(text=msg,rows=rows,ok=True)
        except TabletTimeError as e:return dict(text=str(e),ok=False,ask_time=True)
        except TabletError as e:return dict(text=str(e),ok=False)
        except Exception:return dict(text='Tablet did not confirm. Check Start Wi-Fi link on the tablet, then click Refresh before retrying.',ok=False)

def mobile_voice(text,kind,pending,source):
    t=text.lower()
    if kind=='clock':
        if re.search(r"\b(?:don['’]?t|not|never|skip|change|edit|move|snooze|timers?|disable|except)\b",t) or ('all' in t.split() and not re.search(r'\b(list|show)\b',t)):
            return 'Use the tablet panel to manage individual one-time Jarvis alarms.'
        if re.search(r'\b(?:cancel|delete|remove|clear)\b',t):
            if re.search(r'\b(?:all|show|list|how|what|which|can i)\b',t):return 'Open the tablet panel and choose one alarm to cancel.'
            kind='cancel'
        elif re.search(r'\b(?:list|show|check|what|which|view|manage)\b',t):kind='list'
        elif re.search(r'\b(?:set|create|add|wake me|put|schedule)\b',t):kind='set'
        elif re.search(r'\d',clock_text(t)):
            pending[source]=time.monotonic()+60
            return 'Did you want a tablet alarm? Say the time again with AM or PM to set it.'
        else:kind='list'
    if kind=='find':
        if re.search(r"\b(?:don['’]?t|not|never|stop)\b",t):return 'Use Stop on the tablet to silence it.'
        kind='ring'
    if kind=='set':kind='clock'
    if kind in ('cancel','list') and 'samsung clock' in t:return 'Manage Samsung Clock alarms directly in Clock on the tablet.'
    result=mobile_request(dict(action=kind,text=text,voice=True))
    if result.get('ask_time') and kind=='clock':pending[source]=time.monotonic()+60
    if not result['ok'] and (test or not pair_file.exists()):emit('galaxy',action='mobile')
    return result['text']


def tablet_phrase(text):
    # Common speech transcriptions of "set an alarm" and "set up one".
    if not re.search(r'\b(?:tablet|tab|galaxy|samsung|mobile|phone)\b',text,re.I):
        return text
    text=re.sub(r'^(?:hey jarvis[ ,]+)?(?:so[ ,]+)?certain alarm\b','set an alarm',text,flags=re.I)
    text=re.sub(r'\bset\s*(?:up\s+)?(?:one|1)\s+(?:alarm\s+)?(?=(?:at|for|of)\s+(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b|\d{1,2}[:.]\d{2})','set an alarm ',text,flags=re.I)
    text=re.sub(r'\bset\s*up\s+(?=(?:an? )?alarm\b)','set ',text,flags=re.I)
    return text

def device_route(text):
    """Local-only paths. A tablet alarm must never fall through to a PC alarm."""
    text=tablet_phrase(text)
    t=' '.join(re.sub(r"[^a-z0-9]+"," ",text.lower()).split())
    if re.search(r'\b(?:browser|new|chrome|edge|firefox|incognito|current) tab\b',t) and 'tablet' not in t:return None
    target=bool(re.search(r'\b(?:tab|tablet|galaxy|samsung|s10 lite|mobile|phone)\b',t))
    if re.fullmatch(r'(?:please )?(?:open|show|check|manage|list)(?: me)?(?: my| the)?(?: laptop| pc| jarvis)? (?:alarms|timers|alarms and timers|alarm manager)',t):
        return 'alarms','Here are your laptop alarms and timers.'
    if t in ('connect my tablet','pair my tablet','link my tablet'):return 'mobile','Open Pair tablet in Jarvis Mobile.'
    if t in ('open phone link','connect my phone','link my phone'):
        return 'link','Opening Phone Link. Choose Android and pair your Galaxy Tab.'
    if not target:return None
    if re.search(r'\b(?:alarms?|timers?|clock|snooze|wake me)\b',t):
        return 'clock','Opening Phone Link for Samsung Clock. Make and save the change there. No laptop alarm was changed.'
    if re.search(r'\b(?:find|ring|locate|lost)\b',t):
        return 'find','Opening Samsung Find. Select your tablet and choose Ring.'
    if re.search(r'\b(?:battery|charge|charging|power level)\b',t):
        return 'battery','Check the battery in Phone Link. I will show a percentage if Windows provides one.'
    if re.search(r'\b(?:whatsapp|whats app)\b',t):
        return 'whatsapp','Opening Phone Link for WhatsApp.'
    if re.search(r'\b(?:call|calls|dialer|dialler)\b',t):
        return 'calls','Opening the calls view in Phone Link, if available.'
    if re.search(r'\b(?:notifications?|alerts?)\b',t):
        return 'notifications','Opening Phone Link for your notifications.'
    if re.search(r'\b(?:messages?|texts?|sms)\b',t):
        return 'messages','Opening messages in Phone Link.'
    if re.search(r'\b(?:mirror|screen|display)\b',t):
        return 'screen','Opening Phone Link. Approve screen sharing on the tablet if asked.'
    if re.search(r'\b(?:apps?|applications?)\b',t):
        return 'apps','Opening the app list in Phone Link.'
    if re.fullmatch(r'(?:open|show|check|manage)(?: me)?(?: my| the)? (?:samsung )?(?:galaxy )?(?:tablet|tab|phone|mobile)(?: s10 lite)?',t):
        return 'dashboard','Here are your tablet controls.'
    return None

# Apple Music screen controls. All lookups are scoped to the Apple Music process.
import subprocess, unicodedata
from collections import namedtuple
music_busy=threading.Lock()
MusicBox=namedtuple('MusicBox','label x y width height control',defaults=[None])
class MusicProblem(Exception):pass

def music_key(value):
    s=unicodedata.normalize('NFKC',value).casefold()
    s=' '.join(re.findall(r'[^\W_]+',s))
    return 'dhh' if s in ('d h h','d hh','dh h','dee h h','d double h','dee double h','d aitch aitch') else s

def _looks_compound_guard(text):
    """Detect trailing unrelated command clauses without breaking artist names or 'play and shuffle'."""
    t=' '.join((text or '').strip(' .!?').split())
    if re.search(r'\s*(?:;\s+|,\s*then\s+|\band\s+then\s+)(?:tell\s+me|what|check|show|open|launch|close|switch|play|pause|resume|shuffle|mute|unmute|set\s+(?:a|an|the|my)|start\s+(?:a|an|the|my)|volume|lower|raise|turn|explain|remember)\b',t,re.I):
        return True
    if re.search(r'\s+\band\s+(?:(?:then|also|please|just)\s+)*(?:tell\s+(?:me|us)\s+what|tell\s+(?:me|us)\s+the\s+time|what(?:\'s|\s+is)\s+(?:currently\s+)?playing|what\s+(?:song|track)\s+is|what(?:\'s|\s+is)\s+(?:the\s+time|my\s+battery|the\s+weather)|how\s+much\s+(?:time|battery)|check\s+(?:(?:the|my)\s+)?(?:timer|timers|battery|weather|status|system|playback)|open\s+(?:up\s+)?[a-z0-9]|launch\s+|close\s+|switch\s+to|play\s+|pause\b|resume\b|shuffle\b(?!\s*$)|mute\b|unmute\b|set\s+(?:a|an|the|my)\s+|start\s+(?:a|an|the|my)\s+|lower\s+(?:the\s+)?volume|raise\s+(?:the\s+)?volume|volume\s+(?:up|down|to|\d)|explain\s+|summari[sz]e\s+)',t,re.I):
        if re.fullmatch(r'(?:hey |ok )?(?:jarvis[, ]+)?(?:please )?(?:play\s+and\s+shuffle|shuffle\s+and\s+play)\s+.+',t,re.I):
            return False
        return True
    return False

def playlist_intent(text,source='voice'):
    if _looks_compound_guard(text):return None
    t=' '.join(text.strip(' \n.,!?').split())
    t=re.sub(r'^(?:(?:hey |ok )?jarvis[, ]+|please |can you |could you |would you |alright[, ]+|just )+','',t,flags=re.I)
    t=re.sub(r'(?:(?: on| in| using| from) apple music| for me| please| now)+$','',t,flags=re.I).rstrip(' ,.?!')
    if re.search(r'\b(?:spotify|youtube|amazon music|tablet|phone|do not|never|without|don.t)\b',t,re.I):return None
    t=re.sub(r"^(?:where is|where's|find) (.+? playlist)$",r'open \1',t,flags=re.I)
    if re.fullmatch(r'(?:show|list|read|scan|find)(?: me)?(?: all)?(?: my| the)?(?: apple music)? playlists',t,re.I):return 'list',''
    if re.fullmatch(r'(?:show|open)(?: me)?(?: my| the)? apple music (?:controls|player|shortcuts)',text.strip(' .?!'),re.I):return 'panel',''
    if re.fullmatch(r'(?:shuffle|enable shuffle|turn on shuffle|shuffle (?:the )?(?:current playlist|music))',t,re.I):return 'current',''
    nav=re.fullmatch(r'(?:go to|open|show)(?: me)?(?: my| the)?(?: apple music)? (songs|albums|artists|recently added|all playlists|playlists|favou?rite songs|radio|home|new)',t,re.I)
    if nav and ('apple music' in text.lower() or nav[1].lower() not in ('new','home','radio')):
        return 'nav',{'playlists':'All Playlists','favorite songs':'Favourite Songs'}.get(nav[1].lower(),nav[1].title())
    if source=='voice' and re.fullmatch(r'(?:first of all|shovel|shuffel|shuff le) (?:my |the )?d\s*h\s*h play\s*list',t,re.I):
        return 'shuffle','DHH'
    t=re.sub(r'\bplay list\b','playlist',t,flags=re.I)
    m=re.fullmatch(r'(?:start playing|play and shuffle|play shuffle|shuffle play|put on|play|start|open|show|shuffle)\s+(.+)',t,re.I)
    if not m:return None
    name=m[1]
    verb=t[:-len(name)].strip().casefold()
    end=re.search(r'\s+(?:on shuffle|in shuffle(?: mode)?|shuffled|and shuffle(?: it)?|with shuffle(?: on)?)$',name,re.I)
    if end:name=name[:end.start()]
    mode='shuffle' if 'shuffle' in verb or end else 'open' if verb in ('open','show') else 'play'
    name=re.sub(r'^(?:(?:the|my|apple music|called|named) )+','',name,flags=re.I)
    explicit=bool(re.search(r'(?:^playlist\b|\bplaylist$)',name,re.I))
    name=re.sub(r'^playlist[: ]+(?:(?:called|named|my) )?|\s+playlist$','',name,flags=re.I).strip(' "\'.,!?')
    if not music_key(name) or len(name)>100 or music_key(name) in ('playlist','current','this','the','music','all','playlists','my','off','on','songs','these songs'):return None
    if not explicit and mode!='shuffle' and music_key(name)!='dhh':return None
    if music_key(name)=='dhh':name='DHH'
    return mode,name

def read_label(s):
    return re.sub(r'\s+playlist(?:\s*[•·,].*)?$','',s.strip(),flags=re.I)

def pick_box(boxes,name):
    k=music_key(name)
    if not k:return None
    matches=[b for b in boxes if music_key(b.label)==k]
    if not matches:matches=[b for b in boxes if music_key(read_label(b.label))==k]
    if not matches:return None
    if max(b.y for b in matches)-min(b.y for b in matches)>10:
        raise MusicProblem('More than one playlist matches '+name+'. Please give the full title.')
    return matches[0]

def ocr_lines(words,x,y,zoom):
    lines={}
    for i,word,l,t,w,h in words:lines.setdefault(i,[]).append((word,l,t,l+w,t+h))
    boxes=[]
    for parts in lines.values():
        l=min(p[1] for p in parts);r=max(p[3] for p in parts)
        t=min(p[2] for p in parts);b=max(p[4] for p in parts)
        boxes.append(MusicBox(' '.join(p[0] for p in parts),x+(l+r)/2/zoom,y+(t+b)/2/zoom,(r-l)/zoom,(b-t)/zoom))
    return boxes

def pill_boxes(image,scale):
    # Find the actual contrasting, rounded Play pill and the adjacent crossed arrows.
    import numpy as np
    a=np.asarray(image.convert('L'),dtype=np.int16)
    h,w=a.shape
    found=[]
    for y in range(int(140*scale),min(h-int(28*scale),int(560*scale)),max(1,int(3*scale))):
        line=a[y]
        edges=np.where(abs(np.diff(line))>55)[0]+1
        for x in edges:
            if x<440*scale or x>w-130*scale:continue
            for r in edges[(edges-x>=113*scale)&(edges-x<=148*scale)]:
                cx=(x+r)//2
                if any(abs(cx-b.x)<15*scale for b in found):continue
                col=a[:,int(x+22*scale)]
                ink=col[y]
                if abs(ink-col[y-int(42*scale)])<60 or abs(ink-col[y+int(42*scale)])<60:continue
                breaks=np.where(abs(col-ink)>39)[0]
                above=breaks[breaks<y];below=breaks[breaks>y]
                if not len(above) or not len(below):continue
                top=above[-1];bottom=below[0];cy=(top+bottom)//2
                if not 30*scale<bottom-top<44*scale:continue
                def crop(x1,x2,hh):return a[round(cy-hh*scale):round(cy+hh*scale),round(x1):round(x2)]
                left=crop(cx-46*scale,cx-30*scale,10)
                if not left.size or np.mean(abs(left-ink)>60)>.1:continue
                label=crop(cx-27*scale,cx+27*scale,10)
                if not .08<np.mean(abs(label-ink)>65)<.6:continue
                sx=cx-95*scale
                tile=crop(sx-13*scale,sx+13*scale,12)
                if not tile.size:continue
                bg=np.median(tile);mask=abs(tile-bg)>54
                # Two separate strokes at the left, crossing through the middle.
                def lit(dx,dy,radius=2):
                    ix=round(tile.shape[1]/2+dx*scale);iy=round(tile.shape[0]/2+dy*scale)
                    v=max(1,round(scale*radius))
                    return mask[iy-v:iy+v+1,ix-v:ix+v+1].any()
                if not .045<mask.mean()<.44 or not all(lit(dx,dy) for dx,dy in [(-7,-4),(-7,4),(0,0),(6,-4),(6,4)]):continue
                if lit(-8,0,1) or lit(0,-8,1) or lit(0,8,1):continue
                found.append(MusicBox('Play',cx,cy,r-x,bottom-top))
    return found

class AppleScreen:
    def __init__(self,auto):
        import win32gui,win32process,psutil,ctypes
        self.auto=auto;self.gui=win32gui;self.ocr=None
        self.user=ctypes.windll.user32
        def find_main():
            windows=[]
            def collect(hw,arg):
                try:
                    if not win32gui.IsWindowVisible(hw):return
                    title=win32gui.GetWindowText(hw).casefold().strip()
                    native=win32gui.GetClassName(hw)=='WinUIDesktopWin32WindowClass'
                    if not native and title!='apple music':return
                    if 'mini player' in title or 'miniplayer' in title:return
                    pid=win32process.GetWindowThreadProcessId(hw)[1]
                    if psutil.Process(pid).name().casefold()!='applemusic.exe':return
                    x,y,r,b=win32gui.GetWindowRect(hw)
                    if not win32gui.IsIconic(hw) and (r-x<250 or b-y<150):return
                    windows.append(((title=='apple music',native,(r-x)*(b-y)),hw,pid))
                except Exception:pass
            win32gui.EnumWindows(collect,None)
            return max(windows)[1:] if windows else None
        def launch():
            from jarvis.tools.apple_music import APP_ID
            subprocess.Popen(['explorer.exe','shell:AppsFolder\\'+APP_ID])
        found=find_main()
        fresh_launch=not found
        if not found:
            launch()
            for _ in range(60):
                time.sleep(.25);found=find_main()
                if found or halt.is_set():break
        if not found:raise MusicProblem('I could not find the main Apple Music window. Exit MiniPlayer and retry.')
        self.find_main=find_main
        self.handle,self.pid=found
        self.end=time.monotonic()+33
        self.prepare_window()
        if fresh_launch:
            settle=time.monotonic()+5
            while time.monotonic()<settle and not halt.is_set():
                if self.field() is not None:break
                time.sleep(.3)
        else:
            time.sleep(.3)
        self.end = time.monotonic() + 60
        self.check()

    def prepare_window(self):
        hw=self.handle;gui=self.gui
        if gui.IsIconic(hw):gui.ShowWindow(hw,9)
        if not self.user.IsZoomed(hw):gui.ShowWindow(hw,3)
        try:gui.SetForegroundWindow(hw)
        except Exception:pass
        try:self.w=self.auto.ControlFromHandle(hw)
        except Exception:self.w=None
        if gui.GetForegroundWindow()!=hw and self.w:
            try:self.w.SetActive(waitTime=.2)
            except Exception:pass
        if gui.GetForegroundWindow()!=hw:
            try:
                from jarvis import winapi as _winapi
                _winapi.activate_and_verify(hw)
            except Exception:pass
        if gui.GetForegroundWindow()!=hw:
            from jarvis.tools.apple_music import APP_ID
            subprocess.Popen(['explorer.exe','shell:AppsFolder\\'+APP_ID])
        last=None
        for i in range(32):
            time.sleep(.125)
            if halt.is_set():raise MusicProblem('Apple Music stopped.')
            if gui.GetForegroundWindow()!=hw:
                if i in (4,12) and hasattr(self,'find_main'):
                    found=self.find_main()
                    if found and found[1]==self.pid:
                        hw=self.handle=found[0]
                        if gui.IsIconic(hw):gui.ShowWindow(hw,9)
                        if not self.user.IsZoomed(hw):gui.ShowWindow(hw,3)
                        try:gui.SetForegroundWindow(hw)
                        except Exception:pass
                continue
            if not self.user.IsZoomed(hw):
                if i in (3,11):gui.ShowWindow(hw,3)
                continue
            frame=self.bounds()
            if frame==last and frame[2]-frame[0]>400 and frame[3]-frame[1]>240:break
            last=frame
        else:
            if gui.GetForegroundWindow()!=hw:raise MusicProblem('Windows kept Apple Music in the background. Bring it forward and retry.')
            raise MusicProblem('Apple Music could not maximize. Exit MiniPlayer and retry.')
        self.scale=(self.user.GetDpiForWindow(hw) or 96)/96
        self.frame=frame
        self.width=frame[2]-frame[0];self.height=frame[3]-frame[1]
        try:self.w=self.auto.ControlFromHandle(hw)
        except Exception:pass
        self.check()

    def bounds(self):
        import ctypes
        from ctypes import wintypes
        rc=wintypes.RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(self.handle,9,ctypes.byref(rc),ctypes.sizeof(rc))==0:
            return rc.left,rc.top,rc.right,rc.bottom
        return self.gui.GetWindowRect(self.handle)
    def check(self,x=None,y=None):
        if supervisor and supervisor.active and supervisor.active["cancel"]:raise MusicProblem("Cancelled.")
        if halt.is_set() or time.monotonic()>self.end:raise MusicProblem('Apple Music took too long to respond. Please retry.')
        if hasattr(self,'find_main') and self.gui.IsWindow(self.handle):
            import win32process
            if win32process.GetWindowThreadProcessId(self.handle)[1]!=self.pid:raise MusicProblem('Apple Music window changed. Input stopped.')
        if self.gui.GetForegroundWindow()!=self.handle or self.bounds()!=self.frame:
            raise MusicProblem('Apple Music moved or lost focus. Bring it forward and retry.')
        if x is not None:
            pt=(int(self.frame[0]+x),int(self.frame[1]+y))
            if not (0<=x<self.width and 0<=y<self.height) or self.user.GetAncestor(self.gui.WindowFromPoint(pt),2)!=self.handle:
                raise MusicProblem('Something is covering the Apple Music control. Move it aside and retry.')
            return pt
    def image(self):
        from PIL import ImageGrab
        self.check()
        im=ImageGrab.grab(bbox=self.frame,all_screens=True)
        self.check()
        return im
    def words(self,im,area,zoom=1):
        import struct
        x,y,r,b=map(round,area)
        if r<=x or b<=y:return []
        tile=im.crop((x,y,r,b)).convert('RGB')
        if zoom!=1:tile=tile.resize((tile.width*zoom,tile.height*zoom))
        if self.ocr is None:
            self.ocr=subprocess.Popen([os.environ['ORB_DESKTOP_EXE'],'--music-ocr'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        proc=self.ocr
        timer=threading.Timer(5,lambda:proc.kill() if proc.poll() is None else None)
        timer.start()
        try:
            proc.stdin.write(struct.pack('<ii',*tile.size)+tile.tobytes('raw','BGRX'))
            proc.stdin.flush()
            result=json.loads(proc.stdout.readline())
            return ocr_lines(result,x,y,zoom)
        except Exception:raise MusicProblem('Windows could not read the Apple Music labels. Check English text recognition.')
        finally:timer.cancel()
    def close(self):
        if self.ocr:
            try:self.ocr.stdin.close();self.ocr.wait(1)
            except Exception:self.ocr.kill()
    def nodes(self,side):
        # Exclude the transport bar and prune irrelevant subtrees before reading children.
        if self.w is None:return []
        s=self.scale;left,top=self.frame[:2]
        limit=time.monotonic()+.85
        todo=[(self.w,0)];items=[]
        while todo and time.monotonic()<limit:
            c,d=todo.pop()
            try:
                if d:
                    r=c.BoundingRectangle
                    x1=r.left-left;x2=r.right-left;y1=r.top-top;y2=r.bottom-top
                    if x2>x1 and y2>y1:
                        if (side and x1>290*s) or (not side and x2<292*s):continue
                        if y2<75*s or y1>self.height:continue
                        if not side and y1>570*s:continue
                        if (x2<302*s if side else x1>=290*s) and not c.IsOffscreen and c.ProcessId==self.pid:
                            k=c.ControlTypeName
                            if k in ('ListItemControl','TextControl','TreeItemControl','ButtonControl','HeaderControl','GroupControl','HyperlinkControl','CustomControl','DataItemControl'):
                                n=(c.Name or '').strip()
                                if n and len(n)<140 and y2-y1<90*s:
                                    items.append(MusicBox(n,(x1+x2)/2,(y1+y2)/2,x2-x1,y2-y1,c))
                                if side and n and k in ('TreeItemControl','ListItemControl') and music_key(n) not in ('playlists','library'):continue
                if d<23:todo.extend((child,d+1) for child in reversed(c.GetChildren()))
            except Exception:continue
        return items
    def click(self,x,y):
        px,py=self.check(x,y)
        self.auto.Click(px,py,waitTime=.23)
    def wheel(self,x,y,ticks):
        px,py=self.check(x,y)
        self.auto.MoveTo(px,py,moveSpeed=0,waitTime=.05)
        self.check(x,y)
        (self.auto.WheelUp if ticks>0 else self.auto.WheelDown)(abs(ticks),interval=.025,waitTime=.31)
    def choose(self,b):
        self.check(b.x,b.y)
        if b.control is not None:
            try:
                c=b.control
                if c.ProcessId!=self.pid or c.IsOffscreen or not c.IsEnabled or c.Name.strip()!=b.label:raise MusicProblem('Apple Music changed during selection. Retry.')
                r=c.BoundingRectangle
                if abs((r.top+r.bottom)/2-self.frame[1]-b.y)>4:raise MusicProblem('Apple Music is still scrolling. Retry.')
            except MusicProblem:raise
            except Exception:raise MusicProblem('Apple Music changed during selection. Retry.')
        self.click(b.x,b.y)

    def side_text(self):
        s=self.scale;im=self.image()
        labels=self.words(im,(70*s,88*s,276*s,self.height-53*s),2)
        return [b for b in labels if b.y>97*s and b.y<self.height-62*s]
    def sidebar(self,mode,name):
        s=self.scale
        nav=mode=='nav'
        if self.width<1040*s:raise MusicProblem('Use the full Apple Music window with the Playlists sidebar visible.')
        x=152*s;y=self.height*.57
        items=self.nodes(True)
        # Sidebar geometry changes when scrolled. Only trust a playlist below its section.
        header=next((b for b in items if music_key(b.label) in ('playlists','all playlists')),None)
        def visible(b):return b.y>98*s and b.y<self.height-61*s and b.width<291*s
        if nav or (header and mode!='list'):
            hit=pick_box([b for b in items if visible(b) and (nav or b.y>header.y+14*s)],name)
            if hit:self.choose(hit);return []
        # Search pinned playlists as well as regular playlists.
        if mode in ('play', 'shuffle', 'open'):
            hit = pick_box(self.side_text(), name)
            if hit:
                fresh = pick_box(self.side_text(), name)
                if fresh and abs(fresh.y-hit.y) < 5*s:
                    self.choose(fresh)
                    return []

        # Start at the top even if an earlier command left the view at the bottom.
        self.wheel(x,y,14)
        time.sleep(.15)
        names=[];seen=set();previous=None;expanded=False;in_section=False
        for step in range(16):
            im=self.image()
            rows=self.words(im,(70*s,88*s,276*s,self.height-53*s),2)
            rows=[b for b in rows if visible(b)]
            if step==0 and not any(music_key(b.label) in ('songs','albums','artists','recently added','all playlists','favourite songs','favorite songs') for b in rows):
                time.sleep(.48);rows=self.side_text()
            markers=[b for b in rows if music_key(b.label) in ('all playlists','favourite songs','favorite songs')]
            if markers:in_section=True
            if nav or not in_section:
                major=self.words(im,(40*s,89*s,215*s,self.height-53*s),2)
                if nav:
                    hit=pick_box(rows,name) or pick_box(major,name)
                    if hit:
                        self.choose(hit);return []
                h=next((b for b in major if music_key(b.label)=='playlists'),None)
                if h and not markers and not expanded and h.y<self.height-147*s:
                    self.choose(h);expanded=True;previous=None;continue
                if step==0 and not h and not any(music_key(b.label) in ('home','new','radio','library','playlists') for b in major):
                    raise MusicProblem('I could not see the Apple Music sidebar. Expand it using the menu at top left.')
            if in_section and not nav:
                boundary=min((b.y for b in markers),default=0)
                valid=[b for b in rows if b.y>=boundary and music_key(b.label) not in ('','all playlists','new playlist')]
                for b in valid:
                    if music_key(b.label) not in seen and b.label.strip() and len(b.label)<=150 and not b.label.endswith(('…','...')):
                        names.append(b.label);seen.add(music_key(b.label))
                if mode!='list':
                    hit=pick_box(valid,name)
                    if hit:
                        # Re-read the same row before committing a click.
                        same=pick_box(self.side_text(),name)
                        if not same or abs(same.y-hit.y)>5*s:raise MusicProblem('The sidebar changed. Please retry.')
                        self.choose(same);return names
            signature=tuple((b.label,round(b.y/5)) for b in rows)
            if signature==previous:break
            previous=signature
            self.wheel(x,y,-3)
        if mode=='list' and names:return names
        if not in_section and not nav:raise MusicProblem('I could not read Playlists in the Apple Music sidebar. Expand that section and retry.')
        raise MusicProblem('I could not find '+name+' in the Apple Music sidebar. Try “show my playlists”.')

    def page_action(self,mode,name):
        s=self.scale
        self.sidebar(mode,name)
        time.sleep(.35)
        # A previously viewed playlist may reopen with the header above the viewport.
        self.wheel(self.width*.72,self.height*.54,14)
        deadline=time.monotonic()+7
        scrolled=False
        while time.monotonic()<deadline:
            nodes=self.nodes(False)
            buttons=[b for b in nodes if b.control.ControlTypeName=='ButtonControl' and b.y>155*s]
            plays=[b for b in buttons if music_key(b.label) in ('play','play all','play '+music_key(name)) and b.width>=70*s]
            for b in plays:
                title=pick_box([t for t in nodes if t.y<b.y-14*s and t.x>b.x-200*s and t.control.ControlTypeName!='ButtonControl'],name)
                if not title:continue
                if mode=='open':return 'Opened '+name+' in Apple Music.'
                if mode=='play':self.choose(b);return None
                sh=[t for t in buttons if 'shuffle' in music_key(t.label).split() and abs(t.y-b.y)<13*s and 35*s<b.x-t.x<155*s]
                if len(sh)==1:self.choose(sh[0]);return None
            im=self.image()
            candidates=pill_boxes(im,s)
            if len(candidates)==1:
                p=candidates[0]
                # The artwork can contain text too. Read only the heading above Play.
                area=(p.x-128*s,max(88*s,p.y-286*s),min(self.width-10*s,p.x+520*s),p.y-24*s)
                title=pick_box(self.words(im,area),name)
                if title and title.height>=14*s:
                    if mode=='open':return 'Opened '+name+' in Apple Music.'
                    # Check that the controls and page did not move during recognition.
                    fresh=self.image()
                    current=pill_boxes(fresh,s)
                    if len(current)!=1 or abs(current[0].x-p.x)+abs(current[0].y-p.y)>4*s:continue
                    if not pick_box(self.words(fresh,area),name):continue
                    self.click(p.x-(95*s if mode=='shuffle' else 0),p.y)
                    return None
            if not scrolled and not candidates:
                self.wheel(self.width*.72,self.height*.54,36);scrolled=True
            time.sleep(.32)
        raise MusicProblem('I selected '+name+' but could not verify its heading and playback buttons. No playback click sent.')

    def search_control(self,c,visual=False):
        # Only a visible single-line edit in the top-left sidebar can receive a query.
        try:
            if c is None or c.ProcessId!=self.pid or c.IsOffscreen or not c.IsEnabled:return None
            if c.ControlTypeName!='EditControl' or getattr(c,'IsPassword',False):return None
            r=c.BoundingRectangle;s=self.scale
            x=(r.left-self.frame[0])/s;y=((r.top+r.bottom)/2-self.frame[1])/s
            if not (-2<=x<108 and 28<=y<=119 and 66<(r.right-r.left)/s<430 and 12<(r.bottom-r.top)/s<76):return None
            aid=(c.AutomationId or '').lower()
            if visual or 'search' in aid or 'search' in (c.Name or '').lower() or aid in ('textbox','querytext'):
                return c
        except Exception:pass
        return None

    def field(self):
        self.check()
        for x,y in ((86,68),(67,57),(84,81)):
            try:
                hit=self.auto.ControlFromPoint(*self.check(x*self.scale,y*self.scale))
                for _ in range(5):
                    if hit is None or hit.ProcessId!=self.pid:break
                    edit=self.search_control(hit)
                    if edit is not None:return edit
                    hit=hit.GetParentControl()
            except MusicProblem:raise
            except Exception:pass
        if self.w is None:
            try:self.w=self.auto.ControlFromHandle(self.handle)
            except Exception:return None
        pending=[self.w];deadline=time.monotonic()+.55
        while pending and time.monotonic()<deadline:
            c=pending.pop()
            if self.search_control(c) is not None:return c
            try:
                if c is not self.w:
                    r=c.BoundingRectangle
                    if r.right>r.left and (r.left>self.frame[0]+390*self.scale or r.top>self.frame[1]+130*self.scale):continue
                pending.extend(reversed(c.GetChildren()))
            except Exception:pass
        return None

    def visual_search(self):
        s=self.scale
        area=(5*s,34*s,min(279*s,self.width),109*s)
        hits=[b for b in self.words(self.image(),area,2) if music_key(b.label) in ('search','search apple music') and b.x<150*s]
        return hits[0] if len(hits)==1 else None

    def submit_query(self,q):
        if not q or len(q)>160 or any(ord(a)<32 for a in q):raise MusicProblem('Give me a short Apple Music search.')
        end=time.monotonic()+9;next_ocr=time.monotonic()+.65
        while time.monotonic()<end:
            box=self.field()
            if box is not None:
                self.check()
                try:box.SetFocus()
                except Exception:pass
                time.sleep(.12)
                if not box.HasKeyboardFocus:
                    r=box.BoundingRectangle
                    self.click((r.left+r.right)/2-self.frame[0],(r.top+r.bottom)/2-self.frame[1])
                box=self.search_control(self.auto.GetFocusedControl(),True)
                if box is not None:break
            if time.monotonic()>=next_ocr:
                b=self.visual_search()
                if b is not None:
                    self.click(b.x,b.y)
                    box=self.search_control(self.auto.GetFocusedControl(),True)
                    if box is not None:break
                next_ocr=time.monotonic()+1.5
            time.sleep(.18)
        else:raise MusicProblem('I maximized Apple Music but could not focus Search. Click Search once and retry.')
        self.check()
        if not box.HasKeyboardFocus:raise MusicProblem('Apple Music Search lost focus before typing.')
        pattern=box.GetValuePattern()
        if pattern is None or pattern.IsReadOnly:raise MusicProblem('Apple Music Search is not editable. Open the main window and retry.')
        pattern.SetValue(q,waitTime=.19)
        self.check()
        if not box.HasKeyboardFocus or pattern.Value.strip().casefold()!=q.casefold():
            raise MusicProblem('Could not verify the text in Apple Music Search. I stopped before submitting.')
        self.auto.SendKeys('{Enter}',waitTime=.45)

    def results(self):
        self.check()
        if self.w is None:return
        pending=[self.w];until=time.monotonic()+1.8
        while pending and time.monotonic()<until:
            c=pending.pop()
            try:
                if c is not self.w:
                    r=c.BoundingRectangle
                    if r.right>r.left and r.bottom>r.top:
                        x=(r.left+r.right)/2-self.frame[0];y=(r.top+r.bottom)/2-self.frame[1]
                        if r.right-self.frame[0]<245*self.scale or r.bottom-self.frame[1]<66*self.scale:continue
                        if not (r.top-self.frame[1]<self.height and r.left-self.frame[0]<self.width):continue
                        if c.ProcessId==self.pid and not c.IsOffscreen and c.IsEnabled and c.ControlTypeName in ('ListItemControl','DataItemControl','HyperlinkControl','CustomControl','ButtonControl','GroupControl') and 248*self.scale<x<self.width and 70*self.scale<y<self.height:
                            n=(c.Name or '').strip()
                            if n and len(n)<=230:yield c,n
                pending.extend(reversed(c.GetChildren()))
            except Exception:pass

    def search(self,raw):
        from jarvis.tools.apple_music_playlists import hit_click,activate,menu_target
        kind,title,artist=search_terms(raw)
        if not music_key(title):return 'Which song or artist should I search for?'
        self.submit_query(title)
        if kind=='search':return 'Submitted an Apple Music search for '+title+'.'
        if self.w is None: return 'I opened the results for '+title+'. Choose a result in Apple Music.'
        until=time.monotonic()+11
        while time.monotonic()<until:
            found=None
            for c,n in self.results():
                match=card_type(n,kind,title,artist)
                if not match:continue
                if not found or match=='artist':found=(c,n,match)
                if kind!='auto' or match=='artist':break
            if found:break
            time.sleep(.35)
        else:return 'I searched Apple Music for '+raw+' but could not verify a matching result. Choose one in the results.'
        c,n,match=found
        self.check()
        if c.Name.strip()!=n or c.ProcessId!=self.pid or c.IsOffscreen:raise MusicProblem('The search results moved. Please retry.')
        if match in ('song','station'):
            card_title=re.split(r'[\s,·•]+(?:song|station)\b',n.strip(),1,re.I)[0].strip() or title
            if not hit_click(self.auto,self.w,c,right=True,foreground=False):
                raise MusicProblem('I found '+card_title+' but its result was covered. No click sent.')
            target=menu_target(self.auto,self.w,['Play '+card_title,'Play '+match+' '+card_title,'Play'])
            self.check()
            if target is not None and target.ProcessId==self.pid and target.IsEnabled and not target.IsOffscreen:
                if activate(self.auto,self.w,target):return None
                return 'Select Play from the open Apple Music menu.'
            # Fallback: close menu and double-click the verified uncovered card.
            try:self.auto.SendKeys('{Esc}',waitTime=.15)
            except Exception:pass
            self.check()
            r=c.BoundingRectangle
            px,py=(r.left+r.right)//2,(r.top+r.bottom)//2
            hit=self.auto.ControlFromPoint(px,py)
            on_card=False
            for _ in range(16):
                if hit is None or hit.ProcessId!=self.pid:break
                if hit.Name.strip()==n and (hit.BoundingRectangle.left,hit.BoundingRectangle.top,hit.BoundingRectangle.right,hit.BoundingRectangle.bottom)==(r.left,r.top,r.right,r.bottom):
                    on_card=True;break
                hit=hit.GetParentControl()
            if not on_card:return 'I found '+card_title+' but could not verify Play in its menu.'
            self.auto.DoubleClick(px,py,waitTime=.3)
            return None
        if not activate(self.auto,self.w,c):return 'I found '+title+' but could not open the result.'
        time.sleep(.6)
        until=time.monotonic()+6
        while time.monotonic()<until:
            self.check()
            nodes=self.nodes(False)
            titles=[b for b in nodes if music_key(b.label)==music_key(title) and b.control.ControlTypeName in ('TextControl','HeaderControl','GroupControl','CustomControl') and b.y<420*self.scale]
            buttons=[b for b in nodes if b.control.ControlTypeName=='ButtonControl' and music_key(b.label) in ('play','play all','play '+music_key(title),'play artist '+music_key(title)) and b.y>100*self.scale and any(abs(b.y-t.y)<240*self.scale for t in titles)]
            if len(buttons)==1:
                self.choose(buttons[0]);return None
            time.sleep(.3)
        return 'Opened '+title+' in Apple Music. I could not verify a single Play button.'

def search_terms(raw):
    q=' '.join(raw.split())
    q=re.sub(r'(?:\s+(?:on|from|in|using) apple music|\s+please|\s+for me)+[.!?]*$','',q,flags=re.I)
    m=re.fullmatch(r'(artist|album|catalog playlist|song|search)\s*:\s*(.+)',q,re.I)
    kind,q=(m[1].lower().replace('catalog ',''),m[2]) if m else ('auto',q)
    if kind=='search':return kind,q,''
    if kind=='auto' and re.fullmatch(r'(?:some )?(?:rap|hip[ -]?hop)(?: music| songs)?',q,re.I):
        return 'playlist','Rap Life',''
    if kind=='auto':
        m=re.fullmatch(r'(?:(?:some |any )?(?:songs?|music) )?by (.+)',q,re.I)
        if m:kind,q='artist',m[1]
    parts=re.split(r'\s+by\s+',q,1,flags=re.I) if kind in ('auto','song') else [q]
    if len(parts)==2:kind='song'
    def artist_name(t):
        return 'Karan Aujla' if music_key(t) in ('karan aajla','karan ajla','karan aujla','karan ojla') else t
    title=artist_name(parts[0]) if kind in ('auto','artist') else parts[0]
    return kind,title,artist_name(parts[1]) if len(parts)==2 else ''

def card_type(label,kind,title,artist):
    m=re.fullmatch(r'(.+?)[\s,·•]+(artist|song|album|playlist|station)(?:\s*[•·,|–—-]\s*(.*))?',label.strip(),re.I)
    if not m:return None
    k=m[2].casefold()
    if k not in (('artist','song','station') if kind=='auto' else (kind,)):return None
    if music_key(m[1])==music_key(title):
        if artist and not set(music_key(artist).split())<=set(music_key(m[3] or '').split()):return None
        return k
    if kind=='auto' and not artist and k=='song':
        q_words=music_key(title).split();t_words=music_key(m[1]).split();a_words=set(music_key(m[3] or '').split())
        if len(q_words)>len(t_words)>=1 and a_words:
            if (q_words[:len(t_words)]==t_words and set(q_words[len(t_words):])<=a_words) or (q_words[-len(t_words):]==t_words and set(q_words[:-len(t_words)])<=a_words):
                return k
    return None

def connect_music():
    # Only this Orb process uses the revised Apple Music handler.
    from jarvis.tools import apple_music as am,apple_music_playlists as pl
    dispatch=pl.dispatch
    def handle(query):
        if re.match(r'^\s*(?:artist|album|catalog playlist|song|search)\s*:',query,re.I):
            return supervised_music(('search',query.strip()))
        return dispatch(query)
    pl.dispatch=handle
    am.play_apple_music=lambda q:supervised_music(('search',q.strip()))

def explicit_apple(text):
    if _looks_compound_guard(text):return None
    t=' '.join(text.strip(' .!?,').split())
    t=re.sub(r'^(?:(?:hey )?jarvis[, ]+|please |can you |could you )+','',t,flags=re.I)
    if re.search(r'\b(?:youtube|spotify|tablet|phone|local|playlist|do not|don.t|never)\b',t,re.I):return None
    m=re.fullmatch(r'(play|search(?: for)?|find)\s+(.+?)\s+(?:in|on|using|from) apple music(?: please)?',t,re.I)
    if m and music_key(m[2]) not in ('my favorites','my favourites','my music','my songs','favorites','favourites'):
        return ('search',m[2] if m[1].casefold()=='play' else 'search: '+m[2])
    return None


async def music_status():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await Manager.request_async()
    sessions=[s for s in manager.get_sessions() if 'applemusic' in re.sub('[^a-z0-9]','',s.source_app_user_model_id.lower())]
    if len(sessions)!=1:return None
    session=sessions[0]
    media_info=await session.try_get_media_properties_async()
    info=session.get_playback_info()
    st=info.playback_status
    return (media_info.title or '',media_info.artist or '',getattr(st,'value',st)==4 or getattr(st,'name','')=='PLAYING',getattr(info,'is_shuffle_active',None))

def observe_music():
    try:return asyncio.run(asyncio.wait_for(music_status(),1.6))
    except Exception:return None

def music_report(mode,name,before):
    until=time.monotonic()+5.5
    while True:
        state=observe_music()
        if state and state[2] and state[0]:
            changed=not before or not before[2] or state[:2]!=before[:2]
            if changed and (mode=='play' or state[3] is True):
                return ('Shuffling ' if mode=='shuffle' else 'Playing ')+name+'. Now playing '+state[0]+(' by '+state[1] if state[1] else '')+'.'
        if time.monotonic()>=until:break
        time.sleep(.35)
    what='Shuffle' if mode=='shuffle' else 'Play'
    if state and state[2] and state[0] and before and before[:2]!=state[:2]:
        if mode=='shuffle' and state[3] is False:
            from jarvis.tools.apple_music_playlists import verify_shuffle
            ok,_=verify_shuffle(True)
            if ok:return 'Shuffle is on for '+name+'. Now playing '+state[0]+'.'
        return 'Clicked '+what+' on '+name+'. Now playing '+state[0]+'. Windows did not confirm shuffle.'
    return 'Clicked '+what+' on '+name+'. I could not verify a new track.'

def apple_command(intent):
    mode,name=intent
    if mode=='panel':
        emit('music_panel')
        return 'Here are the Apple Music controls.'
    if test:return 'Apple Music test route: '+mode+' '+name
    if mode=='search' and not name:return 'Which artist or song should I play?'
    if not music_busy.acquire(False):return 'I am still finding the previous music selection.'
    try:
        if mode=='current':
            from jarvis.tools.apple_music_playlists import shuffle_current
            return shuffle_current()
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            screen=AppleScreen(auto)
            try:
                if mode=='list':
                    names=screen.sidebar(mode,name)
                    emit('music_library',names=names[:150])
                    return 'I found '+str(len(names))+' readable playlist names. Choose Play or Shuffle in the Apple Music panel.'
                if mode=='nav':
                    screen.sidebar(mode,name);return 'Selected '+name+' in Apple Music.'
                before=observe_music() if mode!='open' else None
                if mode=='search':
                    result=screen.search(name)
                    return result or music_report('play',search_terms(name)[1],before)
                result=screen.page_action(mode,name)
                if supervisor and supervisor.active:supervisor.status(supervisor.active,'Verifying playback')
                return result or music_report(mode,name,before)
            finally:screen.close()
    except MusicProblem as exc:return str(exc)
    except Exception as exc:return 'I could not verify the Apple Music controls ('+type(exc).__name__+'). Keep the full window visible and retry.'
    finally:music_busy.release()



# Optional text-only OmniGPT adapter. Never include the key in the transcript.
class GatewayError(Exception):pass
def gateway_failure(resp,probe):
    try:
        data=resp.json()
        reason=str(data.get('detail') or data.get('error') or '').lower()[:3000]
    except Exception:reason=''
    prefix=('Model list' if probe else 'OmniGPT chat')+' failed (HTTP '+str(resp.status_code)+'). '
    for terms,helptext in [
        (('client not initialized','client is not initialized','browser is still starting'), 'The gateway browser is not ready. Check its sign-in window and server log, or switch to Mark II.'),
        (('opening in existing browser session','profile is already in use'), 'The browser profile is in use. Close the previous gateway browser and restart the gateway.'),
        (('not logged in','authentication required','sign in','login required'),'Sign in through the gateway browser and test again.'),
        (('chat input','prompt-textarea','input element','selector','locator.'),'The gateway could not use the chat box. Check its browser window for a prompt or page error.'),
        (('err_name','err_internet','dns','err_connection'),'The gateway browser could not reach the provider. Check its connection.'),
        (('targetclosed','browser has been closed','browser crashed','page has been closed'),'The gateway lost its browser. Restart OmniGPT and leave its browser open.'),
        (('page error','error state','page.goto','page crashed'),'The gateway reports a browser page error. Check its ChatGPT window.'),
        (('timeout','timed out'),'The provider timed out. Check the gateway browser.')]:
        if any(k in reason for k in terms):return prefix+helptext
    if resp.status_code in (401,403):return prefix+'Check the gateway sign-in and dashboard key.'
    return prefix+'Check Test Chat on the dashboard. Say “Ask Mark II” before a question to use the original AI.'

class OrbGateway:
    def __init__(self):
        self.path=pair_file.with_name('omnigpt.dat')
        self.db=Path.home()/'OmniGPT-Gateway'/'data'/'gateway.db'
        self.lock=threading.RLock()
        self.turns=[]
        self.default=False
        self.saved=False
        self.status='Connect your dashboard key to enable OmniGPT.'
        if not test and self.path.is_file():
            try:
                _,self.default=self.load()
                self.saved=True
                self.status='Saved key found. Run Test chat to check the full connection.'
            except Exception:self.status='Saved key unavailable. Reconnect or remove it.'
    def load(self):
        import win32crypt
        obj=json.loads(win32crypt.CryptUnprotectData(self.path.read_bytes(),None,None,None,1)[1])
        return obj['token'],bool(obj['default'])
    def save(self,token,default):
        import win32crypt
        self.path.parent.mkdir(parents=True,exist_ok=True)
        content=json.dumps({'token':token,'default':default}).encode()
        temp=self.path.with_suffix('.tmp')
        temp.write_bytes(win32crypt.CryptProtectData(content,None,None,None,None,1))
        temp.replace(self.path)
    def validate(self,token):
        import sqlite3,hashlib
        if not re.fullmatch(r'sk-omni_[a-zA-Z0-9_-]{43}',token):
            raise GatewayError('Use the full key generated by your OmniGPT dashboard.')
        if not self.db.is_file():raise GatewayError('Local OmniGPT database not found. Start the gateway from your home folder.')
        conn=sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True,timeout=2)
        try:
            active=conn.execute("SELECT 1 FROM api_keys WHERE key_hash=? AND active=1 AND (expires_at IS NULL OR expires_at='' OR datetime(expires_at)>datetime('now'))",
                (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        finally:conn.close()
        if not active:raise GatewayError('That key is missing, inactive or expired in your local gateway.')
    def request(self,token,body=None):
        import requests
        self.validate(token)
        probe=body is None
        try:
            with requests.Session() as session:
                session.trust_env=False
                def send(**args):
                    return session.request('GET' if probe else 'POST','http://127.0.0.1:8000/v1/'+('models' if probe else 'chat/completions'),
                        headers={'Authorization':'Bearer '+token},allow_redirects=False,timeout=(3,8 if probe else 90),**args)
                if probe:resp=send(json=None)
                else:
                    import contextlib
                    from jarvis.brain.api_tracker import TRACKER,PolicyError
                    ledger=TRACKER.ledger
                    try:
                        with (contextlib.nullcontext() if getattr(ledger.local,"turn",None) else ledger.command("gateway-test")):
                            resp=ledger.post("omnigpt","omnigpt-browser",send,body)
                    except PolicyError as e:raise GatewayError(str(e))
                if resp.status_code==429:raise GatewayError('Gateway rate limit reached. Wait a minute before retrying.')
                if resp.status_code!=200:raise GatewayError(gateway_failure(resp,probe))
                return resp.json()
        except requests.Timeout:raise GatewayError('OmniGPT timed out. Check your gateway before retrying.')
        except requests.RequestException:raise GatewayError('Cannot reach OmniGPT on this PC. Start the gateway on port 8000.')
    def probe_chat(self,token):
        challenge='READY'+secrets.token_hex(3).upper()
        data=self.request(token,{'model':'omnigpt-browser','stream':False,'messages':[{'role':'user','content':'Reply with only this code: '+challenge}]})
        try:answer=data['choices'][0]['message']['content']
        except (IndexError,KeyError,TypeError):answer=None
        if not isinstance(answer,str) or answer.strip().strip(' .!*"'+chr(96))!=challenge:
            raise GatewayError('Unexpected chat test reply. Check Test Chat in the dashboard.')
    def configure(self,r):
        with self.lock:
            try:
                if test:raise GatewayError('Gateway disabled during desktop self-test.')
                if r['action']=='remove':
                    self.path.unlink(missing_ok=True)
                    self.default=self.saved=False;self.turns.clear()
                    self.status='Removed from Jarvis. Your original AI settings are active.'
                elif r['action']=='original':
                    if self.saved:self.save(self.load()[0],False)
                    self.default=False
                    self.turns.clear()
                    self.status='Mark II is active. Your saved key is unchanged.'
                elif r['action']=='probe':
                    if not self.saved:raise GatewayError('Save the dashboard key first.')
                    self.probe_chat(self.load()[0])
                    self.status='Chat test passed. The gateway returned the expected code.'
                elif r['action']=='connect':
                    token=r.pop('token','').strip()
                    if not token and self.saved:token=self.load()[0]
                    models=self.request(token)
                    if 'omnigpt-browser' not in [item.get('id') for item in models.get('data',[])]:
                        raise GatewayError('This gateway did not list omnigpt-browser.')
                    default=bool(r.get('primary'))
                    if default:self.probe_chat(token)
                    self.save(token,default)
                    self.turns.clear();self.saved=True;self.default=default
                    self.status='Chat test passed. OmniGPT is active.' if default else 'Key saved. Mark II is active. Use Test chat to verify the gateway.'
                else:raise GatewayError('Invalid gateway action.')
            except GatewayError as e:self.status=str(e)+' Settings unchanged.'
            except Exception:self.status='Could not verify or save this key. Check your local gateway and Windows account.'
            return dict(saved=self.saved,primary=self.default,text=self.status)
    def ask(self,text):
        with self.lock:
            if not self.saved:return 'Connect your key in Settings, OmniGPT first.'
            if not text.strip():return 'What would you like to ask OmniGPT?'
            if re.search(r'sk-omni_',text,re.I):return 'Enter the private key only in Settings, OmniGPT.'
            try:
                token,_=self.load()
                prompt={'role':'user','content':text[:6000]}
                body={'model':'omnigpt-browser','stream':False,'messages':[{'role':'system','content':'You are Jarvis, a concise conversational assistant. Answer in English by default. You cannot perform desktop actions in this chat. Never claim to have done so.'}]+self.turns+[prompt]}
                answer=self.request(token,body)['choices'][0]['message']
                if answer.get('tool_calls') or not isinstance(answer.get('content'),str) or not answer['content'].strip():
                    raise GatewayError('The gateway did not return a text answer.')
                content=clean(answer['content'].strip().replace(token,'[hidden]'))[:5000]
                self.turns=(self.turns+[prompt,{'role':'assistant','content':content}])[-6:]
                return content
            except GatewayError as e:return str(e)
            except Exception:return 'No usable reply from OmniGPT. Check the dashboard and sign-in.'



study_waiters={}
def panel61(target):
    if target in ("expanded", "compact") and not test:
        return "Use STARK mode."
    token=secrets.token_hex(12)
    pending=study_waiters[token]=queue.Queue(1)
    try:
        emit('mode54',mode='cortex' if target=='world' else target,token=token,target=target)
        outcome=pending.get(timeout=3)
        if target in ("AlbumLight","FavouriteLight"):
            return "Lighting request sent." if outcome==target else "Lighting selection unavailable."
        if outcome!=target:return 'Could not verify the requested display. Try the tray menu.'
        return 'Assistant hidden.' if target=='tray' else ('Cortex Centre is visible.' if target=='world' else target.title()+' is visible.')
    except queue.Empty:return 'Display acknowledgement timed out. Restore Jarvis from the tray.'
    finally:study_waiters.pop(token,None)

def local54(text):
    t=re.sub(r'^(?:hey +)?jarvis[, ]+','',text.strip().lower()).strip(' .!?')
    for pattern,mode in [
        (r'(?:(?:activate|switch to|enter|enable) )?stark mode(?: on(?: karo)?)?|go full ?screen','stark'),
        (r'(?:return to|switch to|open) aurora(?: mode)?','expanded'),
        (r'(?:switch to |open )?compact mode','compact'),
        (r'exit stark mode|stark mode off(?: karo)?|exit full ?screen','exit'),
        (r'(?:open |show (?:me )?)?(?:my |the )?(?:daily|morning) (?:intelligence )?briefing','brief'),
        (r'(?:open |show (?:me )?)?(?:my |the )?evening (?:intelligence )?(?:briefing|summary)','evening'),
        (r'(?:open |show (?:me )?)?(?:my |the )?study plan(?:ner)?','study'),
        (r'(?:open |show (?:me )?)?(?:the )?(?:cortex|cognitive)(?: centre| center| dashboard| hub)?','cortex')]:
        if re.fullmatch(pattern,t):
            emit('mode54',mode=mode)
            return 'Display command received.'
    m=re.fullmatch(r'start (?:a )?(\d{1,4})[- ]minutes? (?:(physics|chemistry|mathematics|other) )?(?:study )?timer',t)
    mins,subject,chapter=0,'',''
    if m:
        mins=int(m[1])
        if not 1<=mins<=1440:return 'Choose between one and 1440 minutes.'
        subject=(m[2] or '').title()
        action='start'
    elif t.startswith('start studying '):
        chapter=t[15:][:120]
        subject=next((s.title() for s in ('physics','chemistry','mathematics') if s in chapter),'Other')
        action='start'
    elif re.fullmatch(r'(pause|resume|end) (?:my )?(?:study session|study timer|timer)',t):
        action=t.split()[0]
    elif t=='how much have i studied today':action='today'
    else:return None
    token=secrets.token_hex(8)
    wait=study_waiters[token]=queue.Queue(1)
    try:
        emit('study54',token=token,action=action,mins=mins,subject=subject,chapter=chapter)
        return wait.get(timeout=1.5)
    except queue.Empty:return 'Check the study panel for the current timer status.'
    finally:study_waiters.pop(token,None)

# 5.4.1. Serialize assistant turns without holding the transport's reader lock.
class TurnSupervisor:
    def __init__(self,j):
        self.j=j
        self.lock=threading.Lock()
        self.active=None
        self.generation=0
        self.previous=None
        self.nav_ack=threading.Event()

    def status(self,op,stage):
        if not test:
            emit('operation',uid=op['id'],stage=stage,started=op['start'],limit=op['limit'])

    def cancel(self,stage='Cancelled'):
        with self.lock:
            self.generation+=1
            if self.active and not self.active['cancel']:
                self.active['cancel']=True
                self.status(self.active,stage)
        self.j.tts.stop()
        self.j.brain.cancel_event.set()
        fusion = getattr(self.j.brain,"fusion",None)
        if fusion and not fusion._cancel_event.is_set():
            threading.Thread(target=fusion.cancel,daemon=True).start()

    def watch(self):
        while not halt.wait(1):
            with self.lock:
                op=self.active
                overdue=op and not op['cancel'] and time.monotonic()-op['mono']>op['limit']
                if overdue:
                    op['cancel']=True
                    self.generation+=1
                    self.status(op,'Timed out')
            if overdue:
                self.j.brain.cancel()
                self.j.stop_all()
            if op and op['cancel'] and time.monotonic()-op['mono']>op['limit']+10:
                emit('wedged')
                return

    def wrap(self,route):
        def run(text,source='voice'):
            key=(' '.join(text.casefold().split()),source)
            with self.lock:
                if self.active:
                    emit('notice',text='A command is running. Stop it before starting another.')
                    return ''
                if self.previous and self.previous[0]==key and time.monotonic()-self.previous[1]<.65:
                    from jarvis.cortex.recall import kind
                    if not kind(text):return ""
                op=self.active=dict(id=secrets.token_hex(8),start=int(time.time()*1000),mono=time.monotonic(),
                    limit=85 if re.search(r'music|playlist|shuffle',text,re.I) else 120,cancel=False)
            self.status(op,'Understanding')
            try:
                from jarvis.brain.api_tracker import TRACKER,PolicyError
                from jarvis.cortex.interface import interface,reflex
                from jarvis.cortex.router import AdaptiveReasoningRouter
                route_id="L0" if interface(text) or reflex(text) else AdaptiveReasoningRouter(None).classify(text).level
                fusion=getattr(self.j.brain,'fusion',None)
                if fusion:
                    fusion.last_result=None
                    fusion.on_stage=lambda name: self.status(op,name) if not op['cancel'] else None
                with TRACKER.ledger.command(route_id) as meter:
                    try:reply=route(text,source)
                    except PolicyError as err:reply=str(err)
                    if meter.attempts and not test:
                        try:
                            from jarvis.cortex.proactive import in_quiet_window
                            p=self.j.brain.cortex.proactive
                            if p.enabled and not in_quiet_window(p.quiet_hours):
                                note=TRACKER.ledger.alert()
                                if note:emit("cortex_suggestion",title=note,delivery_mode="PASSIVE_NOTIFICATION")
                        except Exception:pass
                with self.lock:
                    if op['cancel']:return ''
                    if fusion and fusion.last_result:
                        final=fusion.last_result
                        self.status(op,"Completed" if final["verified"] else "Response ready" if final["ok"] else final["status"])
                        self.previous=(key,time.monotonic())
                    elif not reply or re.search(r"could not|unable to|kept Apple Music|can't |quota|rate limit|timed out|not available|failed",str(reply),re.I):
                        self.status(op,'Review response')
                    else:
                        self.status(op,'Response ready')
                        self.previous=(key,time.monotonic())
                    return reply
            except Exception:
                if not op['cancel']:self.status(op,'Failed')
                raise
            finally:
                with self.lock:self.active=None
        return run

supervisor=None

def supervised_music(intent):
    if not supervisor or test or intent[0] in ('panel','current'):return apple_command(intent)
    supervisor.nav_ack.clear()
    emit('nav_hide',music=True)
    try:
        if not supervisor.nav_ack.wait(2):return 'Could not confirm the dashboard was hidden. No input sent.'
        if supervisor.active and supervisor.active['cancel']:return 'Cancelled.'
        if supervisor.active:supervisor.status(supervisor.active,'Executing')
        return apple_command(intent)
    finally:emit('nav_show')

def local_action61(j,name,checklist=False):
    from jarvis.cortex.actions61 import launch
    from jarvis.brain.api_tracker import TRACKER
    c=j.brain.cortex
    if not c or c.security.is_emergency_stopped() or not c.security.has_permission("desktop_automation"):
        return "Desktop control is disabled. Check Cortex Privacy."
    if test:return "No live application access in test mode."
    op=supervisor.active if supervisor else None
    def stage(s):
        if op:supervisor.status(op,s)
    def cancelled():return bool(op and op['cancel']) or c.security.is_emergency_stopped()
    if name in ("apple","notepad"):
        if checklist and TRACKER.ledger.policy()["actions"]<2:return "Checklist needs two actions. Check API settings."
        return launch(c,name,stage,cancelled,checklist)
    stage("Checking Apple Music session")
    before=observe_music()
    if not before:return "No unique Apple Music session. Open Apple Music and select a song."
    want=name=="resume"
    if before[2]!=want:
        if cancelled():return "Cancelled."
        stage("Requesting "+name)
        try:asyncio.run(asyncio.wait_for(track("play" if want else "pause"),5))
        except Exception:return "Apple Music session request failed."
    stage("Verifying playback")
    after=observe_music()
    return ("Apple Music is playing." if want else "Apple Music is paused.") if after and after[2]==want else "Could not verify playback."

def _speech_intent632(text):
    import re
    t = re.sub(r"[^\w'’]+", " ", str(text).casefold()).strip()
    t = re.sub(r"^(?:(?:hey|ok|okay|hi) )?jarvis ", "", t)
    t = re.sub(r"^(?:(?:can you|could you|please|just) )+", "", t)
    t = re.sub(r" (?:please|for me|now)$", "", t)
    voice = r"(?:(?:your|jarvis|jarvis['’]s|the) )?(?:voice|voice replies|spoken replies|voice responses|speech|speech output|voice output|tts)"
    if re.fullmatch(
        rf"(?:(?:turn off|switch off|mute|disable) {voice}|(?:turn |switch )?{voice} off|"
        rf"mute yourself|(?:go |be )?silent|(?:enable |activate |enter |switch to )?silent mode(?: on)?|"
        rf"{voice} (?:band|off|mute) (?:kar ?do|karo)|apni (?:voice|awaaz|awaz) band (?:kar ?do|karo))", t):
        return 'mute'
    if re.fullmatch(
        rf"(?:(?:turn on|switch on|unmute|enable|restore) {voice}|(?:turn |switch )?{voice} (?:back )?on|"
        rf"unmute yourself|speak again|(?:disable|exit|turn off|switch off) silent mode|silent mode off|"
        rf"{voice} (?:chalu|on|unmute) (?:kar ?do|karo)|apni (?:voice|awaaz|awaz) chalu (?:kar ?do|karo))", t):
        return 'unmute'
    if t in ('voice status','speech status','are you muted','is your voice on'):
        return 'status'
    return None


def _install_speech_switch632(j, profile):
    import functools
    import threading
    path = profile / 'data' / 'jarvis-speech-muted.flag'
    muted = threading.Event()
    if path.is_file():
        muted.set()
    lock = threading.RLock()

    def guarded(original):
        @functools.wraps(original)
        def gate(*args, **kwargs):
            # A muted utterance finishes normally. The voice loop can listen again.
            if muted.is_set():
                return True
            return original(*args, **kwargs)
        return gate

    for name in ('speak','speak_many','say','speak_async','speak_blocking','speak_sync'):
        fn = getattr(j.tts, name, None)
        if callable(fn):
            setattr(j.tts, name, guarded(fn))

    def control(text):
        intent = _speech_intent632(text)
        if not intent:
            return None
        with lock:
            if intent == 'status':
                return 'Voice off.' if muted.is_set() else 'Voice on.'
            if intent == 'mute':
                muted.set()
                j.tts.stop()
            else:
                muted.clear()
            try:
                if muted.is_set():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch(exist_ok=True)
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                return ('Voice off.' if muted.is_set() else 'Voice on.') + ' Could not save this setting.'
            return 'Voice off.' if muted.is_set() else 'Voice on.'
    return control


backup_changed640=threading.Event()

def install_routes(j):
    speech_control632 = _install_speech_switch632(j, root)
    gateway=OrbGateway()
    j.orb_gateway=gateway
    original=j.brain.process
    # One immediate time-only correction in the same conversation. There is
    # no implicit retry after an uncertain network outcome or a cancellation.
    pending={}
    def route(text,source='voice'):
        deadline=pending.pop(source,0)
        if source in ("voice", "hud", "console"):
            speech_result632 = speech_control632(text)
            if speech_result632 is not None:
                return speech_result632
        from jarvis.cortex.capabilities import CapabilityRegistry
        from jarvis.cortex.interface import clean as norm61, reflex
        query632=norm61(text)
        if not test and source in ("voice","hud","console"):
            studios={"open music studio":"Music","music studio kholo":"Music","म्यूजिक स्टूडियो खोलो":"Music",
                     "open lighting studio":"Lighting","lighting studio kholo":"Lighting","लाइट कंट्रोल खोलो":"Lighting",
                     "show light controls":"MiniLight","show the mini player":"MiniMusic","show mini player":"MiniMusic",
                     "match the light to the album artwork":"AlbumLight","save this colour as my favourite":"FavouriteLight"}
            if query632 in studios:
                return panel61(studios[query632])
            if query632 in ("start smooth anime mode","make anime sync more accurate"):
                from jarvis.tools import true_colour as tc,lighting_plus
                from jarvis import config
                preset="Smooth Anime" if query632.startswith("start") else "True Colour"
                tc.save_settings(config.DATA,{**tc.settings(config.DATA,tc.DEFAULTS),**tc.PRESETS[preset]})
                return lighting_plus.PLUS.route("start anime sync") if preset=="Smooth Anime" else "True Colour selected."
            if query632 in ("sync the light with my music","music ke saath light sync karo","म्यूजिक सिंक चालू करो"):
                from jarvis.tools import lighting_plus
                return lighting_plus.PLUS.route("start laptop music sync")
            if query632 in ("enable study backups","disable study backups"):
                from jarvis import config
                enabled=query632.startswith("enable")
                config.save_json("study_backups650.json",dict(enabled=enabled,daily=7,weekly=4))
                backup_changed640.set()
                return "Study and lighting backups "+("enabled." if enabled else "disabled.")
            if query632 in ("enable daily memory backups","disable daily memory backups","daily memory backup status"):
                from jarvis import config
                if query632=="daily memory backup status":
                    enabled=config.load_json("daily_backup640.json",False) is True
                else:
                    enabled=query632.startswith("enable")
                    config.save_json("daily_backup640.json",enabled)
                    backup_changed640.set()
                return "Daily local memory backups "+("enabled." if enabled else "disabled.")
            if query632 in ("sync ypt","sync ypt time","update ypt time","sync my study time"):
                from jarvis.tools import ypt_daily
                return ypt_daily.sync()
            if query632 in ("how much have i studied today","how long have i studied today","how much did i study today","study time today","ypt time today","today's study time"):
                from jarvis.tools import study
                snap632=study.snapshot()
                if snap632.get("ypt_last_sync")=="Waiting for today":
                    return "No YPT sync today. Local study total "+snap632["today_clock"]+"."
                if query632=="ypt time today":
                    return "YPT "+snap632["ypt_clock"]+"."
                return "Study total "+snap632["today_clock"]+", including YPT "+snap632["ypt_clock"]+"."
            if query632 in ("open stark","open stark mode","activate stark mode","open stark fullscreen","open fullscreen"):
                return panel61("stark")
            if query632 in ("exit stark mode","exit fullscreen","exit full screen","close stark","hide jarvis","close stark mode"):
                return panel61("tray")
        if not test and source in ("voice","hud","console"):
            from jarvis.tools import lighting_plus
            pom633=re.fullmatch(r"(?:start|begin) (?:a |my )?(?:(\d{1,3})[ -]minute )?pomodoro(?: timer| session)?",query632)
            if pom633:
                from jarvis.tools import lighting as batten633
                return batten633.execute_study_or_light_command("start a "+(pom633[1] or "25")+" minute study session")
            extra633=lighting_plus.PLUS.route(text)
            if extra633 is not None:
                return extra633
        target=CapabilityRegistry.resolve_panel(text)
        if target:
            c=getattr(j.brain,"cortex",None)
            if c:
                c._last_decision=dict(level="L0",label="Interface",reason="Local panel registry",local_preferred=True,intent_kind=target)
            return panel61(target)
        q=norm61(text)
        if q in ('stop the timer','stop timer','stop my timer','stop study timer','stop the study timer','timer band karo','टाइमर बंद करो'):text='end timer'
        if q in ('start a study timer','start study timer','study timer shuru karo','स्टडी टाइमर शुरू करो'):text='start a 25 minute study timer'
        from jarvis.tools import lighting as _light
        if _light.is_study_or_light_command(text):
            return original(text,source)
        if re.fullmatch(r'start (?:a )?\d+[- ]minutes? (?:(?:physics|chemistry|mathematics) )?study session',q):text=q.replace('session','timer')
        from jarvis.cortex.actions61 import study_answer
        from jarvis.brain.api_tracker import TRACKER
        c=getattr(j.brain,"cortex",None)
        if c and c.security.is_emergency_stopped():return "Emergency stop active. Reset in Privacy."
        if j.brain._is_fusion_visual_task(text)[0]:
            return original(text,source)
        if q=="what are your tools":
            from jarvis.tools.registry import TOOLS
            return "Registered tools: "+", ".join(sorted(TOOLS))
        video=re.fullmatch(r"search youtube for (.{1,160}?) and (?:then )?(?:open|play) (?:the )?(first|second|third) (?:video|result)",q)
        if video:
            if test or not c or not c.security.has_permission("desktop_automation") or not c.security.has_permission("screen_inspection"):
                return "Check automation and screen inspection permissions."
            if TRACKER.ledger.policy()["actions"]<2:return "Two actions required. Check API settings."
            from jarvis.cortex.video61 import search_open
            op=supervisor.active
            return search_open(video[1],["first","second","third"].index(video[2])+1,lambda s:supervisor.status(op,s),lambda:op["cancel"] or c.security.is_emergency_stopped() or not c.security.has_permission("screen_inspection"))
        if q=="open apple music and resume the last song":
            if TRACKER.ledger.policy()["actions"]<2:return "Two actions required. Check API settings."
            result=local_action61(j,"apple")
            return result+" "+local_action61(j,"resume") if result.endswith("window detected.") else result
        if re.fullmatch(r"open notepad(?:,| and) create a revision checklist and save it",q):
            return local_action61(j,"notepad",True)
        if q=="what was the last application i opened":
            last=j.brain.cortex.db.get_working_value("verified_open")
            return "Last launch I verified: "+last if last else "No recent verified launch recorded."
        if q=="forget that preference":
            c=j.brain.cortex
            rid=c.db.get_working_value("pref61")
            if not rid:return "Which preference? Select one in Cortex Memory."
            if not test:emit("confirm_pref61",rid=rid)
            return "Please confirm the selected preference in Cortex Memory."
        from jarvis.cortex.recall import kind as recall_kind
        if recall_kind(text):return original(text,source)
        answer=study_answer(q)
        if answer is not None:return answer
        name=reflex(text)
        if name=='time':return time.strftime("It's %I:%M %p.")
        if name=='identity':return 'JARVIS 6.5.1 FUSION, Opensky Visual Engine + CORTEX. STARK fullscreen and system tray. World, Activity, Memory, Goals, Diagnostics, Privacy, API usage and FUSION.'
        if name in ('health','battery'):
            import psutil
            b=psutil.sensors_battery()
            battery=f'Battery {b.percent:.0f}%, '+('on AC.' if b.power_plugged else 'on battery.') if b else 'Battery reading unavailable.'
            return battery if name=='battery' else f'Backend online. CPU {psutil.cpu_percent(.06)}%, memory {psutil.virtual_memory().percent}%. '+battery
        if name in ('apple','notepad','pause','resume'):
            return local_action61(j,name)
        answer54=local54(text)
        if answer54:return answer54
        explicit=re.fullmatch(r'\s*(?:hey jarvis[, ]+)?ask (?:omni\s*(?:gpt|g p t))\b[ ,:]*(.*)',text,re.I|re.S)
        if explicit:return gateway.ask(explicit[1])
        normal=re.fullmatch(r'\s*ask mark (?:ii|2|two)\b[ ,:]*(.*)',text,re.I|re.S)
        if normal:return original(normal[1],source)
        intent=playlist_intent(text,source) or explicit_apple(text)
        if intent:
            c=getattr(j.brain,"cortex",None)
            if c and (c.security.is_emergency_stopped() or not c.security.has_permission("desktop_automation") or not c.security.has_permission("screen_inspection")):
                return "Apple Music navigation requires desktop and screen permission."
            return supervised_music(intent)
        text=tablet_phrase(text)
        answer=device_route(text)
        if not answer and time.monotonic()<deadline and correction_only(text):
            text='set an alarm on my tablet for '+text
            text=tablet_phrase(text)
        answer=device_route(text)
        if answer:
            if answer[0] in ('clock','battery','find') and 'phone link' not in text.lower():
                return mobile_voice(text,answer[0],pending,source)
            emit('galaxy',action=answer[0])
            return answer[1]
        from jarvis.brain import compound as _comp
        clauses=_comp.split_compound_clauses(text)
        if len(clauses)>=2:
            def _bridge_can_local(cl):
                if CapabilityRegistry.resolve_panel(cl) or reflex(cl) or study_answer(norm61(cl)):
                    return True
                if playlist_intent(cl,source) or explicit_apple(cl) or device_route(tablet_phrase(cl)):
                    return True
                tl=re.sub(r'^(?:hey +)?jarvis[, ]+','',cl.strip().lower()).strip(' .!?')
                if any(re.fullmatch(pat,tl) for pat,_ in [
                    (r'(?:(?:activate|switch to|enter|enable) )?stark mode(?: on(?: karo)?)?|go full ?screen','stark'),
                    (r'(?:return to|switch to|open) aurora(?: mode)?','expanded'),
                    (r'(?:switch to |open )?compact mode','compact'),
                    (r'exit stark mode|stark mode off(?: karo)?|exit full ?screen','exit'),
                    (r'(?:open |show (?:me )?)?(?:my |the )?(?:daily|morning) (?:intelligence )?briefing','brief'),
                    (r'(?:open |show (?:me )?)?(?:my |the )?evening (?:intelligence )?(?:briefing|summary)','evening'),
                    (r'(?:open |show (?:me )?)?(?:my |the )?study plan(?:ner)?','study'),
                    (r'(?:open |show (?:me )?)?(?:the )?(?:cortex|cognitive)(?: centre| center| dashboard| hub)?','cortex'),
                ]):
                    return True
                return j.brain.fast.can_handle_local_clause(cl)
            if all(_bridge_can_local(cl) for cl in clauses):
                c=getattr(j.brain,"cortex",None)
                if c and c.security.is_emergency_stopped():
                    return "Emergency stop active. Reset in Privacy."
                need_auto=any(playlist_intent(cl,source) or explicit_apple(cl) or reflex(cl) in ("apple","notepad") for cl in clauses)
                if need_auto and c and (not c.security.has_permission("desktop_automation") or not c.security.has_permission("screen_inspection")):
                    return "Apple Music and desktop navigation require desktop and screen permission."
                out_parts=[]
                music_started=False
                for idx,cl in enumerate(clauses):
                    if (supervisor and supervisor.active and supervisor.active.get('cancel')) or j.brain.cancel_event.is_set():
                        out_parts.append("Cancelled.");break
                    res=None
                    if _comp.is_now_playing_query(cl):
                        from jarvis.tools import media as _med
                        if test:
                            fn=getattr(_med,"apple_music_now_playing",None)
                            res=fn() if callable(fn) else "Test playback idle."
                        else:
                            res=_comp.query_now_playing(
                                media_mod=_med,
                                wait_s=2.0 if music_started else 0.0,
                                cancelled=(lambda: bool(supervisor and supervisor.active and supervisor.active.get('cancel')) or j.brain.cancel_event.is_set()),
                            )
                    else:
                        sub_target=CapabilityRegistry.resolve_panel(cl)
                        if sub_target:
                            res=panel61(sub_target)
                        else:
                            sub_study=study_answer(norm61(cl))
                            if sub_study is not None:
                                res=sub_study
                            else:
                                sub_rx=reflex(cl)
                                if sub_rx=='time':res=time.strftime("It's %I:%M %p.")
                                elif sub_rx in ('health','battery'):
                                    import psutil
                                    b=psutil.sensors_battery()
                                    bat=f'Battery {b.percent:.0f}%, '+('on AC.' if b.power_plugged else 'on battery.') if b else 'Battery reading unavailable.'
                                    res=bat if sub_rx=='battery' else f'Backend online. CPU {psutil.cpu_percent(.06)}%, memory {psutil.virtual_memory().percent}%. '+bat
                                elif sub_rx in ('apple','notepad','pause','resume'):
                                    res=local_action61(j,sub_rx)
                                else:
                                    sub_l54=local54(cl)
                                    if sub_l54:
                                        res=sub_l54
                                    else:
                                        sub_int=playlist_intent(cl,source) or explicit_apple(cl)
                                        if sub_int:
                                            res=supervised_music(sub_int)
                                            music_started=True
                                        else:
                                            sub_dev=device_route(tablet_phrase(cl))
                                            if sub_dev:
                                                emit('galaxy',action=sub_dev[0]);res=sub_dev[1]
                                            else:
                                                with j.brain.lock:
                                                    j.brain.fast._raw=cl
                                                    j.brain.fast._in_compound=True
                                                    j.brain.fast._compound_music_started=music_started
                                                    try:
                                                        res=j.brain.fast._route(__import__('jarvis.brain.fastpath',fromlist=['normalize']).normalize(cl))
                                                    finally:
                                                        j.brain.fast._in_compound=False
                                                        j.brain.fast._compound_music_started=False
                                                if cl.lower().startswith("play "):
                                                    music_started=True
                    if res is None:
                        res="Could not execute step locally."
                        out_parts.append(res);break
                    out_parts.append(res)
                    next_np=(idx+1<len(clauses)) and _comp.is_now_playing_query(clauses[idx+1])
                    clicked_unv="clicked play on " in str(res).lower() and "could not verify a new track" in str(res).lower()
                    if _comp.is_failure_reply(res) and not (next_np and clicked_unv):
                        break
                merged=_comp.merge_compound_replies(clauses[:len(out_parts)],out_parts)
                try:
                    j.brain._update_context_from_fastpath(text,merged)
                    j.brain._add_turn(text,merged,None)
                except Exception:
                    pass
                return merged
        if gateway.default and re.match(r"^(?:remember |forget |what did i tell|what do you remember|can you access|what can you do)",q):return original(text,source)
        if gateway.default and TRACKER.ledger.policy()["provider"] in ("configured","omnigpt"):
            with j.brain.lock:
                fast=j.brain.fast.handle(text)
                if fast is not None:return fast
            return gateway.ask(text)
        return original(text,source)
    j.brain.process=supervisor.wrap(route) if supervisor else route
    j.clear_tablet_prompt=pending.clear

def schedule(j, saved=False):
    import datetime as dt
    rows=[]
    for it in j.scheduler.upcoming():
        if it['kind'] not in ('alarm','timer','reminder'):continue
        when=dt.datetime.fromtimestamp(it['due'])
        rows.append(dict(id=it['id'],kind=it['kind'],label=clean(it.get('label',''))[:100],
                         when=when.strftime('%a, %d %b · %I:%M %p'),clock=when.strftime('%H:%M'),
                         repeat=it.get('repeat') or 'once',stamp=str(it['due'])))
    emit('schedule',rows=rows[:150],saved=saved,total=len(rows))

def change_schedule(j,r):
    import datetime as dt
    job=r.get('action')
    s=j.scheduler
    if job=='list':schedule(j);return
    if job=='snooze':
        if not j._alarm_ringing:raise ValueError('There is no ringing alarm to snooze.')
        label=j.stop_alarm()
        s.add('alarm',time.time()+540,label or 'Snooze')
    elif job=='timer':
        minutes=int(r['minutes'])
        if minutes not in (5,10,25,45,60):raise ValueError('Choose a supported timer length.')
        s.add('timer',time.time()+minutes*60,'Focus' if minutes>=25 else 'Break',duration=minutes*60)
    elif job in ('save','remove'):
        key=r.get('key','')
        if job=='save':
            hm=str(r['clock']).strip()
            if not re.fullmatch(r'(?:[01]?\d|2[0-3]):[0-5]\d',hm):
                raise ValueError('Enter a 24-hour time such as 06:30 or 18:45.')
            h,m=map(int,hm.split(':'))
            repeat=r['repeat']
            if repeat not in ('once','daily','weekdays'):raise ValueError('Choose a repeat option.')
            now=dt.datetime.now()
            nxt=now.replace(hour=h,minute=m,second=0,microsecond=0)
            if nxt<=now:nxt+=dt.timedelta(days=1)
            while repeat=='weekdays' and nxt.weekday()>4:nxt+=dt.timedelta(days=1)
            label=' '.join(str(r.get('label','')).split())[:64]
            data=dict(due=nxt.timestamp(),label=label,repeat=None if repeat=='once' else repeat)
        with s.lock:
            if key:
                item=next((item for item in s.items if item['id']==key and str(item['due'])==r.get('stamp')),None)
                if not item or item['kind'] not in ('alarm','timer','reminder'):
                    raise ValueError('That item has changed. Refresh the list and try again.')
                if job=='remove':
                    s.remove(lambda row:row is item)
                else:
                    if item['kind']!='alarm' or item.get('repeat') not in (None,'','daily','weekdays'):
                        raise ValueError('This schedule can only be edited in Mark II.')
                    item.update(data)
                    s.items.sort(key=lambda x:x['due'])
                    s._save()
            elif job=='save':s.add('alarm',**data)
            else:raise ValueError('Select an item to remove.')
    else:raise ValueError('Unknown schedule request.')
    schedule(j,True)


class Hud:
    orb=None
    visible=test
    def toggle(self):
        self.visible=not self.visible
        emit('toggle')
    def set_visible(self,show):
        self.visible=bool(show)
        emit('show' if show else 'hide')
    def open_panel(self,*a,**kw):
        self.visible=True
        emit('show')
    def nav(self,hidden):
        # AI screen navigation: the desktop side parks and restores only what it hid.
        if hidden and supervisor and not test:
            supervisor.nav_ack.clear()
            emit('nav_hide',visual632=True)
            supervisor.nav_ack.wait(.7)
        else:
            emit('nav_hide' if hidden else 'nav_show')

def _provider_rows(j):
    b=j.brain
    rows=[]
    for name in b.order:
        ok=False
        mod=_active_model(j,name)
        try:
            if name=='gemini': ok=bool(b.gemini.configured)
            elif name=='ollama': ok=True
            else: ok=name in getattr(b,'clouds',{}) and getattr(b.clouds[name],'configured',True)
        except Exception: ok=False
        rows.append({'name':name,'configured':ok,'model':mod,'active':(name==b.provider)})
    return rows

def _device_catalog(j):
    mics=[]
    try:
        import sounddevice as sd
        seen=set()
        for d in sd.query_devices():
            if d.get('max_input_channels',0)>0:
                nm=str(d.get('name','')).strip()
                if nm and nm not in seen:
                    seen.add(nm);mics.append(nm)
    except Exception: pass
    v_rows=[]
    try:
        from jarvis import voices
        v_rows=[{'id':v['id'],'name':v['name'],'desc':v['desc']} for v in voices.CATALOG]
    except Exception: pass
    return {'mics':mics[:20],'mic':j.settings.voice.mic_device,'voices':v_rows,'voice':j.settings.voice.tts_voice,'providers':_provider_rows(j)}

def _hub_snapshot(j,tab='all',auto_recover=False):
    from jarvis import memory_store
    from jarvis.brain.api_tracker import TRACKER
    from jarvis.tools import diagnostics,routines,study
    st=j.brain.status() if j and getattr(j,'brain',None) else {}
    out={
        'tab':tab,
        'dnd':bool(getattr(j.settings.alerts,'dnd',False)) if j else False,
        'api':TRACKER.snapshot(),
        'providers':st.get('health',{}),
        'memory':memory_store.STORE.summary(),
        'study':study.snapshot(),
        'routines':routines.list_routines(),
    }
    if tab in ('diagnostics','all') or auto_recover:
        out['diagnostics']=diagnostics.run_diagnostics(auto_recover=bool(auto_recover))
    return out

def _init_dxgi_luids():
    if _bridge_state.get('gpu_luids') is not None: return _bridge_state['gpu_luids']
    out={}
    try:
        import ctypes,comtypes
        from ctypes import wintypes
        dxgi=ctypes.windll.dxgi
        class LUID(ctypes.Structure): _fields_=[('LowPart',wintypes.DWORD),('HighPart',wintypes.LONG)]
        class DESC1(ctypes.Structure):
            _fields_=[('Description',ctypes.c_wchar*128),('VendorId',ctypes.c_uint),('DeviceId',ctypes.c_uint),
                      ('SubSysId',ctypes.c_uint),('Revision',ctypes.c_uint),('DedicatedVideoMemory',ctypes.c_size_t),
                      ('DedicatedSystemMemory',ctypes.c_size_t),('SharedSystemMemory',ctypes.c_size_t),('AdapterLuid',LUID),('Flags',ctypes.c_uint)]
        iid=comtypes.GUID('{770aae78-f26f-4dba-a829-253c83d1b387}') # IDXGIFactory1
        fac=ctypes.c_void_p()
        if dxgi.CreateDXGIFactory1(ctypes.byref(iid),ctypes.byref(fac))==0 and fac.value:
            vtbl=ctypes.cast(ctypes.cast(fac,ctypes.POINTER(ctypes.c_void_p))[0],ctypes.POINTER(ctypes.c_void_p))
            enum_fn=ctypes.WINFUNCTYPE(ctypes.c_long,ctypes.c_void_p,ctypes.c_uint,ctypes.POINTER(ctypes.c_void_p))(vtbl[12])
            rel_fac=ctypes.WINFUNCTYPE(ctypes.c_ulong,ctypes.c_void_p)(vtbl[2])
            idx=0
            while True:
                ad=ctypes.c_void_p()
                if enum_fn(fac,idx,ctypes.byref(ad))!=0 or not ad.value: break
                avtbl=ctypes.cast(ctypes.cast(ad,ctypes.POINTER(ctypes.c_void_p))[0],ctypes.POINTER(ctypes.c_void_p))
                gdesc=ctypes.WINFUNCTYPE(ctypes.c_long,ctypes.c_void_p,ctypes.POINTER(DESC1))(avtbl[10])
                rel_ad=ctypes.WINFUNCTYPE(ctypes.c_ulong,ctypes.c_void_p)(avtbl[2])
                desc=DESC1()
                if gdesc(ad,ctypes.byref(desc))==0:
                    key=f"0x{desc.AdapterLuid.HighPart & 0xFFFFFFFF:08x}_0x{desc.AdapterLuid.LowPart:08x}".lower()
                    kind='dgpu' if desc.DedicatedVideoMemory>(512*1024*1024) or desc.VendorId in (0x10DE,0x1002) else ('basic' if desc.Flags&2 else 'igpu')
                    if kind!='basic': out[key]=(kind,desc.Description.strip())
                rel_ad(ad); idx+=1
            rel_fac(fac)
    except Exception: pass
    _bridge_state['gpu_luids']=out
    return out

def _gpu_usage():
    # Lightweight PDH GPU engine utilization split by DXGI LUID (Intel iGPU vs NVIDIA dGPU) without waking dGPU.
    if _bridge_state.get('gpu_fail'): return None
    try:
        import ctypes
        from ctypes import wintypes
        luids=_init_dxgi_luids()
        pdh=ctypes.windll.pdh
        class FMT(ctypes.Structure):
            _fields_=[('CStatus',wintypes.DWORD),('doubleValue',ctypes.c_double)]
        q=_bridge_state.get('gpu_q')
        if q is None:
            qh=wintypes.HANDLE();ch=wintypes.HANDLE()
            if pdh.PdhOpenQueryW(None,0,ctypes.byref(qh))!=0:
                _bridge_state['gpu_fail']=True;return None
            if pdh.PdhAddEnglishCounterW(qh,'\\GPU Engine(*)\\Utilization Percentage',0,ctypes.byref(ch))!=0:
                pdh.PdhCloseQuery(qh);_bridge_state['gpu_fail']=True;return None
            pdh.PdhCollectQueryData(qh)
            _bridge_state['gpu_q']=qh;_bridge_state['gpu_c']=ch
            return None
        if pdh.PdhCollectQueryData(q)!=0: return None
        buf_sz=wintypes.DWORD(0);cnt=wintypes.DWORD(0)
        pdh.PdhGetFormattedCounterArrayW(_bridge_state['gpu_c'],0x200,ctypes.byref(buf_sz),ctypes.byref(cnt),None)
        if buf_sz.value<=0 or cnt.value<=0: return (0.0,0.0,0.0,'GPU')
        class ITEM(ctypes.Structure):
            _fields_=[('szName',wintypes.LPWSTR),('FmtValue',FMT)]
        raw=(ctypes.c_byte*buf_sz.value)()
        if pdh.PdhGetFormattedCounterArrayW(_bridge_state['gpu_c'],0x200,ctypes.byref(buf_sz),ctypes.byref(cnt),ctypes.cast(raw,ctypes.POINTER(ITEM)))!=0:
            return None
        arr=ctypes.cast(raw,ctypes.POINTER(ITEM))
        igpu=0.0;dgpu=0.0;total=0.0
        for i in range(cnt.value):
            if arr[i].FmtValue.CStatus not in (0,1): continue
            v=max(0.0,float(arr[i].FmtValue.doubleValue))
            if v<=0.01: continue
            nm=str(arr[i].szName or '').lower()
            m=re.search(r'luid_(0x[0-9a-f]+_0x[0-9a-f]+)',nm)
            kind=luids.get(m.group(1),('igpu',''))[0] if m else 'igpu'
            if kind=='dgpu': dgpu+=v
            else: igpu+=v
            total+=v
        igpu=round(min(100.0,igpu),1);dgpu=round(min(100.0,dgpu),1);total=round(min(100.0,max(igpu,dgpu) if (igpu>0 or dgpu>0) else total),1)
        lbl='dGPU' if dgpu>max(1.0,igpu) else 'iGPU' if igpu>=0 else 'GPU'
        return (total,igpu,dgpu,lbl)
    except Exception:
        _bridge_state['gpu_fail']=True
        return None

def music_meter_loop(j):
    meter=None
    while not halt.wait(0.075):
        if not getattr(j.hud,'visible',True) or not _bridge_state.get('music_playing') or _bridge_state.get('state','idle')!='idle':
            continue
        try:
            if meter is None:
                from pycaw.pycaw import AudioUtilities,IAudioMeterInformation
                spk=AudioUtilities.GetSpeakers()
                iface=spk.Activate(IAudioMeterInformation._iid_,0,None)
                meter=iface.QueryInterface(IAudioMeterInformation)
            pk=max(0.0,min(1.0,float(meter.GetPeakValue())))
            if pk>0.015:
                emit('level',value=round(pk,3),source='music')
        except Exception:
            meter=None
            halt.wait(0.8)

import hashlib
# Bounded background services. Never send provider credentials or raw exceptions.
_service_cache={}
_service_busy=set()
_seen_titles=set()
def news541():
    from xml.etree import ElementTree as ET
    import requests
    url='https://news.google.com/rss/search'
    rows=[]
    for topic in ('India OR world OR education OR "JEE Main" OR technology OR science OR "artificial intelligence"',):
        resp=requests.get(url,params={'q':topic+' when:1d','hl':'en-IN','gl':'IN','ceid':'IN:en'},timeout=(3,6))
        resp.raise_for_status()
        for item in ET.fromstring(resp.content[:2000000]).findall('./channel/item'):
            row={k:(item.findtext(k) or '').strip() for k in ('title','source','pubDate','link')}
            if row['title'] and row['link'].startswith('https://') and row['source'] and row['pubDate']:
                rows.append(row)
    rows.sort(key=lambda r:r['title'] in _seen_titles)
    chosen=[]
    for r in rows:
        if not any(x['title']==r['title'] for x in chosen):chosen.append(r)
        if len(chosen)==5:break
    if not chosen:raise ValueError()
    if len(_seen_titles)>80:_seen_titles.clear()
    _seen_titles.update(r['title'] for r in chosen)
    return dict(rows=chosen)

def weather541(j,city_override=''):
    from jarvis.tools import web
    city=city_override or j.settings.user.city.strip()
    if not city:return dict(error='Set a city in Mark II settings to enable weather.')
    data=web.weather_data(city,2)
    loc=web.geocode(city)
    try:
        r=web.http.get('https://air-quality-api.open-meteo.com/v1/air-quality',params=dict(latitude=loc['lat'],longitude=loc['lon'],current='us_aqi'),timeout=(2,3))
        data['aqi']=r.json()['current']['us_aqi']
    except Exception:pass
    return data

def memory541(r):
    from jarvis.memory_store import STORE,is_sensitive_text
    def safe(t):
        return isinstance(t,str) and t.strip() and not is_sensitive_text(t) and not re.search(r'(?i)token|credential|secret|api[_ -]?key|passphrase|bearer|[A-Za-z0-9_+/=-]{24,}|https?://\S+\?',t)
    with STORE._lock:
        data=STORE._load()
        facts=data['facts']
        def tag(t):return hashlib.sha256(t.encode()).hexdigest()
        action=r.get('action')
        if action=='clear':
            enabled=data.get('enabled',True)
            STORE.clear_category('all')
            if not enabled:STORE.set_enabled(False)
            data=STORE._load()
            facts=data['facts']
        if action in ('delete','edit'):
            found=next((x for x in facts if tag(x['fact'])==r.get('key') and safe(x['fact'])),None)
            if not found:raise ValueError()
            if action=='delete':facts.remove(found)
            else:
                value=r.get('value','').strip()
                if not safe(value) or len(value)>240:raise ValueError()
                found['fact']=value
            STORE._save(data,sync_legacy=True)
        rows=[dict(value=x['fact'],key=tag(x['fact'])) for x in facts if safe(x.get('fact'))]
        context=[]
        for category,field in [('ongoing_tasks','goal'),('conversations','user'),('recent_apps','app')]:
            for x in data.get(category,[])[-5:]:
                if safe(x.get(field)):context.append(category.replace('_',' ')+' · '+x[field][:130])
        for k,v in data.get('preferences',{}).items():
            if safe(k) and safe(v):context.append(k+' · '+v[:100])
        return dict(rows=rows,context=context)

def cortex60(j,r):
    from jarvis.cortex.runtime_core import get_cortex
    from jarvis.tools import study as _study
    c=get_cortex()
    act=str(r.get('action','snapshot')).strip().lower()
    msg=''
    from jarvis.brain.api_tracker import TRACKER
    if act in ("backup61","restore61"):
        from jarvis.cortex.actions61 import backup
        msg=backup(c.db,act=="restore61")
    elif act=="policy61":
        values=dict(r["policy"])
        model_limits_upd=values.pop("models",None) if isinstance(values.get("models"),dict) else None
        provider=values.get("provider","configured")
        if provider not in ["configured","omnigpt",*j.brain.order]:
            emit("notice",text="Choose a configured provider ID.");return
        known=["gemini-3.1-flash-lite","gemini-3.8-flash","gemini-3.6-flash","gemini-helium",*j.brain.gemini.models,"omnigpt-browser",*(getattr(j.brain._client(key),"model","") for key in j.brain.order)]
        if values.get("model") and values["model"] not in known:
            emit("notice",text="Choose a configured model or leave it blank.");return
        try:
            TRACKER.ledger.configure(values)
            if model_limits_upd:
                TRACKER.ledger.configure_models(model_limits_upd)
        except (ValueError,TypeError):
            emit("notice",text="Check numeric limits, actions (1–30), rates, concurrency and alert %.");return
        msg="API policy saved."
    elif act=='memory_add':
        ok,msg,_=c.db.add_semantic(str(r.get('text','')),category=str(r.get('category','fact')),provenance='explicit_user',confidence=1.0,source='ui')
    elif act=='memory_edit':
        ok,msg=c.db.update_semantic(int(r.get('id',0)),str(r.get('text','')))
    elif act=='memory_delete':
        n=c.db.delete_semantic(r.get('id') or str(r.get('text','')))
        msg=f'Removed {n} memory record(s).'
    elif act=='memory_clear':
        msg=c.db.clear_all(str(r.get('tier','all')))
    elif act=='memory_enable':
        en=c.db.set_enabled(bool(r.get('enabled',True)))
        msg='Memory enabled.' if en else 'Memory disabled.'
    elif act=='consolidate':
        rep=c.consolidator.consolidate_once()
        msg=f"Consolidated: expired {rep.get('expired_working',0)}, merged {rep.get('deduped_semantic',0)}, resolved {rep.get('contradictions_resolved',0)}."
    elif act=='goal_create':
        ms=[x.strip() for x in str(r.get('milestones','')).split(',') if x.strip()]
        c.goals.create_goal(title=str(r.get('title','')),priority=int(r.get('priority',2) or 2),deadline=str(r.get('deadline','')),milestones=ms or None)
        msg='Goal created.'
    elif act=='goal_status':
        c.goals.set_status(str(r.get('id','')),str(r.get('status','active')))
        msg='Goal status updated.'
    elif act=='goal_milestone':
        c.goals.complete_milestone(str(r.get('id','')),str(r.get('milestone','')))
        msg='Milestone completed.'
    elif act=='goal_jee_eval':
        c.goals.evaluate_jee_goal_evidence(str(r.get('id','')),_study.snapshot())
        msg='Evaluated JEE goal against live study records.'
    elif act=='goal_delete':
        c.goals.delete_goal(str(r.get('id','')))
        msg='Goal deleted.'
    elif act=='knowledge_import':
        res=c.knowledge.import_file(str(r.get('path','')),title=str(r.get('title','')))
        msg=res.get('message') or res.get('error') or f"Indexed {res.get('title','document')} ({res.get('chunks',0)} chunks)."
    elif act=='knowledge_remove':
        n=c.knowledge.remove_document(str(r.get('id','')))
        msg=f'Removed {n} document(s).'
    elif act=='proactive_config':
        cats=r.get('categories') if isinstance(r.get('categories'),dict) else None
        c.proactive.configure(enabled=r.get('enabled'),quiet_hours=r.get('quiet_hours'),cooldown_s=r.get('cooldown_s'),category_updates=cats)
        msg='Proactive preferences updated.'
    elif act=='proactive_dismiss':
        c.proactive.dismiss(str(r.get('id','')))
        msg='Suggestion dismissed.'
    elif act=='proactive_snooze':
        c.proactive.snooze(str(r.get('id','')),minutes=int(r.get('minutes',30) or 30))
        msg='Suggestion snoozed.'
    elif act=='perm_set':
        c.security.set_permission(str(r.get('name','')),bool(r.get('allowed',True)))
        msg='Permission updated.'
    elif act=='excluded_apps':
        items=[x.strip() for x in str(r.get('apps','')).split(',') if x.strip()]
        c.perception.set_excluded_apps(items)
        msg='Updated privacy app exclusions.'
    elif act=='emergency_stop':
        c.security.emergency_stop('Triggered from CORTEX Privacy Centre')
        j.stop_all()
        msg='Emergency Stop active.'
    elif act=='emergency_reset':
        c.security.reset_emergency_stop()
        msg='Emergency Stop cleared.'
    elif act=='fusion_cancel':
        supervisor.cancel()
        msg='Visual task cancellation requested.'
    snap=c.ui_snapshot(search_q=str(r.get('query','')),tab=str(r.get('tab','all')))
    snap["usage61"]=TRACKER.ledger.report()
    snap["usage61"]["available"]="   ·   ".join(row["name"]+" / "+row["model"] for row in _provider_rows(j) if row["configured"] and row["model"])
    if getattr(j.brain,'fusion',None) is not None:
        try:
            snap["fusion63"]=j.brain.fusion.status_snapshot()
        except Exception:
            pass
    if act=="preview_delete":
        item=next((i for i in c.db.query_semantic(category="preference",limit=100) if str(i["id"])==str(r.get("id"))),None)
        if item:snap.update(confirm61=item["fact_text"],rid=item["id"])
    if act=="health61":
        with c.db._connect() as conn:status=conn.execute("pragma quick_check").fetchone()[0]
        msg=f"IPC responsive. Memory {status}. "+("Apple Music session detected." if observe_music() else "No unique Apple Music session.")
    if msg: snap['message']=clean(msg)[:200]
    emit('cortex60',**snap)

def service541(j,r):
    key=r.get('section')
    if key not in ('news','weather','study','memory','speak','usage','microphone'):return
    if key in _service_busy:
        emit('notice',text='This section is already updating.');return
    _service_busy.add(key)
    def work():
        try:
            if key in ('weather','news'):
                city=str(r.get('city','')).strip()[:80]
                cache_key=(key,city if key=='weather' else '')
                cached=_service_cache.get(cache_key)
                if cached and time.monotonic()-cached[0]<1200 and not r.get('refresh'):
                    result=cached[1]
                else:
                    for attempt in range(2):
                        try:
                            result=news541() if key=='news' else (weather541(j,city) if city else weather541(j))
                            break
                        except Exception:
                            if attempt or halt.wait(1):raise
                    if len(_service_cache)>8:_service_cache.clear()
                    _service_cache[cache_key]=(time.monotonic(),result)
            elif key=='microphone':
                v=getattr(j,'voice',None)
                stream=getattr(getattr(v,'mic',None),'stream',None)
                alive=bool(v and v.is_alive() and stream and stream.active)
                result=dict(state='Input stream active' if alive else 'No active input stream')
            elif key=='speak':
                if not test and not supervisor.active and _bridge_state['state']=='idle':
                    j.say(str(r.get('text',''))[:750])
                else:emit('notice',text='Voice is busy. Try narration again when idle.')
                return
            elif key=='memory':result=memory541(r)
            elif key=='usage':
                from jarvis.brain.api_tracker import TRACKER
                today=TRACKER.snapshot()['today']
                emit('api_usage',today={k:today[k] for k in ('measured_tokens','calls','errors')})
                return
            else:
                from jarvis.tools import study
                action=r.get('action')
                if action=='task':
                    due=datetime.strptime(r['due'],'%Y-%m-%d')
                    study.study_add_task(r['subject'],r['title'][:100],True,due.date().isoformat())
                elif action=='done':
                    with study._LOCK:
                        data=study._load()
                        item=next(t for t in data['tasks'] if t['id']==r['key'] and not t.get('done'))
                        item.update(done=True,done_date=datetime.now().date().isoformat())
                        study._save(data)
                elif action=="pyq":
                    result=study.study_log_pyq(r["subject"],r["title"][:80],int(r["attempted"]),int(r["correct"]))
                    if not isinstance(result,dict):
                        raise ValueError("Invalid practice counts")
                elif action=='mock':
                    score=float(r['score'])
                    if not -75<=score<=300:raise ValueError()
                    study.study_log_mock(r['title'][:80],score,weak_chapters=r['weak'][:200])
                result=study.snapshot()
                result["week"]=study.study_weekly_report()
                if result["week"].get("tracked_chapters") or result.get("weak_chapters") or result.get("pending_tasks") or result.get("today_minutes"):
                    result["revision_priorities"]=study.study_recommend_today()["items"]

            emit('panel541',section=key,**result)
        except Exception as exc:
            emit('panel541',section=key,error='Could not update '+key+' ('+type(exc).__name__+').')
        finally:_service_busy.discard(key)
    threading.Thread(target=work,daemon=True).start()

def vitals541(j):
    import psutil,shutil
    prev=None
    psutil.cpu_percent(None)
    while not halt.wait(2):
        if not getattr(j.hud,'visible',True):continue
        try:
            vm=psutil.virtual_memory()
            data=dict(cpu=round(psutil.cpu_percent(None),1),ram=vm.percent,ram_used=round(vm.used/2**30,1),
                      ram_total=round(vm.total/2**30,1),uptime_s=int(time.time()-psutil.boot_time()),bat_pct=-1)
            try:
                b=psutil.sensors_battery()
                if b:data.update(bat_pct=round(b.percent),bat_plug=bool(b.power_plugged))
            except Exception:pass
            try:
                disk=shutil.disk_usage(root)
                data.update(free=round(disk.free/2**30,1),capacity=round(disk.total/2**30))
                counters=psutil.net_io_counters()
                current=(time.monotonic(),counters.bytes_sent+counters.bytes_recv)
                if prev:data['net_kbps']=max(0,round((current[1]-prev[1])/1024/max(.1,current[0]-prev[0]),1))
                prev=current
                data['adapter']=any(v.isup and 'loopback' not in k.lower() for k,v in psutil.net_if_stats().items())
            except Exception:pass
            emit('telemetry',**data)
        except Exception:emit('notice',text='System telemetry unavailable.')

mobile_gpu650=(0,None)
def telemetry_loop(j):
    global mobile_gpu650
    # Optional COM and GPU probes cannot delay the essential vitals stream.
    while not halt.wait(4):
        if not getattr(j.hud,'visible',True):continue
        try:
            g=_gpu_usage()
            mobile_gpu650=(time.monotonic(),g[0] if g else None)
            if g:emit('telemetry',gpu=g[0],gpu_igpu=g[1],gpu_dgpu=g[2],gpu_label=g[3])
        except Exception:pass
        try:
            from jarvis.tools import system as sys_tools
            v,mu=sys_tools.get_volume()
            if v is not None:emit('telemetry',vol=int(v),muted=bool(mu))
        except Exception:pass

def owner_watch632():
    import ctypes
    from ctypes import wintypes
    api=ctypes.WinDLL("kernel32",use_last_error=True)
    api.OpenProcess.restype=wintypes.HANDLE
    handle=api.OpenProcess(0x100000,False,int(os.environ["FUSION632_OWNER"]))
    if handle:
        api.WaitForSingleObject(wintypes.HANDLE(handle),0xffffffff)
        api.CloseHandle(wintypes.HANDLE(handle))
    halt.set()
    time.sleep(4)
    os._exit(0)

def run():
    if os.name=="nt" and os.environ.get("FUSION632_OWNER"):
        threading.Thread(target=owner_watch632,daemon=True).start()
    if not test and (duplicate() or not _acquire_bridge_lock()):
        emit('busy')
        return
    import logging as _log
    from jarvis import config,winapi
    if test:
        # An isolated test copy, no personal configuration, microphone or services.
        if not (root/'orb-check.flag').is_file() or (root/'.env').exists(): raise RuntimeError()
    if os.environ.get('ORB_DESKTOP_EXE'):
        exe_dir=Path(os.environ['ORB_DESKTOP_EXE']).resolve().parent
        overlay=exe_dir/'engine63'
        if not overlay.is_dir():
            overlay=exe_dir/'engine62'
        if overlay.is_dir():
            if not all((overlay/f).is_file() for f in ('brain/brain.py','brain/scheduler62.py','brain/compound.py','tools/diagnostics.py','cortex/runtime_core.py')):
                raise RuntimeError('Missing engine63 files')
            import jarvis as _jpkg
            from jarvis import brain,tools
            _jpkg.__path__=[str(overlay),*list(_jpkg.__path__)]
            brain.__path__=[str(overlay/'brain'),*list(brain.__path__)]
            tools.__path__=[str(overlay/'tools'),*list(tools.__path__)]
        else:
            overlay541=exe_dir/'engine541'
            if not all((overlay541/f).is_file() for f in ('brain.py','diagnostics.py')):raise RuntimeError('Missing engine62 files')
            from jarvis import brain,tools
            for package in (brain,tools):package.__path__.insert(0,str(overlay541))
    from jarvis.app import Jarvis,install_thread_excepthook
    if "--isolated632" in sys.argv:
        from jarvis import app
        from jarvis.voice import tts
        assert Path(app.__file__).resolve().is_relative_to(exe_dir/"backend")
        assert Path(tts.__file__).resolve().is_relative_to(exe_dir/"backend")
        assert config.ROOT==root
    settings=config.load_settings()
    if not test:
        config.setup_logging(False)
        winapi.enable_dpi_awareness()
    install_thread_excepthook()
    _log.getLogger('bridge').info(
        'Bridge env: py=%s root=%s voice=%s stt=%s/%s',
        sys.executable,str(root),bool(mic and settings.voice.enabled),
        getattr(settings.voice,'stt_model',''),getattr(settings.voice,'stt_device','')
    )
    # Keep prompts, transcript, credentials and raw provider errors out of backend logs.
    _log.disable(_log.CRITICAL)
    settings.safety.allow_shell=False
    settings.voice.enabled=bool(mic and settings.voice.enabled)
    connect_music()
    def install_brief_voice(j):
        import re
        import functools
        import sys
        brain = sys.modules.get("jarvis.brain.brain")
        if isinstance(getattr(brain, "PERSONA", None), str):
            brain.PERSONA += ("\nDefault to one short direct sentence. Skip greetings, honorifics, "
                "recaps and follow-up offers. Give detail when requested or needed for accuracy, "
                "safety, study explanations, errors and confirmations.")
        def brief(text):
            if not isinstance(text, str):
                return text
            t = " ".join(text.split())
            if '?' in t or re.search(r'\b(?:warning|danger|emergency|permission|approve|confirm|reminder|alarm|battery|delete|overwrite|unsafe)\b', t, re.I):
                return text
            if t.endswith("Break not scheduled. Check YPT before retrying."):
                return "Break not set. Check YPT."
            if t.endswith("Tapped the YPT subject, but could not verify the timer started."):
                if t.startswith("Tapped") or "lighting" in t and "(verified)" in t:
                    return "Check the YPT timer."
            if re.search(r"could not|can't|failed|error|unavailable|not configured|skipped|not verified|unable|offline|timed out|did not|no tap|unverified", t,re.I):
                return text
            t = re.sub(r"^(?:certainly|of course|sure|alright|absolutely)(?:,? sir)?[,.!] +", "", t, flags=re.I)
            t = re.sub(r", sir([.!]?)$", r"\1", t, flags=re.I)
            t = re.sub(r"^sir, +", "", t, flags=re.I)
            light = r"The [^.]+ has been (?:set to |turned )?[^.]+ \(verified\)\."
            if re.fullmatch(light,t):
                return "Done."
            m = re.fullmatch(light + r" Started the ([\w -]+) timer in YPT \(verified\)\.", t)
            if m: return m[1] + " started."
            m = re.fullmatch(light + r" YPT is already tracking ([\w -]+)\.",t)
            if m: return m[1] + " already running."
            m = re.fullmatch(r"(?:Stopped the [\w -]+ timer\. YPT returned to Day view\. |Replaced your break\. )?Break timer set for ([^.]+)\. " + light + r"(?: Study lighting will restore when this break ends\.)?(?: I will try to resume [\w -]+ in YPT\.)?", t)
            if m: return "Break set for " + m[1] + "."
            m = re.fullmatch(r"([\w -]+) session timer set for ([^.]+)\. " + light,t)
            if m: return m[1] + " for " + m[2] + "."
            m = re.fullmatch(r"Started the ([\w -]+) timer in YPT \(verified\)\.",t)
            if m: return m[1] + " started."
            if re.fullmatch(r"(?:Cancelled your study session, active timers, and pending lighting callbacks\. )?Stopped the [\w -]+ timer\. YPT returned to Day view\.(?: "+light+r")?",t):
                return "Session stopped."
            if t == "Cancelled your study session, active timers, and pending lighting callbacks.":
                return "Session cancelled."
            if t.startswith("Music Sync is on (verified).") and t.endswith("(verified)."): return "Music sync on."
            if t == "Music Sync is off and the previous light mode is restored (verified).": return "Music sync off."
            return t if t != " ".join(text.split()) else text
        def wrap(fn):
            @functools.wraps(fn)
            def speak(*args, **kwargs):
                if args:
                    args = (brief(args[0]), *args[1:])
                elif 'text' in kwargs:
                    kwargs['text'] = brief(kwargs['text'])
                return fn(*args, **kwargs)
            return speak
        hooked = False
        for name in ("speak", "say", "speak_async", "speak_blocking", "speak_sync"):
            fn = getattr(j.tts, name, None)
            if callable(fn):
                try:
                    setattr(j.tts, name, wrap(fn))
                    hooked = True
                except (TypeError, AttributeError):
                    pass
        if not hooked:
            j.say = wrap(j.say)
        return brief

    j=Jarvis(settings)
    install_brief_voice(j)
    _bridge_state['j']=j
    j.hud=Hud()
    global supervisor
    supervisor=TurnSupervisor(j)
    if j.brain.fusion and not test:
        def approve_navigation(description,steps):
            token=secrets.token_hex(16)
            waiter=queue.Queue(1)
            study_waiters[token]=waiter
            try:
                emit('approve632',token=token,text=clean(description))
                for _ in range(300):
                    if halt.is_set() or j.brain.cancel_event.is_set():return False
                    try:
                        approved = waiter.get(timeout=.1)=="approve"
                        if approved:time.sleep(.2)
                        return approved
                    except queue.Empty:pass
                return False
            finally:study_waiters.pop(token,None)
        j.brain.fusion.approval_cb=approve_navigation
    orig_stop=j.stop_all
    def _wrapped_stop():
        supervisor.cancel()
        if _bridge_state.get('state') in ('speaking','listening','thinking','executing'):
            emit('state',state='interrupted')
        return orig_stop()
    j.stop_all=_wrapped_stop
    j.bus.on(event)
    install_routes(j)
    from jarvis.tools.lighting import short_reply as _short632
    _original632 = j.brain.process
    def _quiet_process632(*args, **kwargs):
        return _short632(_original632(*args, **kwargs))
    j.brain.process = _quiet_process632

    started=False
    def refresh(ev):
        if started and ev['type']=='timers' and not halt.is_set():schedule(j)
    j.bus.on(refresh)
    if '--stark-briefing' in sys.argv:
        # Hold a simultaneous scheduled briefing until the dashboard can acknowledge startup.
        original_schedule=j.monitor._briefing_schedule
        grace=time.monotonic()+15
        j.monitor._briefing_schedule=lambda:original_schedule() if time.monotonic()>grace else None
    if '--quiet-start' in sys.argv or '--stark-briefing' in sys.argv:
        # Do not play a greeting or recite a briefing at sign-in or on mic changes.
        def silent_start():
            missed=j.scheduler.missed
            if missed:
                emit('alert',text=clean("Missed reminders – "+", ".join(i['label'] for i in missed[:5])))
                j.scheduler.missed=[]
        j._greet=silent_start
    jobs=queue.Queue(8)
    media=queue.Queue(3)
    def worker():
        while not halt.is_set():
            r=jobs.get()
            if r.get('kind')=='chat' and (r.get('_generation')!=supervisor.generation or time.monotonic()-r['_queued']>10):
                emit('notice',text='Discarded a cancelled or expired command.');continue
            try:
                if r['kind']=='gateway':
                    emit('gateway',**j.orb_gateway.configure(r))
                elif r['kind']=='devices':
                    emit('devices',**_device_catalog(j))
                elif r['kind']=='volume':
                    from jarvis.tools import system as sys_tools
                    act=r.get('action','')
                    if act=='mute': sys_tools.set_volume(mute=bool(r.get('mute',True)))
                    elif act=='set': sys_tools.set_volume(level=int(r.get('value',50)))
                    elif act=='up': sys_tools.set_volume(change=8)
                    elif act=='down': sys_tools.set_volume(change=-8)
                    v,mu=sys_tools.get_volume()
                    emit('telemetry',vol=(int(v) if v is not None else -1),muted=bool(mu))
                elif r['kind']=='prefs_backend':
                    if 'tts_voice' in r and r['tts_voice']:
                        from jarvis import voices
                        found=voices.find_voice(str(r['tts_voice']))
                        if found: voices.apply_voice(found)
                        else: config.save_setting('voice','tts_voice',str(r['tts_voice']),j.settings)
                    if 'mic_device' in r:
                        config.save_setting('voice','mic_device',str(r.get('mic_device','')),j.settings)
                    if 'provider_first' in r and r['provider_first']:
                        pf=str(r['provider_first']).strip().lower()
                        cur=[p for p in j.settings.ai.providers if p!=pf]
                        j.settings.ai.providers=[pf]+cur
                        j.brain.order=list(j.settings.ai.providers)
                    emit('devices',**_device_catalog(j))
                    prov=j.brain.provider or (j.settings.ai.providers[0] if j.settings.ai.providers else 'offline')
                    emit('ai',provider=prov,model=_active_model(j,prov),online=(prov!='offline'),issues={})
                elif r['kind']=='playlist':
                    name=r.get('name','')
                    if isinstance(name,str) and 0<len(name)<=150 and music_key(name) and r.get('action') in ('play','open','shuffle'):
                        emit('state',state='thinking')
                        try:emit('reply',text=clean(supervised_music((r['action'],name))))
                        finally:emit('state',state='idle')
                elif r['kind']=='mobile':
                    j.clear_tablet_prompt()
                    emit('mobile',action=r['action'],**mobile_request(r))
                elif r['kind']=='schedule':
                    try: change_schedule(j,r)
                    except ValueError as e: emit('schedule_error',text=str(e))
                    except Exception: emit('schedule_error',text='Could not save this schedule. Check the Mark II data folder.')
                elif r['kind']=='clear':
                    j.clear_tablet_prompt()
                    with j.orb_gateway.lock:j.orb_gateway.turns.clear()
                    with j.brain.lock: j.brain.reset()
                    emit('cleared')
                elif r['kind']=='hub_data':
                    emit('hub_data',**_hub_snapshot(j,str(r.get('tab','all')),bool(r.get('auto_recover',False))))
                elif r['kind']=='hub_action':
                    from jarvis import memory_store
                    from jarvis.tools import routines,study
                    act=str(r.get('action',''))
                    arg=str(r.get('arg',''))
                    msg=''
                    if act=='dnd_toggle':
                        en=not bool(getattr(j.settings.alerts,'dnd',False))
                        j.set_dnd(en)
                        msg='Do Not Disturb ON' if en else 'Do Not Disturb OFF'
                    elif act=='memory_enable':
                        en=bool(r.get('enabled',True))
                        memory_store.STORE.set_enabled(en)
                        msg='Memory enabled.' if en else 'Memory disabled.'
                    elif act=='memory_clear':
                        msg=memory_store.STORE.clear_category(arg or 'all')
                    elif act=='routine_run':
                        msg=routines.run_routine(arg)
                    elif act=='routine_toggle':
                        routines.toggle_routine(arg,bool(r.get('enabled',True)))
                        msg=f"Updated routine {arg}."
                    elif act=='study_timer_start':
                        msg=str(study.study_timer('start',subject=arg or 'Physics',minutes=int(r.get('minutes',45) or 45)))
                    elif act=='study_timer_stop':
                        msg=str(study.study_timer('stop'))
                    elif act=='study_export':
                        msg=str(study.study_export(arg or 'json'))
                    elif act=='diagnostics_recover':
                        pass
                    emit('hub_data',message=clean(msg)[:220],**_hub_snapshot(j,str(r.get('tab','all')),(act=='diagnostics_recover')))
                    if msg: emit('notice',text=clean(msg)[:200])
                else:
                    t=str(r.get('text','')).strip()[:4000]
                    if test and t not in ["What's my favorite subject for JEE preparation?","What is my favourite subject?","Mera favourite subject kya hai?","Which subject have I studied the most?","Remember that my favorite subject for JEE is Physics.",'time','date','Show API usage','Start a 45-minute study session.',"What's my battery percentage?",'Show my memories','Show system status','Show my Chemistry progress','Record my Physics mock score as 75','Compare my last three mock tests','What should I revise today?', 'Jarvis, activate Stark mode.','Start a 45-minute Physics timer.','Open Cortex centre','Open Cortex Center.','cortex open cortex Center','Show Diagnostics','Open Corepeks Center','Remember that I prefer physics examples','What do you remember?','Forget about physics examples','Can you access cloud calendar?'] and not device_route(t) and not playlist_intent(t,'hud') and not explicit_apple(t): continue
                    if t:
                        _bridge_state['t0']=time.monotonic()
                        j.handle(t,source='hud',speak=bool(r.get('speak')) and not test)
            except Exception: emit('notice',text='Could not process this command.')
    def player():
        while not halt.is_set():
            a=media.get()
            if test: continue
            try: asyncio.run(asyncio.wait_for(track(a),6))
            except Exception:
                emit('music',title='',artist='',playing=False,shuffle=False,app='',pos_s=0,dur_s=0,vol=-1,muted=False,art='')
                if a and a!='call_pause': emit('notice',text='Apple Music controls are unavailable.')
    stopping=threading.Event()
    def stop_async():
        try:orig_stop()
        finally:stopping.clear()
    snapshots=queue.Queue(10)
    def serve_panels():
        while not halt.is_set():
            req=snapshots.get()
            try:cortex60(j,req)
            except Exception as exc:emit('notice',text='Centre unavailable ('+type(exc).__name__+'). Retry from Diagnostics.')
    threading.Thread(target=serve_panels,daemon=True).start()
    studio_queue=queue.Queue(6)
    music_visible=threading.Event()
    def studio_worker():
        from jarvis.tools.studio651 import handle
        while not halt.is_set():
            request=studio_queue.get()
            try:
                emit("studio651",**handle(request))
            except Exception:
                emit("studio651",message="Could not confirm the device or setting. Refresh to retry.")
    if not test:
        from jarvis.tools.studio651 import listen
        threading.Thread(target=studio_worker,daemon=True).start()
        threading.Thread(target=listen,args=(halt,music_visible.is_set,emit),daemon=True).start()
    def read():
        try:
            for line in sys.stdin:
                try:
                    r=json.loads(line)
                    k=r['kind']
                    if k=='quit': break
                    if k=='cortex60':
                        try:snapshots.put_nowait(r)
                        except queue.Full:emit("notice",text="Centre busy. Please retry.")
                        continue
                    if k=="studio651" and not test:
                        if r.get("action")=="visible":
                            (music_visible.set if r.get("value") else music_visible.clear)()
                        else:
                            try:studio_queue.put_nowait(r)
                            except queue.Full:emit("studio651",message="Lighting busy. Try again shortly.")
                        continue
                    if k=='service541':
                        if not test:service541(j,r)
                        continue
                    if k=='briefed541':
                        if not test and j.monitor.briefing_due_on_startup():j.monitor.mark_briefed()
                        continue
                    if k=='ping':
                        emit('pong');continue
                    if k=='parked':
                        supervisor.nav_ack.set();continue
                    if k=='chat':
                        if supervisor.active or stopping.is_set():
                            emit('notice',text='Command in progress. Stop it before sending another.');continue
                        r['_generation']=supervisor.generation
                        r['_queued']=time.monotonic()
                    if k in ('study_result','ui_result61'):
                        waiter=study_waiters.get(r.get('token'))
                        if waiter:waiter.put_nowait(r['result'])
                        continue
                    if k=='hud_vis':
                        j.hud.visible=bool(r.get('visible',True));continue
                    if k in ('chat','clear','schedule','mobile','playlist','gateway','devices','volume','prefs_backend','hub_data','hub_action'): jobs.put_nowait(r)
                    if k=='silence':
                        supervisor.cancel()
                        if not stopping.is_set():
                            stopping.set()
                            threading.Thread(target=stop_async,daemon=True).start()
                    if k=='talk':
                        if j.voice and j.voice.status=='ready': j.voice.push_to_talk()
                        else: emit('notice',text='Speech recognition is not ready.')
                    if k=='music' and (r.get('action') or media.empty()):
                        act=r.get('action')
                        media.put_nowait({'action':act,'pos_s':r.get('pos_s')} if act=='seek' else act)
                except queue.Full: emit('notice',text='Please wait for the previous command.')
                except Exception: emit('notice',text='Unable to complete this action.')
        finally: halt.set()
    try:
        if test:
            # Exercise startup without contacting services or activating global inputs.
            from jarvis.tools import apps
            noop=lambda: None
            apps.load_app_index=noop
            j._hotkeys=j._greet=j._check_ai=noop
            j.tts.prewarm=j.monitor.start=noop
        j.start(voice=bool(settings.voice.enabled),remote=False)
        try:
            if getattr(getattr(j,'brain',None),'cortex',None) is not None:
                j.brain.cortex.attach(j,start_loops=not test)
        except Exception:
            pass
        started=True
        for fn in (worker,player,read,supervisor.watch): threading.Thread(target=fn,daemon=True).start()
        if not test:
            from jarvis.tools import ypt_daily
            def ypt_allowed632():
                cortex = getattr(j.brain,"cortex",None)
                return bool(cortex and not cortex.security.is_emergency_stopped()
                            and cortex.security.has_permission("screen_inspection"))
            ypt_daily.start(halt,ypt_allowed632)
            from jarvis.tools import lighting_plus
            def light_allowed633(what):
                c=getattr(j.brain,"cortex",None)
                if halt.is_set() or not c or c.security.is_emergency_stopped():
                    return False
                return what!="screen" or c.security.has_permission("screen_inspection")
            lighting_plus.start(halt,light_allowed633)
            from jarvis.tools import wifi650, phone_remote
            def mobile650(data):
                if not light_allowed633("light"):
                    return dict(message="Remote access paused.")
                command=data.get("action")
                if command in ("stark","tray"):
                    return dict(message=panel61(command))
                if command in ("volUp","volDown","mute","unmute"):
                    from jarvis.tools import system as control
                    if command in ("mute","unmute"):
                        return dict(message=control.set_volume(mute=command=="mute"))
                    return dict(message=control.set_volume(change=8 if command=="volUp" else -8))
                if data.get("action") in ("previous","play","pause","next","shuffle"):
                    media.put_nowait(data["action"])
                    return dict(message="Requested from Apple Music. Check playback.")
                result=phone_remote.action(data,light_allowed633,ypt_allowed632)
                if data.get("action")=="status":
                    result["track"]=mobile_track650
                    sampled,usage=mobile_gpu650
                    result["gpu"]=usage if time.monotonic()-sampled<12 else None
                return result
            threading.Thread(target=wifi650.worker,args=(halt,mobile650),daemon=True).start()
            def backup_loop640():
                from jarvis import config
                from jarvis.cortex.actions61 import daily_backup
                while not halt.is_set():
                    backup_changed640.clear()
                    try:
                        if config.load_json("daily_backup640.json",False) is True and light_allowed633("local"):
                            daily_backup(j.brain.cortex.db)
                        prefs=config.load_json("study_backups650.json",{})
                        if prefs.get("enabled") is True and light_allowed633("local"):
                            from jarvis.tools.snapshots650 import snapshot
                            snapshot(config.DATA,keep=int(prefs.get("daily",7)))
                            snapshot(config.DATA,weekly=True,keep=int(prefs.get("weekly",4)))
                    except Exception as exc:
                        emit("notice",text="Daily memory backup unavailable ("+type(exc).__name__+").")
                    backup_changed640.wait(3600)
            threading.Thread(target=backup_loop640,name="Daily memory backup",daemon=True).start()
            try:
                from jarvis.tools import phone_remote
                phone_remote.start(halt,light_allowed633,ypt_allowed632)
            except Exception:
                pass
            threading.Thread(target=vitals541,args=(j,),daemon=True).start()
            threading.Thread(target=telemetry_loop,args=(j,),daemon=True).start()
            threading.Thread(target=music_meter_loop,args=(j,),daemon=True).start()
        first_prov=j.brain.provider or (j.settings.ai.providers[0] if j.settings.ai.providers else 'offline')
        emit('ready',saved=j.orb_gateway.saved,primary=j.orb_gateway.default,text=j.orb_gateway.status,mic=settings.voice.enabled,hotkey=settings.voice.push_to_talk_hotkey,
             provider=first_prov,model=_active_model(j,first_prov) or ', '.join(settings.ai.providers),
             providers=_provider_rows(j),stt=getattr(j.settings.voice,'stt_model',''),voice_id=getattr(j.settings.voice,'tts_voice',''))
        last_v=None
        while not halt.wait(.35):
            if j.voice:
                stt_lbl=f"{j.voice.stt.name} ({j.voice.stt.device})" if getattr(j.voice,'stt',None) else str(getattr(j.voice,'stage_detail','') or '')
                cur_v=(str(j.voice.status),stt_lbl,bool(j.voice.wake))
                if cur_v!=last_v:
                    last_v=cur_v
                    emit('voice',status=cur_v[0].split(':')[0],wake=cur_v[2],stt=cur_v[1],
                         partial='',session=bool(getattr(j.voice,'session_active',False)),
                         session_turns=int(getattr(j.voice,'session_turns',0) or 0))
    finally:
        try:
            if getattr(getattr(j,'brain',None),'cortex',None) is not None:
                j.brain.cortex.stop()
        except Exception:
            pass
        if getattr(j.brain,"fusion",None):
            j.brain.cancel_event.set()
            j.brain.fusion.client.close()
        j.shutdown()
        _release_bridge_lock()
        emit('stopped')
try: run()
except Exception as e:
    try:
        import logging as _log2
        _log2.getLogger('bridge').exception('Fatal bridge error')
    except Exception: pass
    _release_bridge_lock()
    emit('fatal',reason=type(e).__name__)
    sys.exit(1)



