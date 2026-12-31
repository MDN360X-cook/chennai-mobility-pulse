# Imported data and where it comes from

Every outside data set that is stored in this project, with its source, date and licence.

| What | Stored in | Source | Since | Licence |
|---|---|---|---|---|
| MTC bus speeds between stops | database tables `bus_stretches`, `bus_speeds`, `bus_hours` (not in git) | [reclaim.city](https://reclaim.city/), `https://api.reclaim.city/traffic/v1/chennai/speeds`, made from the GPS positions of MTC buses. [Documentation](https://api.reclaim.city/docs/) | read every 15 minutes, from 30 December 2026 | CC BY 4.0. Credit shown: "Bus data: MTC, via reclaim.city" |
| Bus stops and the routes that serve them | `bus_stops.json` | [mtc-bus-map](https://github.com/reclaimchennai/mtc-bus-map), `web/data/bus_stops.geojson` | downloaded 31 December 2026 (repository of 19 November 2026) | ODbL. Stops, routes and timetables come from CUMTA, MTC, CMRL and Southern Railway via Chennai One. Credit shown: "Bus data: MTC, via reclaim.city" |
| Bus routes: line and timetable | `bus_routes.json` | [mtc-bus-map](https://github.com/reclaimchennai/mtc-bus-map), `web/data/mtc_routes.geojson`, `route_stops.json`, `timings.json` | the same | ODbL, as above. The lines follow roads © OpenStreetMap contributors |
| Road names and lines | `roads.json` | [chennai-gps-camera](https://github.com/reclaimchennai/chennai-gps-camera), `app/public/data/packs/chennai-roads.json` | downloaded 31 December 2026 (OpenStreetMap of 4 December 2026) | © OpenStreetMap contributors, ODbL |
| Wards, local bodies, village panchayats, police and traffic police areas | `areas.json` | [chennai-gps-camera](https://github.com/reclaimchennai/chennai-gps-camera), `packs/tamilnadu.json` and `packs/chennai.json` | downloaded 31 December 2026 (repository of 16 December 2026) | TNGIS / Tamil Nadu Government (local bodies); police areas are Reclaim Chennai's own work, so they are shown as "likely"; cantonments © OpenStreetMap contributors (ODbL) |
| Tamil names of areas and villages | `tamil_places.json` | [chennai-gps-camera](https://github.com/reclaimchennai/chennai-gps-camera), `packs/tamilnadu.json`, `layers.places` | the same | © OpenStreetMap contributors, ODbL |
| Tanglish spellings of places and transport words | `chennai_translit.json` | [Aksharantar](https://huggingface.co/datasets/ai4bharat/Aksharantar) (Tamil) by AI4Bharat (Madhani et al., 2022), picked out by Abishek with `train_nlp_models.py` | made 30 December 2026, added 31 December 2026 | Manually collected pairs CC BY, mined pairs and existing sources CC0 |

Changes made to the bus data: only stretches with at least 3 buses in the last hour and congestion of 0.5 or more, or beside an open incident, are kept. Speeds are rounded to 0.1 km/h. After 90 days, readings become hourly totals.

The files that were already in this folder (`cma_boundary.geojson`, `cma_boundary_traced.geojson`, `gcc_boundary.geojson`, `transit_lines.json`) are described in `PROJECT_GUIDE.md`.

Changes made to the files from the two repositories (by `import_reclaim.py`): only what lies in or touches the Chennai Metropolitan Area is kept. Points of one stop name within 300 m of each other became one point in their middle. Of each bus route only the busiest pattern is kept, with fewer points on its line (never more than 25 m off). A stop or Tamil name that a town elsewhere in Tamil Nadu also has is marked `shared`. One local body in the source has an empty shape and is left out. These files stay under the ODbL.

To refresh them, about once a month: `python import_reclaim.py`, then restart the server and run the tests. It writes nothing when a file is missing or much smaller than expected.
