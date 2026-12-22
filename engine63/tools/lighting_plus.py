"""Local effects for the single Wipro RGB + CCT batten. No image or audio storage."""
from __future__ import annotations
import asyncio
import colorsys
import datetime as dt
import json
import math
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from .. import config
from . import lighting as light
from . import scene_sync, true_colour
ANIME=('anime','auto anime')
WRITE_PERIOD=.100
SCREEN=('screen',*ANIME)
def anime_frame(previous=None,analysis=None,camera=None):
    try:
        return scene_sync.sample(previous,analysis,camera)
    except Exception:
        raise Unavailable('Cannot capture the primary screen. Check screen access and private windows.') from None



class Unavailable(Exception):
    pass


def clamp(x, lo=0, hi=100):
    return max(lo, min(hi, round(x)))


def white(brightness, cool_pct):
    # Second value is the cool-white percentage, 0 = warmest.
    return ('white', clamp(brightness, 1), clamp(cool_pct))


def colour(hue, saturation, brightness):
    return ('colour', clamp(hue,0,360),clamp(saturation,0,1000),clamp(brightness,10,1000))


def validate(frame):
    if not isinstance(frame,(tuple,list)) or not frame:
        raise Unavailable('Invalid light scene.')
    limits={'white':[(1,100),(0,100)], 'colour':[(0,360),(0,1000),(10,1000)], 'off':[]}.get(frame[0])
    if limits is None or len(frame)!=len(limits)+1 or any(
            type(n)!=int or not a<=n<=b for n,(a,b) in zip(frame[1:],limits)):
        raise Unavailable('Invalid light scene.')
    return tuple(frame)


class Batten:
    def __init__(self):
        dev=light.load_study_light_config()
        if not light._is_configured(dev)[0] or (dev.get('backend') or 'tuya_local').lower()!='tuya_local':
            raise Unavailable('Check the local study light configuration.')
        self.dp={**light.DEFAULT_DP_MAP, **(dev.get('dp_map') or {})}
        self.scale=int(dev.get('brightness_scale') or 1000)
        self.temp=int(dev.get('color_temp_scale') or 1000)
        self.caps=dev.get('capabilities') or {}
        self.io=light.TuyaLocalTransport(dev,timeout=1.5)

        self.link=None

    def connect_stream(self):
        if self.io.version not in ('3.4','3.5') or self.link is not None:
            return
        try:
            tuya=self.io._import_tinytuya()
            d=tuya.Device(self.io.device_id,self.io.ip,self.io.local_key,
                          version=float(self.io.version))
            self.link=d
            d.set_socketTimeout(.8)
            d.set_socketRetryLimit(1)
            d.set_socketPersistent(True)
            if hasattr(d,'set_sendRetryLimit'):
                d.set_sendRetryLimit(0)
            if hasattr(d,'set_sendWait'):
                d.set_sendWait(0)
        except Exception:
            self.close_stream()

    def close_stream(self):
        d,self.link=self.link,None
        if d is not None:
            try:
                d.close()
            except Exception:
                pass

    def read(self):
        if self.link is not None:
            try:
                return self.decode(self.link.status()['dps'])
            except Unavailable:
                raise
            except Exception:
                # Read-only retry through the verified transport, never replay a write.
                self.close_stream()
        r=self.io.read_dps()
        if not r.ok:
            raise Unavailable('Light unavailable. Check power and Wi-Fi.')
        return self.decode(r.state)

    def decode(self,state):
        try:
            get=lambda key:state[str(self.dp[key])]
            if get('switch') is False:
                return ('off',)
            if get('switch') is not True:
                raise ValueError
            kind=get('work_mode')
            if kind=='white':
                return white(100*get('brightness')/self.scale,100*get('color_temp')/self.temp)
            if kind=='colour':
                value=get('colour_data')
                if re.fullmatch('[0-9a-fA-F]{12}',value):
                    return colour(*(int(value[i:i+4],16) for i in (0,4,8)))
        except (ValueError,TypeError,KeyError,ZeroDivisionError):
            pass
        raise Unavailable('Switch the batten to white or a solid colour first.')

    def read_sync(self):
        # This effect requires a local persistent connection and the observed
        # Wipro type B layout. Do not guess a colour format from the Tuya version.
        self.connect_stream()
        try:
            state=self.link.status()['dps']
        except Exception:
            self.close_stream()
            raise Unavailable('Local light status unavailable.') from None
        try:
            get=lambda key:state[str(self.dp[key])]
            value=get('colour_data')
            if not (self.caps.get('rgb') and re.fullmatch('[0-9a-fA-F]{12}',value)
                    and all(int(value[i:i+4],16)<=m for i,m in ((0,360),(4,1000),(8,1000)))
                    and type(get('brightness')) is int and 0<=get('brightness')<=self.scale
                    and type(get('color_temp')) is int and 0<=get('color_temp')<=self.temp):
                raise ValueError
        except (KeyError,TypeError,ValueError):
            raise Unavailable('Unsupported colour format. Check the Wipro HSV16 profile.') from None
        return self.decode(state)

    def encode(self,frame):
        frame=validate(frame)
        fields={'switch':frame[0]!='off'}
        if frame[0]=='white':
            if not self.caps.get('brightness',True) or not self.caps.get('color_temp',True):
                raise Unavailable('This mode needs adjustable white lighting.')
            fields.update(work_mode='white',brightness=round(frame[1]*self.scale/100),
                          color_temp=round(frame[2]*self.temp/100))
        if frame[0]=='colour':
            if not self.caps.get('rgb'):
                raise Unavailable('RGB is disabled for this light.')
            fields.update(work_mode='colour',colour_data=light._encode_tuya_hsv(*frame[1:]))
        return {str(self.dp[k]):v for k,v in fields.items()}

    def write(self,frame):
        values=self.encode(frame)
        if self.link is not None:
            try:
                reply=self.link.set_multiple_values(values)
                # An empty acknowledgement does not confirm a change.
                if not (isinstance(reply,dict) and isinstance(reply.get('dps'),dict)
                        and self.io._dps_match(values,reply['dps'])):
                    # The DS22000 can report the previous white level while
                    # transitioning. Poll status only, never replay this command.
                    for delay in (0,.08,.18):
                        if delay:
                            time.sleep(delay)
                        try:
                            if self.read_sync()==frame:
                                break
                        except Unavailable:
                            self.close_stream()
                    else:
                        raise Unavailable('Light change unverified. Sync paused.')
                return
            except Exception:
                self.close_stream()
                raise Unavailable('Batten did not confirm the colour. Check Wi-Fi.') from None
        result=self.io.send_dps(values)
        if not result.ok or not result.confirmed:
            raise Unavailable('Light change unverified. Check the batten.')


