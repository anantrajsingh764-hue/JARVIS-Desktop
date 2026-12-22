"""Shows a big screen number on every monitor (like Windows 'Identify').

Run as:  python -m jarvis.identify "[[1, x, y, w, h, primary], ...]" 3
"""
import json
import sys


def main() -> None:
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    import tkinter as tk

    screens = json.loads(sys.argv[1])
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 3
    root = tk.Tk()
    root.withdraw()
    for idx, x, y, w, h, primary in screens:
        size = max(160, min(w, h) // 3)
        win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        try:
            win.attributes("-alpha", 0.88)
        except Exception:
            pass
        bw, bh = int(size * 1.15), int(size * 1.35)
        win.geometry(f"{bw}x{bh}+{x + (w - bw) // 2}+{y + (h - bh) // 2}")
        frame = tk.Frame(win, bg="#04121a", highlightbackground="#00e5ff", highlightthickness=4)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=str(idx), fg="#00e5ff", bg="#04121a",
                 font=("Segoe UI", int(size * 0.55), "bold")).pack(expand=True)
        tk.Label(frame, text=f"SCREEN {idx}" + ("  ·  MAIN" if primary else ""), fg="#9befff", bg="#04121a",
                 font=("Segoe UI", max(12, size // 12), "bold")).pack(pady=(0, size // 10))
    root.after(int(seconds * 1000), root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()

