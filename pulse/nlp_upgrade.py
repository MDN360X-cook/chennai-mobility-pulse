"""
Small language tools for Chennai Mobility Pulse, by Abishek Palaniappan (branch `abishek`), corrected on 31 December 2026 (step N1).
Rules and word lists only: no AI call, no request to any server, nothing is stored.

  detect_language       English, Tamil, Tanglish, mixed, or "not known language". Only a label: it never decides whether a post is kept
  extract_minutes_ago   "20 mins ago" in the three languages, used when the AI gave no time
  right_category        three mistakes of the AI that a rule can see
  near_names            what stands beside "near", "at", "kitta" or "அருகே", used when the AI gave no place that can be found
  groq_usage_summary    tokens of an AI request, and how many of them Groq had cached
  interpret_to_english  rough English made from word lists, for the tester page (/nlp-test) only

The Tanglish spellings of places (data/chennai_translit.json) are used by places.py.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

import places
import taxonomy as tx

# ---------------------------------------------------------------- language
TAMIL_RE = re.compile(r"[\u0b80-\u0bff]")
URL_RE = re.compile(r"https?://\S+")

# Common abbreviations / civic acronyms that shouldn't turn pure Tamil into "mixed"
_ACRONYMS = {
    "mtc", "cmrl", "mrts", "emu", "omr", "gst", "ecr", "nh", "gcc", "gctp",
    "cmda", "cumta", "gps", "qr", "ac", "vip", "eb", "tvk", "dmk", "aiadmk",
    "bjp", "pm", "am", "km", "rs", "id", "tv", "news", "bt", "jn", "rrts",
    "ndrf", "imd", "tn", "tnstc", "setc", "ksrtc", "apsrtc",
}

# Tanglish words that are rarely English words. "per" and "sari" are ordinary English words and are not here
_TANGLISH_STRONG_RE = re.compile(
    r"\b("
    r"romba|semma|varala|varavae|varalai|nikkudhu|nikkuthu|nikudhu|nindhuduchu|"
    r"aayiduchu|aagiduchu|aagala|agala|aachu|aagudhu|irukku|iruku|irukkudhu|"
    r"illa|illai|mosama|vandi|thanni|thengi|theengi|vellam|mazhai|kuzhi|gundu|"
    r"pallam|paalam|mothi|mothiduchu|idichi|vizhund\w*|adaich\w*|moodi\w*|"
    r"kootam|pannunga|pannuthu|pannuraanga|panudhu|panren|pannitu|ennada|"
    r"pogudhu|poguthu|mudiyala|maatengudhu|matengudhu|ippo|ippavum|innum|"
    r"kaalaila|nethu|naalaiku|nimisham|neram|kitta|pakkam|aruge|kedakku|"
    r"udanju|vazhi|veedhi|nagara|konjam|machan|paavam|mokka|kalaai|kondu|"
    r"pottaanga|solraanga|anuppuraanga|theriyala|nalla|suthama|ellam|ellaa|"
    r"dhaan|venam|eppadi|eppo|enna"
    r")\b",
    re.IGNORECASE,
)

# These appear in English texts and names too: one alone proves nothing, two different ones do
_TANGLISH_WEAK_RE = re.compile(r"\b(oru|rendu|aana|dhan|inga|anga|enga)\b", re.IGNORECASE)

# Phrases where "la" acts as Tamil locative ("Velachery la", "road la"), not the city LA
_TANGLISH_LA_RE = re.compile(
    r"\b(?:road|highway|opposite|bus|train|metro|bridge|flyover|signal|station|stop|footpath|"
    r"traffic|junction|toll|stand|line|street|lane|area|place|morning|evening|"
    r"night|rain|mazhai|bike|car|auto|lorry|nagar|puram|pakkam|kk|t)\s+(?-i:la)\b"
    r"|\b(?-i:la)\s+(?:romba|semma|heavy|huge|water|thanni|traffic|jam|bus|train|"
    r"metro|accident|road|pothole|signal|crowd|block|closed|bike|car|pipe|tree|"
    r"no|not|very|full|one|two)\b",
    re.IGNORECASE,
)

# Latin words of 3+ letters inside Tamil-script posts that indicate real code-mixing
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{3,}")


def _clean_for_lang(text: str) -> str:
    """The words the person wrote: a comment without the title of the video it stands under, no links, no hashtags,
    no heading of our own form, no newspaper name after a headline (" - Daily Thanthi", "(Polimer News)")."""
    t = re.sub(r'^\[Comment on video ".*?"\] ', "", text or "", flags=re.S)
    if " › " in t[:80] and ". " in t[:120]:
        t = t.split(". ", 1)[1]                           # the category that our own report form writes in front
    t = URL_RE.sub(" ", t)
    t = re.sub(r"\s[-–]\s[A-Z][A-Za-z .&']{1,38}?(?=\.(?:\s|$)|\s*$|\n)|\s\([A-Z][A-Za-z .&']{1,38}\)\s*$", " ", t)
    return re.sub(r"[@#]\w+", " ", t)


# Any other script -> "not known language". A text in Latin letters is never called unknown: the trained filter did that to
# "# ChennaiMetro" and to an English headline about IIT Madras
_OTHER_SCRIPT_RE = re.compile(
    r"["
    r"\u0600-\u06ff"   # Arabic / Urdu / Persian
    r"\u0400-\u04ff"   # Cyrillic (Russian, Ukrainian, etc.)
    r"\u0590-\u05ff"   # Hebrew
    r"\u0900-\u097f"   # Devanagari (Hindi, Marathi, Sanskrit)
    r"\u0980-\u09ff"   # Bengali
    r"\u0a00-\u0a7f"   # Gurmukhi (Punjabi)
    r"\u0a80-\u0aff"   # Gujarati
    r"\u0b00-\u0b7f"   # Odia
    r"\u0c00-\u0c7f"   # Telugu
    r"\u0c80-\u0cff"   # Kannada
    r"\u0d00-\u0d7f"   # Malayalam
    r"\u0e00-\u0e7f"   # Thai
    r"\u3040-\u30ff"   # Japanese Hiragana/Katakana
    r"\u4e00-\u9fff"   # Chinese / Kanji
    r"\uac00-\ud7af"   # Korean Hangul
    r"]"
)
UNKNOWN_LANG = "not known language"


def detect_language(text: str) -> str:
    """English, Tamil, Tanglish, mixed (Tamil letters and English words) or "not known language" (another script)."""
    t = _clean_for_lang(text)
    if TAMIL_RE.search(t):
        return "mixed" if any(w.lower() not in _ACRONYMS for w in _LATIN_WORD_RE.findall(t)) else "tamil"
    if _OTHER_SCRIPT_RE.search(t):
        return UNKNOWN_LANG
    weak = {w.lower() for w in _TANGLISH_WEAK_RE.findall(t)}
    return "tanglish" if _TANGLISH_STRONG_RE.search(t) or _TANGLISH_LA_RE.search(t) or len(weak) > 1 else "english"


# ---------------------------------------------------------------- minutes ago
# Only a time that has passed: the word that says so must follow. "மணி" or "mani" without நேரம் / neram is a clock time, never a duration
_PAST = r"\s*(?:ago\b|back\b(?!\s+(?:to|on)\b)|mu(?:n|nn)aa?di\b|munbu\b|aa(?:chu|yiduchu|giduchu)\b|முன்பு|முன்னாடி|ஆச்சு)"
_MIN = r"(?:min(?:ute)?s?\b|nimisham\w*|nimidam\w*|நிமிட\S*|நிமிஷ\S*)"
_HOUR = r"(?:hrs?\b|hours?\b|mani\s*ner\w+|மணி\s*நேர\S*)"
_NUM = r"(?<![\d.:/])(?<!\d-)"
_TIME_PATTERNS = [(re.compile(rx + _PAST, re.IGNORECASE), fn) for rx, fn in (
    (_NUM + r"(\d{1,2})\s*" + _HOUR + r"\s*(?:and\s*)?(\d{1,2})\s*" + _MIN, lambda m: int(m[1]) * 60 + int(m[2])),      # 1 hour 20 mins ago
    (r"(?<!\d )(?<!hour )(?<!hours )(?<!hr )(?<!hrs )" + _NUM + r"(\d{1,3})\s*" + _MIN, lambda m: int(m[1])),
    (_NUM + r"(\d{1,2}(?:\.\d)?)\s*" + _HOUR, lambda m: round(float(m[1]) * 60)),
    (r"(?<!and )(?<!and a )(?:\bhalf\s*(?:an\s*)?hour|\bara\s*mani\s*ner\w+|அரை\s*மணி\s*நேர\S*)", lambda m: 30),
    (r"(?:\bquarter\s*(?:of\s*an\s*)?hour|\bkaal\s*mani\s*ner\w+|கால்\s*மணி\s*நேர\S*)", lambda m: 15),
    (r"(?:\ban?\s*hour|\boru\s*mani\s*ner\w+|ஒரு\s*மணி\s*நேர\S*)", lambda m: 60))]
_JUST_NOW = re.compile(r"\bjust\s*now\b|\bippo\s*thaa?n\b|இப்ப(?:ோது)?\s*தான்", re.IGNORECASE)


def extract_minutes_ago(text: str) -> int | None:
    """How long ago, in minutes, when the text says that the time has passed. "Every 20 minutes", "20min rain" and "until 7" are not that."""
    t = unicodedata.normalize("NFC", _clean_for_lang(text))
    for rx, fn in _TIME_PATTERNS:
        for m in rx.finditer(t):
            if 0 <= (val := fn(m)) <= 1440:
                return val
    return 5 if _JUST_NOW.search(t) else None


# ---------------------------------------------------------------- the category
_CAR_BROKE_DOWN = re.compile(
    r"\b(?:lorry|truck|container|trailer|tanker|tractor|car|van|auto|bike|scooter|two[\s-]?wheeler)\b"
    r".{0,40}\b(?:break\s*down|broke\s*down|broken|stalled|overturn\w*|engine\s*(?:problem|fail\w*)|puncture\w*)\b",
    re.IGNORECASE | re.DOTALL,
)
_ACCIDENT = re.compile(r"\b(?:accident|crash(?:ed|es)?|collid\w*|collision|mothi\w*|hit\s+by)\b|விபத்து|மோதி|மோதல்", re.IGNORECASE)
# an accident that people fear or want to prevent has not happened ("விபத்து அச்சம்", "accident prone", "to prevent accidents")
_NO_ACCIDENT_YET = re.compile(
    r"\b(?:accident|crash)[\s-]*(?:prone|spot|zone|risk|fear)s?\b"
    r"|\b(?:prevent|avoid|avert|reduce|stop|curb|fear|risk|threat|danger|chances?|possib\w+)(?:ing|s|ed)?\s+(?:of\s+)?(?:\w+\s+){0,2}(?:accident|crash|collision)(?:e?s)?\b"
    r"|\b(?:may|might|could|can|will)\s+(?:cause|lead\s+to|result\s+in)\s+(?:\w+\s+){0,2}(?:accident|crash|collision)(?:e?s)?\b"
    r"|விபத்து\S*\s*(?:அச்ச|அபாய|ஆபத்|பயத்|ஏற்படும்|நடக்கும்|நேரும்|வாய்ப்ப)\S*|விபத்து\S*\s*(?:\S+\s+)?(?:தடுக்க|தவிர்க்க|குறைக்க)\S*",
    re.IGNORECASE,
)
_FOOTPATH = re.compile(r"\b(?:footpath|pavement|sidewalk|pedestrian)s?\b|நடைபாதை|பாதசாரி", re.IGNORECASE)
_BUS_WORD = re.compile(r"\bbus(?:es)?\b|\bmtc\b|பேருந்து|பஸ்", re.IGNORECASE)


def accident_happened(text: str) -> bool:
    return bool(_ACCIDENT.search(_NO_ACCIDENT_YET.sub(" ", unicodedata.normalize("NFC", text or ""))))


def right_category(sub: str | None, text: str) -> str | None:
    """The AI's subcategory, or the right one where the text shows one of three known mistakes. taxonomy.settle() runs after this."""
    t = tx.prep(text)
    if sub == "bus_breakdown" and _CAR_BROKE_DOWN.search(t) and not _BUS_WORD.search(t):
        return "obstruction"                              # a lorry or car that stands still is not a bus breakdown
    if sub in ("road_closed", "obstruction") and accident_happened(t) and not tx.PROTEST.search(t):
        return "accident"                                 # the road is closed because of a crash; settle() makes it a bus accident for an MTC bus
    if _FOOTPATH.search(t) and (sub == "overcrowding" or sub in ("bus_overcrowding", "metro_overcrowding", "suburban_overcrowding") and not tx.vehicles(t)):
        return "footpath"                                 # a full footpath is not a full bus or train
    return sub


