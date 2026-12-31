"""
What an official decides about an incident (B4): the priority, category, place, description and agency; proof from a site visit; quick fix or long-term;
and how far the work is.

The official has the last word. Each change keeps the original, who, when and why, and `hold` puts it back after every automatic update, so a later fetch
never overwrites it. The program only suggests. Photos are stored beside the database in proof/ (never in git), without the data hidden in them.
"""
import base64, io, json, os, re, uuid
import pipeline as p
import taxonomy as tx
import cma

FIELDS = {"priority": "Priority", "category": "Category", "place": "Place", "description": "Description", "agency": "Send to", "term": "Quick fix or long-term", "nature": "Planned or not", "spot": "Exact spot"}
LEVELS = ("Critical", "High", "Medium", "Low")
TERMS = {"quick": "Quick fix", "long": "Long-term"}
NATURES = {"notice": "Official notice (planned)", "problem": "Reported problem (not planned)"}
STEPS = ("New", "Confirmed", "Site visited", "Solution planned", "Closed")
PLANNING = tx.PLANNING
AGENCIES = ("MTC", PLANNING, "CMRL", "Southern Railway", "GCTP", "Traffic Police of that area", "GCC", "Local body", "State Highways", "NHAI")
NOT_KNOWN = "Not known yet"
TO_PLANNING = ("bus_low_frequency", "bus_stop", "bus_route_change")
MAX_PHOTO, MAX_PHOTOS, MAX_SIDE, MAX_PIXELS = 12_000_000, 5, 2000, 60_000_000


class ActionError(ValueError):
    pass


def init(con):
    """Additive and safe to run again. The new agency of three kinds of bus problem is filled in once, when these tables are first made."""
    first = not con.execute("SELECT 1 FROM sqlite_master WHERE name='official_changes'").fetchone()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS official_changes(id INTEGER PRIMARY KEY, incident_id INTEGER, field TEXT, original TEXT, value TEXT, cols TEXT, before TEXT,
        actor TEXT, at TEXT, reason TEXT);
    CREATE INDEX IF NOT EXISTS ix_official_changes ON official_changes(incident_id, field);
    CREATE TABLE IF NOT EXISTS proof(id INTEGER PRIMARY KEY, incident_id INTEGER, file TEXT, note TEXT, lat REAL, lon REAL, point_from TEXT, actor TEXT, at TEXT);
    CREATE INDEX IF NOT EXISTS ix_proof ON proof(incident_id);
    CREATE TABLE IF NOT EXISTS work_steps(id INTEGER PRIMARY KEY, incident_id INTEGER, step TEXT, actor TEXT, at TEXT, note TEXT);
    CREATE INDEX IF NOT EXISTS ix_work_steps ON work_steps(incident_id);
    """)
    if first:
        q = ",".join("?" * len(TO_PLANNING))
        con.execute(f"UPDATE tax_subs SET authority=? WHERE id IN ({q}) AND authority='MTC'", (PLANNING, *TO_PLANNING))
        con.execute(f"UPDATE incidents SET authority=? WHERE sub_category IN ({q}) AND authority='MTC'", (PLANNING, *TO_PLANNING))


# ---------------------------------------------------------------- the official's changes
def held(con, inc_id):
    """The changes in force: {field: row}. A field given back to the program is not in it."""
    out = {}
    for r in con.execute("SELECT * FROM official_changes WHERE incident_id=? ORDER BY id", (inc_id,)):
        out.pop(r["field"], None)                              # the newest last, so of a place and a site-visit point the later one counts
        if r["value"] is not None:
            out[r["field"]] = dict(r)
    return out


def hold(con, inc_id):
    """Put the official's values back. Called after everything that updates an incident by itself."""
    want = {}
    for r in held(con, inc_id).values():
        want.update(json.loads(r["cols"] or "{}"))
    if want:
        now = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
        if now and any(now[k] != v for k, v in want.items()):
            con.execute(f"UPDATE incidents SET {', '.join(k + '=?' for k in want)} WHERE id=?", (*want.values(), inc_id))


