"""Offline installation check. Does not start audio, network services or input."""
import importlib.util
import os
from pathlib import Path
import shutil
import sys

def inspect(package):
    errors=[]
    for item in ("Jarvis-Fusion-6.5.1.exe","backend/jarvis/app.py","backend/jarvis/voice/listener.py",
                 "backend/jarvis/voice/tts.py","backend/jarvis/monitor.py","engine63/fusion/verification.py",
                 "engine63/fusion/calculator.py","engine63/fusion/opensky_worker.js","engine63/fusion/orchestrator.py",
                 "engine63/fusion/opensky_client.py","engine63/brain/brain.py","engine63/brain/scheduler62.py",
                 "engine63/brain/llm.py","engine63/brain/meter61.py","engine63/cortex/runtime_core.py",
                 "engine63/tools/lighting_plus.py","engine63/tools/scene_sync.py","engine63/tools/true_colour.py",
                 "engine63/tools/system.py","engine63/tools/lighting.py","engine63/tools/productivity.py","../jarvis-mark-ii-main/main.py","../jarvis-mark-ii-main/settings.toml"):
        if not (package/item).is_file():
            errors.append(item)
    for module in ("psutil","numpy","requests","PIL","mss","uiautomation","sounddevice","edge_tts","win32com","faster_whisper"):
        if not importlib.util.find_spec(module):
            errors.append(module)
    if sys.version_info<(3,11):
        errors.append("Python 3.11+")
    return errors

if __name__=="__main__":
    missing=inspect(Path(__file__).resolve().parent)
    if missing:
        print("[ERROR] Missing components: "+", ".join(missing))
        sys.exit(1)
    source=Path(os.environ.get("OPENSKY_SOURCE_DIR") or Path.home()/"Opensky-source")
    if not (shutil.which("node") or Path(r"C:\Program Files\nodejs\node.exe").is_file()) or not (
            (source/"node_modules/koffi").is_dir() and (source/"app/headless/runner.js").is_file()):
        print("[WARN] Opensky dependency unavailable. Desktop navigation may be unavailable.")
    print("FUSION 6.5.1 core dependencies present.")


