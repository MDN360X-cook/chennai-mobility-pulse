"""
What would it cost to fill in earlier dates (up to 30 days back)? Read-only: it counts, from what was really read so far, how many posts a day
brings and how many AI requests they took. It fetches nothing and asks no AI. The backfill itself is started only after the owner agrees.

    python backfill.py [days]
"""
import sqlite3, sys
from datetime import date, timedelta
import pipeline as p


def estimate(con, days=30):
    """-> the dates without a full record, and the expected posts and AI requests."""
    today, days = p.report_today(), min(30, max(1, days))
    per = {r[0]: r[1] for r in con.execute("SELECT report_day(posted_at), count(*) FROM raw_posts WHERE source NOT IN ('tomtom','railway','citizen','demo') AND posted_at IS NOT NULL AND processed=1 GROUP BY 1")}
    read = {r[0] for r in con.execute("SELECT date FROM day_records WHERE COALESCE(rebuilt, 0)=0 AND sources != '{}'")}
    full = sorted((n for d, n in per.items() if d < today.isoformat()), reverse=True)[:3]          # the busiest days are those that were read in full
    calls = con.execute("SELECT count(*) FROM llm_cache").fetchone()[0]
    posts = sum(per.values())
    want = [d for d in ((today - timedelta(days=i)).isoformat() for i in range(days, 0, -1)) if d not in read and per.get(d, 0) < (full[0] if full else 1) / 2]
    a_day = round(sum(full) / len(full)) if full else 0
    share = calls / posts if posts else 0
    return {"dates": want, "posts_per_day": a_day, "ai_per_post": round(share, 2), "posts": a_day * len(want), "ai_calls": round(a_day * len(want) * share)}


if __name__ == "__main__":
    con = sqlite3.connect(f"file:{p.DB}?mode=ro", uri=True); con.row_factory = sqlite3.Row; p._clock(con)
    e = estimate(con, int(sys.argv[1]) if len(sys.argv) > 1 else 30)
    if not e["dates"]:
        print("Every one of these dates has a record.")
    else:
        print(f"{len(e['dates'])} dates have no full record: {e['dates'][0]} to {e['dates'][-1]}")
        print(f"A full day brings about {e['posts_per_day']} posts and takes about {e['ai_per_post']} AI requests per post.")
        print(f"Expected: about {e['posts']} posts and {e['ai_calls']} AI requests. Nothing was fetched.")
