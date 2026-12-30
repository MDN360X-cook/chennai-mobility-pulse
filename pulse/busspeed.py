"""
How fast MTC buses moved, stretch by stretch (from one stop to the next). Source: reclaim.city, a small volunteer service that follows the
buses' GPS. Licence CC BY 4.0, so readings may be stored with credit. TomTom may not be stored; this is the traffic evidence we can keep.

Every 15 minutes from 6 AM to 11 PM: one request. Saved: stretches with 3 or more buses in the last hour and congestion of 0.5 or more, and
every stretch beside an open road incident whose exact place is known. After 90 days, readings become hourly totals.

What it can and cannot say: these are bus speeds, with stops and signals included. They can support a traffic jam. They never show its cause,
and no reading never means "no jam". The numbers are never sent to an AI; a fixed rule reads them.

    BUS_SPEEDS=day    save until one full day (6 AM to 11 PM) is in, then stop by itself, so that its size can be judged (default)
    BUS_SPEEDS=on     keep saving          BUS_SPEEDS=off    never ask

    python busspeed.py            what is saved and how much room it takes
"""
import json, logging, math, os, re, sqlite3, sys, tempfile
from datetime import datetime, time as clock, timedelta, timezone
import requests
import settings
from roads import _seg_m

log = logging.getLogger("busspeed")
IST = timezone(timedelta(hours=5, minutes=30))
URL = "https://api.reclaim.city/traffic/v1/chennai/speeds"
UA = {"User-Agent": "ChennaiMobilityPulse/1.0 (hackathon research project)"}
CREDIT, CREDIT_URL = "Bus data: MTC, via reclaim.city", "https://reclaim.city/"
MIN_BUSES, SLOW = 3, 0.5
FIRST, LAST = clock(6, 0), clock(23, 5)                  # the last run is at 11 PM
KEEP_DAYS = 90
STALE = 1800                                             # seconds: older than this is not "now"
BOX = (12.3, 79.3, 13.7, 80.6)                           # the metropolitan area with some room: lat, lon, lat, lon
REACH = {"Exact point": 200, "Near this landmark": 300}  # metres; for an area or a long road nobody can say which stretch it was
LONGEST = 3000                                           # a mean over a longer stretch says little about one spot
BELOW_USUAL = 0.75                                       # a road that is always slow at this hour is no sign of a new jam
BEFORE, AFTER = 900, 3600                                # a reading covers the 60 minutes before it


