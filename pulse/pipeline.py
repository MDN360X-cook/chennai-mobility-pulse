"""
Chennai Mobility Pulse - intelligence pipeline.

raw_posts (filled by collectors.py)
  -> prefilter -> LLM extraction (batch of 10) -> gazetteer geocoding
  -> incident fusion -> VERIFICATION (searches other sources) -> incidents table
  -> the live map reads incidents (app.py)

LLM: Gemini free tier -> Groq free tier -> rule-based fallback (works with no key at all).
Verification sources are plug-ins: subclass EvidenceSource and add it to SOURCES.
"""
import os, re, csv, html, json, math, time, hashlib, sqlite3, logging, collections
from datetime import datetime, timezone, timedelta
from urllib.parse import quote_plus
import requests
from rapidfuzz import fuzz
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("pipeline")
HERE = os.path.dirname(os.path.abspath(__file__))
import sys
import cma, demo_ctx, dates, settings
import taxonomy as tx
import transit as tr
import action, kept, nlp_upgrade as nlp, places, planned, publishers, reading, same, split, story, trust
DEMO = demo_ctx.DEMO                                   # a hosted read-only snapshot; never true on your own machine
DB = demo_ctx.DEMO_DB if DEMO else settings.DB
if DEMO:
    demo_ctx.freeze_clock(sys.modules[__name__])       # "now" is the moment the snapshot was taken
UA = {"User-Agent": "ChennaiMobilityPulse/1.0 (hackathon research project)"}

CATEGORIES = tx.OLD                                       # the 11 names used before; incidents.category still holds the closest one
# a problem -> what it often causes. Used only to link incidents at the same place and time: a cause and its effect are never one incident (see same.py)
_ROAD_HITS = {"bus_delay", "bus_route_change", "bus_overcrowding", "bus_low_frequency"}
CAUSES = {"waterlogging": _ROAD_HITS | {"congestion", "road_closed", "bus_breakdown", "suburban_delay", "suburban_cancelled", "suburban_signal_fault", "metro_station"},
          "congestion": _ROAD_HITS,
          **{k: _ROAD_HITS | {"congestion"} for k in ("road_closed", "road_blockade", "road_work", "signal_not_working", "pothole", "illegal_parking")},
          **{k: _ROAD_HITS | {"congestion", "road_closed"} for k in ("accident", "obstruction")},
          "bus_accident": {"congestion", "road_closed"}, "bus_breakdown": {"congestion", "road_closed"},
          "suburban_cancelled": {"bus_overcrowding", "metro_overcrowding"}, "suburban_line_block": {"bus_overcrowding", "metro_overcrowding"},
          "suburban_derailment": {"bus_overcrowding", "metro_overcrowding", "congestion"},
          "metro_stopped": {"bus_overcrowding", "suburban_overcrowding"}}
MERGE_WINDOW_MIN, MIN_RADIUS_M = 60, 500
ACTIVE_HOURS = int(os.getenv("ACTIVE_HOURS") or 24)      # how long an incident stays on the live map after its last report
HISTORY_HOURS = max(168, ACTIVE_HOURS)                   # reports older than ACTIVE_HOURS but newer than this (a week) go to history only
DAILY = (os.getenv("FETCH_MODE") or "daily").lower() != "live"      # daily = every source once a day; live = every few minutes
FEEDS = ("tomtom", "railway")                            # data feeds: nobody "reported" these. TomTom is live view only (livetraffic.py); its name stays here so an old copy of the database is still read correctly
TYPED = ("citizen", "demo")                               # typed into our own form: anyone can write one, so it never confirms anything
LONG_LASTING = {"road_blocked", "train_disruption", "metro_disruption", "road_damage"}   # reports hours apart are the same problem
MOBILITY_RE = re.compile(
    r"traffic|accident|crash|collision|jam|block|waterlog|flood|thanni|water|bus|metro|train|"
    r"pothole|road|diversion|signal|stuck|closed|crowd|footpath|varala|late|delay|"
    r"போக்குவரத்து|விபத்து|தண்ணீர்|சாலை|பேருந்து|மெட்ரோ|"
    # Tanglish: vehicle, flood, rain, pothole, standing/stuck, congestion; plus road furniture
    r"vandi|vellam|mazhai|rain|kuzhi|pallam|nikkudhu|nikkuthu|nerisal|lorry|flyover|junction|vehicle|"
    # more Tanglish that carries a report with no English word: bridge, collided, fell, tree, closed, way, street, not moving
    r"paalam|mothi|idichi|vizhund|maram|adaich|moodi|vazhi|veedhi|nikkura|nagara|thengi|thekk|kootam|gundu|udanj|kedakku|"
    r"ambulance|breakdown|derail|தடம் ?புர|\bm?emus?\b|mrts|suburban|"
    r"plot ?hole|pot ?hole|pothol|trafic|traffik|acident|accidant|accidnt|signel|waterloging|"
    # Tamil script: congestion, flood, rain, pothole, train, bus (பஸ்), vehicle, signal, water standing, stuck, closed / closure, flyover
    r"நெரிசல்|வெள்ளம்|மழை|குழி|ரயில்|பஸ்|வாகன|சிக்னல்|தேங்கி|நிற்க|மூடப்ப|மூடல்|மேம்பால", re.I)

# A post with no mobility keyword is still worth the LLM's time when it names a known Chennai place and reads like a complaint
# ("Thousand lights la X neraya iruku enna pannurmaga"). The LLM then decides; sanitation and chatter are still rejected there.
PLACE_CUE_RE = re.compile(r"neraya|romba|iruku|irukku|irukkudhu|problem|issue|worst|pathetic|mosam|please|plz|help|avoid|pannurm|pannuvanga|seyyala|fix", re.I)

# ---------------------------------------------------------------- database
def today():
    """The Chennai calendar date."""
    return datetime.now(timezone.utc).astimezone(IST).date()

def report_day(iso):
    """Which daily report a post belongs to: by the time it was posted, from settings.DAY_START to the same hour of the next day."""
    return (parse_time(iso).astimezone(IST) - timedelta(hours=settings.DAY_START)).date()

def report_today():
    """The date whose report is being filled now. Before DAY_START that is still yesterday's."""
    return report_day(now_iso())

def day_begins(d):
    """The first moment of a daily report, in UTC."""
    return datetime(d.year, d.month, d.day, settings.DAY_START, tzinfo=IST).astimezone(timezone.utc)

def _clock(con):
    """Dates used by OPEN_SQL, read from this module's clock so a frozen snapshot and the tests see the same day everywhere."""
    con.create_function("today_ist", 0, lambda: today().isoformat())
    con.create_function("report_day", 1, lambda iso: report_day(iso).isoformat() if iso else "")
    con.create_function("service_since", 0, lambda: (datetime.now(timezone.utc) - timedelta(days=SERVICE_DAYS)).isoformat())

def db():
    if DEMO:                                            # the snapshot is a finished file: read-only, no schema work
        con = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
        con.row_factory = sqlite3.Row
        _clock(con)
        return con
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    _clock(con)
    try:
        con.execute("PRAGMA journal_mode=WAL")      # readers and the collectors no longer block behind a writer
    except sqlite3.OperationalError:
        pass                                        # another connection holds the file right now; WAL is retried next open
    con.executescript("""
    CREATE TABLE IF NOT EXISTS raw_posts(
        source TEXT, source_id TEXT, text TEXT, author_hash TEXT, posted_at TEXT, url TEXT,
        fetched_at TEXT, processed INTEGER DEFAULT 0, lat REAL, lon REAL, image_url TEXT,
        PRIMARY KEY(source, source_id));
    CREATE TABLE IF NOT EXISTS incidents(
        id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT, place TEXT, lat REAL, lon REAL,
        radius_m INTEGER, first_seen TEXT, last_seen TEXT, n_reports INTEGER DEFAULT 0,
        n_sources INTEGER DEFAULT 0, severity INTEGER DEFAULT 0, severity_band TEXT,
        authority TEXT, verification TEXT DEFAULT 'pending', verify_reason TEXT,
        verify_confidence REAL, verified_at TEXT, evidence TEXT, flags TEXT DEFAULT '{}',
        summary TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS incident_reports(
        incident_id INTEGER, source TEXT, source_id TEXT, text TEXT, url TEXT,
        author_hash TEXT, posted_at TEXT, image_url TEXT, PRIMARY KEY(source, source_id));
    CREATE TABLE IF NOT EXISTS llm_cache(key TEXT PRIMARY KEY, value TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS cursors(source TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS geo_cache(q TEXT PRIMARY KEY, lat REAL, lon REAL);
    CREATE TABLE IF NOT EXISTS claim_checks(
        incident_id INTEGER, claim TEXT, claimed TEXT, status TEXT, confidence REAL,
        supporting TEXT, contradicting TEXT, note TEXT, checked_at TEXT,
        PRIMARY KEY(incident_id, claim));
    CREATE TABLE IF NOT EXISTS interactions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id INTEGER, platform TEXT, source_id TEXT, author_ref TEXT,
        language TEXT, kind TEXT, draft_text TEXT, status TEXT, created_at TEXT, reviewed_by TEXT, reviewed_at TEXT,
        sent_at TEXT, delivery TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS opt_outs(author_ref TEXT PRIMARY KEY, at TEXT);
    CREATE TABLE IF NOT EXISTS review_actions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id INTEGER, at TEXT, actor TEXT, action TEXT,
        old_state TEXT, new_state TEXT, reason TEXT, details TEXT);
    CREATE TABLE IF NOT EXISTS status_log(
        incident_id INTEGER, at TEXT, old_status TEXT, new_status TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS related(cause_id INTEGER, effect_id INTEGER, at TEXT, PRIMARY KEY(cause_id, effect_id));
    CREATE TABLE IF NOT EXISTS evidence_log(
        incident_id INTEGER, at TEXT, n_reports INTEGER, n_independent INTEGER, verification TEXT, confidence REAL);
    """)
    for tbl, col in (("raw_posts", "lat REAL"), ("raw_posts", "lon REAL"), ("raw_posts", "image_url TEXT"), ("raw_posts", "reject_reason TEXT"), ("raw_posts", "llm_tries INTEGER DEFAULT 0"),
                     ("raw_posts", "next_try TEXT"), ("llm_cache", "at TEXT"),
                     ("incident_reports", "image_url TEXT"), ("incident_reports", "analysis TEXT"),
                     ("incidents", "status TEXT DEFAULT 'unknown'"), ("incidents", "direction TEXT"),
                     ("incidents", "cause TEXT"), ("incidents", "language TEXT"),
                     ("incidents", "n_independent INTEGER DEFAULT 0"), ("incidents", "completeness REAL"), ("incidents", "verified_n INTEGER"),
                     ("incidents", "peak_severity INTEGER"),
                     ("incidents", "review_status TEXT DEFAULT 'pending'"), ("incidents", "reviewed_by TEXT"),
                     ("incidents", "reviewed_at TEXT"), ("incidents", "review_note TEXT"),
                     ("incidents", "merged_into INTEGER"), ("incidents", "status_note TEXT"), ("incidents", "resolved_at TEXT"),
                     ("incidents", "escalation TEXT"), ("incidents", "escalated_at TEXT"),
                     ("incidents", "recirculated INTEGER DEFAULT 0"),
                     ("incidents", "pinned INTEGER DEFAULT 0"),
                     ("incidents", "stays INTEGER DEFAULT 0"),            # a closure or road works: open until someone says it reopened
                     ("incidents", "main_category TEXT"), ("incidents", "sub_category TEXT"),      # IDs from taxonomy.py
                     ("incidents", "category_note TEXT"),                 # why a person should check the category; NULL when it is clear
                     ("incidents", "long_distance INTEGER DEFAULT 0"),    # a long-distance train, not a suburban one
                     ("incidents", "kind TEXT DEFAULT 'incident'"),       # incident = happening now, service_issue = a continuing complaint
                     ("incidents", "scope TEXT"),                         # point, line, route or network; NULL = stored before Phase 4, see upgrade_transit()
                     ("incidents", "line_id TEXT"), ("incidents", "route_no TEXT"), ("incidents", "from_stop TEXT"), ("incidents", "to_stop TEXT"),
                     ("incidents", "start_date TEXT"), ("incidents", "end_date TEXT"),      # Chennai dates a notice gives; NULL when it gives none
                     ("incidents", "train_no TEXT"),
                     ("incidents", "first_told TEXT"),                    # when the event was first in the news, if that was before our first report
                     ("incidents", "tags TEXT"),                          # "auto-cab": a label for what has no category of its own yet
                     ("raw_posts", "is_test INTEGER DEFAULT 0"), ("incident_reports", "is_test INTEGER DEFAULT 0"),
                     ("incident_reports", "relation TEXT"), ("incident_reports", "similarity REAL")):
        try: con.execute(f"ALTER TABLE {tbl} ADD COLUMN {col}")
        except sqlite3.OperationalError: pass
    import days
    days.init(con)
    planned.init(con)
    same.init(con)
    import categories
    categories.init(con)
    import details, busspeed
    details.init(con)
    action.init(con)
    split.init(con)
    busspeed.init(con)
    kept.init(con)
    reading.init(con)
    kept.once(con)
    return con

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def parse_time(s):
    if not s:
        return datetime.now(timezone.utc)
    for fmt in (None, "%a, %d %b %Y %H:%M:%S %z"):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00")) if fmt is None else datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
    return datetime.now(timezone.utc)

IST = timezone(timedelta(hours=5, minutes=30))

def ist(t):
    """'29 Dec, 07:23 am', Chennai time, for text a person reads."""
    t = (parse_time(t) if isinstance(t, str) else t).astimezone(IST)
    return t.strftime("%d %b, %I:%M ") + t.strftime("%p").lower()

def apart(a, b):
    """'2 h 20 min after' / 'before': how far item time a is from report time b."""
    m = round((a - b).total_seconds() / 60)
    if abs(m) < 5:
        return "at the same time as"
    h, mm = divmod(abs(m), 60)
    return " ".join(x for x in (f"{h} h" if h else "", f"{mm} min" if mm else "") if x) + (" after" if m > 0 else " before")

def haversine_m(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return math.inf                                 # a line, route or network problem has no position: it is near nothing
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742000 * math.asin(math.sqrt(a))

# ---------------------------------------------------------------- gazetteer
def alias_rx(alias):
    """Whole-word search for a place name. \\b cannot be used for Tamil: it does not count vowel signs as letters, so a Tamil name
    never matched. Tamil also adds case endings (ஆவடி -> ஆவடியில், போரூர் -> போரூரில், தாம்பரம் -> தாம்பரத்தில்),
    so the end of the name may change."""
    if re.search(r"[஀-௿]", alias):
        return re.compile(r"(?<![\w஀-௿])" + re.escape(alias.removesuffix("ம்").rstrip("ு்")))
    return re.compile(rf"\b{re.escape(alias)}\b")

class Gazetteer:
    def __init__(self, path=os.path.join(HERE, "gazetteer.csv")):
        self.places = []
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                aliases = [tr.tidy(a.strip().lower()) for a in r["aliases"].split("|") if a.strip()]
                self.places.append({"name": r["name"], "aliases": aliases + [r["name"].lower()],
                                    "lat": float(r["lat"]), "lon": float(r["lon"]),
                                    "radius_m": int(r["radius_m"])})
                self.places[-1]["rx"] = [(a, alias_rx(a)) for a in self.places[-1]["aliases"]]

    def match(self, mention, fuzzy=True):
        """Exact alias inside the mention first, then (unless fuzzy=False) fuzzy match."""
        m = tr.tidy(mention).lower()
        best = None
        for p in self.places:
            for a, rx in p["rx"]:
                if rx.search(m) and (best is None or len(a) > best[1]):
                    best = (p, len(a))
        if best:
            return best[0]
        if not fuzzy:
            return None
        try:
            from rapidfuzz import fuzz
            # whole-word spans compared with ratio, not partial_ratio: partial_ratio matched Nanganallur to Sholinganallur
            # (shared ending) and Madipakkam to Thoraipakkam. 85 still accepts typos like "velachary" or "thambaram".
            toks = re.findall(r"[\w஀-௿]+", m)       # the Tamil block, whose vowel signs \w alone would split on
            spans = {" ".join(toks[i:j]) for i in range(len(toks)) for j in range(i + 1, min(i + 4, len(toks)) + 1)}
            # with the same number of words, every word must be close: "ganga nagar" is not "anna nagar"
            # dozens of places end in -pakkam: what stands before it decides ("Alapakkam" is not Kalpakkam)
            stem = lambda w: re.sub(r"(p+akk?am|vakkam|ப்?பாக்க\S*)$", "", w)
            near = lambda a, s: stem(a) == a or stem(s) == s or fuzz.ratio(stem(a), stem(s)) >= 85
            alike = lambda a, s: near(a, s) and (len(a.split()) != len(s.split()) or all(fuzz.ratio(x, y) >= 70 for x, y in zip(a.split(), s.split())))
            scored = max(((fuzz.ratio(a, s), p) for s in spans for p in self.places for a in p["aliases"] if alike(a, s)),
                         key=lambda x: x[0], default=(0, None))
            if scored[0] >= 85:
                return scored[1]
        except ImportError:
            pass
        return None

    def find_in_text(self, text):
        return self.match(text)

    def nearest(self, lat, lon):
        return min(self.places, key=lambda p: haversine_m(lat, lon, p["lat"], p["lon"]))

GAZ = Gazetteer()
tr.setup(alias_rx, GAZ.places)

def geocode(con, q, chennai=True):
    """OpenStreetMap's place search for a name our list lacks -> (lat, lon) or None. The answer may lie outside the CMA: the caller decides.
    1 request a second, answers kept for good. `chennai` adds "Chennai" to the question; the towns around it need the question without."""
    key = f"{'chennai' if chennai else 'cma'}|{q}"
    row = con.execute("SELECT lat, lon FROM geo_cache WHERE q=?", (key,)).fetchone()
    if row:
        return (row["lat"], row["lon"]) if row["lat"] is not None else None
    w, s, e, n = cma.BBOX
    try:
        time.sleep(1.1)
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=15,
                         params={"q": f"{q}, Chennai, Tamil Nadu" if chennai else f"{q}, Tamil Nadu", "format": "json", "limit": 10,
                                 "countrycodes": "in", "viewbox": f"{w},{n},{e},{s}"})      # the box only puts nearer places first
        r.raise_for_status()
        hits = [(float(x["lat"]), float(x["lon"])) for x in r.json()]
    except Exception as ex:
        log.debug("nominatim failed: %s", type(ex).__name__)
        return None                                     # not an answer, so not remembered
    res = next((h for h in hits if cma.inside(*h)), hits[0] if hits else None)
    con.execute("INSERT OR REPLACE INTO geo_cache VALUES(?,?,?)", (key, res[0] if res else None, res[1] if res else None))
    return res

def nominatim(con, q):
    """A place inside the Chennai Metropolitan Area with this name, or None."""
    return next((h for h in (geocode(con, q, c) for c in (True, False)) if h and cma.inside(*h)), None)

def search_place(con, names, text, local=False):
    """Look the names up in OpenStreetMap -> ((lat, lon, name) or None, was one found outside the CMA). Street and locality names repeat
    across Tamil Nadu, so a name counts only when the text or its feed is tied to this area."""
    outside = False
    for m in names:
        for with_chennai in ((True, False) if cma.about(text, local) else (False,)):
            hit = geocode(con, m, with_chennai)
            if hit and cma.inside(*hit):
                if cma.about(text, local):
                    return (*hit, m), False
            elif hit:
                outside = True
    return None, outside

def known_spot(p, names, ext=None):
    """A bus stop, a road or a Tamil area name from our own files (places.py) -> a place like those of our list, or None. Only for a post that is about this area."""
    text = p["text"] or ""
    if not cma.about(text, is_local(p)) or cma.another_city(text) or tr.OTHER_CITY.search(text) and not tr.CHENNAI.search(text):
        return None
    if (r := (ext or {}).get("road_en")):                # a road written in Tamil: the map has its English name
        text, names = f"{text} . {r['name']}", [*names, r["name"]]
    return places.find(text, names)

def beside_place(p, ext=None):
    """The place written beside "near", "at", "kitta" or "அருகே". Only asked when nothing the AI read can be found; places.py decides with its usual rules."""
    names = nlp.near_names(p["text"])
    return known_spot(p, names, ext) if names else None

