"""Replay deterministic full-colour fixtures against both installed engines."""
from benchmark633 import load, solid
from pathlib import Path
from time import perf_counter
import statistics
import numpy as np
import colorsys

for version in ("6.4.0","6.5"):
    scene=load(Path(__file__).parent.parent/f"Deployment-{version}-Fusion","version"+version.replace(".",""))
    hues=list(range(0,360,6))
    fixtures=[solid(tuple(round(255*c) for c in colorsys.hsv_to_rgb(h/360,1,1))) for h in hues]
    bars=solid(0)
    bars[-4:]=(255,0,0)
    assert scene.palette(bars) is None
    assert scene.palette(solid(220))[0]=="white"
    assert scene.palette(solid((128,128,128)))==("white",50,50)
    times=[]
    errors=[]
    for _ in range(3):
        for expected,frame in zip(hues,fixtures):
            start=perf_counter()
            result=scene.palette(frame)
            times.append((perf_counter()-start)*1000)
            errors.append(abs((result[1]-expected+180)%360-180))
    a=scene.Analysis()
    last=("off",)
    lag=[]
    for hue in range(0,160,4):
        last=scene.transition(last,("colour",hue,900,800),a)
        lag.append(abs(hue-last[1]))
    print(version,"median palette ms",round(statistics.median(times),3),
          "mean absolute hue error",round(statistics.mean(errors),3),
          "mean gradual hue lag",round(statistics.mean(lag),3))

