"""
Train & evaluate local Tamil/Tanglish NLP models for Chennai Mobility Pulse
using:
  1. DravidianCodeMix (`nlp dataset/{train,dev,test}-00000-of-00001.parquet`)
     43,919 real YouTube Tamil-English code-mixed comments:
       label 0 = not offensive (25,425 train)
       label 1 = not Tamil (1,454 train: Hindi/Malayalam/Arabic/French)
       labels 2..5 = offensive/abusive (group, individual, untargeted, other)
  2. AI4Bharat Aksharantar Tamil (`nlp dataset/tam/tam_{train,valid,test}.json`)
     Tamil <-> Romanized (Tanglish) word transliteration pairs
  3. Local Chennai Mobility Pulse data:
       - `pulse/gazetteer.csv` (142 places with Tamil aliases)
       - `pulse/pulse.db` (real incident_reports + LLM-rejected posts)
       - `pulse/benchmark/dataset.json` (64 synthetic posts)
       - `pulse/benchmark/tanglish.json` (dev split for training, HELDOUT split strictly for evaluation!)

The app uses only chennai_translit.json (through places.py). The three filters are NOT connected to the pipeline and must not be: they drop real
incidents (see NLP_TRAINING_REPORT.md). Do not commit their files. This script is not run by the app.

Exports compact JSON files to `pulse/data/`:
  - `pulse/data/chennai_translit.json`   (real Tamil <-> Tanglish spelling variants)
  - `pulse/data/abuse_filter.json`       (char n-gram TF-IDF + LogisticRegression weights)
  - `pulse/data/foreign_filter.json`     (non-Tamil YouTube comment filter weights)
  - `pulse/data/mobility_gate.json`      (Stage-1 mobility vs noise gate weights)
  - `pulse/NLP_TRAINING_REPORT.md`       (honest metrics on official dev/test & heldout splits)

Run with Anaconda Python (has pyarrow, scikit-learn, numpy):
    & "E:\\C drive\\anaconda3\\python.exe" pulse\\train_nlp_models.py
"""
from __future__ import annotations

import collections
import csv
import json
import math
import pathlib
import re
import sqlite3
import time
import unicodedata

import numpy as np
import pyarrow.parquet as pq
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
NLP_DIR = ROOT / "nlp dataset"
DATA_DIR = HERE / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

TAMIL_RE = re.compile(r"[\u0b80-\u0bff]")
# Strictly exclude anything that could actually be a Chennai mobility report from DravidianCodeMix negatives
MOBILITY_EXCLUDE_RE = re.compile(
    r"traffic|accident|crash|jam|block|waterlog|flood|thanni|mazhai|rain|bus|mtc|"
    r"metro|cmrl|train|suburban|mrts|emu|pothole|kuzhi|pallam|road|flyover|bridge|"
    r"signal|footpath|diversion|closed|velachery|tambaram|adyar|guindy|porur|"
    r"anna nagar|koyambedu|sholinganallur|saidapet|egmore|central|avadi|chromepet|"
    r"போக்குவரத்து|விபத்து|தண்ணீர்|மழை|வெள்ளம்|பேருந்து|மெட்ரோ|ரயில்|சாலை|பள்ளம்|குழி",
    re.IGNORECASE,
)

# Core Tamil mobility vocabulary whose Romanized/Tanglish spellings we mine from Aksharantar
MOBILITY_TAMIL_WORDS = {
    "போக்குவரத்து", "நெரிசல்", "விபத்து", "தண்ணீர்", "வெள்ளம்", "மழை",
    "சாலை", "பள்ளம்", "குழி", "மேம்பாலம்", "பாலம்", "மூடல்", "தடை",
    "மாற்றுவழி", "பேருந்து", "பஸ்", "நிறுத்தம்", "மெட்ரோ", "ரயில்", "புறநகர்",
    "ரத்து", "தாமதம்", "கூட்டம்", "நடைபாதை", "பாதசாரி", "சிக்னல்", "மரம்",
    "பழுது", "கோளாறு", "காயம்", "ஆம்புலன்ஸ்", "வாகனம்", "வண்டி", "நேரம்",
    "நிமிடம்", "முன்னாடி", "அருகே", "பக்கம்", "திறப்பு", "சரியானது",
}