# ---------------------------------------------------------------- LLM
def _gemini(prompt):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no gemini key")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    # key goes in a header, never the URL: requests puts the full URL in its error messages, which end up in the logs
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      headers={"x-goog-api-key": key}, timeout=60, json={
                          "contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": 0}})
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]

class TooLong(Exception):
    """The posts and their answers do not fit into one free request."""

FREE_TOKENS = 8000                                        # Groq's free limit for the question and the room for the answer together

def _groq(prompt):
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("no groq key")
    primary = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    # Each Groq model has its own free daily budget. When the primary is rate-limited, a bigger sibling answers instead of
    # the pipeline dropping to crude keyword rules. Set GROQ_FALLBACK_MODEL= (empty) to turn this off.
    fallback = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b")
    models = [primary] + ([fallback] if fallback and fallback != primary else [])
    for n, model in enumerate(models):
        body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}, "temperature": 0, "max_completion_tokens": 8000}
        if n:                                             # the bigger model refuses a request whose answer might pass the limit: ask only for the room that is left
            body["max_completion_tokens"] = max(1000, FREE_TOKENS - int(len(prompt) / 3.3) - 100)
        if "gpt-oss" in model:
            body["reasoning_effort"] = "low"          # reasoning models otherwise burn the token budget and cut the JSON
        r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=90,
                          headers={"Authorization": f"Bearer {key}"}, json=body)
        if r.status_code == 429 and n < len(models) - 1:
            log.info("groq %s rate-limited, trying %s", model, models[n + 1])
            continue
        if r.status_code in (400, 413):                   # mostly an answer that was not valid JSON (the same model would fail the same way again), or a prompt over the free size
            try: why = r.json()["error"]
            except (ValueError, KeyError, TypeError): why = {}
            log.warning("groq %s refused: %s, %s", model, why.get("code"), re.sub(r" in organization `\w+`", "", str(why.get("message")))[:260])
            if n < len(models) - 1:
                continue
        if r.status_code in (400, 413):
            raise TooLong(model)
        r.raise_for_status()
        data = r.json()
        answer = data["choices"][0]
        if (used := nlp.groq_usage_summary(data)):       # shows how much of the unchanged start of the prompt Groq had cached
            log.info("groq %s: %s", model, used)
        if answer.get("finish_reason") == "length":
            raise TooLong(model)
        return answer["message"]["content"]

_ai = {"until": 0.0}                                      # every model said "limit reached": reading posts waits until then

