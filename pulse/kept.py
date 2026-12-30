"""
What happens to a post that does not become an incident on the main list.

A complaint from the Chennai area is kept, with a label: No location, Low information, Uncategorised or Set aside. They sit behind one filter,
"More reports". News of projects, tenders and policy goes to a separate hidden list, Updates. Only a post that is clearly something else (not about
transport, another city, spam) is dropped: its text is removed after 8 days, and the link, the reason and the date stay.

post_meta holds what a platform says about a post: its photo or video link, the place tag (a hint, not proof), shares and replies, and the
agencies it tags. Never a person's name, username or home place.
"""
import json, re
from datetime import datetime, timedelta, timezone
import cma, story
import taxonomy as tx
import transit as tr

STATES = ("No location", "Low information", "Uncategorised", "Set aside")
TEXT_DAYS = 8                  # the news reader compares headlines over 8 days, and a new keyword is tried on the posts of the last 7
UPDATE_DAYS = 180              # how long a project news item is compared with new problems

# accounts of agencies. Everybody else who is tagged is a person or a paper and is not stored
AGENCIES = {"MTC": r"mtc_?chennai|mtcbus\w*|mtcchennai\w*", "CMRL": r"chennaimetro|cmrl\w*|cmrlofficial", "Greater Chennai Corporation": r"chennaicorp|gccchennai|greaterchennaicorp\w*",
            "Chennai Traffic Police": r"chennaitraffic|gctp\w*|chennai_?traffic_?police|cctpolice\w*", "Greater Chennai Police": r"chennaipolice_?|greaterchennaipolice",
            "Southern Railway": r"gmsrailway|southernrailway|drmchennai|srailway\w*", "Chennai Metro Water": r"chennaimetrowater|cmwssb\w*",
            "CUMTA": r"cumta\w*", "Tamil Nadu Highways": r"tnhighways\w*", "NHAI": r"nhai_?official|nhai\w*"}
AGENCIES = {k: re.compile(rf"(?:{v})$", re.I) for k, v in AGENCIES.items()}

UPDATE = re.compile(r"\btender|\bcrore|\bproject|\bproposal|\bproposed\b|\bsanction|\bfund(?:s|ed|ing)?\b|\binaugurat|\bfoundation stone|\bnew (?:bus|metro|train|flyover|bridge|road|line|station|route)|"
                    r"\bto (?:get|build|construct|widen|introduce)\b|\bwork(?:s)? (?:begins?|starts?|started|begun|has started|to begin|under ?way)|\bfeasibility|\bDPR\b|\bpolicy\b|\bphase (?:2|ii)\b|"
                    r"கோடி|டெண்டர்|ஒப்பந்த|திட்ட|அடிக்கல்|பணிகள்? (?:தொடக்க|தொடங்க|தீவிர)|புதிய (?:பேருந்து|மேம்பால|பால|சாலை|ரயில்|மெட்ரோ)", re.I)
POLITICS = re.compile(r"\b(?:dmk|admk|aiadmk|bjp|tvk|ntk|pmk|congress|stalin|eps|modi|annamalai|udhayanidhi|seeman|minister|mla|mp|govt|government|election|vote)\b|திமுக|அதிமுக|பாஜக|தவெக|காங்கிரஸ்|ஸ்டாலின்|விஜய்|அமைச்சர்|ஆட்சி|தேர்தல்|ஓட்டு", re.I)
ROAD = {"pothole", "road_closed", "road_work", "obstruction"}           # one piece of road work answers any of these

