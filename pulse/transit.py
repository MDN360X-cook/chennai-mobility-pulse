"""
Where a bus, metro or suburban train problem is, when it is not one spot: a line, an MTC route, or the whole network.

Lines and stations come from data/transit_lines.json (built from OpenStreetMap by tools/build_transit_lines.py). Nothing is guessed: a
problem with no known place gets no coordinates, only a name such as "Beach – Tambaram", "Route 21G" or "Whole network".
"""
import json, os, re, unicodedata
import taxonomy as tx

NETWORK = "Whole network"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "transit_lines.json"), encoding="utf-8") as _f:
    DATA = json.load(_f)
LINES = {l["id"]: l for l in DATA["lines"]}

# spellings the papers use for names OpenStreetMap writes differently
_MORE = {"Chennai Beach": ["beach", "கடற்கரை"], "Chennai Central": ["central", "சென்ட்ரல்", "சென்ட்ரலில்"], "Central": ["central", "சென்ட்ரல்"],
         "Saint Thomas Mount": ["st thomas mount", "st. thomas mount", "பரங்கிமலை"], "St. Thomas Mount": ["st thomas mount", "saint thomas mount"],
         "Chengalpattu Junction": ["chengalpattu", "chengalpet"], "Arakkonam Junction": ["arakkonam"], "Gummidipundi": ["gummidipoondi", "கும்மிடிப்பூண்டி"],
         "Washermanpet": ["washermenpet"], "Kanchipuram": ["kancheepuram"], "Tiruvallur": ["thiruvallur"], "Chengalpattu": [], "Tiruttani": ["thiruttani", "திருத்தணி"],
         "Sullurupeta": ["sullurpeta", "sullurpet", "சூலூர்பேட்டை"], "Villivakkam": ["வில்லிவாக்கம்"], "Thirumayilai": ["mylapore", "மயிலாப்பூர்"],
         "Tiruninravur": ["thirunindravur", "thiruninravur"], "Chennai International Airport": ["airport", "விமான நிலையம்", "விமான நிலைய"], "Perungalattur": ["perungalathur"],
         "Thiruvallikeni": ["triplicane", "திருவல்லிக்கேணி"], "Poonamallee Bypass": ["poonamallee", "பூந்தமல்லி"], "Chromepet": ["chrompet"], "Kasturiba Nagar": ["கஸ்தூரிபா"]}
# words that mean something else unless they stand in a pair ("Beach - Tambaram") or before "station"
_GENERIC = {"beach", "கடற்கரை", "central", "fort", "park", "பூங்கா", "airport", "விமான நிலையம்", "விமான நிலைய", "lic", "high court", "tollgate", "சுங்கச்சாவடி", "light house",
            "government estate", "poonamallee", "பூந்தமல்லி", "mylapore", "மயிலாப்பூர்", "சென்ட்ரல்"}
_JOIN = re.compile(r"^\s*(jn\.?|junction|station|ரயில் ?நிலைய\S*)?\s*(-|–|—|/|↔|to|and|மற்றும்|முதல்|,)\s*(chennai\s+|சென்னை\s+)?$", re.I)
_STATION_NEXT = re.compile(r"^\s*(jn\.?|junction)?\s*(metro|mrts|railway|suburban)?\s*(station|stn|ரயில் ?நிலைய|நிலைய|மெட்ரோ)", re.I)
_NAMED = [("metro_blue", r"blue line|corridor[ -]*(1|i)\b|நீல (வழி|லைன்)"), ("metro_green", r"green line|corridor[ -]*(2|ii)\b|பச்சை (வழி|லைன்)"),
          ("metro_yellow", r"yellow line|corridor[ -]*(4|iv)\b|மஞ்சள் (வழி|லைன்)"), ("mrts", r"\bmrts\b|பறக்கும் ?ரயில்")]
_ROUTE = [re.compile(r"\b(?:route|bus|பஸ்|பேருந்து|தடம்)\s*(?:no\.?|number|எண்)?\s*[:#]?\s*([A-Za-z]?\d{1,3}[A-Za-z]{0,2})\b(?!\s*(?:min|hour|hr|people|km|passeng|injur|%|\.\d))", re.I),
          re.compile(r"\b([A-Za-z]\d{1,3}[A-Za-z]?|\d{1,3}[A-Za-z]{1,2})\s*(?:bus|buses|route|service|பஸ்|பேருந்து|வழித்தட)", re.I)]
