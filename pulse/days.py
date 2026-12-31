"""
Daily records, like CCTV recordings: every date keeps its own list of incidents. The report of a date holds the posts published from
6 AM that day to 6 AM the next (settings.DAY_START); the dates a report states for the event itself are calendar dates.

incident_days holds one row per incident per date on which it was reported (31 Dec 2026; before, every date on which it was active). A notice
that is still valid on a date without a new report is not in the list of that date but in still_in_force(). State 'earlier' is "Reported 29/12,
happened 27/12". day_records says whether a date is open or final, when it was published, what
was read for it and what could not be read. A date is filled while it is today, completed by the next 6 AM fetch, published at 9 AM and
final when every post of it was read. A final date never changes silently: a late report is marked "Added later", a reviewer's correction
is written to day_log.
"""
import json, logging, re
import settings
from datetime import date, datetime, timedelta, timezone
import pipeline as p
import dates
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
    if "action_id" not in [r[1] for r in con.execute("PRAGMA table_info(day_log)")]:
        con.execute("ALTER TABLE day_log ADD COLUMN action_id INTEGER")        # the reviewer's action a correction answers, so that each is applied once
    if "published_at" not in [r[1] for r in con.execute("PRAGMA table_info(day_records)")]:
        con.execute("ALTER TABLE day_records ADD COLUMN published_at TEXT")

def _dates(a, b):
    while a <= b:
        yield a
        a += timedelta(days=1)

def _counts(con, inc_id):
    """People's and railway reports only: an incident made of test reports or old TomTom records is in no daily record."""
    return con.execute("SELECT posted_at, source, url, text FROM incident_reports WHERE incident_id=? AND source != 'tomtom' AND COALESCE(is_test, 0)=0 ORDER BY posted_at",
                       (inc_id,)).fetchall()

def _solved(inc):
    """The date on which it ended. When the clock ended it because the stated last day had passed, that is the day after, also at 00:05."""
    if not inc["resolved_at"] or inc["status"] != "resolved":
        return None
    at = p.parse_time(inc["resolved_at"]).astimezone(p.IST).date()
    return at if inc["end_date"] and at.isoformat() > inc["end_date"] else p.report_day(inc["resolved_at"])

def happened(con, inc, reports, first):
    """The day the event itself happened, when the reports state one before the day they arrived. Else None: a date is never guessed."""
    import details
    if inc["start_date"] or inc["stays"] or inc["kind"] == "service_issue":
        return None
    when = details.event_day(dict(inc), reports)
    if when["label"] != "stated":
        row = con.execute("SELECT data FROM incident_details WHERE incident_id=?", (inc["id"],)).fetchone()
        when = {"iso": json.loads(row["data"] or "{}").get("day") if row else None}
    d = date.fromisoformat(when["iso"][:10]) if when["iso"] else None
    return d if d and d < first else None

def active_dates(inc, reports, today, event=None):
    """-> [date, ...] up to today: the days with a report, every day a notice covers, a closure until it reopens, and a complaint for a week
    after its latest report. Reports count in the daily report they arrived in (p.report_day). `event` is the stated day of an event that was
    reported later; it is active on that day, and the day it was first reported on is kept too."""
    seen = sorted({p.report_day(r["posted_at"]) for r in reports if r["posted_at"]})
    if not seen:
        return []
    news = sorted({p.report_day(r["posted_at"]) for r in reports if r["posted_at"] and not story.is_comment(r["url"])})
    seen = news or seen                                  # a comment is written whenever somebody watches the video
    if inc["category"] == "accident":
        seen = seen[:1]                                  # a crash happens on one day; the stories that follow do not repeat it
    first, last = seen[0], seen[-1]
    start = date.fromisoformat(inc["start_date"]) if inc["start_date"] else None
    end = date.fromisoformat(inc["end_date"]) if inc["end_date"] else None
    solved = _solved(inc)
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
        days = {d for d in days if d >= start} or {start}      # before it starts it is a plan; reported the evening before, it is on its own day
    if end:
        days = {d for d in days if d <= end or d in seen}
    if event:
        days.add(event)
    return sorted(d for d in days if d <= today)