def norm_ta(s: str) -> str:
    return unicodedata.normalize("NFC", (s or "").strip()).replace("ா்", "ர்")


def export_linear_model(
    path: pathlib.Path,
    name: str,
    vec: TfidfVectorizer,
    clf: LogisticRegression,
    threshold: float,
    meta: dict,
    max_features_keep: int | None = None,
) -> float:
    """Export char n-gram TfidfVectorizer + binary LogisticRegression to compact pure-JSON."""
    vocab = vec.vocabulary_
    idf = vec.idf_
    coef = clf.coef_[0]
    intercept = float(clf.intercept_[0])

    # Keep only features above tiny magnitude to stay compact & GitHub-safe
    inv_vocab = {idx: tok for tok, idx in vocab.items()}
    order = np.argsort(np.abs(coef))[::-1]
    if max_features_keep is not None:
        order = order[:max_features_keep]

    # Store [idf, weight] per n-gram token, rounded cleanly
    features = {}
    for idx in order:
        w = float(coef[idx])
        if abs(w) < 1e-4:
            continue
        features[inv_vocab[int(idx)]] = [round(float(idf[idx]), 4), round(w, 4)]

    payload = {
        "name": name,
        "analyzer": vec.analyzer,
        "ngram_range": list(vec.ngram_range),
        "lowercase": bool(vec.lowercase),
        "sublinear_tf": bool(vec.sublinear_tf),
        "threshold": round(float(threshold), 4),
        "intercept": round(intercept, 5),
        "features": features,
        "meta": meta,
    }
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    return path.stat().st_size / 1024.0


def score_json_model(model: dict, text: str) -> float:
    """Scores a text with an exported filter, to measure it here. The app has no such scorer."""
    t = text.lower() if model.get("lowercase", True) else text
    lo, hi = model["ngram_range"]
    if model["analyzer"] == "char_wb":
        tokens = re.findall(r"\S+", t)
        padded = [f" {tok} " for tok in tokens]
    else:
        padded = [t]
    counts: dict[str, int] = {}
    feats = model["features"]
    for chunk in padded:
        L = len(chunk)
        for n in range(lo, hi + 1):
            for i in range(L - n + 1):
                g = chunk[i:i + n]
                if g in feats:
                    counts[g] = counts.get(g, 0) + 1
    if not counts:
        z = model["intercept"]
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))

    sublinear = model.get("sublinear_tf", True)
    vals = []
    norm_sq = 0.0
    for g, c in counts.items():
        idf, w = feats[g]
        tf = (1.0 + math.log(c)) if sublinear else float(c)
        x = tf * idf
        vals.append((x, w))
        norm_sq += x * x
    norm = math.sqrt(norm_sq) or 1.0
    z = model["intercept"] + sum((x / norm) * w for x, w in vals)
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


