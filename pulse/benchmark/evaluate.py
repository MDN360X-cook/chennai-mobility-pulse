"""
Benchmark: scores the extraction + independence logic against benchmark/dataset.json.

Run from the pulse folder (needs GROQ_API_KEY in .env for the LLM rows):
    ..\\venv\\Scripts\\python.exe benchmark\\evaluate.py

Compares three systems on the same posts:
    keyword  - the MOBILITY_RE keyword prefilter alone (a basic keyword approach)
    rules    - rule_extract + gazetteer, no LLM (a basic NLP-rules approach)
    llm      - Groq extraction + gazetteer (our pipeline)
Writes benchmark/results.md and benchmark/results.json.
"""
import os, sys, json, time, tempfile, collections

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pipeline as p

p.DB = os.path.join(tempfile.mkdtemp(), "bench.db")        # fresh LLM cache => real latency numbers
DATA = json.load(open(os.path.join(HERE, "dataset.json"), encoding="utf-8"))["posts"]
GOLD = {d["id"]: d for d in DATA}


def prf(tp, fp, fn):
    pr = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
    return pr, rc, f1


# ------------------------------------------------------------------ predictions
def run_llm():
    con, out, lat = p.db(), {}, []
    for i in range(0, len(DATA), 10):
        batch = DATA[i:i + 10]
        for attempt in range(5):             # a batch that fell back to rules is retried after a cool-down
            before = con.execute("SELECT count(*) FROM llm_cache").fetchone()[0]
            t = time.time()
            exts = p.extract_batch(con, [{"text": d["text"]} for d in batch])
            took = time.time() - t
            if con.execute("SELECT count(*) FROM llm_cache").fetchone()[0] > before:
                break                          # a fresh LLM answer was cached => this batch is genuine
            print(f"batch {i // 10 + 1}: Groq rate-limited, waiting 30s (attempt {attempt + 1}/5)", flush=True)
            time.sleep(30)
        lat.append(took)
        out.update({d["id"]: e for d, e in zip(batch, exts)})
    calls = con.execute("SELECT count(*) FROM llm_cache").fetchone()[0]
    fb = sum(1 for e in out.values() if e.get("_fallback"))
    if fb:
        print(f"WARNING: {fb}/{len(out)} posts fell back to rules inside LLM batches (LLM omitted them).", flush=True)
    return out, lat, calls, len(lat)


def run_rules():
    return {d["id"]: p.normalize(p.rule_extract(d["text"]), d["text"]) for d in DATA}


def is_pos(e):
    return bool(e.get("is_mobility")) and e.get("category") in p.CATEGORIES and e.get("relevance", 0) >= 0.5


def place_of(e, text):
    if e.get("location_ambiguous"):
        return None
    for m in (e.get("location_mentions") or []) + [text]:
        pl = p.GAZ.match(m)
        if pl:
            return pl["name"]
    return None


