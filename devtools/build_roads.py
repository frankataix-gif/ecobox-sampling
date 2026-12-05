"""Build the nationwide road layer from an OSM extract, split by 1:100k sheet.

    py -3.12 devtools/build_roads.py --download
    py -3.12 devtools/build_roads.py --pbf %TEMP%/zambia.osm.pbf

Each sheet file is `roads_national/<sheet>.json`:

    {"v":1,
     "p":[[cls, nameIdx, lat0,lon0, dLat,dLon, ...], ...],
     "n":["Great North Road", ...]}

Coordinates are absolute 1e-5 integers for the first vertex, then deltas within
the way. `nameIdx` is -1 when the way has no name. `cls` indexes CLASSES.

`roads_national/_major.json` holds trunk..tertiary for the whole country so the
zoomed-out view never has to load all 300+ sheets. `_index.json` carries per
sheet bbox/size/counts for the download UI.
"""
import argparse
import gzip
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import osmium

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "roads_national"

# index order is baked into every generated file - never reorder, only append
CLASSES = [
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "unclassified", "residential", "living_street", "service",
    "track", "path", "footway", "steps", "cycleway", "pedestrian", "road",
]
CODE = {c: i for i, c in enumerate(CLASSES)}
MAJOR = set(CLASSES[:5])

TRUNK_SHEET = "_major"
TOL_MAJOR, TOL_MINOR = 6.0, 12.0
PBF_URL = "https://download.geofabrik.de/africa/zambia-latest.osm.pbf"


def sheet_of(lat, lon):
    """1:100k sheet code. 1330NW covers lat[-13.5,-13.0] lon[30.0,30.5]."""
    d = int(math.floor(abs(lat)))
    l = int(math.floor(lon))
    if lat == -d and d:
        d -= 1
    if lon == l and l:
        l -= 1
    ns = "N" if lat >= -d - 0.5 else "S"
    ew = "W" if lon < l + 0.5 else "E"
    return "%02d%02d%s%s" % (d, l, ns, ew)


def sheet_bbox(code):
    d, l = int(code[:2]), int(code[2:4])
    lat = (-d, -d - 0.5) if code[4] == "N" else (-d - 0.5, -d - 1)
    lon = (l, l + 0.5) if code[5] == "W" else (l + 0.5, l + 1)
    return [lon[0], lat[0], lon[1], lat[1]]


def rdp(pts, tol):
    """Douglas-Peucker with a local metric scale; iterative to avoid recursion."""
    if len(pts) <= 2:
        return pts
    lat0 = sum(p[0] for p in pts) / len(pts)
    kx, ky = 111320.0 * math.cos(math.radians(lat0)), 110574.0
    xs = [p[1] * kx for p in pts]
    ys = [p[0] * ky for p in pts]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        ax, ay, bx, by = xs[a], ys[a], xs[b], ys[b]
        dx, dy = bx - ax, by - ay
        den = dx * dx + dy * dy
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = xs[i], ys[i]
            if den == 0:
                dist = math.hypot(px - ax, py - ay)
            else:
                t = ((px - ax) * dx + (py - ay) * dy) / den
                t = 0.0 if t < 0 else (1.0 if t > 1 else t)
                dist = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if dist > best:
                best, bi = dist, i
        if best > tol:
            keep[bi] = True
            stack.append((a, bi))
            stack.append((bi, b))
    return [p for p, k in zip(pts, keep) if k]


def split_by_sheet(pts):
    """Yield (sheet, fragment) so every fragment lives inside one sheet."""
    cur = [pts[0]]
    sheet = sheet_of(pts[0][0], pts[0][1])
    for i in range(1, len(pts)):
        s = sheet_of((pts[i][0] + pts[i - 1][0]) / 2, (pts[i][1] + pts[i - 1][1]) / 2)
        if s != sheet:
            cur.append(pts[i])
            if len(cur) >= 2:
                yield sheet, cur
            cur = [pts[i]]
            sheet = s
        else:
            cur.append(pts[i])
    if len(cur) >= 2:
        yield sheet, cur


