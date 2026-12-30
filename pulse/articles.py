"""
Reads the start of the article behind an accepted news report, where that is allowed.

Google News links lead to a Google page, and Google's robots.txt does not allow reading it (tested 30 Dec 2026: 0 of 20 lead to the publisher), so they
are never opened. The publisher's own link is used instead: from its own RSS feed, or from the sitemap it publishes for that day. A page is accepted
only when its headline is the headline of the report. robots.txt is respected, only
what the site shows to everyone is read, and only a short extract is kept.
"""
import gzip, html, logging, re, time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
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
# the list of articles each paper publishes for search engines, one file per day or month. {d} 2026-12-28, {dmy} 28-12-2026, {month} 2026-December
SITEMAPS = {"DT Next": ["https://www.dtnext.in/sitemap/sitemap-daily-{d}.xml"], "Daily Thanthi": ["https://www.dailythanthi.com/sitemap/sitemap-daily-{d}.xml"],
            "Dinamalar": ["https://www.dinamalar.com/sitemapxml/sitemap_{dmy}.xml"], "News18 Tamil": ["https://tamil.news18.com/commonfeeds/v1/tam/sitemap/daily/{d}.xml"],
            "Times Now Tamil": ["https://tamil.timesnownews.com/staticsitemap/timesnowtamil/{month}.xml"], "News Today": ["https://newstodaynet.com/sitemap_index.xml#last-post"],
            "Dinakaran": [f"https://www.dinakaran.com/sitemap/category/{n}/sitemap.xml" for n in (10231, 10229, 10230, 10013)]}
_maps = {}                                                # address -> (when read, [(link, date or "")])
MAX_PAGES = 5                                             # pages opened to find one article
# English words of the address for each kind of problem: the headlines are in Tamil, the addresses are not
WORDS = {"accident": "accident crash collid hit killed dead death", "closed": "closed closure clos bridge flyover divert diversion traffic", "road_work": "divert diversion traffic work", "cancelled": "cancel train emu memu stop ended suspend",
         "frequency": "bus train shortage resum service", "breakdown": "breakdown breaks fault bus standstill", "bus_stop": "bus stand station parking", "waterlogging": "water sewage stagnat rain flood", "line_block": "yard train rail",
         "station": "station entrance", "footpath": "footpath encroach pedestrian", "congestion": "traffic jam congestion", "pothole": "road pothole damaged", "delay": "delay late train bus"}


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


