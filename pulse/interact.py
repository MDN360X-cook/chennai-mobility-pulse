"""
Citizen follow-up messages: draft -> authority review -> SIMULATED send.   (Phase F, slice 1)

What this is NOT: it never contacts anyone. Reddit forbids unsolicited automated messages and offers no messaging
access to us; we also store only hashed author IDs, so there is nobody to address. "Send" records the message in
the outbox as SIMULATED so the whole workflow can be shown. The sender is the project's own control room, never an
agency: the PDF forbids implying an official connection.
Rules enforced server-side: a person must approve every message; opted-out reporters are never drafted for;
a resolution notice needs the incident to be resolved; only individuals (not feeds, news or agencies) are contacted.
"""
import json
import pipeline as p

SENDER = "Chennai Mobility Pulse control room (demo)"
NOT_INDIVIDUALS = ("tomtom", "news", "official", "demo")       # feeds, publishers and agencies are not reporters to message
KINDS = ("resolution_notice", "follow_up")
DELIVERY = "SIMULATED - not delivered to any platform"


class InteractionError(ValueError):
    pass


NOTICE = {
    "english": "Hello, thanks for reporting {issue} at {place}. Update: reports now say it has cleared. If you still see "
               "a problem there, please reply and let us know. - {sender}, an automated civic-information assistant. "
               "Reply STOP to opt out.",
    "tanglish": "Vanakkam! {place} la {issue} pathi sonnadhukku nandri. Ippo adhu clear aayiduchu nu report vandhirukku. "
                "Innum problem irundha dhayavu seidhu sollunga. - {sender}, automated civic-information assistant. "
                "Niruthanum na STOP nu reply pannunga.",
    "tamil": "வணக்கம்! {place} இல் {issue} குறித்து தெரிவித்ததற்கு நன்றி. தற்போது அது சரியாகிவிட்டதாக தகவல்கள் வந்துள்ளன. "
             "இன்னும் பிரச்சினை இருந்தால் தயவுசெய்து தெரிவிக்கவும். - {sender}, தானியங்கி குடிமக்கள் தகவல் உதவியாளர். "
             "நிறுத்த STOP என பதிலளிக்கவும்.",
}
ASK = {   # one short question at a time, only for what is missing
    "direction": {"english": "which direction is affected", "tanglish": "endha direction affect aagudhu",
                  "tamil": "எந்த திசை பாதிக்கப்பட்டுள்ளது"},
    "status": {"english": "whether it is still happening", "tanglish": "ippavum nadakkudha",
               "tamil": "இன்னும் நடக்கிறதா"},
}
FOLLOW = {
    "english": "Hello, thanks for reporting {issue} at {place}. Could you tell us {q}? You do not have to reply. - {sender}, "
               "an automated civic-information assistant. Reply STOP to opt out.",
    "tanglish": "Vanakkam! {place} la {issue} pathi sonnadhukku nandri. {q} nu konjam solla mudiyuma? Reply panna "
                "avasiyam illa. - {sender}, automated civic-information assistant. Niruthanum na STOP nu reply pannunga.",
    "tamil": "வணக்கம்! {place} இல் {issue} குறித்து தெரிவித்ததற்கு நன்றி. {q} என்று சொல்ல முடியுமா? பதிலளிக்க வேண்டிய "
             "கட்டாயமில்லை. - {sender}, தானியங்கி குடிமக்கள் தகவல் உதவியாளர். நிறுத்த STOP என பதிலளிக்கவும்.",
}


def _lang(l):
    return l if l in ("english", "tamil") else "english" if l == "not known language" else "tanglish"       # tanglish and mixed share one template


def missing_for_followup(inc):
    """The single most useful missing detail (one question at a time), or None."""
    if not inc["direction"]:
        return "direction"
    if (inc["status"] or "unknown") == "unknown":
        return "status"
    return None


def eligibility(con, platform, author_ref):
    if con.execute("SELECT 1 FROM opt_outs WHERE author_ref=?", (author_ref,)).fetchone():
        return {"eligible": False, "reason": "The reporter opted out."}
    if platform in NOT_INDIVIDUALS:
        return {"eligible": False, "reason": "Not an individual reporter (feed, publisher or agency)."}
    why = {"reddit": "Reddit prohibits unsolicited automated messages and no messaging access is available."}.get(
        platform, "No messaging adapter is enabled for this platform.")
    return {"eligible": True, "real_send": False, "reason": f"Simulated only. {why}"}


