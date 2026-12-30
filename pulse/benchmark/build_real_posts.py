"""
Makes benchmark/real_posts.json: real posts from the database with suggested answers for a person to check on the page /benchmark.

    python benchmark/build_real_posts.py benchmark/real_suggestions.txt        never overwrites a file that already has checked answers

One line a post: rowid | problem y/n | subcategory (a/b = both fine) | place (a/b, - = not stated) | day (P = day of posting, - = not stated, a/b) | event | certainty | ? = look closely
real_posts.json holds the text of posts, some from YouTube, so it stays on this computer (.gitignore) and retention.py empties YouTube texts after 30 days.
"""
import json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import pipeline as p, taxonomy as tx, publishers

OUT = os.path.join(HERE, "real_posts.json")
CERTAIN = ("happened", "happening", "planned", "predicted", "opinion", "progress_update")
split = lambda s: [] if s == "-" else [None if x.strip() == "-" else x.strip() for x in s.split("/")]

def language(text):
    """tamil, english, mixed or tanglish, from the post's own words: not the video a comment is under, not the paper's name."""
    own = text.split('"] ', 1)[-1].rsplit(" - ", 1)[0]
    letters = [c for c in own if c.isalpha()]
    share = sum("\u0b80" <= c <= "\u0bff" for c in letters) / max(1, len(letters))
    return "tamil" if share >= .7 else "mixed" if share >= .1 else "tanglish" if p.detect_language(own) == "tanglish" else "english"

def build(con, lines):
    posts = []
    for line in lines:
        line = line.split("#")[0].strip()
        if not line:
            continue
        row, yes, sub, place, day, event, sure, look = ([x.strip() for x in line.split("|")] + [""] * 8)[:8]
        r = con.execute("SELECT * FROM raw_posts WHERE rowid=?", (int(row),)).fetchone()
        assert r and r["source"] != "tomtom", row
        posted = p.parse_time(r["posted_at"]).astimezone(p.IST).date().isoformat()
        subs, places, days = split(sub), split(place), [posted if d == "P" else d for d in split(day)]
        assert all(s in tx.SUBS for s in subs) and (sure in CERTAIN or yes == "n" and sure == "-"), line
        assert (yes == "y") == bool(subs), line
        a = {"is_problem": yes == "y", "sub_category": subs[0] if subs else None, "place": places[0] if places else None, "event_date": days[0] if days else None,
             "event_id": event if event != "-" else None, "certainty": None if sure == "-" else sure,
             "also_ok": {"sub_category": subs[1:], "place": places[1:], "event_date": days[1:]}}
        text = r["text"] or ""
        posts.append({"key": f"{r['source']}:{r['source_id']}", "source": r["source"], "text": text, "url": r["url"], "posted_at": r["posted_at"], "fetched_at": r["fetched_at"],
                      "language": language(text), "publisher": publishers.publisher(dict(r)), "answer": a, "suggested": json.loads(json.dumps(a)), "look": look == "?", "checked": False})
    # a hidden test set of 30%, chosen by event: one event is never in both parts. The big known cases are used as tests while improving, so they are not hidden
    known = {"sriperumbudur-crash", "adyar-flyover", "gst-jam", "tambaram-derailment", "ac-train", "chengalpattu-bus", "tambaram-drunk", "gst-buses"}
    groups = {}
    for i, x in enumerate(posts):
        groups.setdefault(x["answer"]["event_id"] or f"_{i}", []).append(x)
    names = sorted(g for g in groups if g not in known and not any("[Comment on" in x["text"] and "Sriperumbudur" in x["text"] for x in groups[g]))
    random.Random(2026).shuffle(names)
    left = round(len(posts) * .3)
    for g in names:
        take = len(groups[g]) <= left
        for x in groups[g]:
            x["part"] = "hidden" if take else "open"
        left -= len(groups[g]) if take else 0
    for x in posts:
        x.setdefault("part", "open")
    # did the event really happen? suggested only where two or more publishers told of it
    events = {}
    for g, xs in groups.items():
        if g[0] != "_" and any(x["answer"]["is_problem"] for x in xs):
            events[g] = {"happened": "yes" if len({x["publisher"] for x in xs if x["publisher"]}) >= 2 else "unsure"}
    return {"note": "Real posts. Local only: never commit this file.", "events": events, "posts": posts}

if __name__ == "__main__":
    if os.path.exists(OUT) and any(x["checked"] for x in json.load(open(OUT, encoding="utf8"))["posts"]):
        raise SystemExit("real_posts.json already has checked answers. Nothing was changed.")
    d = build(p.db(), open(sys.argv[1], encoding="utf8").read().splitlines())
    json.dump(d, open(OUT, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    n = lambda f: sum(map(f, d["posts"]))
    print(len(d["posts"]), "posts,", n(lambda x: x["answer"]["is_problem"]), "problems,", n(lambda x: x["part"] == "hidden"), "hidden,", n(lambda x: x["look"]), "to look at closely,", len(d["events"]), "events")
    from collections import Counter; print(Counter(x["language"] for x in d["posts"]), Counter(x["source"] for x in d["posts"]))
