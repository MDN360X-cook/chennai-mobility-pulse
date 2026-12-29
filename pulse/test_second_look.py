import os, re, tempfile
import pipeline as p

p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db()
calls = []
def llm(con, prompt):                                     # rejects everything in a batch, accepts a closure asked alone
    if "results" not in prompt: return None
    posts = re.findall(r"^\[(\d+)\] (.*)$", prompt, re.M); calls.append(len(posts))
    ok = len(posts) == 1
    return {"results": [{"i": int(i), "is_mobility": ok, "relevance": 0.9 if ok else 0, "category": "road_blocked" if ok else None,
                         "location_mentions": ["Adyar"], "status": "ongoing"} for i, _ in posts]}
p.llm_json = llm; p.verify = lambda *a: None
def add(sid, text): con.execute("INSERT INTO raw_posts(source,source_id,text,author_hash,posted_at,url,fetched_at) VALUES('news',?,?,?,?,'',?)", (sid, text, sid, p.now_iso(), p.now_iso()))
add("a", "Adyar flyover closed Chennai metro work | சென்னையின் மிக முக்கிய பாலம் இன்று முதல் Close (News18 Tamil Nadu)")
add("b", "Chennai Rain | Avadi, Ambattur | road show live")
add("c", "ED arrests MD for diversion of Rs 165 crore in Gurugram, traffic")   # no Chennai place: no second request
con.commit(); p.process_batch(con)
assert sorted(calls) == [1, 3], calls
rows = [tuple(r) for r in con.execute("SELECT category, place FROM incidents")]
assert rows == [("road_blocked", "Adyar")], rows
assert con.execute("SELECT count(*) FROM raw_posts WHERE reject_reason IS NOT NULL").fetchone()[0] == 2
print("second look ok")

# the Marina headline the AI dropped from a batch (29 Dec 2026): asked again on its own, it is waterlogging at Marina
MARINA = "சென்னையில் திடீர் மழையால் மெரினா கடற்கரை சாலையில் தேங்கிய மழைநீர்"
def one(text, cat, place):
    def llm(con, prompt):
        posts = re.findall(r"^\[(\d+)\] (.*)$", prompt, re.M); calls.append(len(posts))
        ok = len(posts) == 1
        return {"results": [{"i": int(i), "is_mobility": ok, "relevance": 0.9 if ok else 0, "category": cat if ok else None, "location_mentions": [place], "status": "ongoing"} for i, _ in posts]}
    return llm
assert p.rule_extract(MARINA)["category"] == "waterlogging"
p.llm_json = one(MARINA, "waterlogging", "மெரினா"); calls.clear()
add("m", MARINA); add("n", "Chennai Rain | road show live"); con.commit(); p.process_batch(con)
assert calls == [2, 1] and ("waterlogging", "Marina") in [tuple(r) for r in con.execute("SELECT category, place FROM incidents")], calls
for text, cat in (("Accident at Guindy, two hurt", "accident"), ("Potholes on the road in Porur", "road_damage")):
    assert p.rule_extract(text)["category"] == cat and cat in p.SECOND_LOOK

# at most 20 extra requests per fetch, also after a restart; the next fetch starts again
con.execute("INSERT OR REPLACE INTO cursors VALUES('fetch_started', 'one')"); con.commit()
p.llm_json = lambda con, prompt: {"results": [{"i": int(i), "is_mobility": False} for i, _ in re.findall(r"^\[(\d+)\] (.*)$", prompt, re.M)]} if not calls.append(len(re.findall(r"^\[\d+\] ", prompt, re.M))) else None
calls.clear()
for i in range(30): add(f"cap{i}", f"Accident number {i} at Guindy")
con.commit()
while p.process_batch(con): pass
assert calls.count(1) == p.SECOND_LOOK_MAX == 20 and calls.count(10) == 3, calls
assert not p._extra_call(con)
con.execute("INSERT OR REPLACE INTO cursors VALUES('fetch_started', 'two')"); assert p._extra_call(con)
print("second look limit ok")