def _locs(text):
    out = []
    for part in re.split(r"</(?:url|sitemap)>", text):
        m = re.search(r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", part, re.S)
        if m:
            out.append((html.unescape(m[1]), (re.search(r"<(?:lastmod|news:publication_date)>\s*(?:<!\[CDATA\[)?([\d-]{10})", part) or ["", ""])[1]))
    return out


def sitemap(url):
    """[(link, date)] of one sitemap, read at most once an hour."""
    import collectors
    if url in _maps and time.time() - _maps[url][0] < 3600:
        return _maps[url][1]
    address, _, last = url.partition("#")
    items = []
    try:
        if collectors.allowed(address):
            r = requests.get(address, headers=collectors.UA, timeout=20)
            r.raise_for_status()
            items = _locs((gzip.decompress(r.content) if r.content[:2] == b"\x1f\x8b" else r.content).decode("utf-8", "replace"))
            if last:                                      # an index of numbered files: the newest one
                files = [u for u, _ in items if "post-sitemap" in u]
                items = sitemap(max(files, key=lambda u: int((re.findall(r"sitemap(\d+)", u) or [1])[0]))) if files else []
    except Exception as e:
        log.info("sitemap not read: %s", type(e).__name__)
    _maps[url] = time.time(), items
    return items


def candidates(report, inc):
    """The addresses in the paper's own sitemap of those days that may be this article, best first."""
    import details, pipeline as p
    name = publishers.publisher(report)
    if name not in SITEMAPS or not report.get("posted_at"):
        return []
    day = p.parse_time(report["posted_at"]).astimezone(p.IST).date()
    days = [day + timedelta(days=k) for k in (0, -1, 1)]
    urls = dict.fromkeys(t.format(d=d.isoformat(), dmy=f"{d:%d-%m-%Y}", month=f"{d:%Y-%B}") for t in SITEMAPS[name] for d in days)
    title = headline(report["text"])
    near = {details.sound(w) for w in re.findall(r"[a-z]{4,}|[\u0b80-\u0bff]{3,}", (inc["place"] or "").lower() + " " + title)}
    near = {s for s in near if len(s) >= 3}
    words = " ".join(v for k, v in WORDS.items() if k in (inc.get("sub_category") or inc["category"])).split()
    found = {}
    for u in urls:
        for link, d in sitemap(u):
            if d and not (days[1].isoformat() <= d <= days[2].isoformat()):
                continue
            slug = re.sub(r"[-_/]+", " ", re.sub(r"^https?://[^/]+/", "", link).lower())
            parts = slug.split()
            s = 3 * sum(details.sound(w) in near for w in set(parts) if len(w) >= 5) + sum(any(w.startswith(k) for w in parts) for k in words)
            s = max(s, 12 if re.search("[a-z]{4}", title) and fuzz.token_set_ratio(title, slug) >= 85 else 0)
            if s >= 3 and "photogallery" not in link.split("/")[3:4] or s >= 5:
                found[link] = max(s, found.get(link, 0))
    return sorted(found, key=lambda k: -found[k])[:MAX_PAGES]


def _page(link):
    import collectors
    if not collectors.allowed(link):
        return ""
    r = requests.get(link, headers=collectors.UA, timeout=15)
    r.encoding = "utf-8"
    return r.text if r.status_code == 200 else ""


def same_story(title, page):
    """Is the headline of this page the headline of the report?"""
    heads = re.findall(r"<meta[^>]+(?:og:title|twitter:title)[^>]*content=[\"'](.*?)[\"']\s*/?>|<title[^>]*>(.*?)</title>|<h1[^>]*>(.*?)</h1>", page, re.S | re.I)
    clean = lambda t: re.sub(r"[^\w\u0b80-\u0bff]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)).lower().replace("\u0bbe\u0bcd", "\u0bb0\u0bcd")).strip()
    want = clean(title)
    return len(want) > 12 and any(fuzz.partial_ratio(want, h) >= 88 and len(h) >= .7 * len(want) or fuzz.token_sort_ratio(want, h) >= 85 for h in (clean(x) for g in heads for x in g if x))


def find_page(report, inc):
    """The article on the paper's own site, from its sitemap: only a page with the same headline is accepted."""
    title = headline(report["text"])
    for link in candidates(report, inc):
        try:
            if same_story(title, _page(link)):
                return link
        except Exception as e:
            log.info("page not read: %s", type(e).__name__)
    return None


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


def tidy(text):
    """Without what is on the page around the article: the time it was updated is not the time of the event."""
    text = re.sub(r"^உள்ளடக்கத்திற்கு செல்ல\b.{0,160}?\bஅளவு ", "", text)
    return re.sub(r"\b(?:UPDATED|Published|Last Updated|Reported by|Published by|Edited by)\s*:.{0,45}?(?:[AP]M|IST)\b", " ", text, flags=re.I).strip()


def body(link):
    import collectors, trafilatura
    if not collectors.allowed(link):
        return None
    r = requests.get(link, headers=collectors.UA, timeout=15)
    if r.status_code != 200:
        return None
    text = re.sub(r"\s+", " ", trafilatura.extract(r.text, include_comments=False) or "").strip()
    return tidy(text) or None


def start_of(con, report, now, inc=None):
    """-> the first READ characters of the article behind this report, or ''. Tried once per report: a site is not asked again and again."""
    row = con.execute("SELECT * FROM article_extracts WHERE url=?", (report["url"],)).fetchone()
    if row and row["status"] == "no link" and inc is not None:
        row = None                                        # looked for only in the feeds: now also in the sitemaps
    if row and row["status"] != "ok":
        return ""
    link = row["link"] if row else own_link(report) or inc is not None and find_page(report, inc) or None
    text = None
    if link:
        try:
            text = body(link)
        except Exception as e:
            log.info("article not read: %s", type(e).__name__)
    if not row:
        con.execute("INSERT OR REPLACE INTO article_extracts VALUES(?,?,?,?,?)", (report["url"], link, (text or "")[:KEEP] or None, "ok" if text else "not readable" if link else "no link" if inc is None else "not found", now))
    return (text or (row and row["extract"]) or "")[:READ]
