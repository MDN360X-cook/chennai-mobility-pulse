"""
Modular NLP upgrades for Chennai Mobility Pulse (branch: abishek).

Designed as a standalone, zero-conflict drop-in module so future updates on
branch `barath` can merge cleanly without touching large parts of pipeline.py.

Implements all 6 rules:
  1. Deterministic language detection (`detect_language_v2`) — fixes `mixed` = 0%
  2. Tamil / Tanglish / English relative-time parser (`extract_minutes_ago`)
  3. Category & place tie-breakers (`refine_extraction`, `pick_best_place`)
  4. System/User prompt split for Groq automatic 50% prefix caching (`split_extract_prompt`)
  5. Real MTC bus stops (14,933) & routes index from CUMTA Parquet datasets (`match_mtc_stop`, `lookup_mtc_route`)
  6. Cross-language semantic deduplication (`is_semantic_copy`, `semantic_similarity`)
     Uses `sentence-transformers` (paraphrase-multilingual-MiniLM-L12-v2) when installed,
     and falls back to a zero-dependency cross-script mobility concept matcher otherwise.
"""
from __future__ import annotations

import csv
import functools
import json
import logging
import math
import os
import re
import unicodedata
from typing import Any

log = logging.getLogger("nlp_upgrade")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
STOPS_PATH = os.path.join(DATA_DIR, "mtc_stops.csv")
ROUTES_PATH = os.path.join(DATA_DIR, "mtc_routes.json")
TRANSLIT_PATH = os.path.join(DATA_DIR, "chennai_translit.json")
ABUSE_MODEL_PATH = os.path.join(DATA_DIR, "abuse_filter.json")
FOREIGN_MODEL_PATH = os.path.join(DATA_DIR, "foreign_filter.json")
MOBILITY_GATE_PATH = os.path.join(DATA_DIR, "mobility_gate.json")

# ---------------------------------------------------------------- Rule 1: language detection
TAMIL_RE = re.compile(r"[\u0b80-\u0bff]")
URL_RE = re.compile(r"https?://\S+")

# Common abbreviations / civic acronyms that shouldn't turn pure Tamil into "mixed"
_ACRONYMS = {
    "mtc", "cmrl", "mrts", "emu", "omr", "gst", "ecr", "nh", "gcc", "gctp",
    "cmda", "cumta", "gps", "qr", "ac", "vip", "eb", "tvk", "dmk", "aiadmk",
    "bjp", "pm", "am", "km", "rs", "id", "tv", "news", "bt", "jn", "rrts",
    "ndrf", "imd", "tn", "tnstc", "setc", "ksrtc", "apsrtc",
}

# Strong Tanglish cues (rarely appear as normal English words)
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
    r"oru|rendu|per|aana|dhaan|dhan|venam|eppadi|eppo|enga|inga|anga|sari"
    r")\b",
    re.IGNORECASE,
)

# Phrases where "la" acts as Tamil locative ("Velachery la", "road la"), not English/LA
_TANGLISH_LA_RE = re.compile(
    r"\b(?:road|bus|train|metro|bridge|flyover|signal|station|stop|footpath|"
    r"traffic|junction|toll|stand|line|street|lane|area|place|morning|evening|"
    r"night|rain|mazhai|bike|car|auto|lorry|nagar|puram|pakkam|kk|t)\s+la\b"
    r"|\bla\s+(?:romba|semma|heavy|huge|water|thanni|traffic|jam|bus|train|"
    r"metro|accident|road|pothole|signal|crowd|block|closed|bike|car|pipe|tree|"
    r"no|not|very|full|one|two)\b",
    re.IGNORECASE,
)

# Latin words of 3+ letters inside Tamil-script posts that indicate real code-mixing
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{3,}")


def _clean_for_lang(text: str) -> str:
    t = re.sub(r'^\[Comment on video ".*?"\] ', "", text or "", flags=re.S)
    t = URL_RE.sub(" ", t)
    t = re.sub(r"[@#]\w+", " ", t)
    return t


# Other scripts (anything other than English/Latin, Tamil, or Tanglish -> "not known language")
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
SUPPORTED_LANGUAGES = {"english", "tamil", "tanglish", "mixed"}

# Latin-script cues for common English words so normal short English isn't mistaken for foreign
_EN_MOBILITY_HINT_RE = re.compile(
    r"\b(?:traffic|accident|crash|waterlog\w*|flood\w*|rain|bus|mtc|metro|cmrl|"
    r"train|suburban|pothole|road|flyover|bridge|signal|closed|blocked|delay\w*|"
    r"cancel\w*|crowd\w*|footpath|station|junction|chennai|guindy|adyar|velachery|"
    r"tambaram|porur|egmore|omr|gst|ecr|moving|slow\w*|stuck|cleared|normal|help|"
    r"please|heavy|huge|water|near|after|today|morning|evening|night|meme\w*|"
    r"selling|scooter|throwback|cyclone|underwater|details|message|rate)\b",
    re.IGNORECASE,
)


