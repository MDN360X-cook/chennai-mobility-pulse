"""
Chennai Mobility Pulse - API + live map.
Run:  uvicorn app:app --port 8000      then open http://localhost:8000

Starts three things in one process:
  - collectors (fetch from Reddit, Telegram, news, ...) unless NO_COLLECTORS=1
  - pipeline worker (extract -> fuse -> verify)
  - API + live map with Server-Sent Events
"""
import os, re, json, time, asyncio, hashlib, hmac, collections, threading, logging, sqlite3
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import mimetypes
mimetypes.add_type("text/javascript", ".mjs")                # Windows may not know .mjs; browsers refuse module workers served as octet-stream
from pydantic import BaseModel
import sys
import pipeline, review, interact, commitments, weather, roads, assess, demo_ctx, livetraffic, taxonomy, transit
from fastapi.responses import JSONResponse, Response

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
if pipeline.DEMO:                                       # hosted read-only snapshot: every module sees the same frozen "now"
    demo_ctx.freeze_clock(sys.modules[__name__], assess, commitments, review, interact)
HERE = os.path.dirname(os.path.abspath(__file__))
app = FastAPI(title="Chennai Mobility Pulse")
_stop = threading.Event()

@app.middleware("http")
async def read_only_demo(request, call_next):
    """In the hosted snapshot nothing can be changed: every write is refused with a clear message."""
    if pipeline.DEMO and request.method not in ("GET", "HEAD", "OPTIONS"):
        return JSONResponse({"detail": "This is a read-only demo snapshot. Run the project locally to add or change anything."}, status_code=403)
    return await call_next(request)

ALLOW_SIMULATED = os.getenv("ALLOW_SIMULATED") == "1"      # demo only: lets the report form send a made-up agency advisory

@app.get("/api/mode")
def api_mode():
    return {"demo": pipeline.DEMO, "snapshot_at": demo_ctx.SNAPSHOT_AT, "allow_simulated": ALLOW_SIMULATED}

@app.on_event("startup")
def startup():
    if pipeline.DEMO:
        return                                          # no collectors, no analysis worker: a finished snapshot
    pipeline.db().close()                                   # make sure tables exist
    threading.Thread(target=pipeline.run_forever, args=(_stop,), daemon=True).start()
    if os.getenv("NO_COLLECTORS") != "1":
        import collectors
        app.state.sched = collectors.start_background()

@app.on_event("shutdown")
def shutdown():
    _stop.set()

def incident_rows(con, since_updated=None, ids=None):
    if ids is not None:                                       # an explicit list (the review queue)
        q, args = "SELECT * FROM incidents WHERE id IN (%s)" % ",".join("?" * len(ids)), list(ids)
    else:
        active_since = (datetime.now(timezone.utc) - timedelta(hours=pipeline.ACTIVE_HOURS)).isoformat()
        # a pinned incident, or a closure nobody has reported reopened, never ages off the map. Incidents made only of test reports are left out
        q, args = ("SELECT * FROM incidents WHERE (" + pipeline.OPEN_SQL + " OR pinned=1) AND (NOT EXISTS (SELECT 1 FROM incident_reports t "
                   "WHERE t.incident_id=incidents.id AND t.is_test=1) OR EXISTS (SELECT 1 FROM incident_reports t WHERE t.incident_id=incidents.id "
                   "AND COALESCE(t.is_test, 0)=0))"), [active_since]
        q += (" AND (NOT EXISTS (SELECT 1 FROM incident_reports t WHERE t.incident_id=incidents.id) OR EXISTS (SELECT 1 FROM incident_reports t "
              "WHERE t.incident_id=incidents.id AND t.source != 'tomtom'))")          # old TomTom records are never listed or counted
        if since_updated:
            q += " AND updated_at > ?"; args.append(since_updated)
    out = []
    for inc in con.execute(q + " ORDER BY severity DESC", args).fetchall():
        d = dict(inc)
        d["evidence"] = json.loads(d["evidence"] or "[]")
        d["flags"] = json.loads(d["flags"] or "{}")
        d["reports"] = [{**dict(r), "analysis": json.loads(r["analysis"] or "{}")} for r in con.execute(
            "SELECT source, text, url, posted_at, image_url, analysis, relation, similarity, is_test FROM incident_reports WHERE incident_id=? "
            "AND source != 'tomtom' ORDER BY posted_at DESC LIMIT 20", (inc["id"],))]
        d["related"] = [dict(r) for r in con.execute(
            "SELECT i.id, i.place, i.sub_category, CASE WHEN r.cause_id=i.id THEN 'cause' ELSE 'effect' END AS role FROM related r "
            "JOIN incidents i ON i.id = CASE WHEN r.cause_id=? THEN r.effect_id ELSE r.cause_id END WHERE ? IN (r.cause_id, r.effect_id)", (inc["id"], inc["id"]))]
        d["category_label"] = taxonomy.label(d["sub_category"] or d["category"])
        d["feed_only"] = not con.execute("SELECT 1 FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway')",
                                         (inc["id"],)).fetchone()
        d["claims"] = [{**dict(r), "supporting": json.loads(r["supporting"] or "[]"),
                        "contradicting": json.loads(r["contradicting"] or "[]")} for r in con.execute(
            "SELECT claim, claimed, status, confidence, note, supporting, contradicting FROM claim_checks "
            "WHERE incident_id=? ORDER BY rowid", (inc["id"],))]
        d["evidence_log"] = [dict(r) for r in con.execute(
            "SELECT at, n_reports, n_independent, verification, confidence FROM evidence_log "
            "WHERE incident_id=? ORDER BY rowid", (inc["id"],))]
        d["freshness"] = pipeline.freshness(inc["last_seen"])
        d["duration_min"] = max(0, int((pipeline.parse_time(inc["last_seen"]) -
                                        pipeline.parse_time(inc["first_seen"])).total_seconds() / 60))
        d["impact"] = pipeline.impact_of(d["flags"], inc["sub_category"] or inc["category"], d["claims"])
        d["trend"] = None if d["feed_only"] else pipeline.trend(con, inc["id"])
        d["recurrence"] = None if d["feed_only"] else pipeline.recurrence(con, inc)
        d["rank"] = pipeline.rank_score(d, d["impact"]["level"], d["freshness"]["score"])
        out.append(d)
    return out