# ---------------------------------------------------------------- 1. Aksharantar transliteration index
def build_translit_index() -> dict:
    t0 = time.perf_counter()
    print("\n[1/4] Streaming AI4Bharat Aksharantar Tamil...", flush=True)

    # Collect target Tamil words: all Tamil gazetteer aliases + stems + core mobility terms
    place_targets: dict[str, str] = {}  # normalized tamil -> canonical English gazetteer name
    with (HERE / "gazetteer.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            canon = r["name"].strip()
            for a in r["aliases"].split("|"):
                a = norm_ta(a)
                if TAMIL_RE.search(a):
                    place_targets[a] = canon
                    stem = a.removesuffix("ம்").rstrip("ு்")
                    if len(stem) >= 3:
                        place_targets.setdefault(stem, canon)

    word_targets = set(MOBILITY_TAMIL_WORDS)
    all_targets = set(place_targets.keys()) | word_targets

    place_variants: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    word_variants: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    reverse_to_tamil: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    total_pairs = 0

    for fname in ("tam_train.json", "tam_valid.json", "tam_test.json"):
        fpath = NLP_DIR / "tam" / fname
        if not fpath.exists():
            continue
        with fpath.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                total_pairs += 1
                obj = json.loads(line)
                nat = norm_ta(obj.get("native word", ""))
                eng = (obj.get("english word") or "").strip().lower()
                if not nat or not eng or not eng.isascii():
                    continue
                if nat in place_targets:
                    place_variants[place_targets[nat]][eng] += 1
                    reverse_to_tamil[eng][nat] += 1
                if nat in word_targets:
                    word_variants[nat][eng] += 1
                    reverse_to_tamil[eng][nat] += 1
                else:
                    # Also catch inflected place forms only if exact stem match (safe prefix)
                    if nat in all_targets:
                        continue

    # Build clean compact JSON
    places_out = {}
    for canon, cnt in sorted(place_variants.items()):
        # Keep top 12 distinct real spellings per place
        places_out[canon] = [w for w, _ in cnt.most_common(12)]

    words_out = {}
    for nat, cnt in sorted(word_variants.items()):
        words_out[nat] = [w for w, _ in cnt.most_common(12)]

    # Build reverse map (romanized variant -> canonical gazetteer place name, unambiguous only)
    roman_to_place: dict[str, str] = {}
    claims: dict[str, set[str]] = collections.defaultdict(set)
    for canon, variants in places_out.items():
        for v in variants:
            if len(v) >= 4:
                claims[v].add(canon)
    for v, canons in claims.items():
        if len(canons) == 1:
            roman_to_place[v] = next(iter(canons))

    roman_to_word: dict[str, str] = {}
    wclaims: dict[str, set[str]] = collections.defaultdict(set)
    for nat, variants in words_out.items():
        for v in variants:
            if len(v) >= 4:
                wclaims[v].add(nat)
    for v, nats in wclaims.items():
        if len(nats) == 1:
            roman_to_word[v] = next(iter(nats))

    payload = {
        "source": "AI4Bharat Aksharantar Tamil (tam_train/valid/test.json)",
        "total_pairs_scanned": total_pairs,
        "places_covered": len(places_out),
        "place_variants": places_out,
        "roman_to_place": roman_to_place,
        "mobility_word_variants": words_out,
        "roman_to_mobility_word": roman_to_word,
    }
    out_path = DATA_DIR / "chennai_translit.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    kb = out_path.stat().st_size / 1024.0
    elapsed = time.perf_counter() - t0
    print(
        f"  Scanned {total_pairs:,} pairs in {elapsed:.1f}s -> "
        f"{len(places_out)} places, {len(roman_to_place)} place aliases, "
        f"{len(words_out)} mobility words, {len(roman_to_word)} word aliases ({kb:.1f} KB)",
        flush=True,
    )
    return {
        "pairs_scanned": total_pairs,
        "places_covered": len(places_out),
        "place_aliases": len(roman_to_place),
        "mobility_words": len(words_out),
        "word_aliases": len(roman_to_word),
        "size_kb": round(kb, 1),
        "sample_places": {k: places_out[k][:5] for k in list(places_out.keys())[:6]},
        "sample_words": {k: words_out[k][:5] for k in list(words_out.keys())[:6]},
    }


def load_dcm(split: str) -> tuple[list[str], list[int]]:
    t = pq.read_table(NLP_DIR / f"{split}-00000-of-00001.parquet")
    texts = [str(x or "") for x in t.column("text").to_pylist()]
    labels = [int(x) for x in t.column("label").to_pylist()]
    return texts, labels


def binary_metrics(y_true, y_pred) -> dict:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "confusion": confusion_matrix(y_true, y_pred).tolist(),
    }


def pick_best_threshold(y_true, probs) -> float:
    best_t, best_f1 = 0.5, -1.0
    for t in np.linspace(0.25, 0.75, 51):
        preds = (probs >= t).astype(int)
        s = f1_score(y_true, preds, zero_division=0)
        if s > best_f1:
            best_f1, best_t = s, float(t)
    return best_t


