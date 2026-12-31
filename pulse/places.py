"""
Bus stops, roads, Tamil area names, bus routes, wards and police areas, all read from files in data/ (made by import_reclaim.py).
Nothing here asks another server, so no incident's position leaves this computer.

A name is not a place until it is certain which place it is:
- general names (Toll Plaza, High Court, Market, Main Road) say nothing and are ignored;
- a name used in several places counts only when something else in the report fits exactly one of them: an area, a road, another stop or a bus route;
- a road counts only when an area or a stop beside it is named too and is close to it.
What stays uncertain is not placed.
"""
import json, math, os, re
from functools import lru_cache
import cma

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
CREDIT, CREDIT_URL = "Bus data: MTC, via reclaim.city", "https://reclaim.city/"
NEAR_M = 2500                                             # a second clue must be this close to the spot it confirms
WORD = re.compile(r"[a-z0-9]+|[\u0b80-\u0bff]+")
TAMIL = re.compile(r"[\u0b80-\u0bff]")
# a name made only of these words is used all over the city
GENERAL = set("""the of and a an at in on to by near new old main big small east west north south street st road rd salai lane cross avenue highway highways nagar colony market bazaar bazar school schools college
hospital hospitals high higher secondary court courts toll tollgate plaza gate gates bus stand stop stops depot terminus terminal station stations railway police metro train airport office post bank park temple kovil koil church mosque
masjid theatre cinema hall bridge flyover subway junction signal roundabout roundtana circle corner point company factory estate industrial village town city chennai madras tamil nadu government govt public library
lake river beach harbour port medical general private water tank petrol bunk ration shop shops hotel house houses apartments flats phase sector block 1st 2nd 3rd 4th 5th first second third fourth
central southern northern eastern western national state district collector collectorate corporation municipal panchayat union ground stadium playground garden university engineering arts science girls boys women
mall traffic bypass service link ring inner outer under over way gst omr ecr it i t""".split())
# people and gods after whom streets and nagars all over the state are named: with a general word they name no single place
COMMON = set("""gandhi nehru anna kamaraj kamarajar mgr ambedkar periyar bharathi bharathiyar rajaji indira rajiv netaji bose jeeva valluvar thiruvalluvar vivekananda lakshmi saraswathi ganesh vinayagar vinayakar pillaiyar
murugan amman mariamman perumal eswaran sivan krishna rama raja rani teachers sakthi kumaran shanthi balaji sai baba""".split())
_metres = lambda a, b, c, d: math.hypot((a - c) * 110600, (b - d) * 111320 * math.cos(math.radians(a)))


def _load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def words(text):
    return WORD.findall(re.sub(r"['’`]", "", (text or "").lower()))


def _named_words(name):
    """The words of a name, with initials before Nagar read as one: "M.K.B. Nagar" and "MKB Nagar" are both mkb + nagar."""
    w = words(name)
    n = next((i for i, x in enumerate(w) if len(x) > 1 or x.isdigit()), len(w))
    return ["".join(w[:n]), *w[n:]] if n > 1 and w[n:n + 1] == ["nagar"] else w


def general(name):
    return all(w in GENERAL or w.isdigit() or len(w) == 1 for w in _named_words(name))


def _initials(name):
    """Is this a neighbourhood called by its initials, such as MKB Nagar? One initial (T Nagar) is not enough."""
    w = _named_words(name)
    return len(w) == 2 and w[1] == "nagar" and (w[0] != words(name)[0] or bool(re.match(r"[A-Z]{2,3}\b", name)))


def needs_clue(s):
    """A name that is used in several places, here or elsewhere in Tamil Nadu, or that could be anywhere."""
    return len(s["at"]) > 1 or bool(s.get("shared")) or all(w in GENERAL or w in COMMON or len(w) == 1 for w in _named_words(s["name"]))


def nice(name):
    """PARRYS CORNER -> Parrys Corner; M.K.B.NAGAR -> MKB Nagar; names already written with small letters stay."""
    if _initials(name):
        return _named_words(name)[0].upper() + " Nagar"
    return re.sub(r"(?<![A-Za-z])[a-z]", lambda m: m[0].upper(), name.lower()) if name.isupper() else name


