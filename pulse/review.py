"""
Authority review: a human confirms, rejects, resolves, merges or corrects an incident, or keeps it pending.

The AI proposes (extraction, claim checks, status); the reviewer decides. Every action is written to review_actions
with who, when, why and the before/after state. Automation never undoes a reviewer's reject, merge or resolve.
ponytail: reviewer identity is a typed name (plus an optional shared key via REVIEW_KEY), not real accounts.
"""
import json
import pipeline as p
import taxonomy as tx
import action as official, planned, publishers, same, split, story, trust

ACTIONS = ("confirm", "reject", "resolve", "keep_pending", "correct", "merge")


class ReviewError(ValueError):
    pass


def _log(con, inc_id, actor, action, old, new, reason, details=None):
    con.execute("INSERT INTO review_actions(incident_id, at, actor, action, old_state, new_state, reason, details) "
                "VALUES(?,?,?,?,?,?,?,?)", (inc_id, p.now_iso(), actor, action, old, new, reason, json.dumps(details or {})))


def act(con, inc_id, action, actor, reason="", category=None, place=None, merge_into=None, facts=None):
    """Apply one reviewer action. Returns the incident's review fields. Raises ReviewError on invalid requests."""
    actor, reason = (actor or "").strip(), (reason or "").strip()
    if not actor:
        raise ReviewError("Reviewer name is required.")
    if action not in ACTIONS:
        raise ReviewError(f"Unknown action '{action}'. Use one of: {', '.join(ACTIONS)}.")
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not inc:
        raise ReviewError("Incident not found.")
    if inc["review_status"] == "merged":
        raise ReviewError(f"Incident #{inc_id} was merged into #{inc['merged_into']}; act on that one.")
    old, now, details = inc["review_status"] or "pending", p.now_iso(), {}
    new = old

    if action == "confirm":
        new = "confirmed"
        trust.remember(con, inc_id, "real", actor)
        if official.step_of(con, inc) in ("New", "Closed"):
            official._put_step(con, inc_id, "Confirmed", actor, reason)
        con.execute("UPDATE incidents SET category_note=NULL WHERE id=?", (inc_id,))
    elif action == "keep_pending":
        new = "pending"
    elif action == "reject":
        if not reason:
            raise ReviewError("A reason is required to reject an incident.")
        new = "rejected"
        trust.remember(con, inc_id, "not real", actor)
        con.execute("UPDATE incidents SET verification='rejected' WHERE id=?", (inc_id,))
        planned.follow(con, inc_id)
    elif action == "resolve":
        new = "resolved"
        official._put_step(con, inc_id, "Closed", actor, reason)
        con.execute("INSERT INTO status_log VALUES(?,?,?,?,?)",
                    (inc_id, now, inc["status"], "resolved", f"closed by reviewer {actor}"))
        con.execute("UPDATE incidents SET status='resolved', status_note=?, resolved_at=? WHERE id=?",
                    (f"closed by reviewer {actor}", now, inc_id))
    elif action == "correct":
        if not category and not place and not facts:
            raise ReviewError("Give a corrected category and/or place.")
        if facts:                                     # {"cause", "summary", "injury"}: what the AI misread in the text
            flags = json.loads(inc["flags"] or "{}")
            details["facts"] = {k: [flags.get(k) if k == "injury" else inc[k], v] for k, v in facts.items()}
            if "injury" in facts:
                flags["injury"] = bool(facts["injury"])
            con.execute("UPDATE incidents SET cause=?, summary=?, flags=? WHERE id=?",
                        (facts.get("cause", inc["cause"]), facts.get("summary", inc["summary"]), json.dumps(flags), inc_id))
        if category:
            sub = category if category in tx.SUBS else tx.FROM_OLD.get(category)      # an ID from the list, or an old name
            if not sub:
                raise ReviewError(f"Unknown category '{category}'.")
            details["category"] = [inc["sub_category"] or inc["category"], sub]
            was = {k: inc[k] for k in official.CATEGORY_COLS}
            s = tx.SUBS[sub]
            con.execute("UPDATE incidents SET category=?, main_category=?, sub_category=?, authority=?, category_note=NULL, kind=?, "
                        "long_distance=CASE WHEN ?='suburban' THEN long_distance ELSE 0 END WHERE id=?",
                        (s["old"], s["main"], sub, p.authority_of(sub, inc["lat"], inc["lon"]), "service_issue" if sub.endswith("_low_frequency") else "incident", s["main"], inc_id))
            row = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
            official.record(con, inc_id, "category", details["category"][0], sub, {k: row[k] for k in was}, was, actor, reason)      # a later fetch never changes it back
        if place:
            g = p.GAZ.match(place)
            if not g:
                raise ReviewError(f"'{place}' is not in the Chennai place list.")
            details["place"] = [inc["place"], g["name"]]
            con.execute("UPDATE incidents SET place=?, lat=?, lon=?, radius_m=?, scope='point', line_id=NULL, from_stop=NULL, to_stop=NULL WHERE id=?",
                        (g["name"], g["lat"], g["lon"], g["radius_m"], inc_id))
            row = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
            official.record(con, inc_id, "place", inc["place"], g["name"], {k: row[k] for k in official.PLACE_COLS}, {k: inc[k] for k in official.PLACE_COLS}, actor, reason)
            sub = con.execute("SELECT sub_category FROM incidents WHERE id=?", (inc_id,)).fetchone()[0]
            if sub:
                con.execute("UPDATE incidents SET authority=? WHERE id=?", (p.authority_of(sub, g["lat"], g["lon"]), inc_id))
        # the claims were checked against the old category/place: check again
        con.execute("UPDATE incidents SET verification='pending', verified_n=NULL, verified_at=NULL WHERE id=?", (inc_id,))
        con.execute("DELETE FROM claim_checks WHERE incident_id=?", (inc_id,))
        new = old                                     # a correction is not a verdict
    elif action == "merge":
        new = "merged"
        if merge_into:
            split.together(con, inc_id, merge_into)     # a person's later word stands
        details = _merge(con, inc, merge_into)
        planned.follow(con, inc_id, merge_into)

    if action == "merge":                             # the source row is now a tombstone
        con.execute("UPDATE incidents SET review_status='merged', merged_into=?, reviewed_by=?, reviewed_at=?, "
                    "review_note=?, updated_at=? WHERE id=?", (merge_into, actor, now, reason, now, inc_id))
    else:
        con.execute("UPDATE incidents SET review_status=?, reviewed_by=?, reviewed_at=?, review_note=?, updated_at=? "
                    "WHERE id=?", (new, actor, now, reason or None, now, inc_id))
        if action == "confirm" and old == "resolved":  # confirmed again after it was closed: it is open as far as the reports say
            p.refresh_status(con, inc_id)
        p.rescore(con, inc_id)
    p.link_related(con, inc_id)
    _log(con, inc_id, actor, action, old, new, reason, details)
    con.commit()
    return {"id": inc_id, "action": action, "review_status": new, "reviewed_by": actor}