UI_DIST = os.path.join(HERE, "ui_dist")                      # the React dashboard, built from pulse/ui (npm run build)


@app.get("/")
def index():
    new = os.path.join(UI_DIST, "index.html")
    return FileResponse(new if os.path.exists(new) else os.path.join(HERE, "index.html"))


@app.get("/classic")
def classic():
    """The original single-file map, kept as a fallback."""
    return FileResponse(os.path.join(HERE, "index.html"))


if os.path.isdir(os.path.join(UI_DIST, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(UI_DIST, "assets")), name="ui-assets")


@app.get("/data")
def data_page():
    return FileResponse(os.path.join(HERE, "data.html"))

# News-video headlines are stored as source 'news' (a publisher) but people want to see them under YouTube.
PLATFORM = "CASE WHEN source_id LIKE 'yt:%' THEN 'youtube' ELSE source END"
PLATFORM_R = "CASE WHEN r.source_id LIKE 'yt:%' THEN 'youtube' ELSE r.source END"

@app.get("/api/reports")
def api_reports(limit: int = 1000):
    """One row per report: what happened, where, and which platform it came from."""
    con = pipeline.db()
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT " + PLATFORM_R + " AS platform, r.posted_at, r.text, r.url, r.image_url, r.analysis, r.relation, r.similarity, r.is_test, "
            "i.id AS incident_id, i.category, i.main_category, i.sub_category, i.place, i.lat, i.lon, i.severity, i.severity_band, "
            "i.verification, i.verify_reason, i.authority, i.n_reports, i.n_sources, i.status, i.direction, i.cause, i.language "
            "FROM incident_reports r JOIN incidents i ON i.id = r.incident_id WHERE r.source != 'tomtom' "
            "ORDER BY r.posted_at DESC LIMIT ?", (limit,))]
        by_platform = [dict(r) for r in con.execute(
            "SELECT " + PLATFORM + " AS platform, count(*) AS collected, sum(processed) AS processed "
            "FROM raw_posts WHERE source != 'tomtom' GROUP BY platform ORDER BY collected DESC")]
        return {"reports": rows, "by_platform": by_platform}
    finally:
        con.close()

@app.get("/api/rejected")
def api_rejected(limit: int = 500):
    """Posts that were collected and read but never became an incident, with the reason."""
    con = pipeline.db()
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT " + PLATFORM + " AS platform, text, url, posted_at, fetched_at, "
            "COALESCE(reject_reason, 'Reason not recorded (processed before this feature)') AS reason "
            "FROM raw_posts WHERE processed=1 AND source NOT IN ('tomtom','railway') AND NOT EXISTS ("
            "SELECT 1 FROM incident_reports ir WHERE ir.source=raw_posts.source AND ir.source_id=raw_posts.source_id) "
            "ORDER BY fetched_at DESC LIMIT ?", (limit,))]
        return {"rejected": rows}
    finally:
        con.close()

# how each source is collected: (display name, kind, how, minutes between polls)
SOURCE_INFO = {
    "tomtom": ("TomTom Traffic", "Traffic Sensor", "Shown live on the maps when switched on. Never recorded", 0),
    "reddit": ("Reddit", "Social Discussion", "Reddit RSS + Arctic Shift archive", 5),
    "youtube": ("YouTube", "Social Discussion", "Comments on news-channel videos (Data API)", 10),
    "news": ("News (Google News + YouTube headlines)", "Press & Media", "RSS and news-channel video titles", 10),
    "telegram": ("Telegram", "Social Stream", "Public channel pages", 5),
    "mastodon": ("Mastodon", "Social Discussion", "Public hashtag timelines", 10),
    "bluesky": ("Bluesky", "Social Discussion", "AT Protocol search", 10),
    "railway": ("Indian Railways (via RailRadar)", "Rail Data Feed", "RailRadar API: cancelled, diverted, rescheduled and badly delayed trains (needs a key)", 480),
    "official": ("Official advisories", "Government Portal", "Notice pages of CMRL, MTC and Southern Railway (Chennai Division)", 30),
    "citizen": ("Typed reports", "Citizen App", "Typed into the dashboard's report box. They never confirm each other", 0),
    "demo": ("Simulated reports", "Citizen App", "Made-up reports and history for a demo (clearly marked)", 0),
}