@lru_cache(1)
def stops():
    """name without spaces -> {"name", "at": [[lat, lon, [routes]], ...], "words"}"""
    return {"".join(words(s["name"])): {**s, "words": len(words(s["name"]))} for s in _load("bus_stops.json") if not general(s["name"])}


@lru_cache(1)
def routes():
    return _load("bus_routes.json")


@lru_cache(1)
def road_lines():
    """[name, bounding box, points] for every mapped piece of a named road"""
    raw, out = _load("roads.json"), []
    for w in raw["ways"]:
        lon, lat, pts = w[1], w[2], [(w[2] / 1e5, w[1] / 1e5)]
        for i in range(3, len(w) - 1, 2):
            lon += w[i]; lat += w[i + 1]
            pts.append((lat / 1e5, lon / 1e5))
        out.append((w[0], (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)), pts))
    return raw["names"], out


@lru_cache(1)
def roads():
    """name without spaces -> {"name", "words", "ids"}, in English, in Tamil and by its other names"""
    raw, out = _load("roads.json"), {}
    ids = [(i, n, n) for i, n in enumerate(raw["names"])] + [(int(i), raw["names"][int(i)], a) for i, v in raw["alias"].items() for a in v] + [(int(i), raw["names"][int(i)], t) for i, t in raw["ta"].items()]
    for i, name, said in ids:
        if not general(said) and len(words(said)) > 1:
            out.setdefault("".join(words(said)), {"name": name, "words": len(words(said)), "ids": set()})["ids"].add(i)
    return out


@lru_cache(1)
def _pieces():
    by = {}
    for i, _, pts in road_lines()[1]:
        by.setdefault(i, []).append(pts)
    return by


def _road_points(road):
    return [p for i in road["ids"] for pts in _pieces().get(i, ()) for p in pts]


@lru_cache(1)
def tamil_places():
    import pipeline as p
    out = {}
    for ta, v in _load("tamil_places.json").items():
        if not p.GAZ.match(ta, fuzzy=False):              # our own list wins where both have the name
            out[ta] = {"name": ta, "rx": p.alias_rx(ta), **v}
    return out


@lru_cache(1)
def translit():
    """Tanglish spellings of places and transport words, collected by Abishek from AI4Bharat Aksharantar (see data/SOURCES.md)"""
    return _load("chennai_translit.json")


# spellings that are also another word, a person's name or another town: they need a second clue
UNSURE = {"kindy", "kindi", "merina", "mallapur", "panrui"}


@lru_cache(1)
def spellings():
    """spelling -> a place of our own list, for the spellings that the list does not have: "adaiyaaru" is Adyar. They follow the same rules as
    every other name: one that a bus stop elsewhere also has, or that is used in other towns, counts only with a second clue."""
    import pipeline as p
    ours, out = {g["name"]: g for g in p.GAZ.places}, {}
    for said, name in translit()["roman_to_place"].items():
        g = ours.get(name)
        if g and len(said) >= 5 and said not in GENERAL and not p.GAZ.match(said, fuzzy=False):
            elsewhere = any(_metres(g["lat"], g["lon"], *a[:2]) > NEAR_M for a in (stops().get(said) or {"at": []})["at"])
            out[said] = {"name": name, "at": [[name, g["lat"], g["lon"]]], "radius_m": g["radius_m"], "shared": elsewhere or name in cma.SHARED or said in UNSURE}
    return out


def _spans(text, most=7):
    w = words(text)
    for n in range(min(most, len(w)), 0, -1):
        for i in range(len(w) - n + 1):
            yield i, i + n, "".join(w[i:i + n])


def _named(text, table, single=False):
    """Names of the table that are written in the text, longest first; a name inside a longer one of the same table is left out."""
    out, taken = [], []
    for a, b, k in _spans(text):
        hit = table.get(k)
        if hit and (hit["words"] > 1 and b - a > 1 or single and len(k) >= 5) and not any(a >= x and b <= y for x, y in taken):
            taken.append((a, b))
            if hit not in out:
                out.append(hit)
    return out


def stops_in(text):
    return _named(text, stops())