def _ai_limited(e):
    try: wait = float(e.response.headers.get("retry-after", 900))
    except ValueError: wait = 900
    if wait > 60:                                       # a minute limit passes by itself; a daily one is worth waiting for
        _ai["until"] = time.time() + min(max(wait, 300), 3600)
        log.warning("the free AI limit is used up: posts wait for %d min instead of being judged by keyword rules", (_ai["until"] - time.time()) // 60)

def llm_json(con, prompt):
    """Returns parsed JSON object, or None if every LLM is unavailable. Cached by prompt hash."""
    _ai["too_long"] = False
    key = hashlib.sha256(prompt.encode()).hexdigest()
    row = con.execute("SELECT value FROM llm_cache WHERE key=?", (key,)).fetchone()
    if row:
        return json.loads(row["value"])
    # Groq is the main model (the prompt was tuned and benchmarked on it). Gemini is only a safety net, used when Groq has
    # nothing left, and only if a key is set; it was NOT benchmarked on Tanglish. Better than the crude keyword rules.
    fns = [_groq] + ([_gemini] if os.getenv("GEMINI_API_KEY") else [])
    for n, fn in enumerate(fns):
        last = n == len(fns) - 1
        for attempt in range(3):
            try:
                out = json.loads(fn(prompt))
                con.execute("INSERT OR REPLACE INTO llm_cache(key, value, at) VALUES(?,?,?)", (key, json.dumps(out), now_iso()))
                return out
            except requests.HTTPError as e:
                # rate limit or 'busy': wait and retry only when there is no other model to move on to
                if e.response is not None and e.response.status_code in (429, 503) and attempt < 2 and last:
                    try: wait = float(e.response.headers.get("retry-after", 8))
                    except ValueError: wait = 8
                    time.sleep(min(wait + 1, 30)); continue   # free-tier rate limit: wait as told, retry twice
                log.warning("%s failed: %s", fn.__name__, e)
                if last and e.response is not None and e.response.status_code == 429:
                    _ai_limited(e)
                break
            except TooLong as e:
                log.warning("%s: too long for one free request (%s)", fn.__name__, e)
                _ai["too_long"] = last                    # _ask then sends the posts in two halves
                break
            except Exception as e:
                log.debug("%s unavailable: %s", fn.__name__, e); break
    return None

EXTRACT_PROMPT = """You extract mobility incidents in the Chennai Metropolitan Area from public posts written in English, Tamil or Tanglish.
"Chennai" below means that whole area: the city and the towns around it, such as Kancheepuram, Sriperumbudur, Chengalpattu, Mamallapuram,
Tiruvallur, Tiruttani, Arakkonam, Ponneri, Gummidipoondi and Uthukottai.
Return JSON: {"results": [ one object per post, same order ]}.
Each object:
{"i": <post index>, "is_mobility": true/false,
 "why_not": null when is_mobility is true, else one of "vague" (somebody does complain about roads or transport in the Chennai area, but names no
            place and no detail), "old" (a real problem here that was over long before the post), "update" (news of a project, tender, funding, policy or
            progress on roads or transport here), "politics" (attacks or praises a person or party, no transport problem), "other_city", "spam", "other".
            For an "update" also fill location_mentions, and as sub_category the problem the work is for (widening a jammed road -> congestion),
 "relevance": 0.0-1.0 (how sure this is a genuine, current mobility problem),
 "sub_category": one ID from the list below, or "overcrowding" when it does not say bus, metro or train, or null,
 "language": "english" | "tamil" | "tanglish" | "mixed",
 "sentiment": "urgent" | "frustrated" | "concerned" | "neutral",
 "location_mentions": [place names exactly as written],
 "location_confidence": 0.0-1.0 or null,
 "location_ambiguous": true if the place is vague ("near the station", "this road") else false,
 "minutes_ago": integer or null (how long before posting it started, e.g. "20 mins back" -> 20),
 "status": "ongoing" | "resolved" | "unknown",
 "kind": "incident" (one occurrence, now or on given dates) | "service_issue" (a continuing complaint: too few services, regular delays or crowding),
 "scope": "point" (one stop, station or road) | "line" (between stations, or a whole line) | "route" (a bus route) | "network" (all of Chennai),
 "line": the train or metro line, only when the post itself names it (its two end stations, or its colour), else null,
 "route_no": the MTC bus route number ("21G"), else null,
 "start_date", "end_date": "YYYY-MM-DD", the first and last day the problem or notice applies to, counted from the posting date given with each
          post ("today", "Sunday", "until January 3"); null when the post gives no date,
 "direction": direction of travel or affected side, else null,
 "cause": the underlying reason the author states (rain, accident, roadwork, breakdown, event, VIP movement),
          NOT the problem itself - "heavy traffic" is the issue, not a cause; null if no reason is given,
 "claims": {"issue": short text or null, "location": short text or null, "time": short text or null,
            "cause": short text or null, "service_impact": short text or null},
 "evidence_spans": [exact phrases from the post that support the fields above],
 "evidence": {"road_blocked": bool, "vehicles_stuck": bool, "injury": bool, "official_source": bool},
 "summary": "max 12 words in English"}
Rules: use null for anything the post does not say - never guess. "claims" holds only what the author asserts.
Only current, real incidents count as mobility. Opinions, jokes, old news, ads, general discussion -> is_mobility false.
BUT a complaint about a concrete road or transport problem at a named place IS a mobility report even when it is angry or
blames the government. Judge the concrete problem and ignore the political tone ("Nanganallur road is in a terrible state,
what is the government doing" -> pothole at Nanganallur). Only posts with no concrete road/transport problem at all
(pure politics, "everything is bad", "roads are bad everywhere in India") are false.
A post saying an incident has just cleared / reopened / normalised IS a mobility report: is_mobility true, status "resolved".
A NOTICE that a named Chennai road, flyover, bridge, bus or train service or station will be closed, diverted or cancelled on a coming day
("Adyar flyover to be closed on 29 December", "மேம்பாலம் நாளை மூடல்"), or that such a plan is called off or postponed, IS a mobility report too:
is_mobility true, the sub_category of what was planned, status "unknown". A new road or service that will open is not.
NOT mobility (is_mobility false): memes and jokes, retrospectives about past events or past years, comparisons or opinions
about other cities, petitions and advocacy, weather forecasts, classifieds, prices, travel tips, praise or general chat.
Bus, metro and suburban train posts. ACCEPT (is_mobility true), also when only a headline and when no exact place is given but it is
about Chennai: delays, cancellations (also ones announced for given dates), service changes, reduced or low frequency, too few buses
or trains, overcrowding, breakdowns, station faults (lift, escalator, entrance closed), ticket and ticketing faults, and passengers
asking for more or restored services because of a real shortage, even as a petition or demand: that is a service_issue with the
_low_frequency ID ("student writes postcard about bus shortage", "resume AC train services, commuters say"). A post marked "Chennai
edition" is from a Chennai city page, so it is about Chennai unless it names another city.
REJECT: new buses, trains or routes being introduced, construction progress, funding, tenders, advertising on tickets, awards, passenger
records, a timetable release with no disruption, tourism trips, a crime at a station that does not affect service, and bus, metro
or suburban problems of another city (Bengaluru, Mumbai, Delhi).
Problem types, as ID = meaning:
%s
How to choose: a road, flyover or bridge closed for metro construction is road_closed or road_work, never a metro_ ID: metro_ is the
passenger service only. An accident involving an MTC (city) bus is bus_accident; a private, omni, TNSTC, SETC or unnamed "government" bus
is accident. Any train derailment or collision is suburban_derailment, also a long-distance train; other long-distance train problems use
the suburban_ IDs too. A traffic signal that does not work is signal_not_working; a railway signal failure is suburban_signal_fault.
Crowding goes to the bus, metro or train that is named. When a post names a root problem and its effects (flooding AND buses not coming),
choose the root problem.
status: "ongoing" when the post describes the problem happening now (stuck, not moving, blocked, still rising),
"resolved" when it says cleared, "unknown" only when nothing indicates either.
Tanglish = Tamil written in English letters, mixed with English. Spelling is not fixed (nikkudhu/nikkuthu/nikudhu,
varala/varalai/varavae illa, la/le/ila = "in"), so read by sound. Judge what the post says is happening, not the language.
Glossary - traffic: "semma traffic"/"jam"=heavy, "vandi nagara matengudhu"=vehicles not moving, "nikkudhu"=standing/stuck,
"slow ah pogudhu"=moving slowly, "signal work aagala"=signal not working (signal_not_working).
Water: "thanni nikkudhu/thengi irukku/theengi irukku"=water standing, "vellam"=flood.
Road: "kuzhi"/"gundu kuzhi"/"pallam"=pothole, "plot hole"/"pot hole"/"plothole"=a common misspelling of pothole, "road mosama irukku"/"road nalla illa"/"road suthama nalla illa"=the road is in very
bad condition (pothole), "kedakku"=lying around, "udanju"=broken, "adaichuttaanga/moodiduchu"=closed, "vazhi illa"=no way
through, "maram vizhundhuduchu"=a tree fell, "paalam"=bridge, "diversion la anuppuraanga"=being diverted.
Protest: "சாலை மறியல்"/"மறியல்"/"road roko"=people block the road on purpose, NOT a diversion, a closure or road work (road_blockade; road_blocked true; summary "Road blocked by a protest";
cause: only what is demanded, "Residents demand a subway", null when not stated; never name the people, party or group taking part). "போராட்டம்"=protest (no road
problem unless a road or service is blocked). "கழிவு நீர்"/"கழிவுநீர்"=sewage, NOT rain water.
Accident: "mothiduchu/mothi"=collided, "vizhundhutaanga"=people fell, "adi pattuduchu"=got hurt, "ambulance vandhuruku"=ambulance came.
Bus/train/metro: "bus varala/varavae illa"=bus not coming (bus_delay), "late ah varudhu"=coming late, "break down aagiduchu"=stalled,
"romba crowd/kootam"=very crowded, "nikka idam illa"=no room to stand (overcrowding of that vehicle).
Time: "10 nimisham munnadi"=10 minutes ago, "1 mani neram aachu"=it has been 1 hour, "ippo thaan"=just now, "kaalaila"=this morning.
Status: "clear aayiduchu/ippo clear/normal aagiduchu"=cleared (resolved), "innum/ippavum nikkudhu"=still happening (ongoing).
Negation and filler: "illa/illai/venam"=not, "da/di/bro/machan/sir/pls"=filler. "ena panudhu/enna pannuraanga"=what are they doing (a
rhetorical jab, not a report by itself), "mokka/kalaai"=a lame joke or teasing.
Examples (these are only illustrations):
"Ashok Nagar la pipe udanju road la thanni oduthu, bike poga mudiyala" -> mobility, waterlogging, Ashok Nagar, ongoing.
"Mogappair la road mosama irukku, corporation enna pannuthu?" -> mobility (angry but a concrete road problem), pothole, Mogappair.
"Alwarpet la jam ippo clear, vandi poguthu" -> mobility, congestion, Alwarpet, status resolved.
"Bus stop pakkam romba traffic" -> mobility, congestion, but the place is vague so location_ambiguous true.
"Perambur la 20 nimisham munnadi accident aachu" -> accident, minutes_ago 20.
"Naan metro la daily poren, service romba nalla irukku" -> NOT mobility (praise). "Bus fare romba adhigam, government kavanikkanum" ->
NOT mobility (a price opinion). "Naalaiku mazhai varum nu sonnanga" -> NOT mobility (forecast).

Posts:
%s"""

NEW_PROMPT = reading.prompt(EXTRACT_PROMPT)

TAMIL_RE = re.compile(r"[஀-௿]")
RESOLVED_RE = re.compile(r"cleared|clear now|resolved|reopened|back to normal|moving now|normal now|clear aayiduchu", re.I)
ONGOING_RE = re.compile(r"\bstill\b|ongoing|right now|currently|stuck|not moving|nikkudhu|nikkuthu", re.I)

detect_language = nlp.detect_language                     # only a label: it never decides whether a post is kept

def normalize(ext, text):
    """Fill/repair the analysis fields so downstream code can rely on them (LLM output or rules)."""
    ext = dict(ext)
    ext["language"] = detect_language(text)          # by its letters and words: the AI also counted the video title above a comment
    if ext.get("minutes_ago") is None:                  # the AI's answer comes first
        ext["minutes_ago"] = nlp.extract_minutes_ago(text)
    if ext.get("status") not in ("ongoing", "resolved"):
        ext["status"] = "resolved" if RESOLVED_RE.search(text) else "ongoing" if ONGOING_RE.search(text) else "unknown"
    if ext.get("sentiment") not in ("urgent", "frustrated", "concerned", "neutral"):
        ext["sentiment"] = "neutral"
    try:
        ext["relevance"] = max(0.0, min(1.0, float(ext["relevance"])))
    except (KeyError, TypeError, ValueError):
        ext["relevance"] = 1.0 if ext.get("is_mobility") else 0.0
    c = (ext.get("cause") or "").strip().lower()
    if c in ("traffic", "traffic jam", "heavy traffic", "congestion", "jam", "none", "unknown") or             c == (ext.get("category") or "").replace("_", " "):
        ext["cause"] = None                         # the issue restated is not a cause
    ext.setdefault("claims", {}); ext.setdefault("evidence_spans", [])
    for k in ("direction", "cause", "location_confidence"):
        ext.setdefault(k, None)
    ext["location_ambiguous"] = bool(ext.get("location_ambiguous"))
    return ext

def rule_extract(text):
    """No-LLM fallback so the system never stops."""
    t = text.lower()
    sub, unclear = tx.classify(text)
    m = re.search(r"(\d+)\s*(min|mins|minutes)\s*(ago|back)", t)
    return {"is_mobility": bool(sub or unclear), "sub_category": sub or ("overcrowding" if unclear else None),
            "category": tx.SUBS[sub]["old"] if sub else "overcrowding" if unclear else None, "location_mentions": [text],
            "minutes_ago": int(m.group(1)) if m else None,
            "evidence": {"road_blocked": bool(re.search(r"block|closed", t) or tx.PROTEST.search(text)),
                         "vehicles_stuck": "stuck" in t, "injury": bool(re.search(r"injur|hurt|ambulance", t)),
                         "official_source": False},
            "direction": (lambda d: d.group(1) or d.group(2) if d else None)(
                re.search(r"towards?\s+([a-z]+)|([a-z]+)\s+side", t)),
            "summary": text[:80]}

def set_type(ext, text):
    """Settle the subcategory: the AI's ID if it is on the list, else the keyword rules; then the fixed rules. The main category and the
    old category name are looked up from it. "overcrowding" with no vehicle named stays undecided, for a person. A problem that fits nowhere is
    kept as Uncategorised. Where the AI and the keywords disagree, the AI's choice stays and a person is asked to check."""
    sub = said = ext.get("sub_category")
    if sub not in tx.SUBS and sub != "overcrowding":
        sub = rule_extract(text)["sub_category"] or tx.NOWHERE
    ext["category_note"] = None
    if sub:
        if (right := nlp.right_category(sub, text)) != sub:
            if right == "accident":                     # the road is still closed, that is a fact of its own
                ext["evidence"] = {**(ext.get("evidence") or {}), "road_blocked": True}
            sub = right
        sub, ext["category_note"] = tx.settle(sub, text)
    if sub and not ext["category_note"]:
        by_words = tx.classify(text)[0]
        if tx.is_hidden(sub):
            ext["category_note"], sub = f"It fits {tx.label(sub)}, which is hidden", tx.NOWHERE
        elif tx.excluded(sub, text):
            ext["category_note"] = f"An exclude keyword says it is not {tx.label(sub)}"
        elif said in tx.SUBS and not ext.get("_fallback") and by_words and by_words != sub and not tx.is_hidden(by_words):
            ext["category_note"] = f"The AI reads it as {tx.label(sub)}, the keywords as {tx.label(by_words)}"
    if sub == "bus_accident" and "certainty" in ext and reading.operator({**ext, "main_category": "mtc_bus"}, text) != "MTC":
        sub = "accident"                                # "MTC" only in the hashtags, or another company's bus: a road accident
    ext["tags"] = tx.tags(text) if sub == tx.NOWHERE else None
    ext["sub_category"], ext["main_category"] = sub, tx.main_of(sub)
    ext["category"] = tx.SUBS[sub]["old"] if sub else "overcrowding" if ext["category_note"] else None
    ext["long_distance"] = int(ext["main_category"] == "suburban" and tx.long_distance(text))
    return ext

def clean_text(t):
    """Remove HTML from a feed item. Google News adds a long link that only repeats the headline: it tripled the AI tokens per post
    and made unrelated headlines look alike to the copy check."""
    t = re.sub(r'<a href="https://news\.google\.com/[^>]*>.*?</a>(\s|&nbsp;)*(<font[^>]*>.*?</font>)?', " ", t or "", flags=re.S | re.I)
    t = html.unescape(re.sub(r"</?[a-z][^<>]*>", " ", t, flags=re.I)).replace("\xa0", " ")
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", t)).strip()

LOCAL_FEEDS = {hashlib.sha256(n.encode()).hexdigest()[:16] for n in ("Dinamani (Chennai)", "The Hindu (Chennai)")}      # city pages: their stories are about Chennai

def is_local(p):
    return p.get("author_hash") in LOCAL_FEEDS

def posted_note(p):
    """When a post was written, in Chennai time, so the AI can work out "today" and "Sunday"."""
    t = parse_time(p["posted_at"]).astimezone(IST) if p.get("posted_at") else None
    return "".join((f"(posted {t:%a} {t.day} {t:%b %Y}" if t else "(posting date unknown", ", Chennai edition" if is_local(p) else "", ") "))

# what a "today" or "on Sunday" in the text dates: a cancellation or planned change. "Accident today" has no last day
DATED = {"suburban_cancelled", "suburban_line_block", "suburban_station", "bus_route_change", "metro_stopped", "metro_station", "metro_parking"}

def set_when(ext, post):
    """kind, start_date and end_date. Dates written in the text win over the AI's reading; the AI's are used for looser wording."""
    sub, text = ext.get("sub_category"), post["text"] or ""
    ext["kind"] = tr.kind_of(sub, text, None if ext.get("_fallback") else ext.get("kind"))
    if ext["kind"] == "service_issue" and ext.get("status") == "resolved" and not RESOLVED_RE.search(text):
        ext["status"] = "ongoing"                       # "resume the AC trains" asks for something, it does not report it
    said = (ext.pop("start_date", None), ext.pop("end_date", None))
    ext["start_date"] = ext["end_date"] = None
    if not sub or not post.get("posted_at") or ext["kind"] == "service_issue":
        return ext
    at = parse_time(post["posted_at"])
    day = at.astimezone(IST).date()
    if sub in DATED:
        first, last = dates.stated_range(text, at, weekdays=False)
        if not (first or last):
            ok = []
            for s in said:
                try:
                    d = datetime.strptime(str(s), "%Y-%m-%d").date()
                    ok.append(d if timedelta(days=-60) <= d - day <= timedelta(days=366) else None)
                except ValueError:
                    ok.append(None)
            first, last = dates.stated_range(text, at)
            if any(ok) and (not (first or last) or ok[0] and ok[0] < day):      # looser wording, or "on Monday" said about last Monday
                first, last = ok
        if first and last and last < first:
            first = last = None
    elif sub in ("road_closed", "road_work"):           # "closed today" says when it began, not when it ends
        first, last = dates.stated_range(text, at, weekdays=False)
        last = dates.stated_end(text, at)
        first = first if first and (first > day or last) else None
    else:
        return ext
    ext["start_date"], ext["end_date"] = (d.isoformat() if d else None for d in (first, last))
    return ext

def misplaced(e, text):
    """Is this AI answer about another post of the batch? It must quote phrases of the post it answers; when none of them is in the post, the
    model has mixed up the posts. (In the first full fetch every answer below 85 was another post's.)"""
    said = [_norm(str(x)) for x in e.get("evidence_spans") or [] if x and _norm(str(x))]
    return bool(said) and max(fuzz.partial_ratio(x, _norm(text)) if len(x) <= len(_norm(text)) else fuzz.ratio(x, _norm(text)) for x in said) < 85

def _ask(con, posts, look=False):
    """-> {index: answer} for the posts the AI answered, without the answers that belong to another post."""
    numbered = "\n".join(f"[{i}] {posted_note(p)}{reading.shown(con, p, look) if reading.ON else p['text'][:600]}" for i, p in enumerate(posts))
    con.commit()                                         # do not hold the write lock while waiting for the AI
    out = llm_json(con, (NEW_PROMPT if reading.ON else EXTRACT_PROMPT) % (tx.guide(), numbered))
    if out is None and _ai.get("too_long") and len(posts) > 1:             # over the free size for one request: two halves
        half = len(posts) // 2
        log.info("extract: %d posts are too long for one request, asking in two halves", len(posts))
        (a, x), (b, y) = _ask(con, posts[:half], look), _ask(con, posts[half:], look)
        return {**a, **{i + half: r for i, r in b.items()}}, x or y
    results = {}
    if out and isinstance(out.get("results"), list):
        for r in out["results"]:
            if isinstance(r, dict) and isinstance(r.get("i"), int) and 0 <= r["i"] < len(posts):
                results[r["i"]] = {**r, "certainty": r.get("certainty")} if reading.ON else r
    return {i: r for i, r in results.items() if not misplaced(r, posts[i]["text"])}, bool(results)

def _ask_once(con, posts, look=False, fresh=False):
    """_ask, but the same headline from several papers is asked once and gets one answer; so does one that was read in the last two days."""
    if not reading.ON:
        return _ask(con, posts)
    out, first, same = {}, {}, {}
    for i, p in enumerate(posts):
        k = reading.head(p)
        if k and not look and not fresh and (old := reading.known(con, p)):
            out[i] = old
        elif k and k in first:
            same[i] = first[k]
        else:
            first[k or i] = i
    ask = sorted(first.values())
    got, answered = _ask(con, [posts[i] for i in ask], look) if ask else ({}, True)
    for n, r in got.items():
        out[ask[n]] = r
        reading.remember(con, posts[ask[n]], r)
    out.update({i: out[j] for i, j in same.items() if j in out})
    return out, answered

def extract_batch(con, posts, look=False, fresh=False):
    results, answered = _ask_once(con, posts, look, fresh)
    lost = [i for i in range(len(posts)) if i not in results]
    if answered and lost and len(posts) > 1 and _extra_call(con):      # it answers a few posts more reliably than ten
        log.info("extract: %d of %d answers were missing or about another post, asking again", len(lost), len(posts))
        con.commit()                                     # do not hold the write lock while waiting for the AI
        for n, r in _ask_once(con, [posts[i] for i in lost])[0].items():
            results[lost[n]] = r
    exts = []
    for i, post in enumerate(posts):
        e = results.get(i)
        if e is None:                                   # LLM missed this post (or is down): rules keep the system alive
            e = dict(rule_extract(post["text"]), _fallback=True)
        e = dict(e)
        e = set_type(e, post["text"]) if e.get("is_mobility") else {**e, "said_sub": e.get("sub_category"), "sub_category": None, "category": None}
        exts.append(set_when(reading.clean(normalize(e, post["text"]), post), post))
    n_rules = sum(1 for e in exts if e.get("_fallback"))
    log.info("extract: %d post(s) -> %d by LLM, %d by rules%s", len(exts), len(exts) - n_rules, n_rules,
             "  <-- LLM unavailable or rate-limited" if n_rules else "")
    return exts

# ---------------------------------------------------------------- source independence
COPY_SIM = 85          # token-sort similarity (0-100) at/above which two reports count as the same content

def _norm(t):
    return re.sub(r"\s+", " ", re.sub(r"https?://\S+|[^\w\s]", " ", (t or "").lower())).strip()

def similarity(a, b):
    a, b = _norm(a), _norm(b)
    return fuzz.token_sort_ratio(a, b) if a and b else 0.0

def classify_report(con, inc_id, post):
    """How a new report relates to what the incident already holds:
       copy     - near-identical text or the same image as an earlier report (a repost, not new evidence)
       update   - same author again, or one more comment under a video it already holds (counts as one source)
       original - a different author with their own wording (independent evidence)
    ponytail: lexical similarity, not embeddings; swap in sentence-transformers if paraphrases slip through."""
    return relation_to(post, con.execute("SELECT source, author_hash, text, image_url, url FROM incident_reports WHERE incident_id=? AND NOT (source=? AND source_id=?)",
                                         (inc_id, post.get("source") or "", post.get("source_id") or "")).fetchall())

def relation_to(post, rows):
    best = 0.0
    for row in rows:
        sim = similarity(post["text"], row["text"])
        best = max(best, sim)
        if sim >= COPY_SIM or (post.get("image_url") and post["image_url"] == row["image_url"]):
            return "copy", best
    if any(row["author_hash"] == post["author_hash"] for row in rows):
        return "update", best
    if (who := publishers.publisher(dict(post))) and any(publishers.publisher(dict(row)) == who for row in rows):
        return "update", best                           # the paper's own feed, its Google News entry and its YouTube channel are one voice
    vid = story.video_id(post.get("url"))
    if vid and any(story.video_id(row["url"]) == vid for row in rows) and not GAZ.match(story.own_words(post["text"]), fuzzy=False):
        return "update", best                           # a reaction to what the video shows, not another witness
    return "original", best

def log_evidence(con, inc_id):
    """Append a point to the incident's corroboration history whenever evidence or verdict changes."""
    i = con.execute("SELECT n_reports, n_independent, verification, verify_confidence FROM incidents WHERE id=?",
                    (inc_id,)).fetchone()
    last = con.execute("SELECT n_independent, verification, confidence FROM evidence_log "
                       "WHERE incident_id=? ORDER BY rowid DESC LIMIT 1", (inc_id,)).fetchone()
    cur = (i["n_independent"], i["verification"], i["verify_confidence"])
    if last is None or tuple(last) != cur:
        con.execute("INSERT INTO evidence_log VALUES(?,?,?,?,?,?)",
                    (inc_id, now_iso(), i["n_reports"], i["n_independent"], i["verification"], i["verify_confidence"]))

# ---------------------------------------------------------------- verification plug-ins
def evidence_window(inc):
    """The times an outside item must carry to say anything about this incident: a closure is written about for a day before and
    after, a jam only for a few hours."""
    cat = inc["category"]
    before, after = (24, 24) if cat in LONG_LASTING else (3, 12) if cat in ("accident", "waterlogging") else (3, 3)
    return parse_time(inc["first_seen"]) - timedelta(hours=before), parse_time(inc["last_seen"]) + timedelta(hours=after)

def in_window(inc, item):
    if item["source"] == "weather":
        return True                                     # already read for the hours before the report
    if not item.get("time"):
        return False                                    # an item without a time cannot be cross-checked
    t, (lo, hi) = parse_time(item["time"]), evidence_window(inc)
    return lo <= t <= hi

def author_ref(name):
    return hashlib.sha256(str(name).encode()).hexdigest()[:16]      # the same reference collectors.save() stores

def own_authors(con, inc):
    return {r["author_hash"] for r in con.execute("SELECT author_hash FROM incident_reports WHERE incident_id=?", (inc["id"],))}

class EvidenceSource:
    """Subclass this to add a new place to look for confirmation (future: X API, Instagram, CCTV...)."""
    name = "base"
    def search(self, con, inc):  # -> list of {"source","text","url","time","distance_m"?}
        return []

def about_same_service(inc, text):
    """For a problem without one place (a line, a route, the network): is this text about the same service, and the same line or route?"""
    main = inc["main_category"]
    if main not in tx.vehicles(text) or tr.OTHER_CITY.search(text) and not tr.CHENNAI.search(text) or tx.long_distance(text) != bool(inc["long_distance"]):
        return False
    if inc["route_no"]:
        return tr.route_no(text) == inc["route_no"]
    w = tr.locate(text, main, local=True)
    return inc["scope"] == "network" or w["scope"] == "network" and tr.CHENNAI.search(text) is not None or bool(inc["line_id"]) and w["line_id"] == inc["line_id"] or w["place"] == inc["place"]

def has_place(inc):
    return inc["lat"] is not None

def where(inc):
    """The place as the AI judge and a reader should see it: "Whole network" alone does not say whose."""
    return f"the whole Chennai {tx.MAIN_LABEL[inc['main_category']]} network" if inc.get("scope") == "network" and inc.get("main_category") else inc["place"]

def is_here(inc, item):
    """Outside evidence has to be about this area: an article on a lake in Srinagar says nothing about Adyar."""
    text = item.get("text") or ""
    if item["source"] == "weather" or "distance_m" in item:
        return True                                     # read, or measured, at the place itself
    place = next((p for p in GAZ.places if p["name"] == inc["place"]), None)
    named = inc["place"].lower() in text.lower() or bool(place and any(rx.search(text.lower()) for _, rx in place["rx"]))
    if cma.another_city(text):                          # other cities go first
        return named and not cma.FAR.search(text)
    if named:
        # "Avadi | Thiruvallur" is about Avadi, in the district of that name, not about the town
        return not (inc["place"] in story.DISTRICTS and inc["category"] != "accident" and has_place(inc) and any(
            g["name"] not in story.DISTRICTS and any(rx.search(text.lower()) for _, rx in g["rx"]) and
            haversine_m(g["lat"], g["lon"], inc["lat"], inc["lon"]) > max(inc["radius_m"] or 0, 5000) for g in GAZ.places))
    if tx.is_transit(inc["main_category"]) and (inc.get("train_no") and inc["train_no"] in text or about_same_service(inc, text)):
        return True                                     # the same train, line or route
    if not has_place(inc):
        return False
    if inc.get("_road") and re.search(rf"\b{re.escape(inc['_road'])}\b", text, re.I):
        return True
    near = GAZ.match(text, fuzzy=False)                 # a neighbouring name for the same spot, or the district of a crash
    return bool(near) and (haversine_m(near["lat"], near["lon"], inc["lat"], inc["lon"]) <= max(inc["radius_m"] or 0, 1500) or inc["category"] == "accident" and near["name"] in story.DISTRICTS
                           and haversine_m(near["lat"], near["lon"], inc["lat"], inc["lon"]) <= 45000)

class LocalCorpus(EvidenceSource):
    """Everything the collectors already gathered from OTHER platforms, published around the time of the incident."""
    name = "collected_posts"
    def search(self, con, inc):
        lo, hi = evidence_window(inc)
        place = next((p for p in GAZ.places if p["name"] == inc["place"]), None)
        # the platform that first reported it can't confirm itself; every OTHER platform can
        first = con.execute("SELECT source FROM incident_reports WHERE incident_id=? ORDER BY posted_at LIMIT 1",
                            (inc["id"],)).fetchone()
        own = {first["source"]} if first else set()
        hits = []
        for r in con.execute("SELECT source, text, url, posted_at, lat, lon FROM raw_posts "
                             "WHERE posted_at BETWEEN ? AND ? ORDER BY posted_at DESC LIMIT 5000", (lo.isoformat(), hi.isoformat())):
            if r["source"] in own or r["source"] in TYPED or r["source"] == "tomtom":
                continue
            near = (r["lat"] is not None and
                    haversine_m(r["lat"], r["lon"], inc["lat"], inc["lon"]) <= max(inc["radius_m"], 1000))
            named = (place and any(rx.search((r["text"] or "").lower()) for _, rx in place["rx"])) if has_place(inc) else about_same_service(inc, r["text"] or "")
            if near or named:
                hits.append({"source": r["source"], "text": (r["text"] or "")[:300], "url": r["url"], "time": r["posted_at"]})
                if r["lat"] is not None and has_place(inc):
                    hits[-1]["distance_m"] = int(haversine_m(r["lat"], r["lon"], inc["lat"], inc["lon"]))
            if len(hits) >= 8:
                break
        return hits

class NewsSearch(EvidenceSource):
    """Google News search (free RSS, no key) on the days of the event: two or three short questions, one from the sentence that says what
    happened, one from the place and the kind of problem, one in Tamil. An outlet never confirms its own report."""
    TAMIL = {"accident": "விபத்து", "train_disruption": "ரயில்", "waterlogging": "மழைநீர்", "congestion": "போக்குவரத்து நெரிசல்", "road_blocked": "சாலை மூடல்",
             "metro_disruption": "மெட்ரோ", "bus_delay": "பேருந்து", "bus_breakdown": "பேருந்து", "road_damage": "சாலை பள்ளம்", "pedestrian": "நடைபாதை"}
    SMALL = set("a an the and or of in on at to for from by with near after before is are was were be been being has have had it its this that who which while as "
                "chennai people person says said reported report due into over during around between under when there not no one two three several many".split())
    name = "news_search"
    WORDS = {"accident": "accident OR crash OR derail", "train_disruption": "train", "waterlogging": "waterlogging OR flooding", "congestion": "traffic",
             "road_blocked": "road closed OR traffic", "metro_disruption": "metro", "bus_delay": "bus",
             "bus_breakdown": "bus", "overcrowding": "crowd", "road_damage": "road damage OR pothole",
             "pedestrian": "footpath"}
    SERVICE = {"mtc_bus": ("Chennai MTC bus", "சென்னை மாநகர பேருந்து"), "metro": ("Chennai Metro (delay OR disruption OR crowd OR ticket OR service)", "சென்னை மெட்ரோ ரயில்"),
               "suburban": ("Chennai (suburban OR EMU OR MRTS) (train OR service)", "சென்னை புறநகர் ரயில்")}
    def questions(self, con, inc):
        near = inc["lat"] is None or haversine_m(inc["lat"], inc["lon"], 13.08, 80.27) < 30000      # papers do not write "Chennai" about Kancheepuram
        city = " Chennai" if near else ""
        words = f'"{inc["place"]}"{city} ({self.WORDS.get(inc["category"], "traffic")})'
        place = next((p for p in GAZ.places if p["name"] == inc["place"]), None)
        tamil = next((a for a in (place or {}).get("aliases", []) if TAMIL_RE.search(a)), None)
        tamil = tamil and f"{tamil} {self.TAMIL.get(inc['category'], '')}".strip()
        if not has_place(inc):
            words, tamil = self.SERVICE[inc["main_category"]]
            extra = inc["route_no"] or (" ".join(f'"{s}"' for s in (inc["from_stop"], inc["to_stop"]) if s))
            words = f"{words} {extra}".strip()
        said = next((a.get("event_en") or a.get("summary") for a in (json.loads(r[0] or "{}") for r in con.execute(
            "SELECT analysis FROM incident_reports WHERE incident_id=? AND COALESCE(is_test, 0)=0 ORDER BY posted_at", (inc.get("id"),))) if a.get("event_en") or a.get("summary")), "")
        spot = set(re.findall(r"[a-z]+", (inc["place"] or "").lower()))
        key = list(dict.fromkeys(w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", said) if w.lower() not in self.SMALL | spot))[:4]
        event = " ".join([inc["place"] if has_place(inc) else "", *key]).strip() + city
        return ([(event, "en")] if len(key) >= 2 else []) + [(words, "en")] + ([(tamil, "ta")] if tamil else [])

    def earlier(self, con, inc):
        """When the news first told of this accident or derailment, up to 10 days before our first report. Only for news without a date of its own."""
        rows = con.execute("SELECT source, text, posted_at FROM incident_reports WHERE incident_id=? AND COALESCE(is_test, 0)=0 AND posted_at IS NOT NULL ORDER BY posted_at", (inc["id"],)).fetchall()
        if not rows or not has_place(inc) or any(r["source"] != "news" for r in rows):
            return None
        return reading.older(rows[0]["text"], inc["sub_category"], inc["place"], parse_time(rows[0]["posted_at"]))

    def search(self, con, inc):
        import feedparser
        lo, hi = evidence_window(inc)
        dates = f"after:{lo - timedelta(days=1):%Y-%m-%d} before:{hi + timedelta(days=1):%Y-%m-%d}"
        queries = self.questions(con, inc)
        own, seen, hits = own_authors(con, inc), set(), []
        for q, hl in queries:
            n = 0
            try:
                feed = feedparser.parse(requests.get(f"https://news.google.com/rss/search?q={quote_plus(q + ' ' + dates)}&hl={hl}"
                                                     f"{'-IN' if hl == 'en' else ''}&gl=IN&ceid=IN:{hl}", headers=UA, timeout=20).content)
            except Exception as e:
                log.debug("news verify failed: %s", e); continue
            for e in feed.entries:
                outlet = (e.get("source") or {}).get("title") or "News"
                t = e.get("published_parsed")
                item = {"source": "news", "name": outlet, "text": e.title, "url": e.link,
                        "time": datetime(*t[:6], tzinfo=timezone.utc).isoformat() if t else None}
                if author_ref(outlet) in own or e.title in seen or not in_window(inc, item) or not MOBILITY_RE.search(e.title):
                    continue
                seen.add(e.title); hits.append(item); n += 1
                if n == 5:
                    break
        return hits

class YouTubeNews(EvidenceSource):
    """Headlines of the Tamil news channels, stored by the daily fetch (no request here). A channel never confirms its own report."""
    name = "youtube_news"
    def search(self, con, inc):
        place = next((p for p in GAZ.places if p["name"] == inc["place"]), None)
        if not place and has_place(inc):
            return []
        lo, hi = evidence_window(inc)
        z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
        own, hits = own_authors(con, inc), []
        try:
            rows = con.execute("SELECT * FROM yt_videos WHERE published_at BETWEEN ? AND ? ORDER BY published_at", (z(lo), z(hi))).fetchall()
        except sqlite3.OperationalError:                # nothing fetched yet
            return []
        for r in rows:
            text = f"{r['title']}. {r['intro'] or ''}"
            if author_ref(r["channel"]) not in own and MOBILITY_RE.search(text) and (
                    any(rx.search(text.lower()) for _, rx in place["rx"]) if has_place(inc) else about_same_service(inc, text)):
                hits.append({"source": "youtube", "name": f"{r['channel']} (YouTube)", "text": text[:300],
                             "url": f"https://www.youtube.com/watch?v={r['video_id']}", "time": r["published_at"]})
        return hits[:5]

class WeatherRain(EvidenceSource):
    """Rainfall at the incident's location (Open-Meteo, a weather MODEL, not a rain gauge). It can only support a rain or water cause:
    when no rain is recorded it says nothing, because a coarse model must not overrule a person (a burst pipe floods dry roads too).
    The reading covers the 6 hours before the first report."""
    name = "weather"
    def search(self, con, inc):
        if not has_place(inc):
            return []                                   # rain has to be read at a place
        text = f"{inc.get('cause') or ''} {inc.get('summary') or ''}".lower()
        if inc["category"] != "waterlogging" and not re.search(r"rain|water|flood|mazhai|thanni|vellam|மழை|வெள்ளம்|தண்ணீர்", text):
            return []
        try:
            import weather
            r = weather.rain(inc["lat"], inc["lon"], inc["first_seen"])
        except Exception as e:
            log.debug("weather verify failed: %s", e); return []
        said = " ".join(x[0] or "" for x in con.execute("SELECT text FROM incident_reports WHERE incident_id=?", (inc["id"],))) if con and inc.get("id") else ""
        if r["mm_6h"] < trust.MIN_RAIN or trust.SEWAGE.search(f"{text} {said}"):
            return []                                   # too little to flood a road, or the water did not come from the sky
        return [{"source": "weather", "text": f"Weather model (Open-Meteo): {r['mm_6h']} mm of rain at this location in the 6 hours before the report "
                                              f"({r['mm_3h']} mm in the last 3), up to {ist(r.get('to') or inc['first_seen'])}.",
                 "name": "Open-Meteo", "url": r.get("url") or "https://open-meteo.com/", "time": r.get("to") or inc["first_seen"]}]

class BusSpeeds(EvidenceSource):
    """How fast MTC buses moved beside the place at that hour (busspeed.py). It can only support a traffic jam, where the exact place and the hour
    are known. It says nothing about the cause or the place, no reading proves nothing, and it is never shown to the AI judge."""
    name = "bus"
    def search(self, con, inc):
        if inc["category"] != "congestion" or not inc.get("id"):
            return []
        import busspeed
        r = busspeed.check(con, inc)
        if not r["supports"]:
            return []
        return [{"source": "bus", "name": "MTC buses, via reclaim.city", "url": busspeed.CREDIT_URL, "time": x["at"], "distance_m": x["distance_m"],
                 "text": f"{busspeed.sentence(x)} ({x['from'][:24] or 'stop'} to {x['to'][:24] or 'stop'}, {x['buses']} buses)"} for x in r["items"] if x["jam"]]

SOURCES = [LocalCorpus(), NewsSearch(), YouTubeNews(), WeatherRain(), BusSpeeds()]   # <- add future sources here

# ---------------------------------------------------------------- claim-level verification
# A report is split into claims; each claim is checked on its own. The incident status is a deterministic
# roll-up of the claim results, so "many posts" or one official delay notice never blanket-confirms everything.
SOURCE_LABEL = {"news": "News", "youtube": "YouTube", "official": "An official notice", "railway": "RailRadar",
                "bus": "MTC bus speeds", "citizen": "A typed report", "reddit": "Reddit", "mastodon": "Mastodon"}
CLAIMS = ("issue", "location", "time", "cause", "service_impact")
CLAIM_NAMES = {"issue": "Issue", "location": "Place", "time": "Time", "cause": "Cause", "service_impact": "Impact"}

CLAIM_PROMPT = """You verify the individual claims of a reported mobility incident in Chennai.
Incident: %s at %s, reported from %s to %s (Chennai time, as are all times below).
Claims asserted by the reports (and by whom):
%s
Reports already attached to this incident (R):
%s
Evidence from other sources (E):
%s
For EACH claim above decide, using only R and E items written by someone other than the claim's own author:
- "supported": an independent item explicitly describes the same thing for that claim
- "contradicted": an independent item says otherwise (cleared, a different place, time or cause)
- "unverified": no independent item addresses that claim
Rules: a post never supports its own claim. An item about the same place or a general topic does not support the issue.
An item about a different occasion (an earlier
or later day, a plan that was not carried out) does not support a claim: compare the times. A traffic jam nearby does not confirm an accident,
a flooded road or a closure. A request to resume or restore a service means that it is stopped, not that it runs again. A confirmed delay or closure does not confirm its stated cause. Source "official" means an agency statement.
Return JSON: {"claims": {"<claim name>": {"status": "...", "confidence": 0.0-1.0, "supporting": ["R1", "E2"], "contradicting": [], "quotes": {"R1": "the exact words copied from R1 that prove it", "E2": "the exact words copied from E2"}, "note": "one short sentence"}}}
Every cited item needs its own quote, in its own language, no translation. An item that only announces something for later ("will be closed") supports nothing that has happened.
Include only the claims listed."""

# "Resume AC train services, commuters tell Southern Railway": a request for a service or road that is NOT available. It never shows that it is running.
_BACK = r"(?:resum|restor|re-?open|re-?start|bring(?:ing)? back|reinstat)"
REQUEST_RE = re.compile(rf"^\W*(?:please |pls )?(?:resume|restore|re-?open|restart|bring back|reinstate)\b|\b(?:demand|urg|seek|request|appeal|plea|petition|want|ask|call)\w*\b.{{0,80}}{_BACK}|"
                        rf"{_BACK}.{{0,80}}\b(?:demand|urge|sought|request|appeal|plea|petition)|மீண்டும்.{{0,60}}(?:கோரிக்கை|வலியுறுத்த|வேண்டும்|எப்போது)", re.I)
def is_request(text):
    return bool(REQUEST_RE.search(text or ""))

def incident_claims(con, inc):
    """What the incident's reports assert, claim by claim, and who asserted it (copies add nothing)."""
    out = {c: [] for c in CLAIMS}
    first = None
    for row in con.execute("SELECT source, author_hash, text, url, analysis, posted_at FROM incident_reports "
                           "WHERE incident_id=? AND source NOT IN ('demo', 'tomtom') AND COALESCE(is_test, 0)=0 AND COALESCE(relation, 'original') != 'copy' ORDER BY posted_at", (inc["id"],)):
        a = json.loads(row["analysis"] or "{}")
        cl = a.get("claims") or {}
        if is_request(row["text"]):                     # in the report's own words: the AI has read "resume the train" as "the train resumes"
            cl = {**cl, "issue": f"Not available, people ask for it: {row['text'].strip()[:150]}", "service_impact": None}
        who = {"source": row["source"], "author": (row["author_hash"] or "")[:6], "at": row["posted_at"], "origin": publishers.origin(dict(row)) if first is None or trust.tells(row, inc.get("sub_category")) else None}      # filed here for its place only: no second voice
        first = first or row["posted_at"] and {**who, "text": f"First reported {ist(row['posted_at'])}", "stamp": True}
        out["issue"].append({**who, "text": cl.get("issue") or a.get("summary") or (row["text"] or "")[:100]})
        out["location"].append({**who, "text": cl.get("location") or where(inc)})
        when = cl.get("time") or (f"started {a['minutes_ago']} min before posting"
                                  if a.get("minutes_ago") is not None else None)
        for name, val in (("time", when), ("cause", cl.get("cause") or a.get("cause")),
                          ("service_impact", cl.get("service_impact"))):
            if val:
                out[name].append({**who, "text": str(val)})
    if not out["time"] and first:                       # every incident has a time to check: that of its first report
        out["time"].append(first)
    return {c: v for c, v in out.items() if v}

def _claim(status="unverified", conf=0.3, note="No independent item addresses this claim.", sup=None, con_=None):
    return {"status": status, "confidence": conf, "note": note, "supporting": sup or [], "contradicting": con_ or []}

DENIES = re.compile(r"\b(?:re-?open(?:s|ed)|resum(?:es|ed)|restored|cleared|den(?:y|ies|ied)|fake|rumou?rs?|hoax|not true|no truth|false(?:ly)?)\b|வதந்தி|உண்மையில்லை|மறுப்பு|மீண்டும் (?:திறப்பு|இயக்க|தொடங்கி)|சீரானது", re.I)

def agreeing(con, inc, evidence, claims):
    """Labels of the outside items that report the same event by their facts (see same.py), from somebody who has not reported it already."""
    me, out = same.of_incident(con, inc), {}
    own = {a.get("origin") for v in claims.values() for a in v}
    for i, x in enumerate(evidence):
        who = publishers.origin(x)
        if x["source"] not in ("news", "youtube", "official") or not x.get("url") or not x.get("time") or not who or who in own or story.is_comment(x["url"]) or is_request(x["text"]) or DENIES.search(x["text"] or ""):
            continue
        sub = rule_extract(x["text"])["sub_category"]
        if not sub or trust.is_plan(x["text"]) and not inc.get("start_date"):
            continue
        spot = {k: inc.get(k) for k in ("scope", "line_id", "from_stop", "to_stop", "route_no")}
        it = same.of_report(x, {"sub_category": sub, "kind": inc.get("kind")}, inc["place"], inc["lat"], inc["lon"], inc["radius_m"], spot, parse_time(x["time"]))
        if same.compare({**me, "exact": False, "road": None}, {**it, "road": None})[0] >= same.JOIN:
            out[f"E{i + 1}"] = who
    return out

def outlet(x):
    """Who published a collected news item: its text ends with '(Sun News)' for a video or ' - DT Next' for an article."""
    if x["source"] != "news":
        return None
    video = "youtube.com/" in (x.get("url") or "")
    m = re.search(r"\(([^()]{2,40})\)[\s.]*$" if video else r" - ([^-|]{2,40}?)[\s.]*$", x["text"] or "")
    return (m[1] + " (YouTube)" if video else m[1].strip()) if m else "YouTube news" if video else None

def check_claims(con, inc, claims, reports, evidence):
    """-> {claim: {status, confidence, note, supporting: [labels], contradicting: [labels], sources: [names]}}"""
    res = {c: _claim() for c in claims}
    r_lab = {f"R{i + 1}": x for i, x in enumerate(reports)}
    e_lab = {f"E{i + 1}": x for i, x in enumerate(evidence)}
    who = lambda x: (x["source"], (x["author_hash"] or "")[:6])
    # Typed reports are left out: anyone can send several, so they never confirm each other or anything else.
    asserters = {c: {(a["source"], a["author"]) for a in v if a["source"] not in TYPED} for c, v in claims.items()}
    # One paper's site, its Google News entry and its video are one voice, and so are a video and the comments under it.
    origins = {c: {a.get("origin", (a["source"], a["author"])) for a in v if a["source"] not in TYPED} - {None} for c, v in claims.items()}
    # The other way round is fine: news published after someone typed the report confirms it. News from before it may be what they copied.
    def typed_first(c):
        typed = [a["at"] for a in claims[c] if a["source"] == "citizen" and a.get("at")]
        rest = [a["at"] for a in claims[c] if a["source"] not in TYPED and a.get("at")]
        return bool(typed and rest) and parse_time(min(typed, key=parse_time)) < parse_time(min(rest, key=parse_time))
    at = lambda x: ", " + ist(x["time"]) if x.get("time") else ""
    # rainfall can never stand behind the issue or its place, whatever the AI says
    fits = lambda c, x: c not in ("issue", "location") or x["source"] != "weather"

    # facts first (B11): the AI is asked only when they leave something open or somebody says the opposite
    agree = agreeing(con, inc, evidence, claims) if inc.get("id") else {}
    voices = origins.get("issue", set()) | {publishers.origin(e_lab[l]) for l in agree} - {None}
    denied = any(DENIES.search(x["text"] or "") and not is_request(x["text"]) for x in reports + evidence)
    settled = len(voices) >= 2 and not denied and all(a["source"] not in TYPED for v in claims.values() for a in v)
    if not settled and (any(x["source"] != "bus" for x in evidence) or len(reports) > 1):               # nothing to compare against otherwise
        claims_block = "\n".join(
            f'- {c}: "{v[0]["text"]}" (asserted by ' + ", ".join(sorted({f"{a['source']}/{a['author']}" for a in v})) + ")"
            for c, v in claims.items() if not v[0].get("stamp"))
        reports_block = "\n".join(f"R{i + 1} ({x['source']}/{(x['author_hash'] or '')[:6]}{at(x)}) {x['text'][:250]}"
                                  for i, x in enumerate(reports)) or "(none)"
        evidence_block = "\n".join(
            f"E{i + 1} ({x.get('name') or x['source']}{at(x)}{', %d m away' % x['distance_m'] if 'distance_m' in x else ''}) {x['text'][:250]}"
            for i, x in enumerate(evidence) if x["source"] != "bus") or "(none)"      # bus speeds are read by a fixed rule only
        out = llm_json(con, CLAIM_PROMPT % (tx.label(inc.get("sub_category") or inc["category"]), where(inc), ist(inc["first_seen"]), ist(inc["last_seen"]),
                                            claims_block, reports_block, evidence_block))
        inc["_no_ai"] = out is None
        for c, v in ((out or {}).get("claims") or {}).items():
            if c not in res or not isinstance(v, dict) or v.get("status") not in ("supported", "contradicted", "unverified"):
                continue
            ok = lambda labels: [l for l in (labels or []) if l in r_lab or l in e_lab and e_lab[l]["source"] != "bus"]
            sup, opp = ok(v.get("supporting")), ok(v.get("contradicting"))
            sup = [l for l in sup if (r_lab.get(l) or e_lab.get(l))["source"] not in TYPED]
            if len(asserters[c]) == 1 and not typed_first(c):      # a post never supports its own claim
                sup = [l for l in sup if not (l in r_lab and who(r_lab[l]) in asserters[c])]
            if len(origins[c]) <= 1 and not typed_first(c):
                sup = [l for l in sup if publishers.origin(r_lab.get(l) or e_lab.get(l)) not in origins[c] | {None}]
            sup = [l for l in sup if fits(c, e_lab.get(l) or r_lab.get(l))]
            opp = [l for l in opp if c not in ("issue", "service_impact") or not is_request((r_lab.get(l) or e_lab.get(l))["text"])]
            status = v["status"]
            if status == "supported" and not sup:
                status = "unverified"
            if status == "contradicted" and not opp:
                status = "unverified"
            note = str(v.get("note") or "")[:160]
            quotes = {l: str((v.get("quotes") or {}).get(l) or v.get("quote") or "") if isinstance(v.get("quotes") or {}, dict) else "" for l in sup + opp}
            if status != "unverified":                 # each cited item needs words of its own that are really in it, and outside evidence needs a link
                mine = lambda l: quotes[l] and fuzz.partial_ratio(_norm(quotes[l]), _norm((e_lab.get(l) or r_lab.get(l))["text"] or "")) >= 85 and (l in r_lab or (e_lab[l].get("url") or "") != "")
                sup, opp = [l for l in sup if mine(l)], [l for l in opp if mine(l)]
                if not (sup if status == "supported" else opp):
                    status, note = "unverified", "The judge's supporting quote was not found in the cited item."
                elif status == "supported" and c in ("issue", "service_impact") and not inc.get("start_date"):
                    held = [l for l in sup if not trust.is_plan((e_lab.get(l) or r_lab.get(l))["text"])]
                    sup, status, note = (held, status, note) if held else ([], "unverified", "Another source says only that it was planned.")
            try:
                conf = max(0.0, min(1.0, float(v.get("confidence", 0.5))))
            except (TypeError, ValueError):
                conf = 0.5
            res[c] = _claim(status, conf if status != "unverified" else 0.3, note, sup if status == "supported" else [],
                            opp if status == "contradicted" else [])
            res[c]["quotes"] = quotes if status != "unverified" else {}
            voices = [r_lab.get(l) or e_lab.get(l) for l in res[c]["contradicting"]]
            res[c]["opposed_by"] = len({publishers.origin(x) or (x["source"], x.get("author_hash") or x.get("name")) for x in voices})

    for c in ("issue", "location"):                      # outside items whose facts agree, each with its own headline as the quote
        if agree and c in res and res[c]["status"] != "contradicted":
            more = [l for l in agree if l not in res[c]["supporting"]]
            res[c] = {**(res[c] if res[c]["status"] == "supported" else _claim("supported", 0.6, f"{publishers.origin(e_lab[more[0]])[1]} reports the same problem at the same place" if more else "")),
                      "supporting": res[c]["supporting"] + more, "quotes": {**res[c].get("quotes", {}), **{l: e_lab[l]["text"][:140] for l in more}}}

    # deterministic floors for the two claims every report makes
    for c in ("issue", "location"):
        if c not in res or res[c]["status"] == "contradicted":
            continue
        n = len(origins[c])
        if n >= 2 and res[c]["status"] != "supported":
            res[c] = _claim("supported", min(0.5 + 0.1 * (n - 2), 0.75), f"{n} independent reports agree",
                            [l for l, x in r_lab.items() if x["source"] not in TYPED])
        elif n == 1 and typed_first(c) and res[c]["status"] != "supported":
            res[c] = _claim("supported", 0.5, "Another source reported it after the typed report", [l for l, x in r_lab.items() if x["source"] not in TYPED])

    # the cause and the day: when 2 or more independent publishers state the same one, no AI is needed to say that they agree
    stated = [(l, x) for l, x in r_lab.items() if x["source"] not in TYPED] + [(l, e_lab[l]) for l in (res.get("issue") or {}).get("supporting", []) if l in e_lab]
    say = lambda by: f"{len(by)} independent publishers state it: " + ", ".join(list(by)[:4]) + (" and others" if len(by) > 4 else "")
    if "cause" in res and res["cause"]["status"] != "contradicted":
        for a in claims["cause"]:
            if (hit := publishers.same_cause(a["text"], stated)):
                res["cause"] = _claim("supported", min(0.6 + 0.05 * len(hit[1]), 0.85), f"{say(hit[1])} ({hit[0]})", list(hit[1].values()))
                break
    if "time" in res and res["time"]["status"] != "contradicted" and (hit := publishers.same_day(stated, parse_time)):
        res["time"] = _claim("supported", min(0.6 + 0.05 * len(hit[1]), 0.85), f"{say(hit[1])} ({hit[0].day} {hit[0]:%B})", list(hit[1].values()))

    # the time: the closest item by someone else that supports the issue, compared with the moment of the first report
    if "time" in res and res["time"]["status"] == "unverified" and "issue" in res:
        t0 = parse_time(inc["first_seen"])
        starter = who(min(reports, key=lambda r: r.get("time") or "")) if reports else None
        other = [(l, e_lab.get(l) or r_lab.get(l)) for l in res["issue"]["supporting"]]
        other = [(abs((parse_time(x["time"]) - t0).total_seconds()), l, x) for l, x in other
                 if x.get("time") and not (l in r_lab and who(x) == starter)]
        if other:
            gap, l, x = min(other, key=lambda o: o[0])
            say = f"{x.get('name') or SOURCE_LABEL.get(x['source'], x['source'])} has it at {ist(x['time'])}, {apart(parse_time(x['time']), t0)} the first report"
            if gap <= 3600 * (12 if inc["category"] in LONG_LASTING else 3):
                res["time"] = _claim("supported", 0.7, say, [l])
            else:
                res["time"]["note"] = say + ": too far apart to confirm the time"
        else:
            res["time"]["note"] = "No other source gives a time for this problem."

    # a traffic jam is supported when buses crawled beside it at that hour (a fixed rule; busspeed.check has compared place, hour and usual speed)
    bus = [(l, x) for l, x in e_lab.items() if x["source"] == "bus"]
    if bus and "issue" in res and res["issue"]["status"] == "unverified":
        res["issue"] = _claim("supported", 0.6 if len(bus) > 1 else 0.5, bus[0][1]["text"].split(" (")[0], [l for l, _ in bus])
    elif bus and "issue" in res and res["issue"]["status"] == "supported":
        res["issue"]["supporting"] += [l for l, _ in bus]

    # a rain or water cause is supported when the weather model recorded rain here (a fixed rule, so it holds when the AI judge is unavailable)
    wx = [(l, x) for l, x in e_lab.items() if x["source"] == "weather"]
    if wx and "cause" in res and res["cause"]["status"] != "contradicted" and any(
            re.search(r"rain|water|flood|mazhai|thanni|vellam|மழை|வெள்ளம்|தண்ணீர்", a["text"], re.I) for a in claims.get("cause", [])):
        res["cause"] = _claim("supported", 0.7, f"Weather model recorded rain here in the hours before the report ({wx[0][1]['text'].split(': ')[-1][:60].split(' at this')[0]})", [l for l, _ in wx])

    for c in res:                                   # which kinds of source stand behind each claim
        labels = res[c]["supporting"] + res[c]["contradicting"]
        res[c]["sources"] = sorted({(e_lab.get(l) or r_lab.get(l))["source"] for l in labels})
    return res

def overall_status(claims):
    """Deterministic roll-up: -> (status, confidence). Statuses: agency_confirmed, corroborated, unverified,
    conflicting, rejected. One source that says otherwise makes it 'conflicting', for a person to decide; only two different ones reject it."""
    st = lambda k: claims.get(k, {}).get("status")
    issue = claims.get("issue")
    if issue and issue["status"] == "contradicted" and issue["confidence"] >= 0.7 and issue.get("opposed_by", 0) >= 2:
        return "rejected", issue["confidence"]
    opposed = [k for k, v in claims.items() if v["status"] == "contradicted"]
    if opposed:
        return "conflicting", max(claims[k]["confidence"] for k in opposed)
    if st("issue") == "supported" and st("location") == "supported":
        conf = min(claims["issue"]["confidence"], claims["location"]["confidence"])
        official = "official" in claims["issue"]["sources"] and "official" in claims["location"]["sources"]
        return ("agency_confirmed" if official else "corroborated"), conf
    return "unverified", 0.3

def verify(con, inc):
    if inc.get("review_status") in ("rejected", "merged"):
        return                                      # a human already decided; automation must not undo it
    if not con.execute("SELECT 1 FROM incident_reports WHERE incident_id=? AND source NOT IN ('demo', 'tomtom') AND COALESCE(is_test, 0)=0", (inc["id"],)).fetchone():
        con.execute("DELETE FROM claim_checks WHERE incident_id=?", (inc["id"],))       # simulated or test only: never checked, never confirmed
        con.execute("UPDATE incidents SET verification='unverified', verify_confidence=0.3, verify_reason='Simulated or test report: not checked against other sources.', "
                    "evidence='[]', completeness=0, verified_at=?, verified_n=?, updated_at=? WHERE id=?", (now_iso(), inc.get("n_reports"), now_iso(), inc["id"]))
        rescore(con, inc["id"]); log_evidence(con, inc["id"])
        return
    evidence = []
    for src in SOURCES:
        try:
            evidence += src.search(con, inc)
        except Exception as e:
            log.warning("source %s failed: %s", src.name, e)
    evidence = [e for e in evidence if "time" not in e or in_window(inc, e)]      # only what was published, or happening, at that time
    reports = [dict(r) for r in con.execute("SELECT source, author_hash, text, url, posted_at AS time FROM incident_reports WHERE incident_id=? "
                                            "AND source NOT IN ('demo', 'tomtom') AND COALESCE(is_test, 0)=0 "
                                            "AND COALESCE(relation, 'original') != 'copy' ORDER BY posted_at LIMIT 20", (inc["id"],))]
    evidence = [e for e in evidence if e.get("url")]                                       # nobody can check what has no link
    if (no := split.refused(con, inc["id"])):
        evidence = [e for e in evidence if split.key_of(e) not in no]                      # a reviewer said that it does not support this
    if any(trust.SEWAGE.search(r["text"] or "") for r in reports) and inc["category"] == "waterlogging":
        evidence = [e for e in evidence if e["source"] not in ("news", "youtube") or trust.SEWAGE.search(e["text"] or "") or not trust.RAINY.search(e["text"] or "")]      # rain on a road says nothing about sewage
    said = {publishers.origin(r) for r in reports if r["source"] not in TYPED} - {None}
    evidence = [e for e in evidence if e["source"] in ("weather", "bus", "railway") or publishers.origin({**e, "name": e.get("name")}) not in said]      # never the publisher, channel or person that reported it
    row = con.execute("SELECT data FROM incident_details WHERE incident_id=?", (inc["id"],)).fetchone()
    inc["_road"] = json.loads(row["data"] or "{}").get("road") if row else None
    evidence = [e for e in evidence if is_here(inc, e)]
    videos = {story.video_id(r["url"]) for r in reports} - {None}
    evidence = [e for e in evidence if story.video_id(e.get("url")) not in videos]           # the video itself, or another comment under it
    # a copy of the incident's own posts is not outside evidence
    evidence = [e for e in evidence if not any(similarity(e["text"], r["text"]) >= COPY_SIM for r in reports)]
    for src in SOURCES:                                  # an undated accident may be an old one, told again
        if hasattr(src, "earlier") and inc.get("sub_category") in reading.OLD - {"road_closed"} and not inc.get("recirculated") and (t := src.earlier(con, inc)):
            old = parse_time(inc["first_seen"]) - t > timedelta(days=reading.OLD_DAYS)
            con.execute("UPDATE incidents SET first_told=?, recirculated=max(COALESCE(recirculated, 0), ?) WHERE id=?", (t.isoformat(), int(old), inc["id"]))
    claims = incident_claims(con, inc)
    res = check_claims(con, inc, claims, reports, evidence) if claims else {}
    status, conf = overall_status(res) if res else ("unverified", 0.3)
    if inc.get("review_status") in ("confirmed", "resolved") and status in ("rejected", "conflicting"):
        status, conf = inc["verification"] if inc["verification"] not in ("rejected", "conflicting", "pending", None) else "unverified", inc["verify_confidence"] or 0.3      # an official's decision is final
    if status == "unverified" and inc.get("_no_ai"):
        status = "pending"                          # the AI could not be asked: that is not a verdict. verify_new() tries again
    if status == "corroborated" and not any("official" in v["sources"] for v in res.values()):
        conf = min(conf, 0.75)                      # citizen/news support alone never reaches official-level confidence

    e_lab = {f"E{i + 1}": x for i, x in enumerate(evidence)}
    r_lab = {f"R{i + 1}": x for i, x in enumerate(reports)}
    def snip(l, quote=""):
        x = e_lab.get(l) or r_lab.get(l)
        text = x["text"] or ""
        if quote and fuzz.partial_ratio(_norm(quote), _norm(text)) < 85:
            quote = ""                              # one quote is given per claim: show it only beside the item it was copied from
        return {"source": x["source"], "name": x.get("name") or outlet(x), "text": text[:140], "quote": quote,
                "url": x.get("url"), "time": x.get("time")}
    used = sorted({l for v in res.values() for l in v["supporting"] + v["contradicting"] if l in e_lab})
    done = sum(v["status"] == "supported" for v in res.values())
    completeness = done / len(res) if res else 0.0
    mark = {"supported": "✔", "contradicted": "✘", "unverified": "?"}
    reason = ", ".join(f"{CLAIM_NAMES[c]} {mark[v['status']]}" for c, v in res.items())
    reason = f"{reason} ({done} of {len(res)} claims verified)" if res else "No claims to verify."
    if status == "pending":
        reason = "Not checked yet: waiting for the AI limit."

    con.execute("DELETE FROM claim_checks WHERE incident_id=?", (inc["id"],))
    for c, v in res.items():
        claimed = "; ".join(dict.fromkeys(a["text"] for a in claims[c]))[:200]
        con.execute("INSERT INTO claim_checks VALUES(?,?,?,?,?,?,?,?,?)",
                    (inc["id"], c, claimed, v["status"], v["confidence"],
                     json.dumps([snip(l, v.get("quotes", {}).get(l, "")) for l in v["supporting"]]),
                     json.dumps([snip(l, v.get("quotes", {}).get(l, "")) for l in v["contradicting"]]),
                     v["note"], now_iso()))
    con.execute("UPDATE incidents SET verification=?, verify_confidence=?, verify_reason=?, verified_at=?, "
                "evidence=?, completeness=?, verified_n=?, updated_at=? WHERE id=?",
                (status, conf, reason, now_iso(), json.dumps([e_lab[l] for l in used][:10]), completeness,
                 inc.get("n_reports"), now_iso(), inc["id"]))
    rescore(con, inc["id"])
    log_evidence(con, inc["id"])
    log.info("incident %s %s -> %s (%s)", inc["id"], inc["place"], status, reason)

def mark_feed_only(con, inc_id):
    """Feed-only incident: a railway record shows it, nobody independent has reported it yet."""
    if con.execute("SELECT 1 FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway')", (inc_id,)).fetchone():
        return                                      # a person reported it too: verify() decides
    con.execute("UPDATE incidents SET verification='unverified', verify_confidence=0.5, "
                "verify_reason='Railway record via RailRadar: not an official confirmation, and no independent report yet.' WHERE id=?",
                (inc_id,))
    rescore(con, inc_id)
    log_evidence(con, inc_id)

# ---------------------------------------------------------------- time and impact intelligence
QUIET_MIN = ACTIVE_HOURS * 20      # 60 min for a 3 h window, 8 h for 24 h: an "ongoing" incident nobody has mentioned for this long is only "potentially resolved"

def freshness(last_seen, now=None):
    """Current / ageing / stale, from the time of the latest report (stale ones drop off at ACTIVE_HOURS)."""
    mins = ((now or datetime.now(timezone.utc)) - parse_time(last_seen)).total_seconds() / 60
    return {"label": "fresh" if mins < ACTIVE_HOURS * 10 else "ageing" if mins < ACTIVE_HOURS * 40 else "stale",
            "score": round(max(0.0, 1 - mins / (ACTIVE_HOURS * 60)), 2), "age_min": max(0, int(mins))}

CHECK_DAYS = 7                     # a closure nobody has mentioned for this long needs a person to look, it is not resolved
CLOSURE_RE = re.compile(r"\bclos(ed?|ure|ing)\b|\bshut|diver(t|sion)|road ?works?|metro (rail )?(construction )?works?|construction work|moodi|adaich|"
                        r"மூட|மாற்று ?(வழி|பாதை)|போக்குவரத்து மாற்ற", re.I)
SERVICE_DAYS = 7                   # a continuing complaint stays listed this long after its latest report
# recent, or a closure still in force, or a complaint of the last week, or a notice whose dates cover today. One whose dates have not come
# yet, or are over, is not happening now
OPEN_SQL = ("((last_seen > ? OR COALESCE(stays, 0)=1 AND status IN ('ongoing', 'needs_check') OR kind='service_issue' AND last_seen > service_since() "
            "AND status != 'resolved' OR end_date IS NOT NULL AND status != 'resolved') "
            "AND (start_date IS NULL OR start_date <= today_ist()) AND (end_date IS NULL OR end_date >= today_ist()))")

def is_open(con, inc_id):
    return bool(con.execute("SELECT 1 FROM incidents WHERE id=? AND " + OPEN_SQL, (inc_id, _since(hours=ACTIVE_HOURS))).fetchone())

def is_closure(con, inc_id):
    """Closures, diversions and road works last until someone says they ended. A jam or a stalled lorry does not."""
    cat = con.execute("SELECT category FROM incidents WHERE id=?", (inc_id,)).fetchone()
    return bool(cat) and cat[0] == "road_blocked" and any(CLOSURE_RE.search(r[0] or "") for r in con.execute(
        "SELECT text FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway')", (inc_id,)))

def cleared(con, inc_id, until=None):
    """When it was over, as the reports say, up to `until`; None while it goes on. Two different people, an agency, or for a closure one news
    publisher whose report was posted after the latest report of the closure. A comment alone is not enough. A later report that it is closed
    again starts it again."""
    stays, last_on, clear = is_closure(con, inc_id), None, []
    for r in con.execute("SELECT source, author_hash, posted_at, analysis, text, url FROM incident_reports WHERE incident_id=? AND posted_at IS NOT NULL "
                         "AND COALESCE(relation, 'original') != 'copy' ORDER BY posted_at", (inc_id,)):
        t, st = parse_time(r["posted_at"]), json.loads(r["analysis"] or "{}").get("status")
        if until and t > until:
            break
        if st == "resolved":
            clear.append((t, "typed" if r["source"] in TYPED else r["author_hash"], r["source"], story.is_comment(r["url"])))
        elif st == "ongoing" or stays and not clear and CLOSURE_RE.search(r["text"] or "") and not story.is_comment(r["url"]):
            last_on, clear = t, []
    who = set()
    for t, author, source, comment in clear:
        who.add(author)
        if len(who) >= 2 or source == "official" or stays and source == "news" and not comment:
            return t
    return None

def incident_status(con, inc_id, now=None):
    """-> (status, note): planned | ongoing | potentially_resolved | resolved | needs_check | unknown, from what the reports say, in time order.
    One 'cleared' post is only 'potentially resolved'; two authors or an agency make it 'resolved'."""
    now = now or datetime.now(timezone.utc)
    stays, marks, seen, end = is_closure(con, inc_id), [], [], None
    for row in con.execute("SELECT source, author_hash, posted_at, analysis, text FROM incident_reports "
                           "WHERE incident_id=? AND COALESCE(relation, 'original') != 'copy' ORDER BY posted_at", (inc_id,)):
        t, st = parse_time(row["posted_at"]), json.loads(row["analysis"] or "{}").get("status")
        if row["source"] not in FEEDS:
            seen.append(t)
        if stays:
            end = dates.stated_end(row["text"], t) or end                        # the latest report that gives an end date wins
        if st in ("ongoing", "resolved"):
            marks.append((t, st, "typed" if row["source"] in TYPED else row["author_hash"], row["source"]))      # typed reports count as one voice
    inc = con.execute("SELECT kind, start_date, end_date FROM incidents WHERE id=?", (inc_id,)).fetchone()
    day, service = now.astimezone(dates.IST).date(), inc["kind"] == "service_issue"
    say = lambda iso: (lambda d: f"{d.day} {d:%b %Y}")(datetime.strptime(iso, "%Y-%m-%d"))
    if inc["start_date"] and day.isoformat() < inc["start_date"]:
        return "planned", f"starts on {say(inc['start_date'])}"
    if inc["end_date"] and day.isoformat() > inc["end_date"]:
        return "resolved", f"the stated end date, {say(inc['end_date'])}, has passed"
    if not marks and not stays and not service and not inc["end_date"]:
        return "unknown", ""
    marks.sort(key=lambda m: m[0])
    first_clear = next((m[0] for m in marks if m[1] == "resolved"), None)
    came_back = first_clear is not None and any(m[1] == "ongoing" and m[0] > first_clear for m in marks)
    note = "Reports disagree: someone reported it ongoing after it was reported cleared" if came_back else ""
    last = marks[-1] if marks else None
    if last and last[1] == "resolved":
        last_on = max((m[0] for m in marks if m[1] == "ongoing"), default=None)
        clear = [m for m in marks if m[1] == "resolved" and (last_on is None or m[0] > last_on)]
        who = len({m[2] for m in clear})
        sure = who >= 2 or any(m[3] == "official" for m in clear) or stays and cleared(con, inc_id, now) is not None      # one publisher is enough for a reopening
        return ("resolved" if sure else "potentially_resolved"), note or f"{who} report(s) say it has cleared"
    if service and seen:
        gap = now - max(seen)
        return ("ongoing", note) if gap <= timedelta(days=SERVICE_DAYS) else ("potentially_resolved", f"no report for {gap.days} days")
    if inc["end_date"]:
        return "ongoing", note
    if stays:
        if end and now.astimezone(dates.IST).date() > end and max(seen).astimezone(dates.IST).date() <= end:
            return "resolved", f"the stated end date, {end.day} {end:%b %Y}, has passed"
        if now - max(seen) > timedelta(days=CHECK_DAYS):
            return "needs_check", f"no report for {(now - max(seen)).days} days, and nobody has said it reopened"
        return "ongoing", note
    quiet = (now - last[0]).total_seconds() / 60
    if quiet > QUIET_MIN and last_success(con) > last[0].timestamp():            # silence means nothing if we have not looked since
        return "potentially_resolved", f"no report for {int(quiet)} min"
    return "ongoing", note

def refresh_status(con, inc_id):
    st, note = incident_status(con, inc_id)
    old = con.execute("SELECT status, review_status FROM incidents WHERE id=?", (inc_id,)).fetchone()
    con.execute("UPDATE incidents SET stays=? WHERE id=?", (int(is_closure(con, inc_id)), inc_id))
    if old["review_status"] == "resolved":
        return                                      # a reviewer closed it: new posts do not silently reopen it
    if old["status"] != st:
        con.execute("INSERT INTO status_log VALUES(?,?,?,?,?)", (inc_id, now_iso(), old["status"], st, note))
        con.execute("UPDATE incidents SET status=?, status_note=?, resolved_at=?, updated_at=? WHERE id=?",
                    (st, note, now_iso() if st == "resolved" else None, now_iso(), inc_id))
        rescore(con, inc_id)                            # a cleared incident is less severe
    else:
        con.execute("UPDATE incidents SET status_note=? WHERE id=?", (note, inc_id))

def refresh_statuses(con):
    """Time-based transitions (an ongoing incident going quiet) need a sweep: no new post triggers them."""
    since = (datetime.now(timezone.utc) - timedelta(hours=ACTIVE_HOURS)).isoformat()
    for row in con.execute("SELECT id FROM incidents WHERE (last_seen > ? OR status IN ('ongoing', 'planned') OR (COALESCE(stays, 0)=1 OR start_date IS NOT NULL) AND status != 'resolved') "
                           "AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') AND EXISTS (SELECT 1 FROM incident_reports r "
                           "WHERE r.incident_id=incidents.id AND r.source NOT IN ('tomtom','railway'))", (since,)).fetchall():
        refresh_status(con, row["id"])

def _report_times(con, inc_id):
    return [parse_time(x["posted_at"]) for x in con.execute(
        "SELECT posted_at FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway') AND COALESCE(is_test, 0)=0 "
        "AND COALESCE(relation, 'original') != 'copy'", (inc_id,))]

def trend(con, inc_id, now=None):
    """Is the report rate rising, steady, fading or quiet? Last 30 min vs the 30 before."""
    now = now or datetime.now(timezone.utc)
    ts = _report_times(con, inc_id)
    a = sum(now - timedelta(minutes=30) <= t <= now for t in ts)
    b = sum(now - timedelta(minutes=60) <= t < now - timedelta(minutes=30) for t in ts)
    label = "quiet" if a == b == 0 else "rising" if a >= 2 and a > b else "fading" if b > a else "steady"
    return {"label": label, "last30": a, "prev30": b}

def emerging(con, now=None):
    """Places with a sudden jump in people's reports: >=3 in the last 30 min and >=2x the usual rate."""
    now = now or datetime.now(timezone.utc)
    rows = con.execute("SELECT i.place, i.scope, i.main_category, r.posted_at, r.source FROM incident_reports r JOIN incidents i ON i.id=r.incident_id "
                       "WHERE r.source NOT IN ('tomtom','railway') AND COALESCE(r.is_test, 0)=0 AND COALESCE(r.relation, 'original') != 'copy' "
                       "AND i.last_seen > ?", ((now - timedelta(hours=48)).isoformat(),)).fetchall()
    now_n, base_n, typed = collections.Counter(), collections.Counter(), set()
    rows = [{**dict(r), "place": r["place"] if r["scope"] != "network" else f"{r['place']} ({tx.MAIN_LABEL.get(r['main_category'], '')})"} for r in rows]
    for row in rows:
        t = parse_time(row["posted_at"])
        if row["source"] in TYPED and now - t <= timedelta(minutes=30):
            if row["place"] in typed:
                continue                                # several typed reports count as one, or a single person could fake a surge
            typed.add(row["place"])
        if now - t <= timedelta(minutes=30):
            now_n[row["place"]] += 1
        elif now - t <= timedelta(hours=24):
            base_n[row["place"]] += 1
    out = []
    for place, n in now_n.items():
        base = base_n[place] / 47.0                    # average reports per 30 min over the previous 23.5 h
        if n >= 3 and n >= 2 * max(base, 0.5):
            out.append({"place": place, "last30": n, "baseline_per30": round(base, 2),
                        "ratio": round(n / max(base, 0.5), 1)})
    return sorted(out, key=lambda x: -x["ratio"])

def recurrence(con, inc):
    """The same issue at the same place on different days over the last 30 days."""
    rows = con.execute("SELECT first_seen FROM incidents WHERE place=? AND category=? AND COALESCE(main_category, '')=COALESCE(?, main_category, '') AND first_seen > ?",
                       (inc["place"], inc["category"], inc["main_category"] if "main_category" in inc.keys() else None,
                        (datetime.now(timezone.utc) - timedelta(days=30)).isoformat())).fetchall()
    days = {str(x["first_seen"])[:10] for x in rows}
    return {"days": len(days), "incidents": len(rows)}

def recirculated(con, post, lat, lon, place=None):
    """Same wording as a report of an incident that already expired nearby: possibly old news coming round again."""
    now = datetime.now(timezone.utc)
    lo, hi = (now - timedelta(hours=72)).isoformat(), (now - timedelta(hours=ACTIVE_HOURS)).isoformat()
    for row in con.execute("SELECT r.text, i.lat, i.lon, i.place FROM incident_reports r JOIN incidents i ON i.id=r.incident_id "
                           "WHERE i.last_seen BETWEEN ? AND ? AND r.source NOT IN ('tomtom','railway')", (lo, hi)):
        if (haversine_m(lat, lon, row["lat"], row["lon"]) <= 1500 or lat is None and row["lat"] is None and row["place"] == place) and similarity(post["text"], row["text"]) >= COPY_SIM:
            return True
    return False

def impact_of(flags, category, claims=()):
    """How much the reported problem affects road users and services (separate from severity)."""
    factors = []
    if flags.get("road_blocked"): factors.append("road blocked")
    if flags.get("injury"): factors.append("injury reported")
    if flags.get("vehicles_stuck"): factors.append("vehicles stuck")
    main = tx.main_of(category)                     # a subcategory ID, or an old category name
    if main in ("mtc_bus", "metro", "suburban"):
        factors.append({"mtc_bus": "bus", "metro": "metro", "suburban": "train"}[main] + " service affected")
    for c in claims:
        if c.get("claim") == "service_impact" and c.get("claimed"):
            factors.append("service impact reported")
            break
    score = 2 * ("road blocked" in factors) + 2 * ("injury reported" in factors) + len(
        [f for f in factors if f not in ("road blocked", "injury reported")])
    return {"level": "high" if score >= 4 else "moderate" if score >= 2 else "low", "factors": factors}

# ---------------------------------------------------------------- spatial and historical intelligence
# Everything here counts REPORTS and incidents, not traffic: a rise in posts is not a measured rise in congestion.
PEOPLE = ("AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=incidents.id "
          "AND r.source NOT IN ('tomtom','railway') AND COALESCE(r.is_test, 0)=0)")                   # incidents at least one person reported

def _since(days=0, hours=0):
    return (datetime.now(timezone.utc) - timedelta(days=days, hours=hours)).isoformat()

def _until(on):
    """The last moment of a date's report, or now. Statistics for a past date look back from there."""
    now = datetime.now(timezone.utc)
    return min(now, day_begins(datetime.strptime(on, "%Y-%m-%d").date() + timedelta(days=1)) - timedelta(seconds=1)) if on else now

def _only(subs):
    """SQL that keeps the chosen subcategories. The IDs are checked against the list, so they are safe to put in the query."""
    good = [s for s in subs or () if s in tx.SUBS]
    return "" if subs is None else " AND sub_category IN (%s)" % ",".join(f"'{s}'" for s in good)

def locality_stats(con, days=30, include_feed=False, subs=None, on=None):
    """Per-locality comparison; 'hotspot' = repeatedly affected (3+ incidents, or seen on 2+ different days)."""
    import details
    rows = con.execute("SELECT place, category, sub_category, first_seen, lat, lon, n_reports, n_independent, COALESCE(peak_severity, severity) AS severity, verification "
                       "FROM incidents WHERE lat IS NOT NULL AND first_seen > ? AND first_seen <= ? AND verification != 'rejected' AND COALESCE(review_status, 'pending') != 'merged' "
                       + ("" if include_feed else PEOPLE) + _only(subs) + details.not_unplaced(con), ((_until(on) - timedelta(days=days)).isoformat(), _until(on).isoformat())).fetchall()
    by = collections.defaultdict(list)
    for r in rows:
        by[r["place"]].append(r)
    out = []
    for place, rs in by.items():
        seen = {str(r["first_seen"])[:10] for r in rs}
        ev = sum(r["n_independent"] or 0 for r in rs)
        good = sum(r["verification"] in ("corroborated", "agency_confirmed") for r in rs)
        out.append({"place": place, "incidents": len(rs), "days_seen": len(seen),
                    "reports": sum(r["n_reports"] or 0 for r in rs), "independent": ev,
                    "verified_share": round(good / len(rs), 2),
                    "top_category": collections.Counter(r["category"] for r in rs).most_common(1)[0][0],
                    "top_sub": collections.Counter(r["sub_category"] or r["category"] for r in rs).most_common(1)[0][0],
                    "avg_severity": round(sum(r["severity"] or 0 for r in rs) / len(rs)),
                    "lat": round(sum(r["lat"] for r in rs) / len(rs), 5),
                    "lon": round(sum(r["lon"] for r in rs) / len(rs), 5),
                    "score": round(len(rs) + 0.5 * len(seen) + 0.1 * ev, 1),
                    "hotspot": len(rs) >= 3 or len(seen) >= 2})
    return sorted(out, key=lambda x: -x["score"])

def ward_stats(con, days=30, subs=None, on=None):
    """Incidents per ward or local body: only those whose own spot is known, because the pin of an area can lie in the wrong ward."""
    import details, roads
    rows = con.execute("SELECT * FROM incidents WHERE lat IS NOT NULL AND first_seen > ? AND first_seen <= ? AND verification != 'rejected' AND COALESCE(review_status, 'pending') != 'merged' "
                       + PEOPLE + _only(subs) + details.not_unplaced(con), ((_until(on) - timedelta(days=days)).isoformat(), _until(on).isoformat())).fetchall()
    by, unknown = collections.Counter(), 0
    for r in rows:
        w = roads.for_incident(con, dict(r))
        if w and w["known"]:
            by[f"Ward {w['ward']}, {w['body']}" if w["ward"] and w["body"] else w["body"] or "Local body not known"] += 1
        else:
            unknown += 1
    return {"wards": [{"ward": k, "incidents": n} for k, n in by.most_common()], "without_ward": unknown}

def clusters(con, hours=6, radius_m=1500, include_feed=False, subs=None, on=None):
    """Group nearby open incidents. A cluster is an area with several problems, NOT one event."""
    import details
    rows = con.execute("SELECT id, place, category, sub_category, lat, lon, n_reports, severity FROM incidents "
                       "WHERE lat IS NOT NULL AND " + (days_on(on) + " AND ?=?" if on else OPEN_SQL) + " AND verification != 'rejected' AND COALESCE(review_status, 'pending') != 'merged' AND (status != 'resolved' OR ?) "      # one that reopened today is on the map today and gone tomorrow
                       + ("" if include_feed else PEOPLE) + _only(subs) + details.not_unplaced(con) + " ORDER BY severity DESC", (1, 1, True) if on else (_since(hours=hours), 0)).fetchall()
    groups = []
    for r in rows:
        for g in groups:
            if haversine_m(g["lat"], g["lon"], r["lat"], r["lon"]) <= radius_m:
                g["items"].append(r)
                n = len(g["items"])
                g["lat"] += (r["lat"] - g["lat"]) / n            # running centroid
                g["lon"] += (r["lon"] - g["lon"]) / n
                break
        else:
            groups.append({"lat": r["lat"], "lon": r["lon"], "items": [r]})
    return sorted(({"lat": round(g["lat"], 5), "lon": round(g["lon"], 5), "incidents": len(g["items"]),
                    "reports": sum(i["n_reports"] or 0 for i in g["items"]),
                    "places": sorted({i["place"] for i in g["items"]}),
                    "categories": dict(collections.Counter(i["category"] for i in g["items"])),
                    "subs": dict(collections.Counter(i["sub_category"] or i["category"] for i in g["items"])),
                    "max_severity": max(i["severity"] or 0 for i in g["items"]), "radius_m": radius_m}
                   for g in groups), key=lambda x: -x["incidents"])

def heat_points(con, days=7, category=None, include_feed=False, on=None, by="severity"):
    """[lat, lon, weight 0.1-1]: the weight is the severity, or the number of reports (full weight at 10)."""
    import details
    span = in_lists(on, days) if on else "first_seen > ? AND first_seen <= ?"
    q, args = ("SELECT lat, lon, n_reports, COALESCE(peak_severity, severity) AS severity FROM incidents WHERE lat IS NOT NULL AND " + span + " AND verification != 'rejected' AND COALESCE(review_status, 'pending') != 'merged'",
               [] if on else [(_until(on) - timedelta(days=days)).isoformat(), _until(on).isoformat()])
    if category:
        q += " AND category=?"
        args.append(category)
    q += "" if include_feed else " " + PEOPLE
    q += details.not_unplaced(con)
    return [[r["lat"], r["lon"], round(max(0.1, min(1.0, (r["n_reports"] or 0) / 10 if by == "reports" else (r["severity"] or 0) / 100)), 2)]
            for r in con.execute(q, args)]

def trends_over_time(con, days=14, include_feed=False, subs=None, on=None):
    """Incidents and reports per day, plus per-category change between the two halves of the window."""
    last = datetime.strptime(on, "%Y-%m-%d").date() if on else report_today()
    labels = [(last - timedelta(days=d)).isoformat() for d in range(days - 1, -1, -1)]
    since = day_begins(last - timedelta(days=days - 1)).isoformat()
    per = {d: {"incidents": 0, "reports": 0} for d in labels}
    half = max(1, days // 2)
    cut = labels[-half]          # dates >= cut are the recent half
    recent, prev = collections.Counter(), collections.Counter()
    recent_sub, prev_sub = collections.Counter(), collections.Counter()
    for r in con.execute("SELECT category, sub_category, first_seen FROM incidents WHERE first_seen >= ? AND verification != 'rejected' AND COALESCE(review_status, 'pending') != 'merged' "
                         + ("" if include_feed else PEOPLE) + _only(subs), (since,)):
        d = report_day(r["first_seen"]).isoformat()
        if d not in per:
            continue
        per[d]["incidents"] += 1
        (recent if d >= cut else prev)[r["category"]] += 1
        (recent_sub if d >= cut else prev_sub)[r["sub_category"] or r["category"]] += 1
    for r in con.execute("SELECT r.posted_at FROM incident_reports r JOIN incidents i ON i.id=r.incident_id "
                         "WHERE r.source NOT IN ('tomtom','railway') AND COALESCE(r.is_test, 0)=0 AND COALESCE(r.relation, 'original') != 'copy' AND r.posted_at IS NOT NULL" + _only(subs)):
        d = report_day(r["posted_at"]).isoformat()
        if d in per:
            per[d]["reports"] += 1
    change = [{"category": c, "recent": recent[c], "previous": prev[c],
               "change_pct": round(100 * (recent[c] - prev[c]) / prev[c]) if prev[c] else None}
              for c in sorted(set(recent) | set(prev))]
    known = {r["date"] for r in con.execute("SELECT date FROM day_records WHERE sources != '{}'")}      # a date nobody read has no count, not a zero
    return {"days": [{"date": d, **per[d], "recorded": d in known or per[d]["reports"] > 0} for d in labels], "category_change": change,
            "sub_change": [{"category": c, "recent": recent_sub[c], "previous": prev_sub[c]} for c in sorted(set(recent_sub) | set(prev_sub))], "recent_window_days": half,
            "note": "Counts of reports and incidents, not measured traffic. A date runs from 6 AM to 6 AM, Chennai time; coverage depends on the sources collected."}

def in_lists(on, n):
    """SQL for the incidents in the day lists of the `n` dates up to `on` (which has been checked to be a date)."""
    last = datetime.strptime(on, "%Y-%m-%d").date()
    return f"id IN (SELECT incident_id FROM incident_days WHERE date > '{last - timedelta(days=n)}' AND date <= '{last}')"

def days_on(on):
    import days
    return days.ON(on)

IMPACT_W = {"low": 0.2, "moderate": 0.6, "high": 1.0}

def rank_score(inc, impact_level, fresh_score):
    """Evidence-based priority 0-100: severity, freshness, verification confidence and impact; cleared incidents sink."""
    if inc.get("priority_set"):                     # an official chose the level: neither time nor trust moves it, only the end of the problem
        return round((inc.get("severity") or 0) * (0.3 if inc.get("status") == "resolved" else 1))
    conf = (inc.get("verify_confidence") or 0.3) if inc.get("verification") in ("corroborated", "agency_confirmed") else 0.3
    s = (0.35 * (inc.get("severity") or 0) / 100 + 0.25 * fresh_score + 0.25 * conf
         + 0.15 * IMPACT_W.get(impact_level, 0.2))
    if inc.get("review_status") == "confirmed":
        s += 0.10                                   # an authority reviewer vouched for it
    s *= 0.3 if inc.get("status") == "resolved" else 0.7 if inc.get("status") == "potentially_resolved" else 1.0
    return round(100 * s)

# ---------------------------------------------------------------- fusion + severity
def band(score):
    return "Critical" if score >= 75 else "High" if score >= 55 else "Medium" if score >= 30 else "Low"

def base_severity(x):
    """Starting severity of a subcategory ID or an old category name."""
    s = tx.SUBS.get(x) or tx.SUBS.get(tx.FROM_OLD.get(x))
    return s["severity"] if s else 15 if x == "overcrowding" else 10

def authority_of(sub, lat=None, lon=None):
    """Who a problem is routed to. The city's corporation and traffic police stop at the city's edge; who takes over in each town beyond it
    is not settled yet, so it says only "Local authority"."""
    who = tx.SUBS[sub]["authority"] if sub in tx.SUBS else None
    return "Local authority" if who in ("GCC", "GCTP") and lat is not None and not cma.in_city(lat, lon) else who

def settle_area(con):
    """Once the map covers the whole metropolitan area: correct what the old city-only map got wrong. Safe to run again.
    1. The place search used to answer only inside the city, so a crash at Sriperumbudur was pinned near Porur. Positions that came from a
       place name, not from a report's own coordinates, move to that place. 2. Problems outside the city are not the city's to solve."""
    n = 0
    for inc in con.execute("SELECT id, place, lat, lon, radius_m, sub_category, authority FROM incidents i WHERE lat IS NOT NULL").fetchall():
        lat, lon, radius = inc["lat"], inc["lon"], inc["radius_m"]
        g = next((g for g in GAZ.places if g["name"] == inc["place"]), None)
        if g and haversine_m(lat, lon, g["lat"], g["lon"]) > 10000 and not con.execute(
                "SELECT 1 FROM incident_reports r LEFT JOIN raw_posts p ON p.source=r.source AND p.source_id=r.source_id "
                "WHERE r.incident_id=? AND (r.source IN ('tomtom', 'railway') OR p.lat IS NOT NULL)", (inc["id"],)).fetchone():
            lat, lon, radius = g["lat"], g["lon"], g["radius_m"]
        who = authority_of(inc["sub_category"], lat, lon) or inc["authority"]
        if (lat, lon) != (inc["lat"], inc["lon"]) or who != inc["authority"] and "Local authority" in (who, inc["authority"]):
            con.execute("UPDATE incidents SET lat=?, lon=?, radius_m=?, authority=? WHERE id=?", (lat, lon, radius, who, inc["id"])); n += 1
    action.hold_all(con)                                # an official's place or agency stands
    con.commit()
    return n

def rescore(con, inc_id):
    """Severity from damage and frequency (severity.py). How sure we are never changes it. Every automatic update ends here, so this is also where
    an official's values are put back; a priority an official set stands above the worked-out one."""
    import severity
    action.hold(con, inc_id)
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    w = severity.work_out(con, inc)
    score, peak = w["now"], max(inc["peak_severity"] or 0, w["score"])     # the peak: how bad it got, kept for history
    if (own := action.level(con, inc_id)):
        lo, hi = severity.RANGE[own]
        score = peak = min(hi, max(lo, w["score"]))
    con.execute("UPDATE incidents SET severity=?, severity_band=?, peak_severity=?, updated_at=? WHERE id=?",
                (score, band(score), peak, now_iso(), inc_id))

def recount(con, inc_id):
    """Reports, sources and independent sources of an incident. A source is a publisher or a person, not a post: a paper's feed, its Google News
    entry and its video count once, and an aggregator counts as nobody. Test reports are left out unless there is nothing else, and typed reports
    never add an independent one, so nobody can raise the severity by sending more of them."""
    rows = con.execute("SELECT source, author_hash, text, url, relation, COALESCE(is_test, 0) AS is_test FROM incident_reports WHERE incident_id=?", (inc_id,)).fetchall()
    rows = [r for r in rows if r["source"] != "tomtom"] or rows       # an old copy of the database may still hold some
    rows = [r for r in rows if not r["is_test"]] or rows
    voices = {publishers.origin(dict(r)) for r in rows} - {None}
    free = len({publishers.origin(dict(r)) for r in rows if r["relation"] == "original" and r["source"] not in TYPED} - {None})
    con.execute("UPDATE incidents SET n_reports=?, n_sources=?, n_independent=? WHERE id=?",
                (len(rows), max(len(voices), min(1, len(rows))), max(free, min(1, len(rows))), inc_id))

def _day(iso):
    return parse_time(iso).astimezone(IST).date().isoformat()

def _same_days(inc, ext, t):
    """Do an incident and a report cover a common day? Stated dates count first, else the days of the reports. A complaint has no last day:
    a week of silence ends it."""
    day = _day(t.isoformat())
    if ext.get("kind") == "service_issue":
        return abs((t - parse_time(inc["last_seen"])).total_seconds()) <= SERVICE_DAYS * 86400
    a, b = ext.get("start_date") or min(day, ext.get("end_date") or day), ext.get("end_date") or max(day, ext.get("start_date") or day)
    c, d = inc["start_date"] or min(_day(inc["first_seen"]), inc["end_date"] or "9"), inc["end_date"] or max(_day(inc["last_seen"]), inc["start_date"] or "")
    return a <= d and c <= b

def _texts(con, inc_id):
    """What was reported about an incident. Comments under a video are left out: they talk about anything."""
    return [r["text"] for r in con.execute("SELECT text, url FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway')", (inc_id,))
            if r["text"] and not story.is_comment(r["url"])]

def _same_video(con, post, ext, main, t, lat, lon, radius):
    """The incident a video, or a comment under it, belongs to: the one that holds the video or other comments under it. A comment that names
    a place itself is a report of its own."""
    vid = story.video_id(post.get("url"))
    if not vid or main != "general" or story.is_comment(post["url"]) and GAZ.match(story.own_words(post["text"]), fuzzy=False):
        return None
    for inc in con.execute("SELECT i.*, 0 AS feed_only, 0 AS simulated, 1 AS recent, max(r.url NOT LIKE '%&lc=%') AS has_video FROM incidents i "
                           "JOIN incident_reports r ON r.incident_id=i.id WHERE instr(r.url, ?) > 0 AND i.main_category='general' AND i.last_seen > ? "
                           "AND COALESCE(i.review_status, 'pending') NOT IN ('rejected', 'merged') GROUP BY i.id ORDER BY has_video DESC, i.n_reports DESC, i.id",
                           ("watch?v=" + vid, (t - timedelta(hours=HISTORY_HOURS)).isoformat())).fetchall():
        if haversine_m(lat, lon, inc["lat"], inc["lon"]) <= max(MIN_RADIUS_M, radius, inc["radius_m"]):
            return inc, (0,)
    return None

def fuse(con, post, ext, place, lat, lon, radius, spot=None):
    """`spot` (from transit.locate) says which line, route or network a bus or train problem is on. General problems merge by distance;
    bus, metro and train problems by line, route, network or stop, and day."""
    spot = {k: (spot or {}).get(k) for k in ("scope", "line_id", "route_no", "from_stop", "to_stop", "train_no")}
    spot["scope"] = spot["scope"] or "point"
    mine_key = [(post["source"], post["source_id"])]
    if split.set_aside(con, post["source"], post["source_id"]):
        return None, False                              # a reviewer said it is no mobility problem
    parted = split.any_apart(con)
    t = parse_time(post["posted_at"]) - timedelta(minutes=ext.get("minutes_ago") or 0)
    if datetime.now(timezone.utc) - t > timedelta(hours=HISTORY_HOURS) and not ext.get("_any_age"):
        return None, False                              # old report: stored, never an incident
    if "sub_category" not in ext:                       # a caller that knows only the old names
        ext = {**ext, "sub_category": tx.FROM_OLD.get(ext["category"])}
    cat, sub, main, far = ext["category"], ext["sub_category"], tx.main_of(ext["sub_category"]), ext.get("long_distance") or 0
    kind = ext.get("kind") or tr.kind_of(sub, post["text"] or "")
    ext = {**ext, "kind": kind}
    transit = tx.is_transit(main)
    mine = tr.key({**spot, "sub_category": sub, "place": place})
    window = timedelta(days=SERVICE_DAYS + 1) if transit else timedelta(hours=ACTIVE_HOURS) if cat in LONG_LASTING else timedelta(minutes=MERGE_WINDOW_MIN)
    person = post["source"] not in FEEDS
    best, maybe = _same_video(con, post, ext, main, t, lat, lon, radius), []
    if best and parted and split.apart(con, mine_key, best[0]["id"]):
        best = None                                     # a reviewer took this report out of that incident
    me = same.of_report(post, ext, place, lat, lon, radius, spot, t)
    follows = bool(best)                                 # a comment under a video is about what the video shows
    crash = cat == "accident" and main == "general"
    near = window
    if crash:
        window = timedelta(hours=story.WINDOW_H)         # beyond the first hour only for a story that matches, see story.py
    # both ends of the window matter: a catch-up reads old posts late, and yesterday's accident is not part of today's jam
    for inc in () if follows else con.execute("SELECT *, NOT EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=incidents.id "
                           "AND r.source NOT IN ('tomtom','railway')) AS feed_only, "
                           "EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=incidents.id AND r.source='demo') AS simulated, "
                           "last_seen > ? AS recent FROM incidents "
                           "WHERE (last_seen > ? OR COALESCE(stays, 0)=1 AND status IN ('ongoing', 'needs_check') OR end_date IS NOT NULL) AND first_seen < ? "
                           "AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged')",
                           ((t - window).isoformat(), (t - window).isoformat(), (t + window).isoformat())):
        if parted and split.apart(con, mine_key, inc["id"]):
            continue
        inc_sub = inc["sub_category"] or (None if inc["category_note"] else tx.FROM_OLD.get(inc["category"]))
        if tx.main_of(inc_sub) != main:
            continue                                    # another main category: only same.find below may join them
        if (same.family(inc_sub) != same.family(sub) if inc_sub and sub else inc["category"] != cat) if not transit else (inc_sub, inc["long_distance"] or 0) != (sub, far):
            continue
        if not inc["recent"] and cat != "road_blocked":
            continue                                    # an old closure takes in news of the closure, not today's jam beside it
        if bool(inc["simulated"]) != (post["source"] == "demo"):
            continue                                    # simulated and real reports never share an incident
        if transit:
            if tr.key(dict(inc)) == mine and (inc["kind"] or "incident") == kind and _same_days(inc, ext, t):
                rank = (abs((t - parse_time(inc["last_seen"])).total_seconds()),)
                if best is None or rank < best[1]:
                    best = (inc, rank)
            continue
        d = haversine_m(lat, lon, inc["lat"], inc["lon"])
        if d <= 45000 and same.clash(me, same.of_incident(con, inc)):
            continue                                    # another train, other vehicles, another number of deaths: clearly a different event
        if crash and not (inc["last_seen"] > (t - near).isoformat() and inc["first_seen"] < (t + near).isoformat() and d <= max(MIN_RADIUS_M, radius, inc["radius_m"])):
            if inc["category"] == "accident" and best is None and not inc["feed_only"] and not story.is_comment(post["url"]) and story.near(
                    story.best(post["text"] or "", _texts(con, inc["id"])), d, place, inc["place"], max(MIN_RADIUS_M, radius, inc["radius_m"])):
                best = (inc, (9, 9, float("inf")) if person else (float("inf"),))      # anything found at the same place and hour is better
            continue
        # a person's report goes to the incident about the same problem first, then to one people reported, then to the nearest
        rank = (inc["category"] != cat, inc["feed_only"], d) if person else (d,)
        if d <= max(MIN_RADIUS_M, radius, inc["radius_m"]) and (best is None or rank < best[1]):
            best = (inc, rank)
    if not best and person and post["source"] not in TYPED and not far and not story.is_comment(post["url"]):
        joined, maybe = same.find(con, me)              # the facts agree although the hour, the name of the place or the main category differs
        best = joined and (joined, (0,))
    if not best and ext.get("status") == "resolved":
        return None, False                              # "cleared" with nothing active to clear: nothing to show
    # only an item our own collector read from an agency's site is official: not a feed, not the AI's opinion, not the sender's word
    ev = {**(ext.get("evidence") or {}), "official_source": post["source"] == "official"}
    if best:
        inc = best[0]
        flags = json.loads(inc["flags"] or "{}")
        before = dict(flags)
        for k, v in ev.items():
            flags[k] = flags.get(k) or bool(v)
        # a crash is over long before the news of it is, and a comment is written whenever somebody watches the video
        until = inc["last_seen"] if follows and story.is_comment(post["url"]) or crash and t - parse_time(inc["first_seen"]) > near else t.isoformat()
        con.execute("UPDATE incidents SET first_seen=min(first_seen, ?), last_seen=max(last_seen, ?), flags=?, updated_at=? WHERE id=?",
                    (inc["first_seen"] if follows and story.is_comment(post["url"]) else t.isoformat(), until, json.dumps(flags), now_iso(), inc["id"]))
        if crash and inc["place"] in story.DISTRICTS and place not in story.DISTRICTS and haversine_m(lat, lon, inc["lat"], inc["lon"]) > inc["radius_m"]:
            con.execute("UPDATE incidents SET place=?, lat=?, lon=?, radius_m=?, authority=? WHERE id=?", (place, lat, lon, radius, authority_of(sub, lat, lon), inc["id"]))
        if spot["line_id"] and not inc["line_id"] and transit and tx.is_transit(tx.main_of(inc["sub_category"])) and not re.search(r"_(station|ticket|parking|derailment)$", inc["sub_category"] or ""):
            # first told by a station's name, now by its line: the line is what is affected
            con.execute("UPDATE incidents SET place=?, lat=?, lon=?, radius_m=?, scope=?, line_id=?, from_stop=?, to_stop=? WHERE id=?",
                        (place, lat, lon, radius or 0, spot["scope"], spot["line_id"], spot["from_stop"], spot["to_stop"], inc["id"]))
        # a second notice may add dates: the incident covers all the days its reports name
        first, last = (f(x for x in (inc[k], ext.get(k)) if x) if inc[k] or ext.get(k) else None for k, f in (("start_date", min), ("end_date", max)))
        con.execute("UPDATE incidents SET start_date=?, end_date=? WHERE id=?", (first, last, inc["id"]))
        if person and inc["feed_only"] and inc["n_reports"] and base_severity(sub) >= base_severity(inc_sub):
            # the first person to report it says what it is: "Adyar flyover closed" must not stay filed as "[jam] stationary traffic"
            con.execute("UPDATE incidents SET category=?, sub_category=?, summary=?, place=?, lat=?, lon=?, radius_m=?, authority=? WHERE id=?",
                        (cat, sub, ext.get("summary") or post["text"][:80], place, lat, lon, radius, authority_of(sub, lat, lon), inc["id"]))
        added = [k for k in ("road_blocked", "injury") if flags.get(k) and not before.get(k)]
        if added:                                       # a worse detail appeared after the first report
            con.execute("UPDATE incidents SET escalation=?, escalated_at=? WHERE id=?",
                        ("newly reported: " + ", ".join(a.replace("_", " ") for a in added), now_iso(), inc["id"]))
        inc_id, created = inc["id"], False
        joined_crash = crash and main != tx.main_of(inc["sub_category"]) or sub == "bus_accident" and inc["sub_category"] == "accident"
    else:
        cur = con.execute(
            "INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, authority, "
            "flags, summary, updated_at, main_category, sub_category, category_note, long_distance, kind, scope, line_id, route_no, from_stop, to_stop, "
            "train_no, start_date, end_date, tags) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cat, place, lat, lon, radius or 0, t.isoformat(), t.isoformat(), authority_of(sub, lat, lon),
             json.dumps({k: bool(v) for k, v in ev.items()}), ext.get("summary") or post["text"][:80], now_iso(),
             main, sub, ext.get("category_note"), far, kind, *(spot[k] for k in ("scope", "line_id", "route_no", "from_stop", "to_stop", "train_no")),
             ext.get("start_date"), ext.get("end_date"), ext.get("tags")))
        inc_id, created = cur.lastrowid, True
        if recirculated(con, post, lat, lon, place):
            con.execute("UPDATE incidents SET recirculated=1 WHERE id=?", (inc_id,))
    relation, sim = classify_report(con, inc_id, post)
    analysis = {k: ext.get(k) for k in ("language", "relevance", "sentiment", "status", "direction", "cause",
                                         "location_confidence", "claims", "evidence_spans", "summary", "minutes_ago")}
    analysis.update({k: ext[k] for k in ("certainty", "event_date", "event_date_basis", "event_en", "operator", "stop", "station", "train_no", "old_news") if ext.get(k)})
    analysis.update(sub_category=sub, evidence={k: bool(v) for k, v in ev.items()}, start_date=ext.get("start_date"), end_date=ext.get("end_date"))      # to work the incident out again when a report is taken out
    con.execute("INSERT OR IGNORE INTO incident_reports(incident_id, source, source_id, text, url, author_hash, "
                "posted_at, image_url, analysis, relation, similarity, is_test) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (inc_id, post["source"], post["source_id"], post["text"][:1000], post["url"],
                 post["author_hash"], post["posted_at"], post.get("image_url"), json.dumps(analysis),
                 relation, round(sim, 1), post.get("is_test") or 0))
    con.execute("UPDATE incidents SET direction=COALESCE(direction, ?), cause=COALESCE(cause, ?), "
                "language=COALESCE(language, ?) WHERE id=?",
                (ext.get("direction"), ext.get("cause"), ext.get("language"), inc_id))
    if not created and joined_crash:
        same.crash_kind(con, inc_id)
    recount(con, inc_id)
    refresh_status(con, inc_id)
    rescore(con, inc_id)
    log_evidence(con, inc_id)
    link_related(con, inc_id)
    if created:
        same.note(con, inc_id, maybe)
    return inc_id, created

def link_related(con, inc_id):
    """Link this incident with those of another kind that it probably caused, or was caused by: a kind of problem that often leads
    to the other, at the same place, at the same time. It is an inference from place and time, and is shown as one."""
    con.execute("DELETE FROM related WHERE cause_id=? OR effect_id=?", (inc_id, inc_id))
    a = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if not a["sub_category"] or a["review_status"] in ("rejected", "merged"):
        return
    for b in con.execute("SELECT * FROM incidents WHERE id != ? AND sub_category IS NOT NULL AND sub_category != ? AND verification != 'rejected' "
                         "AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') " + PEOPLE, (inc_id, a["sub_category"])).fetchall():
        for cause, effect in ((a, b), (b, a)):
            if effect["sub_category"] not in CAUSES.get(cause["sub_category"], ()):
                continue
            slack = timedelta(hours=ACTIVE_HOURS if cause["category"] in LONG_LASTING else 3)
            if haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]) <= max(MIN_RADIUS_M, a["radius_m"], b["radius_m"]) and \
                    parse_time(cause["first_seen"]) - timedelta(hours=1) <= parse_time(effect["last_seen"]) and \
                    (parse_time(effect["first_seen"]) <= parse_time(cause["last_seen"]) + slack or cause["stays"] and cause["status"] == "ongoing"):      # a closure causes jams until it opens
                con.execute("INSERT OR IGNORE INTO related VALUES(?,?,?)", (cause["id"], effect["id"], now_iso()))

