"""
Chennai Mobility Pulse - automatic ingestion layer (FREE, FULLY AUTOMATIC).

Sources (no paid APIs, no logins to scraped sites):
  1. (TomTom is not collected: it is shown live only, see livetraffic.py)
  2. Telegram public channels      - scraped from the public t.me/s/<channel> web preview (no account)
  3. News RSS + full article text  - Google News (EN + Tamil) + city feeds; article body via trafilatura
                                     (articles often embed viral X / Instagram / Facebook posts)
  4. Official websites             - traffic advisories, CMRL / GCC / MTC notices (HTML scrape, polite)
  5. Bluesky search                - free account + app password
  6. Mastodon hashtag timelines    - public, no auth
  7. YouTube comments              - free Data API quota

pip install requests feedparser beautifulsoup4 trafilatura apscheduler python-dotenv
.env: BSKY_HANDLE, BSKY_APP_PASSWORD, YT_API_KEY   (all free; any missing source is skipped)
"""
import os, re, json, math, sqlite3, hashlib, logging, time, threading
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin, quote, unquote
from urllib import robotparser
import requests, feedparser
from bs4 import BeautifulSoup
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv
import kept, people, planned, reading, settings, taxonomy
from settings import DAY_START, FETCH_HOUR

load_dotenv()
DAILY = (os.getenv("FETCH_MODE") or "daily").lower() != "live"      # daily = every source once a day; live = every few minutes
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
DB = settings.DB
UA = {"User-Agent": "ChennaiMobilityPulse/1.0 (hackathon research project)"}
MOBILITY = re.compile(r"traffic|accident|jam|waterlog|flood|bus|metro|train|pothole|road|diversion|"
                      r"signal|stuck|closed|blocked|போக்குவரத்து|விபத்து|தண்ணீர்|சாலை|"
                      r"vandi|vellam|mazhai|kuzhi|nikkudhu|nikkuthu|nerisal|நெரிசல்|வெள்ளம்|மழை|குழி|ரயில்|பஸ்|வாகன|சிக்னல்|தேங்கி|"
                      r"\bm?emus?\b|mrts|suburban|paalam|mothi|idichi|vizhund|maram|adaich|moodi|vazhi|veedhi|nikkura|nagara|thengi|thekk|kootam|gundu|udanj|kedakku|ambulance|breakdown|plot ?hole|pot ?hole|pothol|trafic|traffik|acident|accidant|accidnt", re.I)

# ---------- storage ----------
def mobility(text):
    """Does a text look like a transport post? Also when only a keyword that staff added says so."""
    return bool(MOBILITY.search(text or "") or taxonomy.wanted(text))

def db():
    con = sqlite3.connect(DB, timeout=60)           # wait for the pipeline's write instead of failing after 5 s
    try:
        con.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    con.execute("""CREATE TABLE IF NOT EXISTS raw_posts(
        source TEXT, source_id TEXT, text TEXT, author_hash TEXT,
        posted_at TEXT, url TEXT, fetched_at TEXT, processed INTEGER DEFAULT 0,
        lat REAL, lon REAL, image_url TEXT,
        PRIMARY KEY(source, source_id))""")
    for col in ("lat REAL", "lon REAL", "image_url TEXT"):   # upgrade DBs made by the older script
        try: con.execute(f"ALTER TABLE raw_posts ADD COLUMN {col}")
        except sqlite3.OperationalError: pass
    con.execute("CREATE TABLE IF NOT EXISTS cursors(source TEXT PRIMARY KEY, value TEXT)")
    kept.init(con)
    return con

def get_cursor(con, src):
    r = con.execute("SELECT value FROM cursors WHERE source=?", (src,)).fetchone()
    return r[0] if r else None

def set_cursor(con, src, val):
    con.execute("INSERT OR REPLACE INTO cursors VALUES(?,?)", (src, str(val)))

def save(con, source, sid, text, author, posted_at, url, lat=None, lon=None, image=None, meta=None):
    """`meta`: what the platform says about the post, see kept.note()."""
    if source == "tomtom":
        raise ValueError("TomTom data must not be stored (terms 11.4 and 11.6.1)")
    if source == "news" and _only_since["at"] and posted_at and datetime.fromisoformat(posted_at.replace("Z", "+00:00")) < _only_since["at"]:
        if hasattr(_tally, "ok"): _tally.ok += 1
        return 0
    author_hash = people.ref(source, author)              # no raw handles stored: a salted hash for a person
    cur = con.execute("INSERT OR IGNORE INTO raw_posts(source,source_id,text,author_hash,posted_at,url,fetched_at,lat,lon,image_url)"
                      " VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (source, str(sid), text, author_hash, posted_at, url,
                       datetime.now(timezone.utc).isoformat(), lat, lon, image))
    if cur.rowcount:
        kept.note(con, source, sid, text, meta)
    if hasattr(_tally, "ok"): _tally.ok += 1
    return cur.rowcount

# Collectors swallow their own errors so that one site cannot stop the rest. Counting the answers per job tells us which sources really
# worked: a laptop without internet must not look like a successful fetch.
_tally = threading.local()
_request = requests.Session.request
def _counted(self, *a, **k):
    try:
        r = _request(self, *a, **k)
    except Exception:
        if hasattr(_tally, "ok"): _tally.failed += 1
        raise
    if hasattr(_tally, "ok"):
        if r.ok: _tally.ok += 1
        else: _tally.failed += 1
    return r
requests.Session.request = _counted

def run_job(fn):
    """Run one collector. -> 'ok', 'partly' (some requests failed), 'failed' or 'skipped' (nothing to ask, for example no key)."""
    _tally.ok = _tally.failed = 0
    try:
        fn()
    except Exception as ex:
        logging.warning("%s failed: %s", fn.__name__, type(ex).__name__)
        _tally.failed += 1
    ok, bad = _tally.ok, _tally.failed
    del _tally.ok, _tally.failed
    return "partly" if ok and bad else "ok" if ok else "failed" if bad else "skipped"

def note_result(con, job, state):
    """Remember how each source's last poll went, so the dashboard can say which sources were really read."""
    try:
        now = json.loads(get_cursor(con, "source_results") or "{}")
    except ValueError:
        now = {}
    now[job] = {"state": state, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    set_cursor(con, "source_results", json.dumps(now))
    if state != "skipped":                               # the daily record says which sources were read for which dates
        import days
        days.init(con)
        days.note_fetch(con, {job: state}, get_cursor(con, f"read_ok:{job}") or get_cursor(con, "last_fetch"))
    if state in ("ok", "partly"):
        set_cursor(con, f"read_ok:{job}", now[job]["at"])

def _note_fetched(con, started):
    """Every report before the day on which the fetch started is complete: its last post was already out. days.close_due publishes them."""
    import pipeline
    set_cursor(con, "close_before", pipeline.report_day(started.isoformat()).isoformat())

def live_job(fn):
    """Live mode: a poll that got an answer moves the 'last fetched' time shown in the dashboard."""
    def job():
        state = run_job(fn)
        con = db(); note_result(con, fn.__name__, state)
        if state in ("ok", "partly"):
            set_cursor(con, "last_ok", datetime.now(timezone.utc).isoformat())
            _note_fetched(con, datetime.now(timezone.utc))      # earlier days are complete in live mode too
        con.commit(); con.close()
    job.__name__ = fn.__name__
    return job

CATCH_UP_DAYS = 7
_only_since = {"at": None}                              # Sync now takes only news of the day being filled; what the sites list late is taken by the next daily fetch

def look_back(con, job, now=None):
    """How many days back to read a source: since it last answered, at least 2 days (sites list some items late) and at most 7."""
    last = get_cursor(con, f"read_ok:{job}") or get_cursor(con, "last_fetch")
    if not last:
        return 2
    gone = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(last)).total_seconds() / 86400
    return min(CATCH_UP_DAYS, max(2, math.ceil(gone) + 1))

def iso(dt):
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")

_robots = {}
def allowed(url):
    """Respect robots.txt for every site we scrape."""
    base = "/".join(url.split("/")[:3])
    if base not in _robots:
        rp = robotparser.RobotFileParser(base + "/robots.txt")
        try:                                             # asked with our own name: many papers refuse Python's reader, and that was taken for "not allowed"
            r = requests.get(base + "/robots.txt", headers=UA, timeout=15)
            if r.status_code in (401, 403): rp.disallow_all = True
            elif r.status_code != 200 or "<html" in r.text[:500].lower(): rp.allow_all = True
            else: rp.parse(r.text.splitlines())
        except Exception: rp = None
        _robots[base] = rp
    rp = _robots[base]
    return rp is None or rp.can_fetch(UA["User-Agent"], url)