def draft_for_incident(con, inc_id, kind, actor):
    """One draft per distinct individual reporter of the incident. Returns the drafts (new or already waiting)."""
    actor = (actor or "").strip()
    if not actor:
        raise InteractionError("Reviewer name is required.")
    if kind not in KINDS:
        raise InteractionError(f"Unknown kind '{kind}'.")
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not inc:
        raise InteractionError("Incident not found.")
    question = None
    if kind == "resolution_notice":
        if inc["status"] != "resolved":
            raise InteractionError("Only a resolved incident can get a resolution notice. Resolve it first.")
    else:
        question = missing_for_followup(inc)
        if not question:
            raise InteractionError("Nothing important is missing, so no follow-up question is needed.")
    seen, out = set(), []
    for r in con.execute("SELECT source, source_id, author_hash, analysis FROM incident_reports WHERE incident_id=? "
                         "AND COALESCE(relation, 'original') != 'copy' ORDER BY posted_at", (inc_id,)):
        if r["author_hash"] in seen:
            continue
        seen.add(r["author_hash"])
        if not eligibility(con, r["source"], r["author_hash"])["eligible"]:
            continue
        have = con.execute("SELECT id FROM interactions WHERE incident_id=? AND author_ref=? AND kind=? "
                           "AND status IN ('awaiting_review', 'sent_simulated')", (inc_id, r["author_hash"], kind)).fetchone()
        if have:
            out.append(have["id"])
            continue
        lang = _lang(json.loads(r["analysis"] or "{}").get("language") or inc["language"])
        issue = inc["category"].replace("_", " ")
        text = (NOTICE[lang] if kind == "resolution_notice" else FOLLOW[lang]).format(
            issue=issue, place=inc["place"], sender=SENDER, q=ASK[question][lang] if question else "")
        cur = con.execute("INSERT INTO interactions(incident_id, platform, source_id, author_ref, language, kind, "
                          "draft_text, status, created_at, note) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (inc_id, r["source"], r["source_id"], r["author_hash"], lang, kind, text, "awaiting_review",
                           p.now_iso(), f"drafted for review by {actor}"))
        out.append(cur.lastrowid)
    con.commit()
    if not out:
        raise InteractionError("No eligible reporter to message for this incident (feeds, publishers and opted-out "
                               "reporters are skipped).")
    return [get(con, i) for i in out]


def get(con, inter_id):
    r = con.execute("SELECT * FROM interactions WHERE id=?", (inter_id,)).fetchone()
    if not r:
        raise InteractionError("Message not found.")
    d = dict(r)
    d["reporter"] = "reporter #" + (d["author_ref"] or "")[:6]           # we only hold a hash, never a username
    return d


def approve(con, inter_id, actor, text=None):
    """A person approves (optionally after editing) and the message is 'sent' - simulated. Re-checks eligibility."""
    actor = (actor or "").strip()
    if not actor:
        raise InteractionError("Reviewer name is required.")
    m = get(con, inter_id)
    if m["status"] != "awaiting_review":
        raise InteractionError(f"This message is already {m['status']}.")
    elig = eligibility(con, m["platform"], m["author_ref"])
    if not elig["eligible"]:
        con.execute("UPDATE interactions SET status='blocked', note=? WHERE id=?", (elig["reason"], inter_id))
        con.commit()
        raise InteractionError("Blocked: " + elig["reason"])
    body = (text or m["draft_text"]).strip()
    if not body:
        raise InteractionError("The message is empty.")
    now = p.now_iso()
    con.execute("UPDATE interactions SET status='sent_simulated', draft_text=?, reviewed_by=?, reviewed_at=?, "
                "sent_at=?, delivery=? WHERE id=?", (body, actor, now, now, DELIVERY, inter_id))
    con.commit()
    return get(con, inter_id)


def reject(con, inter_id, actor, reason=""):
    actor = (actor or "").strip()
    if not actor:
        raise InteractionError("Reviewer name is required.")
    m = get(con, inter_id)
    if m["status"] != "awaiting_review":
        raise InteractionError(f"This message is already {m['status']}.")
    con.execute("UPDATE interactions SET status='rejected', reviewed_by=?, reviewed_at=?, note=? WHERE id=?",
                (actor, p.now_iso(), reason or "rejected by reviewer", inter_id))
    con.commit()
    return get(con, inter_id)


def opt_out(con, author_ref):
    """The reporter replied STOP: never draft for them again and cancel anything still waiting."""
    con.execute("INSERT OR IGNORE INTO opt_outs VALUES(?,?)", (author_ref, p.now_iso()))
    n = con.execute("UPDATE interactions SET status='cancelled', note='reporter opted out' "
                    "WHERE author_ref=? AND status='awaiting_review'", (author_ref,)).rowcount
    con.commit()
    return {"author_ref": author_ref, "cancelled": n}


def listing(con, status=None, limit=100):
    q, args = "SELECT * FROM interactions", []
    if status:
        q += " WHERE status=?"
        args.append(status)
    ids = [r["id"] for r in con.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit])]
    return [get(con, i) for i in ids]
