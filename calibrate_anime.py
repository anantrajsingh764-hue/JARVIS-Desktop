"""Local Anime Sync settings and visual test cards. Only JARVIS controls the light."""
import json
import os
from pathlib import Path
import sys
import time
import tkinter as tk

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "jarvis-mark-ii-main" / "data"
SETTINGS = DATA / "anime_sync.json"
STATUS = DATA / "anime_sync_status.json"
VIEWER = DATA / "anime_sync_viewer.flag"
sys.path.insert(0, str(HERE / "backend"))
from jarvis import tools

tools.__path__ = [str(HERE / "engine63" / "tools"), *tools.__path__]
from jarvis.tools.true_colour import DEFAULTS, PRESETS, save_settings, validate_settings, settings_path

BG, CARD, INSET = "#08121e", "#112235", "#09182a"
TEXT, SOFT, AQUA, WARN = "#f1f7ff", "#abc1d7", "#68efd7", "#ffba86"
FONT, SMALL = ("Segoe UI", -14), ("Segoe UI", -13)
TITLE, MONO = ("Segoe UI Semibold", -18), ("Consolas", -14)
PATCHES = (
    ("Red", "#ff0000"), ("Black", "#000000"), ("Near-black", "#090708"),
    ("Green", "#00ff00"), ("Blue", "#0000ff"), ("Cyan", "#00ffff"),
    ("Magenta", "#ff00ff"), ("Yellow", "#ffff00"), ("Orange", "#ff8000"),
    ("Purple", "#8000ff"), ("Pink", "#ff80b0"), ("White", "#ffffff"),
    ("Gray", "#808080"), ("Pale blue", "#e4f0fc"), ("Peach", "#ffd7c2"),
    ("Blue 70% | red 30%", "#004dff", "#ff0000"),
    ("Five zones", "#0088ff", "#8a25ef", "#000000", "#ffad00", "#00c673"),
)


def save_preferences(values):
    return save_settings(SETTINGS.parent,values)


def label(parent, text, fg=TEXT, font=FONT, **opts):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=fg, font=font, anchor="w",
                    justify="left", padx=0, pady=1, **opts)


def button(parent, text, func, primary=False):
    return tk.Button(parent, text=text, command=func, bg=AQUA if primary else "#233d56",
                     fg=BG if primary else TEXT, font=("Segoe UI Semibold", -14), relief="flat",
                     activebackground="#9dedff", activeforeground=BG, bd=0, cursor="hand2",
                     padx=13, pady=7, highlightthickness=0)


def swatch_rgb(rgb):
    if not isinstance(rgb, list) or len(rgb) != 3 or any(type(v) is not int or not 0 <= v <= 255 for v in rgb):
        return INSET, "—"
    return "#%02x%02x%02x" % tuple(rgb), "RGB   " + "  ".join(map(str, rgb))


def ms(value):
    if type(value) not in (int, float) or not 0 <= value < 1e12:
        return "—"
    return f"{value:.1f} ms"