def reclassify(con):
    """Give incidents stored before the subcategories existed their main and subcategory, from their report text by rules only (no AI).
    Where the rules disagree with the stored category, or see nothing, the closest subcategory is kept and a person is asked to check.
    A category a reviewer set is never changed. Touches only incidents that have no main category and no note, so it can run again."""
    done = []
    fixed = {r["incident_id"] for r in con.execute("SELECT incident_id, details FROM review_actions WHERE action='correct'")
             if "category" in json.loads(r["details"] or "{}")}
    for inc in con.execute("SELECT * FROM incidents WHERE main_category IS NULL AND category_note IS NULL").fetchall():
        old, note = inc["category"], None
        reports = con.execute("SELECT source, text FROM incident_reports WHERE incident_id=? AND source != 'tomtom' "
                              "ORDER BY COALESCE(is_test, 0), posted_at", (inc["id"],)).fetchall()
        votes = [s for s in (tx.settle(s, r["text"])[0] for r in reports for s in [tx.classify(r["text"])[0]] if s) if s]
        same = collections.Counter(s for s in votes if tx.SUBS[s]["old"] == old)
        sub = tx.FROM_OLD.get(old)
        moves = {"suburban_derailment", "bus_accident"}              # the fixed rules file these differently from before
        if inc["id"] in fixed:
            pass                                        # the reviewer's category stands
        elif reports and all(r["source"] == "railway" for r in reports):
            sub = collections.Counter(railway_sub(r["text"]) for r in reports).most_common(1)[0][0]
        elif same:
            sub = same.most_common(1)[0][0]
        elif votes and votes[0] in moves:
            sub = votes[0]
        elif reports:
            note = tx.UNDECIDED if not sub else ("The rules read this as " + tx.label(votes[0]) if votes else "The rules could not tell the kind of problem from the text") + "; kept as " + tx.label(sub)
        elif not sub:
            note = tx.UNDECIDED
        main = tx.main_of(sub)
        far = int(main == "suburban" and bool(reports) and sum(tx.long_distance(r["text"]) for r in reports) * 2 > len(reports))
        reviewed = inc["review_status"] in ("confirmed", "rejected", "resolved", "merged")
        con.execute("UPDATE incidents SET main_category=?, sub_category=?, category=?, authority=?, category_note=?, long_distance=? WHERE id=?",
                    (main, sub, tx.SUBS[sub]["old"] if sub else old, authority_of(sub, inc["lat"], inc["lon"]), None if reviewed else note, far, inc["id"]))
        done.append(inc["id"])
        if any(r["source"] not in FEEDS for r in reports):
            rescore(con, inc["id"])
    for i in done:
        link_related(con, i)
    con.commit()
    return done

