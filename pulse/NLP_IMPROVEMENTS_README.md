# NLP Improvements Guide (`abishek` branch)

Branch **`abishek`** starts from **`barath`** (`599a8ae`, 30 Dec 2026) and adds all **6 NLP upgrades** in a **modular, merge-friendly** way so future commits on `barath` can adopt them with **near-zero git conflicts**.

---

## Why This Won't Conflict With `barath`

**95% of the new code lives in brand-new files** that `barath` does not modify:

| File | Purpose | Conflict risk |
|---|---|---|
| `pulse/nlp_upgrade.py` | **All 6 NLP rules** (self-contained module) | None (new file) |
| `pulse/test_nlp_upgrade.py` | Offline unit tests for all 6 rules | None (new file) |
| `pulse/data/mtc_stops.csv` | **14,933 real MTC bus stops** with exact GPS coords (from CUMTA GPS dump) | None (new file) |
| `pulse/data/mtc_routes.json` | Real MTC route numbers, origins, destinations, depots (from 75.2M Nov tickets) | None (new file) |
| `pulse/NLP_IMPROVEMENTS_README.md` | This guide (including exact manual drop-in snippets) | None (new file) |
| `pulse/pipeline.py` | Only **6 tiny guarded hooks** (`if nlp is not None:`) | Very low |
| `.gitignore` | Ignores multi-GB raw/parquet folders so they aren't pushed to GitHub | Very low |

---

## The 6 Implemented NLP Improvements

### 1. Deterministic Language Detection (`nlp.detect_language_v2`)
- **Problem fixed:** `mixed` accuracy was **0.0%** in `benchmark/results.md`, and English jokes were mislabelled as `tanglish`.
- **How it works:** Strips URLs, hashtags, and civic acronyms (`MTC`, `CMRL`, `OMR`, `GST`, etc.), then checks script + expanded Tanglish markers deterministically:
  - Tamil script + real English word(s) → `mixed`
  - Tamil script only → `tamil`
  - No Tamil script + Tanglish markers (or Tamil locative `la` in road/transit context) → `tanglish`
  - Otherwise → `english`

### 2. Tamil / Tanglish / English Relative-Time Parser (`nlp.extract_minutes_ago`)
- **Problem fixed:** Event-time accuracy was only **50.0%** in `benchmark/results.md`.
- **How it works:** Extracts elapsed minutes deterministically when the LLM misses `minutes_ago`:
  - `20 mins ago` / `20 nimisham munnadi` / `20 நிமிடம்` → `20`
  - `ara mani neram` / `அரை மணி` / `half an hour` → `30`
  - `1 mani neram` / `ஒரு மணி` / `an hour` → `60`
  - `kaal mani neram` / `கால் மணி` → `15`
  - `ippo thaan` / `just now` / `இப்பதான்` → `5`
  - Safely skips future phrases (`"in 20 mins"`, `"after 1 hour"`).

### 3. Category & Place Tie-Breakers (`nlp.refine_extraction`, `nlp.pick_best_place`)
- **Problems fixed (from `benchmark/results.md`):**
  - Non-bus breakdown (`lorry/car/auto breakdown`) no longer stays `bus_breakdown` → becomes `obstruction` (`road_blocked` flag set).
  - Crash blocking a road (`accident` + `road_closed`/`road_blocked`) keeps root cause `accident` (or `bus_accident` for MTC) and sets `evidence["road_blocked"] = True`.
  - Footpath blocked/crowded becomes `footpath` (`pedestrian`), not `overcrowding`.
  - Specific spot after `near` / `at` / `opp` / before `kitta` / `pakkam` / `அருகே` beats broad corridor names (`"OMR near Sholinganallur"` → `Sholinganallur`).

### 4. System / User Prompt Split for Groq Automatic 50% Prefix Caching (`nlp.split_extract_prompt`)
- **Problem fixed:** Previously the entire 800+ word `EXTRACT_PROMPT` + posts were sent inside one `user` message.
- **How it works:** Sends static rules, 33-subcategory guide, and Tamil/Tanglish glossary in the **`system`** message, and only the 10 numbered posts in the **`user`** message.
  - Qualifies repeated batches (within 2 hrs) for Groq's **automatic 50% cached input discount**.
  - Cached tokens **do not count** toward Groq rate limits.
  - Logs real cache-hit percentages via `nlp.groq_usage_summary()` (`tokens in=... (cached=..., ...%) out=...`).
  - Separates trusted instructions from untrusted user text.

### 5. Real MTC Bus Stops (14,933) & Routes Index (`nlp.match_mtc_stop`, `nlp.lookup_mtc_route`)
- **Problem fixed:** `gazetteer.csv` only had **142 places** and fell back to slow OpenStreetMap Nominatim calls.
- **How it works:**
  - `pulse/data/mtc_stops.csv` contains **14,933 real MTC Chennai bus stops** with exact GPS coordinates. Checked in `search_place()` *before* Nominatim (zero API latency, verified inside `cma.inside`). Generic single words (`road`, `school`, `hospital`, etc.) are filtered out to prevent false matches.
  - `pulse/data/mtc_routes.json` contains real MTC route numbers, top depots, origins, destinations, and ticket counts extracted from the **75.2M November 2026 MTC tickets**. Call `nlp.lookup_mtc_route("23C")` to validate or enrich a route report.