def hold_all(con):
    for r in con.execute("SELECT DISTINCT incident_id FROM official_changes").fetchall():
        hold(con, r[0])


def level(con, inc_id):
    r = con.execute("SELECT value FROM official_changes WHERE incident_id=? AND field='priority' ORDER BY id DESC LIMIT 1", (inc_id,)).fetchone()
    return r and r["value"]


def record(con, inc_id, field, original, value, cols, before, actor, reason):
    """`cols`: the columns to hold. `before`: what they were, so an undo gives them back."""
    con.execute("INSERT INTO official_changes(incident_id, field, original, value, cols, before, actor, at, reason) VALUES(?,?,?,?,?,?,?,?,?)",
                (inc_id, field, original, value, json.dumps(cols), json.dumps(before), actor, p.now_iso(), reason or None))


CATEGORY_COLS = ("category", "main_category", "sub_category", "kind", "long_distance")
PLACE_COLS = ("place", "lat", "lon", "radius_m", "scope", "line_id", "from_stop", "to_stop")
SPOT_COLS = ("lat", "lon", "radius_m", "scope")


def _incident(con, inc_id, actor):
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not (actor or "").strip():
        raise ActionError("Your name is required.")
    if not inc:
        raise ActionError("Incident not found.")
    if inc["review_status"] == "merged":
        raise ActionError(f"Incident #{inc_id} was joined to #{inc['merged_into']}; change that one.")
    return inc


def change(con, inc_id, field, value, actor, reason):
    """One change by an official. An empty value gives the field back to the program."""
    import review
    actor, reason, value = (actor or "").strip(), (reason or "").strip(), (value or "").strip()
    inc = _incident(con, inc_id, actor)
    if field not in FIELDS:
        raise ActionError("That cannot be changed here.")
    if not reason:
        raise ActionError("Say why, in a few words. It is kept with the change.")
    if not value:
        return _undo(con, inc, field, actor, reason)
    if field in ("category", "place"):                         # the same path as the review page: it is checked again after it
        try:
            review.act(con, inc_id, "correct", actor, reason, **{field: value})
        except review.ReviewError as e:
            raise ActionError(str(e))
        return
    if field == "spot":
        raise ActionError("The exact spot comes from a site visit: add it as proof.")
    if field == "priority":
        if value not in LEVELS:
            raise ActionError("Choose Critical, High, Medium or Low.")
        import severity
        was, cols = severity.work_out(con, inc)["band"], {}
    elif field == "description":
        if len(value) > 1000:
            raise ActionError("Keep the description under 1,000 letters.")
        was, cols = _description(con, inc), {"summary": value}
    elif field == "agency":
        if value not in options(con, inc)["agencies"]:
            raise ActionError("Choose an agency from the list.")
        was, cols = suggest(con, dict(inc))["agency"], {"authority": value}
    elif field == "nature":
        if value not in NATURES:
            raise ActionError("Choose official notice or reported problem.")
        import notices
        was, cols = notices.by_id(con, inc_id)["nature"], {}
    else:
        if value not in TERMS:
            raise ActionError("Choose quick fix or long-term.")
        was, cols = TERMS[suggest_term(con, inc)["term"]], {}
    record(con, inc_id, field, was, value, cols, {k: inc[k] for k in cols}, actor, reason)
    _after(con, inc_id, field, actor, reason, was, value)


