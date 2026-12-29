import os, tempfile, time
from datetime import datetime, timezone, timedelta
import pipeline as p, collectors as c

p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); c.db().close()
assert p.DAILY and c.DAILY and p.ACTIVE_HOURS == 24
ist = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=c.IST)
at = lambda x: x.astimezone(timezone.utc).isoformat()
assert not c.fetch_due(at(ist(28, 9, 5)), ist(29, 8, 59))          # before 9: wait
assert c.fetch_due(at(ist(28, 9, 5)), ist(29, 9, 1)) and c.fetch_due(at(ist(28, 9, 5)), ist(29, 18))   # laptop was off at 9: catch up
assert not c.fetch_due(at(ist(29, 9, 4)), ist(29, 18)) and c.fetch_due(at(ist(29, 8, 30)), ist(29, 9, 30))

ago = lambda h: (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat()
def add(sid, text, h, src="news"):
    k = c.db(); c.save(k, src, sid, text, sid, ago(h), ""); k.commit(); k.close()
p.llm_json = lambda con, prompt: None                              # keyword rules only
p.verify = lambda con, inc: seen.append(inc["place"]); seen = []
add("a", "Adyar flyover closed for metro work", 20)
def broken(): raise RuntimeError("site down")
ran = []
c.JOBS = [(broken, 1), (lambda: ran.append(1), 1), (lambda: add("b", "Traffic: Adyar flyover closed today, use other roads", 8), 1),
          (lambda: add("y", "Accident at Porur, road blocked", 30), 1), (lambda: add("o", "Accident at Guindy", 200), 1)]
c.fetch_all()
assert ran == [1] and p.last_fetch(con) > time.time() - 60          # one dead source does not stop the others
while p.process_batch(con): pass
live = [tuple(r) for r in con.execute("SELECT place, n_reports FROM incidents WHERE last_seen > ?", (ago(24),))]
assert live == [("Adyar", 2)], live                                 # hours apart, still one closure, still on the map
assert con.execute("SELECT count(*) FROM incidents WHERE place='Porur'").fetchone()[0] == 1 and "Porur" not in seen    # history only, not verified
assert "Older than 7 days" in con.execute("SELECT reject_reason FROM raw_posts WHERE source_id='o'").fetchone()[0]

now = time.time(); done = p.last_fetch(con)
assert not p.reverify_due(con, now - 3600, done + 300) and p.reverify_due(con, done - 5, done + 700) and not p.reverify_due(con, done + 700, done + 9000)
con.execute("UPDATE raw_posts SET reject_reason='x', posted_at=? WHERE source_id='o'", (ago(5),)); con.commit()
assert c.requeue(con, ago(24)) == 1                                  # only the post that never became an incident
print("daily ok")

# a fetch in which no source answers (no internet) does not count as done, so the dashboard keeps showing the real last one
before = p.last_success(con)
def no_net(): raise c.requests.ConnectionError("offline")
def quiet(): pass
c.JOBS = [(no_net, 1), (quiet, 1)]; c.fetch_all()
assert p.last_success(con) == before and c.run_job(no_net) == "failed" and c.run_job(quiet) == "skipped"
c.live_job(lambda: add("live", "x", 1))(); assert p.last_success(con) > before          # live mode: any poll that got an answer counts
print("daily success ok")
