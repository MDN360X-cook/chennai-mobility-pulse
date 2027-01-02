# Chennai Mobility Pulse: Complete Project Guide (A to Z)

Hackathon problem statement **PS5, Citizen Mobility Intelligence, Chennai**.
This file explains what the project is, how every part works, every function, every database table, every HTTP endpoint and every outside API it uses.
Facts here were read from the code on **30 Dec 2026** (branch `barath`). Where something is simulated, proposed or not built, it says so.
**Every change made so far is listed in [section 23](#23-change-history), newest first, down to the small ones. Section 23.13 lists every commit. [Section 24](#24-where-things-stand-now) says where things stand and what is still open.**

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
24. [Where things stand now](#24-where-things-stand-now)

---

## 0. At a glance: everything we use

### The product in one paragraph
Public posts about Chennai traffic and transport are collected from many sources, read by an AI model (English, Tamil and Tanglish), turned into incidents, **verified claim by claim against other sources**, scored for severity, and shown on a live 2D map, a 3D density map, an incident table and a "case file" view for each pinned incident. Every Chennai date keeps its own record, and announced closures are listed apart as upcoming.

### Technology
| Layer | What we use |
|---|---|
| Backend language | Python 3.11 or newer (developed on 3.13) |
| Web server | FastAPI on Uvicorn (one process runs the API, the collectors and the pipeline) |
| Scheduler | APScheduler 3.11 (collector jobs) and a background thread (pipeline worker) |
| Database | SQLite in WAL mode (`pulse.db`), no server needed |
| Text and web | requests, feedparser (RSS), BeautifulSoup 4 (HTML), trafilatura (article text), pypdf (Southern Railway notices), RapidFuzz (fuzzy place and duplicate matching), python-dotenv (`.env`), certifi |
| Dashboard | React 19, TypeScript 7, Vite 8, Tailwind CSS 4, lucide-react (icons), motion 12. Fonts: Inter for text, Plus Jakarta Sans for titles (Google Fonts) |
| 2D map | Leaflet 1.9 on OpenStreetMap tiles, with the Chennai Metropolitan Area boundary (`Official CMA boundary, 5,904 sq km`; the shape measures 5,938) |
| 3D map | MapLibre GL 6 on the OpenFreeMap "positron" style (falls back to plain OpenStreetMap tiles) |
| Live updates | Server-Sent Events (`/events`), one push every 2 seconds when something changed |
| Build and run | `ui_dist/` is committed, so Node 24 is only needed to change the dashboard |
| Testing | Plain-Python assertion scripts (`test_*.py`) and browser checks with playwright-core on Edge (kept outside the repo) |
| Hosting | Runs on your own computer. It can also run on a small server with Docker (`pulse/DEPLOY.md`), and a read-only snapshot can be packaged for Vercel (section 21) |

### AI models (the order matters)
1. **Groq `openai/gpt-oss-20b`** (main), then 2. **Groq `openai/gpt-oss-120b`** when the first is rate-limited, then 3. **Google Gemini `gemini-3.5-flash-lite`** if a key is set, then 4. **keyword rules** so the system never stops. Answers are cached by prompt hash.

### Everything that feeds data in
| Kind | Sources |
|---|---|
| Reports of problems | Reddit (RSS plus the Arctic Shift archive), YouTube (5 TV news channels: headlines, comments and replies), News (Google News, The Hindu, Dinamani), Mastodon, Bluesky, Telegram channels, CMRL, MTC and Southern Railway official notices, Indian Railways via RailRadar, and reports from the "Report a problem" form |
| Context looked up when needed | Open-Meteo (rain), TomTom (live traffic and speed, shown only and never stored), Greater Chennai Corporation road map (ward, zone, road), Nominatim (place names) |
| Verification evidence | Other platforms we already collected, a live news search of Chennai outlets, headlines of 7 TV channels on YouTube, and recorded rainfall for rain or water causes. Only items from around the time of the report count |

### Keys and settings (`.env`)
| Setting | Needed? | For |
|---|---|---|
| `GROQ_API_KEY` | Recommended | The AI model |
| `TOMTOM_KEY` | Optional | The Live traffic view. Nothing from it is stored |
| `YT_API_KEY` | Optional | YouTube |
| `GEMINI_API_KEY` | Optional | AI backup |
| `RAILRADAR_API_KEY` | Optional | Indian Railways data (free plan: 100 requests a month) |
| `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | Optional | Bluesky |
| `FETCH_MODE`, `DAY_START`, `FETCH_HOUR`, `PUBLISH_HOUR`, `PUBLISH_CONFIRMED_ONLY`, `ACTIVE_HOURS`, `YT_SEARCH`, `TG_CHANNELS`, `RAILWAY_STATIONS`, `RAILWAY_MIN_DELAY`, `RAILWAY_POLL_MIN`, `ARCTIC_SHIFT`, `REVIEW_KEY`, `SYNC_KEY`, `TOMTOM_DAILY_CAP`, `ALLOW_SIMULATED`, `PULSE_HOST`, `PULSE_PORT`, `PULSE_DB`, `ALLOWED_ORIGINS`, `NO_COLLECTORS` | Optional | Tuning (see section 3) |

### Features
- **Collection:** 12 collector jobs, run once a day at 6 AM or every few minutes in live mode, polite to the sites (robots.txt, rate limits and back-off).
- **Understanding:** Tamil and Tanglish reading, 142 known places with exact and fuzzy matching (Tamil names with case endings too), misspelling tolerance.
- **One event, one incident:** later news of the same crash and comments under a video join the incident they are about.
- **Verification:** claim-by-claim checks, evidence must be from around the time of the report, copies and reposts never count as extra evidence, every item has its time and a link where the source has one, five statuses.
- **Severity:** the original formula (drives map colours) plus a new evidence-based assessment with six category engines and a separate confidence score.
- **Categories:** 4 main categories (Road, Bus, Metro, Suburban train) with 34 subcategories, and Uncategorised for what fits nowhere, one shared filter with counts on every page.
- **Lines and routes:** a bus, metro or suburban problem can belong to a stop, a line, a route or the whole network. A problem without one place gets no pin.
- **Daily records:** a date bar on every page; each date runs from 6 AM to 6 AM, is published the next morning at 9 AM and changes later only with a trace.
- **Upcoming:** announced closures and cancellations, kept apart from incidents until a report of the day confirms them.
- **Sync now:** fetch at once, at most every 10 minutes and 6 times a day.
- **Report a problem:** a form in English and Tamil.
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
| Python code | about 9,000 lines in 52 files (including tests) |
| Dashboard code | 36 TypeScript files |
| Web routes | 52 (pages and API) |
| Database tables | 21 |
| Known places | 142 |
| Problem categories | 4 main, 34 subcategories |
| Verification statuses | 5 |
| Tests | 30 test scripts |

---

## 1. What the project is

**Chennai Mobility Pulse** collects public posts about Chennai traffic and transport problems, reads them with an AI model, **checks each claim against other sources**, scores how serious the problem is, and shows the result on a live map for authorities.

The short version for a jury: *a post is not a fact.* The system **reads** posts (extraction) and then **verifies** them (claim by claim, against other platforms, news and official notices), and it does not count a copied post as extra confirmation.

What it handles:
- **Languages:** English, Tamil and **Tanglish** (Tamil written in English letters, e.g. "Velachery la thanni nikkudhu").
- **Four main categories with 34 subcategories** (`taxonomy.py`): Road (jams, accidents, potholes, waterlogging, closures, road works, signals and more), MTC Bus, Metro and Suburban Train. The 11 older names are kept in `incidents.category` as the closest match, for internal rules only.
- **Two kinds of issue:** an `incident` happens now or on given dates; a `service_issue` is a continuing complaint such as too few buses. It is labelled "Service complaint" and is listed on the days it was reported (section B2b).
- **Five verification statuses:** `agency_confirmed`, `corroborated`, `unverified`, `conflicting`, `rejected`.

### All 34 subcategories
| Main category | ID | Name | Base severity | Goes to |
|---|---|---|---|---|
| Bus | `bus_delay` | Delay / not arriving | 15 | MTC |
| Bus | `bus_low_frequency` | Low frequency / not enough services | 15 | MTC |
| Bus | `bus_breakdown` | Breakdown | 20 | MTC |
| Bus | `bus_overcrowding` | Overcrowding | 15 | MTC |
| Bus | `bus_route_change` | Route change or cancelled | 15 | MTC |
| Bus | `bus_accident` | Bus accident | 40 | MTC |
| Bus | `bus_stop` | Bus stop / terminus problem | 10 | MTC |
| Bus | `bus_staff_fare` | Staff, fare or ticket problem | 10 | MTC |
| Metro | `metro_delay` | Delay | 30 | CMRL |
| Metro | `metro_low_frequency` | Low frequency / not enough services | 15 | CMRL |
| Metro | `metro_stopped` | Service stopped / technical fault | 30 | CMRL |
| Metro | `metro_overcrowding` | Overcrowding | 15 | CMRL |
| Metro | `metro_station` | Station, lift or escalator problem | 10 | CMRL |
| Metro | `metro_ticket` | Ticket / QR / card problem | 10 | CMRL |
| Metro | `metro_parking` | Parking or last-mile problem | 10 | CMRL |
| Suburban train | `suburban_delay` | Delay | 30 | Southern Railway |
| Suburban train | `suburban_low_frequency` | Low frequency / not enough services | 15 | Southern Railway |
| Suburban train | `suburban_cancelled` | Cancelled or diverted | 30 | Southern Railway |
| Suburban train | `suburban_line_block` | Line block / maintenance | 30 | Southern Railway |
| Suburban train | `suburban_signal_fault` | Signal or technical fault | 30 | Southern Railway |
| Suburban train | `suburban_overcrowding` | Overcrowding | 15 | Southern Railway |
| Suburban train | `suburban_derailment` | Derailment or accident | 40 | Southern Railway |
| Suburban train | `suburban_station` | Station problem | 10 | Southern Railway |
| Road | `congestion` | Congestion | 25 | GCTP |
| Road | `accident` | Accident | 40 | GCTP |
| Road | `pothole` | Pothole / road damage | 15 | GCC |
| Road | `waterlogging` | Waterlogging | 30 | GCC |
| Road | `road_closed` | Road or flyover closed | 40 | GCTP |
| Road | `road_blockade` | Road blocked by a protest | 40 | GCTP |
| Road | `road_work` | Road work / metro work diversion | 40 | GCTP |
| Road | `signal_not_working` | Signal not working | 25 | GCTP |
| Road | `obstruction` | Fallen tree or obstruction | 40 | GCTP |
| Road | `footpath` | Footpath / pedestrian problem | 10 | GCC |
| Road | `illegal_parking` | Illegal parking | 10 | GCTP |

Outside Greater Chennai Corporation, GCC and GCTP become "Local authority".

## 2. The big picture

```
  SOURCES (collectors.py: once a day at 6 AM, or every 1 to 180 min in live mode)
  Reddit RSS + Arctic Shift | YouTube (news channels, comments)
  News RSS (Google News, The Hindu, Dinamani) | Mastodon | Bluesky | Telegram channels
  Official notices (CMRL, MTC, Southern Railway) | RailRadar trains | typed reports
                         |
                         v
                  raw_posts table  (one row per post, processed=0)
                         |
                         v   pipeline.py  process_batch (10 posts at a time)
        train rows -> straight to fuse           other posts -> keyword prefilter
                                                      |
                                                      v
                                   AI extraction (Groq, Gemini backup, rules fallback)
                                   subcategory, place, dates, status, claims, flags
                                                      |
                                   place -> gazetteer (142 places) -> Nominatim fallback
                                   bus, metro, train -> also line, route or network (transit.py)
                                                      |
                                   a coming day? -> planned_events (planned.py), not an incident
                                                      |
                                                      v
                              fuse: join an open incident or create one
                                                      |
                                                      v
                       verify: claim-by-claim against other platforms, news outlets,
                       TV headlines and rainfall, all from around the same time
                                                      |
                                                      v
                       severity score, status (ongoing / resolved), priority rank
                                                      |
                                                      v
        app.py (FastAPI)  ->  /events (live stream, 2 s)  ->  React dashboard
                                                               map, 3D map, incidents, analytics,
                                                               review, commitments, pins
        Context lookups on demand: rain (Open-Meteo), ward/road (GCC GIS), live speed (TomTom, shown only)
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
`FETCH_MODE=daily` (default): the report of a date holds what was posted from 6 AM that day to 6 AM the next (`DAY_START`). Every source is read at 6 AM (`FETCH_HOUR`), the posts are read and checked until 9 AM, and at 9 AM (`PUBLISH_HOUR`) the report of yesterday is published. If the app was off at 6, it fetches when it next starts or wakes; each post still goes to the day it was posted, and missed days (up to 7) are read and closed one at a time, oldest first. The "how often" columns below apply only to `FETCH_MODE=live`, meant for a live demo.

Incidents stay on the live map for 24 hours after their last report (`ACTIVE_HOURS`). Closures stay until a report says they ended, a stated end date passes, or a week goes by without a word (then a person is asked). Reports up to 7 days old go to history and analytics only. `python collectors.py --fetch-now` fetches from yesterday until now and re-reads posts that were rejected.

### Environment variables (`.env`)
| Variable | Needed? | Purpose |
|---|---|---|
| `GROQ_API_KEY` | Recommended | The main AI model (extraction and claim checking) |
| `GROQ_MODEL` | No | Default `openai/gpt-oss-20b` |
| `GROQ_FALLBACK_MODEL` | No | Default `openai/gpt-oss-120b`, used when the first model is rate-limited. Set empty to turn off |
| `GEMINI_API_KEY` | No | Safety net used only when Groq has nothing left. Not benchmarked on Tanglish |
| `GEMINI_MODEL` | No | Default `gemini-3.5-flash-lite` |
| `TOMTOM_KEY` | No | The Live traffic layer and the live speed of a pinned incident. Shown only: its terms forbid storing it |
| `TOMTOM_DAILY_CAP` | No | TomTom requests a day (default 80; the free plan allows 2,500 a month) |
| `YT_API_KEY` | Optional | YouTube news channels and comments |
| `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | Optional | Bluesky search. Off if empty |
| `RAILRADAR_API_KEY` | Optional | Indian Railways data via RailRadar (third party). Free plan: 100 requests a month |
| `RAILWAY_STATIONS` | Optional | Station codes for late-train boards, e.g. `MAS,MS`. Each costs one request per poll. Empty by default |
| `RAILWAY_MIN_DELAY`, `RAILWAY_POLL_MIN` | Optional | Minutes late before a train counts (default 60); minutes between polls (default 480) |
| `TG_CHANNELS` | Optional | Comma-separated public Telegram channel usernames. Default `chennai`. Empty turns it off |
| `ARCTIC_SHIFT` | Optional | Set `0` to turn off the Reddit archive backup |
| `REVIEW_KEY` | Optional | A shared key required for review, pin, commitment and message actions |
| `FETCH_MODE` | No | `daily` (default) or `live` |
| `DAY_START` | No | Hour at which the report of a date begins, Chennai time (default 6) |
| `FETCH_HOUR` | No | Hour of the daily fetch (default 6; never before `DAY_START`) |
| `PUBLISH_HOUR` | No | Hour at which yesterday's report is published (default 9; never before `FETCH_HOUR`) |
| `PUBLISH_CONFIRMED_ONLY` | No | `1`: a published date shows only issues a reviewer has confirmed. Off until CUMTA decides who reviews and when |
| `ACTIVE_HOURS` | No | Hours an incident stays on the live map after its last report (default 24) |
| `YT_SEARCH` | No | Set `1` to also search all of YouTube by keyword. Off by default |
| `SYNC_KEY` | Optional | A secret word that "Sync now" must send |
| `ALLOW_SIMULATED` | No | `1` lets the report form send a labelled, made-up agency advisory (demo only) |
| `PULSE_HOST`, `PULSE_PORT` | No | Address used by `serve.py`, default `127.0.0.1` and `8000`. On any other host the server starts only when `REVIEW_KEY` and `SYNC_KEY` are both set |
| `PULSE_DB` | No | Path of the database, default `pulse/pulse.db`. Daily backups go to `backups/` beside it |
| `ALLOWED_ORIGINS` | No | Web addresses whose pages may use this server, default the local ones |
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
    roads.py             ward, local body, likely police station of an incident (from data/)
    places.py            stops, roads, Tamil names, bus routes and wards from the files in data/
    import_reclaim.py    monthly refresh of those files
    reading.py           what is added to a post before the AI reads it, and the checks on its answer (B9, NEW_READING=1)
    categories.py        categories and keywords in the database: staff changes, undo, test, apply, keyword searches
    taxonomy.py          the default 4 main categories and 34 subcategories, with labels, severity, authority and icons
    story.py             are two reports about the same crash? which video does a comment belong to?
    transit.py           bus routes, metro and suburban lines and stations; what two reports must share
    dates.py             dates in English and Tamil text, counted from the posting day
    days.py              one record per Chennai date
    planned.py           upcoming closures and cancellations
    livetraffic.py       TomTom, live view only, nothing stored
    retention.py         removes YouTube texts after 30 days
    kept.py              labels for complaints that are not on the main list, project updates, details of a post
    people.py            salted author hashes, forgetting them after 30 days, counting people, shares and publishers
    settings.py          host, port, database path, keys check, one-process lock, daily backup
    serve.py             starts the server from those settings
    purge_tomtom.py      removes old TomTom data from the database (dry run unless --delete)
    data\transit_lines.json  lines, stations and shapes from OpenStreetMap
    tools\trace_cma.py   traces the CMA boundary from the CMDA map into data\cma_boundary_traced.geojson
    cma.py               the metropolitan area: inside or outside, the TomTom parts, words that tie a text to it
    data\cma_boundary.geojson  the one boundary used everywhere, supplied by the project team (can be replaced, no code changes)
    data\cma_boundary_traced.geojson  the earlier line traced from the CMDA map, not in use
    data\gcc_boundary.geojson  the city corporation's area, only to say who is responsible
    Dockerfile, DEPLOY.md  running it on a server
    seed_demo.py         SYNTHETIC history for Analytics (not real data)
    recent.py            prints the latest collected posts and what became of them
    demo_ctx.py          support for the read-only hosted snapshot
    make_vercel_demo.py  builds that snapshot package
    gazetteer.csv        142 places of the metropolitan area: aliases, coordinates (OpenStreetMap), radius
    certs\               one public intermediate certificate (for mtcbus.tn.gov.in)
    index.html           the original single-file dashboard (served at /classic)
    data.html            Data tables page (/data)
    news_channels.html   TV news channel page (/news-channels)
    nlp_test.html        Language tester for staff (/nlp-test)
    nlp_upgrade.py       Abishek's language tools: language label, minutes ago, three category rules, place beside "near"
    review.html          Review queue page (/review)
    analytics.html       old analytics page (/analytics)
    ui\                  React source (Vite, TypeScript, Tailwind v4)
    ui_dist\             the built dashboard, committed so Node is not needed
    benchmark\           synthetic benchmark datasets and results
    test_*.py            tests
    pulse.db             the SQLite database (created on first run)
    claude.md, README.txt   older notes (parts are out of date; this file replaces them)
  tools\build_transit_lines.py   made data\transit_lines.json from OpenStreetMap (not needed to run)
  venv\                  Python environment (not committed)
```

## 5. Data sources (what comes in)

All collectors live in `collectors.py` and write rows into the `raw_posts` table with `save()`. The primary key is `(source, source_id)`, so the same post is never stored twice.

| Source (`source` value) | Function | What it reads | Key | How often | Filter before saving |
|---|---|---|---|---|---|
| **Reddit RSS** (`reddit`) | `poll_reddit`, `_poll_reddit` | One combined feed of r/chennai_greivance (own test group, every post taken), r/Chennai, r/chennaicity, r/tamilnadu, plus site-wide search for Chennai mobility posts | none | 1 min (one request; two on every 5th minute) | Posts from other subreddits must match the mobility keyword filter. Handles HTTP 429 with a back-off. Reddit's announced end date for RSS was 13 Nov 2026 |
| **Arctic Shift** (`reddit`) | `poll_arctic` | An archive of Reddit posts, used as a backup so nothing is lost if RSS is rate-limited | none | 5 min | Same mobility filter. Turn off with `ARCTIC_SHIFT=0` |
| **YouTube news headlines** (`news`, id `yt:...`) | `find_yt_news_videos` | Latest mobility videos and live streams from Puthiya Thalaimurai TV, Polimer News, Thanthi TV, News7 Tamil and Sun News (`NEWS_CHANNELS`), through each channel's uploads playlist (1 quota unit) | `YT_API_KEY` | 30 min | Title must look mobility-related. Stored as `title (Channel)`. Shown as YouTube in the UI. All recent headlines, plus those of News18 Tamil Nadu and ABP Nadu (`VERIFY_CHANNELS`), are kept in `yt_videos` and used only as evidence |
| **YouTube comments** (`youtube`) | `poll_yt_comments` | Comments and replies on tracked videos, saved with the video title as context | `YT_API_KEY` | 10 min | Mobility-related comments only. Community posts are not collected: the official API does not offer them |
| **YouTube search** (`news`, id `yt:...`) | `find_yt_videos` | Keyword search for other Chennai videos (100 quota units a call) | `YT_API_KEY` | 3 h | **Off** unless `YT_SEARCH=1`, so only the channels above are used |
| **News** (`news`) | `poll_rss` | Google News RSS searches (English and Tamil: traffic, roads and potholes, Metro and trains, waterlogging, DT Next by site), plus seven searches for bus, metro and suburban problems, and The Hindu (Chennai) and Dinamani (Chennai edition) feeds | none | 10 min | Direct feeds keep only mobility-looking headlines. Full article text is fetched for relevant headlines, respecting robots.txt |
| **Mastodon** (`mastodon`) | `poll_mastodon` | mastodon.social hashtag timelines: chennai, chennairains, chennaitraffic, chennaimetro | none | 10 min | Stored; the pipeline filters |
| **Bluesky** (`bluesky`) | `poll_bluesky` | Search for Chennai places | `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | 10 min | Off without a login |
| **Telegram** (`telegram`) | `poll_tg_web`, `parse_tg` | Public channel web preview `t.me/s/<channel>`; no login, no private chats | none | 5 min | Last 3 days and mobility keywords only. No active public Chennai traffic channel was found, so it yields little |
| **Official notices** (`official`) | `poll_official`, `parse_cmrl_press`, `parse_mtc` | CMRL press-release page and MTC news and notices pages | none | 30 min | Last 45 days and service-related words. MTC needs an extra certificate (`certs/`) |
| **Southern Railway notices** (`official`) | `poll_southern_railway`, `parse_sr_list`, `parse_sr_notice`, `sr_active` | Chennai Division press-release page and its PDFs: suburban EMU line blocks | none | 30 min | Train-service notices from the last 45 days. A block goes on the map only on its dates and during its hours; withdrawn notices are dropped |
| **Indian Railways** (`railway`) | `poll_railways`, `parse_rail_exceptions`, `parse_rail_board` | RailRadar API (third party, not affiliated with Indian Railways): cancelled, diverted and rescheduled trains touching Chennai, and optionally late or cancelled trains on station boards | `RAILRADAR_API_KEY` | 8 h by default (`RAILWAY_POLL_MIN`); free plan is 100 requests a month, non-commercial | Chennai stations only. One incident per train and date, without a pin, labelled "Railway record via RailRadar". Suburban trains are shown by default, long-distance ones on request. A record for a coming day goes to Upcoming. Off without a key |
| **Typed reports** (`citizen`, `demo`) | `POST /report`, `POST /api/problem` (app.py) | Text typed into the dashboard, and the "Report a problem" form | none | on demand | Always stored as a citizen's word: a `source` sent by the caller is ignored. It can never confirm another report. `demo` is a labelled simulated advisory and needs `ALLOW_SIMULATED=1`. 5 reports in 10 minutes for each sender |

Other collector helpers: `db()` (opens SQLite with WAL and a 60 s timeout), `get_cursor`/`set_cursor` (remember where each source stopped), `iso()`, `allowed(url)` (robots.txt check), `article_text(url)`, `reddit_image(entry)`, `_verify_for(url)` (certificate bundle for MTC), `_add_jobs`, `start_background`.

**Not collected:** TomTom (its terms forbid storing the results; it is a live view only), Instagram, Facebook, X (Twitter), WhatsApp. Reasons: no free public access, or terms that forbid it.

## 6. The pipeline, step by step

The worker (`pipeline.run_forever`) loops: take up to 10 unprocessed posts, process them, sleep 1 s (or 5 s when idle). Every 5 minutes it also refreshes statuses. Unverified incidents are looked at again as described in section 7.

### Step 1: Pick up posts (`process_batch`)
Selects `raw_posts` with `processed=0` (and not waiting for a retry), oldest first, 10 at a time.

Text from Google News is first cleaned of link markup (`clean_text`). Posts older than 7 days are dropped here, before the AI, to save its quota.

### Step 2: Route each post
- **Railway row** (structured train data): becomes one incident per train and date, marked **feed-only**. If its date is still to come, it goes to Upcoming.
- **Any other post:** passes the **keyword prefilter** (`MOBILITY_RE`, which includes Tamil and Tanglish words and common misspellings like "plot hole", "trafic", "acident"), or the **place-plus-cue tier** (`PLACE_CUE_RE` together with a strict gazetteer place match). Posts that fail are marked processed with the reason "No mobility keywords (prefilter)". This saves AI quota.

### Step 3: AI extraction (`extract_batch`, `llm_json`)
The posts that passed go to the AI model in one prompt (`EXTRACT_PROMPT`). For each post it returns: `is_mobility`, `relevance`, `sub_category`, `kind`, `scope`, `line`, `route_no`, `start_date`, `end_date`, `language`, `sentiment`, `location_mentions`, `location_confidence`, `location_ambiguous`, `minutes_ago`, `status` (ongoing / resolved / unknown), `direction`, `cause`, the five **claims** (issue, location, time, cause, service impact), `evidence_spans` (exact phrases), `evidence` flags (`road_blocked`, `vehicles_stuck`, `injury`, `official_source`) and a 12-word `summary`. The prompt contains a Tamil and Tanglish glossary and rules such as "an angry complaint about a concrete road problem is still a report".
`normalize()` repairs the output. If every AI model is unavailable, `rule_extract()` (regex rules) takes over so the system never stops, and posts the rules cannot judge are retried up to 3 times (45 s, 90 s, 135 s). When the free daily limit is used up, posts wait for it instead (24 hours at most). `set_when` settles the dates: dates written in the text win over the AI's reading.
**Second look** (`second_look`): in a batch of ten, the AI sometimes drops a plain closure or cancellation that it accepts when asked about it alone. When the keyword rules see one at a known place, the AI is asked once more about that post only. The AI still decides. It covers closures, train and Metro disruption, waterlogging, accidents and road damage.
**Mixed-up answers** (`misplaced`): in a batch the AI sometimes gives one post the answer of another. Every answer must quote phrases of its own post (`evidence_spans`). If the best quote matches the post by less than 85%, the answer is thrown away, and the posts with missing or wrong answers are asked again together, once. If that fails too, the keyword rules decide.
The second look and the repeat for mixed-up answers share one limit of 20 extra calls per fetch.

### Step 4: Rejection checks
A post is dropped, with a stored reason, if: it is not mobility or relevance is under 0.5; its place is too vague ("near the station"); or no Chennai place is found. A bus, metro or suburban post is also accepted when a line, a route or Chennai's whole network is clear.
**Where a post that is no incident goes** (`kept.py`): a complaint from the area is kept as *No location*, *Low information*, *Uncategorised* or *Set aside* (political text, old events). Project, tender and policy news goes to the hidden *Updates*. Only a post that is clearly something else is dropped; 8 days later its text is removed and the link, the reason and the dates stay. The AI says why a post is no report in `why_not`; without an answer only plain words decide.

**Notices about a coming day** (`planned.read`) go to `planned_events` instead of step 6 (see section 10).

### Step 5: Find the place
1. `Gazetteer.match()` against 142 places (`gazetteer.csv`), first by exact alias, then fuzzy (whole-word spans, `ratio >= 85`, so "velachary" matches but "Nanganallur" does not match "Sholinganallur", and "Thillai Ganga Nagar" is not read as "Anna Nagar"). Tamil names match with their case endings (போரூரில், தாம்பரத்தில்).
2. Fallback: `search_place()` (OpenStreetMap), at most 1 request a second, answers kept in `geo_cache`. A name counts only when the text or its feed is tied to the area (Chennai, Kancheepuram, a city feed and so on), because street names repeat across Tamil Nadu.
3. **Inside or outside:** a report with a position is accepted only inside `data/cma_boundary.geojson` or the Greater Chennai Corporation; otherwise it is rejected as "Outside the CMA". "Anna Nagar" and a few other names that other towns share need a second clue. Line, route and network problems have no position and are accepted when the line or route serves the area.
4. **Who is responsible:** outside the Greater Chennai Corporation, road problems say "Local authority" until the names are confirmed. A spot up to 150 m outside the simplified city line still counts as the city, so Marina beach goes to GCC.

### Step 6: Fuse into incidents (`fuse`)
A report joins an existing incident if all three hold:
- **Time:** it falls within **60 minutes** of the incident, or within 24 hours for long-lasting problems (closures, train and Metro disruption, road damage). Both ends count, because the daily fetch reads old posts late.
- **Kind:** the category is compatible (`COMPATIBLE` table, e.g. a bus delay can join a waterlogging incident).
- **Distance:** within the largest of **500 m**, the place's radius and the incident's radius.

Otherwise a new incident is created. A person's report goes first to an incident about the same problem, then to one that people reported, then to the nearest. When it is the first human report on a sensor-only incident, it can rename it, so "Adyar flyover closed" is not filed as a jam. Bus, metro and suburban problems never merge by distance: they must share the line, route, stop or network, the subcategory and the day. Incidents of two main categories are linked as cause and effect, never merged. Reports up to 7 days old go to history; older ones never become incidents. A "cleared" report with nothing active to clear is dropped.
**The same crash told again** (`story.py`): news of a crash keeps coming for a day or two. Beyond the first hour, an accident report joins an accident of the last 48 hours only when the story matches: points are given for the same vehicles, the same number of deaths (2 or more), the same number of injured, and similar wording. Different vehicles, or death counts more than 2 apart, rule it out. "In Kancheepuram" may mean the district, so district names may match a town up to 45 km away, and the incident then takes the more exact place.
**Videos** (`_same_video`): a comment follows the incident of its video, unless the comment itself names a place. Later stories and comments do not make an incident look more recent.

`classify_report` labels each report: `copy` (wording at least 85% similar by token-sort ratio, or the same image, so a repost and not new evidence), `update` (the same author again, or one more comment under a video the incident already holds, counted as one source) or `original` (a different author in their own words). Only `original` reports count as independent evidence. Similarity is by wording, not meaning.
New worse details (road blocked, injury) trigger an `escalation` note.

### Step 7: Verify, score, status
See sections 7, 8 and 9.

### Step 8: Publish
`incidents.updated_at` changes; `/events` (Server-Sent Events) sends changed incidents to the browser within about 2 seconds.

## 7. Verification (the main idea)

`verify(con, inc)` runs after new evidence arrives. Unverified incidents are also looked at again: every 5 minutes in live mode, or once, 10 minutes after the fetch, in daily mode. A person's decision (reject or merge) is never overridden by automation.

1. **Gather outside evidence** from plug-in sources (`SOURCES` list, each a subclass of `EvidenceSource`):
   - `LocalCorpus`: posts from other platforms near the incident, published in its time window. Typed reports are left out: they never confirm anything.
   - `NewsSearch`: a Google News search for this place and issue, limited to its dates and to Chennai outlets (The Hindu, DT Next, The News Minute, Citizen Matters, ABP, Thanthi, News18, Puthiya Thalaimurai, Sun News, Polimer, News7), plus one general search. The outlet that reported the incident is left out.
   - `YouTubeNews`: stored headlines of the 7 TV channels that name the place and the problem.
   - `WeatherRain`: the Open-Meteo rainfall at the place, for the 6 hours before the first report, only for a rain or water cause, and only when rain was recorded (a dry model never contradicts a person).
   Each item must fall in the incident's time window (`evidence_window`): 24 hours either side for closures and other long-lasting problems, 3 hours before to 12 after for accidents and waterlogging, 3 hours either side for the rest.
2. **Remove copies:** evidence that is a copy of the incident's own posts does not count.
3. **Split into claims** (`incident_claims`): issue, location, time (every incident has one), cause, service impact, with who asserted each.
4. **Check each claim** (`check_claims`): the AI model judges `supported`, `contradicted` or `unverified`, and must cite items and quote exact words. The quote is checked to really appear in a cited item (fuzzy match at least 85), or the claim falls back to `unverified`. The quote is shown only beside the item it was copied from. A jam or rainfall can never support a different problem or its place. **A post never supports its own claim.**
5. **Deterministic floors (they hold even when the AI model is unavailable):** if two or more different authors (typed reports count as one voice and cannot support each other) assert the same claim, it is supported (0.5 to 0.75). If the cause claim mentions rain or water and the weather model recorded rain, the cause is `supported` (0.7). The time is `supported` when another source that supports the issue is within 3 hours of the first report (12 for long-lasting problems).
6. **Roll up** (`overall_status`):
   - issue contradicted at confidence 0.7 or more by two different sources gives `rejected`; by one source it gives `conflicting`, and a person decides;
   - any contradicted claim gives `conflicting`;
   - issue and location both supported gives `corroborated`, or `agency_confirmed` if an official source supports both;
   - otherwise `unverified`.
7. Citizen or news support alone is capped at confidence 0.75.
8. Results are stored in `claim_checks` (one row per claim, with the quote, link and time of each item) and `evidence_log` (a history of how evidence grew).

Adding a new evidence source: subclass `EvidenceSource`, implement `search(con, inc)`, and add it to `SOURCES`.

## 8. Severity: two systems

### 8.1 The stored severity (drives the map colour and the ranking)
`severity.work_out()` gives a 0 to 100 score from **damage and frequency**, and the reason in words ("High: road closed, 9 days, 12 reports"). `rescore()` stores it. **How sure we are is not part of it**: that is the verification level, shown beside it.

```
score = BASE[subcategory]
damage:     + 15 if somebody was hurt or killed, + 15 more if a death is stated
            + 15 if the road is blocked, + 5 if vehicles are stuck, + 5 for a stretch of line or a whole network
            + 4 * log2(days it lasted), at most 15        (not for a crash: a week of news is not a week of crash)
frequency:  + 10 * log2(1 + different people or publishers), at most 35
            + 3 for each further day with a report, at most 10        (not for a crash)
clamp to 0..100  (this value is remembered as peak_severity)
minus 40 if resolved, minus 15 if potentially resolved
```
Base values are in `taxonomy.py`, for example: accident, bus accident, derailment, closure and road works 40; waterlogging, stopped metro, cancelled or late trains 30; congestion 25; bus delay, pothole, low frequency 15; footpath, ticket and station faults 10.
Bands: **Critical** 75 and above, **High** 55, **Medium** 30, **Low** below 30. A priority set by an official stands above the worked-out band.
Weakness: the points are a proposal, not calibrated against real incidents. How many people are affected is almost never stated in a post, so it only enters through the flags above.

### 8.2 The evidence-based assessment (`assess.py`, shown beside it)
Six engines, one per dashboard category group. Each is a list of weighted factors scored 0 to 100. **A factor with no data is "Unknown", is left out of the score, and lowers the confidence. It is never counted as zero.** Level 1 to 5 comes from the score: 0-19 Low, 20-39 Moderate, 40-59 High, 60-79 Severe, 80-100 Critical.

| Group | Factors (weight %) |
|---|---|
| Traffic congestion | Speed drop 35, TomTom reported delay 15, Duration 15, Road importance 15, Reports from different sources 10, Road blocked or vehicles stuck 10 |
| Waterlogging & drainage | Water depth 30 (unknown), Road accessibility 25, Rainfall 15, Duration 15, Road importance 10, Reports 5 |
| Road damage | Size and depth 30 (unknown), Accident linked 20, Road importance 20, Repeated complaints 20, Duration 10 |
| Road closures | Road blocked 35, Traffic impact (speed drop) 20, Duration 20, Road importance 15, Reports 5, Alternative routes 5 (unknown) |
| Accidents & hazards | Injuries or deaths 40, Road obstruction 25, Reports 15, Vehicles stuck 10, Duration 10 |
| Public transport | Overcrowding or service impact 35, Delay length 25 (unknown), Reports 20, Duration 20 |

- Inputs: Open-Meteo (rain), the incident's flags, its age, and its count of separate reports. Live TomTom speed is shown beside the assessment but never enters it, so the speed, delay and road-class factors are "Unknown".
- **Confidence** is separate: `0.6 * verification confidence + 0.4 * share of evidence available`.
- **Provisional** if under half the evidence is available. **Needs human review** if level 4 or 5 and not verified.
- Injuries are never assumed and are never inferred from tone.
- **The weights and thresholds are proposals and have not been calibrated against real incidents.** The map still uses 8.1.

## 9. Incident lifecycle, ranking and analytics

- **Freshness** (`freshness`): current, ageing, stale by time since the last report; incidents drop off the active list after **24 hours** (`ACTIVE_HOURS`). Pinned incidents never drop off.
- **Status** (`incident_status`, `refresh_status`, `refresh_statuses`): `ongoing`, `potentially_resolved` (one report says it cleared, or nothing said for 8 hours although the sources were read), `resolved` (two people or an agency say it cleared, or the stated end date passed), `needs_check` (a closure without a word for 7 days), `unknown`. Changes are logged in `status_log`.
- **Daily records** (`days.py`): `incident_days` keeps how each incident looked on every date it was active (New, Continuing day N, Resolved), and on the date it was reported when that was later ("Reported 29/12, happened 27/12"). A date runs from 6 AM to 6 AM, is published at 9 AM and is final when all its posts were read; a late report is then marked "Added later" and a reviewer's correction is logged in `day_log`. A date whose sources were not read shows "Not recorded", never 0. A crash is listed only on the day it happened, and a comment under a video adds no day.
- **Trend** (`trend`): report rate in the last 30 minutes against the 30 before: rising, steady, fading, quiet.
- **Emerging** (`emerging`): a place with 3 or more reports in 30 minutes and at least twice its usual rate.
- **Recurrence** (`recurrence`): the same issue at the same place on different days in 30 days.
- **Recirculated** (`recirculated`): same wording as an incident that already expired nearby (possible old news going round again).
- **Impact** (`impact_of`): low, moderate or high, from flags (road blocked, injury, vehicles stuck, service affected).
- **Priority rank** (`rank_score`): `0.35 * severity + 0.25 * freshness + 0.25 * verification confidence + 0.15 * impact`, plus 0.10 if a reviewer confirmed it; multiplied by 0.3 if resolved and 0.7 if potentially resolved. When an official set the priority, the rank is that level's severity.
- **Analytics:** `locality_stats` (hotspot = 3 or more incidents, or seen on 2 or more different days), `clusters` (nearby open incidents grouped; a cluster is an area, not one event), `heat_points`, `trends_over_time`.
- **Feed-only** incidents (known only from a railway record): suburban trains are shown and counted; long-distance trains only on request.
- Honest note: analytics counts reports and incidents, not traffic. A rise in posts is not a measured rise in congestion.

## 10. Human review, citizen messages, commitments, pins

### Review (`review.py`)
`act()` applies one reviewer action, always with a typed reviewer name, and logs it in `review_actions`:
`confirm`, `reject` (reason required), `resolve`, `keep_pending`, `correct` (new category and/or place), `merge` (moves the reports into another incident and re-verifies it). `join_duplicates` does the same by itself at every start, for untouched incidents that are clearly the same crash or comments on the same video; it is logged with the name "System". A rejected or merged incident can no longer be changed by automation. `queue_ids` and `why` build the review queue with the reason each incident is there. `REVIEW_KEY` protects the actions; it is optional on your own computer and required on any other host. Real user accounts are future work.

### Citizen follow-up messages (`interact.py`): drafted and reviewed by a person, **sending is simulated**
`draft_for_incident` writes one draft per individual reporter, in the reporter's language (English, Tamil, Tanglish). Two kinds: a "cleared" notice and a one-question follow-up (direction or status). A person approves, edits or rejects each. `eligibility` blocks reporters who opted out and non-individuals (feeds, publishers, agencies). Nothing is really sent, and replies are not processed. Reddit prohibits unsolicited automated messages.

### Upcoming closures and cancellations (`planned.py`)
A notice such as "Adyar flyover to be closed on 29 December" is a plan, not an incident. It is stored in `planned_events` and shown in the **Upcoming** section of Overview and Briefing, sorted by date, with source links. It is in no incident count.
- **Dates** are read from English and Tamil text ("tomorrow", "Sunday", "டிச. 29"), counted from the posting day. If a date leaves doubt ("next week", or "Sunday" written on a Sunday), or only a month is named ("15 days in January"), it is not guessed: the notice waits on the review page, where a person sets the date.
- **Merging:** notices about the same place, line or route and overlapping dates are one event. A postponed or called-off plan updates the event; `planned_history` keeps every earlier state. Two notices with different dates and no word of a change stay two events, with a note.
- **On the day** it reads "Planned for today, not yet confirmed". Only a report or notice of that day makes a normal incident, and the two are linked. Without one it leaves the list after its last day (7 days after the start when no end was given).
- Typed notices wait for a person and cannot call a plan off.

### Official commitments (`commitments.py`)
Finds public promises with a deadline in news and official posts ("expected by January 2027", "within 10 days") that name a known Chennai place, or takes hand-added ones. Each is compared with incidents reported nearby (within 1.5 km or twice the place radius):
- upcoming ("Due in N days"), no deadline stated,
- **deadline passed, N reports since** (the problem is still being reported),
- deadline passed, nothing reported since (**not confirmed complete**).
It never marks a commitment complete; only an official source could, and none is connected.

### Pins (`/api/pins`, `ReviewPins.tsx`)
A pinned incident (`incidents.pinned=1`) stays on the map permanently (past the 24-hour window), with a numbered badge and a compact always-visible card: title, severity, verification status, source chips (repeats grouped, with links and a play icon for YouTube), one line for rain and ward/road, and a **Case file** button. Toggle with **Pin on map** in an incident panel.

**Case file** (`CaseFile.tsx`, fed by `/api/pins`): the verdict banner, **what was checked** claim by claim (tick, question mark or cross, the reason, and which source confirmed it), **reported by** (every report with its link), **checked against** (the outside evidence), **right now at this spot** (rain, TomTom speed against normal, ward/road/GPS, severity assessment) and a timeline. The pin with the most real, different-kind evidence gets a **Best evidence** star (`strength` = 10 per confirmed claim + 4 per kind of source + 5 if ongoing, minus 15 if it includes demonstration posts).

## 11. Context lookups: rain, road, TomTom flow

| Module | Endpoint | What it does |
|---|---|---|
| `weather.py` | `GET /api/incidents/{id}/rain` | Open-Meteo hourly precipitation for the 6 hours before the first report, with a link to the reading; cached 15 min per ~1 km. Level: rain (6 h total 1 mm or more), light (0.1 mm or more), none. A **model estimate, not a rain gauge**; context only |
| `roads.py`, `places.py` | `GET /api/incidents/{id}/location` | Ward, local body and likely police station from `data/areas.json`, only when the spot itself is known. An "Area only" or "On this road" incident gets the reason instead. The nearest road is named for an exact point only. The position is sent to no server. |
| `livetraffic.py` | `GET /api/live/traffic`, `GET /api/incidents/{id}/live` | TomTom incidents and speed, passed straight to the browser with TomTom's own caching header and attribution. Kept in memory only, capped at 80 requests a day (`TOMTOM_DAILY_CAP`), never stored, verified against or scored |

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

SQLite (`pulse.db`, or the path in `PULSE_DB`), WAL mode, 30 to 60 s timeouts. Tables (created in `pipeline.db()`; `commitments` in `commitments.init`):

| Table | Purpose and key columns |
|---|---|
| `raw_posts` | Every collected post. `source, source_id` (primary key), `text, author_hash, posted_at, url, fetched_at, processed, lat, lon, image_url, reject_reason, llm_tries, next_try, is_test`. Authors are stored only as a hash |
| `incidents` | One row per incident. `category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_sources, n_independent, severity, severity_band, peak_severity, authority, verification, verify_reason, verify_confidence, verified_at, evidence (JSON), flags (JSON), summary, status, status_note, resolved_at, direction, cause, language, completeness, verified_n, escalation, escalated_at, recirculated, review_status, reviewed_by, reviewed_at, review_note, merged_into, pinned, updated_at`. Added later: `main_category, sub_category, category_note, kind, scope, line_id, route_no, from_stop, to_stop, train_no, start_date, end_date, stays, long_distance` |
| `incident_reports` | Reports attached to an incident. `incident_id, source, source_id, text, url, author_hash, posted_at, image_url, analysis (JSON), relation (original/copy/update), similarity, is_test`. A post belongs to one incident |
| `claim_checks` | One row per claim per incident: `claim, claimed, status, confidence, supporting, contradicting, note, checked_at` |
| `evidence_log` | History of evidence: `n_reports, n_independent, verification, confidence` over time |
| `status_log` | Status changes: old, new, note |
| `review_actions` | Audit log of reviewer actions: actor, action, old and new state, reason, details |
| `interactions` | Citizen message drafts and their review state |
| `opt_outs` | Reporters who opted out |
| `commitments` | Promises: `title, place, lat, lon, radius_m, department, deadline, announced_at, source, url, origin (news/manual), added_by` |
| `llm_cache` | Cached AI answers by prompt hash |
| `geo_cache` | Cached Nominatim lookups |
| `yt_videos` | Headlines of the 7 TV channels, kept 7 days, used as evidence: `video_id, channel, title, intro, published_at` |
| `related` | Cause and effect links between incidents: `cause_id, effect_id` |
| `incident_days` | One row per incident per Chennai date: `date, first_report, last_report, n_reports, state, day_no, severity, verification, status, added_at` and more |
| `day_records` | One row per date: `state (open/final), totals, sources, published_at, closed_at, rebuilt` |
| `day_log` | What changed in a date after it was closed |
| `planned_events` | Announced closures: place, line or route, `start_date, end_date, status (planned/review/cancelled/happened/dismissed), note, incident_id` |
| `planned_sources` | The posts behind each planned event (links only; the text stays in `raw_posts`) |
| `kept_posts` | Label and reason of each complaint outside the main list |
| `updates` | Project, tender and policy news |
| `post_meta` | What the platform says about a post: photo or video link, place tag, shares, replies, tagged agencies |
| `planned_history` | One row per change of a planned event, with its dates and status after the change |
| `cursors` | Where each collector stopped (created by the collectors) |

New columns and tables are only ever added, and the setup is safe to run twice. Once a day the database is copied to `backups/daily_<date>.db`; the newest 7 are kept, and copies with other names are never deleted.

Known scale limits: few indexes, and `incident_rows` makes several queries per incident. Fine at demo size; add indexes before a large dataset.

## 14. HTTP API reference

All served by `app.py` on port 8000. `feed=1` includes incidents known only from a railway record. Most read endpoints take `date=YYYY-MM-DD` for an earlier day's record. Every endpoint that changes data asks for `REVIEW_KEY` (or `SYNC_KEY`) when it is set, except the two report forms, which have a limit for each sender.

**Pages**
| Route | Returns |
|---|---|
| `GET /` | The React dashboard |
| `GET /classic` | The original single-file dashboard |
| `GET /data` | Data tables (incident reports, rejected posts, YouTube) |
| `GET /news-channels` | TV news channel page |
| `GET /nlp-test`, `POST /api/nlp-test` | Language tester for staff: what the word rules see in one sentence. Review key when set; no AI, nothing stored |
| `GET /review` | Review queue page |
| `GET /analytics` | Old analytics page |

**Live data**
| Route | Purpose |
|---|---|
| `GET /incidents` | Every active incident (and pinned) with reports, claims, evidence log, freshness, impact, trend, recurrence, rank |
| `GET /events` | Server-Sent Events: changed incidents pushed every 2 s |
| `POST /report` `{text, simulated}` | Queue a typed report; it goes through the full pipeline as a citizen's word |
| `POST /api/problem` | The "Report a problem" form: subcategory, route or line, stop, minutes, note |
| `GET /api/planned` | Upcoming closures and cancellations |
| `POST /api/planned/{id}/action` `{actor, action, start, end, reason, key}` | `set_dates`, `cancel` or `dismiss` a notice |
| `GET /api/days`, `GET /api/days/{date}` | The daily records |
| `GET /api/export?date=&subs=` | One date's record as CSV |
| `GET /api/sync`, `POST /api/sync` `{key}` | State of the fetch, and "Sync now" |
| `GET /api/live/traffic`, `/api/live/attribution`, `/api/incidents/{id}/live` | TomTom, live only |
| `GET /api/taxonomy`, `GET /api/transit` | Categories; lines, stations and shapes |
| `GET /healthz` | 200 while the database and the worker run, else 503 |

**Evidence and sources**
| Route | Purpose |
|---|---|
| `GET /api/reports?limit=1000` | One row per report with its platform and incident |
| `GET /api/rejected?limit=500` | Posts that were dropped, with the reason |
| `GET /api/more?date=` | Complaints kept outside the main list, with label, reason and details of the post, and the counts |
| `GET /api/updates` | Hidden list of project, tender and policy news, with the incidents each one matches |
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
| `GET /api/map/clusters?hours=6&radius=1500&feed=0&subs=` | Grouped nearby incidents |
| `GET /api/analytics/localities?days=30&feed=0` | Per-locality statistics and hotspots |
| `GET /api/analytics/trends?days=14&feed=0` | Incidents and reports per day, category change |
| `GET /api/trends` | Emerging bursts, recurring problems, recent status changes |

**Per incident**
| Route | Purpose |
|---|---|
| `GET /api/incidents/{id}/assessment` | Evidence-based severity assessment |
| `GET /api/incidents/{id}/action` | Work steps with dates, changes, proof, and the lists to choose from |
| `POST /api/incidents/{id}/change`, `/proof`, `/step` | An official's change (name and reason required), site-visit proof, next work step |
| `POST /api/incidents/{id}/take-out`, `/not-support`, `POST /api/taken-out/{id}/undo` | "Not this incident", "Doesn't support this", and Undo (name required) |
| `GET /api/incidents/{id}/nearby`, `/days` | Where a report could belong instead; the dates an incident is listed on |
| `GET /api/proof/{file}` | A stored site-visit photo |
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
| `POST /api/interactions/opt-out` `{author_ref, key}` | Simulate a STOP reply |

**Commitments**
| Route | Purpose |
|---|---|
| `GET /api/boundary` | The metropolitan area as polygons, with its label and credit |
| `GET /api/commitments` | Register with state and nearby incidents |
| `POST /api/commitments` `{title, place, deadline, department, actor, key}` | Add one |

Interactive docs: http://localhost:8000/docs

## 15. Every outside API and service

| Service | Used in | Key | Purpose | Limits and notes |
|---|---|---|---|---|
| TomTom Traffic Incident Details | `livetraffic` | `TOMTOM_KEY` | Live traffic layer, shown only | Free plan 2,500 requests a month; capped at 80 a day; never stored |
| TomTom Flow Segment Data | `livetraffic` | `TOMTOM_KEY` | Current speed at a pinned incident, shown only | Same daily cap |
| YouTube Data API v3 | `collectors` | `YT_API_KEY` | News videos, comments | 10,000 units a day. Texts and comment authors are deleted after 30 days, as its policy asks; the link stays |
| Groq chat completions | `pipeline._groq` | `GROQ_API_KEY` | Main AI model | Free tier 200,000 tokens a day |
| Google Gemini | `pipeline._gemini` | `GEMINI_API_KEY` | Backup AI model | Optional |
| Open-Meteo | `weather.rain` | none | Rain | Modelled data |
| reclaim.city bus speeds | `busspeed` | none | How fast MTC buses move between stops | CC BY 4.0, stored with credit. Volunteer service, no guarantee; 120 requests a minute allowed, one every 15 minutes used |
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

**Daily mode (default):** `fetch_all` runs every job below once, one after another, at 6 AM Chennai time (`FETCH_HOUR`). If the computer was off, it runs at the next start. One source failing never stops the rest.

**Live mode (`FETCH_MODE=live`):** APScheduler runs each job on its own timer:

| Job | Every |
|---|---|
| `poll_reddit` | 1 min |
| `poll_tg_web` | 5 min |
| `poll_arctic` | 5 min (starts 2 min after launch) |
| `poll_rss` | 10 min |
| `poll_bluesky` | 10 min |
| `poll_mastodon` | 10 min |
| `poll_yt_comments` | 10 min (starts 1 min after launch) |
| `poll_official` | 30 min |
| `poll_southern_railway` | 30 min |
| `poll_railways` | 8 h (`RAILWAY_POLL_MIN`; does nothing without `RAILRADAR_API_KEY`) |
| `find_yt_news_videos` | 30 min |
| `find_yt_videos` | 180 min (does nothing unless `YT_SEARCH=1`) |

A missed 6 AM fetch is caught up within 15 minutes of the next start or wake-up, however late the laptop wakes. The time of the fetch is saved as soon as the sources have been read, before any clean-up. "Sync now" runs the same jobs at most every 10 minutes and 6 times a day, and never closes a date. The daily backup runs in its own small thread.

**Bus speeds** (`busspeed.job`) have their own timetable in both modes: every 15 minutes from 6 AM to 11 PM.

The pipeline worker is separate (a thread, always looping). The reverify and status sweeps run inside it.

## 17. Front end (React dashboard)

Stack: React 19, Vite, TypeScript, Tailwind v4, Leaflet (2D map), MapLibre GL (3D map, loaded lazily). Source in `ui/`, built into `ui_dist/` (`cd ui && npm install && npm run build`). Pages use hash routing (`#/overview`, `#/incident/512`).

**Data flow:** `api/LiveData.tsx` is a provider that fetches `/incidents`, subscribes to `/events`, and also loads clusters, localities, sources, trends and insights. `api/adapter.ts` converts backend rows into UI types (`toIncident`) and holds labels and styles.

| Page | What it shows |
|---|---|
| Overview | A small map, headline counts, a "Needs attention" list, **Upcoming** and the "Report a problem" button |
| Live Map | 2D Leaflet map with category icons coloured by severity, the metropolitan boundary, a City button, filters, a side panel, and the **Review pins** panel |
| 3D Density Map | MapLibre hex columns by incident density and peak severity, with category and time filters |
| Incidents | Table with search, filters, CSV export and the incident drawer |
| Analytics | Charts: incidents vs reports per day, hotspots, verification mix |
| Briefing | **Upcoming**, sudden increases (emerging bursts), recurring problems, recent status changes |
| Commitments | The commitments register and the add form |
| Sources & Evidence | Per-source health and evidence |

**3D Density Map details:** hexagons are binned from the incident points, with a richer colour ramp (cream to deep crimson), ground outlines, a sky haze and lighting. Animation: the camera flies in from a wide view, columns rise outwards from the hottest area, the 6 hottest areas pulse with a red ring and a numbered radar ping, the camera turns slowly until you touch the map (**Rotate** toggles it), and **Replay** plays the chosen time window from the oldest incident to now over 9 seconds. If the computer is set to reduce motion, the automatic animations switch off (a click on Rotate still works).

Other parts: `IncidentDetailDrawer` (tabs Overview, Verification, Automated reading, Evidence, Related, Timeline; Pin, Copy link, review buttons; contains `SeverityAssessment` (a compact summary with the factors behind a toggle), `RainCheck`, `WardInfo`, `PinButton`), `ReviewPins`, `CaseFile`, `ChennaiLeafletMap`, `Sidebar`, `Header`, `DataLabelBadge`, `Toast`, `Skeleton`, `api/boundary.ts` (reads the boundary from `/api/boundary`).

**Text style:** it follows the Chennai One website. Inter is used for all text. Titles and big numbers use Plus Jakarta Sans ExtraBold, a free match for Chennai One's paid Area Normal ExtraBold. Letter spacing is tuned so the layout stayed the same (`ui/src/index.css`).

**Times and links:** each incident shows when it was first reported and its latest report. Sources, evidence and verification items show their time and an "Open source" link. Typed reports have no link, and train records link to RailRadar's home page. When two incidents share a spot, the more severe pin is on top.

Behaviours: loading placeholders, an error banner if the server is unreachable, keyboard shortcut `/` for search, and Esc to close the panel. The category filter and the date are kept in the page address (`?cat=…&date=…`), so a link shows the same view.

**Date bar** (`DateBar.tsx`): its own slim row under the header, with previous, next, Today and a calendar. Without a date in the address the pages show the last published day; before 9 AM they also say "Next update at 9:00 AM". A past date is a recording; only today, marked "Partial", updates live. **Sync now** is `SyncButton.tsx`.

## 18. Function reference (every function)

Generated from the code (`ast`), so it is complete. Line numbers are from 30 Dec 2026. Tests are left out.

### `app.py`  (1036 lines)

_Chennai Mobility Pulse - API + live map._

| Line | Function | What it does |
|---|---|---|
| 31 | `read_only_demo(request, call_next)` | In the hosted snapshot nothing can be changed: every write is refused with a clear message. |
| 44 | `api_mode()` `GET /api/mode` |  |
| 48 | `startup()` |  |
| 62 | `shutdown()` |  |
| 66 | `healthz()` `GET /healthz` | For a server's health check: 200 while the database answers and the analysis worker runs, else 503. |
| 83 | `_date(text)` | '2026-12-29' -> itself, '' -> None. A date that is not a date, or has not come yet, is refused. |
| 95 | `incident_rows(con, since_updated, ids, on)` | The incidents of one date's record (`on`), or of today's. `ids` asks for exactly those instead. |
| 157 | `index()` `GET /` |  |
| 163 | `classic()` `GET /classic` | The original single-file map, kept as a fallback. |
| 173 | `data_page()` `GET /data` |  |
| 181 | `api_reports(limit)` `GET /api/reports` | One row per report: what happened, where, and which platform it came from. |
| 199 | `api_rejected(limit)` `GET /api/rejected` | Posts that were collected and read but never became an incident, with the reason. |
| 230 | `api_sources()` `GET /api/sources` | Per-source collection: how much came in, how much became incidents, and when the last NEW item arrived. |
| 269 | `api_youtube(limit)` `GET /api/youtube` | Everything collected from YouTube (news-video headlines and comments), what became of each, and the videos tracked. |
| 304 | `news_channels_page()` `GET /news-channels` |  |
| 308 | `api_news_channels(limit)` `GET /api/news-channels` | Headlines collected through the YouTube API from the TV news channels, per channel, and what became of each. |
| 340 | `review_page()` `GET /review` |  |
| 343 | `class ReviewAction` |  |
| 353 | `api_review_queue(hours)` `GET /api/review/queue` | Incidents a person should look at, most important first, each with the reason it is here. |
| 371 | `api_review_action(inc_id, a)` `POST /api/review/{inc_id}/action` |  |
| 386 | `class PlannedAction` |  |
| 395 | `api_planned(date)` `GET /api/planned` | Announced closures and cancellations, soonest first. They are plans, never counted as incidents. |
| 401 | `api_planned_action(event_id, a)` `POST /api/planned/{event_id}/action` |  |
| 408 | `_check_key(key)` |  |
| 413 | `class DraftReq` |  |
| 419 | `class MsgAction` |  |
| 426 | `api_draft(r)` `POST /api/interactions/draft` | Draft messages to the incident's individual reporters. Nothing is sent; a person must approve each one. |
| 438 | `api_interactions(status, limit)` `GET /api/interactions` |  |
| 442 | `_msg(fn, inter_id, body)` |  |
| 453 | `api_approve(inter_id, a)` `POST /api/interactions/{inter_id}/approve` |  |
| 457 | `api_msg_reject(inter_id, a)` `POST /api/interactions/{inter_id}/reject` |  |
| 460 | `class OptOut` |  |
| 465 | `api_opt_out(b)` `POST /api/interactions/opt-out` | Simulates the reporter replying STOP. |
| 472 | `api_review_log(incident_id, limit)` `GET /api/review/log` |  |
| 476 | `analytics_page()` `GET /analytics` |  |
| 479 | `_with_db(fn)` |  |
| 491 | `sources_read(con)` | How each source's latest fetch went: [{name, state, at}]. Empty when no fetch has recorded it yet, which is not the same as failed. |
| 501 | `api_transit()` `GET /api/transit` | The metro and suburban lines with their stations and shapes (OpenStreetMap), for the map highlight and the report form. |
| 507 | `api_boundary()` `GET /api/boundary` | The Chennai Metropolitan Area, from data/cma_boundary.geojson: the same shape that decides which reports are accepted. |
| 512 | `api_taxonomy()` `GET /api/taxonomy` | The 4 main categories and 34 subcategories with labels, severity, authority and icons. |
| 516 | `_subs(text)` | 'waterlogging,metro_delay' -> the list to keep, or None for no filter. |
| 521 | `api_localities(days, feed, subs, date)` `GET /api/analytics/localities` |  |
| 526 | `api_trend_series(days, feed, subs, date)` `GET /api/analytics/trends` |  |
| 535 | `api_heatmap(days, category, feed, date)` `GET /api/map/heatmap` |  |
| 540 | `api_map_points(hours, feed, date)` `GET /api/map/points` | Incident points for the 3D density map: where, how severe (peak), how many reports, over the last `hours` (up to the end of `date`). |
| 554 | `api_clusters(hours, radius, feed, subs, date)` `GET /api/map/clusters` |  |
| 559 | `api_trends(date)` `GET /api/trends` | Emerging bursts (now only), recurring problems of the 30 days up to `date`, and status changes (resolution tracking). |
| 581 | `api_evidence()` `GET /api/evidence` | Raw posts vs independent evidence: the numbers behind 'N posts are not N confirmations'. |
| 605 | `class CommitmentIn` |  |
| 614 | `api_commitments(date)` `GET /api/commitments` |  |
| 619 | `api_commitment_add(b)` `POST /api/commitments` |  |
| 632 | `api_rain(inc_id)` `GET /api/incidents/{inc_id}/rain` | Modelled rainfall at an incident's location in the 6 hours before its first report, with the hours covered and a link to the reading. |
| 646 | `class PinReq` |  |
| 651 | `api_pin(inc_id, b)` `POST /api/incidents/{inc_id}/pin` | Pin an incident so it stays on the map with a permanent label (for the jury and reviewers). |
| 664 | `_pin_card(inc)` | Everything a reviewer needs to read one pinned incident without clicking: sources, rain, road, assessment. |
| 724 | `api_pins()` `GET /api/pins` |  |
| 740 | `api_assessment(inc_id)` `GET /api/incidents/{inc_id}/assessment` | Category-specific severity assessment from reports plus live outside data. Beside, not instead of, the stored severity. |
| 753 | `_live(fn)` |  |
| 761 | `api_live_traffic(part)` `GET /api/live/traffic` | TomTom's incidents right now, passed straight through. No copy is kept. The area is too large for one request, so the page asks |
| 771 | `api_live_attribution()` `GET /api/live/attribution` |  |
| 775 | `api_live_spot(inc_id)` `GET /api/incidents/{inc_id}/live` | TomTom's speed at an incident's position right now, for "Right now at this spot". Shown, never stored or used in a verdict. |
| 787 | `api_location(inc_id)` `GET /api/incidents/{inc_id}/location` | Ward, local body, likely police station and nearest road, from our own files. |
| 803 | `api_days()` `GET /api/days` | Every Chennai date from the first record to today, each with its state, totals and sources. |
| 808 | `api_day(date)` `GET /api/days/{date}` | One date's record: totals, what was read, what changed after it was closed, and its incidents. |
| 816 | `api_export(date, subs)` `GET /api/export` | One date's record as a CSV file. |
| 833 | `class SyncReq` |  |
| 836 | `sync_state(con)` |  |
| 860 | `api_sync_state()` `GET /api/sync` |  |
| 864 | `api_sync(b)` `POST /api/sync` | Fetch new data from the sources now. It adds to today's record and never closes a day. |
| 881 | `incidents(date)` `GET /incidents` |  |
| 895 | `events()` `GET /events` |  |
| 914 | `class Report` |  |
| 918 | `class Problem` | The "Report a problem" form: the person picks the category, so no AI reads it. |
| 930 | `_sender(request)` | A code for the sender that cannot be turned back into an address: the key exists only in memory and changes at every start. |
| 934 | `_allow_report(who, now)` |  |
| 948 | `report(r, request)` `POST /report` | A typed report. It goes through the same pipeline as every other post, always as a citizen's word. |
| 969 | `_problem_place(con, b, main)` | -> where the form says the problem is, in the shape transit.locate() gives. Raises a 400 with plain words when it says too little. |
| 1002 | `report_problem(b, request)` `POST /api/problem` | Store a problem filed through the form, with the category the person chose. It is a typed report: same limits, never official, |

### `assess.py`  (119 lines)

_Evidence-based severity assessment, one engine per dashboard category group._

| Line | Function | What it does |
|---|---|---|
| 31 | `level_of(score)` |  |
| 34 | `_f(name, score, note, source)` |  |
| 37 | `factors_for(group, inc, ctx)` | ctx: minutes (active), flow (dict\|None), rain (dict\|None), delay_s (TomTom reported delay\|None), independent (int), reports (int). |
| 92 | `assess(inc, ctx)` | -> the assessment dict. Pure: all outside data arrives through ctx. |
| 111 | `context_for(con, inc)` | Gathers the outside data an engine needs for one incident row. Live TomTom values are left out on purpose: they may be shown, never used. |

### `cma.py`  (80 lines)

_The Chennai Metropolitan Area: the one boundary used by the maps, the place search and the collectors._

| Line | Function | What it does |
|---|---|---|
| 13 | `load(path)` | -> (list of polygons, each a list of rings of [lon, lat], and the properties of the first feature that has a shape) |
| 32 | `_in_ring(lat, lon, ring)` |  |
| 39 | `inside(lat, lon)` | Is this spot in the Chennai Metropolitan Area? |
| 49 | `_edge_m(lat, lon, ring)` | Metres from a spot to the nearest side of a ring. |
| 58 | `in_city(lat, lon)` | Is this spot under the Greater Chennai Corporation? Only used to say who is responsible. |
| 62 | `boxes(limit_sq_km)` | The box around the area, cut from north to south into parts no larger than the limit. (TomTom answers for at most 10,000 sq km.) |
| 75 | `about(text, local)` | Does something in the text, or the feed it came from, tie it to this area? |

### `collectors.py`  (1100 lines)

_Chennai Mobility Pulse - automatic ingestion layer (FREE, FULLY AUTOMATIC)._

| Line | Function | What it does |
|---|---|---|
| 39 | `db()` |  |
| 56 | `get_cursor(con, src)` |  |
| 60 | `set_cursor(con, src, val)` |  |
| 63 | `save(con, source, sid, text, author, posted_at, url, lat, lon, image)` |  |
| 78 | `_counted(self)` |  |
| 90 | `run_job(fn)` | Run one collector. -> 'ok', 'partly' (some requests failed), 'failed' or 'skipped' (nothing to ask, for example no key). |
| 102 | `note_result(con, job, state)` | Remember how each source's last poll went, so the dashboard can say which sources were really read. |
| 117 | `live_job(fn)` | Live mode: a poll that got an answer moves the 'last fetched' time shown in the dashboard. |
| 133 | `look_back(con, job, now)` | How many days back to read a source: since it last answered, at least 2 days (sites list some items late) and at most 7. |
| 141 | `iso(dt)` |  |
| 145 | `allowed(url)` | Respect robots.txt for every site we scrape. |
| 163 | `parse_tg(html)` | -> [(message id, text, ISO time or None)] from a t.me/s/<channel> page. |
| 172 | `poll_tg_web()` |  |
| 229 | `town_feeds(last, now)` | The first run reads only 2 days back: a week of these would use up the free AI quota of a day. |
| 234 | `wanted_town(title)` | Is a headline of the town searches worth the AI's time? |
| 239 | `transit_feeds(last, now, searches)` | The search addresses. `last` is the ISO time of the last good read of them, or None. A few hours of overlap, because Google lists |
| 253 | `article_text(url)` | Full article body (embedded X/IG/FB posts inside articles come through as text). |
| 264 | `poll_rss()` |  |
| 324 | `reddit_image(entry)` | Post image from the RSS entry: media thumbnail, else the first i.redd.it / preview.redd.it link. |
| 335 | `_poll_reddit(feeds)` |  |
| 375 | `poll_reddit()` | Runs every minute. Normally exactly one request; two on every 5th minute. |
| 393 | `poll_arctic()` |  |
| 449 | `_clean_title(t)` |  |
| 453 | `parse_cmrl_press(html, base)` | Press-release list: each row links to a PDF whose name carries the date (Press-Release-02.11.2026-English.pdf). |
| 464 | `parse_mtc(html, base)` | MTC news and notices: blocks of <h3>title</h3><li>text <h6>Date: dd/mm/yyyy</h6></li>. |
| 492 | `_verify_for(url)` |  |
| 503 | `poll_official()` |  |
| 533 | `parse_sr_list(html, base)` | -> [(title, "", date, PDF link)] for train-service notices. The date and title are in the PDF's file name. |
| 549 | `_sr_dates(s, year)` | '26th, 28th & 30th November, 1st December 2026' -> ISO dates. A month without a year takes the next year named, else `year`. |
| 566 | `parse_sr_notice(text, year)` | -> {ref, place, start, end, dates, trains, revoked: {ref: [dates]}} or None when the notice gives no place, hours and dates. |
| 582 | `_pdf_text(data)` |  |
| 587 | `sr_active(notices, now)` | Notices for a block later today or running now: -> [(id, text, posted_at, link)]. The text states the hours. |
| 605 | `poll_southern_railway()` |  |
| 653 | `parse_rail_exceptions(data)` | -> [(source id, text)] for cancelled / diverted / rescheduled trains that start or end in Chennai. |
| 669 | `parse_rail_board(data, min_delay)` | -> [(source id, text)] for trains on a station board that are cancelled or at least `min_delay` minutes late. |
| 687 | `poll_railways()` |  |
| 724 | `poll_bluesky()` |  |
| 758 | `poll_mastodon()` |  |
| 779 | `_yt_get(path)` | One YouTube Data API call. The key goes in a header, never in the URL: requests copies the full URL into its error |
| 798 | `_yt_local(text)` | Does the text name Chennai or one of its known places? |
| 803 | `_yt_rank(title, desc)` | 0 = a transport problem in Chennai, 1 = other Chennai video, None = not wanted. The place may be in the description only. |
| 822 | `_yt_intro(desc)` | The first lines of a description, up to the first link or hashtag: after that it is channel boilerplate. |
| 826 | `_yt_videos(con)` |  |
| 829 | `_yt_uploads(name, cid, since, pages)` | The channel's uploads since `since` (newest first), a page of 50 at a time. |
| 848 | `find_yt_news_videos()` | Latest mobility-related videos (incl. live streams) from the news channels. The title itself is a news report. |
| 885 | `find_yt_videos()` | Keyword search for other Chennai videos. Costs 100 units a call, so it runs rarely. Only with YT_SEARCH=1. |
| 902 | `poll_yt_comments()` | Comments that look mobility-related are saved with the video title as context, so 'stuck here 2 hours' under a |
| 936 | `requeue(con, since)` | Give posts since `since` that never became an incident another reading (used by a catch-up, after rules have improved). |
| 944 | `yesterday()` | Start of yesterday, Chennai time, as a UTC ISO string. |
| 949 | `_read_sources()` | Every source once, one after another. One source failing never stops the rest. -> {job: state} |
| 959 | `_clean_up()` | Remove YouTube texts older than 30 days. If it fails, the fetch still counts and the clean-up is tried again tomorrow. |
| 970 | `fetch_all(catch_up)` | The daily fetch. When it has been read, the pipeline closes the records of all earlier days (days.close_due). |
| 1002 | `_start_run(kind)` |  |
| 1013 | `sync_wait(con, now)` | -> (when the next sync may start or None for now, how many are left today). |
| 1025 | `start_sync()` | Start one sync in the background. -> 'started', 'running' (a sync or the daily fetch is at work) or 'wait'. |
| 1043 | `_sync()` | Adds to today's record. It never closes a day and does not count as the daily fetch, so neither last_fetch nor close_before is set. |
| 1054 | `fetch_if_due()` | Every 15 minutes: a fetch that was missed (laptop off or asleep), or that got no answer, is done now. |
| 1060 | `fetch_due(last, now)` | Has today's fetch been missed (laptop off or asleep at the fetch hour)? |
| 1068 | `_add_daily(s)` |  |
| 1076 | `_add_jobs(s)` |  |
| 1086 | `start_background()` | Used by app.py so one command runs collectors + pipeline + map. |

### `commitments.py`  (125 lines)

_Official commitments register._

| Line | Function | What it does |
|---|---|---|
| 25 | `_deadline(text, posted)` | -> ISO date (end of the promised month, or posted + N) or None. |
| 40 | `_clean(raw)` |  |
| 48 | `_dept(text)` |  |
| 52 | `init(con)` |  |
| 59 | `extract(con, days)` | Scan recent news/official posts; add the ones that make a promise about a place we know. |
| 78 | `add(con, title, place, deadline, department, actor)` |  |
| 92 | `listing(con, on)` | The register, as of today or of an earlier Chennai date: only what was announced by then, with its state on that day. |

### `dates.py`  (151 lines)

_Reads a stated end date ("until 3 January", "Dec 29 to Jan 3", "ஜன. 3 வரை") from a report. Dates are Chennai calendar dates._

| Line | Function | What it does |
|---|---|---|
| 20 | `month_no(s)` |  |
| 25 | `day_near(month, day, year, posted)` | The date meant by "3 January" in a post: without a year, the one nearest to (and not long before) the posting day. |
| 37 | `stated_end(text, posted_at)` | The last day the report says the problem will last, or None when it gives no end date. |
| 59 | `stated_range(text, posted_at, weekdays)` | -> (first day, last day) a notice says it applies to: "today", "from today until January 3", "on Sunday", "December 30, 31". Either |
| 106 | `plan_range(text, posted_at)` |  |
| 113 | `_plan_range(text, posted_at)` | -> (first day, last day, why not clear) of a notice about the future. The first day is None when the text leaves room for doubt: it is |
| 142 | `after_move(text)` | The part of "closure on 29 December postponed to 5 January" that holds the new date. |
| 150 | `today()` |  |

### `days.py`  (288 lines)

_Daily records, like CCTV recordings: every Chennai calendar date keeps its own list of incidents._

| Line | Function | What it does |
|---|---|---|
| 23 | `init(con)` |  |
| 36 | `ist_date(iso)` |  |
| 39 | `_dates(a, b)` |  |
| 44 | `_counts(con, inc_id)` | People's and railway reports only: an incident made of test reports or old TomTom records is in no daily record. |
| 49 | `active_dates(inc, reports, today)` | -> [date, ...] up to today: the days with a report, every day a notice covers, a closure until it reopens, and a complaint for a week |
| 78 | `rows_for(con, inc, today)` | What incident_days should hold for one incident. |
| 98 | `_log(con, d, inc_id, what, note)` |  |
| 101 | `_put(con, inc_id, d, row, added_at)` |  |
| 106 | `_reviewed_after(con, inc_id, closed_at)` |  |
| 110 | `update_incident(con, inc_id, today)` | Bring one incident's rows up to date. Open dates simply follow the incident. In a final date only two things can happen, and both leave |
| 154 | `retotal(con, d)` |  |
| 162 | `update(con, everything)` | After new posts were read, and every few minutes: rows for whatever changed since the last time, and for what is still going on. |
| 178 | `rebuild(con)` | Once, for the dates before daily records existed: made from the saved reports and marked so. Which sources were read on those dates was |
| 201 | `note_source(con, d, job, state, rebuilt)` | Remember that a source was read, or failed, for a date. Once read, a later failure the same day only makes it 'partly'. |
| 213 | `note_fetch(con, results, since)` | A fetch reads backwards from now to the last good one, so it also fills the gaps of the days in between. |
| 227 | `close_due(con)` | Close every open date before today, oldest first. Called only when a morning fetch is done and everything it brought was read. |
| 249 | `_public(r, names, today)` |  |
| 266 | `_missing(d, today)` |  |
| 270 | `listing(con, names)` | Every date from the first record to today; a date without a record is in the list and says so. |
| 279 | `one(con, d, names)` |  |
| 286 | `ON(d)` | SQL that keeps the incidents of one date's record. `d` has been checked to be a date. |

### `demo_ctx.py`  (49 lines)

_Hosted read-only demo support (Vercel). Normal runs on your own machine never use any of this._

| Line | Function | What it does |
|---|---|---|
| 19 | `rain_key(lat, lon)` |  |
| 23 | `road_key(lat, lon, reach)` |  |
| 27 | `get(kind, key)` | The value saved for this lookup when the snapshot was made, or None. |
| 39 | `freeze_clock()` | Make datetime.now() inside the given modules return the snapshot moment, so 'active in the last 3 hours' means as of then. |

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

### `livetraffic.py`  (62 lines)

_TomTom, live view only. TomTom's terms (11.4 and 11.6.1, December 2026) forbid storing its results or filling a database with them, so_

| Line | Function | What it does |
|---|---|---|
| 20 | `class Unavailable` | The message is shown to the user; it never holds an address or a key. |
| 22 | &nbsp;&nbsp;`Unavailable.__init__(self, status, message)` |  |
| 26 | `_take()` |  |
| 36 | `_ask(url)` | -> (the body exactly as TomTom sent it, the Cache-Control value to send on) |
| 53 | `traffic(part)` |  |
| 57 | `spot(lat, lon)` |  |
| 61 | `caption()` |  |

### `make_vercel_demo.py`  (124 lines)

_Build a read-only demo package for Vercel from the current database._

| Line | Function | What it does |
|---|---|---|
| 32 | `drop_tomtom(dst)` | TomTom's terms forbid publishing its data. It is removed from the copy only; your own database is not changed. |
| 48 | `snapshot(now)` | A clean copy of the database: no AI cache, no message drafts, no opt-outs; one table for the saved lookups. |
| 68 | `shown_points(dst, now)` | Where the dashboard will show an incident: active in the last 3 hours at the snapshot moment, plus pinned. |
| 75 | `save_lookups(dst, points)` | Run each live lookup once, now, and keep the answer. Failures are stored as null so the page says 'not available'. |
| 102 | `package(now)` |  |

### `pipeline.py`  (1962 lines)

_Chennai Mobility Pulse - intelligence pipeline._

| Line | Function | What it does |
|---|---|---|
| 72 | `today()` | The Chennai calendar date. |
| 76 | `_clock(con)` | Dates used by OPEN_SQL, read from this module's clock so a frozen snapshot and the tests see the same day everywhere. |
| 81 | `db()` |  |
| 161 | `now_iso()` |  |
| 164 | `parse_time(s)` |  |
| 177 | `ist(t)` | '29 Dec, 07:23 am', Chennai time, for text a person reads. |
| 182 | `apart(a, b)` | '2 h 20 min after' / 'before': how far item time a is from report time b. |
| 190 | `haversine_m(lat1, lon1, lat2, lon2)` |  |
| 199 | `alias_rx(alias)` | Whole-word search for a place name. \b cannot be used for Tamil: it does not count vowel signs as letters, so a Tamil name |
| 207 | `class Gazetteer` |  |
| 208 | &nbsp;&nbsp;`Gazetteer.__init__(self, path)` |  |
| 218 | &nbsp;&nbsp;`Gazetteer.match(self, mention, fuzzy)` | Exact alias inside the mention first, then (unless fuzzy=False) fuzzy match. |
| 249 | &nbsp;&nbsp;`Gazetteer.find_in_text(self, text)` |  |
| 252 | &nbsp;&nbsp;`Gazetteer.nearest(self, lat, lon)` |  |
| 258 | `geocode(con, q, chennai)` | OpenStreetMap's place search for a name our list lacks -> (lat, lon) or None. The answer may lie outside the CMA: the caller decides. |
| 280 | `nominatim(con, q)` | A place inside the Chennai Metropolitan Area with this name, or None. |
| 284 | `search_place(con, names, text, local)` | Look the names up in OpenStreetMap -> ((lat, lon, name) or None, was one found outside the CMA). Street and locality names repeat |
| 299 | `_gemini(prompt)` |  |
| 312 | `_groq(prompt)` |  |
| 336 | `_ai_limited(e)` |  |
| 343 | `llm_json(con, prompt)` | Returns parsed JSON object, or None if every LLM is unavailable. Cached by prompt hash. |
| 467 | `detect_language(t)` |  |
| 472 | `normalize(ext, text)` | Fill/repair the analysis fields so downstream code can rely on them (LLM output or rules). |
| 496 | `rule_extract(text)` | No-LLM fallback so the system never stops. |
| 511 | `set_type(ext, text)` | Settle the subcategory: the AI's ID if it is on the list, else the keyword rules; then the fixed rules. The main category and the |
| 525 | `clean_text(t)` | Remove HTML from a feed item. Google News adds a long link that only repeats the headline: it tripled the AI tokens per post |
| 534 | `is_local(p)` |  |
| 537 | `posted_note(p)` | When a post was written, in Chennai time, so the AI can work out "today" and "Sunday". |
| 545 | `set_when(ext, post)` | kind, start_date and end_date. Dates written in the text win over the AI's reading; the AI's are used for looser wording. |
| 581 | `misplaced(e, text)` | Is this AI answer about another post of the batch? It must quote phrases of the post it answers; when none of them is in the post, the |
| 587 | `_ask(con, posts)` | -> {index: answer} for the posts the AI answered, without the answers that belong to another post. |
| 598 | `extract_batch(con, posts)` |  |
| 622 | `_norm(t)` |  |
| 625 | `similarity(a, b)` |  |
| 629 | `classify_report(con, inc_id, post)` | How a new report relates to what the incident already holds: |
| 650 | `log_evidence(con, inc_id)` | Append a point to the incident's corroboration history whenever evidence or verdict changes. |
| 662 | `evidence_window(inc)` | The times an outside item must carry to say anything about this incident: a closure is written about for a day before and |
| 669 | `in_window(inc, item)` |  |
| 677 | `author_ref(name)` |  |
| 680 | `own_authors(con, inc)` |  |
| 683 | `class EvidenceSource` | Subclass this to add a new place to look for confirmation (future: X API, Instagram, CCTV...). |
| 686 | &nbsp;&nbsp;`EvidenceSource.search(self, con, inc)` |  |
| 689 | `about_same_service(inc, text)` | For a problem without one place (a line, a route, the network): is this text about the same service, and the same line or route? |
| 699 | `has_place(inc)` |  |
| 702 | `where(inc)` | The place as the AI judge and a reader should see it: "Whole network" alone does not say whose. |
| 706 | `class LocalCorpus` | Everything the collectors already gathered from OTHER platforms, published around the time of the incident. |
| 709 | &nbsp;&nbsp;`LocalCorpus.search(self, con, inc)` |  |
| 732 | `class NewsSearch` | Google News search for this place + issue around the time of the incident (free RSS, no key): once over all news, then over the |
| 745 | &nbsp;&nbsp;`NewsSearch.search(self, con, inc)` |  |
| 779 | `class YouTubeNews` | Headlines of the Tamil news channels, stored by the daily fetch (no request here). A channel never confirms its own report. |
| 782 | &nbsp;&nbsp;`YouTubeNews.search(self, con, inc)` |  |
| 801 | `class WeatherRain` | Rainfall at the incident's location (Open-Meteo, a weather MODEL, not a rain gauge). It can only support a rain or water cause: |
| 806 | &nbsp;&nbsp;`WeatherRain.search(self, con, inc)` |  |
| 852 | `incident_claims(con, inc)` | What the incident's reports assert, claim by claim, and who asserted it (copies add nothing). |
| 874 | `_claim(status, conf, note, sup, con_)` |  |
| 877 | `outlet(x)` | Who published a collected news item: its text ends with '(Sun News)' for a video or ' - DT Next' for an article. |
| 885 | `check_claims(con, inc, claims, reports, evidence)` | -> {claim: {status, confidence, note, supporting: [labels], contradicting: [labels], sources: [names]}} |
| 979 | `overall_status(claims)` | Deterministic roll-up: -> (status, confidence). Statuses: agency_confirmed, corroborated, unverified, |
| 995 | `verify(con, inc)` |  |
| 1054 | `mark_feed_only(con, inc_id)` | Feed-only incident: a railway record shows it, nobody independent has reported it yet. |
| 1067 | `freshness(last_seen, now)` | Current / ageing / stale, from the time of the latest report (stale ones drop off at ACTIVE_HOURS). |
| 1083 | `is_open(con, inc_id)` |  |
| 1086 | `is_closure(con, inc_id)` | Closures, diversions and road works last until someone says they ended. A jam or a stalled lorry does not. |
| 1092 | `incident_status(con, inc_id, now)` | -> (status, note): planned \| ongoing \| potentially_resolved \| resolved \| needs_check \| unknown, from what the reports say, in time order. |
| 1142 | `refresh_status(con, inc_id)` |  |
| 1156 | `refresh_statuses(con)` | Time-based transitions (an ongoing incident going quiet) need a sweep: no new post triggers them. |
| 1164 | `_report_times(con, inc_id)` |  |
| 1169 | `trend(con, inc_id, now)` | Is the report rate rising, steady, fading or quiet? Last 30 min vs the 30 before. |
| 1178 | `emerging(con, now)` | Places with a sudden jump in people's reports: >=3 in the last 30 min and >=2x the usual rate. |
| 1204 | `recurrence(con, inc)` | The same issue at the same place on different days over the last 30 days. |
| 1212 | `recirculated(con, post, lat, lon, place)` | Same wording as a report of an incident that already expired nearby: possibly old news coming round again. |
| 1222 | `impact_of(flags, category, claims)` | How much the reported problem affects road users and services (separate from severity). |
| 1244 | `_since(days, hours)` |  |
| 1247 | `_until(on)` | The last moment of a Chennai date, or now. Statistics for a past date look back from there. |
| 1252 | `_only(subs)` | SQL that keeps the chosen subcategories. The IDs are checked against the list, so they are safe to put in the query. |
| 1257 | `locality_stats(con, days, include_feed, subs, on)` | Per-locality comparison; 'hotspot' = repeatedly affected (3+ incidents, or seen on 2+ different days). |
| 1282 | `clusters(con, hours, radius_m, include_feed, subs, on)` | Group nearby open incidents. A cluster is an area with several problems, NOT one event. |
| 1306 | `heat_points(con, days, category, include_feed, on)` |  |
| 1315 | `trends_over_time(con, days, include_feed, subs, on)` | Incidents and reports per day, plus per-category change between the two halves of the window. |
| 1346 | `days_on(on)` |  |
| 1352 | `rank_score(inc, impact_level, fresh_score)` | Evidence-based priority 0-100: severity, freshness, verification confidence and impact; cleared incidents sink. |
| 1363 | `band(score)` |  |
| 1366 | `base_severity(x)` | Starting severity of a subcategory ID or an old category name. |
| 1371 | `authority_of(sub, lat, lon)` | Who a problem is routed to. The city's corporation and traffic police stop at the city's edge; who takes over in each town beyond it |
| 1377 | `settle_area(con)` | Once the map covers the whole metropolitan area: correct what the old city-only map got wrong. Safe to run again. |
| 1395 | `rescore(con, inc_id)` |  |
| 1409 | `recount(con, inc_id)` | Reports, authors and independent reports of an incident. Test reports are left out unless there is nothing else, and typed reports |
| 1419 | `_day(iso)` |  |
| 1422 | `_same_days(inc, ext, t)` | Do an incident and a report cover a common day? Stated dates count first, else the days of the reports. A complaint has no last day: |
| 1432 | `_texts(con, inc_id)` | What was reported about an incident. Comments under a video are left out: they talk about anything. |
| 1437 | `_same_video(con, post, ext, main, t, lat, lon, radius)` | The incident a video, or a comment under it, belongs to: the one that holds the video or other comments under it. A comment that names |
| 1451 | `fuse(con, post, ext, place, lat, lon, radius, spot)` | `spot` (from transit.locate) says which line, route or network a bus or train problem is on. General problems merge by distance; |
| 1565 | `link_related(con, inc_id)` | Link this incident with those of another main category that it probably caused, or was caused by: a kind of problem that often leads |
| 1583 | `reclassify(con)` | Give incidents stored before the subcategories existed their main and subcategory, from their report text by rules only (no AI). |
| 1623 | `railway_sub(text)` | A railway record says what happened in fixed words, so no AI is needed. |
| 1629 | `fuse_railway(con, p, any_age)` | One incident per train and date, with the train's number and route as its name and no pin: the record gives no position. |
| 1647 | `upgrade_transit(con)` | Incidents stored before kind, scope and line existed: fill them in from their report text by rules only (no AI), keep their pins, and |
| 1681 | `_extra_call(con)` | Take one of the extra AI requests of this fetch. False when they are used up. Kept in the database, so a restart does not reset it. |
| 1692 | `second_look(con, p, ext)` | In a batch of ten the AI model sometimes drops a plain closure or cancellation ("Adyar flyover closed") that it accepts when |
| 1713 | `place_transit(con, p, ext)` | Where a bus, metro or train problem is (see transit.locate): what the text names, helped by the places and line the AI read in it. |
| 1734 | `tied_here(p, name)` | "Anna Nagar" is also in Madurai. A news item that names such a place needs something else that ties it to this area: the word Chennai, |
| 1744 | `not_here(p, ext, name, spot)` | Why a placed report does not belong on this map, or None. A problem of a line, route or the network has no position of its own. |
| 1755 | `file(con, p, ext, name, lat, lon, radius, spot)` | Put an accepted, placed post where it belongs: a notice about a coming day in planned_events, everything else in an incident. |
| 1771 | `process_batch(con, limit)` |  |
| 1886 | `reverify_pending(con)` | Every few minutes, look again at unverified active incidents: new evidence may have arrived. |
| 1896 | `nothing_waiting(con)` | Has everything that was fetched been read? Posts that wait for the AI count as waiting, so a day is not closed without them. |
| 1900 | `verify_new(con)` | Incidents filed through the form arrive here already sorted and placed; they still need to be checked against other sources. |
| 1908 | `last_fetch(con)` | Unix time of the last completed daily fetch, or 0. |
| 1916 | `last_success(con)` | Unix time when a source last answered: the daily fetch, or any single poll in live mode. 0 when none has. |
| 1923 | `reverify_due(con, last_reverify, now)` | Live mode: every 5 minutes. Daily mode: once, 10 minutes after a fetch, because no new evidence arrives in between. |
| 1930 | `run_forever(stop)` |  |

### `planned.py`  (344 lines)

_Upcoming closures and cancellations: notices about a day that has not come yet, such as "Adyar flyover to be closed on 29 December"._

| Line | Function | What it does |
|---|---|---|
| 35 | `init(con)` |  |
| 51 | `read(ext, post)` | Is this post a notice about a day that has not come yet, or a change to one? -> None for an ordinary report, else |
| 82 | `_same_problem(ev, sub, spot)` | The same kind of plan at the same place, line, route or network. |
| 97 | `_overlap(ev, start, end)` |  |
| 102 | `in_force(con, sub, spot, start)` | Is an incident of the same kind already running through the day this notice names? Then the notice is one more report of it. |
| 111 | `_write(con, ev, at, what, post, actor)` | Change an event and keep how it looked: one history row per change. |
| 122 | `_add_source(con, event_id, post, says)` |  |
| 128 | `_say(iso)` |  |
| 133 | `save(con, post, ext, plan, spot)` | Store a notice, or apply it to the event it is about. -> (event id or None, reason when nothing was stored) |
| 201 | `_last_at(con, event_id)` |  |
| 205 | `_span(a, b)` |  |
| 209 | `confirm(con, inc_id, post)` | A report of the day itself made or joined incident `inc_id`: if it had been announced, link the two. -> event id or None |
| 226 | `follow(con, inc_id, merged_into)` | A reviewer merged or rejected an incident that had been announced: the link follows the merge; a rejected one did not happen. |
| 236 | `_until(ev)` |  |
| 240 | `relisted(con, source_id)` | The railway record of a day lists again, on that day, a train announced earlier: read it once more, now as something that happened. |
| 249 | `_label(ev, today)` |  |
| 263 | `_full(con, ev, until)` |  |
| 272 | `listing(con, on)` | The upcoming events, soonest first, as they stood on Chennai date `on` (default today). Never incidents, never counted as such. |
| 298 | `for_incident(con, inc_id)` | The plan an incident was announced as, for its details; None when nobody announced it. |
| 307 | `queue(con)` | What a person must settle: notices with an unclear date, and typed ones. |
| 314 | `act(con, event_id, action, actor, start, end, reason)` | A reviewer sets the dates, calls the plan off, or removes a notice that is none. |

### `purge_tomtom.py`  (109 lines)

_Remove everything that came from TomTom from the database. Its terms (11.4, 11.6.1) forbid keeping it._

| Line | Function | What it does |
|---|---|---|
| 18 | `find(con)` |  |
| 36 | `show(con, f)` |  |
| 47 | `rebuild(con, i)` | Work an incident out again from the reports that are left. |
| 68 | `delete(con, f, verify)` |  |
| 94 | `backup()` |  |

### `recent.py`  (19 lines)

_Show the latest collected posts and what became of them.   Run:  python recent.py   (optionally: python recent.py 30)_

A script; it has no functions.

### `retention.py`  (53 lines)

_YouTube's API policy: data read without the user's own sign-in must be refreshed or deleted within 30 days. After 30 days this removes the_

| Line | Function | What it does |
|---|---|---|
| 13 | `_is_yt(x)` |  |
| 17 | `clean_youtube(con, now)` | Safe to run every day. -> number of reports cleaned. Takes any connection: the collectors' one gives plain tuples. |
| 26 | `_clean_youtube(con, now)` |  |

### `review.py`  (217 lines)

_Authority review: a human confirms, rejects, resolves, merges or corrects an incident, or keeps it pending._

| Line | Function | What it does |
|---|---|---|
| 16 | `class ReviewError` |  |
| 20 | `_log(con, inc_id, actor, action, old, new, reason, details)` |  |
| 25 | `act(con, inc_id, action, actor, reason, category, place, merge_into)` | Apply one reviewer action. Returns the incident's review fields. Raises ReviewError on invalid requests. |
| 101 | `_merge(con, src, dst_id)` | Fold incident `src` into `dst_id`: its reports move over and the survivor is re-scored and re-verified. |
| 127 | `_one_voice(con, inc_id)` | The comments under one video count as one source, see classify_report. |
| 139 | `join_duplicates(con)` | Join stored incidents that are about the same event, by the rules new reports now follow: a crash that is told again (story.py), and |
| 183 | `why(d)` | Why this incident is in the queue (d is an incident row as built by app.incident_rows). |
| 203 | `queue_ids(con, hours)` | Incidents a person should look at: reported by people, recent, and not yet decided. |
| 211 | `history(con, inc_id, limit)` |  |

### `roads.py`  (56 lines)

_Ward, local body, likely police station and nearest road of an incident, read from the files in data/. Changed on 31 December 2026: see section 23, Part B5 parts 1 to 3._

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

### `serve.py`  (7 lines)

_Starts the server with the address from PULSE_HOST and PULSE_PORT (default 127.0.0.1:8000). On a laptop, start.bat does the same._

A script; it has no functions.

### `settings.py`  (105 lines)

_Where the server listens and where it keeps its data, from environment variables or .env. Without any of them everything is as on a_

| Line | Function | What it does |
|---|---|---|
| 25 | `is_local(host)` |  |
| 29 | `listening_on(argv)` | The address uvicorn was told to use: its own --host option, else our setting. |
| 40 | `check(host)` | Refuse to open the dashboard to other computers while anyone could change its data. |
| 49 | `origin_ok(origin, host)` | May a page from `origin` change data here? Pages served by this server itself may, and those listed in ALLOWED_ORIGINS. |
| 56 | `only_one(db)` | The scheduler and SQLite live inside the server process, so a second one on the same database would fetch and count everything twice. |
| 73 | `daily_backup(db, now)` | One copy a day in backups/, the newest 7 kept. Copies made by hand, under other names, are never touched. -> path, or None when today's exists |
| 98 | `backup_forever(stop)` |  |

### `story.py`  (73 lines)

_Are two reports about the same accident? News of one crash keeps coming for a day or two, in two languages and with different place names_

| Line | Function | What it does |
|---|---|---|
| 22 | `_count(rx, text)` |  |
| 28 | `headline(text)` |  |
| 32 | `facts(text)` |  |
| 36 | `match(a, b, big)` | How well two texts agree, 0 to 5; SAME or more is the same accident. `big` says b's accident already has several reports: a follow-up |
| 49 | `best(text, others)` | The best match with any of an accident's reports. |
| 54 | `near(points, d, place_a, place_b, radius)` | Is the distance right for the same accident? Neighbouring names for the same article, or a district's name for its town, are. |
| 62 | `video_id(url)` |  |
| 67 | `is_comment(url)` |  |
| 71 | `own_words(text)` | A comment without the video title that the collector puts in front of it. |

### `taxonomy.py`  (242 lines)

_The one list of problem types: 4 main categories and 34 subcategories. Everything else (AI prompt, keyword rules, severity, routing, UI_

| Line | Function | What it does |
|---|---|---|
| 83 | `main_of(x)` | Main category of a subcategory ID, or of an old category name. None when it cannot be told. |
| 88 | `label(x)` | 'Road › Waterlogging' |
| 93 | `public()` | What GET /api/taxonomy returns. |
| 133 | `prep(text)` | The words a reporter wrote: a YouTube comment without the video's title, no newspaper names ("Indian Express" is not a train). |
| 139 | `vehicles(text)` | Which services a text names. Metro construction, the water board and a railway station used as a landmark do not count. |
| 146 | `long_distance(text)` | A long-distance train rather than a suburban or MRTS one. |
| 151 | `_crowd(text)` | Overcrowding belongs to the one vehicle or station the text names. |
| 158 | `_transit(t, v)` | The service problem of the one vehicle a text names, or None when it names no problem of that service. |
| 176 | `classify(text)` | -> (subcategory ID or None, True when a problem is there but its type cannot be told). Used when no AI answer is available, to |
| 213 | `settle(sub, text)` | The fixed rules that hold whoever chose the subcategory. -> (subcategory or None, note for the reviewer or None). |

### `transit.py`  (180 lines)

_Where a bus, metro or suburban train problem is, when it is not one spot: a line, an MTC route, or the whole network._

| Line | Function | What it does |
|---|---|---|
| 37 | `tidy(text)` | One spelling for the same Tamil letters: vowel signs may come in one piece or two (ோ), and Dinamani writes ர் as ா + ். Without |
| 42 | `_names()` |  |
| 53 | `setup(alias_rx, places)` | Compile the station names. Tamil names OpenStreetMap lacks are taken from our own place list when it has the same name. |
| 65 | `stations_in(text, main)` | -> [(start, end, {line id: (where, station)})] in reading order: the stations of this service the text names. |
| 96 | `route_no(text)` |  |
| 104 | `about_chennai(text, main, local)` | A transit post is about Chennai when it says so, comes from a Chennai city feed, or names something only Chennai has. In Tamil, |
| 116 | `_short(s)` |  |
| 119 | `locate(text, main, place, local)` | -> {scope, line_id, route_no, from_stop, to_stop, place, lat, lon, radius_m}, or None when neither a place, a line, a route nor |
| 159 | `key(inc)` | What two reports must share to be about the same transit problem: the train, the route, the line, the network or the stop. |
| 174 | `kind_of(sub, text, said)` | 'service_issue' for a continuing complaint, else 'incident'. The AI's word is used when it gives a valid one. |

### `weather.py`  (40 lines)

_Rain check. Open-Meteo (no key): modelled hourly precipitation at a point for the 6 hours before a given moment (the time of the_

| Line | Function | What it does |
|---|---|---|
| 10 | `rain(lat, lon, at)` | at: ISO time or datetime; None = now. |
| 37 | `verdict(mm)` |  |

**Front-end functions** are React components and helpers in `ui/src` (see section 17); the key ones are `toIncident`, `withRelated` and `toHotspots` in `adapter.ts`, `reviewAction`, `pinIncident`, `postChange` and `getJSON` in `LiveData.tsx`, `useCategories` in `Categories.tsx`, and `useDay` in `Day.tsx`.

## 19. Tests and benchmarks

Run with the project's Python (`..\venv\Scripts\python.exe`):

| Test | Covers |
|---|---|
| `test_pipeline.py` | Offline checks without network or keys: language detection, normalising AI output, filters and misspellings, place matching, and other pipeline rules (a script of assertions) |
| `test_arctic.py` | Arctic Shift collector (offline) |
| `test_llm_order.py` | Model order and fallback |
| `test_worker.py` | The worker goes on after "database is locked" |
| `test_nlp_upgrade.py` | Abishek's language tools and each correction: language, minutes ago, category rules, place beside "near", MKB Nagar, Tanglish spellings, tester page |
| `test_notices.py` | Official notice or reported problem, who ordered it, dates, alternatives, links to effects, an official's change |
| `test_split.py` | One wrong report taken out (separate, move, set aside), undo, never joined again, support refused, blockade words, day lists |
| `test_action.py` | Severity from damage and frequency, official changes against later fetches, proof, agency, quick or long-term, work steps |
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
| `test_places.py` | Stops, roads, Tamil names, routes and wards: the three real complaints that had no place, and the names that must not become one |
| `test_official.py` | CMRL and MTC page readers |
| `test_telegram.py` | Telegram page reader |
| `test_railways.py` | RailRadar readers (using the shapes from its docs) and the path from a railway record to an incident or a planned event |
| `test_reports.py` | Typed reports are citizens' words, never confirm each other, limits |
| `test_closures.py` | Closures stay open, end dates, last-fetch time |
| `test_live_traffic.py` | TomTom is never stored; the clean-up; YouTube's 30 days |
| `test_taxonomy.py` | The 34 subcategories, the sorting rules, headline tests |
| `test_transit.py` | Lines, routes, dates, service complaints, merging, the form |
| `test_events.py` | One crash told for days stays one incident, comments follow their video, mixed-up AI answers, a fetch that must count as done |
| `test_days.py` | Daily records, closing, late reports, catch-up with a fake clock, Sync now |
| `test_kept.py` | Labels, updates, dropped posts, author hashes, counts of people and shares |
| `test_planned.py` | Upcoming notices: dates, changes, confirmation, review |
| `test_cma.py` | The boundary, an official file in its place, TomTom parts, place search, "Outside the CMA", a Kancheepuram report on the map, town searches |
| `test_server.py` | Starts a real server: keys, protected endpoints, `/healthz`, one process, backups |
| `benchmark/evaluate.py`, `benchmark/tanglish_eval.py` | Accuracy benchmarks |

**Benchmark honesty:** the datasets are **synthetic and team-labelled** (64 posts, plus a Tanglish set with a dev and a held-out split). Results (for example relevance F1 100% for the AI model vs 86.0% for rules, and Tanglish held-out recall 100%, junk 0%) show improvement over baselines on these sets. They are **not** city-wide accuracy. A benchmark on about 100 real, hand-labelled posts is future work.

## 20. What is real, simulated, proposed or missing

**Real:** the live TomTom view, Reddit, YouTube, news and Mastodon collection; recorded rainfall as evidence; AI extraction; claim verification; fusion; the severity formula; rain and ward lookups; CMRL, MTC and Southern Railway notice reading (few notices fall in the window); Indian Railways data through RailRadar.

**Simulated:**
- **Agency confirmation.** Three "simulated agency advisories" exist; real agency feeds are not connected. Real CMRL and MTC notices are collected, but they rarely describe incidents.
- **Citizen messaging.** Drafts are real; sending is simulated; replies are not processed.
- **Analytics history** from `seed_demo.py` is synthetic (labelled).
- Demonstration incidents typed through `/report` are labelled as demonstration reports.

**Proposed, not validated:** the evidence-based severity weights and thresholds (section 8.2).

**Waiting for a decision:**
- **The boundary.** Since 30 Dec 2026 the boundary in use is `data/cma_boundary.geojson`, supplied by the project team and confirmed by them as the official one (5,904 sq km). It is labelled "Official CMA boundary, 5,904 sq km". The shape in the file measures 5,938 sq km, 0.6% more, and is never adjusted to match. It follows the shore, so places inside the Greater Chennai Corporation (Kasimedu, Chennai Port) are accepted as well. The earlier line, traced from the CMDA map (5,919 sq km), is kept in `data/cma_boundary_traced.geojson`; `tools/trace_cma.py` now writes only to that file.
- **Old TomTom records** are still in the local database and its backups. They are hidden, never counted and never published; `purge_tomtom.py --delete` removes them.
- **Authority names outside Chennai city** wait for confirmation from CUMTA.

**Not built:** water-depth input, flood history, pothole size from photos, alternative routes, transit delay times, CUMTA bus routes, citizen reply processing, semantic (meaning-based) duplicate detection (only wording similarity), user accounts, full-scale indexing.

**Known limits:** YouTube community posts and video captions are not available through the official API, so they are not collected; Open-Meteo is a model, and even light rain supports a rain cause (never the waterlogging itself); Reddit RSS had an announced end date of 13 Nov 2026, and its backup, the Arctic Shift archive, did not answer on 30 Dec 2026, so Reddit currently brings nothing; the Groq daily budget can run out; locality-centre positions are approximate; Tambaram is outside the GCC road map; some junk can slip in from site-wide Reddit search (for example an unrelated subreddit post once became an "ECR waterlogging" incident).

## 21. Operations: checking, troubleshooting, git

**Is it working?**
- Log lines to look for: `news: +N`, `official: +N`, `telegram web: +N`, `arctic shift: ...`.
- `GET /api/sources` shows each source as active, quiet, none yet or on demand.
- `/data` shows incident reports, rejected posts (with reasons) and YouTube items.
- `python recent.py` prints the latest posts and what became of them.

**Common problems**
| Symptom | Cause and fix |
|---|---|
| `database is locked` | Fixed with WAL mode and longer timeouts. Restart if it persists |
| Reddit 429 | The collector backs off automatically; Arctic Shift covers the gap |
| AI quota used up | Falls back to the 120b model, then Gemini (if keyed). When all are used up, posts wait up to 24 hours instead of being judged by rules |
| "This site can't be reached" | The server is not running, for example after Windows restarted for an update. Double-click `start.bat` and keep its window open |
| The header shows yesterday's fetch time after 6 AM | The laptop was off or asleep. It fetches within 15 minutes of waking; or press Sync now |
| Two incidents for one event | Use **Merge** on the review page. Incidents of two main categories are never merged automatically |
| A source shows "quiet" | No new items recently; check the log line for that collector |
| New code not showing | Restart the server and press Ctrl+F5 |
| Telegram `not a channel username` | Use the part after `t.me/`, with no spaces |

**Hosted snapshot:** Vercel cannot run the collectors or a writable database, so `python make_vercel_demo.py` builds a read-only package instead, with all TomTom data removed from the copy: a copy of the database, a frozen clock and saved rain and road lookups. Every change is refused in that mode. See the top of `make_vercel_demo.py` for the deploy commands.

**On a server:** see `pulse/DEPLOY.md`. The Docker image has not been built or run yet, because Docker is not installed on the development computer.

**Git:** current work is on `barath`. `main` is the default branch; `feature/new-ui` and `feature/arctic-shift` are earlier work.

**Secrets:** keys live in `.env` (not committed). Rotate Groq, Gemini, TomTom and YouTube keys after the hackathon.

## 22. Glossary

- **Tanglish:** Tamil written in English letters, mixed with English.
- **Gazetteer:** the list of known Chennai places with coordinates.
- **Incident:** a real-world problem fused from one or more reports.
- **Report:** one post attached to an incident.
- **Final date:** a daily record that is closed; it changes only with a trace.
- **Independent report:** a report that is `original` (not a copy of another).
- **Claim:** one thing a report asserts (issue, place, time, cause, impact).
- **Corroborated:** issue and place both supported by something other than the post itself.
- **Feed-only:** known only from a railway record; no person reported it.
- **Prefilter:** the keyword check that saves AI quota.
- **Peak severity:** the highest severity an incident reached.
- **Pinned:** kept permanently on the map with an always-visible label.
- **Service complaint:** a continuing problem such as too few buses, not a live breakdown.
- **Planned event:** an announced closure or cancellation that nobody has confirmed yet.
- **GCC, GCTP, MTC, CMRL, CUMTA:** Greater Chennai Corporation, Greater Chennai Traffic Police, Metropolitan Transport Corporation, Chennai Metro Rail Limited, Chennai Unified Metropolitan Transport Authority.

## 23. Change history

Newest first. The short codes are git commits; `git show <code>` prints the exact change. Section 23.13 lists every commit.

### The worker stayed stuck on "database is locked", 2 Jan 2027

When a collector held the database for longer than the worker's 30 seconds of waiting, the worker kept its unfinished transaction open. Every later write then failed at once, until the server was restarted. It happened on 1 January at about 11:31 PM: posts were collected but not read. The worker now undoes the unfinished transaction after an error and tries again (`run_forever` in `pipeline.py`, `test_worker.py`).

**Warning, added the same day.** For 12 hours the page and `/healthz` said that all was well. Now, when posts are ready but none was read for 30 minutes, the date bar says in red "Reading has stopped: N posts waiting, none read for M minutes. Restart the server.", and `/healthz` answers 503 with `stuck`. It covers any cause. A wait for the free AI limit, posts that are planned for a later try, and hours in which the laptop slept do not count (`stuck`, `awake` in `pipeline.py`). The server cannot warn when it is switched off.

### Part N1: Abishek's language tools, 31 Dec 2026 (on for new posts; no stored data changed)

Abishek's work was on the branch `combined`. Single parts were taken and corrected; the branch was not merged.

| From Abishek | Now | Why, and what was corrected |
|---|---|---|
| Language detection (`nlp_upgrade.py`) | used | Reads the comment, not the video title above it or the newspaper's name after a headline. "per", "sari", "oru" or "anga" alone are not Tanglish. "Not known language" means another script only, and is a label: it never drops a post |
| Minutes ago | used when the AI gives no time | Only when the text says the time has passed ("20 mins ago", "munnadi", "முன்பு"). "இரவு 7 மணி வரை", "20min rain" and "every 20 minutes" no longer count. On the 1,193 stored posts it now finds nothing, so no wrong time either |
| Category rules (`right_category`) | used | A lorry or car breakdown is not a bus breakdown; a full footpath is not overcrowding; a road closed by an accident is an accident only if the accident happened ("விபத்து அச்சம்" and "accident prone" are not) |
| Place beside "near", "at", "kitta", "அருகே" | used last | Only when nothing the AI read can be found, never for a train or metro line, and `places.py` decides with its usual rules |
| Tanglish spellings (`data/chennai_translit.json`) | used in `places.py` | Extra spellings of our own places, with the same rules as every other name. Five that are also other words or towns need a second clue |
| Tester page `/nlp-test` | staff tool | Link on Data tables. Asks for the review key when one is set, stores nothing. The rough English made by word rules is shown only there |
| Language column on Data tables | used | Also in the search and the CSV. The English text there is the incident summary already written by the AI, or nothing |
| Cached tokens in the log | used | `groq ...: tokens in=... (cached=...)` shows whether Groq reuses the unchanged start of the prompt |
| Bus stop list and `search_place` lookup | not used | It skips our safety rules ("Toll Plaza", "High Court"). `places.py` has the MTC stops. About 640 stop names that ours lacks wait for CUMTA's permission |
| Relevance gate, abuse filter, foreign-language filter | not used | They would drop real incidents: the gate 7 and the abuse filter 70 of 134 accepted posts |
| Same-meaning copy check | not used | Its large model is not installed, and B10 decides duplicates by facts |
| System and user prompt split | not used | It would change the key of every saved AI answer |

- **MKB Nagar:** two or more initials with "Nagar" are now a name in `places.py`. Its four bus stops lie within 1 km of their middle, so the incident gets the area, not an exact spot.
- **Measured** on the 185 checked posts with saved AI answers, no new AI calls. Open part: real problems kept 70% -> 71%, kept wrongly 5 -> 5, right place 92% -> 93%. Hidden part: every number the same. The one post that changed is the MKB Nagar footpath. No other rule changed any of these posts, so the other rules are checked only by made-up posts in `test_nlp_upgrade.py`.
- `train_nlp_models.py` and `NLP_TRAINING_REPORT.md` are kept to show how the spellings were made. The app does not run the script.

### Part B12: official notices and reported problems, 31 Dec 2026 (on; no stored data changed)

- **Planned or not planned** (`notices.py`), worked out when a page is opened, without AI. A road closed by a flood is a problem; a road closed for metro work is a notice. It is a notice only when a report shows a plan: an official notice, planned work or an event as the reason, dates given beforehand, or an agency that announced it. Otherwise it is a reported problem.
- **Nothing leaves a day's list.** The Incidents page has "All / Reported problems / Official notices" with separate counts; the Overview gives both numbers. The category filter works on all of them.
- **"Official notices" box** (Overview, Incidents, Briefing): reported on this date, Still in force, and Upcoming, which moved here.
- **Who ordered it, dates, alternatives** are copied from the reports and from article parts already read. What they do not say is "Not stated in the source". The name of an agency alone ("for metro rail work") is not an order.
- **Links:** a notice and an effect are linked only when a report says so. Links between two problems are unchanged.
- **An official can change it:** "Planned or not" in the Action block, with name and reason, and it can be taken back.
- The CSV has two new last columns, `Nature` and `OrderedBy`. Railway running records do not say why a train was cancelled, so they stay reported problems.

### Part B10b: one wrong report taken out of an incident, 31 Dec 2026 (on; four stored reports moved after approval)

Real case: #372 "Waterlogging at Tiruvallur" held a second report about a road blockade (`சாலை மறியல்`) that the AI had read as a diversion.

- **Why it was joined:** the 6 AM fetch joined them before the B10 rules went in that day. The B10 repair looked only for incidents to join, not for reports to take out. The present rules keep them apart.
- **"Not this incident"** (`split.py`; Evidence tab and `/review`): make it a separate incident, move it to another one, or set it aside as not a mobility problem. A name is required. The last report cannot be taken out; use Reject.
- **Both incidents are worked out again** from the reports they hold: dates, day lists, counts, publishers, severity, cause, place, title and flags at once. The "When, where, why" details, descriptions and verification are cleared and written again by the next background AI pass; until then the panel says "Not checked yet" and an agency that depends on the ward is "not known yet".
- **Undo** puts it back. Both steps are in the review history and the timeline. The panel follows the incident to a date it still belongs to.
- **Never joined again:** the pair is kept in `different_events` by the reports' own keys, and joins, repairs and re-reads respect it. `benchmark/real_eval.py` prints how many such pairs are saved and which are joined again. The pairs do not change the scores of the 185 checked posts.
- **"Doesn't support this"** (`not_support`): an outside item is not used for that incident again, and the level is counted again without AI. Rain-only news no longer supports a sewage report.
- **Reading:** `மறியல்` is a blockade, `போராட்டம்` a protest, `கழிவு நீர்` sewage. Only the road and the demand are recorded, never the people. A blockade has its own subcategory, "Road blocked by a protest" (`road_blockade`, Traffic Police, base severity 40), approved on 31 Dec.
- **Joining:** a blockade and a waterlogging or sewage report are different events, also in the same town on the same day.
- `repair_duplicates.py` (dry run) now ends with "Reports that may be in the wrong incident". It is a list to check by hand, and some lines are false alarms.
- **Stored data:** after approval, the blockade report left #372 as its own incident, two metro project items left #337 for Set aside, and one AC-train report moved from #331 to #351. #394 and #335 mix several railway notices and wait for a decision.
- New tables: `taken_out`, `different_events`, `not_support`. Tests: `test_split.py` is new.

### Part B4: severity, priority and who should act, 31 Dec 2026 (on; stored severity worked out again)

- **Severity** is damage and frequency, with the reason in words in the incident panel (section 8.1). Trust was taken out of the stored score and of the assessment beside it. The Priority number (0 to 100) still counts how sure we are; that is ranking, not severity.
- **Stored incidents:** `rescore_severity.py` gave 56 incidents another number and 6 another level: #36 Medium to High, #331 Medium to Low, #345 Low to Medium, #382 Critical to High, and #160 and #243, which are rejected and not listed. Closed days keep the level they were closed with; the panel says so when the two differ.
- **The official has the last word** (`action.py`, block "Action" in the incident panel): priority, category, place, description, agency, kind of work. Name and reason are required. `official_changes` keeps the original, who, when and why, and each change can be taken back. `action.hold` puts the official's values back at the end of every automatic update. Corrections made on the review page are held the same way. A changed category or place is checked again.
- **Proof** (`proof` table, files in `pulse/proof/`, ignored by git): up to 5 photos, a note, and the exact point, entered or read from the photo. The point replaces the estimated one everywhere. Photos are drawn again, so no hidden data stays. A photo taken outside the metropolitan area does not move the incident. The photos are not in the database backups and not in the demo package.
- **Send to:** MTC (driver, conductor and fares "for enquiry"), CUMTA planning (frequency, stops, routes), CMRL, Southern Railway, Traffic Police with the police area when the exact spot is known, GCC, the local body from the ward map, State Highways or NHAI when the reports name them. Otherwise "Not known yet". Three bus categories moved from MTC to CUMTA planning.
- **Quick fix or long-term:** suggested, set by the official. **Work steps:** New, Confirmed, Site visited, Solution planned, Closed, each with date and name. Confirmed and Closed are the same decisions as Confirm and Mark resolved. Adding proof marks Site visited.
- **Heat map:** "By severity" and "By reports" on the 3D map, and a choice beside the heat map of the classic page.
- New dependency: `pillow`. Tests: `test_action.py` is new.
- Not done: how many people are affected is not read from the posts. HEIC photos (iPhone default) are refused with a message. An undone site-visit point keeps its photo.

### Part B2b: a day shows only what was reported that day, 31 Dec 2026 (on; stored lists of 23 to 31 December changed)

- This replaces the older rule, written in other places of this guide, that an incident is on every date it was active and a complaint for 7 days.
- **Main list of a date:** incidents with at least one report posted between 6 AM that day and 6 AM the next. A comment under an old video is no new report, and later stories about a crash do not list it again. An incident told only before its start date stays on the day it was told.
- **Labels:** New, "Continuing, day N" (only when reported again that day), Reopened or Cleared with the link of who said so. "Reported ..., happened ..." stays for events told later; they are listed on the day of the report only.
- **Reopening of a closure:** one news publisher or one agency is enough when it was posted after the latest report of the closure. A comment, or one person, is not. From the next day it is gone from the list, the map and Still in force. A later report that it is closed again starts it as New.
- **Still in force:** a closed box under the list (Overview, Incidents, AI Intelligence; `/api/in-force`), with its own count and not in the main numbers. It holds dated notices whose last day has not passed, also when a newspaper passed the notice on, and closures without an end date only when an agency announced them. Railway running records are not notices.
- **Trials:** a trial or one-day closure ends on the day the text names (`dates.one_day`). When it names no day, no end date is set.
- **Same rule everywhere:** list, maps, area clusters, the 3D map (the day lists of the chosen period), the classic page, the CSV export and the totals. Repeated problems still counts every day a closure went on.
- **Stored lists:** `move_to_reported.py` changed 94 rows of the lists of 23 to 31 December after a yes: 25 counted entries taken out, #312 moved from 30 to 29 December, #36 marked Reopened on 30 December, the rest long-distance railway records that are never counted. No incident or report was changed. Every change is in `day_log`. Backups: `pulse_2026-12-31_before_partB2b.db` and `pulse_2026-12-31_125430_before_move_to_reported.db`.
- Counted incidents per date, 23 to 31 December: 2, 2, 2, 6, 6, 15, 14, 18, 9 before; 2, 1, 1, 5, 4, 11, 12, 12, 2 after.
- Tests: `test_day_rule.py` is new. Expectations in `test_days.py` and `test_closures.py` were changed on purpose, because the rule changed.
- Not done: the PDF and Word reports do not exist yet (B7); they have to use the same lists.

### Part B11: verification CUMTA can trust, 31 Dec 2026 (on; stored incidents not checked again)

- `pulse/trust.py` works out the level in code each time an incident is shown. The AI has no say in it.
  - **Confirmed:** the agency or police said it, or a reviewer confirmed it (a site visit is written in the reviewer's note; it has no button of its own).
  - **Strong:** 3 or more separate publishers or people agree on what and where, or 2 and measured data (bus speeds, rain, train running status).
  - **Likely:** 2 separate sources, or for a lasting complaint 3 or more people on different days.
  - **One report**, and also Conflicting, Old news, Not checked yet, Rejected.
- Beside the level: what is confirmed of what, where, when and cause. A disagreement about the hour or the cause shows there and no longer turns the whole incident into "Conflicting".
- A report that was filed under an incident only because of its place does not count as a source. Real case: two videos about the Parandur metro under the waterlogging at Poonamallee (#337).
- Evidence rules in code: never from the publisher, channel or person that reported it; other cities dropped first; it must name the same place, road, route, line or train; its own quote and link for each item; a planned notice supports only "it was planned".
- Agreement is counted before the AI is asked. The AI is asked only when the facts leave something open or a source says the opposite.
- Rain counts from 2.5 mm in 6 hours, and never for sewage or a burst pipe.
- News search: two or three short questions (the event sentence, the place with the kind of problem, Tamil) on the event's days. Accidents and derailments from the news are looked up over the 10 days before; a match more than 2 days older is "Old news".
- A reviewer's decision is final. It is saved in the new table `review_examples` (keys only, no post text). The accuracy check does not read that table yet.
- 5 or more publishers and not Confirmed: in the review queue with a warning, whatever its age.
- Also at the AI limit, new incidents are compared by their facts; only the AI's part waits.
- **Not measured:** the accuracy check runs without outside sources, so its "right verdict" line (open 10%, hidden 33%, the same before and after) says nothing about these levels. The other lines did not change.
- Three test expectations were changed on purpose: rain of 1.1 mm no longer counts, an item without its own quote is dropped, and the AI is not asked when two sources agree and nobody disagrees.
- The old pages `/data` and `/classic` still show the earlier status words.

### Part B10: duplicates, 31 Dec 2026 (on for new reports; stored incidents unchanged)

- `pulse/same.py` decides from facts whether two reports are one event: kind of problem, place, road or line, time (48 hours for accidents, the active days for closures, 6 hours for jams), vehicle and train number, deaths, injured, cause, operator. Similar wording is a small bonus. From 4 points they join, from 2.5 they are "Possibly the same", and a clashing fact (other train number, other vehicles, clearly other death toll) keeps them apart.
- A long road such as GST Road is a line: two reports that name only the road are not taken for one place.
- A crash told once under Road and once under Bus is one incident. It stays under Bus only when a report names MTC.
- A cause and its effect are linked, not joined. Before, a jam near an accident went into the accident.
- "Possibly the same" pairs show in the review queue and on the Related tab. The AI is asked once per pair, within the existing limit of extra requests, and never overrules a reviewer.
- Publishers are counted, not posts: a paper's feed, its Google News entry and its video are one, an aggregator is nobody, one agency story in several papers is one independent source.
- After every join the original/copy labels, counts, dates, severity and verdict are worked out again. A join can be undone: `python repair_duplicates.py --undo ID`. Joins made before this step cannot.
- `python repair_duplicates.py` lists stored pairs without changing anything; `--apply KEEP+JOINS` joins them.
- Measured on the 185 real test posts with saved AI answers (0 AI calls), before -> after. Open part: posts of the same event joined 62% -> 97%, joined posts that belong together 92% -> 90%. Hidden part: 67% -> 67% and 100% -> 100%. Everything else in the table stayed the same or within a point or two. The question to the AI was not part of this measurement.
- Groq's free limit is 200,000 tokens a day for each model, which runs out before the 100 requests. Requests to the second model are now fitted to 8,000 tokens and long batches are split in two.

### Map logos for every incident on the map, 31 Dec 2026

- An incident where only the area is known now shows its logo too, with a dashed ring and the dashed circle over the area. Before, it was an empty dashed circle. The legend explains the ring.
- A problem on a whole train or metro line has a small square logo in the middle of the line. It marks the line, not a spot.
- "Uncategorised" has its own question mark logo. It used the accident logo before.
- Problems of the whole network, and of a road with no known stretch, still have no pin: the map counts them in its corner note.

### 23.00000000 Part B9: better reading, 31 Dec 2026 (built, measured on 1 Jan 2027, switched off)

**Result on the real test set (old reading -> B9, in %):**

| | Kept | Shown anywhere | Wrongly kept (posts) | Category | Place | Date | Joined |
|---|---|---|---|---|---|---|---|
| Open part | 71 -> 70 | 92 -> 95 | 5 -> 1 | 100 -> 96 | 93 -> 94 | 96 -> 97 | 62 -> 63 |
| Hidden part | 58 -> 61 | 79 -> 73 | 1 -> 3 | 100 -> 95 | 100 -> 90 | not noted here | 67 -> 50 |

It is better on the open part, but worse on the hidden part in place, category and joining. So it stays off (`NEW_READING=0`).

The code is in `reading.py` and is used only with `NEW_READING=1`. It is **off**: no accuracy is claimed until it has read the 185 checked posts. The first run needs about 40 AI requests, which would have been taken from the 6 AM fetch.

With the switch on:
- **What the AI sees:** a comment is marked `COMMENT`, and the video above it `Background`. A video's description is labelled and added when it says something the title does not. A news item gets up to 300 characters of its article when the page can be read.
- **What it answers in addition:** `certainty`, `event_date` with its basis, `event_en` (one sentence), `operator`, `stop`, `station`, `train_no`, and the English name of a road written in Tamil.
- **Where a post goes:** happened and happening to the main list, planned to the notices, progress to Updates, opinions and predictions to Set aside. A comment counts only when its own words state a problem.
- **What is checked by code:** a date counts as stated only when the post has words for a day; numbers, trains and stops must be in the post; "MTC" must be in a sentence, not in a hashtag, otherwise a bus crash is a road accident.
- **Old news:** an undated accident, derailment or closure is looked up in Google News over the 10 days before. A match gives it the earlier date; older than 7 days, it goes to Set aside as "Old news".
- **Same headline in several papers:** asked once, one decision, for two days.
- **Unclear news:** read once more with its article, then left to a person.
- Three Tamil phrases were added to the glossary.

To measure it: `NEW_READING=1 python benchmark/real_eval.py --run real_after_b9.json`. To switch it on: `NEW_READING=1` in `.env`, then restart. Tests: `test_reading.py`; all tests pass with the switch off and on.

### 23.0000000 Part B5, parts 1 to 3: stops, roads and wards, 31 Dec 2026

Open data from reclaim.city's repositories is now in `pulse/data/` (sources, dates and licences in `SOURCES.md`): 3,788 stop names, 1,095 bus routes with their timetable, 8,528 road names, 517 Tamil area names, 1,784 wards, local bodies and village panchayats, and 216 police areas.

**How a report gets a place now:** our own place list first, then a stop, road or Tamil area name from these files, then OpenStreetMap's search. A name is used only when it is certain which place it is:
- General names (Toll Plaza, High Court, Market, School) are ignored.
- A stop or Tamil name used in several places, here or elsewhere in Tamil Nadu, needs a second clue in the report: an area, a road, another stop or a route.
- A road counts only with an area or a stop beside it.
- A route number counts only beside a word such as bus or route, or with a stop that the route serves.

**Shown:** the pin at the stop or road; ward, local body and "likely police station" for a known spot (never for "Area only"); incidents by ward on Analytics; for a bus route, its line on the map and how often it is timetabled.

**Measured on the 185 checked posts** (no AI calls, all answers were cached), before and after:

| | Open 129 | Hidden 56 |
|---|---|---|
| Real problems kept | 70% to 71% | 58% to 58% |
| Kept posts that are real | 93% to 93% | 95% to 95% |
| Right place, by exact name | 96% to 93% | 100% to 100% |

One post was rescued (Elephant Gate Road). No post moved to a wrong spot. "Right place" fell because the score compares names: "Elephant Gate Road" against "Basin Elephant Gate Road", and "Thillai Ganga Nagar Subway" against "Thillai Ganga Nagar". The checked answers were not changed. Among the stored posts, 2 of the 12 "No location" reports can now be placed; among 11 stored "Area only" incidents, 2 would gain a stop or road. Stored incidents were not changed.

**Not finished:** the English spelling of a Tamil road name is used for the exact position of an incident (the details step already asks the AI for it), but not yet when a Tamil post is first placed. That needs a new line in the reading prompt and comes with B9, so that the 185 posts are read again once, not twice.

**Also corrected:** `test_details.py` failed between midnight and the start of the report day, because it compared a report day with the calendar date.

### 23.000000 Part B3: keep more, and label it, 30 Dec 2026

- **Labels:** complaints that are not on the main list are kept as No location, Low information, Uncategorised or Set aside, each with its reason. On Incidents, one filter switches between "Main list" and "More reports", with counts. Since 31 Dec, at the owner's wish, No location and Uncategorised are also in plain view under the main list ("Also reported"), so that CUMTA sees them. Export CSV saves the list that is shown, and `/api/days/<date>` carries them as `more_reports`.
- **Dropped posts** (not transport, another city, spam) keep their link, reason and dates. The text goes after 8 days, not at once: the news reader compares headlines over 8 days, and a new keyword is tried on the last 7. Posts dropped before this change are not touched.
- **Details of a post:** hashtags, tagged agencies (never people), photo or video link, place tag, shares and replies, when the platform gives them. In practice shares, replies and photos come from Mastodon, and from Bluesky once it has an account. No source we read gives a place tag today. Telegram's public page gives no shares.
- **People, shares and publishers are counted apart** (`people.reach`). People and shares are the frequency; they never change the verification. The severity does not use them yet: that is step B4.
- **Authors** are a salted one-way hash (`author_salt.key`, on this computer only, never in git; keep it when moving the server). Older plain hashes were salted too. After 30 days the hash is replaced by a random token that is good inside one incident only. Named backup copies made by hand keep what they held.
- **Platform rules, read on 30 Dec 2026:** Mastodon (mastodon.social terms of 31 Aug 2026) and Bluesky (developer guidelines) say nothing against this; Bluesky asks that a person's request to delete is honoured. YouTube's developer policies (III.E.4) limit new figures made from its data, so YouTube commenters, likes and replies are not counted or stored, and its hashes go after 30 days as before. This is our reading, not legal advice.
- **Links to Bluesky posts** use the account number, not the name. A link to a Mastodon post still contains the account name, because the link itself does.
- **Updates:** a hidden tab on `/data`. One that names the same place and the same kind of problem as an incident is shown in that incident's report as "Work already planned".
- **Older posts:** complaints of the last days that had been turned away for their place were labelled from the stored reason, without the AI. Their place reads "Not recorded". Older project news was not looked for, because that needs the AI.
- **Score before and after,** same posts, one version of the code each (36 AI requests for the second reading):

| | Open, before | Open, after | Hidden, before | Hidden, after |
|---|---|---|---|---|
| Real problems on the main list | 74% | 70% | 61% | 58% |
| Real problems shown anywhere (main list, Upcoming, More reports) | 82% | 92% | 64% | 79% |
| Other posts in Upcoming or More reports | 0 | 14 | 0 | 6 |
| Main-list posts that are real | 93% | 93% | 91% | 95% |
| Right category | 69% | 100% | 95% | 100% |
| Right place | 93% | 96% | 100% | 100% |
| Right event date (dates only partly checked) | 97% | 96% | 100% | 100% |
| Same event joined | 63% | 62% | 67% | 67% |
| Joined posts that belong together | 90% | 92% | 86% | 100% |

  About 4 real complaints moved from the main list to More reports, because the AI now has a third answer between yes and no. Reading (step B9) has to win them back. Real complaints that are still lost are mostly headlines that the AI calls no problem.

- New modules `kept.py` and `people.py`, new test `test_kept.py`.

### 23.00000 Part B8: measuring accuracy on real posts, 30 Dec 2026

- **185 real posts** with suggested answers in `benchmark/real_posts.json`: all 114 accepted ones, the known misses, and difficult rejected ones, in English, Tamil, mixed and Tanglish. They were chosen on purpose, so the scores compare two versions of the system; they are not the share of all complaints that is found.
- The file has no authors. It holds the texts of posts, some from YouTube, so it stays on the computer (`.gitignore`), and `retention.clean_benchmark` empties YouTube texts after 30 days.
- **Page `/benchmark`** (not in the menu): a person checks each answer, a whole event at a time. Every answer is saved at once. The suggestion is kept beside the checked answer.
- **30% is a hidden test part,** chosen by event, so that one event is never in both parts. `real_eval.py` shows only its totals; its mistakes are listed only with `--final`.
- **`benchmark/real_eval.py`:** keeping posts (recall and precision), category, place, date of the event, pairs of duplicates, and verdicts. `--snapshot` writes down what the database says (`real_before.json`, also kept off GitHub because its keys point to single comments). `--run` reads the posts again with the present code in an empty database, for a fair comparison later; it uses about 1 AI request for 10 posts.
- **The "before" score** (labels approved by the owner on 30 Dec 2026, 8 of 185 corrected; **the dates were looked at closely for only some posts**, so the date line is partly checked; `benchmark/real_scores.json`), from what the database held, read over several days by older versions of the code too:

| | Open part (129) | Hidden part (56) |
|---|---|---|
| Real problems kept | 79% | 55% |
| Kept posts that are real | 84% | 90% |
| Right category | 97% | 100% |
| Right place | 96% | 100% |
| Right event date | 90% | 100% |
| Same event joined | 96% | 46% |
| Joined posts that belong together | 77% | 100% |
| Right verdict | 40% | 33% |

  The verdict line rests on only 10 and 3 incidents, because most events are marked "not sure". The suggested answers were written by someone who had seen the system's answers, so category and place may look better than they are.
- **The fair "before" score:** the same posts read again on 30 Dec with one version of the code, the one before step B3 (32 AI requests). Later steps are compared with this, not with the stored results. Verdicts are not measured here, because outside checks are off.

| | Open part (129) | Hidden part (56) |
|---|---|---|
| Real problems kept | 74% | 61% |
| Kept posts that are real | 93% | 91% |
| Right category | 69% | 95% |
| Right place | 93% | 100% |
| Right event date | 97% | 100% |
| Same event joined | 63% | 67% |
| Joined posts that belong together | 90% | 86% |

- New test `test_benchmark.py`.

### 23.0000 Part B5, part 4: bus road speeds, 30 Dec 2026

- New module `busspeed.py`: every 15 minutes from 6 AM to 11 PM, one request reads how fast MTC buses move between stops (reclaim.city, CC BY 4.0). Saved: stretches with 3 or more buses in the hour and congestion of 0.5 or more, and stretches beside an open road incident whose exact place is confirmed.
- **Setting `BUS_SPEEDS`:** `day` (default) saves until one full day is in and then stops by itself, so that its size can be judged; `on` keeps saving; `off` never asks. `python busspeed.py` prints what is saved and its size.
- **Size, estimated from one real reading:** about 17,000 readings and 0.55 MB a day, so about 50 MB for 90 days, plus about 1 MB for the shapes of the roads. After 90 days, readings become hourly totals.
- **What it may say:** a traffic jam is supported when buses beside its confirmed place were at congestion 0.5 or more and also at 75% of the usual speed or less, at the hour of the report. It never supports the place, the time or the cause, never speaks against a report, and is never sent to an AI. A news item that gives no clock time is shown with the numbers but gets no support, because it may be printed hours later.
- **On the page:** "Bus speed check" in the incident panel and the case file, and one line on Sources & Evidence, with the credit. When the service is down, the page says "Bus data not available now".
- After a 429 answer the app stays away for as long as it is told, at least an hour. Data older than 30 minutes is not saved.
- **Limits:** history begins on 30 December 2026. An incident placed only by area cannot be compared, because nobody can say which road it was; on that day this was true of every stored traffic jam. The size of a real full day is still to be measured.
- **Fixed on the way:** the Live Map stayed blank when a problem of a whole line or network was pinned (#335 was). Such a pin is now listed without a marker.
- New tables `bus_stretches`, `bus_speeds`, `bus_hours`, `bus_runs`; new file `data/SOURCES.md`; new test `test_busspeed.py`; new endpoints `/api/incidents/{id}/bus` and `/api/bus-speeds`.

### 23.000 Part B2: the daily cycle, 30 Dec 2026

- **A day runs from 6 AM to 6 AM.** A post belongs to the report of the day on which it was posted (`pipeline.report_day`): 5:59 AM is still the day before. Dates that a report states for the event itself stay calendar dates.
- **6 AM fetch, 9 AM publishing** (`days.close_due`). The pages open on the last published day. When posts are still waiting at 9, the day is published with what is ready and says how many are waiting; it becomes final when they are read. When the morning fetch has not run, nothing is published and the page says so.
- **Sync now** takes the news since 6 AM today, opens today's page and marks it "Partial: not final until tomorrow 9 AM". The next fetch completes that day; a post is stored once.
- **Two dates:** an event whose stated day is earlier than its first report is listed on the day it happened and, as "Reported 29/12, happened 27/12", on the day it was reported. It is never called new there. An announcement made the evening before is listed on the day it starts, as before.
- **Missed mornings:** the fetch runs when the app starts. Posts are read oldest day first, and days are closed in order.
- **Not checked by staff** is shown in the table and in the panel until a reviewer decides. `PUBLISH_CONFIRMED_ONLY` (off) would hold such issues back.
- **Notices that carry only a date** (CMRL, MTC, Southern Railway) count from 6 AM of that date; before, they were stored as 5:30 AM.
- **Railway records** describe the moment they are read, so the 6 AM reading opens the new day's report.
- **Moved once** (`move_days.py`, after a backup): 12 reports in 9 incidents, posted between midnight and 6 AM. #350, #351 and #369 now start one day earlier. Each change is in `day_log`.
- **Backfill** (`backfill.py`) only shows what it would cost: about 6,800 posts and 2,050 AI requests for 28 dates. The backfill itself is not built, because that is weeks of the free quota.
- New column `day_records.published_at`. Tests changed on purpose: the 9 AM and midnight rules in `test_daily.py` and `test_days.py`, the time of date-only notices in `test_official.py` and `test_southern_railway.py`, and the overlap of the news searches (30 hours, was 24) in `test_transit.py`.

### 23.00 Part B1: categories and keywords, 30 Dec 2026

- New page **Categories & Keywords** (last in the menu). Staff can add, rename, hide and reorder categories and subcategories, and add, edit, switch off and delete keywords. A default can be hidden or switched off, never lost; **Restore defaults** brings them back. Every change is in the history and can be undone.
- Main categories are now called **Road, Bus, Metro, Suburban train**. The IDs did not change (`general` is still the ID of Road). All ten former "General" subcategories are road problems, so none had to move.
- **Uncategorised** holds problems that fit nowhere. Trouble with autos and cabs goes there with the tag `auto-cab`. A problem without a known place is still not shown; that is Part B3.
- A new keyword is **tested on the stored posts of the last 7 days** before it is saved: the number of matches, 10 examples, and a warning when it is very common.
- Keywords are used in two places: extra news searches (at most `KEYWORD_SEARCHES`, 4 per fetch, 6 words each; words that do not fit are named on the page), and suggesting the category. The standard searches are fixed. A keyword added by staff wins over the built-in rules; a default one that is off is hidden from those rules. YouTube, Mastodon and the other sources use the words to choose posts, not to search.
- When the AI and the keywords disagree, the AI's choice stays and the incident goes to the review queue with both readings. On 31 stored news incidents this would have marked 3.
- **Apply to stored posts** counts first, then marks incidents for a person and sends unused posts back to the AI (at most 50 posts, 5 requests). It never changes a reviewer's decision.
- **Category bar:** the preview was accepted. The bar with icons and counts is now the normal look on Overview, Live Map, 3D Density Map, Incidents and Analytics; the preview address is gone. The map markers and the legend stay as they were: coloured by severity, with a white icon.
- Tables: `tax_mains`, `tax_subs`, `tax_keywords`, `tax_history`; new column `incidents.tags`. Code: `categories.py`; tests: `test_categories.py`.
- Test changed on purpose: `test_taxonomy.py` expected a problem that fits no category to be thrown away; it is now kept as Uncategorised.

### 23.0a The site did not open in a seventh tab, 30 Dec 2026

- A browser allows six open connections to one site. Every dashboard tab kept one for live updates, also in the background, so with six tabs open the next tab or a refresh waited for ever while the server was fine. Now only the tab on screen keeps the live connection; a hidden tab closes it and loads the changes when it is shown again. The same on the classic map.
- `start.bat` does not open a browser tab when `NO_BROWSER` is set.

### 23.0 Before the CUMTA review, 30 Dec 2026

- **Hover card** (`b7bf577`): the card over a map marker stays while the mouse is on the marker or the card, lists every problem on the same spot and opens the details. The same on the 2D, 3D and classic maps.
- **New boundary:** the file supplied by the project team replaces the traced line (stated 5,904 sq km, measured 5,938). Places inside the city corporation always count as inside. Overview shows the label from `/api/boundary`.

**Repair (`d0ff8ac`):** `repair_review.py` lists corrections found before the review. It only shows them unless `--apply` is given, makes a backup first, and `--undo` takes them back. 10 changes were applied: 4 duplicates merged, 4 wrong incidents rejected, 2 corrected.

**Stricter checking (`3935a97`):** every incident is checked at least once ("Not checked yet" until then). `publishers.py` counts publishers, not links: copies, YouTube and Google News itself are not a second source. "Reported by N publishers" is shown beside the verdict.

**When, where, why (`22135a8` and the commit after it):**

- `articles.py` reads the start of an article through the publisher's own feed (table `article_extracts`: link, status and a short extract). Google News links are not opened, because Google's robots.txt forbids it. `robots.txt` is asked for with our own name; before, newspapers refused Python's default name and that was read as "not allowed".
- `details.py` (table `incident_details`) keeps the road, junction, landmark, cause and time only when the words are in a report. A position is used only when OpenStreetMap has that name inside the stated area (`osm_names` keeps the answers). Labels: Exact point, On this road, Near this landmark, Area only. Area only is a dashed circle. When only GST Road, OMR, ECR or a similar long road is named, there is no pin, and the incident is left out of areas and heat maps.
- Descriptions in English and Tamil are written for incidents on today's page, 4 per AI request and at most 12 requests a day, and only again when the reports change. Code checks them: same numbers and names in both languages, no number, name or clock time that is not in a report, one sentence when there is only a headline. A description that fails is not shown; the reason is in `incident_details.note`.
- `repeated.py`, `GET /api/repeated`: the same kind of problem at the same place on different days. A closure or cancellation that goes on is one event. Overview and Briefing show the same list.
- "Open in Maps" in the panel, case file, hover card and table, only when the position is confirmed: a point sent with the report, or a named junction, station or landmark that OpenStreetMap has. An area or a road has no link. "Copy for WhatsApp" and "Copy today's list" only copy text.

**Descriptions for the last three days:** Google News links are still not opened. `articles.py` finds the same article in the sitemap the paper itself publishes for that day (DT Next, Daily Thanthi, Dinamalar, Dinakaran, News18 Tamil, Times Now Tamil, News Today) and accepts a page only when its headline is the headline of the report; robots.txt is respected. A refused description gets one second try that says why it was refused. Railway records are turned into sentences by code, without AI (`details.railway_text`). After reading the articles, 18 descriptions of 28 to 30 December were corrected by hand; `incident_details.note` says so.

**Automatic rejection:** a request ("Resume AC train services, commuters tell Southern Railway") is no longer read as proof that the service runs, and one source alone no longer rejects an incident. Two incidents were hidden by this mistake; #333 and #336 are now merged into #351, the stopped Central to Arakkonam AC train.

**Go back to the database of the review:** stop the server, delete `pulse/pulse.db-wal` and `pulse/pulse.db-shm` if they exist, copy `pulse/backups/before_review.db` over `pulse/pulse.db`, start the server.

### 23.1 After the first real 9 AM fetch, 30 Dec 2026 (`c2d586c`)

The fetch at 09:00 brought 198 posts (102 news, 84 YouTube, 12 railway) and showed faults that the tests had not.

**Fetching**
- The fetch was not marked as done. The 30-day clean-up of YouTube texts crashed on the collectors' database connection, which returns plain rows. The time is now saved first, the clean-up works on any connection, and a failed clean-up is only logged.
- The crash also left the database locked for later jobs. The connection is now always closed.
- The 15-minute retry was skipped after the laptop woke up, because it was more than a second late. It now runs however late it is.

**Incidents**
- One bus crash at Sriperumbudur had become about 14 incidents. Later news of the same crash now joins it for 48 hours (`story.py`, new).
- Comments under a video follow the incident of that video and count together as one source, not as many witnesses.
- A crash is listed on its own day only. Comments no longer add a day or make an incident look recent.
- `review.join_duplicates` (new) joins stored duplicates at start and logs each one. A join is also written into closed dates as a correction.
- "Kancheepuram" as a district is replaced by the exact town when a later report names it.

**AI answers**
- The AI sometimes gave one post the answer of another: a train cancellation was filed as a crash. Such answers are found by their quotes and asked again once.
- An answer with a post number that does not exist is ignored.

**Dates and routing**
- "15 days in January" was read as 15 January. A month without a day now waits for a person.
- Marina beach goes to GCC again (150 m tolerance at the city line). `settle_area` can now also turn "Local authority" back into GCC or GCTP.

**Repairs to the stored data** (after a backup, `pulse_2026-12-30_before_repair.db`)
- 14 duplicates joined; 2 posts read again (the train cancellation is now a train incident at Arakkonam, the other was no incident); 1 wrong incident rejected; wrong quotes removed from 13 reports; the Tiruttani notice moved to review; 6 authorities corrected; 29 December closed.

**Tests and guide:** `test_events.py` added (27 scripts). This guide was then checked against the code: the number of places, the fusion rules, the table columns and the troubleshooting list were out of date, and sections 23.13 and 24 are new.

### 23.2 The whole metropolitan area, Phase 6, 30 Dec 2026 (`27d8ae2`, `3daf52e`, `6e509c3`)

**Boundary**
- `tools/trace_cma.py` traces the boundary from the CMDA map and saves nothing until every check passes. The owner accepted the one failed check (99.5% of the city corporation inside), so it got the switch `--accept-city-gap`.
- One file, `data/cma_boundary.geojson`, now serves the 2D, 3D and classic maps, place search, collection and live traffic. `data/gcc_boundary.geojson` only decides who is responsible. The old boundary in the dashboard code was removed.

**Places and posts**
- 51 more places, mostly towns outside the city (142 in all). No bulk import of villages, by the owner's choice.
- Four news searches for the towns, about 15 headlines a day after filtering; the first run looks back 2 days.
- Place search covers the whole area. Names that other towns share (Anna Nagar, KK Nagar and others) need a second clue. Posts from elsewhere are rejected as "Outside the CMA".
- News checks for places more than 30 km from the city search without the word "Chennai".
- The Sriperumbudur bus crash had been pinned near Porur, 24 km away, by the old city-only search. 53 stored incidents were corrected: 4 positions and 52 authorities.
- Tamil names ending in -பாக்கம் no longer match each other by mistake; the spelling "Kanchipuram" is recognised.

**Dashboard**
- The maps open on the whole area, can zoom out further and have a City button. The header says "Chennai Metropolitan Area".
- Ward lookup says "Ward data not available here" outside the city instead of showing an error.
- Live traffic is read in two parts, because TomTom allows 10,000 sq km a request. A jam on the seam is shown once, and the caption is asked for only once.
- The report form refuses a station outside the area and says so.
- On phones, the classic map stacks the list under the map and the map's search box is narrower.

### 23.3 Preparing for a server, Phase 8, 30 Dec 2026 (`2173344`, `1e5cee6`)
- Host, port, database path and allowed web addresses are settings (`settings.py`, `serve.py`). On a host other than this computer, the server refuses to start without `REVIEW_KEY` and `SYNC_KEY`. `start.bat` works as before.
- Changes sent from another website are refused.
- The simulated STOP reply was the one change that asked for no key; it does now. The dashboard and the review page ask for the key when the server needs one.
- `/healthz`, a Dockerfile, `.dockerignore`, `DEPLOY.md`, a daily backup (7 kept) and a lock that allows one process only. Nothing was deployed.
- The demo package includes the new modules and tables, and TomTom data is removed from its copy.
- Fixed: the TomTom clean-up stopped on merged incidents; the classic map broke on problems without a position.

### 23.4 Upcoming closures and cancellations, Phase 7, 30 Dec 2026 (`12b5011`)
- Notices about a coming day were rejected or shown as planned incidents. They now have their own list, sources, history and review step (`planned.py`), and become incidents only when that day's reports say so.
- "Upcoming" appears on Overview and Briefing; an incident that was announced shows its earlier changes; the review page can set a date, cancel or dismiss.
- A train cancelled for a coming day goes to Upcoming too.
- "Reopens on 5 January" is read as the end of a closure, not its start. A weekday written on that same weekday is not guessed.
- Fixed: "2 January 2027" was read as 20 January.

### 23.5 Daily records and Sync now, Phase 5, 30 Dec 2026 (`5c500e6`)
- One record for every Chennai date (`days.py`), rebuilt from saved reports for earlier dates and marked as rebuilt.
- A date bar with previous, next, Today and a calendar on every page. The date is part of the page address. Future dates are refused.
- States New, Continuing day N and Resolved. A date closes after the next 9 AM fetch has been read; later changes are marked "Added later" or logged as corrections.
- "Not recorded" and "Not fetched yet" replace a false 0. Charts show a dash for days that were not recorded.
- Missed fetches are caught up, and posts of the missed days (up to 7) are read.
- Sync now: at most every 10 minutes and 6 times a day, with progress for each source. It never closes a date.
- CSV export follows the chosen date and has new columns (kind, scope, route, stops, dates, state). Briefing says that sudden increases are only watched live.
- RailRadar is asked at most once in 8 hours, to stay inside its free plan.

### 23.6 Bus, metro and suburban problems, Phase 4, 30 Dec 2026 (`3d2c618`, `caf8a87`)
- These posts were collected and then lost, mostly for having no single place. They now belong to a stop, line, route or the whole network (`transit.py`, `data/transit_lines.json` built by `tools/build_transit_lines.py`).
- The map highlights the line. No pin is made up for a problem without one place.
- "Service complaint" for continuing problems such as too few buses, kept for 7 days.
- Dates are read from English and Tamil text. Seven more news searches, and more Tamil bus words.
- "Report a problem" form in English and Tamil. "Sources read" is shown with the results.
- Railway records: one incident per train and date, labelled "Railway record via RailRadar". Long-distance trains only on request.
- Posts are read up to 7 days back instead of 48 hours.
- Then fixed: posts wait when the free AI limit is used up, instead of being judged by keyword rules; a stopped train is not a metro station problem; "Sunday" counts from the posting day; "Chennai to Arakkonam" means Chennai Central.

### 23.7 Four main categories, Phase 3, 30 Dec 2026 (`2eed91e`)
- 33 subcategories under General Issues, MTC Bus, Metro and Suburban Train (`taxonomy.py`), instead of 11 categories in 6 groups. The old name is kept inside for internal rules.
- One shared filter with counts on every page, kept in the page address.
- The AI chooses the subcategory, fixed rules correct it, and unclear ones go to review.
- Different main categories never merge; likely cause and effect are linked as Related.
- Stored incidents were sorted by rules only, without using the AI.
- The limit of 16 shown incidents was removed, so counts match the list and the CSV.

### 23.8 TomTom live only, Phase 2, 30 Dec 2026 (`e45d314`)
- TomTom's terms forbid storing its results. No collector, table, log, AI prompt, export or snapshot receives them any more.
- "Show feed-only" became a **Live traffic** switch, off by default, read every 15 minutes while a map is visible, at most 80 requests a day.
- TomTom no longer affects verification, severity or the assessment. Speed appears only under "Right now at this spot".
- `purge_tomtom.py` can remove the old records (only with `--delete`). The owner chose not to run it yet.
- `retention.py` removes YouTube titles, comments and author references after 30 days; our record and the link stay.
- Tests that let TomTom confirm an incident were removed on purpose.

### 23.9 Trust fixes, Phase 1, 30 Dec 2026 (`88bb91c`)
- A typed report is always a citizen's word. It can no longer pose as official or confirm another report. Published news can confirm it.
- The made-up agency advisory needs `ALLOW_SIMULATED=1` and is labelled "Simulated".
- Empty or over-long text is refused; 5 reports in 10 minutes for each sender; no address is stored.
- Four typed test reports are kept, marked as tests and not counted.
- Closures, diversions and road works stay until they reopen, their end date passes or a reviewer closes them; after 7 days without a word they need a check. Other problems fade only if a fetch ran since.
- Only the official collector can mark an item official.
- The second AI look also covers waterlogging, accidents and road damage, at most 20 extra calls per fetch.
- The header shows when a source last answered. A fetch in which nothing answered does not count.
- The header no longer overlaps on phones, the gap above the Overview map is gone, and the map redraws when its box changes size.
- Some cases in `test_pipeline.py` changed on purpose, because the rules changed.

### 23.10 29 December 2026

**Chennai One text style (`2933864`)**
- Inter for text and an extra-bold sans font for titles and big numbers, on the dashboard and the older pages. Before this, Inter was named but never applied.
- Colours, wording, icons and the order of menus and buttons did not change. The layout was compared before and after on 14 pages, at computer and phone width.

**Cross-checking by time, links, chosen channels (`42692b8`)**
- Outside evidence counts only if it is from around the time of the report. Every incident has a "time" claim.
- Rainfall is read for the 6 hours before the first report, not for the current moment, and the rain check is shown for all incidents.
- Headlines from 7 TV channels are a new evidence source. News searches use chosen Chennai outlets and leave out the one that reported the incident.
- A jam or rainfall can no longer confirm a different problem. Two wrongly "corroborated" incidents (T Nagar waterlogging, Tambaram derailment) went back to "unverified".
- YouTube reports come from five channels only: Puthiya Thalaimurai TV, Polimer News, Thanthi TV, News7 Tamil and Sun News. News18 Tamil Nadu and ABP Nadu only verify. Keyword search over all of YouTube is off.
- First-reported and latest times on every incident; a time and "Open source" link on sources, evidence and verification.
- Fixed: one quote was repeated under several sources; news items now name their outlet; the more severe of two pins at one spot is on top.

**Fixes from the first full daily fetch**
- `a16f482`: the dashboard went blank while a new incident waited for its verdict. Real CMRL and Southern Railway notices are no longer labelled "simulated". An earlier post read later moves the start time back. Tamil names ending in -ம் match with case endings.
- `b42dd76`: none of the 34 Tamil place names could match exactly; they do now, with case endings. "Thillai Ganga Nagar" is no longer read as "Anna Nagar". A person's report is no longer buried in a sensor jam. Posts read late no longer join incidents that began later.
- `9934869`: 349 of 380 waiting news posts carried a long hidden link, which made the AI text about three times larger and unrelated headlines look alike. It is removed.

**Once-a-day fetching and better reading**
- `ca4fc78`: every source once a day at 9 AM, `FETCH_MODE=live` for demos. Incidents stay 24 hours instead of 3. News searches look back 2 days instead of 1. A missed fetch runs at the next start. `fetch-now.bat` works from yesterday.
- `db5a150`: the AI is asked again about a closure or cancellation it dropped in a batch. YouTube search titles must name an actual problem. English "flyover closed" wording is recognised by the rules.
- `1161a54`: Chennai transport videos come first, political road shows are skipped, the place can come from the description, and 50 instead of 15 videos are looked at for the same quota.
- `58c138a`: Southern Railway line-block notices, news about suburban (EMU) trains and a wider station filter. The label of official sources names CMRL, MTC and Southern Railway.
- `42efb5a`: Tamil posts about closed roads and flyovers were dropped before the AI saw them.
- `9f318d4`: a read-only snapshot mode and a script that builds a package for Vercel. It was not put online.
- `a03f3f6`, `5490872`: this guide moved to the repository root and got its change history.

### 23.11 Key safety, 11 Dec 2026 (`c8f544e`)
- The YouTube key is sent in a header, and network errors are caught, so keys never reach the log.

### 23.12 The original build, 5 to 6 Nov 2026

**Reading and collecting**
- `7872764`: the working prototype: collectors, AI reading, incidents, claim-by-claim verification, live map, review queue, simulated citizen messages, analytics and the Tanglish benchmark.
- `c5da076`: Arctic Shift as a second route to Reddit.
- `21b5441`: Groq is the main model, Gemini only a safety net; its key moved from the address to a header.
- `658c50e`: real reports with spelling mistakes ("plot hole") are no longer dropped; 22 more places.
- `3ff1eb9`: The Hindu and Dinamani feeds and more news searches.
- `1a36aa4`: page for TV news channels.
- `1cca3be`: CMRL and MTC notices.
- `b551ff5`, `7e71e06`: Telegram channels from the settings, with a warning for a name that is not a channel username.
- `daa07d5`: Indian Railways through RailRadar.

**Severity, context and proof**
- `942a4e4`, `101c75e`: rain check, then also in the map's side panel.
- `9789508`: ward, zone and nearest road.
- `358e2d7`, `dc7406b`: six severity engines, then a compact box with the factors behind a toggle.
- `2126e3c`: official commitments page.
- `eb47e72`, `4855303`: review pins, then compact cards.
- `bc5a866`, `12cdfa1`: case file, best-evidence star, and rainfall as evidence for a rain cause as a fixed rule.

**Dashboard and look**
- `ea4c497`: the React dashboard on real data; all invented content of the design was removed.
- `c469d24`, `3eff3f5`, `0f75025`: 3D density map, then its animations and replay, then a Rotate button that always works.
- `943cc53`: an icon for the kind of problem on every marker.
- `91e4949`: the real Chennai boundary from OpenStreetMap (replaced by the metropolitan area in 23.2).
- `159948f`: links that can be shared, loading, empty and error states, keyboard use, messages and printing.
- `65072c8`: warm paper theme with serif titles, soon replaced by `3e0ae4d`, the auto-rickshaw yellow theme.
- `82f328b`: repeated titles and decorative icons removed.
- `01f7293`: newspaper-style layout, undone in `d169e40` at the owner's request.
- `9ae53c2`, `b4d4861`: at most 20, then 16 incidents shown (limit removed in 23.7); REAL and SIMULATED badges hidden.
- `25ef32d`, `681ab56`: evidence cards show the source only; the word "independent" removed from the pages.
- `a61e536`: no empty "Open source" link for reports without one.

**Guide**
- `92c839b`, `a8cccf4`: first version of this guide, then an update.

### 23.13 Every commit

All 66 commits up to this update of the guide, newest first.

| Commit | Time | Message |
|---|---|---|
| `c2d586c` | 30 Dec 2026 10:59 | fix: first real 9 AM fetch: it counts as done, one crash is one incident, mixed-up AI answers are asked again |
| `6e509c3` | 30 Dec 2026 08:34 | fix: classic map and search box fit a phone screen |
| `3daf52e` | 30 Dec 2026 08:33 | feat: the whole Chennai Metropolitan Area: one boundary for the maps, place search, collection and live traffic; town places and news searches; positions and authority outside the city corrected |
| `1e5cee6` | 30 Dec 2026 01:49 | docs: PROJECT_GUIDE.md covers Phases 1 to 8; classic map no longer breaks on problems without a position |
| `2173344` | 30 Dec 2026 01:46 | feat: server settings from the environment, keys required off this computer, healthz, daily backup, Dockerfile, DEPLOY.md; demo package without TomTom data |
| `12b5011` | 30 Dec 2026 01:42 | feat: upcoming closures and cancellations kept apart from incidents until a report of the day confirms them |
| `27d8ae2` | 30 Dec 2026 01:33 | feat: tool that traces the CMA boundary from the CMDA map; it saves nothing until every check passes |
| `5c500e6` | 30 Dec 2026 01:19 | feat: a record for every Chennai date, date bar on every page, 9 AM closing and catch-up, Sync now |
| `caf8a87` | 30 Dec 2026 01:07 | fix: posts wait when the free AI limit is used up; a stopped train is not a metro station problem; Sunday means the posting day |
| `3d2c618` | 30 Dec 2026 01:05 | feat: bus, metro and suburban problems by line, route or network, service complaints, dated notices, Report a problem form |
| `2eed91e` | 30 Dec 2026 00:45 | feat: four main categories with 33 subcategories, one shared filter with counts on every page |
| `e45d314` | 30 Dec 2026 00:24 | feat: TomTom is live view only and never stored; YouTube texts are removed after 30 days |
| `88bb91c` | 30 Dec 2026 00:18 | fix: typed reports can no longer pose as official or verify themselves; closures stay open; real last-fetch time |
| `5490872` | 29 Dec 2026 23:10 | docs: bring PROJECT_GUIDE.md up to date and add the full change history |
| `2933864` | 29 Dec 2026 23:05 | style: use Chennai One's text style across the UI |
| `42692b8` | 29 Dec 2026 17:06 | feat: cross-check every incident by time, link every source, use the chosen YouTube channels and Chennai outlets |
| `a16f482` | 29 Dec 2026 16:35 | fix: dashboard no longer goes blank while a new incident waits for verification |
| `b42dd76` | 29 Dec 2026 16:31 | fix: Tamil place names now match, and people's reports are not buried in sensor jams |
| `9934869` | 29 Dec 2026 16:27 | fix: strip Google News link markup before the AI and the copy check |
| `ca4fc78` | 29 Dec 2026 15:58 | feat: fetch every source once a day at 9 AM (FETCH_MODE=live for demos), keep incidents 24 hours, catch up from yesterday |
| `db5a150` | 29 Dec 2026 15:42 | fix: ask the AI again about closures and cancellations it drops in a batch; stricter YouTube search titles |
| `1161a54` | 29 Dec 2026 15:36 | fix: YouTube picks Chennai transport videos first, skips road shows, and reads the place from the description |
| `58c138a` | 29 Dec 2026 14:59 | feat: suburban trains from Southern Railway notices, EMU news and wider station filter; correct the official-source label |
| `42efb5a` | 29 Dec 2026 14:20 | fix: read Tamil road and flyover closure posts (they were dropped before the AI saw them) |
| `a03f3f6` | 29 Dec 2026 12:48 | docs: move PROJECT_GUIDE.md to the repository root |
| `9f318d4` | 29 Dec 2026 12:17 | feat: read-only hosted demo mode and a script that builds the Vercel package (snapshot, frozen clock, saved rain/speed/road lookups) |
| `c8f544e` | 11 Dec 2026 12:45 | fix: send the YouTube key in a header and catch network errors so keys never reach the log |
| `a8cccf4` | 06 Nov 2026 10:48 | Update PROJECT_GUIDE.md: what we use at a glance, case file, 3D map, rain evidence, railways, fresh function tables |
| `daa07d5` | 06 Nov 2026 10:34 | Indian Railways via RailRadar: cancelled/diverted/rescheduled and badly delayed trains at Chennai stations as train_disruption incidents (needs RAILRADAR_API_KEY) |
| `12cdfa1` | 06 Nov 2026 10:26 | Rain-cause claim is supported by recorded rainfall as a fixed rule (no AI judge needed) |
| `bc5a866` | 06 Nov 2026 10:19 | Case file for pins: claim-by-claim verification, evidence, live context, timeline; rainfall as verification evidence for rain/water causes; best-evidence star |
| `4855303` | 06 Nov 2026 10:10 | Review pins: compact cards (grouped source chips, one rain/road line) |
| `0f75025` | 06 Nov 2026 09:42 | 3D map: Rotate button always works (even with reduced motion), clearer label, slightly faster |
| `3eff3f5` | 06 Nov 2026 09:39 | 3D map: rising columns, pulsing hottest areas with ping badges, fly-in and auto-rotate, replay over time, richer colours and sky |
| `92c839b` | 06 Nov 2026 09:31 | Add PROJECT_GUIDE.md: full A to Z project documentation |
| `7e71e06` | 06 Nov 2026 09:26 | Telegram: warn when a channel name is not a username |
| `b551ff5` | 06 Nov 2026 09:22 | Telegram: channels from TG_CHANNELS in .env, mobility + 3-day filter, per-channel error handling |
| `dc7406b` | 06 Nov 2026 09:19 | Severity assessment box: compact summary, factors behind a toggle |
| `1cca3be` | 06 Nov 2026 09:12 | Official notices: CMRL press releases and MTC news/notices collectors (real pages, 45-day window, MTC intermediate cert) |
| `a61e536` | 06 Nov 2026 08:43 | No empty Open source link for reports without a URL |
| `eb47e72` | 06 Nov 2026 08:32 | Review pins: permanent numbered markers and always-visible label cards (sources, rain meter, GPS/road, assessment) |
| `358e2d7` | 06 Nov 2026 08:23 | Category-specific severity assessment: 6 engines, unknown factors, separate confidence, live TomTom flow and rain |
| `1a36aa4` | 06 Nov 2026 06:55 | News channels page: TV channel headlines collected through the YouTube API |
| `3ff1eb9` | 06 Nov 2026 06:50 | News: The Hindu Chennai and Dinamani Chennai feeds, more Google News queries (Tamil, roads, transit, DT Next) |
| `9789508` | 06 Nov 2026 06:41 | Ward, zone and nearest road from GCC road GIS |
| `101c75e` | 06 Nov 2026 06:37 | Rain check also in the map side panel |
| `942a4e4` | 06 Nov 2026 06:31 | Rain check for waterlogging incidents (Open-Meteo) |
| `2126e3c` | 06 Nov 2026 06:23 | Official Commitments page works: finds promises in news, manual entry, links to nearby incidents |
| `681ab56` | 06 Nov 2026 05:15 | Remove "independent" wording from the dashboard |
| `25ef32d` | 06 Nov 2026 05:13 | Evidence cards show the source only |
| `b4d4861` | 06 Nov 2026 04:51 | Show at most 16 incidents instead of 20 |
| `9ae53c2` | 06 Nov 2026 04:50 | Show at most 20 incidents and hide the SIMULATED badge |
| `d169e40` | 06 Nov 2026 03:41 | Revert "Rework the layout so it no longer looks like a generated admin template" |
| `01f7293` | 06 Nov 2026 03:39 | Rework the layout so it no longer looks like a generated admin template |
| `159948f` | 06 Nov 2026 03:33 | Usability pass: shareable links, loading/empty/error states, keyboard, toasts, print |
| `91e4949` | 06 Nov 2026 03:10 | Use the real Chennai boundary from OpenStreetMap on the map |
| `3e0ae4d` | 06 Nov 2026 03:04 | Brighter, cleaner colour theme with an auto-rickshaw yellow accent |
| `82f328b` | 06 Nov 2026 02:57 | Remove repeated titles and the generated-looking boilerplate |
| `65072c8` | 06 Nov 2026 02:51 | New visual theme: editorial, not generic dashboard |
| `658c50e` | 06 Nov 2026 01:49 | Stop dropping real reports that misspell words ("plot hole") |
| `943cc53` | 06 Nov 2026 01:35 | Show the kind of problem on every map marker |
| `c469d24` | 06 Nov 2026 01:22 | Add a 3D density map and make the dashboard look less generated |
| `ea4c497` | 06 Nov 2026 01:13 | Add the new React dashboard UI, wired to the real backend |
| `21b5441` | 06 Nov 2026 00:35 | Keep Groq as the main LLM; Gemini only as a safety net |
| `c5da076` | 06 Nov 2026 00:00 | Add Arctic Shift as a second route to Reddit posts |
| `7872764` | 05 Nov 2026 23:54 | Chennai Mobility Pulse: snapshot of the working prototype |

## 24. Where things stand now

Read from the running system on 30 Dec 2026, late morning.

### The eight phases
| Phase | What | State |
|---|---|---|
| 1 | Trust fixes | Done |
| 2 | TomTom live only | Done. Old records still stored, waiting for the owner |
| 3 | Four main categories | Done |
| 4 | Bus, metro and suburban problems | Done |
| 5 | Daily records, Sync now | Done. The first real Sync now ran at 11:04: 28 posts, 2 new incidents |
| 6 | Metropolitan area | Done. One boundary check accepted by the owner |
| 7 | Upcoming notices | Done |
| 8 | Ready for a server | Done, but the Docker image was never built and nothing is online |

### What is stored
| Source | Posts |
|---|---|
| News and TV headlines | 744 |
| Old TomTom records (hidden) | 717 |
| YouTube comments | 125 |
| Mastodon | 118 |
| Railway records | 43 |
| Official notices | 19 |
| Typed test reports | 4 |
| **Total** | **1770** |

### The daily records
Each cell shows incidents + service complaints.

| Date | State | General | MTC Bus | Metro | Suburban |
|---|---|---|---|---|---|
| 2026-12-30 | open | 4 + 0 | 0 + 2 | 0 + 0 | 5 + 1 |
| 2026-12-29 | final | 9 + 0 | 0 + 2 | 0 + 0 | 7 + 1 |
| 2026-12-28 | final | 6 + 0 | 3 + 1 | 0 + 0 | 4 + 2 |
| 2026-12-27 | final | 0 + 0 | 0 + 1 | 0 + 0 | 3 + 2 |
| 2026-12-26 | final | 0 + 0 | 0 + 1 | 0 + 0 | 4 + 1 |
| 2026-12-25 | final | 0 + 0 | 0 + 0 | 1 + 0 | 0 + 1 |
| 2026-12-24 | final | 0 + 0 | 0 + 0 | 0 + 0 | 2 + 1 |
| 2026-12-23 | final | 0 + 0 | 0 + 0 | 0 + 0 | 0 + 1 |

Dates up to 29 December were rebuilt from saved reports, because daily records began on 30 December. The earlier ones hold less than a normal day.

### Known problems
- Incident #338 is the Sriperumbudur bus crash a second time. It is under MTC Bus because the TV channel's own title says "MTC Bus", and main categories are never merged automatically. A person can settle it on the review page.
- The Reddit archive did not answer on 30 December, in the 9 AM fetch or in the later sync.
- The fetch of 31 December, 6 AM, will be the first real one with the 6 AM cycle (23.000).

### Waiting for a decision
- The names of the responsible authorities outside Chennai city (CUMTA).
- Whether to delete the old TomTom records, and then the backups that hold them.
- An official boundary file, if CMDA provides one.

### Not tested
- The Docker image, because Docker is not installed on the development computer.
