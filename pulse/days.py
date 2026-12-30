"""
Daily records, like CCTV recordings: every Chennai calendar date keeps its own list of incidents.

incident_days holds one row per incident per date on which it was active, with how it looked on that day. day_records says whether a date
is still open or final, what was read for it and what could not be read. A date is open while it is today, and is closed after the next
morning's fetch has been read. A final date never changes silently: a late report is marked "Added later", a reviewer's correction is
written to day_log.
"""
import json, logging
from datetime import date, datetime, timedelta, timezone
import pipeline as p
import story
import taxonomy as tx

log = logging.getLogger("days")
CATCH_UP_DAYS = 7
# collector -> the main categories whose zero cannot be trusted when that source could not be read
FEEDS_FOR = {"poll_railways": {"suburban"}, "poll_southern_railway": {"suburban"}, "poll_official": {"mtc_bus", "metro"}}
EVERYTHING = {"poll_rss", "find_yt_news_videos"}             # news brings every category, also one that staff added
feeds = lambda job, main: job in EVERYTHING or main in FEEDS_FOR.get(job, ())
SOURCE_JOB = {"news": "poll_rss", "railway": "poll_railways", "official": "poll_official", "youtube": "poll_yt_comments", "mastodon": "poll_mastodon",
              "reddit": "poll_arctic", "telegram": "poll_tg_web", "bluesky": "poll_bluesky"}

