"""Local, continuous scene colours for the Wipro HSV16 effect. No device or AI calls."""
import colorsys
import json
import os
import time
import uuid

import numpy as np

DEFAULTS = dict(accuracy="high", brightness=100, smoothing=55, black="off",
                gamma=100,hue_shift=0,minimum=1,letterbox=True, red_gain=100, green_gain=100, blue_gain=100, night_limit=100, sensitivity=50, flicker=50, saturation=100, region=[0, 0, 100, 100], fps=24)
PRESETS = {
    "Vibrant": dict(smoothing=42,saturation=122,sensitivity=65,flicker=45,fps=24),
    "Night": dict(smoothing=78,saturation=85,sensitivity=30,flicker=90,fps=15,brightness=25),
    "Ambient": dict(smoothing=87,saturation=75,sensitivity=22,flicker=85,fps=12),
    "True Colour": dict(accuracy="high", smoothing=20, saturation=100, sensitivity=75, flicker=15, fps=24),
    "Smooth Anime": dict(accuracy="high", smoothing=62, saturation=100, sensitivity=50, flicker=65, fps=24),
    "Cinematic": dict(accuracy="high", smoothing=75, saturation=100, sensitivity=35, flicker=75, fps=20),
    "Gaming": dict(accuracy="balanced", smoothing=0, saturation=100, sensitivity=95, flicker=0, fps=30),
}

SIZES = {"high": (160, 90), "balanced": (112, 63), "fast": (80, 45)}
DARK = 24


def validate_settings(data):
    if not isinstance(data, dict) or data.keys() - DEFAULTS.keys():
        raise ValueError("Unknown colour setting")
    cfg = {**DEFAULTS, **data}
    if cfg["accuracy"] not in tuple(SIZES) or cfg["black"] not in ("off", "dim"):
        raise ValueError("Unknown sampling or black mode")
    for name, low, high in (("gamma",50,200),("hue_shift",-30,30),("minimum",1,100),("brightness", 1, 100), ("saturation", 0, 150),
                            ("sensitivity", 0, 100), ("flicker", 0, 100), ("smoothing", 0, 90), ("fps", 2, 30)):
        if type(cfg[name]) is not int or not low <= cfg[name] <= high:
            raise ValueError(name)
    if type(cfg["letterbox"]) is not bool:
        raise ValueError("letterbox")
    for key in ("red_gain","green_gain","blue_gain","night_limit"):
        low,high=(1,100) if key=="night_limit" else (60,140)
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ValueError(key)
    r = cfg["region"]
    if not (isinstance(r, list) and len(r) == 4 and all(type(v) is int for v in r)
            and 0 <= r[0] < r[2] <= 100 and 0 <= r[1] < r[3] <= 100):
        raise ValueError("Invalid region")
    cfg["region"] = r.copy()
    return cfg


def settings_path(directory):
    current=directory/"anime_sync650.json"
    if not current.exists():
        current=directory/"anime_sync640.json"
    return current if current.is_file() else directory/"anime_sync.json"


def settings(directory, previous):
    try:
        return validate_settings(json.loads(settings_path(directory).read_text("utf-8-sig")))
    except FileNotFoundError:
        return validate_settings({})
    except (OSError, ValueError):
        return previous


def save_settings(directory, values):
    checked=validate_settings(values)
    directory.mkdir(parents=True,exist_ok=True)
    tmp=directory/(uuid.uuid4().hex+".tmp")
    try:
        tmp.write_text(json.dumps(checked,indent=2),encoding="utf8")
        os.replace(tmp,directory/"anime_sync650.json")
    finally:
        tmp.unlink(missing_ok=True)
    return checked


def publish(directory, values):
    # Overwrite a single snapshot. Never log screen content, connection info or raw exceptions.
    # Only write while the local calibration utility is actively listening.
    try:
        if not -1 <= time.time() - (directory / "anime_sync_viewer.flag").stat().st_mtime < 5:
            return
    except OSError:
        return
    tmp = directory / (uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(dict(timestamp=time.time(), **values)), encoding="utf8")
        os.replace(tmp, directory / "anime_sync_status.json")
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def grid(image, cfg, bgra=False):
    """Nearest sample at each cell centre. Only reorder the sampled BGRA pixels."""
    w, h = SIZES[cfg["accuracy"]]
    x, y, right, bottom = cfg["region"]
    if hasattr(image, "resize") and hasattr(image, "mode"):
        width, height = image.size
        box = (width*x/100, height*y/100, width*right/100, height*bottom/100)
        return np.asarray(image.resize((w, h), resample=0, box=box).convert("RGB"))
    raw = np.asarray(image)
    height, width = raw.shape[:2]
    xs = ((x + (np.arange(w)+.5)*(right-x)/w)*width/100).astype(int)
    ys = ((y + (np.arange(h)+.5)*(bottom-y)/h)*height/100).astype(int)
    channels = slice(2, None, -1) if bgra else slice(0, 3)
    return raw[ys[:, None], xs, channels]


