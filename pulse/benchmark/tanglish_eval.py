"""
Tanglish accuracy check: python benchmark/tanglish_eval.py [dev|heldout|all] [--show]

Runs the real extraction (LLM, same prompt as production) on benchmark/tanglish.json and reports, per gate:
  prefilter   - positives that the keyword prefilter lets through (a post it drops never reaches the LLM)
  relevance   - precision / recall of "is this a genuine mobility report" (what decides accept vs reject)
  category, place, status - accuracy on correctly accepted posts
  end-to-end  - posts that would really land on the map with the right category and place
The held-out half is meant for the final score only: do not tune the prompt against its failures.
ponytail: output budget is capped at 4000 tokens (production uses 8000) so the run fits beside the live app in Groq's
per-minute limit; it does not change the answers, only reserves less.
"""
import os, sys, json, re, tempfile, time
from unittest.mock import MagicMock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
try:
    import rapidfuzz  # noqa
except ImportError:                                  # only matters for the similarity code, not for extraction
    for m in ("rapidfuzz", "rapidfuzz.fuzz", "rapidfuzz.process", "rapidfuzz.utils"):
        sys.modules.setdefault(m, MagicMock())
for line in open(os.path.join(os.path.dirname(HERE), ".env"), encoding="utf-8"):
    m = re.match(r"\s*([A-Z_]+)\s*=\s*(.*)", line)
    if m and m.group(2).strip():
        os.environ.setdefault(m.group(1), m.group(2).strip().strip("\"'"))
import requests
import pipeline as p


def _groq_small(prompt):
    body = {"model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"), "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"}, "temperature": 0, "max_completion_tokens": 4000,
            "reasoning_effort": "low"}
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=90,
                      headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]}, json=body)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


p._groq = _groq_small
if os.getenv("PROMPT_FROM"):        # score an older prompt: PROMPT_FROM=<a copy of pipeline.py from before the change>
    p.EXTRACT_PROMPT = re.search(r'EXTRACT_PROMPT = """(.*?)"""', open(os.environ["PROMPT_FROM"], encoding="utf-8").read(), re.S).group(1)
p.DB = os.path.join(tempfile.mkdtemp(), "tanglish.db")
ALL = json.load(open(os.path.join(HERE, "tanglish.json"), encoding="utf-8"))["posts"]


def place_of(e, text):
    if e.get("location_ambiguous"):
        return None
    for m in (e.get("location_mentions") or []) + [text]:
        pl = p.GAZ.match(m)
        if pl:
            return pl["name"]
    return None


def run(posts):
    con, out = p.db(), {}
    for i in range(0, len(posts), 10):
        batch = posts[i:i + 10]
        for attempt in range(6):
            before = con.execute("SELECT count(*) FROM llm_cache").fetchone()[0]
            exts = p.extract_batch(con, [{"text": d["text"]} for d in batch])
            if con.execute("SELECT count(*) FROM llm_cache").fetchone()[0] > before:
                break
            print(f"  batch {i // 10 + 1}: LLM unavailable (rate limit?), waiting 30 s", flush=True)
            time.sleep(30)
        else:
            sys.exit("LLM never answered - aborting rather than scoring the rule fallback.")
        out.update({d["id"]: e for d, e in zip(batch, exts)})
    return out


def score(posts, exts, show):
    pos = [d for d in posts if d["is_mobility"]]
    neg = [d for d in posts if not d["is_mobility"]]
    through = {d["id"] for d in posts if p.MOBILITY_RE.search(d["text"])}
    acc = lambda d: (exts[d["id"]].get("is_mobility") and exts[d["id"]].get("category") in p.CATEGORIES
                     and exts[d["id"]].get("relevance", 0) >= 0.5)
    tp = [d for d in pos if d["id"] in through and acc(d)]
    fp = [d for d in neg if d["id"] in through and acc(d)]
    cat_ok = [d for d in tp if exts[d["id"]]["category"] == d["category"]]
    plc_ok = [d for d in tp if place_of(exts[d["id"]], d["text"]) == d["place"]]
    sta_ok = [d for d in tp if exts[d["id"]]["status"] == d["status"]]
    e2e = [d for d in tp if d in cat_ok and d in plc_ok and not d["ambiguous"]]
    pct = lambda a, b: f"{a}/{b} = {100 * a / b:.0f}%" if b else "n/a"
    print(f"  positives {len(pos)}, negatives {len(neg)}")
    print(f"  gate 1 prefilter lets real reports through : {pct(sum(d['id'] in through for d in pos), len(pos))}")
    print(f"  gate 2 LLM accepts real reports (recall)   : {pct(len(tp), len(pos))}")
    print(f"  gate 2 LLM wrongly accepts junk            : {pct(len(fp), len(neg))}   (lower is better)")
    print(f"  category correct (of accepted)             : {pct(len(cat_ok), len(tp))}")
    print(f"  place correct (of accepted)                : {pct(len(plc_ok), len(tp))}")
    print(f"  status correct (of accepted)               : {pct(len(sta_ok), len(tp))}")
    print(f"  END-TO-END right category + right place    : {pct(len(e2e), len([d for d in pos if not d['ambiguous']]))}")
    if show:
        for d in posts:
            e, bad = exts[d["id"]], []
            if d["is_mobility"] and d["id"] not in through:
                bad.append("PREFILTER dropped it")
            elif d["is_mobility"] and not acc(d):
                bad.append(f"LLM rejected (rel {e.get('relevance')})")
            elif not d["is_mobility"] and d["id"] in through and acc(d):
                bad.append(f"LLM accepted junk as {e.get('category')}")
            elif d["is_mobility"]:
                if e["category"] != d["category"]:
                    bad.append(f"category {e['category']} != {d['category']}")
                if place_of(e, d["text"]) != d["place"]:
                    bad.append(f"place {place_of(e, d['text'])} != {d['place']}")
                if e["status"] != d["status"]:
                    bad.append(f"status {e['status']} != {d['status']}")
            if bad:
                print(f"    - {d['id']}: {d['text'][:70]}  -> {'; '.join(bad)}")


if __name__ == "__main__":
    which = next((a for a in sys.argv[1:] if a in ("dev", "heldout", "all")), "all")
    show = "--show" in sys.argv
    print("model:", os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"))
    for split in (["dev", "heldout"] if which == "all" else [which]):
        posts = [d for d in ALL if d["split"] == split]
        print(f"== {split}")
        score(posts, run(posts), show and split != "heldout" or (show and which == "heldout"))