def railway_sub(text):
    """A railway record says what happened in fixed words, so no AI is needed."""
    return "suburban_cancelled" if re.search(r"cancel|divert", text, re.I) else "suburban_delay"

RAIL_RE = re.compile(r"Train (\d+) .*\(([^()]*?) to ([^()]*?)\):")          # the last brackets: a train's name may have its own

def fuse_railway(con, p, any_age=False):
    """One incident per train and date, with the train's number and route as its name and no pin: the record gives no position."""
    text = p["text"] or ""
    m = RAIL_RE.search(text)
    d = re.match(r"exc:\d+:(\d{4}-\d{2}-\d{2})", p["source_id"] or "")
    num, src, dst = (m[1], m[2].strip(), m[3].strip()) if m else (None, None, None)
    ext = {"category": "train_disruption", "sub_category": railway_sub(text), "long_distance": int(tx.long_distance(text)), "kind": "incident",
           "summary": re.sub(r"^\[.*?\] *", "", text)[:120], "evidence": {}, "start_date": d and d[1], "end_date": d and d[1], "_any_age": any_age}
    name, spot = f"Train {num}, {src} to {dst}" if m else tr.NETWORK, {"scope": "line" if m else "network", "train_no": num, "from_stop": src, "to_stop": dst}
    if d and d[1] > _day(p["posted_at"]) and not any_age:      # a cancellation of a coming day is a plan until that day's record lists it again
        day = datetime.strptime(d[1], "%Y-%m-%d").date()
        planned.save(con, p, ext, {"what": "plan", "start": day, "end": day, "why": None}, {**spot, "place": name, "lat": None, "lon": None, "radius_m": 0})
        return -1
    inc_id, _ = fuse(con, p, ext, name, None, None, 0, spot)
    if inc_id:
        mark_feed_only(con, inc_id)
    return inc_id