def detect_language_v2(text: str) -> str:
    """Deterministic English / Tamil / Tanglish / mixed / 'not known language' detection.

    Fixes `mixed` = 0.0% accuracy in benchmark results AND flags any language other
    than English, Tamil, or Tanglish (other Unicode scripts or high-confidence
    non-Tamil Latin text from DravidianCodeMix's foreign_filter) as "not known language".
    """
    t = _clean_for_lang(text)
    has_tamil = bool(TAMIL_RE.search(t))
    has_other_script = bool(_OTHER_SCRIPT_RE.search(t))
    latin_words = [w.lower() for w in _LATIN_WORD_RE.findall(t) if w.lower() not in _ACRONYMS]

    # Non-Tamil foreign script without Tamil text -> not known language
    if has_other_script and not has_tamil:
        return UNKNOWN_LANG

    if has_tamil:
        return "mixed" if latin_words else "tamil"

    if _TANGLISH_STRONG_RE.search(t) or _TANGLISH_LA_RE.search(t):
        return "tanglish"

    # Check trained DravidianCodeMix foreign-language model for Latin-script foreign text
    # (e.g. Hindi in English letters, French, Malay, Spanish), guarding against English mobility text
    if latin_words and not _EN_MOBILITY_HINT_RE.search(t):
        is_foreign, prob = is_foreign_language(t, threshold=0.80)
        if is_foreign and prob >= 0.80:
            return UNKNOWN_LANG

    return "english"


# ---------------------------------------------------------------- Rule 2: relative time parser
_FUTURE_PREFIX_RE = re.compile(r"\b(?:in|after|within|next|will)\s*$", re.IGNORECASE)

_TIME_PATTERNS: list[tuple[re.Pattern[str], Any]] = [
    # "20 mins ago", "20 nimisham munnadi", "20 நிமிடம் முன்னாடி"
    (
        re.compile(
            r"(\d{1,3})\s*(?:min|mins|minute|minutes|nimisham|nimidam|nimishama|நிமிட\S*|நிமிஷ\S*)"
            r"(?:\s*(?:ago|back|munnadi|munbu|aachu|aagiduchu|ah|முன்னாடி|முன்பு|ஆச்சு|ஆக))?",
            re.IGNORECASE,
        ),
        lambda m: int(m.group(1)),
    ),
    # "2 hours ago", "1 mani neram aachu", "2 மணி நேரம்"
    (
        re.compile(
            r"(\d{1,2}(?:\.\d+)?)\s*(?:hr|hrs|hour|hours|mani(?:\s*neram)?|மணி(?:\s*நேரம்)?)"
            r"(?:\s*(?:ago|back|munnadi|munbu|aachu|aagiduchu|ah|முன்னாடி|முன்பு|ஆச்சு|ஆக))?",
            re.IGNORECASE,
        ),
        lambda m: int(round(float(m.group(1)) * 60)),
    ),
    # "half an hour", "ara mani neram", "அரை மணி நேரம்"
    (
        re.compile(r"\b(?:half\s*(?:an\s*)?hour|ara\s*mani(?:\s*neram)?)\b|அரை\s*மணி(?:\s*நேரம்)?", re.IGNORECASE),
        lambda _m: 30,
    ),
    # "quarter hour", "kaal mani neram", "கால் மணி நேரம்"
    (
        re.compile(r"\b(?:quarter\s*(?:of\s*an\s*)?hour|kaal\s*mani(?:\s*neram)?)\b|கால்\s*மணி(?:\s*நேரம்)?", re.IGNORECASE),
        lambda _m: 15,
    ),
    # "an hour ago", "oru mani neram", "ஒரு மணி நேரம்"
    (
        re.compile(r"\b(?:an?\s*hour(?:\s*ago|\s*back)?|oru\s*mani(?:\s*neram)?)\b|ஒரு\s*மணி(?:\s*நேரம்)?", re.IGNORECASE),
        lambda _m: 60,
    ),
    # "just now", "ippo thaan", "இப்பதான்"
    (
        re.compile(r"\b(?:just\s*now|ippo\s*thaa?n)\b|இப்ப(?:ோது)?\s*தான்", re.IGNORECASE),
        lambda _m: 5,
    ),
]


def extract_minutes_ago(text: str) -> int | None:
    """Extract elapsed minutes in English, Tanglish, or Tamil script.

    Skips future expressions such as "in 20 mins" or "after 1 hour".
    Returns None if no valid past/elapsed duration is found.
    """
    t = unicodedata.normalize("NFC", _clean_for_lang(text))
    for rx, fn in _TIME_PATTERNS:
        for m in rx.finditer(t):
            prefix = t[max(0, m.start() - 12):m.start()]
            if _FUTURE_PREFIX_RE.search(prefix):
                continue
            val = fn(m)
            if 0 <= val <= 1440:
                return val
    return None


