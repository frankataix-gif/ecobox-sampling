"""最新影像瓦片包：把 Sentinel-2（10 m）做成矿区可离线用的底图。

为什么单独做一套，而不是直接换掉卫星图：
  Esri 的 1 m 影像在赞比亚乡村大约一年更新一次（2025-11 版，见 devtools/check_imagery_date.py），
  Sentinel-2 每 5 天过境一次、免费、可商用，但只有 10 m。所以两套分工：
  1 m 看细节（Esri，已在用），10 m 看变化（这一套，每季度重跑一次）。

产物是标准 XYZ 瓦片 + 一份 manifest.json，App 从 manifest 里读覆盖范围和级别，
放到 s2tiles/ 下、由 sampling_worker 从 R2 发出去（push_sampling.py 会整目录上传）。

用法：
    py -3.12 devtools/build_s2_tiles.py --check          # 只看最近有哪些景、覆盖够不够
    py -3.12 devtools/build_s2_tiles.py                  # 生成 s2tiles/（默认 z11–z14）
    py -3.12 devtools/build_s2_tiles.py --date 2026-10-27
    py -3.12 devtools/build_s2_tiles.py --upload         # 生成后上传到 R2（sampling/s2tiles/）

数据来源：AWS 开放数据上的 Sentinel-2 L2A COG（Copernicus，免费且允许商用）。
注意别用 EOX 的 s2cloudless 年度镶嵌：2018 年起是 CC BY-NC-SA，禁止商用。
"""
import argparse
import io
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window, from_bounds as win_from_bounds

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAC = "https://earth-search.aws.element84.com/v1/search"
UA = {"User-Agent": "ecobox-sampling/1.0 (+build_s2_tiles)"}
TILE = 256
JPEG_Q = 82
DEFAULT_BB = (29.9, -13.5, 30.9, -12.3)   # 42881+43131 两个矿权及周边，与 App 里「矿区范围」一致
DEFAULT_Z = (11, 14)                     # 10 m 在 z14 已是原生分辨率，再往上只是插值


def log(msg):
    print(msg, flush=True)


# ---------- 选景 ----------

def stac_search(bb, cloud, limit=60):
    body = json.dumps({
        "collections": ["sentinel-2-l2a"],
        "bbox": list(bb),
        "limit": limit,
        "query": {"eo:cloud_cover": {"lt": cloud}},
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
    }).encode()
    req = urllib.request.Request(STAC, data=body, method="POST",
                                 headers=dict(UA, **{"Content-Type": "application/json"}))
    return json.loads(urllib.request.urlopen(req, timeout=120).read().decode())["features"]


def scene_of(f):
    p = f["properties"]
    return {
        "id": f["id"],
        "date": p["datetime"][:10],
        "cloud": float(p.get("eo:cloud_cover", -1)),
        "platform": p.get("platform", ""),
        "bbox": tuple(f["bbox"]),
        "tci": f["assets"]["visual"]["href"],
    }


def inter(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def area(bb):
    return max(0.0, bb[2] - bb[0]) * max(0.0, bb[3] - bb[1])


def coverage(bb, scenes):
    """并集覆盖面积占比。景之间互相重叠，粗略按逐景裁剪后求和再截断。"""
    covered = sum(area(inter(bb, s["bbox"])) for s in scenes)
    return min(1.0, covered / area(bb))


def pick_scenes(feats, bb, max_days=180, max_set_cloud=3.0):
    """挑一组景：整组取同一天拍的，避免接缝和色调跳变。

    Sentinel-2 单景 110×110 km，矿区 110×133 km 横跨 4 景（2×2），
    同一天的 4 景是同一轨连续拍摄。优先「整组能覆盖满、且组内最差云量也低」的最新一天：
    2026-12-04 只有 2 景（56%），2026-11-24 有 4 景且都 ≤1%。
    """
    scenes = [scene_of(f) for f in feats]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max_days)).strftime("%Y-%m-%d")
    scenes = [s for s in scenes if s["date"] >= cutoff]
    by_date = {}
    for s in scenes:
        by_date.setdefault(s["date"], []).append(s)
    for d in by_date:
        by_date[d].sort(key=lambda s: (s["cloud"], s["id"]))

    dates = sorted(by_date, reverse=True)
    pick = None
    for limit in (max_set_cloud, 100.0):   # 先挑整组都很干净的，不行再放宽
        for d in dates:
            group = by_date[d]
            worst = max(s["cloud"] for s in group)
            cov = coverage(bb, group)
            if cov >= 0.999 and worst <= limit:
                pick = (d, group)
                break
        if pick:
            break

    if pick:
        log("  用 %s 的 %d 景（云 %.1f%%–%.1f%%），单日覆盖 %.1f%%"
            % (pick[0], len(pick[1]), min(s["cloud"] for s in pick[1]),
               max(s["cloud"] for s in pick[1]), coverage(bb, pick[1]) * 100))
        return pick[1]

    # 没有哪一天能单独铺满：拿最新的一天，缺的部分用别的日期补（会有接缝，日志里写明）
    chosen, seen = [], set()
    for d in dates:
        group = [s for s in by_date[d] if s["id"] not in seen]
        if not group:
            continue
        chosen += group
        seen |= {s["id"] for s in group}
        log("  补 %s 的 %d 景，合并覆盖 %.1f%%"
            % (d, len(group), coverage(bb, chosen) * 100))
        if coverage(bb, chosen) >= 0.999:
            break
    log("  ⚠️ 跨日期拼接，接缝处可能看得出日期差异")
    return chosen


