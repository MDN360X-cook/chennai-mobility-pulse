"""Daily records from 6 AM to 6 AM, the 6 AM fetch, publishing at 9 AM and Sync now. No network, no AI, and a clock that the test moves."""
import csv, io, json, os, tempfile, threading, time
from datetime import datetime, timedelta, timezone
import requests
def _offline(*a, **k): raise requests.ConnectionError("no network in tests")
requests.Session.request = _offline
import pipeline as p, collectors as c, days, review, commitments, app as a

class Clock(datetime):
    at = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)
    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz else cls.at.replace(tzinfo=None)
for m in (p, c, days, a, commitments): m.datetime = Clock
def clock(day, hour, minute=0, month=12, year=2026): Clock.at = datetime(year, month, day, hour, minute, tzinfo=p.IST).astimezone(timezone.utc)
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
p.geocode = lambda *a: None
p.llm_json = lambda con, prompt: None

def fresh():
    p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db")
    c.db().close()
    return p.db()

def add(con, text, at, source="news", author=None):
    c.save(con, source, f"{text[:60]}{at}", text, author or text[:20], at.astimezone(timezone.utc).isoformat(), ""); con.commit()

def read(con):
    while p.process_batch(con): pass
    p.refresh_statuses(con); con.commit()
    days.update(con)
    return days.close_due(con)

ist = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=p.IST)
rows = lambda con, d: {r["place"]: dict(r) for r in con.execute("SELECT * FROM incident_days WHERE date=?", (d,))}
state = lambda con, d: (con.execute("SELECT state FROM day_records WHERE date=?", (d,)).fetchone() or [None])[0]
def good(): pass
def sources(con, **posts):
    """Collectors that answer; each brings its posts once."""
    def job(name, items):
        def run():
            c._tally.ok += 1
            for text, at in items: add_k(text, at)
        run.__name__ = name
        return run
    def add_k(text, at):
        k = c.db(); add(k, text, at); k.close()
    return [(job(n, i), 1) for n, i in posts.items()]

# ---- one row per incident per date with a report (B2b: before, a closure was on every date until it reopened); reports are filed by when they were posted
con = fresh()
clock(29, 12)
add(con, "Adyar flyover closed for metro work", ist(29, 8))
add(con, "Accident at Porur, two hurt", ist(29, 5, 59))            # one minute before the 29th starts
read(con)
assert set(rows(con, "2026-12-28")) == {"Porur"} and set(rows(con, "2026-12-29")) == {"Adyar"}
assert rows(con, "2026-12-29")["Adyar"]["state"] == "new" and not rows(con, "2026-12-30")       # no future dates in advance
clock(31, 10); read(con)
assert not rows(con, "2026-12-30") and not rows(con, "2026-12-31")      # nobody reported it on those dates
add(con, "Adyar flyover still closed, long queues", ist(31, 9)); read(con)
adyar = [rows(con, f"2026-12-{d}")["Adyar"] for d in (29, 31)]
assert [(r["state"], r["day_no"], r["n_reports"]) for r in adyar] == [("new", 1, 1), ("continuing", 3, 1)] and not rows(con, "2026-12-30"), adyar
assert "Porur" not in rows(con, "2026-12-29")                       # an accident is on the day it was reported
got = [x for x in a.incidents("2026-12-31")["incidents"]]
assert [(x["place"], x["day"]["state"], x["day"]["day_no"]) for x in got] == [("Adyar", "continuing", 3)]
i = got[0]["id"]
con.execute("UPDATE incidents SET status='resolved', review_status='resolved', resolved_at=?, updated_at=? WHERE id=?", (ist(31, 9).astimezone(timezone.utc).isoformat(), p.now_iso(), i)); con.commit()
days.update(con); clock(2, 10, month=1, year=2027); days.update(con)
assert rows(con, "2026-12-31")["Adyar"]["state"] == "reopened" and not rows(con, "2027-01-01") and not rows(con, "2027-01-02")
# 6 AM in Chennai is the border, not midnight: 5:59 belongs to the day before, 6:00 to the new day
con = fresh(); clock(30, 5, 59); assert p.report_today().isoformat() == "2026-12-29"
clock(30, 6); assert p.report_today().isoformat() == "2026-12-30"
clock(30, 7); add(con, "Accident at Guindy, road blocked", ist(30, 5, 59)); add(con, "Accident at Porur, two hurt", ist(30, 6)); read(con)
assert set(rows(con, "2026-12-29")) == {"Guindy"} and set(rows(con, "2026-12-30")) == {"Porur"}
# the change of year: 1 January, 2 AM, is still in the report of 31 December
con = fresh(); clock(1, 7, month=1, year=2027)
add(con, "Accident at Guindy, road blocked", datetime(2027, 1, 1, 2, tzinfo=p.IST)); add(con, "Accident at Porur, two hurt", datetime(2027, 1, 1, 6, tzinfo=p.IST)); read(con)
assert set(rows(con, "2026-12-31")) == {"Guindy"} and set(rows(con, "2027-01-01")) == {"Porur"}

