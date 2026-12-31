"""
Official notice or reported problem (B12). The difference is whether somebody planned it, not what kind of problem it is: a road closed by a flood is
a problem, a road closed for metro work is a notice.

A notice is only what a report shows to be planned: an official notice, planned work or an event as the reason, dates that were given beforehand, or an
agency that announced it. When no report says so, it is a reported problem. Staff can change the answer. Nothing leaves a list because of it.

Who ordered it and the alternatives are copied from the reports and the parts of articles already read. What they do not say is "Not stated in the
source". No AI call.
"""
import re, unicodedata
import dates
import planned
import story
import taxonomy as tx

NOTICE, PROBLEM = "notice", "problem"
LABEL = {NOTICE: "Official notice", PROBLEM: "Reported problem"}
CAN = planned.CAN | {"suburban_delay"}                      # Southern Railway's "changes in pattern of services" are filed as delays

# why something is shut or cancelled: somebody's plan, or something that went wrong
WORKS = re.compile(r"metro (?:rail )?(?:construction|works?)|construction|maintenance|engineering works?|yard|(?:line|traffic|power|mega) blocks?\b|track works?|(?:railway|road|bridge|civil) works?|renovat|remodel|"
                   r"celebrat|festival|procession|marathon|new year|\bVIP\b|"
                   r"பணி(?!யாள|யில்லை)|பராமரிப்பு|கொண்டாட்ட|திருவிழா|சீரமைப்பு|கட்டுமான", re.I)
WENT_WRONG = re.compile(r"flood|\brain|waterlog|inundat|sewage|accident|crash|collision|derail|\btree\b|collaps|cave[ds]? in|sinkhole|break ?down|broke|snag|glitch|fault|failure|\bfire\b|protest|blockade|roko|strike|"
                        r"மழை|வெள்ள|தேங்|தேக்க|விபத்து|மோதி|சரிந்|இடிந்|பழுது|கோளாறு|அறுந்|மறியல்|போராட்ட|தடம் ?புர", re.I)

# who can order it, and the words that say they did. A name alone ("for metro rail work") is not an order
_WHO = [("Greater Chennai Traffic Police", r"greater chennai traffic police|\bGCTP\b|(?:chennai |city )?traffic police|போக்குவரத்து (?:காவல்|போலீ)\S*"),
        ("Southern Railway", r"southern railway|தெற்கு ரயில்வே"),
        ("CMRL", r"\bCMRL\b|chennai metro rail(?: limited| ltd)?|மெட்ரோ (?:ரயில் )?நிர்வாக\S*"),
        ("Greater Chennai Corporation", r"greater chennai corporation|chennai corporation|\bGCC\b|சென்னை மாநகராட்சி"),
        ("MTC", r"\bMTC\b|மாநகர(?:ப்)? போக்குவரத்து(?:க்)? கழக\S*"),
        ("NHAI", r"\bNHAI\b|national highways authority"),
        ("Highways Department", r"highways department|நெடுஞ்சாலைத் ?துறை"),
        ("District Collector", r"collector|ஆட்சியர்"),
        ("Police", r"police|காவல் ?துறை|போலீ\S*")]
_DID = r"(?:announc|issued|notif|order(?:ed|s)\b|impos|declar|அறிவி|உத்தரவ)"
ORDER = [(name, re.compile(rf"(?:{rx})[^.|\n]{{0,60}}{_DID}|{_DID}\S*[^.|\n]{{0,12}}\bby (?:the )?(?:{rx})", re.I)) for name, rx in _WHO]
HEAD = re.compile(r"^\[Official notice: ([^,\]]+)")
ALTERNATIVE = re.compile(r"\balternat|\binstead\b|\b(?:be|been|are|were) diverted (?:at|through|via|to|towards)\b|\bmay (?:take|use)\b|\bcan (?:take|use)\b|\bspecial (?:trains?|buses|services?)\b|\bshuttle\b|மாற்று(?:ப்)? ?(?:வழி|பாதை)", re.I)

# a report ties an effect to the notice only when it names the closure or the cancellation
TIES = re.compile(r"clos(?:ed|ure)|\bshut|diver(?:t|sion)|cancel|metro work|\bblock(?:ed|age)?\b|மூட|மாற்று(?:ப்)? ?(?:வழி|பாதை)|ரத்து", re.I)


nfc = lambda s: unicodedata.normalize("NFC", s or "")     # some papers write Tamil vowel signs in two parts


def _set(con, inc_id):
    import action
    return action.held(con, inc_id).get("nature")


