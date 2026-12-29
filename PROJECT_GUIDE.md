# Chennai Mobility Pulse: Complete Project Guide (A to Z)

Hackathon problem statement **PS5, Citizen Mobility Intelligence, Chennai**.
This file explains what the project is, how every part works, every function, every database table, every HTTP endpoint and every outside API it uses.
Facts here were read from the code on **29 Dec 2026** (branch `barath`). Where something is simulated, proposed or not built, it says so.
**Every change made so far is listed in [section 23](#23-change-history), newest first.**

---

## Table of contents
0. [At a glance: everything we use](#0-at-a-glance-everything-we-use)
1. [What the project is](#1-what-the-project-is)
2. [The big picture](#2-the-big-picture)
3. [Run it](#3-run-it)
4. [Repository layout](#4-repository-layout)
5. [Data sources (what comes in)](#5-data-sources-what-comes-in)
6. [The pipeline, step by step](#6-the-pipeline-step-by-step)
7. [Verification (the main idea)](#7-verification-the-main-idea)
8. [Severity: two systems](#8-severity-two-systems)
9. [Incident lifecycle, ranking and analytics](#9-incident-lifecycle-ranking-and-analytics)
10. [Human review, citizen messages, commitments, pins](#10-human-review-citizen-messages-commitments-pins)
11. [Context lookups: rain, road, TomTom flow](#11-context-lookups-rain-road-tomtom-flow)
12. [The AI model layer](#12-the-ai-model-layer)
13. [Database](#13-database)
14. [HTTP API reference](#14-http-api-reference)
15. [Every outside API and service](#15-every-outside-api-and-service)
16. [Scheduled jobs](#16-scheduled-jobs)
17. [Front end (React dashboard)](#17-front-end-react-dashboard)
18. [Function reference (every function)](#18-function-reference-every-function)
19. [Tests and benchmarks](#19-tests-and-benchmarks)
20. [What is real, simulated, proposed or missing](#20-what-is-real-simulated-proposed-or-missing)
21. [Operations: checking, troubleshooting, git](#21-operations-checking-troubleshooting-git)
22. [Glossary](#22-glossary)
23. [Change history](#23-change-history)

---

## 0. At a glance: everything we use

### The product in one paragraph
Public posts about Chennai traffic and transport are collected from many sources, read by an AI model (English, Tamil and Tanglish), turned into incidents, **verified claim by claim against other sources**, scored for severity, and shown on a live 2D map, a 3D density map, an incident table and a "case file" view for each pinned incident.

### Technology
| Layer | What we use |
|---|---|
| Backend language | Python 3.11 or newer (developed on 3.13) |
| Web server | FastAPI on Uvicorn (one process runs the API, the collectors and the pipeline) |
| Scheduler | APScheduler 3.11 (collector jobs) and a background thread (pipeline worker) |
| Database | SQLite in WAL mode (`pulse.db`), no server needed |
| Text and web | requests, feedparser (RSS), BeautifulSoup 4 (HTML), trafilatura (article text), pypdf (Southern Railway notices), RapidFuzz (fuzzy place and duplicate matching), python-dotenv (`.env`), certifi |
| Dashboard | React 19, TypeScript 7, Vite 8, Tailwind CSS 4, lucide-react (icons), motion 12. Fonts: Inter for text, Plus Jakarta Sans for titles (Google Fonts) |
| 2D map | Leaflet 1.9 on OpenStreetMap tiles, with the real Chennai boundary (from OpenStreetMap) |
| 3D map | MapLibre GL 6 on the OpenFreeMap "positron" style (falls back to plain OpenStreetMap tiles) |
| Live updates | Server-Sent Events (`/events`), one push every 2 seconds when something changed |
| Build and run | `ui_dist/` is committed, so Node 24 is only needed to change the dashboard |
| Testing | Plain-Python assertion scripts (`test_*.py`) and browser checks with playwright-core on Edge (kept outside the repo) |
| Hosting | Runs on your own computer. A read-only snapshot can be packaged for Vercel (section 21) |

### AI models (the order matters)
1. **Groq `openai/gpt-oss-20b`** (main), then 2. **Groq `openai/gpt-oss-120b`** when the first is rate-limited, then 3. **Google Gemini `gemini-3.5-flash-lite`** if a key is set, then 4. **keyword rules** so the system never stops. Answers are cached by prompt hash.

### Everything that feeds data in
| Kind | Sources |
|---|---|
| Reports of problems | TomTom live incidents, Reddit (RSS plus the Arctic Shift archive), YouTube (5 TV news channels: headlines, comments and replies), News (Google News, The Hindu, Dinamani), Mastodon, Bluesky, Telegram channels, CMRL, MTC and Southern Railway official notices, Indian Railways via RailRadar, and typed dashboard reports |
| Context looked up when needed | Open-Meteo (rain), TomTom Flow (speed, road class), Greater Chennai Corporation road map (ward, zone, road), Nominatim (place names) |
| Verification evidence | Other platforms we already collected, live TomTom incidents nearby, a live news search of Chennai outlets, headlines of 7 TV channels on YouTube, and recorded rainfall for rain or water causes. Only items from around the time of the report count |

### Keys and settings (`.env`)
| Setting | Needed? | For |
|---|---|---|
| `GROQ_API_KEY` | Recommended | The AI model |
| `TOMTOM_KEY` | Recommended | Live traffic and speed |
| `YT_API_KEY` | Optional | YouTube |
| `GEMINI_API_KEY` | Optional | AI backup |
| `RAILRADAR_API_KEY` | Optional | Indian Railways data (free plan: 100 requests a month) |
| `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | Optional | Bluesky |
| `FETCH_MODE`, `FETCH_HOUR`, `ACTIVE_HOURS`, `YT_SEARCH`, `TG_CHANNELS`, `RAILWAY_STATIONS`, `RAILWAY_MIN_DELAY`, `RAILWAY_POLL_MIN`, `ARCTIC_SHIFT`, `REVIEW_KEY`, `NO_COLLECTORS` | Optional | Tuning (see section 3) |

### Features
- **Collection:** 13 collector jobs, run once a day at 9 AM or every few minutes in live mode, polite to the sites (robots.txt, rate limits and back-off).
- **Understanding:** Tamil and Tanglish reading, 91 known Chennai places with exact and fuzzy matching (Tamil names with case endings too), misspelling tolerance.
- **Verification:** claim-by-claim checks, evidence must be from around the time of the report, copies and reposts never count as extra evidence, every item has its time and a link where the source has one, five statuses.
- **Severity:** the original formula (drives map colours) plus a new evidence-based assessment with six category engines and a separate confidence score.
- **Live map:** category icons, severity colours, filters, incident panel, and **Review pins** with a **Case file** for each.
- **3D density map:** hexagon columns with a fly-in, rising animation, pulsing hottest areas, slow rotation and a **Replay** of incidents building up over time.
- **Human review:** confirm, reject, resolve, correct, merge, with an audit log.
- **Citizen messages:** drafted and reviewed by a person; sending is simulated.
- **Official commitments:** promises with deadlines compared against what people report nearby.
- **Context:** rain meter, ward and road, live traffic speed.
- **Pages:** Overview, Live Map, 3D Density Map, Incidents, Analytics, Briefing, Commitments, Sources & Evidence, plus Data tables, News channels, Review queue and the classic map.

### By the numbers
| | |
|---|---|
| Python code | about 4,900 lines in 30 files (including tests) |
| Dashboard code | 26 TypeScript files |
| Web routes | 37 (pages and API) |
| Database tables | 14 |
| Known places | 91 |
| Problem categories | 11 (grouped into 6 on the dashboard) |
| Verification statuses | 5 |
| Tests | 17 test scripts |

---

## 1. What the project is

**Chennai Mobility Pulse** collects public posts about Chennai traffic and transport problems, reads them with an AI model, **checks each claim against other sources**, scores how serious the problem is, and shows the result on a live map for authorities.

The short version for a jury: *a post is not a fact.* The system **reads** posts (extraction) and then **verifies** them (claim by claim, against traffic sensors, other platforms and news), and it does not count a copied post as extra confirmation.

What it handles:
- **Languages:** English, Tamil and **Tanglish** (Tamil written in English letters, e.g. "Velachery la thanni nikkudhu").
- **Eleven problem categories** (`congestion, accident, road_blocked, bus_delay, bus_breakdown, metro_disruption, train_disruption, overcrowding, waterlogging, road_damage, pedestrian`), grouped into **six dashboard categories** (Traffic congestion, Waterlogging & drainage, Road damage, Road closures, Accidents & hazards, Public transport).
- **Five verification statuses:** `agency_confirmed`, `corroborated`, `unverified`, `conflicting`, `rejected`.

## 2. The big picture

```
  SOURCES (collectors.py: once a day at 9 AM, or every 1 to 180 min in live mode)
  TomTom incidents | Reddit RSS + Arctic Shift | YouTube (news channels, comments)
  News RSS (Google News, The Hindu, Dinamani) | Mastodon | Bluesky | Telegram channels
  Official notices (CMRL, MTC, Southern Railway) | RailRadar trains | typed reports (/report)
                         |
                         v
                  raw_posts table  (one row per post, processed=0)
                         |
                         v   pipeline.py  process_batch (10 posts at a time)
        TomTom, train rows -> straight to fuse   other posts -> keyword prefilter
                                                      |
                                                      v
                                   AI extraction (Groq, Gemini backup, rules fallback)
                                   category, place, time, status, claims, flags
                                                      |
                                   place -> gazetteer (91 places) -> Nominatim fallback
                                                      |
                                                      v
                              fuse: join an open incident or create one
                                                      |
                                                      v
                       verify: claim-by-claim against TomTom, other platforms, news outlets,
                       TV headlines and rainfall, all from around the same time
                                                      |
                                                      v
                       severity score, status (ongoing / resolved), priority rank
                                                      |
                                                      v
        app.py (FastAPI)  ->  /events (live stream, 2 s)  ->  React dashboard
                                                               map, 3D map, incidents, analytics,
                                                               review, commitments, pins
        Context lookups on demand: rain (Open-Meteo), ward/road (GCC GIS), speed (TomTom Flow)
```

One process runs everything: `uvicorn app:app` starts the web server, the collectors (a background scheduler) and the pipeline worker (a background thread).

## 3. Run it

**Easiest on Windows:** double-click `start.bat` in the repository folder. The first run creates the Python environment and installs the packages; then it opens the dashboard. `add-keys.bat` opens the key pages and your keys file, and `fetch-now.bat` fetches straight away.

By hand:
```
python -m venv venv
cd pulse
..\venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env             (then fill the keys you have; all optional)
uvicorn app:app --port 8000
```
Only one server can use port 8000 at a time. Open http://localhost:8000. The React dashboard is pre-built in `ui_dist/`, so Node is not needed to run it.

Without any key it still runs: a rule-based extractor replaces the AI model.

### When data is fetched
`FETCH_MODE=daily` (default): every source is read once a day at 9 AM Chennai time (`FETCH_HOUR`). If the app was off at 9, it fetches when it next starts. The "how often" columns below apply only to `FETCH_MODE=live`, meant for a live demo.

Incidents stay on the live map for 24 hours after their last report (`ACTIVE_HOURS`). Reports 24 to 48 hours old go to history and analytics only. `python collectors.py --fetch-now` fetches from yesterday until now and re-reads posts that were rejected.

### Environment variables (`.env`)
| Variable | Needed? | Purpose |
|---|---|---|
| `GROQ_API_KEY` | Recommended | The main AI model (extraction and claim checking) |
| `GROQ_MODEL` | No | Default `openai/gpt-oss-20b` |
| `GROQ_FALLBACK_MODEL` | No | Default `openai/gpt-oss-120b`, used when the first model is rate-limited. Set empty to turn off |
| `GEMINI_API_KEY` | No | Safety net used only when Groq has nothing left. Not benchmarked on Tanglish |
| `GEMINI_MODEL` | No | Default `gemini-3.5-flash-lite` |
| `TOMTOM_KEY` | Recommended | Live traffic incidents (collector) and live speed (severity assessment) |
| `YT_API_KEY` | Optional | YouTube news channels and comments |
| `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | Optional | Bluesky search. Off if empty |
| `RAILRADAR_API_KEY` | Optional | Indian Railways data via RailRadar (third party). Free plan: 100 requests a month |
| `RAILWAY_STATIONS` | Optional | Station codes for late-train boards, e.g. `MAS,MS`. Each costs one request per poll. Empty by default |
| `RAILWAY_MIN_DELAY`, `RAILWAY_POLL_MIN` | Optional | Minutes late before a train counts (default 60); minutes between polls (default 480) |
| `TG_CHANNELS` | Optional | Comma-separated public Telegram channel usernames. Default `chennai`. Empty turns it off |
| `ARCTIC_SHIFT` | Optional | Set `0` to turn off the Reddit archive backup |
| `REVIEW_KEY` | Optional | A shared key required for review, pin, commitment and message actions |
| `FETCH_MODE` | No | `daily` (default) or `live` |
| `FETCH_HOUR` | No | Hour of the daily fetch, Chennai time (default 9) |
| `ACTIVE_HOURS` | No | Hours an incident stays on the live map after its last report (default 24) |
| `YT_SEARCH` | No | Set `1` to also search all of YouTube by keyword. Off by default |
| `NO_COLLECTORS` | Optional | Set `1` to run only the API and pipeline (used for tests and demos) |

The keys are free-tier. Never share a screenshot of `.env`; rotate keys after the hackathon.

## 4. Repository layout

```
chennai-mobility-pulse\
  PROJECT_GUIDE.md       this file
  start.bat, fetch-now.bat, add-keys.bat   Windows shortcuts (section 3)
  pulse\                 the application
    app.py               web server: API, live stream, serves the dashboard
    pipeline.py          the intelligence: extract, place, fuse, verify, score
    collectors.py        all data collection and the scheduler
    assess.py            category-specific severity assessment (6 engines)
    review.py            human review actions
    interact.py          citizen follow-up messages (draft, review, SIMULATED send)
    commitments.py       official commitments register
    weather.py           rain lookup (Open-Meteo)
    roads.py             ward/zone/road lookup (GCC road GIS)
    seed_demo.py         SYNTHETIC history for Analytics (not real data)
    recent.py            prints the latest collected posts and what became of them
    demo_ctx.py          support for the read-only hosted snapshot
    make_vercel_demo.py  builds that snapshot package
    gazetteer.csv        91 Chennai places: aliases, coordinates, radius
    certs\               one public intermediate certificate (for mtcbus.tn.gov.in)
    index.html           the original single-file dashboard (served at /classic)
    data.html            Data tables page (/data)
    news_channels.html   TV news channel page (/news-channels)
    review.html          Review queue page (/review)
    analytics.html       old analytics page (/analytics)
    ui\                  React source (Vite, TypeScript, Tailwind v4)
    ui_dist\             the built dashboard, committed so Node is not needed
    benchmark\           synthetic benchmark datasets and results
    test_*.py            tests
    pulse.db             the SQLite database (created on first run)
    claude.md, README.txt   older notes (parts are out of date; this file replaces them)
  venv\                  Python environment (not committed)
```

## 5. Data sources (what comes in)

All collectors live in `collectors.py` and write rows into the `raw_posts` table with `save()`. The primary key is `(source, source_id)`, so the same post is never stored twice.

| Source (`source` value) | Function | What it reads | Key | How often | Filter before saving |
|---|---|---|---|---|---|
| **TomTom** (`tomtom`) | `poll_tomtom` | TomTom Traffic Incident Details API over the Chennai bounding box: jams, closures, road works, accidents, delay seconds | `TOMTOM_KEY` | 10 min | None. Structured and located already, so it skips the AI model |
| **Reddit RSS** (`reddit`) | `poll_reddit`, `_poll_reddit` | One combined feed of r/chennai_greivance (own test group, every post taken), r/Chennai, r/chennaicity, r/tamilnadu, plus site-wide search for Chennai mobility posts | none | 1 min (one request; two on every 5th minute) | Posts from other subreddits must match the mobility keyword filter. Handles HTTP 429 with a back-off. Reddit's announced end date for RSS was 13 Nov 2026 |
| **Arctic Shift** (`reddit`) | `poll_arctic` | An archive of Reddit posts, used as a backup so nothing is lost if RSS is rate-limited | none | 5 min | Same mobility filter. Turn off with `ARCTIC_SHIFT=0` |
| **YouTube news headlines** (`news`, id `yt:...`) | `find_yt_news_videos` | Latest mobility videos and live streams from Puthiya Thalaimurai TV, Polimer News, Thanthi TV, News7 Tamil and Sun News (`NEWS_CHANNELS`), through each channel's uploads playlist (1 quota unit) | `YT_API_KEY` | 30 min | Title must look mobility-related. Stored as `title (Channel)`. Shown as YouTube in the UI. All recent headlines, plus those of News18 Tamil Nadu and ABP Nadu (`VERIFY_CHANNELS`), are kept in `yt_videos` and used only as evidence |
| **YouTube comments** (`youtube`) | `poll_yt_comments` | Comments and replies on tracked videos, saved with the video title as context | `YT_API_KEY` | 10 min | Mobility-related comments only. Community posts are not collected: the official API does not offer them |
| **YouTube search** (`news`, id `yt:...`) | `find_yt_videos` | Keyword search for other Chennai videos (100 quota units a call) | `YT_API_KEY` | 3 h | **Off** unless `YT_SEARCH=1`, so only the channels above are used |
| **News** (`news`) | `poll_rss` | Google News RSS searches (English and Tamil: traffic, roads and potholes, Metro and trains, waterlogging, DT Next by site), plus The Hindu (Chennai) and Dinamani (Chennai edition) feeds | none | 10 min | Direct feeds keep only mobility-looking headlines. Full article text is fetched for relevant headlines, respecting robots.txt |
| **Mastodon** (`mastodon`) | `poll_mastodon` | mastodon.social hashtag timelines: chennai, chennairains, chennaitraffic, chennaimetro | none | 10 min | Stored; the pipeline filters |
| **Bluesky** (`bluesky`) | `poll_bluesky` | Search for Chennai places | `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | 10 min | Off without a login |
| **Telegram** (`telegram`) | `poll_tg_web`, `parse_tg` | Public channel web preview `t.me/s/<channel>`; no login, no private chats | none | 5 min | Last 3 days and mobility keywords only. No active public Chennai traffic channel was found, so it yields little |
| **Official notices** (`official`) | `poll_official`, `parse_cmrl_press`, `parse_mtc` | CMRL press-release page and MTC news and notices pages | none | 30 min | Last 45 days and service-related words. MTC needs an extra certificate (`certs/`) |
| **Southern Railway notices** (`official`) | `poll_southern_railway`, `parse_sr_list`, `parse_sr_notice`, `sr_active` | Chennai Division press-release page and its PDFs: suburban EMU line blocks | none | 30 min | Train-service notices from the last 45 days. A block goes on the map only on its dates and during its hours; withdrawn notices are dropped |
| **Indian Railways** (`railway`) | `poll_railways`, `parse_rail_exceptions`, `parse_rail_board` | RailRadar API (third party, not affiliated with Indian Railways): cancelled, diverted and rescheduled trains touching Chennai, and optionally late or cancelled trains on station boards | `RAILRADAR_API_KEY` | 8 h by default (`RAILWAY_POLL_MIN`); free plan is 100 requests a month, non-commercial | Chennai stations only. Becomes a `train_disruption` incident, shown as a data-feed incident. Off without a key |
| **Typed reports** (`citizen`, `official`) | `POST /report` (app.py) | Reports typed into the dashboard. `[SIMULATED agency advisory]` text is the simulated agency source | none | on demand | Goes through the same pipeline |

Other collector helpers: `db()` (opens SQLite with WAL and a 60 s timeout), `get_cursor`/`set_cursor` (remember where each source stopped), `iso()`, `allowed(url)` (robots.txt check), `article_text(url)`, `reddit_image(entry)`, `_verify_for(url)` (certificate bundle for MTC), `_add_jobs`, `start_background`.

**Not collected:** Instagram, Facebook, X (Twitter), WhatsApp. Reasons: no free public access, or terms that forbid it.

## 6. The pipeline, step by step

The worker (`pipeline.run_forever`) loops: take up to 10 unprocessed posts, process them, sleep 1 s (or 5 s when idle). Every 5 minutes it also refreshes statuses. Unverified incidents are looked at again as described in section 7.

### Step 1: Pick up posts (`process_batch`)
Selects `raw_posts` with `processed=0` (and not waiting for a retry), oldest first, 10 at a time.

Text from Google News is first cleaned of link markup (`clean_text`). Posts older than 48 hours are dropped here, before the AI, to save its quota.

### Step 2: Route each post
- **TomTom row** (already structured): category comes from the TomTom label (`jam` to `congestion`, `road closed` to `road_blocked`, and so on); the place is the nearest gazetteer place; evidence is marked as an official source. It goes straight to `fuse`, and the resulting incident is marked **feed-only** (a sensor saw it; no person reported it yet).
- **Railway row** (structured train data): becomes a `train_disruption` at the station it names, also feed-only.
- **Any other post:** passes the **keyword prefilter** (`MOBILITY_RE`, which includes Tamil and Tanglish words and common misspellings like "plot hole", "trafic", "acident"), or the **place-plus-cue tier** (`PLACE_CUE_RE` together with a strict gazetteer place match). Posts that fail are marked processed with the reason "No mobility keywords (prefilter)". This saves AI quota.

### Step 3: AI extraction (`extract_batch`, `llm_json`)
The posts that passed go to the AI model in one prompt (`EXTRACT_PROMPT`). For each post it returns: `is_mobility`, `relevance`, `category`, `language`, `sentiment`, `location_mentions`, `location_confidence`, `location_ambiguous`, `minutes_ago`, `status` (ongoing / resolved / unknown), `direction`, `cause`, the five **claims** (issue, location, time, cause, service impact), `evidence_spans` (exact phrases), `evidence` flags (`road_blocked`, `vehicles_stuck`, `injury`, `official_source`) and a 12-word `summary`. The prompt contains a Tamil and Tanglish glossary and rules such as "an angry complaint about a concrete road problem is still a report".
`normalize()` repairs the output. If every AI model is unavailable, `rule_extract()` (regex rules) takes over so the system never stops, and posts the rules cannot judge are retried up to 3 times (45 s, 90 s, 135 s).
**Second look** (`second_look`): in a batch of ten, the AI sometimes drops a plain closure or cancellation that it accepts when asked about it alone. When the keyword rules see one at a known place, the AI is asked once more about that post only. The AI still decides.

### Step 4: Rejection checks
A post is dropped, with a stored reason, if: it is not mobility or relevance is under 0.5; its place is too vague ("near the station"); or no Chennai place is found.

### Step 5: Find the place
1. `Gazetteer.match()` against 91 places (`gazetteer.csv`), first by exact alias, then fuzzy (whole-word spans, `ratio >= 85`, so "velachary" matches but "Nanganallur" does not match "Sholinganallur", and "Thillai Ganga Nagar" is not read as "Anna Nagar"). Tamil names match with their case endings (போரூரில், தாம்பரத்தில்).
2. Fallback: `nominatim()` (OpenStreetMap), limited to the Chennai box, at most 1 request a second, cached forever in `geo_cache`.

### Step 6: Fuse into incidents (`fuse`)
A report joins an existing incident if all three hold:
- **Time:** it falls within **60 minutes** of the incident, or within 24 hours for long-lasting problems (closures, train and Metro disruption, road damage). Both ends count, because the daily fetch reads old posts late.
- **Kind:** the category is compatible (`COMPATIBLE` table, e.g. a bus delay can join a waterlogging incident).
- **Distance:** within the largest of **500 m**, the place's radius and the incident's radius.

Otherwise a new incident is created. A person's report goes first to an incident about the same problem, then to one that people reported, then to the nearest. When it is the first human report on a sensor-only incident, it can rename it, so "Adyar flyover closed" is not filed as a jam. Reports 24 to 48 hours old go to history only; older ones never become incidents. A "cleared" report with nothing active to clear is dropped.
`classify_report` labels each report: `copy` (wording at least 85% similar by token-sort ratio, or the same image, so a repost and not new evidence), `update` (the same author again, counted as one source) or `original` (a different author in their own words). Only `original` reports count as independent evidence. Similarity is by wording, not meaning.
New worse details (road blocked, injury) trigger an `escalation` note.

### Step 7: Verify, score, status
See sections 7, 8 and 9.

### Step 8: Publish
`incidents.updated_at` changes; `/events` (Server-Sent Events) sends changed incidents to the browser within about 2 seconds.

## 7. Verification (the main idea)

`verify(con, inc)` runs after new evidence arrives. Unverified incidents are also looked at again: every 5 minutes in live mode, or once, 10 minutes after the fetch, in daily mode. A person's decision (reject or merge) is never overridden by automation.

1. **Gather outside evidence** from plug-in sources (`SOURCES` list, each a subclass of `EvidenceSource`):
   - `LocalCorpus`: posts from other platforms near the incident, published in its time window.
   - `TomTomNearby`: live TomTom incidents within about 1.5 km, linked to the TomTom map. Only the same kind of problem counts for issue and place.
   - `NewsSearch`: a Google News search for this place and issue, limited to its dates and to Chennai outlets (The Hindu, DT Next, The News Minute, Citizen Matters, ABP, Thanthi, News18, Puthiya Thalaimurai, Sun News, Polimer, News7), plus one general search. The outlet that reported the incident is left out.
   - `YouTubeNews`: stored headlines of the 7 TV channels that name the place and the problem.
   - `WeatherRain`: the Open-Meteo rainfall at the place, for the 6 hours before the first report, only for a rain or water cause, and only when rain was recorded (a dry model never contradicts a person).
   Each item must fall in the incident's time window (`evidence_window`): 24 hours either side for closures and other long-lasting problems, 3 hours before to 12 after for accidents and waterlogging, 3 hours either side for the rest.
2. **Remove copies:** evidence that is a copy of the incident's own posts does not count.
3. **Split into claims** (`incident_claims`): issue, location, time (every incident has one), cause, service impact, with who asserted each.
4. **Check each claim** (`check_claims`): the AI model judges `supported`, `contradicted` or `unverified`, and must cite items and quote exact words. The quote is checked to really appear in a cited item (fuzzy match at least 85), or the claim falls back to `unverified`. The quote is shown only beside the item it was copied from. A jam or rainfall can never support a different problem or its place. **A post never supports its own claim.**
5. **Deterministic floors (they hold even when the AI model is unavailable):** if TomTom recorded the same kind of problem within 1.5 km and in the time window, for a traffic-type issue, issue and location are `supported` (confidence 0.8). If two or more different authors assert the same claim, it is supported (0.5 to 0.75). If the cause claim mentions rain or water and the weather model recorded rain, the cause is `supported` (0.7). The time is `supported` when another source that supports the issue is within 3 hours of the first report (12 for long-lasting problems).
6. **Roll up** (`overall_status`):
   - issue contradicted at confidence 0.7 or more gives `rejected`;
   - any contradicted claim gives `conflicting`;
   - issue and location both supported gives `corroborated`, or `agency_confirmed` if an official source supports both;
   - otherwise `unverified`.
7. Citizen or news support alone is capped at confidence 0.75.
8. Results are stored in `claim_checks` (one row per claim, with the quote, link and time of each item) and `evidence_log` (a history of how evidence grew).

Adding a new evidence source: subclass `EvidenceSource`, implement `search(con, inc)`, and add it to `SOURCES`.

## 8. Severity: two systems

### 8.1 The stored severity (drives the map colour and the ranking)
`rescore()` computes a 0 to 100 score:

```
score = BASE[category]
      + 10 * log2(1 + independent reports)
      + 15 if road blocked + 15 if injury + 5 if vehicles stuck
      + 20 if corroborated, or 25 if agency confirmed
      - 15 if conflicting, or 30 if rejected
clamp to 0..100  (this value is remembered as peak_severity)
minus 40 if resolved, minus 15 if potentially resolved
```
Base values: accident 40, road_blocked 40, waterlogging 30, metro_disruption 30, train_disruption 30, congestion 25, bus_breakdown 20, bus_delay 15, overcrowding 15, road_damage 15, pedestrian 10.
Bands: **Critical** 75 and above, **High** 55, **Medium** 30, **Low** below 30.
Weakness: this formula is driven mostly by the category and by how many reports there are, not by measured conditions.

### 8.2 The evidence-based assessment (`assess.py`, shown beside it)
Six engines, one per dashboard category group. Each is a list of weighted factors scored 0 to 100. **A factor with no data is "Unknown", is left out of the score, and lowers the confidence. It is never counted as zero.** Level 1 to 5 comes from the score: 0-19 Low, 20-39 Moderate, 40-59 High, 60-79 Severe, 80-100 Critical.

| Group | Factors (weight %) |
|---|---|
| Traffic congestion | Speed drop 35, TomTom reported delay 15, Duration 15, Road importance 15, Reports from different sources 10, Road blocked or vehicles stuck 10 |
| Waterlogging & drainage | Water depth 30 (unknown), Road accessibility 25, Rainfall 15, Duration 15, Road importance 10, Reports 5 |
| Road damage | Size and depth 30 (unknown), Accident linked 20, Road importance 20, Repeated complaints 20, Duration 10 |
| Road closures | Official confirmation 25, Road blocked 25, Traffic impact (speed drop) 20, Road importance 15, Duration 10, Alternative routes 5 (unknown) |
| Accidents & hazards | Injuries or deaths 40, Road obstruction 20, Official confirmation 15, Vehicles stuck 10, Reports 10, Duration 5 |
| Public transport | Service affected and officially confirmed 30, Delay length 25 (unknown), Overcrowding or impact 20, Reports 15, Duration 10 |

- Live inputs: TomTom Flow (current vs normal speed, road class), Open-Meteo (rain), the incident's flags, its age, and its count of separate reports.
- **Confidence** is separate: `0.6 * verification confidence + 0.4 * share of evidence available`.
- **Provisional** if under half the evidence is available. **Needs human review** if level 4 or 5 and not verified.
- Injuries are never assumed and are never inferred from tone.
- **The weights and thresholds are proposals and have not been calibrated against real incidents.** The map still uses 8.1.

## 9. Incident lifecycle, ranking and analytics

- **Freshness** (`freshness`): current, ageing, stale by time since the last report; incidents drop off the active list after **24 hours** (`ACTIVE_HOURS`). Pinned incidents never drop off.
- **Status** (`incident_status`, `refresh_status`, `refresh_statuses`): `ongoing`, `potentially_resolved` (nothing said for a third of the active time, so 8 hours: `QUIET_MIN`), `resolved` (a report says it cleared), `unknown`. Changes are logged in `status_log`.
- **Trend** (`trend`): report rate in the last 30 minutes vs the 30 before: rising, steady, fading, quiet.
- **Emerging** (`emerging`): a place with 3 or more reports in 30 minutes and at least twice its usual rate.
- **Recurrence** (`recurrence`): the same issue at the same place on different days in 30 days.
- **Recirculated** (`recirculated`): same wording as an incident that already expired nearby (possible old news going round again).
- **Impact** (`impact_of`): low, moderate or high, from flags (road blocked, injury, vehicles stuck, service affected).
- **Priority rank** (`rank_score`): `0.35 * severity + 0.25 * freshness + 0.25 * verification confidence + 0.15 * impact`, plus 0.10 if a reviewer confirmed it; multiplied by 0.3 if resolved and 0.7 if potentially resolved.
- **Analytics:** `locality_stats` (hotspot = 3 or more incidents, or seen on 2 or more different days), `clusters` (nearby open incidents grouped; a cluster is an area, not one event), `heat_points`, `trends_over_time`.
- **Feed-only** incidents (only TomTom saw them) are hidden by default in the dashboard; a header toggle shows them.
- Honest note: analytics counts reports and incidents, not traffic. A rise in posts is not a measured rise in congestion.

## 10. Human review, citizen messages, commitments, pins

### Review (`review.py`)
`act()` applies one reviewer action, always with a typed reviewer name, and logs it in `review_actions`:
`confirm`, `reject` (reason required), `resolve`, `keep_pending`, `correct` (new category and/or place), `merge` (moves the reports into another incident and re-verifies it). A rejected or merged incident can no longer be changed by automation. `queue_ids` and `why` build the review queue with the reason each incident is there. An optional `REVIEW_KEY` protects the actions. Real user accounts are future work.

### Citizen follow-up messages (`interact.py`): drafted and reviewed by a person, **sending is simulated**
`draft_for_incident` writes one draft per individual reporter, in the reporter's language (English, Tamil, Tanglish). Two kinds: a "cleared" notice and a one-question follow-up (direction or status). A person approves, edits or rejects each. `eligibility` blocks reporters who opted out and non-individuals (feeds, publishers, agencies). Nothing is really sent, and replies are not processed. Reddit prohibits unsolicited automated messages.

### Official commitments (`commitments.py`)
Finds public promises with a deadline in news and official posts ("expected by January 2027", "within 10 days") that name a known Chennai place, or takes hand-added ones. Each is compared with incidents reported nearby (within 1.5 km or twice the place radius):
- upcoming ("Due in N days"), no deadline stated,
- **deadline passed, N reports since** (the problem is still being reported),
- deadline passed, nothing reported since (**not confirmed complete**).
It never marks a commitment complete; only an official source could, and none is connected.

### Pins (`/api/pins`, `ReviewPins.tsx`)
A pinned incident (`incidents.pinned=1`) stays on the map permanently (past the 24-hour window and the 16-incident cap), with a numbered badge and a compact always-visible card: title, severity, verification status, source chips (repeats grouped, such as `TomTom x3`, with links and a play icon for YouTube), one line for rain and ward/road, and a **Case file** button. Toggle with **Pin on map** in an incident panel.

**Case file** (`CaseFile.tsx`, fed by `/api/pins`): the verdict banner, **what was checked** claim by claim (tick, question mark or cross, the reason, and which source confirmed it), **reported by** (every report with its link), **checked against** (the outside evidence), **right now at this spot** (rain, TomTom speed against normal, ward/road/GPS, severity assessment) and a timeline. The pin with the most real, different-kind evidence gets a **Best evidence** star (`strength` = 10 per confirmed claim + 4 per kind of source + 5 if ongoing, minus 15 if it includes demonstration posts).

## 11. Context lookups: rain, road, TomTom flow

| Module | Endpoint | What it does |
|---|---|---|
| `weather.py` | `GET /api/incidents/{id}/rain` | Open-Meteo hourly precipitation for the 6 hours before the first report, with a link to the reading; cached 15 min per ~1 km. Level: rain (6 h total 1 mm or more), light (0.1 mm or more), none. A **model estimate, not a rain gauge**; context only |
| `roads.py` | `GET /api/incidents/{id}/location` | Greater Chennai Corporation road layer: ward, zone, nearest road within 150 m (800 m search for locality centres). The road name is shown **only when coordinates are exact**, because most incidents sit at a locality's centre. Tambaram is outside the GCC map |
| `assess.py` `tomtom_flow` | (inside `/assessment`) | TomTom Flow Segment: current speed, normal speed, road class (FRC0 motorway to FRC6 local), road closed flag; cached 5 min |

## 12. The AI model layer

- **Order:** Groq `openai/gpt-oss-20b`, then (on a 429 rate limit) Groq `openai/gpt-oss-120b`, then Gemini `gemini-3.5-flash-lite` (only if `GEMINI_API_KEY` is set), then the rule fallback.
- The prompt was tuned and benchmarked on Groq. Gemini was not benchmarked on Tanglish.
- Groq's free tier is **200,000 tokens a day** per organisation; the 20b model's budget can run out, which is why the fallbacks exist.
- **Cache:** every answer is cached by a hash of the prompt in `llm_cache`.
- **Retry:** on 429 or 503 the last model waits as told and retries twice; with another model available it moves on immediately.
- The Gemini key is sent in a header, never in the URL (so it cannot leak into logs).
- Two prompts: `EXTRACT_PROMPT` (read a post) and `CLAIM_PROMPT` (judge a claim against evidence).
- The AI model is not a source of facts. It reads and judges text.

## 13. Database

SQLite (`pulse.db`), WAL mode, 30 to 60 s timeouts. Tables (created in `pipeline.db()`; `commitments` in `commitments.init`):

| Table | Purpose and key columns |
|---|---|
| `raw_posts` | Every collected post. `source, source_id` (primary key), `text, author_hash, posted_at, url, fetched_at, processed, lat, lon, image_url, reject_reason, llm_tries, next_try`. Authors are stored only as a hash |
| `incidents` | One row per incident. `category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_sources, n_independent, severity, severity_band, peak_severity, authority, verification, verify_reason, verify_confidence, verified_at, evidence (JSON), flags (JSON), summary, status, status_note, resolved_at, direction, cause, language, completeness, verified_n, escalation, escalated_at, recirculated, review_status, reviewed_by, reviewed_at, review_note, merged_into, pinned, updated_at` |
| `incident_reports` | Reports attached to an incident. `incident_id, source, source_id, text, url, author_hash, posted_at, image_url, analysis (JSON), relation (original/copy/update), similarity`. A post belongs to one incident |
| `claim_checks` | One row per claim per incident: `claim, claimed, status, confidence, supporting, contradicting, note` |
| `evidence_log` | History of evidence: `n_reports, n_independent, verification, confidence` over time |
| `status_log` | Status changes: old, new, note |
| `review_actions` | Audit log of reviewer actions: actor, action, old and new state, reason, details |
| `interactions` | Citizen message drafts and their review state |
| `opt_outs` | Reporters who opted out |
| `commitments` | Promises: `title, place, lat, lon, radius_m, department, deadline, announced_at, source, url, origin (news/manual), added_by` |
| `llm_cache` | Cached AI answers by prompt hash |
| `geo_cache` | Cached Nominatim lookups |
| `yt_videos` | Headlines of the 7 TV channels, kept 7 days, used as evidence: `video_id, channel, title, intro, published_at` |
| `cursors` | Where each collector stopped (created by the collectors) |

Known scale limits: no indexes yet, and `incident_rows` makes several queries per incident. Fine at demo size; add indexes before a large dataset.

## 14. HTTP API reference

All served by `app.py` on port 8000. `feed=1` includes TomTom-only incidents.

**Pages**
| Route | Returns |
|---|---|
| `GET /` | The React dashboard |
| `GET /classic` | The original single-file dashboard |
| `GET /data` | Data tables (incident reports, rejected posts, YouTube) |
| `GET /news-channels` | TV news channel page |
| `GET /review` | Review queue page |
| `GET /analytics` | Old analytics page |

**Live data**
| Route | Purpose |
|---|---|
| `GET /incidents` | Every active incident (and pinned) with reports, claims, evidence log, freshness, impact, trend, recurrence, rank |
| `GET /events` | Server-Sent Events: changed incidents pushed every 2 s |
| `POST /report` `{text, source}` | Queue a typed report; it goes through the full pipeline |

**Evidence and sources**
| Route | Purpose |
|---|---|
| `GET /api/reports?limit=1000` | One row per report with its platform and incident |
| `GET /api/rejected?limit=500` | Posts that never became incidents, with the reason |
| `GET /api/sources` | Per source: collected, became incidents, last new item, status |
| `GET /api/youtube?limit=500` | YouTube headlines and comments and their outcome, plus tracked videos |
| `GET /api/news-channels?limit=500` | Per TV channel: headlines, on-map count, last collected; key set or not |
| `GET /api/mode` | Whether this is the read-only demo snapshot, and its date |
| `GET /api/evidence` | Raw posts vs independent evidence counts |

**Map and analytics**
| Route | Purpose |
|---|---|
| `GET /api/map/heatmap?days=7&category=&feed=0` | Heat points |
| `GET /api/map/points?hours=168&feed=0` | Incident points for the 3D map |
| `GET /api/map/clusters?hours=6&radius=1500&feed=0` | Grouped nearby incidents |
| `GET /api/analytics/localities?days=30&feed=0` | Per-locality statistics and hotspots |
| `GET /api/analytics/trends?days=14&feed=0` | Incidents and reports per day, category change |
| `GET /api/trends` | Emerging bursts, recurring problems, recent status changes |

**Per incident**
| Route | Purpose |
|---|---|
| `GET /api/incidents/{id}/assessment` | Evidence-based severity assessment |
| `GET /api/incidents/{id}/rain` | Rain check |
| `GET /api/incidents/{id}/location` | Ward, zone, road |
| `POST /api/incidents/{id}/pin` `{pinned, key}` | Pin or unpin |
| `GET /api/pins` | Pinned incidents with their card and case-file data: sources, claims, outside evidence, every report, timeline, live speed, rain, road, assessment, and a `best` star |

**Review and messages**
| Route | Purpose |
|---|---|
| `GET /api/review/queue?hours=24` | Incidents needing review, ranked, with reasons |
| `POST /api/review/{id}/action` `{actor, action, reason, category, place, merge_into, key}` | Apply a reviewer action |
| `GET /api/review/log?incident_id=&limit=50` | Audit log |
| `POST /api/interactions/draft` | Draft citizen messages for an incident |
| `GET /api/interactions?status=&limit=100` | List drafts |
| `POST /api/interactions/{id}/approve` / `/reject` | Approve (simulated send) or reject a draft |
| `POST /api/interactions/opt-out?author_ref=` | Simulate a STOP reply |

**Commitments**
| Route | Purpose |
|---|---|
| `GET /api/commitments` | Register with state and nearby incidents |
| `POST /api/commitments` `{title, place, deadline, department, actor, key}` | Add one |

Interactive docs: http://localhost:8000/docs

## 15. Every outside API and service

| Service | Used in | Key | Purpose | Limits and notes |
|---|---|---|---|---|
| TomTom Traffic Incident Details | `collectors.poll_tomtom`, `pipeline.TomTomNearby` | `TOMTOM_KEY` | Live incidents | Free tier |
| TomTom Flow Segment Data | `assess.tomtom_flow` | `TOMTOM_KEY` | Current vs normal speed, road class | Free tier (daily limit applies); cached 5 min |
| YouTube Data API v3 | `collectors` | `YT_API_KEY` | News videos, comments | 10,000 units a day |
| Groq chat completions | `pipeline._groq` | `GROQ_API_KEY` | Main AI model | Free tier 200,000 tokens a day |
| Google Gemini | `pipeline._gemini` | `GEMINI_API_KEY` | Backup AI model | Optional |
| Open-Meteo | `weather.rain` | none | Rain | Modelled data |
| GCC Road GIS (ArcGIS FeatureServer) | `roads.locate` | none | Ward, zone, road | Public city service |
| Nominatim (OpenStreetMap) | `pipeline.nominatim` | none | Fallback geocoding | 1 request a second; cached |
| Google News RSS | `collectors.poll_rss`, `pipeline.NewsSearch` | none | News and verification search | RSS |
| The Hindu and Dinamani RSS | `collectors.DIRECT_FEEDS` | none | Chennai news | RSS |
| Reddit RSS | `collectors._poll_reddit` | none | Posts | About one request a minute; announced end date 13 Nov 2026 |
| Arctic Shift | `collectors.poll_arctic` | none | Reddit archive backup | Public |
| Mastodon | `collectors.poll_mastodon` | none | Public posts | mastodon.social |
| Bluesky | `collectors.poll_bluesky` | handle and app password | Public posts | Off by default |
| Telegram web preview | `collectors.poll_tg_web` | none | Public channels | Channels only |
| CMRL and MTC websites | `collectors.poll_official` | none | Official notices | robots.txt respected |
| Southern Railway website | `collectors.poll_southern_railway` | none | Suburban train line-block notices (PDF) | Public press releases |
| Google Fonts | the dashboard pages | none | Inter and Plus Jakarta Sans | Offline, the system font is used |
| RailRadar (`api.railradar.in`) | `collectors.poll_railways` | `RAILRADAR_API_KEY` | Cancelled, diverted, rescheduled and late trains touching Chennai | Third party, **not** Indian Railways. Free plan 100 requests a month, non-commercial; default poll every 8 h |

**Looked at and not used:** CUMTA GTFS (portal unreachable; community feed unofficial), IMD (needs registration), GDELT (1 request per 5 s), news APIs such as GNews and NewsAPI (free plans are 12 to 24 hours behind), NTES, MTC and CMRL live tracking (no public API found), X and Instagram (restricted).

## 16. Scheduled jobs

**Daily mode (default):** `fetch_all` runs every job below once, one after another, at 9 AM Chennai time (`FETCH_HOUR`). If the computer was off, it runs at the next start. One source failing never stops the rest.

**Live mode (`FETCH_MODE=live`):** APScheduler runs each job on its own timer:

| Job | Every |
|---|---|
| `poll_reddit` | 1 min |
| `poll_tg_web` | 5 min |
| `poll_arctic` | 5 min (starts 2 min after launch) |
| `poll_tomtom` | 10 min |
| `poll_rss` | 10 min |
| `poll_bluesky` | 10 min |
| `poll_mastodon` | 10 min |
| `poll_yt_comments` | 10 min (starts 1 min after launch) |
| `poll_official` | 30 min |
| `poll_southern_railway` | 30 min |
| `poll_railways` | 8 h (`RAILWAY_POLL_MIN`; does nothing without `RAILRADAR_API_KEY`) |
| `find_yt_news_videos` | 30 min |
| `find_yt_videos` | 180 min (does nothing unless `YT_SEARCH=1`) |

The pipeline worker is separate (a thread, always looping). The reverify and status sweeps run inside it.

## 17. Front end (React dashboard)

Stack: React 19, Vite, TypeScript, Tailwind v4, Leaflet (2D map), MapLibre GL (3D map, loaded lazily). Source in `ui/`, built into `ui_dist/` (`cd ui && npm install && npm run build`). Pages use hash routing (`#/overview`, `#/incident/512`).

**Data flow:** `api/LiveData.tsx` is a provider that fetches `/incidents`, subscribes to `/events`, and also loads clusters, localities, sources, trends and insights. `api/adapter.ts` converts backend rows into UI types (`toIncident`) and holds labels and styles.

| Page | What it shows |
|---|---|
| Overview | A small map, headline counts and a "Needs attention" list |
| Live Map | 2D Leaflet map with category icons coloured by severity, the Chennai boundary, filters, a side panel, and the **Review pins** panel |
| 3D Density Map | MapLibre hex columns by incident density and peak severity, with category and time filters |
| Incidents | Table with search, filters, CSV export and the incident drawer |
| Analytics | Charts: incidents vs reports per day, hotspots, verification mix |
| Briefing | Sudden increases (emerging bursts), recurring problems, recent status changes |
| Commitments | The commitments register and the add form |
| Sources & Evidence | Per-source health and evidence |

**3D Density Map details:** hexagons are binned from the incident points, with a richer colour ramp (cream to deep crimson), ground outlines, a sky haze and lighting. Animation: the camera flies in from a wide view, columns rise outwards from the hottest area, the 6 hottest areas pulse with a red ring and a numbered radar ping, the camera turns slowly until you touch the map (**Rotate** toggles it), and **Replay** plays the chosen time window from the oldest incident to now over 9 seconds. If the computer is set to reduce motion, the automatic animations switch off (a click on Rotate still works).

Other parts: `IncidentDetailDrawer` (tabs Overview, Verification, Automated reading, Evidence, Related, Timeline; Pin, Copy link, review buttons; contains `SeverityAssessment` (a compact summary with the factors behind a toggle), `RainCheck`, `WardInfo`, `PinButton`), `ReviewPins`, `CaseFile`, `ChennaiLeafletMap`, `Sidebar`, `Header`, `DataLabelBadge`, `Toast`, `Skeleton`, `data/chennaiBoundary.ts` (real boundary from OpenStreetMap).

**Text style:** it follows the Chennai One website. Inter is used for all text. Titles and big numbers use Plus Jakarta Sans ExtraBold, a free match for Chennai One's paid Area Normal ExtraBold. Letter spacing is tuned so the layout stayed the same (`ui/src/index.css`).

**Times and links:** each incident shows when it was first reported and its latest report. Sources, evidence and verification items show their time and an "Open source" link. Typed reports have no link, and train records link to RailRadar's home page. When two incidents share a spot, the more severe pin is on top.

Behaviours: loading placeholders, an error banner if the server is unreachable, keyboard shortcut `/` for search, Esc to close the panel, and a cap of 16 incidents shown (pinned ones always shown).

## 18. Function reference (every function)

Generated from the code (`ast`), so it is complete. Line numbers are from 29 Dec 2026.

### `pipeline.py`  (1379 lines)

_Chennai Mobility Pulse - intelligence pipeline._

| Line | Function | What it does |
|---|---|---|
| 70 | `db()` |  |
| 133 | `now_iso()` |  |
| 136 | `parse_time(s)` |  |
| 149 | `ist(t)` | '29 Dec, 07:23 am', Chennai time, for text a person reads. |
| 154 | `apart(a, b)` | '2 h 20 min after' / 'before': how far item time a is from report time b. |
| 162 | `haversine_m(lat1, lon1, lat2, lon2)` |  |
| 169 | `alias_rx(alias)` | Whole-word search for a place name. \b cannot be used for Tamil: it does not count vowel signs as letters, so a Tamil name |
| 177 | `class Gazetteer` |  |
| 178 | &nbsp;&nbsp;`Gazetteer.__init__(self, path)` |  |
| 188 | &nbsp;&nbsp;`Gazetteer.match(self, mention, fuzzy)` | Exact alias inside the mention first, then (unless fuzzy=False) fuzzy match. |
| 216 | &nbsp;&nbsp;`Gazetteer.find_in_text(self, text)` |  |
| 219 | &nbsp;&nbsp;`Gazetteer.nearest(self, lat, lon)` |  |
| 224 | `nominatim(con, q)` | Fallback geocoder. 1 request/second policy, results cached forever. |
| 244 | `_gemini(prompt)` |  |
| 257 | `_groq(prompt)` |  |
| 279 | `llm_json(con, prompt)` | Returns parsed JSON object, or None if every LLM is unavailable. Cached by prompt hash. |
| 377 | `detect_language(t)` |  |
| 382 | `normalize(ext, text)` | Fill/repair the analysis fields so downstream code can rely on them (LLM output or rules). |
| 418 | `rule_extract(text)` | No-LLM fallback so the system never stops. |
| 432 | `clean_text(t)` | Remove HTML from a feed item. Google News adds a long link that only repeats the headline: it tripled the AI tokens per post |
| 439 | `extract_batch(con, posts)` |  |
| 461 | `_norm(t)` |  |
| 464 | `similarity(a, b)` |  |
| 468 | `classify_report(con, inc_id, post)` | How a new report relates to what the incident already holds: |
| 486 | `log_evidence(con, inc_id)` | Append a point to the incident's corroboration history whenever evidence or verdict changes. |
| 498 | `evidence_window(inc)` | The times an outside item must carry to say anything about this incident: a closure is written about for a day before and |
| 505 | `in_window(inc, item)` |  |
| 515 | `tomtom_cat(text)` | Category of a TomTom record from its "[jam] ..." tag, or None. |
| 520 | `author_ref(name)` |  |
| 523 | `own_authors(con, inc)` |  |
| 526 | `class EvidenceSource` | Subclass this to add a new place to look for confirmation (future: X API, Instagram, CCTV...). |
| 529 | &nbsp;&nbsp;`EvidenceSource.search(self, con, inc)` |  |
| 532 | `class LocalCorpus` | Everything the collectors already gathered from OTHER platforms, published around the time of the incident. |
| 535 | &nbsp;&nbsp;`LocalCorpus.search(self, con, inc)` |  |
| 558 | `class TomTomNearby` | Live TomTom incidents within ~1.5 km (free key). |
| 561 | &nbsp;&nbsp;`TomTomNearby.search(self, con, inc)` |  |
| 587 | `class NewsSearch` | Google News search for this place + issue around the time of the incident (free RSS, no key): once over all news, then over the |
| 598 | &nbsp;&nbsp;`NewsSearch.search(self, con, inc)` |  |
| 627 | `class YouTubeNews` | Headlines of the Tamil news channels, stored by the daily fetch (no request here). A channel never confirms its own report. |
| 630 | &nbsp;&nbsp;`YouTubeNews.search(self, con, inc)` |  |
| 648 | `class WeatherRain` | Rainfall at the incident's location (Open-Meteo, a weather MODEL, not a rain gauge). It can only support a rain or water cause: |
| 653 | &nbsp;&nbsp;`WeatherRain.search(self, con, inc)` |  |
| 698 | `incident_claims(con, inc)` | What the incident's reports assert, claim by claim, and who asserted it (copies add nothing). |
| 722 | `_claim(status, conf, note, sup, con_)` |  |
| 725 | `outlet(x)` | Who published a collected news item: its text ends with '(Sun News)' for a video or ' - DT Next' for an article. |
| 733 | `check_claims(con, inc, claims, reports, evidence)` | -> {claim: {status, confidence, note, supporting: [labels], contradicting: [labels], sources: [names]}} |
| 821 | `overall_status(claims)` | Deterministic roll-up: -> (status, confidence). Statuses: agency_confirmed, corroborated, unverified, |
| 837 | `verify(con, inc)` |  |
| 889 | `mark_feed_only(con, inc_id)` | TomTom-only incident: a sensor feed detected it, nobody independent has reported it yet. |
| 902 | `freshness(last_seen, now)` | Current / ageing / stale, from the time of the latest report (stale ones drop off at ACTIVE_HOURS). |
| 908 | `incident_status(con, inc_id, now)` | -> (status, note): ongoing \| potentially_resolved \| resolved \| unknown, from what the reports say, in time order. |
| 936 | `refresh_status(con, inc_id)` |  |
| 952 | `refresh_statuses(con)` | Time-based transitions (an ongoing incident going quiet) need a sweep: no new post triggers them. |
| 959 | `_report_times(con, inc_id)` |  |
| 964 | `trend(con, inc_id, now)` | Is the report rate rising, steady, fading or quiet? Last 30 min vs the 30 before. |
| 973 | `emerging(con, now)` | Places with a sudden jump in people's reports: >=3 in the last 30 min and >=2x the usual rate. |
| 994 | `recurrence(con, inc)` | The same issue at the same place on different days over the last 30 days. |
| 1002 | `recirculated(con, post, lat, lon)` | Same wording as a report of an incident that already expired nearby: possibly old news coming round again. |
| 1012 | `impact_of(flags, category, claims)` | How much the reported problem affects road users and services (separate from severity, which mixes in trust). |
| 1034 | `_since(days, hours)` |  |
| 1037 | `locality_stats(con, days, include_feed)` | Per-locality comparison; 'hotspot' = repeatedly affected (3+ incidents, or seen on 2+ different days). |
| 1061 | `clusters(con, hours, radius_m, include_feed)` | Group nearby open incidents. A cluster is an area with several problems, NOT one event. |
| 1084 | `heat_points(con, days, category, include_feed)` |  |
| 1093 | `trends_over_time(con, days, include_feed)` | Incidents and reports per day, plus per-category change between the two halves of the window. |
| 1121 | `rank_score(inc, impact_level, fresh_score)` | Evidence-based priority 0-100: severity, freshness, verification confidence and impact; cleared incidents sink. |
| 1132 | `band(score)` |  |
| 1135 | `rescore(con, inc_id)` |  |
| 1149 | `fuse(con, post, ext, place, lat, lon, radius)` |  |
| 1225 | `second_look(con, p, ext)` | In a batch of ten the AI model sometimes drops a plain closure or cancellation ("Adyar flyover closed") that it accepts when |
| 1236 | `process_batch(con, limit)` |  |
| 1337 | `reverify_pending(con)` | Every few minutes, look again at unverified active incidents: new evidence may have arrived. |
| 1347 | `last_fetch(con)` | Unix time of the last completed daily fetch, or 0. |
| 1355 | `reverify_due(con, last_reverify, now)` | Live mode: every 5 minutes. Daily mode: once, 10 minutes after a fetch, because no new evidence arrives in between. |
| 1362 | `run_forever(stop)` |  |

### `collectors.py`  (892 lines)

_Chennai Mobility Pulse - automatic ingestion layer (FREE, FULLY AUTOMATIC)._

| Line | Function | What it does |
|---|---|---|
| 39 | `db()` |  |
| 56 | `get_cursor(con, src)` |  |
| 60 | `set_cursor(con, src, val)` |  |
| 63 | `save(con, source, sid, text, author, posted_at, url, lat, lon, image)` |  |
| 71 | `iso(dt)` |  |
| 75 | `allowed(url)` | Respect robots.txt for every site we scrape. |
| 92 | `poll_tomtom()` |  |
| 122 | `parse_tg(html)` | -> [(message id, text, ISO time or None)] from a t.me/s/<channel> page. |
| 131 | `poll_tg_web()` |  |
| 175 | `article_text(url)` | Full article body (embedded X/IG/FB posts inside articles come through as text). |
| 186 | `poll_rss()` |  |
| 225 | `reddit_image(entry)` | Post image from the RSS entry: media thumbnail, else the first i.redd.it / preview.redd.it link. |
| 236 | `_poll_reddit(feeds)` |  |
| 276 | `poll_reddit()` | Runs every minute. Normally exactly one request; two on every 5th minute. |
| 294 | `poll_arctic()` |  |
| 350 | `_clean_title(t)` |  |
| 354 | `parse_cmrl_press(html, base)` | Press-release list: each row links to a PDF whose name carries the date (Press-Release-02.11.2026-English.pdf). |
| 365 | `parse_mtc(html, base)` | MTC news and notices: blocks of <h3>title</h3><li>text <h6>Date: dd/mm/yyyy</h6></li>. |
| 393 | `_verify_for(url)` |  |
| 404 | `poll_official()` |  |
| 434 | `parse_sr_list(html, base)` | -> [(title, "", date, PDF link)] for train-service notices. The date and title are in the PDF's file name. |
| 450 | `_sr_dates(s, year)` | '26th, 28th & 30th November, 1st December 2026' -> ISO dates. A month without a year takes the next year named, else `year`. |
| 467 | `parse_sr_notice(text, year)` | -> {ref, place, start, end, dates, trains, revoked: {ref: [dates]}} or None when the notice gives no place, hours and dates. |
| 483 | `_pdf_text(data)` |  |
| 488 | `sr_active(notices, now)` | Notices for a block later today or running now: -> [(id, text, posted_at, link)]. The text states the hours. |
| 506 | `poll_southern_railway()` |  |
| 554 | `parse_rail_exceptions(data)` | -> [(source id, text)] for cancelled / diverted / rescheduled trains that start or end in Chennai. |
| 570 | `parse_rail_board(data, min_delay)` | -> [(source id, text)] for trains on a station board that are cancelled or at least `min_delay` minutes late. |
| 588 | `poll_railways()` |  |
| 617 | `poll_bluesky()` |  |
| 651 | `poll_mastodon()` |  |
| 672 | `_yt_get(path)` | One YouTube Data API call. The key goes in a header, never in the URL: requests copies the full URL into its error |
| 691 | `_yt_local(text)` | Does the text name Chennai or one of its known places? |
| 696 | `_yt_rank(title, desc)` | 0 = a transport problem in Chennai, 1 = other Chennai video, None = not wanted. The place may be in the description only. |
| 707 | `_yt_intro(desc)` | The first lines of a description, up to the first link or hashtag: after that it is channel boilerplate. |
| 711 | `_yt_videos(con)` |  |
| 714 | `_yt_uploads(name, cid, since)` | The channel's uploads since `since` (newest first), a page of 50 at a time. |
| 733 | `find_yt_news_videos()` | Latest mobility-related videos (incl. live streams) from the news channels. The title itself is a news report. |
| 769 | `find_yt_videos()` | Keyword search for other Chennai videos. Costs 100 units a call, so it runs rarely. Only with YT_SEARCH=1. |
| 786 | `poll_yt_comments()` | Comments that look mobility-related are saved with the video title as context, so 'stuck here 2 hours' under a |
| 820 | `requeue(con, since)` | Give posts since `since` that never became an incident another reading (used by a catch-up, after rules have improved). |
| 828 | `yesterday()` | Start of yesterday, Chennai time, as a UTC ISO string. |
| 833 | `fetch_all(catch_up)` | Every source once, one after another. One source failing never stops the rest. |
| 853 | `fetch_due(last, now)` | Has today's fetch been missed (laptop off or asleep at the fetch hour)? |
| 859 | `_add_daily(s)` |  |
| 868 | `_add_jobs(s)` |  |
| 878 | `start_background()` | Used by app.py so one command runs collectors + pipeline + map. |

### `app.py`  (674 lines)

_Chennai Mobility Pulse - API + live map._

| Line | Function | What it does |
|---|---|---|
| 30 | `read_only_demo(request, call_next)` `MIDDLEWARE http` | In the hosted snapshot nothing can be changed: every write is refused with a clear message. |
| 37 | `api_mode()` `GET /api/mode` |  |
| 41 | `startup()` `ON_EVENT startup` |  |
| 51 | `shutdown()` `ON_EVENT shutdown` |  |
| 54 | `incident_rows(con, since_updated, ids)` |  |
| 93 | `index()` `GET /` |  |
| 99 | `classic()` `GET /classic` | The original single-file map, kept as a fallback. |
| 109 | `data_page()` `GET /data` |  |
| 117 | `api_reports(limit)` `GET /api/reports` | One row per report: what happened, where, and which platform it came from. |
| 135 | `api_rejected(limit)` `GET /api/rejected` | Posts that were collected and read but never became an incident, with the reason. |
| 166 | `api_sources()` `GET /api/sources` | Per-source collection: how much came in, how much became incidents, and when the last NEW item arrived. |
| 205 | `api_youtube(limit)` `GET /api/youtube` | Everything collected from YouTube (news-video headlines and comments), what became of each, and the videos tracked. |
| 240 | `news_channels_page()` `GET /news-channels` |  |
| 244 | `api_news_channels(limit)` `GET /api/news-channels` | Headlines collected through the YouTube API from the TV news channels, per channel, and what became of each. |
| 276 | `review_page()` `GET /review` |  |
| 279 | `class ReviewAction` |  |
| 289 | `api_review_queue(hours)` `GET /api/review/queue` | Incidents a person should look at, most important first, each with the reason it is here. |
| 307 | `api_review_action(inc_id, a)` `POST /api/review/{inc_id}/action` |  |
| 319 | `_check_key(key)` |  |
| 324 | `class DraftReq` |  |
| 330 | `class MsgAction` |  |
| 337 | `api_draft(r)` `POST /api/interactions/draft` | Draft messages to the incident's individual reporters. Nothing is sent; a person must approve each one. |
| 349 | `api_interactions(status, limit)` `GET /api/interactions` |  |
| 353 | `_msg(fn, inter_id, body)` |  |
| 364 | `api_approve(inter_id, a)` `POST /api/interactions/{inter_id}/approve` |  |
| 368 | `api_msg_reject(inter_id, a)` `POST /api/interactions/{inter_id}/reject` |  |
| 372 | `api_opt_out(author_ref)` `POST /api/interactions/opt-out` | Simulates the reporter replying STOP. |
| 377 | `api_review_log(incident_id, limit)` `GET /api/review/log` |  |
| 381 | `analytics_page()` `GET /analytics` |  |
| 384 | `_with_db(fn)` |  |
| 392 | `api_localities(days, feed)` `GET /api/analytics/localities` |  |
| 396 | `api_trend_series(days, feed)` `GET /api/analytics/trends` |  |
| 404 | `api_heatmap(days, category, feed)` `GET /api/map/heatmap` |  |
| 408 | `api_map_points(hours, feed)` `GET /api/map/points` | Incident points for the 3D density map: where, how severe (peak), how many reports, over the last `hours`. |
| 421 | `api_clusters(hours, radius, feed)` `GET /api/map/clusters` |  |
| 425 | `api_trends()` `GET /api/trends` | Emerging bursts, recurring problems and recent status changes (resolution tracking). |
| 443 | `api_evidence()` `GET /api/evidence` | Raw posts vs independent evidence: the numbers behind 'N posts are not N confirmations'. |
| 467 | `class CommitmentIn` |  |
| 476 | `api_commitments()` `GET /api/commitments` |  |
| 480 | `api_commitment_add(b)` `POST /api/commitments` |  |
| 493 | `api_rain(inc_id)` `GET /api/incidents/{inc_id}/rain` | Modelled rainfall at an incident's location in the 6 hours before its first report, with the hours covered and a link to the reading. |
| 507 | `class PinReq` |  |
| 512 | `api_pin(inc_id, b)` `POST /api/incidents/{inc_id}/pin` | Pin an incident so it stays on the map with a permanent label (for the jury and reviewers). |
| 525 | `_pin_card(inc)` | Everything a reviewer needs to read one pinned incident without clicking: sources, rain, road, assessment. |
| 588 | `api_pins()` `GET /api/pins` |  |
| 604 | `api_assessment(inc_id)` `GET /api/incidents/{inc_id}/assessment` | Category-specific severity assessment from reports plus live outside data. Beside, not instead of, the stored severity. |
| 618 | `api_location(inc_id)` `GET /api/incidents/{inc_id}/location` | Ward, zone and (when the coordinates are exact) nearest road, from the GCC road GIS layer. |
| 633 | `incidents()` `GET /incidents` |  |
| 643 | `events()` `GET /events` |  |
| 662 | `class Report` |  |
| 667 | `report(r)` `POST /report` | Manual / citizen report - goes through exactly the same pipeline. |

### `review.py`  (148 lines)

_Authority review: a human confirms, rejects, resolves, merges or corrects an incident, or keeps it pending._

| Line | Function | What it does |
|---|---|---|
| 14 | `class ReviewError` |  |
| 18 | `_log(con, inc_id, actor, action, old, new, reason, details)` |  |
| 23 | `act(con, inc_id, action, actor, reason, category, place, merge_into)` | Apply one reviewer action. Returns the incident's review fields. Raises ReviewError on invalid requests. |
| 89 | `_merge(con, src, dst_id)` | Fold incident `src` into `dst_id`: its reports move over and the survivor is re-scored and re-verified. |
| 118 | `why(d)` | Why this incident is in the queue (d is an incident row as built by app.incident_rows). |
| 134 | `queue_ids(con, hours)` | Incidents a person should look at: reported by people, recent, and not yet decided. |
| 142 | `history(con, inc_id, limit)` |  |

### `interact.py`  (181 lines)

_Citizen follow-up messages: draft -> authority review -> SIMULATED send.   (Phase F, slice 1)_

| Line | Function | What it does |
|---|---|---|
| 20 | `class InteractionError` |  |
| 51 | `_lang(l)` |  |
| 55 | `missing_for_followup(inc)` | The single most useful missing detail (one question at a time), or None. |
| 64 | `eligibility(con, platform, author_ref)` |  |
| 74 | `draft_for_incident(con, inc_id, kind, actor)` | One draft per distinct individual reporter of the incident. Returns the drafts (new or already waiting). |
| 121 | `get(con, inter_id)` |  |
| 130 | `approve(con, inter_id, actor, text)` | A person approves (optionally after editing) and the message is 'sent' - simulated. Re-checks eligibility. |
| 153 | `reject(con, inter_id, actor, reason)` |  |
| 166 | `opt_out(con, author_ref)` | The reporter replied STOP: never draft for them again and cancel anything still waiting. |
| 175 | `listing(con, status, limit)` |  |

### `assess.py`  (150 lines)

_Evidence-based severity assessment, one engine per dashboard category group._

| Line | Function | What it does |
|---|---|---|
| 37 | `tomtom_flow(lat, lon)` | Current vs normal speed and road class at a point (TomTom Flow Segment, same key as the incident feed). None if unavailable. |
| 60 | `level_of(score)` |  |
| 63 | `_f(name, score, note, source)` |  |
| 66 | `factors_for(group, inc, ctx)` | ctx: minutes (active), flow (dict\|None), rain (dict\|None), delay_s (TomTom reported delay\|None), independent (int), reports (int). |
| 117 | `assess(inc, ctx)` | -> the assessment dict. Pure: all outside data arrives through ctx. |
| 135 | `context_for(con, inc)` | Gathers the outside data an engine needs for one incident row. |

### `commitments.py`  (122 lines)

_Official commitments register._

| Line | Function | What it does |
|---|---|---|
| 25 | `_deadline(text, posted)` | -> ISO date (end of the promised month, or posted + N) or None. |
| 40 | `_clean(raw)` |  |
| 48 | `_dept(text)` |  |
| 52 | `init(con)` |  |
| 59 | `extract(con, days)` | Scan recent news/official posts; add the ones that make a promise about a place we know. |
| 78 | `add(con, title, place, deadline, department, actor)` |  |
| 92 | `listing(con)` |  |

### `weather.py`  (40 lines)

_Rain check. Open-Meteo (no key): modelled hourly precipitation at a point for the 6 hours before a given moment (the time of the_

| Line | Function | What it does |
|---|---|---|
| 10 | `rain(lat, lon, at)` | at: ISO time or datetime; None = now. |
| 37 | `verdict(mm)` |  |

### `roads.py`  (56 lines)

_Ward, zone and nearest road for an incident, from the Greater Chennai Corporation public road GIS layer (no key)._

| Line | Function | What it does |
|---|---|---|
| 10 | `_seg_m(lat, lon, a, b)` | Distance in metres from a point to the segment a-b (each [lon, lat]); flat-earth is fine at this scale. |
| 19 | `nearest(features, lat, lon)` |  |
| 29 | `locate(lat, lon, reach)` |  |
| 49 | `for_incident(lat, lon, place)` | Adds `exact`: False when the point is a locality centre, in which case the caller must not present the road as the site. |

### `seed_demo.py`  (116 lines)

_SYNTHETIC demo history for the Analytics page, heatmap and hotspots.   NOT real data._

| Line | Function | What it does |
|---|---|---|
| 49 | `clear(con)` |  |
| 60 | `seed(con, days, seed_value)` |  |

### `recent.py`  (19 lines)

_Show the latest collected posts and what became of them.   Run:  python recent.py   (optionally: python recent.py 30)_

A script; it has no functions.

### `demo_ctx.py`  (53 lines)

_Hosted read-only demo support (Vercel). Normal runs on your own machine never use any of this._

| Line | Function | What it does |
|---|---|---|
| 19 | `rain_key(lat, lon)` |  |
| 23 | `flow_key(lat, lon)` |  |
| 27 | `road_key(lat, lon, reach)` |  |
| 31 | `get(kind, key)` | The value saved for this lookup when the snapshot was made, or None. |
| 43 | `freeze_clock()` | Make datetime.now() inside the given modules return the snapshot moment, so 'active in the last 3 hours' means as of then. |

### `make_vercel_demo.py`  (106 lines)

_Build a read-only demo package for Vercel from the current database._

| Line | Function | What it does |
|---|---|---|
| 31 | `snapshot(now)` | A clean copy of the database: no AI cache, no message drafts, no opt-outs; one table for the saved lookups. |
| 50 | `shown_points(dst, now)` | Where the dashboard will show an incident: active in the last 3 hours at the snapshot moment, plus pinned. |
| 57 | `save_lookups(dst, points)` | Run each live lookup once, now, and keep the answer. Failures are stored as null so the page says 'not available'. |
| 85 | `package(now)` |  |

**Front-end functions** are React components and helpers in `ui/src` (see section 17); the key ones are `toIncident`, `withRelated`, `toHotspots`, `noIndependent` and `uiCategory` in `adapter.ts`, and `reviewAction`, `sendTestReport`, `pinIncident`, `getJSON` in `LiveData.tsx`.

## 19. Tests and benchmarks

Run with the project's Python (`..\venv\Scripts\python.exe`):

| Test | Covers |
|---|---|
| `test_pipeline.py` | Offline checks without network or keys: language detection, normalising AI output, filters and misspellings, place matching, and other pipeline rules (a script of assertions) |
| `test_arctic.py` | Arctic Shift collector (offline) |
| `test_llm_order.py` | Model order and fallback |
| `test_assess.py` | Severity engines, unknown handling, weights sum to 100 |
| `test_commitments.py` | Deadline reading |
| `test_crosscheck.py` | Time windows, the time claim, outlets, links and quotes in verification |
| `test_daily.py` | Daily fetch, catch-up from yesterday, 24-hour lifetime |
| `test_clean_text.py` | Google News link markup is removed |
| `test_fusion_people.py` | People's reports near sensor jams, posts read late, Tamil place names |
| `test_second_look.py` | Asking the AI again about a dropped closure |
| `test_youtube.py` | Choosing videos, road shows, the place from the description |
| `test_southern_railway.py` | Southern Railway notices and when a block is active |
| `test_weather.py`, `test_roads.py` | Rain levels, road distance maths |
| `test_official.py` | CMRL and MTC page readers |
| `test_telegram.py` | Telegram page reader |
| `test_railways.py` | RailRadar readers (using the shapes from its docs) and the path from a railway record to a `train_disruption` incident |
| `benchmark/evaluate.py`, `benchmark/tanglish_eval.py` | Accuracy benchmarks |

**Benchmark honesty:** the datasets are **synthetic and team-labelled** (64 posts, plus a Tanglish set with a dev and a held-out split). Results (for example relevance F1 100% for the AI model vs 86.0% for rules, and Tanglish held-out recall 100%, junk 0%) show improvement over baselines on these sets. They are **not** city-wide accuracy. A benchmark on about 100 real, hand-labelled posts is future work.

## 20. What is real, simulated, proposed or missing

**Real:** TomTom incidents and flow, Reddit, YouTube, news and Mastodon collection; recorded rainfall as evidence; AI extraction; claim verification; fusion; the severity formula; rain and ward lookups; CMRL, MTC and Southern Railway notice reading (few notices fall in the window); Indian Railways data through RailRadar.

**Simulated:**
- **Agency confirmation.** Three "simulated agency advisories" exist; real agency feeds are not connected. Real CMRL and MTC notices are collected, but they rarely describe incidents.
- **Citizen messaging.** Drafts are real; sending is simulated; replies are not processed.
- **Analytics history** from `seed_demo.py` is synthetic (labelled).
- Demonstration incidents typed through `/report` are labelled as demonstration reports.

**Proposed, not validated:** the evidence-based severity weights and thresholds (section 8.2).

**Not built:** water-depth input, flood history, pothole size from photos, alternative routes, transit delay times, CUMTA bus routes, citizen reply processing, semantic (meaning-based) duplicate detection (only wording similarity), user accounts, full-scale indexing.

**Known limits:** YouTube community posts and video captions are not available through the official API, so they are not collected; Open-Meteo is a model, and even light rain supports a rain cause (never the waterlogging itself); Reddit RSS had an announced end date of 13 Nov 2026 (Arctic Shift is the backup); the Groq daily budget can run out; locality-centre positions are approximate; Tambaram is outside the GCC road map; some junk can slip in from site-wide Reddit search (for example an unrelated subreddit post once became an "ECR waterlogging" incident).

## 21. Operations: checking, troubleshooting, git

**Is it working?**
- Log lines to look for: `news: +N`, `tomtom: +N`, `official: +N`, `telegram web: +N`, `arctic shift: ...`.
- `GET /api/sources` shows each source as active, quiet, none yet or on demand.
- `/data` shows incident reports, rejected posts (with reasons) and YouTube items.
- `python recent.py` prints the latest posts and what became of them.

**Common problems**
| Symptom | Cause and fix |
|---|---|
| `database is locked` | Fixed with WAL mode and longer timeouts. Restart if it persists |
| Reddit 429 | The collector backs off automatically; Arctic Shift covers the gap |
| AI quota used up | Falls back to the 120b model, then Gemini (if keyed), then rules |
| A source shows "quiet" | No new items recently; check the log line for that collector |
| New code not showing | Restart the server and press Ctrl+F5 |
| Telegram `not a channel username` | Use the part after `t.me/`, with no spaces |

**Hosted snapshot:** Vercel cannot run the collectors or a writable database, so `python make_vercel_demo.py` builds a read-only package instead: a copy of the database, a frozen clock and saved rain, speed and road lookups. Every change is refused in that mode. See the top of `make_vercel_demo.py` for the deploy commands.

**Git:** current work is on `barath`. `main` is the default branch; `feature/new-ui` and `feature/arctic-shift` are earlier work.

**Secrets:** keys live in `.env` (not committed). Rotate Groq, Gemini, TomTom and YouTube keys after the hackathon.

## 22. Glossary

- **Tanglish:** Tamil written in English letters, mixed with English.
- **Gazetteer:** the list of known Chennai places with coordinates.
- **Incident:** a real-world problem fused from one or more reports.
- **Report:** one post attached to an incident.
- **Independent report:** a report that is `original` (not a copy of another).
- **Claim:** one thing a report asserts (issue, place, time, cause, impact).
- **Corroborated:** issue and place both supported by something other than the post itself.
- **Feed-only:** seen only by the TomTom feed; no person reported it.
- **Prefilter:** the keyword check that saves AI quota.
- **Peak severity:** the highest severity an incident reached.
- **Pinned:** kept permanently on the map with an always-visible label.
- **FRC:** TomTom functional road class (0 motorway, 6 local street).
- **GCC, GCTP, MTC, CMRL, CUMTA:** Greater Chennai Corporation, Greater Chennai Traffic Police, Metropolitan Transport Corporation, Chennai Metro Rail Limited, Chennai Unified Metropolitan Transport Authority.

## 23. Change history

Newest first. The short codes are git commits; `git show <code>` prints the exact change.

### 29 Dec 2026: Chennai One text style (`2933864`)
- The dashboard and the older pages (data tables, review queue, classic map, news channels, analytics) use Chennai One's text style: Inter for text and an extra-bold sans font for titles and big numbers.
- Before this, normal text was falling back to the system font, because Inter was named but not applied.
- Colours, wording, icons and the order of menus and buttons did not change. The layout was compared before and after on 14 pages, at computer and phone width.

### 29 Dec 2026: Cross-checking by time, links everywhere, chosen channels (`42692b8`)
**Verification**
- Outside evidence counts only if it is from around the time of the report. Every incident now has a "time" claim that is checked like the others.
- Rainfall is read for the 6 hours before the first report, not for the current moment, and the rain check is shown for all incidents.
- Headlines from 7 TV channels are a new evidence source (`YouTubeNews`).
- The news search covers chosen Chennai outlets and leaves out the outlet that reported the incident.
- A jam or rainfall can no longer confirm a different problem. Two incidents that had been "corroborated" only by unrelated TomTom records nearby (T Nagar waterlogging, Tambaram derailment) went back to "unverified".

**Collection**
- YouTube reports come from five channels only: Puthiya Thalaimurai TV, Polimer News, Thanthi TV, News7 Tamil and Sun News. Headlines, comments and replies are read. News18 Tamil Nadu and ABP Nadu are used only to verify. Keyword search over all of YouTube is off.

**Dashboard**
- First-reported and latest times on every incident; a time and an "Open source" link on sources, evidence and verification items.
- Fixed: one quote was repeated under several different sources, all labelled "Google News". A quote now appears only beside the item it came from, and each news item names its outlet.
- Fixed: a critical incident could be hidden under a less severe pin at the same spot.

### 29 Dec 2026: Fixes from the first full daily fetch
- **Dashboard went blank** (`a16f482`): a new incident has no verdict for a few seconds, and the page crashed on that. Also, real CMRL and Southern Railway notices are no longer labelled "simulated", and an earlier post that is read later now moves the incident's start time back.
- **Tamil place names** (`b42dd76`): none of the 34 Tamil names could match exactly, because of how Tamil vowel signs are treated. They now match, including with case endings. "Thillai Ganga Nagar" is no longer read as "Anna Nagar".
- **People's reports buried in sensor jams** (`b42dd76`): "Adyar flyover closed" was shown as a traffic jam. A person's report now prefers an incident about the same problem and can rename a sensor-only one.
- **Google News markup** (`9934869`): 349 of 380 waiting news posts carried a long hidden link. It made the text sent to the AI about three times larger and made unrelated headlines look like copies.

### 29 Dec 2026: Once-a-day fetching and better reading
- **Daily fetch** (`ca4fc78`): every source is read once a day at 9 AM Chennai time, with `FETCH_MODE=live` for demos. Incidents stay on the map for 24 hours instead of 3. A missed fetch runs at the next start, and the first one also catches up from yesterday.
- **Second look** (`db5a150`): the AI is asked again about a closure or cancellation it dropped in a batch. YouTube search titles must name an actual problem.
- **YouTube choice** (`1161a54`): Chennai transport videos come first, political road shows are skipped, and the place can be read from the description.
- **Suburban trains** (`58c138a`): Southern Railway line-block notices were added, along with news about suburban (EMU) trains and more stations in the place list.
- **Tamil closures** (`42efb5a`): Tamil posts about closed roads and flyovers were being dropped before the AI saw them.
- **Hosted demo** (`9f318d4`): a read-only snapshot mode and a script that builds a package for Vercel.
- This guide moved to the repository root (`a03f3f6`).

### 11 Dec 2026: Key safety (`c8f544e`)
- The YouTube key is sent in a header, and network errors are caught, so keys never reach the log.

### 5 to 6 Nov 2026: The original build
- **Prototype** (`7872764`): collectors, AI reading, fusing into incidents, claim-by-claim verification, live map.
- **AI order** (`21b5441`): Groq is the main model and Gemini is only a safety net.
- **More sources:** Arctic Shift for Reddit (`c5da076`), The Hindu and Dinamani plus more news searches (`3ff1eb9`), TV news channels through the YouTube API (`1a36aa4`), CMRL and MTC notices (`1cca3be`), Telegram channels (`b551ff5`), Indian Railways through RailRadar (`daa07d5`).
- **Dashboard:** the React dashboard (`ea4c497`), a 3D density map (`c469d24`, `3eff3f5`), problem icons on markers (`943cc53`), the real Chennai boundary (`91e4949`), shareable links, loading and error states, keyboard use and printing (`159948f`), the yellow colour theme (`3e0ae4d`), and at most 16 incidents shown (`b4d4861`).
- **Severity and context:** rain check (`942a4e4`), ward, zone and road (`9789508`), six category-specific severity engines (`358e2d7`).
- **Proof for reviewers:** pinned incidents (`eb47e72`), the case file and rainfall as evidence (`bc5a866`), and rainfall supporting a rain cause as a fixed rule (`12cdfa1`).
- **Commitments** (`2126e3c`): official promises compared with what people report nearby.
- **Misspellings** (`658c50e`): real reports with spelling mistakes are no longer dropped.