def picture_area(samples):
    """Trim balanced opposing dark bars only around a substantial lit picture."""
    mask=samples.max(axis=2)>12
    if mask.mean()<.20:
        return samples
    bounds=[]
    for axis in (1,0):
        rows=np.flatnonzero(mask.mean(axis=axis)>.10)
        length=mask.shape[1-axis]
        first,last=int(rows[0]),int(rows[-1])+1
        trim=min(first,length-last)
        if trim<2 or abs(first-(length-last))>max(2,length*.035) or trim>length*.25:
            trim=0
        bounds.append(slice(trim,length-trim))
    return samples[tuple(bounds)]


def brightness_limit(cfg,hour=None):
    if cfg.get("night_limit",100)>=cfg["brightness"]:
        return cfg["brightness"]
    hour=time.localtime().tm_hour if hour is None else hour
    return cfg["night_limit"] if hour>=22 or hour<7 else cfg["brightness"]


def dominant(samples, previous=None, palette=None):
    """Find a dense neighbourhood on a continuous chroma circle, then average only its members."""
    if palette is not None:
        palette.clear()
    high = samples.max(axis=2)
    lit = high > DARK
    # Check area against the whole region before ignoring bars. A cursor, logo or
    # small strip of player controls on a black frame must not take over the room.
    threshold = .055 * lit.size
    if lit.sum() < threshold:
        return (0, 0, 0)
    spread = high - samples.min(axis=2)
    pale = (high >= 195) & (spread < 25)
    if pale.sum() < .18 * lit.size:
        lit[round(.66*len(lit)):] &= ~pale[round(.66*len(lit)):]
    iy, ix = np.nonzero(lit)
    # A progress bar or edge UI alone must not colour a blank screen.
    h,w=lit.shape
    if (len(ix) < threshold or iy.min() >= .92*h or iy.max() < .08*h
            or ix.min() >= .92*w or ix.max() < .08*w):
        return (0, 0, 0)
    px = samples[iy, ix].astype(np.float32)
    if (px == px[0]).all():
        solid = tuple(map(int, px[0]))
        if palette is not None:
            palette.append(solid)
        return solid

    # Opponent hue coordinates have no seam at red. Distinguish a bright neutral
    # surface from a saturated object, and dark shading from a bright highlight.
    v = high[iy, ix].astype(np.float32)
    sat = spread[iy, ix] / v
    r, g, b = px.T
    x, y = r - .5*(g+b), .8660254*(g-b)
    radius = np.maximum(np.hypot(x, y), 1)
    x, y = x / radius, y / radius
    neutral = spread[iy, ix] <= np.maximum(3, v*.035)
    edges = ((ix < .05*lit.shape[1]) | (ix >= .95*lit.shape[1]) |
             (iy < .05*lit.shape[0]) | (iy >= .95*lit.shape[0]))
    # Give the central three vertical zones a slight advantage when a
    # foreground region competes with colour at the outer edges.
    zones = (ix*5)//w
    weight = (.7 + .3*v/255) * np.where(edges, .70, 1.)
    weight *= np.where((zones>=1) & (zones<=3),1.04,1.)
    # A substantial highlight against deep shadows can carry a scene. Avoid
    # letting small player controls outweigh the rest of a dark scene.
    # Smoothly increase the influence of bright subjects as their area grows.
    # Measure against the lit picture, independent of letterboxing. Ignore
    # edge controls when deciding whether to downweight shadows.
    highlights = np.clip((v-80)/40, 0, 1)
    coverage = highlights[~edges].sum()/len(v)
    strength = min(1.,max(0.,(coverage-.035)/.065))
    strength = strength*strength*(3-2*strength)
    weight *= 1 - strength*(1-np.clip((v-DARK)/56, .10, 1.))

    def neighbours(seed, index):
        cosine = x[seed]*x[index] + y[seed]*y[index]
        # Full credit within 24 degrees, taper to zero at 42 degrees.
        affinity = np.clip((cosine - .7431)/.1704, 0, 1)
        same = neutral[seed] == neutral[index]
        hue = np.where(neutral[seed], 1, affinity)
        tone = np.clip((145 - abs(v[seed]-v[index]))/80, 0, 1)
        purity = np.clip((.58 - abs(sat[seed]-sat[index]))/.33, 0, 1)
        return same * hue * tone * purity * weight[index]

    # Evaluate actual pixels as candidates, never a list of preset lamp colours.
    # Limit pairwise work independently of the primary display resolution.
    def subset(count):
        n = min(count, len(px))
        return ((np.arange(n)+.5)*len(px)/n).astype(int)
    seeds = subset(53)
    probe = subset(1531)
    scores = neighbours(seeds[:, None], probe).sum(axis=1)
    # Break near-ties with the last displayed hue, only if still present.
    # A clear change of scene always wins.
    if previous and previous[0] == "colour" and previous[2] >= 50:
        contenders = np.flatnonzero(scores >= .86*scores.max())
        for i in contenders:
            h, s, _ = hsv(px[seeds[i]])
            if s >= 50 and abs((h-previous[1]+180)%360-180) <= 14:
                scores[i] *= 1.10
    selected = neighbours(seeds[scores.argmax()], slice(None))
    main = np.average(px, axis=0, weights=selected)
    # A broad vote keeps a gradient together. For flat animation fills, avoid
    # inventing an intermediate hue between two clearly separated surfaces.
    chips = px[probe]
    local = selected[probe]
    if local.sum():
        centre = np.median(chips[local > .5*local.max()],axis=0)
        close = np.max(abs(chips-centre),axis=1) <= 12
        if local[close].sum() > .56*local.sum():
            main = np.average(chips[close],axis=0,weights=local[close])
    rgb = tuple(map(int,np.rint(main)))
    if palette is not None:
        palette.append(rgb)
        # Extract additional real swatches only for the viewer. No cycling
        # or extra Tuya writes. Suppress near duplicates and tiny highlights.
        remaining = weight[probe].copy()
        minimum = remaining.sum()*.045
        for _ in range(4):
            remaining[np.max(abs(chips-palette[-1]),axis=1) < 48] = 0
            if remaining.sum() < minimum:
                break
            ids = np.flatnonzero(remaining)
            candidates = chips[ids[::max(1,len(ids)//24)][:25]]
            delta = np.max(abs(candidates[:,None,:]-chips[ids]),axis=2)
            votes = (delta < 24)*remaining[ids]
            totals = votes.sum(axis=1)
            if totals.max() < minimum:
                break
            accent = np.average(chips[ids],axis=0,weights=votes[totals.argmax()])
            palette.append(tuple(map(int,np.rint(accent))))
    return rgb


def hsv(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(n / 255 for n in rgb))
    return (round(360*h) % 360, round(s*1000), round(v*1000))


def frame(rgb, cfg):
    value = max(rgb)
    if value <= DARK:
        return None
    gains=tuple(cfg.get(k,100) for k in ("red_gain","green_gain","blue_gain"))
    if gains!=(100,100,100):
        rgb=tuple(min(255,round(c*g/100)) for c,g in zip(rgb,gains))
        value=max(rgb)
    hue, saturation, _ = hsv(rgb)
    maximum=brightness_limit(cfg)
    hue=(hue+cfg.get("hue_shift",0))%360
    level = min(maximum,max(cfg.get("minimum",1),(value/255)**(cfg.get("gamma",100)/100)*maximum))
    if value - min(rgb) <= max(3, value*.035) or cfg["saturation"] == 0:
        return ("white", max(1, round(level)), 50)
    return ("colour", hue, min(1000, round(saturation*cfg["saturation"]/100)),
            max(10, round(10*level)))


def transition(last, new, profile, cfg, sound=0.):
    if cfg.get("night_limit",100)<cfg["brightness"]:
        cap=brightness_limit(cfg)
        if last[0]=="white":
            last=("white",min(last[1],cap),last[2])
        elif last[0]=="colour":
            last=(*last[:3],min(last[3],10*cap))
    if new[0] == "colour" and sound > 0:
        new = (*new[:3], min(10*brightness_limit(cfg), new[3]+round(95*sound)))
    if (last[0] != new[0] or new[0] == "off" or profile == "gaming"
            or not cfg["smoothing"] or last == new):
        return new
    # Bound lag even at maximum smoothing. Never ramp into the 1% black preset.
    gain = 1 - .72*cfg["smoothing"]/100
    if new[0] == "white":
        step = new[1]-last[1]
        if min(last[1],new[1])<=1 or abs(step)>32 or not step:
            return new
        amount = max(1,round(abs(step)*gain))
        return ("white",last[1]+(amount if step>0 else -amount),new[2])
    delta = (new[1] - last[1] + 180) % 360 - 180
    cut_angle=45-.30*cfg["sensitivity"]
    if abs(delta) >= cut_angle or abs(new[2]-last[2]) > 320 or abs(new[3]-last[3]) > 320:
        return new

    def move(start, diff):
        # Always settle on the exact target, even for very small final steps.
        if not diff:
            return start
        amount = max(1, round(abs(diff)*gain))
        return start + (amount if diff > 0 else -amount)

    return ("colour", move(last[1], delta) % 360, move(last[2], new[2]-last[2]),
            min(10*cfg["brightness"], move(last[3], new[3]-last[3])))