KEPT = ("first_seen", "last_seen", "flags", "direction", "cause", "start_date", "end_date", "stays")      # what a join changes and an undo gives back

def _merge(con, src, dst_id):
    """Fold incident `src` into `dst_id`: its reports move over, and who is independent, the counts, the dates, the severity and the verdict are
    worked out again. What it was before is kept in the log, so the join can be undone."""
    if not dst_id or dst_id == src["id"]:
        raise ReviewError("Choose a different incident to merge into.")
    dst = con.execute("SELECT * FROM incidents WHERE id=?", (dst_id,)).fetchone()
    if not dst:
        raise ReviewError(f"Incident #{dst_id} not found.")
    if dst["review_status"] in ("merged", "rejected"):
        raise ReviewError(f"Incident #{dst_id} was already {dst['review_status']}; pick another.")
    undo = {"reports": [[r["source"], r["source_id"]] for r in con.execute("SELECT source, source_id FROM incident_reports WHERE incident_id=?", (src["id"],))],
            "before": {k: dst[k] for k in KEPT}, "review_status": src["review_status"], "place": [dst["place"], src["place"]]}
    moved = con.execute("UPDATE incident_reports SET incident_id=? WHERE incident_id=?", (dst_id, src["id"])).rowcount
    crash = same.family(src["sub_category"]) == same.family(dst["sub_category"]) == "crash"      # it is over long before the news of it is
    dates = [f([x for x in (src[k], dst[k]) if x] or [None]) for k, f in (("start_date", min), ("end_date", max))]
    flags = json.loads(dst["flags"] or "{}")
    for k, v in json.loads(src["flags"] or "{}").items():
        flags[k] = flags.get(k) or bool(v)
    con.execute("UPDATE incidents SET first_seen=min(first_seen, ?), last_seen=max(last_seen, ?), flags=?, "
                "direction=COALESCE(direction, ?), cause=COALESCE(cause, ?), verification='pending', verified_n=NULL, verified_at=NULL, "
                "updated_at=? WHERE id=?",
                (src["first_seen"], dst["last_seen"] if crash else src["last_seen"], json.dumps(flags), src["direction"], src["cause"], p.now_iso(), dst_id))
    con.execute("UPDATE incidents SET start_date=?, end_date=?, stays=max(COALESCE(stays, 0), ?) WHERE id=?", (*dates, src["stays"] or 0, dst_id))
    if crash and src["sub_category"] != dst["sub_category"]:
        same.crash_kind(con, dst_id)
    relate(con, dst_id)
    p.recount(con, dst_id)
    for i in (src["id"], dst_id):
        con.execute("DELETE FROM claim_checks WHERE incident_id=?", (i,))
    p.refresh_status(con, dst_id)
    p.rescore(con, dst_id)
    p.log_evidence(con, dst_id)
    return {"merged_into": dst_id, "reports_moved": moved, "undo": undo}


