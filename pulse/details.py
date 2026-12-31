"""
"When, where, why" and the short description of an incident, in English and Tamil.

One AI request reads a few incidents at a time and names the road, junction or landmark, the cause and what happened. Nothing it says is taken on
trust: a name must be written in a report, a place must exist in OpenStreetMap near the stated area, numbers and place names of a description must be
in the reports and be the same in both languages. What fails is left out, and shown as "Not stated in the source".
"""
import hashlib, json, logging, re, time
from collections import Counter
from datetime import datetime, timedelta, timezone
import requests
from rapidfuzz import fuzz
import action, articles, busspeed, cma, dates, places, publishers, story

log = logging.getLogger("details")
BATCH, PER_DAY, ROOM = 4, 24, 5000                                    # incidents per AI request, requests per day (the free limit is shared with reading posts), characters of reports per request
EXACT, ROAD, NEAR, AREA = "Exact point", "On this road", "Near this landmark", "Area only"
LONG_ROADS = {"gst road": "GST Road", "omr": "Old Mahabalipuram Road (OMR)", "old mahabalipuram road": "Old Mahabalipuram Road (OMR)", "rajiv gandhi salai": "Rajiv Gandhi Salai (OMR)",
              "ecr": "East Coast Road (ECR)", "east coast road": "East Coast Road (ECR)", "poonamallee high road": "Poonamallee High Road", "mount road": "Anna Salai (Mount Road)",
              "anna salai": "Anna Salai (Mount Road)"}

PROMPT = """You write facts about transport problems in Chennai for city planners. Use ONLY the reports given for each incident. Never add, guess or infer a detail.
For each incident return:
- "road", "junction", "landmark": the most exact place where it happened, as {"name": "the name in English letters", "as_written": "the exact words in the report"}; null when the reports do not name one.
  A road is a street, a junction is a crossing or signal, a landmark is a flyover, subway, station, bus stand or building. An area such as Adyar or Tambaram is none of these.
- "direction": the exact words that state a direction of travel, or null.
- "cause": {"text": "the cause in English, 2 to 6 words", "quote": "the exact words in the report that state it"} or null. The cause is the reason behind the problem, never the
  problem itself: for cancelled trains it is "yard work", not "train cancellation"; for a crash it is "drunk driving", not "collision".
- "time": the exact words that state the time of day of the event, or null.
- "en": 2 or 3 short plain English sentences: what, where, when, cause and effect. When the report is only a headline, write ONE short sentence.
  Every statement must be in the reports: do not explain how or why it happened, and do not add a purpose or an effect, unless a report says so.
  Leave out what is not stated, and do not say that it is missing. Never write a clock time unless a report states the time of the event.
  Use your own words, not the newspaper's sentence. Write every number in digits. Do not name newspapers. No opinion or advice.
- "ta": the same sentences in simple Tamil, with the same places, dates and numbers, numbers in digits, months as names. Write every place name in Tamil letters,
  spelled as in the report or as given under "area".
"சாலை மறியல்" is people blocking the road in protest, not a diversion; "கழிவு நீர்" is sewage, not rain water. Of a protest give only the blocked road and, as the cause, what is
demanded ("Residents demand a subway"): never name or describe the people, party or group.
Use the dates as given under "date". A person's comment is a claim: write "a viewer says".
Return JSON, one item per incident, "id" is the number after "Incident": {"items": [{"id": 1, "road": null, "junction": null, "landmark": null, "direction": null, "cause": null, "time": null, "en": "...", "ta": "..."}]}

"""


def init(con):
    articles.init(con)
    con.execute("CREATE TABLE IF NOT EXISTS incident_details(incident_id INTEGER PRIMARY KEY, sig TEXT, at TEXT, data TEXT, en TEXT, ta TEXT, note TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS osm_names(q TEXT PRIMARY KEY, hits TEXT, at TEXT)")


# ---------------------------------------------------------------- what the reports say
def reports_of(con, inc_id):
    return [dict(r) for r in con.execute("SELECT source, source_id, text, url, posted_at, analysis FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom', 'demo') "
                                         "AND COALESCE(is_test, 0)=0 AND COALESCE(relation, 'original') != 'copy' ORDER BY posted_at", (inc_id,))]


RULES = "4"                                               # raise it when the prompt or the checks change: everything on today's page is then described again
def signature(reports):
    return hashlib.sha256((RULES + "|" + "|".join(sorted(r["source_id"] for r in reports))).encode()).hexdigest()[:16]


def chosen(reports, limit=5):
    """One report per publisher, articles we can open first: more of the same does not tell the AI more."""
    seen, out = set(), []
    for r in sorted(reports, key=lambda r: ("news.google." in (r["url"] or ""), story.is_comment(r["url"]))):
        k = publishers.origin(r) or r["url"]
        if k not in seen:
            seen.add(k); out.append(r)
    return out[:limit]


