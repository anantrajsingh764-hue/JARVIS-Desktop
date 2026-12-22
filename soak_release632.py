"""Isolated packaged backend and worker endurance. No live user session or AI required."""
from pathlib import Path
import base64, json, os, queue, subprocess, sys, tempfile, threading, time
import psutil

src=Path(__file__).resolve().parent
release=src.parent/"Deployment-6.3.2-Fusion"
exe=release/"Jarvis-Fusion-6.3.2.exe"
sys.path.insert(0,str(release/"backend"))
import jarvis
jarvis.__path__=[str(release/"engine63"),*jarvis.__path__]
from jarvis.fusion.opensky_client import OpenskyClient
from jarvis.fusion.orchestrator import FusionOrchestrator
from types import SimpleNamespace

class Fixture:
    available=connected=True
    def call(self,method,params):
        assert method in ("observe","cancel")
        return dict(ok=True,image_b64="RklYVFVSRQ==")

class Backend:
    def __init__(self,folder):
        self.events=queue.Queue()
        self.folder=folder
        self.p=None
    def start(self):
        self.events=queue.Queue()
        boot="import base64,sys;exec(compile(base64.b64decode(sys.stdin.buffer.readline()),'<orb>','exec'))"
        self.p=subprocess.Popen([sys.executable,"-B","-u","-X","utf8","-c",boot,"--orb-test","--isolated632"],
            env={**os.environ,"ORB_DESKTOP_EXE":str(exe),"FUSION632_OWNER":str(os.getpid())},cwd=self.folder,
            creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        # Isolated profile, disabled microphone, no network. Only deterministic time/date.
        safety=b"""import sys
def no_external(k,a):
    if k=='socket.connect': raise PermissionError('Offline only')
sys.addaudithook(no_external)
"""
        self.p.stdin.write(base64.b64encode(safety+(src/"bridge.py").read_bytes())+b"\n")
        self.p.stdin.flush()
        def reader(pipe):
            for line in pipe:
                if line.startswith(b"@orb@"):
                    self.events.put(json.loads(line[5:]))
        threading.Thread(target=reader,args=(self.p.stdout,),daemon=True).start()
        self.expect("ready")
        children=[p for p in psutil.Process(self.p.pid).children() if p.name().lower()=="python.exe"]
        self.process=children[0] if children else psutil.Process(self.p.pid)
    def post(self,kind,**data):
        self.p.stdin.write(json.dumps(dict(kind=kind,**data)).encode()+b"\n")
        self.p.stdin.flush()
    def expect(self,kind):
        for _ in range(12):
            event=self.events.get(timeout=25)
            if event["type"]==kind:
                return event
            if event["type"] in ("fatal","stopped","busy"):
                raise RuntimeError("Backend closed")
        raise AssertionError("Missing event")
    def stop(self,eof=False):
        if self.p is None:
            return
        try:
            if self.p.poll() is None:
                if not eof:self.post("quit")
                self.p.stdin.close()
                assert self.p.wait(10)==0
            if self.process.is_running():
                self.process.wait(3)
            assert not self.process.is_running()
        finally:
            if self.p.poll() is None:
                self.p.terminate()
            self.p.stdout.close()

def record(p):
    t=p.cpu_times()
    return dict(pid=p.pid,rss_mb=round(p.memory_info().rss/1048576,3),handles=p.num_handles(),cpu_s=t.user+t.system)

def run(folder,duration):
    (folder/"orb-check.flag").touch()
    out=src/("release_soak.json" if duration==7200 else "release_probe.json")
    worker=OpenskyClient()
    backend=Backend(folder)
    sim=FusionOrchestrator(SimpleNamespace(vision=lambda im,p:"Fixture only",cortex=None),client=OpenskyClient(transport=Fixture()))
    result=dict(started=time.strftime("%Y-%m-%d %H:%M:%S"),cycles=0,commands=0,exceptions=[],restarts=0,samples=[])
    def save():
        result["elapsed"]=round(time.monotonic()-start,2)
        tmp=out.with_suffix(".tmp")
        tmp.write_text(json.dumps(result,indent=1),"utf8")
        tmp.replace(out)
    def sample():
        result["samples"].append(dict(t=round(time.monotonic()-start,2),backend=record(backend.process),
                                   worker=record(psutil.Process(worker._proc.pid))))
        save()
    start=time.monotonic()
    try:
        backend.start()
        assert worker.ping()["ok"]
        start=time.monotonic()
        last=-100
        while True:
            elapsed=time.monotonic()-start
            if elapsed>=duration/2 and result["restarts"]==0:
                sample()
                backend.stop(eof=True)
                worker._proc.stdin.close()
                worker._proc.wait(5)
                backend.start()
                assert worker.ping()["ok"]
                result["restarts"]=1
                sample()
            backend.post("ping")
            backend.expect("pong")
            assert worker.ping().get("ok")
            assert sim.run_task("Read the visible question",read_only=True)["status"]=="Analyzed"
            if result["cycles"]%3==0:
                backend.post("chat",text=("time","date")[result["commands"]%2],speak=False)
                assert backend.expect("reply")["text"].startswith("It's ")
                result["commands"]+=1
            result["cycles"]+=1
            if elapsed-last>=59.9 or elapsed>=duration:
                sample()
                last=elapsed
            if elapsed>=duration:break
            time.sleep(min(5,max(0,duration-(time.monotonic()-start))))
    except Exception as err:
        result["exceptions"].append(type(err).__name__)
        raise
    finally:
        w=worker._proc
        worker.close()
        result["worker_closed"]=w is not None and w.poll() is not None
        try:
            backend.stop()
            result["backend_closed"]=True
        finally:save()

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder),7200 if "--full" in sys.argv else 10)


