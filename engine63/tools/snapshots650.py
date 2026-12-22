"""Local opt-in rotating study and lighting snapshots. Do not include device secrets."""
from datetime import date
from pathlib import Path
import json, os, tempfile, zipfile
from . import true_colour

def snapshot(directory,weekly=False,keep=7):
    today=date.today()
    folder=directory/"Fusion650-backups"
    folder.mkdir(exist_ok=True)
    period="weekly" if weekly else "daily"
    stamp=today.strftime("%G-W%V" if weekly else "%Y-%m-%d")
    dest=folder/f"{period}-{stamp}.zip"
    if dest.exists():
        return
    files=[directory/name for name in ("study.json","cortex_jee.json","ypt_days_632.json","lighting_plus_633.json")]
    files.append(true_colour.settings_path(directory))
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        partial=Path(tmp.name)
    try:
        with zipfile.ZipFile(partial,"w",zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                if not path.is_file() or path.is_symlink():
                    continue
                raw=path.read_bytes()
                json.loads(raw)
                archive.writestr(path.name,raw)
        with zipfile.ZipFile(partial) as archive:
            if not archive.namelist():
                return
            if archive.testzip():
                raise ValueError("Backup integrity check failed")
        os.replace(partial,dest)
        for expired in sorted(folder.glob(period+"-*.zip"))[:-max(1,min(90,keep))]:
            expired.unlink(missing_ok=True)
    finally:
        partial.unlink(missing_ok=True)

