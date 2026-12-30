"""
The Chennai Metropolitan Area: the one boundary used by the maps, the place search and the collectors.

It is read from data/cma_boundary.geojson, supplied by the project team; who published it is still to be confirmed, so it is not called
official. The line traced from the CMDA map before it is kept in data/cma_boundary_traced.geojson. To use another boundary, replace the file
with any GeoJSON that holds a Polygon or MultiPolygon (longitude, latitude) and restart; no code changes. "label" and "credit" in its
properties are what the map shows.
"""
import json, math, os, re

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cma_boundary.geojson")
OUTSIDE = "Outside the CMA"

def load(path=PATH):
    """-> (list of polygons, each a list of rings of [lon, lat], and the properties of the first feature that has a shape)"""
    with open(path, encoding="utf-8-sig") as f:
        j = json.load(f)
    polygons, props = [], None
    for ft in j["features"] if j.get("type") == "FeatureCollection" else [j]:
        g = ft.get("geometry", ft)
        rings = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
        if rings and props is None:
            props = ft.get("properties") or {}
        polygons += rings
    if not polygons:
        raise ValueError(f"{path} holds no Polygon or MultiPolygon")
    return polygons, props

POLYGONS, PROPS = load()
_pts = [p for poly in POLYGONS for p in poly[0]]
BBOX = (min(p[0] for p in _pts), min(p[1] for p in _pts), max(p[0] for p in _pts), max(p[1] for p in _pts))        # minLon, minLat, maxLon, maxLat

def _in_ring(lat, lon, ring):
    hit = False
    for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit

def inside(lat, lon):
    """Is this spot in the Chennai Metropolitan Area?"""
    if lat is None or lon is None:
        return False
    if in_city(lat, lon):          # the line follows the shore, so the harbours lie just outside it
        return True
    return any(_in_ring(lat, lon, rings[0]) and not any(_in_ring(lat, lon, hole) for hole in rings[1:]) for rings in POLYGONS)

CITY, _ = load(os.path.join(os.path.dirname(PATH), "gcc_boundary.geojson"))      # Greater Chennai Corporation, from OpenStreetMap

EDGE_M = 150          # Marina beach lies 119 m outside the simplified city line. The nearest place that really is outside is 201 m away

def _edge_m(lat, lon, ring):
    """Metres from a spot to the nearest side of a ring."""
    kx, ky, best = 111320 * math.cos(math.radians(lat)), 110600, float("inf")
    for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:] + ring[:1]):
        ax, ay, dx, dy = (x1 - lon) * kx, (y1 - lat) * ky, (x2 - x1) * kx, (y2 - y1) * ky
        t = max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy or 1)))
        best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best

def in_city(lat, lon):
    """Is this spot under the Greater Chennai Corporation? Only used to say who is responsible."""
    return any(_in_ring(lat, lon, rings[0]) or _edge_m(lat, lon, rings[0]) <= EDGE_M for rings in CITY)

def boxes(limit_sq_km=9500):
    """The box around the area, cut from north to south into parts no larger than the limit. (TomTom answers for at most 10,000 sq km.)"""
    w, s, e, n = BBOX
    size = (e - w) * 111.32 * math.cos(math.radians((s + n) / 2)) * (n - s) * 110.6
    k = max(1, math.ceil(size / limit_sq_km))
    return [(w, round(s + (n - s) * i / k, 5), e, round(s + (n - s) * (i + 1) / k, 5)) for i in range(k)]

# Names that say a text is about this area, and names of places that share street and locality names with it (Anna Nagar is also in Madurai)
CLUE = re.compile(r"chennai|சென்னை|kan?ch(?:ee?|i)puram|காஞ்சிபுர|chengalpattu|chengalpet|செங்கல்பட்டு|t[hi]+ruvallur|திருவள்ளூர்|\bgcc\b|\bcmda\b|\bcmrl\b|\bmtc\b|tambaram|தாம்பரம்|avadi\b|ஆவடி", re.I)
ELSEWHERE = re.compile(r"madurai|மதுரை|trichy|tiruchi|திருச்சி|coimbatore|கோயம்புத்தூர்|கோவை(?!ளம்)|\bsalem\b|சேலம்|tirunelveli|நெல்லை|திருநெல்வேலி|thoothukudi|tuticorin|தூத்துக்குடி|\berode\b|ஈரோடு|tiruppur|திருப்பூர்|"
                       r"vellore|வேலூர்|puducherry|pondicherry|புதுச்சேரி|புதுவை|villupuram|viluppuram|விழுப்புரம்|cuddalore|கடலூர்|thanjavur|தஞ்சாவூர்|தஞ்சை|kanniyakumari|kanyakumari|nagercoil|dindigul|திண்டுக்கல்|"
                       r"krishnagiri|hosur|dharmapuri|karur|tiruvannamalai|திருவண்ணாமலை|bengaluru|bangalore|பெங்களூர|hyderabad|mumbai|\bdelhi\b|kochi|tirupati|திருப்பதி", re.I)

FAR = re.compile(r"srinagar|kashmir|dal lake|jammu|kolkata|howrah|\bpune\b|nagpur|ahmedabad|surat\b|jaipur|lucknow|patna|bhopal|indore|noida|gurgaon|gurugram|chandigarh|guwahati|"
                 r"visakhapatnam|vijayawada|thiruvananthapuram|kozhikode|mangal(?:uru|ore)|mysuru|mysore|goa\b|odisha|bhubaneswar|ஸ்ரீநகர்|காஷ்மீர்|மும்பை|டெல்லி|கொச்சி", re.I)

def another_city(text):
    """Does the text name another city, and nothing that ties it to this area?"""
    return bool(ELSEWHERE.search(text or "") or FAR.search(text or "")) and not CLUE.search(text or "")

def about(text, local=False):
    """Does something in the text, or the feed it came from, tie it to this area?"""
    return bool(CLUE.search(text or "")) or local

# places on our own list whose names are also used in other towns of Tamil Nadu
SHARED = {"Anna Nagar", "KK Nagar", "Ashok Nagar", "Thirumangalam", "Kolathur", "Padi", "Perumbakkam", "Mandaveli"}
