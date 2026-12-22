"""Read only verified YPT Day totals. Never launch, wake or touch the tablet."""
import datetime as dt
import json
import logging
import os
import re
import threading
import uuid
from .. import config
from . import ypt

_DATE = re.compile(r"(?:(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?(?:(\d{4})[-./])?(\d{1,2})[-./](\d{1,2})", re.I)
_LOCK = threading.RLock()
_enabled = None
_last_seen = {}
_log = logging.getLogger(__name__)


def _seconds(label):
    h, m, s = map(int, label.split(':'))
    return h * 3600 + m * 60 + s


def clock(seconds):
    return f"{seconds//3600}:{seconds//60%60:02}:{seconds%60:02}"


def parse_day(nodes, today):
    if ypt._log_dialog(nodes) or any(n.label in ('Timer','Current focus time') for n in nodes):
        return None
    rows = ypt._day_rows(nodes)
    if not rows:
        return None
    top = min(row.bounds[1] for row in rows)
    above = [n.label for n in nodes if n.bounds[3] <= top]
    dates = [m for s in above if (m := _DATE.fullmatch(s))]
    totals = [s for s in above if re.fullmatch(ypt.CLOCK, s)]
    if len(dates) != 1 or len(totals) != 1:
        return None
    weekday, yr, month, day = dates[0].groups()
    if (int(yr or today.year), int(month), int(day)) != (today.year,today.month,today.day):
        return None
    if weekday and weekday.lower() != 'mon tue wed thu fri sat sun'.split()[today.weekday()]:
        return None
    subjects = {}
    seen = set()
    for row in rows:
        name, value = row.label.rsplit(' ',1)
        name = name.casefold()
        if name in seen:
            return None
        seen.add(name)
        key = {'maths':'Mathematics','mathamatics':'Mathematics','mathematics':'Mathematics',
               'math':'Mathematics','physics':'Physics','chemistry':'Chemistry'}.get(name,'Other')
        subjects[key] = subjects.get(key,0) + _seconds(value)
    total = _seconds(totals[0])
    if total > 86400 or sum(subjects.values()) != total:
        return None
    return subjects


def _path():
    return config.DATA / 'ypt_days_632.json'


def _load():
    path = _path()
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict):
        raise ValueError('Invalid YPT daily archive')
    for date, item in data.items():
        dt.date.fromisoformat(date)
        if not isinstance(item,dict) or not isinstance(item.get('seconds'),dict) or not isinstance(item.get('at'),str):
            raise ValueError('Invalid YPT record')
        if not all(isinstance(v,int) and 0 <= v <= 86400 for v in item['seconds'].values()):
            raise ValueError('Invalid YPT duration')
    return data


def save_day(nodes, now):
    values = parse_day(nodes, now.date())
    if values is None:
        return None
    key, at = now.date().isoformat(), now.strftime('%H:%M:%S')
    with _LOCK:
        data = _load()
        before = data.get(key,{}).get('seconds')
        # A stale refresh must not erase time already seen today.
        if before and sum(before.values()) > sum(values.values()):
            return None
        if before != values:
            data[key] = {'seconds': values, 'at': at}
            path = _path()
            path.parent.mkdir(exist_ok=True,parents=True)
            tmp = path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
            try:
                tmp.write_text(json.dumps(data,sort_keys=True),encoding='utf-8')
                os.replace(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
        _last_seen[key] = at
        return sum(values.values())


def records():
    with _LOCK:
        try:
            data = _load()
        except (OSError, ValueError, TypeError):
            _log.warning('Cannot read YPT totals. Existing records left untouched.')
            return {}
        for date, item in data.items():
            item['at'] = _last_seen.get(date,item['at'])
        return data


def sessions(data):
    # Project one daily record per subject, without appending to the local session history.
    result=[]
    for date, entry in sorted(data.items()):
        values = entry['seconds']
        mins = {k:v//60 for k,v in values.items()}
        # Keep the integer report consistent with the total across short subjects.
        extra = sum(values.values())//60 - sum(mins.values())
        for k in sorted(values,key=lambda k:(-(values[k]%60),k))[:extra]:
            mins[k]+=1
        for name, seconds in values.items():
            if seconds:
                result.append(dict(id=f'ypt-{date}-{name}',source='ypt',date=date,subject=name,
                                   topic='YPT',minutes=mins[name],seconds=seconds,
                                   ts=dt.datetime.fromisoformat(date+'T'+entry['at']).timestamp()))
    return result


def observe(nodes):
    if _enabled is None or not _enabled():
        return None
    try:
        return save_day(nodes, dt.datetime.now())
    except Exception as exc:
        _log.warning('YPT totals unavailable (%s)',type(exc).__name__)
        return None


def _foreground(adb, serial):
    for args, marker in [(('window','windows'),'mCurrentFocus='),(('activity','activities'),'ResumedActivity')]:
        text = ypt._run(adb,'-s',serial,'shell','dumpsys',*args)
        lines = [line for line in text.splitlines() if marker in line]
        if lines:
            return len(lines)==1 and ypt.PACKAGE+'/' in lines[0]
    return False


def sync():
    if _enabled is None or not _enabled():
        return 'YPT sync unavailable.'
    if not ypt._CONTROL.acquire(blocking=False):
        return 'YPT is busy. Sync will retry.'
    try:
        adb = ypt._adb_path()
        serial = ypt._find_transport(adb)
        if not serial:
            return 'Tablet offline.'
        if _foreground(adb,serial):
            nodes = ypt._read(adb,serial)
            total = observe(nodes)
            if total is not None:
                return 'YPT synced. '+clock(total)+' today.'
        return "Show today's full YPT Day view and retry."
    except ypt.YPTError as exc:
        return str(exc)
    except Exception as exc:
        _log.warning('YPT sync skipped (%s)',type(exc).__name__)
        return 'YPT sync unavailable.'
    finally:
        ypt._CONTROL.release()


def start(halt, allowed):
    global _enabled
    if _enabled is not None:
        return
    def can_read():
        try:
            return not halt.is_set() and allowed()
        except Exception:
            return False
    _enabled = can_read
    def loop():
        while not halt.is_set():
            sync()
            if halt.wait(60):
                break
    threading.Thread(target=loop, name='ypt-day-sync',daemon=True).start()

=== FILE: engine63\tools\__init__.py ===