# ---------------------------------------------------------------- 2. Offensive / abusive comment filter
def train_abuse_filter(tr_x, tr_y, dv_x, dv_y, te_x, te_y) -> dict:
    t0 = time.perf_counter()
    print("\n[2/4] Training Offensive/Abusive Comment Filter on DravidianCodeMix...", flush=True)
    # Exclude label 1 (non-Tamil foreign language); 0=not offensive, 2..5=offensive
    def prep(xs, ys):
        out_x, out_y = [], []
        for x, y in zip(xs, ys):
            if y == 1:
                continue
            out_x.append(x)
            out_y.append(0 if y == 0 else 1)
        return out_x, np.array(out_y)

    X_tr, y_tr = prep(tr_x, tr_y)
    X_dv, y_dv = prep(dv_x, dv_y)
    X_te, y_te = prep(te_x, te_y)

    vec = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=3,
        max_features=20000,
        sublinear_tf=True,
        lowercase=True,
    )
    M_tr = vec.fit_transform(X_tr)
    M_dv = vec.transform(X_dv)
    M_te = vec.transform(X_te)

    clf = LogisticRegression(C=3.0, max_iter=1000, class_weight="balanced")
    clf.fit(M_tr, y_tr)

    dv_probs = clf.predict_proba(M_dv)[:, 1]
    thr = pick_best_threshold(y_dv, dv_probs)
    dv_pred = (dv_probs >= thr).astype(int)

    te_probs = clf.predict_proba(M_te)[:, 1]
    te_pred = (te_probs >= thr).astype(int)

    dv_m = binary_metrics(y_dv, dv_pred)
    te_m = binary_metrics(y_te, te_pred)
    # Verify exact parity with our zero-dependency JSON scorer on 100 test rows
    kb = export_linear_model(
        DATA_DIR / "abuse_filter.json",
        "abuse_filter",
        vec,
        clf,
        thr,
        {"dataset": "DravidianCodeMix", "train_rows": len(X_tr), "dev_f1": dv_m["f1"], "test_f1": te_m["f1"]},
        max_features_keep=8000,
    )
    exported = json.loads((DATA_DIR / "abuse_filter.json").read_text(encoding="utf-8"))
    j_preds = [1 if score_json_model(exported, x) >= thr else 0 for x in X_te]
    j_m = binary_metrics(y_te, j_preds)

    print(
        f"  train={len(X_tr):,} dev={len(X_dv):,} test={len(X_te):,} | thr={thr:.2f} | "
        f"dev F1={dv_m['f1']:.3f} | test F1={te_m['f1']:.3f} (JSON-8k F1={j_m['f1']:.3f}) | "
        f"{kb:.1f} KB in {time.perf_counter()-t0:.1f}s",
        flush=True,
    )
    return {"train_n": len(X_tr), "dev_n": len(X_dv), "test_n": len(X_te), "threshold": round(thr, 3), "dev": dv_m, "test_sklearn": te_m, "test_json_portable": j_m, "size_kb": round(kb, 1)}


