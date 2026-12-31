"""
How well does the system read real posts? Scores it against the answers a person checked on the page /benchmark.

    python benchmark/real_eval.py                     score what the system stored (benchmark/real_before.json). No AI
    python benchmark/real_eval.py --snapshot          write down what the database says now about these posts. No AI
    python benchmark/real_eval.py --run after.json    read all posts again with the present code in an empty database (about 1 AI call for 10 posts), then score
    python benchmark/real_eval.py after.json          score that again, beside the "before" numbers
    --final   also list what is wrong in the hidden part. Only for the end: the hidden part must never guide a change

These posts were chosen on purpose (every accepted post, the known misses, and difficult rejected ones), so the numbers compare two versions of the
system. They do not say what share of all complaints in Chennai is found.
A missed real complaint is worse than an extra post, so recall is the first number.
"""
import json, os, sqlite3, sys, tempfile, time
from datetime import datetime, timedelta, timezone
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))

POSTS, BEFORE = os.path.join(HERE, "real_posts.json"), os.path.join(HERE, "real_before.json")
CONFIRMED = ("corroborated", "agency_confirmed")
NOWHERE = {"", "whole network", "not stated", "none"}

def load(path):
    return json.load(open(path, encoding="utf8"))

def _norm(s):
    s = " ".join((s or "").lower().replace("–", "-").replace("'", "").replace("’", "").split())
    return "" if s in NOWHERE else s

_alias = {}
def _place(s):
    """One spelling for one place: the first name of our own place list."""
    import pipeline as p
    s = _norm(s)
    if s and s not in _alias:
        hit = p.GAZ.match(s, fuzzy=False) if " - " not in s else None
        _alias[s] = _norm(hit["name"]) if hit and _norm(hit["name"]) in s else s
    return _alias.get(s, s)

def fits(field, answer, got, stated=True):
    want = [answer[field], *answer["also_ok"][field]]
    if field == "event_date" and not stated:            # the page says only "reported on": right when the post gives no day, or when it was that day
        return None in want or got in want
    if field == "place":
        return _place(got) in {_place(w) for w in want}
    return got in want

def _r(a, b):
    return round(a / b, 3) if b else None

def score(posts, events, got):
    """posts: checked answers. got: key -> {"kept", "incident", "sub_category", "place", "event_date", "verification"}."""
    posts = [x for x in posts if x["key"] in got]
    real, kept = [x for x in posts if x["answer"]["is_problem"]], [x for x in posts if got[x["key"]]["kept"]]
    both = [x for x in real if got[x["key"]]["kept"]]
    out = {"posts": len(posts), "real_problems": len(real), "kept": len(kept), "missed": len(real) - len(both), "kept_wrongly": len(kept) - len(both),
           "keep_recall": _r(len(both), len(real)), "keep_precision": _r(len(both), len(kept))}
    if not any(g["kept"] is False and "why" not in g for g in got.values()):       # not on the main list, but not lost: in Upcoming (no reason against it) or under "More reports"
        safe = lambda x: got[x["key"]]["kept"] or got[x["key"]]["why"] is None or got[x["key"]].get("label") not in (None, "Updates")
        out["seen_recall"] = _r(sum(map(safe, real)), len(real))
        out["more_other"] = sum(safe(x) and not got[x["key"]]["kept"] for x in posts if not x["answer"]["is_problem"])
    for f in ("sub_category", "place", "event_date"):
        out[f] = _r(sum(fits(f, x["answer"], got[x["key"]][f], got[x["key"]]["stated"]) for x in both), len(both))
    # duplicates: every pair of kept posts. Same event and same incident = right
    pairs = [(a["answer"]["event_id"] is not None and a["answer"]["event_id"] == b["answer"]["event_id"], got[a["key"]]["incident"] == got[b["key"]]["incident"])
             for i, a in enumerate(both) for b in both[i + 1:]]
    tp = sum(g and s for g, s in pairs)
    out["pair_precision"], out["pair_recall"] = _r(tp, sum(s for _, s in pairs)), _r(tp, sum(g for g, _ in pairs))
    # verdicts, one for each incident: a real event should be confirmed, anything else should not. Events marked "unsure" are left out
    seen = {}
    for x in kept:
        e = x["answer"]["event_id"] if x["answer"]["is_problem"] else None
        truth = "no" if not x["answer"]["is_problem"] else events.get(e, {}).get("happened", "unsure")
        seen.setdefault(got[x["key"]]["incident"], {"truth": [], "said": got[x["key"]]["verification"] in CONFIRMED})["truth"].append(truth)
    judged = [("yes" in v["truth"], v["said"]) for v in seen.values() if "yes" in v["truth"] or set(v["truth"]) == {"no"}]
    out["verdicts_right"], out["verdicts"] = _r(sum(a == b for a, b in judged), len(judged)), len(judged)
    return out

