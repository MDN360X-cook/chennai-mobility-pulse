"""Trust levels and evidence rules (B11): what makes an incident Confirmed, Strong, Likely or One report, and which evidence counts. No network, fixed AI answers."""
import json, os, tempfile
os.environ["NO_COLLECTORS"] = "1"
from datetime import datetime, timedelta, timezone
import pipeline as p, days, review, trust, weather
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); days.init(con)
p.reading._news = lambda *a: OLDER
OLDER, asked, n = [], [], 0
NOW = datetime.now(timezone.utc)
ago = lambda h: (NOW - timedelta(hours=h)).isoformat()


def make(reports, sub="waterlogging", place="Velachery", kind="incident", hours=3):
    """reports: (source, text, who, hours ago)"""
    global n
    s = p.tx.SUBS[sub]; g = p.GAZ.match(place)
    i = con.execute("INSERT INTO incidents(category, main_category, sub_category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_independent, verification, status, scope, kind) "
                    "VALUES(?,?,?,?,?,?,1000,?,?,?,1,'pending','ongoing','point',?)", (s["old"], s["main"], sub, place, g["lat"], g["lon"], ago(hours), ago(1), len(reports), kind)).lastrowid
    for src, text, who, h in reports:
        n += 1
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,?,?,?,?,?,?,'original','{}')",
                    (i, src, str(n), text, f"https://news.google.com/rss/articles/r{n}", who, ago(h)))
    con.commit()
    return dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())


row = lambda i: con.execute("SELECT * FROM incidents WHERE id=?", (i["id"],)).fetchone()
level = lambda i: trust.judge(con, row(i))
part = lambda i, k: next(x["state"] for x in level(i)["parts"] if x["name"] == k)
class Fixed(p.EvidenceSource):
    items = []
    def search(self, con, inc): return [dict(x, time=x.get("time") or inc["first_seen"]) for x in self.items]
p.SOURCES = [Fixed()]
def ai(answer=None):
    def f(con, prompt):
        asked.append(prompt); return answer
    p.llm_json = f
def check(i, items=(), answer={"claims": {}}):
    Fixed.items = list(items); asked.clear(); ai(answer); p.verify(con, dict(row(i))); con.commit(); return level(i)
says = lambda labels, quotes, status="supported": {"claims": {c: {"status": status, "confidence": .9, "supporting": labels if status == "supported" else [], "contradicting": [] if status == "supported" else labels,
                                                                   "quotes": quotes, "note": "n"} for c in ("issue", "location")}}
news = lambda text, k, **kw: {"source": "news", "text": text, "url": f"https://news.google.com/rss/articles/{k}", "name": text.rsplit(" - ", 1)[-1], **kw}

A, B, C = ("news", "Velachery main road flooded after rain - DT Next", "a", 3), ("news", "Waterlogging in Velachery, buses crawl - The Hindu", "b", 2), ("news", "Rain water stagnates at Velachery bus stand - Dinamani", "c", 2)
# ---- levels, counted without the AI
one = make([A]); assert level(one)["level"] == "pending", level(one)
assert check(one)["level"] == "one" and "DT Next" in level(one)["why"]
two = make([A, B]); assert check(two)["level"] == "likely" and not asked, level(two)      # two publishers agree: the AI is not asked
three = make([A, B, C]); assert check(three)["level"] == "strong" and part(three, "What") == part(three, "Where") == "confirmed" and part(three, "Cause") in ("one source", "not stated")
assert check(make([A, ("news", "Velachery roads under water again - DT Next", "a2", 1)]))["level"] == "one"      # one paper twice is one source
x = make([A, B]); con.execute("UPDATE incident_reports SET analysis=? WHERE incident_id=? AND author_hash='b'", (json.dumps({"summary": "Metro line approved"}), x["id"]))
con.execute("UPDATE incident_reports SET text='Metro line from Velachery approved - The Hindu' WHERE incident_id=? AND author_hash='b'", (x["id"],)); con.commit()
assert check(x)["level"] == "one" and row(x)["verification"] == "unverified"             # filed here for its place only (the real case #337)
assert check(make([A, ("citizen", "Velachery flooded", "t", 1)]))["level"] == "one"         # a typed report confirms nobody
rain = {"source": "weather", "name": "Open-Meteo", "text": "Weather model (Open-Meteo): 9 mm of rain", "url": "https://o.example"}
w = make([A, B]); con.execute("UPDATE incident_reports SET analysis=? WHERE incident_id=?", (json.dumps({"summary": "flooded", "claims": {"cause": "rain"}}), w["id"])); con.commit()
assert check(w, [rain])["level"] == "strong" and "weather" in level(w)["why"], level(w)     # two sources and measured data
w1 = make([A]); con.execute("UPDATE incident_reports SET analysis=? WHERE incident_id=?", (json.dumps({"summary": "flooded", "claims": {"cause": "rain"}}), w1["id"])); con.commit()
assert check(w1, [rain])["level"] == "one"                                               # measured data never decides alone