@app.get("/api/sources")
def api_sources():
    """Per-source collection: how much came in, how much became incidents, and when the last NEW item arrived.
    "quiet" means nothing new lately (the source may simply have nothing), not that it is broken."""
    def run(c):
        now = datetime.now(timezone.utc)
        day = (now - timedelta(hours=24)).isoformat()
        rows = {r["platform"]: dict(r) for r in c.execute(
            "SELECT " + PLATFORM + " AS platform, count(*) AS collected, "
            "sum(CASE WHEN fetched_at > ? THEN 1 ELSE 0 END) AS last24h, sum(processed) AS processed, "
            "max(fetched_at) AS last_fetch FROM raw_posts WHERE source != 'tomtom' GROUP BY platform", (day,))}
        used = {r["platform"]: r["n"] for r in c.execute(
            "SELECT " + PLATFORM_R + " AS platform, count(*) AS n FROM incident_reports ir "
            "JOIN raw_posts r ON r.source=ir.source AND r.source_id=ir.source_id WHERE r.source != 'tomtom' GROUP BY platform")}
        out = []
        for key in dict.fromkeys(list(SOURCE_INFO) + list(rows)):
            name, kind, how, every = SOURCE_INFO.get(key, (key.title(), "Other", "", 0))
            if every and pipeline.DAILY:
                every = 1440
            r = rows.get(key)
            last = r["last_fetch"] if r else None
            age = (now - pipeline.parse_time(last)).total_seconds() / 60 if last else None
            if every == 0:
                status = "on demand"
            elif age is None:
                status = "none yet"
            elif age <= max(every * 3, 30):
                status = "active"
            else:
                status = "quiet"
            out.append({"id": key, "name": name, "kind": kind, "how": how, "every_min": every, "status": status,
                        "collected": r["collected"] if r else 0, "last24h": r["last24h"] or 0 if r else 0,
                        "in_incidents": used.get(key, 0), "last_new": last,
                        "simulated": key == "demo"})
        tot = c.execute("SELECT count(*) n, sum(processed=0) pending FROM raw_posts WHERE source != 'tomtom'").fetchone()
        return {"sources": out, "posts_total": tot["n"], "posts_pending": tot["pending"] or 0}
    return _with_db(run)


@app.get("/api/youtube")
def api_youtube(limit: int = 500):
    """Everything collected from YouTube (news-video headlines and comments), what became of each, and the videos tracked."""
    def run(c):
        rows = []
        for r in c.execute(
                "SELECT r.source, r.source_id, r.text, r.url, r.posted_at, r.fetched_at, r.processed, r.reject_reason, "
                "ir.incident_id, i.category, i.place, i.verification, i.severity_band, i.review_status "
                "FROM raw_posts r LEFT JOIN incident_reports ir ON ir.source=r.source AND ir.source_id=r.source_id "
                "LEFT JOIN incidents i ON i.id=ir.incident_id "
                "WHERE r.source='youtube' OR r.source_id LIKE 'yt:%' ORDER BY r.fetched_at DESC LIMIT ?", (limit,)):
            d = dict(r)
            m = re.match(r'\[Comment on video "(.*?)"\] (.*)', d["text"], re.S)
            d["kind"] = "headline" if d["source_id"].startswith("yt:") else "comment"
            d["video"], d["text"] = (m.group(1), m.group(2)) if m else (None, d["text"])
            if d["incident_id"] and d["verification"] != "rejected" and d["review_status"] != "merged":
                d["state"] = "on_map"
            elif d["processed"]:
                d["state"] = "rejected"
                d["reason"] = d["reject_reason"] or "Reason not recorded"
            else:
                d["state"] = "waiting"
            rows.append(d)
        videos = []
        import collectors
        for cursor, kind in (("yt_news", "news channel"),) + ((("yt_search", "keyword search"),) if collectors.YT_SEARCH else ()):
            try:
                row = c.execute("SELECT value FROM cursors WHERE source=?", (cursor,)).fetchone()
            except sqlite3.OperationalError:                      # the collectors have not created the table yet
                row = None
            videos += [{"id": k, "title": v, "kind": kind, "url": f"https://www.youtube.com/watch?v={k}"}
                       for k, v in json.loads(row[0] if row else "{}").items()]
        return {"items": rows, "videos": videos}
    return _with_db(run)

@app.get("/news-channels")
def news_channels_page():
    return FileResponse(os.path.join(HERE, "news_channels.html"))

@app.get("/api/news-channels")
def api_news_channels(limit: int = 500):
    """Headlines collected through the YouTube API from the TV news channels, per channel, and what became of each."""
    import collectors                                         # the channel list lives with the collector
    names = list(collectors.NEWS_CHANNELS)
    def run(c):
        items = []
        for r in c.execute(
                "SELECT r.text, r.url, r.posted_at, r.fetched_at, r.processed, r.reject_reason, ir.incident_id, "
                "i.category, i.place, i.verification, i.review_status "
                "FROM raw_posts r LEFT JOIN incident_reports ir ON ir.source=r.source AND ir.source_id=r.source_id "
                "LEFT JOIN incidents i ON i.id=ir.incident_id WHERE r.source_id LIKE 'yt:%' ORDER BY r.fetched_at DESC LIMIT ?", (limit,)):
            d = dict(r)
            m = re.match(r"(.*) \((.*)\)$", d["text"], re.S)           # stored as "title (Channel)"
            d["title"], d["channel"] = (m.group(1), m.group(2)) if m else (d["text"], "Other")
            if d["incident_id"] and d["verification"] != "rejected" and d["review_status"] != "merged":
                d["state"] = "on_map"
            elif d["processed"]:
                d["state"], d["reason"] = "rejected", d["reject_reason"] or "Reason not recorded"
            else:
                d["state"] = "waiting"
            del d["text"]
            items.append(d)
        channels = []
        for n in names + sorted({i["channel"] for i in items} - set(names)):
            mine = [i for i in items if i["channel"] == n]
            channels.append({"name": n, "videos": len(mine), "on_map": sum(i["state"] == "on_map" for i in mine),
                             "rejected": sum(i["state"] == "rejected" for i in mine),
                             "last": max((i["fetched_at"] for i in mine), default=None)})
        return {"key_set": bool(os.getenv("YT_API_KEY")), "channels": channels, "items": items}
    return _with_db(run)

@app.get("/review")
def review_page():
    return FileResponse(os.path.join(HERE, "review.html"))

