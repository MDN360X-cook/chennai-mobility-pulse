"""
Upcoming closures and cancellations: notices about a day that has not come yet, such as "Adyar flyover to be closed on 29 December".

A notice is a plan, not an incident. It is kept here, apart from the incidents and their counts, until a report or an official notice of the
day itself says that it happened; that report makes a normal incident and the two are linked. A notice whose date is not clear is never
given one: a person sets it on the review page. planned_history holds one row per change with the event as it stood after it, so an
earlier date can be shown as it was.
"""
import re
from datetime import date, timedelta
import dates
import taxonomy as tx
import transit as tr

# what can be announced beforehand. A jam, an accident or a delay cannot
CAN = {"road_closed", "road_work", "bus_route_change", "bus_stop", "metro_stopped", "metro_station", "metro_parking", "suburban_cancelled",
       "suburban_line_block", "suburban_station"}
OPEN_DAYS = 7          # a notice without an end date is shown this long after its start date, then it is only history
UNDATED_DAYS = 30      # a notice whose date nobody has set leaves the review list after this
TYPED = ("citizen", "demo")

FUTURE = re.compile(r"\b(?:to|will|set to|likely to|shall) (?:be |remain |stay )?(?:fully |partially |temporarily |completely )?(?:clos(?:ed?|ing)|shut|cancel(?:led|ed)?|diver(?:t|ted)|suspend(?:ed)?|"
                    r"stopped|blocked|curtailed|short[- ]terminated|regulated)\b|\bwill not (?:run|operate|ply|be operated)\b|\bnot to (?:run|ply)\b|"
                    r"மூடப்படும்|மூடப்பட ?(?:உள்ள|இருக்)|மூடப்படவுள்ள|ரத்து செய்யப்பட(?:ும்|வுள்ள| ?உள்ள)|ரத்தாகும்|இயங்காது|இயக்கப்படாது|நிறுத்தப்படும்|மாற்றப்படும்", re.I)
# "the closure is called off". "Trains cancelled for a line block" is not one: that is the plan itself
_PLAN = r"(?:closure|shutdown|diversions?|traffic (?:changes?|modifications?)|road ?works?|(?:line|traffic|power|mega) blocks?|cancellations?|plan to close|மூடல்|மூடும் திட்டம்|போக்குவரத்து மாற்றம்)"
_OFF = r"(?:called off|withdrawn|revoked|rolled back|scrapped|dropped|not be implemented|கைவிட\S*|வாபஸ்)"
_MOVED = r"(?:postponed?|deferred|put off|rescheduled|pushed (?:back|to)|preponed|advanced to|brought forward|ஒத்திவை\S*|ஒத்தி வை\S*|தள்ளி ?வை\S*|தள்ளிப்போ\S*)"
CALLED_OFF = re.compile(_PLAN + r"\b(?:(?!\btrains?\b|\bbuses\b|\bservices\b)[^.;|]){0,60}?" + _OFF + r"|" + _OFF + r"\b[^.;|]{0,30}" + _PLAN +
                        r"|(?:closure|shutdown|diversions?|traffic (?:changes?|modifications?)|மூடல்|போக்குவரத்து மாற்றம்)\b(?:(?!\btrains?\b|\bbuses\b|\bservices\b|,|;|\.|\|).){0,40}?(?:\bcancell?ed\b|ரத்து)"
                        r"|\bwill not be (?:closed|shut|diverted|cancelled)\b|\bto (?:remain|stay|be kept) open\b|\bno (?:closure|diversion|line block)\b|மூடப்படாது", re.I)
MOVED = re.compile(_MOVED, re.I)


def holds(con, post):
    """Is this post one of the notices behind a planned event?"""
    return bool(con.execute("SELECT 1 FROM planned_sources WHERE source=? AND source_id=?", (post["source"], post["source_id"])).fetchone())