def judge(con, inc, reports):
    """-> (notice | problem, the reason in words). `reports`: rows with source, text, url and posted_at, as many as were known by then."""
    import pipeline as p
    staff = _set(con, inc["id"])
    if staff:
        return staff["value"], f"Set by {staff['actor']}"
    if inc["sub_category"] not in CAN:
        return PROBLEM, "This kind of problem is not planned beforehand"
    told = [r for r in reports if r["source"] in ("news", "official") and not story.is_comment(r["url"])]
    if any(r["source"] == "official" for r in told):
        return NOTICE, "An agency published it as a notice"
    if not told:
        return PROBLEM, "Only complaints or records tell of it, no notice"
    if inc["kind"] == "service_issue":
        return PROBLEM, "It is a complaint about the service"
    cause, titles = nfc(inc["cause"]), [story.own_words(nfc(r["text"])).strip().split("\n")[0] for r in told]
    if WENT_WRONG.search(cause):
        return PROBLEM, f"The reason given is {cause}"
    if WORKS.search(cause) or any(WORKS.search(t) and not WENT_WRONG.search(t) for t in titles):
        return NOTICE, "The reports give planned work or an event as the reason"
    if any(WENT_WRONG.search(t) for t in titles):
        return PROBLEM, "The reports say that something went wrong"
    if con.execute("SELECT 1 FROM planned_events WHERE incident_id=? AND status='happened'", (inc["id"],)).fetchone():
        return NOTICE, "It was announced beforehand"
    first = min((p.parse_time(r["posted_at"]).astimezone(p.IST).date().isoformat() for r in told if r["posted_at"]), default="9999")
    if (inc["end_date"] or "") > first or (inc["start_date"] or "") > first:
        return NOTICE, "The reports gave its dates beforehand"
    if who_ordered(told):
        return NOTICE, "An agency announced it"
    return PROBLEM, "No report says that it was planned"


def who_ordered(reports, extracts=()):
    """The agency that a report says announced or ordered it; None when no report says who."""
    for r in reports:
        m = HEAD.match(r["text"] or "")
        if m:
            return m[1].strip()
    for text in map(nfc, [r["text"] for r in reports] + list(extracts)):
        for name, rx in ORDER:
            if rx.search(text):
                return name
    return None


def _extracts(con, reports):
    """The parts of the articles that were read before, by address. Nothing is fetched here."""
    out = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='article_extracts'").fetchone():
        for u in {r["url"] for r in reports if r["url"]}:
            x = con.execute("SELECT extract FROM article_extracts WHERE url=? AND status='ok'", (u,)).fetchone()
            if x and x[0]:
                out[u] = x[0]
    return out


def alternatives(reports, extracts):
    """What the sources say to do instead, in their own words: up to two sentences, with the link."""
    out = []
    for r in reports:
        for text in (nfc(r["text"]), nfc(extracts.get(r["url"]))):
            for s in re.split(r"(?<=[.!?])(?<!\b[A-Z]\.)\s+|\n", text):
                s = re.sub(r"\s+-\s+[^-|]{2,40}$", "", s.strip())
                if ALTERNATIVE.search(s) and 20 <= len(s) and s not in [o["text"] for o in out]:
                    out.append({"text": s if len(s) <= 260 else s[:s.rfind(" ", 0, 260)] + " …", "url": r["url"] if (r["url"] or "").startswith("http") else None})
    out.sort(key=lambda o: len(o["text"]) < 60)                # a sentence with the route before a headline that only says there is one
    return out[:2]


def details(con, reports, start=None, end=None):
    """-> {"ordered_by", "start", "end", "alternatives"}; None or an empty list where the source does not say."""
    import pipeline as p
    ex = _extracts(con, reports)
    told = [r for r in reports if r["source"] in ("news", "official") and not story.is_comment(r["url"])]
    for r in sorted((r for r in told if r["source"] == "official" and r["posted_at"]), key=lambda r: p.parse_time(r["posted_at"]), reverse=True):
        a, b, _ = dates.plan_range(re.sub(r"^\[[^\]]*\]\s*", "", r["text"]), p.parse_time(r["posted_at"]))
        if a:
            start, end = a.isoformat(), b and b.isoformat()    # the newest dated notice; the date in its heading is only when it was issued
            break
    return {"ordered_by": who_ordered(told, ex.values()), "start": start, "end": end, "alternatives": alternatives(told, ex)}


def view(con, inc, reports):
    """What the pages show about one incident."""
    nature, why = judge(con, inc, reports)
    out = {"nature": nature, "label": LABEL[nature], "why": why}
    return {**out, **details(con, reports, inc["start_date"], inc["end_date"])} if nature == NOTICE else out


def _reports(con, inc_id, until="9999"):
    return [dict(r) for r in con.execute("SELECT source, text, url, posted_at FROM incident_reports WHERE incident_id=? AND source != 'tomtom' AND (posted_at IS NULL OR posted_at <= ?) ORDER BY posted_at DESC",
                                         (inc_id, until))]


def by_id(con, inc_id, until="9999"):
    return view(con, dict(con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()), _reports(con, inc_id, until))


def _tied(con, notice_id, effect_id):
    """Does a report say that the notice led to the effect? The effect's own report names the closure, or a report of the closure names the effect."""
    effect = con.execute("SELECT * FROM incidents WHERE id=?", (effect_id,)).fetchone()
    if any(TIES.search(nfc(t)) for t in [effect["cause"]] + [story.own_words(r["text"] or "") for r in _reports(con, effect_id)]):
        return True
    return any(tx.classify(part)[0] == effect["sub_category"] for r in _reports(con, notice_id) for part in re.split(r"[.!?|\n]+", story.own_words(r["text"] or "")) if part.strip())


def linked(con, inc_id, related):
    """The links to show. One between a notice and an effect needs a report that says so; the others stay as they are."""
    def keep(r):
        if r["role"] not in ("cause", "effect"):
            return True
        cause, effect = (inc_id, r["id"]) if r["role"] == "effect" else (r["id"], inc_id)
        inc = con.execute("SELECT * FROM incidents WHERE id=?", (cause,)).fetchone()
        return judge(con, dict(inc), _reports(con, cause))[0] != NOTICE or _tied(con, cause, effect)
    return [r for r in related if keep(r)]