# ---------------------------------------------------------------- bus routes
def on_route(number):
    return routes().get((number or "").upper())


def route_in(text, near=()):
    """The bus route a text names: a number beside a word such as bus or route, or one that serves a stop named in the text.
    "5G", "S1" or "delay 114s" alone are not routes."""
    import transit
    n = transit.route_no(text)
    if n and on_route(n):
        return n
    for m in re.finditer(r"(?<![\w.])([A-Z]?\d{1,3}[A-Z]{0,3})(?![\w.])", text or ""):
        if re.search(r"[A-Z]", m[1]) and on_route(m[1]) and any(m[1] in at[2] for s in near for at in s["at"]):
            return m[1]
    return None


def timetable(number):
    r = on_route(number)
    if not r:
        return None
    return {"route": number.upper(), "from": nice(r["from"] or ""), "to": nice(r["to"] or ""), "every": r["every"], "first": r["first"], "last": r["last"], "line": r["line"], "credit": CREDIT, "credit_url": CREDIT_URL}


# ---------------------------------------------------------------- a place for a report that our own list cannot place
def _spot(name, lat, lon, kind, radius=500):
    return {"name": name[:60], "lat": lat, "lon": lon, "radius_m": radius, "kind": kind} if cma.inside(lat, lon) else None


def find(text, mentions=(), area=None):
    """-> {"name", "lat", "lon", "radius_m", "kind": "stop" | "road" | "area"} or None. The caller has checked that the report is about Chennai.
    `mentions` are the places the AI read; only those that are written in the text count. `area` is a known place (lat, lon, radius_m)."""
    import pipeline as p
    flat = "".join(words(text))
    said = [m for m in mentions if m and "".join(words(m)) and "".join(words(m)) in flat]
    st = _named(text, stops())
    for m in said:                                        # a stop of one word, such as Triplicane, counts when the AI read it as the place
        if (hit := stops().get("".join(words(m)))) and hit not in st:
            st.append(hit)
    rd = _named(text, roads())
    low = p.tr.tidy(text or "").lower()
    ta = [(n, v) for n, v in tamil_places().items() if v["rx"].search(low)] if TAMIL.search(low) else []
    ta = [(n, v) for n, v in ta if not any(n != o and n in o for o, _ in ta)]
    ta += {v["name"]: (w, v) for w in words(text) if (v := spellings().get(w))}.values()
    areas = [(area["lat"], area["lon"], max(area.get("radius_m") or 0, 1000) + 1500)] if area else []
    areas += [(g["lat"], g["lon"], max(g["radius_m"], 1000) + 1500) for g in p.GAZ.places if any(rx.search(low) for _, rx in g["rx"])]
    route = route_in(text, st)

    def fits(lat, lon, me):
        """Does something else that is named lie beside this spot?"""
        return (any(_metres(lat, lon, a, b) <= r for a, b, r in areas)
                or any(s is not me and not needs_clue(s) and _metres(lat, lon, *s["at"][0][:2]) <= NEAR_M for s in st)
                or any(n is not me and not needs_clue(v) and _metres(lat, lon, *v["at"][0][1:]) <= NEAR_M for n, v in ta))

    def on_road(r):
        beside = [q for q in _road_points(r) if fits(*q, r)]
        if beside:
            lat, lon = sum(q[0] for q in beside) / len(beside), sum(q[1] for q in beside) / len(beside)
            if max(_metres(lat, lon, *q) for q in beside) <= NEAR_M:
                return _spot(r["name"], *min(beside, key=lambda q: _metres(lat, lon, *q)), "road")
        return None

    whole = [r for r in rd if any("".join(words(s["name"])) in "".join(words(r["name"])) for s in st)]       # "Elephant Gate Road" says more than the stop "Elephant Gate"
    for r in whole:
        if (hit := on_road(r)):
            return hit
    for s in st:
        at = s["at"]
        if areas:                                         # an area is named: a stop elsewhere is not the one that is meant
            at = [a for a in at if any(_metres(a[0], a[1], x, y) <= r for x, y, r in areas)]
        if len(at) > 1 and _initials(s["name"]) and not s.get("shared"):      # MKB Nagar has four stops of its name, all in MKB Nagar
            lat, lon = sum(a[0] for a in at) / len(at), sum(a[1] for a in at) / len(at)
            if max(_metres(lat, lon, *a[:2]) for a in at) <= 1000 and (hit := _spot(nice(s["name"]), lat, lon, "area", 1000)):
                return hit
        if len(at) > 1 or needs_clue(s) and not areas:
            at = ([a for a in at if fits(a[0], a[1], s)] if not areas else []) or [a for a in at if route in a[2]] or [
                a for a in at if any(r["ids"] and min((_metres(a[0], a[1], *q) for q in _road_points(r)), default=9e9) <= 500 for r in rd)]
        if len(at) == 1 and (hit := _spot(nice(s["name"]), at[0][0], at[0][1], "stop")):
            return hit
    for r in rd:
        if (hit := on_road(r)):
            return hit
    for n, v in ta:
        at = v["at"] if not needs_clue(v) else [a for a in v["at"] if fits(a[1], a[2], n)]
        if len(at) == 1 and (hit := _spot(at[0][0], at[0][1], at[0][2], "area", v.get("radius_m", 1000))):
            return hit
    return None


