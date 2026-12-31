"""
How far CUMTA can trust an incident: Confirmed, Strong, Likely or One report, with the reason in plain words, and what is confirmed of each part
(what, where, when, cause). Counted from the stored reports and evidence every time it is shown; the AI has no say in the level.
"""
import functools, json, re
import publishers, story

LABEL = {"confirmed": "Confirmed", "strong": "Strong", "likely": "Likely", "one": "One report", "conflicting": "Conflicting", "old": "Old news", "pending": "Not checked yet", "rejected": "Rejected"}
MEASURED = {"bus": "MTC bus speeds", "weather": "the weather model", "railway": "the train running status"}
MIN_RAIN = 2.5                                           # mm in the 6 hours before: less does not put water on a road
SEWAGE = re.compile(r"sewage|sewer|septic|drain(?:age)? overflow|burst|pipe ?line|leak|கழிவு ?நீர்|குழாய்|செப்டிக்", re.I)
RAINY = re.compile(r"\brain|TNRains|monsoon|cyclone|மழை|புயல்", re.I)
PLAN = re.compile(r"changes? in (?:the )?(?:pattern|timings?|train services?)|\b(?:will (?:be|remain)|to be|to remain|plans? to|planned|proposed|proposal|scheduled|from tomorrow|likely to)\b|(?:ப்படும்|ப்படவுள்ளது|ப்பட உள்ளது|திட்டமிட்டுள்ள)", re.I)
STOPPED = re.compile(r"train[^.|]{0,40}\b(?:stopped|halted|discontinued)|ரயில்[^.|]{0,20}நிறுத்த", re.I)
MANY = 5                                                 # publishers: from here on somebody at CUMTA should look


def is_plan(text):
    """Does this say only that something is going to happen? "Will be closed" is a plan; "closed from today" is not."""
    t = text or ""
    return bool(PLAN.search(t)) and not re.search(r"\b(?:closed|cancelled|diverted|stopped|suspended)\b(?! (?:from tomorrow|on ))(?<!be closed)(?<!be cancelled)(?<!be diverted)(?<!be stopped)(?<!be suspended)(?<!remain closed)", t, re.I)


@functools.lru_cache(20000)
def _sub(text):
    import pipeline as p
    return p.rule_extract(text)["sub_category"] if text else None


def tells(r, sub):
    """Is this report about the same kind of problem as its incident? One that was filed there for its place alone ("metro line to Parandur" under
    waterlogging in Poonamallee) must not count as another source. Read from its own words and from the summary the AI wrote of it."""
    import same
    a = r["analysis"] if "analysis" in r.keys() else None
    said = (json.loads(a or "{}") if isinstance(a, str) else a or {}).get("summary") or ""
    kinds = {_sub(story.own_words(r["text"] or "")), _sub(said)} - {None}
    if not sub or not kinds and not said or same.family(sub) == "train stop" and STOPPED.search(f"{r['text']} {said}"):
        return True                                      # nothing to compare
    near = {same.family(sub)} | ({"jam", "closure"} if same.family(sub) == "closure" else set())      # "bridge closed, long jam" is about the closure
    return any(same.family(k) in near for k in kinds)


def _rows(con, inc_id, until):
    return [dict(r) for r in con.execute("SELECT source, author_hash, text, url, posted_at, image_url, analysis FROM incident_reports WHERE incident_id=? AND source NOT IN ('demo', 'tomtom') "
                                         "AND COALESCE(is_test, 0)=0 AND (posted_at IS NULL OR posted_at <= ?) ORDER BY posted_at", (inc_id, until or "9999"))]


def voices(rows, evidence=(), sub=None):
    """Who says it, each once: the publisher's name or the person. A copy of an earlier text, a typed report, an aggregator, and a comment under
    a video whose words are already counted add nobody. -> {who: a report or an evidence item}"""
    import pipeline as p
    out, seen = {}, []
    for i, r in enumerate(rows):
        who = publishers.origin(r)
        relation = p.relation_to(r, seen)[0]
        seen.append(r)
        if who and relation == "original" and r["source"] not in p.TYPED + p.FEEDS and who not in out and (i == 0 or tells(r, sub)):
            out[who] = r
    for e in evidence:
        x = {"source": e.get("source"), "name": e.get("name"), "text": e.get("text"), "url": e.get("url")}
        who = publishers.origin(x)
        if e.get("source") not in MEASURED and who and who not in out and not any(p.similarity(x["text"], r["text"]) >= p.COPY_SIM for r in seen):
            out[who] = x
    return out


def people(rows):
    """Different people with their own words, and the days they wrote on: how a lasting complaint gains trust, because no newspaper writes about every late bus."""
    import pipeline as p
    own = [r for r in rows if r["source"] not in p.TYPED + p.FEEDS + ("news", "official") and r["author_hash"] and not publishers.publisher(r)]
    return {r["author_hash"] for r in own}, {p._day(r["posted_at"]) for r in own if r["posted_at"]}


def _names(who):
    n = [w[1] for w in who if w[0] == "publisher"]
    return ", ".join(n[:4]) + (f" and {len(n) - 4} more" if len(n) > 4 else "") if n else ""


def _count(k, word):
    return f"{k} {word}{'' if k == 1 else 's'}"


