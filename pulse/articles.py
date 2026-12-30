"""
Reads the start of the article behind an accepted news report, where that is allowed.

Google News links lead to a Google page, and Google's robots.txt does not allow reading it (tested 30 Dec 2026: 0 of 20 lead to the publisher), so they
are never opened. The publisher's own link is used instead: from its own RSS feed when the same headline is there. robots.txt is respected, only
what the site shows to everyone is read, and only a short extract is kept.
"""
import logging, re, time
from concurrent.futures import ThreadPoolExecutor
import requests
from rapidfuzz import fuzz
import publishers

log = logging.getLogger("articles")
READ, KEEP = 1500, 300                                    # characters given to the AI, characters stored
# each of these answered and is allowed by the site's robots.txt on 30 Dec 2026
FEEDS = {"The Hindu": ["https://www.thehindu.com/news/cities/chennai/feeder/default.rss"], "DT Next": ["https://www.dtnext.in/stories.rss"],
         "Dinamani": ["https://www.dinamani.com/stories.rss"], "The New Indian Express": ["https://www.newindianexpress.com/stories.rss"],
         "Oneindia Tamil": ["https://tamil.oneindia.com/rss/feeds/tamil-news-fb.xml"], "Daily Thanthi": ["https://www.dailythanthi.com/stories.rss"],
         "Hindu Tamil Thisai": ["https://www.hindutamil.in/stories.rss"], "Polimer News": ["https://www.polimernews.com/rss"],
         "The Times of India": ["https://timesofindia.indiatimes.com/rssfeeds/2950623.cms"], "ABP Nadu": ["https://tamil.abplive.com/news/chennai/feed"],
         "Deccan Chronicle": ["https://www.deccanchronicle.com/google_feeds.xml"]}
_feeds = {"at": 0.0, "items": []}


def init(con):
    con.execute("CREATE TABLE IF NOT EXISTS article_extracts(url TEXT PRIMARY KEY, link TEXT, extract TEXT, status TEXT, at TEXT)")


def headline(text):
    return re.sub(r"\s+-\s+[^-|]{2,40}$", "", (text or "").split("\n")[0].strip()).strip(" .").lower()


def _read_feed(k):
    import collectors, feedparser
    name, url = k
    try:
        if not collectors.allowed(url):
            return []
        r = requests.get(url, headers=collectors.UA, timeout=15)
        r.raise_for_status()
        return [(name, headline(e.get("title")), e.get("link")) for e in feedparser.parse(r.content).entries if e.get("link")]
    except Exception as e:
        log.info("feed of %s not read: %s", name, type(e).__name__)
        return []


def feed_items():
    if time.time() - _feeds["at"] > 3600:
        with ThreadPoolExecutor(6) as ex:
            _feeds["items"] = [x for part in ex.map(_read_feed, [(n, u) for n, us in FEEDS.items() for u in us]) for x in part]
        _feeds["at"] = time.time()
    return _feeds["items"]


def own_link(report):
    """The publisher's own address of this article, or None."""
    url = report.get("url") or ""
    if not url.startswith("http") or "youtube.com/" in url:
        return None
    if "news.google." not in url:
        return url
    name, h = publishers.publisher(report), headline(report["text"])
    best = max(((fuzz.token_sort_ratio(h, t), link) for n, t, link in feed_items() if n == name), default=(0, None)) if name and len(h) > 15 else (0, None)
    return best[1] if best[0] >= 88 else None


def body(link):
    import collectors, trafilatura
    if not collectors.allowed(link):
        return None
    r = requests.get(link, headers=collectors.UA, timeout=15)
    if r.status_code != 200:
        return None
    return re.sub(r"\s+", " ", trafilatura.extract(r.text, include_comments=False) or "").strip() or None


def start_of(con, report, now):
    """-> the first READ characters of the article behind this report, or ''. Tried once per report: a site is not asked again and again."""
    row = con.execute("SELECT * FROM article_extracts WHERE url=?", (report["url"],)).fetchone()
    if row and row["status"] != "ok":
        return ""
    link = row["link"] if row else own_link(report)
    text = None
    if link:
        try:
            text = body(link)
        except Exception as e:
            log.info("article not read: %s", type(e).__name__)
    if not row:
        con.execute("INSERT OR REPLACE INTO article_extracts VALUES(?,?,?,?,?)", (report["url"], link, (text or "")[:KEEP] or None, "ok" if text else "no link" if not link else "not readable", now))
    return (text or (row and row["extract"]) or "")[:READ]
