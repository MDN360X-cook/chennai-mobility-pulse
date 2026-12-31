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
from fastapi.middleware.cors import CORSMiddleware
import mimetypes
mimetypes.add_type("text/javascript", ".mjs")                # Windows may not know .mjs; browsers refuse module workers served as octet-stream
from pydantic import BaseModel
import sys
import action, severity, split, kept, same, trust, people, places, categories, details, publishers, repeated, cma, pipeline, review, interact, commitments, weather, roads, assess, demo_ctx, livetraffic, taxonomy, transit, days, notices, planned, settings, dates, busspeed
from fastapi.responses import JSONResponse, Response

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
if pipeline.DEMO:                                       # hosted read-only snapshot: every module sees the same frozen "now"
    demo_ctx.freeze_clock(sys.modules[__name__], assess, commitments, review, interact, days, dates)
HERE = os.path.dirname(os.path.abspath(__file__))
app = FastAPI(title="Chennai Mobility Pulse")
_stop = threading.Event()

@app.middleware("http")
async def read_only_demo(request, call_next):
    """In the hosted snapshot nothing can be changed: every write is refused with a clear message."""
    if pipeline.DEMO and request.method not in ("GET", "HEAD", "OPTIONS"):
        return JSONResponse({"detail": "This is a read-only demo snapshot. Run the project locally to add or change anything."}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not settings.origin_ok(request.headers.get("origin"), request.headers.get("host")):
        return JSONResponse({"detail": "This web page may not change data here. Add its address to ALLOWED_ORIGINS."}, status_code=403)
    return await call_next(request)

app.add_middleware(CORSMiddleware, allow_origins=settings.ORIGINS, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

ALLOW_SIMULATED = os.getenv("ALLOW_SIMULATED") == "1"      # demo only: lets the report form send a made-up agency advisory

@app.get("/api/mode")
def api_mode():
    return {"demo": pipeline.DEMO, "snapshot_at": demo_ctx.SNAPSHOT_AT, "allow_simulated": ALLOW_SIMULATED}

@app.on_event("startup")
def startup():
    if pipeline.DEMO:
        return                                          # no collectors, no analysis worker: a finished snapshot
    settings.check()                                        # not open to other computers without keys
    settings.only_one()
    pipeline.db().close()                                   # make sure tables exist
    app.state.worker = threading.Thread(target=pipeline.run_forever, args=(_stop,), daemon=True)
    app.state.worker.start()
    threading.Thread(target=settings.backup_forever, args=(_stop,), daemon=True).start()
    if os.getenv("NO_COLLECTORS") != "1":
        import collectors
        app.state.sched = collectors.start_background()

@app.on_event("shutdown")
def shutdown():
    _stop.set()

@app.get("/healthz")
def healthz():
    """For a server's health check: 200 while the database answers and the analysis worker runs, else 503."""
    try:
        con = pipeline.db()
        try:
            con.execute("SELECT 1 FROM incidents LIMIT 1").fetchone()
            done = pipeline.last_success(con)
        finally:
            con.close()
        database = True
    except sqlite3.Error:
        database, done = False, 0
    worker = pipeline.DEMO or bool(getattr(app.state, "worker", None) and app.state.worker.is_alive())
    ok = database and worker
    return JSONResponse({"ok": ok, "database": database, "worker": worker, "last_fetch": datetime.fromtimestamp(done, timezone.utc).isoformat(timespec="seconds") if done else None},
                        status_code=200 if ok else 503)

def _date(text):
    """'2026-12-29' -> itself, '' -> None. A date that is not a date, or has not come yet, is refused."""
    if not text:
        return None
    try:
        d = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, "Write the date as YYYY-MM-DD, for example 2026-12-29.")
    if d > pipeline.report_today():
        raise HTTPException(404, "That date has not come yet.")
    return d.isoformat()

def incident_rows(con, since_updated=None, ids=None, on=None):
    """The incidents of one date's record (`on`), or of today's. `ids` asks for exactly those instead."""
    today = pipeline.report_today().isoformat()
    past = on is not None and on != today
    if on and ids is None:
        q, args = "SELECT * FROM incidents WHERE " + days.ON(on), []
        if since_updated:
            q += " AND updated_at > ?"; args.append(since_updated)
    elif ids is not None:                                       # an explicit list (the review queue)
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
    of_day = {r["incident_id"]: dict(r) for r in con.execute("SELECT * FROM incident_days WHERE date=?", (on or today,))}
    until = pipeline._until(on).isoformat() if past else "9999"
    projects = kept._updates(con)
    for inc in con.execute(q + " ORDER BY severity DESC", args).fetchall():
        d = dict(inc)
        rec = of_day.get(d["id"])
        d["day"] = rec and {"date": rec["date"], **{k: rec[k] for k in ("state", "day_no", "n_reports", "first_report", "last_report", "added_at")}}
        if rec and rec["state"] == "earlier":                # reported on this date, about something that happened before it
            when = days.happened(con, inc, days._counts(con, d["id"]), datetime.strptime(rec["date"], "%Y-%m-%d").date())
            d["day"]["happened"] = when.isoformat() if when else d["end_date"] or rec["date"]
        if rec and rec["state"] in ("reopened", "cleared"):    # who said so, with the link
            d["status"], t = "resolved", pipeline.cleared(con, d["id"], pipeline._until(rec["date"]))
            src = t and next((dict(r) for r in con.execute("SELECT source, text, url, posted_at FROM incident_reports WHERE incident_id=?", (d["id"],))
                              if r["posted_at"] and pipeline.parse_time(r["posted_at"]) == t and (r["url"] or "").startswith("http")), None)
            d["day"]["source"] = src and {"name": publishers.publisher(src) or pipeline.outlet(src) or src["source"], "url": src["url"], "at": src["posted_at"]}
        if past and rec:                                       # as it stood on that day
            d.update({k: rec[k] for k in ("severity", "severity_band", "verification", "verify_confidence", "status", "main_category", "sub_category", "place")})
        d["evidence"] = json.loads(d["evidence"] or "[]")
        d["flags"] = json.loads(d["flags"] or "{}")
        d["reports"] = [{**dict(r), "analysis": json.loads(r["analysis"] or "{}")} for r in con.execute(
            "SELECT source, source_id, text, url, posted_at, image_url, analysis, relation, similarity, is_test FROM incident_reports WHERE incident_id=? "
            "AND source != 'tomtom' AND (posted_at IS NULL OR posted_at <= ?) ORDER BY posted_at DESC LIMIT 20", (inc["id"], until))]
        d["publishers"] = publishers.listed(dict(r) for r in con.execute(
            "SELECT source, text, url FROM incident_reports WHERE incident_id=? AND source IN ('news', 'youtube') AND (posted_at IS NULL OR posted_at <= ?) ORDER BY posted_at", (inc["id"], until)))
        d["taken_out"] = split.view(con, inc["id"])            # reports a reviewer took out of it, or that came to it
        d["related"] = [dict(r) for r in con.execute(
            "SELECT i.id, i.place, i.sub_category, CASE WHEN r.cause_id=i.id THEN 'cause' ELSE 'effect' END AS role FROM related r "
            "JOIN incidents i ON i.id = CASE WHEN r.cause_id=? THEN r.effect_id ELSE r.cause_id END WHERE ? IN (r.cause_id, r.effect_id)", (inc["id"], inc["id"]))]
        d["maybe_same"] = same.waiting(con, inc["id"])
        d["related"] += [{**dict(con.execute("SELECT id, place, sub_category FROM incidents WHERE id=?", (m["id"],)).fetchone()), "role": "same"} for m in d["maybe_same"]
                         if m["id"] not in [r["id"] for r in d["related"]]]
        d["facts"] = details.view(con, d)
        if d["facts"]["unplaced"]:                             # only a long road is named: no pin in the middle of it
            d["lat"] = d["lon"] = None
            d["place"] = d["facts"]["road"]
        elif d["facts"]["lat"] is not None and d["lat"] is not None:
            d["lat"], d["lon"] = d["facts"]["lat"], d["facts"]["lon"]
        d["category_label"] = taxonomy.label(d["sub_category"] or d["category"])
        d["planned"] = planned.for_incident(con, d["id"])      # the notice that announced it, if any
        told = d["reports"] if d["n_reports"] <= 20 else notices._reports(con, d["id"], until)
        d["notice"] = notices.view(con, {**dict(inc), "sub_category": d["sub_category"]}, told)      # planned by somebody, or a problem that was reported
        d["related"] = notices.linked(con, d["id"], d["related"])
        d["timetable"] = places.timetable(d["route_no"]) if d["main_category"] == "mtc_bus" and d["route_no"] else None      # the MTC route line and how often it should run
        d["reach"] = people.reach(con, d["id"])                # different people, shares and publishers, counted apart
        d["work_planned"] = kept.work_for(con, d, projects)    # shown in the report of the incident, not on the main page
        d["feed_only"] = not con.execute("SELECT 1 FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway')",
                                         (inc["id"],)).fetchone()
        d["claims"] = [{**dict(r), "supporting": json.loads(r["supporting"] or "[]"),
                        "contradicting": json.loads(r["contradicting"] or "[]")} for r in con.execute(
            "SELECT claim, claimed, status, confidence, note, supporting, contradicting FROM claim_checks "
            "WHERE incident_id=? ORDER BY rowid", (inc["id"],))]
        d["trust"] = trust.judge(con, inc, until if past else None, d["claims"])      # Confirmed, Strong, Likely, One report ... with the reason
        d["evidence_log"] = [dict(r) for r in con.execute(
            "SELECT at, n_reports, n_independent, verification, confidence FROM evidence_log "
            "WHERE incident_id=? ORDER BY rowid", (inc["id"],))]
        d["freshness"] = pipeline.freshness(inc["last_seen"])
        d["duration_min"] = max(0, int((pipeline.parse_time(inc["last_seen"]) -
                                        pipeline.parse_time(inc["first_seen"])).total_seconds() / 60))
        safe_where = None
        try: safe_where = roads.for_incident(con, d, d["facts"])
        except Exception: pass
        d["action"] = action.view(con, inc, safe_where)       # who should act, quick or long-term, how far the work is, what an official changed
        d["authority"] = d["action"]["agency"]
        known = d["authority"] != action.NOT_KNOWN
        d["facts"]["agency"] = " · ".join(x for x in (d["authority"], d["action"]["agency_note"]) if x) if known else None
        d["facts"]["missing"] = [m for m in d["facts"]["missing"] if m != "Responsible agency not known"] + ([] if known else ["Responsible agency not known"])
        d["priority_set"] = "priority" in d["action"]["changes"]
        w = severity.work_out(con, inc, until if past else None)
        d["severity_why"] = {k: w[k] for k in ("text", "band", "damage", "frequency")}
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

@app.get("/nlp-test")
def nlp_test_page():
    return FileResponse(os.path.join(HERE, "nlp_test.html"))

@app.get("/api/nlp-test/status")
def api_nlp_test_status():
    nlp_mod = getattr(pipeline, "nlp", None)
    if nlp_mod is None:
        return {"available": False}
    return {"available": True, **nlp_mod.status_summary()}

@app.post("/api/nlp-test")
async def api_nlp_test(req: Request):
    nlp_mod = getattr(pipeline, "nlp", None)
    if nlp_mod is None:
        raise HTTPException(503, "nlp_upgrade module not loaded")
    body = await req.json()
    text = str((body or {}).get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Enter a sentence to analyze")
    if len(text) > 1000:
        raise HTTPException(400, "Sentence must be 1000 characters or less")
    interp = nlp_mod.interpret_to_english(text, pipeline.GAZ)
    is_mob, p_mob = nlp_mod.mobility_score(text)
    is_ab, p_ab = nlp_mod.is_offensive_comment(text)
    is_for, p_for = nlp_mod.is_foreign_language(text)
    mtc_stop = nlp_mod.match_mtc_stop(text, fuzzy=False)
    mtc_route = nlp_mod.lookup_mtc_route(interp.get("route_no")) if interp.get("route_no") else None
    return {
        "interpretation": interp,
        "mobility": {"flagged": is_mob, "probability": p_mob},
        "offensive": {"flagged": is_ab, "probability": p_ab},
        "foreign": {"flagged": is_for, "probability": p_for},
        "mtc_stop": mtc_stop,
        "mtc_route": mtc_route,
        "aksharantar_words": nlp_mod.translit_mobility_words(text),
    }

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
        nlp_mod = getattr(pipeline, "nlp", None)
        if nlp_mod is not None:
            for row in rows:
                raw_txt = row.get("text") or ""
                # Strip the typed-form header prefix so pure Tamil/Tanglish reports keep their real language
                body_txt = raw_txt.split(". ", 1)[1] if (" › " in raw_txt[:80] and ". " in raw_txt[:120]) else raw_txt
                interp = nlp_mod.interpret_to_english(body_txt, pipeline.GAZ, fuzzy=False)
                row["detected_language"] = interp["language"]
                row["english_interpretation"] = interp["english"]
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
            + "".join(f"AND NOT EXISTS (SELECT 1 FROM {t} k WHERE k.source=raw_posts.source AND k.source_id=raw_posts.source_id) " for t in ("kept_posts", "updates")) +      # these have lists of their own
            "ORDER BY fetched_at DESC LIMIT ?", (limit,))]
        nlp_mod = getattr(pipeline, "nlp", None)
        if nlp_mod is not None:
            for row in rows:
                txt = row.get("text") or ""
                if not txt:
                    row["detected_language"] = ""
                    row["english_interpretation"] = ""
                    continue
                interp = nlp_mod.interpret_to_english(txt, pipeline.GAZ, fuzzy=False)
                row["detected_language"] = interp["language"]
                row["english_interpretation"] = interp["english"]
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

