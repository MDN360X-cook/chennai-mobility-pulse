"""
YouTube's API policy: data read without the user's own sign-in must be refreshed or deleted within 30 days. After 30 days this removes the
titles, comments and author references we got from YouTube. Our own incident record and the link to the video stay.
"""
import json, os, sqlite3
from datetime import datetime, timedelta, timezone

DAYS = 30
GONE = "[Text from YouTube removed after 30 days. The link still works.]"
_YT = "(source='youtube' OR source_id LIKE 'yt:%')"


def _is_yt(x):
    return x.get("source") == "youtube" or "youtube.com/" in (x.get("url") or "") or "youtu.be/" in (x.get("url") or "")


def clean_youtube(con, now=None):
    """Safe to run every day. -> number of reports cleaned. Takes any connection: the collectors' one gives plain tuples."""
    was, con.row_factory = con.row_factory, sqlite3.Row
    try:
        return _clean_youtube(con, now)
    finally:
        con.row_factory = was


def clean_benchmark(now=None, path=None):
    """The same 30 days for the posts kept to measure accuracy (benchmark/real_posts.json). The checked answers stay. -> texts removed"""
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark", "real_posts.json")
    if not os.path.exists(path):
        return 0
    cut, n = ((now or datetime.now(timezone.utc)) - timedelta(days=DAYS)).isoformat(), 0
    d = json.load(open(path, encoding="utf8"))
    for x in d["posts"]:
        if (x["source"] == "youtube" or x["key"].startswith("news:yt:")) and x["fetched_at"] < cut and x["text"] != GONE:
            x["text"], n = GONE, n + 1
    if n:
        with open(path + ".tmp", "w", encoding="utf8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)
    return n


def _clean_youtube(con, now):
    cut = ((now or datetime.now(timezone.utc)) - timedelta(days=DAYS)).isoformat()
    con.execute(f"UPDATE raw_posts SET text=?, author_hash=NULL, image_url=NULL WHERE {_YT} AND fetched_at < ? AND text != ?", (GONE, cut, GONE))
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='kept_posts'").fetchone():          # what we wrote down from their words, see kept.py
        for t, cols in (("kept_posts", "summary=NULL, place_said=NULL"), ("updates", "summary=NULL"), ("post_meta", "media=NULL, place_tag=NULL")):
            con.execute(f"UPDATE {t} SET {cols} WHERE {_YT} AND at < ?", (cut,))
    n = 0
    for r in con.execute(f"SELECT rowid, incident_id, analysis FROM incident_reports WHERE {_YT} AND text != ? AND NOT EXISTS (SELECT 1 FROM raw_posts p "
                         "WHERE p.source=incident_reports.source AND p.source_id=incident_reports.source_id AND p.fetched_at >= ?)", (GONE, cut)).fetchall():
        a = json.loads(r["analysis"] or "{}")
        keep = {k: a.get(k) for k in ("language", "status", "minutes_ago", "relevance")}         # our own reading, none of their words
        con.execute("UPDATE incident_reports SET text=?, author_hash='yt-removed-' || rowid, image_url=NULL, analysis=? WHERE rowid=?", (GONE, json.dumps(keep), r["rowid"]))
        n += 1
    def strip(items, at):
        if at and at >= cut:
            return items, False
        out = [{**x, "text": GONE, "quote": ""} if _is_yt(x) and x.get("text") != GONE else x for x in items]
        return out, out != items
    for r in con.execute("SELECT rowid, supporting, contradicting, checked_at FROM claim_checks").fetchall():
        (s, a), (c, b) = strip(json.loads(r["supporting"] or "[]"), r["checked_at"]), strip(json.loads(r["contradicting"] or "[]"), r["checked_at"])
        if a or b:
            con.execute("UPDATE claim_checks SET supporting=?, contradicting=? WHERE rowid=?", (json.dumps(s), json.dumps(c), r["rowid"]))
    for r in con.execute("SELECT id, evidence, verified_at FROM incidents WHERE evidence LIKE '%youtu%'").fetchall():
        e, a = strip(json.loads(r["evidence"] or "[]"), r["verified_at"])
        if a:
            con.execute("UPDATE incidents SET evidence=? WHERE id=?", (json.dumps(e), r["id"]))
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='yt_videos'").fetchone():
        con.execute("DELETE FROM yt_videos WHERE published_at < ?", (cut.replace("+00:00", "Z"),))
    con.execute("DELETE FROM llm_cache WHERE at IS NOT NULL AND at < ?", (cut,))               # saved AI answers may quote a comment
    con.commit()
    return n
