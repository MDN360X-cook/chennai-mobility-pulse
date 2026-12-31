"""
What is added to a post before the AI reads it, and what is checked in its answer afterwards.

Before: a comment is kept apart from the video it is written under, a video's description and the start of an article are labelled as such, and the
same headline from several publishers is asked once, so it gets one decision.
After: the AI says how certain an event is and when it was. Only things that happened or are happening enter the main list. A date, a number, an
operator or a train is kept only when the words of the post support it.
"""
import json, logging, re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
from rapidfuzz import fuzz
import cma, dates, settings, story

log = logging.getLogger("reading")
ON = settings.NEW_READING
CERTAIN = ("happened", "happening", "planned", "predicted", "opinion", "progress_update")
OPERATORS = ("MTC", "TNSTC", "SETC", "private", "CMRL", "Southern Railway", "unknown")
EXTRA = 300                                              # characters of an article or description per post: ten posts share one request
HEAD_HOURS = 48                                          # the same headline within two days is the same story
OLD_DAYS = 2                                             # told again this long after the first report: old news
BACK_DAYS = 10                                           # how far back an undated accident or closure is looked for

FIELDS = ''' "certainty": "happened" | "happening" | "planned" (announced for a coming day) | "predicted" (somebody expects or guesses it) | "opinion" (a view, advice, blame
            or a joke; but a complaint about a concrete bad condition is "happening") | "progress_update" (how far a project is, when it will be finished),
 "event_date": "YYYY-MM-DD", the day it happened or will happen, else null,
 "event_date_basis": "stated" (the post gives the day) | "inferred" | "unknown",
 "event_en": one plain English sentence with who, what, where and the numbers, only from the post itself,
 "operator": for a bus or train post who runs it: "MTC" | "TNSTC" | "SETC" | "private" | "CMRL" | "Southern Railway" | "unknown". Decide from the
            sentences, never from hashtags or lists of tags. "Government bus" alone is "unknown",
 "stop": the bus stop named, "station": the railway or metro station named, "train_no": the train number, each null when not stated,
 "road_en": for a road named in Tamil letters {"as_written": the exact words, "name": the usual English spelling}, else null,
'''
RULES = '''Some posts have more lines. "Article" and "Description" belong to the post. "Background" is the video a comment is written under: it is NOT what the
commenter says. A comment is mobility only when its OWN words state a concrete problem; use the background only to understand which place is meant.
A comment on the news of a crash that blames, mourns, jokes or gives advice is an "opinion".
'''
GLOSSARY = '"தலைக்கேறிய போதை"=heavily drunk (cause: drunk driving), "பெட்டி" of a train=coach, not wagon, "தடம் புரண்டது"=derailed (suburban_derailment).\n'


def prompt(old):
    """The reading prompt with the new fields, rules and words."""
    for before, new in ((' "summary": "max 12 words in English"}', FIELDS), ("Rules: use null", RULES), ("Examples (these are only", GLOSSARY)):
        assert old.count(before) == 1, before
        old = old.replace(before, new + before)
    return old


def init(con):
    con.execute("CREATE TABLE IF NOT EXISTS read_heads(head TEXT PRIMARY KEY, posted_at TEXT, answer TEXT)")


# ---------------------------------------------------------------- before the AI
def head(post):
    """The headline without the publisher, for the same story in several papers. None for anything else than a news headline."""
    if post.get("source") != "news":
        return None
    t = re.split(r"\. Description: ", re.sub(r"<.*", "", post["text"] or "", flags=re.S))[0].strip()
    t = re.sub(r"\s*\([^()]{2,40}\)[\s.]*$|\s+-\s+[^-|]{2,40}?[\s.]*$", "", t)
    t = re.sub(r"[^\w\u0b80-\u0bff]+", " ", t.lower()).strip()
    return t if len(t) >= 25 and len(t.split()) >= 4 else None