def relate(con, inc_id):
    """Work out again which reports of an incident are original, a copy or an update, oldest first, as if they had come in one by one."""
    seen = []
    for r in con.execute("SELECT rowid, source, source_id, author_hash, text, image_url, url FROM incident_reports WHERE incident_id=? ORDER BY posted_at, rowid", (inc_id,)).fetchall():
        relation, sim = p.relation_to(dict(r), seen)
        con.execute("UPDATE incident_reports SET relation=?, similarity=? WHERE rowid=?", (relation, round(sim, 1), r["rowid"]))
        seen.append(r)


def join(con, src_id, dst_id, actor, reason):
    """Join two incidents that are the same event. `undo_join` takes them apart again."""
    src = con.execute("SELECT * FROM incidents WHERE id=?", (src_id,)).fetchone()
    if not src or src["review_status"] == "merged":
        raise ReviewError(f"Incident #{src_id} is not there or was merged already.")
    details = _merge(con, src, dst_id)
    planned.follow(con, src_id, dst_id)
    con.execute("UPDATE incidents SET review_status='merged', merged_into=?, updated_at=? WHERE id=?", (dst_id, p.now_iso(), src_id))
    p.link_related(con, src_id); p.link_related(con, dst_id)
    _log(con, src_id, actor, "merge", src["review_status"] or "pending", "merged", reason, details)
    return details


def undo_join(con, src_id, actor, reason=""):
    """Take a joined incident out again: its reports go back, and both are counted and judged again. Reports that came later stay where they are."""
    src = con.execute("SELECT * FROM incidents WHERE id=?", (src_id,)).fetchone()
    if not src or src["review_status"] != "merged":
        raise ReviewError(f"Incident #{src_id} is not merged.")
    row = con.execute("SELECT at, details FROM review_actions WHERE incident_id=? AND action='merge' ORDER BY id DESC LIMIT 1", (src_id,)).fetchone()
    undo = json.loads(row["details"] or "{}").get("undo") if row else None
    if not undo:
        raise ReviewError(f"Incident #{src_id} was merged before joins could be undone.")
    dst_id = src["merged_into"]
    if con.execute("SELECT review_status FROM incidents WHERE id=?", (dst_id,)).fetchone()[0] == "merged":
        raise ReviewError(f"#{dst_id} was itself merged later: undo that first.")
    con.executemany("UPDATE incident_reports SET incident_id=? WHERE incident_id=? AND source=? AND source_id=?", [(src_id, dst_id, *k) for k in undo["reports"]])
    con.execute(f"UPDATE incidents SET {', '.join(k + '=?' for k in KEPT)} WHERE id=?", (*(undo["before"][k] for k in KEPT), dst_id))
    late = con.execute("SELECT max(r.posted_at) FROM incident_reports r JOIN raw_posts w ON w.source=r.source AND w.source_id=r.source_id WHERE r.incident_id=? AND w.fetched_at > ?", (dst_id, row["at"])).fetchone()[0]
    if late:
        con.execute("UPDATE incidents SET last_seen=max(last_seen, ?) WHERE id=?", (late, dst_id))
    con.execute("UPDATE incidents SET review_status=?, merged_into=NULL WHERE id=?", (undo["review_status"] or "pending", src_id))
    for i in (src_id, dst_id):
        con.execute("UPDATE incidents SET verification='pending', verified_n=NULL, verified_at=NULL, updated_at=? WHERE id=?", (p.now_iso(), i))
        con.execute("DELETE FROM claim_checks WHERE incident_id=?", (i,))
        relate(con, i); p.recount(con, i); p.refresh_status(con, i); p.rescore(con, i); p.log_evidence(con, i); p.link_related(con, i)
    a, b = sorted((src_id, dst_id))
    con.execute("INSERT INTO maybe_same(a, b, answer, facts, at) VALUES(?,?,'different',?,?) ON CONFLICT(a, b) DO UPDATE SET answer='different', facts=excluded.facts",
                (a, b, f"{actor} took them apart", p.now_iso()))      # the machine does not join them again
    _log(con, src_id, actor, "undo_merge", "merged", undo["review_status"] or "pending", reason, {"was_in": dst_id})
    return dst_id


