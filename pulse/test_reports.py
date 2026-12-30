"""Typed reports: always a citizen's word, limited, no address stored, and never proof of anything. Simulated ones can never look official."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
os.environ["NO_COLLECTORS"] = "1"
import pipeline as p
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db()
import app as a
import asyncio
def call(method, path, body=None):
    """One request through the real app, without a server or an extra package. -> (status, JSON)"""
    out = []
    async def receive(): return {"type": "http.request", "body": json.dumps(body).encode(), "more_body": False}
    async def sent(m): out.append(m)
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path, "raw_path": path.encode(), "query_string": b"",
             "root_path": "", "scheme": "http", "headers": [(b"content-type", b"application/json")], "client": ("203.0.113.7", 5000), "server": ("t", 80)}
    asyncio.run(a.app(scope, receive, sent))
    return out[0]["status"], json.loads(b"".join(m.get("body", b"") for m in out[1:]))
send = lambda **body: call("POST", "/report", body)[0]
rows = lambda: [dict(r) for r in con.execute("SELECT * FROM raw_posts ORDER BY rowid")]

assert send(text="Adyar flyover closed", source="official") == 200
assert rows()[0]["source"] == "citizen" and rows()[0]["text"] == "Adyar flyover closed"
assert send(text="   ") == 400 and send(text="x" * 1001) == 400 and send() == 422
assert send(text="Road closed", simulated=True) == 403 and len(rows()) == 1       # switched off by default
a.ALLOW_SIMULATED = True
assert send(text="Road closed", simulated=True) == 200
assert rows()[1]["source"] == "demo" and rows()[1]["text"].startswith("[SIMULATED")
assert call("GET", "/api/mode")[1]["allow_simulated"] is True
codes = [send(text=f"Traffic {i}") for i in range(5)]
assert codes == [200, 200, 200, 429, 429], codes                                              # 5 in 10 minutes, refused ones not stored
assert len(rows()) == 5 and "203.0.113" not in json.dumps(rows())                            # no address in the database
who = rows()[0]["author_hash"]
assert not a._allow_report(who) and a._allow_report("someone else")
assert a._allow_report(who, now=__import__("time").time() + 700)                              # free again after 10 minutes

# ---- what typed reports can prove
now = datetime.now(timezone.utc)
at = lambda m: (now - timedelta(minutes=m)).isoformat()
def inc(reports, cat="congestion", place="Velachery"):
    i = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) VALUES(?,?,12.98,80.22,800,?,?)",
                    (cat, place, at(60), at(1))).lastrowid
    for k, (src, who, m, text) in enumerate(reports):
        con.execute("INSERT INTO incident_reports(incident_id,source,source_id,text,author_hash,posted_at,relation,analysis) VALUES(?,?,?,?,?,?,'original','{}')",
                    (i, src, f"{i}-{k}", text, who, at(m)))
    p.recount(con, i)
    return dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
def verdict(i):
    p.verify(con, i); return con.execute("SELECT verification FROM incidents WHERE id=?", (i["id"],)).fetchone()[0]
p.SOURCES = []; p.llm_json = lambda c, q: None
jam, jam2 = "Velachery bus stand road is jammed", "Vehicles stuck for half an hour near Velachery"
i = inc([("citizen", "aa", 30, jam), ("citizen", "bb", 20, jam2), ("citizen", "cc", 10, "Velachery traffic again")])
assert i["n_reports"] == 3 and i["n_independent"] == 1 and verdict(i) == "pending"            # one person, three reports. Pending: the AI gave no answer here
yes = lambda *l: {"status": "supported", "confidence": 0.9, "supporting": list(l), "contradicting": [], "quote": "Velachery", "note": ""}
p.llm_json = lambda c, q: {"claims": {"issue": yes("R2"), "location": yes("R1", "R2")}}
assert verdict(i) == "unverified"                                                             # not even when the AI says so
assert verdict(inc([("news", "n1", 30, jam), ("citizen", "bb", 10, jam2)])) == "unverified"   # typing does not confirm the news
p.llm_json = lambda c, q: None
assert verdict(inc([("news", "n1", 30, jam), ("citizen", "bb", 10, jam2)])) == "pending"
assert verdict(inc([("citizen", "bb", 30, jam2), ("news", "n1", 10, jam)])) == "corroborated"  # news that came later confirms the typed one
assert verdict(inc([("news", "n1", 30, jam), ("reddit", "r1", 10, jam2)])) == "corroborated"   # unchanged for real sources
con.execute("DELETE FROM raw_posts")
con.execute("INSERT INTO raw_posts(source,source_id,text,author_hash,posted_at,fetched_at) VALUES('citizen','z','Velachery flooded','z',?,?)", (at(5), at(5)))
assert p.LocalCorpus().search(con, inc([("news", "n1", 30, jam)])) == []                       # and is never outside evidence

# ---- simulated reports: labelled, separate, never confirmed
class Agency(p.EvidenceSource):
    def search(self, con, inc): return [{"source": "official", "text": "Velachery road closed today", "url": "u"}]
p.SOURCES = [Agency()]; p.llm_json = lambda c, q: {"claims": {"issue": {**yes("E1")}, "location": yes("E1")}}
assert verdict(inc([("demo", "d", 10, "[SIMULATED agency advisory] Velachery road closed")], cat="road_blocked")) == "unverified"
assert verdict(inc([("news", "n", 10, "Traffic crawls at Velachery")], cat="road_blocked")) == "agency_confirmed"
con.execute("DELETE FROM incidents"); con.execute("DELETE FROM incident_reports")
def post(src, sid, text): return {"source": src, "source_id": sid, "text": text, "author_hash": sid, "posted_at": at(5), "url": ""}
ext = {"category": "congestion", "summary": "s", "status": "ongoing", "evidence": {"official_source": True, "road_blocked": True}}
put = lambda *a: p.fuse(con, post(*a), ext, "Velachery", 12.98, 80.22, 800)
real, _ = put("news", "1", "Jam at Velachery"); fake, _ = put("demo", "2", "[SIMULATED agency advisory] jam at Velachery")
assert real != fake and put("citizen", "3", "Velachery stuck")[0] == real

# ---- only the official collector's own items are official
flag = lambda i: json.loads(con.execute("SELECT flags FROM incidents WHERE id=?", (i,)).fetchone()[0])
assert flag(real)["official_source"] is False and flag(real)["road_blocked"] is True
assert put("official", "4", "GCTP: slow traffic at Velachery")[0] == real and flag(real)["official_source"] is True

# ---- tests are kept but not counted
con.execute("UPDATE incident_reports SET is_test=1 WHERE source='citizen'"); p.recount(con, real)
assert con.execute("SELECT n_reports FROM incidents WHERE id=?", (real,)).fetchone()[0] == 2
con.execute("DELETE FROM incident_reports WHERE source IN ('news','official')")
assert real not in [d["id"] for d in a.incident_rows(con)] and fake in [d["id"] for d in a.incident_rows(con)]
print("reports ok")