def _undo(con, inc, field, actor, reason):
    now = held(con, inc["id"]).get(field)
    if not now:
        raise ActionError("There is no change to take back.")
    first = now                                                # the oldest change since the last time it was taken back knows the original
    for r in con.execute("SELECT * FROM official_changes WHERE incident_id=? AND field=? ORDER BY id DESC", (inc["id"], field)):
        if r["value"] is None:
            break
        first = dict(r)
    before = json.loads(first["before"] or "{}")
    if before:
        con.execute(f"UPDATE incidents SET {', '.join(k + '=?' for k in before)} WHERE id=?", (*before.values(), inc["id"]))
    if field == "priority":                                    # the peak was the official's level: it is worked out again
        con.execute("UPDATE incidents SET peak_severity=NULL WHERE id=?", (inc["id"],))
    record(con, inc["id"], field, now["value"], None, {}, {}, actor, reason)
    if field in ("category", "place", "spot", "agency"):
        _reroute(con, inc["id"])
    if field in ("category", "place"):                         # what was checked was the other category or place
        con.execute("UPDATE incidents SET verification='pending', verified_n=NULL, verified_at=NULL WHERE id=? AND COALESCE(review_status, '') != 'rejected'", (inc["id"],))
    # the review page's "correct" is what lets a closed date follow a category or place
    _after(con, inc["id"], field, actor, reason, now["value"], first["original"], "correct" if field in ("category", "place") else None)