def _one_voice(con, inc_id):
    """The comments under one video count as one source, see classify_report."""
    seen = set()
    for r in con.execute("SELECT rowid, text, url, relation FROM incident_reports WHERE incident_id=? ORDER BY instr(url, '&lc=') > 0, posted_at", (inc_id,)).fetchall():
        vid = story.video_id(r["url"])
        if vid in seen and r["relation"] == "original" and not p.GAZ.match(story.own_words(r["text"]), fuzzy=False):
            con.execute("UPDATE incident_reports SET relation='update' WHERE rowid=?", (r["rowid"],))
        if vid:
            seen.add(vid)
    p.recount(con, inc_id); p.rescore(con, inc_id)


def join_duplicates(con):
    """Join stored incidents that are about the same event, by the rules new reports now follow: a crash that is told again (story.py), and
    comments under a video whose incident is known. Only incidents no reviewer has touched. Every join is logged. Safe to run again. -> number joined"""
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM incidents i WHERE main_category='general' AND COALESCE(review_status, 'pending')='pending' AND reviewed_by IS NULL AND last_seen > ? "
        "AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom','railway','demo','citizen')) "
        "AND NOT EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source IN ('railway','demo','citizen'))",
        ((p.datetime.now(p.timezone.utc) - p.timedelta(hours=p.HISTORY_HOURS)).isoformat(),))]
    for i in rows:
        i["reports"] = [dict(r) for r in con.execute("SELECT rowid, source, text, url, relation FROM incident_reports WHERE incident_id=? ORDER BY posted_at", (i["id"],))]
        i["feed"] = any(r["source"] == "tomtom" for r in i["reports"])         # old map data: it may take reports in, but its records are not moved
        i["only_comments"] = all(story.is_comment(r["url"]) and not p.GAZ.match(story.own_words(r["text"]), fuzzy=False) for r in i["reports"])
        i["videos"] = {story.video_id(r["url"]) for r in i["reports"]} - {None}
    kept, n = [], 0
    for i in sorted(rows, key=lambda i: (not i["feed"], i["only_comments"], i["place"] in story.DISTRICTS, -i["n_reports"], i["id"])):
        for k in () if i["feed"] else kept:
            d, radius = p.haversine_m(i["lat"], i["lon"], k["lat"], k["lon"]), max(p.MIN_RADIUS_M, i["radius_m"], k["radius_m"])
            hours = abs((p.parse_time(i["first_seen"]) - p.parse_time(k["first_seen"])).total_seconds()) / 3600
            if con.execute("SELECT 1 FROM maybe_same WHERE a=? AND b=? AND answer='different'", tuple(sorted((i["id"], k["id"])))).fetchone() or split.apart(con, split.keys_of(con, i["id"]), k["id"]):
                continue                                 # a person took them apart
            texts, mine = ([r["text"] for r in x["reports"] if r["text"] and r["source"] != "tomtom" and not story.is_comment(r["url"])] for x in (k, i))
            if i["only_comments"] and i["videos"] & k["videos"] and d <= radius:
                reason = "Comments under a video that this incident already holds"
            elif i["category"] == k["category"] == "accident" and hours <= story.WINDOW_H and \
                    story.near(max((story.best(x, texts) for x in mine), default=0), d, i["place"], k["place"], radius):
                reason = "Reports of the same accident"
            else:
                continue
            last = con.execute("SELECT last_seen FROM incidents WHERE id=?", (k["id"],)).fetchone()[0]
            src = con.execute("SELECT * FROM incidents WHERE id=?", (i["id"],)).fetchone()
            details = _merge(con, src, k["id"])
            _one_voice(con, k["id"])
            if i["only_comments"] or i["category"] == "accident":      # later stories and comments do not make the event last longer
                con.execute("UPDATE incidents SET last_seen=? WHERE id=?", (last, k["id"]))
            planned.follow(con, i["id"], k["id"])
            con.execute("UPDATE incidents SET review_status='merged', merged_into=?, updated_at=? WHERE id=?", (k["id"], p.now_iso(), i["id"]))
            p.link_related(con, i["id"]); p.link_related(con, k["id"])
            _log(con, i["id"], "System", "merge", "pending", "merged", reason, details)
            k["reports"] += i["reports"]; k["videos"] |= i["videos"]; n += 1
            break
        else:
            kept.append(i)
    con.commit()
    return n


