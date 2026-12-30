"""The Chennai Metropolitan Area: one boundary for the map, the place search and the collectors. No network: OpenStreetMap is replaced."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
os.environ["NO_COLLECTORS"] = "1"
import cma, pipeline as p, collectors as c, livetraffic as lt, transit as tr, app as a
p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); c.db().close()
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))

# ---- the shape
IN = {"Kancheepuram": (12.8364, 79.7053), "Arakkonam": (13.084, 79.6701), "Uthukottai": (13.3342, 79.8910), "Marina": (13.0500, 80.2824), "Ennore": (13.2175, 80.3216),
      "Kasimedu fishing harbour": (13.1245, 80.2975), "Chennai Port": (13.0930, 80.2982)}
OUT = {"Uthiramerur": (12.6158, 79.7570), "Madurantakam": (12.5082, 79.8882), "Cheyyur": (12.35, 80.005), "Vellore": (12.9165, 79.1325), "the sea": (13.05, 80.33)}
assert all(cma.inside(*x) for x in IN.values()) and not any(cma.inside(*x) for x in OUT.values()) and not cma.inside(None, None)
assert cma.PROPS["label"] == "Official CMA boundary, 5,904 sq km" and cma.PROPS["credit"] and cma.PROPS["official"] is True          # confirmed by the project team, 30 Dec 2026
assert not [g["name"] for g in p.GAZ.places if not cma.inside(g["lat"], g["lon"])]                      # every place we know is inside
b = a.api_boundary(); assert b["polygons"] == cma.POLYGONS and b["bbox"] == cma.BBOX and b["label"]
# an official file with several parts and a hole works without code changes
sq = lambda x, y, r: [[x - r, y - r], [x + r, y - r], [x + r, y + r], [x - r, y + r], [x - r, y - r]]
f = os.path.join(tempfile.mkdtemp(), "o.geojson"); json.dump({"type": "Feature", "properties": None, "geometry": {"type": "MultiPolygon", "coordinates": [[sq(80, 13, .3), sq(80, 13, .1)], [sq(81, 13, .1)]]}}, open(f, "w"))
keep = cma.POLYGONS, cma.BBOX
cma.POLYGONS, props = cma.load(f); cma.BBOX = (79.7, 12.7, 81.1, 13.3)
assert props == {} and cma.inside(13.2, 80.2) and cma.inside(13, 81) and not cma.inside(13, 80) and not cma.inside(13, 80.6)
cma.POLYGONS, cma.BBOX = keep

# ---- TomTom: parts under 10,000 sq km that cover the box without a gap
P = lt.PARTS; km2 = lambda b: (b[2] - b[0]) * 108.6 * (b[3] - b[1]) * 110.6
assert len(P) == 2 and all(km2(b) < 10000 for b in P) and P[0][1] == cma.BBOX[1] and P[-1][3] == cma.BBOX[3] and P[0][3] == P[1][1]

# ---- place search
asked = []
ANSWERS = {"Kancheepuram Gandhi Road, Chennai": [], "Kancheepuram Gandhi Road": [(11.0, 78.0), (12.83, 79.70)], "Big Street": [(9.92, 78.12)], "Quiet Lane": [(12.84, 79.71)]}
class R:
    def __init__(s, rows): s.rows = rows
    def raise_for_status(s): pass
    def json(s): return [{"lat": str(x), "lon": str(y)} for x, y in s.rows]
def get(url, headers, timeout, params):
    asked.append(params); q = params["q"].replace(", Tamil Nadu", ""); return R(ANSWERS.get(q, ANSWERS.get(q.replace(", Chennai", ""), [])))
p.requests.get, p.time.sleep = get, lambda s: None
assert p.nominatim(con, "Kancheepuram Gandhi Road") == (12.83, 79.70) and len(asked) == 2           # the town asked without "Chennai", the hit inside taken
assert p.nominatim(con, "Kancheepuram Gandhi Road") and len(asked) == 2                             # remembered
assert p.search_place(con, ["Big Street"], "Accident on Big Street, Chennai") == (None, True)
assert p.search_place(con, ["Quiet Lane"], "Accident on Quiet Lane") == (None, False)                # no clue that it is ours
assert p.search_place(con, ["Quiet Lane"], "Accident on Quiet Lane, Kanchipuram")[0] == (12.84, 79.71, "Quiet Lane")
def down(*x, **k): raise OSError
p.requests.get = down; assert p.nominatim(con, "Elsewhere Road") is None
assert not con.execute("SELECT 1 FROM geo_cache WHERE q LIKE '%Elsewhere%'").fetchone()              # a failure is not an answer
p.requests.get = get

# ---- posts, through the whole pipeline with fixed AI answers
def send(text, sub, places=(), source="news"):
    old = p.extract_batch
    e = {**p.rule_extract(text), "is_mobility": True, "relevance": .9, "sub_category": sub, "main_category": p.tx.main_of(sub), "category": p.tx.SUBS[sub]["old"], "location_mentions": list(places),
         "location_ambiguous": False, "status": "ongoing", "start_date": None, "end_date": None}
    e.pop("_fallback", None)
    p.extract_batch = lambda con, ps: [dict(e) for _ in ps]
    sid = str(send.n); send.n += 1
    con.execute("INSERT INTO raw_posts(source,source_id,text,author_hash,posted_at,url,fetched_at) VALUES(?,?,?,?,?,'',?)", (source, sid, text, sid, p.now_iso(), p.now_iso())); con.commit()
    p.process_batch(con); p.extract_batch = old
    why = con.execute("SELECT reject_reason FROM raw_posts WHERE source_id=? AND source=?", (sid, source)).fetchone()[0]
    r = con.execute("SELECT i.* FROM incidents i JOIN incident_reports r ON r.incident_id=i.id WHERE r.source_id=? AND r.source=?", (sid, source)).fetchone()
    return (dict(r) if r else None), why
send.n = 1
inc, why = send("Waterlogging near Kancheepuram bus stand, traffic crawling", "waterlogging", ["Kancheepuram"])
assert inc and inc["place"] == "Kancheepuram" and cma.inside(inc["lat"], inc["lon"]), why
import days; days.update(con); con.commit()                 # as the worker does after each batch
assert inc["id"] in [x["id"] for x in a.incidents()["incidents"]], "a Kancheepuram report is on the map"
assert send("காஞ்சிபுரத்தில் சாலையில் தேங்கிய மழைநீர், போக்குவரத்து பாதிப்பு", "waterlogging")[0]["place"] == "Kancheepuram"
assert send("ஸ்ரீபெரும்புதூர் அருகே 2 அரசு பேருந்துகள் நேருக்கு நேர் மோதி விபத்து", "accident")[0]["place"] == "Sriperumbudur"
inc, why = send("Accident on Big Street in Chennai, two hurt", "accident", ["Big Street"]); assert inc is None and why.startswith(cma.OUTSIDE), why
inc, why = send("Accident at Anna Nagar in Madurai, two hurt", "accident", ["Anna Nagar"]); assert inc is None and why.startswith(cma.OUTSIDE), why
assert send("Accident at Anna Nagar in Chennai, two hurt", "accident", ["Anna Nagar"])[0]["place"] == "Anna Nagar"
assert send("Anna Nagar la semma traffic, vandi nagara matengudhu", "congestion", ["Anna Nagar"], "mastodon")[0]
assert send("Bus from Vellore hits a lorry at Guindy", "accident", ["Guindy"])[0]                     # another city named, but Guindy is only here
inc, why = send("Train passengers stuck, lift not working at Sullurupeta railway station", "suburban_station", ["Sullurupeta"]); assert inc is None and why.startswith(cma.OUTSIDE), why
inc, why = send("Suburban train from Chennai delayed at Sullurupeta station", "suburban_delay", ["Sullurupeta"]); assert inc and inc["scope"] == "line" and inc["lat"] is None, (inc, why)
# names that must not be read as a new town
assert p.GAZ.match("Tourists stuck in Manali traffic jam", fuzzy=False) is None and p.GAZ.match("Old Mahabalipuram Road jam")["name"] == "Thoraipakkam"

# ---- searches for the towns: only headlines worth the AI's time
assert c.wanted_town("Three killed, 34 injured as two T.N. govt. buses collide head-on near Sriperumbudur - The Hindu")
assert not c.wanted_town("Kawasaki Ninja H2 Price in Arakkonam - BikeWale") and not c.wanted_town("ஆட்டோ ஓட்டுநரை தாக்கிய 5 பேர் மீது வழக்கு - Dinamalar")
assert len(c.town_feeds(None)) == 4 and all("when%3A48h" in u for u in c.town_feeds(None))

# ---- who is responsible, and what the old city-only map got wrong
assert p.authority_of("waterlogging", 13.05, 80.25) == "GCC" and p.authority_of("waterlogging", 12.8364, 79.7053) == "Local authority" == p.authority_of("accident", 12.9249, 80.1)
assert p.authority_of("suburban_delay", 12.8364, 79.7053) == "Southern Railway" and p.authority_of("waterlogging") == "GCC"
old = send("Three killed as two govt buses collide near Sriperumbudur", "accident", ["Sriperumbudur"])[0]["id"]
fix = lambda: tuple(con.execute("SELECT round(lat,4), round(lon,4), authority FROM incidents WHERE id=?", (old,)).fetchone())
con.execute("UPDATE incidents SET lat=13.0125, lon=80.1666, authority='GCTP' WHERE id=?", (old,))
assert p.settle_area(con) == 1 and fix() == (12.9666, 79.9458, "Local authority") and p.settle_area(con) == 0
con.execute("UPDATE incidents SET lat=13.0125, lon=80.1666 WHERE id=?", (old,)); con.execute("INSERT INTO incident_reports(incident_id,source,source_id,text,posted_at) VALUES(?,'railway','r1','x',?)", (old, p.now_iso()))
p.settle_area(con); assert fix()[:2] == (13.0125, 80.1666)                                            # a record that carried its own position is left alone
print("cma ok")
