"""Show the latest collected posts and what became of them.   Run:  python recent.py   (optionally: python recent.py 30)"""
import sys
import pipeline

n = int(sys.argv[1]) if len(sys.argv) > 1 else 15
con = pipeline.db()
rows = con.execute(
    "SELECT r.source, r.text, r.processed, r.fetched_at, "
    "(SELECT i.id || ' ' || i.category || ' @ ' || i.place FROM incident_reports ir JOIN incidents i "
    " ON i.id = ir.incident_id WHERE ir.source = r.source AND ir.source_id = r.source_id) AS incident "
    "FROM raw_posts r WHERE r.source NOT IN ('tomtom','railway') ORDER BY r.fetched_at DESC LIMIT ?", (n,)).fetchall()
for r in rows:
    if not r["processed"]:
        fate = "waiting to be processed"
    elif r["incident"]:
        fate = "INCIDENT " + r["incident"]
    else:
        fate = "rejected (not mobility / no place / too old)"
    print(f"[{r['source']:9}] {r['fetched_at'][11:19]}  {fate}\n    {(r['text'] or '')[:100]}")