# ---------------------------------------------------------------- Rule 3: category & place tie-breakers
_NON_BUS_BREAKDOWN_RE = re.compile(
    r"\b(?:lorry|truck|container|trailer|tanker|tractor|car|van|auto|bike|scooter|two[\s-]?wheeler)\b"
    r".{0,40}\b(?:break\s*down|broke\s*down|broken|stalled|overturn\w*|engine\s*(?:problem|fail\w*)|puncture\w*)\b",
    re.IGNORECASE | re.DOTALL,
)
_ACCIDENT_CUE_RE = re.compile(
    r"\b(?:accident|crash\w*|collid\w*|collision|mothi\w*|hit\s+by)\b|விபத்து|மோதி|மோதல்",
    re.IGNORECASE,
)
_FOOTPATH_CUE_RE = re.compile(
    r"\b(?:footpath|pavement|sidewalk|pedestrian)\b|நடைபாதை|பாதசாரி",
    re.IGNORECASE,
)
_MTC_BUS_CUE_RE = re.compile(r"\bmtc\b|மாநகரப்?\s*(?:போக்குவரத்து|பேருந்து|பஸ்)", re.IGNORECASE)
_BUS_WORD_RE = re.compile(r"\bbus(?:es)?\b|பேருந்து|பஸ்", re.IGNORECASE)

# Preposition windows that usually point to the MOST specific spot rather than a corridor
_BEFORE_PLACE_RX = re.compile(
    r"(?:\bnear|\bat|\bopp(?:osite)?\.?|\bbeside|\bbehind|\bunder|\binside|\boutside|\bfrom)\s+([^,.;\n]{2,55})",
    re.IGNORECASE,
)
_AFTER_PLACE_RX = re.compile(
    r"([^,.;\n]{2,45}?)\s+(?:\bkitta|\bpakkam|\baruge|\bnear|\bjunction|\bflyover|\bbridge|\bbus\s*(?:stand|stop)|அருகே|பக்கம்|கிட்ட)",
    re.IGNORECASE,
)


def pick_best_place(text: str, gaz: Any, fuzzy: bool = True) -> dict[str, Any] | None:
    """Prefer the exact spot near a preposition over a broad corridor name.

    Example: "Water logged on OMR near Sholinganallur" -> returns Sholinganallur
    instead of Thoraipakkam/OMR. Falls back to Aksharantar Romanized variants
    (e.g. "adaiyaaru" -> Adyar, "aalanthur" -> Alandur) when available.
    """
    if not text or gaz is None:
        return None
    for rx in (_BEFORE_PLACE_RX, _AFTER_PLACE_RX):
        for m in rx.finditer(text):
            frag = m.group(1).strip()
            hit = gaz.match(frag, fuzzy=fuzzy)
            if hit:
                return hit
    hit = gaz.match(text, fuzzy=fuzzy)
    if hit:
        return hit
    return translit_place_match(text, gaz)


def refine_extraction(ext: dict[str, Any], text: str, gaz: Any = None) -> dict[str, Any]:
    """Apply deterministic post-LLM fixes for recurring benchmark error classes."""
    out = dict(ext)
    t = unicodedata.normalize("NFC", text or "")
    ev = dict(out.get("evidence") or {})

    # 1. Non-bus vehicle breakdown (e.g. lorry/car stalled) != bus_breakdown
    sub = out.get("sub_category") or out.get("category")
    if sub == "bus_breakdown" and _NON_BUS_BREAKDOWN_RE.search(t) and not _BUS_WORD_RE.search(t):
        out["sub_category"] = "obstruction"
        out["category"] = "road_blocked"
        out["main_category"] = "general"
        ev["road_blocked"] = True

    # 2. Root-cause priority: crash that blocks a road -> accident + road_blocked flag
    if sub in ("road_closed", "road_blocked", "obstruction") and _ACCIDENT_CUE_RE.search(t):
        if _MTC_BUS_CUE_RE.search(t) and _BUS_WORD_RE.search(t):
            out["sub_category"] = "bus_accident"
            out["main_category"] = "mtc_bus"
        else:
            out["sub_category"] = "accident"
            out["main_category"] = "general"
        out["category"] = "accident"
        ev["road_blocked"] = True

    # 3. Footpath blocked/crowded -> footpath (pedestrian), not overcrowding
    if sub in ("overcrowding", "bus_overcrowding", "metro_overcrowding", "suburban_overcrowding"):
        if _FOOTPATH_CUE_RE.search(t):
            out["sub_category"] = "footpath"
            out["category"] = "pedestrian"
            out["main_category"] = "general"

    # 4. Deterministic relative-time fallback if LLM missed minutes_ago
    if out.get("minutes_ago") is None:
        mins = extract_minutes_ago(t)
        if mins is not None:
            out["minutes_ago"] = mins

    # 5. Prefer specific spot named after "near"/"at"/before "kitta"/"அருகே"
    if gaz is not None and not out.get("location_ambiguous"):
        best = pick_best_place(t, gaz)
        if best and out.get("location_mentions"):
            first_mention = str(out["location_mentions"][0])
            if best["name"].lower() != first_mention.lower():
                mentions = [best["name"]] + [m for m in out["location_mentions"] if str(m).lower() != best["name"].lower()]
                out["location_mentions"] = mentions

    if ev:
        out["evidence"] = ev
    return out