# ---- 6 AM fetch, 9 AM publishing
con = fresh(); clock(29, 6)
c.JOBS = sources(con, poll_rss=[("Accident at Guindy, two hurt", ist(29, 6))]); c.fetch_all(); read(con)
clock(29, 9, 1); assert read(con) == ["2026-12-28"]                   # the day before, which had nothing
clock(30, 6, 1); assert c.fetch_due(c.get_cursor(con, "last_fetch"))
c.JOBS = sources(con, poll_rss=[("Accident at Porur, two hurt", ist(30, 5, 59)), ("Accident at Velachery, two hurt", ist(30, 6))]); c.fetch_all()
assert read(con) == [] and state(con, "2026-12-29") == "open"          # complete and read, but it is not 9 yet
day = {x["date"]: x for x in a.api_days()["days"]}
assert day["2026-12-29"]["phase"] == "preparing" and day["2026-12-30"]["phase"] == "partial"
cyc = a.api_days(); assert cyc["published"] == "2026-12-28" and cyc["preparing"] == "2026-12-29" and p.parse_time(cyc["next_update"]) == ist(30, 9) and not cyc["late"]
clock(30, 8, 59); assert days.close_due(con) == []
add(con, "Accident at Tambaram, two hurt", ist(29, 20))              # still unread when the hour comes
clock(30, 9); assert days.close_due(con) == []
cyc, day = a.api_days(), a.api_day("2026-12-29")
assert cyc["published"] == "2026-12-29" and day["phase"] == "published" and day["waiting"] == 1 and day["state"] == "open"      # what is ready goes out
assert read(con) == ["2026-12-29"] and set(rows(con, "2026-12-29")) == {"Guindy", "Porur", "Tambaram"} and a.api_day("2026-12-29")["phase"] == "final"
assert p.parse_time(a.api_days()["next_update"]) == ist(31, 9) and set(rows(con, "2026-12-30")) == {"Velachery"}
clock(31, 9, 30); assert a.api_days()["late"] and a.api_days()["published"] == "2026-12-29"        # no fetch this morning: nothing is published, and it says so

# ---- Sync now, then the 6 AM fetch: the day is completed and nothing is there twice
con = fresh(); clock(30, 6); c.JOBS = sources(con, poll_rss=[]); c.fetch_all(); read(con)
posts = [("Accident at Guindy, two hurt", ist(30, 8)), ("Accident at Porur, two hurt", ist(29, 22))]
clock(30, 12); c.JOBS = sources(con, poll_rss=posts); assert a.api_sync().status_code == 202
while c._fetching.locked(): time.sleep(.01)
read(con)
assert set(rows(con, "2026-12-30")) == {"Guindy"} and not rows(con, "2026-12-29")                  # from 6 AM today only
assert a.api_day("2026-12-30")["phase"] == "partial"
clock(31, 6); c.JOBS = sources(con, poll_rss=posts + [("Accident at Velachery, two hurt", ist(30, 23))]); c.fetch_all(); read(con)
assert {k: v["n_reports"] for k, v in rows(con, "2026-12-30").items()} == {"Guindy": 1, "Velachery": 1} and set(rows(con, "2026-12-29")) == {"Porur"}
assert con.execute("SELECT count(*) FROM raw_posts").fetchone()[0] == 3