def init(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS incident_days(
        incident_id INTEGER, date TEXT, first_report TEXT, last_report TEXT, n_reports INTEGER DEFAULT 0, state TEXT, day_no INTEGER,
        severity INTEGER, severity_band TEXT, verification TEXT, verify_confidence REAL, status TEXT, main_category TEXT, sub_category TEXT, place TEXT,
        added_at TEXT, PRIMARY KEY(incident_id, date));
    CREATE INDEX IF NOT EXISTS incident_days_date ON incident_days(date);
    CREATE TABLE IF NOT EXISTS day_records(
        date TEXT PRIMARY KEY, state TEXT DEFAULT 'open', totals TEXT, sources TEXT DEFAULT '{}', closed_at TEXT, rebuilt INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS day_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, incident_id INTEGER, at TEXT, what TEXT, note TEXT);
    """)

def ist_date(iso):
    return p.parse_time(iso).astimezone(p.IST).date()

def _dates(a, b):
    while a <= b:
        yield a
        a += timedelta(days=1)

def _counts(con, inc_id):
    """People's and railway reports only: an incident made of test reports or old TomTom records is in no daily record."""
    return con.execute("SELECT posted_at, source, url FROM incident_reports WHERE incident_id=? AND source != 'tomtom' AND COALESCE(is_test, 0)=0 ORDER BY posted_at",
                       (inc_id,)).fetchall()

def active_dates(inc, reports, today):
    """-> [date, ...] up to today: the days with a report, every day a notice covers, a closure until it reopens, and a complaint for a week
    after its latest report. Reports count on the day they were posted."""
    seen = sorted({ist_date(r["posted_at"]) for r in reports if r["posted_at"]})
    if not seen:
        return []
    news = sorted({ist_date(r["posted_at"]) for r in reports if r["posted_at"] and not story.is_comment(r["url"])})
    seen = news or seen                                  # a comment is written whenever somebody watches the video
    if inc["category"] == "accident":
        seen = seen[:1]                                  # a crash happens on one day; the stories that follow do not repeat it
    first, last = seen[0], seen[-1]
    start = date.fromisoformat(inc["start_date"]) if inc["start_date"] else None
    end = date.fromisoformat(inc["end_date"]) if inc["end_date"] else None
    solved = ist_date(inc["resolved_at"]) if inc["resolved_at"] and inc["status"] == "resolved" else None
    days = set(seen)
    if end or start and inc["scope"] != "point" and not inc["stays"]:
        days |= set(_dates(start or first, min(end or start, today)))
    if inc["stays"]:
        stop = min(x for x in (today, solved, end) if x)
        days |= set(_dates(start or first, stop))
    elif inc["kind"] == "service_issue":
        for d in seen:
            days |= set(_dates(d, min(today, d + timedelta(days=p.SERVICE_DAYS), solved or today)))
    if start:
        days = {d for d in days if d >= start}           # before it starts it is a plan, not an incident of that day
    if end:
        days = {d for d in days if d <= end or d in seen}
    return sorted(d for d in days if d <= today)

def rows_for(con, inc, today):
    """What incident_days should hold for one incident."""
    if inc["verification"] == "rejected" or inc["review_status"] in ("rejected", "merged"):
        return {}
    reports = _counts(con, inc["id"])
    days, out = active_dates(inc, reports, today), {}
    solved = ist_date(inc["resolved_at"]) if inc["resolved_at"] and inc["status"] == "resolved" else None
    for d in days:
        mine = [r["posted_at"] for r in reports if r["posted_at"] and ist_date(r["posted_at"]) == d]
        now = d == today
        status = inc["status"] if now or d == days[-1] else "ongoing"
        out[d.isoformat()] = dict(
            first_report=min(mine, key=p.parse_time) if mine else None, last_report=max(mine, key=p.parse_time) if mine else None, n_reports=len(mine),
            state="resolved" if solved == d and status == "resolved" else "new" if d == days[0] else "continuing", day_no=(d - days[0]).days + 1,
            severity=inc["severity"] if now else max(inc["severity"] or 0, inc["peak_severity"] or 0),
            severity_band=inc["severity_band"] if now else p.band(max(inc["severity"] or 0, inc["peak_severity"] or 0)),
            verification=inc["verification"], verify_confidence=inc["verify_confidence"], status=status,
            main_category=inc["main_category"], sub_category=inc["sub_category"], place=inc["place"])
    return out

def _log(con, d, inc_id, what, note):
    con.execute("INSERT INTO day_log(date, incident_id, at, what, note) VALUES(?,?,?,?,?)", (d, inc_id, p.now_iso(), what, note))

def _put(con, inc_id, d, row, added_at=None):
    cols = list(row)
    con.execute(f"INSERT OR REPLACE INTO incident_days(incident_id, date, {', '.join(cols)}, added_at) VALUES({','.join('?' * (len(cols) + 3))})",
                (inc_id, d, *row.values(), added_at))

def _reviewed_after(con, inc_id, closed_at):
    return con.execute("SELECT actor, action, details FROM review_actions WHERE incident_id=? AND at > ? AND (actor != 'System' OR action='merge') ORDER BY id DESC LIMIT 1",
                       (inc_id, closed_at or "")).fetchone()

def update_incident(con, inc_id, today=None):
    """Bring one incident's rows up to date. Open dates simply follow the incident. In a final date only two things can happen, and both leave
    a trace: a report that arrived late, and a reviewer's correction. -> the dates that changed"""
    today = today or p.today()
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    want = rows_for(con, inc, today) if inc else {}
    have = {r["date"]: dict(r) for r in con.execute("SELECT * FROM incident_days WHERE incident_id=?", (inc_id,))}
    final = {r["date"]: r["closed_at"] for r in con.execute("SELECT date, closed_at FROM day_records WHERE state='final'")}
    touched = set()
    for d in sorted(set(want) | set(have)):
        new, old = want.get(d), have.get(d)
        if d not in final:
            if new is None:
                con.execute("DELETE FROM incident_days WHERE incident_id=? AND date=?", (inc_id, d))
            elif old is None or any(old[k] != v for k, v in new.items()):
                _put(con, inc_id, d, new, old and old["added_at"])
            else:
                continue
            touched.add(d)
            continue
        act = _reviewed_after(con, inc_id, final[d])
        if old is None and new:
            _put(con, inc_id, d, new, p.now_iso())
            _log(con, d, inc_id, "added_later", f"{tx.label(new['sub_category'])}, {new['place']}")
        elif old and new and new["n_reports"] > old["n_reports"]:
            _put(con, inc_id, d, {**{k: old[k] for k in new}, **{k: new[k] for k in ("n_reports", "first_report", "last_report")}}, p.now_iso())
            _log(con, d, inc_id, "report_added_later", f"{old['n_reports']} -> {new['n_reports']} reports")
        elif old and new is None and act and act["action"] in ("reject", "merge"):
            con.execute("DELETE FROM incident_days WHERE incident_id=? AND date=?", (inc_id, d))
            _log(con, d, inc_id, "correction", f"{act['actor']}: {act['action']}, was {tx.label(old['sub_category'])}, {old['place']}")
        elif old and new and old["verification"] == "pending" and new["verification"] != "pending":
            _put(con, inc_id, d, {**{k: old[k] for k in new}, **{k: new[k] for k in ("verification", "verify_confidence")}}, old["added_at"])
            _log(con, d, inc_id, "checked_later", f"checked after the day was closed: {new['verification']}")
        elif old and new and act and act["action"] == "correct" and any(old[k] != new[k] for k in ("sub_category", "place")):
            _put(con, inc_id, d, {**{k: old[k] for k in new}, **{k: new[k] for k in ("main_category", "sub_category", "place")}}, old["added_at"])
            _log(con, d, inc_id, "correction", f"{act['actor']}: {tx.label(old['sub_category'])}, {old['place']} -> {tx.label(new['sub_category'])}, {new['place']}")
        else:
            continue
        touched.add(d)
    for d in touched:
        con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (d,))
        retotal(con, d)
    return touched

