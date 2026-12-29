"""Rain check. Open-Meteo (no key): modelled hourly precipitation at a point for the 6 hours before a given moment (the time of the
report, so a report from this morning is not compared with the weather this evening).
It is weather-model data, not a rain gauge, and says nothing about whether a particular road is flooded."""
import time, requests
from datetime import datetime, timedelta, timezone

_cache = {}                                           # (rounded lat, lon) -> (fetched_at, result)
TTL = 900

def rain(lat, lon, at=None):
    """at: ISO time or datetime; None = now."""
    import demo_ctx
    if demo_ctx.DEMO:                                 # hosted snapshot: the reading saved when it was made
        v = demo_ctx.get("rain", demo_ctx.rain_key(lat, lon))
        if v is None:
            raise RuntimeError("no saved rain reading")
        return v
    now = datetime.now(timezone.utc)
    if isinstance(at, str):
        at = datetime.fromisoformat(at.replace("Z", "+00:00"))
    end = min(at or now, now).astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=6)
    hour = lambda t: t.strftime("%Y-%m-%dT%H:%M")
    key = (round(lat, 2), round(lon, 2), hour(end))   # ~1 km; nearby incidents share one request
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
        "latitude": key[0], "longitude": key[1], "hourly": "precipitation",
        "start_hour": hour(start + timedelta(hours=1)), "end_hour": hour(end), "timezone": "UTC"})      # each value is the rain of the hour before it
    r.raise_for_status()
    mm = [x or 0 for x in r.json()["hourly"]["precipitation"]]
    out = {**verdict(mm), "from": start.isoformat(), "to": end.isoformat(), "url": r.url}
    _cache[key] = (time.time(), out)
    return out

def verdict(mm):
    last3, last6 = round(sum(mm[-3:]), 1), round(sum(mm), 1)
    level = "rain" if last6 >= 1 else "light" if last6 >= 0.1 else "none"
    return {"mm_3h": last3, "mm_6h": last6, "level": level, "source": "Open-Meteo weather model"}