def why(d):
    """Why this incident is in the queue (d is an incident row as built by app.incident_rows)."""
    out = [f"Possibly the same as #{m['id']}: {m['why']}" for m in d.get("maybe_same") or []]
    if (d.get("trust") or {}).get("level") not in (None, "confirmed", "rejected") and len(d.get("publishers") or []) >= trust.MANY:
        out.append(f"Warning: reported by {len(d['publishers'])} publishers and still not confirmed by an agency or a CUMTA official")
    if d["verification"] == "conflicting":
        out.append("Claims conflict between sources" if (d.get("trust") or {}).get("level") in (None, "conflicting") else "Sources give different times or causes")
    if d["verification"] in ("unverified", "pending") and (d.get("severity") or 0) >= 55:
        out.append("High severity but not verified")
    if "disagree" in (d.get("status_note") or ""):
        out.append("Reports disagree about the status")
    if d.get("category_note"):
        out.append("Category to check. " + d["category_note"])
    if d.get("status") == "needs_check":
        out.append("Closure with no report for a week: is it still closed?")
    if d.get("escalation"):
        out.append("Escalated: " + d["escalation"])
    if d.get("recirculated"):
        out.append("Possibly a recirculated old report")
    return out or ["New incident awaiting review"]


def queue_ids(con, hours=24):
    """Incidents a person should look at: reported by people, recent, and not yet decided."""
    since = p._since(hours=hours)
    out = [r["id"] for r in con.execute(
        "SELECT id FROM incidents WHERE (" + p.OPEN_SQL + " OR category_note IS NOT NULL) AND COALESCE(review_status, 'pending') = 'pending' "
        "AND verification != 'rejected' " + p.PEOPLE, (since,))]
    # whatever its age: many publishers tell it and nobody official has confirmed it
    for r in con.execute("SELECT * FROM incidents WHERE COALESCE(review_status, 'pending') = 'pending' AND verification != 'rejected' AND (SELECT count(*) FROM incident_reports r "
                         "WHERE r.incident_id=incidents.id AND r.source IN ('news', 'youtube')) >= ? " + p.PEOPLE, (trust.MANY,)).fetchall():
        said = publishers.listed(dict(x) for x in con.execute("SELECT source, text, url FROM incident_reports WHERE incident_id=? AND source IN ('news', 'youtube')", (r["id"],)))
        if r["id"] not in out and len(said) >= trust.MANY and trust.judge(con, r)["level"] != "confirmed":
            out.append(r["id"])
    return out


def history(con, inc_id=None, limit=100):
    q, args = "SELECT * FROM review_actions", []
    if inc_id:
        q += " WHERE incident_id=?"
        args.append(inc_id)
    return [dict(r, details=json.loads(r["details"] or "{}"))
            for r in con.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit])]
