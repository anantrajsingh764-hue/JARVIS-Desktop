"""Small verified local plans. No generative text or desktop keystrokes."""
import re, time, sqlite3, uuid, subprocess
from pathlib import Path

def study_answer(q):
    if not re.search(r'mock|mistake|progress|revise|study today|study summary',q):return None
    from ..tools import study
    mistake=re.fullmatch(r"(?:record|log) (?:a )?(conceptual|calculation|misreading|formula recall|time management|unattempted) mistake in (physics|chemistry|mathematics) (.{1,80})",q)
    if mistake:
        result=study.study_log_mistake(mistake[2].title(),mistake[3],mistake[1].replace(" ","_"))
        return "Recorded "+mistake[1]+" mistake in "+mistake[3] if isinstance(result,dict) else str(result)
    m=re.fullmatch(r"(?:record|log|save) (?:my )?(physics|chemistry|maths?|mathematics) mock(?: test)? score (?:as |of )?(-?\d+(?:\.\d+)?)(?:/(\d+))?",q)
    if m:
        sub=m[1].title() if not m[1].startswith("math") else "Mathematics"
        score=float(m[2])
        maximum=int(m[3] or 100)
        if not 1<=maximum<=1000 or not -maximum<=score<=maximum:return "Please check the score and maximum."
        result=study.study_log_mock(sub+" mock",score,maximum,**{("maths" if sub=="Mathematics" else sub.lower()):round(100*score/maximum,2)})
        if not isinstance(result,dict) or not any(x.get("id")==result["id"] for x in study.snapshot()["recent_mocks"]):return "Could not verify saved score."
        return f"Recorded {sub} {score:g}/{maximum}."+(" I used the standard 100-mark subject scale." if not m[3] else "")
    m=re.fullmatch(r"show (?:my )?(physics|chemistry|maths?|mathematics) progress",q)
    if m:
        sub=m[1].title() if not m[1].startswith("math") else "Mathematics"
        d=study.snapshot()["by_subject"][sub]
        avg=d.get("mock_avg_pct")
        return f"{sub}: {d['minutes_total']} recorded minutes, {d['pending_tasks']} pending tasks. "+(f"Mean subject score {avg}%." if avg is not None else "No subject scores saved.")
    if q in ("compare my last three mock tests","compare my last 3 mocks","compare my last three mocks","what mistakes did i make in my previous mock"):
        rows=study.snapshot()["recent_mocks"][-3:]
        if not rows:return "No saved mocks yet."
        if "mistakes" in q:
            return "Last mock weak chapters: "+(", ".join(rows[-1].get("weak_chapters") or []) or "none recorded. No per-question record available.")
        return "Oldest first: "+"; ".join(f"{m['name']} {m['score']:g}/{m['max_score']:g} ({m['percent']}%)" for m in rows)
    if q in ("what should i revise today","show my study progress and suggest today's priorities","what should i study today"):
        d=study.snapshot()
        choices=list(dict.fromkeys(d["weak_chapters"]+[r["chapter"] for r in sorted(d["pending_tasks"],key=lambda x:x.get("due_date") or "9999")]))
        return f"Today {d['today_minutes']} of {d['daily_goal_minutes']} minutes. "+("Review "+", ".join(choices[:3]) if choices else "No pending chapters or weak topics recorded.")
    if q in ("show my weekly progress","weekly study summary"):
        report=study.study_weekly_report()
        return "Last seven days: "+", ".join(f"{s} {n} minutes" for s,n in report["by_subject_minutes"].items())

def launch(c,name,stage,cancelled,checklist=False):
    from .. import winapi,config
    from ..tools import apps
    app="Apple Music" if name=="apple" else "Notepad"
    exe=app.lower().replace(" ","")+".exe"
    suffix=""
    if checklist:
        from ..tools import study
        folder=config.DATA/"checklists"
        folder.mkdir(exist_ok=True,parents=True)
        f=folder/("Revision-"+uuid.uuid4().hex[:8]+".txt")
        stage("Saving revision checklist")
        d=study.snapshot()
        txt="Revision checklist\n\n"+"\n".join("[ ] "+item for item in ([t["subject"]+" - "+t["chapter"] for t in d["pending_tasks"]] or ["Physics","Chemistry","Mathematics"]))
        if cancelled():return "Cancelled."
        with f.open("x",encoding="utf-8") as out:out.write(txt)
        if f.read_text(encoding="utf-8")!=txt:return "Checklist file verification failed."
        suffix="Saved "+str(f)+". "
    if cancelled():return suffix+"Cancelled."
    stage("Opening "+app)
    try:
        if checklist:subprocess.Popen(["notepad.exe",str(f)])
        else:apps.open_app(app)
    except Exception:return suffix+"Could not launch "+app+"."
    stage("Verifying "+app+" window")
    for _ in range(20):
        if cancelled():return suffix+"Stopped checking."
        match=next((w for w in winapi.list_windows() if w.process.lower()==exe and (not checklist or f.stem in w.title)),None)
        if match:
            c.db.set_working("verified_open",app,ttl_s=86400)
            return suffix+app+" window detected."
        time.sleep(.15)
    return suffix+"Could not verify the "+app+" window."

def backup(db,restore=False):
    path=db._resolve_path()
    folder=path.parent/"Cortex61-backups"
    folder.mkdir(exist_ok=True)
    with db._lock,db._connect() as c:
        if restore:
            files=sorted(folder.glob("memory-*.sqlite"))
            if not files:return "No local snapshot found."
            src=sqlite3.connect(files[-1].as_uri()+"?mode=ro",uri=True)
            try:
                if src.execute("pragma integrity_check").fetchone()[0]!="ok":raise ValueError()
                src.execute("select id from semantic_memory limit 1")
                # Only restore memory tiers. Keep current security and permission settings.
                c.execute("attach database ? as old",(str(files[-1]),))
                c.execute("begin immediate")
                for table in ("working_memory","episodic_memory","semantic_memory","procedural_memory","prospective_memory"):
                    c.execute("delete from main."+table)
                    c.execute("insert into main."+table+" select * from old."+table)
                c.commit()
            finally:src.close()
            return "Restored five memory tiers from "+files[-1].name
        dest=folder/f"memory-{time.time_ns()}.sqlite"
        dst=sqlite3.connect(dest)
        try:
            c.backup(dst)
            if dst.execute("pragma integrity_check").fetchone()[0]!="ok":raise ValueError()
        finally:dst.close()
        return "Saved local database backup in "+str(folder)


def daily_backup(db):
    """Snapshot once per local date. Publish only a closed, checked SQLite file."""
    from datetime import date
    from contextlib import closing
    import tempfile
    path=db._resolve_path()
    if not db.enabled or not path.is_file():
        return
    folder=path.parent/"Cortex-daily-backups"
    folder.mkdir(exist_ok=True)
    dest=folder/(date.today().isoformat()+".sqlite")
    if dest.exists():
        return
    with tempfile.NamedTemporaryFile(dir=folder,suffix=".tmp",delete=False) as temp:
        partial=Path(temp.name)
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as source, closing(sqlite3.connect(partial)) as dst:
            source.backup(dst,pages=128,sleep=.1)
            if dst.execute("pragma quick_check").fetchone()[0]!="ok":
                raise ValueError("Daily backup failed integrity check")
        partial.replace(dest)
        snapshots=sorted(p for p in folder.glob("*.sqlite") if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.sqlite",p.name))
        for expired in snapshots[:-7]:
            expired.unlink(missing_ok=True)
    finally:
        partial.unlink(missing_ok=True)