def described(title, intro):
    """The title of a video, and its description when that says something the title does not."""
    w = lambda t: set(re.findall(r"[a-z0-9]{3,}|[\u0b80-\u0bff]{3,}", (t or "").lower()))
    return f"{title}. Description: {intro}" if len(w(intro) - w(title)) >= 3 else title


def video(con, post):
    vid = story.video_id(post.get("url"))
    try:
        return vid and con.execute("SELECT title, intro FROM yt_videos WHERE video_id=?", (vid,)).fetchone()
    except Exception:                                    # nothing was read from YouTube yet
        return None


def article(con, post, look=False):
    """The first words of the article behind a news post, or "". `look` also searches the paper's own list of pages."""
    if post.get("source") != "news" or story.video_id(post.get("url")):
        return ""
    import articles
    articles.init(con)
    inc = {"place": "", "category": "", "sub_category": None} if look else None
    t = articles.start_of(con, post, datetime.now(timezone.utc).isoformat(), inc)
    con.commit()                                         # a page can take seconds: do not hold the write lock
    return re.sub(r"\s+", " ", t)[:EXTRA]


def shown(con, post, look=False):
    """One post as the AI sees it."""
    text = post["text"] or ""
    if story.is_comment(post.get("url")) or text.startswith("[Comment on video "):
        m, v = re.match(r'\[Comment on video "(.*?)"\]\s*(.*)', text, re.S), video(con, post)
        if m:
            return f'COMMENT: {m[2][:600]}\n  Background, the video it is under: {m[1][:200]}' + (f". {v['intro'][:EXTRA]}" if v and v["intro"] else "")
    more = article(con, post, look)
    return text[:600] + (f"\n  Article: {more}" if more and more[:60] not in text else "")


def known(con, post):
    """The answer this headline already got, or None."""
    k = head(post)
    row = k and con.execute("SELECT * FROM read_heads WHERE head=?", (k,)).fetchone()
    if not row or not post.get("posted_at"):
        return None
    t = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    return json.loads(row["answer"]) if abs(t(row["posted_at"]) - t(post["posted_at"])) <= timedelta(hours=HEAD_HOURS) else None


def remember(con, post, answer):
    if (k := head(post)) and post.get("posted_at"):
        con.execute("INSERT OR REPLACE INTO read_heads VALUES(?,?,?)", (k, post["posted_at"], json.dumps(answer, ensure_ascii=False)))
        con.execute("DELETE FROM read_heads WHERE posted_at < ?", ((datetime.now(timezone.utc) - timedelta(days=15)).isoformat(),))


# ---------------------------------------------------------------- after the AI
_TAGS = re.compile(r"#\S+")
_RUNS = (("SETC", r"\bsetc\b|அரசு விரைவு"), ("TNSTC", r"\btnstc\b"), ("private", r"\bomni\b|\bprivate (?:\w+ )?bus|ஆம்னி|தனியார் (?:\S+ )?(?:பேருந்து|பஸ்)"),
         ("MTC", r"\bmtc\b|metropolitan transport|மாநகரப்? ?(?:பேருந்து|பஸ்|போக்குவரத்து)"))


def sentences(text):
    """The text without hashtags and without the tags a video title is padded with ("MTC Bus | Chennai Bus | ...")."""
    t = _TAGS.sub(" ", story.own_words(text))
    parts = t.split("|")
    return "|".join(x for x in parts if len(x.split()) > 3) if len(parts) >= 3 else t


def operator(ext, text):
    main = ext.get("main_category")
    if main == "metro":
        return "CMRL"
    if main == "suburban":
        return "Southern Railway"
    t = sentences(text)
    for name, rx in _RUNS:
        if re.search(rx, t, re.I):
            return name
    said = ext.get("operator")
    return said if said in ("TNSTC", "SETC", "private") else "unknown"      # "MTC" needs the word itself: a government bus may be anybody's