def upgrade_transit(con):
    """Incidents stored before kind, scope and line existed: fill them in from their report text by rules only (no AI), keep their pins, and
    give every train in a railway record its own incident. Touches only what is not done yet, so it can run again."""
    done = 0
    for inc in con.execute("SELECT * FROM incidents WHERE scope IS NULL").fetchall():
        done += 1
        reports = con.execute("SELECT * FROM incident_reports WHERE incident_id=? AND source != 'tomtom' ORDER BY posted_at", (inc["id"],)).fetchall()
        text = " ".join(r["text"] or "" for r in reports if r["source"] != "railway")
        spot = tr.locate(text, inc["main_category"]) if text and inc["main_category"] in ("mtc_bus", "metro", "suburban") else None
        when = [set_when({"sub_category": inc["sub_category"], "_fallback": True}, dict(r)) for r in reports if r["source"] != "railway"]
        ends = [f((w[k] for w in when if w[k]), default=None) for k, f in (("start_date", min), ("end_date", max))]
        con.execute("UPDATE incidents SET scope='point', kind=?, line_id=?, route_no=?, start_date=?, end_date=? WHERE id=?",
                    (tr.kind_of(inc["sub_category"], text), (spot or {}).get("line_id"), (spot or {}).get("route_no"), *ends, inc["id"]))
    for inc in con.execute("SELECT * FROM incidents WHERE train_no IS NULL AND COALESCE(review_status, 'pending')='pending' AND EXISTS "
                           "(SELECT 1 FROM incident_reports r WHERE r.incident_id=incidents.id AND r.source='railway')").fetchall():
        reports = con.execute("SELECT * FROM incident_reports WHERE incident_id=? ORDER BY posted_at", (inc["id"],)).fetchall()
        if any(r["source"] != "railway" or not RAIL_RE.search(r["text"] or "") for r in reports):
            continue
        new = []
        for r in reports:
            con.execute("DELETE FROM incident_reports WHERE source=? AND source_id=?", (r["source"], r["source_id"]))      # fuse() stores it again under its train
            new.append(fuse_railway(con, dict(r), any_age=True))
        if new:
            con.execute("UPDATE incidents SET review_status='merged', merged_into=?, updated_at=? WHERE id=?", (new[0], now_iso(), inc["id"]))
            con.execute("INSERT INTO review_actions(incident_id, at, actor, action, old_state, new_state, reason, details) VALUES(?,?,?,?,?,?,?,?)",
                        (inc["id"], now_iso(), "System", "merge", inc["review_status"] or "pending", "merged",
                         "Railway records are now kept as one incident per train and date", json.dumps({"incidents": sorted(set(new))})))
    con.commit()
    return done

