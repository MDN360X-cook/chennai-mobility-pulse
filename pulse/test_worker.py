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
print("worker ok")