_DAY = re.compile(r"yesterday|today|tonight|last night|this (?:morning|evening|afternoon)|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|நேற்று|இன்று|நாளை|\btomorrow\b|"
                  r"(?:திங்கள்|செவ்வாய்|புதன்|வியாழ|வெள்ளி|சனி|ஞாயிற)|நள்ளிரவு|\bnethu\b|\binnaiku\b|\binniku\b", re.I)


def the_day(ext, post):
    """The AI's date, kept only as "stated" and only when the post has words for a day; never far from the day of the post."""
    said, basis = str(ext.get("event_date") or ""), ext.get("event_date_basis")
    try:
        d = datetime.strptime(said, "%Y-%m-%d").date()
    except ValueError:
        return None, "unknown"
    text = post["text"] or ""
    if not post.get("posted_at"):
        return None, "unknown"
    import pipeline as p
    day = p.parse_time(post["posted_at"]).astimezone(p.IST).date()
    written = _DAY.search(text) or re.search(rf"(?<!\d)0?{d.day}(?!\d)", text)
    if not (timedelta(days=-60) <= d - day <= timedelta(days=366)):
        return None, "unknown"
    return d.isoformat(), "stated" if basis == "stated" and written else "inferred"


def clean(ext, post):
    """Check the new fields against the words of the post. An answer to the old prompt has none of them and stays as it is."""
    if "certainty" not in ext:
        return ext
    import details
    text = post["text"] or ""
    said = lambda k: (str(ext[k]).strip() if ext.get(k) and details._norm(str(ext[k])) and details._norm(str(ext[k])) in details._norm(text) else None)
    ext["certainty"] = ext["certainty"] if ext["certainty"] in CERTAIN else None
    ext["event_date"], ext["event_date_basis"] = the_day(ext, post)
    ext["stop"], ext["station"] = said("stop"), said("station")
    ext["train_no"] = str(ext["train_no"]) if re.fullmatch(r"\d{5}", str(ext.get("train_no") or "")) and str(ext["train_no"]) in text else None
    r = ext.get("road_en")
    ext["road_en"] = r if isinstance(r, dict) and r.get("name") and details.written(r.get("as_written"), text) and not re.search(r"[\u0b80-\u0bff]", str(r["name"])) else None
    for k in ("stop", "station"):
        if ext[k] and ext[k] not in (ext.get("location_mentions") or []):
            ext["location_mentions"] = [*(ext.get("location_mentions") or []), ext[k]]
    ext["operator"] = operator(ext, text) if ext.get("main_category") in ("mtc_bus", "metro", "suburban") or ext.get("sub_category") == "accident" and re.search(r"\bbus|பேருந்து|பஸ்", text, re.I) else None
    en = str(ext.get("event_en") or "").strip()
    day = {str(int(ext["event_date"][8:])), str(int(ext["event_date"][:4]))} if ext["event_date"] else set()
    good = en and not re.search(r"[\u0b80-\u0bff]", en) and details.numbers(en) <= details.numbers(text) | day
    ext["event_en"] = en[:240] if good else None
    if ext["event_en"] and ext.get("is_mobility"):
        ext["summary"] = ext["event_en"]
    return ext


def own_problem(post, ext):
    """Does a comment state the problem in its own words, or did the AI take it from the video?"""
    import pipeline as p, taxonomy as tx
    if not (post["text"] or "").startswith("[Comment on video "):
        return True
    own = p._norm(story.own_words(post["text"]))
    spans = [p._norm(str(s)) for s in ext.get("evidence_spans") or [] if s]
    quoted = any(len(s) >= 4 and (s in own or len(s) <= len(own) and fuzz.partial_ratio(s, own) >= 88) for s in spans)
    return bool(quoted and (tx.classify(own)[0] or p.MOBILITY_RE.search(own)))


