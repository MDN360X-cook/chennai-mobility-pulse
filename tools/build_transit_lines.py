"""
Builds pulse/data/transit_lines.json (suburban, MRTS and metro lines in service: stations in order, English and Tamil names, shapes) from
OpenStreetMap. Run it again when a line opens:  python tools/build_transit_lines.py      (needs: requests, shapely; not used by the app)

A stop that OpenStreetMap marks as inactive (built, not open) is left out. A Tamil name OpenStreetMap does not have stays null.
Opened in 2026 and confirmed in the news before being listed here:
  Yellow Line Vadapalani - Poonamallee Bypass, 11 Oct 2026, 11 stations:
    https://www.railway.supply/chennai-metro-opens-11-phase-ii-stations-between-poonamallee-and-vadapalani/
  MRTS Velachery - St Thomas Mount, March 2026:
    https://www.dtnext.in/news/chennai/20-year-wait-ends-as-mrts-velachery-st-thomas-mount-stretch-opens
"""
import json, os, re, sys
from datetime import date
import requests
from shapely.geometry import LineString, MultiLineString, Point

# id, main category, name, OSM route relations, sort key when the relation does not list its stops in order
LINES = [
    ("suburban_south", "suburban", "South Line (Chennai Beach - Tambaram - Chengalpattu)", [1289050, 1289048], lambda s: -s["lat"]),
    ("suburban_west", "suburban", "West Line (Chennai Central - Arakkonam - Tiruttani)", [1289122, 1290134], lambda s: -s["lon"]),
    ("suburban_north", "suburban", "North Line (Chennai Central - Gummidipoondi - Sullurpeta)", [21812015], lambda s: s["lat"]),
    ("suburban_southwest", "suburban", "South West Line (Chengalpattu - Kancheepuram - Arakkonam)", [1289049], None),
    ("mrts", "suburban", "MRTS (Chennai Beach - Velachery - St Thomas Mount)", [7849319], None),
    ("metro_blue", "metro", "Blue Line (Airport - Wimco Nagar Depot)", [7845610], None),
    ("metro_green", "metro", "Green Line (Chennai Central - St Thomas Mount)", [7845612], None),
    ("metro_yellow", "metro", "Yellow Line (Vadapalani - Poonamallee Bypass)", [12824987], None),
]
BRANCH = {"Washermanpet", "Royapuram", "Chennai Beach"}      # the short link from the north and west lines to Beach
UA = {"User-Agent": "ChennaiMobilityPulse/1.0 (hackathon research project)"}

def ask(q):
    for url in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"):
        try:
            r = requests.post(url, data={"data": q}, headers=UA, timeout=130); r.raise_for_status()
            return r.json()["elements"]
        except requests.RequestException as e:
            print(url, type(e).__name__, file=sys.stderr)
    sys.exit("OpenStreetMap's Overpass service did not answer; try again later")

def main(out):
    ids = ",".join(str(i) for l in LINES for i in l[3])
    els = ask(f"[out:json][timeout:120];relation(id:{ids})->.r;.r out body;node(r.r);out body;way(r.r);out geom;")
    halls = ask('[out:json][timeout:100];node["railway"~"^(station|halt)$"](12.6,79.5,13.75,80.4);out body;')
    rel = {e["id"]: e for e in els if e["type"] == "relation"}
    nodes = {e["id"]: e for e in els if e["type"] == "node"}
    ways = {e["id"]: e for e in els if e["type"] == "way" and e.get("geometry")}
    flat = lambda lon, lat: (lon * 108500, lat * 110600)                 # metres, good enough at this latitude
    def station(n):
        t = n["tags"]
        en = re.sub(r"\s*(Platform \d+|MRTS|Metro|\(.*?\))$", "", t.get("name:en") or t.get("name") or "").strip()
        ta = re.sub(r"\s*மெட்ரோ( ரயில் நிலையம்)?$", "", t.get("name:ta") or "").strip()
        words = ta.split()
        return {"en": en, "ta": " ".join(w for i, w in enumerate(words) if i == 0 or w != words[i - 1]) or None, "lat": round(n["lat"], 5), "lon": round(n["lon"], 5)}
    far = lambda a, b: Point(flat(a["lon"], a["lat"])).distance(Point(flat(b["lon"], b["lat"])))
    lines = []
    for lid, main_cat, name, rels, key in LINES:
        members = [m for r in rels for m in rel[r]["members"]]
        shape = [[(g["lon"], g["lat"]) for g in ways[m["ref"]]["geometry"]] for m in members if m["type"] == "way" and m["ref"] in ways and "platform" not in m["role"]]
        track = MultiLineString([LineString([flat(*p) for p in s]) for s in shape])
        stops = []
        for m in members:
            if m["type"] == "node" and "inactive" not in m["role"] and nodes.get(m["ref"], {}).get("tags", {}).get("name"):
                s = station(nodes[m["ref"]])
                if all(far(s, x) > 250 for x in stops):
                    stops.append(s)
        metro = main_cat == "metro"
        near = [station(h) for h in halls if h["tags"].get("name") and (h["tags"].get("station") == "subway") == metro
                and track.distance(Point(flat(h["lon"], h["lat"]))) < 150]
        for s in stops:                                                  # Tamil names are usually on the station, not on the stop
            twin = min(near, key=lambda h: far(s, h), default=None)
            if twin and far(s, twin) < 300:
                s["ta"] = s["ta"] or twin["ta"]
        if not metro:                                                    # a station the relation forgot; not for metro, where unopened ones share the track
            for h in near:
                if all(far(h, s) > 400 for s in stops):
                    i = min(range(1, len(stops)), key=lambda i: far(stops[i - 1], h) + far(h, stops[i]) - far(stops[i - 1], stops[i]))
                    stops.insert(i, h)
        branch = [s for s in stops if lid in ("suburban_north", "suburban_west") and s["en"] in BRANCH]
        stops = [s for s in stops if s not in branch]
        if key:
            stops.sort(key=key)
        if lid == "suburban_west":                                       # that track goes on to Renigunta; the suburban service ends at Tiruttani
            end = next(i for i, x in enumerate(stops) if x["en"] == "Tiruttani")
            stops, top = stops[:end + 1], stops[end]["lat"]
            shape = [c for c in ([p for p in s if p[1] <= top] for s in shape) if len(c) > 1]
        simple = [LineString(s).simplify(0.0003) for s in shape]
        lines.append({"id": lid, "main": main_cat, "name": name, "osm_relations": rels, "stations": stops, "branch": branch,
                      "shape": [[[round(y, 5), round(x, 5)] for x, y in s.coords] for s in simple]})
        print(lid, len(stops), "|", " > ".join(s["en"] + ("" if s["ta"] else "°") for s in stops), "| branch", [s["en"] for s in branch])
    json.dump({"source": "OpenStreetMap contributors (ODbL)", "built": date.today().isoformat(), "lines": lines}, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(os.path.getsize(out) // 1024, "kB")

if __name__ == "__main__":
    main(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pulse", "data", "transit_lines.json"))