class Calibration:
    def __init__(self, root):
        self.root = root
        root.title("True Colour  •  JARVIS Anime Sync")
        root.configure(bg=BG)
        self.fields = {}
        content = tk.Frame(root, bg=BG, padx=24, pady=17)
        content.pack(fill="both", expand=True)
        content.columnconfigure((0, 1), weight=1, uniform="pane")
        label(content, "J A R V I S    /    A N I M E   S Y N C", AQUA, SMALL).grid(row=0, columnspan=2, sticky="ew")
        label(content, "True Colour calibration", TEXT, ("Segoe UI Semibold", -27)).grid(
            row=1, columnspan=2, sticky="ew", pady=(1, 12))
        left, right = [tk.Frame(content, bg=CARD, padx=18, pady=12) for _ in range(2)]
        left.grid(row=2, column=0, sticky="nsew", padx=(0, 7))
        right.grid(row=2, column=1, sticky="nsew", padx=(7, 0))
        tuning=tk.Frame(content,bg=BG)
        tuning.grid(row=1,column=1,sticky="e")
        for key,title,lo,hi in (("gamma","Gamma %",50,200),("hue_shift","Hue °",-30,30),("minimum","Min %",1,100)):
            field=self.fields[key]=tk.IntVar()
            label(tuning,title,SOFT,SMALL).pack(side="left",padx=4)
            tk.Spinbox(tuning,textvariable=field,from_=lo,to=hi,width=4).pack(side="left")
        self.controls(left)
        self.readings(right)
        self.notice = label(content, "", AQUA, SMALL, width=1)
        self.notice.grid(row=3, columnspan=2, sticky="ew", pady=(10, 0))
        self.next_ping = 0
        self.load()
        self.poll()
        root.update_idletasks()
        root.resizable(False, False)
        root.geometry(f"+{max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)}"
                      f"+{max(0,(root.winfo_screenheight()-root.winfo_reqheight())//2-28)}")

    def controls(self, box):
        label(box, "Screen & light", font=TITLE).pack(fill="x", pady=(0, 7))
        presets=tk.StringVar(value="Choose a preset")
        def choose(name):
            current=validate_settings({key:field.get() for key,field in self.fields.items()})
            try:
                current["region"]=[int(v.get()) for v in self.bounds]
                validate_settings(current)
            except ValueError:
                self.notice.configure(text="Check the capture bounds before applying a preset.",fg=WARN)
                return
            self.fill({**current,**PRESETS[name]})
        menu=tk.OptionMenu(box,presets,*PRESETS,command=choose)
        menu.configure(bg=INSET,fg=AQUA,activebackground=CARD,activeforeground=TEXT,
                       highlightthickness=0,relief="flat",font=SMALL)
        menu.pack(anchor="e")
        for key, title, choices in (
            ("accuracy", "Sampling detail", [("High", "high"), ("Balanced", "balanced"), ("Fast", "fast")]),
            ("black", "Black screen", [("Turn off", "off"), ("Dim to 1%", "dim")]),
        ):
            self.fields[key] = tk.StringVar()
            row = tk.Frame(box, bg=CARD)
            row.pack(fill="x", pady=4)
            label(row, title, SOFT, width=15).pack(side="left")
            for name, value in choices:
                tk.Radiobutton(row, text=name, variable=self.fields[key], value=value, indicatoron=0,
                               bg=INSET, fg=TEXT, font=SMALL, selectcolor="#14636c", activebackground="#17445c",
                               activeforeground=TEXT, relief="flat", bd=0, padx=9, pady=5,
                               highlightthickness=0, cursor="hand2").pack(side="left", padx=1)
        for key, title, low, high, suffix in (
            ("brightness", "Brightness", 1, 100, "%"), ("saturation", "Saturation", 0, 150, "%"),
            ("sensitivity", "Scene sensitivity", 0, 100, "%"), ("flicker", "Flicker suppression", 0, 100, "%"),
            ("smoothing", "Smoothing", 0, 90, "%"), ("fps", "Capture rate", 2, 30, " fps"),
        ):
            row = tk.Frame(box, bg=CARD)
            row.pack(fill="x", pady=2)
            var = self.fields[key] = tk.IntVar()
            label(row, title, SOFT, width=15).pack(side="left")
            value = label(row, "", AQUA, MONO, width=7)
            value.pack(side="right")
            var.trace_add("write", lambda *_, v=var, out=value, unit=suffix: out.configure(text=f"{v.get()}{unit}"))
            tk.Scale(row, variable=var, from_=low, to=high, orient="horizontal", bg="#529bbc",
                     activebackground=AQUA, troughcolor=INSET, showvalue=False, length=170, width=11,
                     bd=0, sliderlength=13, highlightthickness=0).pack(side="left", fill="x", expand=True, padx=(0, 10))
        label(box, "Capture bounds  ·  % from top left", font=FONT).pack(fill="x", pady=(9, 2))
        region = tk.Frame(box, bg=CARD)
        region.pack(fill="x")
        self.bounds = []
        for i, name in enumerate(("Left", "Top", "Right", "Bottom")):
            v = tk.StringVar()
            self.bounds.append(v)
            region.columnconfigure(i, weight=1)
            label(region, name, SOFT, SMALL).grid(row=0, column=i, sticky="w")
            tk.Spinbox(region, textvariable=v, from_=0, to=100, width=7, font=MONO, fg=TEXT,
                       insertbackground=AQUA, bg=INSET, buttonbackground="#b8d7e7",
                       relief="flat").grid(row=1, column=i, sticky="ew", padx=(0, 5), ipady=5)
        row=tk.Frame(box,bg=CARD)
        row.pack(fill="x",pady=3)
        self.fields["letterbox"]=tk.BooleanVar()
        tk.Checkbutton(row,text="Ignore movie bars",variable=self.fields["letterbox"],bg=CARD,fg=TEXT,
                       selectcolor=INSET,activebackground=CARD).pack(side="left")
        for key,title,lo,hi in (("night_limit","Night cap %",1,100),("red_gain","R %",60,140),
                                ("green_gain","G %",60,140),("blue_gain","B %",60,140)):
            field=self.fields[key]=tk.IntVar()
            label(row,title,SOFT,SMALL).pack(side="left")
            tk.Spinbox(row,textvariable=field,from_=lo,to=hi,width=3).pack(side="left")
        label(box, "Full screen uses 0, 0, 100, 100. Saturation at 100%\nkeeps the sampled colour unchanged.", SOFT, SMALL).pack(fill="x", pady=10)
        actions = tk.Frame(box, bg=CARD)
        actions.pack(fill="x", side="bottom")
        button(actions, "Save settings", self.save, True).pack(side="left")
        button(actions, "Defaults", lambda: self.fill({**DEFAULTS,"black":self.fields["black"].get()})).pack(side="left", padx=6)
        button(actions, "Reload", self.load).pack(side="left")

    def readings(self, box):
        label(box, "Live readings", font=TITLE).pack(fill="x")
        self.status = label(box, "", AQUA, SMALL, width=1, wraplength=355, height=2)
        self.status.pack(fill="x", pady=(2, 4))
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x")
        self.swatches = []
        for title in ("Screen centre", "Dominant colour"):
            pane = tk.Frame(row, bg=CARD)
            pane.pack(side="left", expand=True, fill="x", padx=(0, 6))
            label(pane, title, SOFT, SMALL).pack(fill="x")
            chip = tk.Frame(pane, bg=INSET, height=40)
            chip.pack(fill="x", pady=3)
            tag = label(pane, "—", font=MONO, width=19)
            tag.pack(fill="x")
            self.swatches.append((chip, tag))
        label(box, "Scene palette   /   first colour drives the tube", SOFT, SMALL).pack(fill="x")
        strip = tk.Frame(box, bg=CARD)
        strip.pack(fill="x", pady=(3, 0))
        self.palette = []
        for i in range(5):
            chip = tk.Label(strip, bg=INSET, width=8, font=("Consolas",-12), pady=5)
            chip.pack(side="left", expand=True, fill="x", padx=(0,3))
            self.palette.append(chip)
        label(box, "Zone preview only     Left     →     Centre     →     Right", SOFT, SMALL).pack(fill="x", pady=(4,0))
        tube = tk.Frame(box, bg=INSET, padx=2, pady=2)
        tube.pack(fill="x",pady=(2,0))
        self.zones = []
        for _ in range(5):
            segment = tk.Frame(tube, bg=INSET, height=18)
            segment.pack(side="left", expand=True, fill="x")
            self.zones.append(segment)
        self.hsv = label(box, "", AQUA, MONO)
        self.hsv.pack(fill="x", pady=(5, 2))
        label(box, "Last transmitted Tuya values", SOFT, SMALL).pack(fill="x")
        self.dps = label(box, "", font=MONO, width=1, wraplength=355, height=2)
        self.dps.pack(fill="x")
        self.timings = label(box, "", font=MONO, height=3)
        self.timings.pack(fill="x", pady=5)
        label(box, "Times exclude the tube’s physical response.", SOFT, SMALL).pack(fill="x")
        tk.Frame(box, bg="#25445e", height=1).pack(fill="x", pady=9)
        label(box, "Say “Start Anime Sync” in JARVIS, then show the\npatches. Compare the tube with each colour.\nSpace advances, ← goes back and Esc exits.", SOFT, SMALL).pack(fill="x")
        button(box, "Show test patches   →", self.patches).pack(side="bottom", fill="x", pady=(6, 0))

    def fill(self, prefs):
        for key, field in self.fields.items():
            field.set(prefs[key])
        for field, value in zip(self.bounds, prefs["region"]):
            field.set(value)
        self.notice.configure(text="Save to apply these settings.", fg=SOFT)

    def load(self):
        try:
            path=settings_path(SETTINGS.parent)
            data = json.loads(path.read_text("utf-8-sig")) if path.exists() else DEFAULTS
            self.fill(validate_settings(data))
            self.notice.configure(text="Only local settings are edited. Start and stop the light effect in JARVIS.", fg=SOFT)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            self.fill(DEFAULTS)
            self.notice.configure(text="Could not load saved settings. Showing defaults. Save to replace the invalid settings.", fg=WARN)

    def save(self):
        try:
            values = {key: field.get() for key, field in self.fields.items()}
            values["region"] = [int(field.get()) for field in self.bounds]
            self.fill(save_preferences(values))
            self.notice.configure(text="Saved. Anime Sync reads changes within one second while running.", fg=AQUA)
        except (TypeError, ValueError, tk.TclError):
            self.notice.configure(text="Check the region. Use whole percentages with left < right and top < bottom.", fg=WARN)
        except OSError:
            self.notice.configure(text="Could not write the local settings file. Check folder access and retry.", fg=WARN)

    def poll(self):
        if time.monotonic() >= self.next_ping:
            self.next_ping = time.monotonic() + 2
            try:
                VIEWER.touch()
            except OSError:
                pass
        try:
            data = json.loads(STATUS.read_text("utf-8-sig"))
            if not 0 <= time.time() - float(data["timestamp"]) < 5:
                raise ValueError
        except (KeyError, OSError, ValueError, TypeError, OverflowError):
            data = {}
        self.status.configure(text=str(data.get("status") or "Waiting for live Anime Sync data…")[:105],
                              fg=AQUA if data else SOFT)
        for (chip, tag), key in zip(self.swatches, ("centre_rgb", "rgb")):
            colour, text = swatch_rgb(data.get(key))
            chip.configure(bg=colour)
            tag.configure(text=text)
        colours = data.get("palette")
        if not isinstance(colours,list):
            colours = []
        for i, chip in enumerate(self.palette):
            rgb = colours[i] if i<len(colours) else None
            colour, tag = swatch_rgb(rgb)
            valid = tag != "—"
            dark = valid and .299*rgb[0]+.587*rgb[1]+.114*rgb[2]>145
            chip.configure(bg=colour,fg=BG if dark else TEXT,text=colour.upper() if valid else "")
        zones = data.get("zones")
        if not isinstance(zones,list) or len(zones)!=len(self.zones):
            zones = [None]*len(self.zones)
        for segment,rgb in zip(self.zones,zones):
            segment.configure(bg=swatch_rgb(rgb)[0])
        hsv = data.get("hsv")
        valid = isinstance(hsv, list) and len(hsv) == 3 and all(
            type(v) is int and 0 <= v <= limit for v, limit in zip(hsv, (360, 1000, 1000))
        )
        self.hsv.configure(text=f"HSV   {hsv[0]:.0f}°   {hsv[1]/10:.1f}%   {hsv[2]/10:.1f}%" if valid else "HSV   —")
        dps = data.get("dps")
        self.dps.configure(text=json.dumps(dps)[:85] if isinstance(dps, dict) else "—")
        capture, process, read, write = (ms(data.get(k+"_ms")) for k in ("capture","processing","read","write"))
        def reading(key):
            value=data.get(key)
            return str(value) if type(value) in (int,float) else "—"
        rates=f"{reading('capture_hz')} samples/s   {reading('write_hz')} writes/s   {reading('output_pct')}%"
        self.timings.configure(text=f"Capture  {capture:<11} Processing  {process}\nRead     {read:<11} Write       {write}\n{rates}")
        self.root.after(450, self.poll)

    def patches(self):
        # Unlabelled, manually advanced fields avoid contaminating black or white samples.
        view = tk.Toplevel(self.root, bg=PATCHES[0][1], cursor="none")
        view.geometry("+0+0")
        view.attributes("-fullscreen", True)
        stripes = [tk.Frame(view) for _ in range(4)]
        index = 0
        changed = time.monotonic()

        def step(delta):
            nonlocal index, changed
            now = time.monotonic()
            if now - changed < .4:
                return
            changed = now
            index = max(0, index + delta)
            if index == len(PATCHES):
                view.destroy()
                return
            name, colour, *other = PATCHES[index]
            view.configure(bg=colour)
            view.title(name)
            for stripe in stripes:
                stripe.place_forget()
            if len(other)==1:
                stripes[0].configure(bg=other[0])
                stripes[0].place(relx=.70, rely=0, relwidth=.30, relheight=1)
            elif other:
                for i, (stripe, shade) in enumerate(zip(stripes,other),1):
                    stripe.configure(bg=shade)
                    stripe.place(relx=i/5, rely=0, relwidth=.2, relheight=1)

        for event in ("<Right>", "<space>", "<Button-1>"):
            view.bind(event, lambda _: step(1))
        view.bind("<Left>", lambda _: step(-1))
        view.bind("<Escape>", lambda _: view.destroy())
        view.focus_set()


if __name__ == "__main__":
    window = tk.Tk()
    Calibration(window)
    try:
        window.mainloop()
    finally:
        for path in (VIEWER, STATUS):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