# ---- the page where a person checks the answers used to measure accuracy (benchmark/real_eval.py)
BENCH = os.path.join(HERE, "benchmark", "real_posts.json")
_bench_lock = threading.Lock()

def _bench():
    if not os.path.exists(BENCH):
        raise HTTPException(404, "There are no posts to check on this computer.")
    with open(BENCH, encoding="utf8") as f:
        return json.load(f)

def _bench_save(d):
    with open(BENCH + ".tmp", "w", encoding="utf8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(BENCH + ".tmp", BENCH)

@app.get("/benchmark")
def benchmark_page():
    return FileResponse(os.path.join(HERE, "benchmark.html"))

@app.get("/api/benchmark")
def api_benchmark():
    """The posts and their answers. Which posts belong to the hidden test part is not told."""
    d = _bench()
    for x in d["posts"]:
        x.pop("part", None)
    return {**d, "categories": [{"id": i, "label": taxonomy.label(i)} for i in taxonomy.SUBS]}

class BenchReq(BaseModel):
    keys: list[str] = []
    answer: dict | None = None                          # for one post: the corrected answer. None = the answers shown are right
    checked: bool = True
    event: str = ""                                     # or: did this event really happen?
    happened: str = ""
    key: str = ""

@app.post("/api/benchmark")
def api_benchmark_save(b: BenchReq):
    _check_key(b.key)
    with _bench_lock:
        d = _bench()
        if b.event:
            if b.event not in d["events"] or b.happened not in ("yes", "no", "unsure"):
                raise HTTPException(400, "Unknown event or answer")
            d["events"][b.event].update(happened=b.happened, checked=True)
        rows = [x for x in d["posts"] if x["key"] in b.keys]
        if len(rows) != len(set(b.keys)) or b.answer is not None and len(rows) != 1:
            raise HTTPException(400, "Unknown post")
        if b.answer is not None:
            a = {k: (b.answer.get(k) or None) for k in ("sub_category", "place", "event_date", "event_id", "certainty")}
            problem = b.answer.get("is_problem") is True
            if problem and a["sub_category"] not in taxonomy.SUBS:
                raise HTTPException(400, "Choose a category")
            if a["event_date"] and not re.fullmatch(r"\d{4}-\d\d-\d\d", str(a["event_date"])):
                raise HTTPException(400, "The date is not complete")
            if a["certainty"] not in (None, "happened", "happening", "planned", "predicted", "opinion", "progress_update"):
                raise HTTPException(400, "Unknown answer for 'when'")
            if not problem:
                a.update(sub_category=None, place=None, event_date=None, event_id=None)
            old, x = rows[0]["answer"], rows[0]
            also = {k: v if a[k] == old[k] else [] for k, v in old["also_ok"].items()}          # other accepted answers belong to the old one
            a = {k: v[:120] if isinstance(v, str) else v for k, v in a.items()}
            x["answer"] = {"is_problem": problem, **a, "also_ok": also}
            if a["event_id"]:
                d["events"].setdefault(a["event_id"], {"happened": "unsure"})
        for x in rows:
            x["checked"] = b.checked
        _bench_save(d)
        return {"ok": True, "checked": sum(x["checked"] for x in d["posts"]), "posts": len(d["posts"])}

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
        return {"queue": rows, "resolved": resolved, "planned": planned.queue(c), "categories": [{"id": s, "label": taxonomy.label(s["id"])} for m in taxonomy.mains() for s in taxonomy.subs_of(m["id"]) if not taxonomy.is_hidden(s["id"])],
                "places": sorted(x["name"] for x in pipeline.GAZ.places), "key_required": bool(os.getenv("REVIEW_KEY"))}
    return _with_db(run)

@app.post("/api/review/{inc_id}/action")
def api_review_action(inc_id: int, a: ReviewAction):
    _check_key(a.key)                                         # optional shared key; real accounts are future work
    con = pipeline.db()
    try:
        out = review.act(con, inc_id, a.action, a.actor, a.reason, a.category, a.place, a.merge_into)
        for i in (inc_id, a.merge_into):                      # a correction to a closed date is written to its log
            if i:
                days.update_incident(con, i)
        con.commit()
        return out
    except review.ReviewError as e:
        raise HTTPException(400, str(e))
    finally:
        con.close()

class OfficialChange(BaseModel):
    actor: str
    field: str                                          # priority, category, place, description, agency, term or spot
    value: str = ""                                     # empty: give it back to the program
    reason: str = ""
    key: str = ""

class Proof(BaseModel):
    actor: str
    note: str = ""
    photos: list[str] = []                              # base64
    lat: float | None = None
    lon: float | None = None
    key: str = ""

class WorkStep(BaseModel):
    actor: str
    step: str
    note: str = ""
    key: str = ""

def _official(inc_id, key, run):
    _check_key(key)
    con = pipeline.db()
    try:
        run(con)
        days.update_incident(con, inc_id)                     # a change to a closed date is written to its log
        con.commit()
        return action.full(con, inc_id)
    except (action.ActionError, review.ReviewError) as e:
        raise HTTPException(400, str(e))
    finally:
        con.close()

@app.get("/api/incidents/{inc_id}/action")
def api_action(inc_id: int):
    out = _with_db(lambda c: action.full(c, inc_id))
    if not out:
        raise HTTPException(404, "No such incident")
    return out

@app.post("/api/incidents/{inc_id}/change")
def api_change(inc_id: int, a: OfficialChange):
    return _official(inc_id, a.key, lambda c: action.change(c, inc_id, a.field, a.value, a.actor, a.reason))

@app.post("/api/incidents/{inc_id}/proof")
def api_proof(inc_id: int, a: Proof):
    return _official(inc_id, a.key, lambda c: action.add_proof(c, inc_id, a.actor, a.note, a.photos, a.lat, a.lon))

@app.post("/api/incidents/{inc_id}/step")
def api_step(inc_id: int, a: WorkStep):
    return _official(inc_id, a.key, lambda c: action.set_step(c, inc_id, a.step, a.actor, a.note))

@app.get("/api/proof/{name}")
def api_proof_photo(name: str):
    path = _with_db(lambda c: action.photo(c, name))
    if not path:
        raise HTTPException(404, "No such photo")
    return FileResponse(path, media_type="image/jpeg", headers={"X-Content-Type-Options": "nosniff"})

class TakeOut(BaseModel):
    actor: str
    source: str
    source_id: str
    mode: str = "separate"                              # separate, move or not_mobility
    to: int | None = None
    reason: str = ""
    key: str = ""

class UndoSplit(BaseModel):
    actor: str
    reason: str = ""
    key: str = ""

class NotSupport(BaseModel):
    actor: str
    url: str
    reason: str = ""
    key: str = ""

def _split(key, run):
    """`run` -> (answer, the incidents whose dates may have changed)"""
    _check_key(key)
    con = pipeline.db()
    try:
        out, ids = run(con)
        for i in ids:
            if i:
                days.update_incident(con, i)
        con.commit()
        return out
    except (split.SplitError, review.ReviewError) as e:
        con.rollback()
        raise HTTPException(400, str(e))
    finally:
        con.close()

@app.get("/api/incidents/{inc_id}/nearby")
def api_nearby(inc_id: int):
    """Where a report could belong instead: incidents on the same dates, nearest first."""
    return {"nearby": _with_db(lambda c: split.nearby(c, inc_id))}

@app.get("/api/incidents/{inc_id}/days")
def api_incident_days(inc_id: int):
    """The dates this incident is listed on, latest first, so the page can follow it when a split moves it to another date."""
    return {"dates": _with_db(lambda c: [r[0] for r in c.execute("SELECT date FROM incident_days WHERE incident_id=? ORDER BY date DESC", (inc_id,))])}

@app.post("/api/incidents/{inc_id}/take-out")
def api_take_out(inc_id: int, a: TakeOut):
    """"Not this incident": one report becomes its own incident, moves to another, or is set aside."""
    def run(c):
        out = split.take_out(c, inc_id, a.source, a.source_id, a.mode, a.actor, a.reason, a.to)
        return out, (inc_id, out["went_to"])
    return _split(a.key, run)

@app.post("/api/taken-out/{taken_id}/undo")
def api_undo_take_out(taken_id: int, a: UndoSplit):
    def run(c):
        ids = split.undo(c, taken_id, a.actor, a.reason)
        return {"changed": ids}, ids
    return _split(a.key, run)

@app.post("/api/incidents/{inc_id}/not-support")
def api_not_support(inc_id: int, a: NotSupport):
    """"Doesn't support this": an outside item is not used for this incident again."""
    return _split(a.key, lambda c: (split.not_support(c, inc_id, a.url, a.actor, a.reason) or {"id": inc_id}, (inc_id,)))

class PlannedAction(BaseModel):
    actor: str
    action: str                                         # set_dates, cancel or dismiss
    start: str | None = None
    end: str | None = None
    reason: str = ""
    key: str = ""

@app.get("/api/planned")
def api_planned(date: str = ""):
    """Announced closures and cancellations, soonest first. They are plans, never counted as incidents."""
    on = _date(date)
    return _with_db(lambda c: planned.listing(c, on if on != pipeline.report_today().isoformat() else None))

@app.post("/api/planned/{event_id}/action")
def api_planned_action(event_id: int, a: PlannedAction):
    _check_key(a.key)
    try:
        return _with_db(lambda c: planned.act(c, event_id, a.action, a.actor, a.start, a.end, a.reason))
    except ValueError as e:
        raise HTTPException(400, str(e))

def _check_key(key):
    expected = os.getenv("REVIEW_KEY")
    if expected and not hmac.compare_digest((key or "").encode(), expected.encode()):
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

class OptOut(BaseModel):
    author_ref: str
    key: str = ""

@app.post("/api/interactions/opt-out")
def api_opt_out(b: OptOut):
    """Simulates the reporter replying STOP."""
    _check_key(b.key)
    author_ref = b.author_ref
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

@app.get("/api/repeated")
def api_repeated():
    """Problems of the same kind on the same road, place, line or route on different days of the last 30."""
    return _with_db(repeated.groups)

@app.get("/api/boundary")
def api_boundary():
    """The Chennai Metropolitan Area, from data/cma_boundary.geojson: the same shape that decides which reports are accepted."""
    return {"polygons": cma.POLYGONS, "bbox": cma.BBOX, "label": cma.PROPS.get("label") or "", "name": cma.PROPS.get("name") or "Chennai Metropolitan Area", "credit": cma.PROPS.get("credit") or ""}

@app.get("/api/taxonomy")
def api_taxonomy():
    """The categories as staff arranged them, with labels, severity, authority and icons."""
    return taxonomy.public()                         # held in memory: every page waits for it, and a change is taken over at once (categories.init)

class CategoryChange(BaseModel):
    actor: str = ""
    kind: str = ""                                     # main or sub
    id: str | int = ""
    main: str = ""
    sub: str = ""
    label: str = ""
    label_ta: str = ""
    authority: str = ""
    by: int = 0
    hidden: bool = True
    enabled: bool = True
    word: str = ""
    lang: str = ""
    type: str = ""
    confirm: bool = False
    key: str = ""

@app.get("/api/categories")
def api_categories():
    """Everything the "Categories & keywords" page shows."""
    return _with_db(categories.public)

def _category_call(fn, b):
    args = b.model_dump(exclude_unset=True, exclude={"key"})
    if fn in categories.OPS.values():
        args.setdefault("actor", "")
    try:
        return _with_db(lambda c: fn(c, **args))
    except categories.CategoryError as e:
        raise HTTPException(400, str(e))

@app.post("/api/categories/test")
def api_category_test(b: CategoryChange):
    """How many stored posts of the last 7 days a keyword matches. Changes nothing."""
    _check_key(b.key)
    return _category_call(categories.test, b)

@app.post("/api/categories/apply")
def api_category_apply(b: CategoryChange):
    """Use a saved keyword on stored posts: only counted unless `confirm` is true."""
    _check_key(b.key)
    return _category_call(categories.apply, b)

@app.post("/api/categories/{op}")
def api_category_change(op: str, b: CategoryChange):
    _check_key(b.key)
    if op not in categories.OPS:
        raise HTTPException(404, "Unknown change.")
    return _category_call(categories.OPS[op], b)

def _subs(text):
    """'waterlogging,metro_delay' -> the list to keep, or None for no filter."""
    return [s for s in text.split(",") if s] or None

@app.get("/api/analytics/localities")
def api_localities(days: int = 30, feed: int = 0, subs: str = "", date: str = ""):
    on = _date(date)
    return _with_db(lambda c: {"localities": pipeline.locality_stats(c, min(max(days, 1), 365), bool(feed), _subs(subs), on)})

@app.get("/api/analytics/wards")
def api_wards(days: int = 30, subs: str = "", date: str = ""):
    on = _date(date)
    return _with_db(lambda c: pipeline.ward_stats(c, min(max(days, 1), 365), _subs(subs), on))

@app.get("/api/analytics/trends")
def api_trend_series(days: int = 14, feed: int = 0, subs: str = "", date: str = ""):
    on = _date(date)
    def run(c):
        out = pipeline.trends_over_time(c, min(max(days, 2), 90), bool(feed), _subs(subs), on)
        out["demo_data"] = bool(c.execute("SELECT 1 FROM incidents WHERE summary LIKE '[DEMO]%'").fetchone())
        return out
    return _with_db(run)

@app.get("/api/map/heatmap")
def api_heatmap(days: int = 7, category: str = "", feed: int = 0, date: str = "", by: str = "severity"):
    """`by`: severity, or reports (how many were made)."""
    on = _date(date) or pipeline.report_today().isoformat()
    return _with_db(lambda c: {"points": pipeline.heat_points(c, min(max(days, 1), 90), category or None, bool(feed), on, "reports" if by == "reports" else "severity")})

@app.get("/api/map/points")
def api_map_points(hours: int = 168, feed: int = 0, date: str = ""):
    """Incident points for the 3D density map: where, how severe (peak), how many reports: the day lists of the last `hours` / 24 dates up to `date`."""
    on = _date(date) or pipeline.report_today().isoformat()
    def run(c):
        hours_ = min(max(hours, 1), 2160)
        rows = c.execute(
            "SELECT *, COALESCE(peak_severity, severity) AS peak FROM incidents WHERE lat IS NOT NULL AND " + pipeline.in_lists(on, -(-hours_ // 24)) + " AND verification != 'rejected' "
            "AND COALESCE(review_status, 'pending') != 'merged' " + ("" if feed else pipeline.PEOPLE)).fetchall()
        points = []
        for r in rows:
            f = details.view(c, dict(r))
            if f["unplaced"]:
                continue                                       # only a long road is named: it has no single place
            points.append({**{k: r[k] for k in ("id", "place", "category", "sub_category", "n_reports", "first_seen")}, "severity": r["peak"],
                           "lat": f["lat"] or r["lat"], "lon": f["lon"] or r["lon"], "maps": f["maps"]})
        return {"hours": hours_, "feed": bool(feed), "points": points}
    return _with_db(run)

@app.get("/api/map/clusters")
def api_clusters(hours: int = 6, radius: int = 1500, feed: int = 0, subs: str = "", date: str = ""):
    on = _date(date) or pipeline.report_today().isoformat()
    return _with_db(lambda c: {"clusters": pipeline.clusters(c, min(max(hours, 1), 72), min(max(radius, 200), 5000), bool(feed), _subs(subs), on)})

@app.get("/api/trends")
def api_trends(date: str = ""):
    """Emerging bursts (now only), recurring problems of the 30 days up to `date`, and status changes (resolution tracking)."""
    on = _date(date)
    past, until = bool(on) and on != pipeline.report_today().isoformat(), pipeline._until(on)
    con = pipeline.db()
    try:
        recurring = [{"place": g["where"], "category": g["sub_category"], "sub_category": g["sub_category"], "days": g["days"], "incidents": g["incidents"]}
                     for g in repeated.groups(con, upto=on)["groups"][:20]]      # the same list as on the Overview
        changes = [dict(r) for r in con.execute(
            "SELECT l.at, l.incident_id, i.place, i.category, i.sub_category, l.old_status, l.new_status, l.note "
            "FROM status_log l JOIN incidents i ON i.id=l.incident_id WHERE EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id "
            "AND r.source != 'tomtom') AND l.at < ? AND l.at >= ? ORDER BY l.rowid DESC LIMIT 20",
            (until.isoformat(), (until - timedelta(days=1)).isoformat() if past else ""))]
        return {"emerging": [] if past else pipeline.emerging(con), "recurring": recurring, "status_changes": changes}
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
def api_commitments(date: str = ""):
    on = _date(date)
    return _with_db(lambda c: {"commitments": commitments.listing(c, on if on != pipeline.report_today().isoformat() else None)})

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

@app.get("/api/incidents/{inc_id}/bus")
def api_bus(inc_id: int):
    """How fast MTC buses moved beside an incident at the hour of its report, from our saved readings. No outside request is made."""
    def run(c):
        r = c.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
        if not r:
            raise HTTPException(404, "No such incident")
        return busspeed.check(c, dict(r))
    return _with_db(run)

@app.get("/api/bus-speeds")
def api_bus_speeds():
    """Is the bus data arriving, and how much is saved."""
    return _with_db(busspeed.status)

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
                "severity": d["severity"], "band": d["severity_band"], "verification": d["verification"], "trust": trust.judge(con, d, None, claims), "reports": d["n_reports"],
                "confidence": d["verify_confidence"], "summary": d["summary"], "sources": sources[:5], "n_sources": len(sources),
                "publishers": publishers.listed(dict(r) for r in con.execute("SELECT source, text, url FROM incident_reports WHERE incident_id=? AND source IN ('news', 'youtube') ORDER BY posted_at", (d["id"],))),
                "facts": details.view(con, d), "work_planned": kept.work_for(con, d), "reach": people.reach(con, d["id"]), "claims": claims, "outside": outside[:6], "all_reports": reports[:12],
                "timeline": {"first_seen": d["first_seen"], "last_seen": d["last_seen"], "status": d["status"], "status_note": d["status_note"],
                             "cause": d["cause"], "verified_at": d["verified_at"]},
                # how much real, different-kind evidence stands behind it; used to star the best one
                "strength": 10 * supported + 4 * len(kinds) + (5 if d["status"] == "ongoing" else 0)
                            - (15 if any(x["demo"] for x in reports) else 0),                # demonstration posts do not count towards "best"
                "rain": safe(lambda: weather.rain(d["lat"], d["lon"], d["first_seen"])) if d["lat"] is not None else None,
                "road": safe(lambda: roads.for_incident(con, d)),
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
def api_live_traffic(part: int = 0):
    """TomTom's incidents right now, passed straight through. No copy is kept. The area is too large for one request, so the page asks
    for each part (X-Parts says how many there are) and leaves out what both parts hold."""
    if not 0 <= part < len(livetraffic.PARTS):
        raise HTTPException(404, "No such part of the map")
    r = _live(livetraffic.traffic, part)
    r.headers["X-Parts"] = str(len(livetraffic.PARTS))
    return r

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
    """Ward, local body, likely police station and nearest road, from our own files."""
    con = pipeline.db()
    try:
        r = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
        found = r and roads.for_incident(con, dict(r))
    finally:
        con.close()
    if not found:
        raise HTTPException(404, "This incident has no single place" if r else "No such incident")
    return found

# ---------------------------------------------------------------- daily records and Sync now
@app.get("/api/days")
def api_days():
    """Every Chennai date from the first record to today, each with its state, totals and sources."""
    return _with_db(lambda c: {**days.cycle(c), "days": days.listing(c, JOB_NAMES)})

@app.get("/api/days/{date}")
def api_day(date: str):
    """One date's record: totals, what was read, what changed after it was closed, and its incidents."""
    on = _date(date)
    return _with_db(lambda c: {**days.one(c, on, JOB_NAMES), "incidents": incident_rows(c, on=on), "more_reports": kept.more(c, on or pipeline.report_today().isoformat())})

@app.get("/api/in-force")
def api_in_force(date: str = ""):
    """Notices still valid on a date on which nobody reported them again. Not in the main list, not in its numbers."""
    on = _date(date)
    return _with_db(lambda c: {"items": [{**i, "notice": notices.by_id(c, i["id"], pipeline._until(on).isoformat())} for i in days.still_in_force(c, on)]})

@app.get("/api/more")
def api_more(date: str = ""):
    """The complaints of one date that are kept but not on the main list, each with its label and the reason."""
    on = _date(date) or pipeline.report_today().isoformat()
    return _with_db(lambda c: kept.more(c, on))

@app.get("/api/updates")
def api_updates():
    """News of projects, tenders and policy. Hidden: not counted and not on the main page."""
    return _with_db(lambda c: {"updates": kept.updates(c)})

EXPORT_COLUMNS = ["date", "id", "main_category", "sub_category", "place", "day", "state", "status", "severity", "verification", "reports_that_day", "first_report", "last_report", "added_later_at"]

@app.get("/api/export")
def api_export(date: str = "", subs: str = ""):
    """One date's record as a CSV file."""
    import csv, io
    on, keep = _date(date) or pipeline.report_today().isoformat(), _subs(subs)
    def run(c):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(EXPORT_COLUMNS)
        safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v      # a spreadsheet must not run a place name as a formula
        for r in c.execute("SELECT * FROM incident_days WHERE date=? ORDER BY severity DESC, incident_id", (on,)):
            if keep and r["sub_category"] not in keep:
                continue
            w.writerow([safe(x) for x in (r["date"], r["incident_id"], taxonomy.MAIN_LABEL.get(r["main_category"], ""), taxonomy.label(r["sub_category"]), r["place"], r["day_no"], r["state"],
                        r["status"], r["severity"], r["verification"], r["n_reports"], r["first_report"] or "", r["last_report"] or "", r["added_at"] or "")])
        return out.getvalue()
    return Response("\ufeff" + _with_db(run), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="chennai-mobility-{on}.csv"'})

class SyncReq(BaseModel):
    key: str = ""

def sync_state(con):
    import collectors
    run, now = collectors._run, datetime.now(timezone.utc)
    wait, left = collectors.sync_wait(con, now)
    busy = collectors._fetching.locked()
    names = {**JOB_NAMES, "find_yt_videos": "YouTube search"}
    sources = [{"name": names.get(k, k), "state": v} for k, v in run["sources"].items() if v != "skipped"]
    out = {"state": "idle", "kind": run["kind"], "started_at": run["started_at"], "finished_at": run["finished_at"], "sources": sources, "new_posts": 0, "new_incidents": 0,
           "waiting": 0, "failed": [s["name"] for s in sources if s["state"] == "failed"], "message": "",
           "available_at": wait.isoformat(timespec="seconds") if wait else None, "left_today": left, "needs_key": bool(os.getenv("SYNC_KEY"))}
    if not run["kind"]:
        return out
    new = con.execute("SELECT count(*) n, COALESCE(sum(processed=0), 0) w FROM raw_posts WHERE rowid > ? AND source NOT IN ('tomtom', 'citizen', 'demo')", (run["last_post"],)).fetchone()
    out.update(new_posts=new["n"], waiting=new["w"], new_incidents=con.execute(
        "SELECT count(*) FROM incidents i WHERE id > ? AND verification != 'rejected' AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') AND EXISTS "
        "(SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom', 'citizen', 'demo')) AND " + days.COUNTED, (run["last_incident"],)).fetchone()[0])
    out["state"] = "running" if busy else "reading" if new["w"] else "done"
    if not busy:
        n = lambda k, one: f"{k} new {one}{'' if k == 1 else 's'}"
        out["message"] = ", ".join([n(out["new_posts"], "post"), n(out["new_incidents"], "incident")] + ([f"{new['w']} still to be read"] if new["w"] else [])
                                   + [f"{x} failed" for x in out["failed"]])
    return out

@app.get("/api/sync")
def api_sync_state():
    return _with_db(sync_state)

@app.post("/api/sync")
def api_sync(b: SyncReq | None = None):
    """Fetch new data from the sources now. It adds to today's record and never closes a day."""
    expected = os.getenv("SYNC_KEY")
    if expected and not hmac.compare_digest((b.key if b else "").encode(), expected.encode()):
        raise HTTPException(403, "Wrong or missing sync key.")
    import collectors
    got = collectors.start_sync()
    state = _with_db(sync_state)
    if got == "wait":
        at = datetime.fromisoformat(state["available_at"]).astimezone(pipeline.IST)
        why = "Synced a few minutes ago." if state["left_today"] else f"All {collectors.SYNC_PER_DAY} syncs of today are used."
        return JSONResponse({**state, "detail": f"{why} Available again at {at:%H:%M} on {at:%d/%m/%Y}."}, status_code=429)
    if got == "running":
        return JSONResponse({**state, "detail": "A fetch is already running."}, status_code=409)
    return JSONResponse(state, status_code=202)

@app.get("/incidents")
def incidents(date: str = ""):
    on = _date(date) or pipeline.report_today().isoformat()
    con = pipeline.db()
    try:
        rows = incident_rows(con, on=on)
        stats = con.execute("SELECT count(*) n, sum(processed=0) pending FROM raw_posts WHERE source != 'tomtom'").fetchone()
        done = pipeline.last_success(con)
        return {"incidents": rows, "posts_total": stats["n"], "posts_pending": stats["pending"] or 0,
                "sources_read": sources_read(con), "date": on,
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
                rows = incident_rows(con, last, on=pipeline.report_today().isoformat())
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
            if not cma.inside(s["lat"], s["lon"]):
                raise HTTPException(400, "That station is outside the Chennai Metropolitan Area.")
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
            raise HTTPException(400, "We could not find that place in the Chennai Metropolitan Area. Try a nearby area name.")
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
        planned.confirm(con, inc_id, post)
        con.execute("UPDATE incidents SET verified_at=NULL WHERE id=? AND verification != 'agency_confirmed'", (inc_id,))      # the worker checks it against other sources
        days.update_incident(con, inc_id)
        con.commit()
        return {"incident_id": inc_id, "place": spot["place"], "label": taxonomy.label(sub["id"])}
    finally:
        con.close()