class ReviewAction(BaseModel):
    actor: str
    action: str
    reason: str = ""
    category: str | None = None
    place: str | None = None
    merge_into: int | None = None
    key: str = ""

@app.get("/api/review/queue")
def api_review_queue(hours: int = 24):
    """Incidents a person should look at, most important first, each with the reason it is here."""
    def run(c):
        ids = review.queue_ids(c, min(max(hours, 1), 168))
        rows = incident_rows(c, ids=ids) if ids else []
        for d in rows:
            d["why"] = review.why(d)
        rows.sort(key=lambda d: -d["rank"])
        since = pipeline._since(hours=min(max(hours, 1), 168))
        res_ids = [r["id"] for r in c.execute(
            "SELECT id FROM incidents WHERE last_seen > ? AND status='resolved' AND verification != 'rejected' "
            "AND COALESCE(review_status, 'pending') != 'merged' " + pipeline.PEOPLE, (since,))]
        resolved = incident_rows(c, ids=res_ids) if res_ids else []
        return {"queue": rows, "resolved": resolved, "categories": [{"id": s, "label": taxonomy.label(s)} for s in taxonomy.SUBS],
                "places": sorted(x["name"] for x in pipeline.GAZ.places), "key_required": bool(os.getenv("REVIEW_KEY"))}
    return _with_db(run)

@app.post("/api/review/{inc_id}/action")
def api_review_action(inc_id: int, a: ReviewAction):
    expected = os.getenv("REVIEW_KEY")                        # optional shared key; real accounts are future work
    if expected and a.key != expected:
        raise HTTPException(403, "Wrong or missing review key.")
    con = pipeline.db()
    try:
        return review.act(con, inc_id, a.action, a.actor, a.reason, a.category, a.place, a.merge_into)
    except review.ReviewError as e:
        raise HTTPException(400, str(e))
    finally:
        con.close()

def _check_key(key):
    expected = os.getenv("REVIEW_KEY")
    if expected and key != expected:
        raise HTTPException(403, "Wrong or missing review key.")

class DraftReq(BaseModel):
    incident_id: int
    kind: str
    actor: str
    key: str = ""

class MsgAction(BaseModel):
    actor: str
    text: str | None = None
    reason: str = ""
    key: str = ""

@app.post("/api/interactions/draft")
def api_draft(r: DraftReq):
    """Draft messages to the incident's individual reporters. Nothing is sent; a person must approve each one."""
    _check_key(r.key)
    con = pipeline.db()
    try:
        return {"drafts": interact.draft_for_incident(con, r.incident_id, r.kind, r.actor)}
    except interact.InteractionError as e:
        raise HTTPException(400, str(e))
    finally:
        con.close()

@app.get("/api/interactions")
def api_interactions(status: str = "", limit: int = 100):
    return _with_db(lambda c: {"messages": interact.listing(c, status or None, min(max(limit, 1), 500)),
                               "sender": interact.SENDER, "delivery": interact.DELIVERY})

def _msg(fn, inter_id, body):
    _check_key(body.key)
    con = pipeline.db()
    try:
        return fn(con, inter_id)
    except interact.InteractionError as e:
        raise HTTPException(400, str(e))
    finally:
        con.close()

@app.post("/api/interactions/{inter_id}/approve")
def api_approve(inter_id: int, a: MsgAction):
    return _msg(lambda c, i: interact.approve(c, i, a.actor, a.text), inter_id, a)

@app.post("/api/interactions/{inter_id}/reject")
def api_msg_reject(inter_id: int, a: MsgAction):
    return _msg(lambda c, i: interact.reject(c, i, a.actor, a.reason), inter_id, a)

@app.post("/api/interactions/opt-out")
def api_opt_out(author_ref: str):
    """Simulates the reporter replying STOP."""
    return _with_db(lambda c: interact.opt_out(c, author_ref))

@app.get("/api/review/log")
def api_review_log(incident_id: int | None = None, limit: int = 50):
    return _with_db(lambda c: {"actions": review.history(c, incident_id, min(max(limit, 1), 500))})

@app.get("/analytics")
def analytics_page():
    return FileResponse(os.path.join(HERE, "analytics.html"))

def _with_db(fn):
    con = pipeline.db()
    try:
        return fn(con)
    finally:
        con.close()

# collector function -> the name a reader knows it by
JOB_NAMES = {"poll_rss": "News (Google News, The Hindu, Dinamani)", "find_yt_news_videos": "YouTube news channels", "poll_yt_comments": "YouTube comments",
             "poll_official": "CMRL and MTC notices", "poll_southern_railway": "Southern Railway notices", "poll_railways": "RailRadar", "poll_reddit": "Reddit",
             "poll_arctic": "Reddit archive", "poll_tg_web": "Telegram", "poll_mastodon": "Mastodon", "poll_bluesky": "Bluesky"}

def sources_read(con):
    """How each source's latest fetch went: [{name, state, at}]. Empty when no fetch has recorded it yet, which is not the same as failed."""
    try:
        r = con.execute("SELECT value FROM cursors WHERE source='source_results'").fetchone()
    except sqlite3.OperationalError:
        return []
    got = json.loads(r[0]) if r else {}
    return [{"name": n, **got[k]} for k, n in JOB_NAMES.items() if k in got and got[k]["state"] != "skipped"]

@app.get("/api/transit")
def api_transit():
    """The metro and suburban lines with their stations and shapes (OpenStreetMap), for the map highlight and the report form."""
    return {"source": transit.DATA["source"], "lines": [{k: l[k] for k in ("id", "main", "name", "stations", "branch", "shape")} for l in transit.DATA["lines"]],
            "places": sorted({x["name"] for x in pipeline.GAZ.places})}

