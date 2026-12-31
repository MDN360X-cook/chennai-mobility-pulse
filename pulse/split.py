"""
Taking one wrong report out of an incident (B10b): it becomes an incident of its own, moves to another one, or is set aside as no mobility problem.
Both incidents are worked out again from the reports they hold, so nothing of the removed report stays in the old one. It can be undone.

The reports are remembered as "different events" by their own keys, not by incident number: no later join, repair or re-read brings them together again.
The same for a piece of outside evidence that does not support an incident.
"""
import hashlib, json, re
from datetime import datetime, timedelta, timezone
import pipeline as p
import kept, publishers, same, story, trust, taxonomy as tx

MODES = {"separate": "a separate incident", "move": "moved to another incident", "not_mobility": "not a mobility problem"}


class SplitError(ValueError):
    pass


def init(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS taken_out(id INTEGER PRIMARY KEY, source TEXT, source_id TEXT, was_in INTEGER, went_to INTEGER, mode TEXT, report TEXT, before TEXT,
        actor TEXT, at TEXT, reason TEXT, undone_at TEXT);
    CREATE INDEX IF NOT EXISTS ix_taken_out ON taken_out(source, source_id);
    CREATE TABLE IF NOT EXISTS different_events(source TEXT, source_id TEXT, other_source TEXT, other_id TEXT, taken_id INTEGER, actor TEXT, at TEXT,
        PRIMARY KEY(source, source_id, other_source, other_id));
    CREATE TABLE IF NOT EXISTS not_support(incident_id INTEGER, key TEXT, name TEXT, actor TEXT, at TEXT, reason TEXT, PRIMARY KEY(incident_id, key));
    """)


# ---------------------------------------------------------------- never the same pair again
def keys_of(con, inc_id):
    return [(r[0], r[1]) for r in con.execute("SELECT source, source_id FROM incident_reports WHERE incident_id=?", (inc_id,))]


def apart(con, keys, inc_id):
    """Did a person say that one of these reports and one of this incident's reports are different events?"""
    return any(con.execute("SELECT 1 FROM different_events d JOIN incident_reports r ON r.incident_id=? AND (d.source=? AND d.source_id=? AND r.source=d.other_source AND r.source_id=d.other_id "
                           "OR d.other_source=? AND d.other_id=? AND r.source=d.source AND r.source_id=d.source_id) LIMIT 1", (inc_id, *k, *k)).fetchone() for k in keys)


def any_apart(con):
    return con.execute("SELECT 1 FROM different_events LIMIT 1").fetchone() is not None


def set_aside(con, source, source_id):
    """A person said this post is no mobility problem: reading it again does not make an incident of it."""
    return con.execute("SELECT 1 FROM taken_out WHERE source=? AND source_id=? AND mode='not_mobility' AND undone_at IS NULL", (source, source_id)).fetchone() is not None


def together(con, a, b):
    """A reviewer joined two incidents by hand: what was said before about their reports no longer holds."""
    A, B = keys_of(con, a), keys_of(con, b)
    for x, y in ((A, B), (B, A)):
        for k in x:
            con.executemany("DELETE FROM different_events WHERE source=? AND source_id=? AND other_source=? AND other_id=?", [(*k, *o) for o in y])


# ---------------------------------------------------------------- an incident, worked out again from its reports
def reread(text, a):
    """What was understood of one report, corrected where the glossary now knows better: a blockade by a protest was read as a diversion."""
    if not tx.PROTEST.search(story.own_words(text or "")):
        return a
    c = dict(a.get("claims") or {})
    if DEMAND.search(f"{a.get('cause') or ''} {c.get('cause') or ''}"):
        return {**a, "sub_category": tx.BLOCKADE}
    return {**a, "sub_category": tx.BLOCKADE, "cause": None, "summary": "Road blocked by a protest", "claims": {**c, "issue": "Road blocked by a protest", "cause": None}}


DEMAND = re.compile(r"\bdemand|\bseek|\bwant|\bask", re.I)


def reading_of(r):
    """-> (what was read of the report, by the rules)"""
    a = json.loads(r["analysis"] or "{}")
    return a, p.rule_extract(r["text"] or "")


def _place_of(r, a, fallback):
    said = str((a.get("claims") or {}).get("location") or "")
    g = p.GAZ.match(story.own_words(r["text"] or ""), fuzzy=False) or said and p.GAZ.match(said, fuzzy=False)
    return (g["name"], g["lat"], g["lon"], g["radius_m"]) if g else fallback


def rebuild(con, inc_id, opener=None, summary_gone=None):
    """Dates, counts, flags, cause, title, severity and status from the reports an incident holds now. `opener`: a report the kind and place are read from again."""
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    rows = [dict(r) for r in con.execute("SELECT * FROM incident_reports WHERE incident_id=? AND source != 'tomtom' ORDER BY posted_at, rowid", (inc_id,))]
    own = [r for r in rows if not story.is_comment(r["url"])] or rows
    read = [reading_of(r) for r in own]
    said = [a for a, _ in read]
    first_of = lambda k: next((a[k] for a in said if a.get(k)), None)
    at = [p.parse_time(r["posted_at"]) - timedelta(minutes=a.get("minutes_ago") or 0) for r, a in zip(own, said) if r["posted_at"]]
    new = {}
    if opener:
        a, rule = reading_of(opener)
        sub = a.get("sub_category") if a.get("sub_category") in tx.SUBS else rule["sub_category"] if rule["sub_category"] in tx.SUBS else tx.classify(a.get("summary") or "")[0]
        note = None if sub else "Taken out of another incident: the rules could not tell the kind of problem"
        sub = sub or tx.NOWHERE
        s = tx.SUBS[sub]
        place, lat, lon, radius = _place_of(opener, a, (inc["place"], inc["lat"], inc["lon"], inc["radius_m"]))
        new.update(category=s["old"], main_category=s["main"], sub_category=sub, category_note=note, place=place, lat=lat, lon=lon, radius_m=radius,
                   authority=p.authority_of(sub, lat, lon), kind=p.tr.kind_of(sub, opener["text"] or ""))
        summary_gone = summary_gone or inc["summary"]
    if at:
        crash = same.family(new.get("sub_category") or inc["sub_category"]) == "crash"      # over long before the news of it is
        new.update(first_seen=min(at).isoformat(), last_seen=max(t for t in at if not crash or t - min(at) <= timedelta(minutes=p.MERGE_WINDOW_MIN)).isoformat())
    flags = {k: any(bool((a.get("evidence") or r["evidence"]).get(k)) for a, r in read) for k in ("road_blocked", "vehicles_stuck", "injury")}
    flags["official_source"] = any(r["source"] == "official" for r in rows)
    if summary_gone is not None and (inc["summary"] == summary_gone or opener):
        new["summary"] = first_of("summary") or (own[0]["text"] or "")[:80] if own else inc["summary"]
    if all("start_date" in a for a in said):               # reports read before this was kept: the stored dates stand
        new.update(start_date=min((a["start_date"] for a in said if a["start_date"]), default=None), end_date=max((a["end_date"] for a in said if a["end_date"]), default=None))
    if inc["escalation"] and not (flags["road_blocked"] or flags["injury"]):
        new.update(escalation=None, escalated_at=None)
    new.update(flags=json.dumps(flags), cause=first_of("cause"), direction=first_of("direction"), language=first_of("language"), verification="pending", verify_reason=None,
               verify_confidence=None, verified_n=None, verified_at=None, evidence="[]", completeness=None, first_told=None, recirculated=0, peak_severity=None, updated_at=p.now_iso())
    con.execute(f"UPDATE incidents SET {', '.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), inc_id))
    for t in ("claim_checks", "incident_details"):         # both were made from all the reports together
        con.execute(f"DELETE FROM {t} WHERE incident_id=?", (inc_id,))
    import review
    review.relate(con, inc_id); p.recount(con, inc_id); p.refresh_status(con, inc_id); p.rescore(con, inc_id); p.log_evidence(con, inc_id); p.link_related(con, inc_id)


# ---------------------------------------------------------------- "Not this incident"
def _check(con, inc_id, actor):
    actor = (actor or "").strip()
    if not actor:
        raise SplitError("Reviewer name is required.")
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not inc:
        raise SplitError("Incident not found.")
    if inc["review_status"] == "merged":
        raise SplitError(f"Incident #{inc_id} was joined to #{inc['merged_into']}; act on that one.")
    return inc, actor


def _short(text):
    return story.own_words(text or "").strip().replace("\n", " ")[:90]


def take_out(con, inc_id, source, source_id, mode, actor, reason="", to=None):
    """Take one report out of an incident. -> {"went_to": incident id or None}"""
    import review
    inc, actor = _check(con, inc_id, actor)
    reason = (reason or "").strip()[:300]
    if mode not in MODES:
        raise SplitError("Choose what to do with the report.")
    r = con.execute("SELECT * FROM incident_reports WHERE incident_id=? AND source=? AND source_id=?", (inc_id, source, source_id)).fetchone()
    if not r:
        raise SplitError("That report is not in this incident any more.")
    r = dict(r)
    rest = [dict(x) for x in con.execute("SELECT * FROM incident_reports WHERE incident_id=? AND source != 'tomtom' AND NOT (source=? AND source_id=?) ORDER BY posted_at, rowid", (inc_id, source, source_id))]
    if not rest:
        raise SplitError("This is the only report of the incident, so it cannot be taken out. Reject the incident instead.")
    dst = None
    if mode == "move":
        dst = con.execute("SELECT * FROM incidents WHERE id=?", (to,)).fetchone() if to else None
        if not dst or dst["id"] == inc_id:
            raise SplitError("Give the number of another incident.")
        if dst["review_status"] in ("merged", "rejected"):
            raise SplitError(f"Incident #{dst['id']} was already {'joined to another' if dst['review_status'] == 'merged' else 'rejected'}.")
    own = [x for x in rest if not story.is_comment(x["url"])] or rest
    everything = sorted([*own, r], key=lambda x: x["posted_at"] or "")
    opened = everything[0] is r                             # the kind and the place of the incident were read from this report
    a = json.loads(r["analysis"] or "{}")
    before = {"from": _snapshot(con, inc_id), "to": _snapshot(con, dst["id"]) if dst else None}
    now = p.now_iso()

    con.execute("DELETE FROM different_events WHERE source=? AND source_id=? OR other_source=? AND other_id=?", (source, source_id) * 2) if mode == "move" else None
    tid = con.execute("INSERT INTO taken_out(source, source_id, was_in, mode, report, before, actor, at, reason) VALUES(?,?,?,?,?,?,?,?,?)",
                      (source, source_id, inc_id, mode, json.dumps(_kept(r, a)), json.dumps(before), actor, now, reason or None)).lastrowid
    con.executemany("INSERT OR REPLACE INTO different_events VALUES(?,?,?,?,?,?,?)", [(source, source_id, x["source"], x["source_id"], tid, actor, now) for x in rest])

    went = None
    if mode == "separate":
        better = reread(r["text"], a)
        went = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, scope, summary, review_status, updated_at, flags) VALUES(?,?,?,?,?,?,?,'point',?,'pending',?,'{}')",
                           (inc["category"], inc["place"], inc["lat"], inc["lon"], inc["radius_m"], r["posted_at"] or now, r["posted_at"] or now, better.get("summary") or _short(r["text"]), now)).lastrowid
        con.execute("UPDATE incident_reports SET incident_id=?, analysis=? WHERE source=? AND source_id=?", (went, json.dumps(better), source, source_id))
        rebuild(con, went, opener={**r, "analysis": json.dumps(better)})
    elif mode == "move":
        went = dst["id"]
        con.execute("UPDATE incident_reports SET incident_id=? WHERE source=? AND source_id=?", (went, source, source_id))
        rebuild(con, went)
    else:
        con.execute("DELETE FROM incident_reports WHERE source=? AND source_id=?", (source, source_id))
        post = con.execute("SELECT * FROM raw_posts WHERE source=? AND source_id=?", (source, source_id)).fetchone()
        why = f"Taken out of incident #{inc_id} by {actor}: not a mobility problem" + (f" ({reason})" if reason else "")
        if post:
            con.execute("UPDATE raw_posts SET reject_reason=? WHERE source=? AND source_id=?", (why, source, source_id))
            kept.keep(con, dict(post), "Set aside", why, {"_stored": True, "summary": a.get("summary")})
    rebuild(con, inc_id, opener=own[0] if opened else None, summary_gone=a.get("summary") or "")
    con.execute("UPDATE taken_out SET went_to=? WHERE id=?", (went, tid))
    if went:
        x, y = sorted((inc_id, went))
        con.execute("INSERT INTO maybe_same(a, b, answer, facts, at) VALUES(?,?,'different',?,?) ON CONFLICT(a, b) DO UPDATE SET answer='different', facts=excluded.facts", (x, y, f"{actor} took them apart", now))
    st = inc["review_status"] or "pending"
    details = {"taken": tid, "mode": mode, "went_to": went, "was_in": inc_id, "report": _short(r["text"]) if source != "youtube" else "a YouTube comment"}
    review._log(con, inc_id, actor, "split", st, st, reason, details)
    if went:
        review._log(con, went, actor, "split", "pending", "pending", reason, details)
    con.commit()
    return {"id": inc_id, "went_to": went, "taken": tid}


