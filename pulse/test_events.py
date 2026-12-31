"""One event, one incident: later news of a crash, comments under a video, mixed-up AI answers, and a fetch that must count as done."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
os.environ["NO_COLLECTORS"] = "1"
import cma, collectors as c, dates, days, pipeline as p, planned, retention, review, same, story

def fresh():
    p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); c.db().close(); return p.db()
con = fresh()
p.verify = lambda *a: None
now = datetime.now(timezone.utc).replace(microsecond=0); ago = lambda h: (now - timedelta(hours=h)).isoformat()
TOWN = {"Sriperumbudur": (12.967, 79.946, 2000), "Kancheepuram": (12.836, 79.705, 2500), "Chengalpattu": (12.694, 79.981, 1500), "Marina": (13.05, 80.282, 1500),
        "Thillai Ganga Nagar": (12.99, 80.194, 800), "Nanganallur": (12.982, 80.189, 800)}
n = 0
def put(text, h, place, cat="accident", src="news", url=None):
    global n; n += 1
    return p.fuse(con, {"source": src, "source_id": f"s{n}", "text": text, "author_hash": f"a{n}", "posted_at": ago(h), "url": url or f"https://x/{n}"},
                  {"category": cat, "summary": text, "evidence": {}, "status": "ongoing"}, place, *TOWN[place])[0]
get = lambda i, k: con.execute(f"SELECT {k} FROM incidents WHERE id=?", (i,)).fetchone()[0]

# ---- the same crash, told for two days, in two languages, by town or by district
assert story.facts("Three killed, 34 injured as two T.N. govt. buses collide") == {"dead": 3, "hurt": 34, "rides": {"bus"}}
assert story.facts("2 அரசு பேருந்துகள் மோதி விபத்து - 3 பேர் உயிரிழப்பு; 34 பேர் காயம்") == {"dead": 3, "hurt": 34, "rides": {"bus"}}
assert story.facts("Head-on crash kills 3, injures 34")["dead"] == 3 and story.facts("மூவர் பலி")["dead"] == 3 and story.facts("காயம்")["rides"] == set()
first = put("காஞ்சிபுரத்தில் இரு அரசு பஸ்கள் நேருக்கு நேர் மோதி விபத்து; 3 பேர் உயிரிழப்பு - Dinamalar.", 40, "Kancheepuram")
assert put("Three killed, 34 injured as two T.N. govt. buses collide head-on near Sriperumbudur - The Hindu.", 38, "Sriperumbudur") == first
assert get(first, "place") == "Sriperumbudur"                        # the town is more exact than the district
end = get(first, "last_seen")
assert put("ஸ்ரீபெரும்புதூர் அருகே 2 அரசு பேருந்துகள் மோதி விபத்து - 3 பேர் உயிரிழப்பு; 34 பேர் காயம்", 30, "Sriperumbudur") == first
assert put("Sriperumbudur bus accident: compensation demanded for the families", 12, "Sriperumbudur") == first
assert get(first, "last_seen") == end and get(first, "n_reports") == 4      # told for two days, but it happened once
# ... and other crashes stay apart
assert put("செங்கல்பட்டு அருகே கார் மோதி விபத்து : 9 பைக்குகள் சேதம்", 30, "Chengalpattu") != first
assert put("Lorry hits car near Sriperumbudur, one killed", 20, "Sriperumbudur") != first
assert put("12 killed as buses collide near Sriperumbudur", 14, "Sriperumbudur") != first
a = put("Bike accident at Marina, one killed", 40, "Marina"); assert put("Bike hits car at Marina, one killed", 20, "Marina") != a      # one death and a bike: too common
a = put("Thillai Ganga Nagar subway accident: will they wake up at least now? - The Hindu.", 30, "Thillai Ganga Nagar")
assert put("Thillai Ganga Nagar subway accident: will they wake up at least now?. The fatal accident in Nanganallur", 28, "Nanganallur") == a

# ---- comments under a video
V = "https://www.youtube.com/watch?v=abcdefghijk"; T = '[Comment on video "Marina beach road flooded"] '
flood = put("Marina beach road flooded (Polimer)", 9, "Marina", "waterlogging", url=V)
for k in range(3): assert put(T + f"super mazhai {k}", 6 - k, "Marina", "waterlogging", "youtube", V + f"&lc={k}") == flood
assert (get(flood, "n_reports"), get(flood, "n_independent"), get(flood, "last_seen")) == (4, 1, ago(9))      # reactions are not witnesses
assert put(T + "Adyar bridge is jammed too", 5, "Marina", "waterlogging", "youtube", V + "&lc=9") != flood      # names a place itself: its own report

# ---- a crash is listed on its own day only, and a comment adds no day
day = datetime(2026, 12, 28, 6, tzinfo=timezone.utc); rep = lambda h, url="": {"posted_at": (day + timedelta(hours=h)).isoformat(), "source": "news", "url": url}
inc = dict(start_date=None, end_date=None, resolved_at=None, status="ongoing", scope="point", stays=0, kind="incident", category="accident")
d = lambda **k: [x.day for x in days.active_dates({**inc, **k}, [rep(0), rep(24), rep(48, V + "&lc=1")], day.date() + timedelta(days=3))]
assert d() == [28] and d(category="waterlogging") == [28, 29]

# ---- stored duplicates are joined once, and never those a reviewer has touched
con = fresh(); n = 100
real, p._same_video, near, find = p._same_video, lambda *a: None, story.near, same.find; story.near = lambda *a: False; same.find = lambda *a: (None, [])      # as it was before
ids = [put("Three killed, 34 injured as two buses collide near Sriperumbudur", 40 - 3 * k, "Sriperumbudur") for k in range(3)]
wet = [put("Marina beach road flooded", 30, "Marina", "waterlogging", url=V), put(T + "mazhai", 20, "Marina", "waterlogging", "youtube", V + "&lc=1")]
p._same_video, story.near, same.find = real, near, find
assert len(set(ids + wet)) == 5
con.execute("UPDATE incidents SET review_status='confirmed', reviewed_by='R' WHERE id=?", (ids[2],))
assert review.join_duplicates(con) == 2 and review.join_duplicates(con) == 0
assert get(ids[1], "merged_into") == ids[0] and get(wet[1], "merged_into") == wet[0] and get(ids[2], "review_status") == "confirmed"
assert get(ids[0], "last_seen") == ago(40) and [r[0] for r in con.execute("SELECT actor FROM review_actions")] == ["System"] * 2

# ---- AI answers that belong to another post of the batch
con = fresh(); asked = []
bus, memu = "Three killed as buses collide near Sriperumbudur", "Arakkonam–Kadapa MEMU trains cancelled till Jan 3 - News Today"
ans = lambda i, sub, said: {"i": i, "is_mobility": True, "sub_category": sub, "relevance": 1, "evidence_spans": [said]}
replies = [[ans(0, "accident", "buses collide near Sriperumbudur"), ans(1, "accident", "buses collide near Sriperumbudur"), ans(7, "accident", "x")], [ans(0, "suburban_cancelled", "MEMU trains cancelled")]]
p.llm_json = lambda con, prompt: (asked.append(prompt), {"results": replies.pop(0)})[1]
post = lambda t: {"text": t, "posted_at": ago(1), "author_hash": "x"}
got = p.extract_batch(con, [post(bus), post(memu)])
assert [x["sub_category"] for x in got] == ["accident", "suburban_cancelled"] and len(asked) == 2 and "buses collide" not in asked[1].split("[0]")[-1]
replies = [[ans(0, "accident", "buses collide")]]; asked.clear()
assert p.extract_batch(con, [post(memu)])[0].get("_fallback") and len(asked) == 1            # wrong again: the keyword rules decide, no endless asking

# ---- "15 days in January" is not 15 January
at = datetime(2026, 12, 29, 15, tzinfo=timezone.utc); D = lambda t: tuple(x and x.isoformat() if hasattr(x, "isoformat") else x for x in dates.plan_range(t, at))
temple = "திருத்தணி மலைக்கோவிலுக்கு அனைத்து வாகனங்கள் செல்ல ஜனவரியில் 15 நாட்கள் தடை"
assert D(temple) == (None, None, dates.MONTH_ONLY) == D("road closed for 15 days in January")
assert D("ஜனவரி 15 மேம்பாலம் மூடப்படும்")[0] == "2027-01-15" and D("flyover closed, to reopen in January")[2] is None and D("widened in August")[2] is None
assert planned.read({"sub_category": "road_closed"}, {"text": temple, "posted_at": at.isoformat()})["start"] is None

# ---- the beach belongs to the city; what is really outside does not
assert cma.in_city(13.05, 80.282) and p.authority_of("waterlogging", 13.05, 80.282) == "GCC" and not cma.in_city(12.967, 79.946)
assert not [g["name"] for g in p.GAZ.places if g["name"] in ("Kovilambakkam", "Perumbakkam", "Medavakkam") and cma.in_city(g["lat"], g["lon"])]

# ---- the morning fetch counts as done, with claim checks in the database and even when the clean-up fails
def ok_source(): c._tally.ok += 1
con = fresh(); con.execute("INSERT INTO claim_checks(incident_id, claim, supporting, contradicting, checked_at) VALUES(1,'x','[]','[]',?)", (ago(1),)); con.commit()
c.JOBS = [(ok_source, 1)]
def broken(k, now=None): k.execute("UPDATE raw_posts SET text=text"); k.execute("INSERT INTO cursors VALUES('x','y')"); raise TypeError("clean-up")
for clean in (retention.clean_youtube, broken):
    con.execute("DELETE FROM cursors"); con.commit(); retention.clean_youtube = clean
    c.fetch_all()
    assert c.get_cursor(con, "last_fetch") and c.get_cursor(con, "close_before") and not c.get_cursor(con, "x")
    con.execute("PRAGMA busy_timeout=500"); con.execute("INSERT OR REPLACE INTO cursors VALUES('free','1')"); con.commit()      # no lock left behind
k = c.db(); assert __import__("importlib").reload(retention).clean_youtube(k) == 0 and k.row_factory is None; k.close()      # plain tuples, as the collectors use
class S:
    def add_job(self, fn, trigger, **k): assert k["misfire_grace_time"] is None, fn      # a laptop waking up is always late
c._add_daily(S())
print("events ok")
