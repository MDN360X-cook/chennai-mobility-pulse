"""The worker goes on after "database is locked". Temporary database, no AI, no network."""
import os, sqlite3, tempfile, threading
import people
D = tempfile.mkdtemp(); people.SALT_FILE = os.path.join(D, "salt.key")
import pipeline as p
p.DB = os.path.join(D, "t.db"); p.db().close()
other, stop, seen = sqlite3.connect(p.DB, timeout=5), threading.Event(), []
for i in range(3):
    other.execute("INSERT INTO raw_posts(source, source_id, text, processed) VALUES('news', ?, 'x', 0)", (f"n{i}",))
other.commit()

def batch(con, limit=10):
    """Like process_batch: read what waits, then write. A collector holds the database during the first two tries."""
    first = not seen; seen.append(None)
    if first:
        con.execute("PRAGMA busy_timeout=100"); con.execute("UPDATE raw_posts SET reject_reason='half done' WHERE source_id='n0'"); con.commit()
        other.execute("BEGIN IMMEDIATE")
    try:
        r = con.execute("SELECT source_id FROM raw_posts WHERE processed=0 ORDER BY 1 LIMIT 1").fetchone()
        if r:
            con.execute("DELETE FROM kept_posts WHERE source_id=?", (r[0],)); con.execute("UPDATE raw_posts SET processed=1 WHERE source_id=?", (r[0],)); con.commit()
    except sqlite3.OperationalError as e:
        seen[-1] = str(e); raise
    finally:
        if len(seen) == 2:                              # the collector is done: what the worker read at its second try is now old
            other.execute("INSERT OR REPLACE INTO cursors VALUES('c', 'x')"); other.commit()
        if len(seen) >= 8: stop.set()
    return 0
p.process_batch, p.verify_new, p.refresh_statuses = batch, lambda con: 0, lambda con: None
p.reverify_due = lambda *a: False
import days, details, same
days.close_due = days.update = lambda *a, **k: None; same.settle = details.run = lambda *a, **k: 0
p.time = type("T", (), {"time": staticmethod(__import__("time").time), "sleep": staticmethod(lambda s: None)})
p.log.disabled = True
p.run_forever(stop)
assert seen == ["database is locked"] * 2 + [None] * 6, seen                   # it works again as soon as the collector is done
assert other.execute("SELECT COUNT(*) FROM raw_posts WHERE processed=0").fetchone()[0] == 0
# the warning: posts are ready and none was read for half an hour
con, clock = p.db(), [1000.0]
p.awake = lambda: clock[0]
add = lambda i, later=None: (con.execute("INSERT INTO raw_posts(source, source_id, text, processed, next_try) VALUES('news', ?, 'x', 0, ?)", (i, later)), con.commit())
p._work.update(moved=1000.0, left=0, error="")
clock[0] += 9 * 3600; p._moved(con); assert p.stuck(con) is None                 # nothing waits
add("a"); add("b"); p._moved(con); assert p.stuck(con) is None                    # just fetched
clock[0] += 29 * 60; p._moved(con); assert p.stuck(con) is None
clock[0] += 60; add("c"); p._moved(con)                                          # a new fetch does not hide it
assert p.stuck(con) == {"waiting": 3, "minutes": 30, "error": ""}, p.stuck(con)
p._ai["until"] = __import__("time").time() + 900; p._moved(con); assert p.stuck(con) is None      # waiting for the free AI limit is normal
p._ai["until"] = 0; clock[0] += 45 * 60; p._work["error"] = "OperationalError"
assert p.stuck(con)["minutes"] == 45 and p.stuck(con)["error"] == "OperationalError"
import app, json as js
app.app.state.worker = threading.current_thread(); r = app.healthz()
assert r.status_code == 503 and js.loads(r.body)["stuck"]["waiting"] == 3, r.body
assert app.api_days()["stuck"]["waiting"] == 3
con.execute("UPDATE raw_posts SET processed=1 WHERE source_id='a'"); con.commit(); p._moved(con)
assert p.stuck(con) is None and app.healthz().status_code == 200                  # one post read: it moves again
clock[0] += 3600; con.execute("UPDATE raw_posts SET next_try='2999-01-01' WHERE processed=0"); con.commit(); assert p.stuck(con) is None    # tried, and planned for later
con.close(); print("worker ok")
