"""
Hosted read-only demo support (Vercel). Normal runs on your own machine never use any of this.

A demo package contains a file called DEMO_MODE (its content is the moment the snapshot was taken) and demo.db, a copy of the
database. In that mode the app opens the copy read-only, treats "now" as the snapshot moment, starts no collectors, and serves
the live lookups (rain, traffic speed, ward and road) from values saved in the snapshot, so a hosted page never shows
today's weather against an old incident. See make_vercel_demo.py.
"""
import os, json, sqlite3
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
MARKER = os.path.join(HERE, "DEMO_MODE")
DEMO = os.path.exists(MARKER)
DEMO_DB = os.path.join(HERE, "demo.db")
SNAPSHOT_AT = open(MARKER, encoding="utf-8").read().strip() if DEMO else None


def rain_key(lat, lon):
    return f"{round(lat, 2)},{round(lon, 2)}"


def flow_key(lat, lon):
    return f"{round(lat, 3)},{round(lon, 3)}"


def road_key(lat, lon, reach):
    return f"{round(lat, 4)},{round(lon, 4)},{reach}"


def get(kind, key):
    """The value saved for this lookup when the snapshot was made, or None."""
    con = sqlite3.connect(f"file:{DEMO_DB}?mode=ro&immutable=1", uri=True)
    try:
        r = con.execute("SELECT value FROM demo_context WHERE kind=? AND key=?", (kind, key)).fetchone()
        return json.loads(r[0]) if r else None
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()


def freeze_clock(*modules):
    """Make datetime.now() inside the given modules return the snapshot moment, so 'active in the last 3 hours' means as of then."""
    moment = datetime.fromisoformat(SNAPSHOT_AT.replace("Z", "+00:00"))

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)

    for m in modules:
        m.datetime = FrozenDatetime
