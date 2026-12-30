"""
Where the server listens and where it keeps its data, from environment variables or .env. Without any of them everything is as on a
laptop: 127.0.0.1:8000 and pulse.db in this folder.

    PULSE_HOST, PULSE_PORT   address to listen on (used by serve.py)
    PULSE_DB                 path of the database; backups go to a "backups" folder beside it
    ALLOWED_ORIGINS          other web addresses whose pages may use this server, comma separated
    REVIEW_KEY, SYNC_KEY     secret words for changing data and for "Sync now". Required when the host is not this computer
"""
import os, re, sqlite3, sys, logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("settings")
HERE = os.path.dirname(os.path.abspath(__file__))
HOST = os.getenv("PULSE_HOST") or "127.0.0.1"
PORT = int(os.getenv("PULSE_PORT") or 8000)
DB = os.path.abspath(os.getenv("PULSE_DB") or os.path.join(HERE, "pulse.db"))
ORIGINS = [o.strip().rstrip("/") for o in (os.getenv("ALLOWED_ORIGINS") or "http://127.0.0.1:8000,http://localhost:8000").split(",") if o.strip()]
KEEP_BACKUPS = 7

def _hour(name, default, low=0):
    try:
        return min(23, max(low, int(os.getenv(name) or default)))
    except ValueError:
        log.warning("%s is not a number; using %d", name, default)
        return max(low, default)

# The daily cycle, Chennai time. The report of a date runs from DAY_START that day to DAY_START the next; FETCH_HOUR reads it, PUBLISH_HOUR shows it
DAY_START = _hour("DAY_START", 6)
FETCH_HOUR = _hour("FETCH_HOUR", 6, DAY_START)           # not before the day has ended
PUBLISH_HOUR = _hour("PUBLISH_HOUR", 9, FETCH_HOUR)
NEW_READING = os.getenv("NEW_READING") == "1"           # the new way of reading posts (reading.py): off until it is measured on the checked posts
PUBLISH_CONFIRMED_ONLY = os.getenv("PUBLISH_CONFIRMED_ONLY") == "1"      # off until CUMTA decides who reviews and when


def is_local(host):
    return host in ("localhost", "::1", "[::1]") or bool(re.fullmatch(r"127\.\d+\.\d+\.\d+", host or ""))


def listening_on(argv=None):
    """The address uvicorn was told to use: its own --host option, else our setting."""
    argv = sys.argv if argv is None else argv
    for i, a in enumerate(argv):
        if a == "--host" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--host="):
            return a.split("=", 1)[1]
    return os.getenv("UVICORN_HOST") or HOST


def check(host=None):
    """Refuse to open the dashboard to other computers while anyone could change its data."""
    host = host or listening_on()
    missing = [k for k in ("REVIEW_KEY", "SYNC_KEY") if not (os.getenv(k) or "").strip()]
    if not is_local(host) and missing:
        raise SystemExit(f"Not started: the host is {host}, so other computers could reach this server, but {' and '.join(missing)} "
                         f"{'is' if len(missing) == 1 else 'are'} not set. Set a long secret word for each, or use 127.0.0.1.")


def origin_ok(origin, host):
    """May a page from `origin` change data here? Pages served by this server itself may, and those listed in ALLOWED_ORIGINS."""
    return not origin or origin.rstrip("/") in ORIGINS or urlparse(origin).netloc == host


_lock = None

def only_one(db=None):
    """The scheduler and SQLite live inside the server process, so a second one on the same database would fetch and count everything twice."""
    global _lock
    f = open((db or DB) + ".lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise SystemExit("Not started: another server process already uses this database. Run one process only (no --workers).")
    _lock = f                                            # held until the process ends


def daily_backup(db=None, now=None):
    """One copy a day in backups/, the newest 7 kept. Copies made by hand, under other names, are never touched. -> path, or None when today's exists"""
    db = db or DB
    folder = os.path.join(os.path.dirname(db), "backups")
    day = (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    path = os.path.join(folder, f"daily_{day}.db")
    if os.path.exists(path) or not os.path.exists(db):
        return None
    os.makedirs(folder, exist_ok=True)
    a, b = sqlite3.connect(db, timeout=30), sqlite3.connect(path + ".part")
    try:
        a.backup(b)
        ok = b.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        a.close(); b.close()
    if ok != "ok":                                       # an unreadable copy must not push out a good one
        os.remove(path + ".part")
        raise RuntimeError(f"the copy failed its check: {ok}")
    os.replace(path + ".part", path)
    for old in sorted(f for f in os.listdir(folder) if re.fullmatch(r"daily_\d{4}-\d\d-\d\d\.db", f))[:-KEEP_BACKUPS]:
        os.remove(os.path.join(folder, old))
    log.info("daily backup written: %s", path)
    return path


def backup_forever(stop):
    while True:
        try:
            daily_backup()
        except Exception as e:
            log.warning("daily backup failed: %s", e)
        if stop.wait(3600):
            return