def listed_dates(con, inc, reports, today):
    """-> ([date, ...], {date: when it was over}). The dates of the main list: those with a report posted in their own 6 AM to 6 AM. A comment
    under an old video is no new report, later stories about a crash do not repeat it, and before a notice starts it is a plan. After the day it
    was reported reopened or cleared it is listed again only when a report says that it is back."""
    dated = [r for r in reports if r["posted_at"]]
    seen = sorted({p.report_day(r["posted_at"]) for r in dated if not story.is_comment(r["url"])}) or sorted({p.report_day(r["posted_at"]) for r in dated})[:1]
    if inc["category"] == "accident":
        seen = seen[:1]
    if inc["start_date"]:                                # told only before its start, it stays on the day it was told
        seen = [d for d in seen if d.isoformat() >= inc["start_date"]] or seen[-1:]
    out, over = [], {}
    for d in (d for d in seen if d <= today):
        t = p.cleared(con, inc["id"], p._until(d.isoformat()))
        if t and p.report_day(t.isoformat()) < d:
            continue
        if t:
            over[d] = t
        out.append(d)
    return out, over

def rows_for(con, inc, today):
    """What incident_days should hold for one incident."""
    if inc["verification"] == "rejected" or inc["review_status"] in ("rejected", "merged"):
        return {}
    reports = _counts(con, inc["id"])
    arrived = [p.report_day(r["posted_at"]) for r in reports if r["posted_at"]]
    event = happened(con, inc, reports, min(arrived)) if arrived else None
    (days, over), out = listed_dates(con, inc, reports, today), {}
    end = date.fromisoformat(inc["end_date"]) if inc["end_date"] else None
    late = lambda d: event and d == days[0] or end and d > end      # listed because it was reported then, not because it happened then
    solved = _solved(inc) if inc["review_status"] == "resolved" else None      # a reviewer closed it on a day on which it was reported
    ended = "reopened" if inc["stays"] else "cleared"
    first = days[0] if days else None
    for d in days:
        mine = [r["posted_at"] for r in reports if r["posted_at"] and p.report_day(r["posted_at"]) == d]
        now = d == today
        done = d in over or solved == d
        status = "resolved" if done else inc["status"] if now or d == days[-1] else "ongoing"
        if any(first <= x < d for x in over):             # closed again after it had reopened: a new start
            first = d
        out[d.isoformat()] = dict(
            first_report=min(mine, key=p.parse_time) if mine else None, last_report=max(mine, key=p.parse_time) if mine else None, n_reports=len(mine),
            state=ended if done and d != first else "earlier" if late(d) else ended if done else "new" if d == first else "continuing", day_no=(d - first).days + 1,
            severity=inc["severity"] if now else max(inc["severity"] or 0, inc["peak_severity"] or 0),
            severity_band=inc["severity_band"] if now else p.band(max(inc["severity"] or 0, inc["peak_severity"] or 0)),
            verification=inc["verification"], verify_confidence=inc["verify_confidence"], status=status,
            main_category=inc["main_category"], sub_category=inc["sub_category"], place=inc["place"])
    return out

# an agency said it itself, or the report names the agency that did
AGENCY = re.compile(r"(?:police|GCTP|CMRL|Southern Railway|MTC|corporation|GCC|highways|collector|காவல் ?துறை|போலீஸ்|தெற்கு ரயில்வே|மாநகராட்சி)[^.|]{0,60}(?:announc|issued|advis|notif|order|அறிவி)", re.I)