# the railway records of long-distance trains are listed on request and never counted
COUNTED = ("NOT (COALESCE(i.long_distance, 0)=1 AND NOT EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom', 'railway')))")

def retotal(con, d):
    t = {m: {"incidents": 0, "complaints": 0} for m in tx.MAIN_LABEL}
    t["undecided"] = {"incidents": 0, "complaints": 0}
    for r in con.execute("SELECT x.main_category m, i.kind k, count(*) n FROM incident_days x JOIN incidents i ON i.id=x.incident_id WHERE x.date=? AND "
                         + COUNTED + " GROUP BY 1, 2", (d,)):
        t.setdefault(r["m"] or "undecided", {"incidents": 0, "complaints": 0})["complaints" if r["k"] == "service_issue" else "incidents"] += r["n"]
    con.execute("UPDATE day_records SET totals=? WHERE date=?", (json.dumps(t), d))

def update(con, everything=False):
    """After new posts were read, and every few minutes: rows for whatever changed since the last time, and for what is still going on."""
    today = p.today()
    con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (today.isoformat(),))
    mark = (con.execute("SELECT value FROM cursors WHERE source='days_mark'").fetchone() or [""])[0]
    start = p.now_iso()
    ids = [r[0] for r in con.execute("SELECT id FROM incidents" + ("" if everything or not mark else " WHERE updated_at >= ? OR " + p.OPEN_SQL),
                                     () if everything or not mark else (mark, p._since(hours=48)))]
    changed = set()
    for i in ids:
        changed |= update_incident(con, i, today)
    retotal(con, today.isoformat())
    con.execute("INSERT OR REPLACE INTO cursors VALUES('days_mark', ?)", (start,))
    con.commit()
    return changed

def rebuild(con):
    """Once, for the dates before daily records existed: made from the saved reports and marked so. Which sources were read on those dates was
    not recorded; what is known is which ones brought a post of that date on the date itself or the day after. Yesterday stays open until the next morning's fetch closes it."""
    if con.execute("SELECT 1 FROM day_records").fetchone():
        return 0
    today = p.today()
    update(con, everything=True)
    for r in con.execute("SELECT source, source_id, posted_at, fetched_at FROM raw_posts WHERE source NOT IN ('tomtom', 'citizen', 'demo') AND COALESCE(is_test, 0)=0 AND posted_at IS NOT NULL").fetchall():
        d = ist_date(r["posted_at"])
        if d > today or not r["fetched_at"] or not 0 <= (ist_date(r["fetched_at"]) - d).days <= 1:
            continue                                     # an old article found weeks later does not mean the source was read then
        job = "find_yt_news_videos" if r["source_id"].startswith("yt:") else SOURCE_JOB.get(r["source"])
        if job:
            note_source(con, d.isoformat(), job, "ok", rebuilt=True)
    done = 0
    for r in con.execute("SELECT date FROM day_records WHERE date < ?", (today.isoformat(),)).fetchall():
        done += 1
        yesterday = r["date"] == (today - timedelta(days=1)).isoformat() and p.DAILY
        con.execute("UPDATE day_records SET rebuilt=1, state=?, closed_at=? WHERE date=?", ("open" if yesterday else "final", None if yesterday else p.now_iso(), r["date"]))
        retotal(con, r["date"])
    con.commit()
    return done

def note_source(con, d, job, state, rebuilt=False):
    """Remember that a source was read, or failed, for a date. Once read, a later failure the same day only makes it 'partly'."""
    con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (d,))
    now = json.loads(con.execute("SELECT sources FROM day_records WHERE date=?", (d,)).fetchone()[0] or "{}")
    had = now.get(job, {}).get("state")
    if state == "skipped" or rebuilt and had:
        return
    if state == "failed" and had in ("ok", "partly"):
        state = "partly"
    now[job] = {"state": state, "at": None if rebuilt else p.now_iso()}
    con.execute("UPDATE day_records SET sources=? WHERE date=?", (json.dumps(now), d))