def init(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS planned_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, main_category TEXT, sub_category TEXT, category TEXT, place TEXT, lat REAL, lon REAL, radius_m INTEGER,
        scope TEXT, line_id TEXT, route_no TEXT, from_stop TEXT, to_stop TEXT, train_no TEXT, long_distance INTEGER DEFAULT 0,
        start_date TEXT, end_date TEXT, status TEXT, note TEXT, summary TEXT, announced_at TEXT, updated_at TEXT, incident_id INTEGER);
    CREATE TABLE IF NOT EXISTS planned_sources(
        event_id INTEGER, source TEXT, source_id TEXT, url TEXT, posted_at TEXT, says TEXT, PRIMARY KEY(source, source_id));
    CREATE TABLE IF NOT EXISTS planned_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER, at TEXT, what TEXT, start_date TEXT, end_date TEXT, status TEXT, incident_id INTEGER,
        actor TEXT, source TEXT, source_id TEXT);
    CREATE INDEX IF NOT EXISTS planned_history_event ON planned_history(event_id);
    """)


# ---------------------------------------------------------------- reading a notice
def read(ext, post):
    """Is this post a notice about a day that has not come yet, or a change to one? -> None for an ordinary report, else
    {what: plan | cancelled | moved, start, end, why}. `why` says what is unclear about the date; start is None then."""
    from pipeline import parse_time, IST
    text, sub = post.get("text") or "", ext.get("sub_category")
    if not post.get("posted_at") or not text:
        return None
    at = parse_time(post["posted_at"])
    day = at.astimezone(IST).date()
    if CALLED_OFF.search(text):
        first, last, _ = dates.plan_range(text, at)
        return {"what": "cancelled", "start": first, "end": last, "why": None}
    if sub not in CAN or ext.get("kind") == "service_issue" or ext.get("status") == "resolved":
        return None
    if MOVED.search(text):
        first, last, why = dates.plan_range(dates.after_move(text), at)
        return {"what": "moved", "start": first if first and first > day else None, "end": last,
                "why": None if first and first > day else why or "the notice says it was postponed, but gives no clear new date"}
    first, last, why = dates.plan_range(text, at)
    if first and first > day:
        return {"what": "plan", "start": first, "end": last, "why": None}
    said = FUTURE.search(text)
    if not first and not said and ext.get("certainty") == "planned" and (ext.get("event_date") or "") > day.isoformat():
        return {"what": "plan", "start": None, "end": last, "why": f"the notice gives no clear start date. The AI reads it as {_span(ext['event_date'], None)}"}
    if first or not (said or why == dates.MONTH_ONLY) or re.search(r"\btoday\b|இன்று|\btonight\b", text, re.I) or said and re.search(r"remain|stay", said[0], re.I):
        return None                                     # it says today, an earlier day, or that it is in force ("to remain closed until 3 January")
    why = why or "the notice gives no start date"
    if (ext.get("start_date") or "") > day.isoformat():
        why += f". The AI reads it as {_span(ext['start_date'], ext.get('end_date'))}"      # a hint for the reviewer, never used by itself
    return {"what": "plan", "start": None, "end": last, "why": why}


# ---------------------------------------------------------------- the register
def _same_problem(ev, sub, spot):
    """The same kind of plan at the same place, line, route or network."""
    import pipeline as p
    main = tx.main_of(sub)
    if ev["main_category"] != main:
        return False
    if not tx.is_transit(main):
        if None in (ev["lat"], spot["lat"]):
            return ev["place"] == spot["place"]
        return p.haversine_m(spot["lat"], spot["lon"], ev["lat"], ev["lon"]) <= max(p.MIN_RADIUS_M, spot["radius_m"] or 0, ev["radius_m"] or 0)
    # a line block and the cancellations it causes are announced under either name
    same = {sub, ev["sub_category"]} in ({"suburban_cancelled", "suburban_line_block"}, {sub})
    return same and tr.key({**ev, "sub_category": sub}) == tr.key({**spot, "sub_category": sub})


def _overlap(ev, start, end):
    a, b = start.isoformat(), (end or start).isoformat()
    return a <= (ev["end_date"] or ev["start_date"]) and ev["start_date"] <= b


def in_force(con, sub, spot, start):
    """Is an incident of the same kind already running through the day this notice names? Then the notice is one more report of it."""
    import pipeline as p
    spot = {"scope": "point", **spot}
    return any(_same_problem(dict(i), sub, spot) for i in con.execute(
        "SELECT * FROM incidents WHERE status NOT IN ('resolved', 'planned') AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged', 'resolved') "
        "AND start_date <= ? AND end_date >= ?", (p.today().isoformat(), start.isoformat())))


def _write(con, ev, at, what, post=None, actor=None, **new):
    """Change an event and keep how it looked: one history row per change."""
    import pipeline as p
    ev = {**ev, **new}
    con.execute("UPDATE planned_events SET start_date=?, end_date=?, status=?, note=?, incident_id=?, updated_at=? WHERE id=?",
                (ev["start_date"], ev["end_date"], ev["status"], ev["note"], ev["incident_id"], p.now_iso(), ev["id"]))
    con.execute("INSERT INTO planned_history(event_id, at, what, start_date, end_date, status, incident_id, actor, source, source_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ev["id"], at, what, ev["start_date"], ev["end_date"], ev["status"], ev["incident_id"], actor, post and post["source"], post and post["source_id"]))
    return ev


def _add_source(con, event_id, post, says):
    # no text here: raw_posts holds it, and drops YouTube's after 30 days
    con.execute("INSERT OR IGNORE INTO planned_sources(event_id, source, source_id, url, posted_at, says) VALUES(?,?,?,?,?,?)",
                (event_id, post["source"], post["source_id"], post.get("url") or "", post["posted_at"], says))


def _say(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def save(con, post, ext, plan, spot):
    """Store a notice, or apply it to the event it is about. -> (event id or None, reason when nothing was stored)"""
    import pipeline as p
    sub, typed, at = ext.get("sub_category"), post["source"] in TYPED, p.parse_time(post["posted_at"]).isoformat()
    spot = {k: spot.get(k) for k in ("scope", "line_id", "route_no", "from_stop", "to_stop", "train_no", "place", "lat", "lon", "radius_m")}
    spot["scope"] = spot["scope"] or "point"
    day = p._day(at)
    live = [dict(r) for r in con.execute("SELECT * FROM planned_events WHERE status IN ('planned', 'review', 'cancelled') ORDER BY id DESC")]
    live = [e for e in live if _same_problem(e, sub, spot) and (e["end_date"] or e["start_date"] or (e["announced_at"] >= p._since(days=UNDATED_DAYS) and "9")) and
            ((e["end_date"] or e["start_date"] or "9") >= day)]
    start, end = plan["start"], plan["end"]
    iso = lambda d: d.isoformat() if d else None

    if plan["what"] in ("cancelled", "moved"):
        open_ = [e for e in live if e["status"] != "cancelled"]
        if plan["what"] == "cancelled" and start:       # it names the day that is called off
            open_ = [e for e in open_ if not e["start_date"] or _overlap(e, start, end)]
        if len(open_) == 1 and not typed:
            ev = open_[0]
            if ev["announced_at"] > at:
                return ev["id"], None                   # an older post read late does not undo a newer one
            _add_source(con, ev["id"], post, plan["what"])
            if plan["what"] == "cancelled":
                _write(con, ev, at, "Called off", post, status="cancelled", note="A later notice says it was called off")
            elif start:
                _write(con, ev, at, f"Moved from {_say(ev['start_date'])} to {_say(iso(start))}" if ev["start_date"] else f"Date given: {_say(iso(start))}", post,
                       start_date=iso(start), end_date=iso(end), status="planned", note=None)
            else:
                _write(con, ev, at, "Postponed, new date not clear", post, start_date=None, end_date=None, status="review", note=plan["why"])
            return ev["id"], None
        if plan["what"] == "cancelled":
            return None, "Says a plan was called off, but a typed report cannot change one" if typed and open_ else \
                "Says a plan was called off, but it fits more than one" if open_ else "Says a plan was called off, but none like it is stored"
        if len(open_) > 1 or typed and open_:
            return None, "Says a plan was moved, but it is not clear which one, or the report was typed"
        # a postponed plan we never heard of: with its new date it is simply a plan

    cand = [e for e in live if e["status"] != "cancelled" or not start or e["updated_at"] and _last_at(con, e["id"]) < at]
    ev = next((e for e in cand if start and e["start_date"] and _overlap(e, start, end)), None) \
        or next((e for e in cand if e["status"] == "review" or not start and e["status"] == "planned"), None)
    if ev:
        _add_source(con, ev["id"], post, "plan")
        if not start or typed or at < ev["announced_at"]:
            return ev["id"], None                       # it adds a source, not a date
        s, e2 = iso(start), iso(end)
        if ev["status"] in ("review", "cancelled"):
            what = f"Date given: {_say(s)}" if ev["status"] == "review" else f"Announced again for {_say(s)}"
            _write(con, ev, at, what, post, start_date=s, end_date=e2, status="planned", note=None)
        elif e2 and e2 != ev["end_date"] and s <= ev["start_date"] or s < ev["start_date"]:
            _write(con, ev, at, "Dates changed: " + _span(ev["start_date"], ev["end_date"]) + " to " + _span(min(s, ev["start_date"]), e2 or ev["end_date"]), post,
                   start_date=min(s, ev["start_date"]), end_date=e2 or ev["end_date"])
        return ev["id"], None

    # another date at the same place may be a second closure or a changed one: both are kept, and a person is told
    other = next((e for e in live if start and e["status"] == "planned"), None)
    status, note = ("review", plan["why"]) if not start else ("review", "Typed by a person. No published notice says it yet") if typed else \
        ("planned", f"Another notice for this place gives {_span(other['start_date'], other['end_date'])}" if other else None)
    s = tx.SUBS[sub]
    cur = con.execute("INSERT INTO planned_events(main_category, sub_category, category, place, lat, lon, radius_m, scope, line_id, route_no, from_stop, to_stop, train_no, "
                      "long_distance, summary, announced_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (s["main"], sub, s["old"], *(spot[k] for k in ("place", "lat", "lon", "radius_m", "scope", "line_id", "route_no", "from_stop", "to_stop", "train_no")),
                       ext.get("long_distance") or 0, (ext.get("summary") or post["text"])[:120], at))
    ev = dict(con.execute("SELECT * FROM planned_events WHERE id=?", (cur.lastrowid,)).fetchone())
    _add_source(con, ev["id"], post, "plan")
    _write(con, ev, at, "Announced" if status == "planned" else "Announced, waiting for a person", post, start_date=iso(start), end_date=iso(end), status=status, note=note)
    return ev["id"], None


def _last_at(con, event_id):
    return con.execute("SELECT max(at) FROM planned_history WHERE event_id=?", (event_id,)).fetchone()[0] or ""


def _span(a, b):
    return _say(a) + (f" to {_say(b)}" if b and b != a else "") if a else "no date"


def confirm(con, inc_id, post):
    """A report of the day itself made or joined incident `inc_id`: if it had been announced, link the two. -> event id or None"""
    import pipeline as p
    if post["source"] == "demo" or post.get("is_test"):
        return None
    inc = dict(con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone())
    if inc["sub_category"] not in CAN and not inc["train_no"] or inc["review_status"] in ("rejected", "merged") or inc["status"] in ("resolved", "potentially_resolved"):
        return None
    day = p._day(post["posted_at"])
    for ev in con.execute("SELECT * FROM planned_events WHERE status='planned' AND start_date <= ? ORDER BY start_date DESC", (day,)).fetchall():
        ev = dict(ev)
        if day <= _until(ev) and _same_problem(ev, inc["sub_category"], inc):
            _write(con, ev, p.parse_time(post["posted_at"]).isoformat(), "Reported as happening", post, status="happened", incident_id=inc_id, note=None)
            return ev["id"]
    return None


def follow(con, inc_id, merged_into=None):
    """A reviewer merged or rejected an incident that had been announced: the link follows the merge; a rejected one did not happen."""
    import pipeline as p
    if merged_into:
        con.execute("UPDATE planned_events SET incident_id=? WHERE incident_id=?", (merged_into, inc_id))
        return
    for ev in con.execute("SELECT * FROM planned_events WHERE incident_id=? AND status='happened'", (inc_id,)).fetchall():
        _write(con, dict(ev), p.now_iso(), f"Incident #{inc_id} was rejected by a reviewer", actor="reviewer", status="planned", incident_id=None)


def _until(ev):
    return ev["end_date"] or (date.fromisoformat(ev["start_date"]) + timedelta(days=OPEN_DAYS)).isoformat()


def relisted(con, source_id):
    """The railway record of a day lists again, on that day, a train announced earlier: read it once more, now as something that happened."""
    import pipeline as p
    if con.execute("SELECT 1 FROM planned_sources s JOIN planned_events e ON e.id=s.event_id WHERE s.source='railway' AND s.source_id=? AND e.status='planned' AND e.start_date <= ?",
                   (source_id, p.today().isoformat())).fetchone():
        con.execute("UPDATE raw_posts SET processed=0, posted_at=? WHERE source='railway' AND source_id=?", (p.now_iso(), source_id))


# ---------------------------------------------------------------- reading the register
def _label(ev, today):
    if ev["status"] == "happened":
        return "Happened"
    if ev["status"] == "cancelled":
        return "Called off"
    if not ev["start_date"]:
        return "Date not clear"
    if ev["start_date"] > today:
        return "Planned"
    if ev["start_date"] == today:
        return "Planned for today, not yet confirmed"
    return f"Planned from {_say(ev['start_date'])}, not yet confirmed"


def _full(con, ev, until):
    ev["sources"] = [dict(r) for r in con.execute(
        "SELECT s.source, s.url, s.posted_at, s.says, r.text FROM planned_sources s LEFT JOIN raw_posts r ON r.source=s.source AND r.source_id=s.source_id "
        "WHERE s.event_id=? AND s.posted_at <= ? ORDER BY s.posted_at", (ev["id"], until))]
    ev["history"] = [dict(r) for r in con.execute("SELECT at, what, start_date, end_date, status, actor FROM planned_history WHERE event_id=? AND at <= ? ORDER BY at, id", (ev["id"], until))]
    ev["category_label"] = tx.label(ev["sub_category"])
    import notices
    ev["notice"] = notices.details(con, ev["sources"], ev["start_date"], ev["end_date"])      # who ordered it and what to do instead
    return ev


def listing(con, on=None):
    """The upcoming events, soonest first, as they stood on Chennai date `on` (default today). Never incidents, never counted as such."""
    import pipeline as p
    today, until, out, waiting = on or p.today().isoformat(), p._until(on).isoformat(), [], 0
    for r in con.execute("SELECT * FROM planned_events WHERE announced_at <= ?", (until,)).fetchall():
        ev = dict(r)
        was = con.execute("SELECT * FROM planned_history WHERE event_id=? AND at <= ? ORDER BY at DESC, id DESC LIMIT 1", (ev["id"], until)).fetchone()
        if not was:
            continue
        ev.update({k: was[k] for k in ("start_date", "end_date", "status", "incident_id")})
        if ev["status"] == "review":
            waiting += ev["announced_at"] >= (p._until(on) - timedelta(days=UNDATED_DAYS)).isoformat()
            continue
        if ev["status"] not in ("planned", "cancelled") or not ev["start_date"] or _until(ev) < today:
            continue
        if ev["status"] == "cancelled" and ev["start_date"] < today:
            continue                                    # a called-off plan is shown until its day, so nobody waits for it
        _full(con, ev, until)
        if ev["long_distance"] and all(s["source"] == "railway" for s in ev["sources"]):
            continue                                    # long-distance trains known only from the railway record are left out, as in the incidents
        ev["label"] = _label(ev, today)
        out.append(ev)
    out.sort(key=lambda e: (e["start_date"], e["place"] or ""))
    return {"events": out, "waiting_for_review": waiting}


def for_incident(con, inc_id):
    """The plan an incident was announced as, for its details; None when nobody announced it."""
    r = con.execute("SELECT * FROM planned_events WHERE incident_id=? AND status='happened' ORDER BY id LIMIT 1", (inc_id,)).fetchone()
    if not r:
        return None
    ev = _full(con, dict(r), "9999")
    return {k: ev[k] for k in ("id", "start_date", "end_date", "announced_at", "sources", "history")}


def queue(con):
    """What a person must settle: notices with an unclear date, and typed ones."""
    import pipeline as p
    rows = con.execute("SELECT * FROM planned_events WHERE status='review' AND announced_at >= ? ORDER BY announced_at DESC", (p._since(days=UNDATED_DAYS),)).fetchall()
    return [_full(con, dict(r), "9999") for r in rows]


def act(con, event_id, action, actor, start=None, end=None, reason=""):
    """A reviewer sets the dates, calls the plan off, or removes a notice that is none."""
    import pipeline as p
    actor, reason = (actor or "").strip(), (reason or "").strip()
    if not actor:
        raise ValueError("Reviewer name is required.")
    r = con.execute("SELECT * FROM planned_events WHERE id=?", (event_id,)).fetchone()
    if not r:
        raise ValueError("Notice not found.")
    ev, why = dict(r), f": {reason}" if reason else ""
    if ev["status"] == "happened":
        raise ValueError(f"This already happened: see incident #{ev['incident_id']}.")
    if action == "set_dates":
        try:
            a = date.fromisoformat(start or "").isoformat()
            b = date.fromisoformat(end).isoformat() if end else None
        except ValueError:
            raise ValueError("Give the start date as YYYY-MM-DD.")
        if b and b < a:
            raise ValueError("The end date is before the start date.")
        _write(con, ev, p.now_iso(), f"Dates set by a reviewer: {_span(a, b)}{why}", actor=actor, start_date=a, end_date=b, status="planned", note=None)
    elif action == "cancel":
        _write(con, ev, p.now_iso(), f"Called off, by a reviewer{why}", actor=actor, status="cancelled", note="Called off, says a reviewer")
    elif action == "dismiss":
        if not reason:
            raise ValueError("A reason is required to remove a notice.")
        _write(con, ev, p.now_iso(), f"Removed by a reviewer{why}", actor=actor, status="dismissed")
    else:
        raise ValueError("Unknown action. Use set_dates, cancel or dismiss.")
    con.commit()
    return {"id": event_id, "action": action}
