"""
Build a read-only demo package for Vercel from the current database.

Vercel runs short-lived functions, so it cannot run the collectors, the analysis worker or a writable database. What it can host is
a finished snapshot: this script copies the database (without logs or message drafts), saves the rain and ward/road
lookups for every incident the dashboard will show, and writes a package folder that the app recognises as demo mode.

    python make_vercel_demo.py [output folder]        default: ..\\vercel_demo
Then deploy that folder:   cd ..\\vercel_demo   and   vercel deploy --prod
"""
import os, sys, json, shutil, sqlite3
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
import pipeline, weather, roads, assess, demo_ctx            # normal mode: these make the real lookups

OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "vercel_demo")
OUT = os.path.abspath(OUT)
CODE = ["app.py", "pipeline.py", "collectors.py", "review.py", "interact.py", "assess.py", "commitments.py", "weather.py", "roads.py", "demo_ctx.py", "dates.py", "livetraffic.py", "retention.py"]
PAGES = ["index.html", "data.html", "review.html", "analytics.html", "news_channels.html", "gazetteer.csv"]
REQUIREMENTS = "fastapi\nrequests\nfeedparser\nbeautifulsoup4\napscheduler\npython-dotenv\nrapidfuzz\ncertifi\n"
VERCEL_JSON = {
    "builds": [{"src": "app.py", "use": "@vercel/python",
                "config": {"maxLambdaSize": "50mb", "includeFiles": ["ui_dist/**", "certs/**", "*.html", "gazetteer.csv", "demo.db", "DEMO_MODE"]}}],
    "routes": [{"src": "/(.*)", "dest": "app.py"}],
}


def snapshot(now):
    """A clean copy of the database: no AI cache, no message drafts, no opt-outs; one table for the saved lookups."""
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    src = sqlite3.connect(pipeline.DB, timeout=60)
    dst = sqlite3.connect(os.path.join(OUT, "demo.db"))
    if src.execute("SELECT 1 FROM raw_posts WHERE source='tomtom' UNION SELECT 1 FROM incident_reports WHERE source='tomtom'").fetchone():
        sys.exit("The database still holds TomTom data, which must not be published. Run purge_tomtom.py first.")
    src.backup(dst)
    src.close()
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
    rows = dst.execute("SELECT lat, lon FROM incidents WHERE (last_seen > ? OR pinned=1) AND COALESCE(review_status,'pending') != 'merged'", (since,)).fetchall()
    return sorted({(round(r[0], 4), round(r[1], 4)) for r in rows})


def save_lookups(dst, points):
    """Run each live lookup once, now, and keep the answer. Failures are stored as null so the page says 'not available'."""
    jobs = []
    first = {(round(r[0], 4), round(r[1], 4)): r[2] for r in dst.execute("SELECT lat, lon, first_seen FROM incidents ORDER BY last_seen")}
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