@app.get("/api/taxonomy")
def api_taxonomy():
    """The 4 main categories and 33 subcategories with labels, severity, authority and icons."""
    return taxonomy.public()

def _subs(text):
    """'waterlogging,metro_delay' -> the list to keep, or None for no filter."""
    return [s for s in text.split(",") if s] or None

@app.get("/api/analytics/localities")
def api_localities(days: int = 30, feed: int = 0, subs: str = ""):
    return _with_db(lambda c: {"localities": pipeline.locality_stats(c, min(max(days, 1), 365), bool(feed), _subs(subs))})

@app.get("/api/analytics/trends")
def api_trend_series(days: int = 14, feed: int = 0, subs: str = ""):
    def run(c):
        out = pipeline.trends_over_time(c, min(max(days, 2), 90), bool(feed), _subs(subs))
        out["demo_data"] = bool(c.execute("SELECT 1 FROM incidents WHERE summary LIKE '[DEMO]%'").fetchone())
        return out
    return _with_db(run)

@app.get("/api/map/heatmap")
def api_heatmap(days: int = 7, category: str = "", feed: int = 0):
    return _with_db(lambda c: {"points": pipeline.heat_points(c, min(max(days, 1), 90), category or None, bool(feed))})

@app.get("/api/map/points")
def api_map_points(hours: int = 168, feed: int = 0):
    """Incident points for the 3D density map: where, how severe (peak), how many reports, over the last `hours`."""
    def run(c):
        hours_ = min(max(hours, 1), 2160)
        rows = c.execute(
            "SELECT id, place, category, sub_category, lat, lon, n_reports, COALESCE(peak_severity, severity) AS severity, first_seen "
            "FROM incidents WHERE lat IS NOT NULL AND first_seen > ? AND verification != 'rejected' "
            "AND COALESCE(review_status, 'pending') != 'merged' " + ("" if feed else pipeline.PEOPLE),
            (pipeline._since(hours=hours_),)).fetchall()
        return {"hours": hours_, "feed": bool(feed), "points": [dict(r) for r in rows]}
    return _with_db(run)

@app.get("/api/map/clusters")
def api_clusters(hours: int = 6, radius: int = 1500, feed: int = 0, subs: str = ""):
    return _with_db(lambda c: {"clusters": pipeline.clusters(c, min(max(hours, 1), 72), min(max(radius, 200), 5000), bool(feed), _subs(subs))})

@app.get("/api/trends")
def api_trends():
    """Emerging bursts, recurring problems and recent status changes (resolution tracking)."""
    con = pipeline.db()
    try:
        since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        recurring = [dict(r) for r in con.execute(
            "SELECT place, category, COALESCE(sub_category, category) AS sub_category, count(DISTINCT substr(first_seen, 1, 10)) AS days, count(*) AS incidents "
            "FROM incidents WHERE first_seen > ? AND EXISTS (SELECT 1 FROM incident_reports r "
            "WHERE r.incident_id=incidents.id AND r.source NOT IN ('tomtom','railway')) "
            "GROUP BY place, COALESCE(sub_category, category) HAVING days >= 2 ORDER BY days DESC, incidents DESC LIMIT 20", (since,))]
        changes = [dict(r) for r in con.execute(
            "SELECT l.at, l.incident_id, i.place, i.category, i.sub_category, l.old_status, l.new_status, l.note "
            "FROM status_log l JOIN incidents i ON i.id=l.incident_id WHERE EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id "
            "AND r.source != 'tomtom') ORDER BY l.rowid DESC LIMIT 20")]
        return {"emerging": pipeline.emerging(con), "recurring": recurring, "status_changes": changes}
    finally:
        con.close()

@app.get("/api/evidence")
def api_evidence():
    """Raw posts vs independent evidence: the numbers behind 'N posts are not N confirmations'."""
    con = pipeline.db()
    try:
        tot = dict(con.execute(
            "SELECT count(*) AS reports, sum(relation='original') AS independent, sum(relation='copy') AS copies, "
            "sum(relation='update') AS updates FROM incident_reports WHERE source NOT IN ('tomtom','railway')").fetchone())
        tot["independent"] = tot["independent"] or 0
        tot["evidence_to_report_ratio"] = round(tot["independent"] / tot["reports"], 2) if tot["reports"] else None
        cl = con.execute("SELECT count(*) AS n, sum(status='supported') AS ok, sum(status='contradicted') AS bad "
                         "FROM claim_checks").fetchone()
        tot["claims_checked"] = cl["n"]
        tot["claim_agreement_rate"] = round((cl["ok"] or 0) / cl["n"], 2) if cl["n"] else None
        tot["claims_by_type"] = [dict(r) for r in con.execute(
            "SELECT claim, count(*) AS checked, sum(status='supported') AS supported, "
            "sum(status='contradicted') AS contradicted FROM claim_checks GROUP BY claim")]
        per = [dict(r) for r in con.execute(
            "SELECT id, place, category, verification, verify_confidence, n_reports, n_sources, n_independent, "
            "round(1.0 * n_independent / n_reports, 2) AS ratio FROM incidents WHERE n_reports >= 2 "
            "ORDER BY n_reports DESC LIMIT 100")]
        return {"social_totals": tot, "incidents": per}
    finally:
        con.close()

class CommitmentIn(BaseModel):
    title: str
    place: str
    deadline: str | None = None
    department: str | None = None
    actor: str = ""
    key: str = ""

@app.get("/api/commitments")
def api_commitments():
    return _with_db(lambda c: {"commitments": commitments.listing(c)})

