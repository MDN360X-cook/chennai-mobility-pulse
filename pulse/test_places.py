"""B5 parts 1 to 3: stops, routes, roads, Tamil area names, wards and police areas from our own files. Made-up posts in a temporary database; the AI's
answers are stubbed and no request leaves this computer."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
import people
D = tempfile.mkdtemp(); people.SALT_FILE = os.path.join(D, "salt.key")
import pipeline as p, collectors as c, kept, app
p.DB = c.DB = os.path.join(D, "t.db")
p.geocode = lambda *a, **k: None
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
AI = {}
def llm(con, prompt):
    text = prompt.split("Posts:\n")[-1]
    return {"results": [{"i": 0, "relevance": 0.0, "is_mobility": False, **next(v for k, v in AI.items() if k in text)}]}
p.llm_json = llm
con, n, now = p.db(), 0, lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).isoformat()

def send(text, ai=None, source="mastodon", author=None, meta=None, at=None):
    global n; n += 1
    AI.clear(); AI[""] = ai or {}
    c.save(con, source, f"s{n}", text, author or f"user{n}", at or now(minutes=5), f"https://{'news.google.com' if source == 'news' else 'example.org'}/{n}", meta=meta); con.commit()
    while p.process_batch(con, 1): pass
    return f"s{n}"
state = lambda sid: (con.execute("SELECT state FROM kept_posts WHERE source_id=?", (sid,)).fetchone() or [None])[0]
raw = lambda sid: con.execute("SELECT * FROM raw_posts WHERE source_id=?", (sid,)).fetchone()
is_update = lambda sid: bool(con.execute("SELECT 1 FROM updates WHERE source_id=?", (sid,)).fetchone())
inc_of = lambda sid: (con.execute("SELECT incident_id FROM incident_reports WHERE source_id=?", (sid,)).fetchone() or [None])[0]
yes = lambda sub, place, **k: {"is_mobility": True, "relevance": 0.9, "sub_category": sub, "location_mentions": place, **k}

import details, places, roads
def spot(sid):
    r = con.execute("SELECT * FROM incidents WHERE id=?", (inc_of(sid),)).fetchone()
    return r and dict(r)
def no_net(*a, **k): raise AssertionError("a request left this computer")
p.requests = type("R", (), {"get": no_net, "post": no_net}); details.osm = lambda *a: []

# ---- the three real complaints that had "No Chennai location found"
a = spot(send("MTC bus driver outside Madras High Court! Route 109A lost control near Parry\u2019s Corner, jumped the divider and crushed a bike", yes("bus_accident", ["Parry\u2019s Corner"]) | {"main_category": "mtc_bus"}, source="reddit"))
assert a and a["place"] == "Parrys Corner" and p.haversine_m(a["lat"], a["lon"], 13.0890, 80.2901) < 300 and a["route_no"] == "109A", a
b = spot(send("Chennai: Residents turn up to fix pothole on Thillai Ganga Nagar subway after techie's death - DT Next", yes("pothole", ["Thillai Ganga Nagar subway"]), source="news"))
assert b and "Thillai Ganga Nagar" in b["place"] and p.haversine_m(b["lat"], b["lon"], 12.9945, 80.1934) < 500, b
e = spot(send("Chennai: Motorists seek urgent re-laying of Basin Elephant Gate Road - DT Next", yes("pothole", ["Basin Elephant Gate Road"]), source="news"))
assert e and e["place"] == "Elephant Gate Road" and p.haversine_m(e["lat"], e["lon"], 13.0922, 80.2760) < 500, e

# ---- names that must not become a place
no = lambda text, *m: places.find(text, m)
assert no("Chennai bound traffic held up at Vikravandi Toll Plaza", "Toll Plaza") is None
assert no("Chennai: jam near the High Court, the Market and a School on Main Road", "High Court", "Market", "School", "Main Road") is None
assert no("5G towers in Chennai, S1 coach, delay 114s") is None
assert no("Water on Gandhi Street, Chennai", "Gandhi Street") is None                     # many streets have this name
assert no("\u0b95\u0bca\u0bb3\u0ba4\u0bcd\u0ba4\u0bc2\u0bb0\u0bbf\u0bb2\u0bcd \u0ba8\u0bc6\u0bb0\u0bbf\u0b9a\u0bb2\u0bcd") is None      # Kolathur is in three places
assert no("Rain in \u0b85\u0bb0\u0bbf\u0baf\u0bb2\u0bc2\u0bb0\u0bcd, none in Chennai") is None                              # a town far away has this name too
assert no("Jam in Chennai", "Parrys Corner") is None                                        # the AI read a place nobody wrote
assert "\u0b9a\u0bc6\u0ba9\u0bcd\u0ba9\u0bc8" not in places.tamil_places()
x = send("Chennai: long jam near Toll Plaza", yes("congestion", ["Toll Plaza"])); assert state(x) == "No location"

# ---- a name used in several places needs a second clue
many = next(s for s in places.stops().values() if len(s["at"]) == 2 and not places.general(s["name"]) and p.haversine_m(*s["at"][0][:2], *s["at"][1][:2]) > 8000 and not p.GAZ.match(s["name"]) and places.words(s["name"])[1:])
assert no("Jam at " + many["name"] + " in Chennai") is None
one = many["at"][1]; got = places.find("Jam at " + many["name"], (), {"lat": one[0], "lon": one[1], "radius_m": 800}); assert got and got["lat"] == one[0]

# ---- bus routes: only beside a word such as bus, or with a stop the route serves
assert places.route_in("Bus 109A is late") == "109A" and places.route_in("109A crowded at Adyar Depot", places.stops_in("109A crowded at Adyar Depot")) == "109A" and places.route_in("109A crowded") is None
assert places.route_in("5G is slow") is None and places.route_in("coach S1") is None and places.route_in("delay 114s") is None and places.route_in("Bus 999ZZ") is None
t = places.timetable("102"); assert t["every"] and t["credit"] == "Bus data: MTC, via reclaim.city" and len(t["line"]) > 10 and places.timetable("999ZZ") is None

# ---- Tamil area names: ours win, the others are found with their case endings
g = no("\u0b9a\u0bc6\u0ba9\u0bcd\u0ba9\u0bc8 \u0ba8\u0bc1\u0b99\u0bcd\u0b95\u0bae\u0bcd\u0baa\u0bbe\u0b95\u0bcd\u0b95\u0ba4\u0bcd\u0ba4\u0bbf\u0bb2\u0bcd \u0ba4\u0ba3\u0bcd\u0ba3\u0bc0\u0bb0\u0bcd"); assert g and g["name"] == "Nungambakkam" and g["kind"] == "area", g
assert not any(p.GAZ.match(n, fuzzy=False) for n in places.tamil_places())

# ---- ward and police area only for a known spot
w = roads.for_incident(con, a); assert w["known"] and w["ward"] and "Chennai" in w["body"] and w["police"], w
z = spot(main_ := send("Huge jam at Guindy, not moving", yes("congestion", ["Guindy"]))); assert details.view(con, z)["exactness"] == details.AREA
w = roads.for_incident(con, z); assert not w["known"] and w["ward"] is None and "Only the area" in w["why"]
assert places.ward(13.5, 81.5) == {"body": None, "ward": None, "zone": None, "police": None}       # the sea: nothing is made up
s = p.ward_stats(con); assert sum(x["incidents"] for x in s["wards"]) + s["without_ward"] == con.execute("SELECT COUNT(*) FROM incidents WHERE lat IS NOT NULL").fetchone()[0] and s["without_ward"] >= 1
assert next(r for r in app.incident_rows(con, ids=[a["id"]]))["timetable"]["route"] == "109A"
print("places ok")