# ---------- 2. Telegram public channels via t.me/s web preview (no account, no key) ----------
# Reads the public web preview of CHANNELS that allow it (not groups, not private chats), so no phone login is needed and no
# personal messages are touched. Set the channels in .env:  TG_CHANNELS=chennai,anotherchannel   (leave empty to turn it off).
# Checked 6 Nov 2026: "chennai" is live but posts culture, not traffic. No public Chennai traffic channel was found; add one when you know it.
TG_CHANNELS = [c.strip().lstrip("@") for c in os.getenv("TG_CHANNELS", "chennai").split(",") if c.strip()]
TG_MAX_DAYS = 7                                          # only messages after the last one read are looked at, so this matters after a gap

def parse_tg(html):
    """-> [(message id, text, ISO time or None)] from a t.me/s/<channel> page."""
    out = []
    for m in BeautifulSoup(html, "html.parser").select("div.tgme_widget_message[data-post]"):
        body = m.select_one("div.tgme_widget_message_text")
        t = m.select_one("time[datetime]")
        out.append((int(m["data-post"].split("/")[-1]), body.get_text(" ", strip=True) if body else "", t["datetime"] if t else None))
    return out

def poll_tg_web():
    con, new = db(), 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=TG_MAX_DAYS)
    for ch in TG_CHANNELS:
        if not re.fullmatch(r"[A-Za-z0-9_]{4,}", ch):
            logging.warning("telegram: '%s' is not a channel username (usernames have no spaces; use the part after t.me/)", ch); continue
        try:
            r = requests.get(f"https://t.me/s/{ch}", headers=UA, timeout=20)
            if r.status_code != 200:
                continue
            msgs = parse_tg(r.text)
        except Exception as ex:                          # one channel failing must not stop the others
            logging.warning("telegram %s failed: %s", ch, ex); continue
        last = int(get_cursor(con, f"tgw:{ch}") or 0)
        for mid, text, when in msgs:
            if mid <= last:
                continue
            last = max(last, mid)                        # advance past everything seen, kept or not
            recent = when is None or datetime.fromisoformat(when.replace("Z", "+00:00")) >= cutoff
            if text and recent and mobility(text):
                new += save(con, "telegram", f"{ch}:{mid}", text, ch, when, f"https://t.me/{ch}/{mid}")
        set_cursor(con, f"tgw:{ch}", last)
        time.sleep(1.5)                                  # be polite
    con.commit(); logging.info("telegram web: +%d from %d channel(s)", new, len(TG_CHANNELS))

# ---------- 3. News RSS + full article text ----------
FEEDS = [
    "https://news.google.com/rss/search?q=Chennai+(traffic+OR+accident+OR+waterlogging+OR+MTC+OR+metro)+when:{days}d&hl=en-IN&gl=IN&ceid=IN:en",
    "https://news.google.com/rss/search?q=சென்னை+(போக்குவரத்து+OR+விபத்து+OR+மழை)+when:{days}d&hl=ta&gl=IN&ceid=IN:ta",
    "https://news.google.com/rss/search?q=Chennai+(pothole+OR+%22road+damage%22+OR+%22bridge+closure%22+OR+diversion+OR+construction)+when:{days}d&hl=en-IN&gl=IN&ceid=IN:en",
    "https://news.google.com/rss/search?q=Chennai+(metro+OR+MRTS+OR+%22suburban+train%22+OR+%22train+delay%22)+when:{days}d&hl=en-IN&gl=IN&ceid=IN:en",
    "https://news.google.com/rss/search?q=சென்னை+(தண்ணீர்+தேக்கம்+OR+சாலை+சேதம்+OR+ரயில்+தாமதம்+OR+மெட்ரோ)+when:{days}d&hl=ta&gl=IN&ceid=IN:ta",
    # suburban trains: headlines often say only "EMU"
    "https://news.google.com/rss/search?q=Chennai+(EMU+OR+%22suburban+trains%22+OR+%22local+trains%22+OR+%22line+block%22)+when:{days}d&hl=en-IN&gl=IN&ceid=IN:en",
    # DT Next's own RSS returns no articles, so read it through a site-limited search
    "https://news.google.com/rss/search?q=site:dtnext.in+Chennai+(traffic+OR+rain+OR+road+OR+metro+OR+bus)+when:{days}d&hl=en-IN&gl=IN&ceid=IN:en",
]
# Bus, metro and suburban train searches. The first run reads the last 7 days, later ones the time since the last run
TRANSIT_SEARCHES = [
    ('Chennai MTC bus (delay OR breakdown OR shortage OR overcrowded OR commuters OR frequency)', "en"),
    ('சென்னை மாநகர பேருந்து (தாமதம் OR பழுது OR கூட்டம் OR பயணிகள் OR பற்றாக்குறை)', "ta"),
    ('Chennai Metro (delay OR glitch OR "services affected" OR crowd OR "ticketing" OR escalator)', "en"),
    ('சென்னை மெட்ரோ ரயில் (பாதிப்பு OR தாமதம் OR கோளாறு OR கூட்டம்)', "ta"),
    ('Chennai (suburban OR EMU OR MRTS) (delay OR cancelled OR frequency OR overcrowded OR passengers)', "en"),
    ('புறநகர் ரயில் (ரத்து OR தாமதம் OR பயணிகள் OR நெரிசல்) சென்னை', "ta"),
    ('site:dtnext.in Chennai (MTC OR EMU OR suburban OR metro) (passengers OR commuters)', "en"),
]

# The towns of the metropolitan area outside the city. Google also returns bike prices and politics for them, so only headlines that name
# a place on our list and a road or transport word are kept: nothing else reaches the AI
TOWN_SEARCHES = [
    ('(Kancheepuram OR Kanchipuram OR Chengalpattu OR Tiruvallur OR Thiruvallur OR Sriperumbudur OR Mamallapuram) (traffic OR accident OR waterlogging OR road OR bus OR train) -price', "en"),
    ('(Arakkonam OR Tiruttani OR Gummidipoondi OR Ponneri OR Walajabad OR Uthukottai OR Oragadam) (traffic OR accident OR waterlogging OR road OR bus OR train) -price', "en"),
    ('(காஞ்சிபுரம் OR செங்கல்பட்டு OR திருவள்ளூர் OR ஸ்ரீபெரும்புதூர்) (விபத்து OR சாலை OR போக்குவரத்து OR மழைநீர் OR பேருந்து OR ரயில்)', "ta"),
    ('(அரக்கோணம் OR திருத்தணி OR கும்மிடிப்பூண்டி OR பொன்னேரி OR மாமல்லபுரம் OR ஊத்துக்கோட்டை) (விபத்து OR சாலை OR போக்குவரத்து OR பேருந்து OR ரயில்)', "ta"),
]

def town_feeds(last, now=None):
    """The first run reads only 2 days back: a week of these would use up the free AI quota of a day."""
    now = now or datetime.now(timezone.utc)
    return transit_feeds(last or (now - timedelta(hours=42)).isoformat(), now, TOWN_SEARCHES)

def wanted_town(title):
    """Is a headline of the town searches worth the AI's time?"""
    import pipeline
    return bool(mobility(title) and pipeline.GAZ.match(re.sub(r"\s-\s[^-]*$", "", title), fuzzy=False))