# ---------------------------------------------------------------- the place beside "near"
_BEFORE = re.compile(r"\b[Nn]ear|\b[Aa]t\b|\bNEAR\b|\bAT\b")
_AFTER = re.compile(r"\bkitta\b|\bkitte\b|அருகே|அருகில்|கிட்ட", re.IGNORECASE)


def near_names(text: str) -> list[str]:
    """What stands after "near" or "at" (written with a capital letter) and before "kitta" or "அருகே", longest first: ["Adyar Depot Gate",
    "Adyar Depot", "Adyar"]. These are only words to look up; places.find() decides whether one is a place."""
    t, out = _clean_for_lang(text), []
    for m in _BEFORE.finditer(t):
        w = re.match(r"\s+(?:the\s+)?((?:[A-Z][\w.'’]*\s*){1,4})", t[m.end():])
        w = w[1].split() if w else []
        out += [" ".join(w[:n]) for n in range(min(3, len(w)), 0, -1)]
    for m in _AFTER.finditer(t):
        w = re.split(r"[,;:!?\n]|\.\s", t[:m.start()])[-1].split()
        out += [" ".join(w[-n:]) for n in range(min(3, len(w)), 0, -1)]
    return [n for n in dict.fromkeys(x.strip(" .") for x in out) if len(n) >= 5 and not places.general(n)]