_NOT_ROUTE = re.compile(r"^\d+(st|nd|rd|th|am|pm|km|m|hr|rs|cr|ac|l)$", re.I)
CHENNAI = re.compile(r"chennai|சென்னை", re.I)
OTHER_CITY = re.compile(r"bengaluru|bangalore|mumbai|delhi|kolkata|hyderabad|\bpune\b|kochi|coimbatore|gurugram|ahmedabad|nagpur|lucknow|noida|kanpur|patna|jaipur|bhopal|indore|"
                        r"(pink|magenta|aqua|purple|violet) line|பெங்களூர|மும்பை|டெல்லி|தில்லி|கொல்கத்தா|ஹைதராபாத்|ஐதராபாத்|கொச்சி|கோவை|கோயம்புத்தூர்|பிங்க்", re.I)

def tidy(text):
    """One spelling for the same Tamil letters: vowel signs may come in one piece or two (ோ), and Dinamani writes ர் as ா + ். Without
    this no pattern matches such a headline."""
    return unicodedata.normalize("NFC", text or "").replace("ா்", "ர்")

def _names():
    out = []
    for l in LINES.values():
        for where in ("stations", "branch"):
            for s in l[where]:
                al = {s["en"].lower(), re.sub(r"^chennai | junction$", "", s["en"], flags=re.I).lower(), *(a.lower() for a in _MORE.get(s["en"], []))}
                if s["ta"]:
                    al |= {s["ta"], re.sub(r"^சென்னை | சந்திப்பு$", "", s["ta"])}
                out.append((l["id"], where, s, al))
    return out

def setup(alias_rx, places=()):
    """Compile the station names. Tamil names OpenStreetMap lacks are taken from our own place list when it has the same name."""
    global _STATIONS
    tamil = {}
    for p in places:
        for a in p["aliases"]:
            if re.search(r"[஀-௿]", a):
                tamil.setdefault(p["name"].lower(), []).append(a)
    _STATIONS = [(lid, where, s, [(a, alias_rx(a)) for a in {tidy(a) for a in al | set(tamil.get(s["en"].lower(), []))}]) for lid, where, s, al in _names()]

_STATIONS = []

def stations_in(text, main):
    """-> [(start, end, {line id: (where, station)})] in reading order: the stations of this service the text names."""
    # "Chennai - Arakkonam" on the west line means Central
    t = re.sub(r"(சென்னை|chennai)(?=\s*[-–—]\s*(அரக்கோண|arakkonam|திருவள்ளூர|th?iruvallur|திருத்தணி|th?iruttani))",
               lambda m: "சென்ட்ரல்" if m[1] == "சென்னை" else "central", tidy(text).lower())
    hits = {}
    for lid, where, s, names in _STATIONS:
        if LINES[lid]["main"] != main:
            continue
        for a, rx in names:
            for m in rx.finditer(t):
                k = m.start()
                if k not in hits or m.end() > hits[k][0]:
                    hits[k] = [m.end(), {}, a]
                if m.end() == hits[k][0]:
                    hits[k][1][lid] = (where, s)
    out, last = [], -1
    for k in sorted(hits):
        end, on, a = hits[k]
        end += len(re.match(r"[\u0b80-\u0bff]*", t[end:])[0])           # Tamil case endings: அரக்கோணத்தில் is still Arakkonam
        if k < last:
            continue                                      # inside a longer name already taken
        out.append([k, end, on, a in _GENERIC]); last = end
    keep = []
    for i, (k, end, on, generic) in enumerate(out):
        paired = i + 1 < len(out) and _JOIN.match(t[end:out[i + 1][0]]) or i and _JOIN.match(t[out[i - 1][1]:k])
        chennai = t[max(0, k - 8):k].strip() in ("chennai", "சென்னை") and "beach" in t[k:end]
        if not generic or paired or chennai or _STATION_NEXT.match(t[end:end + 30]):
            keep.append((k, end, on))
    return keep, t

def route_no(text):
    for rx in _ROUTE:
        for m in rx.finditer(tidy(text)):
            n = m[1].upper()
            if not _NOT_ROUTE.match(n) and (rx is _ROUTE[1] or re.search(r"[A-Z]", n) or re.search(r"route|no\.?|number|எண்|தடம்", m[0], re.I)):
                return n
    return None

def about_chennai(text, main, local=False):
    """A transit post is about Chennai when it says so, comes from a Chennai city feed, or names something only Chennai has. In Tamil,
    "suburban train" is Chennai's: no other city in Tamil Nadu has one."""
    t = tidy(text)
    if CHENNAI.search(t) or re.search(r"\bmtc\b|மாநகரப்? ?(பேருந்து|பஸ்|போக்குவரத்து)|\bcmrl\b", t, re.I):
        return True
    if main in ("metro", "suburban") and stations_in(t, main)[0]:
        return not OTHER_CITY.search(t)
    if OTHER_CITY.search(t):
        return False
    return local or main == "suburban" and bool(re.search(r"புறநகர்|மின்சார ?ரயில்|பறக்கும் ?ரயில்|southern railway.*\bemu\b|\bemu\b.*southern railway", t, re.I | re.S))

