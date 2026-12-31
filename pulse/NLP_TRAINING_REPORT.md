# Local NLP Training & Evaluation Report (`abishek` branch)

Trained offline with `pulse/train_nlp_models.py` on **30 Dec 2026** using the real datasets added to `nlp dataset/` plus local `pulse.db` and benchmark files. All models are exported as **zero-dependency JSON** (`pulse/data/*.json`) so they run in `venv/`, Anaconda, and Docker without adding `scikit-learn`.

---

## Datasets Used

1. **DravidianCodeMix** (`nlp dataset/{train,dev,test}-00000-of-00001.parquet`) — **43,919** real YouTube Tamil-English code-mixed comments:
   - `label 0`: not offensive (25,425 train)
   - `label 1`: non-Tamil foreign language (1,454 train — Hindi, Malayalam, Arabic, French)
   - `labels 2–5`: offensive / abusive comments (8,260 train)
2. **AI4Bharat Aksharantar Tamil** (`nlp dataset/tam/tam_{train,valid,test}.json`) — **3,251,225** real Tamil ↔ Romanized (Tanglish) pairs scanned.
3. **Chennai Mobility Pulse local data** — `pulse.db` (90 accepted incident reports, 186 rejected posts), `benchmark/dataset.json` (64 posts), and `benchmark/tanglish.json` (**dev split only** for training; **heldout split strictly unseen** for testing).

---

## 1. Aksharantar Tamil ↔ Tanglish Dictionary (`pulse/data/chennai_translit.json`)

- **Pairs scanned:** 3,251,225
- **Gazetteer places covered:** 78 (187 unambiguous Romanized aliases)
- **Mobility words covered:** 35 (68 unambiguous Romanized aliases)
- **Artifact size:** **12.1 KB**

**Sample mined place variants:**
- **Adambakkam:** adambakkam, aathambaakkam
- **Adyar:** adyar, adaiyaaru, adayar, adaiyaara, adaiyaar
- **Alandur:** aalanthur, aalandhoor, aalanthoor, alandur, aalnthoor
- **Alapakkam:** alapakkam
- **Ambattur:** ambathur, ambattur
- **Anakaputhur:** anakaputtur, anagaputhur

**Sample mined mobility word variants:**
- **அருகே:** aruke, arugae
- **ஆம்புலன்ஸ்:** ambulances, ambulance
- **குழி:** kuzhi
- **கூட்டம்:** koottam, kuuttam, kuutam
- **கோளாறு:** koolaaru, kolaaru
- **சாலை:** saalai

---

## 2. Offensive / Abusive Comment Filter (`pulse/data/abuse_filter.json`)

Trained on DravidianCodeMix (`train` = 33,685, threshold tuned on `dev` = 4,216, evaluated on official `test` = 4,232). Artifact size: **196.7 KB** · Threshold: `0.5`.

| Split | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Official `dev` (sklearn) | 82.2% | 60.2% | 78.5% | 68.1% |
| Official `test` (sklearn) | 82.2% | 60.6% | 78.6% | 68.5% |
| Official `test` (portable JSON) | 78.4% | 53.8% | 85.1% | 66.0% |

---

## 3. Non-Tamil Foreign-Language Filter (`pulse/data/foreign_filter.json`)

Trained on DravidianCodeMix (`train` = 35,139, `dev` = 4,388, `test` = 4,392). Flags non-Tamil YouTube comments (Hindi, Malayalam, Arabic, French) before hitting the AI. Artifact size: **113.1 KB** · Threshold: `0.75`.

| Split | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Official `dev` (sklearn) | 98.3% | 75.9% | 84.3% | 79.9% |
| Official `test` (sklearn) | 98.3% | 75.7% | 80.0% | 77.8% |
| Official `test` (portable JSON) | 98.2% | 71.9% | 83.1% | 77.1% |

---

## 4. Stage-1 Mobility Relevance Gate (`pulse/data/mobility_gate.json`)

Training pool: **155** mobility positives (`pulse.db`=90, `dataset.json`=45, `tanglish dev`=20) vs **615** non-mobility negatives (`pulse.db`=186, `dataset.json`=19, `tanglish dev`=10, DravidianCodeMix YouTube noise=400). Artifact size: **150.2 KB** · Threshold: `0.45` (recall-biased so real incidents aren't dropped).

| Evaluation | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| 5-fold Stratified CV (in-domain) | 96.9% | 92.3% | 92.3% | 92.3% |
| Unseen `tanglish.json` heldout (n=30, sklearn) | 76.7% | 76.0% | 95.0% | 84.4% |
| Unseen `tanglish.json` heldout (n=30, portable JSON) | 73.3% | 73.1% | 95.0% | 82.6% |

---

## Honest Caveats & Limitations

- **DravidianCodeMix is an offensive/language YouTube dataset**, *not* a mobility dataset — so its labels directly train **abuse filtering** and **foreign-language filtering**, and serve only as **hard non-mobility YouTube noise** for the mobility gate.
- **`mobility_gate` positives are still small** (155 examples, heavily weighted toward `suburban_cancelled` and synthetic posts). Hand-labelling 100–200 real Chennai posts from `pulse.db` will sharpen precision/recall on live traffic reports significantly.
- **Aksharantar covers standard transliterations** — informal slang contractions (*"aachu"*, *"varala"*) are still handled by our deterministic rules & LLM glossary.
- **Re-run anytime** after collecting more reviewed data in `pulse.db`:
  ```powershell
  & "E:\C drive\anaconda3\python.exe" pulse\train_nlp_models.py
  ```