# ---------------------------------------------------------------- AI use
def groq_usage_summary(resp_json: dict[str, Any]) -> str | None:
    """Format Groq token + prompt-cache usage for logging."""
    usage = resp_json.get("usage") or {}
    if not usage:
        return None
    prompt_tok = usage.get("prompt_tokens", 0)
    comp_tok = usage.get("completion_tokens", 0)
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    pct = (100.0 * cached / prompt_tok) if prompt_tok else 0.0
    return f"tokens in={prompt_tok} (cached={cached}, {pct:.0f}%) out={comp_tok}"


# ---------------------------------------------------------------- tester page only: rough English from word lists
# What a text is about, in English, Tanglish and Tamil
_CONCEPTS: list[tuple[str, re.Pattern[str]]] = [
    ("waterlogging", re.compile(r"\bwaterlog\w*|\bflood\w*|\bstagnat\w*|\binundat\w*|\bthanni\b|\bvellam\b|\bthengi\b|\btheengi\b|நீர்|தண்ணீர்|வெள்ளம்|தேங்கி", re.I)),
    ("rain", re.compile(r"\brain\w*|\bmazhai\b|மழை", re.I)),
    ("traffic", re.compile(r"\btraffic\b|\bjam\b|\bcongest\w*|\bnerisal\b|slow\s*moving|\bnagara\b|நெரிசல்|போக்குவரத்து(?!\s*மாற்ற)", re.I)),
    ("accident", re.compile(r"\baccident\w*|\bcrash\w*|\bcollid\w*|\bcollision\b|\bmothi\w*|விபத்து|மோதி|மோதல்", re.I)),
    ("closure", re.compile(r"\broad\s*(?:block\w*|clos\w*)|\bclosure\b|\bclosed\b|\bshut\b|\badaich\w*|\bmoodi\w*|(?<![\u0b80-\u0bff])மூடல்|மூடப்ப|அடைப்பு", re.I)),
    ("diversion", re.compile(r"\bdivert\w*|\bdiversion\b|\broad\s*work\w*|போக்குவரத்து\s*மாற்ற|மாற்று\s*வழி|மாற்று\s*பாதை|சாலைப்?\s*பணி", re.I)),
    ("pothole", re.compile(r"\bpot\s*hole\w*|\bplot\s*hole\w*|\bkuzhi\b|\bpallam\b|\broad\s*damag\w*|\bdamaged\s*road\b|\broad\s+(?:is\s+)?(?:romba\s+|suthama\s+)?(?:mosam\w*|nalla\s*illa|worst|bad)\b|பள்ளம்|குழி|சாலை\s*சேதம்", re.I)),
    ("signal", re.compile(r"\bsignal\w*|சிக்னல்", re.I)),
    ("tree", re.compile(r"\bfallen\s*tree\b|\btree\s*fell\b|\bmaram\s*vizhund\w*|மரம்.*விழு", re.I)),
    ("breakdown", re.compile(r"\bbreak\s*down\b|\bbroke\s*down\b|\bstalled\b|பழுத|நடுவழியில்", re.I)),
    ("bus", re.compile(r"\bbus(?:es)?\b(?!\s*(?:stand|stop|shelter|bay|terminus))|\bmtc\b|பேருந்து|பஸ்", re.I)),
    ("metro", re.compile(r"\bmetros?\b|\bcmrl\b|மெட்ரோ", re.I)),
    ("train", re.compile(r"\btrains?\b|\bsuburban\b|\bmrts\b|\bemus?\b|\brailway\b|ரயில்|இரயில்", re.I)),
    ("delay", re.compile(r"\blate\b|\bdelay\w*|\bvarala\b|\bvaravae\b|not\s*arriv\w*|தாமத|வரவில்லை", re.I)),
    # Word-boundary guarded so "ரத்து" never matches inside "போக்குவரத்து" (traffic)!
    ("cancel", re.compile(r"\bcancel\w*|\brathu?\b|(?<![\u0b80-\u0bff])ரத்து(?![\u0b80-\u0bff])|(?<![\u0b80-\u0bff])ரத்தான", re.I)),
    ("crowd", re.compile(r"\bovercrowd\w*|\bcrowd\w*|\bpacked\b|\bkootam\b|\bkoottam\b|கூட்டம்|கூட்ட\s*நெரிசல்", re.I)),
    ("footpath", re.compile(r"\bfootpath\w*|\bpavement\b|\bsidewalk\b|\bpedestrian\w*|நடைபாதை|பாதசாரி", re.I)),
    ("resolved", re.compile(r"\bcleared\b|\breopened\b|\bresolved\b|back\s*to\s*normal|clear\s*aayiduchu|சரியானது|திறக்கப்ப", re.I)),
    ("flyover", re.compile(r"\bflyover\w*|\bbridge\b|\bsubway\b|\bunderpass\b|\bpaalam\b|மேம்பாலம்|பாலம்", re.I)),
    ("injury", re.compile(r"\binjur\w*|\bhurt\b|\bdeath\w*|\bdied\b|\bkilled\b|\bambulance\b|adi\s*patt\w*|காயம்|உயிரிழ|ஆம்புலன்ஸ்", re.I)),
]


