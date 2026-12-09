# -*- coding: utf-8 -*-
u"""Build licence-wide contours from AWS Terrain Tiles (terrarium) into a geo pack.

    py -3.12 devtools/build_contours.py --area serenje-1330nw --licence 42881
    py -3.12 devtools/build_contours.py --area serenje-1330nw --licence 42881 --dry

Source: https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png
(RGB-packed elevation, ~30 m SRTM over Zambia). Tiles cache in .cache/dem/<z>/.

Contours are clipped to the licence ring and the factory zones are cut out, so the
2 m survey contours keep their own area instead of crossing the 10 m regional lines.
"""
import argparse
import io
import json
import math
import os
import sys
import urllib.request
from pathlib import Path

import numpy as np
import contourpy
from PIL import Image
from scipy.ndimage import gaussian_filter
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/%d/%d/%d.png"


def lon2x(lon, z):
    return (lon + 180.0) / 360.0 * (2 ** z)


def lat2y(lat, z):
    r = math.radians(lat)
    return (1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * (2 ** z)


def x2lon(x, z):
    return x / (2 ** z) * 360.0 - 180.0


def y2lat(y, z):
    n = math.pi * (1 - 2 * y / (2 ** z))
    return math.degrees(math.atan(math.sinh(n)))


def load_ring(area, no):
    p = ROOT / "geo" / area / "licences.geojson"
    doc = json.loads(p.read_text(encoding="utf-8-sig"))
    for f in doc.get("features") or []:
        if str(f["properties"].get("no")) == str(no):
            return f["properties"], f["geometry"]["coordinates"][0]
    sys.exit("licence %s not found in %s" % (no, p))


def dem_grid(ring, z, cache_dir):
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    pad = 0.004  # ~400 m so edge contours are not cut by the tile border
    x0, x1 = int(lon2x(min(lons) - pad, z)), int(lon2x(max(lons) + pad, z))
    y0, y1 = int(lat2y(max(lats) + pad, z)), int(lat2y(min(lats) - pad, z))
    rows = []
    for ty in range(y0, y1 + 1):
        row = []
        for tx in range(x0, x1 + 1):
            f = cache_dir / ("%d_%d.png" % (tx, ty))
            if not f.exists():
                with urllib.request.urlopen(TILE_URL % (z, tx, ty), timeout=90) as r:
                    f.write_bytes(r.read())
            a = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)
            row.append(a[:, :, 0] * 256 + a[:, :, 1] + a[:, :, 2] / 256 - 32768)
        rows.append(np.hstack(row))
    elev = np.vstack(rows)
    sx = (np.arange(x0 * 256, (x1 + 1) * 256) + 0.5) / 256.0
    sy = (np.arange(y0 * 256, (y1 + 1) * 256) + 0.5) / 256.0
    lon = np.array([x2lon(v, z) for v in sx])
    lat = np.array([y2lat(v, z) for v in sy])
    # contourpy wants ascending y: grid rows run north -> south, so flip
    return lon, lat[::-1], elev[::-1], (x1 - x0 + 1) * (y1 - y0 + 1)


COP_URL = ("https://copernicus-dem-30m.s3.amazonaws.com/"
           "Copernicus_DSM_COG_10_%s_00_%s_00_DEM/Copernicus_DSM_COG_10_%s_00_%s_00_DEM.tif")


