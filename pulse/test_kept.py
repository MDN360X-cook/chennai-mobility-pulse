"""B3: complaints that are not on the main list are kept with a label, updates are apart, dropped posts lose their text, and people are counted without
knowing them. Made-up posts in a temporary database; the AI's answers are stubbed."""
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

# ---- 1. every complaint from the area has a label; only clear other things are dropped
main = send("Huge jam at Guindy, not moving", yes("congestion", ["Guindy"]))
assert inc_of(main) and state(main) is None and not raw(main)["dropped_at"]
a = send("Chennai roads: big pothole on Zzyzx Street", yes("pothole", ["Zzyzx Street"])); assert state(a) == "No location"
assert con.execute("SELECT place_said FROM kept_posts WHERE source_id=?", (a,)).fetchone()[0] == "Zzyzx Street"
b = send("Traffic near the station in Chennai is terrible", yes("congestion", ["the station"], location_ambiguous=True)); assert state(b) == "No location"
v = send("Chennai traffic is so bad these days", {"why_not": "vague"}); assert state(v) == "Low information"
low = send("Chennai bus again, why always this", yes("bus_delay", [], relevance=0.3)); assert state(low) == "Low information"
old = send("Remember the flood on Chennai roads in 2015", {"why_not": "old"}); assert state(old) == "Set aside"
pol = send("Minister looted everything, traffic of lies, vote them out", {"why_not": "politics"}); assert state(pol) == "Set aside"
for text, ai in [("Traffic jam in Mumbai again", yes("congestion", ["Mumbai"])), ("Bengaluru metro crowded", {"why_not": "vague"}), ("Buy bus toys, traffic offer Chennai", {"why_not": "spam"}),
                 ("Chennai metro train is lovely", {"why_not": "other"}), ("Accident at Anna Nagar in Madurai, two hurt", yes("accident", ["Anna Nagar"]))]:
    x = send(text, ai); assert state(x) is None and not is_update(x) and raw(x)["dropped_at"] and raw(x)["reject_reason"], text
z = send("Good morning friends"); assert state(z) is None and raw(z)["dropped_at"] and "prefilter" in raw(z)["reject_reason"]
other = send("Strange thing with traffic at Adyar in Chennai", yes("uncategorised", ["Adyar"])); assert inc_of(other)
invented = send("Chennai road is broken badly", yes("pothole", ["Qwxzy Colony"]))          # a place that is not in the post is never stored
assert con.execute("SELECT place_said FROM kept_posts WHERE source_id=?", (invented,)).fetchone()[0] == ""

# ---- the AI gave no reason, or was away: only plain signs count, and an unclear post is not called a complaint
G = p.GAZ
so = lambda text, src="news", **e: kept.sort_out({"source": src, "text": text}, {"location_mentions": [], **e}, G)[0]
assert so("Rs 20 crore project to widen road at Padi in Chennai") == "Updates" and so("Rs 20 crore project to widen road in Mumbai") is None
assert so("DMK ministers are thieves, stuck in traffic", "mastodon") == "Set aside" and so("Chennai metro is nice", "mastodon", _fallback=True) is None

# ---- 6. updates: hidden, matched to the same place and kind of problem, never by place alone
inc = inc_of(send("Bad potholes at Velachery, bikes falling", yes("pothole", ["Velachery"])))
u = send("Rs 5 crore road relaying work at Velachery has started, Chennai - The Hindu", {"why_not": "update", "sub_category": "road_work", "location_mentions": ["Velachery"]}, "news")
u2 = send("New drain project at Velachery in Chennai - DT Next", {"why_not": "update", "sub_category": "waterlogging", "location_mentions": ["Velachery"]}, "news")
assert is_update(u) and is_update(u2) and state(u) is None and not inc_of(u) and not raw(u)["dropped_at"]
row = app.incident_rows(con, ids=[inc])[0]
assert [w["url"] for w in row["work_planned"]] == [raw(u)["url"]] and row["work_planned"][0]["publisher"] == "The Hindu", row["work_planned"]
ups = {x["url"]: x["incidents"] for x in app.api_updates()["updates"]}
assert ups[raw(u)["url"]] == [inc] and ups[raw(u2)["url"]] == []
assert app.incident_rows(con, ids=[inc_of(main)])[0]["work_planned"] == []

# ---- 2. the list with counts. The same words sent again are one item
send("Minister looted everything, traffic of lies, vote them out!", {"why_not": "politics"}, author="someone else")
import days; days.update(con)
m = app.api_more()
assert sum(m["counts"].values()) == m["total"] == len(m["items"]) and set(m["counts"]) == set(kept.STATES)
assert m["counts"]["Uncategorised"] == 1 and m["counts"]["Low information"] == 2 and next(x for x in m["items"] if x["text"].startswith("Minister"))["copies"] == 2
assert not {"author_hash", "author"} & set(m["items"][0]) and not any(x["url"] == raw(u)["url"] for x in m["items"])
assert app.api_more("2026-01-01")["total"] == 0
assert not {raw(a)["url"], raw(u)["url"]} & {x["url"] for x in app.api_rejected()["rejected"]}

# read again: the old label goes
con.execute("UPDATE raw_posts SET processed=0 WHERE source_id=?", (a,)); AI[""] = yes("pothole", ["Adyar"]); con.commit(); p.process_batch(con, 1)
assert state(a) is None or inc_of(a) is None
AI[""] = {"why_not": "other"}; con.execute("UPDATE raw_posts SET processed=0 WHERE source_id=?", (v,)); con.commit(); p.process_batch(con, 1)
assert state(v) is None and raw(v)["dropped_at"]

