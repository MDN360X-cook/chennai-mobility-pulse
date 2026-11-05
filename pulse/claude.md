# Chennai Mobility Pulse - Full Project Handoff

Read this file first. It contains everything about the project: goal, architecture, files, current state,
what was done, known problems, and what to do next. The owner (Joel) writes in terse, typo-prone shorthand and
expects finished work without a lot of questions.

------------------------------------------------------------------------------------------------------------
## 1. Goal

Hackathon: Problem Statement 5, "Citizen Mobility Intelligence - Listen to the City" (Chennai).

Build an AI platform that:
1. Automatically collects public posts about Chennai transport problems (accidents, traffic jams, waterlogging,
   road blocks, bus/metro issues).
2. Uses an LLM to classify issue type, location, time and severity.
3. Merges duplicate reports into one incident.
4. Verifies each incident against other sources.
5. Shows incidents on a live map.

Hard constraints given by the owner:
- Everything must run on FREE tiers only.
- Collection must be fully AUTOMATIC (no manual capture).
- Cannot scrape Instagram / Facebook / X (terms of service). Cannot ask the organisers (mid-hackathon).
- Verification must be pluggable: only a few sources exist now, more will be added later.
- Planning documents should be plain TXT (owner converts to PDF himself).

Flow the owner wants: someone posts about an accident (e.g. r/Chennai) -> collector fetches it -> LLM reads it ->
system verifies it against other platforms/sources -> incident appears or updates on the live map.

------------------------------------------------------------------------------------------------------------
## 2. Current location of the code

Owner's machine (Windows, PowerShell, VS Code):
- Project root: `D:\cumat\chennai_mobility_pulse\`
- App folder:   `D:\cumat\chennai_mobility_pulse\pulse\`  (all code and `.env` live here)
- Virtualenv:   `D:\cumat\chennai_mobility_pulse\venv\`  (one level ABOVE `pulse`)
- Python 3.14.3

Run it:
```
cd D:\cumat\chennai_mobility_pulse
venv\Scripts\activate
cd pulse
uvicorn app:app --port 8000
```
(from inside `pulse`, activate with `..\venv\Scripts\activate`)
Open http://localhost:8000 (map) and http://localhost:8000/data (data table).

If `pip install -r requirements.txt` fails on Python 3.14, use Python 3.12 or 3.13.

------------------------------------------------------------------------------------------------------------
## 3. Architecture

collect -> prefilter -> LLM extraction (batch of 10, JSON) -> gazetteer geocoding -> incident fusion ->
verification (pluggable evidence sources + LLM judge) -> severity score -> live map (Server-Sent Events).

Single process: `uvicorn app:app` starts the web server, the pipeline worker thread and the collectors
(APScheduler background jobs).

### LLM chain (free)
Gemini (free) -> Groq (free) -> rule-based regex fallback. Responses cached in SQLite by prompt hash.
Any service whose key is empty is skipped.
CURRENT SETUP: Gemini is NOT used (owner doesn't need it; it returned 404 for model `gemini-2.5-flash-lite`).
Groq model `llama-3.1-8b-instant` + keyword-rule fallback are the active path.

### Collectors (collectors.py), all free and ToS-compliant
| Job | Interval | Notes |
|---|---|---|
| poll_tomtom | 10 min | TomTom Traffic Incident Details API (free key, 2,500 non-tile requests/day). Rows bypass the LLM and are auto-marked corroborated (confidence 0.9). Returned +252 then +42 incidents around Chennai. |
| poll_tg_web | 5 min | Public Telegram channels via `https://t.me/s/<channel>`. `TG_CHANNELS = []` is EMPTY - owner must fill. |
| poll_rss | 10 min | Google News RSS (English + Tamil), fetches article text with trafilatura only for mobility headlines. |
| poll_official | 30 min | Official sites, respects robots.txt. `OFFICIAL_PAGES` dict is EMPTY - owner must fill. |
| poll_reddit | 15 min | Reddit RSS (`/r/Chennai/new/.rss` + search RSS). Currently returns HTTP 429 every time (rate-limited/blocked). Reddit RSS access ends 13 Nov 2026 anyway; code skips after that date. |
| poll_bluesky | 10 min | Needs BSKY_HANDLE + BSKY_APP_PASSWORD (not set). |
| poll_mastodon | 10 min | Public hashtag timelines. Worked (+118 first run). |
| find_yt_videos / poll_yt_comments | 60 / 10 min | Needs YT_API_KEY (not set). |
Author IDs are hashed (never store raw handles).

Not used and why: X API (no free tier), Instagram/Facebook (app review + ToS), Reddit official API (new access
closed 31 Oct 2026), Google Custom Search (closed to new customers).