# ---- an agency, a plan, an official
off = make([A]); T = "GCTP: waterlogging at Velachery, traffic diverted"
assert check(off, [{"source": "official", "text": T, "url": "https://gctp.example/1"}], says(["E1"], {"E1": "waterlogging at Velachery"}))["level"] == "confirmed"
plan = make([("news", "Velachery main road closed, vehicles stuck - DT Next", "a", 3)], "road_closed"); T = "GCTP: Velachery main road will be closed for work"
assert check(plan, [{"source": "official", "text": T, "url": "https://gctp.example/2"}], says(["E1"], {"E1": "Velachery main road will be closed"}))["level"] == "one", level(plan)
for t, is_ in (("Adyar flyover will be closed from tomorrow", True), ("Adyar flyover closed from today", False), ("CHANGES IN PATTERN OF EMU TRAIN SERVICES ON 27TH DECEMBER", True), ("Traffic diverted at Guindy", False)):
    assert trust.is_plan(t) == is_, t
notice = make([("official", "[Official notice] CHANGES IN PATTERN OF EMU TRAIN SERVICES", "o", 3)], "suburban_delay")
assert check(notice)["level"] == "one" and "planned" in level(notice)["why"], level(notice)

rail = make([("railway", "Train 66070 cancelled", "r", 3)], "suburban_cancelled"); assert level(rail)["level"] == "one" and "railway record" in level(rail)["why"], level(rail)

# ---- people: a lasting complaint grows by different people on different days
late = lambda who, h, t: ("mastodon", t, who, h)
P = [late("p1", 60, "Bus 21G at Velachery is always late"), late("p2", 34, "Waited an hour, the bus never came on time at Velachery"), late("p3", 3, "Velachery bus delay again, 21G came late")]
svc = make(P, "bus_delay", kind="service_issue", hours=60); assert check(svc)["level"] in ("strong", "likely"), level(svc)
assert check(make([P[0], ("mastodon", "still late, bus 21G at Velachery", "p1", 30)], "bus_delay", kind="service_issue", hours=60))["level"] == "one"      # one person twice

# ---- evidence
e = lambda i, items, ans: (check(i, items, ans), [s for r in con.execute("SELECT supporting FROM claim_checks WHERE claim IN ('issue', 'location') AND incident_id=?", (i["id"],)) for s in json.loads(r[0])])
v, sup = e(make([A]), [news("Velachery floods, says resident - DT Next", 1)], says(["E1"], {"E1": "Velachery floods"})); assert v["level"] == "one" and not sup      # never its own publisher
v, sup = e(make([A]), [news("Waterlogging in Madurai - Dinamani", 2)], says(["E1"], {"E1": "Waterlogging in Madurai"})); assert not sup                             # another city
v, sup = e(make([A]), [news("Waterlogging in Ambattur - Dinamani", 3)], says(["E1"], {"E1": "Waterlogging in Ambattur"})); assert not sup                           # another place in the area
v, sup = e(make([A]), [news("Vehicles stuck at Velachery - Dinamani", 4), news("Velachery people angry - Sun News", 5)], says(["E1", "E2"], {"E1": "Vehicles stuck", "E2": "water everywhere"}))
assert sup and {s["url"][-1] for s in sup} == {"4"} and all(s["quote"] == "Vehicles stuck" for s in sup), sup                                                      # its own quote, its own link
v, sup = e(make([A]), [news("Waterlogging at Velachery after rain - Dinamani", 6)], None); assert v["level"] == "likely" and not asked and sup[0]["url"][-1] == "6"    # facts agree: counted in code
v, sup = e(make([A]), [{**news("Waterlogging at Velachery - Dinamani", 7), "url": None}], None); assert v["level"] == "one"                                        # no link, no evidence
v = check(make([A]), [news("Velachery water cleared, traffic restored - Dinamani", 8)], says(["E1"], {"E1": "water cleared"}, "contradicted")); assert asked and v["level"] == "conflicting"      # a disagreement goes to the AI
t = make([A, B, C]); check(t); con.execute("UPDATE claim_checks SET status='contradicted' WHERE incident_id=? AND claim='time'", (t["id"],)); con.commit()
assert level(t)["level"] == "strong" and part(t, "When") == "disputed"                   # a quarrel about the hour is shown in its own part (the real case #36)