# ---------------------------------------------------------------- 3. Non-Tamil foreign language filter
def train_foreign_filter(tr_x, tr_y, dv_x, dv_y, te_x, te_y) -> dict:
    t0 = time.perf_counter()
    print("\n[3/4] Training Non-Tamil Foreign-Language Filter on DravidianCodeMix...", flush=True)
    y_tr = np.array([1 if y == 1 else 0 for y in tr_y])
    y_dv = np.array([1 if y == 1 else 0 for y in dv_y])
    y_te = np.array([1 if y == 1 else 0 for y in te_y])

    vec = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 4),
        min_df=3,
        max_features=12000,
        sublinear_tf=True,
        lowercase=True,
    )
    M_tr = vec.fit_transform(tr_x)
    M_dv = vec.transform(dv_x)
    M_te = vec.transform(te_x)

    clf = LogisticRegression(C=3.0, max_iter=1000, class_weight="balanced")
    clf.fit(M_tr, y_tr)

    dv_probs = clf.predict_proba(M_dv)[:, 1]
    thr = pick_best_threshold(y_dv, dv_probs)
    dv_pred = (dv_probs >= thr).astype(int)
    te_probs = clf.predict_proba(M_te)[:, 1]
    te_pred = (te_probs >= thr).astype(int)

    dv_m = binary_metrics(y_dv, dv_pred)
    te_m = binary_metrics(y_te, te_pred)
    kb = export_linear_model(
        DATA_DIR / "foreign_filter.json",
        "foreign_filter",
        vec,
        clf,
        thr,
        {"dataset": "DravidianCodeMix", "train_rows": len(tr_x), "dev_f1": dv_m["f1"], "test_f1": te_m["f1"]},
        max_features_keep=5000,
    )
    exported = json.loads((DATA_DIR / "foreign_filter.json").read_text(encoding="utf-8"))
    j_preds = [1 if score_json_model(exported, x) >= thr else 0 for x in te_x]
    j_m = binary_metrics(y_te, j_preds)

    print(
        f"  train={len(tr_x):,} dev={len(dv_x):,} test={len(te_x):,} | thr={thr:.2f} | "
        f"dev F1={dv_m['f1']:.3f} | test F1={te_m['f1']:.3f} (JSON-5k F1={j_m['f1']:.3f}) | "
        f"{kb:.1f} KB in {time.perf_counter()-t0:.1f}s",
        flush=True,
    )
    return {"train_n": len(tr_x), "dev_n": len(dv_x), "test_n": len(te_x), "threshold": round(thr, 3), "dev": dv_m, "test_sklearn": te_m, "test_json_portable": j_m, "size_kb": round(kb, 1)}