# ------------------------------------------------------------------ metrics
def relevance(pred):                       # pred: id -> bool
    tp = sum(pred[i] and GOLD[i]["is_mobility"] for i in GOLD)
    fp = sum(pred[i] and not GOLD[i]["is_mobility"] for i in GOLD)
    fn = sum(not pred[i] and GOLD[i]["is_mobility"] for i in GOLD)
    tn = sum(not pred[i] and not GOLD[i]["is_mobility"] for i in GOLD)
    pr, rc, f1 = prf(tp, fp, fn)
    return {"precision": pr, "recall": rc, "f1": f1, "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def category_macro_f1(exts):
    cats = sorted({d["category"] for d in DATA if d["category"]})
    f1s = {}
    for c in cats:
        pred = lambda i: exts[i]["category"] if is_pos(exts[i]) else None
        tp = sum(pred(i) == c and GOLD[i]["category"] == c for i in GOLD)
        fp = sum(pred(i) == c and GOLD[i]["category"] != c for i in GOLD)
        fn = sum(pred(i) != c and GOLD[i]["category"] == c for i in GOLD)
        f1s[c] = prf(tp, fp, fn)[2]
    return sum(f1s.values()) / len(f1s), f1s


def language_acc(exts):
    per, ok = collections.defaultdict(lambda: [0, 0]), 0
    for i, d in GOLD.items():
        hit = exts[i]["language"] == d["language"]
        per[d["language"]][0] += hit; per[d["language"]][1] += 1; ok += hit
    return ok / len(GOLD), {k: v[0] / v[1] for k, v in per.items()}


def location_acc(exts):
    pos = [i for i, d in GOLD.items() if d["is_mobility"]]
    ok = sum(place_of(exts[i], GOLD[i]["text"]) == GOLD[i]["place"] for i in pos)
    return ok / len(pos)


def status_acc(exts):
    pos = [i for i, d in GOLD.items() if d["is_mobility"]]
    return sum(exts[i]["status"] == GOLD[i]["status"] for i in pos) / len(pos)


def temporal_acc(exts, tol=5):
    have = [i for i, d in GOLD.items() if d["minutes_ago"] is not None]
    ok = sum(exts[i].get("minutes_ago") is not None and abs(exts[i]["minutes_ago"] - GOLD[i]["minutes_ago"]) <= tol
             for i in have)
    return ok / len(have), len(have)


def duplicate_f1(threshold=p.COPY_SIM):
    gold = {frozenset((d["id"], d["copy_of"])) for d in DATA if d.get("copy_of")}
    ids, pred = sorted(GOLD), set()
    for a in range(len(ids)):
        for b in range(a + 1, len(ids)):
            if p.similarity(GOLD[ids[a]]["text"], GOLD[ids[b]]["text"]) >= threshold:
                pred.add(frozenset((ids[a], ids[b])))
    return prf(len(gold & pred), len(pred - gold), len(gold - pred)), len(pred)


def independence_acc():
    p.DB = os.path.join(tempfile.mkdtemp(), "indep.db")
    con, got, n = p.db(), [], 0
    for ev in sorted({d["event"] for d in DATA if d.get("event")}):
        inc = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                          "VALUES('x','x',0,0,1,'x','x')").lastrowid
        for d in [d for d in DATA if d.get("event") == ev]:
            post = {"author_hash": d["author"], "text": d["text"], "image_url": None}
            rel, _ = p.classify_report(con, inc, post)
            con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, relation) "
                        "VALUES(?,?,?,?,?,?)", (inc, d["source"], str(d["id"]), d["text"], d["author"], rel))
            got.append((d["id"], rel, d["relation"])); n += rel == d["relation"]
    return n / len(got), [g for g in got if g[1] != g[2]]


# ------------------------------------------------------------------ run
def pct(x):
    return f"{100 * x:.1f}%"


