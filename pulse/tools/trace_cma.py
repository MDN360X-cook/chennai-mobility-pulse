"""
Trace the Chennai Metropolitan Area (5,904 sq km) from the CMDA's published map and place it on real coordinates.

    python tools/trace_cma.py CMAExpansionMap.pdf [overlay.png] [--accept-city-gap]

The PDF (https://www.cmdachennai.gov.in/pdfs/CMAExpansionMap.pdf, not kept in this repository) is a scanned picture without coordinates.
The thick black outer line is found by filling from the page edge inwards until the line stops it; its centre is the boundary. The place on
the ground comes from junctions that can be recognised both on the map and in OpenStreetMap ((c) OpenStreetMap contributors, ODbL).
data/cma_boundary_traced.geojson is written only if every check passes. The shape is never adjusted to reach an expected size.
--accept-city-gap saves it although a strip of the city's coast is outside. It still prints FAIL for that check, still refuses a gap over
0.6 km or 1% of the city, and writes the gap into the file. The project owner accepted this gap (99.5% inside) on 30 December 2026.

Needs numpy, pillow, shapely and pypdf. The server needs none of them.
"""
import io, json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import MultiPolygon, Point, Polygon, box, mapping
from shapely.ops import unary_union

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "data", "cma_boundary_traced.geojson")          # not the file in use, data/cma_boundary.geojson
SIZE = (2483, 3510)                    # the map is read at a quarter of its size: one pixel is about 41 m, the line is 9 pixels wide
OFFICIAL_SQ_KM = 5904

# x, y on the picture (at SIZE), then latitude and longitude of the same junction in OpenStreetMap
FIT = [
    (440.2, 1385.8, 13.08038, 79.64893, "Arakkonam, fork of the Tiruttani line"),
    (1589.5, 1929.5, 12.88372, 80.08185, "Vandalur, Outer Ring Road and GST Road"),
    (1375.1, 2248.3, 12.7659, 80.00478, "Singaperumal Koil, GST Road junction"),
    (553.0, 1943.2, 12.87582, 79.69036, "Bengaluru road over the Kancheepuram railway"),
    (1511.2, 1265.9, 13.12673, 80.05209, "Outer Ring Road and CTH Road"),
    (1750.6, 611.2, 13.3683, 80.14161, "Railway bend south of Gummidipoondi"),
    (1721.5, 522.8, 13.40093, 80.13069, "Gummidipoondi, railway beside NH-16"),
    (2071.2, 880.2, 13.26963, 80.26325, "Minjur road junction"),
    (2105.2, 1300.0, 13.11545, 80.27664, "Basin Bridge rail junction"),
    (1225.7, 2725.2, 12.58748, 79.94746, "Railway bend south of the Palar"),
    (1663.2, 3062.4, 12.46736, 80.11346, "East Coast Road south of the Palar"),
    (1129.8, 1233.2, 13.13845, 79.90856, "Tiruvallur road corner"),
    (325.7, 1082.6, 13.19201, 79.60489, "Tiruttani, where the road leaves the railway"),
]
HELD_OUT = [                           # not used for the fit: they show how far off it is
    (1817.2, 2650.8, 12.61881, 80.17006, "Mamallapuram, OMR and East Coast Road"),
    (1918.0, 735.8, 13.32176, 80.20551, "Railway bend at Ponneri"),
    (607.5, 1946.8, 12.87413, 79.71207, "Railway corner at Kancheepuram East"),
]
# where a port symbol or its name is printed over the coast line: the line continued by hand between its two visible ends
HIDDEN = [[(2290, 738), (2292, 764), (2293, 802)], [(2292, 853), (2284, 868), (2271, 882), (2263, 935)], [(2162, 1338), (2173, 1352), (2172, 1370), (2160, 1392), (2150, 1408)]]
POCKETS = [(1590, 272), (255, 935)]     # white ground outside the line that a road or railway drawn across it cuts off from the page edge
INSIDE = {"Gummidipoondi": (13.4167, 80.1271), "Ponneri": (13.3362, 80.1948), "Uthukottai": (13.3342, 79.8910), "Tiruttani": (13.1770, 79.6128),
          "Arakkonam": (13.0840, 79.6701), "Tiruvallur": (13.1394, 79.9071), "Sriperumbudur": (12.9666, 79.9458), "Kancheepuram": (12.8364, 79.7053),
          "Walajabad": (12.7968, 79.8186), "Chengalpattu": (12.6841, 79.9836), "Thiruporur": (12.7259, 80.1895), "Chennai airport": (12.9941, 80.1709),
          "Ennore": (13.2175, 80.3216)}
