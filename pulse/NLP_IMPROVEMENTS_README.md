# NLP Improvements Guide (`abishek` branch / merged into `combined`)

Branch **`abishek`** starts from **`barath`** (`599a8ae`, 30 Dec 2026) and adds **all 6 NLP upgrades plus 4 trained zero-dependency local NLP assets** in a **modular, merge-friendly** way so future commits on `barath` can adopt them with **near-zero git conflicts**. Merged into **`combined`** (`dfed798`) with latest `origin/barath` (`758e82f`).

---

## Total NLP Architecture Flow (End-to-End)

```mermaid
flowchart TD
    A["Raw Posts In\n(News, YouTube, Reddit, Mastodon, Telegram,\nOfficial CMRL/MTC/SR, RailRadar, Citizen Form)"] --> B["Text Cleaning\n(HTML/Google News link strip, Unicode NFC)"]
    B --> C["Local Zero-Cost Filters\n(mobility_gate.json · foreign_filter.json · abuse_filter.json)\n+ Keyword & Place-Cue Prefilter"]
    C -- "Junk / Foreign / Abuse" --> X["Stored as Rejected\n(never wastes AI quota)"]
    C -- "Likely Mobility" --> D["LLM Extraction (Batch of 10)\nSystem Message (static rules + glossary, cached 50% off)\nUser Message (numbered posts only)\nGemini 3.5 Flash-Lite / Groq gpt-oss-20b → 120b → Rules"]
    D --> E["Deterministic Post-NLP Rules (nlp_upgrade.py)\n1. detect_language_v2 (EN/TA/Tanglish/mixed/not known language)\n2. extract_minutes_ago (EN/TA/Tanglish relative time)\n3. refine_extraction (non-bus breakdown, crash>block, footpath)\n4. pick_best_place (near/kitta/அருகே priority)"]
    E --> F["Location & Transit Grounding\n1. gazetteer.csv (142 places + Tamil case endings)\n2. chennai_translit.json (Aksharantar 187 aliases)\n3. mtc_stops.csv (14,933 real MTC stops + GPS)\n4. mtc_routes.json (1,029 real MTC routes)\n5. transit_lines.json (Metro & Suburban)\n6. Nominatim fallback (CMA-bounded)"]
    F --> G["Fusion & Cross-Language Dedup\nLexical token_sort_ratio >= 85\n+ is_semantic_copy (multilingual embeddings or concept fallback)\n+ story.py (48h crash matching) & transit.py"]
    G --> H["Claim-by-Claim Verification\n(LocalCorpus, Chennai News, TV Headlines, Open-Meteo Rain)\n+ Deterministic Floors & Guardrails"]
    H --> I["Outputs & Interpreter\n- interpret_to_english() + 'not known language'\n- /data (Language badge + EN: box + CSV)\n- /nlp-test (live sandbox tester, cached <55 ms)\n- Main Map, 3D Map, Incidents, Daily Records"]
```

