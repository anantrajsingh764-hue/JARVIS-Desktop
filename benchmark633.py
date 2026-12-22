"""Replay identical synthetic 160 x 90 samples without desktop or network I/O."""
import importlib.util
from pathlib import Path
import time
import statistics
import sys
import types
import numpy as np

def load(folder, name):
    package=types.ModuleType(name)
    package.__path__=[str(folder/"engine63/tools")]
    sys.modules[name]=package
    return __import__(name+".scene_sync",fromlist=["Analysis"])

def solid(colour):
    return np.full((90,160,3),colour,dtype=np.uint8)

def compare(scene):
    a=scene.Analysis()
    a.settings.update(smoothing=62,black="dim")
    if hasattr(scene.tc,"PRESETS"):
        a.settings.update(scene.tc.PRESETS["Smooth Anime"])
    def process(img,last):
        a.rgb=scene.tc.dominant(img,last)
        value=scene.tc.frame(a.rgb,a.settings)
        if hasattr(a,"steady"):
            value=a.steady(value)
        return scene.transition(last,value or ("white",1,50),a)
    def replay(frames):
        last=("off",)
        outputs=[]
        for image in frames:
            last=process(image,last)
            outputs.append(last)
        return outputs
    def changes(seq):
        return sum(a!=b for a,b in zip(seq,seq[1:]))
    highlight=[]
    for width in [19,20]*20:
        pixels=solid(32)
        pixels[:,70:70+width]=(26,125,241)
        highlight.append(pixels)
    results=replay(highlight)
    print("blue subject",sum(v[0]=="colour" and 200<v[1]<230 for v in results),"/40, switches",changes(results))
    bar=solid(0)
    bar[-6:]=(255,0,0)
    print("progress bar",replay([bar])[0])
    noise=[solid((64,106,180+i)) for i in [0,2]*20]
    print("noise switches",changes(replay(noise)))
    cut=replay([solid((255,0,0)),solid((0,0,255))])
    print("red-blue first cut",cut[1])
    print("white flash switches",changes(replay([solid(65),solid(255),solid(65)])))
    frames=highlight[:2]+[bar]+noise[:2]+[np.random.default_rng(88).integers(0,256,(90,160,3),dtype=np.uint8)]
    timings=[]
    for i in range(126):
        start=time.perf_counter()
        process(frames[i%6],("colour",220,800,800))
        if i>=6:timings.append((time.perf_counter()-start)*1000)
    print("processing ms median / p95",round(statistics.median(timings),3),round(sorted(timings)[113],3))

if __name__=="__main__":
    for version in ("632","633"):
        print(version)
        compare(load(Path(__file__).resolve().parent.parent/("Deployment-"+".".join(version)+"-Fusion"),"bench"+version))