@app.post("/api/commitments")
def api_commitment_add(b: CommitmentIn):
    _check_key(b.key)
    con = pipeline.db()
    try:
        commitments.init(con)
        commitments.add(con, b.title, b.place, b.deadline, b.department, b.actor)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        con.close()

@app.get("/api/incidents/{inc_id}/rain")
def api_rain(inc_id: int):
    """Modelled rainfall at an incident's location in the 6 hours before its first report, with the hours covered and a link to the reading."""
    con = pipeline.db()
    try:
        r = con.execute("SELECT lat, lon, first_seen FROM incidents WHERE id=?", (inc_id,)).fetchone()
    finally:
        con.close()
    if not r or r["lat"] is None:
        raise HTTPException(404, "This incident has no exact place" if r else "No such incident")
    try:
        return weather.rain(r["lat"], r["lon"], r["first_seen"])
    except Exception:
        raise HTTPException(503, "Weather service unavailable")

class PinReq(BaseModel):
    pinned: bool = True
    key: str = ""

@app.post("/api/incidents/{inc_id}/pin")
def api_pin(inc_id: int, b: PinReq):
    """Pin an incident so it stays on the map with a permanent label (for the jury and reviewers)."""
    _check_key(b.key)
    con = pipeline.db()
    try:
        if not con.execute("SELECT 1 FROM incidents WHERE id=?", (inc_id,)).fetchone():
            raise HTTPException(404, "No such incident")
        con.execute("UPDATE incidents SET pinned=?, updated_at=? WHERE id=?", (int(b.pinned), pipeline.now_iso(), inc_id))
        con.commit()
        return {"ok": True}
    finally:
        con.close()

def _pin_card(inc):
    """Everything a reviewer needs to read one pinned incident without clicking: sources, rain, road, assessment."""
    con = pipeline.db()
    try:
        d = dict(inc)
        d["flags"] = json.loads(d["flags"] or "{}")
        sources, seen, reports = [], set(), []
        for r in con.execute("SELECT source, source_id, text, url, posted_at, relation FROM incident_reports WHERE incident_id=? "
                             "AND source != 'tomtom' ORDER BY posted_at DESC", (d["id"],)):
            title, outlet = commitments._clean(r["text"])
            if r["source_id"].startswith("yt:"):
                m = re.match(r"(.*) \((.*)\)$", r["text"], re.S)
                kind, name, title = "YouTube", (m.group(2) if m else "News channel"), (m.group(1) if m else title)
            elif r["source"] == "youtube":
                m = re.match(r'\[Comment on video "(.*?)"\] (.*)', r["text"], re.S)
                kind, name, title = "YouTube comment", "viewer comment", (m.group(2) if m else title)
            elif r["source"] == "railway":
                kind, name = "Indian Railways", "via RailRadar"
            elif r["source"] == "news":
                kind, name = "News", outlet or "news"
            else:
                kind, name = {"reddit": ("Reddit", "public post"), "mastodon": ("Mastodon", "public post"),
                              "citizen": ("Typed report", "typed into the dashboard"), "demo": ("Simulated report", "made up for a demo")}.get(r["source"], (r["source"], "report"))
            reports.append({"kind": kind, "name": name, "title": title[:200], "time": r["posted_at"], "relation": r["relation"],
                            "demo": r["source"] == "demo" or (r["text"] or "").startswith("[SIMULATED"),
                            "url": r["url"] if (r["url"] or "").startswith("http") else None})
            if (kind, name, title[:40]) in seen:
                continue
            seen.add((kind, name, title[:40]))
            sources.append({"kind": kind, "name": name, "title": title[:160], "url": r["url"] if (r["url"] or "").startswith("http") else None})
        def safe(fn):
            try:
                return fn()
            except Exception:
                return None
        claims = []
        for r in con.execute("SELECT claim, claimed, status, confidence, note, supporting, contradicting FROM claim_checks "
                             "WHERE incident_id=? ORDER BY rowid", (d["id"],)):
            claims.append({"claim": r["claim"], "claimed": r["claimed"], "status": r["status"], "confidence": r["confidence"], "note": r["note"],
                           "supporting": json.loads(r["supporting"] or "[]"), "contradicting": json.loads(r["contradicting"] or "[]")})
        outside = json.loads(d["evidence"] or "[]")
        ctx = safe(lambda: assess.context_for(con, d)) or {}
        supported = sum(c["status"] == "supported" for c in claims)
        kinds = {x["kind"] for x in reports if x["kind"] != "Demonstration report"} | {x["source"] for x in outside}
        return {"id": d["id"], "category": d["category"], "sub_category": d["sub_category"], "place": d["place"], "lat": d["lat"], "lon": d["lon"],
                "severity": d["severity"], "band": d["severity_band"], "verification": d["verification"], "reports": d["n_reports"],
                "confidence": d["verify_confidence"], "summary": d["summary"], "sources": sources[:5], "n_sources": len(sources),
                "claims": claims, "outside": outside[:6], "all_reports": reports[:12],
                "timeline": {"first_seen": d["first_seen"], "last_seen": d["last_seen"], "status": d["status"], "status_note": d["status_note"],
                             "cause": d["cause"], "verified_at": d["verified_at"]},
                # how much real, different-kind evidence stands behind it; used to star the best one
                "strength": 10 * supported + 4 * len(kinds) + (5 if d["status"] == "ongoing" else 0)
                            - (15 if any(x["demo"] for x in reports) else 0),                # demonstration posts do not count towards "best"
                "rain": safe(lambda: weather.rain(d["lat"], d["lon"], d["first_seen"])) if d["lat"] is not None else None,
                "road": safe(lambda: roads.for_incident(d["lat"], d["lon"], d["place"])) if d["lat"] is not None else None,
                "assessment": safe(lambda: assess.assess(d, ctx)) if ctx else None}
    finally:
        con.close()