def material(con, inc, reports, now):
    """The text the AI reads about one incident, and the same text for checking its answer."""
    lines, long = [], 0
    for r in chosen(reports):
        extra = ""
        vid = story.video_id(r["url"])
        if vid and not story.is_comment(r["url"]):
            try:
                v = con.execute("SELECT intro FROM yt_videos WHERE video_id=?", (vid,)).fetchone()
            except Exception:
                v = None
            extra = (v and v["intro"] or "")[:300]
        elif r["source"] == "news" and long < 2:
            extra = articles.start_of(con, r, now, inc)
            long += bool(extra)
        lines.append((r["text"] or "")[:350].replace("\n", " ") + (f"\n  Article or description: {extra}" if extra else ""))
    return lines


def _norm(t):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\u0b80-\u0bff]+", " ", (t or "").lower())).strip()


def written(words, text):
    """Are these words really in the reports?"""
    w = _norm(words)
    return len(w) >= 3 and (w in _norm(text) or len(w) >= 8 and fuzz.partial_ratio(w, _norm(text)) >= 90)


# ---------------------------------------------------------------- the place on the map
def osm(con, name, near, now):
    """OpenStreetMap's places with this name in the metropolitan area: [{"name", "kind", "lat", "lon"}]. Only the name is sent. Kept for good."""
    import pipeline as p
    q = f"{name}|{near}"
    row = con.execute("SELECT hits FROM osm_names WHERE q=?", (q,)).fetchone()
    if row:
        return json.loads(row["hits"])
    w, s, e, n = cma.BBOX
    try:
        time.sleep(1.1)                                   # their rule: at most one request a second
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=p.UA, timeout=15,
                         params={"q": f"{name}, {near}, Tamil Nadu", "format": "jsonv2", "limit": 20, "countrycodes": "in", "viewbox": f"{w},{n},{e},{s}", "bounded": 1, "accept-language": "en"})
        r.raise_for_status()
        hits = [{"name": x.get("name") or "", "kind": x.get("category"), "type": x.get("type"), "lat": float(x["lat"]), "lon": float(x["lon"])} for x in r.json()]
    except Exception as ex:
        log.info("place search failed: %s", type(ex).__name__)
        return []
    con.execute("INSERT OR REPLACE INTO osm_names VALUES(?,?,?)", (q, json.dumps(hits), now))
    return hits


def find(con, name, inc, now, kinds=None):
    """The place with this name that lies in the stated area, or None. The name and the area must both agree."""
    import pipeline as p
    if inc["lat"] is None:
        return None
    reach = max(inc["radius_m"] or 0, 1000) + 1500
    good, hits = [], osm(con, name, inc["place"], now)
    bare = lambda n: re.sub(r"\s+(?:mrts |metro |suburban )?(?:railway )?station$", "", n, flags=re.I)
    stop = bare(name)
    if stop != name:                                      # the map calls "Avadi railway station" just "Avadi", a station
        hits = [{**h, "name": name} for h in hits + ([] if hits else osm(con, stop + " railway station", inc["place"], now)) if h.get("type") in ("station", "halt", "train_station") and fuzz.token_sort_ratio(_norm(bare(h["name"])), _norm(stop)) >= 80] or hits
    for h in hits:
        d = p.haversine_m(h["lat"], h["lon"], inc["lat"], inc["lon"])
        if fuzz.token_sort_ratio(_norm(h["name"]), _norm(name)) >= 80 and d <= reach and cma.inside(h["lat"], h["lon"]) and (not kinds or h["kind"] in kinds):
            good.append((d, h))
    return min(good, key=lambda g: g[0])[1] if good else None


def only_long_road(inc, reports):
    """'GST Road' alone does not say where on 28 km of road: the name of that road, when no area is named beside it."""
    import pipeline as p
    place = next((g for g in p.GAZ.places if g["name"] == inc["place"]), None)
    if not place:
        return None
    text = " ".join(story.own_words(r["text"]) for r in reports).lower()
    hit = [a for a, rx in place["rx"] if rx.search(text)]
    if hit and all(a in LONG_ROADS for a in hit):
        return LONG_ROADS[max(hit, key=len)]
    return "GST Road" if not hit and re.search(r"gst (?:road|ரோட்)", text) else None


def not_unplaced(con):
    """SQL that leaves out incidents of which only a long road is known: they have no single place, so they belong to no area, cluster or heat spot."""
    import pipeline as p
    names = [g["name"] for g in p.GAZ.places if any(a in LONG_ROADS for a in g["aliases"])]
    rows = con.execute(f"SELECT id, place FROM incidents WHERE lat IS NOT NULL AND place IN ({','.join('?' * len(names))})", names).fetchall()
    ids = [r["id"] for r in rows if (rep := reports_of(con, r["id"])) and only_long_road(r, rep)]
    return f" AND incidents.id NOT IN ({','.join(map(str, ids))})" if ids else ""


