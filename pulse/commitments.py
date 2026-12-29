"""
Official commitments register.
A commitment is a public statement such as "Padi ROB widening, traffic relief expected by January 2027".
Two ways in: (1) found in news / official posts we already collect (regex on the headline, place from the gazetteer),
(2) added by hand. Each one is compared with incidents reported near it. Only an official source can ever mark one complete;
this module never does, it only reports "deadline passed, still reported".
"""
import re, calendar
from datetime import datetime, timezone, timedelta
import pipeline

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
BY_MONTH = re.compile(rf"\b(?:by|before|in|till|until|from|targets?|target date)\s+(?:the\s+)?(?:end of\s+)?({_MON})\b\.?(?:\s+(\d{{4}}))?", re.I)
WITHIN = re.compile(r"\bwithin\s+(\d+)\s+(day|week|month)s?\b", re.I)
PROMISE = re.compile(r"expected|slated|scheduled|likely|will be (?:completed|ready|opened|open|launched|inaugurated|restored|fixed|repaired)|"
                     r"to be (?:completed|ready|opened|launched|inaugurated|restored)|nears? completion|set to (?:open|reopen|resume)|"
                     r"deadline|work to (?:begin|start|resume)|within \d+ (?:day|week|month)", re.I)
DEPT = [(r"metro", "CMRL"), (r"\bMTC\b|bus", "MTC"), (r"railway|suburban|\bROB\b|\bRUB\b|subway", "Railways / Highways"),
        (r"flyover|bridge|highway|\bNHAI\b|\bOMR\b|\bECR\b", "Highways"), (r"drain|rain|flood|storm", "Greater Chennai Corporation"),
        (r"water|sewer|desalin", "CMWSSB"), (r"road|pothole|signal|traffic", "Greater Chennai Corporation / Traffic Police")]


def _deadline(text, posted):
    """-> ISO date (end of the promised month, or posted + N) or None."""
    m = WITHIN.search(text)
    if m:
        days = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2).lower()]
        return (posted + timedelta(days=days)).date().isoformat()
    ms = list(BY_MONTH.finditer(text))
    m = next((x for x in ms if x.group(2)), ms[0] if ms else None)     # an explicit year beats a bare month
    if m:
        mon = MONTHS[m.group(1).lower()]
        year = int(m.group(2)) if m.group(2) else posted.year + (1 if mon < posted.month else 0)
        return f"{year}-{mon:02d}-{calendar.monthrange(year, mon)[1]}"
    return None


def _clean(raw):
    t = re.sub(r"<[^>]+>.*", "", raw, flags=re.S).strip()           # Google News rows carry an HTML link after the headline
    outlet = ""
    if " - " in t:
        t, outlet = t.rsplit(" - ", 1)
    return t.strip(), outlet.strip(" .")


def _dept(text):
    return next((d for rx, d in DEPT if re.search(rx, text, re.I)), "Not stated")


def init(con):
    con.execute("""CREATE TABLE IF NOT EXISTS commitments(
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, place TEXT, lat REAL, lon REAL, radius_m INTEGER,
        department TEXT, deadline TEXT, announced_at TEXT, source TEXT, url TEXT, origin TEXT, added_by TEXT,
        UNIQUE(title))""")


def extract(con, days=30):
    """Scan recent news/official posts; add the ones that make a promise about a place we know."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    for r in con.execute("SELECT source, source_id, text, posted_at, url FROM raw_posts "
                         "WHERE source IN ('news','official') AND posted_at > ?", (since,)).fetchall():
        title, outlet = _clean(r["text"])
        if not (PROMISE.search(title) and pipeline.MOBILITY_RE.search(title)):
            continue
        place = pipeline.GAZ.match(title, fuzzy=False)
        if not place:
            continue
        posted = pipeline.parse_time(r["posted_at"])
        con.execute("INSERT OR IGNORE INTO commitments(title, place, lat, lon, radius_m, department, deadline, announced_at, source, url, origin) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,'news')",
                    (title, place["name"], place["lat"], place["lon"], place["radius_m"], _dept(title),
                     _deadline(title, posted), posted.isoformat(), outlet or r["source"], r["url"] or r["source_id"]))
    con.commit()


def add(con, title, place, deadline, department, actor):
    p = pipeline.GAZ.match(place or title, fuzzy=True)
    if not p:
        raise ValueError("Place not recognised. Use a locality name such as Velachery or Adyar.")
    if deadline and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline):
        raise ValueError("Deadline must look like 2027-01-31.")
    now = pipeline.now_iso()
    con.execute("INSERT INTO commitments(title, place, lat, lon, radius_m, department, deadline, announced_at, source, url, origin, added_by) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,'manual',?)",
                (title.strip(), p["name"], p["lat"], p["lon"], p["radius_m"], department or _dept(title), deadline or None,
                 now, "Added by " + (actor or "reviewer"), f"manual:{now}:{title[:40]}", actor))
    con.commit()


def listing(con, on=None):
    """The register, as of today or of an earlier Chennai date: only what was announced by then, with its state on that day."""
    if not pipeline.DEMO:                              # the hosted snapshot is read-only and already holds the register
        init(con); extract(con)
    today = datetime.strptime(on, "%Y-%m-%d").date() if on else pipeline.today()
    until, out = pipeline._until(on), []
    for c in con.execute("SELECT * FROM commitments ORDER BY COALESCE(deadline,'9999'), id").fetchall():
        d = dict(c)
        if on and pipeline.parse_time(c["announced_at"]) > until:
            continue
        reach = max(1500, 2 * (c["radius_m"] or 0))
        dl = datetime.fromisoformat(c["deadline"]).date() if c["deadline"] else None
        start = pipeline.parse_time(c["announced_at"])
        if dl:                                               # a hand-added past deadline is announced "now"; look back around the deadline
            start = min(start, datetime(dl.year, dl.month, dl.day, tzinfo=timezone.utc) - timedelta(days=30))
        since = start.isoformat()
        near = []
        for i in con.execute("SELECT id, category, sub_category, place, lat, lon, first_seen, last_seen, severity_band, summary FROM incidents "
                             "WHERE last_seen > ? AND first_seen <= ? AND verification != 'rejected' " + pipeline.PEOPLE, (since, until.isoformat())):
            if pipeline.haversine_m(c["lat"], c["lon"], i["lat"], i["lon"]) <= reach:
                near.append(dict(i))
        after = [i for i in near if dl and pipeline.parse_time(i["last_seen"]).date() > dl]
        if dl is None:
            d["state"], d["state_note"] = "no_deadline", "No deadline stated"
        elif dl >= today:
            d["state"], d["state_note"] = "upcoming", f"Due in {(dl - today).days} days"
        elif after:
            d["state"], d["state_note"] = "overdue_reported", f"Deadline passed, {len(after)} report(s) since"
        else:
            d["state"], d["state_note"] = "overdue_quiet", "Deadline passed, nothing reported since. Not confirmed complete"
        d["incidents"] = sorted(near, key=lambda i: i["last_seen"], reverse=True)[:5]
        d["incident_count"] = len(near)
        out.append(d)
    return out