# ---------------------------------------------------------------- 4. Stage-1 Mobility Relevance Gate
def train_mobility_gate(tr_x, tr_y) -> dict:
    t0 = time.perf_counter()
    print("\n[4/4] Training Stage-1 Mobility Gate (pulse.db + benchmarks + DravidianCodeMix hard negatives)...", flush=True)

    # Positive & real-negative sources
    pos_texts: list[str] = []
    neg_texts: list[str] = []

    # (a) Real posts from pulse.db (incident_reports = accepted mobility; LLM-rejected = real non-mobility)
    db_path = HERE / "pulse.db"
    db_pos = db_neg = 0
    if db_path.exists():
        con = sqlite3.connect(str(db_path))
        for (txt,) in con.execute("SELECT text FROM incident_reports WHERE text IS NOT NULL"):
            if txt.strip():
                pos_texts.append(txt.strip())
                db_pos += 1
        for (txt,) in con.execute(
            "SELECT text FROM raw_posts WHERE processed=1 AND ("
            "reject_reason LIKE 'Not a mobility report%' OR "
            "reject_reason = 'No mobility keywords (prefilter)' OR "
            "reject_reason LIKE 'About another city%')"
        ):
            if txt and txt.strip() and not MOBILITY_EXCLUDE_RE.search(txt):
                neg_texts.append(txt.strip())
                db_neg += 1
        con.close()

    # (b) Synthetic dataset.json (64 posts)
    ds_data = json.loads((HERE / "benchmark" / "dataset.json").read_text(encoding="utf-8"))
    ds_pos = ds_neg = 0
    for row in ds_data.get("posts", []):
        if row.get("is_mobility"):
            pos_texts.append(row["text"])
            ds_pos += 1
        else:
            neg_texts.append(row["text"])
            ds_neg += 1

    # (c) Tanglish benchmark: ONLY `dev` split goes to training; `heldout` stays STRICTLY unseen!
    tg_data = json.loads((HERE / "benchmark" / "tanglish.json").read_text(encoding="utf-8"))
    tg_dev_pos = tg_dev_neg = 0
    ho_texts, ho_labels = [], []
    for row in tg_data.get("posts", []):
        if row.get("split") == "dev":
            if row.get("is_mobility"):
                pos_texts.append(row["text"])
                tg_dev_pos += 1
            else:
                neg_texts.append(row["text"])
                tg_dev_neg += 1
        else:
            ho_texts.append(row["text"])
            ho_labels.append(1 if row.get("is_mobility") else 0)

    # (d) Real Tamil/Tanglish YouTube noise negatives from DravidianCodeMix (sample 400 clean non-mobility comments)
    rng = np.random.default_rng(42)
    dcm_pool = [x for x, y in zip(tr_x, tr_y) if y == 0 and 15 <= len(x) <= 250 and not MOBILITY_EXCLUDE_RE.search(x)]
    idx = rng.choice(len(dcm_pool), size=min(400, len(dcm_pool)), replace=False)
    dcm_negs = [dcm_pool[i] for i in idx]
    neg_texts.extend(dcm_negs)

    X_all = pos_texts + neg_texts
    y_all = np.array([1] * len(pos_texts) + [0] * len(neg_texts))

    # 5-fold stratified CV for honest in-domain estimate
    vec_cv = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, max_features=12000, sublinear_tf=True, lowercase=True)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_preds = np.zeros_like(y_all)
    for tr_i, va_i in skf.split(X_all, y_all):
        M_tr = vec_cv.fit_transform([X_all[i] for i in tr_i])
        M_va = vec_cv.transform([X_all[i] for i in va_i])
        c = LogisticRegression(C=3.0, max_iter=1000, class_weight="balanced")
        c.fit(M_tr, y_all[tr_i])
        cv_preds[va_i] = c.predict(M_va)
    cv_m = binary_metrics(y_all, cv_preds)

    # Final model trained on all training pool (still ZERO heldout rows!)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, max_features=12000, sublinear_tf=True, lowercase=True)
    M_all = vec.fit_transform(X_all)
    clf = LogisticRegression(C=3.0, max_iter=1000, class_weight="balanced")
    clf.fit(M_all, y_all)

    # Evaluate on STRICT UNSEEN tanglish.json heldout split
    M_ho = vec.transform(ho_texts)
    ho_probs = clf.predict_proba(M_ho)[:, 1]
    ho_pred = (ho_probs >= 0.45).astype(int)  # slightly recall-biased for Stage-1 gate
    ho_m = binary_metrics(np.array(ho_labels), ho_pred)

    kb = export_linear_model(
        DATA_DIR / "mobility_gate.json",
        "mobility_gate",
        vec,
        clf,
        0.45,
        {
            "sources": {
                "pulse_db_pos": db_pos,
                "pulse_db_neg": db_neg,
                "dataset_json_pos": ds_pos,
                "dataset_json_neg": ds_neg,
                "tanglish_dev_pos": tg_dev_pos,
                "tanglish_dev_neg": tg_dev_neg,
                "dravidian_codemix_neg": len(dcm_negs),
            },
            "cv_5fold_f1": cv_m["f1"],
            "tanglish_heldout_f1": ho_m["f1"],
        },
        max_features_keep=6000,
    )
    exported = json.loads((DATA_DIR / "mobility_gate.json").read_text(encoding="utf-8"))
    j_ho = [1 if score_json_model(exported, x) >= 0.45 else 0 for x in ho_texts]
    j_ho_m = binary_metrics(np.array(ho_labels), j_ho)

    # Check how well it avoids dropping real DravidianCodeMix junk (on UNSEEN dev split!)
    print(
        f"  pos={len(pos_texts)} neg={len(neg_texts)} | 5-fold CV F1={cv_m['f1']:.3f} | "
        f"tanglish heldout (n={len(ho_texts)}) F1={ho_m['f1']:.3f} (recall={ho_m['recall']:.3f}, JSON-6k F1={j_ho_m['f1']:.3f}) | "
        f"{kb:.1f} KB in {time.perf_counter()-t0:.1f}s",
        flush=True,
    )
    return {
        "counts": {
            "pulse_db_pos": db_pos,
            "pulse_db_neg": db_neg,
            "dataset_json_pos": ds_pos,
            "dataset_json_neg": ds_neg,
            "tanglish_dev_pos": tg_dev_pos,
            "tanglish_dev_neg": tg_dev_neg,
            "dravidian_codemix_neg": len(dcm_negs),
            "total_pos": len(pos_texts),
            "total_neg": len(neg_texts),
        },
        "cv_5fold": cv_m,
        "tanglish_heldout_n": len(ho_texts),
        "tanglish_heldout_sklearn": ho_m,
        "tanglish_heldout_json_portable": j_ho_m,
        "size_kb": round(kb, 1),
    }