def locate(con, inc, reports, ans, text, now):
    """-> {"exactness", "road", "junction", "landmark", "lat", "lon"}: only names that are in the reports, only positions OpenStreetMap agrees with."""
    out = {"exactness": AREA, "road": None, "junction": None, "landmark": None, "lat": None, "lon": None}
    if inc["lat"] is None or inc.get("scope") not in (None, "point"):
        return {**out, "exactness": None}
    for k in ("road", "junction", "landmark"):
        v = ans.get(k)
        if isinstance(v, dict) and v.get("name") and written(v.get("as_written"), text) and _norm(v["name"]) != _norm(inc["place"]):
            out[k] = str(v["name"])[:80]
    long = only_long_road(inc, reports)
    if long and out["landmark"] and "road" in _norm(out["landmark"]).split():
        out["landmark"] = None                            # the road itself, given as a landmark
    if long:
        return {**out, "exactness": ROAD, "road": out["road"] or long, "unplaced": True}
    own = con.execute("SELECT p.lat, p.lon FROM raw_posts p JOIN incident_reports r ON r.source=p.source AND r.source_id=p.source_id WHERE r.incident_id=? AND p.lat IS NOT NULL AND p.source != 'tomtom' LIMIT 1", (inc["id"],)).fetchone()
    if own:
        return {**out, "exactness": EXACT, "lat": own["lat"], "lon": own["lon"]}
    for k, level, kinds in (("junction", EXACT, ("highway", "junction", "place", "man_made", "bridge")), ("landmark", NEAR, None), ("road", ROAD, ("highway",))):
        h = out[k] and k != "junction" and places.beside(out[k], inc["lat"], inc["lon"], max(inc["radius_m"] or 0, 1000) + 1500, ("road",) if k == "road" else ("stop",))
        h = h or out[k] and find(con, out[k], inc, now, kinds)      # our own files first; OpenStreetMap's server only for what they lack
        if h:
            return {**out, "exactness": level, "lat": h["lat"], "lon": h["lon"]}
    short = re.sub(r"\s+(?:junction|signal)$", "", out["junction"] or "", flags=re.I)
    if re.search(r"\b(?:flyover|bridge|subway)$", short, re.I) and (h := find(con, short, inc, now)):      # "Adyar flyover junction": the map knows only the flyover
        return {**out, "exactness": NEAR, "landmark": out["landmark"] or short, "lat": h["lat"], "lon": h["lon"]}
    if out["junction"] and (h := places.beside(out["junction"], inc["lat"], inc["lon"], max(inc["radius_m"] or 0, 1000) + 1500, ("stop",))):
        return {**out, "exactness": NEAR, "lat": h["lat"], "lon": h["lon"]}                  # the bus stop named after the junction
    if inc.get("main_category") in ("metro", "suburban"):
        return {**out, "exactness": NEAR, "landmark": out["landmark"] or f"{inc['place']} station"}
    return own_spot(out, inc)


def own_spot(data, inc):
    """The incident's own place may be a bus stop or a road (see places.find): that is more than "Area only"."""
    kind = data["exactness"] == AREA and not is_listed(inc["place"]) and places.named_spot(inc["place"], inc["lat"], inc["lon"])
    if not kind:
        return data
    k = "road" if kind == "road" else "landmark"
    return {**data, "exactness": ROAD if kind == "road" else NEAR, k: data[k] or inc["place"], "lat": inc["lat"], "lon": inc["lon"]}


def is_listed(place):
    import pipeline as p
    return any(g["name"] == place for g in p.GAZ.places)


# ---------------------------------------------------------------- the description
_WORDS = {**{w: str(n) for w, n in story._NUM.items()}, "இரு": "2", "இரண்டு": "2", "மூன்று": "3", "நான்கு": "4", "ஐந்து": "5", "ஏழு": "7", "எட்டு": "8", "பத்து": "10"}      # not ஆறு: also a river
def numbers(text):
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", (text or "").lower().replace("two-wheeler", "bike"))
    return set(str(int(x)) for x in re.findall(r"\d+", t)) | {_WORDS[w] for w in re.findall(r"[a-z]+|[\u0b80-\u0bff]+", t) if w in _WORDS and w != "one"}


def tamil_name(place):
    import pipeline as p
    return next((x for g in p.GAZ.places if g["name"] == place for x in g["aliases"] if p.TAMIL_RE.search(x)), None)


def places_in(text):
    import pipeline as p
    t = p.tr.tidy(text or "").lower()
    return {g["name"] for g in p.GAZ.places if any(rx.search(t) for _, rx in g["rx"])}