# ---------- 下载 ----------

def download(scene, cache):
    os.makedirs(cache, exist_ok=True)
    safe = scene["id"].replace("/", "_")
    path = os.path.join(cache, safe + ".tif")
    if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
        log("  复用缓存 %s" % os.path.basename(path))
        return path
    tmp = path + ".part"
    t0 = time.time()
    with urllib.request.urlopen(urllib.request.Request(scene["tci"], headers=UA), timeout=300) as r, \
            open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    os.replace(tmp, path)
    log("  下载 %-24s %6.1f MB  %.0fs" % (scene["id"], os.path.getsize(path) / 1048576,
                                          time.time() - t0))
    return path


# ---------- 瓦片几何 ----------

def tile_bbox_merc(z, x, y):
    n = 2.0 ** z
    span = 2 * math.pi * 6378137.0
    return (x / n * span - span / 2, span / 2 - (y + 1) / n * span,
            (x + 1) / n * span - span / 2, span / 2 - y / n * span)


def tile_bbox_wgs(z, x, y):
    n = 2.0 ** z
    lo = x / n * 360 - 180
    hi = (x + 1) / n * 360 - 180
    lat = lambda t: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * t / n))))
    return (lo, lat(y + 1), hi, lat(y))


def tiles_for(bb, z):
    n = 2 ** z
    x0 = int((bb[0] + 180) / 360 * n)
    x1 = int((bb[2] + 180) / 360 * n)
    r = math.radians
    y0 = int((1 - math.log(math.tan(r(bb[3])) + 1 / math.cos(r(bb[3]))) / math.pi) / 2 * n)
    y1 = int((1 - math.log(math.tan(r(bb[1])) + 1 / math.cos(r(bb[1]))) / math.pi) / 2 * n)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def cov_frac(tb, sb):
    """瓦片面积里有多少落在景的包络内（0–1）。"""
    return area(inter(tb, sb)) / max(1e-9, area(tb))