### Layer-by-Layer Summary
1. **Ingest & Clean:** Strips Google News redirect markup & normalizes Tamil Unicode (`NFC`, `ா்` → `ர்`).
2. **Pre-Filter (₹0 local):** Keyword/place-cue gate plus optional DravidianCodeMix-trained `foreign_filter.json`, `abuse_filter.json`, and `mobility_gate.json`.
3. **LLM Extraction (Cached Split):** Static instructions & glossary sit in the `system` message (Groq 50% automatic prefix caching; Gemini/Groq fallback; Barath's batch-halving `TooLong` guard).
4. **Deterministic Repair:** Fixes language (`mixed`, `"not known language"`), elapsed time (`minutes_ago`), category tie-breakers, and specific preposition-anchored place selection.
5. **Grounding (Zero-API Lookups):** `gazetteer.csv` → Aksharantar Tanglish aliases → **14,933 real MTC stops** → **1,029 real MTC routes** → OSM/SR transit lines → Nominatim fallback (CMA polygon check).
6. **Cross-Language Dedup & Fusion:** Merges English/Tanglish/Tamil reposts and paraphrases, links cross-category cause-and-effect, and keeps crashes unified for 48 hrs.
7. **Verification & Output:** Claim-by-claim checks, severity scoring, offline English interpretation (`interpret_to_english`), cached `/data` display, and `/nlp-test` sandbox.

---

## Live Gemini Benchmark (`gemini-3.5-flash-lite` on `combined`, 31 Dec 2026)

Measured directly on `pulse/benchmark/tanglish.json` (`dev` + `heldout`) with our `nlp_upgrade.py` rules active:

| Split | Metric | Gemini (`gemini-3.5-flash-lite`) |
|---|---|---:|
| **`dev`** (20 pos / 10 neg) | Prefilter / LLM recall | **100% / 100%** |
| **`dev`** | Junk wrongly accepted | **0/10 = 0%** |
| **`dev`** | Category / Place / Status | **100% / 100% / 100%** |
| **`dev`** | End-to-end (category + place) | **20/20 = 100%** |
| **`heldout`** (20 pos / 10 neg) | Prefilter / LLM recall | **100% / 95%** *(only skipped vague `h19`: "Station pakkam bus varala da")* |
| **`heldout`** | Junk wrongly accepted | **1/10 = 10%** *(`hn10`: shelter petition)* |
| **`heldout`** | Category / Place / Status | **100% / 100% / 100%** |
| **`heldout`** | End-to-end (category + place, non-ambiguous) | **19/19 = 100%** |

*Real-data benchmark (`pulse/benchmark/real_scores.json`, Barath's 185 checked real Chennai posts — `open`: 129, `hidden`: 56):*
- **`real_after_b5` (`open`):** `keep_precision 93.2%`, `seen_recall 91.7%`, `sub_category 100%`, `place 92.6%`, `event_date 95.6%`, **`verdicts_right 6.7%` (1/15 — verification is the #1 area to improve next)**.
- **`real_after_b5` (`hidden`):** `keep_precision 95.0%`, `keep_recall 57.6%`, `sub_category 100%`, `place 100%`, `event_date 100%`.

---

## CUMTA Production Launch Checklist (Internal Deployment)

Because this project is being prepared for **live launch under CUMTA**, complete these before production cutover:
1. **Switch off Free-Tier LLM APIs:** Move from free tier (where providers may train on prompts) to **Paid Gemini Tier 1** or **Groq Paid / self-hosted open-weight model** for strict government data privacy & SLA stability.
2. **Rotate all API keys** previously shared in chat/laptops and store production keys only in the server's secret manager / environment variables (never `.env` in Git).
3. **Replace synthetic benchmarks with real data tracking:** Track Barath's **185-post real Chennai benchmark** (`pulse/benchmark/real_eval.py` & `real_scores.json`), especially **verification verdicts** (currently the lowest metric at `6.7%` on the open split — top priority for improvement!).
4. **Confirm official CMA jurisdictions** beyond GCC with CUMTA (Tambaram/Avadi Corporations, State Highways, NHAI) and replace the traced CMA boundary with CMDA's official shapefile/GeoJSON when available.
5. **Complete Phase 2/8 cleanup:** Run `purge_tomtom.py --delete` (and rotate old backups holding TomTom data), set `REVIEW_KEY` & `SYNC_KEY`, build & test the Docker image, and host on a **24/7 server with persistent disk** (e.g. CUMTA cloud/VM or Oracle Cloud Always Free).

---

## Why This Won't Conflict With `barath`

**95% of the new code lives in brand-new files** that `barath` does not modify:

| File | Purpose | Conflict risk |
|---|---|---|
| `pulse/nlp_upgrade.py` | **All 6 NLP rules + zero-dependency loaders/scorers** for the 4 trained JSON models | None (new file) |
| `pulse/test_nlp_upgrade.py` | Offline unit tests for all 6 rules + all 4 trained models | None (new file) |
| `pulse/train_nlp_models.py` | Reproducible offline trainer (DravidianCodeMix + Aksharantar + `pulse.db`) | None (new file) |
| `pulse/NLP_TRAINING_REPORT.md` | Full metrics report, sample mined aliases & honest caveats | None (new file) |
| `pulse/data/mtc_stops.csv` | **14,933 real MTC bus stops** with exact GPS coords (732 KB) | None (new file) |
| `pulse/data/mtc_routes.json` | **1,029 real MTC routes**, depots & origins/destinations (213 KB) | None (new file) |
| `pulse/data/chennai_translit.json` | **187 place / 68 mobility-word Tanglish aliases** from 3.25M Aksharantar pairs (12.1 KB) | None (new file) |
| `pulse/data/abuse_filter.json` | Offensive/abusive Tamil-English YouTube comment filter (196.7 KB) | None (new file) |
| `pulse/data/foreign_filter.json` | Non-Tamil foreign-language comment filter (113.1 KB) | None (new file) |
| `pulse/data/mobility_gate.json` | Stage-1 mobility vs noise gate (150.2 KB) | None (new file) |
| `pulse/NLP_IMPROVEMENTS_README.md` | This guide (including exact manual drop-in snippets) | None (new file) |
| `pulse/nlp_test.html` | Standalone interactive `/nlp-test` web page (zero React rebuild) | None (new file) |
| `pulse/pipeline.py` | Only **6 tiny guarded hooks** (`if nlp is not None:`) | Very low |
| `pulse/app.py` | Adds `/nlp-test`, `/api/nlp-test`, `/api/nlp-test/status` + enriches `/api/reports` & `/api/rejected` with `detected_language` & `english_interpretation` | Low |
| `pulse/data.html` | Adds **Language** column, **`EN:`** interpretation box, **NLP tester** header link, search & CSV fields | Low |
| `.gitignore` | Ignores multi-GB raw/parquet & external NLP dataset folders | Very low |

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

## External Dataset Training & Zero-Dependency Models

Trained offline on **30 Dec 2026** via `pulse/train_nlp_models.py` (full details in `pulse/NLP_TRAINING_REPORT.md`). All outputs are exported as **pure-JSON weights (< 0.5 MB combined)** so they run inside `venv/`, Anaconda, and Docker **without installing `scikit-learn`**.

### Datasets Used
1. **DravidianCodeMix** (`nlp dataset/{train,dev,test}-00000-of-00001.parquet`) — **43,919** real YouTube Tamil-English code-mixed comments (`0` not offensive, `1` non-Tamil foreign language, `2–5` offensive/abusive).
2. **AI4Bharat Aksharantar Tamil** (`nlp dataset/tam/tam_{train,valid,test}.json`) — **3,251,225** real Tamil ↔ Romanized (Tanglish) word pairs.
3. **Local data** — `pulse/gazetteer.csv` (142 places), `pulse/pulse.db` (90 accepted incident reports + 186 rejected posts), `pulse/benchmark/dataset.json` (64 posts), and `pulse/benchmark/tanglish.json` (**`dev` split only** for training; **`heldout` split strictly unseen** for testing).

### Trained Artifacts & Verified Metrics

| Artifact | Size | Function in `nlp_upgrade.py` | Verified Score |
|---|---:|---|---|
| `pulse/data/chennai_translit.json` | 12.1 KB | `translit_place_match()`, `translit_mobility_words()` *(wired into `pick_best_place()`)* | **78 gazetteer places** (187 aliases), **35 mobility words** (68 aliases) |
| `pulse/data/abuse_filter.json` | 196.7 KB | `is_offensive_comment(text)` | Official `test` (n=4,232): **Acc 82.2% · F1 68.5%** (portable JSON: **F1 66.0%**, recall **85.1%**) |
| `pulse/data/foreign_filter.json` | 113.1 KB | `is_foreign_language(text)` | Official `test` (n=4,392): **Acc 98.3% · F1 77.8%** (portable JSON: **Acc 98.2% · F1 77.1%**) |
| `pulse/data/mobility_gate.json` | 150.2 KB | `mobility_score(text)` | 5-fold CV: **F1 92.3%** · Unseen `tanglish.json` heldout (n=30): **Recall 95.0% · F1 84.4%** (portable JSON: **82.6%**) |

**Sample Aksharantar variants learned:**
- **Places:** `Adyar` → `adaiyaaru`, `adayar`, `adaiyaar` · `Alandur` → `aalanthur`, `aalandhoor` · `Ambattur` → `ambathur` · `Adambakkam` → `aathambaakkam`
- **Mobility words:** `அருகே` → `aruke`, `arugae` · `கூட்டம்` → `koottam`, `kuuttam` · `கோளாறு` → `koolaaru`, `kolaaru` · `சாலை` → `saalai`

**Honest caveats:**
- DravidianCodeMix is a YouTube **offensive/language** dataset (not a mobility dataset), so its labels directly train abuse and non-Tamil filtering and provide realistic Tanglish YouTube *noise* negatives for `mobility_gate`.
- `mobility_gate` currently trains on **155 positives** — hand-labelling 100–200 real Chennai posts from `pulse.db` and re-running `train_nlp_models.py` will improve live traffic precision/recall further.

**Re-train anytime as `pulse.db` grows:**
```powershell
& "E:\C drive\anaconda3\python.exe" pulse\train_nlp_models.py
```

---

## Unknown-Language Detection, Tamil/Tanglish → English Interpreter & Live UI

Added offline (₹0 API cost) support for translating/interpreting Tamil & Tanglish sentences into English, rejecting unsupported languages clearly, and inspecting results directly in the browser (**React `pulse/ui/` and `pulse/ui_dist/` were intentionally left untouched** to avoid hashed-bundle merge conflicts with `barath`).

### 1. `"not known language"` Detection (`nlp.detect_language_v2`)
- **Non-Tamil Unicode scripts** (Hindi/Devanagari, Malayalam, Telugu, Kannada, Bengali, Gujarati, Punjabi, Odia, Arabic/Urdu, Russian/Cyrillic, Chinese, Japanese, Korean, Hebrew, Thai) → returns `"not known language"`.
- **Latin-script foreign text** (e.g. Hinglish `"namaste bhai kaise ho"`, `"kya bhai kaisa hai"`, French `"je vous aime bravo pour clip de merde"`) → caught via DravidianCodeMix `foreign_filter.json` (`threshold=0.80`), guarded so English mobility text is never misflagged.

### 2. Offline English Interpreter (`nlp.interpret_to_english`)
- Converts **Tamil, Tanglish, and mixed** mobility text into readable English using rules + Aksharantar variants + 142 gazetteer places + 14,933 MTC stops + 1,029 MTC routes.
- Returns `"Not known language (only English, Tamil, and Tanglish are supported)."` for unsupported languages.
- Fixed regex word boundaries so `"ரத்து"` (cancelled) **never** matches inside `"போக்குவரத்து"` (traffic), and added `"road romba mosama irukku"` → `Pothole / road damage.`
- Strips the typed-form header prefix (`"MTC Bus › ... . "`) on `/api/reports` so pure Tamil/Tanglish typed reports keep their true detected language.

| Sample Input | Language | English Output |
|---|---|---|
| `Velachery la mazhai thanni nikkudhu, bus varala` | `tanglish` | *Waterlogging, delay / not arriving (bus affected) due to rain near Velachery — ongoing.* |
| `70V bus varala Koyambedu kitta, romba koottam` | `tanglish` | *MTC bus route 70V delay / not arriving, overcrowding near Koyambedu — ongoing.* |
| `adaiyaaru bridge kitta 20 nimisham munnadi accident aachu` | `tanglish` | *Accident near Adyar (about 20 min ago).* |
| `வேளச்சேரியில் மழை காரணமாக தண்ணீர் தேங்கி உள்ளது` | `tamil` | *Waterlogging due to rain near Velachery — ongoing.* |
| `இங்கு மிகுந்த போக்குவரத்து நெரிசல் உள்ளது` | `tamil` | *Heavy traffic congestion.* |
| `Intha road romba mosama irukku` | `tanglish` | *Pothole / road damage.* |
| `namaste bhai kaise ho` / `यह सड़क बहुत खराब है...` / `في قناتي على اليوتيوب` | `not known language` | *Not known language (only English, Tamil, and Tanglish are supported).* |

### 3. Browser UI Added (No React Rebuild Required)
- **`http://127.0.0.1:8000/data`** (`pulse/data.html` + `/api/reports` & `/api/rejected`):
  - Colour-coded **Language** column (`english`, `tamil`, `tanglish`, `mixed`, red **`not known language`**)
  - **`EN:`** interpretation box directly under non-English posts (red warning for unknown languages)
  - Included in **Search** and **Download CSV**, plus a quick **NLP tester** header link
- **`http://127.0.0.1:8000/nlp-test`** (`pulse/nlp_test.html` + `POST /api/nlp-test`, `GET /api/nlp-test/status`):
  - Read-only sandbox tester (does not add test sentences to `pulse.db` or the live map)
  - Shows detected language, English interpretation, matched place (gazetteer / Aksharantar / MTC stops), MTC route lookup, key-term gloss, and live score bars for `mobility_gate`, `abuse_filter`, and `foreign_filter`

---

## How to Bring These Into `barath` Without Conflicts

### Option A — Copy Only the New Files + Paste 6 Tiny Hooks *(Zero Merge Conflicts!)*
1. Copy these files from `abishek` into `barath`:
   - `pulse/nlp_upgrade.py`
   - `pulse/test_nlp_upgrade.py`
   - `pulse/train_nlp_models.py`
   - `pulse/NLP_TRAINING_REPORT.md`
   - `pulse/nlp_test.html` *(optional standalone tester page)*
   - `pulse/data/mtc_stops.csv`
   - `pulse/data/mtc_routes.json`
   - `pulse/data/chennai_translit.json`
   - `pulse/data/abuse_filter.json`
   - `pulse/data/foreign_filter.json`
   - `pulse/data/mobility_gate.json`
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

## Why the Raw 24.4 GB CSVs, 1.28 GB `data_parquet/`, & `nlp dataset/` Are NOT on GitHub

GitHub **hard-rejects any single file over 100 MB** and recommends repositories stay under 1 GB:
- `Gps Dump and All Stops Data/` = **5.81 GB** (files up to 1,136 MB)
- `November/` = **18.58 GB** (files up to 747 MB)
- `data_parquet/` = **1.28 GB** (3 GPS parquet files are **111–128 MB**, over GitHub's 100 MB limit!)
- `data_parquet.zip` = **~1.28 GB** (over GitHub's 100 MB limit!)
- `nlp dataset/` = **~627 MB** (`tam_train.json` alone is **529.7 MB**, over GitHub's 100 MB limit!)
- `Dataset/` = moved copy of the raw & parquet MTC datasets

All of these are safely listed in `.gitignore`. Instead, the **compact, GitHub-safe extracts and trained models** (`mtc_stops.csv`, `mtc_routes.json`, `chennai_translit.json`, `abuse_filter.json`, `foreign_filter.json`, `mobility_gate.json` — **~1.4 MB combined**) **ARE ready to commit** directly inside `abishek` so every teammate gets the full NLP upgrade immediately.

Share the full `data_parquet/` folder separately via **Google Drive / OneDrive / LocalSend**. Use `compress_to_parquet.py` to convert any future raw CSV dumps losslessly to Zstd Parquet.

---

## Run Tests

```powershell
cd pulse
python test_nlp_upgrade.py   # tests all 6 rules + Aksharantar + 3 trained JSON models
python test_pipeline.py
python test_llm_order.py
python test_taxonomy.py
```