_SOUND = {**dict.fromkeys("கஹ", "k"), **dict.fromkeys("சஜஸஷஶ", "s"), **dict.fromkeys("டத", "t"), "ற": "r", **dict.fromkeys("பவ", "p"), **dict.fromkeys("மநனணஞங", "n"), "ர": "r", **dict.fromkeys("லளழ", "l")}
_LATIN = {**dict.fromkeys("kgqx", "k"), **dict.fromkeys("csjz", "s"), **dict.fromkeys("td", "t"), **dict.fromkeys("pbvwf", "p"), **dict.fromkeys("mn", "n"), "r": "r", "l": "l"}
def sound(word):
    """The consonants of a name, the same for its English and its Tamil spelling: Renigunta = ரேணிகுண்டா = rnknt."""
    w = re.sub(r"zh", "l", re.sub(r"(?<=[kgtdbp])h|(?<=s)h", "", re.sub(r"ch", "s", word.lower().replace("\u0bbe\u0bcd", "\u0bb0\u0bcd"))))
    return re.sub(r"(.)\1+", r"\1", "".join(_SOUND.get(c) or _LATIN.get(c, "") for c in w))


# words with a capital letter that are translated, not spelled out, so they are not compared as names
_COMMON = set("""collector superintendent residents jan feb mar apr jun jul aug sep sept oct nov dec court nagar avenue colony minister union state people passengers commuters january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday
 road street salai junction flyover bridge subway station railway rail metro bus buses train trains suburban express highway high main office university college hospital temple airport beach
 north south east west northern southern eastern western central division city greater corporation police traffic line phase stand stop terminus depot service the a an i taluk government
 chennai mtc cmrl gctp gcc mrts memu emu ac omr ecr gst nh lb""".split())
def names(en):
    """Names in an English text: words with a capital letter inside a sentence, or before another such word at its start."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+", en):
        w = re.findall(r"[A-Za-z][A-Za-z']*|[^\sA-Za-z]", s)
        for i, x in enumerate(w):
            follows = i + 1 < len(w) and (w[i + 1][0].isupper() or w[i + 1] in "-\u2013\u2011")
            if x[0].isupper() and x.lower() not in _COMMON and len(sound(x)) >= 2 and (i or follows):
                out.append(x)
    return out


def in_text(name, text):
    """Is this name in the text, in English or in Tamil letters? Tamil endings (-இல், -க்கு) are allowed for."""
    if re.search(rf"\b{re.escape(name.lower())}", text.lower()):
        return True
    if places_in(name) & places_in(text):                 # another name of the same place: Poonamallee = பூவிருந்தவல்லி
        return True
    n = sound(name)
    bent = n[:-1] + "t" if name.lower().endswith("m") and len(n) >= 4 else None      # தாம்பரம் -> தாம்பரத்தில்
    return any(k == n or bent and k.startswith(bent) and len(k) - len(bent) <= 2 or len(n) >= 3 and k.startswith(n) and len(k) - len(n) <= 2 and k[len(n):] in ("l", "k", "t", "n", "tl", "lr", "r", "kn", "tk") for k in map(sound, re.findall(r"[\u0b80-\u0bff]+", text)))


# words that only name the problem: not a cause
_PROBLEM = {"accident": "accident crash collision collided hit road bus buses car lorry vehicle vehicles two traffic", "cancelled": "suburban train trains service services cancellation cancellations cancelled full",
            "closed": "road flyover bridge closure closed", "congestion": "traffic heavy congestion jam jams slow", "delay": "delay delays delayed late train trains bus metro", "waterlogging": "water rainwater sewage stagnation stagnant accumulation accumulated waterlogging flooding on road", "pothole": "pothole potholes road damage damaged bad", "breakdown": "bus breakdown broke down broken",
            "_station": "station entrance exit closed closure lift escalator not working", "frequency": "bus train shortage few low insufficient frequency services lack of"}
def is_cause(words, sub):
    w = set(_norm(words).split())
    return bool(w) and not any(k in (sub or "") and w <= set(v.split()) for k, v in _PROBLEM.items())


def true_cause(text, quote):
    """The cause in the report's sense: when the quoted words say "drunk" and the AI writes "reckless driving", the words win."""
    said = [name for name, rx in publishers.CAUSES.items() if rx.search(quote)]
    return text if not said or any(publishers.CAUSES[n].search(text) for n in said) else said[0]


