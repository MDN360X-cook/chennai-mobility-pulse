"""
How many different people report a problem, without knowing who they are.

A person who posted is kept as a salted one-way hash: only good for "the same person again?", useless to anyone without the salt, which stays
in a file on this computer and is never committed. After 30 days the hash is replaced by a random token that is good inside one incident only,
so the count stays right and nobody can be followed. Publishers, agencies and channels are not people and keep their plain reference.

Three counts, never mixed: people and shares say how often a problem is reported (frequency). Publishers are independent sources; only
those can help to verify. YouTube's rules forbid new figures made from its data (developer policies III.E.4), so its commenters and replies are not counted.
"""
import hashlib, hmac, os
from datetime import datetime, timedelta, timezone

DAYS = 30
PERSONAL = ("mastodon", "bluesky", "reddit", "youtube")      # platforms where the author is a person
COUNTED = ("mastodon", "bluesky", "reddit")
SALT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "author_salt.key")
_salt = {}


def _key():
    if SALT_FILE not in _salt:
        try:
            with open(SALT_FILE, "xb") as f:
                f.write(os.urandom(32))
        except FileExistsError:
            pass
        with open(SALT_FILE, "rb") as f:
            _salt[SALT_FILE] = f.read()
        if len(_salt[SALT_FILE]) < 32:
            raise RuntimeError("author_salt.key is damaged")
    return _salt[SALT_FILE]


def salted(plain):
    """20 characters, so it can be told apart from the older plain hash of 16."""
    return hmac.new(_key(), plain.encode(), hashlib.sha256).hexdigest()[:20]


def ref(source, author):
    plain = hashlib.sha256(str(author).encode()).hexdigest()[:16]
    return salted(plain) if source in PERSONAL else plain


def salt_old(con):
    """Hashes stored before the salt existed. Safe to run twice: a salted one is longer. -> rows changed"""
    n = 0
    for t in ("raw_posts", "incident_reports"):
        old = con.execute(f"SELECT DISTINCT source, author_hash FROM {t} WHERE source IN ({','.join('?' * len(PERSONAL))}) AND length(author_hash)=16", PERSONAL).fetchall()
        for source, h in old:
            n += con.execute(f"UPDATE {t} SET author_hash=? WHERE source=? AND author_hash=?", (salted(h), source, h)).rowcount
    return n


def forget(con, now=None):
    """After 30 days: no hash in the posts, a random token in the reports. YouTube's are removed by retention.py. -> rows changed"""
    cut = ((now or datetime.now(timezone.utc)) - timedelta(days=DAYS)).isoformat()
    salt_old(con)
    marks = ",".join("?" * len(COUNTED))
    old = con.execute("SELECT DISTINCT r.incident_id, r.source, r.author_hash FROM incident_reports r LEFT JOIN raw_posts p ON p.source=r.source AND p.source_id=r.source_id "
                      f"WHERE r.source IN ({marks}) AND length(r.author_hash) IN (16, 20) AND COALESCE(p.fetched_at, r.posted_at) < ?", (*COUNTED, cut)).fetchall()
    n = 0
    for inc, source, h in old:
        # the random part comes first: the checks compare the first characters
        n += con.execute("UPDATE incident_reports SET author_hash=? WHERE incident_id=? AND source=? AND author_hash=?", (os.urandom(8).hex() + "-past", inc, source, h)).rowcount
    n += con.execute(f"UPDATE raw_posts SET author_hash=NULL WHERE source IN ({marks}) AND author_hash IS NOT NULL AND fetched_at < ?", (*COUNTED, cut)).rowcount
    con.commit()
    return n


def reach(con, inc_id):
    """-> {"people", "shares", "publishers", "frequency"} of an incident. Test reports are left out; typed reports are one voice."""
    import publishers
    rows = con.execute("SELECT r.source, r.source_id, r.author_hash, r.text, r.url, COALESCE(m.reposts, 0) AS reposts FROM incident_reports r "
                       "LEFT JOIN post_meta m ON m.source=r.source AND m.source_id=r.source_id WHERE r.incident_id=? AND COALESCE(r.is_test, 0)=0", (inc_id,)).fetchall()
    people = {(r["source"], r["author_hash"]) for r in rows if r["source"] in COUNTED} | {("citizen",) for r in rows if r["source"] == "citizen"}
    shares = sum(r["reposts"] for r in rows if r["source"] in COUNTED)
    return {"people": len(people), "shares": shares, "publishers": len(publishers.listed(dict(r) for r in rows)), "frequency": len(people) + shares}
