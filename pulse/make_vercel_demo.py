"""
Build a read-only demo package for Vercel from the current database.

Vercel runs short-lived functions, so it cannot run the collectors, the analysis worker or a writable database. What it can host is
a finished snapshot: this script copies the database (without logs or message drafts), saves the rain and ward/road
lookups for every incident the dashboard will show, and writes a package folder that the app recognises as demo mode.

    python make_vercel_demo.py [output folder]        default: ..\\vercel_demo
Then deploy that folder:   cd ..\\vercel_demo   and   vercel deploy --prod
"""
import os, re, sys, json, shutil, sqlite3
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
import pipeline, weather, roads, assess, demo_ctx, purge_tomtom            # normal mode: these make the real lookups

OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "vercel_demo")
OUT = os.path.abspath(OUT)
# every module of the app, so a new one is never forgotten; not the tests and the tools that change or build things
CODE = sorted(f for f in os.listdir(HERE) if f.endswith(".py") and not re.match(r"test_|make_|purge_|seed_|serve\.", f))
PAGES = ["index.html", "data.html", "review.html", "analytics.html", "news_channels.html", "gazetteer.csv"]
REQUIREMENTS = "fastapi\nrequests\nfeedparser\nbeautifulsoup4\napscheduler\npython-dotenv\nrapidfuzz\ncertifi\n"
VERCEL_JSON = {
    "builds": [{"src": "app.py", "use": "@vercel/python",
                "config": {"maxLambdaSize": "50mb", "includeFiles": ["ui_dist/**", "certs/**", "*.html", "gazetteer.csv", "data/**", "demo.db", "DEMO_MODE"]}}],
    "routes": [{"src": "/(.*)", "dest": "app.py"}],
}


def drop_tomtom(dst):
    """TomTom's terms forbid publishing its data. It is removed from the copy only; your own database is not changed."""
    dst.row_factory = sqlite3.Row
    pipeline._clock(dst)
    f = purge_tomtom.find(dst)
    purge_tomtom.delete(dst, f, verify=False)
    for i in f["recheck"]:                                    # its check had TomTom in it, and checking again would cost AI quota
        dst.execute("UPDATE incidents SET verification='unverified', verify_reason='Not checked again for this snapshot.', verify_confidence=NULL WHERE id=?", (i,))
    for t in ("incident_days", "planned_events"):
        dst.execute(f"DELETE FROM {t} WHERE incident_id IS NOT NULL AND incident_id NOT IN (SELECT id FROM incidents)")
    dst.commit()
    f = purge_tomtom.find(dst)
    if f["raw_posts"] or f["incident_reports"] or f["mixed"] or f["checks"] or f["fields"] or f["notes"]:
        sys.exit("TomTom data is still in the copy, so no package was made.")


def snapshot(now):
    """A clean copy of the database: no AI cache, no message drafts, no opt-outs; one table for the saved lookups."""
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    src = sqlite3.connect(pipeline.DB, timeout=60)
    dst = sqlite3.connect(os.path.join(OUT, "demo.db"))
    src.backup(dst)
    src.close()
    drop_tomtom(dst)
    for t in ("llm_cache", "geo_cache", "interactions", "opt_outs"):
        try:
            dst.execute(f"DELETE FROM {t}")
        except sqlite3.OperationalError:
            pass
    dst.execute("CREATE TABLE IF NOT EXISTS demo_context(kind TEXT, key TEXT, value TEXT, PRIMARY KEY(kind, key))")
    dst.commit()
    return dst


def shown_points(dst, now):
    """Where the dashboard will show an incident: active in the last 3 hours at the snapshot moment, plus pinned."""
    since = (now - timedelta(hours=pipeline.ACTIVE_HOURS)).isoformat()
    rows = dst.execute("SELECT lat, lon FROM incidents WHERE lat IS NOT NULL AND (last_seen > ? OR pinned=1) AND COALESCE(review_status,'pending') != 'merged'", (since,)).fetchall()
    return sorted({(round(r[0], 4), round(r[1], 4)) for r in rows})


def save_lookups(dst, points):
    """Run each live lookup once, now, and keep the answer. Failures are stored as null so the page says 'not available'."""
    jobs = []
    first = {(round(r[0], 4), round(r[1], 4)): r[2] for r in dst.execute("SELECT lat, lon, first_seen FROM incidents WHERE lat IS NOT NULL ORDER BY last_seen")}
    for lat, lon in points:
        jobs += [("rain", demo_ctx.rain_key(lat, lon), lambda la=lat, lo=lon, at=first.get((lat, lon)): weather.rain(la, lo, at)),
                 ("road", demo_ctx.road_key(lat, lon, 150), lambda la=lat, lo=lon: roads.locate(la, lo)),
                 ("road", demo_ctx.road_key(lat, lon, 800), lambda la=lat, lo=lon: roads.locate(la, lo, 800))]
    seen, unique = set(), []
    for kind, key, fn in jobs:
        if (kind, key) not in seen:
            seen.add((kind, key)); unique.append((kind, key, fn))

    def run(job):
        kind, key, fn = job
        try:
            return kind, key, fn()
        except Exception:
            return kind, key, None

    with ThreadPoolExecutor(6) as ex:
        for kind, key, value in ex.map(run, unique):
            dst.execute("INSERT OR REPLACE INTO demo_context VALUES(?,?,?)", (kind, key, json.dumps(value)))
    dst.commit()
    return len(unique)


def package(now):
    for f in CODE + PAGES:
        shutil.copy(os.path.join(HERE, f), OUT)
    shutil.copytree(os.path.join(HERE, "ui_dist"), os.path.join(OUT, "ui_dist"))
    shutil.copytree(os.path.join(HERE, "certs"), os.path.join(OUT, "certs"))
    shutil.copytree(os.path.join(HERE, "data"), os.path.join(OUT, "data"))
    open(os.path.join(OUT, "DEMO_MODE"), "w").write(now.isoformat(timespec="seconds"))
    open(os.path.join(OUT, "requirements.txt"), "w").write(REQUIREMENTS)
    json.dump(VERCEL_JSON, open(os.path.join(OUT, "vercel.json"), "w"), indent=1)
    open(os.path.join(OUT, ".vercelignore"), "w").write(".env*\n*.db-wal\n*.db-shm\n__pycache__\n")      # .env* also covers the .env.local that 'vercel link' creates


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    dst = snapshot(now)
    pts = shown_points(dst, now)
    n = save_lookups(dst, pts)
    dst.execute("PRAGMA journal_mode=DELETE")                  # a read-only file cannot carry a WAL
    dst.commit()
    dst.execute("VACUUM")
    dst.close()
    package(now)
    print(f"snapshot taken {now.isoformat(timespec='seconds')}: {len(pts)} places, {n} saved lookups -> {OUT}")
