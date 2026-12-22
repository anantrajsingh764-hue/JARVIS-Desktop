"""Two hours of synthetic backend tasks with a real, input-free worker heartbeat."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import psutil

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/"backend"))
import jarvis
jarvis.__path__=[str(here/"engine63"),*jarvis.__path__]
from jarvis.fusion.orchestrator import FusionOrchestrator
from jarvis.fusion.opensky_client import OpenskyClient
from jarvis.fusion import verification
from jarvis.fusion.desktop_lock import DESKTOP_LOCK

class Fixture:
    available=connected=True
    def call(self,method,params):
        assert method in ("observe","cancel")
        return {"ok":True,"image_b64":base64.b64encode(b"synthetic fixture").decode()}

def sample(p):
    cpu=p.cpu_times()
    return dict(rss_mb=round(p.memory_info().rss/1048576,2),handles=p.num_handles(),
                cpu_s=round(cpu.user+cpu.system,4),pid=p.pid)

def main(duration,output):
    client=OpenskyClient()
    fusion=FusionOrchestrator(SimpleNamespace(vision=lambda data,prompt:"Synthetic question",cortex=None),
                              client=OpenskyClient(transport=Fixture()))
    backend=psutil.Process()
    start=time.monotonic()
    results=dict(started=time.strftime("%Y-%m-%d %H:%M:%S"),duration_s=duration,cycles=0,errors=[],reconnections=0,samples=[])
    last=-60
    def save():
        results["actual_s"]=round(time.monotonic()-start,2)
        temp=output.with_suffix(".tmp")
        temp.write_text(json.dumps(results,indent=2))
        temp.replace(output)
    try:
        while True:
            elapsed=time.monotonic()-start
            try:
                if elapsed>=duration/2 and not results["reconnections"]:
                    client._proc.stdin.close()
                    client._proc.wait(5)
                    assert client.ping().get("ok")
                    results["reconnections"]+=1
                if results["cycles"]%5==0:
                    assert client.ping().get("ok")
                result=fusion.run_task("Read this visible question",read_only=True)
                assert result["status"]=="Analyzed" and not result["verified"]
                verification.verify(dict(change="next",number=5,subject="physics",previous="old text"),
                                    dict(observed_change="next",current_question=5,current_excerpt="new question",
                                         subject="Physics",status="done",evidence="Question 5"))
                if not results["cycles"]%9:
                    fusion.cancel()
                assert not DESKTOP_LOCK.snapshot().get("owner")
                results["cycles"]+=1
                if elapsed-last>=59.95 or elapsed>=duration:
                    results["samples"].append(dict(elapsed_s=round(elapsed,2),backend=sample(backend),
                                                   worker=sample(psutil.Process(client._proc.pid))))
                    last=elapsed
                    save()
            except Exception as e:
                results["errors"].append([round(elapsed,1),type(e).__name__])
                save()
                if len(results["errors"])>=3:
                    raise
            if elapsed>=duration:
                break
            time.sleep(min(2,max(0,duration-(time.monotonic()-start))))
    finally:
        worker=client._proc
        client.close()
        results["worker_closed"]=bool(worker and worker.poll() is not None)
        save()
    assert results["worker_closed"] and not results["errors"] and results["actual_s"]>=duration

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as profile:
        os.environ["FUSION632_PROFILE"]=profile
        smoke="--smoke" in sys.argv
        main(6 if smoke else 7200,here/("smoke632.json" if smoke else "endurance632.json"))