def dem_grid_copernicus(ring, cache_dir):
    """Copernicus GLO-30 (1 arcsec), windowed over HTTP so we only pull this bbox."""
    import rasterio
    from rasterio.windows import from_bounds

    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    pad = 0.004
    w, e = min(lons) - pad, max(lons) + pad
    s, n = min(lats) - pad, max(lats) + pad
    step = 1.0 / 3600.0
    i0, i1 = int(math.floor((w + 180) / step)), int(math.ceil((e + 180) / step))
    j0, j1 = int(math.floor((90 - n) / step)), int(math.ceil((90 - s) / step))
    grid = np.full((j1 - j0, i1 - i0), np.nan, dtype=np.float32)
    tiles = 0
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                      CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                      GDAL_HTTP_TIMEOUT="60", GDAL_HTTP_MAX_RETRY="3"):
        for tlat in range(int(math.floor(s)), int(math.ceil(n))):
            for tlon in range(int(math.floor(w)), int(math.ceil(e))):
                dy = "S%02d" % -tlat if tlat < 0 else "N%02d" % tlat
                dx = "W%03d" % -tlon if tlon < 0 else "E%03d" % tlon
                url = "/vsicurl/" + COP_URL % (dy, dx, dy, dx)
                aw, ae = max(w, tlon), min(e, tlon + 1)
                as_, an = max(s, tlat), min(n, tlat + 1)
                gi0 = max(i0, int(math.floor((aw + 180) / step)))
                gi1 = min(i1, int(math.ceil((ae + 180) / step)))
                gj0 = max(j0, int(math.floor((90 - an) / step)))
                gj1 = min(j1, int(math.ceil((90 - as_) / step)))
                with rasterio.open(url) as ds:
                    win = from_bounds(aw, as_, ae, an, ds.transform)
                    a = ds.read(1, window=win, out_shape=(gj1 - gj0, gi1 - gi0)).astype(np.float32)
                a[a < -1000] = np.nan
                grid[gj0 - j0:gj1 - j0, gi0 - i0:gi1 - i0] = a
                tiles += 1
    if np.isnan(grid).any():
        sys.exit("Copernicus DEM has voids over this licence; widen the bbox or use --dem terrarium")
    lon = (np.arange(i0, i1) + 0.5) * step - 180.0
    lat = 90.0 - (np.arange(j0, j1) + 0.5) * step
    # rows run north -> south; contourpy wants ascending y, so flip
    return lon, lat[::-1], grid[::-1], tiles


def rdp(pts, tol):
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = (math.hypot(px - ax, py - ay) if norm == 0
                 else abs(dy * px - dx * py + bx * ay - by * ax) / norm)
            if d > best:
                best, idx = d, i
        if best > tol and idx > 0:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(pts, keep) if k]


def seg_len_m(pts):
    tot = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        tot += math.hypot((x2 - x1) * 108400.0, (y2 - y1) * 110600.0)
    return tot



def dms(v, axis, sec=True):
    a = abs(v)
    d = int(a)
    m = int(round((a - d) * 60))
    if m >= 60:
        m = 0
        d += 1
    return "%d°%02d′%s" % (d, m, "E" if axis == "x" else "S")


def shoelace_km2(ring, lat0):
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110574.0
    a = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        a += (x1 * kx) * (y2 * ky) - (x2 * kx) * (y1 * ky)
    return abs(a) / 2.0 / 1e6


def render_detail(ax, site, design, bbox, interval=2.0, scale=20000):
    """Enlargement of the factory zones showing their surveyed 2 m contours."""
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Polygon as MplPoly

    lat0 = (bbox[0] + bbox[2]) / 2.0
    lon0 = (bbox[1] + bbox[3]) / 2.0
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110574.0

    def P(x, y):
        return ((x - lon0) * kx, (y - lat0) * ky)

    ax.set_facecolor("#fbfaf7")
    thin, thick = [], []
    for c in site:
        pts = [P(p[1], p[0]) for p in c["p"]]
        (thick if c["e"] % (interval * 5) == 0 else thin).append(pts)
    ax.add_collection(LineCollection(thin, colors=[(0.44, 0.27, 0.13, 0.85)],
                                     linewidths=0.5, zorder=2))
    ax.add_collection(LineCollection(thick, colors=[(0.34, 0.19, 0.08, 1.0)],
                                     linewidths=1.1, zorder=3))

    # label index contours, at most one every 30 mm of paper and clear of the frame
    gap = 30.0 * scale / 1000.0
    x0, x1 = P(bbox[1], lat0)[0], P(bbox[3], lat0)[0]
    y0, y1 = P(lon0, bbox[0])[1], P(lon0, bbox[2])[1]
    inset_x, inset_y = (x1 - x0) * 0.07, (y1 - y0) * 0.05
    placed = []
    for c in site:
        if c["e"] % (interval * 5) or len(c["p"]) < 8:
            continue
        for frac in (0.5, 0.3, 0.7, 0.15, 0.85):
            i = int(len(c["p"]) * frac)
            X, Y = P(c["p"][i][1], c["p"][i][0])
            if not (x0 + inset_x < X < x1 - inset_x and y0 + inset_y < Y < y1 - inset_y):
                continue
            if any(math.hypot(X - qx, Y - qy) < gap for qx, qy in placed):
                continue
            placed.append((X, Y))
            ax.text(X, Y, "%d" % round(c["e"]), fontsize=5.0, color="#4a2308",
                    ha="center", va="center", zorder=6, family="DejaVu Sans",
                    bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.8))
            break

    for d in design or []:
        xy = [P(p[1], p[0]) for p in d["r"]]
        ax.add_patch(MplPoly(xy, closed=True, fill=False, ls=(0, (5, 3)),
                             ec="#0b6bcb", lw=1.0, zorder=5))
        cx = sum(p[0] for p in xy) / len(xy)
        cy = sum(p[1] for p in xy) / len(xy)
        ax.text(cx, cy, d["n"], fontsize=6.4, color="#0b4f8f", ha="center", va="center",
                zorder=6, bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))

    ax.set_xlim(P(bbox[1], lat0)[0], P(bbox[3], lat0)[0])
    ax.set_ylim(P(lon0, bbox[0])[1], P(lon0, bbox[2])[1])
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_linewidth(0.9)
        s.set_color("#334155")