# ---- rain: 2.5 mm, and never for sewage or a burst pipe
wr = p.WeatherRain(); mm = 2.4; weather.rain = lambda *a, **k: {"mm_3h": mm, "mm_6h": mm, "level": "rain"}
base = {"category": "waterlogging", "cause": "rain", "summary": "", "first_seen": ago(1), "last_seen": ago(1), "lat": 13.0, "lon": 80.2}
assert wr.search(None, base) == []; mm = 2.5; assert wr.search(None, base)
sew = make([("news", "Sewage water stagnates in Velachery - DT Next", "a", 3)]); assert wr.search(con, {**sew, "cause": "rain"}) == []
con.execute("UPDATE incident_reports SET text='Velachery flooded by rain, not a burst pipe - DT Next' WHERE incident_id=?", (sew["id"],)); assert wr.search(con, {**sew, "cause": "rain"}) == []

# ---- old news, searches
crash = make([("news", "Two killed as lorry rams bike in Tambaram - DT Next", "a", 3)], "accident", "Tambaram")
class Old(Fixed): earlier = p.NewsSearch.earlier
p.SOURCES = [Old()]; OLDER = [("Two killed as lorry rams bike in Tambaram", NOW - timedelta(days=6))]
assert check(crash)["level"] == "old" and row(crash)["first_told"]; p.SOURCES = [Fixed()]
con.execute("UPDATE incident_reports SET analysis=? WHERE incident_id=?", (json.dumps({"event_en": "Two people were killed when a lorry hit a bike in Tambaram."}), crash["id"]))
q = p.NewsSearch().questions(con, dict(row(crash))); assert 2 <= len(q) <= 3 and q[0][0].startswith("Tambaram") and "lorry" in q[0][0] and q[-1][1] == "ta", q

# ---- nothing stays unchecked after a fetch, whatever its age and also at the AI limit
ages = [make([A], hours=h) for h in (1, 30, 24 * 20)]; Fixed.items = []; ai(None); p._ai["until"] = NOW.timestamp() + 9999
while p.verify_new(con): pass
assert not con.execute("SELECT 1 FROM incidents WHERE verified_at IS NULL " + p.PEOPLE).fetchone(); p._ai["until"] = 0

# ---- an official's word is final and becomes a test example
k = make([A]); check(k); review.act(con, k["id"], "confirm", "Asha", "seen on site")
v = check(k, [news("Velachery water cleared - Dinamani", 9), news("Velachery flooding rumour denied - Sun News", 10)], says(["E1", "E2"], {"E1": "water cleared", "E2": "rumour denied"}, "contradicted"))
assert v["level"] == "confirmed" and "Asha" in v["why"] and row(k)["verification"] not in ("rejected", "conflicting"), v
r = make([A]); review.act(con, r["id"], "reject", "Asha", "no"); assert check(r)["level"] == "rejected"
assert {x["verdict"] for x in con.execute("SELECT * FROM review_examples")} == {"real", "not real"} and "text" not in {c[1] for c in con.execute("PRAGMA table_info(review_examples)")}

# ---- five publishers and nobody official: to the review with a warning, also when it is old
many = make([A, B, C, ("news", "Velachery inundated, water stagnation - Sun News", "d", 2), ("news", "Flooded roads in Velachery - Dinamalar", "e", 2)], hours=24 * 9)
con.execute("UPDATE incidents SET last_seen=?, status='resolved' WHERE id=?", (ago(24 * 9), many["id"])); con.commit()
assert many["id"] in review.queue_ids(con)
import app
d = app.incident_rows(con, ids=[many["id"]])[0]
assert d["trust"]["level"] == "strong" and any("5 publishers" in w for w in review.why(d)), review.why(d)
print("trust ok")