def still_in_force(con, on=None):
    """Dated notices that are valid on a date without a report of that date: "Valid till 3 Jan, last reported 28 Dec". Not in the main list and
    not in its numbers. A closure without an end date is here only when an agency announced it. Railway running records are not notices."""
    import planned
    today = p.report_today().isoformat()
    on, out = on or today, []
    until, day = p._until(on), date.fromisoformat(on)
    rows = con.execute("SELECT * FROM incidents i WHERE first_seen <= ? AND verification != 'rejected' AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') "
                       "AND id NOT IN (SELECT incident_id FROM incident_days WHERE date=?) AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id "
                       "AND r.source IN ('news', 'official')) ORDER BY id", (until.isoformat(), on)).fetchall()
    for inc in rows:
        reports = [r for r in _counts(con, inc["id"]) if r["posted_at"] and p.parse_time(r["posted_at"]) <= until]
        told = [r for r in reports if r["source"] in ("news", "official") and not story.is_comment(r["url"])]
        if not told or inc["review_status"] == "resolved" and (inc["resolved_at"] or "") <= until.isoformat() or p.cleared(con, inc["id"], until):
            continue
        spans = [(inc["start_date"], inc["end_date"])] if inc["end_date"] and inc["sub_category"] in planned.CAN else []
        for r in told:
            if r["source"] == "official":                # a notice carries its own dates, also when it is one of several about the same line
                a, b = dates.stated_range(r["text"], p.parse_time(r["posted_at"]), weekdays=False)
                spans += [(a and a.isoformat(), b.isoformat())] if b else []
        ends = [b for a, b in spans if (a or "") <= on <= b]
        official = any(r["source"] == "official" or AGENCY.search(r["text"] or "") for r in told)
        if not ends and not (inc["stays"] and not inc["end_date"] and (inc["start_date"] or "") <= on and official):
            continue
        last = max(p.report_day(r["posted_at"]) for r in told)
        src = max(told, key=lambda r: p.parse_time(r["posted_at"]))
        out.append({"id": inc["id"], "main_category": inc["main_category"], "sub_category": inc["sub_category"], "place": inc["place"], "valid_till": max(ends) if ends else None,
                    "last_reported": last.isoformat(), "title": re.split(r"\n| - (?=[^-]{2,40}$)", (src["text"] or "").strip())[0][:160], "url": src["url"] if (src["url"] or "").startswith("http") else None})
    return sorted(out, key=lambda x: (x["valid_till"] or "9", x["id"]))

def _log(con, d, inc_id, what, note, action_id=None):
    con.execute("INSERT INTO day_log(date, incident_id, at, what, note, action_id) VALUES(?,?,?,?,?,?)", (d, inc_id, p.now_iso(), what, note, action_id))

def _put(con, inc_id, d, row, added_at=None):
    cols = list(row)
    con.execute(f"INSERT OR REPLACE INTO incident_days(incident_id, date, {', '.join(cols)}, added_at) VALUES({','.join('?' * (len(cols) + 3))})",
                (inc_id, d, *row.values(), added_at))

def _reviewed_after(con, inc_id, closed_at):
    return con.execute("SELECT id, actor, action, details, at FROM review_actions WHERE incident_id=? AND at > ? AND (actor != 'System' OR action='merge') ORDER BY id DESC LIMIT 1",
                       (inc_id, closed_at or "")).fetchone()

def _severity_then(con, inc, d, old, split):
    """The severity of a closed date after a split: from what was reported by then, not from what came later. A report that moved in is like one
    that arrived late: the date keeps the level it was closed with."""
    import action, severity
    if split.get("mode") == "move" and split.get("went_to") == inc["id"] and old["sub_category"] == inc["sub_category"]:
        return {k: old[k] for k in ("severity", "severity_band")}
    if action.level(con, inc["id"]):                      # an official set it
        return {}
    score = severity.work_out(con, inc, p._until(d).isoformat())["score"]
    return {"severity": score, "severity_band": p.band(score)}

