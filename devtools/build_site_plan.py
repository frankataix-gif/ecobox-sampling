# -*- coding: utf-8 -*-
u"""Build the factory-site layers (north/south zones + 2 m contours) into geo_packs/serenje.json.

Source: three KML files exported from QGIS (WGS84 lon,lat).
  python devtools/build_site_plan.py --src "C:\\path\\to\\kml_folder"
The KML names are matched by geometry: polygons -> design zones, named lines -> contours.
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NS = {"k": "http://www.opengis.net/kml/2.2"}
TOL = 1.0e-5  # ~1.1 m at this latitude


def rings(text):
    out = []
    for chunk in text.strip().split():
        parts = chunk.split(",")
        if len(parts) >= 2:
            out.append((float(parts[1]), float(parts[0])))  # lat, lon
    return out


def rdp(pts, tol):
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a][0], pts[a][1]
        bx, by = pts[b][0], pts[b][1]
        dx, dy = bx - ax, by - ay
        norm = (dx * dx + dy * dy) ** 0.5
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i][0], pts[i][1]
            if norm == 0:
                d = ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            else:
                d = abs(dy * px - dx * py + bx * ay - by * ax) / norm
            if d > best:
                best, idx = d, i
        if best > tol and idx > 0:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(pts, keep) if k]


def close_ring(pts):
    if len(pts) > 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    pts = rdp(pts + [pts[0]], TOL)
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def simplify_line(pts):
    return rdp(pts, TOL)


def bbox(pts):
    la = [p[0] for p in pts]
    lo = [p[1] for p in pts]
    return [round(min(la), 6), round(min(lo), 6), round(max(la), 6), round(max(lo), 6)]


def round_pts(pts):
    return [[round(a, 6), round(b, 6)] for a, b in pts]


def parse_kml(path):
    root = ET.parse(str(path)).getroot()
    doc_name = ""
    for el in root.iter("{%s}Document" % NS["k"]):
        n = el.find("k:name", NS)
        if n is not None:
            doc_name = (n.text or "").strip()
    out = []
    for pm in root.iter("{%s}Placemark" % NS["k"]):
        nm = pm.find("k:name", NS)
        name = (nm.text or "").strip() if nm is not None else ""
        poly = pm.find(".//k:Polygon", NS)
        line = pm.find(".//k:LineString", NS)
        if poly is not None:
            texts = [c.text or "" for c in poly.findall(".//k:coordinates", NS)]
            if texts:
                out.append(("poly", name, rings(texts[0])))
        elif line is not None:
            c = line.find(".//k:coordinates", NS)
            if c is not None:
                out.append(("line", name, rings(c.text or "")))
    return doc_name, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=r"C:\Users\25534\workspace\project\a19199f7f5f5440381e18514baea013f")
    ap.add_argument("--pack", default=str(ROOT / "geo_packs" / "serenje.json"))
    a = ap.parse_args()

    design, contours = [], []
    for p in sorted(Path(a.src).glob("*.kml")):
        doc, items = parse_kml(p)
        polys = [i for i in items if i[0] == "poly"]
        lines = [i for i in items if i[0] == "line"]
        if polys and not lines:
            for _, name, ring in polys:
                label = name or doc
                if "北" not in label and "南" not in label:
                    continue  # other companies' licences live in the same folder
                if len(ring) < 4:
                    continue
                r = close_ring(ring)
                hint = "（生活区）" if "生活" in p.name else "（重选工厂）" if "重选" in p.name else ""
                design.append({"n": label + hint, "k": "north" if "北" in label else "south",
                               "r": round_pts(r), "b": bbox(r)})
                print("  polygon  %-24s %s %d pts" % (p.name, label + hint, len(r)))
        elif lines and all(re.fullmatch(r"\d+(\.\d+)?m", i[1] or "") for i in lines):
            for _, name, pts in lines:
                s = simplify_line(pts)
                if len(s) < 2:
                    continue
                contours.append({"e": float(name[:-1]), "p": round_pts(s), "b": bbox(s)})
            print("  contours %-23s %d lines" % (p.name, len(lines)))

    if not design or not contours:
        sys.exit("missing input: design=%d contours=%d" % (len(design), len(contours)))

    contours.sort(key=lambda c: c["e"])
    pack = json.load(open(a.pack, encoding="utf-8-sig"))
    pack["v"] = int(pack.get("v") or 1) + 1
    pack["design"] = design
    pack["contours"] = contours
    with open(a.pack, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pack, f, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize(a.pack)
    pts = sum(len(c["p"]) for c in contours)
    print("design: %d zones %s" % (len(design), [d["n"] for d in design]))
    print("contours: %d lines, %d points, %.0f-%0.f m" % (len(contours), pts, contours[0]["e"], contours[-1]["e"]))
    print("pack %s -> %d KB (v%d)" % (Path(a.pack).name, size // 1024, pack["v"]))


if __name__ == "__main__":
    main()
