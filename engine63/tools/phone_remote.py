"""Loopback only. Android reaches this through a previously authorised ADB transport."""
from pathlib import Path
import hashlib, http.client, http.server, json, os, re, secrets, shutil, subprocess, sys, threading, time
from http.cookies import SimpleCookie
PORT=49336
HOST='127.0.0.1:'+str(PORT)
URL='http://'+HOST
TCP='tcp:'+str(PORT)
ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv('LOCALAPPDATA',Path.home()))/'JarvisFusion'/'phone.json'
LOCK=threading.Lock()

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def state():
    try:
        d=json.loads(DATA.read_text('utf8'))
        if d.get('id') and (d.get('expires',0)>time.time()):
            return d
    except Exception:
        pass
    return {}

def save(data):
    DATA.parent.mkdir(parents=True,exist_ok=True)
    f=DATA.with_suffix('.'+secrets.token_hex(6))
    f.write_text(json.dumps(data),'utf8')
    os.replace(f,DATA)

def adb(*args):
    exe=os.getenv('JARVIS_ADB_PATH') or shutil.which('adb') or str(Path.home()/'Downloads/platform-tools-latest-windows/platform-tools/adb.exe')
    return subprocess.run([exe,*args],capture_output=True,timeout=7,check=True,
        encoding='utf8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout.strip()

def attached():
    for row in adb('devices').splitlines()[1:]:
        parts=row.split()
        if len(parts)<2 or parts[1]!='device':
            continue
        try:
            serial=adb('-s',parts[0],'shell','getprop','ro.serialno')
            if serial and serial.lower()!='unknown':
                yield parts[0],digest(serial)
        except Exception:
            continue

def tunnel(device,remove=False):
    args=('-s',device,'reverse')
    rows=[r.split()[-2:] for r in adb(*args,'--list').splitlines()]
    if [TCP,TCP] in rows:
        if remove:
            adb(*args,'--remove',TCP)
    elif not remove:
        adb(*args,'--no-rebind',TCP,TCP)

def pair(remove=False):
    previous=state()
    if remove:
        DATA.unlink(missing_ok=True)
        print('Phone access revoked.')
        try:
            for dev,identifier in attached():
                if identifier==previous.get('id'):
                    tunnel(dev,True)
        except Exception:
            pass
        return
    entries=list(attached())
    if not entries:
        raise ValueError('Connect an unlocked Android device with authorised USB or Wireless debugging first.')
    for n,(dev,_) in enumerate(entries,1):
        model=adb('-s',dev,'shell','getprop','ro.product.model')
        print(n,model,dev)
    answer=input('Select your Android device number (replaces the previous remote): ').strip()
    if not answer.isdigit() or not 1<=int(answer)<=len(entries):
        raise ValueError('No device selected.')
    dev,identifier=entries[int(answer)-1]
    pin=str(secrets.randbelow(90000000)+10000000)
    tunnel(dev)
    save(dict(id=identifier,pin=digest(pin),expires=time.time()+120,tries=0))
    for _ in range(20):
        try:
            c=http.client.HTTPConnection(HOST,timeout=1)
            c.request('GET','/ready')
            if c.getresponse().read()==b'Jarvis Mobile':
                break
        except OSError:
            pass
        time.sleep(.5)
    else:
        raise ValueError('Open the updated Jarvis, wait for startup and run Pair Phone again.')
    print('Enter this one-time code in the phone browser within 2 minutes:',pin)
    print('If it does not open, use Chrome on the selected phone and visit',URL)
    try:
        adb('-s',dev,'shell','am','start','-a','android.intent.action.VIEW','-d',URL)
    except Exception:
        pass

def action(data,allowed,ypt_allowed):
    from . import lighting_plus as lp, lighting as light, study, ypt
    e=lp.PLUS
    if not allowed('light') or not e.ready:
        return dict(message='Lighting paused. Check Jarvis settings.')
    a=data.get('action')
    v=data.get('value')
    if not isinstance(a,str):
        raise ValueError
    from . import true_colour
    from .. import config
    if a=="calibration":
        if not isinstance(v,dict) or not v or set(v)-{"gamma","hue_shift","minimum","saturation","brightness","smoothing","flicker","red_gain","green_gain","blue_gain","night_limit","sensitivity","fps","preset"}:
            raise ValueError
        with e.lock:
            current=true_colour.settings(config.DATA,true_colour.DEFAULTS)
            if "preset" in v:
                if v["preset"] not in true_colour.PRESETS:
                    raise ValueError
                v=true_colour.PRESETS[v["preset"]]
            true_colour.save_settings(config.DATA,{**current,**v})
        return dict(message="Saved Anime Sync calibration.")
    if a=='status':
        current=light.STUDY_ROUTINE.snapshot()
        with e.lock:
            stats=e.sync_info()
            prefs=dict(e.prefs)
            frame=e.active.last if e.active else None
            effect=e.active.name if e.active else ''
            if effect=='sleep' and e.active.duration:
                effect='sleep fade'
            if not effect and v=='read':
                try:
                    frame=e.hardware().read()
                except lp.Unavailable:
                    frame=['unknown']
        summary=study.snapshot()
        import psutil
        battery=psutil.sensors_battery()
        vitals=dict(cpu=psutil.cpu_percent(interval=.1),ram=psutil.virtual_memory().percent,
                    battery=round(battery.percent) if battery else None,
                    charging=battery.power_plugged if battery else None)
        return dict(vitals=vitals,goal=summary.get("daily_goal_minutes"),weak=summary.get("weak_chapters",[])[:3],
                    calibration=true_colour.settings(config.DATA,true_colour.DEFAULTS),effect=effect,stats=stats,profile=prefs.get('profile','anime'),frame=frame,scenes=sorted(prefs.get('scenes',{})),
                    options={k:bool(prefs.get(k,k=='alerts')) for k in ('auto_anime','auto','adaptive','alerts','beat','gpu')},
                    sunrise=prefs.get('sun'),daily=prefs.get('daily',False),
                    subject=current['session_subject'] if current['session_active'] else '',
                    paused=current['break_active'],today=summary.get('today_clock','--'),ypt=summary.get('ypt_clock','--'))
    if a=='set':
        try:
            frame=lp.validate(v)
        except (lp.Unavailable,TypeError):
            raise ValueError from None
        with e.lock:
            if not e.allowed():
                raise ValueError
            result=e.fixed(e.hardware(),frame)
        light.STUDY_ROUTINE.note_manual_light_change()
        return dict(message=result)
    presets={'on':'turn on the light','off':'turn off the light','study':'study lighting',
             'cool':'cool mode','warm':'warm mode',
             'music':'start music sync','quiet':'stop music sync'}
    modes={'focus':'deep focus','reading':'reading mode','relax':'relax mode','morning':'good morning lighting','night':'sleep mode','endSleep':'stop sleep mode','endFade':'stop sleep fade','endAnime':'stop anime sync','anime':'anime sync','screen':'start screen sync','cinema':'cinema mode',
           'audio':'start laptop music sync','restore':'stop light effects',
           'rise':'start sunrise mode','cancel':'cancel sunrise alarm','dim':'dimmer','bright':'brighter'}
    toggles={'beat':'sound reactive sync','gpu':'gpu capture','auto_anime':'auto anime sync','auto':'auto cinema','adaptive':'adaptive study lighting','alerts':'light alerts'}
    out=None
    if a=='profile' and v in ('anime','gaming','cinema'):
        out=e.route(v+' profile')
    elif a=='startProfile':
        out=e.route(e.prefs.get('profile','anime')+' sync')
    elif a in ('cinemaSync','gamingSync'):
        out=e.route(a[:-4]+' sync')
    elif a in presets:
        out=light.execute_lighting_command(presets[a])
    elif a in modes:
        out=e.route(modes[a])
    elif a in toggles and type(v) is bool:
        out=e.route(('enable ' if v else 'disable ')+toggles[a])
    elif a=='sleep' and type(v) is int and 1<=v<=120:
        out=e.route(f'start sleep fade for {v} minutes')
    elif a=='alarm' and isinstance(v,str) and re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',v):
        h=int(v[:2])
        out=e.route('set '+('daily ' if data.get('daily') is True else '')+f'sunrise alarm for {h%12 or 12}:{v[3:]} '+('am' if h<12 else 'pm'))
    elif a in ('save','activate','delete') and isinstance(v,str) and re.fullmatch('[a-z0-9][a-z0-9 -]{0,31}',v):
        out=e.route(a+' scene '+v)
    elif a in ('subject','break','end','check'):
        if not ypt_allowed():
            return dict(message='Check tablet access in Jarvis.')
        if a=='subject' and v in ('physics','chemistry','mathematics'):
            out=light.STUDY_ROUTINE.start_linked(v)
        elif a=='break' and type(v) is int and 1<=v<=60:
            out=light.STUDY_ROUTINE.linked_break(v*60)
        elif a=='end':
            out=light.execute_study_or_light_command('cancel my study session')
        elif a=='check':
            out=ypt.execute(('status',''))
    if not out:
        raise ValueError
    return dict(message=out[:350])

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def setup(self):
        super().setup()
        self.connection.settimeout(6)
    def send(self,code,body=b'',mime='application/json',cookie=None):
        if isinstance(body,dict):
            body=json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'")
        if cookie:
            self.send_header('Set-Cookie','jarvis_phone='+cookie+'; HttpOnly; Path=/; SameSite=Strict; Max-Age=2592000')
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host')!=HOST or not state():
            return self.send(403)
        if self.path=='/ready':
            return self.send(200,b'Jarvis Mobile','text/plain')
        assets={'/':('phone.html','text/html; charset=utf-8'),'/app.js':('phone.js','text/javascript; charset=utf-8'),
                '/mark.svg':('phone.svg','image/svg+xml')}
        if self.path=='/app.webmanifest':
            return self.send(200,dict(name='Jarvis Remote',short_name='Jarvis',start_url='/',display='standalone',
               theme_color='#0c1014',background_color='#0c1014',icons=[dict(src='/mark.svg',sizes='any',type='image/svg+xml')],
               shortcuts=[dict(name='Anime sync',url='/#anime'),dict(name='Study',url='/#study')]),'application/manifest+json')
        if self.path not in assets:
            return self.send(404)
        name,kind=assets[self.path]
        self.send(200,(ROOT/name).read_bytes(),kind)
    def do_POST(self):
        if (self.headers.get('Host')!=HOST or self.headers.get('Origin')!=URL or
            self.headers.get('Content-Type')!='application/json' or self.path!='/control'):
            return self.send(403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<=512:
                raise ValueError
            data=json.loads(self.rfile.read(n))
            if not isinstance(data,dict):
                raise ValueError
            cookies=SimpleCookie(self.headers.get('Cookie',''))
        except Exception:
            return self.send(400)
        if not LOCK.acquire(False):
            return self.send(409)
        try:
            cfg=state()
            if data.get('action')=='pair' and cfg.get('pin'):
                if not secrets.compare_digest(cfg['pin'],digest(str(data.get('value')))):
                    cfg['tries']+=1
                    save(cfg if cfg['tries']<5 else {})
                    return self.send(401)
                token=secrets.token_urlsafe(32)
                save(dict(id=cfg['id'],key=digest(token),expires=time.time()+2592000))
                return self.send(200,dict(message='Connected'),cookie=token)
            if not cfg.get('key') or 'jarvis_phone' not in cookies or not secrets.compare_digest(
                cfg['key'],digest(cookies['jarvis_phone'].value)):
                return self.send(401)
            try:
                report=self.server.execute(data)
            except ValueError:
                return self.send(400)
            except Exception:
                return self.send(503)
            if cfg!=state():
                return self.send(401)
            return self.send(200,report)
        finally:
            LOCK.release()

def worker(halt,allowed,ypt_allowed):
    next_check=0
    while not halt.wait(.6):
        if not state():
            continue
        try:
            with http.server.ThreadingHTTPServer(('127.0.0.1',PORT),Handler) as server:
                server.execute=lambda data:action(data,allowed,ypt_allowed)
                server.timeout=.6
                while not halt.is_set() and state():
                    server.handle_request()
                    if time.monotonic()>=next_check:
                        next_check=time.monotonic()+15
                        threading.Thread(target=reconnect,daemon=True).start()
        except OSError:
            halt.wait(4)

def reconnect():
    try:
        identifier=state()['id']
        for dev,identity in attached():
            if identity==identifier and state().get('id')==identity:
                tunnel(dev)
                return
    except Exception:
        pass

def start(halt,allowed,ypt_allowed):
    threading.Thread(target=worker,args=(halt,allowed,ypt_allowed),name='jarvis-phone',daemon=True).start()

if __name__=='__main__':
    try:
        pair(sys.argv[1:]==['forget'])
    except ValueError as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit('Could not connect. Check ADB, unlock your Android device and retry.')