def beside(name, lat, lon, reach, kinds=("stop", "road")):
    """The stop or road with this name inside `reach` metres of a known area, or None: used for the exact position of an incident."""
    k = "".join(words(name))
    bare = re.sub(r"(busstop|busstand|stop|junction|signal)$", "", k)
    if "stop" in kinds:
        for x in (k, bare):
            at = [a for a in (stops().get(x) or {"at": []})["at"] if _metres(lat, lon, a[0], a[1]) <= reach]
            if len(at) > 1 and x in roads():               # the road of the same name says which of them
                at = [a for a in at if any(_metres(a[0], a[1], *q) <= 500 for q in _road_points(roads()[x]))]
            if len(at) == 1:
                return {"name": name, "kind": "stop", "lat": at[0][0], "lon": at[0][1]}
    if "road" in kinds and k in roads():
        pts = [(d, q) for q in _road_points(roads()[k]) if (d := _metres(lat, lon, *q)) <= reach]
        if pts:
            _, q = min(pts)
            return {"name": name, "kind": "road", "lat": q[0], "lon": q[1]}
    return None


def named_spot(name, lat, lon):
    """"stop" or "road" when an incident's own place is a stop or a road from these files, or None when it is an area."""
    if lat is None:
        return None
    k = "".join(words(name))
    if k in stops() and any(_metres(lat, lon, a[0], a[1]) <= 60 for a in stops()[k]["at"]):
        return "stop"
    return "road" if k in roads() and any(_metres(lat, lon, *q) <= 60 for q in _road_points(roads()[k])) else None


# ---------------------------------------------------------------- ward, local body, police area
@lru_cache(1)
def _areas():
    return _load("areas.json")


def _at(layer, lat, lon):
    for a in _areas()[layer]:
        w, s, e, n = a["box"]
        if w <= lon <= e and s <= lat <= n and any(cma._in_ring(lat, lon, poly[0]) and not any(cma._in_ring(lat, lon, h) for h in poly[1:]) for poly in a["polys"]):
            return a["p"]
    return None


def nearest_road(lat, lon, reach=150):
    """(name, metres) of the nearest named road, or None"""
    import roads as r
    names, lines = road_lines()
    best, pad = None, reach / 100000
    for i, (a, b, c, d), pts in lines:
        if a - pad <= lat <= c + pad and b - pad <= lon <= d + pad:
            for p, q in zip(pts, pts[1:]):
                m = r._seg_m(lat, lon, (p[1], p[0]), (q[1], q[0]))
                if m <= reach and (best is None or m < best[1]):
                    best = (names[i], m)
    return best


@lru_cache(4096)
def ward(lat, lon):
    """{"body", "ward", "zone", "police"} of a position. What the files do not cover is None. Give it a real position, never the centre of an area."""
    b, l = _at("local", lat, lon) or {}, _at("police", lat, lon) or {}
    return {"body": b.get("corp"), "ward": str(b["ward"]).lstrip("0") if b.get("ward") else None, "zone": b.get("zone"), "police": l.get("station")}