def night_frame():
    preset=light.LIGHT_PRESETS["night"]
    return white(1,preset["color_temp"])


def adaptive(now):
    h=now.hour+now.minute/60
    anchors=[(0,55,15),(5,60,25),(8,100,100),(16,100,100),(19,88,68),(22,70,35),(24,55,15)]
    for (a,b,c),(x,y,z) in zip(anchors,anchors[1:]):
        if a<=h<x:
            t=(h-a)/(x-a)
            return white(b+(y-b)*t,c+(z-c)*t)


def screen_colour(image):
    return scene_sync.screen_palette(image)


def smooth(prev, target):
    if not prev or prev[0]!='colour':
        return target
    _,h,s,b=prev
    delta=(target[1]-h+180)%360-180
    return colour((h+max(-35,min(35,delta*.55)))%360,s+.45*(target[2]-s),
                  b+max(-90,min(90,target[3]-b)))


def capture():
    try:
        from PIL import ImageGrab
        import ctypes
        if not ctypes.windll.user32.GetForegroundWindow():
            raise RuntimeError
        with ImageGrab.grab(all_screens=False) as im:
            return screen_colour(im) or ('off',)
    except Exception:
        raise Unavailable('Screen unavailable. Unlock the PC and check screen access.') from None


def peak():
    # Endpoint meter only. Each calling thread uses its own COM apartment.
    try:
        import pythoncom
        pythoncom.CoInitialize()
        try:
            from pycaw.pycaw import AudioUtilities
            try:
                from pycaw.pycaw import IAudioMeterInformation
            except ImportError:
                from pycaw.api.endpointvolume import IAudioMeterInformation
            speaker=AudioUtilities.GetSpeakers()
            endpoint=getattr(speaker,'_dev',speaker)
            interface=endpoint.Activate(IAudioMeterInformation._iid_,0,None)
            meter=interface.QueryInterface(IAudioMeterInformation)
            v=0
            for _ in range(5):
                v=max(v,float(meter.GetPeakValue()))
                time.sleep(.025)
            del meter,interface,endpoint,speaker
            return min(1,max(0,v))
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        raise Unavailable('Windows playback meter unavailable. Try regular music sync.') from None


async def playing_video():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    from winrt.windows.media import MediaPlaybackType
    manager=await Manager.request_async()
    for session in manager.get_sessions():
        info=session.get_playback_info()
        if getattr(info.playback_status,'value',info.playback_status)!=4:
            continue
        kind=getattr(info,'playback_type',None)
        if kind is None:
            props=await session.try_get_media_properties_async()
            kind=getattr(props,'playback_type',None)
        if kind==MediaPlaybackType.VIDEO or getattr(kind,'value',kind)==getattr(MediaPlaybackType.VIDEO,'value',MediaPlaybackType.VIDEO):
            return True
    return False


def video():
    try:
        return asyncio.run(asyncio.wait_for(playing_video(),2))
    except Exception:
        raise Unavailable('Windows video detection unavailable. Say cinema mode.') from None


@dataclass
class Effect:
    name:str
    original:tuple
    last:tuple
    start:float
    duration:float=0
    due:float=0
    level:float=0
    latest:tuple|None=None
    pending:tuple|None=None
    failures:int=0
    retry_at:float=0
    video_missing:float|None=None
    previous_output:tuple|None=None
    last_report:float=0
    status:str=''
    read_ms:float|None=None
    write_ms:float|None=None
    dps:dict|None=None
    last_poll:float=0
    next_write:float=0
    samples:int=0
    rate_time:float=0
    skipped:int=0
    consumed:float=0
    requested:tuple|None=None
    rate_samples:int=0
    rate_writes:int=0
    capture_hz:float|None=None
    write_hz:float|None=None
    writes:int=0
    last_check_ms:int=0
    analysis:object=None


