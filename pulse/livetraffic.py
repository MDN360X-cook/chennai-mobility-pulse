"""
TomTom, live view only. TomTom's terms (11.4 and 11.6.1, December 2026) forbid storing its results or filling a database with them, so
nothing in this file writes to a table, a file, a log or an AI prompt. The server only adds the key, so that it never reaches the
browser, and hands TomTom's answer on with TomTom's own caching header. "no-store" is sent when TomTom gives none.
"""
import os, threading
import requests
import cma, dates, demo_ctx

INCIDENTS = "https://api.tomtom.com/traffic/services/5/incidentDetails"
FLOW = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
CAPTION = "https://api.tomtom.com/map/2/copyrights/caption.json"
FIELDS = ("{incidents{type,geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,"
          "events{description},startTime,from,to,delay}}}")
PARTS = cma.boxes()                                      # TomTom answers for at most 10,000 sq km at a time
CAP = int(os.getenv("TOMTOM_DAILY_CAP") or 80)          # the free plan allows 2,500 incident requests a month
_used, _lock = {"day": None, "n": 0}, threading.Lock()


class Unavailable(Exception):
    """The message is shown to the user; it never holds an address or a key."""
    def __init__(self, status, message):
        super().__init__(message); self.status = status


def _take():
    with _lock:
        day = dates.today()
        if _used["day"] != day:
            _used.update(day=day, n=0)
        if _used["n"] >= CAP:
            raise Unavailable(429, f"Live traffic has used its {CAP} requests for today.")
        _used["n"] += 1


def _ask(url, **params):
    """-> (the body exactly as TomTom sent it, the Cache-Control value to send on)"""
    if demo_ctx.DEMO:
        raise Unavailable(404, "Live traffic is not part of the read-only snapshot.")
    key = os.getenv("TOMTOM_KEY")
    if not key:
        raise Unavailable(503, "No TomTom key is set.")
    _take()
    try:
        r = requests.get(url, params={"key": key, **params}, timeout=20)
    except requests.RequestException:                    # its text would contain the URL, and the URL the key
        raise Unavailable(503, "TomTom could not be reached.") from None
    if r.status_code != 200:
        raise Unavailable(503, f"TomTom answered with an error ({r.status_code}).")
    return r.content, r.headers.get("Cache-Control") or "no-store"


def traffic(part=0):
    return _ask(INCIDENTS, bbox=",".join(map(str, PARTS[part])), fields=FIELDS, language="en-GB", timeValidityFilter="present")


def spot(lat, lon):
    return _ask(FLOW, point=f"{lat},{lon}", unit="KMPH")


def caption():
    return _ask(CAPTION)