def judge(con, inc, until=None, claims=None):
    """-> {"level", "label", "why", "parts": [{"name", "state", "note"}], "voices"}; `until` (UTC) shows how it stood on an earlier day."""
    rows = _rows(con, inc["id"], until)
    if claims is None:
        claims = [{**dict(r), "supporting": json.loads(r["supporting"] or "[]"), "contradicting": json.loads(r["contradicting"] or "[]")}
                  for r in con.execute("SELECT claim, claimed, status, note, supporting, contradicting FROM claim_checks WHERE incident_id=?", (inc["id"],))]
    by = {c["claim"]: c for c in claims}
    early = lambda e: not until or not e.get("time") or e["time"] <= until
    own = {story.video_id(r["url"]) for r in rows} - {None}
    backing = lambda k: [e for e in (by.get(k) or {}).get("supporting", []) if early(e) and story.video_id(e.get("url")) not in own]
    both = [e for e in backing("issue") if any(e.get("url") == x.get("url") for x in backing("location"))]      # it names the problem and the place
    who = voices(rows, both, inc["sub_category"])
    measured = sorted({MEASURED[e["source"]] for k in by for e in backing(k) if e.get("source") in MEASURED} | {MEASURED["railway"] for r in rows if r["source"] == "railway"})
    persons, days = people(rows)
    lasting = inc["kind"] == "service_issue"
    official = [r for r in rows if r["source"] == "official"] + [e for e in both if e.get("source") == "official"]
    said = [r for r in official if not is_plan(r["text"])]
    n = len(who)
    opposed = [k for k in ("issue", "location") if (by.get(k) or {}).get("status") == "contradicted"]
    names = _names(who)
    beside = f" {', '.join(measured).capitalize()} also {'fits' if len(measured) == 1 else 'fit'}." if measured else ""
    if inc["review_status"] == "rejected" or inc["verification"] == "rejected":
        level, why = "rejected", "A reviewer rejected it." if inc["review_status"] == "rejected" else "Two or more sources say it is not so."
    elif inc["review_status"] in ("confirmed", "resolved") and inc["reviewed_by"] and inc["reviewed_by"] != "System" and not (until and (inc["reviewed_at"] or "") > until):
        level, why = "confirmed", f"{inc['reviewed_by']} confirmed it in the review" + (f": {inc['review_note']}" if inc["review_note"] else "") + "."
    elif said:
        level, why = "confirmed", "The agency said it itself, in its own notice."
    elif inc["recirculated"] or rows and all(json.loads(r["analysis"] or "{}").get("old_news") for r in rows):
        level, why = "old", "The same event was reported earlier: this is an old story told again."
    elif opposed:
        level, why = "conflicting", "Sources disagree about " + " and ".join({"issue": "what happened", "location": "where"}[k] for k in opposed) + ". A person should decide."
    elif n >= 3 or n == 2 and measured:
        level, why = "strong", f"{_count(n, 'separate source')} agree on what and where" + (f": {names}." if names else ".") + beside
    elif n == 2 or lasting and len(persons) >= 3 and len(days) >= 2:
        level = "likely"
        why = f"2 separate sources agree on what and where" + (f": {names}." if names else ".") if n == 2 else f"{len(persons)} different people complained on {len(days)} different days."
    elif rows and all(r["source"] == "railway" for r in rows):
        level, why = "one", "Only a railway record shows it (via RailRadar): not an official confirmation, and nobody else has reported it yet."
    elif not inc["verified_at"] or inc["verification"] == "pending":
        level, why = "pending", inc["verify_reason"] if "waiting" in (inc["verify_reason"] or "") else "Not checked against other sources yet."
    else:
        level = "one"
        why = ("Only the agency's own notice speaks of it." if rows and all(r["source"] == "official" for r in rows) else "It was typed into the dashboard and no other source has it." if rows and not who
               else "Simulated or test report." if not rows else f"Only {names or 'one person'} reported it. No other source was found.") + beside
    if official and not said and level != "confirmed":
        why += " An official notice says only that it was planned."
    return {"level": level, "label": LABEL[level], "why": why, "parts": _parts(con, inc, by, who, n), "voices": n}


def _parts(con, inc, by, who, n):
    """What is confirmed of what, where, when and cause: "confirmed" (2 or more separate sources), "one source", "disputed" or "not stated"."""
    out = []
    for key, name in (("issue", "What"), ("location", "Where"), ("time", "When"), ("cause", "Cause")):
        c = by.get(key)
        if key in ("issue", "location") and n >= 2 and (not c or c["status"] != "contradicted"):
            state, note = "confirmed", f"{n} separate sources"
        elif not c:
            state, note = ("one source", "") if key in ("issue", "location") else ("not stated", "")
        elif c["status"] == "contradicted":
            state, note = "disputed", c["note"] or ""
        elif c["status"] == "supported":
            state, note = "confirmed", c["note"] or ""
        elif key == "time" and (c["claimed"] or "").startswith("First reported"):
            state, note = "not stated", c["claimed"]
        else:
            state, note = "one source", ""
        out.append({"name": name, "state": state, "note": note.replace("independent ", "separate ")})
    return out


def remember(con, inc_id, verdict, actor):
    """An official's verdict becomes a test example for the accuracy check. Only the posts' keys are kept: their text is deleted when its time is up."""
    import pipeline as p
    con.execute("CREATE TABLE IF NOT EXISTS review_examples(source TEXT, source_id TEXT, incident_id INTEGER, verdict TEXT, sub_category TEXT, place TEXT, actor TEXT, at TEXT, PRIMARY KEY(source, source_id))")
    con.execute("INSERT OR REPLACE INTO review_examples SELECT r.source, r.source_id, i.id, ?, i.sub_category, i.place, ?, ? FROM incident_reports r JOIN incidents i ON i.id=r.incident_id "
                "WHERE i.id=? AND r.source NOT IN ('demo', 'citizen', 'tomtom') AND COALESCE(r.is_test, 0)=0", (verdict, actor, p.now_iso(), inc_id))