def transit_feeds(last, now=None, searches=TRANSIT_SEARCHES):
    """The search addresses. `last` is the ISO time of the last good read of them, or None. A few hours of overlap, because Google lists
    an article some time after it was published."""
    now = now or datetime.now(timezone.utc)
    hours = 168 if not last else min(168, max(30, int((now - datetime.fromisoformat(last)).total_seconds() // 3600) + 6))
    return [f"https://news.google.com/rss/search?q={quote(f'{q} when:{hours}h')}&hl={'en-IN' if hl == 'en' else 'ta'}&gl=IN&ceid=IN:{hl}" for q, hl in searches]

# Publisher feeds that are already Chennai-only (checked 6 Nov 2026). They carry everything the paper prints, so a headline is kept
# only if it looks mobility-related. Add more city-section feeds here.
DIRECT_FEEDS = {
    "https://www.thehindu.com/news/cities/chennai/feeder/default.rss": "The Hindu (Chennai)",
    "https://www.dinamani.com/api/v1/collections/chennai-edition-chennai-all-editions.rss": "Dinamani (Chennai)",
}

def article_text(url):
    """Full article body (embedded X/IG/FB posts inside articles come through as text)."""
    try:
        import trafilatura
        if not allowed(url):
            return ""
        html = trafilatura.fetch_url(url)
        return (trafilatura.extract(html) or "")[:4000] if html else ""
    except Exception:
        return ""

def poll_rss():
    import pipeline
    con, new = db(), 0
    transit, days = transit_feeds(get_cursor(con, "news:transit")), look_back(con, "poll_rss")
    towns = town_feeds(get_cursor(con, "news:towns"))
    import categories
    mine = transit_feeds(get_cursor(con, "news:keywords"), searches=categories.searches()[0])      # keywords that staff added
    title_key = lambda t: re.sub(r"\W+", " ", (t or "").split("\n")[0].lower()).strip()[:120]
    week = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    # the searches overlap: the same headline of the same paper is stored, and read by the AI, once
    had = {(a, title_key(t)) for a, t in con.execute("SELECT author_hash, text FROM raw_posts WHERE source='news' AND fetched_at > ?", (week,))}
    good = good_towns = 0
    for f in [x.replace("{days}", str(days)) for x in FEEDS] + list(DIRECT_FEEDS) + transit + towns + mine:
        try:
            r = requests.get(f, headers=UA, timeout=20)
            r.raise_for_status()
            entries = feedparser.parse(r.content).entries
        except Exception as ex:                      # one broken feed must not stop the others
            logging.warning("news feed failed %s: %s", f[:60], type(ex).__name__); continue
        good += f in transit
        good_towns += f in towns
        for e in entries:
            sid = e.get("id", e.link)
            if con.execute("SELECT 1 FROM raw_posts WHERE source='news' AND source_id=?", (sid,)).fetchone():
                continue
            text = pipeline.clean_text(f"{e.title}. {e.get('summary', '')}")
            if f in DIRECT_FEEDS and not mobility(text) or f in towns and not wanted_town(e.title) or f in mine and not mobility(text):
                continue
            author = DIRECT_FEEDS.get(f) or e.get("source", {}).get("title", "news")
            k = (hashlib.sha256(author.encode()).hexdigest()[:16], title_key(text))
            if k in had:
                continue
            had.add(k)
            posted = datetime(*e.published_parsed[:6], tzinfo=timezone.utc).isoformat() if e.get("published_parsed") else None
            if mobility(e.title):
                text += "\n" + article_text(e.link)    # only fetch bodies for relevant headlines
            new += save(con, "news", sid, text, author, posted, e.link)
        con.commit()                                 # do not hold the write lock during the next request
    if good == len(transit):
        set_cursor(con, "news:transit", datetime.now(timezone.utc).isoformat())
    if good_towns == len(towns):
        set_cursor(con, "news:towns", datetime.now(timezone.utc).isoformat())
    if mine:
        set_cursor(con, "news:keywords", datetime.now(timezone.utc).isoformat())
    con.commit(); logging.info("news: +%d", new)

# ---------- 3b. Reddit via RSS (works only until Reddit ends RSS on 13 Nov 2026) ----------
# Reddit lets an anonymous client make only a handful of requests a minute per IP (it answers 429 with x-ratelimit-reset).
# So the design is: ONE combined request per minute for the newest posts of every Chennai subreddit, a site-wide search
# for Chennai mobility posts in ANY subreddit every 5 minutes, and one keyword search of a single subreddit every 10.
REDDIT_SUBS = ["chennai_greivance"]   # your own test subreddit name(s) (no "r/"): every post there is taken, keyword or not
CITY_SUBS = ["Chennai", "chennaicity", "tamilnadu"]   # public subreddits: only posts that look mobility-related are taken
MULTI_NEW = "https://www.reddit.com/r/" + "+".join(REDDIT_SUBS + CITY_SUBS) + "/new/.rss"
MOBILITY_Q = "traffic OR accident OR flood OR waterlogging OR bus OR metro OR pothole OR signal OR road"
# per-subreddit keyword search (catches older posts the "new" feed no longer shows), used one at a time in rotation
CITY_FEEDS = [f"https://www.reddit.com/r/{sub}/search.rss?q={quote(MOBILITY_Q)}&restrict_sr=1&sort=new" for sub in CITY_SUBS]
FLAIR_FEEDS = [("chennaicity", "Civic Watch")]   # flair text without the emoji
# ponytail: plain-text search matches the flair (flair_name: syntax kept returning 0/429); add a flair check if noisy
CITY_FEEDS += [f"https://www.reddit.com/r/{sub}/search.rss?q={quote(chr(34) + fl + chr(34))}&restrict_sr=1&sort=new"
               for sub, fl in FLAIR_FEEDS]
SITE_FEED = ("https://www.reddit.com/search.rss?q=" + quote(f"Chennai ({MOBILITY_Q})") + "&sort=new&t=day")
OWN_SUBS = {s.lower() for s in REDDIT_SUBS}
REDDIT_RSS_END = datetime(2026, 11, 13, tzinfo=timezone.utc)

def reddit_image(entry):
    """Post image from the RSS entry: media thumbnail, else the first i.redd.it / preview.redd.it link."""
    for m in entry.get("media_thumbnail") or []:
        if m.get("url"):
            return m["url"]
    html = entry.get("summary", "") + (entry.get("content") or [{}])[0].get("value", "")
    m = re.search(r"https://(?:i|preview)\.redd\.it/[^\"'\s<>]+", html)
    return m.group(0).replace("&amp;", "&") if m else None

_rl = {"until": 0.0, "wait": 0}          # rate-limit back-off state

def _poll_reddit(feeds):
    if datetime.now(timezone.utc) >= REDDIT_RSS_END:
        return                                         # Reddit RSS switched off; skip silently
    if time.time() < _rl["until"]:
        return                                         # still inside a rate-limit back-off: do not poke Reddit again
    con, new, seen = db(), 0, set()
    for n, f in enumerate(feeds):
        r = requests.get(f, headers=UA, timeout=20)
        if r.status_code == 429:
            told = float(r.headers.get("retry-after") or r.headers.get("x-ratelimit-reset") or 0)
            _rl["wait"] = min(max(told + 5, _rl["wait"] * 2, 60), 600)     # what Reddit says, doubling while it keeps refusing
            _rl["until"] = time.time() + _rl["wait"]
            logging.warning("reddit 429: pausing Reddit for %d s (keeps the IP out of the penalty box)", _rl["wait"])
            break
        if r.status_code != 200:
            logging.warning("reddit %s", r.status_code)
            continue
        _rl["wait"] = 0
        for e in feedparser.parse(r.content).entries:
            if e.get("id", e.link) in seen:
                continue
            seen.add(e.get("id", e.link))
            body = BeautifulSoup(e.get("summary", ""), "html.parser").get_text(" ", strip=True)
            body = re.sub(r"\s*submitted by\s+/u/\S+.*$", "", body, flags=re.S).strip()   # RSS footer + raw username
            if body.lower().startswith(e.title.lower()):
                body = body[len(e.title):].lstrip(" .")                                   # selftext repeating the title
            text = f"{e.title}. {body}" if body else e.title
            own = any(f"/r/{s}/" in e.link.lower() for s in OWN_SUBS)
            if not own and not mobility(text):                                     # other subreddits: mobility posts only
                continue
            new += save(con, "reddit", e.get("id", e.link), text[:4000],
                        e.get("author", "reddit"), e.get("published") or e.get("updated"), e.link,
                        image=reddit_image(e))
        con.commit()
        if n < len(feeds) - 1:
            time.sleep(8)                              # a second request in the same minute: leave a gap
    con.commit(); logging.info("reddit: +%d", new)

_rot = {"n": 0}

def poll_reddit():
    """Runs every minute. Normally exactly one request; two on every 5th minute."""
    n = _rot["n"]; _rot["n"] += 1
    feeds = [MULTI_NEW]
    if n % 5 == 0:
        feeds.append(SITE_FEED)                        # Chennai mobility posts in ANY subreddit
    elif n % 10 == 7:
        feeds.append(CITY_FEEDS[(n // 10) % len(CITY_FEEDS)])
    return _poll_reddit(feeds)

# ---------- 3c. Reddit via the Arctic Shift public archive (second route to the same posts) ----------
# A free community archive of Reddit: no key, does not use Reddit's own rate limit, and keeps working after Reddit RSS
# ends on 13 Nov 2026. Posts get the same id as the RSS route (t3_<id>), so a post seen by both routes is stored once.
# ponytail: a volunteer service with no guarantees and a few minutes of lag; if it is down the RSS route still runs.
# Set ARCTIC_SHIFT=0 in .env to turn it off.
ARCTIC = "https://arctic-shift.photon-reddit.com/api/posts/search"
_ar = {"until": 0.0, "wait": 0}

def poll_arctic():
    if os.getenv("ARCTIC_SHIFT") == "0" or time.time() < _ar["until"]:
        return
    con, new, seen = db(), 0, 0
    for sub in REDDIT_SUBS + CITY_SUBS:
        cur = get_cursor(con, f"arctic:{sub}")
        after = int(cur) if cur else int(time.time()) - 3 * 3600        # first run: the last 3 h, the active window
        try:
            r = requests.get(ARCTIC, headers=UA, timeout=30,
                             params={"subreddit": sub, "sort": "asc", "limit": 100, "after": after})
        except requests.RequestException as e:
            logging.warning("arctic shift unreachable: %s", e)
            break
        if r.status_code == 429:
            told = float(r.headers.get("retry-after") or r.headers.get("x-ratelimit-reset") or 0)
            _ar["wait"] = min(max(told + 5, _ar["wait"] * 2, 60), 600)
            _ar["until"] = time.time() + _ar["wait"]
            logging.warning("arctic shift 429: pausing for %d s", _ar["wait"])
            break
        if r.status_code != 200:
            logging.warning("arctic shift %s for r/%s", r.status_code, sub)
            continue
        _ar["wait"] = 0
        newest = after
        for p in r.json().get("data") or []:
            created = int(float(p.get("created_utc") or 0))
            newest = max(newest, created)
            seen += 1
            if p.get("removed_by_category"):
                continue                                                  # taken down by moderators or the author
            body = (p.get("selftext") or "").strip()
            if body in ("[removed]", "[deleted]"):
                body = ""
            title = (p.get("title") or "").strip()
            text = f"{title}. {body}" if body else title
            if not text or (sub.lower() not in OWN_SUBS and not mobility(text)):
                continue                                                  # other subreddits: mobility posts only
            img = p.get("url") or ""
            img = img if re.search(r"i\.redd\.it/|\.(jpe?g|png|webp)$", img, re.I) else None
            new += save(con, "reddit", f"t3_{p['id']}", text[:4000], p.get("author", "reddit"),
                        datetime.fromtimestamp(created, timezone.utc).isoformat(),
                        "https://www.reddit.com" + (p.get("permalink") or f"/comments/{p['id']}/"), image=img)
        if newest > after:
            set_cursor(con, f"arctic:{sub}", newest)
        con.commit()
        time.sleep(2)
    con.commit(); logging.info("arctic shift: %d read, +%d new mobility-related", seen, new)

# ---------- 4. Official websites (advisories / service notices) ----------
# Real notices from the agencies themselves. Each page has its own layout, so each gets a small parser that returns
# (title, body, date, link). Only the last 45 days are kept, and only items about running a service. The pipeline then decides
# whether a notice describes an incident. Checked 6 Nov 2026: both sites allow automated reading (CMRL: no restrictions, MTC: no robots.txt).
SERVICE_RE = re.compile(r"service|passenger|timing|schedule|train|bus|route|diversion|disruption|clos|suspend|restor|revis|"
                        r"terminus|station|operat|traffic|metro|breakdown|delay|shift", re.I)
OFFICIAL_MAX_DAYS = 45

def _clean_title(t):
    t = re.sub(r"^View\s*-\s*", "", t.strip())
    return re.sub(r",?\s*PDF,? opens in new tab\s*$", "", t).strip()

def _dated(y, mo, d):
    """A notice that carries only a date belongs to the report of that date, so it counts from the hour the day starts."""
    return datetime(y, mo, d, DAY_START, tzinfo=IST).astimezone(timezone.utc)

def parse_cmrl_press(html, base):
    """Press-release list: each row links to a PDF whose name carries the date (Press-Release-02.11.2026-English.pdf)."""
    out = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        m = re.search(r"Press-Release-(\d{2})\.(\d{2})\.(\d{4})", a["href"])
        title = _clean_title(a.get_text(" ", strip=True))
        if m and len(title) > 15:
            d, mo, y = map(int, m.groups())
            out.append((title, "", _dated(y, mo, d), urljoin(base, a["href"])))
    return out

def parse_mtc(html, base):
    """MTC news and notices: blocks of <h3>title</h3><li>text <h6>Date: dd/mm/yyyy</h6></li>."""
    out = []
    for blk in BeautifulSoup(html, "html.parser").select("div.col-sm-12"):
        h3, h6 = blk.find("h3"), blk.find("h6")
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})", h6.get_text() if h6 else "")
        if not (h3 and m):
            continue
        li = blk.find("li")
        body = li.get_text(" ", strip=True) if li else ""
        body = re.sub(r"Date:\s*\d{2}/\d{2}/\d{4}", "", body).strip()
        d, mo, y = map(int, m.groups())
        out.append((h3.get_text(" ", strip=True), body, _dated(y, mo, d), base))
    return out

# name -> (page, parser, who). The URL is a real page; the date window below keeps old items out.
OFFICIAL_PAGES = {
    "cmrl": ("https://chennaimetrorail.org/press-release/", parse_cmrl_press, "CMRL press release"),
    "mtc_news": ("https://mtcbus.tn.gov.in/Home/news", parse_mtc, "MTC news"),
    "mtc_notice": ("https://mtcbus.tn.gov.in/Home/noticeannouncement", parse_mtc, "MTC notice"),
    # "gctp": add the Chennai Traffic Police advisories page here once a readable page is found
}

# mtcbus.tn.gov.in does not send its intermediate certificate, so Python cannot build the chain (browsers fetch it themselves).
# certs/sectigo_dv_r36.pem is that public intermediate; it chains to a Sectigo root that certifi already trusts. Used for that host only.
_EXTRA_CA = {"mtcbus.tn.gov.in": os.path.join(os.path.dirname(os.path.abspath(__file__)), "certs", "sectigo_dv_r36.pem")}
_bundles = {}

def _verify_for(url):
    host = url.split("/")[2]
    if host not in _EXTRA_CA:
        return True
    if host not in _bundles:
        import certifi, tempfile
        f = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
        f.write(open(certifi.where()).read() + "\n" + open(_EXTRA_CA[host]).read()); f.close()
        _bundles[host] = f.name
    return _bundles[host]

def poll_official():
    con, new = db(), 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=OFFICIAL_MAX_DAYS)
    for name, (url, parser, who) in OFFICIAL_PAGES.items():
        try:
            if not allowed(url):
                logging.info("robots.txt blocks %s", url); continue
            r = requests.get(url, headers=UA, timeout=30, verify=_verify_for(url))
            if r.status_code != 200:
                logging.warning("official %s: HTTP %s", name, r.status_code); continue
            items = parser(r.text, url)
        except Exception as ex:                          # one site being down or changing layout must not stop the others
            logging.warning("official %s failed: %s", name, ex); continue
        for title, body, when, link in items:
            if when < cutoff or not SERVICE_RE.search(f"{title} {body}"):
                continue
            text = f"[Official notice: {who}, {when.astimezone(IST):%d %b %Y}] {title}." + (f" {body}" if body else "")
            sid = f"{name}:{hashlib.sha1((title + link).encode()).hexdigest()[:12]}"
            new += save(con, "official", sid, text[:1500], name, when.isoformat(), link)
    con.commit(); logging.info("official: +%d", new)

# ---------- 4a. Southern Railway, Chennai Division: suburban (EMU/MEMU) line blocks ----------
# The division lists its press releases as PDFs. Each one states the place, the hours and the dates of the block, usually a day or
# more ahead, so a notice is put on the map only on those dates, until the block ends. Blocks with no hours are not shown.
SR_PAGE = "https://sr.indianrailways.gov.in/documents/press-release/preview/815"
SR_TITLE = re.compile(r"PATTERN OF|SUBURBAN|\bM?EMU\b|CANCELL|TIME ?TABLE", re.I)
SR_SKIP = re.compile(r"\bRPF\b|RESTAURANT|EARNINGS", re.I)
_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
IST = timezone(timedelta(hours=5, minutes=30))

def parse_sr_list(html, base):
    """-> [(title, "", date, PDF link)] for train-service notices. The date and title are in the PDF's file name."""
    out = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=re.compile(r"/sr-view/Chennai/.*\.pdf$", re.I)):
        name = unquote(a["href"].rsplit("/", 1)[-1])
        m = re.match(r"\s*(\d{2})\.(\d{2})\.(\d{4})\s*-?\s*(.+)\.pdf$", name, re.I)
        if not m or not SR_TITLE.search(m[4]) or SR_SKIP.search(m[4]):
            continue
        try:
            when = _dated(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"-?\s*PRESS RELEASE\s*-?", "", m[4], flags=re.I)).strip(" -")
        out.append((title, "", when, quote(unquote(urljoin(base, a["href"])), safe=":/")))
    return out

def _sr_dates(s, year):
    """'26th, 28th & 30th November, 1st December 2026' -> ISO dates. A month without a year takes the next year named, else `year`."""
    out, days, open_ = [], [], []
    for d, mon, y in re.findall(r"(\d{1,2})\s*(?:st|nd|rd|th)\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(20\d\d)\b", s, re.I):
        if d:
            days.append(int(d))
        elif mon:
            open_ += [(x, _MONTHS[mon.lower()]) for x in days]; days = []
        else:
            out += [(int(y), m, x) for x, m in open_]; open_ = []
    out += [(year, m, x) for x, m in open_]
    good = []
    for y, m, x in out:
        try: good.append(datetime(y, m, x).date().isoformat())
        except ValueError: pass
    return good

def parse_sr_notice(text, year):
    """-> {ref, place, start, end, dates, trains, revoked: {ref: [dates]}} or None when the notice gives no place, hours and dates."""
    t = re.sub(r"\s+", " ", text)
    ref = re.search(r"No\.? ?(PUB/MAS/[\d/]+\d)", t)
    rev = {}
    for m in re.finditer(r"Press Release No\.? ?(PUB/MAS/[\d/]+\d) dated [\d.]+(.{0,300}?)STANDS? CANCELLED", t, re.I):
        rev[m[1]] = _sr_dates(m[2], year)
    out = {"ref": ref[1] if ref else "", "revoked": rev, "place": None, "dates": []}
    b = re.search(r"block is permitted (.{3,160}?) from (\d{1,2})[:.](\d{2}) ?hrs\.? to (\d{1,2})[:.](\d{2}) ?hrs\.? (?:on|of) (.{3,160}?)(?:\(|\. |Consequently)", t, re.I)
    if b:
        at = re.search(r"\bat (.+?)(?: yard| railway| station|$)", b[1], re.I) or re.search(r"\bbetween (.+?) and ", b[1], re.I)
        nums = set(re.findall(r"Train No\s*[.:]*\s*(\d{5})", t, re.I))
        out.update(place=(at[1] if at else b[1]).strip(), start=f"{int(b[2]):02d}:{b[3]}", end=f"{int(b[4]):02d}:{b[5]}",
                   dates=_sr_dates(b[6], year), trains=len(nums))
    return out

def _pdf_text(data):
    from io import BytesIO
    from pypdf import PdfReader
    return "\n".join(pg.extract_text() or "" for pg in PdfReader(BytesIO(data)).pages)

def sr_active(notices, now):
    """Notices for a block later today or running now: -> [(id, text, posted_at, link)]. The text states the hours."""
    revoked = {}
    for n in notices.values():
        for ref, dates in n["revoked"].items():
            revoked.setdefault(ref, set()).update(dates)
    out, day = [], now.astimezone(IST).date()
    for link, n in notices.items():
        if not n["place"] or day.isoformat() not in n["dates"] or day.isoformat() in revoked.get(n["ref"], ()):
            continue
        at = lambda hm: datetime(day.year, day.month, day.day, int(hm[:2]), int(hm[3:]), tzinfo=IST)
        if now >= at(n["end"]):
            continue
        text = (f"[Official notice: Southern Railway, Chennai Division] Suburban EMU trains cancelled or cut short today at {n['place']} "
                f"for a line block, {n['start']} to {n['end']}" + (f" ({n['trains']} trains listed)." if n["trains"] else "."))
        out.append((f"sr:{hashlib.sha1(link.encode()).hexdigest()[:12]}:{day}", text, iso(now.astimezone(timezone.utc)), link))
    return out

def poll_southern_railway():
    con, now = db(), datetime.now(timezone.utc)
    known = json.loads(get_cursor(con, "sr_notices") or "{}")
    try:
        if not allowed(SR_PAGE):
            logging.info("robots.txt blocks %s", SR_PAGE); return
        r = requests.get(SR_PAGE, headers=UA, timeout=40)
        r.raise_for_status()
        items = [x for x in parse_sr_list(r.text, SR_PAGE) if x[2] > now - timedelta(days=OFFICIAL_MAX_DAYS)]
        if not items:
            logging.warning("southern railway: no notices found, the page layout may have changed")
        else:
            known = {k: v for k, v in known.items() if k in {x[3] for x in items}}
        new = 0
        for title, _, when, link in items:
            if link in known:
                continue
            try:
                p = requests.get(link, headers=UA, timeout=40); p.raise_for_status()
                known[link] = parse_sr_notice(_pdf_text(p.content), when.year)
            except Exception as ex:                      # one unreadable PDF must not stop the rest; it is tried again next time
                logging.warning("southern railway notice failed (%s): %s", title[:60], type(ex).__name__); continue
            new += save(con, "official", f"sr:{hashlib.sha1(link.encode()).hexdigest()[:12]}",
                        f"[Official notice: Southern Railway, Chennai Division, {when.astimezone(IST):%d %b %Y}] {title}.", "sr_chennai", when.isoformat(), link)
            time.sleep(1)
        set_cursor(con, "sr_notices", json.dumps(known))
        logging.info("southern railway: %d notices listed, %d with place, hours and dates, +%d new", len(items),
                     sum(bool(n["place"]) for n in known.values()), new)
    except requests.RequestException as ex:              # site down: the notices already read still apply
        logging.warning("southern railway unreachable: %s", type(ex).__name__)
    live = sr_active(known, now)
    for sid, text, posted, link in live:
        save(con, "official", sid, text, "sr_chennai", posted, link)
    con.commit(); logging.info("southern railway: %d line block(s) today", len(live))

# ---------- 4b. Indian Railways: trains cancelled, diverted, rescheduled or badly delayed ----------
# There is no official public Indian Railways (NTES) API. This uses RailRadar (https://railradar.in), an independent third-party service
# that is NOT affiliated with Indian Railways; its live data comes from public railway feeds and passengers' GPS. It needs a key
# (RAILRADAR_API_KEY, from railradar.in/developers). The free plan is 100 requests a month and non-commercial, so the defaults are frugal:
# one "exceptions" request every 8 hours (about 90 a month). Station boards (delays) cost one request per station per poll, so they are
# off unless you list stations, e.g. RAILWAY_STATIONS=MAS,MS (Chennai Central, Egmore) and have a paid plan.
RAIL_BASE = "https://api.railradar.in/v1"
RAIL_CHENNAI = re.compile(r"chennai|tambaram|egmore|guindy|perambur|pallavaram|moore market|velachery|avadi|t[ih]+ruvallur|gummidip|chengalpattu|"
                          r"ponneri|minjur|ennore|pattabiram|basin bridge|arakkonam|kan?ch(?:ee?|i)puram|t[ih]+rut+ani|kilambakkam", re.I)
RAIL_STATIONS = [c.strip().upper() for c in os.getenv("RAILWAY_STATIONS", "").split(",") if c.strip()]
RAIL_MIN_DELAY = int(os.getenv("RAILWAY_MIN_DELAY", "60"))          # minutes late before a train counts as a disruption
RAIL_EVERY_MIN = int(os.getenv("RAILWAY_POLL_MIN", "480"))

def parse_rail_exceptions(data):
    """-> [(source id, text)] for cancelled / diverted / rescheduled trains that start or end in Chennai."""
    d = data.get("data", data) if isinstance(data, dict) else {}
    out = []
    for t in d.get("trains") or []:
        src, dst = t.get("sourceStationName") or "", t.get("destinationStationName") or ""
        if not RAIL_CHENNAI.search(f"{src} {dst}"):
            continue
        ex = t.get("exceptions") or []
        kinds = sorted({(e.get("type") or "").replace("_", " ").lower() for e in ex if e.get("type")}) or [str(t.get("status") or "disrupted").lower()]
        msg = " ".join(dict.fromkeys(e.get("message", "") for e in ex if e.get("message"))) or t.get("message") or ""
        text = (f"[Indian Railways exception, via RailRadar] Train {t.get('trainNumber')} {t.get('trainName') or ''} "
                f"({src} to {dst}): {', '.join(kinds)}. {msg}").strip()
        out.append((f"exc:{t.get('trainNumber')}:{t.get('startDate')}:{'+'.join(kinds)}", text))
    return out

def parse_rail_board(data, min_delay=RAIL_MIN_DELAY):
    """-> [(source id, text)] for trains on a station board that are cancelled or at least `min_delay` minutes late."""
    d = data.get("data", data) if isinstance(data, dict) else {}
    st = d.get("station") or {}
    out = []
    for x in d.get("trains") or []:
        tr, live = x.get("train") or {}, x.get("live") or {}
        delay = int(live.get("delayMinutes") or 0)
        if live.get("type") == "cancelled":
            what, bucket = "cancelled", "x"
        elif delay >= min_delay:
            what, bucket = f"running {delay} minutes late", str(delay // 30)
        else:
            continue
        text = f"[Indian Railways, via RailRadar] Train {tr.get('number')} {tr.get('name') or ''} at {st.get('name') or st.get('code')}: {what}."
        out.append((f"board:{tr.get('number')}:{live.get('startDate')}:{st.get('code')}:{bucket}", text))
    return out

def poll_railways():
    key = os.getenv("RAILRADAR_API_KEY")
    if not key:
        return
    con, new = db(), 0
    asked = get_cursor(con, "railradar_asked")
    if asked and datetime.now(timezone.utc) - datetime.fromisoformat(asked) < timedelta(hours=8, minutes=-5):
        logging.info("railways: asked less than 8 hours ago, so not again (100 free requests a month)"); con.close()
        return
    calls = [("/trains/exceptions", {"type": "all"}, parse_rail_exceptions)] + [
        (f"/stations/{c}/live", {"hours": 4}, parse_rail_board) for c in RAIL_STATIONS]
    for path, params, parse in calls:
        try:
            r = requests.get(RAIL_BASE + path, params=params, timeout=30, headers={"Authorization": f"Bearer {key}", **UA})
        except Exception as ex:
            logging.warning("railradar %s failed: %s", path, ex); continue
        set_cursor(con, "railradar_asked", datetime.now(timezone.utc).isoformat()); con.commit()
        left = r.headers.get("X-RateLimit-Remaining-Month")
        if r.status_code in (401, 403, 429):
            logging.warning("railradar %s: HTTP %s (key missing/inactive or monthly quota used up); stopping", path, r.status_code); break
        if r.status_code != 200:
            logging.warning("railradar %s: HTTP %s", path, r.status_code); continue
        for sid, text in parse(r.json()):
            added = save(con, "railway", sid, text, "railradar", iso(datetime.now(timezone.utc)), "https://railradar.in/")
            new += added
            if not added:
                planned.relisted(con, sid)               # announced earlier for today, and still listed today
        if left is not None and left.isdigit() and int(left) < 5:
            logging.warning("railradar: only %s requests left this month", left); break
    con.commit(); logging.info("railways: +%d (%d request(s))", new, len(calls))

# ---------- 5. Bluesky search (free account + app password) ----------
BSKY = "https://bsky.social/xrpc"
PLACES = ["Chennai", "Guindy", "Velachery", "Tambaram", "Kathipara", "OMR", "Adyar",
          "Anna Nagar", "Vadapalani", "Koyambedu", "T Nagar", "Porur"]
_bsky = {"jwt": None}

def poll_bluesky():
    if not os.getenv("BSKY_HANDLE"):
        return
    con, new = db(), 0
    since = get_cursor(con, "bsky") or iso(datetime.now(timezone.utc) - timedelta(hours=6))
    newest = since
    for place in PLACES:
        for attempt in range(2):
            if not _bsky["jwt"]:
                s = requests.post(f"{BSKY}/com.atproto.server.createSession", timeout=20, json={
                    "identifier": os.getenv("BSKY_HANDLE"), "password": os.getenv("BSKY_APP_PASSWORD")})
                s.raise_for_status(); _bsky["jwt"] = s.json()["accessJwt"]
            r = requests.get(f"{BSKY}/app.bsky.feed.searchPosts", timeout=20,
                             headers={"Authorization": f"Bearer {_bsky['jwt']}"},
                             params={"q": f"{place} (traffic OR accident OR flooding OR bus OR metro)",
                                     "sort": "latest", "limit": 100, "since": since})
            if r.status_code in (400, 401) and attempt == 0:
                _bsky["jwt"] = None; continue
            break
        if r.status_code != 200:
            continue
        for p in r.json().get("posts", []):
            rec, au = p.get("record", {}), p.get("author", {})
            created = rec.get("createdAt", "")
            new += save(con, "bluesky", p["uri"], rec.get("text", ""), au.get("did"), created,
                        f"https://bsky.app/profile/{au.get('did')}/post/{p['uri'].rsplit('/', 1)[-1]}",      # the account number, not the name
                        meta={"media": next((i.get("fullsize") for i in (p.get("embed") or {}).get("images") or []), None), "reposts": p.get("repostCount"), "replies": p.get("replyCount")})
            newest = max(newest, created)
    set_cursor(con, "bsky", newest)
    con.commit(); logging.info("bluesky: +%d", new)

# ---------- 6. Mastodon hashtag timelines (public, no auth) ----------
MASTODON = "https://mastodon.social"
TAGS = ["chennai", "chennairains", "chennaitraffic", "chennaimetro"]

def poll_mastodon():
    con, new = db(), 0
    for tag in TAGS:
        params = {"limit": 40}
        since = get_cursor(con, f"masto:{tag}")
        if since: params["since_id"] = since
        r = requests.get(f"{MASTODON}/api/v1/timelines/tag/{tag}", params=params, headers=UA, timeout=20)
        if r.status_code != 200:
            continue
        posts = r.json()
        for p in posts:
            text = BeautifulSoup(p["content"], "html.parser").get_text(" ", strip=True)
            new += save(con, "mastodon", p["id"], text, p["account"]["acct"], p["created_at"], p["url"], meta={
                "media": next((m.get("url") or m.get("remote_url") for m in p.get("media_attachments") or []), None), "reposts": p.get("reblogs_count"),
                "replies": p.get("replies_count"), "tagged": [m.get("acct") or "" for m in p.get("mentions") or []]})
        if posts:
            set_cursor(con, f"masto:{tag}", posts[0]["id"])
    con.commit(); logging.info("mastodon: +%d", new)

# ---------- 7. YouTube comments (free quota: search rarely, read comments often) ----------
YT = "https://www.googleapis.com/youtube/v3"


def _yt_get(path, **params):
    """One YouTube Data API call. The key goes in a header, never in the URL: requests copies the full URL into its error
    messages, and from there into the log."""
    return requests.get(f"{YT}/{path}", timeout=20, headers={"x-goog-api-key": os.getenv("YT_API_KEY", "")}, params=params)

# Chennai / Tamil Nadu news channels (channel ids checked against the API). Their uploads playlist is "UU" + id[2:],
# which costs 1 quota unit to read instead of 100 for a search. Live streams show up there too.
NEWS_CHANNELS = {"Puthiya Thalaimurai TV": "UCmyKnNRH0wH-r8I-ceP-dsg", "Polimer News": "UC8Z-VjXBtDJTvq6aqkIskPg",
                 "Thanthi TV": "UC-JFyL0zDFOsPMpuWu39rPA", "News7 Tamil": "UCGyZswzm4G-wEfRQHgMSAuw",
                 "Sun News": "UCYlh4lH762HvHt6mmiecyWQ"}
# These never create an incident. Their headlines are only used to check incidents that came from somewhere else.
VERIFY_CHANNELS = {"News18 Tamil Nadu": "UCat88i6_rELqI_prwvjspRA", "ABP Nadu": "UC730W2Tw77OQ8dOOCKWXaPQ"}
YT_PER_CHANNEL = 10         # videos per channel whose comments are read (1 quota unit each)
YT_MAX_PAGES = 16           # 50 uploads a page, 1 quota unit each: enough for two days of a channel that posts 400 a day
YT_SEARCH = os.getenv("YT_SEARCH") == "1"      # keyword search over all of YouTube; off, so only the channels above are used
# Community posts are not collected: the official API does not offer them, and YouTube's terms do not allow scraping the site.
CHENNAI_WORD = re.compile(r"chennai|சென்னை", re.I)
ROAD_SHOW = re.compile(r"road\s*-?\s*show|ரோடு\s*ஷோ|சாலை\s*வலம்", re.I)      # political rallies, not road problems

def _yt_local(text):
    """Does the text name Chennai or one of its known places?"""
    import pipeline
    return bool(CHENNAI_WORD.search(text) or pipeline.GAZ.match(text, fuzzy=False))

def _yt_rank(title, desc=""):
    """0 = a transport problem in Chennai, 1 = other Chennai video, None = not wanted. The place may be in the description only."""
    clean = ROAD_SHOW.sub(" ", title)
    import pipeline
    if TRANSIT.search(clean) and METRO_CITY.search(clean) and YT_TROUBLE.search(clean) and not pipeline.tr.OTHER_CITY.search(clean):
        return 0                                                      # "suburban trains cancelled": no place needed
    if _yt_local(title) or (mobility(clean) and _yt_local(desc)):
        return 0 if mobility(clean) else None if ROAD_SHOW.search(title) else 1
    return None

# a keyword search also returns food and shopping videos on "Mount Road", so its titles must name an actual problem
YT_TROUBLE = re.compile(r"traffic|accident|\bjam\b|clos(ed|ure)|block|diver(t|sion)|water ?log|flood|pothole|போக்குவரத்து|விபத்து|நெரிசல்|"
                        r"மூட(ல்|ப்ப)|தேங்கி|வெள்ளம்|குழி|"
                        # bus, metro and train trouble
                        r"delay|cancel|breakdown|shortage|overcrowd|glitch|derail|(services?|trains?|buses) (hit|affected|disrupted|suspended)|"
                        r"தாமதம்|ரத்து|பழுது|பழுதா|கோளாறு|பற்றாக்குறை|தடம் ?புர|பயணிகள் அவதி", re.I)
TRANSIT = re.compile(r"\bbus(es)?\b|\bmtc\b|metro|\btrains?\b|\bm?emus?\b|mrts|suburban|பேருந்து|பஸ்|மெட்ரோ|ரயில்", re.I)
METRO_CITY = re.compile(r"suburban|\bemu\b|\bmrts\b|புறநகர்|புறநகா்|மின்சார ?ரயில்|பறக்கும் ?ரயில்|மாநகர(ப்)? ?(பேருந்து|பஸ்)", re.I)      # only Chennai has these in Tamil Nadu

def _yt_intro(desc):
    """The first lines of a description, up to the first link or hashtag: after that it is channel boilerplate."""
    return re.sub(r"\s+", " ", re.split(r"https?://|#|\n\s*\n", desc or "", maxsplit=1)[0]).strip()[:300]

def _yt_videos(con):                                                  # {video_id: title} from both finders
    return {**json.loads(YT_SEARCH and get_cursor(con, "yt_search") or "{}"), **json.loads(get_cursor(con, "yt_news") or "{}")}

def _yt_uploads(name, cid, since, pages=YT_MAX_PAGES):
    """The channel's uploads since `since` (newest first), a page of 50 at a time."""
    out, page = [], None
    for _ in range(pages):
        try:
            r = _yt_get("playlistItems", part="snippet", playlistId="UU" + cid[2:], maxResults=50, **({"pageToken": page} if page else {}))
        except requests.RequestException as ex:
            logging.warning("youtube %s failed: %s", name, type(ex).__name__); break
        if r.status_code != 200:
            logging.info("youtube %s: HTTP %s", name, r.status_code); break
        j = r.json()
        got = [i["snippet"] for i in j.get("items", [])]
        new = [s for s in got if s.get("publishedAt", "") >= since]
        out += new
        page = j.get("nextPageToken")
        if not page or not new:
            break
    return out

def find_yt_news_videos():
    """Latest mobility-related videos (incl. live streams) from the news channels. The title itself is a news report."""
    key = os.getenv("YT_API_KEY")
    if not key:
        return
    con, vids, new = db(), {}, 0
    days = look_back(con, "find_yt_news_videos")
    since = iso(datetime.now(timezone.utc) - timedelta(days=days))
    con.execute("CREATE TABLE IF NOT EXISTS yt_videos(video_id TEXT PRIMARY KEY, channel TEXT, title TEXT, intro TEXT, published_at TEXT)")
    con.execute("DELETE FROM yt_videos WHERE published_at < ?", (iso(datetime.now(timezone.utc) - timedelta(days=7)),))
    for name, cid in {**NEWS_CHANNELS, **VERIFY_CHANNELS}.items():
        items = _yt_uploads(name, cid, since, YT_MAX_PAGES * days // 2)
        for s in items:                                               # every headline is kept as something to check incidents against
            con.execute("INSERT OR REPLACE INTO yt_videos VALUES(?,?,?,?,?)", (s["resourceId"]["videoId"], name, s.get("title", ""),
                                                                               _yt_intro(s.get("description")), s.get("publishedAt")))
        con.commit()
        if name not in NEWS_CHANNELS:
            continue
        found = []
        for s in items:
            vid = s["resourceId"]["videoId"]
            title, intro = s.get("title", ""), _yt_intro(s.get("description"))
            rank = _yt_rank(title, intro) if s.get("publishedAt", "") >= since else None
            if rank is not None:
                found.append((rank, vid, title, intro, s.get("publishedAt")))
        found.sort(key=lambda x: x[0])                                # transport problems first; newest first within each group
        for rank, vid, title, intro, at in found[:YT_PER_CHANNEL]:
            vids[vid] = f"{name}: {title}"
        for rank, vid, title, intro, at in found:
            if rank == 0:                                             # the headline is itself a report
                import pipeline
                named = pipeline.GAZ.match(title, fuzzy=False)
                text = reading.described(title, intro) if reading.ON else title if named or not intro else f"{title}. {intro}"      # the place is often only in the description
                new += save(con, "news", f"yt:{vid}", f"{text} ({name})", name, at, f"https://www.youtube.com/watch?v={vid}")
    set_cursor(con, "yt_news", json.dumps(vids))
    con.commit(); logging.info("youtube news videos: %d tracked, +%d headlines", len(vids), new)

def find_yt_videos():
    """Keyword search for other Chennai videos. Costs 100 units a call, so it runs rarely. Only with YT_SEARCH=1."""
    key = os.getenv("YT_API_KEY")
    if not key or not YT_SEARCH:
        return
    con = db()
    try:
        r = _yt_get("search", part="snippet", type="video", order="date", maxResults=50, regionCode="IN",
                    q="Chennai traffic|Chennai accident|Chennai waterlogging|Chennai road",
                    publishedAfter=iso(datetime.now(timezone.utc) - timedelta(days=1)))
    except requests.RequestException as ex:
        logging.warning("youtube search failed: %s", type(ex).__name__); return
    if r.status_code == 200:
        set_cursor(con, "yt_search", json.dumps(dict([(i["id"]["videoId"], i["snippet"]["title"]) for i in r.json().get("items", [])
                                                 if _yt_rank(i["snippet"]["title"]) == 0 and YT_TROUBLE.search(i["snippet"]["title"])][:5])))
        con.commit()

def poll_yt_comments():
    """Comments that look mobility-related are saved with the video title as context, so 'stuck here 2 hours' under a
    'Velachery flooding' video still gets a place. The prefilter runs on the comment alone, so chatter is dropped."""
    key = os.getenv("YT_API_KEY")
    if not key:
        return
    con, new, seen = db(), 0, 0
    for v, title in _yt_videos(con).items():
        try:
            r = _yt_get("commentThreads", part="snippet,replies", videoId=v, order="time", maxResults=100, textFormat="plainText")
        except requests.RequestException as ex:                       # a network blip: skip this video, keep the job alive
            logging.warning("youtube comments for %s failed: %s", v, type(ex).__name__); continue
        if r.status_code != 200:                                      # comments off, or quota
            continue
        for it in r.json().get("items", []):
            for c in [it["snippet"]["topLevelComment"]] + (it.get("replies") or {}).get("comments", []):
                s = c["snippet"]
                text = s.get("textOriginal", "")
                seen += 1
                if mobility(text):
                    new += save(con, "youtube", c["id"], f"[Comment on video \"{title}\"] {text}",
                                s.get("authorChannelId", {}).get("value"), s.get("publishedAt"),
                                f"https://www.youtube.com/watch?v={v}&lc={c['id']}")
    con.commit(); logging.info("youtube comments: %d read, +%d mobility-related", seen, new)

# ---------- scheduler ----------
JOBS = [(poll_railways, RAIL_EVERY_MIN), (poll_tg_web, 5), (poll_rss, 10), (poll_official, 30), (poll_southern_railway, 30), (poll_reddit, 1), (poll_arctic, 5),
        (poll_bluesky, 10), (poll_mastodon, 10), (find_yt_news_videos, 30), (find_yt_videos, 180), (poll_yt_comments, 10)]
# The minutes apply to FETCH_MODE=live only. YouTube free quota is 10,000 units a day plus 100 searches: live mode uses about 3,100
# units and 8 searches, one daily fetch about 25 units and 1 search.

_fetching = threading.Lock()

def requeue(con, since):
    """Give posts since `since` that never became an incident another reading (used by a catch-up, after rules have improved)."""
    cur = con.execute("UPDATE raw_posts SET processed=0, reject_reason=NULL, llm_tries=0, next_try=NULL "
                      "WHERE processed=1 AND text != '' AND posted_at >= ? AND source NOT IN ('tomtom','railway','citizen','demo') AND NOT EXISTS "
                      "(SELECT 1 FROM incident_reports r WHERE r.source=raw_posts.source AND r.source_id=raw_posts.source_id)", (since,))
    con.commit()
    return cur.rowcount

def yesterday():
    """Start of yesterday's report, as a UTC ISO string."""
    import pipeline
    return pipeline.day_begins(pipeline.report_today() - timedelta(days=1)).isoformat()

def _read_sources():
    """Every source once, one after another. One source failing never stops the rest. -> {job: state}"""
    _run.update(sources={fn.__name__: "waiting" for fn, _ in JOBS})
    for fn, _ in JOBS:
        _run["sources"][fn.__name__] = "reading"
        state = run_job(fn)
        con = db(); note_result(con, fn.__name__, state); con.commit(); con.close()
        _run["sources"][fn.__name__] = state
    return dict(_run["sources"])

def _clean_up():
    """Remove YouTube texts older than 30 days. If it fails, the fetch still counts and the clean-up is tried again tomorrow."""
    import retention
    con = db()
    try:
        logging.info("youtube texts older than %d days removed from %d report(s)", retention.DAYS, retention.clean_youtube(con))
        retention.clean_benchmark()
        logging.info("authors older than %d days forgotten in %d row(s), texts of %d dropped post(s) removed", people.DAYS, people.forget(con), kept.clean_dropped(con))
    except Exception:
        con.rollback(); logging.exception("youtube clean-up failed")
    finally:
        con.close()                                      # else its unfinished write would keep the database locked

def fetch_all(catch_up=False):
    """The daily fetch at FETCH_HOUR. It completes the report of yesterday (from DAY_START to DAY_START) and of every missed day before it; each
    post goes to the day on which it was posted, however late the fetch runs. days.close_due publishes them at PUBLISH_HOUR."""
    if not _fetching.acquire(blocking=False):
        logging.info("fetch already running"); return
    try:
        logging.info("daily fetch: started")
        _start_run("daily")
        started = datetime.now(timezone.utc)
        con = db(); set_cursor(con, "fetch_started", started.isoformat()); con.commit(); con.close()
        result = _read_sources()
        logging.info("daily fetch: %s", ", ".join(f"{k} {v}" for k, v in result.items()))
        con = db()
        try:                                             # first note that it is done: nothing after this may make it look undone
            if any(v in ("ok", "partly") for v in result.values()):
                set_cursor(con, "last_fetch", datetime.now(timezone.utc).isoformat())
                _note_fetched(con, started)
            else:
                logging.warning("daily fetch: no source answered, so it does not count as done")
            con.commit()
            if catch_up:
                logging.info("catch-up: %d earlier posts will be read again", requeue(con, yesterday()))
        finally:
            con.close()
        _clean_up()
        logging.info("daily fetch: finished, next one at %02d:00", FETCH_HOUR)
    finally:
        _run["finished_at"] = _run["finished_at"] or datetime.now(timezone.utc).isoformat()
        _fetching.release()

# ---------- Sync now: the same sources, on request ----------
SYNC_GAP, SYNC_PER_DAY = timedelta(minutes=10), 6
_run = {"kind": None, "started_at": None, "finished_at": None, "sources": {}, "last_incident": 0, "last_post": 0}

def _start_run(kind):
    con = db()
    top = lambda q: (con.execute(q).fetchone() or [0])[0] or 0
    try:
        last = top("SELECT max(id) FROM incidents")
    except sqlite3.OperationalError:                     # the pipeline has not made its tables yet
        last = 0
    _run.update(kind=kind, started_at=datetime.now(timezone.utc).isoformat(), finished_at=None, sources={}, last_incident=last,
                last_post=top("SELECT max(rowid) FROM raw_posts"))
    con.close()

def sync_wait(con, now=None):
    """-> (when the next sync may start or None for now, how many are left today)."""
    now = now or datetime.now(timezone.utc)
    done = [datetime.fromisoformat(x) for x in json.loads(get_cursor(con, "sync_times") or "[]")]
    mine = [x for x in done if x.astimezone(IST).date() == now.astimezone(IST).date()]
    left = max(0, SYNC_PER_DAY - len(mine))
    if not left:
        return (now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc), 0
    if done and now < done[-1] + SYNC_GAP:
        return done[-1] + SYNC_GAP, left
    return None, left

def start_sync():
    """Start one sync in the background. -> 'started', 'running' (a sync or the daily fetch is at work) or 'wait'."""
    if not _fetching.acquire(blocking=False):
        return "running"
    try:
        con = db()
        wait, _ = sync_wait(con)
        if wait:
            con.close(); _fetching.release()
            return "wait"
        times = json.loads(get_cursor(con, "sync_times") or "[]")[-(SYNC_PER_DAY - 1):]
        set_cursor(con, "sync_times", json.dumps(times + [datetime.now(timezone.utc).isoformat()])); con.commit(); con.close()
        _start_run("sync")
        threading.Thread(target=_sync, daemon=True).start()
    except Exception:
        _fetching.release(); raise
    return "started"

def _sync():
    """Adds to today's record. It never closes a day and does not count as the daily fetch, so neither last_fetch nor close_before is set."""
    import pipeline
    try:
        _only_since["at"] = pipeline.day_begins(pipeline.report_today())
        result = _read_sources()
        if any(v in ("ok", "partly") for v in result.values()):
            con = db(); set_cursor(con, "last_ok", datetime.now(timezone.utc).isoformat()); con.commit(); con.close()
        logging.info("sync: %s", ", ".join(f"{k} {v}" for k, v in result.items()))
    finally:
        _only_since["at"] = None
        _run["finished_at"] = datetime.now(timezone.utc).isoformat()
        _fetching.release()

def fetch_if_due():
    """Every 15 minutes: a fetch that was missed (laptop off or asleep), or that got no answer, is done now."""
    con = db(); last = get_cursor(con, "last_fetch"); con.close()
    if last is None or fetch_due(last):
        fetch_all(last is None)                          # the first run also re-reads yesterday

def fetch_due(last, now=None):
    """Has today's fetch been missed (laptop off or asleep at the fetch hour)?"""
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    due = now.replace(hour=FETCH_HOUR, minute=0, second=0, microsecond=0)
    if now < due:                                        # started before today's hour: yesterday's may have been missed too
        due -= timedelta(days=1)
    return last is None or datetime.fromisoformat(last) < due

def _add_daily(s):
    con = db(); last = get_cursor(con, "last_fetch"); con.close()
    # a laptop asleep at the fetch hour runs it on waking (no grace limit), and only once
    s.add_job(fetch_all, "cron", hour=FETCH_HOUR, minute=0, timezone="Asia/Kolkata", misfire_grace_time=None, coalesce=True, max_instances=1)
    s.add_job(fetch_if_due, "interval", minutes=15, next_run_time=datetime.now(timezone.utc), misfire_grace_time=None, max_instances=1, coalesce=True)
    if last is not None and not fetch_due(last):
        logging.info("daily fetch: next one at %02d:00", FETCH_HOUR)

def _add_jobs(s):
    if DAILY:
        return _add_daily(s)
    now = datetime.now()
    for fn, minutes in JOBS:
        # ponytail: Reddit RSS allows ~1 request per several seconds per IP, so stagger its jobs
        delay = {poll_yt_comments: 1, poll_arctic: 2}.get(fn, 0)
        start = now + timedelta(minutes=delay)
        s.add_job(live_job(fn), "interval", minutes=minutes, next_run_time=start, max_instances=1)

def start_background():
    """Used by app.py so one command runs collectors + pipeline + map."""
    s = BackgroundScheduler()
    _add_jobs(s)
    import busspeed                                      # its own timetable, apart from the daily fetch; decides itself whether it may run
    s.add_job(busspeed.job, "cron", hour="6-23", minute="0,15,30,45", second=20, timezone="Asia/Kolkata", misfire_grace_time=300, coalesce=True, max_instances=1)
    s.start()
    return s

if __name__ == "__main__":
    import sys
    if "--fetch-now" in sys.argv:                        # one fetch from yesterday until now; a running server reads the results
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
        import pipeline; pipeline.db().close()           # makes sure every column exists
        fetch_all(catch_up=True)
    else:
        s = BlockingScheduler()
        _add_jobs(s); s.start()