def render_sheet(lon, lat, elev, contours, licence_ring, design, others, out,
                 interval, title, scale=50000, site=None, source="SRTM ~30 m",
                 holder="", lic_no=""):
    """A3 landscape sheet at 1:N: hypsometric hillshade, labelled contours, title block."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LightSource, LinearSegmentedColormap
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Polygon as MplPoly, Rectangle
    from matplotlib.lines import Line2D

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "Noto Sans SC", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    lat0 = float(np.mean(lat))
    lon0 = float(np.mean(lon))
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110574.0

    def P(x, y):
        return ((x - lon0) * kx, (y - lat0) * ky)

    ring_xy = [P(p[0], p[1]) for p in licence_ring]
    xs = [p[0] for p in ring_xy]
    ys = [p[1] for p in ring_xy]
    pad = 300.0
    x0, x1 = min(xs) - pad, max(xs) + pad
    y0, y1 = min(ys) - pad, max(ys) + pad

    FW, FH = 420.0, 297.0
    mm_w = (x1 - x0) / scale * 1000.0
    mm_h = (y1 - y0) / scale * 1000.0
    mx = max((FW - mm_w) / 2.0, 26.0)
    head = 40.0       # title block
    my = FH - head - mm_h

    fig = plt.figure(figsize=(FW / 25.4, FH / 25.4), dpi=200)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([mx / FW, my / FH, mm_w / FW, mm_h / FH])
    ax.set_facecolor("#f7f8f9")

    u = mm_w / FW  # one mm in figure fraction

    # --- terrain: hypsometric tint x hillshade, clipped to the licence -----------
    px = (lon[1] - lon[0]) * kx
    hs = LightSource(azdeg=315, altdeg=40).hillshade(elev, vert_exag=1.6, dx=px, dy=px)
    cmap = LinearSegmentedColormap.from_list(
        "hyp", ["#eef3e4", "#e3ecc9", "#e6e0b4", "#e2cfa4", "#d9bd93", "#cdab84"])
    lo_e, hi_e = float(np.min(elev)), float(np.max(elev))
    norm = (elev - lo_e) / max(1e-9, hi_e - lo_e)
    img = np.clip(cmap(norm)[:, :, :3] * (0.42 + 0.58 * hs)[:, :, None], 0, 1)
    ext = [P(lon[0], lat[0])[0], P(lon[-1], lat[0])[0],
           P(lon[0], lat[0])[1], P(lon[0], lat[-1])[1]]
    im = ax.imshow(img, extent=ext, origin="lower", interpolation="bilinear", zorder=0)
    # terrain also covers neighbouring licences carved out of ours, otherwise that
    # notch renders as a blank hole that reads like missing data
    from matplotlib.path import Path as MPath

    def _poly_path(xy):
        return MPath([tuple(p) for p in xy] + [tuple(xy[0])],
                     [MPath.MOVETO] + [MPath.LINETO] * (len(xy) - 1) + [MPath.CLOSEPOLY])

    clip = MplPoly(ring_xy, closed=True)
    ax.add_patch(clip)
    clip.set_visible(False)
    paths = [_poly_path(ring_xy)] + [_poly_path([P(p[0], p[1]) for p in o["ring"]])
                                     for o in others or []]
    im.set_clip_path(MPath.make_compound_path(*paths), ax.transData)

    # --- contours ---------------------------------------------------------------
    minor, index = [], []
    for c in contours:
        pts = [P(p[1], p[0]) for p in c["p"]]
        (index if c["e"] % (interval * 5) == 0 else minor).append(pts)
    ax.add_collection(LineCollection(minor, colors=[(0.44, 0.27, 0.13, 0.8)],
                                     linewidths=0.5, zorder=2))
    ax.add_collection(LineCollection(index, colors=[(0.34, 0.19, 0.08, 1.0)],
                                     linewidths=1.15, zorder=3))

    # label index contours, keeping ~14 mm between labels
    placed = []
    min_gap = 14.0 / 1000.0 * scale
    for c in contours:
        if c["e"] % (interval * 5) or len(c["p"]) < 20:
            continue
        for frac in (0.5, 0.25, 0.75, 0.1, 0.9):
            i = int(len(c["p"]) * frac)
            X, Y = P(c["p"][i][1], c["p"][i][0])
            if not (x0 + 400 < X < x1 - 400 and y0 + 400 < Y < y1 - 400):
                continue
            if any((X - qx) ** 2 + (Y - qy) ** 2 < min_gap ** 2 for qx, qy in placed):
                continue
            placed.append((X, Y))
            ax.text(X, Y, "%d" % round(c["e"]), fontsize=5.6, color="#4a2308",
                    ha="center", va="center", zorder=6, family="DejaVu Sans",
                    bbox=dict(boxstyle="round,pad=0.14", fc="white", ec="none", alpha=0.78))
            break

    for o in others or []:
        xy = [P(p[0], p[1]) for p in o["ring"]]
        if o.get("own"):
            # 同一雇主的另一张证：地形连续，只画虚线界，不当成外来地块盖斜线
            ax.add_patch(MplPoly(xy, closed=True, fill=False, ls=(0, (4, 2.5)),
                                 ec="#b4143c", lw=1.1, zorder=6))
            cx = sum(p[0] for p in xy) / len(xy)
            cy = sum(p[1] for p in xy) / len(xy)
            ax.text(cx, cy, o["label"], fontsize=5.6, color="#7f1030", ha="center",
                    va="center", zorder=7,
                    bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.85))
            continue
        ax.add_patch(MplPoly(xy, closed=True, fc=(1, 1, 1, 0.22), hatch="////",
                             ec="#94a3b8", lw=0.0, zorder=4))
        ax.add_patch(MplPoly(xy, closed=True, fill=False, ls=(0, (1.5, 2)),
                             ec="#64748b", lw=0.7, zorder=4))
        cx = sum(p[0] for p in xy) / len(xy)
        cy = sum(p[1] for p in xy) / len(xy)
        ax.text(cx, cy, o["label"], fontsize=5.6, color="#475569", ha="center",
                va="center", zorder=6,
                bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.82))

    for d in design or []:
        xy = [P(p[1], p[0]) for p in d["r"]]
        ax.add_patch(MplPoly(xy, closed=True, fill=False, ls=(0, (5, 3)),
                             ec="#0b6bcb", lw=0.9, zorder=5))
        cx = sum(p[0] for p in xy) / len(xy)
        cy = sum(p[1] for p in xy) / len(xy)
        ax.text(cx, cy, d["n"], fontsize=6.2, color="#0b4f8f", ha="center",
                va="center", zorder=6,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.8))

    ax.add_patch(MplPoly(ring_xy, closed=True, fill=False, ec="#b4143c", lw=1.7, zorder=7))

    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_anchor("C")

    # --- graticule: 1 arc-minute, full DMS on the frame -------------------------
    xt = [v for v in np.arange(0, 360, 1 / 60.0) if x0 <= P(v, lat0)[0] <= x1]
    yt = [-v for v in np.arange(0, 90, 1 / 60.0) if y0 <= P(lon0, -v)[1] <= y1]
    ax.set_xticks([P(v, lat0)[0] for v in xt])
    ax.set_xticklabels([dms(v, "x") for v in xt], fontsize=5.4, color="#374151")
    ax.set_yticks([P(lon0, v)[1] for v in yt])
    ax.set_yticklabels([dms(v, "y") for v in yt], fontsize=5.4, color="#374151")
    ax.tick_params(length=2.2, width=0.5, colors="#6b7280", pad=2.0)
    ax.grid(color="#8b95a1", lw=0.25, alpha=0.35, zorder=1)
    for s in ax.spines.values():
        s.set_linewidth(1.0)
        s.set_color("#1f2937")

    # --- north arrow + scale bar (axes fractions, avoids clipping) --------------
    ax.annotate("", xy=(0.975, 0.90), xytext=(0.975, 0.76), xycoords="axes fraction",
                arrowprops=dict(arrowstyle="-|>,head_width=0.22,head_length=0.7",
                                color="#111827", lw=1.2), zorder=10)
    ax.text(0.975, 0.925, "N", transform=ax.transAxes, ha="center", va="bottom",
            fontsize=9, fontweight="bold", color="#111827", zorder=10)

    # --- scale bar (right hand column) ------------------------------------------
    bar_m = 2000
    bar_mm = bar_m / scale * 1000.0
    sb_y = my - 52.0
    fig.text((mx + 236) / FW, (sb_y + 6) / FH, "比例尺", fontsize=8.8,
             fontweight="bold", color="#111827")
    for i in range(4):
        fig.add_artist(Rectangle(((mx + 236 + bar_mm * i / 4) / FW, sb_y / FH),
                                 bar_mm / 4 / FW, 2.2 / FH,
                                 transform=fig.transFigure, zorder=10,
                                 fc="#111827" if i % 2 == 0 else "white",
                                 ec="#111827", lw=0.5))
    for v in (0, bar_m // 2, bar_m):
        fig.text((mx + 236 + bar_mm * v / bar_m) / FW, (sb_y - 1.2) / FH, "%d" % v,
                 fontsize=6.0, ha="center", va="top")
    fig.text((mx + 239 + bar_mm) / FW, (sb_y - 1.2) / FH, "m", fontsize=6.0, va="top")
    fig.text((mx + 246 + bar_mm) / FW, (sb_y - 1.2) / FH, "1 : %d（主图）" % scale,
             fontsize=6.4, va="top", color="#374151")

    # --- title block ------------------------------------------------------------
    fig.text(mx / FW, (FH - 16) / FH, title, fontsize=17, fontweight="bold", color="#0f172a")
    area = shoelace_km2(licence_ring, lat0)
    fig.text(mx / FW, (FH - 27) / FH,
             "矿证 %s%s · 面积 %.2f km² · 图幅 1330NW · 等高距 %g m（每 %g m 加粗为计曲线）"
             % (lic_no, (" · " + holder) if holder else "",
                area, interval, interval * 5), fontsize=8.6, color="#374151")
    fig.text(mx / FW, (FH - 35) / FH,
             "投影 1:%d（米制换算，中央经线 %s）· 高程基准 EGM96，数据源 %s"
             % (scale, dms(lon0, "x", sec=False), source),
             fontsize=7.6, color="#6b7280")

    # --- legend / stats / notes below the map -----------------------------------
    top_y = my - 16.0         # mm from the bottom of the sheet
    fig.text(mx / FW, (top_y + 5) / FH, "图例", fontsize=8.8, fontweight="bold", color="#111827")
    leg = [([(0.44, 0.27, 0.13, 0.9)], 0.5, "-", "首曲线  %g m" % interval),
           ([(0.34, 0.19, 0.08, 1.0)], 1.25, "-", "计曲线  %g m" % (interval * 5)),
           (["#b4143c"], 1.7, "-", "矿证边界 %s" % lic_no),
           (["#0b6bcb"], 0.9, (0, (5, 3)), "厂区设计范围（内含 2 m 实测等高线）")]
    own_o = [o for o in others or [] if o.get("own")]
    foreign = [o for o in others or [] if not o.get("own")]
    if own_o:
        leg.append((["#b4143c"], 1.1, (0, (4, 2.5)),
                    "自有矿证 %s（虚线界，地形连续）"
                    % "、".join(o["label"].replace("（同一雇主）", "") for o in own_o)))
    if foreign:
        leg.append((["#7c8794"], 0.7, (0, (1.5, 2)),
                    "相邻矿证 %s（斜线填充）"
                    % "、".join(o["label"].replace("（相邻）", "") for o in foreign)))
    yy = top_y - 2.0
    for col, lw, style, txt in leg:
        fig.add_artist(Line2D([(mx + 1) / FW, (mx + 15) / FW], [yy / FH, yy / FH],
                              color=col[0], lw=lw, ls=style))
        fig.text((mx + 18) / FW, (yy - 1.2) / FH, txt, fontsize=7.2, color="#374151")
        yy -= 6.6

    sx = mx + 126
    fig.text(sx / FW, (top_y + 5) / FH, "地形统计", fontsize=8.8, fontweight="bold", color="#111827")
    tot = sum(len(c["p"]) for c in contours)
    stats = [("高程范围", "%d – %d m" % (round(lo_e), round(hi_e))),
             ("相对高差", "%d m" % round(hi_e - lo_e)),
             ("等高线条数", "%d 段 / %d 折点" % (len(contours), tot)),
             ("等高线总长", "%.0f km" % (sum(seg_len_m(c["p"]) for c in contours) / 1000.0))]
    yy = top_y - 2.0
    for k, v in stats:
        fig.text(sx / FW, (yy - 1.2) / FH, k, fontsize=7.2, color="#6b7280")
        fig.text((sx + 30) / FW, (yy - 1.2) / FH, v, fontsize=7.2, color="#111827")
        yy -= 6.6

    nx = mx + 236
    fig.text(nx / FW, (top_y + 5) / FH, "说明", fontsize=8.8, fontweight="bold", color="#111827")
    note = ("等高线由公开 %s 数字高程模型自动生成，走向与形态可用于踏勘、选线与填图；\n"
            "单点高程误差可达 5–10 m 量级，不能替代实测地形与水准测量；局地起伏小于一个等高距\n"
            "时，图上不会出现线条。红色为矿证界线，蓝色虚线为厂区设计范围。" % source)
    fig.text(nx / FW, (top_y - 1.0) / FH, note, fontsize=7.0, color="#4b5563",
             va="top", linespacing=1.9)

    # locator inset: the licence inside the 1330NW sheet window
    ix, iy, iw, ih = mx + 236, 10.0, 92.0, 40.0
    iax = fig.add_axes([ix / FW, iy / FH, iw / FW, ih / FH])
    iax.set_facecolor("#eef2f6")
    span_x = max(0.30, (max(p[0] for p in licence_ring) - min(p[0] for p in licence_ring)) * 2.6)
    iax.set_xlim(lon0 - span_x / 2, lon0 + span_x / 2)
    iax.set_ylim(lat0 - span_x * 0.34, lat0 + span_x * 0.34)
    for o in others or []:
        iax.add_patch(MplPoly([(p[0], p[1]) for p in o["ring"]], closed=True,
                              fill=True, fc="#9ca3af", ec="#6b7280", lw=0.5, alpha=0.7, zorder=2))
    iax.add_patch(MplPoly([(p[0], p[1]) for p in licence_ring], closed=True,
                          fill=True, fc="#b4143c", ec="#7f1030", lw=0.9, alpha=0.95, zorder=3))
    iax.set_aspect(1 / math.cos(math.radians(lat0)))
    iax.grid(color="#cbd5e1", lw=0.3, zorder=1)
    iax.tick_params(labelsize=4.6, length=1.5, colors="#6b7280", pad=1)
    iax.set_xticks([30.0, 30.1, 30.2, 30.3])
    iax.set_yticks([-13.2, -13.1, -13.0])
    for s in iax.spines.values():
        s.set_linewidth(0.6)
        s.set_color("#94a3b8")
    fig.text((ix + 2) / FW, (iy + ih + 2.5) / FH, "位置索引（灰=相邻矿证）", fontsize=7.0, color="#374151")

    # --- 1:10 000 enlargement of the factory zones ------------------------------
    if site and design:
        la = [p[0] for d in design for p in d["r"]]
        lo_ = [p[1] for d in design for p in d["r"]]
        bbox = [min(la) - 0.0008, min(lo_) - 0.0008, max(la) + 0.0008, max(lo_) + 0.0008]
        lat_c = (bbox[0] + bbox[2]) / 2.0
        mw = (bbox[3] - bbox[1]) * 111320.0 * math.cos(math.radians(lat_c))
        mh = (bbox[2] - bbox[0]) * 110574.0
        box_w, box_h = 118.0, my - 46.0
        need = 1000.0 * max(mw / box_w, mh / box_h)     # scale denominator needed to fit
        dsc = next((s for s in (5000, 7500, 10000, 12500, 15000, 20000, 25000, 30000, 40000)
                    if s >= need), 50000)
        dw, dh = mw / dsc * 1000.0, mh / dsc * 1000.0
        dy = 10.0
        dax = fig.add_axes([mx / FW, dy / FH, dw / FW, dh / FH])
        render_detail(dax, site, design, bbox, scale=dsc)
        fig.text(mx / FW, (dy + dh + 3) / FH,
                 "厂区放大 1:%s（实测 2 m 等高线）" % format(int(round(dsc)), ","),
                 fontsize=8.0, color="#0f172a", fontweight="bold")

        # footprint of the enlargement on the main map
        fx0, fy0 = P(bbox[1], bbox[0])
        fx1, fy1 = P(bbox[3], bbox[2])
        ax.add_patch(Rectangle((fx0, fy0), fx1 - fx0, fy1 - fy0,
                               fill=False, ec="#0b6bcb", lw=0.9, zorder=8))

        fig.text((mx + dw + 6) / FW, (dy + dh - 2) / FH,
                 "厂区实测地形：等高距 2 m，共 %d 条线；\n"
                 "矿区其余部分为 %s %g m 等高线。" % (len(site), source, interval),
                 fontsize=7.0, color="#4b5563", va="top", linespacing=1.9)

    fig.text((FW - 24) / FW, 8 / FH, "ecobox · 野外取样", fontsize=7.2,
             color="#9ca3af", ha="right")

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor="white")
    if out.suffix.lower() == ".png":
        fig.savefig(out.with_suffix(".pdf"), facecolor="white")
    plt.close(fig)
    print("sheet -> %s (%.0f x %.0f mm at 1:%d)" % (out, FW, FH, scale))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--area", default="serenje-1330nw")
    ap.add_argument("--licence", default="42881")
    ap.add_argument("--merge", default="",
                    help="同一雇主的其他矿证，等高线一并连续覆盖（逗号分隔，如 36413）")
    ap.add_argument("--pack", default="geo_packs/serenje.json")
    ap.add_argument("--dem", choices=("copernicus", "terrarium"), default="copernicus",
                    help="elevation source: GLO-30 COG read over HTTP (default) or terrarium tiles")
    ap.add_argument("--z", type=int, default=13, help="terrarium zoom (13 = ~19 m/px)")
    ap.add_argument("--interval", type=float, default=10.0, help="contour interval, m")
    ap.add_argument("--sigma", type=float, default=1.0, help="gaussian smoothing, px")
    ap.add_argument("--tol", type=float, default=5.0, help="simplify tolerance, m")
    ap.add_argument("--min-len", type=float, default=150.0, help="drop shorter lines, m")
    ap.add_argument("--sheet", help="also render a printable A3 sheet here (.png/.pdf)")
    ap.add_argument("--cut-design", action="store_true", default=True)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--no-pack", action="store_true",
                    help="只出 A3 图，不写 pack/index（避免白白 +1 版让手机重下）")
    a = ap.parse_args()

    props, ring = load_ring(a.area, a.licence)
    print("licence %s  %s  %d vertices" % (props.get("no"), props.get("name"), len(ring)))
    merged = [m.strip() for m in (a.merge or "").split(",") if m.strip()]
    own = []
    for no in merged:
        p2, r2 = load_ring(a.area, no)
        own.append((str(p2.get("no")), r2))
        print("merge %s  %s  %d vertices（同一雇主，等高线连续覆盖）"
              % (p2.get("no"), " ".join(str(p2.get("name") or "").split()), len(r2)))

    cache = ROOT / ".cache" / "dem" / str(a.z)
    cache.mkdir(parents=True, exist_ok=True)
    if a.dem == "copernicus":
        lon, lat, elev, ntl = dem_grid_copernicus(ring, cache)
        print("dem copernicus GLO-30: %d tile(s), %d x %d px (~30 m/px), %.0f-%.0f m"
              % (ntl, elev.shape[1], elev.shape[0], elev.min(), elev.max()))
        src = "copernicus GLO-30"
    else:
        lon, lat, elev, ntl = dem_grid(ring, a.z, cache)
        print("dem z%d: %d tiles, %d x %d px (~%.0f m/px), %.0f-%.0f m"
              % (a.z, ntl, elev.shape[1], elev.shape[0],
                 156543.03392 * math.cos(math.radians(-13.13)) / (2 ** a.z),
                 elev.min(), elev.max()))
        src = "aws-terrarium z%d" % a.z

    z = gaussian_filter(elev, a.sigma) if a.sigma > 0 else elev

    licence = Polygon([(p[0], p[1]) for p in ring]).buffer(0)
    clip = unary_union([licence] + [Polygon([(p[0], p[1]) for p in r]).buffer(0)
                                    for _, r in own]).buffer(0)
    if own:
        print("contour mask = %d 个自有矿证的并集（%.2f km²）"
              % (1 + len(own), clip.area * 111320.0 * 110574.0
                 * math.cos(math.radians(float(np.mean([p[1] for p in ring])))) / 1e6))
    cuts = []
    pack = json.loads((ROOT / a.pack).read_text(encoding="utf-8-sig"))
    if a.cut_design:
        for d in pack.get("design") or []:
            g = Polygon([(p[1], p[0]) for p in d["r"]]).buffer(0)
            if g.is_valid and g.area > 0:
                cuts.append(g)
        if cuts:
            clip = clip.difference(unary_union(cuts).buffer(0))
            print("cut out %d factory zone(s) from the contour mask" % len(cuts))

    lo = math.ceil(z.min() / a.interval) * a.interval
    hi = math.floor(z.max() / a.interval) * a.interval
    levels = np.arange(lo, hi + a.interval * 0.5, a.interval)
    cg = contourpy.contour_generator(x=lon, y=lat, z=z, name="serial",
                                     line_type=contourpy.LineType.Separate,
                                     corner_mask=False)
    tol_deg = a.tol / 110600.0
    out, total_len, dropped = [], 0.0, 0
    for lev in levels:
        for arr in cg.lines(float(lev)):
            if len(arr) < 2:
                continue
            geom = LineString([(float(x), float(y)) for x, y in arr]).intersection(clip)
            parts = getattr(geom, "geoms", [geom])
            for g in parts:
                if g.is_empty or g.geom_type != "LineString":
                    continue
                pts = list(g.coords)
                if seg_len_m(pts) < a.min_len:
                    dropped += 1
                    continue
                pts = rdp(pts, tol_deg)
                if len(pts) < 2:
                    dropped += 1
                    continue
                la = [p[1] for p in pts]
                lo_ = [p[0] for p in pts]
                out.append({"e": float(lev), "k": "region",
                            "p": [[round(y, 5), round(x, 5)] for x, y in pts],
                            "b": [round(min(la), 5), round(min(lo_), 5),
                                  round(max(la), 5), round(max(lo_), 5)]})
                total_len += seg_len_m(pts)

    pts_n = sum(len(c["p"]) for c in out)
    print("contours: %d lines, %d points, %.1f km of line, %d slivers dropped"
          % (len(out), pts_n, total_len / 1000, dropped))
    print("levels %g-%g m every %g m" % (lo, hi, a.interval))

    if a.sheet:
        others = []
        doc = json.loads((ROOT / "geo" / a.area / "licences.geojson").read_text(encoding="utf-8-sig"))
        for f in doc.get("features") or []:
            if str(f["properties"].get("no")) == str(a.licence):
                continue
            no = str(f["properties"].get("no"))
            is_own = no in [m[0] for m in own]
            others.append({"ring": f["geometry"]["coordinates"][0],
                           "own": is_own,
                           "label": ("%s-HQ-SEL（同一雇主）" if is_own else "%s-HQ-SEL（相邻）") % no
                           if "SEL" in (f["properties"].get("name") or "")
                           else ("%s（同一雇主）" if is_own else "%s（相邻）") % no})
        render_sheet(lon, lat, z, out, ring, pack.get("design"), others, a.sheet,
                     a.interval, "%s 矿区等高线图" % props.get("no"),
                     site=[c for c in pack.get("contours") or [] if c.get("k") != "region"],
                     source=("Copernicus GLO-30" if a.dem == "copernicus" else "SRTM ~30 m"),
                     holder=" ".join(str(props.get("name") or "").split()),
                     lic_no=str(props.get("no")))
        print("sheet neighbours:", [o["label"] for o in others])

    if a.dry or a.no_pack:
        if a.dry:
            blob = json.dumps(out, separators=(",", ":"))
            print("dry run: would add %.0f KB" % (len(blob.encode()) / 1024))
        return

    site = [c for c in pack.get("contours") or [] if c.get("k") != "region"]
    for c in site:
        c.setdefault("k", "site")
    pack["contours"] = site + out
    pack["contour_meta"] = {"region": {"licence": props.get("no"), "interval": a.interval,
                                       "src": src,
                                       "covers": [str(props.get("no"))] + [m[0] for m in own],
                                       "vintage": "Copernicus GLO-30 (1 arcsec)"
                                       if a.dem == "copernicus" else "SRTM ~30 m"}}
    pack["v"] = int(pack.get("v") or 1) + 1
    body = json.dumps(pack, ensure_ascii=False, separators=(",", ":"))
    (ROOT / a.pack).write_text(body, encoding="utf-8", newline="\n")
    # the app only re-downloads a pack when index.json advertises the new v
    idx_path = ROOT / "geo_packs" / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    for x in idx.get("packs") or []:
        if x.get("id") == pack.get("id"):
            x["v"] = pack["v"]
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")),
                        encoding="utf-8", newline="\n")
    print("pack %s -> %.0f KB (v%d), region contour share %.0f KB"
          % (a.pack, len(body.encode()) / 1024, pack["v"],
             len(json.dumps(out, separators=(",", ":")).encode()) / 1024))


if __name__ == "__main__":
    main()