def note_fetch(con, results, since=None):
    """A fetch reads backwards from now to the last good one, so it also fills the gaps of the days in between."""
    today = p.today()
    first = max(ist_date(since) if since else today - timedelta(days=1), today - timedelta(days=CATCH_UP_DAYS))
    for d in _dates(first, today):
        state = con.execute("SELECT state FROM day_records WHERE date=?", (d.isoformat(),)).fetchone()
        if state and state[0] == "final":
            continue
        for job, r in results.items():
            if job != "poll_railways" or d == today:     # RailRadar only answers for now, not for a day that has passed
                note_source(con, d.isoformat(), job, r)
            elif r == "failed":
                note_source(con, d.isoformat(), job, r)

def close_due(con):
    """Close every open date before today, oldest first. Called only when a morning fetch is done and everything it brought was read."""
    want = con.execute("SELECT value FROM cursors WHERE source='close_before'").fetchone()
    if not want:
        return []
    out = []
    update(con)
    known = [r[0] for r in con.execute("SELECT date FROM day_records ORDER BY date")]
    if known:                                            # days on which the laptop never ran get a record too, which says so
        for d in _dates(max(date.fromisoformat(known[0]), date.fromisoformat(want[0]) - timedelta(days=60)), date.fromisoformat(want[0]) - timedelta(days=1)):
            con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (d.isoformat(),))
    for r in con.execute("SELECT date FROM day_records WHERE state='open' AND date < ? ORDER BY date", (want[0],)).fetchall():
        retotal(con, r["date"])
        con.execute("UPDATE day_records SET state='final', closed_at=? WHERE date=?", (p.now_iso(), r["date"]))
        out.append(r["date"])
    con.execute("DELETE FROM cursors WHERE source='close_before'")
    con.commit()
    if out:
        log.info("daily record closed: %s", ", ".join(out))
    return out

# ---------------------------------------------------------------- reading
def _public(r, names, today):
    src = json.loads(r["sources"] or "{}")
    sources = [{"job": k, "name": names.get(k, k), **v} for k, v in src.items()]
    failed = {k for k, v in src.items() if v["state"] == "failed"}
    totals = json.loads(r["totals"] or "{}")
    out = {}
    for m in tx.MAIN_LABEL:
        t = totals.get(m, {"incidents": 0, "complaints": 0})
        n = t["incidents"] + t["complaints"]
        # a zero is only a zero when what feeds this category was read
        known = n or any(feeds(k, m) and v["state"] in ("ok", "partly") for k, v in src.items()) and not any(feeds(k, m) for k in failed)
        out[m] = {**t, "total": n if known else None}
    u = totals.get("undecided", {"incidents": 0, "complaints": 0})
    return {"date": r["date"], "state": "final" if r["state"] == "final" else "open", "is_today": r["date"] == today, "recorded": bool(src) or any(t["total"] for t in out.values()),
            "fetched": bool(src), "rebuilt": bool(r["rebuilt"]), "closed_at": r["closed_at"], "totals": out, "total": sum(t["total"] or 0 for t in out.values()) + u["incidents"] + u["complaints"],
            "sources": sources, "failed": [s["name"] for s in sources if s["state"] == "failed"]}

def _missing(d, today):
    return {"date": d, "state": "open" if d == today else "none", "is_today": d == today, "recorded": False, "fetched": False, "rebuilt": False, "closed_at": None,
            "totals": {m: {"incidents": 0, "complaints": 0, "total": None} for m in tx.MAIN_LABEL}, "total": 0, "sources": [], "failed": []}

def listing(con, names):
    """Every date from the first record to today; a date without a record is in the list and says so."""
    today = p.today().isoformat()
    rows = {r["date"]: r for r in con.execute("SELECT * FROM day_records WHERE date <= ? ORDER BY date", (today,))}
    if not rows:
        return [_missing(today, today)]
    return [_public(rows[d], names, today) if d in rows else _missing(d, today)
            for d in (x.isoformat() for x in _dates(date.fromisoformat(min(rows)), date.fromisoformat(today)))]

def one(con, d, names):
    today = p.today().isoformat()
    r = con.execute("SELECT * FROM day_records WHERE date=?", (d,)).fetchone()
    out = _public(r, names, today) if r else _missing(d, today)
    out["changes"] = [dict(x) for x in con.execute("SELECT incident_id, at, what, note FROM day_log WHERE date=? ORDER BY id", (d,))]
    return out

def ON(d):
    """SQL that keeps the incidents of one date's record. `d` has been checked to be a date."""
    return f"id IN (SELECT incident_id FROM incident_days WHERE date='{date.fromisoformat(d).isoformat()}')"
