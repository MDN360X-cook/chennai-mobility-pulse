"""
Refresh the stops, routes, roads, wards and Tamil names in data/. Run it about once a month:   python import_reclaim.py
It downloads the files named in FILES and nothing else, cuts them to the Chennai Metropolitan Area and writes small files of our own.
    python import_reclaim.py --from FOLDER      use files that are already downloaded
Nothing is written when a file is missing or holds far less than expected, so a bad download cannot empty the place search.
Sources and licences: data/SOURCES.md. Everything in these files is data: no text in them is ever run or followed.
"""
import argparse, json, math, os, re, sys, time
from collections import Counter, defaultdict
import requests
import cma

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "chennai-mobility-pulse/1.0 (monthly import of open data)"}
RAW = "https://raw.githubusercontent.com/"
FILES = {"bus_stops.geojson": "mtc-bus-map/{}/web/data/bus_stops.geojson", "route_stops.json": "mtc-bus-map/{}/web/data/route_stops.json",
         "timings.json": "mtc-bus-map/{}/web/data/timings.json", "mtc_routes.geojson": "mtc-bus-map/{}/web/data/mtc_routes.geojson",
         "chennai-roads.json": "chennai-gps-camera/{}/app/public/data/packs/chennai-roads.json",
         "chennai.json": "chennai-gps-camera/{}/app/public/data/packs/chennai.json", "tamilnadu.json": "chennai-gps-camera/{}/app/public/data/packs/tamilnadu.json"}
OWNER, BRANCH = os.getenv("RECLAIM_OWNER", "reclaimchennai"), os.getenv("RECLAIM_BRANCH", "main")
LEAST = {"stops": 2500, "routes": 600, "roads": 6000, "local": 1000, "police": 150, "tamil": 300}      # about three quarters of what December 2026 held
SAME_M = 300                                              # points of one stop name this close are one stop (two sides of a road)


def metres(a, b, c, d):
    return math.hypot((a - c) * 110600, (b - d) * 111320 * math.cos(math.radians(a)))


def here(lat, lon):
    w, s, e, n = cma.BBOX
    return w <= lon <= e and s <= lat <= n and cma.inside(lat, lon)        # the box first: the full check is slow on 40,000 names


def key(name):
    """Capitals, dots, apostrophes and spaces do not make another name: Parry's Corner = PARRYS CORNER."""
    return re.sub(r"[^a-z0-9\u0b80-\u0bff]+", "", re.sub(r"['’`]", "", name.lower()))


def fetch(folder):
    os.makedirs(folder, exist_ok=True)
    for name, path in FILES.items():
        r = requests.get(RAW + OWNER + "/" + path.format(BRANCH), headers=UA, timeout=120)
        if r.status_code == 429:
            sys.exit("The server asked us to slow down (429). Nothing was changed. Try again tomorrow.")
        r.raise_for_status()
        with open(os.path.join(folder, name), "wb") as f:
            f.write(r.content)
        time.sleep(1)


def groups(points):
    """Points of one name -> places: those within SAME_M of each other are one place, at their middle."""
    left, out = list(points), []
    while left:
        grp, grew = [left.pop(0)], True
        while grew:
            near = [p for p in left if any(metres(p[0], p[1], q[0], q[1]) <= SAME_M for q in grp)]
            grew = bool(near)
            grp += near
            left = [p for p in left if p not in near]
        out.append([round(sum(p[0] for p in grp) / len(grp), 5), round(sum(p[1] for p in grp) / len(grp), 5), sorted({r for p in grp for r in p[2]})])
    return out


def elsewhere(tn):
    """Names of towns and villages outside the metropolitan area: a stop or area that shares one needs a second clue."""
    pl, out = tn["layers"]["places"], set()
    for i, name in enumerate(pl["names"]):
        if not here(pl["coords"][2 * i + 1] / pl["scale"], pl["coords"][2 * i] / pl["scale"]):
            out |= {key(name), key(pl["local"]["ta"].get(str(i)) or name)}
    return out


def stops(raw, far):
    by, label = defaultdict(list), {}
    for f in raw["features"]:
        lon, lat = f["geometry"]["coordinates"][:2]
        if not here(lat, lon):
            continue
        p = f["properties"]
        routes = [x.strip() for x in str(p.get("route name") or "").split(",") if x.strip()]
        alt = p.get("alt") or []
        for name in {key(n): n for n in [p["Stop Name"], *(alt if isinstance(alt, list) else [alt])] if n and key(str(n))}.values():
            label.setdefault(key(name), " ".join(name.split()))
            by[key(name)].append((lat, lon, routes))
    return [{"name": label[k], "at": groups(v), **({"shared": 1} if k in far else {})} for k, v in sorted(by.items())]


def thin(line, tol=25):
    """Fewer points for the same line (Douglas-Peucker): no point moves the line more than `tol` metres."""
    keep, todo = {0, len(line) - 1}, [(0, len(line) - 1)]
    while todo:
        a, b = todo.pop()
        k = math.cos(math.radians(line[a][0])) * 111320
        ax, ay, bx, by = line[a][1] * k, line[a][0] * 110600, line[b][1] * k, line[b][0] * 110600
        far, at = tol, None
        for i in range(a + 1, b):
            x, y = line[i][1] * k, line[i][0] * 110600
            t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2 or 1)))
            d = math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))
            if d > far:
                far, at = d, i
        if at is not None:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [line[i] for i in sorted(keep)]