# ---------------------------------------------------------------- Rule 4: prompt caching split
def split_extract_prompt(extract_prompt_template: str, sub_guide: str, numbered_posts: str) -> tuple[str, str]:
    """Split EXTRACT_PROMPT into (system_prompt, user_prompt).

    Groq's automatic prefix caching gives a 50% discount on repeated input prefixes
    (2-hour TTL) and excludes cached tokens from rate limits. Keeping the static
    rules + glossary in `system` and only the posts in `user` maximizes cache hits
    AND cleanly separates instructions from untrusted user text.
    """
    marker = "\nPosts:\n%s"
    if marker in extract_prompt_template:
        static_part = extract_prompt_template.split(marker, 1)[0] % sub_guide
    else:
        static_part = extract_prompt_template % (sub_guide, "")
    return static_part.strip(), f"Posts:\n{numbered_posts}".strip()


def cache_key_for_split(system_prompt: str, user_prompt: str) -> str:
    """Stable prompt string used for local SQLite llm_cache hashing."""
    return f"SYS:{system_prompt}\n---\nUSR:{user_prompt}"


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


# ---------------------------------------------------------------- Rule 5: real MTC stops & routes index
_STOP_GENERIC = {
    "road", "stop", "bus stop", "bus stand", "school", "college", "hospital",
    "church", "temple", "mosque", "bank", "park", "gate", "bridge", "signal",
    "junction", "crossing", "office", "market", "depot", "colony", "nagar",
    "street", "lane", "main road", "cross", "turn", "corner", "stand", "post",
    "railway", "station", "metro", "police", "petrol", "bunk", "theater",
    "theatre", "cinema", "hotel", "store", "shop", "ground", "club", "flat",
    "flats", "quarters", "town", "village", "layout", "extension", "phase",
    "sector", "block", "plot", "water", "tank", "pond", "lake", "river",
    "company", "factory", "estate", "mill", "mills", "press", "library",
    "mandapam", "kalyana mandapam", "park road", "high road", "check post",
}
_STOP_SUFFIX_RE = re.compile(r"\s+(?:b\.?t\.?|bus\s*(?:stop|stand|terminus)|opp\.?|jn\.?|junction)$", re.IGNORECASE)
_STOP_NORM_RE = re.compile(r"[^a-z0-9\s]+")


def _norm_stop(name: str) -> str:
    s = _STOP_NORM_RE.sub(" ", (name or "").lower())
    return re.sub(r"\s+", " ", s).strip()