@app.get("/api/pins")
def api_pins():
    from concurrent.futures import ThreadPoolExecutor
    con = pipeline.db()
    try:
        rows = con.execute("SELECT * FROM incidents WHERE pinned=1 AND COALESCE(review_status,'pending') != 'merged' ORDER BY id").fetchall()
    finally:
        con.close()
    with ThreadPoolExecutor(4) as ex:                          # each card makes a few cached outside calls
        cards = list(ex.map(_pin_card, rows))
    best = max(cards, key=lambda c: c["strength"], default=None)
    for i, c in enumerate(cards, 1):
        c["n"] = i
        c["best"] = c is best and len(cards) > 1
    return {"pins": cards}

@app.get("/api/incidents/{inc_id}/assessment")
def api_assessment(inc_id: int):
    """Category-specific severity assessment from reports plus live outside data. Beside, not instead of, the stored severity."""
    con = pipeline.db()
    try:
        r = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
        if not r:
            raise HTTPException(404, "No such incident")
        inc = dict(r)
        inc["flags"] = json.loads(inc["flags"] or "{}")
        return {**assess.assess(inc, assess.context_for(con, inc)), "stored_severity": inc["severity"], "stored_band": inc["severity_band"]}
    finally:
        con.close()

def _live(fn, *a):
    try:
        body, cache = fn(*a)
    except livetraffic.Unavailable as e:
        return JSONResponse({"detail": str(e)}, status_code=e.status, headers={"Cache-Control": "no-store"})
    return Response(body, media_type="application/json", headers={"Cache-Control": cache})

@app.get("/api/live/traffic")
def api_live_traffic():
    """TomTom's incidents right now, passed straight through. No copy is kept."""
    return _live(livetraffic.traffic)

@app.get("/api/live/attribution")
def api_live_attribution():
    return _live(livetraffic.caption)

@app.get("/api/incidents/{inc_id}/live")
def api_live_spot(inc_id: int):
    """TomTom's speed at an incident's position right now, for "Right now at this spot". Shown, never stored or used in a verdict."""
    con = pipeline.db()
    try:
        r = con.execute("SELECT lat, lon FROM incidents WHERE id=?", (inc_id,)).fetchone()
    finally:
        con.close()
    if not r or r["lat"] is None:
        raise HTTPException(404, "No such incident")
    return _live(livetraffic.spot, r["lat"], r["lon"])

@app.get("/api/incidents/{inc_id}/location")
def api_location(inc_id: int):
    """Ward, zone and (when the coordinates are exact) nearest road, from the GCC road GIS layer."""
    con = pipeline.db()
    try:
        r = con.execute("SELECT lat, lon, place FROM incidents WHERE id=?", (inc_id,)).fetchone()
    finally:
        con.close()
    if not r or r["lat"] is None:
        raise HTTPException(404, "This incident has no exact place" if r else "No such incident")
    try:
        return roads.for_incident(r["lat"], r["lon"], r["place"]) or {}
    except Exception:
        raise HTTPException(503, "Road service unavailable")

@app.get("/incidents")
def incidents():
    con = pipeline.db()
    try:
        rows = incident_rows(con)
        stats = con.execute("SELECT count(*) n, sum(processed=0) pending FROM raw_posts WHERE source != 'tomtom'").fetchone()
        done = pipeline.last_success(con)
        return {"incidents": rows, "posts_total": stats["n"], "posts_pending": stats["pending"] or 0,
                "sources_read": sources_read(con),
                "last_fetch": datetime.fromtimestamp(done, timezone.utc).isoformat(timespec="seconds") if done else None}
    finally:
        con.close()

@app.get("/events")
async def events():
    if pipeline.DEMO:
        return Response(status_code=204)                # 204 tells the browser to stop reconnecting: a snapshot has no live updates
    async def stream():
        last = pipeline.now_iso()
        while True:
            con = pipeline.db()
            try:
                rows = incident_rows(con, last)
            finally:
                con.close()
            if rows:
                last = max(r["updated_at"] for r in rows)
                yield f"data: {json.dumps(rows)}\n\n"
            else:
                yield ": keep-alive\n\n"
            await asyncio.sleep(2)
    return StreamingResponse(stream(), media_type="text/event-stream")

class Report(BaseModel):
    text: str
    simulated: bool = False                             # a "source" sent by the caller is ignored: nobody can post as an agency

class Problem(BaseModel):
    """The "Report a problem" form: the person picks the category, so no AI reads it."""
    sub_category: str
    route_no: str = ""
    line_id: str = ""
    stop: str = ""
    minutes: int | None = None
    note: str = ""

REPORT_MAX, REPORT_LIMIT, REPORT_WINDOW = 1000, 5, 600
_salt, _recent, _recent_lock = os.urandom(32), collections.defaultdict(collections.deque), threading.Lock()

def _sender(request):
    """A code for the sender that cannot be turned back into an address: the key exists only in memory and changes at every start."""
    return hmac.new(_salt, (request.client.host if request.client else "").encode(), hashlib.sha256).hexdigest()[:16]

def _allow_report(who, now=None):
    now = now or time.time()
    with _recent_lock:
        for k in [k for k, q in _recent.items() if not q or now - q[-1] > REPORT_WINDOW]:
            del _recent[k]
        q = _recent[who]
        while q and now - q[0] > REPORT_WINDOW:
            q.popleft()
        if len(q) >= REPORT_LIMIT:
            return False
        q.append(now)
        return True