def main():
    llm, lat, calls, batches = run_llm()
    rules = run_rules()
    note = ""
    if calls < batches:
        note = (f"WARNING: only {calls}/{batches} extraction batches came from the LLM; the rest silently fell back "
                f"to rules. Check GROQ_API_KEY / GROQ_MODEL before trusting the 'llm' column.")
        print(note)

    kw = {i: bool(p.MOBILITY_RE.search(GOLD[i]["text"])) for i in GOLD}
    R = {"keyword": relevance(kw),
         "rules": relevance({i: is_pos(rules[i]) for i in GOLD}),
         "llm": relevance({i: is_pos(llm[i]) for i in GOLD})}
    cat = {"rules": category_macro_f1(rules), "llm": category_macro_f1(llm)}
    lang = {"rules": language_acc(rules), "llm": language_acc(llm)}
    loc = {"keyword (gazetteer on raw text)": location_acc({i: {"location_ambiguous": False} for i in GOLD}),
           "rules": location_acc(rules), "llm": location_acc(llm)}
    stat = {"rules": status_acc(rules), "llm": status_acc(llm)}
    temp = {"rules": temporal_acc(rules), "llm": temporal_acc(llm)}
    dup, npred = duplicate_f1()
    sweep = {t: duplicate_f1(t)[0][2] for t in (60, 70, 75, 80, 85, 90, 95)}
    ind, ind_err = independence_acc()
    per_post = sum(lat) / len(DATA)

    lines = [f"# Benchmark results ({len(DATA)} synthetic posts)", "",
             "Dataset is synthetic and team-labelled; numbers show relative improvement over baselines on this set, "
             "not city-wide accuracy.", ""]
    if note:
        lines += [note, ""]
    lines += ["## Mobility relevance", "| System | Precision | Recall | F1 | False-positive rate |", "|---|---|---|---|---|"]
    for k, v in R.items():
        lines.append(f"| {k} | {pct(v['precision'])} | {pct(v['recall'])} | {pct(v['f1'])} | {pct(v['false_positive_rate'])} |")
    lines += ["", "## Other metrics", "| Metric | rules (no LLM) | llm (ours) |", "|---|---|---|",
              f"| Category macro-F1 | {pct(cat['rules'][0])} | {pct(cat['llm'][0])} |",
              f"| Language accuracy (all) | {pct(lang['rules'][0])} | {pct(lang['llm'][0])} |",
              f"| Location accuracy (mobility posts, incl. vague) | {pct(loc['rules'])} | {pct(loc['llm'])} |",
              f"| Status accuracy | {pct(stat['rules'])} | {pct(stat['llm'])} |",
              f"| Event-time accuracy (+-5 min, n={temp['llm'][1]}) | {pct(temp['rules'][0])} | {pct(temp['llm'][0])} |",
              "", f"Language per class (llm): " + ", ".join(f"{k} {pct(v)}" for k, v in lang['llm'][1].items()),
              f"Category F1 per class (llm): " + ", ".join(f"{k} {pct(v)}" for k, v in cat['llm'][1].items()),
              "", "## Duplicates and source independence",
              f"- Duplicate detection (similarity >= {p.COPY_SIM}): precision {pct(dup[0])}, recall {pct(dup[1])}, F1 {pct(dup[2])} "
              f"({npred} predicted pairs, {sum(1 for d in DATA if d.get('copy_of'))} gold)",
              "- F1 by threshold: " + ", ".join(f"{t}: {pct(v)}" for t, v in sweep.items()),
              f"- Source independence accuracy (original/copy/update): {pct(ind)}",
              "", "## Processing latency (LLM extraction)",
              f"- {sum(lat):.1f}s for {len(DATA)} posts in {batches} batches => {per_post:.2f}s per post, "
              f"{sum(lat) / batches:.1f}s per batch of 10", "",
              "Not measured here: claim-verification agreement, evidence traceability (Phase B).", ""]

    errors = ["## LLM errors", ""]
    for i, d in GOLD.items():
        e, bad = llm[i], []
        if is_pos(e) != d["is_mobility"]:
            bad.append(f"relevance gold={d['is_mobility']} pred={is_pos(e)}")
        elif d["is_mobility"]:
            if e["category"] != d["category"]: bad.append(f"category gold={d['category']} pred={e['category']}")
            if place_of(e, d["text"]) != d["place"]: bad.append(f"place gold={d['place']} pred={place_of(e, d['text'])}")
            if e["status"] != d["status"]: bad.append(f"status gold={d['status']} pred={e['status']}")
        if e["language"] != d["language"]: bad.append(f"language gold={d['language']} pred={e['language']}")
        if bad:
            errors.append(f"- #{i} `{d['text'][:70]}` -> " + "; ".join(bad))
    errors += ["", "## Independence errors (id, predicted, gold)", ""] + [f"- {g}" for g in ind_err]

    md = "\n".join(lines + errors)
    open(os.path.join(HERE, "results.md"), "w", encoding="utf-8").write(md)
    json.dump({"relevance": R, "category_macro_f1": {k: v[0] for k, v in cat.items()},
               "language": {k: v[0] for k, v in lang.items()}, "location": loc, "status": stat,
               "temporal": {k: v[0] for k, v in temp.items()}, "duplicate_f1": dup[2], "independence": ind,
               "latency_per_post_s": per_post}, open(os.path.join(HERE, "results.json"), "w"), indent=2)
    print(md)


def multi(n):
    """Run the LLM pass n times (fresh cache each time) and report mean (min-max): single runs are noisy."""
    rows, bad = [], 0
    for k in range(n):
        p.DB = os.path.join(tempfile.mkdtemp(), f"run{k}.db")
        llm, lat, calls, batches = run_llm()
        bad += calls < batches
        r = relevance({i: is_pos(llm[i]) for i in GOLD})
        rows.append({"Relevance precision": r["precision"], "Relevance recall": r["recall"], "Relevance F1": r["f1"],
                     "False-positive rate": r["false_positive_rate"], "Category macro-F1": category_macro_f1(llm)[0],
                     "Language accuracy": language_acc(llm)[0], "Location accuracy": location_acc(llm),
                     "Status accuracy": status_acc(llm), "Event-time accuracy": temporal_acc(llm)[0]})
        print(f"run {k + 1}/{n} done", flush=True)
    out = [f"# LLM benchmark over {n} runs ({len(DATA)} synthetic posts), mean (min-max)", ""]
    if bad:
        out += [f"WARNING: {bad} run(s) had batches that fell back to rules.", ""]
    for key in rows[0]:
        v = [r[key] for r in rows]
        out.append(f"- {key}: {pct(sum(v) / n)} ({pct(min(v))}-{pct(max(v))})")
    md = "\n".join(out)
    open(os.path.join(HERE, "results_multi.md"), "w", encoding="utf-8").write(md)
    print(md)


if __name__ == "__main__":
    if "--runs" in sys.argv:
        multi(int(sys.argv[sys.argv.index("--runs") + 1]))
    else:
        main()
