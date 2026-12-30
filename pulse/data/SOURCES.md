# Imported data and where it comes from

Every outside data set that is stored in this project, with its source, date and licence.

| What | Stored in | Source | Since | Licence |
|---|---|---|---|---|
| MTC bus speeds between stops | database tables `bus_stretches`, `bus_speeds`, `bus_hours` (not in git) | [reclaim.city](https://reclaim.city/), `https://api.reclaim.city/traffic/v1/chennai/speeds`, made from the GPS positions of MTC buses. [Documentation](https://api.reclaim.city/docs/) | read every 15 minutes, from 30 December 2026 | CC BY 4.0. Credit shown: "Bus data: MTC, via reclaim.city" |

Changes made to the bus data: only stretches with at least 3 buses in the last hour and congestion of 0.5 or more, or beside an open incident, are kept. Speeds are rounded to 0.1 km/h. After 90 days, readings become hourly totals.

The files that were already in this folder (`cma_boundary.geojson`, `cma_boundary_traced.geojson`, `gcc_boundary.geojson`, `transit_lines.json`) are described in `PROJECT_GUIDE.md`.