# ---------------------------------------------------------------- worker
SECOND_LOOK = {"road_blocked", "train_disruption", "metro_disruption", "waterlogging", "accident", "road_damage"}
SECOND_LOOK_MAX = 20                                     # extra AI requests per fetch (per day in live mode), so the free daily quota survives

def _extra_call(con):
    """Take one of the extra AI requests of this fetch. False when they are used up. Kept in the database, so a restart does not reset it."""
    get = lambda k: (con.execute("SELECT value FROM cursors WHERE source=?", (k,)).fetchone() or [None])[0]
    key = (get("fetch_started") if DAILY else None) or dates.today().isoformat()
    was, _, n = (get("second_look") or "").rpartition("|")
    n = int(n) if was == key else 0
    if n >= SECOND_LOOK_MAX:
        return False
    con.execute("INSERT OR REPLACE INTO cursors VALUES('second_look', ?)", (f"{key}|{n + 1}",))
    return True

def ask_with_article(con, p, ext):
    """An unclear news item is read once more, alone and with the start of its article. The second answer counts unless it is no clearer."""
    if not reading.unclear(p, ext) or not reading.article(con, p, look=True) or not _extra_call(con):
        return ext
    con.commit()
    again = extract_batch(con, [p], look=True)[0]
    log.info("read again with the article: %s -> %s", (p["text"] or "")[:60], "accepted" if again.get("is_mobility") else "not accepted")
    if again.get("_fallback") or reading.unclear(p, again):
        note = "Unclear, also after reading the article"
        return {**ext, "category_note": ext.get("category_note") or note} if ext.get("is_mobility") else ext       # a person decides: the review queue, or Low information
    return again

