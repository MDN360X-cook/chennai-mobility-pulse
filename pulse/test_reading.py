"""B9: what the AI is shown and what is kept of its answer. Made-up posts in a temporary database; the AI's answers are stubbed, nothing leaves this computer."""
import os; os.environ["NEW_READING"] = "1"
import json, os, tempfile
from datetime import datetime, timedelta, timezone
import people
D = tempfile.mkdtemp(); people.SALT_FILE = os.path.join(D, "salt.key")
import pipeline as p, collectors as c, kept, app
p.DB = c.DB = os.path.join(D, "t.db")
p.geocode = lambda *a, **k: None
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
AI, SEEN = {}, []
def llm(con, prompt):
    text = prompt.split("Posts:\n")[-1]; SEEN.append(text)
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

import articles, dates, details, reading, planned
articles.own_link = articles.find_page = lambda *a: None
NEWS = []; reading._news = lambda *a: NEWS
def ok(sub, place, certainty="happening", **k): return yes(sub, place, certainty=certainty, **k)
rep = lambda sid: json.loads(con.execute("SELECT analysis FROM incident_reports WHERE source_id=?", (sid,)).fetchone()[0])
row = lambda sid: dict(con.execute("SELECT * FROM incidents WHERE id=?", (inc_of(sid),)).fetchone())

# ---- the prompt has every new field once, and the old one is untouched
for w in ('"certainty":', '"event_date":', '"event_en":', '"operator":', '"road_en":', "\u0ba4\u0bb2\u0bc8\u0b95\u0bcd\u0b95\u0bc7\u0bb1\u0bbf\u0baf"): assert p.NEW_PROMPT.count(w) == 1 and w not in p.EXTRACT_PROMPT, w
p.NEW_PROMPT % ("a", "b")

# ---- certainty decides the list
a = send("Chennai: jam at Guindy, not moving", ok("congestion", ["Guindy"])); assert inc_of(a) and rep(a)["certainty"] == "happening"
b = send("Traffic will get much worse in Adyar, Chennai", ok("congestion", ["Adyar"], "predicted")); assert state(b) == "Set aside" and not inc_of(b)
b = send("Traffic police should do more about jams in Adyar, Chennai", ok("congestion", ["Adyar"], "opinion")); assert state(b) == "Set aside" and not inc_of(b)
b = send("Will the Nungambakkam metro tunnel in Chennai be finished by January 2027? - Paper.", ok("road_work", ["Nungambakkam"], "progress_update"), source="news"); assert is_update(b) and not inc_of(b)      # 243
b = send("Adyar flyover in Chennai to be shut for some weeks - Paper.", ok("road_closed", ["Adyar"], "planned", event_date=(p.today() + timedelta(days=5)).isoformat(), event_date_basis="inferred"), source="news")
assert not inc_of(b) and con.execute("SELECT count(*) FROM planned_events").fetchone()[0] == 1

# ---- a comment counts by its own words, and the AI sees what is whose
con.execute("CREATE TABLE IF NOT EXISTS yt_videos(video_id TEXT PRIMARY KEY, channel TEXT, title TEXT, intro TEXT, published_at TEXT)")
con.execute("INSERT INTO yt_videos VALUES('abcdefg1', 'Sun News', 'Bus crash at Sriperumbudur', 'Two buses met head on', '2026')")
def comment(words, ai, n=[0]):
    n[0] += 1; sid = f"c{n[0]}"; AI.clear(); AI[""] = ai
    c.save(con, "youtube", sid, f'[Comment on video "Thanthi TV: Bus crash at Sriperumbudur"] {words}', sid, now(minutes=5), f"https://www.youtube.com/watch?v=abcdefg1&lc={sid}"); con.commit()
    while p.process_batch(con, 1): pass
    return sid
