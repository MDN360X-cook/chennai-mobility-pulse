"""Closures stay open until someone says they ended. Other problems fade only when we have looked again since the last report."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
import pipeline as p, collectors as c, dates, review, app

T = datetime(2026, 12, 27, 5, tzinfo=timezone.utc)
end = lambda t: str(dates.stated_end(t, T))
assert end("Flyover closed until January 3") == end("29 December to 3 January") == end("இன்றுமுதல் ஜன. 3 வரை மூடல்") == end("ஜனவரி 3-ம் தேதி வரை") == "2027-01-03"
assert end("closed till 30th Dec") == "2026-12-30" and end("up to 5 km") == end("postponed to Jan 5") == end("closed on December 29") == end("until Feb 30") == "None"

p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db()
NOW = datetime.now(timezone.utc)
ago = lambda h: (NOW - timedelta(hours=h)).isoformat()
def fetched(h): con.execute("INSERT OR REPLACE INTO cursors VALUES('last_fetch', ?)", (ago(h),))
def inc(cat, *reports):
    i = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) VALUES(?,'Adyar',13.0,80.25,800,?,?)",
                    (cat, ago(reports[0][1]), ago(reports[-1][1]))).lastrowid
    for k, (text, h, st, *who) in enumerate(reports):
        con.execute("INSERT INTO incident_reports(incident_id,source,source_id,text,author_hash,posted_at,relation,analysis) VALUES(?,'news',?,?,?,?,'original',?)",
                    (i, f"{i}-{k}", text, who[0] if who else f"a{k}", ago(h), json.dumps({"status": st})))
    p.refresh_status(con, i); return i
st = lambda i, now=None: p.incident_status(con, i, now)[0]
fetched(1)
shut = inc("road_blocked", ("Adyar flyover closed for metro work", 30, "ongoing"))
assert st(shut) == "ongoing" and st(inc("road_blocked", ("அடையாறு மேம்பாலம் இன்று மூடல்", 30, None))) == "ongoing"
assert st(shut, NOW + timedelta(days=5)) == "ongoing" and st(shut, NOW + timedelta(days=7)) == "needs_check"
assert st(inc("road_blocked", ("Adyar flyover closed", 30, "ongoing"), ("Adyar flyover reopened", 2, "resolved"))) == "resolved"      # one publisher is enough for a reopening (B2b, changed on purpose 31 Dec 2026)
assert st(inc("road_blocked", ("Adyar flyover closed", 30, "ongoing"), ("reopened", 3, "resolved"), ("open again", 2, "resolved"))) == "resolved"
assert st(inc("road_blocked", ("Lorry stalled at Adyar", 30, "ongoing"))) == "potentially_resolved"          # not a closure
last = (NOW + timedelta(days=2)).astimezone(dates.IST)
dated = inc("road_blocked", (f"Adyar road closed until {last:%B} {last.day}", 3, "ongoing"))
assert st(dated, NOW + timedelta(days=2)) == "ongoing" and st(dated, NOW + timedelta(days=3)) == "resolved"
assert "end date" in p.incident_status(con, dated, NOW + timedelta(days=3))[1]

jam = inc("congestion", ("Jam at Adyar", 10, "ongoing"))
assert st(jam) == "potentially_resolved"
fetched(11); assert st(jam) == "ongoing"                                       # nobody has looked since the last report
fetched(1)

# an old closure stays on the map and in the review queue, takes in later news of itself, but not today's jam beside it
con.execute("DELETE FROM incidents"); con.execute("DELETE FROM incident_reports")
shut = inc("road_blocked", ("Adyar flyover closed for metro work", 24 * 8, "ongoing")); jam = inc("congestion", ("Jam at Adyar", 24 * 8, "ongoing"))
row = con.execute("SELECT status, stays FROM incidents WHERE id=?", (shut,)).fetchone(); assert tuple(row) == ("needs_check", 1), tuple(row)
assert [d["id"] for d in app.incident_rows(con)] == [shut] == review.queue_ids(con)
assert any("still closed" in w for w in review.why(app.incident_rows(con)[0]))
def put(cat, sid, text):
    return p.fuse(con, {"source": "news", "source_id": sid, "text": text, "author_hash": sid, "posted_at": ago(1), "url": ""},
                  {"category": cat, "status": "ongoing", "evidence": {}}, "Adyar", 13.0, 80.25, 800)[0]
new_jam = put("congestion", "j", "Heavy traffic at Adyar"); assert new_jam not in (shut, jam)
assert put("road_blocked", "k", "Adyar flyover still closed, detours continue") == shut
assert con.execute("SELECT status FROM incidents WHERE id=?", (shut,)).fetchone()[0] == "ongoing"
con.execute("UPDATE incidents SET review_status='resolved', status='resolved' WHERE id=?", (shut,)); p.refresh_statuses(con)
assert con.execute("SELECT status FROM incidents WHERE id=?", (shut,)).fetchone()[0] == "resolved"            # the reviewer decides
print("closures ok")
