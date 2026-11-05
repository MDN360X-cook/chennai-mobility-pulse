# Chennai Mobility Pulse: dashboard UI

React + Vite + Tailwind front end. It shows what the Python backend (`pulse/app.py`) produces: incidents, claim-level verification,
analytics, sources and review actions. It makes no network calls of its own other than to that backend, and contains no mock data.

## Run it (normal use)
The built app is committed in `pulse/ui_dist`, and the backend serves it. Nothing to install:

    cd pulse
    ../venv/Scripts/python.exe -m uvicorn app:app --port 8000      # then open http://localhost:8000

The original single-file dashboard is still available at `/classic`, plus `/data` and `/review`.

## Change the UI
    cd pulse/ui
    npm install
    npm run dev        # hot-reloading copy on http://localhost:3000, talking to the backend on :8000
    npm run build      # writes pulse/ui_dist (commit it, so the demo needs no Node)

## Where things are
- `src/api/adapter.ts`    turns backend JSON into the shapes the components use (one place to change if the backend changes)
- `src/api/LiveData.tsx`  loads /incidents, listens to the /events stream, refreshes analytics and sources, sends review actions
- `src/pages/`            Overview, Live Map, Incidents, Analytics, AI Insights, Commitments (placeholder), Sources & Evidence
- `src/components/incidents/IncidentDetailDrawer.tsx`  the incident panel: verification tab, evidence, timeline, reviewer actions

Anything simulated is labelled SIMULATED. TomTom-only incidents are hidden by default (header switch) so incidents that people
reported stand out.

## Links and shortcuts
Every page and incident has an address you can bookmark or share (it survives a refresh and works with the Back button):

    #/overview  #/map  #/heat3d  #/incidents  #/analytics  #/ai  #/commitments  #/sources
    #/incident/458        opens that incident's panel (a link to one that has ended says so)

Keys: `Esc` closes the incident panel, `/` jumps to the search box, `Tab` shows a yellow focus ring. "Print summary" on the
Overview prints or saves a clean PDF without the sidebar. The sidebar folds on narrow screens.