def wrong(posts, got):
    for x in posts:
        g, a = got.get(x["key"]), x["answer"]
        if not g:
            continue
        if a["is_problem"] != g["kept"]:
            yield ("MISSED " if a["is_problem"] else "EXTRA  ") + x["text"].split('"] ')[-1][:90].strip() + (f"   [{g['why']}]" if g.get("why") else "")
        elif g["kept"] and (bad := [f"{f}: {g[f] or '-'}, should be {a[f] or '-'}" for f in ("sub_category", "place", "event_date") if not fits(f, a, g[f], g["stated"])]):
            yield "WRONG  " + x["text"].split('"] ')[-1][:70].strip() + "   " + "; ".join(bad)

def answers_of(con, keys):
    """What the database says about each post."""
    import details, pipeline as p
    out = {}
    for key in keys:
        source, sid = key.split(":", 1)
        r = con.execute("SELECT i.*, r.posted_at AS post_time FROM incident_reports r JOIN incidents i ON i.id=r.incident_id WHERE r.source=? AND r.source_id=?", (source, sid)).fetchone()
        raw = con.execute("SELECT processed, reject_reason FROM raw_posts WHERE source=? AND source_id=?", (source, sid)).fetchone()
        if r and r["review_status"] != "rejected":
            w = details.view(con, dict(r))["when"]
            day = w["iso"][:10] if w["label"] == "stated" else p.parse_time(r["first_seen"]).astimezone(p.IST).date().isoformat()
            out[key] = {"kept": True, "incident": r["id"], "sub_category": r["sub_category"], "place": r["place"], "event_date": day, "stated": w["label"] == "stated", "verification": r["verification"]}
        elif raw and raw["processed"]:
            out[key] = {"kept": False, "incident": None, "sub_category": None, "place": None, "event_date": None, "stated": False, "verification": None, "why": raw["reject_reason"],
                        "label": next((k[0] for k in con.execute("SELECT state FROM kept_posts WHERE source=? AND source_id=? UNION ALL SELECT 'Updates' FROM updates WHERE source=? AND source_id=?", (source, sid) * 2)), None)}
    return out