def _concept_set(text: str) -> set[str]:
    t = unicodedata.normalize("NFC", text or "")
    return {name for name, rx in _CONCEPTS if rx.search(t)}


_CONCEPT_EN = {
    "accident": "accident",
    "waterlogging": "waterlogging",
    "closure": "road or flyover closure",
    "diversion": "traffic diversion / road work",
    "pothole": "pothole / road damage",
    "tree": "fallen tree / obstruction",
    "signal": "signal issue",
    "breakdown": "vehicle breakdown",
    "cancel": "service cancellation",
    "delay": "delay / not arriving",
    "crowd": "overcrowding",
    "footpath": "footpath / pedestrian issue",
    "traffic": "heavy traffic congestion",
    "injury": "injuries reported",
    "flyover": "flyover / bridge",
}

_WORD_GLOSS = {
    # Tanglish -> English gloss (for showing key words cleanly offline)
    "thanni": "water", "vellam": "flood", "mazhai": "rain", "kuzhi": "pothole",
    "pallam": "pit/pothole", "paalam": "bridge/flyover", "vandi": "vehicle",
    "mothi": "collided", "mothiduchu": "collided", "vizhundhuduchu": "fell",
    "adaichuttaanga": "closed/blocked", "moodiduchu": "closed", "vazhi illa": "no way through",
    "varala": "not coming", "varavae illa": "not coming at all", "nikkudhu": "stuck/standing",
    "nikkuthu": "stuck/standing", "nagara matengudhu": "not moving", "thengi": "stagnant",
    "kootam": "crowd", "semma": "very heavy", "romba": "very", "mosama": "bad",
    "clear aayiduchu": "cleared", "ippo thaan": "just now", "ippo": "now",
    "innum": "still", "adi pattuduchu": "injured", "maram": "tree",
    "kitta": "near", "pakkam": "near", "aruge": "near", "munnadi": "ago",
    "mani neram": "hour(s)", "nimisham": "minute(s)", "ara mani": "half an hour",
    "aachu": "has passed", "aayiduchu": "happened", "aagiduchu": "happened",
    # Tamil script -> English gloss
    "தண்ணீர்": "water", "வெள்ளம்": "flood", "மழை": "rain", "பள்ளம்": "pothole",
    "குழி": "pothole", "மேம்பாலம்": "flyover", "பாலம்": "bridge", "விபத்து": "accident",
    "போக்குவரத்து": "traffic", "நெரிசல்": "congestion", "பேருந்து": "bus", "பஸ்": "bus",
    "மெட்ரோ": "metro", "ரயில்": "train", "மூடல்": "closed", "ரத்து": "cancelled",
    "தாமதம்": "delay", "கூட்டம்": "crowd", "நடைபாதை": "footpath", "சிக்னல்": "signal",
    "மரம்": "tree", "காயம்": "injury", "ஆம்புலன்ஸ்": "ambulance", "பழுது": "breakdown",
    "கோளாறு": "fault", "தேங்கி": "stagnant", "அருகே": "near", "பக்கம்": "near",
    "வரவில்லை": "not coming", "சாலை": "road", "சரியானது": "resolved", "திறக்கப்பட்டது": "reopened",
}