def cause_in(en, reports, lines):
    """The cause a checked description names ("because of railway work"), with the report's sentence that says it: the facts and the description must not disagree."""
    m = re.search(r"\b(?:because of|due to|caused by)\s+([^.,;]{4,60})", en)
    for name, rx in publishers.CAUSES.items() if m else ():
        if rx.search(m[1]) or "work" in name.split() and name != "metro work" and re.search(r"\bworks?\b", m[1]):
            for r, t in zip(chosen(reports), lines):
                q = next((x for x in re.split(r"(?<=[.!?:])\s+", t) if rx.search(x)), None)
                if q:
                    return {"text": m[1].strip(), "quote": q[:200], "by": publishers.publisher(r), "url": r["url"]}
    return None


def problem_with(en, ta, inc, text, days, unplaced=False):
    """Why a description may not be shown, or None."""
    import pipeline as p
    if not en or not ta or not p.TAMIL_RE.search(ta) or len(en) > 600:
        return "no description in both languages"
    if len(_norm(text)) < 200 and (len(re.findall(r"[.!?](?:\s|$)", en)) > 1 or len(en.split()) > 28):
        return "it says more than the one headline there is"
    if re.search(r"\b(?:no further|not provided|not stated|not known|no details|no information)\b", en, re.I):
        return "it talks about what is missing"
    if re.search(r"\b\d{1,2}[:.]\d\d\b", en) and not re.search(r"\d{1,2}[:.]\d\d", text):
        return "a clock time that is in no report"
    if unplaced and (_norm(inc["place"]) in _norm(en)):
        return "a place that is in no report: " + inc["place"]
    for x in names(en):
        if not in_text(x, text):
            return f"a name that is in no report: {x}"
        if not in_text(x, ta) and not (x.isupper() and len(x) <= 4):     # MKB is written எம்.கே.பி. in Tamil
            return f"a name that is missing or spelled differently in Tamil: {x}"
    if "அதிர்வெண்" in ta:
        return "the Tamil uses the physics word for frequency"
    a, b = numbers(en), numbers(ta)
    if a != b:
        return f"the numbers differ between English and Tamil: {sorted(a ^ b)}"
    known = numbers(text) | {str(int(x)) for d in days for x in d.split("-")}
    if a - known:
        return f"a number that is in no report: {sorted(a - known)}"
    here, there, source = places_in(en), places_in(ta), places_in(text) | {inc["place"]}
    if unplaced:
        here, there = here - {inc["place"]}, there - {inc["place"]}      # the gazetteer reads "GST Road" as this area
    if here - source:
        return f"a place that is in no report: {sorted(here - source)}"
    tamil = {g["name"] for g in p.GAZ.places if any(p.TAMIL_RE.search(x) for x in g["aliases"])}
    if (here & tamil) - there or there - here - source:
        return f"the places differ between English and Tamil: {sorted(((here & tamil) - there) | (there - here - source))}"
    if any(len(s) > 50 and fuzz.ratio(_norm(s), _norm(x)) >= 92 for s in re.split(r"(?<=[.!?])\s+", en) for x in re.split(r"\n|(?<=[.!?])\s+|\s-\s", text)):
        return "it repeats the newspaper's sentence"
    return None


# ---------------------------------------------------------------- running it
def _budget(con, take=False):
    day = dates.today().isoformat()
    was, _, n = ((con.execute("SELECT value FROM cursors WHERE source='details_calls'").fetchone() or [""])[0]).rpartition("|")
    n = int(n) if was == day else 0
    if take:
        con.execute("INSERT OR REPLACE INTO cursors VALUES('details_calls', ?)", (f"{day}|{n + 1}",))
    return n < PER_DAY


def wanted(con):
    """Incidents on the pages of today and the two days before, and those behind the top repeated problems, whose reports changed since they were last described."""
    import days, repeated
    import pipeline as p
    now = p.report_today()                               # the day that is published next comes first, then the day being filled
    ids = [r[0] for d in ([now - timedelta(days=1), now] if days.preparing(con) else [now])
           for r in con.execute("SELECT i.id FROM incidents i JOIN incident_days x ON x.incident_id=i.id WHERE x.date=? AND i.verification != 'rejected' AND COALESCE(i.review_status, 'pending') NOT IN ('rejected', 'merged') ORDER BY i.severity DESC", (d.isoformat(),))]
    ids += [r[0] for r in con.execute("SELECT i.id FROM incidents i JOIN incident_days d ON d.incident_id=i.id WHERE d.date >= ? AND i.verification != 'rejected' AND COALESCE(i.review_status, 'pending') NOT IN ('rejected', 'merged') "
                                      "GROUP BY i.id ORDER BY max(d.date) DESC, i.severity DESC", ((dates.today() - timedelta(days=2)).isoformat(),))]
    ids += [i for r in con.execute("SELECT t.was_in, t.went_to FROM taken_out t WHERE t.at > ?", ((datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),)) for i in r
            if i and con.execute("SELECT 1 FROM incidents WHERE id=? AND verification != 'rejected' AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged')", (i,)).fetchone()]      # both parts of a split are described again
    ids += [i for g in repeated.groups(con)["groups"][:5] for i in g["ids"]]
    # described already, and not waiting for its one second try
    have = {r["incident_id"]: r["sig"] for r in con.execute("SELECT incident_id, sig, en, data FROM incident_details") if r["en"] or json.loads(r["data"] or "{}").get("tries", 1) >= 2}
    out = []
    for i in dict.fromkeys(ids):
        reports = reports_of(con, i)
        if any(r["source"] != "railway" for r in reports) and have.get(i) != signature(reports):
            out.append((i, reports))
    return out


