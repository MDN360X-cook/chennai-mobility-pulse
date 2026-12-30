"""The accuracy measurement: scoring, the checking page's API, the run with the present code (AI replaced), and the 30 days for YouTube texts. No network, temporary files."""
import json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
tmp = tempfile.mkdtemp(); os.environ.update(NO_COLLECTORS="1", PULSE_DB=os.path.join(tmp, "t.db")); os.environ.pop("REVIEW_KEY", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark"))
import pipeline as p, real_eval as e, build_real_posts as bld, retention
p.DB = os.environ["PULSE_DB"]; con = p.db()

def ans(yes=True, sub="accident", place="Adyar", day="2026-12-28", event="a", **also):
    return {"is_problem": yes, "sub_category": sub, "place": place, "event_date": day, "event_id": event, "certainty": "happened", "also_ok": {"sub_category": [], "place": [], "event_date": [], **also}}
def got(inc, sub="accident", place="Adyar", day="2026-12-28", stated=True, v="corroborated"):
    return {"kept": inc is not None, "incident": inc, "sub_category": sub, "place": place, "event_date": day, "stated": stated, "verification": v}
P = lambda k, a: {"key": k, "answer": a, "text": k, "part": "open"}

# ---- scoring, counted by hand: 4 real, 1 missed, 1 extra
posts = [P("1", ans()), P("2", ans()), P("3", ans(event="b")), P("4", ans(event="b")), P("5", ans(False, None, None, None, None))]
g = {"1": got(1), "2": got(1, sub="pothole"), "3": got(1, place="Tambaram", day="2026-12-27"), "4": got(None), "5": got(2, v="unverified")}
s = e.score(posts, {"a": {"happened": "yes"}, "b": {"happened": "unsure"}}, g)
assert (s["keep_recall"], s["keep_precision"], s["missed"], s["kept_wrongly"]) == (.75, .75, 1, 1), s
assert (s["sub_category"], s["place"], s["event_date"]) == (.667, .667, .667)
assert (s["pair_precision"], s["pair_recall"]) == (.333, 1.0) and (s["verdicts_right"], s["verdicts"]) == (1.0, 2), s
assert e.score([], {}, {})["keep_recall"] is None                      # nothing to measure is not 0% and not 100%
assert len(list(e.wrong(posts, g))) == 4
# other accepted answers, "not stated", and a day that is only the day of the report
assert e.fits("place", ans(place=None), "Whole network") and not e.fits("place", ans(place=None), "Adyar") and e.fits("place", ans(place="Parry's Corner"), "parry’s corner")
assert e.fits("sub_category", ans(sub_category=["bus_accident"]), "bus_accident")
assert e.fits("event_date", ans(day=None), "2026-12-28", stated=False) and not e.fits("event_date", ans(day=None), "2026-12-28") and not e.fits("event_date", ans(day="2026-12-24"), "2026-12-28", stated=False)

# ---- building: one event is never in both parts, 30% hidden, no author, no TomTom
now = datetime(2026, 12, 28, 6, tzinfo=timezone.utc)
for i in range(40):
    con.execute("INSERT INTO raw_posts(source, source_id, text, url, author_hash, posted_at, fetched_at, processed) VALUES('news',?,?,'https://news.google.com/x',?,?,?,1)", (f"n{i}", f"Accident at Adyar number {i} - {('The Hindu', 'DT Next', 'Dinamalar')[i % 3]}", "secret-author", now.isoformat(), now.isoformat()))
con.commit()
rows = [r[0] for r in con.execute("SELECT rowid FROM raw_posts ORDER BY rowid")]
d = bld.build(con, [f"{r}|y|accident/bus_accident|Adyar/-|P|ev{i // 2}|happened|" + ("?" if i == 0 else "") for i, r in enumerate(rows[:30])] + [f"{r}|n|-|-|-|-|-" for r in rows[30:]])
part = {}
for x in d["posts"]:
    part.setdefault(x["answer"]["event_id"], set()).add(x["part"])
assert all(len(v) == 1 for k, v in part.items() if k) and sum(x["part"] == "hidden" for x in d["posts"]) == 12
assert "secret-author" not in json.dumps(d) and d["posts"][0]["look"] and d["posts"][0]["answer"]["event_date"] == "2026-12-28" and d["events"]["ev0"]["happened"] == "yes"
assert [bld.language(t) for t in ("சென்னையில் விபத்து - The Hindu", "Bus crash - Dinamalar", 'x"] பஸ் late')] == ["tamil", "english", "mixed"]

# ---- the checking page
import app
from types import SimpleNamespace as Reply
def call(fn, *a):
    try:
        out = fn(*a)
        return Reply(status_code=200, json=lambda: out)
    except app.HTTPException as err:
        return Reply(status_code=err.status_code, json=lambda: {"detail": err.detail})
app.BENCH = os.path.join(tmp, "real_posts.json")
assert call(app.api_benchmark).status_code == 404 and os.path.exists(app.benchmark_page().path)
json.dump(d, open(app.BENCH, "w", encoding="utf8"))
j = call(app.api_benchmark).json(); assert len(j["posts"]) == 40 and "part" not in j["posts"][0] and any(c["id"] == "accident" for c in j["categories"])
send = lambda **b: call(app.api_benchmark_save, app.BenchReq(**b))
k = [x["key"] for x in d["posts"]]
assert send(keys=k[:3]).json()["checked"] == 3
assert send(keys=["news:nothing"]).status_code == 400 and send(keys=k[:2], answer={"is_problem": False}).status_code == 400
assert send(keys=[k[0]], answer={"is_problem": True}).status_code == 400 and send(keys=[k[0]], answer={"is_problem": True, "sub_category": "accident", "event_date": "28/12"}).status_code == 400
assert send(keys=[k[4]], answer={"is_problem": True, "sub_category": "pothole", "place": "Adyar", "event_date": "", "event_id": "ev2", "certainty": "happened"}).json()["checked"] == 4
x = next(x for x in json.load(open(app.BENCH, encoding="utf8"))["posts"] if x["key"] == k[4])
assert x["answer"]["sub_category"] == "pothole" and x["answer"]["also_ok"] == {"sub_category": [], "place": [None], "event_date": []}
assert x["suggested"]["sub_category"] == "accident" and x["part"] in ("open", "hidden")      # what was suggested stays, to see how much was corrected
send(keys=[k[5]], answer={"is_problem": False, "sub_category": "accident", "place": "Adyar"})
assert next(x for x in json.load(open(app.BENCH, encoding="utf8"))["posts"] if x["key"] == k[5])["answer"]["sub_category"] is None
assert send(event="ev0", happened="no").json()["ok"] and json.load(open(app.BENCH, encoding="utf8"))["events"]["ev0"] == {"happened": "no", "checked": True}
assert send(event="ev0", happened="maybe").status_code == 400
os.environ["REVIEW_KEY"] = "k"; assert send(keys=k[:1]).status_code == 403; os.environ.pop("REVIEW_KEY")

# ---- the present code reads the posts in its own empty database; the real one is not touched
before = con.execute("SELECT count(*) FROM incidents").fetchone()[0], p.DB
def ai(con, prompt):
    n = prompt.split("Posts:\n")[-1].count("Accident at Adyar")
    return {"results": [{"i": i, "is_mobility": True, "relevance": .9, "sub_category": "accident", "category": "accident", "location_mentions": ["Adyar"]} for i in range(n)]}
busy = [None]                                                         # the first answer is "too many requests": it waits and asks again, no keyword rules
out, calls = e.run(d["posts"][:12], llm=lambda c, q: busy.pop() if busy else ai(c, q), cache=os.path.join(tmp, "cache.db"), pause=0)
assert len(out) == 12 and all(v["kept"] and v["sub_category"] == "accident" and v["place"] == "Adyar" for v in out.values()) and calls >= 2, (calls, list(out.values())[:2])
assert (con.execute("SELECT count(*) FROM incidents").fetchone()[0], p.DB) == before and p.datetime is datetime

try:
    e.run(d["posts"][:3], llm=lambda c, q: None, cache=os.path.join(tmp, "cache.db"), pause=0); assert False
except SystemExit as stop:
    assert "limit" in str(stop) and p.datetime is datetime and p.DB == before[1]      # everything is put back

# ---- YouTube texts leave this file after 30 days, answers stay; other posts are kept
f = os.path.join(tmp, "yt.json"); old = (now - timedelta(days=31)).isoformat()
json.dump({"posts": [{"key": "youtube:1", "source": "youtube", "fetched_at": old, "text": "a", "checked": True}, {"key": "news:yt:2", "source": "news", "fetched_at": old, "text": "b"},
                     {"key": "news:3", "source": "news", "fetched_at": old, "text": "c"}, {"key": "youtube:4", "source": "youtube", "fetched_at": now.isoformat(), "text": "d"}]}, open(f, "w"))
assert retention.clean_benchmark(now, f) == 2 and retention.clean_benchmark(now, f) == 0 and [x["text"] for x in json.load(open(f, encoding="utf8"))["posts"]] == [retention.GONE, retention.GONE, "c", "d"]
print("benchmark ok")
