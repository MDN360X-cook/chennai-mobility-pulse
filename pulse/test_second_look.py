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