def not_now(post, ext):
    """Why a post the AI accepted is not for the main list -> (why_not, words) or None."""
    if "certainty" not in ext or not ext.get("is_mobility"):
        return None
    if ext["certainty"] == "progress_update":
        return "update", "news of how far a project is"
    if ext["certainty"] in ("opinion", "predicted"):
        return ext["certainty"], "an opinion" if ext["certainty"] == "opinion" else "a prediction"
    if not own_problem(post, ext):
        return "opinion", "only the video above the comment states a problem"
    return None


def unclear(post, ext):
    """A news item worth asking about once more, with its article."""
    if "certainty" not in ext or ext.get("_fallback") or post.get("source") != "news":
        return False
    return ext.get("why_not") == "vague" if not ext.get("is_mobility") else ext["relevance"] < 0.6 or ext["location_ambiguous"] or ext["certainty"] is None


# ---------------------------------------------------------------- old news with a new date
OLD = {"accident", "bus_accident", "suburban_derailment", "road_closed"}
_seen = {}


def _news(q, lo, hi, hl):
    """Headlines of Google News between two days: [(title, time)]. Asked once per question and day."""
    import feedparser, requests, pipeline as p
    k = (q, lo, hi, hl)
    if k not in _seen:
        if len(_seen) > 200:
            _seen.clear()
        try:
            r = requests.get(f"https://news.google.com/rss/search?q={quote_plus(f'{q} after:{lo} before:{hi}')}&hl={hl}{'-IN' if hl == 'en' else ''}&gl=IN&ceid=IN:{hl}", headers=p.UA, timeout=20)
            r.raise_for_status()
            _seen[k] = [(e.title, datetime(*e.published_parsed[:6], tzinfo=timezone.utc)) for e in feedparser.parse(r.content).entries if e.get("published_parsed")]
        except Exception as e:
            log.info("older news not searched: %s", type(e).__name__)
            return []
    return _seen[k]


_DERAIL = re.compile(r"derail|தடம் ?புரண்", re.I)


def same_event(sub, place_names, text, title):
    """Is an older headline about the same event? Stricter than elsewhere, because it changes a date."""
    a, b = story.headline(text), story.headline(title)
    if len(a) > 25 and fuzz.token_sort_ratio(a, b) >= 88:
        return True
    if sub == "road_closed" or not any(n.lower() in title.lower() for n in place_names):
        return False
    if sub == "suburban_derailment":
        return bool(_DERAIL.search(title))
    return story.match(text, title) >= 2


def first_told(post, ext, place, at):
    """The time of the first report of this event when an undated story is older than it looks, or None. Never for a comment or a post by a person."""
    import pipeline as p
    if "certainty" not in ext or post["source"] != "news" or ext["sub_category"] not in OLD or ext.get("event_date_basis") == "stated" or ext["certainty"] == "planned":
        return None
    return older(post["text"], ext["sub_category"], place, at)


def older(text, sub, place, at):
    """The time of the oldest headline about the same event in the 10 days before `at`, or None; also None when the text gives its own date."""
    import pipeline as p
    if any(dates.stated_range(text, at, weekdays=True)):
        return None
    g = next((g for g in p.GAZ.places if g["name"] == place), None)
    names = [place, *(a for a in (g or {}).get("aliases", []) if len(a) > 4)]
    day = at.astimezone(p.IST).date()
    lo, hi = (day - timedelta(days=BACK_DAYS)).isoformat(), day.isoformat()
    en = {"suburban_derailment": "train derail", "road_closed": "closed"}.get(sub, "accident OR crash")
    ta = {"suburban_derailment": "ரயில் தடம் புரண்டது", "road_closed": "மூடல்"}.get(sub, "விபத்து")
    tamil = next((n for n in names if p.TAMIL_RE.search(n)), None)
    found = [t for q, hl in ((f'"{place}" ({en})', "en"), (f"{tamil} {ta}", "ta") if tamil else (None, None)) if q for title, t in _news(q, lo, hi, hl)
             if at - timedelta(days=BACK_DAYS) <= t <= at - timedelta(hours=20) and same_event(sub, names, text, title)]
    return min(found) if found else None
