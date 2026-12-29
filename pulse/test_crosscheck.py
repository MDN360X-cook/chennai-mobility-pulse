"""Evidence must be about the same time and the same kind of problem, carry a link, and never come from the reporter itself."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
import pipeline as p, collectors as c, weather

T0 = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=8)
at = lambda h: (T0 + timedelta(hours=h)).isoformat()
base = {"category": "waterlogging", "place": "T Nagar", "first_seen": at(0), "last_seen": at(0), "lat": 13.04, "lon": 80.23, "radius_m": 1000}
W = lambda cat, src, h: p.in_window({**base, "category": cat}, {"source": src, "time": at(h)})
assert W("waterlogging", "news", 2) and not W("waterlogging", "news", -5) and not W("waterlogging", "news", 13)
assert W("congestion", "news", 2) and not W("congestion", "news", 5)
assert W("road_blocked", "news", -20) and not W("road_blocked", "news", -30)            # closures are announced a day ahead
assert W("congestion", "tomtom", 0.5) and not W("congestion", "tomtom", 2)              # a jam that began later
assert not p.in_window(base, {"source": "news", "time": None}) and p.in_window(base, {"source": "weather"})
assert p.ist("2026-12-29T01:53:40+00:00") == "29 Dec, 07:23 am"
t = datetime(2026, 12, 29, 2, tzinfo=timezone.utc)
assert p.apart(t + timedelta(minutes=140), t) == "2 h 20 min after" and p.apart(t - timedelta(hours=1), t) == "1 h before"

# a jam nearby does not confirm a flooded road; a flooding record does. The AI is not needed, and cannot overrule it
rep = [{"source": "news", "author_hash": "a", "text": "Water on the road in T Nagar", "time": at(0)}]
who = [{"source": "news", "author": "a", "text": "x"}]
claims = {"issue": who, "location": who, "time": [{**who[0], "stamp": True}]}
tt = lambda tag, h=0: {"source": "tomtom", "text": f"[{tag}] something", "distance_m": 300, "url": "u", "time": at(h)}
yes = {"status": "supported", "confidence": 0.9, "supporting": ["E1"], "contradicting": [], "quote": "something", "note": "n"}
p.llm_json = lambda con, prompt: {"claims": {"issue": yes, "location": yes}}
r = p.check_claims(None, base, claims, rep, [tt("jam")])
assert p.overall_status(r)[0] == "unverified" and r["time"]["status"] == "unverified", r
p.llm_json = lambda con, prompt: None
r = p.check_claims(None, base, claims, rep, [tt("flooding", -1)])
assert p.overall_status(r)[0] == "corroborated" and r["time"]["status"] == "supported" and "1 h before the first report" in r["time"]["note"], r
seen = []; p.llm_json = lambda con, prompt: seen.append(prompt)
p.check_claims(None, base, claims, rep, [tt("flooding", -1)])
assert p.ist(at(-1)) in seen[0] and "- time:" not in seen[0]                            # the AI sees the times; our own stamp is not a claim

# YouTube headlines: right place, right time, not the channel that reported it; every stored quote has a link and a time
p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); c.db().close()
con.execute("CREATE TABLE yt_videos(video_id TEXT PRIMARY KEY, channel TEXT, title TEXT, intro TEXT, published_at TEXT)")
z = lambda h: at(h).replace("+00:00", "Z")
for v, ch, title, h in (("a", "Sun News", "தி நகரில் சாலையில் தேங்கிய தண்ணீர்", 1), ("b", "Sun News", "தி நகரில் சாலையில் தண்ணீர்", 30),
                        ("c", "Polimer News", "T Nagar road flooded", 1), ("d", "Sun News", "Porur road flooded", 1)):
    con.execute("INSERT INTO yt_videos VALUES(?,?,?,?,?)", (v, ch, title, "", z(h)))
i, _ = p.fuse(con, {"source": "news", "source_id": "yt:c", "text": "T Nagar road flooded (Polimer News)", "author_hash": p.author_ref("Polimer News"),
                    "posted_at": z(1), "url": "https://www.youtube.com/watch?v=c"},
              {"category": "waterlogging", "summary": "s", "evidence": {}, "status": "ongoing"}, "T Nagar", 13.04, 80.23, 1000)
inc = dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
hits = p.YouTubeNews().search(con, inc)
assert [h["url"][-1] for h in hits] == ["a"], hits
p.SOURCES = [p.YouTubeNews()]
p.llm_json = lambda con, prompt: {"claims": {k: {**yes, "quote": "தண்ணீர்"} for k in ("issue", "location")}}
p.verify(con, inc)
rows = {r["claim"]: r for r in con.execute("SELECT * FROM claim_checks")}
s = json.loads(rows["issue"]["supporting"])[0]
assert s["url"].endswith("v=a") and s["time"] and s["name"] == "Sun News (YouTube)" and rows["time"]["status"] == "supported", [dict(x) for x in rows.values()]

# a quote is shown only beside the item it was copied from, and a news item carries the name of its outlet
p.SOURCES = [type("S", (p.EvidenceSource,), {"name": "s", "search": lambda self, con, inc: [
    {"source": "news", "name": "A", "text": "T Nagar flooded after rain", "url": "https://a", "time": at(1)},
    {"source": "news", "name": "B", "text": "Vehicles stranded near Panagal Park", "url": "https://b", "time": at(1)}]})()]
p.llm_json = lambda con, prompt: {"claims": {"issue": {"status": "supported", "confidence": 0.9, "supporting": ["E1", "E2"], "quote": "flooded after rain"}}}
p.verify(con, inc)
s = json.loads(con.execute("SELECT supporting FROM claim_checks WHERE claim='issue'").fetchone()[0])
assert [x["quote"] for x in s] == ["flooded after rain", ""], s
assert p.outlet({"source": "news", "url": "https://www.youtube.com/watch?v=1", "text": "Bridge closed (Sun News)"}) == "Sun News (YouTube)"
assert p.outlet({"source": "news", "url": "https://news.google.com/x", "text": "Bridge closed - DT Next."}) == "DT Next"
assert p.outlet({"source": "news", "url": "https://thehindu.com/x", "text": "Bridge closed"}) is None

# rainfall is asked for the 6 hours before the report
class R:
    url = "https://api.open-meteo.com/x"
    raise_for_status = lambda s: None
    json = lambda s: {"hourly": {"precipitation": [0, 0, 1, 0, 0.5, 0]}}
got = {}; weather.requests.get = lambda u, timeout, params: got.update(params) or R()
v = weather.rain(13.04, 80.23, "2026-12-29T02:42:18+00:00")
assert (got["start_hour"], got["end_hour"]) == ("2026-12-28T21:00", "2026-12-29T02:00") and v["mm_6h"] == 1.5 and v["url"] == R.url
assert set(c.NEWS_CHANNELS) == {"Puthiya Thalaimurai TV", "Polimer News", "Thanthi TV", "News7 Tamil", "Sun News"} and not c.YT_SEARCH
print("crosscheck ok")
