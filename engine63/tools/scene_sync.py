"""Extract a single ambient colour from the visible primary display, in memory."""
import colorsys
import time
from . import true_colour as tc
import ctypes
from ctypes import wintypes

def fullscreen():
    try:
        u=ctypes.windll.user32
        u.GetForegroundWindow.restype=wintypes.HWND
        u.GetWindowRect.argtypes=(wintypes.HWND,ctypes.POINTER(wintypes.RECT))
        h=u.GetForegroundWindow()
        r=wintypes.RECT()
        return bool(h and u.GetWindowRect(h,ctypes.byref(r)) and
                    abs(r.left)<=3 and abs(r.top)<=3 and
                    abs(r.right-u.GetSystemMetrics(0))<=3 and abs(r.bottom-u.GetSystemMetrics(1))<=3)
    except Exception:
        return False

class Analysis:
    def __init__(self,profile='anime'):
        self.profile=profile
        self.backend='Pillow'
        self.sound=0.
        self.settings=tc.validate_settings({})
        self.rgb=self.centre_rgb=(0,0,0)
        self.capture_ms=self.processing_ms=None
        self.gpu=False
        self.palette=[]
        self.zones=[]
        self.zone_due=0
        self.palette_due=0
        self.viewer=False
        self.anchor=None
        self.previous_hue_step=0
        self.previous_hue=None
        self.candidate=None
        self.repeats=0
        self.flash_pending=False

    def steady(self,target):
        # Ignore small alternating compression errors. Keep the last accepted
        # sample as anchor so a slow fade cannot be lost to cumulative drift.
        suppression=self.settings['flicker']
        if target is None or self.profile=='gaming' or not suppression or not self.settings['smoothing']:
            self.flash_pending=False
            self.anchor=self.candidate=None
            self.repeats=0
            return target
        # Reject one white flash after a dim scene. A sustained cut qualifies
        # on the next sample. Black and ordinary coloured cuts remain immediate.
        flash=(self.anchor is not None and max(self.anchor)<110 and min(self.rgb)>225)
        if suppression>=50 and self.settings['fps']>=12 and flash and not self.flash_pending:
            self.flash_pending=True
            return tc.frame(self.anchor,self.settings)
        self.flash_pending=False
        self.repeats=self.repeats+1 if self.candidate==self.rgb else 1
        self.candidate=self.rgb
        if (self.anchor and self.repeats<2+round(2*suppression/100) and
                max(abs(x-y) for x,y in zip(self.rgb,self.anchor))<=round(.06*suppression)):
            return tc.frame(self.anchor,self.settings)
        self.anchor=self.rgb
        return target

    def metrics(self):
        return dict(zones=list(self.zones),palette=list(self.palette),centre_rgb=self.centre_rgb,rgb=self.rgb,hsv=tc.hsv(self.rgb),
                    capture_ms=self.capture_ms,processing_ms=self.processing_ms)


class Capture:
    # Native handles are created and closed on the sampling thread only.
    def __init__(self):
        self.cam=self.sct=None
        self.failed=False

    def close(self):
        if self.cam is not None:
            try: self.cam.release()
            except Exception: pass
            self.cam=None
        if self.sct is not None:
            try: self.sct.close()
            except Exception: pass
            self.sct=None

    def grab(self, gpu):
        if not gpu and self.cam is not None:
            self.close()
        if gpu and not self.failed:
            try:
                if self.cam is None:
                    import dxcam
                    self.cam=dxcam.create(output_color='RGB')
                raw=self.cam.grab(new_frame_only=False)
                if raw is not None:
                    return raw,'DXGI'
            except Exception:
                self.close()
                self.failed=True
        try:
            if self.sct is None:
                from mss import MSS
                self.sct=MSS()
            primary=self.sct.primary_monitor
            return self.sct.grab(primary),'MSS'
        except Exception:
            self.close()
            from PIL import ImageGrab
            return ImageGrab.grab(all_screens=False),'Pillow'