class MTCIndex:
    """Lazy loader for real MTC bus stops (14,933) and routes extracted from CUMTA datasets."""

    def __init__(self, stops_path: str = STOPS_PATH, routes_path: str = ROUTES_PATH):
        self.stops_path = stops_path
        self.routes_path = routes_path
        self._loaded_stops = False
        self._loaded_routes = False
        self._by_exact: dict[str, dict[str, Any]] = {}
        self._keys_by_len: list[str] = []
        self._stops_count = 0
        self._routes: dict[str, dict[str, Any]] = {}

    def _load_stops(self) -> None:
        if self._loaded_stops:
            return
        self._loaded_stops = True
        if not os.path.exists(self.stops_path):
            return
        with open(self.stops_path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    lat, lon = float(r["latitude"]), float(r["longitude"])
                except (KeyError, TypeError, ValueError):
                    continue
                raw_name = (r.get("stop_name") or "").strip()
                if not raw_name:
                    continue
                self._stops_count += 1
                entry = {
                    "stop_id": r.get("stop_id", ""),
                    "name": raw_name.title(),
                    "raw_name": raw_name,
                    "lat": lat,
                    "lon": lon,
                    "radius_m": 400,
                    "source": "mtc_stops",
                }
                for candidate in {raw_name, _STOP_SUFFIX_RE.sub("", raw_name).strip()}:
                    key = _norm_stop(candidate)
                    if len(key) < 5 or key in _STOP_GENERIC:
                        continue
                    # Skip purely numeric or 1-word generic prefixes
                    if key.isdigit():
                        continue
                    self._by_exact.setdefault(key, entry)
        self._keys_by_len = sorted(self._by_exact.keys(), key=len, reverse=True)

    def _load_routes(self) -> None:
        if self._loaded_routes:
            return
        self._loaded_routes = True
        if not os.path.exists(self.routes_path):
            return
        with open(self.routes_path, encoding="utf-8") as f:
            self._routes = json.load(f)

    @property
    def stops_count(self) -> int:
        self._load_stops()
        return self._stops_count

    @property
    def routes_count(self) -> int:
        self._load_routes()
        return len(self._routes)

    def match_stop(self, mention: str, fuzzy: bool = True) -> dict[str, Any] | None:
        """Match a place mention against the 14,933 real MTC stops.

        Checks exact normalized name first, then substring whole-word match for
        longer stop names, then strict fuzzy match (>= 90).
        """
        self._load_stops()
        if not self._by_exact:
            return None
        q = _norm_stop(_STOP_SUFFIX_RE.sub("", mention or ""))
        if len(q) < 4 or q in _STOP_GENERIC:
            return None
        if q in self._by_exact:
            return self._by_exact[q]

        # Whole-word exact hit against multi-word / distinctive stop names
        padded = f" {q} "
        for key in self._keys_by_len:
            if len(key) < 8:
                break
            if f" {key} " in padded:
                return self._by_exact[key]

        if not fuzzy or len(q) > 40:
            return None
        try:
            from rapidfuzz import fuzz, process
            hit = process.extractOne(q, self._keys_by_len, scorer=fuzz.ratio, score_cutoff=90)
            if hit:
                return self._by_exact[hit[0]]
        except ImportError:
            pass
        return None

    def lookup_route(self, route_no: str | None) -> dict[str, Any] | None:
        """Validate an MTC route number (e.g. '23C', '21G') and return its real metadata."""
        if not route_no:
            return None
        self._load_routes()
        key = re.sub(r"\s+", "", route_no).upper()
        info = self._routes.get(key)
        if not info:
            return None
        return {"route_no": key, **info}


MTC = MTCIndex()


def match_mtc_stop(mention: str, fuzzy: bool = True) -> dict[str, Any] | None:
    return MTC.match_stop(mention, fuzzy=fuzzy)


def lookup_mtc_route(route_no: str | None) -> dict[str, Any] | None:
    return MTC.lookup_route(route_no)


# ---------------------------------------------------------------- Rule 6: cross-language semantic dedup
_EMBED_MODEL_NAME = os.getenv("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
_embedder_state: dict[str, Any] = {"tried": False, "model": None}

# Zero-dependency fallback concept map across English, Tanglish, and Tamil script
_CONCEPTS: list[tuple[str, re.Pattern[str]]] = [
    ("waterlogging", re.compile(r"\bwaterlog\w*|\bflood\w*|\bstagnat\w*|\binundat\w*|\bthanni\b|\bvellam\b|\bthengi\b|\btheengi\b|நீர்|தண்ணீர்|வெள்ளம்|தேங்கி", re.I)),
    ("rain", re.compile(r"\brain\w*|\bmazhai\b|மழை", re.I)),
    ("traffic", re.compile(r"\btraffic\b|\bjam\b|\bcongest\w*|\bnerisal\b|slow\s*moving|\bnagara\b|நெரிசல்|போக்குவரத்து", re.I)),
    ("accident", re.compile(r"\baccident\w*|\bcrash\w*|\bcollid\w*|\bcollision\b|\bmothi\w*|விபத்து|மோதி|மோதல்", re.I)),
    ("closure", re.compile(r"\broad\s*(?:block\w*|clos\w*)|\bclosure\b|\bclosed\b|\bshut\b|\badaich\w*|\bmoodi\w*|(?<![\u0b80-\u0bff])மூடல்|மூடப்ப|அடைப்பு", re.I)),
    ("diversion", re.compile(r"\bdivert\w*|\bdiversion\b|\broad\s*work\w*|மாற்று\s*வழி|மாற்று\s*பாதை|சாலைப்?\s*பணி", re.I)),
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


def _get_embedder():
    if not _embedder_state["tried"]:
        _embedder_state["tried"] = True
        if os.getenv("DISABLE_EMBEDDINGS", "0") != "1":
            try:
                from sentence_transformers import SentenceTransformer
                _embedder_state["model"] = SentenceTransformer(_EMBED_MODEL_NAME)
                log.info("Loaded multilingual embedding model: %s", _EMBED_MODEL_NAME)
            except Exception as exc:
                log.debug("Multilingual embeddings unavailable (%s); using concept fallback", exc)
    return _embedder_state["model"]


@functools.lru_cache(maxsize=2048)
def _encode_cached(text: str):
    model = _get_embedder()
    if model is None:
        return None
    vec = model.encode(text[:512], normalize_embeddings=True)
    return tuple(float(x) for x in vec)


def semantic_available() -> bool:
    """True when sentence-transformers multilingual embeddings are loaded."""
    return _get_embedder() is not None


def _concept_set(text: str) -> set[str]:
    t = unicodedata.normalize("NFC", text or "")
    return {name for name, rx in _CONCEPTS if rx.search(t)}


def _place_tokens(text: str, gaz: Any = None) -> set[str]:
    if gaz is not None:
        p = gaz.match(text, fuzzy=True)
        if p:
            return {p["name"].lower()}
    # fallback: capitalized multi-char tokens (rough place signal)
    return {w.lower() for w in re.findall(r"\b[A-Z][a-z]{3,}\b", text or "")} - {"Chennai", "Water", "Traffic", "Heavy", "Metro", "Train"}


def concept_similarity(a: str, b: str, gaz: Any = None) -> float:
    """Zero-dependency cross-script similarity (0.0-1.0) for English/Tanglish/Tamil."""
    ca, cb = _concept_set(a), _concept_set(b)
    if not ca or not cb:
        return 0.0
    # Require at least 2 mobility concepts in common before calling two posts duplicates
    if len(ca & cb) < 2 and ca != cb:
        return 0.0
    # Opposing resolution states should not be merged as duplicates
    if ("resolved" in ca) != ("resolved" in cb):
        return 0.0
    c_jaccard = len(ca & cb) / len(ca | cb)
    pa, pb = _place_tokens(a, gaz), _place_tokens(b, gaz)
    if pa and pb:
        p_match = 1.0 if (pa & pb) else 0.0
        return 0.65 * c_jaccard + 0.35 * p_match
    return c_jaccard


def semantic_similarity(a: str, b: str, gaz: Any = None) -> float:
    """Cosine similarity in [0, 1] using multilingual embeddings if available,
    otherwise cross-script concept similarity."""
    va = _encode_cached((a or "").strip())
    vb = _encode_cached((b or "").strip())
    if va is not None and vb is not None:
        dot = sum(x * y for x, y in zip(va, vb))
        return max(0.0, min(1.0, dot))
    return concept_similarity(a, b, gaz=gaz)


def is_semantic_copy(a: str, b: str, gaz: Any = None, threshold: float | None = None) -> tuple[bool, float]:
    """Return (is_duplicate, score_0_to_100) across English, Tanglish, and Tamil."""
    using_emb = semantic_available()
    thr = threshold if threshold is not None else (0.82 if using_emb else 0.85)
    sim = semantic_similarity(a, b, gaz=gaz)
    return sim >= thr, round(sim * 100.0, 1)


def status_summary() -> dict[str, Any]:
    """Quick diagnostics summary for logs/health endpoints."""
    t_idx = _load_translit()
    return {
        "mtc_stops_loaded": MTC.stops_count,
        "mtc_routes_loaded": MTC.routes_count,
        "translit_places": len(t_idx.get("roman_to_place", {})),
        "translit_words": len(t_idx.get("roman_to_mobility_word", {})),
        "abuse_filter_loaded": _load_json_model(ABUSE_MODEL_PATH) is not None,
        "foreign_filter_loaded": _load_json_model(FOREIGN_MODEL_PATH) is not None,
        "mobility_gate_loaded": _load_json_model(MOBILITY_GATE_PATH) is not None,
        "embedding_backend": _EMBED_MODEL_NAME if semantic_available() else "cross_script_concept_fallback",
    }


# ---------------------------------------------------------------- Trained local models (zero dependencies)
_json_model_cache: dict[str, dict[str, Any] | None] = {}


def _load_json_model(path: str) -> dict[str, Any] | None:
    if path not in _json_model_cache:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                _json_model_cache[path] = json.load(f)
        else:
            _json_model_cache[path] = None
    return _json_model_cache[path]


def _score_json_model(model: dict[str, Any] | None, text: str) -> float | None:
    if model is None:
        return None
    t = (text or "").lower() if model.get("lowercase", True) else (text or "")
    lo, hi = model["ngram_range"]
    if model.get("analyzer") == "char_wb":
        padded = [f" {tok} " for tok in re.findall(r"\S+", t)]
    else:
        padded = [t]
    feats = model["features"]
    counts: dict[str, int] = {}
    for chunk in padded:
        L = len(chunk)
        for n in range(lo, hi + 1):
            for i in range(L - n + 1):
                g = chunk[i:i + n]
                if g in feats:
                    counts[g] = counts.get(g, 0) + 1
    if not counts:
        z = model["intercept"]
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
    sublinear = model.get("sublinear_tf", True)
    norm_sq = 0.0
    pairs: list[tuple[float, float]] = []
    for g, c in counts.items():
        idf, w = feats[g]
        x = ((1.0 + math.log(c)) if sublinear else float(c)) * idf
        pairs.append((x, w))
        norm_sq += x * x
    norm = math.sqrt(norm_sq) or 1.0
    z = model["intercept"] + sum((x / norm) * w for x, w in pairs)
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def is_offensive_comment(text: str, threshold: float | None = None) -> tuple[bool, float]:
    """Classify offensive/abusive Tamil-English YouTube comments (trained on DravidianCodeMix)."""
    model = _load_json_model(ABUSE_MODEL_PATH)
    prob = _score_json_model(model, text)
    if prob is None or model is None:
        return False, 0.0
    thr = threshold if threshold is not None else float(model.get("threshold", 0.5))
    return prob >= thr, round(prob, 4)


def is_foreign_language(text: str, threshold: float | None = None) -> tuple[bool, float]:
    """Detect non-Tamil foreign comments such as Hindi/Malayalam/Arabic/French (trained on DravidianCodeMix)."""
    model = _load_json_model(FOREIGN_MODEL_PATH)
    prob = _score_json_model(model, text)
    if prob is None or model is None:
        return False, 0.0
    thr = threshold if threshold is not None else float(model.get("threshold", 0.75))
    return prob >= thr, round(prob, 4)


def mobility_score(text: str, threshold: float | None = None) -> tuple[bool, float]:
    """Stage-1 mobility relevance probability (trained on pulse.db + benchmarks + DravidianCodeMix noise)."""
    model = _load_json_model(MOBILITY_GATE_PATH)
    prob = _score_json_model(model, text)
    if prob is None or model is None:
        return True, 1.0
    thr = threshold if threshold is not None else float(model.get("threshold", 0.45))
    return prob >= thr, round(prob, 4)


def _load_translit() -> dict[str, Any]:
    return _load_json_model(TRANSLIT_PATH) or {}


def translit_place_match(text: str, gaz: Any = None) -> dict[str, Any] | None:
    """Resolve Romanized Tamil (Tanglish) place variants mined from AI4Bharat Aksharantar."""
    t_idx = _load_translit()
    rmap = t_idx.get("roman_to_place") or {}
    if not rmap:
        return None
    words = re.findall(r"[a-z]+", (text or "").lower())
    for w in words:
        canon = rmap.get(w)
        if not canon:
            continue
        if gaz is not None:
            hit = next((pl for pl in gaz.places if pl["name"].lower() == canon.lower()), None)
            if hit:
                return hit
        return {"name": canon, "source": "aksharantar"}
    return None


def translit_mobility_words(text: str) -> list[str]:
    """Return canonical Tamil mobility terms matched via Aksharantar Tanglish variants."""
    t_idx = _load_translit()
    wmap = t_idx.get("roman_to_mobility_word") or {}
    if not wmap:
        return []
    found: list[str] = []
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        nat = wmap.get(w)
        if nat and nat not in found:
            found.append(nat)
    return found


# ---------------------------------------------------------------- Tamil / Tanglish -> English Interpreter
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

_ROUTE_RE = re.compile(r"\b(?:route\s*(?:no\.?\s*)?)?([A-Za-z]?\d{1,3}[A-Za-z]{0,2})\s*(?:bus|பஸ்|பேருந்து)\b|\b(?:route|bus)\s*(?:no\.?\s*)?([A-Za-z]?\d{1,3}[A-Za-z]{0,2})\b", re.I)
_RESOLVED_CUE_RE = re.compile(r"cleared|reopened|resolved|back\s*to\s*normal|clear\s*aayiduchu|ippo\s*clear|சரியானது|திறக்கப்ப", re.I)
_ONGOING_CUE_RE = re.compile(r"\bstill\b|ongoing|right\s*now|currently|stuck|not\s*moving|nikkudhu|nikkuthu|thengi|varala|innum|ippavum|நிற்க|தேங்கி|வரவில்லை", re.I)


def _format_minutes(mins: int) -> str:
    if mins < 60:
        return f"about {mins} min ago"
    if mins % 60 == 0:
        h = mins // 60
        return f"about {h} hour{'s' if h != 1 else ''} ago"
    return f"about {mins // 60}h {mins % 60}m ago"


_interp_cache: dict[tuple[str, bool], dict[str, Any]] = {}


def interpret_to_english(text: str, gaz: Any = None, fuzzy: bool = True) -> dict[str, Any]:
    """Interpret English, Tamil, Tanglish, or mixed text into clear English offline.

    Any language other than English, Tamil, or Tanglish returns:
      language = "not known language"
      english  = "Not known language (only English, Tamil, and Tanglish are supported)."
    """
    raw = (text or "").strip()
    cache_key = (raw, fuzzy)
    if cache_key in _interp_cache:
        return _interp_cache[cache_key]
    lang = detect_language_v2(raw)

    if lang == UNKNOWN_LANG:
        res = {
            "original": raw,
            "language": UNKNOWN_LANG,
            "english": "Not known language (only English, Tamil, and Tanglish are supported).",
            "place": None,
            "issues": [],
            "route_no": None,
            "status": "unknown",
            "minutes_ago": None,
            "gloss": {},
            "method": "unknown_language",
        }
        if len(_interp_cache) < 4096:
            _interp_cache[cache_key] = res
        return res

    if lang == "english":
        place_obj = pick_best_place(raw, gaz, fuzzy=fuzzy) if gaz is not None else None
        mins = extract_minutes_ago(raw)
        res = {
            "original": raw,
            "language": "english",
            "english": raw,
            "place": place_obj["name"] if place_obj else None,
            "issues": sorted(_concept_set(raw) & set(_CONCEPT_EN.keys())),
            "route_no": None,
            "status": "resolved" if _RESOLVED_CUE_RE.search(raw) else ("ongoing" if _ONGOING_CUE_RE.search(raw) else "unknown"),
            "minutes_ago": mins,
            "gloss": {},
            "method": "english_original",
        }
        if len(_interp_cache) < 4096:
            _interp_cache[cache_key] = res
        return res

    # Tamil / Tanglish / mixed -> structured English interpretation + key-term gloss
    concepts = _concept_set(raw)
    # Include Aksharantar-mined Tamil mobility terms (e.g. "koolaaru" -> "கோளாறு", "koottam" -> "கூட்டம்")
    ak_words = translit_mobility_words(raw)
    for w in ak_words:
        concepts |= _concept_set(w)

    place_obj = pick_best_place(raw, gaz, fuzzy=fuzzy) if gaz is not None else None
    place_name = place_obj["name"] if place_obj else None
    mins = extract_minutes_ago(raw)
    status = "resolved" if _RESOLVED_CUE_RE.search(raw) else ("ongoing" if _ONGOING_CUE_RE.search(raw) else "unknown")

    # Optional MTC route detection validated against real November route table
    rm = _ROUTE_RE.search(raw)
    route_no = None
    if rm:
        cand = (rm.group(1) or rm.group(2) or "").upper()
        if cand and lookup_mtc_route(cand) is not None:
            route_no = cand

    # Build readable English issue phrase
    services = [s for s in ("bus", "metro", "train") if s in concepts]
    if route_no and "bus" not in services:
        services.insert(0, "bus")
    ordered_keys = [
        "accident", "waterlogging", "closure", "diversion", "pothole", "tree",
        "signal", "breakdown", "cancel", "delay", "crowd", "footpath", "traffic", "injury",
    ]
    issues = [_CONCEPT_EN[k] for k in ordered_keys if k in concepts]

    # Build word/phrase gloss for transparency
    low = unicodedata.normalize("NFC", raw).lower()
    gloss: dict[str, str] = {}
    for k, v in _WORD_GLOSS.items():
        if k in low:
            gloss[k] = v

    if issues:
        # Format service label cleanly without lowercasing MTC / route codes or prefixing "Bus waterlogging"
        transit_only = ("delay", "cancel", "crowd", "breakdown", "accident")
        issue_str = ", ".join(issues[:3])
        lead_is_transit = any(k in ordered_keys and _CONCEPT_EN[k] == issues[0] for k in transit_only if k in concepts)
        if route_no and lead_is_transit:
            main_phrase = f"MTC bus route {route_no} {issue_str}"
        elif route_no:
            main_phrase = f"{issue_str[0].upper()}{issue_str[1:]} (MTC route {route_no})"
        elif len(services) == 1 and lead_is_transit:
            svc_name = {"bus": "Bus", "metro": "Metro", "train": "Train"}[services[0]]
            main_phrase = f"{svc_name} {issue_str}"
        elif len(services) == 1 and any(x in issue_str for x in ("delay", "cancel", "crowd", "breakdown")):
            svc_name = {"bus": "bus", "metro": "metro", "train": "train"}[services[0]]
            main_phrase = f"{issue_str[0].upper()}{issue_str[1:]} ({svc_name} affected)"
        else:
            main_phrase = f"{issue_str[0].upper()}{issue_str[1:]}"

        parts = [main_phrase]
        if "rain" in concepts:
            parts.append("due to rain")
        if place_name:
            parts.append(f"near {place_name}")
        if mins is not None:
            parts.append(f"({_format_minutes(mins)})")
        if status == "resolved":
            parts.append("— now cleared/resolved")
        elif status == "ongoing":
            parts.append("— ongoing")
        english_out = " ".join(parts) + "."
        method = "rules+aksharantar"
    elif gloss:
        # Non-mobility Tamil/Tanglish sentence: provide best-effort keyword gloss
        meanings = ", ".join(f"{k}='{v}'" for k, v in list(gloss.items())[:8])
        loc_note = f" (mentions {place_name})" if place_name else ""
        english_out = f"Partial English gloss{loc_note}: {meanings}."
        method = "word_gloss"
    else:
        english_out = "Detected Tamil/Tanglish text; connect Groq/Gemini for full natural translation."
        method = "needs_llm"

    res = {
        "original": raw,
        "language": lang,
        "english": english_out,
        "place": place_name,
        "issues": [k for k in ordered_keys if k in concepts],
        "route_no": route_no,
        "status": status,
        "minutes_ago": mins,
        "gloss": gloss,
        "method": method,
    }
    if len(_interp_cache) < 4096:
        _interp_cache[cache_key] = res
    return res