def update_incident(con, inc_id, today=None):
    """Bring one incident's rows up to date. Open dates simply follow the incident. In a final date only two things can happen, and both leave
    a trace: a report that arrived late, and a reviewer's correction. -> the dates that changed"""
    today = today or p.report_today()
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
        said = act and {"split": "a report was taken out or moved here", "undo_split": "a report was put back", "not_support": "outside evidence did not support it"}.get(act["action"])
        if said and old and not con.execute("SELECT 1 FROM day_log WHERE date=? AND incident_id=? AND what='correction' AND (action_id=? OR action_id IS NULL AND at > ? AND note LIKE ?)",
                                            (d, inc_id, act["id"], act["at"], f"{act['actor']}: {said}%")).fetchone():
            # a reviewer took a report out or put it back: this date is worked out again, once, and the log says so
            if new:
                new.update(_severity_then(con, inc, d, old, json.loads(act["details"] or "{}")))
            if new is None:
                con.execute("DELETE FROM incident_days WHERE incident_id=? AND date=?", (inc_id, d))
            elif any(old[k] != v for k, v in new.items()):
                _put(con, inc_id, d, new, old["added_at"])
            else:
                continue
            _log(con, d, inc_id, "correction", f"{act['actor']}: {said}" + ("" if new else "; nothing else was reported that day"), act["id"])
        elif old is None and new:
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
        elif old and new and act and act["action"] == "set_priority" and old["severity_band"] != new["severity_band"]:
            _put(con, inc_id, d, {**{k: old[k] for k in new}, **{k: new[k] for k in ("severity", "severity_band")}}, old["added_at"])
            _log(con, d, inc_id, "correction", f"{act['actor']}: priority {old['severity_band']} -> {new['severity_band']}")
        else:
            continue
        touched.add(d)
    for d in touched:
        con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (d,))
        retotal(con, d)
    return touched

def confirmed_only(d, i=""):
    """SQL for the setting "publish only confirmed issues" (off): a published date then leaves out what no reviewer has confirmed."""
    on = settings.PUBLISH_CONFIRMED_ONLY and date.fromisoformat(d) < p.report_today()
    return f" AND COALESCE({i}review_status, 'pending') IN ('confirmed', 'resolved')" if on else ""

# the railway records of long-distance trains are listed on request and never counted
COUNTED = ("NOT (COALESCE(i.long_distance, 0)=1 AND NOT EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom', 'railway')))")

def totals(con, d):
    t = {m: {"incidents": 0, "complaints": 0} for m in tx.MAIN_LABEL}
    t["undecided"] = {"incidents": 0, "complaints": 0}
    for r in con.execute("SELECT x.main_category m, i.kind k, count(*) n FROM incident_days x JOIN incidents i ON i.id=x.incident_id WHERE x.date=? AND "
                         + COUNTED + confirmed_only(d, "i.") + " GROUP BY 1, 2", (d,)):
        t.setdefault(r["m"] or "undecided", {"incidents": 0, "complaints": 0})["complaints" if r["k"] == "service_issue" else "incidents"] += r["n"]
    return t

def retotal(con, d):
    con.execute("UPDATE day_records SET totals=? WHERE date=?", (json.dumps(totals(con, d)), d))

def update(con, everything=False):
    """After new posts were read, and every few minutes: rows for whatever changed since the last time, and for what is still going on."""
    today = p.report_today()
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
    today = p.report_today()
    update(con, everything=True)
    for r in con.execute("SELECT source, source_id, posted_at, fetched_at FROM raw_posts WHERE source NOT IN ('tomtom', 'citizen', 'demo') AND COALESCE(is_test, 0)=0 AND posted_at IS NOT NULL").fetchall():
        d = p.report_day(r["posted_at"])
        if d > today or not r["fetched_at"] or not 0 <= (p.report_day(r["fetched_at"]) - d).days <= 1:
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
    today = p.report_today()
    first = max(p.report_day(since) if since else today - timedelta(days=1), today - timedelta(days=CATCH_UP_DAYS))
    for d in _dates(first, today):
        state = con.execute("SELECT state FROM day_records WHERE date=?", (d.isoformat(),)).fetchone()
        if state and state[0] == "final":
            continue
        for job, r in results.items():
            if job != "poll_railways" or d == today:     # RailRadar only answers for now, not for a day that has passed
                note_source(con, d.isoformat(), job, r)
            elif r == "failed":
                note_source(con, d.isoformat(), job, r)