def _short(s):
    return re.sub(r"^Chennai (?=Beach|Fort|Park|Egmore|Chetpet)| Junction$", "", s["en"])

def locate(text, main, place=None, local=False):
    """-> {scope, line_id, route_no, from_stop, to_stop, place, lat, lon, radius_m}, or None when neither a place, a line, a route nor
    Chennai's network is named. `place` is what our own place list found in the text."""
    out = dict(scope="point", line_id=None, route_no=None, from_stop=None, to_stop=None, place=None, lat=None, lon=None, radius_m=None)
    if main == "mtc_bus":
        out["route_no"] = route_no(text)
    else:
        found, t = stations_in(text, main)
        pair = None
        for i in range(len(found) - 1):
            j = i
            while j + 1 < len(found) and _JOIN.match(t[found[j][1]:found[j + 1][0]]):
                j += 1
            if j > i:
                pair = (found[i], found[j]); break
        if pair:
            a, b = pair[0][2], pair[1][2]
            both = [l for l in a if l in b]
            trunk = [l for l in both if a[l][0] == b[l][0] == "stations"]
            if both and _short(a[both[0]][1]) != _short(b[both[0]][1]):
                named = next((l for l, rx in _NAMED if l in both and re.search(rx, t, re.I)), None)
                lid = named or (trunk or both)[0]
                return {**out, "scope": "line", "line_id": lid if named or trunk or len(both) == 1 else None, "from_stop": _short(a[lid][1]),
                        "to_stop": _short(b[lid][1]), "place": f"{_short(a[lid][1])} – {_short(b[lid][1])}"}
        named = next((l for l, rx in _NAMED if LINES[l]["main"] == main and re.search(rx, t, re.I)), None)
        if found:
            on = found[0][2]
            lid = named if named in on else next(iter(on))
            s = on[lid][1]
            return {**out, "line_id": lid if len(on) == 1 or named in on else None, "from_stop": _short(s), "place": _short(s), "lat": s["lat"], "lon": s["lon"], "radius_m": 600}
        if named:
            return {**out, "scope": "line", "line_id": named, "place": LINES[named]["name"].split(" (")[0]}
    if place:
        return {**out, "place": place["name"], "lat": place["lat"], "lon": place["lon"], "radius_m": place["radius_m"]}
    if out["route_no"]:
        return {**out, "scope": "route", "place": f"Route {out['route_no']}"} if about_chennai(text, main, local) or re.search(r"bus|பஸ்|பேருந்து", text, re.I) and not OTHER_CITY.search(text) else None
    if not about_chennai(text, main, local):
        return None
    return {**out, "scope": "network", "place": NETWORK}

def key(inc):
    """What two reports must share to be about the same transit problem: the train, the route, the line, the network or the stop."""
    if inc.get("train_no"):
        return "train:" + inc["train_no"]
    if inc.get("route_no"):
        return "route:" + inc["route_no"]
    # a station problem belongs to that station; a delay seen at a station belongs to its line
    if inc.get("line_id") and not re.search(r"_(station|ticket|parking|derailment)$", inc.get("sub_category") or ""):
        return "line:" + inc["line_id"]
    return "network" if inc.get("scope") == "network" else "place:" + (inc.get("place") or "")

# ---------------------------------------------------------------- a live problem, or a continuing complaint
_COMPLAINT = re.compile(r"shortage|postcard|frequency|not enough|insufficient|\b(demand|seek|urge|want|appeal|petition|request)s?\b|commuters tell|resume|restore|every ?day|daily|always|regular(ly)?|for (weeks|months)|"
                        r"பற்றாக்குறை|கோரிக்கை|வலியுறுத்த|தினமும்|போதிய|போதுமான|அடிக்கடி", re.I)

def kind_of(sub, text, said=None):
    """'service_issue' for a continuing complaint, else 'incident'. The AI's word is used when it gives a valid one."""
    if sub and sub.endswith("_low_frequency"):
        return "service_issue"
    if tx.main_of(sub) in (None, "general") or not re.search(r"_(delay|overcrowding|staff_fare|stop|station|ticket|parking)$", sub):
        return "incident"                               # a cancellation, breakdown or accident happens on a day: never a continuing complaint
    return said if said in ("incident", "service_issue") else "service_issue" if _COMPLAINT.search(tidy(text)) else "incident"