def routes(shapes, times, listed):
    """One entry per route number: the line and the timetable of its busiest pattern."""
    best = {}
    for f in shapes["features"]:
        p, g = f["properties"], f["geometry"]
        sn, code = str(p["sn"]).strip().upper(), str(p["code"])
        if g["type"] == "LineString" and code in listed and (sn not in best or (p.get("trips") or 0) > (best[sn][0].get("trips") or 0)):
            best[sn] = (p, g["coordinates"])
    out = {}
    for sn, (p, line) in sorted(best.items()):
        t = times.get(str(p["code"])) or {}
        every = re.search(r"every ~?(\d+) min", t.get("freq") or "")
        out[sn] = {"from": p["source"], "to": p["destinatio"], "every": int(every[1]) if every else None, "first": t.get("first"), "last": t.get("last"),
                   "trips": t.get("trips"), "line": [[round(a, 5), round(b, 5)] for a, b in thin([[y, x] for x, y in line])]}
    return out


def roads(raw):
    return {"asOf": raw.get("osmBase"), "names": raw["names"], "ta": raw["local"].get("ta") or {}, "alias": raw["alias"], "ways": raw["ways"]}


def areas(tn, city):
    """Local bodies with wards, village panchayats and police areas that touch the metropolitan area."""
    w, s, e, n = cma.BBOX
    zone = {(f["properties"].get("corp"), str(f["properties"].get("ward"))): f["properties"]["zone"] for f in city["layers"]["ulb"]["features"] if f["properties"].get("zone")}
    out, skipped = {}, 0
    for new, old in (("local", ("ulb", "villages")), ("police", ("lo",)), ("traffic", ("traffic",))):
        out[new] = []
        for layer in old:
            for f in tn["layers"][layer]["features"]:
                g = f.get("geometry") or {}
                polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates") or [] if g.get("type") == "MultiPolygon" else []
                polys = [[[[round(x, 5), round(y, 5)] for x, y in ((q[0], q[1]) for q in ring)] for ring in poly] for poly in polys if poly and poly[0]]
                if not polys:
                    skipped += 1
                    continue
                xs, ys = [q[0] for poly in polys for q in poly[0]], [q[1] for poly in polys for q in poly[0]]
                box = [min(xs), min(ys), max(xs), max(ys)]
                if box[0] > e or box[2] < w or box[1] > n or box[3] < s:
                    continue
                p = {k: v for k, v in f["properties"].items() if v not in (None, "")}
                if (z := zone.get((p.get("corp"), str(p.get("ward"))))):
                    p["zone"] = z
                out[new].append({"p": p, "box": box, "polys": polys})
    print("empty shapes skipped:", skipped)
    return out


def tamil(tn, far):
    """Tamil names of areas and villages, with every spot that uses the name."""
    pl, by = tn["layers"]["places"], defaultdict(list)
    for i, ta in pl["local"]["ta"].items():
        i = int(i)
        lon, lat = pl["coords"][2 * i] / pl["scale"], pl["coords"][2 * i + 1] / pl["scale"]
        if ta != "சென்னை" and here(lat, lon):
            by[ta].append([pl["names"][i], round(lat, 5), round(lon, 5)])
    return {k: {"at": v, **({"shared": 1} if key(k) in far else {})} for k, v in sorted(by.items())}


def main(folder):
    raw = {}
    for name in FILES:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            raw[name] = json.load(f)
    far = elsewhere(raw["tamilnadu.json"])
    out = {"bus_stops.json": stops(raw["bus_stops.geojson"], far), "bus_routes.json": routes(raw["mtc_routes.geojson"], raw["timings.json"], raw["route_stops.json"]),
           "roads.json": roads(raw["chennai-roads.json"]), "areas.json": areas(raw["tamilnadu.json"], raw["chennai.json"]), "tamil_places.json": tamil(raw["tamilnadu.json"], far)}
    got = {"stops": len(out["bus_stops.json"]), "routes": len(out["bus_routes.json"]), "roads": len(out["roads.json"]["names"]), "local": len(out["areas.json"]["local"]),
           "police": len(out["areas.json"]["police"]), "tamil": len(out["tamil_places.json"])}
    print(got)
    if (short := [k for k, v in LEAST.items() if got[k] < v]):
        sys.exit(f"Far less than expected: {', '.join(short)}. Nothing was changed.")
    for name, data in out.items():
        path = os.path.join(HERE, "data", name)
        with open(path + ".new", "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(path + ".new", path)
        print(name, os.path.getsize(path) // 1024, "KB")
    print("Used in several places:", sum(len(s["at"]) > 1 for s in out["bus_stops.json"]), "stop names,", sum(len(v["at"]) > 1 for v in out["tamil_places.json"].values()), "Tamil names")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="folder")
    a = ap.parse_args()
    if not a.folder:
        import tempfile
        a.folder = tempfile.mkdtemp(prefix="reclaim_")
        fetch(a.folder)
    main(a.folder)