# ---- dropped posts: text goes after 8 days, link, reason and date stay. A kept complaint, or a post dropped before this feature, is not touched
con.execute("UPDATE raw_posts SET dropped_at=? WHERE source_id=?", (now(days=9), z)); con.execute("UPDATE raw_posts SET dropped_at=NULL WHERE source_id=?", (v,)); con.commit()
before = {r["source_id"]: r["text"] for r in con.execute("SELECT source_id, text FROM raw_posts")}
assert kept.clean_dropped(con) == 1 and kept.clean_dropped(con) == 0
after = {r["source_id"]: r["text"] for r in con.execute("SELECT source_id, text FROM raw_posts")}
assert after.pop(z) == "" and before.pop(z) and after == before and raw(z)["url"] and raw(z)["reject_reason"] and raw(z)["posted_at"]
assert c.requeue(con, now(days=20)) and raw(z)["processed"] == 1                             # a post without its text is never read again

# ---- 3. details: only what the platform says, agencies but no people
d = send("Bus stuck at Tambaram # ChennaiTraffic #மழை @MTC_Chennai @ravi_k", yes("bus_delay", ["Tambaram"]), meta={"media": "https://img/x.jpg", "reposts": 4, "replies": 2, "tagged": ["cmrlofficial@x.com", "ravi_k"]})
r = con.execute("SELECT * FROM post_meta WHERE source_id=?", (d,)).fetchone()
assert r["media"] == "https://img/x.jpg" and r["reposts"] == 4 and r["replies"] == 2 and json.loads(r["agencies"]) == ["MTC", "CMRL"] and "ravi" not in json.dumps(tuple(r))
assert kept.tags("Bus # ChennaiTraffic #மழை https://x.y/#frag #1") == ["ChennaiTraffic", "மழை"]
y = send("[Comment on video \"Sun News: rain\"] Bus stuck at Tambaram Chennai", {"why_not": "vague"}, "youtube", meta={"reposts": 9, "replies": 9, "media": "v"})
assert con.execute("SELECT reposts, replies FROM post_meta WHERE source_id=?", (y,)).fetchone()[:] == (None, None)        # YouTube's rules

# ---- 4. people, shares and publishers apart; no unsalted hash; forgotten after 30 days with the count unchanged
import hashlib
plain = hashlib.sha256(b"asha").hexdigest()[:16]
s1 = send("Waterlogging at Porur junction, cars stuck", yes("waterlogging", ["Porur"]), author="asha", meta={"reposts": 3}); i = inc_of(s1)
s2 = send("Waterlogging at Porur junction, cars stuck", yes("waterlogging", ["Porur"]), author="asha")
s3 = send("Porur is under water, need a boat", yes("waterlogging", ["Porur"]), author="balu", meta={"reposts": 2})
s4 = send("Waterlogging at Porur - The Hindu", yes("waterlogging", ["Porur"]), "news", author="The Hindu")
assert inc_of(s2) == inc_of(s3) == inc_of(s4) == i
assert people.reach(con, i) == {"people": 2, "shares": 5, "publishers": 1, "frequency": 7}
h = raw(s1)["author_hash"]; assert h == raw(s2)["author_hash"] != plain and len(h) == 20 and raw(s4)["author_hash"] == p.author_ref("The Hindu")
indep = con.execute("SELECT n_independent, verification FROM incidents WHERE id=?", (i,)).fetchone()[:]
con.execute("UPDATE post_meta SET reposts=5000 WHERE source_id=?", (s1,)); p.recount(con, i)
assert con.execute("SELECT n_independent, verification FROM incidents WHERE id=?", (i,)).fetchone()[:] == indep          # shares never verify
con.execute("UPDATE raw_posts SET fetched_at=? WHERE source_id IN (?,?,?)", (now(days=31), s1, s2, s3)); con.commit()
assert people.forget(con) and people.reach(con, i)["people"] == 2 and raw(s1)["author_hash"] is None and people.forget(con) == 0
assert h not in {r[0] for r in con.execute("SELECT author_hash FROM incident_reports")} and raw(s4)["author_hash"]
con.execute("UPDATE raw_posts SET author_hash=? WHERE source_id=?", (plain, d)); assert people.salt_old(con) == 1 and raw(d)["author_hash"] == h and people.salt_old(con) == 0

# ---- YouTube: after 30 days nothing of the comment's words is left
import retention
assert state(y) == "Low information"
con.execute("UPDATE kept_posts SET summary='their words', at=? WHERE source_id=?", (now(days=31), y)); con.execute("UPDATE raw_posts SET fetched_at=? WHERE source_id=?", (now(days=31), y)); con.commit()
retention.clean_youtube(con); k = con.execute("SELECT summary, place_said, state FROM kept_posts WHERE source_id=?", (y,)).fetchone()
assert k[:] == (None, None, "Low information") and raw(y)["text"] == retention.GONE and raw(y)["author_hash"] is None

# ---- posts stored before this feature get their label once, without the AI
con.execute("DELETE FROM kept_posts"); con.execute("DELETE FROM cursors WHERE source='kept:once'")
con.execute("UPDATE raw_posts SET reject_reason='No Chennai location found · waterlogging' WHERE source_id=?", (b,)); con.commit()
p.llm_json = lambda *a: 1 / 0
assert kept.once(con) >= 1 and state(b) == "No location" and con.execute("SELECT place_said FROM kept_posts WHERE source_id=?", (b,)).fetchone()[0] is None and kept.once(con) == 0
con.close(); print("ok")
