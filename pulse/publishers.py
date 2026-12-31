"""
Who published a report. The Hindu's own feed, its Google News entry and its YouTube channel are one publisher; Dailyhunt and Magzter only
pass on what somebody else wrote; a comment belongs to the video it is written under. Used to count who agrees, and to show "Reported by 9 publishers".
"""
import re
from urllib.parse import urlparse
import story

SITES = {"thehindu.com": "The Hindu", "dinamani.com": "Dinamani", "dtnext.in": "DT Next", "dinamalar.com": "Dinamalar", "dailythanthi.com": "Daily Thanthi",
         "timesofindia.indiatimes.com": "The Times of India", "newindianexpress.com": "The New Indian Express", "livechennai.com": "LiveChennai"}
SAME = {"dinamani": "Dinamani", "times of india": "The Times of India", "hindu": "The Hindu", "new indian express": "The New Indian Express",
        "puthiyathalaimurai": "Puthiya Thalaimurai", "puthiya thalaimurai tv": "Puthiya Thalaimurai", "news 7 tamil": "News7 Tamil", "news7 tamil": "News7 Tamil",
        "news18 tamil nadu": "News18 Tamil", "news18 tamil": "News18 Tamil", "abp live tamil": "ABP Nadu", "hindu tamil": "Hindu Tamil Thisai", "polimer": "Polimer News"}
COPIES = {"dailyhunt", "magzter", "facebook", "instagram", "youtube", "x", "msn", "nyoooz", "howl.link", "google news", "news", "youtube news"}      # not the original publisher


def name_of(text):
    """'... - DT Next.' or '... (Sun News)' -> the name as it is written there."""
    t = re.sub(r"<.*", "", text or "", flags=re.S).strip()
    m = re.search(r"\(([^()]{2,40})\)[\s.]*$", t) or re.search(r" - ([^-|]{2,40}?)[\s.]*$", t)
    return m and m[1].strip()


def publisher(x):
    """The publisher of a news item, or None: people, agencies, aggregators and unknown names are not publishers."""
    url = x.get("url") or ""
    if x.get("source") not in ("news", "youtube") or story.is_comment(url):
        return None
    host = (urlparse(url).hostname or "").lower()
    for site, name in SITES.items():
        if host == site or host.endswith("." + site):
            return name
    name = x.get("name") or (name_of(x.get("text")) if "google." in host or "youtube.com" in host or not host else None)
    if not name:
        return None
    name = re.sub(r"\s*\(YouTube\)$", "", name).strip()
    key = re.sub(r"^the ", "", name.lower())
    return None if key in COPIES else SAME.get(key, name)


def origin(x):
    """Whose word this is: two items with the same origin are one witness. None for a copy whose origin is not known."""
    url = x.get("url") or ""
    if story.is_comment(url):
        m = re.match(r'\[Comment on video "([^":]{2,40}): ', x.get("text") or "")
        return ("publisher", publisher({"source": "youtube", "name": m[1], "url": ""}) or m[1]) if m else ("video", story.video_id(url))
    p = publisher(x)
    if p:
        return "publisher", p
    if x.get("source") == "news" and (x.get("name") or name_of(x.get("text")) or "").lower() in COPIES:
        return None
    return x.get("source"), (x.get("author_hash") or url or "")[:6 if x.get("author_hash") else 300]


def listed(items):
    """-> [{"name", "url"}, ...], one per publisher, in the order given."""
    out = {}
    for x in items:
        n = publisher(x)
        if n and n not in out:
            out[n] = x.get("url") if (x.get("url") or "").startswith("http") else None
    return [{"name": n, "url": u} for n, u in out.items()]


# ---------------------------------------------------------------- what several publishers state in their own words
CAUSES = {"metro work": r"metro|மெட்ரோ", "construction or repair work": r"construct|road ?work|repair|maintenance|renovat|yard|கட்டுமான|சீரமைப்பு|பராமரிப்பு|பணி(?:கள்|க்காக|யால்)?(?![\u0b80-\u0bff])",
          "a collision": r"collid|collision|head-?on|ram(?:s|med)\b|crash|மோதி|மோதல்|மோதிய", "drunk driving": r"drunk|drink[- ]driv|intoxicat|போதை", "a derailment": r"derail|தடம் ?புர",
          "a breakdown": r"break ?down|broke down|பழுது", "rain": r"\brain|மழை", "a burst pipe or sewage": r"sewage|sewer|septic|pipe|கழிவு ?நீர்|குழாய்"}
CAUSES = {k: re.compile(v, re.I) for k, v in CAUSES.items()}


def same_cause(claimed, items):
    """-> (cause, {publisher: label}) when 2 or more publishers name the claimed cause in their own words, else None."""
    best = None
    for cause, rx in CAUSES.items():
        if not rx.search(claimed or ""):
            continue
        by = {}
        for label, x in items:
            n = publisher(x)
            if n and rx.search(re.sub(r" - [^-|]{2,40}$", "", x["text"] or "")):
                by.setdefault(n, label)
        if len(by) >= 2 and (best is None or len(by) > len(best[1])):
            best = cause, by
    return best


def same_day(items, parse_time):
    """-> (date, {publisher: label}) when 2 or more publishers state the same day ("today", "December 29"), else None."""
    import dates
    days = {}
    for label, x in items:
        n = publisher(x)
        if n and x.get("time"):
            d = dates.stated_range(x["text"], parse_time(x["time"]), weekdays=False)[0]
            if d:
                days.setdefault(d, {}).setdefault(n, label)
    best = max(days.items(), key=lambda kv: len(kv[1]), default=None)
    return best if best and len(best[1]) >= 2 else None