x = comment("What a sad morning for everybody on the bus", ok("accident", ["Sriperumbudur"], "happened", evidence_spans=["Bus crash at Sriperumbudur"])); assert not inc_of(x)
assert "COMMENT: What a sad morning" in SEEN[-1] and "Background, the video it is under: Thanthi TV: Bus crash at Sriperumbudur. Two buses met head on" in SEEN[-1]
x = comment("Private buses do not drive slowly, government buses are the same", ok("bus_delay", [], "opinion")); assert not inc_of(x) and state(x) in ("Set aside", None)         # 339
x = comment("The road here is full of potholes, widen it", ok("pothole", ["Sriperumbudur"], "happening", evidence_spans=["road here is full of potholes"])); assert inc_of(x)

# ---- a description is labelled, and used only when it says something new (the News18 video on the Adyar flyover)
T, I = "\u0b9a\u0bc6\u0ba9\u0bcd\u0ba9\u0bc8\u0baf\u0bbf\u0ba9\u0bcd \u0bae\u0bbf\u0b95 \u0bae\u0bc1\u0b95\u0bcd\u0b95\u0bbf\u0baf \u0baa\u0bbe\u0bb2\u0bae\u0bcd Close", "Adyar flyover closed from today for metro rail work"
assert reading.described(T, I) == f"{T}. Description: {I}" and reading.described("Adyar flyover closed for metro rail work today", "Adyar flyover closed for metro work") == "Adyar flyover closed for metro rail work today"
x = send(reading.described(T, I) + " (News18 Tamil Nadu)", ok("road_closed", ["Adyar flyover"], cause="metro rail work"), source="news"); assert row(x)["place"] == "Adyar" and row(x)["cause"] == "metro rail work" and "Description: Adyar" in SEEN[-1]

# ---- the same headline in several papers is asked once and decided once
n0 = len(SEEN); h = "Two hour jam on the road near Velachery in Chennai this evening"
x = send(h + " - The Hindu.", ok("congestion", ["Velachery"]), source="news"); y = send(h + " - DT Next.", {"why_not": "other"}, source="news")
assert inc_of(x) == inc_of(y) is not None and len(SEEN) == n0 + 1
assert reading.head({"source": "news", "text": "Traffic update - DT Next."}) is None and reading.head({"source": "mastodon", "text": h}) is None

# ---- dates, operator, train and numbers need the words of the post
post = lambda t, **k: {"text": t, "source": "news", "posted_at": now(hours=1), "url": "https://news.google.com/x", **k}
def cl(t, **k): return reading.clean({"is_mobility": True, "certainty": "happened", "location_mentions": [], "main_category": "mtc_bus", **k}, post(t))
yday = (p.today() - timedelta(days=1)).isoformat()
r = cl("Bus broke down yesterday", event_date=yday, event_date_basis="stated"); assert r["event_date_basis"] == "stated" and r["event_date"] == yday
r = cl("Bus broke down", event_date="2019-01-01", event_date_basis="stated"); assert r["event_date"] is None
r = cl("Bus broke down near the depot", event_date=yday, event_date_basis="stated"); assert r["event_date_basis"] == "inferred" or str(int(yday[8:])) in "Bus broke down"
assert cl("Bus hits a wall #MTC #Chennai", operator="MTC")["operator"] == "unknown" and cl("MTC bus hits a wall")["operator"] == "MTC" and cl("Omni bus hits a wall", operator="MTC")["operator"] == "private"
assert cl("MTC Bus | Chennai Bus | Sriperumbudur Bus | Two government buses collided near the town", operator="MTC")["operator"] == "unknown"
r = cl("3 dead and 34 hurt", event_en="Three buses: 3 dead, 34 hurt.", train_no="12345", stop="Guindy"); assert r["event_en"] and r["train_no"] is None and r["stop"] is None
assert cl("3 dead", event_en="5 people died.")["event_en"] is None
r = cl("Train 12345 stopped at Tambaram station", train_no="12345", station="Tambaram"); assert r["train_no"] == "12345" and r["location_mentions"] == ["Tambaram"]
e = p.set_type({"sub_category": "bus_accident", "is_mobility": True, "certainty": "happened"}, "Two buses collide near Sriperumbudur #MTC"); assert e["sub_category"] == "accident"          # 287 and 338: under Road
e = p.set_type({"sub_category": "bus_accident", "is_mobility": True, "certainty": "happened"}, "MTC bus hits a wall at Guindy"); assert e["sub_category"] == "bus_accident"
assert "certainty" not in reading.clean({"is_mobility": True}, post("x"))                   # an answer to the old prompt stays as it was