class LightingPlus:
    def __init__(self, hardware=Batten):
        self._hardware=hardware
        self._stream=None
        self.routine_frame=None
        self.routine_original=None
        self.camera=scene_sync.Capture()
        self._signal=threading.Event()
        self._sample_wake=threading.Event()
        self._fast_running=False
        self.lock=threading.RLock()
        self.active=None
        self.ready=False
        self.permission=lambda what:False
        self.path=None
        self.prefs={}
        self.study=None
        self.warning=None
        self.note=''
        self.next_data=self.next_video=self.next_sun=0
        self.was_video=False
        self.low=False
        self.held_until=0

    def configure(self,permission):
        self.path=config.DATA/'lighting_plus_633.json'
        if self.path.exists():
            raw=json.loads(self.path.read_text(encoding='utf-8-sig'))
            if not isinstance(raw,dict):
                raise ValueError
            self.prefs=raw
        self.permission=permission
        self.ready=True

    def save(self,**updates):
        data={**self.prefs,**updates}
        self.path.parent.mkdir(exist_ok=True,parents=True)
        tmp=self.path.with_name(uuid.uuid4().hex+'.tmp')
        try:
            tmp.write_text(json.dumps(data,indent=2),encoding='utf-8')
            os.replace(tmp,self.path)
            self.prefs=data
        finally:
            tmp.unlink(missing_ok=True)

    def allowed(self,what='light'):
        try:
            return bool(self.ready and self.permission(what))
        except Exception:
            return False

    def hardware(self):
        return self._stream if self._stream is not None else self._hardware()

    def release_stream(self):
        stream,self._stream=self._stream,None
        if isinstance(stream,Batten):
            stream.close_stream()

    def clear(self):
        self.routine_frame=self.routine_original=None
        self.release_stream()
        self.active=None
        self._signal.set()
        self._sample_wake.set()
        self.study=None
        self.warning=None
        self.note=''
        self.held_until=time.monotonic()+20

    def own(self,io):
        current=io.read()
        if self.active and self.active.last!=current:
            self.clear()
            raise Unavailable('Manual light change kept.')
        return current

    def stop(self):
        job=self.active
        self.clear()
        if not job:
            return 'Effects stopped.'
        io=self.hardware()
        if io.read()!=job.last:
            return 'Manual light change kept.'
        io.write(job.original)
        return 'Previous lighting restored.'

    def fixed(self,io,frame):
        self.clear()
        io.write(frame)
        return 'Light updated.'

    def sync_info(self):
        job=self.active
        if not job or job.name not in ANIME:
            return 'Sync off.'
        a=job.analysis
        ms=f' / {job.last_check_ms} ms to confirmation' if job.writes else ''
        return f'True Colour / {a.profile.title()} / {a.backend} / {job.status}{ms}'

    def audio_loop(self,halt):
        while not halt.wait(.04):
            job=self.active
            if not (job and job.name in ANIME and self.prefs.get('beat') and self.allowed('screen')):
                halt.wait(.25)
                continue
            try:
                strength=peak()
                if self.active is job and self.prefs.get('beat'):
                    job.analysis.sound=.45*job.analysis.sound+.55*math.sqrt(strength)
            except Exception:
                job.analysis.sound=0
                halt.wait(2)

    def begin(self,name,now,span=0,progress=0,automatic=False,profile=None):
        analysis=scene_sync.Analysis(profile or self.prefs.get('profile','anime')) if name in ANIME else None
        io=self.hardware()
        base=io.read()
        if automatic and base[0]=='off' and name!='sunrise':
            return False
        if automatic and name in ('auto anime','auto cinema','goal','battery','study cue') and base in (night_frame(),white(15,0)):
            return False
        if (name in ('study cue','goal','battery') or (name=='sleep' and span)) and base[0]=='off':
            return False
        if name in SCREEN and not self.allowed('screen'):
            raise Unavailable('Screen access is off.')
        if name in SCREEN:
            if analysis:
                analysis.settings=true_colour.settings(config.DATA,analysis.settings)
            sampled_at=time.monotonic()
            frame=anime_frame(None,analysis) if name in ANIME else capture()
            if frame is None:
                raise Unavailable('Show a visible picture before screen sync.')
        elif name=='audio':
            v=peak()
            frame=colour(220,770,min(self.prefs.get("studio_audio",{}).get("limit",72)*10,220+340*math.sqrt(v)))
        elif name=='sleep' and not span:
            frame=night_frame()
        elif name=='sleep':
            b=base[1] if base[0]=='white' else base[3]/10
            frame=white(min(40,b),0)
        elif name=='sunrise':
            frame=white(10+90*progress,85*progress)
        elif name in ('cinema','auto cinema'):
            frame=white(10,8)
        elif name=='study cue':
            frame=white(80,45)
        else:
            frame=colour(125 if name=='goal' else 35,800,410)
        original=self.active.original if self.active and self.active.last==base else base
        if not self.allowed('screen' if name in SCREEN else 'light'):
            raise Unavailable('Lighting is suspended.')
        if name not in ('study cue','goal','battery'):
            self.clear()
        job=Effect(name,original,base,now-progress*span,span,now+1.5)
        try:
            if name in ANIME:
                self._stream=io
                job.analysis=analysis
                # Check ownership again after opening capture and the stream.
                if self._sync_read(job,io)!=base:
                    raise Unavailable('Manual light change kept.')
                if not self.allowed('screen'):
                    raise Unavailable('Screen access is off.')
                if time.monotonic()-sampled_at>.35:
                    # Starting a socket or initialising capture can span a scene cut.
                    job.status='Waiting for a fresh frame'
                elif base!=frame:
                    self._sync_write(job,io,frame)
                else:
                    job.status='Already matched'
            else:
                io.write(frame)
                job.last=frame
        except Exception:
            self.release_stream()
            raise
        if name=='sleep':
            job.level=frame[1]
        if name in ANIME:
            job.due=time.monotonic()
            job.last_poll=job.due
            self._report(job,job.due,analysis.metrics())
        self.active=job
        self._signal.set()
        self._sample_wake.set()
        return True

    def routine(self,preset,normal,*,restoring=False):
        """Serialize verified study and break changes with the effect writer."""
        with self.lock:
            if not self.allowed():
                return False,'Lighting access is suspended.'
            if self.active and self.active.name=='sleep':
                return False,'Sleep lighting is active.'
            previous=self.routine_frame
            io=None
            if restoring and previous!=white(15,0):
                return False,'Manual lighting kept.'
            try:
                io=self.hardware()
                if isinstance(io,Batten):
                    io.connect_stream()
                current=io.read()
                if previous==white(15,0) and preset=='night' and current!=previous:
                    self.clear()
                    return False,'Manual lighting kept.'
                if restoring and current!=previous:
                    self.clear()
                    return False,'Manual lighting kept.'
                original=self.routine_original if current==previous else None
                if self.active and current==self.active.last:
                    original=self.active.original
                original=original or current
                pending=self.warning
                if io is self._stream:
                    self._stream=None
                self.clear()
                self.warning=pending
                target=white(100,100) if preset=='study' else white(15,0)
                # Fade a white lamp down over three verified steps. Recheck
                # ownership between steps, including changes from Smart Life.
                levels=[target]
                if preset=='night' and current[0]=='white' and current[1]>25:
                    levels=[white(current[1]+(15-current[1])*t,current[2]*(1-t))
                            for t in (.35,.7,1.)]
                for frame in levels:
                    if not self.allowed() or io.read()!=current:
                        return False,'Lighting changed externally or access was suspended.'
                    if frame!=current:
                        io.write(frame)
                        if isinstance(io,Batten):
                            time.sleep(.10)
                        if io.read()!=frame:
                            return False,'Light change unverified.'
                    current=frame
                    if frame!=target and not isinstance(io,Batten):
                        time.sleep(.10)
                self.routine_original,self.routine_frame=original,target
                return True,f'The {preset} lighting preset has been applied (verified).'
            except (Unavailable,OSError):
                return False,'Light unavailable or change unverified.'
            finally:
                if isinstance(io,Batten) and io is not self._stream:
                    io.close_stream()

    def timer(self,token,seconds):
        with self.lock:
            if seconds>300:
                self.warning=(token,time.monotonic()+seconds-300)

    def update(self,now):
        job=self.active
        if not job or now<job.due:
            return
        if job.name=='sleep' and not job.duration:
            # The lamp holds this level. Never rewrite the preset over a manual change.
            job.due=now+30
            try:
                external=self.hardware().read()
            except Unavailable:
                return
            if external!=job.last:
                self.clear()
            return
        age=now-job.start
        if job.name in ('screen','audio') and age>=7200:
            self.stop()
            return
        if job.name in ('study cue','goal','battery'):
            if age>=job.duration:
                self.stop_alert()
            return
        if job.name in ('auto cinema','cinema'):
            job.due=now+10
            return
        if job.name in SCREEN:
            if not self.allowed('screen'):
                self.stop()
                return
            if job.name=='auto anime' and not scene_sync.fullscreen():
                # Hold the lamp through brief overlays. The media poll owns exit.
                job.due=now+.25
                return
            if job.name in ANIME:
                self._update_anime(job,now)
                return
            frame=capture()
            target=scene_sync.transition(job.last,frame) if frame else None
            if frame is None:
                job.due=now+2
                return
        elif job.name=='audio':
            v=math.sqrt(peak())
            profile=self.prefs.get("studio_audio",{})
            mode=profile.get("mode","Cycle")
            stamp,bands=getattr(self,"studio_bands",(0,[]))
            hue=(210+age*12+100*v)%360
            if bands and time.monotonic()-stamp<.35:
                if mode=="Bass":
                    v=max(bands[:9])
                elif mode=="Spectrum" and max(bands)>.01:
                    hue=11*bands.index(max(bands))
                elif mode=="Beat":
                    v=max(0,max(bands[:12])-sum(bands)/32)
            if mode=="Ambient":
                hue=226+25*math.sin(age*.22)
                v*=.4
            strength=min(1,v*profile.get("sensitivity",50)/50)
            cap=profile.get("limit",72)*10
            level=min(cap,180+540*strength)
            if job.last[0]=="colour":
                step=110-profile.get("smooth",60)
                level=min(cap,max(job.last[3]-step,min(job.last[3]+step,level)))
            target=smooth(job.last,colour(hue,810,level))
            target=(*target[:3],min(cap,target[3]))
        else:
            portion=min(1,age/job.duration)
            if job.name=='sleep':
                target=white(job.level*(1-portion),0) if portion<1 else ('off',)
            else:
                target=white(10+90*portion,85*portion)
        if target!=job.last:
            io=self.hardware()
            self.own(io)
            if not self.allowed('screen' if job.name in SCREEN else 'light'):
                self.clear()
                return
            io.write(target)
            job.last=target
        if job.duration and age>=job.duration:
            self.active=None
        job.due=now+(max(1.5,job.duration/90) if job.duration else 1.5)

    def stop_alert(self):
        job=self.active
        self.active=None
        io=self.hardware()
        if io.read()==job.last:
            io.write(job.original)
        else:
            self.clear()

    def alert(self,name,now):
        if self.active or not self.prefs.get('alerts',True):
            return
        io=self.hardware()
        state=io.read()
        if state[0]=='off' or (self.study and state!=self.study[0]):
            return
        return self.begin(name,now,5,automatic=True)

    def sunrise(self,now,wall):
        stamp=self.prefs.get('sun')
        if not stamp:
            return
        wake=dt.datetime.fromisoformat(stamp)
        left=(wake-wall).total_seconds()
        if left>900:
            return
        nxt=wake+dt.timedelta(days=1)
        while nxt<=wall:
            nxt+=dt.timedelta(days=1)
        if left>=-60 and (not self.active or (self.active.name=='sleep' and not self.active.duration)):
            self.next_sun=now+60
            self.begin('sunrise',now,900,min(1,1-left/900),True)
        self.save(sun=nxt.isoformat() if self.prefs.get('daily') else None)

    def tick(self,now,wall,snapshot):
        if not self.allowed():
            if self.active or self.warning or self.study:
                self.clear()
            return
        busy=snapshot['break_active'] or snapshot['session_active']
        if self.warning:
            token,due=self.warning
            if token!=snapshot['session_token']:
                self.warning=None
            elif now>=due:
                self.warning=None
                if now<due+30 and not snapshot['break_active']:
                    self.note='Five minutes remain in the study session.'
        if self.study and not snapshot['session_active']:
            self.study=None
        if self.study and not self.active and now>=self.study[1] and not snapshot['break_active']:
            io=self.hardware()
            current=io.read()
            if current==self.study[0]:
                value=adaptive(wall)
                if value!=current:
                    io.write(value)
                self.study=(value,now+300)
            else:
                self.study=None
        playing=bool(self.prefs.get("auto_music651") and getattr(self,"apple_playing651",False))
        owned=getattr(self,"auto_audio651",None)
        if owned is not None and (not playing or owned is not self.active):
            self.auto_audio651=None
            if self.active is owned:
                self.stop()
        if playing and not getattr(self,"last_play651",False) and not busy and not self.active and now>=self.held_until:
            self.last_play651=True
            self.begin("audio",now,automatic=True)
            self.auto_audio651=self.active
        self.last_play651=playing
        if now>=self.next_sun:
            self.next_sun=now+4
            key=wall.strftime("%H:%M")
            rule=self.prefs.get("rules651",{}).get(key)
            stamp=wall.strftime("%Y%m%d%H%M")
            if rule and self.prefs.get("fired651")!=stamp:
                self.save(fired651=stamp)
                if not busy and not self.active and now>=self.held_until:
                    presets={"Sunset":colour(16,870,450),"Reading":white(70,48),"Relax":white(25,10),
                             "Study":white(100,100),"Off":("off",)}
                    if rule=="Sleep":
                        self.begin("sleep",now)
                    elif rule in presets:
                        self.fixed(self.hardware(),presets[rule])
            if not busy:
                self.sunrise(now,wall)
        if not (self._fast_running and getattr(self.active,'name','') in ANIME):
            self.update(now)
        if now>=self.next_data and self.prefs.get('alerts',True):
            self.next_data=now+60
            try:
                self.check_alerts(now,wall,snapshot)
            except Exception:
                self.note='Light alert unavailable.' 

    def check_alerts(self,now,wall,snapshot):
        quiet=snapshot['session_active'] or snapshot['break_active'] or self.active or now<self.held_until
        try:
            import psutil
            b=psutil.sensors_battery()
        except Exception:
            b=None
        battery=False
        if b:
            if b.power_plugged or b.percent>25:
                self.low=False
            elif b.percent<=20 and not self.low and not quiet:
                battery=True
        from . import study
        data=study.snapshot()
        goal=data.get('daily_goal_minutes',0)
        day=wall.date().isoformat()
        reached=goal>0 and data['today_minutes']>=goal
        if reached and self.prefs.get('celebrated')!=day and not quiet:
            if self.alert('goal',now):
                self.save(celebrated=day)
            else:
                self.held_until=now+600
        elif battery:
            if self.alert('battery',now):
                self.low=True
            else:
                self.held_until=now+600

    def cinema_tick(self,now,playing,busy):
        anime=self.prefs.get('auto_anime')
        if not (self.prefs.get('auto') or anime) or not self.allowed():
            return
        if anime and (not self.allowed('screen') or not scene_sync.fullscreen()):
            playing=False
        if anime and busy and self.active and self.active.name=='auto anime':
            self.stop()
            return
        if anime and playing and not busy and not self.active and not self.was_video and now<self.held_until:
            return
        if playing and not self.was_video and not busy and not self.active and now>=self.held_until:
            self.was_video=True
            try:
                self.begin('auto anime' if anime else 'auto cinema',now,automatic=True)
            except Unavailable as exc:
                if anime and str(exc).startswith('Show a visible'):
                    self.was_video=False
                    self.note='Waiting for visible video.'
                    return
                raise
        if self.active and self.active.name=='auto anime':
            job=self.active
            if playing:
                job.video_missing=None
            elif self.allowed('screen'):
                if job.video_missing is None:
                    job.video_missing=now
                if now-job.video_missing<5:
                    return
        if not playing and self.active and self.active.name in ('auto cinema','auto anime'):
            self.stop()
            self.held_until=0
        self.was_video=playing

    def sample_loop(self,halt):
        # A blocked socket must never stop capture. A single reference to a
        # timestamped result is the whole mailbox, never a queue of light commands.
        previous=None
        try:
            while not halt.is_set():
                self._sample_wake.clear()
                job=self.active
                if not job or job.name not in ANIME:
                    previous=None
                    self.camera.close()
                    self._sample_wake.wait(.5)
                    continue
                if previous is not job:
                    previous=job
                    last=None
                    stable=0
                    refresh=0
                start=time.monotonic()
                a=job.analysis
                if start>=refresh:
                    a.settings=true_colour.settings(config.DATA,a.settings)
                    refresh=start+1
                a.gpu=bool(self.prefs.get('gpu'))
                try:
                    if not self.allowed('screen'):
                        raise Unavailable('Screen access is off.')
                    if job.name=='auto anime' and not scene_sync.fullscreen():
                        job.latest=None
                        self._sample_wake.wait(.15)
                        continue
                    frame=anime_frame(job.last,a,self.camera)
                    metrics=a.metrics()
                except Exception:
                    frame,metrics=None,{}
                    self.camera.close()
                if self.active is not job:
                    continue
                if job.latest and job.latest[0]>job.consumed:
                    job.skipped+=1
                job.latest=(start,frame,metrics)
                if frame is not None:
                    job.samples+=1
                self._signal.set()
                stable=stable+1 if last==frame else 0
                last=frame
                rate=a.settings['fps']
                if stable>=max(8,rate) and a.profile!='gaming':
                    rate=min(rate,12 if a.profile!='cinema' else 6)
                delay=1/rate if frame else .45
                self._sample_wake.wait(max(.002,start+delay-time.monotonic()))
        finally:
            self.camera.close()

    def _report(self,job,now,metrics):
        if now-job.last_report<.45:
            return
        job.last_report=now
        if now-job.rate_time>=1:
            if job.rate_time:
                elapsed=now-job.rate_time
                job.capture_hz=round((job.samples-job.rate_samples)/elapsed,1)
                job.write_hz=round((job.writes-job.rate_writes)/elapsed,1)
            job.rate_time,job.rate_samples,job.rate_writes=now,job.samples,job.writes
        true_colour.publish(config.DATA,dict(metrics,status=job.status,dps=job.dps,
                            read_ms=job.read_ms,write_ms=job.write_ms,
                            capture_hz=job.capture_hz,write_hz=job.write_hz,
                            output_pct=(job.last[3]/10 if job.last[0]=='colour' else
                                        job.last[1] if job.last[0]=='white' else 0),
                            retries=job.failures))

    def _sync_read(self,job,io):
        t=time.monotonic()
        try:
            return io.read_sync() if isinstance(io,Batten) else io.read()
        finally:
            job.read_ms=round(1000*(time.monotonic()-t),3)

    def _sync_write(self,job,io,target):
        # If the reply is lost, reconcile with a status read on the next
        # connection before considering a fresh target. Do not replay this write.
        job.requested=target
        job.pending=target
        job.dps=io.encode(target) if isinstance(io,Batten) else None
        t=time.monotonic()
        job.next_write=t+max(WRITE_PERIOD,min(.5,1.2*(job.write_ms or 0)/1000))
        try:
            io.write(target)
        finally:
            job.write_ms=round(1000*(time.monotonic()-t),3)
        job.last_check_ms=round((job.read_ms or 0)+job.write_ms)
        job.writes+=1
        job.previous_output=job.last
        job.last=target
        job.pending=None
        job.status='Device confirmed'

    @staticmethod
    def _latest(job):
        packet=job.latest
        if packet:
            job.consumed=packet[0]
        if not packet or time.monotonic()-packet[0]>.35:
            return None
        if packet[1] is not None:
            return scene_sync.transition(job.last,packet[1],job.analysis)

    def _update_anime(self,job,now):
        job.due=now+.25
        target=self._latest(job)
        if target is None:
            job.status='Waiting for a fresh, accessible frame'
            self._report(job,now,{})
            return
        try:
            if now<job.retry_at:
                return
            if not job.failures and target==job.last and now-job.last_poll<3:
                if job.status.startswith('Waiting'):
                    job.status='Matched on last check'
                return
            if now<job.next_write:
                job.due=job.next_write
                return
            io=self.hardware()
            current=self._sync_read(job,io)
            job.last_poll=time.monotonic()
            # Some devices briefly echo the previous value after an ACK.
            # Confirm it once before relinquishing control. No intervening write.
            if (current!=job.last and current==job.previous_output
                    and now<job.next_write+.3 and job.pending is None):
                current=self._sync_read(job,io)
            if current!=job.last and current!=job.pending:
                self.clear()
                self.note='Manual light change kept.'
                return
            job.last=current
            job.pending=None
            if not self.allowed('screen'):
                self.clear()
                return
            # A status round trip can span multiple cuts. Only send the newest sample.
            target=self._latest(job)
            if target is not None and target!=job.last:
                self._sync_write(job,io,target)
            else:
                job.status='Matched on readback' if target else 'Waiting for a fresh frame'
            job.retry_at=job.failures=0
        except (Unavailable,OSError):
            if isinstance(self._stream,Batten):
                self._stream.close_stream()
            job.failures+=1
            delay=min(8.,.25*2**min(5,job.failures-1))
            job.retry_at=time.monotonic()+delay
            job.status=f'Unconfirmed. Retry {job.failures} in {delay:g} s'
        finally:
            if self.active is job:
                packet=job.latest
                self._report(job,time.monotonic(),packet[2] if packet else {})

    def anime_loop(self,halt):
        self._fast_running=True
        sampler=threading.Thread(target=self.sample_loop,args=(halt,),name='jarvis-sampler',daemon=True)
        sampler.start()
        try:
            while not halt.is_set():
                self._signal.clear()
                delay=.5
                with self.lock:
                    job=self.active
                    if job and job.name in ANIME:
                        try:
                            if not self.allowed() or not self.allowed('screen'):
                                self.clear()
                            elif job.latest is not None:
                                job.due=0
                                self.update(time.monotonic())
                        except Exception as exc:
                            if self.active is job:
                                self.clear()
                            self.note=str(exc) if isinstance(exc,Unavailable) else 'Anime sync unavailable.'
                        if self.active is job:
                            delay=max(.005,min(.25,job.due-time.monotonic())) if job.latest else .25
                self._signal.wait(delay)
        finally:
            self._sample_wake.set()
            sampler.join(timeout=1)
            with self.lock:
                self._fast_running=False
                self.release_stream()

    def run(self,halt):
        while not halt.wait(.5):
            job=None
            try:
                now=time.monotonic()
                # Read the routine before taking the light lock. Break callbacks take them in this order.
                snap=light.STUDY_ROUTINE.snapshot()
                with self.lock:
                    job=self.active
                    self.tick(now,dt.datetime.now(),snap)
                if (self.prefs.get('auto') or self.prefs.get('auto_anime')) and self.allowed() and now>=self.next_video and (not self.active or self.active.name in ('auto cinema','auto anime')):
                    self.next_video=now+(1 if self.prefs.get('auto_anime') else 6)
                    try:
                        playing=video()
                    except Exception:
                        if not (job and job.name=='auto anime'):
                            raise
                        playing=False
                    with self.lock:
                        self.cinema_tick(now,playing,snap['break_active'] or snap['session_active'])
            except Exception as exc:
                with self.lock:
                    issue=str(exc) if isinstance(exc,Unavailable) else 'Light automation unavailable.'
                    if self.active and self.active is job and self.active.name in ('audio','screen','sleep','sunrise','goal','battery','study cue'):
                        try:
                            if self.allowed():
                                self.stop()
                        except Exception:
                            pass
                        self.clear()
                    self.note=issue
                    self.next_data=time.monotonic()+60
                    if self.study:
                        self.study=None

    def command(self,raw):
        try:
            q=light._clean_routine_text(raw)
        except Exception:
            return None
        q={'anime sync shuru karo':'start anime sync','anime sync band karo':'stop anime sync',
           'एनीमे सिंक शुरू करो':'start anime sync','एनीमे सिंक बंद करो':'stop anime sync'}.get(q,q)
        if not q or light._ROOM_REJECT_RE.search(q):
            return None
        q=q.replace('a.m.','am').replace('p.m.','pm').replace('a.m','am').replace('p.m','pm')
        q=re.sub(r'(?<=\d) (a|p) m\b',r' \1m',q)
        if re.fullmatch(r'(?:stop|exit|end|disable|turn off) (?:(?:anime|dragon ball)(?: mode| sync| lighting)|(?:movie|video) sync)',q) or (q=='stop screen sync' and self.active and self.active.name in ANIME):
            if not self.active or self.active.name not in ANIME:
                return 'Anime sync is off.'
            if not self.allowed():
                self.clear()
                return 'Sync stopped.'
            return self.stop()
        adjustments={
            'make anime sync smoother':('smoothing',10,90),
            'increase anime sync brightness':('brightness',10,100),
            'decrease anime sync saturation':('saturation',-10,150),
        }
        if q in adjustments or q=='reset anime sync settings':
            values=true_colour.settings(config.DATA,true_colour.validate_settings({}))
            if q in adjustments:
                key,step,limit=adjustments[q]
                values[key]=max(0,min(limit,values[key]+step))
                message=f'Anime sync {key} {values[key]} percent.'
            else:
                values=true_colour.validate_settings({'black':values['black']})
                message='Anime sync defaults restored.'
            true_colour.save_settings(config.DATA,values)
            return message
        if q in ('deep focus','reading mode','relax mode','good morning lighting'):
            if not self.allowed():
                return 'Lighting access is suspended.'
            if q=='good morning lighting':
                self.begin('sunrise',time.monotonic(),900)
                return 'Sunrise started.'
            level,temp={'deep focus':(100,100),'reading mode':(70,48),'relax mode':(25,10)}[q]
            return self.fixed(self.hardware(),white(level,temp))
        if q=='restore previous lighting':
            if not self.allowed():
                return 'Lighting access is suspended.'
            if self.active:
                return self.stop()
            if self.routine_frame is None:
                return 'No previous lighting to restore.'
            io=self.hardware()
            if io.read()!=self.routine_frame:
                self.clear()
                return 'Manual lighting kept.'
            original=self.routine_original
            self.clear()
            io.write(original)
            return 'Previous lighting restored.'
        if q in ('stop gaming sync','stop cinematic sync','stop cinema sync','stop visual sync'):
            return self.command('stop anime sync')
        if q in ('anime sync stats','anime sync latency','anime sync status','sync stats','gaming sync stats','cinema sync stats'):
            job=self.active
            if not job or job.name not in ANIME:
                return 'Anime sync is off.'
            return self.sync_info()
        if q in ('check lighting plus','test lighting plus','check the batten','check tube light connection','check light connection'):
            if not self.allowed():
                return 'Lighting suspended. Check Jarvis privacy settings.'
            state=self.hardware().read()
            if state[0]=='off':
                return 'Batten connected. Light off.'
            pct=state[1] if state[0]=='white' else round(state[3]/10)
            return f'Batten connected. {state[0].title()}, {pct} percent.'
        if q in ('lighting status','light effects status','lighting plus status','lighting diagnostics'):
            active=self.active.name if self.active else 'none'
            return (f'Effect {active}. Adaptive {"on" if self.prefs.get("adaptive") else "off"}. '
                    f'Auto anime {"on" if self.prefs.get("auto_anime") else "off"}. Auto cinema {"on" if self.prefs.get("auto") else "off"}. '
                    f'Light alerts {"on" if self.prefs.get("alerts",True) else "off"}. '
                    f'Sunrise {str(self.prefs.get("sun") or "off").replace("T"," ")}. '+self.note).strip()
        if q in ('exit sleep mode','disable sleep mode','turn off sleep mode','cancel sleep mode'):
            q='stop sleep mode'
        if q=='stop sleep fade' and self.active and self.active.name=='sleep' and not self.active.duration:
            return 'No fade running. Sleep mode is on.'
        if q in ('stop light effects','stop all light effects','stop lighting effects','stop screen sync','stop laptop music sync','stop advanced music sync','stop pc music sync','stop audio sync','stop cinema mode','exit cinema mode','stop movie mode','stop sleep mode','stop sleep fade','stop sunrise','stop sunrise mode','stop music sync'):
            if q=='stop music sync' and not (self.active and self.active.name=='audio'):
                return None
            if 'light effects' not in q and 'lighting effects' not in q:
                target=('audio' if 'music' in q or 'audio' in q else 'screen' if 'screen' in q
                        else 'sunrise' if 'sunrise' in q else 'sleep' if 'sleep' in q else 'cinema')
                if not self.active or not self.active.name.endswith(target):
                    return 'That effect is already off.'
            if not self.allowed():
                self.clear()
                return 'Effects stopped.'
            return self.stop()
        if q in ('cancel sunrise','cancel sunrise alarm','delete sunrise alarm','turn off sunrise alarm'):
            self.save(sun=None,daily=False)
            if self.active and self.active.name=='sunrise':
                if self.allowed():
                    self.stop()
                else:
                    self.clear()
            return 'Sunrise cancelled.'
        if not self.allowed():
            if re.search(r'\b(anime|dragon ball|movie sync|video sync|screen sync|audio sync|music sync|cinema mode|sleep mode|sleep fade|good night|goodnight|sunrise alarm|adaptive lighting|lighting plus)\b',q):
                return 'Lighting suspended. Check Jarvis privacy settings.'
            return None
        if m:=re.fullmatch(r'(enable|disable|turn on|turn off) (sound reactive sync|sync audio|gpu capture)',q):
            on=m[1] in ('enable','turn on')
            key='gpu' if m[2]=='gpu capture' else 'beat'
            if on and key=='beat':
                peak()
            if on and key=='gpu':
                import importlib.util
                if not importlib.util.find_spec('dxcam'):
                    return 'DXcam unavailable. Using standard capture.'
                self.camera.failed=False
            self.save(**{key:on})
            if key=='beat' and self.active and self.active.analysis:
                self.active.analysis.sound=0
            return m[2].capitalize()+(' on.' if on else ' off.')
        if m:=re.fullmatch(r'(?:start |activate |switch to |enable )?(anime|cinematic|cinema|gaming|game) (?:sync|sync mode|profile)',q):
            profile={'game':'gaming','cinematic':'cinema'}.get(m[1],m[1])
            if not self.allowed('screen'):
                return 'Screen access is off.'
            if self.active and self.active.name in ANIME:
                self.active.analysis.profile=profile
                self._sample_wake.set()
            elif not q.endswith('profile'):
                self.begin('anime',time.monotonic(),profile=profile)
            if self.prefs.get('profile','anime')!=profile:
                self.save(profile=profile)
            return profile.title()+(' profile selected.' if q.endswith('profile') else ' sync on.')
        if re.fullmatch(r'(?:(?:start|enable|activate|turn on|switch to) )?(?:anime (?:sync|mode|lighting)|dragon ball (?:sync|mode)|movie sync|video sync|sync (?:the )?(?:light|lights|tube light) (?:to|with) (?:the |my )?(?:screen|movie|anime|video))',q):
            return self.command('anime sync')
        if m:=re.fullmatch(r'(enable|disable|turn on|turn off) auto (?:anime|video|movie)(?: sync)?',q):
            enabled=m[1] in ('enable','turn on')
            if enabled:
                if not self.allowed('screen'):
                    return 'Screen access is off.'
                try:
                    video()
                except Unavailable:
                    return 'Video detection unavailable. Say start anime sync instead.'
                self.save(auto_anime=True,auto=False)
            else:
                self.save(auto_anime=False)
            if self.active and self.active.name in (('auto cinema',) if enabled else ('auto anime',)):
                self.stop()
            self.was_video=False
            self.next_video=self.held_until=0
            return 'Auto anime sync '+('on.' if enabled else 'off.')
        m=re.fullmatch(r'(enable|disable|turn on|turn off|start|stop) (adaptive (?:study|study mode|lighting|study lighting|mode)|auto(?:matic)? cinema(?: mode)?|light(?:ing)? alerts)',q)
        if m:
            state=m[1] in ('enable','turn on','start')
            feature='adaptive' if m[2].startswith('adaptive') else 'auto' if m[2].startswith('auto') else 'alerts'
            if state and feature=='auto':
                video()
                self.was_video=False
                self.held_until=0
            if state and feature=='auto':
                self.save(auto_anime=False,auto=True)
                if self.active and self.active.name=='auto anime':
                    self.stop()
            else:
                self.save(**{feature:state})
            if not state and feature=='auto' and self.active and self.active.name=='auto cinema':
                self.stop()
            if not state and feature=='adaptive':
                self.study=None
            return m[2].capitalize()+(' on.' if state else ' off.')
        m=re.fullmatch(r'(?:set |schedule )?(?:a |an |my )?(daily )?sunrise(?: alarm| light)? (?:for |at )?(\d{1,2})(?:[: ](\d{2}))?\s*(am|pm)?( daily| every day| tomorrow)?',q)
        if m:
            h=int(m[2])
            minute=int(m[3] or 0)
            if minute>=60 or h>23 or (m[4] and not 1<=h<=12):
                return 'Choose a valid sunrise time.'
            if not m[4] and 1<=h<=12 and not m[2].startswith('0'):
                return 'Say the sunrise time with AM or PM.'
            if m[4]:
                h=h%12+(12 if m[4]=='pm' else 0)
            wall=dt.datetime.now()
            target=wall.replace(hour=h,minute=minute,second=0,microsecond=0)
            if target<=wall or m[5]==' tomorrow':
                target+=dt.timedelta(days=1)
            daily=bool(m[1] or m[5] in (' daily',' every day'))
            self.save(sun=target.isoformat(),daily=daily)
            self.next_sun=0
            return ('Daily' if daily else 'One-time')+' sunrise light set for '+target.strftime('%H:%M')+'.'
        if q.startswith(('set sunrise alarm','set a sunrise alarm','set daily sunrise alarm')):
            return 'Try set sunrise alarm for 6 30 AM.'
        now=time.monotonic()
        if q in ('night mode','start night mode','activate night mode','enable night mode','turn on night mode'):
            return self.fixed(self.hardware(),white(15,0))
        if re.fullmatch(r'(?:(?:turn on|start|activate|enable|switch to|enter|set|change to|change it to) )?(?:(?:the|my) )?(?:sleep mode|sleep lighting|night mode|good night|goodnight)(?: on (?:the )?(?:tube ?light|light))?(?: laga do| kar do)?',q):
            self.begin('sleep',now)
            return 'Sleep mode. Warm white at 1 percent.'
        m=re.fullmatch(r'(?:turn on |start |activate |enable |switch to |enter )?(?:the |my )?(screen sync|screen lighting|advanced music sync|audio sync|laptop music sync|pc music sync|cinema mode|movie mode|sunrise mode|sunrise|sleep mode|sleep fade|good night|goodnight)(?: on (?:the )?(?:tube ?light|light))?(?: (?:for |over |in )?(\d{1,3}) (?:min|minute)s?)?',q)
        if m:
            label=m[1]
            mode=('screen' if label.startswith('screen') else 'audio' if label.endswith('sync')
                  else 'cinema' if label in ('cinema mode','movie mode') else 'sunrise' if label.startswith('sunrise') else 'sleep')
            if m[2] and (mode not in ('sleep','sunrise') or not 1<=int(m[2])<=120):
                return 'Choose a fade of 1 to 120 minutes.'
            duration=int(m[2] or (15 if mode=='sunrise' else 10))*60 if mode in ('sunrise','sleep') else 0
            if not self.begin(mode,now,duration):
                return 'Light already off.'
            return {'audio':'Laptop music sync on.','screen':'Screen sync on.','cinema':'Cinema lighting on.',
                    'sleep':f'Fading out over {duration//60} minutes.','sunrise':'Sunrise started.'}[mode]
        if q in ('adaptive lighting','adaptive study mode','adaptive study lighting','adaptive mode'):
            frame=adaptive(dt.datetime.now())
            self.fixed(self.hardware(),frame)
            return 'Time-based light applied.'
        scenes=dict(self.prefs.get('scenes',{}))
        if q in ('list light scenes','list lighting scenes','show my light scenes','my light scenes'):
            return 'Scenes: '+', '.join(sorted(scenes))+'.' if scenes else 'No saved light scenes.'
        m=re.fullmatch(r'(save|store|load|activate|recall|apply|delete|remove|use) (?:(?:this|it|current lighting|this light) as )?(?:the |my )?(?:light |lighting )?scene (?:called |named )?([a-z0-9][a-z0-9 -]{0,31})',q)
        if m:
            name=m[2]
            if m[1] in ('save','store'):
                if name not in scenes and len(scenes)>=32:
                    return 'Delete a light scene first.'
                scenes[name]=self.hardware().read()
                self.save(scenes=scenes)
                return name.title()+' saved.'
            if name not in scenes:
                return 'Light scene not found.'
            if m[1] in ('delete','remove'):
                del scenes[name]
                self.save(scenes=scenes)
                return name.title()+' removed.'
            self.fixed(self.hardware(),validate(scenes[name]))
            return name.title()+' applied.'
        m=re.fullmatch(r"(?:(?:make |turn |change |set )?(?:(?:the |my )?(?:it|light|tube ?light|lighting) |it.s |its )?(?:a (?:bit|little) |thoda )?)(brighter|dimmer|warmer|cooler|less yellow|too yellow|too bright|too dim|too blue|too dark|too warm|too cool|bright|dim)(?: by (\d{1,3})(?: ?%| percent)?)?(?: kar do| karo)?",q)
        if m and (m[1] not in ('bright','dim') or 'light' in q or 'kar' in q):
            step=int(m[2] or 15)
            if step<1 or step>100:
                return 'Use 1 to 100 percent.'
            io=self.hardware()
            cur=io.read()
            if cur[0]=='off':
                return 'Turn the light on first.'
            if m[1] in ('cooler','too warm','too yellow','less yellow','warmer','too blue','too cool'):
                delta=step if m[1] in ('cooler','too warm','too yellow','less yellow') else -step
                target=white(cur[1],cur[2]+delta) if cur[0]=='white' else white(cur[3]/10,50+delta)
            else:
                delta=step if m[1] in ('brighter','bright','too dark','too dim') else -step
                target=white(cur[1]+delta,cur[2]) if cur[0]=='white' else colour(cur[1],cur[2],cur[3]+10*delta)
            return self.fixed(io,target)
        return None

    def route(self,raw):
        if not self.ready:
            return None
        # Keep unrelated desktop commands out of the hardware critical section.
        if not re.search(r'\b(?:reading|focus|relax|morning|lights?|lighting|batten|effects?|sync|सिंक|sunrise|adaptive|cinema|movie|anime|gaming|game|cinematic|gpu|dragon ball|sleep|night|goodnight|scenes?|pomodoro|bright(?:er)?|dim(?:mer)?|warm(?:er)?|cool(?:er)?|yellow|blue|dark)\b',raw or '',re.I):
            return None
        try:
            # Study commands acquire the routine lock before the light lock.
            # Use the same ordering for competing explicit sync starts.
            q=light._clean_routine_text(raw)
            start_sync=re.fullmatch(r'(?:(?:start|enable|activate|turn on|switch to) )?(?:anime|dragon ball|movie|video|gaming|game|cinematic|cinema) (?:mode|lighting|sync|sync mode)',q)
            guarded=start_sync or q in ("anime sync shuru karo","एनीमे सिंक शुरू करो") or re.fullmatch(r'sync (?:the )?(?:light|lights|tube light) (?:to|with) (?:the |my )?(?:screen|movie|anime|video)',q)
            if guarded:
                with light.STUDY_ROUTINE._lock, self.lock:
                    return self._guarded_sync(raw)
            with self.lock:
                old=self.active
                before=self.held_until
                result=self.command(raw)
                touched=old is not self.active or self.held_until!=before or result=="Light updated."
            if touched:
                light.STUDY_ROUTINE.note_manual_light_change()
            return result
        except Unavailable as exc:
            return str(exc)
        except Exception:
            return 'Lighting Plus unavailable. Check light settings.'

    def _guarded_sync(self,raw):
        snap=light.STUDY_ROUTINE.snapshot()
        if snap['session_active'] or snap['break_active']:
            return 'End the study session or break before starting sync.'
        if self.active and self.active.name=='sleep':
            return 'Exit sleep mode before starting sync.'
        return self.command(raw)


PLUS=LightingPlus()


def start(halt,permission):
    if PLUS.ready:
        return
    try:
        light.STUDY_ROUTINE.recover()
        PLUS.configure(permission)
        threading.Thread(target=PLUS.audio_loop,args=(halt,),name='jarvis-level',daemon=True).start()
        threading.Thread(target=PLUS.anime_loop,args=(halt,),name='jarvis-anime',daemon=True).start()
        threading.Thread(target=PLUS.run,args=(halt,),name='lighting-plus',daemon=True).start()
    except Exception:
        PLUS.ready=False

