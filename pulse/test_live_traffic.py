"""TomTom is shown live and nothing of it is kept. Old TomTom data can be removed without harming other reports. YouTube texts go after 30 days."""
import asyncio, contextlib, io, json, logging, os, tempfile
from datetime import datetime, timedelta, timezone
os.environ["NO_COLLECTORS"] = "1"; os.environ["TOMTOM_KEY"] = "SECRETKEY"
import pipeline as p, collectors as c, livetraffic as lt, assess, retention, purge_tomtom as purge
p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); c.db().close()
import app as a
out = io.StringIO(); logging.getLogger().addHandler(logging.StreamHandler(out)); logging.getLogger().setLevel(logging.DEBUG)
def get(path):
    m = []
    async def rx(): return {"type": "http.request", "body": b""}
    async def tx(x): m.append(x)
    asyncio.run(a.app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
                       "root_path": "", "scheme": "http", "headers": [], "client": ("1.1.1.1", 1), "server": ("t", 80)}, rx, tx))
    return m[0]["status"], {k.decode(): v.decode() for k, v in m[0]["headers"]}, b"".join(x.get("body", b"") for x in m[1:])

BODY = b'{"incidents":[{"properties":{"events":[{"description":"UNIQUEJAM"}]}}]}'
class R:
    status_code, content, headers = 200, BODY, {"Cache-Control": "max-age=60"}
asked = []; lt.requests.get = lambda url, params, timeout: asked.append((url, params)) or R
con.execute("INSERT INTO incidents(id, category, place, lat, lon, radius_m, first_seen, last_seen) VALUES(1,'congestion','Adyar',13.0,80.25,800,?,?)", (p.now_iso(), p.now_iso())); con.commit()
dump = lambda: "\n".join(p.sqlite3.connect(p.DB).iterdump())
before = dump()
st, h, body = get("/api/live/traffic")
assert st == 200 and body == BODY and h["cache-control"] == "max-age=60" and "SECRETKEY" not in str(h)
R.headers = {}; assert get("/api/live/traffic")[1]["cache-control"] == "no-store"          # TomTom gave no rule: nobody keeps it
assert get("/api/incidents/1/live")[0] == 200 and "flowSegment" in asked[-1][0] and get("/api/incidents/9/live")[0] == 404
assert len(asked) == 3 and dump() == before and "UNIQUEJAM" not in out.getvalue() and "SECRETKEY" not in out.getvalue()
lt._used["n"] = lt.CAP - 1
assert get("/api/live/attribution")[0] == 200 and get("/api/live/traffic")[0] == 429 and lt.CAP == 80 and len(asked) == 4
def boom(*x, **k): raise lt.requests.ConnectionError("https://x?key=SECRETKEY")
lt._used["n"] = 0; lt.requests.get = boom; st, h, body = get("/api/live/traffic")
assert st == 503 and b"SECRETKEY" not in body and "SECRETKEY" not in out.getvalue()

assert not [f for f, _ in c.JOBS if "tomtom" in f.__name__] and not [s for s in p.SOURCES if "tomtom" in s.name]
try: c.save(con, "tomtom", "1", "x", "a", p.now_iso(), ""); assert False
except ValueError: pass
con.execute("INSERT INTO incident_reports(incident_id,source,source_id,text,author_hash,posted_at) VALUES(1,'tomtom','1','[jam] delay 900s','t',?)", (p.now_iso(),))
ctx = assess.context_for(con, dict(con.execute("SELECT * FROM incidents WHERE id=1").fetchone())); assert "flow" not in ctx and "delay_s" not in ctx

# ---- purge
con.execute("DELETE FROM incidents"); con.execute("DELETE FROM incident_reports")
now = datetime.now(timezone.utc); ago = lambda h: (now - timedelta(hours=h)).isoformat()
def inc(i, *reps):
    con.execute("INSERT INTO incidents(id,category,place,lat,lon,radius_m,first_seen,last_seen,verification,evidence,peak_severity) VALUES(?,'congestion','Adyar',13.05,80.29,600,?,?,'corroborated',?,95)",
                (i, ago(9), ago(1), json.dumps([{"source": "tomtom", "text": "[jam]"}])))
    con.execute("INSERT INTO claim_checks VALUES(?,'issue','x','supported',0.8,?,'[]','TomTom recorded it',?)", (i, json.dumps([{"source": "tomtom", "text": "[jam]"}]), ago(1)))
    con.execute("INSERT INTO evidence_log VALUES(?,?,2,2,'corroborated',0.8)", (i, ago(1)))
    con.execute("INSERT INTO status_log VALUES(?,?,'unknown','ongoing','detected by the TomTom feed')", (i, ago(1)))
    for k, (src, h) in enumerate(reps):
        con.execute("INSERT INTO incident_reports(incident_id,source,source_id,text,author_hash,posted_at,relation,analysis) VALUES(?,?,?,?,?,?,'original','{\"status\":\"ongoing\"}')",
                    (i, src, f"{i}-{k}", f"Adyar report {k}", f"{src}{k}", ago(h)))
        con.execute("INSERT INTO raw_posts(source,source_id,text,posted_at,fetched_at,processed) VALUES(?,?,'x',?,?,1)", (src, f"{i}-{k}", ago(h), ago(h)))