def staff_pairs(con):
    """Pairs of reports that staff marked as different events ("Not this incident"): how many are saved, and which are in one incident again."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='different_events'").fetchone():
        return 0, []
    pairs = {tuple(sorted(((r[0], r[1]), (r[2], r[3])))) for r in con.execute("SELECT source, source_id, other_source, other_id FROM different_events")}
    where = lambda k: {r[0] for r in con.execute("SELECT incident_id FROM incident_reports WHERE source=? AND source_id=?", k)}
    return len(pairs), [x for x in sorted(pairs) if where(x[0]) & where(x[1])]

CACHE = os.path.join(HERE, "run_cache.db")             # AI answers of earlier runs: an interrupted run goes on without asking twice (*.db is not in git)

def run(posts, llm=None, cache=CACHE, pause=45):
    """All posts through the present code in an empty database, each batch at its own time. Outside checks (news search, rain) are off, so verdicts are not measured."""
    import pipeline as p
    real_db, keep = p.DB, (p.verify, p.datetime, p.llm_json, p.nominatim)
    src = p.db()
    p.DB = os.path.join(tempfile.mkdtemp(), "run.db")
    con = p.db()
    for t in ("geo_cache", "tax_mains", "tax_subs", "tax_keywords", "yt_videos", "article_extracts"):                 # known positions and the staff's own categories
        cols = [c[1] for c in src.execute(f"PRAGMA table_info({t})")]
        if cols and not con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone():
            con.execute(src.execute("SELECT sql FROM sqlite_master WHERE name=?", (t,)).fetchone()[0])
        if cols:
            con.execute(f"DELETE FROM {t}"); con.executemany(f"INSERT INTO {t} VALUES({','.join('?' * len(cols))})", [tuple(r) for r in src.execute(f"SELECT * FROM {t}")])
    con.commit(); src.close()
    saved = sqlite3.connect(cache); saved.execute("CREATE TABLE IF NOT EXISTS llm_cache(key TEXT PRIMARY KEY, value TEXT, at TEXT)")
    con.executemany("INSERT OR IGNORE INTO llm_cache VALUES(?,?,?)", saved.execute("SELECT * FROM llm_cache").fetchall()); con.commit()
    def keep_answers():
        con.commit()
        saved.executemany("INSERT OR IGNORE INTO llm_cache VALUES(?,?,?)", [tuple(r) for r in con.execute("SELECT key, value, at FROM llm_cache")]); saved.commit()
    class Clock(datetime):
        at = None
        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz) if tz else cls.at.replace(tzinfo=None)
    import articles, reading                            # only pages that are already stored: every run then reads the same words
    articles.own_link = articles.find_page = lambda *a: None
    articles.body = lambda link: ""
    reading._news = lambda *a: []
    p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
    p.datetime = Clock
    calls = [0]
    ask = llm or keep[2]
    def counted(con, prompt):
        before = con.execute("SELECT count(*) FROM llm_cache").fetchone()[0]
        for n in range(6):                              # the limit per minute passes: wait, rather than let the keyword rules answer
            out = ask(con, prompt)
            if out is not None:
                calls[0] += llm is not None or con.execute("SELECT count(*) FROM llm_cache").fetchone()[0] > before
                keep_answers()
                return out
            if p._ai.get("too_long"):
                return None                             # the pipeline asks again with half the posts
            if p._ai["until"] > time.time():
                break
            time.sleep(pause)
        raise SystemExit("The free AI limit was reached. The answers so far are kept: run the same command again later.")
    p.llm_json = counted
    try:
        todo = sorted((x for x in posts if not x["text"].startswith("[Text from YouTube removed")), key=lambda x: x["posted_at"])
        for i in range(0, len(todo), 10):
            part = todo[i:i + 10]
            for x in part:
                source, sid = x["key"].split(":", 1)
                con.execute("INSERT INTO raw_posts(source, source_id, text, url, posted_at, fetched_at, processed) VALUES(?,?,?,?,?,?,0)", (source, sid, x["text"], x["url"], x["posted_at"], x["posted_at"]))
            con.commit()
            Clock.at = max(p.parse_time(x["posted_at"]) for x in part) + timedelta(minutes=5)
            p.process_batch(con)
            print(f"{i + len(part)} of {len(todo)} posts read, {calls[0]} AI calls", flush=True)
        return answers_of(con, [x["key"] for x in todo]), calls[0]
    finally:
        con.close(); saved.close()
        p.DB, (p.verify, p.datetime, p.llm_json, p.nominatim) = real_db, keep

ROWS = [("keep_recall", "Real problems kept (recall)"), ("missed", "  real problems missed"), ("seen_recall", "Real problems shown anywhere (also Upcoming, More reports)"), ("more_other", "  other posts in those two lists"), ("keep_precision", "Kept posts that are real (precision)"), ("kept_wrongly", "  posts kept wrongly"),
        ("sub_category", "Right category"), ("place", "Right place"), ("event_date", "Right date of the event"), ("pair_recall", "Same event joined (pairs, recall)"),
        ("pair_precision", "Joined posts that belong together"), ("verdicts_right", "Right verdict (real event confirmed)")]

def table(columns):
    show = lambda k, v: "-" if v is None else str(v) if k in ("missed", "kept_wrongly", "more_other") else f"{v:.0%}"
    lines = ["| | " + " | ".join(n for n, _ in columns) + " |", "|---" * (len(columns) + 1) + "|", "| Posts | " + " | ".join(str(s["posts"]) for _, s in columns) + " |"]
    return "\n".join(lines + [f"| {label} | " + " | ".join(show(k, s.get(k)) for _, s in columns) + " |" for k, label in ROWS])

def main(args):
    d = load(POSTS)
    posts, ready = d["posts"], [x for x in d["posts"] if x["checked"]]
    if "--snapshot" in args:
        import settings
        con = sqlite3.connect(f"file:{settings.DB}?mode=ro", uri=True); con.row_factory = sqlite3.Row
        got = answers_of(con, [x["key"] for x in posts])
        json.dump({"made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "what": "stored in the database", "answers": got}, open(BEFORE, "w", encoding="utf8"), ensure_ascii=False, indent=1)
        return print(f"written down for {len(got)} of {len(posts)} posts")
    names = [a for a in args if not a.startswith("--")]
    if "--run" in args:
        got, calls = run(posts)
        json.dump({"made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "what": "read again with the present code", "ai_calls": calls, "answers": got},
                  open(os.path.join(HERE, names[0]), "w", encoding="utf8"), ensure_ascii=False, indent=1)
        print(f"{calls} AI calls")
    if len(ready) < len(posts):
        print(f"PROVISIONAL: a person has checked {len(ready)} of {len(posts)} answers. These numbers use the suggested answers and must not be quoted.\n")
    if d.get("limits"):
        print("Note: " + d["limits"] + "\n")
    runs = [("Stored", load(BEFORE)["answers"])] + [(n.removesuffix(".json"), load(os.path.join(HERE, n))["answers"]) for n in names]
    out = {}
    for part in ("open", "hidden"):
        xs = [x for x in posts if x["part"] == part]
        cols = [(n, score(xs, d["events"], g)) for n, g in runs]
        out[part] = dict(cols)
        print(f"## {part.title()} part\n\n{table(cols)}\n")
        if part == "open" or "--final" in args:
            print("\n".join(wrong(xs, runs[-1][1])), "\n")
    import settings
    if os.path.exists(settings.DB):
        con = sqlite3.connect(f"file:{settings.DB}?mode=ro", uri=True); n, joined = staff_pairs(con); con.close()
        print(f"Pairs that staff marked as different events: {n}, joined again: {len(joined)}" + "".join(f"\n  JOINED AGAIN {a} {b}" for a, b in joined))
    if len(ready) == len(posts):
        json.dump(out, open(os.path.join(HERE, "real_scores.json"), "w", encoding="utf8"), indent=1)

if __name__ == "__main__":
    main(sys.argv[1:])