def run(con):
    """Describe the next few incidents. Called when everything else has been read. -> how many were done"""
    import pipeline as p
    if time.time() < p._ai["until"] or time.time() < _wait["until"] or not _budget(con):
        return 0
    todo = wanted(con)[:BATCH]
    if not todo:
        _wait["until"] = time.time() + 60
        return 0
    now, blocks, mats = p.now_iso(), [], {}
    for no, (i, reports) in enumerate(todo, 1):           # numbered 1, 2, 3: the AI does not repeat our own numbers reliably
        inc = dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
        lines = material(con, inc, reports, now)
        if blocks and sum(map(len, blocks)) + sum(map(len, lines)) > ROOM:
            break                                         # too long for one request on the free tier: the next one takes it
        days_ = sorted({p.parse_time(r["posted_at"]).astimezone(p.IST).date().isoformat() for r in reports if r["posted_at"]} | {d for d in (inc["start_date"], inc["end_date"]) if d})
        mats[no] = inc, reports, lines, days_
        when = event_day(inc, reports)
        day = datetime.fromisoformat(when["iso"]); day = f"{day.day} {MONTHS[day.month - 1][0]}"
        old = con.execute("SELECT note, en FROM incident_details WHERE incident_id=? AND sig=?", (i, signature(reports))).fetchone()
        again = f"\n(Your last answer for this incident was refused: {old['note']}. Correct that.)" if old and old["note"] and not old["en"] else ""
        short = "\n(Only a headline: write exactly ONE sentence of at most 25 words.)" if len(_norm("\n".join(lines))) < 200 else ""
        area = "only the road is known, name no area" if only_long_road(inc, reports) else " / ".join(filter(None, [p.where(inc), tamil_name(inc["place"])]))
        blocks.append(f"Incident {no}: {p.tx.label(inc['sub_category'] or inc['category'])}, area: {area}, date: {day} ({'stated' if when['label'] == 'stated' else 'day of the first report; the reports do not state the day of the event, so write reported on'})\n"
                      + "\n".join(f"- {x}" for x in lines) + short + again)
    con.commit()                                          # do not hold the database during the request
    _budget(con, take=True)
    out = p.llm_json(con, PROMPT + "\n\n".join(blocks))
    if out is None:
        _wait["until"] = time.time() + 1800
        con.commit()
        return 0
    got = {str(x.get("id")): x for x in out.get("items") or [] if isinstance(x, dict)}
    for no, (inc, reports, lines, days_) in mats.items():
        text = "\n".join(lines)
        i, ans = inc["id"], got.get(str(no)) or {}
        data = locate(con, inc, reports, ans, text, now)
        data["direction"] = ans["direction"] if isinstance(ans.get("direction"), str) and written(ans["direction"], text) else None
        data["time"] = ans["time"] if isinstance(ans.get("time"), str) and re.search(r"\d|morning|evening|night|noon|midnight|காலை|மாலை|இரவு|மதிய|அதிகாலை", ans["time"]) and written(ans["time"], text) else None
        c = ans.get("cause")
        if isinstance(c, dict) and c.get("text"):
            c["text"] = true_cause(str(c["text"]), str(c.get("quote") or ""))
        if isinstance(c, dict) and c.get("text") and written(c.get("quote"), text) and is_cause(c["text"], inc["sub_category"]):
            r = next((r for r, t in zip(chosen(reports), lines) if written(c["quote"], t)), None)      # its headline or its article
            data["cause"] = {"text": str(c["text"])[:80], "quote": str(c["quote"])[:200], "by": r and publishers.publisher(r), "url": r and r["url"]}
        en, ta = (str(ans.get(k) or "").strip() for k in ("en", "ta"))
        before = con.execute("SELECT data FROM incident_details WHERE incident_id=? AND sig=?", (i, signature(reports))).fetchone()
        data["tries"] = (json.loads(before["data"]).get("tries", 1) if before else 0) + 1
        bad = problem_with(en, ta, inc, text, days_, bool(data.get("unplaced")))
        if not bad and not data.get("cause"):
            data["cause"] = cause_in(en, reports, lines)
        if bad:
            log.info("description of incident %s hidden: %s", i, bad)
        con.execute("INSERT OR REPLACE INTO incident_details VALUES(?,?,?,?,?,?,?)",
                    (i, signature(reports), now, json.dumps(data, ensure_ascii=False), None if bad else en, None if bad else ta, bad))
        con.execute("UPDATE incidents SET updated_at=? WHERE id=?", (now, i))
        busspeed.recheck(con, i)                         # the exact place is known only now
    con.commit()
    return len(mats)


