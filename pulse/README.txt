CHENNAI MOBILITY PULSE - RUNNING THE PROJECT (FREE STACK)

FILES
  collectors.py   fetches posts automatically (Reddit RSS, TomTom, Telegram, news, official sites,
                  Bluesky, Mastodon, YouTube) into pulse.db
  pipeline.py     LLM extraction -> location -> incident merging -> VERIFICATION -> severity
  app.py          API + live map (Server-Sent Events), runs collectors + pipeline in one process
  index.html      the live map dashboard
  test_arctic.py  offline test of the Arctic Shift Reddit-archive collector (python test_arctic.py)
  gazetteer.csv   Chennai places with aliases, coordinates and radius (add more rows any time)

SETUP
  1. pip install -r requirements.txt
  2. copy .env.example to .env and fill in the free keys you have (all optional)
  3. uvicorn app:app --port 8000
  4. open http://localhost:8000

  The dashboard at "/" is the React app built from ui/ (its finished build is committed in ui_dist/, so Node is not needed
  to run it). The original single-file dashboard is at /classic; /data and /review are unchanged. To change the UI:
  cd ui, npm install, npm run dev (or npm run build to update ui_dist). See ui/README.md.

  Without any key it still runs: a rule-based extractor replaces the LLM and
  verification uses whatever sources are reachable.

HOW ONE POST FLOWS (example: Reddit accident post)
  1. collectors.py reads r/Chennai RSS every 15 min -> raw_posts
  2. pipeline.py takes unprocessed posts in batches of 10
       - keyword prefilter (saves LLM quota)
       - Gemini (free) extracts category, place, time, evidence; Groq if Gemini fails;
         rules if both fail
       - place -> coordinates via gazetteer.csv, Nominatim as fallback
  3. Merging: joins an active incident within its radius (min 500 m), last 60 min,
     compatible category - otherwise creates a new incident
  4. Verification searches every plug-in source in SOURCES:
       - collected_posts : posts from OTHER platforms already collected (Telegram, news, TomTom...)
       - tomtom          : live TomTom incidents within 1.5 km
       - news_search     : live Google News search for that place + issue
     The LLM judges the evidence -> corroborated / unverified / contradicted.
     Unverified incidents are re-checked every 5 minutes as new evidence arrives.
  5. Severity is recalculated, the incident's updated_at changes, and the map
     receives it within 2 seconds.

ADDING A NEW VERIFICATION SOURCE LATER (e.g. X API, Instagram, CCTV)
  In pipeline.py:

    class MySource(EvidenceSource):
        name = "my_source"
        def search(self, con, inc):
            # inc has category, place, lat, lon, first_seen, summary
            return [{"source": "my_source", "text": "...", "url": "...", "time": "..."}]

    SOURCES = [LocalCorpus(), TomTomNearby(), NewsSearch(), MySource()]

  Nothing else changes.

ADDING A NEW COLLECTOR
  Write a poll_xxx() function in collectors.py that calls save(...), and add it to JOBS.

TESTING WITHOUT LIVE DATA
  Type a report in the box at the bottom-left of the map, or:
    curl -X POST localhost:8000/report -H "Content-Type: application/json" \
         -d '{"text": "Guindy la semma traffic, accident near station"}'

  Run collectors only:   python collectors.py
  Run app without them:  NO_COLLECTORS=1 uvicorn app:app --port 8000

TESTED (offline, rule-based extractor, no keys)
  - 3 Guindy posts from Reddit + Telegram merged into 1 incident, marked corroborated
  - Velachery waterlogging post confirmed by a TomTom flooding incident
  - non-mobility post and a 26-hour-old post rejected
  - new report reached the map stream live
  Not yet tested with real Gemini/Groq/TomTom keys or in a browser.