def render(tz, tx, ty, scenes, datasets):
    lo, la, hi, lb = tile_bbox_wgs(tz, tx, ty)
    tb = (lo, la, hi, lb)
    order = sorted(scenes, key=lambda s: -cov_frac(tb, s["bbox"]))
    order = [s for s in order if cov_frac(tb, s["bbox"]) > 0.001]
    if not order:
        return None

    mx0, my0, mx1, my1 = tile_bbox_merc(tz, tx, ty)
    dst_t = from_bounds(mx0, my0, mx1, my1, TILE, TILE)
    dst_px = 156543.03392 * math.cos(math.radians((la + hi) / 2)) / (2 ** tz)
    out = np.zeros((3, TILE, TILE), np.uint8)
    filled = np.zeros((TILE, TILE), bool)

    for sc in order:
        ds = datasets[sc["id"]]
        tr = Transformer.from_crs("EPSG:4326", ds.crs, always_xy=True)
        xs, ys = tr.transform([lo, hi, lo, hi], [la, la, hi, hi])
        pad = 64
        try:
            win = win_from_bounds(min(xs) - pad * 10, min(ys) - pad * 10,
                                  max(xs) + pad * 10, max(ys) + pad * 10, ds.transform)
        except Exception:
            continue
        win = win.round_offsets().round_lengths().intersection(Window(0, 0, ds.width, ds.height))
        if win.width < 2 or win.height < 2:
            continue
        src = ds.read([1, 2, 3], window=win)
        src_t = ds.window_transform(win)
        src_px = abs(ds.transform.a)
        res = Resampling.average if src_px < dst_px * 1.5 else Resampling.bilinear
        part = np.zeros((3, TILE, TILE), np.uint8)
        reproject(src, part, src_transform=src_t, src_crs=ds.crs,
                  dst_transform=dst_t, dst_crs="EPSG:3857", resampling=res,
                  src_nodata=0, dst_nodata=0)
        hit = part.any(axis=0)
        take = hit & ~filled
        if take.any():
            out[:, take] = part[:, take]
            filled |= take
        if filled.mean() > 0.995:
            break
    if not filled.any():
        return None
    # 边界瓦片只被影像盖住一部分：剩下的用已覆盖部分的均色补齐，
    # 否则下载任务里会有一小撮 404，用户点一次「下载矿区范围」就看到「失败 9 张」。
    if not filled.all():
        out[:, ~filled] = out[:, filled].mean(axis=1, keepdims=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", default=",".join("%g" % v for v in DEFAULT_BB))
    ap.add_argument("--z", default="%d-%d" % DEFAULT_Z)
    ap.add_argument("--cloud", type=float, default=20.0)
    ap.add_argument("--days", type=int, default=180)
    ap.add_argument("--date", default="", help="指定拍摄日期 YYYY-MM-DD，默认取最新一组合格影像")
    ap.add_argument("--out", default=os.path.join(ROOT, "s2tiles"))
    ap.add_argument("--cache", default=os.path.join(ROOT, ".cache", "s2"))
    ap.add_argument("--check", action="store_true", help="只列候选景，不生成")
    ap.add_argument("--keep-cache", action="store_true", help="保留下载的原始 COG")
    ap.add_argument("--limit", type=int, default=0, help="只生成前 N 张（调试用）")
    a = ap.parse_args()

    bb = tuple(float(v) for v in a.bbox.split(","))
    t = a.z.split("-")
    zlo, zhi = int(t[0]), int(t[-1])
    log("范围 %s  级别 z%d–z%d  云量<%.0f%%" % (["%.3f" % v for v in bb], zlo, zhi, a.cloud))

    feats = stac_search(bb, a.cloud)
    if not feats:
        raise SystemExit("这个范围近期没有云量合格的景")
    if a.date:
        feats = [f for f in feats if f["properties"]["datetime"][:10] == a.date]
        if not feats:
            raise SystemExit("指定日期没有合格的景：%s" % a.date)
    scenes = pick_scenes(feats, bb, a.days)
    log("共 %d 景：%s" % (len(scenes), ", ".join(s["id"] for s in scenes)))
    cov = coverage(bb, scenes)
    if cov < 0.99:
        log("⚠️ 覆盖只有 %.1f%%，边缘会留灰底" % (cov * 100))
    if a.check:
        for s in scenes:
            log("  %s  %-24s 云 %4.1f%%  %s" % (s["date"], s["id"], s["cloud"], s["tci"].rsplit("/", 1)[-1]))
        return

    for s in scenes:
        s["path"] = download(s, a.cache)

    datasets = {s["id"]: rasterio.open(s["path"]) for s in scenes}
    os.makedirs(a.out, exist_ok=True)
    total_bytes = 0
    counts = {}
    try:
        jobs = []
        for z in range(zlo, zhi + 1):
            jobs += tiles_for(bb, z)
        if a.limit:
            jobs = jobs[:a.limit]
        log("要生成 %d 张瓦片" % len(jobs))
        t0 = time.time()
        for i, (z, x, y) in enumerate(jobs, 1):
            arr = render(z, x, y, scenes, datasets)
            if arr is None:
                continue
            d = os.path.join(a.out, str(z), str(x))
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, "%d.jpg" % y)
            Image.fromarray(np.transpose(arr, (1, 2, 0))).save(p, quality=JPEG_Q, optimize=True)
            total_bytes += os.path.getsize(p)
            counts[z] = counts.get(z, 0) + 1
            if i % 200 == 0 or i == len(jobs):
                log("  %d/%d  %5.1f MB  %.0fs" % (i, len(jobs), total_bytes / 1048576, time.time() - t0))
    finally:
        for ds in datasets.values():
            ds.close()

    newest = max(s["date"] for s in scenes)
    # 每个级别实际写到磁盘的 x → y 范围：边界上有些瓦片完全落在影像外（不生成），
    # 按这张表建下载任务，才不会去请求那几张不存在的瓦片。
    cols = {}
    for z, c in counts.items():
        zdir = os.path.join(a.out, str(z))
        per = {}
        for x in os.listdir(zdir):
            ys = [int(f.split(".")[0]) for f in os.listdir(os.path.join(zdir, x))]
            per[x] = [min(ys), max(ys)]
        cols[str(z)] = per
    man = {
        "id": "s2-" + newest,
        "date": newest,
        "cloud": round(max(s["cloud"] for s in scenes), 2),
        "platform": scenes[0]["platform"],
        "scenes": [s["id"] for s in scenes],
        "bbox": [round(v, 4) for v in bb],
        "z": [zlo, zhi],
        "tiles": sum(counts.values()),
        "mb": round(total_bytes / 1048576, 2),
        "by_zoom": {str(k): v for k, v in sorted(counts.items())},
        "cols": cols,
        "attrib": "Contains modified Copernicus Sentinel data %s" % newest,
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    with io.open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    log("完成：%d 张 / %.1f MB / z%d–z%d → %s"
        % (man["tiles"], man["mb"], zlo, zhi, os.path.relpath(a.out, ROOT)))

    if not a.keep_cache:
        for s in scenes:
            try:
                os.remove(s["path"])
            except OSError:
                pass

    log("发布：py -3.12 ops/push_sampling.py   （s2tiles 已在 DIRS 里，只会传变动的文件）")


if __name__ == "__main__":
    main()