def init(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS post_meta(source TEXT, source_id TEXT, media TEXT, place_tag TEXT, reposts INTEGER, replies INTEGER, agencies TEXT, at TEXT, PRIMARY KEY(source, source_id));
    CREATE TABLE IF NOT EXISTS kept_posts(source TEXT, source_id TEXT, state TEXT, why TEXT, main_category TEXT, sub_category TEXT, place_said TEXT, summary TEXT, at TEXT, PRIMARY KEY(source, source_id));
    CREATE TABLE IF NOT EXISTS updates(source TEXT, source_id TEXT, sub_category TEXT, place TEXT, lat REAL, lon REAL, radius_m INTEGER, summary TEXT, at TEXT, PRIMARY KEY(source, source_id));
    """)
    try: con.execute("ALTER TABLE raw_posts ADD COLUMN dropped_at TEXT")
    except Exception: pass


def once(con):
    """Bring what was stored before this feature under it, one time: salt the old author hashes and label the complaints that had no place. No AI, no text is changed."""
    import people
    if con.execute("SELECT 1 FROM cursors WHERE source='kept:once'").fetchone():
        return 0
    people.salt_old(con)
    n = 0
    for r in con.execute("SELECT * FROM raw_posts WHERE reject_reason IS NOT NULL AND processed=1 AND source NOT IN ('tomtom', 'railway')").fetchall():
        p, why = dict(r), r["reject_reason"]
        # what was already older than a week when it was collected never belonged to a daily record
        state = state_of(why) if r["posted_at"] and (r["posted_at"][:10] >= (datetime.fromisoformat(r["fetched_at"]) - timedelta(days=7)).date().isoformat()) else None
        if not state or tr.OTHER_CITY.search(p["text"] or "") and not tr.CHENNAI.search(p["text"] or "") or cma.another_city(p["text"]):
            continue
        said = why.split(" · ", 1)[-1].split(" at ")[0]
        sub = said if said in tx.SUBS else next((i for i, s in tx.SUBS.items() if tx.label(i) == said), None) or tx.classify(p["text"] or "")[0] or tx.FROM_OLD.get(said)
        n += keep(con, p, state, plain(why), {"sub_category": sub, "_stored": True})
    con.execute("INSERT OR REPLACE INTO cursors VALUES('kept:once', ?)", (datetime.now(timezone.utc).isoformat(),))
    con.commit()
    return n


def state_of(why):
    """The label for a reason the pipeline gives. None: not a kept complaint."""
    if why.startswith(("No Chennai location found", "Location too vague", "No Chennai line", cma.OUTSIDE + " · nothing says")):
        return "No location"
    return "Set aside" if why.startswith(("Too old, or a 'cleared'", "Old news")) else None


def plain(why):
    if why.startswith(cma.OUTSIDE):
        return "The place name exists in other towns too, and nothing in the post says it is the one here"
    if why.startswith("Location too vague"):
        return "The place is too vague to find"
    if why.startswith("Old news"):
        return why.replace(" · ", ": ")
    if why.startswith("Too old"):
        return "Too old when it was read, or it says a problem is over that was not on the list"
    return "No place is named that could be found on the map"


# ---------------------------------------------------------------- what a platform says about a post
def tags(text):
    """Hashtags. Mastodon's text has a space after the sign."""
    return list(dict.fromkeys(m for m in re.findall(r"(?<![\w&/])#\s?([^\W\d_][^\s#.,;:!?…()\"'/\\]*)", text or "")))[:15]


def agencies(text, tagged=()):
    names = [str(x).split("@")[0] for x in tagged] + re.findall(r"@\s?([A-Za-z0-9_]{3,})", text or "")
    return [a for a, rx in AGENCIES.items() if any(rx.match(n) for n in names)]


def note(con, source, sid, text, meta):
    """Called by the collectors for a new post. `meta`: media, place_tag, reposts, replies, tagged (accounts; only agencies are kept)."""
    meta = meta or {}
    found = agencies(text, meta.get("tagged") or ())
    row = [meta.get(k) for k in ("media", "place_tag")] + [None if source == "youtube" else meta.get(k) for k in ("reposts", "replies")]
    if any(x is not None for x in row) or found:
        con.execute("INSERT OR IGNORE INTO post_meta VALUES(?,?,?,?,?,?,?,?)", (source, str(sid), *row, json.dumps(found) if found else None, datetime.now(timezone.utc).isoformat()))


# ---------------------------------------------------------------- the decision
def here(p, ext, gaz, local):
    """Something ties the post to the Chennai area."""
    text = p["text"] or ""
    return cma.about(text, local) or bool(gaz.match(text, fuzzy=False)) or any(gaz.match(str(m), fuzzy=False) for m in ext.get("location_mentions") or [] if str(m) in text)


def sort_out(p, ext, gaz, local=False):
    """A post that was read and is no incident -> (state, reason). The state is one of STATES, "Updates", or None for a post that is dropped."""
    text = p["text"] or ""
    if cma.another_city(text) or tr.OTHER_CITY.search(text) and not tr.CHENNAI.search(text):
        return None, "About another city"
    why = ext.get("why_not")
    if ext.get("_fallback") or why not in ("vague", "old", "update", "politics", "other_city", "spam", "other", "opinion", "predicted"):       # the AI did not say: only plain signs count
        news = p["source"] in ("news", "official")
        why = "update" if news and UPDATE.search(text) else "politics" if not news and POLITICS.search(story.own_words(text)) else "other"
    if why == "other" and ext.get("certainty") in ("opinion", "predicted") and tx.classify(story.own_words(text))[0]:
        why = ext["certainty"]                              # a view or a guess about transport here, not a report
    if ext.get("is_mobility"):
        why = "vague"                                       # read as a complaint, but the AI was not sure of it
    if why == "politics":
        return "Set aside", "Political text that names no transport problem"
    if why in ("vague", "old", "update", "opinion", "predicted") and here(p, ext, gaz, local):
        return {"vague": ("Low information", "A complaint, but it says too little to act on"), "old": ("Set aside", "About something that was over before the post"),
                "opinion": ("Set aside", "An opinion, not a report of a problem"), "predicted": ("Set aside", "A prediction, not something that happened"),
                "update": ("Updates", "News of a project, tender or policy")}[why]
    return None, {"other_city": "About another city", "spam": "Advertisement or joke"}.get(why, "Not about a transport problem")


def clear(con, p):
    """A post that is read again starts without a label."""
    for t in ("kept_posts", "updates"):
        con.execute(f"DELETE FROM {t} WHERE source=? AND source_id=?", (p["source"], p["source_id"]))
    con.execute("UPDATE raw_posts SET dropped_at=NULL WHERE source=? AND source_id=? AND dropped_at IS NOT NULL", (p["source"], p["source_id"]))


def keep(con, p, state, why, ext):
    """-> 1. A place is stored only in the words of the post: "" = none is named, NULL = not recorded (stored before this feature)."""
    text = p["text"] or ""
    places = [str(m).strip() for m in ext.get("location_mentions") or [] if m and str(m) in text and str(m) != text and len(str(m)) <= 60]
    sub = ext.get("sub_category") or ext.get("said_sub")
    con.execute("INSERT OR REPLACE INTO kept_posts VALUES(?,?,?,?,?,?,?,?,?)", (p["source"], p["source_id"], state, why, tx.main_of(sub), sub if sub in tx.SUBS else None,
                None if ext.get("_stored") else ", ".join(dict.fromkeys(places))[:120], (ext.get("summary") or "")[:120] or None, datetime.now(timezone.utc).isoformat()))
    return 1


def save_update(con, p, ext, gaz):
    names = [str(m) for m in ext.get("location_mentions") or [] if m and str(m) in (p["text"] or "") and str(m) != p["text"]]
    g = next((g for g in (gaz.match(m) for m in names) if g), None) or gaz.match(p["text"] or "", fuzzy=False)
    sub = ext.get("said_sub") or tx.classify(p["text"] or "")[0]
    con.execute("INSERT OR REPLACE INTO updates VALUES(?,?,?,?,?,?,?,?,?)", (p["source"], p["source_id"], sub if sub in tx.SUBS else None, *((g["name"], g["lat"], g["lon"], g["radius_m"]) if g else (None,) * 4),
                (ext.get("summary") or "")[:120] or None, datetime.now(timezone.utc).isoformat()))


def drop(con, p):
    con.execute("UPDATE raw_posts SET dropped_at=? WHERE source=? AND source_id=?", (datetime.now(timezone.utc).isoformat(), p["source"], p["source_id"]))


def clean_dropped(con, now=None):
    """Posts dropped more than 8 days ago lose everything but link, reason and dates. Posts dropped before this feature carry no mark and are not touched. -> number"""
    cut = ((now or datetime.now(timezone.utc)) - timedelta(days=TEXT_DAYS)).isoformat()
    old = "SELECT source, source_id FROM raw_posts WHERE dropped_at < ? AND text != '' AND NOT EXISTS (SELECT 1 FROM incident_reports r WHERE r.source=raw_posts.source AND r.source_id=raw_posts.source_id)"
    rows = [tuple(r) for r in con.execute(old, (cut,)).fetchall()]
    con.executemany("DELETE FROM post_meta WHERE source=? AND source_id=?", rows)
    con.executemany("UPDATE raw_posts SET text='', author_hash=NULL, image_url=NULL, lat=NULL, lon=NULL WHERE source=? AND source_id=?", rows)
    con.commit()
    return len(rows)


# ---------------------------------------------------------------- reading it back
def _has(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='kept_posts'").fetchone())      # an older demo copy has none


def meta_of(r):
    return {"hashtags": tags(r["text"]), "agencies": json.loads(r["agencies"] or "[]") or agencies(r["text"]), "media": r["media"] or r["image_url"], "place_tag": r["place_tag"],
            "coordinates": [r["lat"], r["lon"]] if r["lat"] is not None else None, "reposts": r["reposts"], "replies": r["replies"]}


def more(con, on):
    """The kept posts of one date -> {"counts", "total", "items"}. The same words sent again are one item with a count of copies."""
    import pipeline as p
    out, seen = [], {}
    for r in con.execute("SELECT k.*, r.text, r.url, r.posted_at, r.fetched_at, r.image_url, r.lat, r.lon, m.media, m.place_tag, m.reposts, m.replies, m.agencies FROM kept_posts k "
                         "JOIN raw_posts r ON r.source=k.source AND r.source_id=k.source_id LEFT JOIN post_meta m ON m.source=k.source AND m.source_id=k.source_id "
                         "WHERE report_day(COALESCE(r.posted_at, r.fetched_at))=? AND COALESCE(r.is_test, 0)=0 AND NOT EXISTS (SELECT 1 FROM incident_reports i WHERE i.source=k.source AND i.source_id=k.source_id) "
                         "ORDER BY r.posted_at DESC", (on,)) if _has(con) else ():
        same = (r["state"], p._norm(story.own_words(r["text"]))[:300])
        if same[1] and same in seen:
            seen[same]["copies"] += 1
            continue
        x = {"key": f"{r['source']}:{r['source_id']}", "state": r["state"], "why": r["why"], "main_category": r["main_category"], "sub_category": r["sub_category"],
             "place_said": r["place_said"], "summary": r["summary"], "text": r["text"], "platform": "youtube" if r["source_id"].startswith("yt:") else r["source"],
             "url": r["url"] if (r["url"] or "").startswith("http") else None, "posted_at": r["posted_at"], "collected_at": r["fetched_at"],
             "language": p.detect_language(r["text"] or ""), "copies": 1, "meta": meta_of(r)}
        seen[same] = x
        out.append(x)
    # a problem that fits no category is an incident with a place; it waits here until a person files it
    for i in con.execute("SELECT id, place, summary, first_seen, main_category, sub_category FROM incidents WHERE sub_category=? AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') "
                         "AND verification != 'rejected' AND EXISTS (SELECT 1 FROM incident_days d WHERE d.incident_id=incidents.id AND d.date=?) ORDER BY id DESC", (tx.NOWHERE, on)):
        r = con.execute("SELECT r.source, r.source_id, r.text, r.url, r.posted_at, r.image_url, p.fetched_at, p.lat, p.lon, m.media, m.place_tag, m.reposts, m.replies, m.agencies, "
                        "(SELECT count(*) FROM incident_reports c WHERE c.incident_id=r.incident_id) AS n FROM incident_reports r LEFT JOIN raw_posts p ON p.source=r.source AND p.source_id=r.source_id "
                        "LEFT JOIN post_meta m ON m.source=r.source AND m.source_id=r.source_id WHERE r.incident_id=? AND COALESCE(r.is_test, 0)=0 ORDER BY r.posted_at LIMIT 1", (i["id"],)).fetchone()
        if r:
            out.append({"key": f"incident:{i['id']}", "incident_id": i["id"], "state": "Uncategorised", "why": "It fits none of the categories. A person has to file it", "main_category": i["main_category"],
                        "sub_category": i["sub_category"], "place_said": i["place"], "summary": i["summary"], "text": r["text"], "platform": r["source"],
                        "url": r["url"] if (r["url"] or "").startswith("http") else None, "posted_at": r["posted_at"], "collected_at": r["fetched_at"],
                        "language": p.detect_language(r["text"] or ""), "copies": r["n"], "meta": meta_of(r)})
    return {"date": on, "counts": {s: sum(x["state"] == s for x in out) for s in STATES}, "total": len(out), "items": out}


def _updates(con):
    since = (datetime.now(timezone.utc) - timedelta(days=UPDATE_DAYS)).isoformat()
    return [dict(r) for r in con.execute("SELECT u.*, r.text, r.url, r.posted_at FROM updates u JOIN raw_posts r ON r.source=u.source AND r.source_id=u.source_id "
                                         "WHERE COALESCE(r.posted_at, r.fetched_at) > ? ORDER BY r.posted_at DESC", (since,))] if _has(con) else []


def answers(u, inc):
    """Is this project news about the same place and the same kind of problem as the incident?"""
    import pipeline as p
    a, b = u["sub_category"], inc["sub_category"]
    if not a or not b or not u["place"] or not (a == b or {a, b} <= ROAD):
        return False
    if u["place"] == inc["place"]:
        return True
    return u["lat"] is not None and inc["lat"] is not None and p.haversine_m(u["lat"], u["lon"], inc["lat"], inc["lon"]) <= p.MIN_RADIUS_M


def _shown(u):
    import publishers
    head = (u["text"] or "").split("\n")[0].strip()
    return {"title": head[:200], "url": u["url"] if (u["url"] or "").startswith("http") else None, "posted_at": u["posted_at"], "publisher": publishers.publisher(u)}


def work_for(con, inc, updates=None):
    """"Work already planned": the project news that matches an incident, newest first. For its report, never for the main page."""
    return [_shown(u) for u in (_updates(con) if updates is None else updates) if answers(u, inc)][:3]


def updates(con):
    """The hidden list, each item with the open or past incidents it matches."""
    rows = _updates(con)
    incs = con.execute("SELECT id, sub_category, place, lat, lon FROM incidents WHERE COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged')").fetchall() if rows else []
    return [{**_shown(u), "sub_category": u["sub_category"], "place": u["place"], "incidents": [i["id"] for i in incs if answers(u, i)][:10]} for u in rows]
