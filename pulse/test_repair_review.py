"""The repair before the review: every step is logged, a person's decision is kept, running it twice changes nothing, and it can be undone. No network."""
import json, os, tempfile
os.environ["NO_COLLECTORS"] = "1"
import pipeline as p, days, review, repair_review as r
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); days.init(con)
for i in r.IDS:
    con.execute("INSERT INTO incidents(id, category, sub_category, main_category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_sources, n_independent, severity, severity_band, "
                "verification, flags, summary, status, review_status, scope, kind) VALUES(?,'accident','accident','general','Adyar',13.0,80.25,1000,?,?,1,1,1,50,'Medium','unverified','{\"injury\": true}','s','ongoing','pending','point','incident')",
                (i, p.now_iso(), p.now_iso()))
    con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, posted_at, relation, author_hash) VALUES(?,'news',?,'x',?,'original',?)", (i, str(i), p.now_iso(), str(i)))
con.commit(); days.update(con, everything=True)
get = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
review.act(con, 243, "confirm", "Priya", "I saw it")                      # a person decided: the repair must leave it
before = r.snapshot(con)
assert r.run(con) == len(r.STEPS) - 1 and get(243)["review_status"] == "confirmed"
assert get(329)["merged_into"] == 36 and get(36)["n_reports"] == 2 and get(295)["merged_into"] == 348 and get(334)["review_status"] == "rejected"
x = get(382); assert x["cause"] == "drunk driving" and json.loads(x["flags"])["injury"] is False and x["verification"] == "pending"
assert json.loads(con.execute("SELECT details FROM review_actions WHERE incident_id=382").fetchone()[0])["facts"]["injury"] == [True, False]
assert get(371)["sub_category"] == "suburban_line_block" and r.run(con) == 0
r.undo(con, before); key = lambda s: {t: sorted(json.dumps(v, sort_keys=True) for v in rows) for t, rows in s.items()}
assert key(r.snapshot(con)) == key(before) and r.run(con) == len(r.STEPS) - 1
print("repair review ok")