_RESOLVED_CUE_RE = re.compile(r"cleared|reopened|resolved|back\s*to\s*normal|clear\s*aayiduchu|ippo\s*clear|சரியானது|திறக்கப்ப", re.I)
_ONGOING_CUE_RE = re.compile(r"\bstill\b|ongoing|right\s*now|currently|stuck|not\s*moving|nikkudhu|nikkuthu|thengi|varala|innum|ippavum|நிற்க|தேங்கி|வரவில்லை", re.I)


def _format_minutes(mins: int) -> str:
    if mins < 60:
        return f"about {mins} min ago"
    if mins % 60 == 0:
        h = mins // 60
        return f"about {h} hour{'s' if h != 1 else ''} ago"
    return f"about {mins // 60}h {mins % 60}m ago"


def translit_mobility_words(text: str) -> list[str]:
    """Tamil transport words written in English letters ("koottam" -> "கூட்டம்")."""
    table = places.translit()["roman_to_mobility_word"]
    return list(dict.fromkeys(table[w] for w in re.findall(r"[a-z]+", (text or "").lower()) if w in table))


def _place(text, gaz):
    hit = gaz.match(text, fuzzy=False) if gaz is not None else None
    return (hit or places.find(text, near_names(text)) or {}).get("name")


_ORDER = ("accident", "waterlogging", "closure", "diversion", "pothole", "tree", "signal", "breakdown", "cancel", "delay", "crowd", "footpath", "traffic", "injury")
_TRANSIT = ("delay", "cancel", "crowd", "breakdown", "accident")