def _reroute(con, inc_id):
    i = con.execute("SELECT sub_category, lat, lon FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if i["sub_category"]:
        con.execute("UPDATE incidents SET authority=? WHERE id=?", (p.authority_of(i["sub_category"], i["lat"], i["lon"]), inc_id))


def _after(con, inc_id, field, actor, reason, was, now, action=None):
    import review
    st = con.execute("SELECT review_status FROM incidents WHERE id=?", (inc_id,)).fetchone()[0] or "pending"
    con.execute("UPDATE incidents SET updated_at=? WHERE id=?", (p.now_iso(), inc_id))
    p.rescore(con, inc_id)
    review._log(con, inc_id, actor, action or f"set_{field}", st, st, reason, {field: [was, now]})
    con.commit()


def _description(con, inc):
    r = con.execute("SELECT en FROM incident_details WHERE incident_id=?", (inc["id"],)).fetchone()
    return (r and r["en"]) or inc["summary"]


# ---------------------------------------------------------------- who should act
_DRIVING = re.compile(r"\b(rash|reckless|harsh|over[- ]?speed\w*|rude\w*|abus\w+|misbehav\w+|ill[- ]?treat\w*|(did ?n.t|does ?n.t|do not|did not|without|refus\w+ to) stop\w*|skip\w* (the )?stops?)\b"
                      r"|அநாகரிக|அவமரியாதை|தகாத வார்த்தை|நிற்காமல்|அதிவேக", re.I)
_CREW = re.compile(r"driver|conductor|crew|staff|ஓட்டுநர்|நடத்துநர்|டிரைவர்|கண்டக்டர்", re.I)
_OWNER = (("NHAI", re.compile(r"\bNHAI\b|National Highways Authority|தேசிய நெடுஞ்சாலை", re.I)), ("State Highways", re.compile(r"\bState Highways?\b|\bHighways Department\b|நெடுஞ்சாலைத்துறை|மாநில நெடுஞ்சாலை", re.I)))


def _texts(con, inc_id):
    return [r[0] or "" for r in con.execute("SELECT text FROM incident_reports WHERE incident_id=? AND source != 'tomtom'", (inc_id,))]


def suggest(con, inc, where=None):
    """-> {"agency", "note", "why"}. `where`: the ward of the spot (roads.for_incident), when it is known. An agency is named only when it is known."""
    sub, texts = inc["sub_category"] or tx.FROM_OLD.get(inc["category"]), None
    main, who = tx.main_of(sub), tx.SUBS[sub]["authority"] if sub in tx.SUBS else None
    out = lambda agency, why, note=None: {"agency": agency, "note": note, "why": why}
    if main == "mtc_bus":
        texts = _texts(con, inc["id"])
        crew = any(_DRIVING.search(t) and _CREW.search(t) for t in texts)
        if sub == "bus_staff_fare" or crew:
            return out("MTC", "Behaviour of the driver or conductor, harsh driving, fares and tickets go to MTC", "for enquiry")
    if main in ("mtc_bus", "metro", "suburban"):
        return out(who, "Frequency, stops, routes and connections go to CUMTA planning" if who == PLANNING else f"{tx.MAIN_LABEL.get(main, 'This service')} is run by {who}" if who == tx.AGENCY_OF.get(main) else "The agency set for this category")
    if who not in ("GCC", "GCTP"):
        return out(who if who and who != tx.NO_AGENCY else NOT_KNOWN, "No agency is set for this category" if not who or who == tx.NO_AGENCY else "The agency set for this category")
    known = where if where and where.get("known") else {}
    city = inc["lat"] is not None and cma.in_city(inc["lat"], inc["lon"])
    if who == "GCTP":
        note = known.get("police") and f"{known['police']} area"
        return out("GCTP", "Traffic, signals and parking go to the Traffic Police of that area", note) if city else \
            out("Traffic Police of that area", "Outside Chennai city, and the name of the office is not settled yet", note or (inc["place"] and f"{inc['place']} area")) if inc["lat"] is not None else \
            out(NOT_KNOWN, "The place is not known, so the office is not known")
    texts = texts or _texts(con, inc["id"])
    for name, rx in _OWNER:
        if any(rx.search(t) for t in texts):
            return out(name, f"{name} is named in the reports")
    if city or known.get("body") == "Chennai Corporation":
        return out("GCC", "Inside the Chennai Corporation. Who owns the road itself is not recorded: it can also be State Highways or NHAI")
    if known.get("body"):
        return out("Local body", "From the ward map. Who owns the road itself is not recorded", known["body"])
    return out(NOT_KNOWN, "Outside Chennai city, and neither the local body nor the owner of the road is known")


_LONG = {"bus_low_frequency": "more buses need planning", "metro_low_frequency": "more trains need planning", "suburban_low_frequency": "more trains need planning", "bus_route_change": "a route needs planning",
         "footpath": "a footpath has to be built or repaired", "metro_parking": "parking and connections need planning"}


def suggest_term(con, inc):
    sub = inc["sub_category"] or tx.FROM_OLD.get(inc["category"])
    if sub in _LONG:
        return {"term": "long", "why": _LONG[sub]}
    if sub in ("waterlogging", "congestion", "bus_overcrowding", "metro_overcrowding", "suburban_overcrowding"):
        days = con.execute("SELECT count(DISTINCT date(posted_at, '+330 minutes')) FROM incident_reports WHERE incident_id=? AND source != 'tomtom'", (inc["id"],)).fetchone()[0]
        if days >= 3:
            return {"term": "long", "why": f"reported on {days} different days"}
    return {"term": "quick", "why": "one repair or one action can end it"}


# ---------------------------------------------------------------- proof from a site visit
def folder():
    return os.path.join(os.path.dirname(os.path.abspath(p.DB)), "proof")


def _gps(img):
    """(lat, lon) hidden in a photo, or None."""
    try:
        g = img.getexif().get_ifd(0x8825)
        deg = lambda v: float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
        lat, lon = deg(g[2]) * (-1 if g.get(1) == "S" else 1), deg(g[4]) * (-1 if g.get(3) == "W" else 1)
        return (lat, lon) if (lat or lon) and lat == lat and lon == lon else None
    except Exception:
        return None


def clean_photo(data):
    """-> (JPEG bytes without any hidden data, the point the photo was taken at or None). The picture is drawn again, so nothing else of the file is kept."""
    from PIL import Image, ImageOps
    if len(data) > MAX_PHOTO:
        raise ActionError("A photo can have at most 12 MB.")
    try:
        img = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if img.width * img.height > MAX_PIXELS:
            raise ActionError("That photo is too large.")
        at = _gps(img)
        img = ImageOps.exif_transpose(img).convert("RGB")
    except ActionError:
        raise
    except Exception:
        raise ActionError("That file is not a photo this page can read. Use JPG, PNG or WebP.")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    fresh = Image.new("RGB", img.size); fresh.paste(img)
    out = io.BytesIO(); fresh.save(out, "JPEG", quality=88)
    return out.getvalue(), at


def add_proof(con, inc_id, actor, note="", photos=(), lat=None, lon=None):
    """Photos (base64), a note and the point of a site visit. A point typed or taken from the phone counts before the one in a photo."""
    actor, note = (actor or "").strip(), (note or "").strip()[:2000]
    inc = _incident(con, inc_id, actor)
    if len(photos) > MAX_PHOTOS:
        raise ActionError(f"At most {MAX_PHOTOS} photos at a time.")
    if (lat is None) != (lon is None):
        raise ActionError("Give both numbers of the point.")
    if not photos and not note and lat is None:
        raise ActionError("Add a photo, a note or the exact point.")
    files, point, src = [], (lat, lon) if lat is not None else None, "entered" if lat is not None else None
    for b in photos:
        if len(b) > MAX_PHOTO * 4 // 3 + 200:
            raise ActionError("A photo can have at most 12 MB.")
        try:
            raw = base64.b64decode(b.split(",", 1)[-1], validate=True)
        except ValueError:
            raise ActionError("A photo did not arrive whole. Try again.")
        data, at = clean_photo(raw)
        files.append(data)
        if at and not point and cma.inside(*at):               # a photo taken elsewhere says nothing about this place
            point, src = at, "photo"
    if point and not cma.inside(*point):
        raise ActionError("That point is outside the Chennai Metropolitan Area.")
    lat, lon = (round(point[0], 6), round(point[1], 6)) if point else (None, None)
    now, names = p.now_iso(), []
    if files:
        os.makedirs(folder(), exist_ok=True)
    try:
        for data in files:
            names.append(f"{uuid.uuid4().hex}.jpg")
            with open(os.path.join(folder(), names[-1]), "wb") as f:
                f.write(data)
        for n, name in enumerate(names or [None]):
            con.execute("INSERT INTO proof(incident_id, file, note, lat, lon, point_from, actor, at) VALUES(?,?,?,?,?,?,?,?)",
                        (inc_id, name, (note or None) if n == 0 else None, *((lat, lon, src) if n == 0 else (None, None, None)), actor, now))
        if point:
            cols = {"lat": lat, "lon": lon, "radius_m": 50, "scope": "point"}
            record(con, inc_id, "spot", f"{inc['lat']:.5f}, {inc['lon']:.5f}" if inc["lat"] is not None else "No point", f"{lat:.5f}, {lon:.5f}", cols, {k: inc[k] for k in SPOT_COLS}, actor, "Site visit")
            hold(con, inc_id)
            if "agency" not in held(con, inc_id):
                _reroute(con, inc_id)
        if STEPS.index(step_of(con, inc)) < STEPS.index("Site visited"):
            _put_step(con, inc_id, "Site visited", actor, "Proof added")
        _after(con, inc_id, "proof", actor, note[:200], None, f"{len(names)} photo(s)" + (", exact point" if point else ""))
    except Exception:
        con.rollback()
        for name in names:                                     # nothing half saved
            try: os.remove(os.path.join(folder(), name))
            except OSError: pass
        raise


def photo(con, name):
    """The path of a stored photo. Only names in the table are served."""
    r = con.execute("SELECT file FROM proof WHERE file=?", (name,)).fetchone()
    path = r and os.path.join(folder(), r["file"])
    return path if path and os.path.exists(path) else None


# ---------------------------------------------------------------- how far the work is
def _put_step(con, inc_id, step, actor, note=None):
    con.execute("INSERT INTO work_steps(incident_id, step, actor, at, note) VALUES(?,?,?,?,?)", (inc_id, step, actor, p.now_iso(), note or None))


def step_of(con, inc):
    r = con.execute("SELECT step FROM work_steps WHERE incident_id=? ORDER BY id DESC LIMIT 1", (inc["id"],)).fetchone()
    return r["step"] if r else {"confirmed": "Confirmed", "resolved": "Closed"}.get(inc["review_status"], "New")


def set_step(con, inc_id, step, actor, note=""):
    """Confirmed and Closed are the reviewer's Confirm and Mark resolved: one decision, not two."""
    import review
    inc = _incident(con, inc_id, actor)
    if step not in STEPS[1:]:
        raise ActionError("Unknown step.")
    now = step_of(con, inc)
    if step == now:
        raise ActionError(f"It is already at \"{step}\".")
    if inc["review_status"] == "rejected" and step != "Confirmed":
        raise ActionError("This incident was rejected. Confirm it first.")
    if now == "Closed" and step != "Confirmed":
        raise ActionError("This incident is closed. Confirm it again to open it.")
    if step in ("Confirmed", "Closed"):
        review.act(con, inc_id, "confirm" if step == "Confirmed" else "resolve", actor, note)
        return
    _put_step(con, inc_id, step, actor.strip(), (note or "").strip()[:500])
    _after(con, inc_id, "step", actor.strip(), note, now, step)


def steps(con, inc):
    """Every step with the date it was reached last. "New" is the first report."""
    done = {"New": {"at": inc["first_seen"], "actor": None, "note": None}}
    for r in con.execute("SELECT step, actor, at, note FROM work_steps WHERE incident_id=? ORDER BY id", (inc["id"],)):
        done[r["step"]] = {k: r[k] for k in ("at", "actor", "note")}
    now = step_of(con, inc)
    if now not in done:                                        # confirmed or closed before the steps existed
        done[now] = {"at": inc["reviewed_at"], "actor": inc["reviewed_by"], "note": None}
    past = STEPS.index(now)
    return [{"step": s, "now": s == now, **(done[s] if s in done and n <= past else {"at": None, "actor": None, "note": None})} for n, s in enumerate(STEPS)]


# ---------------------------------------------------------------- for the pages
def view(con, inc, where=None):
    """What the official decided, with the suggestions where nothing was decided."""
    h = held(con, inc["id"])
    s, t = suggest(con, inc, where), suggest_term(con, inc)
    a, term = h.get("agency"), h.get("term")
    return {"agency": a["value"] if a else s["agency"], "agency_note": None if a and a["value"] != s["agency"] else s["note"], "agency_why": s["why"], "agency_suggested": s["agency"], "agency_set": bool(a),
            "term": term["value"] if term else t["term"], "term_why": t["why"], "term_suggested": t["term"], "term_set": bool(term),
            "step": step_of(con, inc),
            "changes": {f: {"label": FIELDS[f], "value": show(f, r["value"]), "original": show(f, r["original"]), "actor": r["actor"], "at": r["at"], "reason": r["reason"]} for f, r in h.items()}}


def show(field, v):
    return tx.label(v) if field == "category" and v in tx.SUBS else TERMS.get(v, v) if field == "term" else NATURES.get(v, v) if field == "nature" else v


def options(con, inc):
    import roads
    try: body = (roads.for_incident(con, dict(inc)) or {}).get("body")
    except Exception: body = None
    return {"agencies": [*AGENCIES, *([body] if body and body not in AGENCIES and body != "Chennai Corporation" else [])], "levels": LEVELS, "terms": TERMS, "natures": NATURES,
            "categories": [{"id": s["id"], "label": tx.label(s["id"])} for m in tx.mains() for s in tx.subs_of(m["id"])],
            "places": sorted({g["name"] for g in p.GAZ.places})}


def full(con, inc_id):
    """Everything the "Action" part of an incident needs."""
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not inc:
        return None
    history = [{**dict(r), "label": FIELDS.get(r["field"], r["field"]), "value": show(r["field"], r["value"]), "original": show(r["field"], r["original"])}
               for r in con.execute("SELECT field, original, value, actor, at, reason FROM official_changes WHERE incident_id=? ORDER BY id DESC", (inc_id,))]
    return {"steps": steps(con, inc), "history": history, "options": options(con, inc),
            "proof": [dict(r) for r in con.execute("SELECT id, file, note, lat, lon, point_from, actor, at FROM proof WHERE incident_id=? ORDER BY id DESC", (inc_id,))]}