_wait = {"until": 0.0}


# ---------------------------------------------------------------- what the page shows
def event_day(inc, reports):
    """The day of the event: stated by the reports, or only the time of the first report. Never a mix of the two."""
    import pipeline as p
    if inc.get("start_date"):
        return {"label": "stated", "iso": inc["start_date"]}
    said = Counter()
    for r in reports:
        if r["posted_at"] and not story.is_comment(r["url"]):
            d = dates.stated_range(r["text"], p.parse_time(r["posted_at"]), weekdays=False)[0]
            if d:
                said[d.isoformat()] += 1
                continue
            a = json.loads(("analysis" in r.keys() and r["analysis"]) or "{}")
            if a.get("event_date_basis") == "stated" and a.get("event_date") and a["event_date"] <= p.parse_time(r["posted_at"]).astimezone(p.IST).date().isoformat():
                said[a["event_date"]] += 1                # looser words for the day ("last Monday night"), checked in reading.the_day
    if said:
        return {"label": "stated", "iso": said.most_common(1)[0][0]}
    return {"label": "reported at", "iso": p.parse_time(inc["first_seen"]).astimezone(p.IST).isoformat(timespec="minutes")}


def maps_link(data):
    """Google Maps opens only at a confirmed position: a point sent with the report, or a junction, station or landmark the report names and
    OpenStreetMap has. For an area or a long road there is no link, because it would look like an exact place."""
    if data["lat"] is None or data["exactness"] not in (EXACT, NEAR):
        return None
    return {"url": f"https://www.google.com/maps/search/?api=1&query={data['lat']:.6f},{data['lon']:.6f}", "label": "Open in Maps"}


def view(con, inc, reports=None):
    """"When, where, why" of one incident for the page. `inc` is a row as a dict."""
    reports = reports_of(con, inc["id"]) if reports is None else reports
    row = con.execute("SELECT * FROM incident_details WHERE incident_id=?", (inc["id"],)).fetchone()
    if row:
        data = json.loads(row["data"])
        if inc["lat"] is None or inc.get("scope") not in (None, "point"):
            data["exactness"] = None
    else:
        data = {"exactness": None if inc["lat"] is None or inc.get("scope") not in (None, "point") else AREA, "road": None, "junction": None, "landmark": None, "lat": None, "lon": None}
        if data["exactness"]:
            if (long := only_long_road(inc, reports)):
                data.update(exactness=ROAD, road=long, unplaced=True)
            elif inc.get("main_category") in ("metro", "suburban"):
                data.update(exactness=NEAR, landmark=f"{inc['place']} station")
            else:
                data = own_spot(data, inc)
    own = action.held(con, inc["id"])
    if inc["lat"] is not None and {"place", "spot"} & set(own):        # an official's place or site-visit point stands above what was read from the posts
        data = {**data, "unplaced": False}
        if "place" in own:
            data = own_spot({**data, "exactness": AREA, "road": None, "junction": None, "landmark": None, "lat": None, "lon": None}, inc)
        if "spot" in own and [*own].index("spot") >= ([*own].index("place") if "place" in own else 0):
            data.update(exactness=EXACT, lat=inc["lat"], lon=inc["lon"])
    when = {**event_day(inc, reports), "time": data.get("time")}
    if data.get("day") and when["label"] != "stated":     # the day the article states, entered after reading it
        when = {**when, "label": "stated", "iso": data["day"]}
    if when["label"] == "stated" and not data.get("time"):
        when["first_report"] = inc["first_seen"]
    why = data.get("cause") or None
    if why and not is_cause(why["text"], inc.get("sub_category")):
        why = None
    if not why and inc.get("cause") and is_cause(inc["cause"], inc.get("sub_category")):                      # the reading of the first report, shown with the words it was taken from
        for r in reports:
            a = json.loads(r["analysis"] or "{}")
            if a.get("cause") and (publishers.publisher(r) or r["source"] != "news"):
                why = {"text": inc["cause"], "quote": publishers.name_of(r["text"]) and articles_title(r["text"]) or (r["text"] or "")[:160], "by": publishers.publisher(r), "url": r["url"]}
                break
    en, ta = (row["en"], row["ta"]) if row else railway_text(reports) if reports and all(r["source"] == "railway" for r in reports) else (None, None)
    if "description" in own:
        en, ta = own["description"]["value"], None
    agency = inc.get("authority")
    known = agency and agency != "Local authority"
    missing = []
    if data["exactness"] == AREA or data.get("unplaced"):
        named = not data.get("unplaced") and (data["junction"] or data["landmark"])
        missing.append("Exact position on the map not confirmed" if named else "Exact spot not stated")
    if when["label"] != "stated":
        missing.append("Date of the event not stated" if not data.get("time") else "Day of the event not stated")
    if not why:
        missing.append("Cause not stated")
    if not known:
        missing.append("Responsible agency not known")
    return {"when": when, "exactness": data["exactness"], "road": data["road"], "junction": data["junction"], "landmark": data["landmark"], "direction": data.get("direction") or inc.get("direction"),
            "area": None if data.get("unplaced") else inc["place"], "unplaced": bool(data.get("unplaced")), "lat": data["lat"], "lon": data["lon"], "why": why, "agency": agency if known else None,
            "missing": missing, "maps": maps_link(data), "en": en, "ta": ta}