def interpret_to_english(text: str, gaz: Any = None) -> dict[str, Any]:
    """Rough English for a Tamil or Tanglish text, made from word lists. It can be wrong, so only the tester page shows it."""
    raw = (text or "").strip()
    lang, concepts = detect_language(raw), _concept_set(raw)
    res = {"original": raw, "language": lang, "english": raw, "place": None, "issues": [], "route_no": None, "status": "unknown", "minutes_ago": None, "gloss": {}, "method": "original text"}
    if lang == UNKNOWN_LANG:
        return {**res, "english": "Not known language (only English, Tamil and Tanglish are read by these rules).", "method": "none"}
    if lang != "english":
        for w in translit_mobility_words(raw):
            concepts |= _concept_set(w)
    name, mins = _place(raw, gaz), extract_minutes_ago(raw)
    status = "resolved" if _RESOLVED_CUE_RE.search(raw) else "ongoing" if _ONGOING_CUE_RE.search(raw) else "unknown"
    route = places.route_in(raw, places.stops_in(raw))
    issues = [k for k in _ORDER if k in concepts]
    res.update(place=name, issues=issues, route_no=route, status=status, minutes_ago=mins)
    if lang == "english":
        return res
    low = unicodedata.normalize("NFC", raw).lower()
    res["gloss"] = gloss = {k: v for k, v in _WORD_GLOSS.items() if re.search(rf"(?<![\w\u0b80-\u0bff]){re.escape(k)}", low)}
    if issues:
        said = ", ".join(_CONCEPT_EN[k] for k in issues[:3])
        services = [s for s in ("bus", "metro", "train") if s in concepts]
        if route:
            said = f"MTC bus route {route} {said}" if issues[0] in _TRANSIT else f"{said} (MTC route {route})"
        elif len(services) == 1 and issues[0] in _TRANSIT:
            said = f"{services[0]} {said}"
        parts = [said[0].upper() + said[1:]] + ["due to rain"] * ("rain" in concepts) + [f"near {name}"] * bool(name) + ([f"({_format_minutes(mins)})"] if mins is not None else [])
        parts += {"resolved": ["- now cleared"], "ongoing": ["- ongoing"]}.get(status, [])
        return {**res, "english": " ".join(parts) + ".", "method": "word rules"}
    if gloss:
        return {**res, "english": f"Some words{f' (mentions {name})' if name else ''}: " + ", ".join(f"{k} = {v}" for k, v in list(gloss.items())[:8]) + ".", "method": "single words"}
    return {**res, "english": "The word lists know none of these words.", "method": "none"}