def second_look(con, p, ext):
    """In a batch of ten the AI model sometimes drops a plain closure or cancellation ("Adyar flyover closed") that it accepts when
    asked about it alone. When the keyword rules see one at a known Chennai place, ask once more. The AI still decides."""
    if ext.get("is_mobility") or ext.get("_fallback"):
        return ext
    text, age = p["text"] or "", datetime.now(timezone.utc) - parse_time(p["posted_at"])
    seen = rule_extract(text)
    main = tx.main_of(seen["sub_category"])
    if main in ("mtc_bus", "metro", "suburban"):         # a line, a route or the Chennai network is enough of a place
        if age > timedelta(hours=HISTORY_HOURS) or not tr.locate(text, main, GAZ.match(text, fuzzy=False), is_local(p)) or not tr.about_chennai(text, main, is_local(p)):
            return ext
    elif seen["category"] not in SECOND_LOOK or age > timedelta(hours=ACTIVE_HOURS) or not GAZ.match(text, fuzzy=False):
        return ext
    if not _extra_call(con):
        log.info("second look: limit of %d reached, not asked again: %s", SECOND_LOOK_MAX, (p["text"] or "")[:60])
        return ext
    con.commit()                                         # do not hold the write lock while waiting for the AI
    again = extract_batch(con, [p], fresh=True)[0]
    log.info("second look: %s -> %s", (p["text"] or "")[:60], "accepted" if again.get("is_mobility") else "rejected again")
    return ext if again.get("_fallback") else again

def place_transit(con, p, ext):
    """Where a bus, metro or train problem is (see transit.locate): what the text names, helped by the places and line the AI read in it."""
    text, main = p["text"] or "", ext["main_category"]
    names = [str(m) for m in ext.get("location_mentions") or [] if m and str(m) != text]
    place = GAZ.match(text, fuzzy=False) or next((g for g in (GAZ.match(m) for m in names) if g), None)
    if main == "mtc_bus" and not place:
        place = known_spot(p, names, ext)
    if main == "mtc_bus" and not place and not tr.OTHER_CITY.search(text):
        far = False
        for m in names:                                 # a bus stop our place list lacks
            if not re.search(r"chennai|சென்னை|tamil|route|\bmtc\b|india|city", m, re.I) and re.search(r"[^\W\d]{4}", m):
                hit, out = search_place(con, [m], text, is_local(p))
                far = far or out
                if hit:
                    place = {"name": m[:40], "lat": hit[0], "lon": hit[1], "radius_m": 800}
                    break
        if not place and not far:
            place = beside_place(p, ext)
    spot = tr.locate(text, main, place, is_local(p))
    if spot and spot["scope"] == "network" and main != "mtc_bus" and (said := tr.locate(str(ext.get("line") or ""), main)) and said["scope"] == "line" and said["from_stop"]:
        # the AI sees through a misspelt station, but it also names lines nobody mentioned: both ends must be in the text
        if all(fuzz.partial_ratio(s.lower(), text.lower()) >= 80 for s in (said["from_stop"], said["to_stop"])):
            spot = said
    if spot and not spot["route_no"] and main == "mtc_bus" and ext.get("route_no") and re.search(rf"\b{re.escape(str(ext['route_no']))}\b", text, re.I):
        spot["route_no"] = str(ext["route_no"]).upper()       # the AI may only point at a number that is in the text
        if spot["scope"] == "network":
            spot.update(scope="route", place=f"Route {spot['route_no']}")
    if spot and main == "mtc_bus" and not spot["route_no"]:
        spot["route_no"] = places.route_in(text, places.stops_in(text))      # "109A" without the word bus, when it serves a stop that is named
        if spot["route_no"] and spot["scope"] == "network":
            spot.update(scope="route", place=f"Route {spot['route_no']}")
    return spot

def tied_here(p, name):
    """"Anna Nagar" is also in Madurai. A news item that names such a place needs something else that ties it to this area: the word Chennai,
    a city feed, or another place on our list. Other posts come from Chennai groups or our own form, so only a named other city counts."""
    text = p["text"] or ""
    if name not in cma.SHARED or cma.about(text, is_local(p)):
        return True
    if any(rx.search(tr.tidy(text).lower()) for g in GAZ.places if g["name"] not in cma.SHARED for _, rx in g["rx"]):
        return True
    return p["source"] not in ("news", "youtube") and not cma.ELSEWHERE.search(text)

def not_here(p, ext, name, spot=None):
    """Why a placed report does not belong on this map, or None. A problem of a line, route or the network has no position of its own."""
    if not (spot and (spot["line_id"] or spot["route_no"])) and not tied_here(p, name):
        return f"{cma.OUTSIDE} · nothing says this {name} is the one in Chennai"
    if spot and spot["lat"] is not None and not cma.inside(spot["lat"], spot["lon"]):
        if spot["line_id"] and not re.search(r"_(station|ticket|parking|derailment)$", ext["sub_category"] or ""):
            spot.update(scope="line", lat=None, lon=None, radius_m=None)      # a delay seen at Tada is a delay of the Gummidipoondi line
            return None
        return f"{cma.OUTSIDE} · {spot['place']}"
    return None

def file(con, p, ext, name, lat, lon, radius, spot=None):
    """Put an accepted, placed post where it belongs: a notice about a coming day in planned_events, everything else in an incident.
    -> (incident id or None, why the post was not used or None)"""
    if (at := reading.first_told(p, ext, name, parse_time(p["posted_at"]))):       # an old story that the news site gave a new date
        if datetime.now(timezone.utc) - at > timedelta(hours=HISTORY_HOURS):
            return None, f"Old news · first reported on {at.astimezone(IST):%d %b %Y}"
        ext["minutes_ago"] = int((parse_time(p["posted_at"]) - at).total_seconds() // 60)
        ext["event_date"], ext["event_date_basis"] = at.astimezone(IST).date().isoformat(), "inferred"
        ext["old_news"] = True
    plan, where = planned.read(ext, p), {**(spot or {}), "place": name, "lat": lat, "lon": lon, "radius_m": radius}
    if plan and ext["sub_category"] and not (plan["what"] == "plan" and plan["start"] and planned.in_force(con, ext["sub_category"], where, plan["start"])):
        ev, why = planned.save(con, p, ext, plan, where)
        if ev or ext.get("status") != "resolved":
            return None, why
    if ext.get("start_date") and ext["start_date"] > _day(p["posted_at"]):
        ext["start_date"] = None                        # "closed, reopens on 5 January": that date is not when it starts
    inc_id, _ = fuse(con, p, ext, name, lat, lon, radius, spot)
    if not inc_id:
        return None, f"Too old, or a 'cleared' report with nothing active · {tx.label(ext['sub_category']) if spot else ext['category']} at {name}"
    planned.confirm(con, inc_id, p)
    return inc_id, None

def process_batch(con, limit=10):
    # while the free AI limit is used up, only what needs no AI (railway) or a quick answer (typed) is handled; the rest waits, for a day at most
    hold = time.time() < _ai["until"]
    posts = con.execute("SELECT * FROM raw_posts WHERE processed=0 AND (next_try IS NULL OR next_try <= ?) "
                        + ("AND (source IN ('railway', 'citizen', 'demo') OR fetched_at < ?) " if hold else "AND ? != '' ")
                        + "ORDER BY source NOT IN ('citizen', 'demo'), report_day(posted_at), fetched_at LIMIT ?", (now_iso(), (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(), limit)).fetchall()
    if not posts:
        return 0
    posts = [dict(p) for p in posts]
    for p in posts:
        if p["source"] == "news" and "<" in (p["text"] or ""):      # stored before the collector cleaned its text
            p["text"] = clean_text(p["text"])
            con.execute("UPDATE raw_posts SET text=? WHERE source=? AND source_id=?", (p["text"], p["source"], p["source_id"]))
    to_verify = set()
    llm_posts = []

    def reject(p, why, ext=None):                       # remember WHY a post never reached the map; a complaint is kept with a label, see kept.py
        con.execute("UPDATE raw_posts SET reject_reason=? WHERE source=? AND source_id=?",
                    (why, p["source"], p["source_id"]))
        if ext is None:
            return kept.drop(con, p)
        state, plain = kept.state_of(why), kept.plain(why)
        if why.startswith("Not a mobility report"):
            state, plain = kept.sort_out(p, ext, GAZ, is_local(p))
        elif state and (cma.another_city(p["text"]) or tr.OTHER_CITY.search(p["text"] or "") and not tr.CHENNAI.search(p["text"] or "")):
            state = None
        if state == "Updates":
            kept.save_update(con, p, ext, GAZ)
        elif state:
            kept.keep(con, p, state, plain, ext)
        elif not planned.holds(con, p):                 # a notice about a coming day is in its own list
            kept.drop(con, p)
    for p in posts:
        kept.clear(con, p)
        if p["source"] == "tomtom":
            reject(p, "TomTom data is not used")          # nothing collects it any more; only an old copy of the database could hold some
        elif p["source"] == "railway":
            # structured train data (cancelled, diverted, rescheduled or badly delayed): no AI model needed, the station gives the place
            place = GAZ.match(p["text"] or "", fuzzy=False)
            if place:
                if not (inc_id := fuse_railway(con, p)):
                    reject(p, "Railway record too old")
                elif inc_id > 0:
                    planned.confirm(con, inc_id, p)
            else:
                reject(p, "No Chennai station found in the railway record")
        elif p["source"] == "news" and tx.vehicles(p["text"] or "") and tr.OTHER_CITY.search(p["text"] or "") and not tr.CHENNAI.search(p["text"] or "") \
                and not GAZ.match(p["text"] or "", fuzzy=False):
            reject(p, "About another city's transport")       # the wider transport searches bring these in; no AI needed
        elif datetime.now(timezone.utc) - parse_time(p["posted_at"]) > timedelta(hours=HISTORY_HOURS):
            reject(p, f"Older than {HISTORY_HOURS // 24} days when it was read")      # decided before the AI, to save its daily quota
        elif MOBILITY_RE.search(p["text"] or "") or tx.wanted(p["text"]) or (PLACE_CUE_RE.search(p["text"] or "") and GAZ.match(p["text"] or "", fuzzy=False)):
            llm_posts.append(p)
        else:
            reject(p, "No mobility keywords (prefilter)")
        if not llm_posts or llm_posts[-1] is not p:      # posts waiting for the LLM are marked done after it answers
            con.execute("UPDATE raw_posts SET processed=1 WHERE source=? AND source_id=?",
                        (p["source"], p["source_id"]))
    con.commit()                                        # release the write lock BEFORE waiting on the LLM (can take 30 s+)
    if llm_posts:
        exts = extract_batch(con, llm_posts)
        if len(llm_posts) > 1:
            exts = [ask_with_article(con, p, second_look(con, p, e)) for p, e in zip(llm_posts, exts)]
            con.commit()                                # release the lock taken by the LLM cache before the writes below
        for p, ext in zip(llm_posts, exts):
            tries = p.get("llm_tries") or 0
            if ext.get("_fallback") and not ext.get("is_mobility") and tries < 3:
                # the LLM was unavailable and the crude rules see nothing: don't decide for good, try again later
                wait = timedelta(seconds=45 * (tries + 1))
                con.execute("UPDATE raw_posts SET llm_tries=?, next_try=? WHERE source=? AND source_id=?",
                            (tries + 1, (datetime.now(timezone.utc) + wait).isoformat(), p["source"], p["source_id"]))
                continue
            con.execute("UPDATE raw_posts SET processed=1 WHERE source=? AND source_id=?", (p["source"], p["source_id"]))
            how = "rules fallback" if ext.get("_fallback") else "LLM"
            if (no := reading.not_now(p, ext)):
                ext = {**ext, "is_mobility": False, "why_not": no[0]}
                reject(p, f"Not a mobility report · {no[1]}", ext)
                continue
            if not ext.get("is_mobility") or not ext.get("category") or ext["relevance"] < 0.5:
                reject(p, f"Not a mobility report · {how}, relevance {ext['relevance']:.0%}", ext)
                continue                                # noise: not a genuine mobility report
            if ext["main_category"] in ("mtc_bus", "metro", "suburban"):
                spot = place_transit(con, p, ext)
                if not spot:
                    reject(p, f"No Chennai line, route or place found · {tx.label(ext['sub_category'])}", ext)
                    continue
                if (why := not_here(p, ext, spot["place"], spot)):
                    reject(p, why, ext)
                    continue
                inc_id, why = file(con, p, ext, spot["place"], spot["lat"], spot["lon"], spot["radius_m"] or 0, spot)
                if inc_id:
                    to_verify.add(inc_id)
                elif why:
                    reject(p, why, ext)
                continue
            if ext["location_ambiguous"]:
                reject(p, f"Location too vague to map · {ext['category']}", ext)
                continue                                # "near the station": too vague to put on a map
            place = None
            for m in (ext.get("location_mentions") or []) + [p["text"]]:
                place = GAZ.match(m)
                if place:
                    break
            if place:
                name, lat, lon, radius = place["name"], place["lat"], place["lon"], place["radius_m"]
            else:
                spot = known_spot(p, [str(m) for m in ext.get("location_mentions") or [] if m], ext)
                hit, outside = ((spot["lat"], spot["lon"], spot["name"]), False) if spot else search_place(con, [str(m) for m in ext.get("location_mentions") or [] if m], p["text"], is_local(p))
                if not hit and not outside and (spot := beside_place(p, ext)):
                    hit = (spot["lat"], spot["lon"], spot["name"])
                if not hit:
                    reject(p, f"{cma.OUTSIDE if outside else 'No Chennai location found'} · {ext['category']}", ext)
                    continue                            # no location: keep the post, keep it off the map
                lat, lon, name = hit
                name, radius = name[:60], spot["radius_m"] if spot else 800
            if (why := not_here(p, ext, name)):
                reject(p, why, ext)
                continue
            inc_id, why = file(con, p, ext, name, lat, lon, radius)
            if inc_id:
                to_verify.add(inc_id)
            elif why:
                reject(p, why, ext)
    con.commit()
    for inc_id in to_verify:
        inc = con.execute("SELECT * FROM incidents WHERE id=?", (inc_id,)).fetchone()
        if not is_open(con, inc_id):
            continue                                    # history: today's live traffic must not "confirm" yesterday's report
        last = parse_time(inc["verified_at"]) if inc["verified_at"] else None
        new_reports = inc["n_reports"] != inc["verified_n"]      # fresh evidence can upgrade OR contradict a verdict
        if inc["verification"] != "agency_confirmed" and (new_reports or
                last is None or datetime.now(timezone.utc) - last > timedelta(minutes=5)):
            verify(con, dict(inc))
            con.commit()
    return len(posts)

def reverify_pending(con):
    """Every few minutes, look again at unverified active incidents: new evidence may have arrived."""
    since = (datetime.now(timezone.utc) - timedelta(hours=ACTIVE_HOURS)).isoformat()
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    for inc in con.execute("SELECT * FROM incidents WHERE " + OPEN_SQL + " AND verification IN ('pending','unverified','conflicting') "
                           "AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') "
                           "AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=incidents.id AND r.source NOT IN ('tomtom','railway')) "
                           "AND (verified_at IS NULL OR verified_at < ?)", (since, cutoff)).fetchall():
        verify(con, dict(inc)); con.commit()

def nothing_waiting(con):
    """Has everything that was fetched been read? Posts that wait for the AI count as waiting."""
    return not con.execute("SELECT 1 FROM raw_posts WHERE processed=0 LIMIT 1").fetchone()

def verify_new(con):
    """Every incident is checked at least once, whatever its age: one filed through the form, one from an older day, one that a reviewer
    corrected or merged. One that the AI limit stopped is tried again after half an hour."""
    waiting = "0" if time.time() < _ai["until"] else "1"         # at the AI limit the facts are still compared; only the AI's part waits
    rows = con.execute(f"SELECT * FROM incidents WHERE (verified_at IS NULL OR {waiting} AND verification='pending' AND verified_at < ?) AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') "
                       + PEOPLE + " ORDER BY last_seen DESC LIMIT 5", (_since(hours=0.5),)).fetchall()
    for inc in rows:
        verify(con, dict(inc)); con.commit()
    return len(rows)

def last_fetch(con):
    """Unix time of the last completed daily fetch, or 0."""
    try:
        r = con.execute("SELECT value FROM cursors WHERE source='last_fetch'").fetchone()
    except sqlite3.OperationalError:                    # the collectors have not created the table yet
        return 0
    return parse_time(r[0]).timestamp() if r else 0

def last_success(con):
    """Unix time when a source last answered: the daily fetch, or any single poll in live mode. 0 when none has."""
    try:
        return max((parse_time(r[0]).timestamp() for r in con.execute("SELECT value FROM cursors WHERE source IN ('last_fetch', 'last_ok')")), default=0)
    except sqlite3.OperationalError:
        return 0

def reverify_due(con, last_reverify, now):
    """Live mode: every 5 minutes. Daily mode: once, 10 minutes after a fetch, because no new evidence arrives in between."""
    if not DAILY:
        return now - last_reverify > 300
    done = last_fetch(con)
    return done > last_reverify and now - done > 600

def awake():
    """Seconds this computer has been awake. A laptop that slept for hours must not look like a worker that stopped."""
    if os.name == "nt":
        import ctypes
        t = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t)):
            return t.value / 1e7
    return time.monotonic()                              # on Linux this clock also stands still during sleep

STUCK_MINUTES = 30
_work = {"moved": awake(), "left": 0, "error": ""}         # when reading last moved on, how many posts were ready then, the last error

def _ready(con):
    return con.execute("SELECT COUNT(*) FROM raw_posts WHERE processed=0 AND (next_try IS NULL OR next_try <= ?)", (now_iso(),)).fetchone()[0]

def _moved(con):
    """Called after every round without an error. Nothing ready, fewer posts ready, or a wait for the free AI limit: all is well."""
    left = _ready(con)
    if not left or left < _work["left"] or time.time() < _ai["until"]:
        _work.update(moved=awake(), error="")
    _work["left"] = left

def stuck(con):
    """Posts are ready, but none was read for half an hour, whatever the cause: {"waiting", "minutes", "error"}. Else None."""
    minutes = int((awake() - _work["moved"]) // 60)
    if DEMO or minutes < STUCK_MINUTES or not (left := _ready(con)):
        return None
    return {"waiting": left, "minutes": minutes, "error": _work["error"]}

def run_forever(stop=None):
    con = db()
    if (done := reclassify(con)):
        log.info("gave %d stored incident(s) a subcategory", len(done))
    if (n := upgrade_transit(con)):
        log.info("gave %d stored incident(s) a kind and scope", n)
    if (n := settle_area(con)):
        log.info("corrected the position or authority of %d stored incident(s) outside the city", n)
    import days, details, review
    if (n := review.join_duplicates(con)):
        log.info("joined %d stored incident(s) with another one about the same event", n)
    if (n := days.rebuild(con)):
        log.info("daily records rebuilt from saved reports for %d date(s)", n)
    last_reverify = time.time() if DAILY else 0
    last_sweep = 0
    while not (stop and stop.is_set()):
        try:
            days.close_due(con)                          # at the publish hour, also while posts are still waiting
            n = process_batch(con) or verify_new(con)
            if n:
                days.update(con)
            if time.time() - last_sweep > 300:
                refresh_statuses(con); con.commit(); days.update(con); last_sweep = time.time()
            if not n and nothing_waiting(con):
                n = same.settle(con) or details.run(con)
            if reverify_due(con, last_reverify, time.time()):
                last_reverify = time.time(); reverify_pending(con); con.commit()
            _moved(con)
        except Exception as e:
            log.exception("worker error: %s", e); n = 0; _work["error"] = type(e).__name__
            con.rollback()                               # else the unfinished transaction stays open and every later write fails as "locked"
        time.sleep(1 if n else 5)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    run_forever()