def publish_time(d):
    """When the report of a date is published: PUBLISH_HOUR on the next morning, in UTC."""
    n = d + timedelta(days=1)
    return datetime(n.year, n.month, n.day, settings.PUBLISH_HOUR, tzinfo=p.IST).astimezone(timezone.utc)

def waiting(con, d):
    """How many posts of a date are fetched but not read yet."""
    return con.execute("SELECT count(*) FROM raw_posts WHERE processed=0 AND source != 'tomtom' AND (posted_at IS NULL OR report_day(posted_at)=?)", (d,)).fetchone()[0]

def preparing(con):
    """Is yesterday's report still to be published?"""
    r = con.execute("SELECT state, published_at FROM day_records WHERE date=?", ((p.report_today() - timedelta(days=1)).isoformat(),)).fetchone()
    return not r or r["state"] != "final" and not r["published_at"]

def close_due(con):
    """Publish and close the dates that are due, oldest first. A date is published at PUBLISH_HOUR when the fetch after its end is done, with
    whatever is ready; it becomes final when all its posts were read, and not before the dates in front of it. -> the dates closed now"""
    want = con.execute("SELECT value FROM cursors WHERE source='close_before'").fetchone()
    now = datetime.now(timezone.utc)
    if not want:
        return []
    last = date.fromisoformat(want[0]) - timedelta(days=1)      # the last date that was completely fetched
    if now < publish_time(last):
        last -= timedelta(days=1)
    done = con.execute("SELECT max(date) FROM day_records WHERE state='final'").fetchone()[0]
    if done and done >= last.isoformat() and not con.execute("SELECT 1 FROM day_records WHERE state='open' AND date <= ?", (last.isoformat(),)).fetchone():
        return []
    want, out = [(last + timedelta(days=1)).isoformat()], []
    due = [r["date"] for r in con.execute("SELECT date FROM day_records WHERE state='open' AND published_at IS NOT NULL AND date <= ? ORDER BY date", (last.isoformat(),))]
    if due and due[-1] == last.isoformat() and waiting(con, due[0]):
        return []                                        # published already, and its posts are still being read
    update(con)
    known = [r[0] for r in con.execute("SELECT date FROM day_records ORDER BY date")]
    if known:                                            # days on which the laptop never ran get a record too, which says so
        for d in _dates(max(date.fromisoformat(known[0]), date.fromisoformat(want[0]) - timedelta(days=60)), date.fromisoformat(want[0]) - timedelta(days=1)):
            con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (d.isoformat(),))
    held = False
    for r in con.execute("SELECT date FROM day_records WHERE state='open' AND date < ? ORDER BY date", (want[0],)).fetchall():
        retotal(con, r["date"])
        con.execute("UPDATE day_records SET published_at=COALESCE(published_at, ?) WHERE date=?", (p.now_iso(), r["date"]))
        if waiting(con, r["date"]) or held:
            held = True                                  # one day at a time: a later date is not final before this one
            continue
        con.execute("UPDATE day_records SET state='final', closed_at=? WHERE date=?", (p.now_iso(), r["date"]))
        out.append(r["date"])
    con.commit()
    if out:
        log.info("daily record closed: %s", ", ".join(out))
    return out

# ---------------------------------------------------------------- reading
def phase(r, today, now=None):
    """partial = being filled now; preparing = complete at the next PUBLISH_HOUR; late = that hour has passed but the morning fetch is not
    done; published = shown, some posts still to be read; final."""
    if r["state"] == "final":
        return "final"
    if r["published_at"]:
        return "published"
    if r["date"] >= today:
        return "partial"
    return "preparing" if (now or datetime.now(timezone.utc)) < publish_time(date.fromisoformat(r["date"])) else "late"

