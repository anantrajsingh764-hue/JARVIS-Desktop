"""Windows Calculator Standard mode via targeted UI Automation. Never type or click."""
import re
import subprocess
import time
from .verification import require

REQUEST = re.compile(r"(?=.*\bcalculator\b).*?\b(\d{1,8})\s*(?:[x×*]|times|multiplied by)\s*(\d{1,8})\b", re.I)


def calculate(match, cancelled, stage):
    import uiautomation as auto
    from jarvis import winapi
    def check():
        if cancelled():
            raise InterruptedError("Cancelled.")
    def current():
        w = winapi.foreground_window()
        if not w:
            return None
        proc = w.process.casefold().removesuffix(".exe")
        if proc in ("calculatorapp","calculator","win32calc") or (
                proc == "applicationframehost" and w.title.casefold() == "calculator"):
            return w
    check()
    stage("Executing")
    with auto.UIAutomationInitializerInThread():
        w = current()
        if not w:
            from pathlib import Path
            import os
            subprocess.Popen([str(Path(os.environ["SystemRoot"])/"System32"/"calc.exe")])
            for _ in range(40):
                check()
                time.sleep(.1)
                w = current()
                if w:
                    break
        require(w, "Calculator foreground could not be verified.")
        root = auto.ControlFromHandle(w.hwnd)
        def guard():
            check()
            active = current()
            require(active and active.hwnd == w.hwnd and active.pid == w.pid, "Calculator lost focus.")
        def control(key):
            guard()
            c = root.Control(AutomationId=key,searchDepth=16)
            require(c.Exists(1,.05) and c.IsEnabled and not c.IsOffscreen, "Calculator control unavailable. Use Standard mode.")
            return c
        display = control("CalculatorResults")
        def read():
            guard()
            return re.sub(r"[,\s\u200e\u200f]", "", re.sub(r"^[^\d+\-−.]+","",display.Name))
        require(read()=="0", "Clear Calculator first to preserve the previous calculation.")
        pending = root.Control(AutomationId="CalculatorExpression",searchDepth=16)
        require(pending.Exists(.6,.05) and not re.search(r"\d",pending.Name), "Clear the pending expression first.")
        a,b = match.groups()
        for key in [*a,"multiplyButton",*b,"equalButton"]:
            button = control("num"+key+"Button" if key.isdecimal() else key)
            guard()
            button.GetInvokePattern().Invoke()
        stage("Executed")
        stage("Verifying")
        expected = str(int(a)*int(b))
        for _ in range(12):
            check()
            expression = re.sub(r"[\s,\u200e\u200f]", "",pending.Name)
            if read()==expected and re.search(rf"(?<!\d){int(a)}[×x*]{int(b)}=(?!\d)",expression):
                return f"Calculator shows {int(a)} × {int(b)} = {expected}."
            time.sleep(.08)
        raise ValueError("Calculator display verification failed.")