# ---- reported later than it happened: in the report of the day it arrived, never as new, with the day it happened beside it (B2b)
con = fresh(); clock(30, 10); add(con, "Accident at Guindy on December 27, two hurt", ist(29, 10)); read(con)
assert not rows(con, "2026-12-27") and rows(con, "2026-12-29")["Guindy"]["state"] == "earlier" and not rows(con, "2026-12-28")
assert a.incidents("2026-12-29")["incidents"][0]["day"]["happened"] == "2026-12-27"

# ---- the setting "publish only confirmed issues"
days.settings.PUBLISH_CONFIRMED_ONLY = True
assert not a.incidents("2026-12-29")["incidents"] and a.api_day("2026-12-29")["total"] == 0
a.api_review_action(rows(con, "2026-12-29")["Guindy"]["incident_id"], a.ReviewAction(action="confirm", actor="Tester"))
assert len(a.incidents("2026-12-29")["incidents"]) == 1 and a.api_day("2026-12-29")["total"] == 1
days.settings.PUBLISH_CONFIRMED_ONLY = False

# ---- reports collected under the old rule (midnight) are moved once, with a note in the log
import move_days
con = fresh(); clock(30, 12); add(con, "Accident at Guindy, two hurt", ist(29, 0, 30)); read(con)
r = dict(rows(con, "2026-12-28")["Guindy"]); i = r.pop("incident_id"); r.pop("date"); r.pop("added_at")
con.execute("DELETE FROM incident_days"); days._put(con, i, "2026-12-29", r); con.execute("INSERT OR REPLACE INTO day_records(date, state, closed_at) VALUES('2026-12-28', 'final', ?), ('2026-12-29', 'final', ?)", (p.now_iso(), p.now_iso()))
assert len(move_days.plan(con)) == 2 and move_days.apply(con) == 2 and move_days.apply(con) == 0
assert set(rows(con, "2026-12-28")) == {"Guindy"} and not rows(con, "2026-12-29") and [x["what"] for x in a.api_day("2026-12-29")["changes"]] == ["moved"]

# ---- the daily fetch closes earlier days, only after everything it brought was read
con = fresh(); clock(29, 9)
c.JOBS = sources(con, poll_rss=[("Accident at Guindy, two hurt", ist(29, 7))])
c.fetch_all(); read(con)
assert state(con, "2026-12-29") == "open"
clock(30, 9, 1)
assert c.fetch_due(c.get_cursor(con, "last_fetch"))
c.JOBS = sources(con, poll_rss=[("Accident at Porur, two hurt", ist(29, 21))])
c.fetch_all()
assert not p.nothing_waiting(con) and state(con, "2026-12-29") == "open"
assert read(con) == ["2026-12-29"] and state(con, "2026-12-29") == "final" and state(con, "2026-12-30") == "open"
assert set(rows(con, "2026-12-29")) == {"Guindy", "Porur"}

# ---- a closed date never changes silently
before = {k: dict(v) for k, v in rows(con, "2026-12-29").items()}
clock(30, 15); add(con, "Accident at Velachery, two hurt", ist(29, 22)); read(con)
late = rows(con, "2026-12-29")
assert late["Velachery"]["added_at"] == p.now_iso() and {k: v for k, v in late.items() if k != "Velachery"} == before
one = a.api_day("2026-12-29")
assert one["state"] == "final" and [x["what"] for x in one["changes"]] == ["added_later"]
gid = late["Guindy"]["incident_id"]
con.execute("UPDATE incidents SET severity=99, peak_severity=99, updated_at=? WHERE id=?", (p.now_iso(), gid)); con.commit(); days.update(con)
assert rows(con, "2026-12-29")["Guindy"]["severity"] == before["Guindy"]["severity"]              # a later score is not written into the past
a.api_review_action(gid, a.ReviewAction(action="correct", actor="Tester", category="pothole"))
assert rows(con, "2026-12-29")["Guindy"]["sub_category"] == "pothole"
assert [x for x in a.api_day("2026-12-29")["changes"] if x["what"] == "correction" and "Tester" in x["note"]]
a.api_review_action(late["Porur"]["incident_id"], a.ReviewAction(action="reject", actor="Tester", reason="not true"))
assert "Porur" not in rows(con, "2026-12-29") and sum(x["what"] == "correction" for x in a.api_day("2026-12-29")["changes"]) == 2