### 6. Cross-Language Semantic Deduplication (`nlp.is_semantic_copy`)
- **Problem fixed:** `classify_report()` used lexical `token_sort_ratio`, which missed Tamil ↔ Tanglish ↔ English paraphrases of the same incident.
- **How it works:**
  - **If `sentence-transformers` is installed:** uses `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` cosine similarity with an in-memory LRU cache (`threshold=0.82`).
  - **Zero-dependency fallback (default):** cross-script concept matcher mapping English, Tanglish, and Tamil mobility terms (`waterlogging` = `thanni` = `தண்ணீர்`, etc.) + place matching (`threshold=0.85`, requires ≥2 concepts in common). Refuses to merge opposing states (`ongoing` vs `resolved`).
  - To enable full neural embeddings (optional):
    ```bash
    pip install sentence-transformers
    ```

---

## How to Bring These Into `barath` Without Conflicts

### Option A — Copy Only the New Files + Paste 6 Tiny Hooks *(Zero Merge Conflicts!)*
1. Copy these files from `abishek` into `barath`:
   - `pulse/nlp_upgrade.py`
   - `pulse/test_nlp_upgrade.py`
   - `pulse/data/mtc_stops.csv`
   - `pulse/data/mtc_routes.json`
2. Add these **6 guarded hooks** into `pulse/pipeline.py` (every hook checks `if nlp is not None:`):

```python
# (1) Near top imports, after `import planned, story`
try:
    import nlp_upgrade as nlp
except ImportError:
    nlp = None

# (2) Inside search_place(), right after `outside = False`
if nlp is not None and cma.about(text, local):
    for m in names:
        hit = nlp.match_mtc_stop(m)
        if hit and cma.inside(hit["lat"], hit["lon"]):
            return (hit["lat"], hit["lon"], hit["name"]), False

# (3) Inside _groq(prompt, system=None)
msgs = ([{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        if system else [{"role": "user", "content": prompt}])
# pass `msgs` in body["messages"], and after r.raise_for_status():
data = r.json()
if nlp is not None:
    usage_msg = nlp.groq_usage_summary(data)
    if usage_msg:
        log.info("groq %s: %s", model, usage_msg)
return data["choices"][0]["message"]["content"]

# (4) Inside llm_json(con, prompt, system=None)
cache_src = nlp.cache_key_for_split(system, prompt) if (system and nlp is not None) else (f"{system}\n{prompt}" if system else prompt)
# call `_groq(p, system=system)` and `_gemini(f"{system}\n\n{p}" if system else p)`

# (5) Inside detect_language(t), normalize(ext, text), and _ask(con, posts)
#   detect_language: return nlp.detect_language_v2(t) if nlp else ...
#   normalize:       ext["language"] = nlp.detect_language_v2(text); ext = nlp.refine_extraction(ext, text, GAZ)
#   _ask:            sys_p, usr_p = nlp.split_extract_prompt(EXTRACT_PROMPT, SUB_GUIDE, numbered)
#                    out = llm_json(con, usr_p, system=sys_p)

# (6) Inside classify_report(), right after the lexical COPY_SIM check
if nlp is not None:
    sem_dup, sem_score = nlp.is_semantic_copy(post["text"], row["text"], GAZ)
    best = max(best, sem_score)
    if sem_dup:
        return "copy", best
```

### Option B — Normal Git Merge
```bash
git checkout barath
git merge abishek
```
Because `barath` and `abishek` only overlap on those 6 tiny spots in `pulse/pipeline.py`, any conflict takes under 1 minute to resolve.

---

## Why the Raw 24.4 GB CSVs & 1.28 GB `data_parquet/` Are NOT on GitHub

GitHub **hard-rejects any single file over 100 MB** and recommends repositories stay under 1 GB:
- `Gps Dump and All Stops Data/` = **5.81 GB** (files up to 1,136 MB)
- `November/` = **18.58 GB** (files up to 747 MB)
- `data_parquet/` = **1.28 GB** (3 GPS parquet files are **111–128 MB**, over GitHub's 100 MB limit!)
- `data_parquet.zip` = **~1.28 GB** (over GitHub's 100 MB limit!)

All four are safely listed in `.gitignore`. Instead, the **compact, GitHub-safe extracts** (`pulse/data/mtc_stops.csv` and `pulse/data/mtc_routes.json`, < 1.5 MB combined) **ARE committed** directly inside `abishek` so every teammate gets the full MTC stop & route NLP benefit immediately.

Share the full `data_parquet/` folder separately via **Google Drive / OneDrive / LocalSend**. Use `compress_to_parquet.py` to convert any future raw CSV dumps losslessly to Zstd Parquet.

---

## Run Tests

```powershell
cd pulse
python test_nlp_upgrade.py
python test_pipeline.py
python test_llm_order.py
```