class Collector(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.sheets = defaultdict(list)
        self.major = []
        self.names = {}
        self.ways = 0
        self.raw_v = self.simp_v = 0
        self.by_class = defaultdict(int)
        self.skipped = 0

    def _name_idx(self, name):
        if not name:
            return -1
        return self.names.setdefault(name, len(self.names))

    def way(self, w):
        hw = w.tags.get("highway")
        if hw not in CODE:
            if hw:
                self.skipped += 1
            return
        try:
            pts = [(n.lat, n.lon) for n in w.nodes]
        except osmium.InvalidLocationError:
            return
        if len(pts) < 2:
            return
        self.ways += 1
        self.by_class[hw] += 1
        self.raw_v += len(pts)
        simp = rdp(pts, TOL_MAJOR if hw in MAJOR else TOL_MINOR)
        self.simp_v += len(simp)
        if len(simp) < 2:
            return
        code = CODE[hw]
        ni = self._name_idx(w.tags.get("name") or "")
        if hw in MAJOR:
            self.major.append((code, simp, ni))
        for sheet, frag in split_by_sheet(simp):
            self.sheets[sheet].append((code, frag, ni))


def encode(items, names):
    rows = []
    for code, pts, ni in items:
        flat = [code, ni]
        plat = plon = 0
        for i, (lat, lon) in enumerate(pts):
            ilat, ilon = int(round(lat * 1e5)), int(round(lon * 1e5))
            if i == 0:
                flat += [ilat, ilon]
            else:
                flat += [ilat - plat, ilon - plon]
            plat, plon = ilat, ilon
        rows.append(flat)
    used = sorted({r[1] for r in rows if r[1] >= 0})
    remap = {old: i for i, old in enumerate(used)}
    for r in rows:
        if r[1] >= 0:
            r[1] = remap[r[1]]
    doc = {"v": 1, "p": rows}
    if used:
        doc["n"] = [names[i] for i in used]
    return json.dumps(doc, separators=(",", ":")).encode()


def brotli_size(body):
    try:
        import brotli
        return len(brotli.compress(body, quality=11))
    except ImportError:
        return len(gzip.compress(body, 9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbf", default=str(Path(os.environ.get("TEMP", ".")) / "zambia.osm.pbf"))
    ap.add_argument("--download", action="store_true", help="fetch the extract first")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()

    pbf = Path(a.pbf)
    if a.download or not pbf.exists():
        import urllib.request
        print("downloading %s" % PBF_URL)
        urllib.request.urlretrieve(PBF_URL, pbf)
    print("pbf       : %s (%.1f MB)" % (pbf, pbf.stat().st_size / 1e6))

    t = time.time()
    col = Collector()
    col.apply_file(str(pbf), locations=True)
    scan = time.time() - t

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    names = [""] * len(col.names)
    for n, i in col.names.items():
        names[i] = n

    index = {"v": 1, "classes": CLASSES, "sheets": {}}
    tot_raw = tot_br = 0
    for sheet, items in sorted(col.sheets.items()):
        body = encode(items, names)
        (out / (sheet + ".json")).write_bytes(body)
        br = brotli_size(body)
        counts = defaultdict(int)
        for code, _, _ in items:
            counts[CLASSES[code]] += 1
        index["sheets"][sheet] = {
            "b": sheet_bbox(sheet),
            "n": len(items),
            "raw": len(body),
            "br": br,
            "c": dict(counts),
        }
        tot_raw += len(body)
        tot_br += br

    major_body = encode(col.major, names)
    (out / (TRUNK_SHEET + ".json")).write_bytes(major_body)
    index["major"] = {"n": len(col.major), "raw": len(major_body), "br": brotli_size(major_body)}
    index["total"] = {"sheets": len(col.sheets), "raw": tot_raw, "br": tot_br,
                      "ways": col.ways, "source": PBF_URL,
                      "built": time.strftime("%Y-%m-%d %H:%M")}
    (out / "_index.json").write_text(
        json.dumps(index, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

    print("scan+build: %.1fs" % scan)
    print("ways      : %d  (%d non-road highway tags skipped)" % (col.ways, col.skipped))
    print("vertices  : %d -> %d (%.0f%% kept)"
          % (col.raw_v, col.simp_v, 100.0 * col.simp_v / col.raw_v))
    print("names     : %d" % len(col.names))
    print("sheets    : %d  + _major (%d ways)"
          % (len(col.sheets), len(col.major)))
    print("total     : raw %.2f MB | brotli %.2f MB"
          % (tot_raw / 1e6, tot_br / 1e6))


if __name__ == "__main__":
    main()