# ---- the laptop was off for days: every missed date is closed in order, and posts of the last 7 days are taken
con = fresh(); clock(24, 9)
c.JOBS = sources(con, poll_rss=[("Accident at Guindy, two hurt", ist(24, 7))]); c.fetch_all(); read(con)
clock(29, 5, 30)                                                     # next start, before 6: the 28th's fetch was missed too
assert c.fetch_due(c.get_cursor(con, "last_fetch")) and c.look_back(con, "poll_rss") == 6
c.JOBS = sources(con, poll_rss=[("Accident at Porur, two hurt", ist(25, 10)), ("Accident at Velachery, two hurt", ist(27, 10))])
c.fetch_if_due()
closed = read(con)
assert closed == sorted(closed) and closed[-4:] == [f"2026-12-{d}" for d in range(24, 28)], closed      # at 5:30 the 28th is not over yet
assert c.fetch_due(c.get_cursor(con, "last_fetch"), ist(29, 6, 1))
assert set(rows(con, "2026-12-25")) == {"Porur"} and set(rows(con, "2026-12-27")) == {"Velachery"}
assert not c.fetch_due(c.get_cursor(con, "last_fetch"))
c.JOBS = [(lambda: (_ for _ in ()).throw(AssertionError("fetched twice")), 1)]; c.fetch_if_due()
clock(20, 9, month=1, year=2027)
assert c.look_back(con, "poll_rss") == 7
c.JOBS = sources(con, poll_rss=[]); c.fetch_all(); read(con)
gap = next(x for x in a.api_days()["days"] if x["date"] == "2027-01-05")
assert not gap["recorded"] and gap["state"] == "final" and gap["totals"]["general"]["total"] is None       # not recorded, not 0

# ---- honest gaps
con = fresh(); clock(29, 10)
def poll_rss(): c._tally.failed += 1
def poll_official(): c._tally.ok += 1
c.JOBS = [(poll_rss, 1), (poll_official, 1)]; c.fetch_all(); read(con)
day = a.api_day("2026-12-29")
assert day["failed"] == [a.JOB_NAMES["poll_rss"]] and all(t["total"] is None for t in day["totals"].values()), day
def poll_rss(): c._tally.ok += 1
clock(29, 11); c.JOBS = [(poll_rss, 1), (poll_official, 1)]; c.fetch_all()
day = a.api_day("2026-12-29")
assert not day["failed"] and day["totals"]["mtc_bus"]["total"] == 0 and day["fetched"]
def no_net(): raise requests.ConnectionError("offline")
clock(30, 9); c.JOBS = [(no_net, 1)]; c.fetch_all(); read(con)
assert state(con, "2026-12-29") == "open" and c.fetch_due(c.get_cursor(con, "last_fetch"))        # nothing answered: not closed, tried again
clock(30, 9, 15); c.JOBS = [(poll_rss, 1)]; c.fetch_if_due(); read(con)
assert state(con, "2026-12-29") == "final"

# ---- the date filter
con = fresh(); clock(29, 12); add(con, "Adyar flyover closed for metro work", ist(29, 8)); add(con, "Accident at Guindy, two hurt", ist(29, 9)); read(con)
clock(30, 12); add(con, "Accident at Porur, two hurt", ist(30, 9)); read(con)
names = lambda d: sorted(x["place"] for x in a.incidents(d)["incidents"])
assert names("2026-12-29") == ["Adyar", "Guindy"] and names("") == names("2026-12-30") == ["Porur"]
assert sorted(x["place"] for x in a.api_map_points(date="2026-12-29")["points"]) == ["Adyar", "Guindy"]
assert {x["place"] for x in a.api_localities(date="2026-12-29")["localities"]} == {"Adyar", "Guindy"}
t = a.api_trend_series(days=3, date="2026-12-29")["days"]
assert [(x["date"], x["incidents"]) for x in t] == [("2026-12-27", 0), ("2026-12-28", 0), ("2026-12-29", 2)] and not t[0]["recorded"]
out = list(csv.DictReader(io.StringIO(a.api_export("2026-12-30").body.decode("utf-8-sig"))))
assert sorted((r["place"], r["state"], r["day"]) for r in out) == [("Porur", "new", "1")]
for bad, code in (("yesterday", 400), ("2027-05-01", 404), ("2026-12-29'--", 400)):
    try: a.api_day(bad); raise SystemExit("accepted " + bad)
    except a.HTTPException as e: assert e.status_code == code
