"""Rain check for waterlogging reports. Open-Meteo (no key): modelled hourly precipitation for the last 6 hours at a point.
It is weather-model data, not a rain gauge, and says nothing about whether a particular road is flooded."""
import time, requests

_cache = {}                                           # (rounded lat, lon) -> (fetched_at, result)
TTL = 900

def rain(lat, lon):
    import demo_ctx
    if demo_ctx.DEMO:                                 # hosted snapshot: the reading saved when it was made
        v = demo_ctx.get("rain", demo_ctx.rain_key(lat, lon))
        if v is None:
            raise RuntimeError("no saved rain reading")
        return v
    key = (round(lat, 2), round(lon, 2))              # ~1 km; nearby incidents share one request
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
        "latitude": key[0], "longitude": key[1], "hourly": "precipitation", "past_hours": 6, "forecast_hours": 1, "timezone": "UTC"})
    r.raise_for_status()
    mm = [x or 0 for x in r.json()["hourly"]["precipitation"]][:6]     # the 6 completed hours; the last value is the coming hour
    out = verdict(mm)
    _cache[key] = (time.time(), out)
    return out

def verdict(mm):
    last3, last6 = round(sum(mm[-3:]), 1), round(sum(mm), 1)
    level = "rain" if last6 >= 1 else "light" if last6 >= 0.1 else "none"
    return {"mm_3h": last3, "mm_6h": last6, "level": level, "source": "Open-Meteo weather model"}