inc(10, ("tomtom", 9)); inc(11, ("tomtom", 9), ("news", 5), ("tomtom", 1)); inc(12, ("tomtom", 9), ("railway", 3))
con.execute("INSERT INTO llm_cache VALUES('v','{\"claims\":{}}',NULL)"); con.execute("INSERT INTO llm_cache VALUES('e','{\"results\":[]}',NULL)"); con.commit()
f = purge.find(con); before = dump()
with contextlib.redirect_stdout(io.StringIO()): purge.show(con, f)
assert dump() == before and f["only"] == [10] and f["mixed"] == f["recheck"] == [11, 12] and f["raw_posts"] == 4 and f["cache"] == ["v"], f
p.SOURCES = []; p.llm_json = lambda *x: None
purge.delete(con, f)
left = dump().lower(); assert "tomtom" not in left and "[jam]" not in left, [l for l in left.splitlines() if "tomtom" in l]
r = dict(con.execute("SELECT * FROM incidents WHERE id=11").fetchone())
assert (r["first_seen"], r["last_seen"], r["n_reports"], r["verification"]) == (ago(5), ago(5), 1, "unverified") and r["peak_severity"] < 95 and r["lat"] != 13.05, r
assert [x[0] for x in con.execute("SELECT id FROM incidents")] == [11, 12] and con.execute("SELECT count(*) FROM raw_posts").fetchone()[0] == 2
f = purge.find(con); assert not (f["only"] or f["mixed"] or f["recheck"] or f["raw_posts"] or f["notes"])          # safe to run twice

# ---- YouTube after 30 days: our record and the link stay, the words and the author go
def yt(sid, days, src="youtube"):
    t = ago(24 * days); u = "https://www.youtube.com/watch?v=" + sid
    con.execute("INSERT INTO raw_posts(source,source_id,text,author_hash,posted_at,url,fetched_at,processed) VALUES(?,?,'SECRET words','au',?,?,?,1)", (src, sid, t, u, t))
    con.execute("INSERT INTO incident_reports(incident_id,source,source_id,text,url,author_hash,posted_at,analysis) VALUES(11,?,?,'SECRET words',?,'au',?,?)",
                (src, sid, u, t, json.dumps({"status": "ongoing", "evidence_spans": ["SECRET"], "summary": "s"})))
yt("old", 31); yt("yt:old2", 40, "news"); yt("new", 29)
item = {"source": "youtube", "text": "SECRET", "quote": "SECRET", "url": "https://www.youtube.com/watch?v=q"}
con.execute("INSERT OR REPLACE INTO claim_checks VALUES(11,'issue','x','supported',0.8,?,'[]','n',?)", (json.dumps([item, {"source": "news", "text": "stays"}]), ago(24 * 31)))
assert retention.clean_youtube(con) == 2 and retention.clean_youtube(con) == 0
rows = {r["source_id"]: dict(r) for r in con.execute("SELECT * FROM incident_reports WHERE source='youtube' OR source_id LIKE 'yt:%'")}
assert "SECRET" not in json.dumps([rows["old"], rows["yt:old2"]]) and rows["old"]["url"].endswith("old") and rows["old"]["author_hash"] != "au"
assert "SECRET" in rows["new"]["text"] and con.execute("SELECT count(*) FROM raw_posts WHERE text LIKE '%SECRET%'").fetchone()[0] == 1
s = json.loads(con.execute("SELECT supporting FROM claim_checks WHERE incident_id=11").fetchone()[0])
assert s[0]["text"] == retention.GONE and s[0]["url"].endswith("q") and s[1]["text"] == "stays"
print("live traffic ok")