OUTSIDE = {"Uthiramerur": (12.6158, 79.7570), "Madurantakam": (12.5082, 79.8882), "Cheyyur": (12.3500, 80.0050)}

# ---- equal-area coordinates in km on WGS84 (cylindrical, true at 12.95 degrees north)
A, E2 = 6378.137, 0.00669437999014
E = math.sqrt(E2)
def _q(s): return (1 - E2) * (s / (1 - E2 * s * s) - math.log((1 - E * s) / (1 + E * s)) / (2 * E))
QP, S0 = _q(1), math.sin(math.radians(12.95))
K0 = math.cos(math.radians(12.95)) / math.sqrt(1 - E2 * S0 * S0)
def to_km(lat, lon): return A * K0 * math.radians(lon - 80), A * _q(math.sin(math.radians(lat))) / (2 * K0)
def to_deg(x, y):
    lo, hi = 10.0, 16.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if to_km(mid, 80)[1] < y else (lo, mid)
    return lo, 80 + math.degrees(x / A / K0)

def picture(pdf):
    import pypdf
    raw = pypdf.PdfReader(pdf).pages[0]["/Resources"]["/XObject"]["/Im0"].get_object()._data
    im = Image.open(io.BytesIO(raw))
    im.draft("RGB", (4966, 7021))
    return im.convert("RGB").resize(SIZE, Image.BOX)

def outline(im):
    """-> the centre of the thick outer line, as a polygon in picture coordinates."""
    a = np.asarray(im).astype(int)
    dark = (a.max(2) < 90) | ((a[..., 0] > 170) & (a[..., 1] < 70) & (a[..., 2] < 90))         # the red town pins hide the line in two places
    pic = Image.fromarray((dark * 255).astype("uint8"))
    d = ImageDraw.Draw(pic)
    for line in HIDDEN:
        d.line(line, fill=255, width=9)
    free = ~(np.asarray(pic.filter(ImageFilter.MaxFilter(5))) > 0)                              # two pixels thicker closes the gaps that printed names leave
    out = np.zeros_like(free)
    out[0, :] = out[-1, :] = out[:, 0] = out[:, -1] = True
    for x, y in POCKETS:
        out[y, x] = True
    out &= free
    def spread(o, f):
        for step in (1, -1):
            o, f = o[:, ::step], f[:, ::step]
            i = np.arange(o.shape[1])[None]
            wall, wet = np.maximum.accumulate(np.where(~f, i, -1), 1), np.maximum.accumulate(np.where(o, i, -1), 1)
            o = (o | (wet > wall)) & f
            o, f = o[:, ::step], f[:, ::step]
        return o
    n = -1
    while out.sum() != n:
        n = out.sum()
        out = spread(spread(out, free).T, free.T).T
    rows = []
    for y, row in enumerate(~out):
        edge = np.flatnonzero(np.diff(np.concatenate([[0], row.astype(int), [0]])))
        rows += [box(x0, y, x1, y + 1) for x0, x1 in zip(edge[::2], edge[1::2])]
    big = lambda g: max(getattr(g, "geoms", [g]), key=lambda p: p.area)
    whole = big(unary_union(rows))
    # 6.5 = half the line plus the thickening. The second step removes roads that stick out of the area
    return Polygon(big(big(whole.buffer(-6.5)).buffer(-3).buffer(3)).exterior).simplify(1)