@app.post("/report")
def report(r: Report, request: Request):
    """A typed report. It goes through the same pipeline as every other post, always as a citizen's word."""
    text = r.text.strip()
    if not text:
        raise HTTPException(400, "Write what happened first.")
    if len(text) > REPORT_MAX:
        raise HTTPException(400, f"Keep the report under {REPORT_MAX} characters.")
    if r.simulated and not ALLOW_SIMULATED:
        raise HTTPException(403, "Simulated agency reports are switched off.")
    who = _sender(request)
    if not _allow_report(who):
        raise HTTPException(429, "You have sent 5 reports in 10 minutes. Please wait a little.")
    if r.simulated:
        text = "[SIMULATED agency advisory] " + text
    con = pipeline.db()
    sid = hashlib.sha256(f"{text}{time.time_ns()}{who}".encode()).hexdigest()[:16]
    con.execute("INSERT INTO raw_posts(source, source_id, text, author_hash, posted_at, url, fetched_at) "
                "VALUES(?,?,?,?,?,?,?)", ("demo" if r.simulated else "citizen", sid, text, who, pipeline.now_iso(), "", pipeline.now_iso()))
    con.commit(); con.close()
    return {"queued": sid}

def _problem_place(con, b, main):
    """-> where the form says the problem is, in the shape transit.locate() gives. Raises a 400 with plain words when it says too little."""
    stop, out = b.stop.strip()[:60], dict(scope="point", line_id=None, route_no=None, from_stop=None, to_stop=None, place=None, lat=None, lon=None, radius_m=0)
    if main in ("metro", "suburban"):
        line = transit.LINES.get(b.line_id)
        if not line or line["main"] != main:
            raise HTTPException(400, "Choose the line.")
        out.update(line_id=line["id"], scope="line", place=line["name"].split(" (")[0])
        if stop:
            s = next((s for s in line["stations"] + line["branch"] if s["en"].lower() == stop.lower()), None)
            if not s:
                raise HTTPException(400, "Choose a station from the list.")
            out.update(scope="point", from_stop=transit._short(s), place=transit._short(s), lat=s["lat"], lon=s["lon"], radius_m=600)
        return out
    if main == "mtc_bus" and b.route_no.strip():
        out["route_no"] = re.sub(r"[\s-]", "", b.route_no).upper()
        if not re.fullmatch(r"[A-Z]{0,2}\d{1,3}[A-Z]{0,2}", out["route_no"]):
            raise HTTPException(400, "Write the route number as on the bus, for example 21G.")
    if not stop and not out["route_no"]:
        raise HTTPException(400, "Write the bus route or the stop." if main == "mtc_bus" else "Write the place.")
    if stop:
        g = pipeline.GAZ.match(stop)
        hit = None if g else pipeline.nominatim(con, stop)
        con.commit()
        if g or hit:
            return {**out, "from_stop": stop, "place": g["name"] if g else stop, "lat": g["lat"] if g else hit[0], "lon": g["lon"] if g else hit[1], "radius_m": g["radius_m"] if g else 800}
        if not out["route_no"]:
            raise HTTPException(400, "We could not find that place in Chennai. Try a nearby area name.")
    return {**out, "scope": "route", "from_stop": stop or None, "place": f"Route {out['route_no']}"}      # stop not known to us: no pin

@app.post("/api/problem")
def report_problem(b: Problem, request: Request):
    """Store a problem filed through the form, with the category the person chose. It is a typed report: same limits, never official,
    and it stays unverified until another source says the same."""
    sub = taxonomy.SUBS.get(b.sub_category)
    if not sub:
        raise HTTPException(400, "Choose what the problem is.")
    note = b.note.strip()
    if len(note) > 300:
        raise HTTPException(400, "Keep the note under 300 characters.")
    if b.minutes is not None and not 0 <= b.minutes <= 600:
        raise HTTPException(400, "Minutes waited must be between 0 and 600.")
    con = pipeline.db()
    try:
        spot = _problem_place(con, b, sub["main"])
        who = _sender(request)
        if not _allow_report(who):
            raise HTTPException(429, "You have sent 5 reports in 10 minutes. Please wait a little.")
        what = ", ".join(x for x in (taxonomy.label(sub["id"]), f"route {spot['route_no']}" if spot["route_no"] else "",
                                     spot["from_stop"] or (spot["place"] if spot["scope"] != "route" else ""),
                                     f"waited {b.minutes} minutes" if b.minutes else "") if x)
        text, now = what + (f". {note}" if note else ""), pipeline.now_iso()
        post = {"source": "citizen", "source_id": hashlib.sha256(f"{text}{time.time_ns()}{who}".encode()).hexdigest()[:16], "text": text, "author_hash": who,
                "posted_at": now, "url": "", "image_url": None}
        con.execute("INSERT INTO raw_posts(source, source_id, text, author_hash, posted_at, url, fetched_at, processed) VALUES('citizen',?,?,?,?,'',?,1)",
                    (post["source_id"], text, who, now, now))
        ext = {"sub_category": sub["id"], "category": sub["old"], "relevance": 1.0, "status": "ongoing", "language": pipeline.detect_language(note or text), "summary": what[:120],
               "claims": {"issue": sub["label"], "location": spot["place"], "service_impact": f"waited {b.minutes} minutes" if b.minutes else None}, "evidence": {}}
        inc_id, _ = pipeline.fuse(con, post, ext, spot["place"], spot["lat"], spot["lon"], spot["radius_m"], spot)
        con.execute("UPDATE incidents SET verified_at=NULL WHERE id=? AND verification != 'agency_confirmed'", (inc_id,))      # the worker checks it against other sources
        con.commit()
        return {"incident_id": inc_id, "place": spot["place"], "label": taxonomy.label(sub["id"])}
    finally:
        con.close()
