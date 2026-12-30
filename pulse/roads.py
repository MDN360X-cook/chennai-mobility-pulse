"""Ward, local body, likely police station and nearest road of an incident, read from the files in data/. The position is sent to no server.
The ward is given only when the spot itself is known. The pin of an "Area only" incident is the centre of an area and can lie in the wrong ward."""
import math

SOURCE = "Ward and local body: Tamil Nadu Government (TNGIS). Police areas: Reclaim Chennai. Roads: OpenStreetMap contributors. Via reclaim.city."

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

def for_incident(con, inc, facts=None):
    """`inc` is a row as a dict. -> {"known", "why", "body", "ward", "zone", "police", "road", "distance_m", "source"} or None for a problem without one place."""
    import details, places                                # here, because busspeed and details need this file first
    f = facts or details.view(con, inc)
    if inc["lat"] is None or f["exactness"] is None:
        return None
    out = {"known": False, "why": None, "body": None, "ward": None, "zone": None, "police": None, "road": None, "distance_m": None, "source": SOURCE}
    if f["exactness"] not in (details.EXACT, details.NEAR):
        return {**out, "why": "Only the road is known, so the ward is not given." if f["exactness"] == details.ROAD else "Only the area is known, so the ward is not given."}
    lat, lon = (f["lat"], f["lon"]) if f["lat"] is not None else (inc["lat"], inc["lon"])
    near = places.nearest_road(lat, lon) if f["exactness"] == details.EXACT else None
    return {**out, "known": True, **places.ward(lat, lon), "road": near and near[0], "distance_m": near and round(near[1])}