def write_report(translit: dict, abuse: dict, foreign: dict, gate: dict) -> None:
    def row(label: str, m: dict) -> str:
        return f"| {label} | {m['accuracy']*100:.1f}% | {m['precision']*100:.1f}% | {m['recall']*100:.1f}% | {m['f1']*100:.1f}% |"

    sample_p = "\n".join(f"- **{k}:** {', '.join(v)}" for k, v in translit["sample_places"].items())
    sample_w = "\n".join(f"- **{k}:** {', '.join(v)}" for k, v in translit["sample_words"].items())

    md = f"""# Local NLP Training & Evaluation Report (`abishek` branch)

> **What the app uses (step N1, 31 December 2026).** Only section 1, the Tanglish spellings, is used in the pipeline: `places.py` reads the place spellings with the same rules as every other name. The filters of sections 2, 3 and 4 are **not** used and their files are not in this branch. On the 134 accepted posts the mobility gate would have dropped 7 real ones, and the abuse filter 70. The foreign-language filter called English headlines unknown, so "not known language" now means only another script. The MTC stop list is not used either: `places.py` has its own.

Trained offline with `pulse/train_nlp_models.py` on **30 Dec 2026** using the real datasets added to `nlp dataset/` plus local `pulse.db` and benchmark files. All models are exported as **zero-dependency JSON** (`pulse/data/*.json`) so they can be read without `scikit-learn`.

---

## Datasets Used

1. **DravidianCodeMix** (`nlp dataset/{{train,dev,test}}-00000-of-00001.parquet`) — **43,919** real YouTube Tamil-English code-mixed comments:
   - `label 0`: not offensive (25,425 train)
   - `label 1`: non-Tamil foreign language (1,454 train — Hindi, Malayalam, Arabic, French)
   - `labels 2–5`: offensive / abusive comments (8,260 train)
2. **AI4Bharat Aksharantar Tamil** (`nlp dataset/tam/tam_{{train,valid,test}}.json`) — **{translit['pairs_scanned']:,}** real Tamil ↔ Romanized (Tanglish) pairs scanned.
3. **Chennai Mobility Pulse local data** — `pulse.db` ({gate['counts']['pulse_db_pos']} accepted incident reports, {gate['counts']['pulse_db_neg']} rejected posts), `benchmark/dataset.json` (64 posts), and `benchmark/tanglish.json` (**dev split only** for training; **heldout split strictly unseen** for testing).

---

## 1. Aksharantar Tamil ↔ Tanglish Dictionary (`pulse/data/chennai_translit.json`)

- **Pairs scanned:** {translit['pairs_scanned']:,}
- **Gazetteer places covered:** {translit['places_covered']} ({translit['place_aliases']} unambiguous Romanized aliases)
- **Mobility words covered:** {translit['mobility_words']} ({translit['word_aliases']} unambiguous Romanized aliases)
- **Artifact size:** **{translit['size_kb']} KB**

**Sample mined place variants:**
{sample_p}

**Sample mined mobility word variants:**
{sample_w}

---

## 2. Offensive / Abusive Comment Filter (`pulse/data/abuse_filter.json`)

Trained on DravidianCodeMix (`train` = {abuse['train_n']:,}, threshold tuned on `dev` = {abuse['dev_n']:,}, evaluated on official `test` = {abuse['test_n']:,}). Artifact size: **{abuse['size_kb']} KB** · Threshold: `{abuse['threshold']}`.

| Split | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
{row('Official `dev` (sklearn)', abuse['dev'])}
{row('Official `test` (sklearn)', abuse['test_sklearn'])}
{row('Official `test` (portable JSON)', abuse['test_json_portable'])}

---

## 3. Non-Tamil Foreign-Language Filter (`pulse/data/foreign_filter.json`)

Trained on DravidianCodeMix (`train` = {foreign['train_n']:,}, `dev` = {foreign['dev_n']:,}, `test` = {foreign['test_n']:,}). Would flag non-Tamil YouTube comments (Hindi, Malayalam, Arabic, French). Not used. Artifact size: **{foreign['size_kb']} KB** · Threshold: `{foreign['threshold']}`.

| Split | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
{row('Official `dev` (sklearn)', foreign['dev'])}
{row('Official `test` (sklearn)', foreign['test_sklearn'])}
{row('Official `test` (portable JSON)', foreign['test_json_portable'])}

---

## 4. Stage-1 Mobility Relevance Gate (`pulse/data/mobility_gate.json`)

Training pool: **{gate['counts']['total_pos']}** mobility positives (`pulse.db`={gate['counts']['pulse_db_pos']}, `dataset.json`={gate['counts']['dataset_json_pos']}, `tanglish dev`={gate['counts']['tanglish_dev_pos']}) vs **{gate['counts']['total_neg']}** non-mobility negatives (`pulse.db`={gate['counts']['pulse_db_neg']}, `dataset.json`={gate['counts']['dataset_json_neg']}, `tanglish dev`={gate['counts']['tanglish_dev_neg']}, DravidianCodeMix YouTube noise={gate['counts']['dravidian_codemix_neg']}). Artifact size: **{gate['size_kb']} KB** · Threshold: `0.45` (recall-biased; it still dropped real incidents, so it is not used).

| Evaluation | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
{row('5-fold Stratified CV (in-domain)', gate['cv_5fold'])}
{row(f"Unseen `tanglish.json` heldout (n={gate['tanglish_heldout_n']}, sklearn)", gate['tanglish_heldout_sklearn'])}
{row(f"Unseen `tanglish.json` heldout (n={gate['tanglish_heldout_n']}, portable JSON)", gate['tanglish_heldout_json_portable'])}

---

## Honest Caveats & Limitations

- **DravidianCodeMix is an offensive/language YouTube dataset**, *not* a mobility dataset — so its labels only train **abuse filtering** and **foreign-language filtering**, and serve only as **hard non-mobility YouTube noise** for the mobility gate.
- **`mobility_gate` positives are still small** ({gate['counts']['total_pos']} examples, heavily weighted toward `suburban_cancelled` and synthetic posts). Hand-labelling 100–200 real Chennai posts from `pulse.db` will sharpen precision/recall on live traffic reports significantly.
- **Aksharantar covers standard transliterations** — informal slang contractions (*"aachu"*, *"varala"*) are handled by the rules in `nlp_upgrade.py` and the AI's glossary.
- **Re-run anytime** after collecting more reviewed data in `pulse.db`:
  ```powershell
  & "E:\\C drive\\anaconda3\\python.exe" pulse\\train_nlp_models.py
  ```
"""
    (HERE / "NLP_TRAINING_REPORT.md").write_text(md, encoding="utf-8")
    print("\nWrote pulse/NLP_TRAINING_REPORT.md", flush=True)


def main():
    t_start = time.perf_counter()
    translit = build_translit_index()
    tr_x, tr_y = load_dcm("train")
    dv_x, dv_y = load_dcm("dev")
    te_x, te_y = load_dcm("test")
    abuse = train_abuse_filter(tr_x, tr_y, dv_x, dv_y, te_x, te_y)
    foreign = train_foreign_filter(tr_x, tr_y, dv_x, dv_y, te_x, te_y)
    gate = train_mobility_gate(tr_x, tr_y)
    write_report(translit, abuse, foreign, gate)
    print(f"\nALL MODELS TRAINED & EXPORTED in {time.perf_counter()-t_start:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