def _kept(r, a):
    """The report's row for the undo, without its text: that stays in raw_posts under its own time limit. A YouTube text may not be kept a second time."""
    if r["source"] == "youtube":
        a = {k: a.get(k) for k in ("status", "sub_category", "evidence", "minutes_ago")}
    return {**{k: r[k] for k in ("url", "author_hash", "posted_at", "image_url", "relation", "similarity", "is_test")}, "analysis": a}


COLUMNS = ("category", "main_category", "sub_category", "category_note", "kind", "place", "lat", "lon", "radius_m", "scope", "line_id", "from_stop", "to_stop", "authority", "first_seen", "last_seen", "flags",
           "summary", "cause", "direction", "language", "start_date", "end_date", "stays", "first_told", "recirculated", "escalation", "escalated_at")


def _snapshot(con, inc_id):
    r = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    return {k: r[k] for k in COLUMNS}


def undo(con, taken_id, actor, reason=""):
    """Put a report back where it was. -> the incidents that changed"""
    import review
    t = con.execute("SELECT * FROM taken_out WHERE id=?", (taken_id,)).fetchone()
    if not t or t["undone_at"]:
        raise SplitError("There is nothing to undo.")
    inc, actor = _check(con, t["was_in"], actor)
    row, before = json.loads(t["report"]), json.loads(t["before"])
    now, key = p.now_iso(), (t["source"], t["source_id"])
    if t["mode"] == "not_mobility":
        post = con.execute("SELECT text FROM raw_posts WHERE source=? AND source_id=?", key).fetchone()
        if not post:
            raise SplitError("The post is no longer stored, so it cannot be put back.")
        con.execute("INSERT OR IGNORE INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, image_url, analysis, relation, similarity, is_test) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t["was_in"], *key, (post["text"] or "")[:1000], row["url"], row["author_hash"], row["posted_at"], row["image_url"], json.dumps(row["analysis"]), row["relation"], row["similarity"], row["is_test"]))
        con.execute("DELETE FROM kept_posts WHERE source=? AND source_id=?", key)
        con.execute("UPDATE raw_posts SET reject_reason=NULL WHERE source=? AND source_id=?", key)
    else:
        now_in = con.execute("SELECT incident_id FROM incident_reports WHERE source=? AND source_id=?", key).fetchone()
        if not now_in or now_in[0] != t["went_to"]:
            raise SplitError("The report was moved again later. Undo that first.")
        con.execute("UPDATE incident_reports SET incident_id=?, analysis=CASE WHEN source='youtube' THEN analysis ELSE ? END WHERE source=? AND source_id=?", (t["was_in"], json.dumps(row["analysis"]), *key))
    con.execute("DELETE FROM different_events WHERE taken_id=?", (taken_id,))
    if t["went_to"]:
        con.execute("DELETE FROM maybe_same WHERE a=? AND b=? AND answer='different'", tuple(sorted((t["was_in"], t["went_to"]))))
    changed = [t["was_in"]]
    con.execute("UPDATE taken_out SET undone_at=? WHERE id=?", (now, taken_id))
    _restore(con, t["was_in"], before["from"], t["at"])
    if t["went_to"]:
        changed.append(t["went_to"])
        if con.execute("SELECT 1 FROM incident_reports WHERE incident_id=? AND source != 'tomtom'", (t["went_to"],)).fetchone():
            _restore(con, t["went_to"], before["to"], t["at"]) if before["to"] else rebuild(con, t["went_to"])      # it holds other reports: it stays
        else:                                              # the incident that was made for this report alone
            con.execute("UPDATE incidents SET review_status='merged', merged_into=?, updated_at=? WHERE id=?", (t["was_in"], now, t["went_to"]))
            p.link_related(con, t["went_to"])
    for i in changed:
        st = con.execute("SELECT review_status FROM incidents WHERE id=?", (i,)).fetchone()[0] or "pending"
        review._log(con, i, actor, "undo_split", st, st, reason, {"taken": taken_id, "was_in": t["was_in"], "went_to": t["went_to"]})
    con.commit()
    return changed


def _restore(con, inc_id, cols, since):
    """The facts from before, plus what was reported since."""
    rebuild(con, inc_id)
    late = con.execute("SELECT max(r.posted_at) FROM incident_reports r JOIN raw_posts w ON w.source=r.source AND w.source_id=r.source_id WHERE r.incident_id=? AND w.fetched_at > ?", (inc_id, since)).fetchone()[0]
    if late and p.parse_time(late) > p.parse_time(cols["last_seen"]):
        cols = {**cols, "last_seen": late}
    con.execute(f"UPDATE incidents SET {', '.join(k + '=?' for k in cols)}, peak_severity=NULL WHERE id=?", (*cols.values(), inc_id))
    p.refresh_status(con, inc_id); p.rescore(con, inc_id); p.link_related(con, inc_id)


# ---------------------------------------------------------------- "Doesn't support this"
def _words(text):
    return re.sub(r"\W+", " ", (text or "").lower()).strip()[:100]


def key_of(item):
    """One outside item, however it is found again: the video, or else its own words (a Google News link changes, the headline does not)."""
    vid = story.video_id(item.get("url"))
    return f"yt:{vid}" if vid else "t:" + hashlib.sha256(_words(item.get("text")).encode()).hexdigest()[:20]


def refused(con, inc_id):
    return {r[0] for r in con.execute("SELECT key FROM not_support WHERE incident_id=?", (inc_id,))}


def not_support(con, inc_id, url, actor, reason=""):
    """An outside item does not support this incident: it is taken out of every check, not used again here, and the level is counted again. No AI is asked."""
    import review
    inc, actor = _check(con, inc_id, actor)
    rows = [dict(r) for r in con.execute("SELECT * FROM claim_checks WHERE incident_id=?", (inc_id,))]
    own = {r[0] for r in con.execute("SELECT url FROM incident_reports WHERE incident_id=?", (inc_id,))}
    for r in rows:
        r["s"], r["c"] = json.loads(r["supporting"] or "[]"), json.loads(r["contradicting"] or "[]")
    item = next((x for r in rows for x in r["s"] + r["c"] if url and x.get("url") == url), None)
    if not item:
        raise SplitError("That item is not used for this incident any more.")
    if url in own:
        raise SplitError('That is a report of this incident. Use "Not this incident" in the Evidence tab.')
    k, now = key_of(item), p.now_iso()
    name = item.get("name") or item.get("source")
    con.execute("INSERT OR REPLACE INTO not_support VALUES(?,?,?,?,?,?)", (inc_id, k, name, actor, now, (reason or "").strip()[:300] or None))
    recheck(con, inc_id, rows, k, f"{actor} said that {name} does not support it")
    review._log(con, inc_id, actor, "not_support", inc["review_status"] or "pending", inc["review_status"] or "pending", reason, {"name": name, "key": k})
    con.commit()


def recheck(con, inc_id, rows, gone, note):
    """The stored checks without one item, and the verdict that is left."""
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    voices = {publishers.origin(dict(r)) for r in con.execute("SELECT source, author_hash, text, url FROM incident_reports WHERE incident_id=? AND COALESCE(relation, 'original')='original' AND source NOT IN ('citizen','demo','tomtom')", (inc_id,))} - {None}
    claims = {}
    for r in rows:
        had = len(r["s"]) + len(r["c"])
        s, c = [x for x in r["s"] if key_of(x) != gone], [x for x in r["c"] if key_of(x) != gone]
        status, conf, why = r["status"], r["confidence"], r["note"]
        if len(s) + len(c) < had:
            who = voices | {publishers.origin(x) for x in s} - {None} if r["claim"] in ("issue", "location") else {1, 2}
            if status == "supported" and (not s or len(who) < 2) or status == "contradicted" and not c:
                status, conf, why, s = "unverified", 0.3, note, []
        con.execute("UPDATE claim_checks SET supporting=?, contradicting=?, status=?, confidence=?, note=? WHERE incident_id=? AND claim=?", (json.dumps(s), json.dumps(c), status, conf, why, inc_id, r["claim"]))
        claims[r["claim"]] = {"status": status, "confidence": conf, "sources": sorted({x["source"] for x in s + c}), "opposed_by": len({publishers.origin(x) for x in c})}
    verdict, conf = p.overall_status(claims)
    if verdict == "corroborated":
        conf = min(conf, 0.75)
    if inc["verification"] in ("pending", "rejected") or inc["review_status"] == "rejected":
        verdict, conf = inc["verification"], inc["verify_confidence"]
    done = sum(c["status"] == "supported" for c in claims.values())
    mark = {"supported": "✔", "contradicted": "✘", "unverified": "?"}
    left = [e for e in json.loads(inc["evidence"] or "[]") if key_of(e) != gone]
    con.execute("UPDATE incidents SET verification=?, verify_confidence=?, verify_reason=?, completeness=?, evidence=?, updated_at=? WHERE id=?",
                (verdict, conf, ", ".join(f"{p.CLAIM_NAMES[c]} {mark[v['status']]}" for c, v in claims.items()) + f" ({done} of {len(claims)} claims verified)", done / len(claims) if claims else 0, json.dumps(left), p.now_iso(), inc_id))
    p.rescore(con, inc_id); p.log_evidence(con, inc_id)


# ---------------------------------------------------------------- for the pages
def view(con, inc_id):
    """What was taken out of an incident or came to it, newest first."""
    out = []
    for t in con.execute("SELECT * FROM taken_out WHERE ? IN (was_in, went_to) ORDER BY id DESC", (inc_id,)):
        post = con.execute("SELECT text, url FROM raw_posts WHERE source=? AND source_id=?", (t["source"], t["source_id"])).fetchone()
        out.append({"id": t["id"], "mode": t["mode"], "was_in": t["was_in"], "went_to": t["went_to"], "actor": t["actor"], "at": t["at"], "reason": t["reason"], "undone_at": t["undone_at"],
                    "text": _short(post["text"]) if post else "a post that is no longer stored", "url": post["url"] if post else None})
    return out


def nearby(con, inc_id):
    """Incidents a report could belong to instead: listed on one of the same dates, the nearest first."""
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not inc:
        return []
    out = []
    for r in con.execute("SELECT DISTINCT i.* FROM incidents i JOIN incident_days d ON d.incident_id=i.id WHERE d.date IN (SELECT date FROM incident_days WHERE incident_id=?) AND i.id != ? "
                         "AND COALESCE(i.review_status, 'pending') NOT IN ('merged', 'rejected') AND i.verification != 'rejected' " + p.PEOPLE.replace("incidents.id", "i.id"), (inc_id, inc_id)):
        d = p.haversine_m(inc["lat"], inc["lon"], r["lat"], r["lon"]) if inc["lat"] is not None and r["lat"] is not None else None
        out.append({"id": r["id"], "label": f"{tx.label(r['sub_category'] or r['category'])}, {r['place']}", "km": None if d is None else round(d / 1000, 1)})
    return sorted(out, key=lambda x: (x["km"] is None, x["km"] or 0))[:15]


# ---------------------------------------------------------------- finding reports that were joined wrongly
def suspects(con):
    """Stored reports that the present rules would not join to the incident they are in. By rules only, nothing is changed. -> [(incident, report, reason)]"""
    out = []
    for inc in con.execute("SELECT * FROM incidents i WHERE COALESCE(review_status, 'pending') NOT IN ('merged', 'rejected') AND verification != 'rejected' "
                           "AND (SELECT count(*) FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom', 'railway', 'demo', 'citizen')) > 1 ORDER BY id").fetchall():
        rows = [dict(r) for r in con.execute("SELECT * FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom', 'railway', 'demo', 'citizen') ORDER BY posted_at", (inc["id"],))]
        me = same.of_incident(con, inc)
        for r in rows:
            if story.is_comment(r["url"]) and any(story.video_id(x["url"]) == story.video_id(r["url"]) for x in rows if x is not r):
                continue                                    # a comment follows its video
            a, rule = reading_of(r)
            if (why := wrong(inc, me, r, a, rule)):
                out.append((inc, r, why))
    return out


def wrong(inc, me, r, a, rule):
    text, fam = story.own_words(r["text"] or ""), same.family(inc["sub_category"])
    sub = a.get("sub_category") or rule["sub_category"]
    blockade = bool(tx.PROTEST.search(text))
    if blockade and fam != "blockade" and not all(tx.PROTEST.search(t) for t in me["texts"]):
        return "a road blockade by a protest, the incident is something else"
    if sub in tx.SUBS and inc["sub_category"] and same.family(sub) != fam and {same.family(sub), fam} != {"jam", "closure"}:
        return f"read as {tx.label(sub)}"
    if not trust.tells(r, inc["sub_category"]):
        return "does not tell of this problem: " + (a.get("summary") or "no such problem in its words")[:80]
    if fam == "train stop":                                 # "the AC train is stopped" among reports of six ordinary trains
        kinds = lambda t: {k for k, rx in same.TRAINS.items() if rx.search(same._said(t))}
        others = [t for t in me["texts"] if t != r["text"]]
        if kinds(r["text"]) and others and not any(kinds(t) for t in others):
            return f"about the {'/'.join(sorted(kinds(r['text'])))} train, the other reports are not"
    g = p.GAZ.match(text, fuzzy=False)
    if g and inc["lat"] is not None and (inc["scope"] or "point") == "point" and g["name"] not in story.DISTRICTS and inc["place"] not in story.DISTRICTS:
        if p.haversine_m(g["lat"], g["lon"], inc["lat"], inc["lon"]) > max(3000, g["radius_m"], inc["radius_m"] or 0) and not (p.GAZ.match(text, fuzzy=False) or {}).get("name") == inc["place"]:
            return f"names {g['name']}, the incident is at {inc['place']}"
    return None