# ---------------------------------------------------------------- railway records: a fixed form, so no AI is needed
_TRAIN = re.compile(r"Train (\d+) .*?\(([^()]*(?:\([^()]*\))?[^()]*) to ([^()]*(?:\([^()]*\))?[^()]*)\): ([a-z, ]+)\.")
_name = lambda s: re.sub(r"\s*\([A-Z]{1,5}\)", "", s).strip().title().replace(" Jn", " Jn").replace("Puratchi Thalaivar Dr. Mgr Ctl Chennai", "MGR Chennai Central")
def railway_text(reports):
    """-> (English, Tamil) made from the railway record itself, or (None, None). Station names stay as in the record."""
    en, ta = [], []
    for r in reports[-2:]:
        t = r["text"] or ""
        m = _TRAIN.search(t)
        if not m:
            continue
        no, a, b, state = m[1], m[2], m[3], m[4]
        e, x = [], []
        if re.search(r"(?<!partially )cancelled", state):
            e.append("is cancelled"); x.append("ரத்து செய்யப்பட்டுள்ளது")
        if (c := re.search(r"Partially Cancelled from: (.+?\([A-Z]+\)) +to +(.+?\([A-Z]+\))", t)):
            e.append(f"does not run between {_name(c[1])} and {_name(c[2])}"); x.append(f"{_name(c[1])} – {_name(c[2])} இடையே இயங்காது")
        if (c := re.search(r"Diverted between: (.+?\([A-Z]+\)) +to +(.+?\([A-Z]+\))", t)):
            same = c[1] == c[2]
            e.append(f"is diverted {'at ' + _name(c[1]) if same else 'between ' + _name(c[1]) + ' and ' + _name(c[2])}")
            x.append(f"{_name(c[1])}{' பகுதியில்' if same else ' – ' + _name(c[2]) + ' இடையே'} மாற்றுப் பாதையில் இயக்கப்படுகிறது")
        if (c := re.search(r"start from Train Source: (.+?\([A-Z]+\)) at (\d\d:\d\d) (\d\d)-(\w{3}) \((\d\d):(\d\d) hrs", t)):
            month = datetime.strptime(c[4], "%b").month
            late = " ".join(filter(None, [int(c[5]) and f"{int(c[5])} h", int(c[6]) and f"{int(c[6])} min"]))
            late_ta = " ".join(filter(None, [int(c[5]) and f"{int(c[5])} மணி", int(c[6]) and f"{int(c[6])} நிமிடம்"]))
            e.append(f"starts from {_name(c[1])} at {c[2]} on {int(c[3])} {MONTHS[month - 1][0]}, {late} late"); x.append(f"{_name(c[1])} நிலையத்திலிருந்து {MONTHS[month - 1][1]} {int(c[3])} அன்று {c[2]} மணிக்கு, {late_ta} தாமதமாகப் புறப்படும்")
        if e:
            en.append(f"Train {no} from {a} to {b} {' and '.join(e)}."); ta.append(f"ரயில் {no} ({a} – {b}) {'; '.join(x)}.")
    return (" ".join(en), " ".join(ta)) if en else (None, None)


MONTHS = [("January", "ஜனவரி"), ("February", "பிப்ரவரி"), ("March", "மார்ச்"), ("April", "ஏப்ரல்"), ("May", "மே"), ("June", "ஜூன்"), ("July", "ஜூலை"), ("August", "ஆகஸ்ட்"), ("September", "செப்டம்பர்"),
          ("October", "அக்டோபர்"), ("November", "நவம்பர்"), ("December", "டிசம்பர்")]


def articles_title(text):
    return re.sub(r"\s+-\s+[^-|]{2,40}$", "", (text or "").split("\n")[0].strip())[:200]