def screen_zones(pixels, count=5):
    """Spatial order is preserved, including identical colours and dark gaps."""
    width=pixels.shape[1]
    if type(count) is not int or not 1<=count<=min(width,16):
        raise ValueError('Invalid zone count')
    return [tc.dominant(pixels[:,i*width//count:(i+1)*width//count])
            for i in range(count)]


def palette(im, previous=None, analysis=None, *, bgra=False):
    cfg=analysis.settings if analysis else tc.DEFAULTS
    pixels=tc.grid(im,cfg,bgra)
    if cfg.get("letterbox",True):
        pixels=tc.picture_area(pixels)
    # Cache the viewer heartbeat briefly. Extract accents only
    # when a viewer is open, without slowing down normal capture.
    swatches=None
    if analysis and time.monotonic()>=analysis.palette_due:
        from .. import config
        analysis.palette_due=time.monotonic()+.35
        try:
            age=time.time()-(config.DATA/'anime_sync_viewer.flag').stat().st_mtime
            analysis.viewer=-1 <= age < 5
        except OSError:
            analysis.viewer=False
    if analysis:
        if analysis.viewer:
            swatches=analysis.palette
            # A diagnostic preview only. Never send guessed segment packets.
            if time.monotonic()>=analysis.zone_due:
                analysis.zones=screen_zones(pixels)
                analysis.zone_due=time.monotonic()+.15
        else:
            analysis.zones=[]
            analysis.zone_due=0
            analysis.palette.clear()
    rgb=tc.dominant(pixels,previous,swatches)
    if analysis:
        if rgb==(0,0,0) and analysis.viewer and pixels.max()<=tc.DARK:
            analysis.zones=[(0,0,0)]*5
            analysis.zone_due=0
        analysis.centre_rgb=tuple(map(int,pixels[len(pixels)//2,pixels.shape[1]//2]))
        analysis.rgb=rgb
    return tc.frame(rgb,cfg)


def _safe_desktop():
    from .. import winapi
    from . import screens
    window=winapi.foreground_window()
    if not window or screens.is_private_window(window):
        raise RuntimeError('Capture blocked')


def sample(previous=None,analysis=None,capture=None):
    a=analysis or Analysis()
    camera=capture or Capture()
    _safe_desktop()
    start=time.perf_counter()
    try:
        image,a.backend=camera.grab(a.gpu)
        grabbed=time.perf_counter()
        try:
            _safe_desktop()
            target=a.steady(palette(image,previous,a,bgra=a.backend=='MSS'))
        finally:
            if a.backend=='Pillow':
                image.close()
        a.capture_ms=round((grabbed-start)*1000,3)
        a.processing_ms=round((time.perf_counter()-grabbed)*1000,3)
        return target or (('white',1,50) if a.settings['black']=='dim' else ('off',))
    finally:
        if capture is None:
            camera.close()


def transition(last,new,analysis=None):
    if analysis is None:
        return screen_transition(last,new)
    cfg=analysis.settings
    if new[0]=="colour":
        hue=new[1]
        prior=analysis.previous_hue
        step=0 if prior is None else (hue-prior+180)%360-180
        # On sustained hue movement, shorten the filter delay without overshooting.
        if 1<=abs(step)<=8 and 1<=abs(analysis.previous_hue_step)<=8 and step*analysis.previous_hue_step>0:
            cfg={**cfg,"smoothing":cfg["smoothing"]//2}
        analysis.previous_hue,analysis.previous_hue_step=hue,step
    else:
        analysis.previous_hue=None
        analysis.previous_hue_step=0
    return tc.transition(last,new,analysis.profile,cfg,analysis.sound)


# Keep the original, separately invoked slow "screen sync" effect independent
# of Anime Sync settings. The True Colour path above does not use these bins.
# Hue groups select a region only. Compute the final colour from actual RGB samples.
HUES=72
KERNEL=((-2,.24),(-1,.70),(0,1.),(1,.70),(2,.24))
def screen_palette(im, previous=None, analysis=None):
    # Downsample and trim player chrome, watermarks and the main subtitle band.
    # Only sample the grid we use, avoiding a full-screen bicubic convolution.
    small=im.resize((64,36),resample=0).convert('RGB')
    px=small.load()
    profile=analysis.profile if analysis else 'anime'
    if analysis:
        # Compare coarse spatial colour blocks, not just average brightness.
        grid=small.crop((4,4,60,28)).resize((8,5),resample=4).tobytes()
        old=analysis.grid
        analysis.action=bool(old and sum(abs(a-b) for a,b in zip(grid,old))>len(grid)*30)
        analysis.grid=grid
    bins=[[0.,0.,0.,0.] for _ in range(HUES)]
    chromatic=0
    total=0
    n=0
    for y in range(3,30):
        for x in range(3,61):
            r,g,b=px[x,y]
            v=max(r,g,b)
            if v<19:
                continue
            # Ignore near-white caption strokes in the lower third.
            if y>=24 and v>188 and v-min(r,g,b)<32:
                continue
            total+=v
            n+=1
            if v-min(r,g,b)<14:
                continue
            h,s,val=colorsys.rgb_to_hsv(r/255,g/255,b/255)
            if s<.105:
                continue
            chromatic+=1
            weight=(.72+.28*val)*(.6+.4*s)
            edge=min(x-3,60-x,y-3,29-y)<5
            if edge:
                weight*={'anime':1.12,'cinema':2.25,'gaming':1.32}[profile]
            elif profile=='anime' and val>.76 and s>.72:
                weight*=1.15
            group=bins[round(h*HUES)%HUES]
            group[0]+=weight
            group[1]+=weight*r
            group[2]+=weight*g
            group[3]+=weight*b
    # Decide whether a screen is lit before discarding the dark background.
    # A logo or player widget alone must not light up the room.
    if n<245 or total<58*27*12:
        return None
    peak={'anime':680,'cinema':460,'gaming':620}[profile]
    level=max(10,round(peak*(total/n/255)**1.20*min(1,n/1060)**.85))
    neutral=('white',max(1,round(level/10)),50)
    if chromatic<max(185,.22*n):
        return neutral
    hist=[group[0] for group in bins]
    idx=round(previous[1]*HUES/360)%HUES if previous and previous[0]=="colour" and previous[2]>200 else None
    def score(i):
        if not hist[i]:
            return 0.
        return (hist[i]+.70*(hist[i-1]+hist[(i+1)%HUES])+
                .24*(hist[i-2]+hist[(i+2)%HUES]))*(1.06 if idx==i else 1.)
    k=max(range(HUES),key=score)
    if score(k)<.047*n:
        return neutral
    neighbours=[(bins[(k+d)%HUES],w) for d,w in KERNEL]
    mass,r,g,b=(sum(group[j]*w for group,w in neighbours) for j in range(4))
    rgb=[v/(255*mass) for v in (r,g,b)]
    h,s,_=colorsys.rgb_to_hsv(*rgb)
    if s<.105:
        return neutral
    coverage=min(1.,chromatic/(.70*n))
    return ('colour',round(360*h)%360,round(1000*s*coverage),level)

def screen_transition(last,new,analysis=None):
    # No HSV interpolation across white, black or RGB mode boundaries.
    if new[0]=='off':
        return new
    if new[0]=='white':
        if last[0]!='white':
            return new
        return ('white',last[1]+max(-7,min(7,new[1]-last[1])),50)
    if last[0]!='colour':
        return new
    # Switch hue on a cut without travelling through unrelated colours.
    _,h,s,b=last
    dh=(new[1]-h+180)%360-180
    if analysis and analysis.sound>0:
        new=(*new[:3],min(720,new[3]+round(95*analysis.sound)))
    if abs(dh)<2 and abs(s-new[2])<15 and abs(b-new[3])<12:
        return last
    profile=analysis.profile if analysis else 'anime'
    fast=profile=='gaming' or bool(analysis and analysis.action)
    strength=1 if fast else (.35 if profile=='cinema' else .68)
    hue=new[1] if abs(dh)>=18 or s<100 else round(h+strength*dh)%360
    if profile=='cinema':
        return ('colour',hue,round(s+.38*(new[2]-s)),b+max(-35,min(35,new[3]-b)))
    return ('colour',hue,round(.3*s+.7*new[2]),b+max(-70,min(70,new[3]-b)))