def gcc():
    """Greater Chennai Corporation, from OpenStreetMap (relation 7910817, simplified to 40 m)."""
    with open(os.path.join(HERE, "data", "gcc_boundary.geojson"), encoding="utf-8") as f:
        return Polygon(json.load(f)["geometry"]["coordinates"][0])

def main(pdf, overlay, accept_gap=False):
    im = picture(pdf)
    line = outline(im)
    T = np.linalg.lstsq(np.array([[x, y, 1] for x, y, *_ in FIT]), np.array([to_km(la, lo) for _, _, la, lo, _ in FIT]), rcond=None)[0]
    off = lambda p: float(np.hypot(*(np.array([p[0], p[1], 1]) @ T - to_km(p[2], p[3]))))
    km = Polygon([tuple(np.array([x, y, 1]) @ T) for x, y in line.exterior.coords])
    shape = Polygon([tuple(round(v, 5) for v in to_deg(x, y)[::-1]) for x, y in km.exterior.coords])
    for p in FIT: print(f"  fit   {off(p):.2f} km  {p[4]}")
    for p in HELD_OUT: print(f"  test  {off(p):.2f} km  {p[4]}")
    inside = lambda c: shape.contains(Point(c[1], c[0]))
    # breakwaters and piers thinner than 200 m are left out of the city. The two coasts differ by up to the width of the drawn line
    city = Polygon([to_km(la, lo) for lo, la in gcc().exterior.coords]).buffer(-.1).buffer(.1)
    left = city.difference(km)
    reach = max((km.distance(Point(c)) for g in getattr(left, "geoms", [left]) if not g.is_empty for c in g.exterior.coords), default=0)
    worst = max(off(p) for p in HELD_OUT)
    checks = [
        (f"area {km.area:.0f} sq km, official {OFFICIAL_SQ_KM} ({100 * (km.area / OFFICIAL_SQ_KM - 1):+.1f}%, limit 3%)", abs(km.area / OFFICIAL_SQ_KM - 1) <= .03),
        (f"test points off by at most {worst:.2f} km (limit 1.5 km)", worst < 1.5),
        ("valid shape", shape.is_valid and km.is_valid),
        *((f"{n} inside", inside(c)) for n, c in INSIDE.items()),
        *((f"{n} outside", not inside(c)) for n, c in OUTSIDE.items()),
        (f"Greater Chennai Corporation inside: {100 * (1 - left.area / city.area):.1f}%, sticking out by at most {reach:.2f} km along the coast (limit 0.4 km, the width of the line)", reach <= .4),
    ]
    for text, ok in checks: print("PASS" if ok else "FAIL", text)
    if overlay:
        d = ImageDraw.Draw(im)
        d.line(line.exterior.coords, fill=(255, 0, 0), width=5)
        for p in FIT + HELD_OUT: d.ellipse((p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9), outline=(0, 90, 255) if p in FIT else (255, 0, 255), width=4)
        im.resize((1241, 1755)).save(overlay)
    share = 100 * (1 - left.area / city.area)
    accepted = accept_gap and not checks[-1][1] and share >= 99 and reach <= .6
    if accepted:
        print("Accepted by the project owner: the city's coast check above.")
    if not all(ok for _, ok in (checks[:-1] if accepted else checks)):
        print("Not saved: a check failed."); return 1
    props = {"name": "Chennai Metropolitan Area", "label": "Approximate, traced from the CMDA map", "official": False, "area_sq_km": round(km.area),
             "source": "https://www.cmdachennai.gov.in/pdfs/CMAExpansionMap.pdf", "credit": "Placed with OpenStreetMap junctions, (c) OpenStreetMap contributors"}
    if accepted:
        props["accepted_gap"] = f"{share:.1f}% of Greater Chennai Corporation is inside; a strip of the coast up to {reach:.2f} km wide is not"
    json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": props, "geometry": mapping(shape)}]}, open(OUT, "w", encoding="utf-8"))
    print("Saved", OUT, len(shape.exterior.coords), "points")
    return 0

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(main(names[0], names[1] if len(names) > 1 else None, "--accept-city-gap" in sys.argv))
