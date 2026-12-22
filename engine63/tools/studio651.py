"""Desktop-only view of the existing lighting engine. No browser endpoints."""
import re
import time
import numpy as np
from .. import config
from . import lighting_plus as lp, true_colour as tc, lighting

def handle(request):
    engine=lp.PLUS
    if not engine.allowed():
        return {"message":"Lighting unavailable or paused"}
    action=request["action"]
    value=request.get("value")
    message=""
    manual=False
    if action=="command":
        message=engine.route(value)
        if not message:
            message=lighting.execute_lighting_command(value)
    with engine.lock:
        if action=="set":
            frame=lp.validate(value)
            message=engine.fixed(engine.hardware(),frame)
            manual=True
            recent=[list(frame)]+[a for a in engine.prefs.get("recent651",[]) if list(a)!=list(frame)]
            if frame[0]!="off":
                engine.save(recent651=recent[:7])
        if action=="schedule":
            at=value["at"]
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",at):
                return dict(message="Enter time as HH:mm")
            rules=dict(engine.prefs.get("rules651",{}))
            if "scene" in value:
                if value["scene"] not in ("Sunset","Sleep","Reading","Relax","Study","Off"):
                    raise ValueError
                rules[at]=value["scene"]
            else:
                rules.pop(at,None)
            engine.save(rules651=rules)
            message="Schedule updated"
        if action=="tune":
            cfg=tc.settings(config.DATA,tc.DEFAULTS)
            updates=tc.PRESETS[value] if isinstance(value,str) else value
            tc.save_settings(config.DATA,{**cfg,**updates})
            message="Calibration saved"
        if action=="scene":
            scenes=dict(engine.prefs.get("scenes",{}))
            name=value["name"].strip().lower()
            if not re.fullmatch("[a-z0-9][a-z0-9 -]{0,31}",name):
                return {"message":"Use 1–32 letters, digits, spaces or hyphens."}
            previous=value.get("previous","")
            if not previous and len(scenes)>=32:
                return dict(message="Delete a scene first")
            if previous and previous not in scenes:
                raise ValueError
            if name!=previous and name in scenes:
                return {"message":"Scene name in use. Select it to replace."}
            if previous:
                del scenes[previous]
            if value.get("frame") is not None:
                scenes[name]=lp.validate(value["frame"])
            engine.save(scenes=scenes)
            message="Scenes updated"
        if action=="autoMusic" and type(value) is bool:
            engine.save(auto_music651=value)
            message="Music automation updated"
        if action=="audio":
            if value["mode"] not in ("Ambient","Bass","Spectrum","Beat","Cycle"):
                raise ValueError
            engine.save(studio_audio={k:max(1,min(100,int(value[k]))) for k in ("limit","sensitivity","smooth")} | {"mode":value["mode"]})
            message="Audio settings saved"
        job=engine.active
        report=dict(autoMusic=bool(engine.prefs.get("auto_music651")),recent=engine.prefs.get("recent651",[]),rules=engine.prefs.get("rules651",{}),message=str(message or ""),effect=job.name if job else "",scenes=engine.prefs.get("scenes",{}),
                    audio=engine.prefs.get("studio_audio",{}),settings=tc.settings(config.DATA,tc.DEFAULTS),
                    flags={k:bool(engine.prefs.get(k)) for k in ("adaptive","auto","auto_anime","beat","gpu")})
        if job and job.name in lp.ANIME:
            if engine.allowed("screen"):
                (config.DATA/"anime_sync_viewer.flag").touch()
                report.update(job.analysis.metrics())
                report.update(capture=job.capture_hz,writes=job.write_hz,latency=job.last_check_ms if job.writes else None,
                              retries=job.failures,skipped=job.skipped,requested=job.requested,status=job.status)
        if job and not getattr(job,"pending",None) and not job.failures and job.last:
            report["confirmed"]=job.last
        elif not job and action=="poll" and time.monotonic()-getattr(engine,"read_at651",0)<6:
            report["confirmed"]=getattr(engine,"last_read651",None)
        elif not job:
            try:
                report["confirmed"]=engine.hardware().read()
                engine.last_read651=report["confirmed"]
                engine.read_at651=time.monotonic()
            except Exception:
                engine.last_read651=None
                report["message"]+="  •  Device readback unavailable"
    if manual:
        lighting.STUDY_ROUTINE.note_manual_light_change()
    return report

def spectrum(samples):
    mono=samples.mean(axis=1)
    fft=np.abs(np.fft.rfft(mono*np.hanning(len(mono))))/len(mono)
    edges=np.geomspace(2,min(len(fft)-1,900),33).astype(int)
    values=[min(1.,float(np.sqrt(fft[a:max(a+1,b)].max()*5))) for a,b in zip(edges,edges[1:])]
    return values,mono[::max(1,len(mono)//96)][:96].tolist()

def listen(halt,visible,emit):
    while not halt.is_set():
        if not visible() and getattr(lp.PLUS.active,"name","")!="audio":
            halt.wait(.4)
            continue
        try:
            import soundcard as sc
            device=sc.get_microphone(sc.default_speaker().id,include_loopback=True)
            if not device.isloopback:
                raise RuntimeError
            with device.recorder(samplerate=48000) as stream:
                while not halt.is_set() and (visible() or getattr(lp.PLUS.active,"name","")=="audio"):
                    if not lp.PLUS.allowed():
                        halt.wait(.5)
                        break
                    bands,wave=spectrum(stream.record(numframes=3072))
                    lp.PLUS.studio_bands=(time.monotonic(),bands)
                    if visible():
                        emit("spectrum651",bands=bands,wave=wave)
        except Exception:
            halt.wait(4)