a.api_heatmap(date="2026-12-29"); a.api_clusters(date="2026-12-29"); a.api_trends("2026-12-29"); a.api_commitments("2026-12-29")

# ---- dates from before daily records existed are rebuilt once, and say so
con.executescript("DELETE FROM incident_days; DELETE FROM day_records; DELETE FROM day_log; DELETE FROM cursors")
assert days.rebuild(con) == 1 and days.rebuild(con) == 0
d29 = a.api_day("2026-12-29")
assert d29["rebuilt"] and d29["state"] == "open" and names("2026-12-29") == ["Adyar", "Guindy"]       # yesterday is closed after the next daily fetch
days.init(con); days.init(con)

# ---- Sync now
os.environ.pop("SYNC_KEY", None)
con = fresh(); clock(29, 9); c.JOBS = sources(con, poll_rss=[]); c.fetch_all(); read(con)
fetched = c.get_cursor(con, "last_fetch")
clock(30, 8); go, ran = threading.Event(), []       # the morning fetch did not run
def poll_mastodon(): raise requests.ConnectionError("down")
def slow(): ran.append(1); go.wait(5); c._tally.ok += 1; k = c.db(); add(k, "Accident at Guindy, two hurt", ist(30, 7)); k.close()
slow.__name__ = "poll_rss"
c.JOBS = [(slow, 1), (poll_mastodon, 1)]
body = lambda r: json.loads(r.body)
first, second = a.api_sync(), a.api_sync()
assert first.status_code == 202 and second.status_code == 409 and a.api_sync_state()["state"] == "running"
c.fetch_all(); go.set()                                               # the daily fetch cannot start beside it
for _ in range(100):
    if not c._fetching.locked(): break
    time.sleep(.05)
assert ran == [1] and a.api_sync_state()["message"] == "1 new post, 0 new incidents, 1 still to be read, Mastodon failed"
read(con)
s = a.api_sync_state()
assert s["state"] == "done" and s["message"] == "1 new post, 1 new incident, Mastodon failed", s
assert c.get_cursor(con, "last_fetch") == fetched and state(con, "2026-12-29") == "open" and "Guindy" in rows(con, "2026-12-30")      # closes nothing
clock(30, 8, 5); r = a.api_sync()
assert r.status_code == 429 and "08:10" in body(r)["detail"] and s["available_at"]
c.JOBS = []
for m in range(5): 
    clock(30, 10 + m); assert a.api_sync().status_code == 202
    while c._fetching.locked(): time.sleep(.01)
clock(30, 18); r = a.api_sync(); assert r.status_code == 429 and "All 6" in body(r)["detail"]
clock(31, 0, 5); os.environ["SYNC_KEY"] = "k"
try: a.api_sync(a.SyncReq(key="x")); raise SystemExit("wrong key accepted")
except a.HTTPException as e: assert e.status_code == 403
assert a.api_sync(a.SyncReq(key="k")).status_code == 202; del os.environ["SYNC_KEY"]
while c._fetching.locked(): time.sleep(.01)

# ---- RailRadar: at most once in 8 hours, whoever asks
asked = []
class R: status_code, headers, ok = 200, {}, True
R.json = lambda self: {}
os.environ["RAILRADAR_API_KEY"] = "test"; c.RAIL_STATIONS = []; c.parse_rail_exceptions = lambda j: []
old = c.requests.get; c.requests.get = lambda *x, **k: asked.append(1) or R()
clock(29, 9); con = fresh(); c.poll_railways(); clock(29, 16); c.poll_railways(); assert asked == [1]
clock(29, 17, 1); c.poll_railways(); assert asked == [1, 1]
c.requests.get = old; del os.environ["RAILRADAR_API_KEY"]
print("days ok")