# ---- a road written in Tamil is found by the English name the AI gives
T = "\u0b9a\u0bc6\u0ba9\u0bcd\u0ba9\u0bc8 \u0baa\u0bc7\u0b9a\u0bbf\u0ba9\u0bcd \u0b8e\u0bb2\u0bbf\u0baa\u0ba9\u0bcd\u0b9f\u0bcd \u0b95\u0bc7\u0b9f\u0bcd \u0b9a\u0bbe\u0bb2\u0bc8\u0baf\u0bbf\u0bb2\u0bcd \u0baa\u0bb3\u0bcd\u0bb3\u0bae\u0bcd"
road = "\u0b8e\u0bb2\u0bbf\u0baa\u0ba9\u0bcd\u0b9f\u0bcd \u0b95\u0bc7\u0b9f\u0bcd \u0b9a\u0bbe\u0bb2\u0bc8"
x = send(T, ok("pothole", [], road_en={"as_written": road, "name": "Elephant Gate Road"})); assert row(x)["place"] == "Elephant Gate Road"

# ---- old news with a new date (295: the derailment of 24 December, shown as 29 December)
old = datetime.now(timezone.utc) - timedelta(days=5); NEWS[:] = [("Goods train coaches derail near Tambaram", old), ("Train derails in Salem", old - timedelta(days=2))]
x = send("Train coach derailed near Tambaram railway station in Chennai - Dinamalar.", ok("suburban_derailment", ["Tambaram"], "happened"), source="news")
assert row(x)["first_seen"][:10] == old.isoformat()[:10] and rep(x)["old_news"], row(x)["first_seen"]
NEWS[:] = [("Goods train coaches derail near Tambaram", datetime.now(timezone.utc) - timedelta(days=9))]
x = send("Coach of a train derailed close to Tambaram in Chennai, services hit - Paper.", ok("suburban_derailment", ["Tambaram"], "happened"), source="news"); assert state(x) == "Set aside" and not inc_of(x)
NEWS[:] = [("Car accident in Tambaram, one hurt", old)]
x = send("Drunk driver crashes a car into a wall in Tambaram, Chennai - Paper.", ok("accident", ["Tambaram"], "happened", cause="drunk driving"), source="news"); assert row(x)["first_seen"][:10] != old.isoformat()[:10] and row(x)["cause"] == "drunk driving"      # another crash; 382
NEWS.clear()

# ---- an unclear headline is read once more with its article, then left to a person
con.execute("INSERT INTO article_extracts VALUES('https://news.google.com/77','l','A tree fell across Velachery Main Road and blocks it.','ok','2026')"); con.commit()
q = {"source": "news", "source_id": "u1", "text": "Residents of Chennai are angry again over the road - Paper.", "url": "https://news.google.com/77", "posted_at": now(hours=1), "author_hash": "z"}
AI.clear(); AI["Article: A tree fell"] = ok("obstruction", ["Velachery Main Road"]); AI[""] = {"why_not": "vague", "certainty": "opinion"}
got = p.ask_with_article(con, q, {"is_mobility": False, "why_not": "vague", "certainty": None, "relevance": 0.4, "location_ambiguous": False}); assert got["is_mobility"] and got["location_mentions"] == ["Velachery Main Road"]
AI.clear(); AI[""] = {"why_not": "vague", "certainty": None}
got = p.ask_with_article(con, q, {"is_mobility": True, "certainty": None, "relevance": 0.9, "location_ambiguous": False}); assert got["category_note"].startswith("Unclear")
print("reading ok")