def init(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS bus_stretches(id INTEGER PRIMARY KEY, ref TEXT UNIQUE, from_stop TEXT, to_stop TEXT, length_m INTEGER, line TEXT,
        lat1 REAL, lon1 REAL, lat2 REAL, lon2 REAL);
    -- whole numbers to save room: speeds are km/h x 10, congestion is x 100, times are seconds since 1970
    CREATE TABLE IF NOT EXISTS bus_speeds(stretch INTEGER, at INTEGER, kmph10 INTEGER, usual10 INTEGER, cong100 INTEGER, buses INTEGER,
        PRIMARY KEY(stretch, at)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS bus_speeds_at ON bus_speeds(at);
    CREATE TABLE IF NOT EXISTS bus_hours(stretch INTEGER, at INTEGER, n INTEGER, kmph10 INTEGER, slowest10 INTEGER, usual10 INTEGER, cong100 INTEGER, buses INTEGER,
        PRIMARY KEY(stretch, at)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS bus_runs(at INTEGER PRIMARY KEY, state TEXT, seen INTEGER, saved INTEGER, wait_until INTEGER, reading_at INTEGER);
    """)


def _day(ts):
    return datetime.fromtimestamp(ts, IST)


def mode():
    m = (os.getenv("BUS_SPEEDS") or "day").strip().lower()
    return {"1": "on", "0": "off"}.get(m, m if m in ("on", "off", "day") else "off")


def trial_end(con):
    """The end of the first full day, 6 AM to 11 PM. None before the first reading."""
    r = con.execute("SELECT min(at) FROM bus_runs WHERE state='ok'").fetchone()
    if not r or r[0] is None:
        return None
    t = _day(r[0])
    full = t.date() if t.time() < clock(6, 20) else t.date() + timedelta(days=1)
    return int(datetime.combine(full, LAST, IST).timestamp())


def saving(con, now):
    """Are readings being saved at the moment (whatever the hour)?"""
    m = mode()
    end = trial_end(con) if m == "day" else None
    return m == "on" or m == "day" and (end is None or now <= end)


# ---------------------------------------------------------------- reading the service
def _num(v, low, high):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and low <= v <= high else None


def _text(v):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.,'()/&-]", " ", v)).strip()[:80] if isinstance(v, str) else ""


def parse(f):
    """One stretch from the answer, or None when anything about it is not as expected. Their text is data: cleaned, cut, never followed."""
    try:
        p, g = f["properties"], f["geometry"]
        line = [[round(float(x[0]), 5), round(float(x[1]), 5)] for x in g["coordinates"]] if g["type"] == "LineString" else []
        ref, now, usual = p["id"], _num(p["speed_kmph_now"], 0, 120), _num(p.get("speed_kmph_typical"), 0, 120)
        length, buses, cong = _num(p.get("length_m"), 1, 100000), _num(p["buses_last_hour"], 1, 100000), _num(p.get("congestion"), -20, 1)
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if not isinstance(ref, str) or not 1 <= len(ref) <= 120 or now is None or buses is None or length is None or not 2 <= len(line) <= 5000:
        return None
    lons, lats = [x[0] for x in line], [x[1] for x in line]
    if not (BOX[0] <= min(lats) and max(lats) <= BOX[2] and BOX[1] <= min(lons) and max(lons) <= BOX[3]):
        return None
    return {"ref": ref, "from": _text(p.get("from_stop")), "to": _text(p.get("to_stop")), "length_m": round(length), "line": line,
            "box": (min(lats), min(lons), max(lats), max(lons)), "kmph": now, "usual": usual, "cong": cong, "buses": int(buses)}


def _off(line, lat, lon):
    return min(_seg_m(lat, lon, a, b) for a, b in zip(line, line[1:]))


def _beside(box, line, lat, lon, reach):
    """Metres from a point to a stretch, or None when it is further than `reach`."""
    m = reach / 100000                                   # a little more than the degrees needed
    if not (box[0] - m <= lat <= box[2] + m and box[1] - m <= lon <= box[3] + m):
        return None
    d = _off(line, lat, lon)
    return d if d <= reach else None


def place_of(con, inc):
    """-> (lat, lon, reach) where an incident's position is confirmed, else None. The same positions as for the Google Maps link."""
    import details
    v = details.view(con, inc)
    return (v["lat"], v["lon"], REACH[v["exactness"]]) if v["lat"] is not None and v["exactness"] in REACH else None


def open_places(con):
    """Confirmed positions of open road incidents. Records that came only from TomTom, tests and simulations do not count."""
    out = []
    for r in con.execute("SELECT * FROM incidents i WHERE main_category='general' AND COALESCE(status,'unknown') NOT IN ('resolved','potentially_resolved') "
                         "AND COALESCE(review_status,'pending') NOT IN ('rejected','merged') AND EXISTS (SELECT 1 FROM incident_details d WHERE d.incident_id=i.id) "
                         "AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom','demo') AND COALESCE(r.is_test,0)=0)").fetchall():
        if (at := place_of(con, dict(r))):
            out.append(at)
    return out


def _wait_after(r, now):
    """Seconds to stay away after a 429 or an outage they put a time on: what they ask for, at least an hour, at most a day."""
    try:
        asked = int(r.headers.get("Retry-After") or 0)
    except (TypeError, ValueError):
        asked = 0
    return now + min(86400, max(3600, asked))


def _note(con, now, state, seen=0, saved=0, wait=None, reading=None):
    con.execute("INSERT OR REPLACE INTO bus_runs VALUES(?,?,?,?,?,?)", (now, state, seen, saved, wait, reading))
    con.commit()
    return state


def run(con, now=None, get=requests.get):
    """One reading. -> 'ok', 'off', 'night', 'waiting', 'limited', 'down' or 'stale'. Never raises for a problem on their side."""
    now = int(now or datetime.now(timezone.utc).timestamp())
    if not saving(con, now):
        return "off"
    if not FIRST <= _day(now).time() <= LAST:
        return "night"
    wait = con.execute("SELECT max(wait_until) FROM bus_runs").fetchone()[0]
    if wait and now < wait:
        return "waiting"                                 # they asked us to stop for a while
    try:
        r = get(URL, params={"min_buses": MIN_BUSES}, headers=UA, timeout=30)
        if r.status_code == 429:
            return _note(con, now, "limited", wait=_wait_after(r, now))
        r.raise_for_status()
        d = r.json()
        rows, fresh = d["features"], d["freshness"]
        at = int(fresh["source_updated"])
        if not isinstance(rows, list):
            raise ValueError("no list of stretches")
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.warning("bus speeds not read: %s", type(e).__name__)
        return _note(con, now, "down")
    if not fresh.get("ok") or not now - STALE <= at <= now + 300:
        return _note(con, now, "stale", len(rows))       # old numbers must not be stored as today's
    near, saved = open_places(con), 0
    for s in filter(None, map(parse, rows)):
        if s["buses"] < MIN_BUSES:
            continue
        slow = s["cong"] is not None and s["cong"] >= SLOW
        if not slow and not any(_beside(s["box"], s["line"], *p) is not None for p in near):
            continue
        con.execute("INSERT OR IGNORE INTO bus_stretches(ref, from_stop, to_stop, length_m, line, lat1, lon1, lat2, lon2) VALUES(?,?,?,?,?,?,?,?,?)",
                    (s["ref"], s["from"], s["to"], s["length_m"], json.dumps(s["line"], separators=(",", ":")), *s["box"]))
        i = con.execute("SELECT id FROM bus_stretches WHERE ref=?", (s["ref"],)).fetchone()[0]
        ten = lambda v, k=10: None if v is None else round(v * k)
        saved += con.execute("INSERT OR IGNORE INTO bus_speeds VALUES(?,?,?,?,?,?)", (i, at, ten(s["kmph"]), ten(s["usual"]), ten(s["cong"], 100), s["buses"])).rowcount
    return _note(con, now, "ok", len(rows), saved, reading=at)


def roll_up(con, now=None):
    """Readings older than 90 days become one row per stretch and hour. Safe to run again. -> readings replaced"""
    now = int(now or datetime.now(timezone.utc).timestamp())
    cut = now - KEEP_DAYS * 86400
    cut -= (cut + 19800) % 3600                          # whole Chennai hours only
    con.execute("INSERT OR IGNORE INTO bus_hours SELECT stretch, at - (at + 19800) % 3600 AS h, count(*), round(avg(kmph10)), min(kmph10), round(avg(usual10)), "
                "max(cong100), max(buses) FROM bus_speeds WHERE at < ? GROUP BY stretch, h", (cut,))
    n = con.execute("DELETE FROM bus_speeds WHERE at < ?", (cut,)).rowcount
    con.commit()
    return n


def job():
    """What the scheduler calls. A problem here never reaches the rest of the app."""
    try:
        import pipeline
        con = pipeline.db()
        try:
            state = run(con)
            if state == "ok" and _day(datetime.now().timestamp()).hour == 6:
                roll_up(con)
            if state not in ("off", "night"):
                log.info("bus speeds: %s", state)
        finally:
            con.close()
    except Exception as e:
        log.warning("bus speeds failed: %s", e)


# ---------------------------------------------------------------- comparing a report with the buses
_CLOCK = re.compile(r"(?<!\d)(\d{1,2})(?:[:.](\d\d))?\s*([ap])\.?\s*m\b", re.I)

def moment(con, inc):
    """-> (seconds since 1970, how sure) of the problem: 'stated' (the report gives a clock time), 'posted' (a person's post, written about then)
    or 'published' (only the time of a news item, which may come hours later). (None, reason) when the hour is not known."""
    import details, pipeline as p
    w = details.view(con, inc)["when"]
    first = p.parse_time(inc["first_seen"]).astimezone(IST)
    day = first.date() if w["label"] != "stated" else datetime.fromisoformat(w["iso"]).date()
    if w.get("time"):
        m = _CLOCK.search(w["time"])
        if not m or not 1 <= int(m[1]) <= 12 or int(m[2] or 0) > 59:
            return None, "hour"
        at = datetime.combine(day, clock(int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0), int(m[2] or 0)), IST)
        return int(at.timestamp()), "stated"
    if day != first.date():
        return None, "hour"
    r = con.execute("SELECT source, source_id FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','demo') ORDER BY posted_at LIMIT 1", (inc["id"],)).fetchone()
    return int(first.timestamp()), "published" if not r or r["source"] in ("news", "official") or r["source_id"].startswith("yt:") else "posted"


def readings(con, lat, lon, reach, t):
    """The reading closest in time for every stretch beside this point, slowest first."""
    m, best = reach / 100000, {}
    sql = ("SELECT s.id, s.from_stop, s.to_stop, s.length_m, s.line, s.lat1, s.lon1, s.lat2, s.lon2, v.at, v.kmph10, v.usual10, v.cong100, v.buses FROM bus_stretches s "
           "JOIN {} v ON v.stretch=s.id WHERE s.lat1 <= ? AND s.lat2 >= ? AND s.lon1 <= ? AND s.lon2 >= ? AND s.length_m <= ? AND v.at BETWEEN ? AND ?")
    where = (lat + m, lat - m, lon + m, lon - m, LONGEST)
    rows = con.execute(sql.format("bus_speeds"), (*where, t - BEFORE, t + AFTER)).fetchall()
    if not rows:                                         # older than 90 days: the total of that hour
        h = t - (t + 19800) % 3600
        rows = con.execute(sql.format("bus_hours"), (*where, h, h)).fetchall()
    for r in rows:
        d = _beside((r["lat1"], r["lon1"], r["lat2"], r["lon2"]), json.loads(r["line"]), lat, lon, reach)
        if d is not None and (r["id"] not in best or abs(r["at"] - t) < abs(best[r["id"]]["ts"] - t)):
            kmph, usual, cong = r["kmph10"] / 10, r["usual10"] / 10 if r["usual10"] is not None else None, r["cong100"] / 100 if r["cong100"] is not None else None
            slow = cong is not None and cong >= SLOW
            best[r["id"]] = {"ts": r["at"], "at": datetime.fromtimestamp(r["at"], timezone.utc).isoformat(), "from": r["from_stop"], "to": r["to_stop"], "distance_m": round(d),
                             "kmph": kmph, "usual": usual, "congestion": cong, "buses": r["buses"], "jam": slow and usual is not None and kmph <= BELOW_USUAL * usual, "slow": slow}
    return sorted(best.values(), key=lambda x: (not x["jam"], x["kmph"]))


def _kmph(v):
    return "under 1" if v < 1 else f"{v:.0f}"


def _hour(ts):
    t = _day(ts)
    return f"{t.hour % 12 or 12}{f':{t.minute:02d}' if t.minute else ''} {'AM' if t.hour < 12 else 'PM'}"


def sentence(x):
    usual = "; the usual speed is not known" if x["usual"] is None else f"; usual is {_kmph(x['usual'])}"
    return f"Buses moved at {_kmph(x['kmph'])} km/h here at {_hour(x['ts'])}{usual}"



def check(con, inc, now=None):
    """The buses beside an incident at the hour of its report, for the page and for verification.
    -> {"state", "text", "items", "supports"}; state "off" means there is nothing to show at all."""
    now = int(now or datetime.now(timezone.utc).timestamp())
    out = lambda state, text="", items=(): {"state": state, "text": text, "items": list(items), "supports": False, "credit": CREDIT, "credit_url": CREDIT_URL}
    begun = con.execute("SELECT min(at) FROM bus_runs WHERE state='ok'").fetchone()[0]
    jam = inc["category"] == "congestion"
    if inc.get("main_category") != "general" or not jam and inc["category"] not in ("accident", "waterlogging", "road_blocked"):
        return out("off")
    if begun is None:
        return out("down", "Bus data not available now.") if jam and con.execute("SELECT 1 FROM bus_runs").fetchone() else out("off")
    at = place_of(con, inc)
    if not at:                                           # the reason is worth a box only where bus speeds would matter
        return out("no_place", "Not compared: the reports do not give an exact place, so nobody can say which road to look at.") if jam else out("off")
    t, how = moment(con, inc)
    if t is None:
        return out("no_hour", "Not compared: the hour of the problem is not stated in the source.") if jam else out("off")
    if t < begun - AFTER:
        return out("before", f"Not compared: saving bus speeds began on {_day(begun):%d/%m/%Y}, after this report.") if jam else out("off")
    found = readings(con, *at, t)
    if found:
        r = out("found", sentence(found[0]) + ".", found[:3])
        r["when"] = how
        r["supports"] = jam and how != "published" and found[0]["jam"]
        if found[0]["slow"] and not found[0]["jam"]:
            r["text"] += " This stretch is about as slow on other days, so it is no sign of a new jam."
        elif how == "published" and jam:
            r["text"] += " The report gives only its publishing time, so this does not count as support."
        return r
    ran = [x[0] for x in con.execute("SELECT state FROM bus_runs WHERE at BETWEEN ? AND ?", (t - BEFORE, t + AFTER))]
    if "ok" in ran:
        return out("none", "No slow buses were recorded beside this place at that hour. That does not mean there was no jam.")
    if now - t <= AFTER and saving(con, now) and FIRST <= _day(now).time() <= LAST:
        return out("down", "Bus data not available now." if ran else "No bus reading for this hour yet.")
    return out("missing", "No bus speeds were saved for that hour.")


def recheck(con, incident_id):
    """The exact place of an incident is often known only after it was first checked. When buses support the jam there, have it checked again."""
    r = con.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if r and r["category"] == "congestion" and r["verified_at"] and check(con, dict(r))["supports"]:
        con.execute("UPDATE incidents SET verified_at=NULL WHERE id=?", (incident_id,))
        return True
    return False


# ---------------------------------------------------------------- how it is going, and how much room it takes
def status(con, now=None):
    now = int(now or datetime.now(timezone.utc).timestamp())
    last = con.execute("SELECT * FROM bus_runs ORDER BY at DESC LIMIT 1").fetchone()
    good = con.execute("SELECT reading_at, saved, seen FROM bus_runs WHERE state='ok' ORDER BY at DESC LIMIT 1").fetchone()
    on, day = saving(con, now), FIRST <= _day(now).time() <= LAST
    if mode() == "off" or not last:
        text = "Bus speeds are not being saved." if mode() == "off" else "Bus speeds: no reading yet."
    elif on and day and (last["state"] != "ok" or now - last["at"] > 2700):
        text = "Bus data not available now."
    elif not on:
        text = "One full day of bus speeds was saved to measure its size. Saving has stopped until it is switched on."
    else:
        text = f"Bus speeds: last reading at {_hour(good['reading_at'])}, {good['saved']} slow stretches saved out of {good['seen']:,} with 3 or more buses."
    return {"mode": mode(), "saving": on, "text": text, "credit": CREDIT, "credit_url": CREDIT_URL,
            "readings": con.execute("SELECT count(*) FROM bus_speeds").fetchone()[0],
            "last": datetime.fromtimestamp(good["reading_at"], timezone.utc).isoformat() if good else None}


def size(con):
    """Bytes these tables really take: they are copied into an empty file, which is then measured."""
    path = os.path.join(tempfile.mkdtemp(), "size.db")
    b = sqlite3.connect(path)
    def bytes_():
        b.commit(); b.execute("VACUUM")
        return os.path.getsize(path)
    init(b); empty, out = bytes_(), {}
    for t in ("bus_stretches", "bus_speeds", "bus_hours", "bus_runs"):
        rows = [tuple(r) for r in con.execute(f"SELECT * FROM {t}")]
        if rows:
            b.executemany(f"INSERT INTO {t} VALUES({','.join('?' * len(rows[0]))})", rows)
        now = bytes_()
        out[t] = {"rows": len(rows), "bytes": now - empty}
        empty = now
    b.close(); os.remove(path); os.rmdir(os.path.dirname(path))
    return out


if __name__ == "__main__":
    con = sqlite3.connect(f"file:{settings.DB}?mode=ro", uri=True, timeout=30); con.row_factory = sqlite3.Row
    print("setting:", mode(), "|", status(con)["text"])
    for t, v in size(con).items():
        print(f"{t:14} {v['rows']:>8,} rows {v['bytes'] / 1024:>9,.0f} KB")
    for r in con.execute("SELECT date(at + 19800, 'unixepoch') d, count(*) runs, sum(state='ok') ok, sum(saved) saved, min(CASE WHEN state='ok' THEN saved END) low, max(saved) high FROM bus_runs GROUP BY d"):
        print(f"{r['d']}  {r['runs']} requests, {r['ok']} good, {r['saved']:,} readings saved ({r['low']} to {r['high']} at a time)")
