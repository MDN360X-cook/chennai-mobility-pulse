"""Ward, zone and nearest road for an incident, from the Greater Chennai Corporation public road GIS layer (no key).
Most incidents are placed at the centre of a named locality, so the road name is only reported when the coordinates are exact."""
import math, time, requests
import pipeline

URL = "https://gisgcc.chennaicorporation.gov.in/server/rest/services/Revenue/PortalRoadsAPI/FeatureServer/0/query"
REACH_M = 150
_cache = {}                                              # (lat, lon rounded ~11 m) -> result or None

def _seg_m(lat, lon, a, b):
    """Distance in metres from a point to the segment a-b (each [lon, lat]); flat-earth is fine at this scale."""
    k = math.cos(math.radians(lat)) * 111320
    px, py = (lon * k, lat * 110540)
    ax, ay, bx, by = a[0] * k, a[1] * 110540, b[0] * k, b[1] * 110540
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

def nearest(features, lat, lon):
    best = None
    for f in features:
        for path in f["geometry"]["paths"]:
            for a, b in zip(path, path[1:]):
                d = _seg_m(lat, lon, a, b)
                if best is None or d < best[0]:
                    best = (d, f["attributes"])
    return best

def locate(lat, lon, reach=REACH_M):
    import demo_ctx
    if demo_ctx.DEMO:
        return demo_ctx.get("road", demo_ctx.road_key(lat, lon, reach))
    key = (round(lat, 4), round(lon, 4), reach)
    if key in _cache:
        return _cache[key]
    r = requests.get(URL, timeout=15, params={
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
        "distance": reach, "units": "esriSRUnit_Meter", "outFields": "road_name,locality,area_name,zone,ward",
        "returnGeometry": "true", "outSR": 4326, "f": "json"})
    r.raise_for_status()
    hit = nearest(r.json().get("features", []), lat, lon)
    out = None
    if hit:
        a = hit[1]
        out = {"road": a["road_name"], "locality": a["locality"], "ward": a["ward"], "zone": a["zone"], "distance_m": round(hit[0])}
    _cache[key] = out
    return out

def for_incident(lat, lon, place):
    """Adds `exact`: False when the point is a locality centre, in which case the caller must not present the road as the site."""
    centre = pipeline.GAZ.match(place or "", fuzzy=False)
    exact = not (centre and pipeline.haversine_m(lat, lon, centre["lat"], centre["lon"]) < 50)
    out = locate(lat, lon)
    if out is None and not exact:
        out = locate(lat, lon, 800)                      # a locality centre may sit away from any mapped road; the ward is still right
    return None if out is None else {**out, "exact": exact}