### Verification (pipeline.py)
`EvidenceSource` base class; `SOURCES = [LocalCorpus(), TomTomNearby(), NewsSearch()]` is the extension point -
add a new platform by subclassing `EvidenceSource` and appending to `SOURCES`.
- LocalCorpus: posts from OTHER platforms in last 2 h (excludes only the first-reporting platform).
- TomTomNearby: TomTom incident within ~1.5 km => corroborated, confidence 0.8.
- NewsSearch: Google News RSS for the place/issue.
- No evidence => "unverified". Otherwise an LLM judge decides corroborated / unverified / contradicted.
- Non-LLM fallback: corroborates if a non-news platform names the same place.
- `reverify_pending()` re-checks unverified incidents every 5 minutes.

### Fusion rules
Merge window 60 min; minimum radius 500 m (or the place's radius); categories must be compatible;
reports older than 3 h never create active incidents; "independent sources" = unique author hashes.
Active incidents = last_seen within ACTIVE_HOURS (3 h).

### Severity score
base(category) + 10*log2(1 + independent_sources) + flags (road_blocked +15, injury +15, vehicles_stuck +5)
+ 20 if corroborated - 15 if contradicted. Bands: Low <30, Medium 30-54, High 55-74, Critical >=75.

### Authority routing
GCTP (traffic/accident/road_blocked), GCC (waterlogging/road_damage/pedestrian), MTC (bus/overcrowding),
CMRL (metro).

### Geocoding
`gazetteer.csv` (~45 Chennai places: name, aliases separated by `|`, lat, lon, radius_m): exact alias match,
then rapidfuzz >= 88, then Nominatim fallback (1 req/s, cached in geo_cache). The two example posts
"Guindy ... Kathipara" placed at Kathipara vs Guindy and did NOT merge (different gazetteer places).

------------------------------------------------------------------------------------------------------------
## 4. Files in `pulse/`

| File | Purpose |
|---|---|
| `pipeline.py` | Core intelligence: db(), Gazetteer, llm_json(), EXTRACT_PROMPT, rule_extract(), EvidenceSource classes, JUDGE_PROMPT, verify(), rescore(), fuse(), process_batch(), reverify_pending(), run_forever(). |
| `app.py` | FastAPI. Starts pipeline thread + collectors on startup (`NO_COLLECTORS=1` disables collectors). Endpoints below. |
| `collectors.py` | All collectors + APScheduler (`start_background()`). |
| `index.html` | Leaflet live map. Severity-coloured markers (size by source count; solid border = corroborated, dashed = not), stats panel, incident feed, detail panel, test-report box, SSE live updates, link to /data. |
| `data.html` | NEW. Table of every report: time, platform, issue, place + coordinates, severity, verification + reason, post text + link, incident id + authority. Platform chips show "used in incidents / collected", search, filters, sortable columns, CSV download, auto-refresh every 10 s. |
| `gazetteer.csv` | Chennai places. |
| `requirements.txt` | fastapi, uvicorn, requests, feedparser, beautifulsoup4, trafilatura, apscheduler, python-dotenv, rapidfuzz. |
| `.env` | Owner's keys (see section 6). NEVER overwrite or commit. |
| `.env.example` | Template only. |
| `README.txt` | Run instructions. |
| `pulse.db` | SQLite DB (created at runtime; delete to reset). |

DB tables: raw_posts, incidents, incident_reports, llm_cache, geo_cache.

### API endpoints
- `GET /` map, `GET /data` data table page
- `GET /incidents` active incidents + counters
- `GET /events` Server-Sent Events stream (polls every 2 s)
- `GET /api/reports?limit=1000` one row per report joined with its incident, plus `by_platform` stats
- `POST /report` `{"text": "...", "source": "citizen"}` inserts a test/citizen post into the same pipeline

------------------------------------------------------------------------------------------------------------
## 5. What happened in this chat (chronological summary)

1. Owner shared a reference plan and the PS5 problem statement; asked how to improve and implement efficiently.
2. Required automatic collection from social media; clarified scraping X/Instagram/Facebook is not allowed.
3. Everything redone for FREE tier; plan delivered as TXT (`Chennai_Mobility_Pulse_Final_Plan.txt`).
   NOTE: that TXT is STALE - it does not mention TomTom, Mastodon, Reddit RSS, Telegram web, official sites
   or the verification layer. Updating it is a pending task.
4. Chose TomTom (also acts as ground truth for corroboration), Telegram web preview, Google News RSS, Mastodon,
   Bluesky, YouTube, Reddit RSS, official sites.
5. Built and tested the full pipeline offline (no keys, rule-based extractor): merge, cross-platform
   corroboration, TomTom confirmation, rejection of non-mobility and old posts, live SSE. Fixed a LocalCorpus
   bug (it excluded all sources; now excludes only the first-reporting platform).
6. Owner ran it locally. Fixed his setup mistakes (typo `python -- version`, wrong folder for requirements.txt,
   venv not active in new terminal, `uvicorn` not found).
7. TomTom key worked (252 incidents). Gemini returned 404; decided to drop Gemini and use Groq.
   (Earlier claim that Gemini keys must start with `AIza` was uncertain - the real cause was more likely the
   model name. Not important now since Gemini is unused.)
8. Map tiles showed "API KEY REQUIRED" because CARTO dark tiles now need a key. Fixed in index.html by switching
   to free OpenStreetMap tiles (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`) with a CSS invert filter
   (`.dark-tiles`) to keep the dark look.
9. Owner wanted to see where each incident happened and from which platform -> built `data.html`, `/data`,
   `/api/reports`, and a "Data table" link on the map.
10. Owner is moving the work to Claude Code in VS Code (Claude CLI was not installed yet; install via
    `npm install -g @anthropic-ai/claude-code`, then `claude` in the project folder).

------------------------------------------------------------------------------------------------------------
## 6. Keys / environment (`.env` in `pulse/`)

```
GEMINI_API_KEY=        # intentionally EMPTY (not used)
GEMINI_MODEL=gemini-2.5-flash-lite
GROQ_API_KEY=          # free from console.groq.com - owner should have this set
GROQ_MODEL=llama-3.1-8b-instant
TOMTOM_KEY=            # set, working
BSKY_HANDLE=           # empty
BSKY_APP_PASSWORD=     # empty
YT_API_KEY=            # empty
```
- Do NOT print, log or commit key values. A Gemini key and the TomTom key were leaked in screenshots/logs earlier;
  the owner was told to regenerate them after the event.
- IMPORTANT: do not run `copy .env.example .env` - it overwrites the real `.env` and wipes the keys. This almost
  happened once. Never touch `.env` unless asked.
- The server reads `.env` only at startup: restart after any change.

------------------------------------------------------------------------------------------------------------
## 7. Current state (last observed)

- Server runs clean. Groq/Gemini errors: none observed after Gemini was dropped (log is quiet because few
  posts needed LLM extraction).
- Map shows ~98 active incidents, nearly ALL from TomTom (auto-corroborated, mostly High severity), so the map
  looks crowded and "everything is corroborated". The social-media flow is the part to showcase.
- Reddit: 429 on every poll.  Telegram/official: +0 (not configured).  Mastodon/news: collecting.
- Test box on the map works (uses POST /report).
- Not tested end-to-end: real Groq extraction on live posts, browser rendering of data.html (only API tested).

------------------------------------------------------------------------------------------------------------
## 8. Known issues and risks

1. TomTom floods the map with corroborated incidents -> hides the social-post verification story.
2. Reddit 429 and the 13 Nov 2026 cutoff -> do not depend on Reddit for the final demo.
3. TG_CHANNELS and OFFICIAL_PAGES are empty -> those sources collect nothing.
4. Gazetteer is approximate (~45 places); coordinates should be checked for places used in the demo.
5. Groq free-tier rate limits: on 429 the pipeline falls back to keyword rules.
6. Reports about neighbouring places (e.g. Guindy vs Kathipara) do not merge if the geocoded places differ.
7. Python 3.14 is very new; some packages may fail to install.
8. TomTom coverage and categories for Chennai are not fully verified (flooding reports may be sparse).

------------------------------------------------------------------------------------------------------------
## 9. Next steps (suggested order)

1. Add a map filter/toggle: "Social posts only" vs "TomTom" layer, so the demo shows posts -> LLM -> verification.
   Possibly color or hide TomTom-only incidents by default; show a platform badge on each incident.
2. Fill `TG_CHANNELS` (public Chennai traffic/news Telegram channels) and optionally `OFFICIAL_PAGES`
   (Greater Chennai Traffic Police, CMRL, MTC, GCC pages).
3. Confirm Groq works on live posts (watch the log for `pipeline incident N <place> -> ...` lines and any
   `groq failed` errors).
4. Fix or replace the Reddit collector (custom User-Agent, or drop it); keep the test box as the live demo path.
5. Review/extend `gazetteer.csv` with places for the demo.
6. Rewrite `Chennai_Mobility_Pulse_Final_Plan.txt` (plain TXT) to match this architecture (TomTom, Telegram web,
   Mastodon, Reddit RSS, official sites, verification layer, /data page, free-tier limits, demo script).
7. Prepare the demo script: type 2-3 related posts in the test box -> merge -> verification detail panel ->
   /data page showing platform per report.
8. Regenerate leaked API keys after the hackathon.

------------------------------------------------------------------------------------------------------------
## 10. Prior-work positioning (for the pitch)

D'Andrea et al. 2015 (Twitter traffic detection), TRB 2018 Chennai/Bangalore, IIT-Hyderabad L-TWITS 2020,
Mumbai 2018 location extraction, Greater Chennai Corporation "Citizen 360". Differentiators: fully automatic,
free-tier, multi-source fusion, explicit verification layer with reasons, authority routing, live map.

------------------------------------------------------------------------------------------------------------
## 11. Working rules for the assistant

- Make changes directly in the files; keep answers short; give finished results.
- Do not modify `.env`. Do not print keys.
- Test locally with `NO_COLLECTORS=1` and a fresh `pulse.db` (delete it afterwards).
- Keep everything free-tier and ToS-compliant (no scraping X/Instagram/Facebook).
- Plan/spec documents: plain TXT.
