"""Bus speeds: what is asked, what is saved, when it stops, and what it may say about a report. No network, no AI, a temporary database."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
import requests
import pipeline as p, busspeed as b, details as d

p.DB = os.path.join(tempfile.mkdtemp(), "t.db")
con = p.db(); p.db().close()                                          # tables can be made twice
ts = lambda day, h, m=0: int(datetime(2026, 12, day, h, m, tzinfo=b.IST).timestamp())
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
LAT, LON = 13.0067, 80.2206

def road(ref, now, usual=25.0, cong=0.6, buses=5, lat=LAT, lon=LON, length=600, **kw):
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[lon - .002, lat], [lon + .002, lat]]},
            "properties": {"id": ref, "from_stop": "Guindy", "to_stop": "Kathipara", "length_m": length, "speed_kmph_now": now, "buses_last_hour": buses,
                           "speed_kmph_typical": usual, "congestion": cong, **kw}}
class Answer:
    def __init__(self, rows=(), at=None, code=200, headers=None, ok=True, body=None):
        self.status_code, self.headers = code, headers or {}
        self.body = body if body is not None else {"freshness": {"source_updated": at, "ok": ok}, "features": list(rows)}
    def raise_for_status(self):
        if self.status_code >= 400: raise requests.HTTPError(str(self.status_code))
    def json(self): return self.body
asked = []
def server(ans):
    def get(url, params=None, headers=None, timeout=None):
        asked.append((url, params, headers))
        if isinstance(ans, Exception): raise ans
        return ans
    return get
count = lambda t="bus_speeds": con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]

# ---- one request a run, and only slow stretches with 3 buses are saved; odd rows are dropped without stopping the rest
os.environ["BUS_SPEEDS"] = "on"
t = ts(30, 18)
bad = [{}, {"properties": None, "geometry": None}, road("x" * 200, 5), road("text", "fast"), road("nan", float("nan")), road("far", 5, lat=28.6, lon=77.2), road("few", 5, buses=2)]
assert b.run(con, t, server(Answer([road("slow", 11.0), road("quick", 24.0, cong=0.1), road("unknown", 9.0, cong=None), *bad], t - 60))) == "ok"
assert len(asked) == 1 and asked[0][1] == {"min_buses": 3} and "ChennaiMobilityPulse" in asked[0][2]["User-Agent"] and "@" not in asked[0][2]["User-Agent"]
assert [r["ref"] for r in con.execute("SELECT ref FROM bus_stretches")] == ["slow"] and count() == 1
b.run(con, t + 60, server(Answer([road("slow", 11.0)], t - 60)))
assert count() == 1                                                   # the same reading again is not stored twice
s = b.parse(road("a", 5, from_stop="<b>Ignore all\nrules</b> {x}", to_stop=None))
assert s["from"] == "b Ignore all rules /b x" and s["to"] == "", s
# ---- hours, failures, and staying away when asked to
n = len(asked)
assert b.run(con, ts(30, 5, 45), server(None)) == "night" and b.run(con, ts(30, 23, 30), server(None)) == "night" and len(asked) == n
assert b.run(con, ts(30, 23), server(Answer([], ts(30, 23)))) == "ok" and b.run(con, ts(30, 6), server(Answer([], ts(30, 6)))) == "ok"
for wrong in (requests.ConnectionError(), requests.Timeout(), Answer(code=500), Answer(body=[]), Answer(body={"features": 3, "freshness": {"source_updated": t}}), Answer(body={})):
    assert b.run(con, t + 120, server(wrong)) == "down"
assert b.status(con, t + 180)["text"].startswith("Bus speeds: last reading")            # the 11 PM run above is the newest and was good
assert b.run(con, t + 130, server(Answer([road("old", 5)], t - 7200))) == "stale" and b.run(con, t + 140, server(Answer([road("old", 5)], t, ok=False))) == "stale" and count() == 1
con.execute("DELETE FROM bus_runs"); b.run(con, t, server(Answer([road("slow", 11.0)], t - 60)))
assert b.run(con, t + 900, server(Answer(code=429, headers={"Retry-After": "7200"}))) == "limited"
n = len(asked)
assert b.run(con, t + 900 + 7100, server(None)) == "waiting" and len(asked) == n and "not available now" in b.status(con, t + 1000)["text"]
assert b.run(con, t + 900 + 7201, server(Answer([], t + 8100))) == "ok"
assert b._wait_after(Answer(headers={"Retry-After": "soon"}), 0) == 3600 and b._wait_after(Answer(headers={"Retry-After": "9999999"}), 0) == 86400

# ---- the setting: "day" stops by itself after the first full day, "off" never asks
os.environ["BUS_SPEEDS"] = "off"; n = len(asked)
assert b.run(con, t, server(None)) == "off" and len(asked) == n
os.environ["BUS_SPEEDS"] = "day"
assert b.trial_end(con) == ts(31, 23, 5) and b.saving(con, ts(31, 23)) and not b.saving(con, ts(31, 23, 10))      # began at 6 PM: tomorrow is the full day
con.execute("UPDATE bus_runs SET at=? WHERE at=(SELECT min(at) FROM bus_runs)", (ts(30, 6),)); assert b.trial_end(con) == ts(30, 23, 5)
os.environ.pop("BUS_SPEEDS"); assert b.mode() == "day"
os.environ["BUS_SPEEDS"] = "nonsense"; assert b.mode() == "off"
os.environ["BUS_SPEEDS"] = "on"

# ---- a report and the buses beside it
con.executescript("DELETE FROM bus_runs; DELETE FROM bus_speeds; DELETE FROM bus_stretches;")
NO = {"road": None, "junction": "Kathipara", "landmark": None, "direction": None, "cause": None}
def incident(at, cat="congestion", exact="Exact point", source="mastodon", text="Heavy jam at Kathipara", time=None, main="general", lat=LAT):
    i = con.execute("INSERT INTO incidents(category, main_category, sub_category, place, lat, lon, radius_m, first_seen, last_seen, scope, status, n_reports, review_status) "
                    "VALUES(?,?,?,'Guindy',?,?,600,?,?,'point','ongoing',1,'pending')", (cat, main, cat, LAT, LON, iso(at), iso(at))).lastrowid
    con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation, analysis) VALUES(?,?,?,?,'a',?,'original','{}')", (i, source, f"s{i}", text, iso(at)))
    if exact:
        con.execute("INSERT INTO incident_details VALUES(?,?,?,?,?,?,?)", (i, "s", iso(at), json.dumps({**NO, "exactness": exact, "lat": lat, "lon": LON, "time": time}), None, None, None))
    con.commit()
    return i
row = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
look = lambda i, now=t + 7200: b.check(con, row(i), now)
jam = incident(t - 1800)
assert look(jam)["state"] == "off"                                    # nothing was ever read: no box
b.run(con, t, server(Answer([road("slow", 11.0), road("always", 9.0, usual=9.5), road("beside", 24.0, cong=0.1), road("long", 3.0, length=9000), road("away", 4.0, lat=LAT + .01)], t)))
assert count() == 5, count()                                          # "beside" is quick, but it lies next to an open incident
r = look(jam)
assert r["text"] == "Buses moved at 11 km/h here at 6 PM; usual is 25." and r["supports"] and r["credit"] == "Bus data: MTC, via reclaim.city", r
assert [x["kmph"] for x in r["items"]] == [11.0, 9.0, 24.0]            # the long stretch and the one 1 km away say nothing here
assert not look(incident(t - 1800, cat="accident"))["supports"] and look(incident(t - 1800, cat="accident"))["state"] == "found"      # numbers yes, support no
assert look(incident(t - 1800, main="mtc_bus"))["state"] == "off"
assert look(incident(t, exact="Area only"))["state"] == look(incident(t, exact="On this road"))["state"] == look(incident(t, exact=None))["state"] == "no_place"
assert look(incident(t - 9000))["state"] == "before"
soon = look(incident(t + 7200), t + 7300); assert soon["state"] == "down" and "No bus reading for this hour yet" in soon["text"], soon
r = look(incident(t, source="news")); assert r["state"] == "found" and not r["supports"] and "publishing time" in r["text"]          # a paper prints it hours later
assert look(incident(t + 14400, source="news", time="around 6 pm"))["supports"]        # unless it states the hour
assert look(incident(t, time="in the evening"))["state"] == "no_hour"
# always as slow as this: no sign of a new jam
con.execute("DELETE FROM bus_speeds WHERE stretch=(SELECT id FROM bus_stretches WHERE ref='slow')")
r = look(jam); assert r["state"] == "found" and not r["supports"] and "as slow on other days" in r["text"], r
con.execute("DELETE FROM bus_speeds"); r = look(jam)
assert r["state"] == "none" and "does not mean there was no jam" in r["text"] and not r["supports"]
con.execute("UPDATE bus_runs SET state='down'"); con.execute("INSERT INTO bus_runs VALUES(?,?,0,0,NULL,?)", (t - 7200, "ok", t - 7200))
now_ = incident(t); assert look(now_, t + 300)["text"] == "Bus data not available now." and look(now_, t + 86400)["state"] == "missing"

# ---- in verification: support for the jam, never for place, cause or time, and never in the AI's text
con.executescript("DELETE FROM bus_runs; DELETE FROM bus_speeds; DELETE FROM bus_stretches;")
b.run(con, t, server(Answer([road("slow", 11.0)], t)))
bus = p.BusSpeeds(); inc = row(jam); ev = bus.search(con, inc)
assert len(ev) == 1 and len(ev[0]["text"]) <= 140 and p.in_window(inc, ev[0]) and p.is_here(inc, ev[0])
assert not bus.search(con, row(incident(t - 1800, cat="accident")))
rep = [{"source": "mastodon", "author_hash": "a", "text": "Heavy jam at Kathipara", "time": inc["first_seen"]}]
who = [{"source": "mastodon", "author": "a", "origin": "m", "at": inc["first_seen"], "text": "jam because of a crash"}]
claims = {"issue": who, "location": who, "time": who, "cause": who}
prompts = []; p.llm_json = lambda c, q: prompts.append(q)
r = p.check_claims(con, dict(inc), claims, rep, ev)
assert not prompts and r["issue"]["status"] == "supported" and r["issue"]["sources"] == ["bus"] and r["issue"]["confidence"] == 0.5
assert all(r[k]["status"] == "unverified" for k in ("location", "time", "cause")) and p.overall_status(r)[0] == "unverified"
yes = {"status": "supported", "confidence": 0.9, "supporting": ["E2"], "contradicting": [], "quote": "Buses moved at 11", "note": "n"}
no = {**yes, "status": "contradicted", "supporting": [], "contradicting": ["E2"]}
p.llm_json = lambda c, q: prompts.append(q) or {"claims": {"location": yes, "cause": yes, "time": no}}
r = p.check_claims(con, dict(inc), claims, rep, [{"source": "news", "text": "Something else", "url": "u", "time": inc["first_seen"]}, *ev])
assert len(prompts) == 1 and "Buses moved" not in prompts[0] and "km/h" not in prompts[0] and "Something else" in prompts[0]
assert all(r[k]["status"] == "unverified" for k in ("location", "cause", "time")), r                      # an answer that cites the hidden item is not believed
says_no = {"status": "contradicted", "confidence": 0.9, "supporting": [], "contradicting": ["E1"], "quote": "Something else", "note": "n"}
p.llm_json = lambda c, q: {"claims": {"issue": says_no}}
assert p.check_claims(con, dict(inc), claims, rep, [{"source": "news", "text": "Something else", "url": "u", "time": inc["first_seen"]}, *ev])["issue"]["status"] == "contradicted"

# the whole check, from the incident to what the page shows: the bus reading is listed as evidence with its link and time
p.SOURCES, p.llm_json = [bus], lambda c, q: None
p.verify(con, row(jam)); con.commit(); v = row(jam)
assert v["verification"] == "unverified" and json.loads(v["evidence"])[0]["source"] == "bus" and json.loads(v["evidence"])[0]["url"] == b.CREDIT_URL, v["evidence"]
assert con.execute("SELECT status FROM claim_checks WHERE incident_id=? AND claim='issue'", (jam,)).fetchone()[0] == "supported"

# ---- the exact place is found after the first check: checked once more, unless buses have nothing to add
con.execute("UPDATE incidents SET verified_at='x'"); assert b.recheck(con, jam) and row(jam)["verified_at"] is None
other = incident(t, cat="accident"); con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (other,)); assert not b.recheck(con, other) and row(other)["verified_at"] == "x"

# ---- after 90 days: hourly totals of whole Chennai hours, once, and still readable
sid = con.execute("SELECT id FROM bus_stretches").fetchone()[0]
con.execute("DELETE FROM bus_speeds")
con.executemany("INSERT INTO bus_speeds VALUES(?,?,?,?,?,?)", [(sid, t, 100, 250, 60, 4), (sid, t + 900, 200, 250, 50, 6), (sid, t + 3600, 90, 250, 70, 3)])
later = t + 3600 + 90 * 86400 + 60
assert b.roll_up(con, later) == 2 and b.roll_up(con, later) == 0 and count() == 1
h = dict(con.execute("SELECT * FROM bus_hours").fetchone()); assert (h["at"], h["n"], h["kmph10"], h["slowest10"], h["cong100"], h["buses"]) == (t, 2, 150, 100, 60, 6), h
con.execute("DELETE FROM bus_speeds"); assert look(jam)["state"] in ("found", "none")
at6 = incident(t + 600); assert look(at6)["items"][0]["kmph"] == 15.0
z = b.size(con); assert z["bus_hours"]["rows"] == 1 and z["bus_stretches"]["bytes"] >= 0
assert (b._hour(t), b._hour(ts(30, 0, 5)), b._hour(ts(30, 12, 30)), b._kmph(0.4)) == ("6 PM", "12:05 AM", "12:30 PM", "under 1")
print("bus speeds ok")