def _public(con, r, names, today):
    src = json.loads(r["sources"] or "{}")
    sources = [{"job": k, "name": names.get(k, k), **v} for k, v in src.items()]
    failed = {k for k, v in src.items() if v["state"] == "failed"}
    had = totals(con, r["date"]) if settings.PUBLISH_CONFIRMED_ONLY else json.loads(r["totals"] or "{}")
    out = {}
    for m in tx.MAIN_LABEL:
        t = had.get(m, {"incidents": 0, "complaints": 0})
        n = t["incidents"] + t["complaints"]
        # a zero is only a zero when what feeds this category was read
        known = n or any(feeds(k, m) and v["state"] in ("ok", "partly") for k, v in src.items()) and not any(feeds(k, m) for k in failed)
        out[m] = {**t, "total": n if known else None}
    u = had.get("undecided", {"incidents": 0, "complaints": 0})
    return {"date": r["date"], "state": "final" if r["state"] == "final" else "open", "is_today": r["date"] == today, "recorded": bool(src) or any(t["total"] for t in out.values()),
            "fetched": bool(src), "rebuilt": bool(r["rebuilt"]), "closed_at": r["closed_at"], "phase": phase(r, today),
            "publish_at": publish_time(date.fromisoformat(r["date"])).isoformat(), "waiting": 0 if r["state"] == "final" else waiting(con, r["date"]), "totals": out, "total": sum(t["total"] or 0 for t in out.values()) + u["incidents"] + u["complaints"],
            "sources": sources, "failed": [s["name"] for s in sources if s["state"] == "failed"]}

def _missing(d, today):
    return {"date": d, "state": "open" if d == today else "none", "is_today": d == today, "recorded": False, "fetched": False, "rebuilt": False, "closed_at": None, "phase": "partial" if d == today else "none",
            "publish_at": publish_time(date.fromisoformat(d)).isoformat(), "waiting": 0,
            "totals": {m: {"incidents": 0, "complaints": 0, "total": None} for m in tx.MAIN_LABEL}, "total": 0, "sources": [], "failed": []}

def listing(con, names):
    """Every date from the first record to today; a date without a record is in the list and says so."""
    today = p.report_today().isoformat()
    rows = {r["date"]: r for r in con.execute("SELECT * FROM day_records WHERE date <= ? ORDER BY date", (today,))}
    if not rows:
        return [_missing(today, today)]
    return [_public(con, rows[d], names, today) if d in rows else _missing(d, today)
            for d in (x.isoformat() for x in _dates(date.fromisoformat(min(rows)), date.fromisoformat(today)))]

def cycle(con):
    """What the page needs to choose its date: the last published one, and when the next one comes."""
    today = p.report_today()
    last = con.execute("SELECT max(date) FROM day_records WHERE (state='final' OR published_at IS NOT NULL) AND date < ?", (today.isoformat(),)).fetchone()[0]
    y, at = (today - timedelta(days=1)).isoformat(), publish_time(today - timedelta(days=1))
    return {"today": today.isoformat(), "day_start": settings.DAY_START, "published": last, "preparing": y if preparing(con) else None, "next_update": at.isoformat() if preparing(con) else publish_time(today).isoformat(),
            "late": preparing(con) and datetime.now(timezone.utc) >= at, "waiting": waiting(con, y), "confirmed_only": settings.PUBLISH_CONFIRMED_ONLY}

def one(con, d, names):
    today = p.report_today().isoformat()
    r = con.execute("SELECT * FROM day_records WHERE date=?", (d,)).fetchone()
    out = _public(con, r, names, today) if r else _missing(d, today)
    out["changes"] = [dict(x) for x in con.execute("SELECT incident_id, at, what, note FROM day_log WHERE date=? ORDER BY id", (d,))]
    return out

def ON(d):
    """SQL that keeps the incidents of one date's record. `d` has been checked to be a date."""
    return f"id IN (SELECT incident_id FROM incident_days WHERE date='{date.fromisoformat(d).isoformat()}')" + confirmed_only(d)
