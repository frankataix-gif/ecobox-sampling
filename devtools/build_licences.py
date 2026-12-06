# -*- coding: utf-8 -*-
"""把工作台「资产 → 矿证」的登记数据转成 App 用的 licences.json。

输入（任选其一）：
  · 工作台矿证页的存档 JSON：{"companies":[…],"apps":[…]}（licence.html 的 license_helper / licence_state）
  · 已归一化的 {"licences":[…]}（重排字段用，例如手工补编号后再跑一遍）
  · apps 数组本身

输出：
  {"version":1,"updated":"YYYY-MM-DD","note":"…","licences":[{no,name,holder,type,status,
   valid_from,valid_to,commodities,area_id,center,ring,bbox,info}]}

坐标一律 GeoJSON 顺序：ring = [[lon,lat],…]，bbox = [minLon,minLat,maxLon,maxLat]，center = [lon,lat]。
其它字段（geology / reports / intro 等）原样保留，重排时不会丢。
没有编号或没有角点的证照样写进台账（App 里能看、能搜），只是地图上画不出来。

用法：
  py -3.12 devtools/build_licences.py lic-state.json licences.json
  py -3.12 devtools/build_licences.py lic-state.json --check   # 只校验，不写
"""
import io
import json
import os
import re
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LIC_TYPE = {
    "LEL": "Large Scale Exploration Licence",
    "SEL": "Small Scale Exploration Licence",
    "ML": "Large Scale Mining Licence",
    "MSL": "Small Scale Mining Licence",
}
STATUS = {
    "prep": "pending", "submitted": "pending", "paid": "pending",
    "granted": "active", "rejected": "rejected", "abandoned": "abandoned",
    "active": "active", "expired": "expired", "suspended": "suspended",
}
DMS = re.compile(r"(\d+(?:\.\d+)?)\s*[°ºdD:\s]\s*(\d+(?:\.\d+)?)?\s*['′mM:\s]\s*(\d+(?:\.\d+)?)?\s*(?:\"|″|'')?\s*([NSEW])?", re.I)
DEC = re.compile(r"^(-?\d+(?:\.\d+)?)\s*([NSEW])?$", re.I)


def coord(v):
    """角点 → (lat, lon)；认不出来返回 None。

    支持 {lat,lng}、"13°08'48.00\"S"、"13 08 48 S"、"-13.146667 S" 这几种写法。
    """
    if isinstance(v, dict):
        lat = v.get("lat", v.get("latitude"))
        lon = v.get("lon", v.get("lng", v.get("longitude")))
        try:
            return float(lat), float(lon)
        except (TypeError, ValueError):
            return None
    s = str(v or "").strip()
    if not s:
        return None
    m = DEC.match(s)
    if m:
        val = float(m.group(1))
        hemi = (m.group(2) or "").upper()
        if hemi in ("S", "W"):
            val = -abs(val)
        return val
    m = DMS.search(s)
    if not m:
        return None
    d = float(m.group(1) or 0)
    mi = float(m.group(2) or 0)
    se = float(m.group(3) or 0)
    hemi = (m.group(4) or "").upper()
    val = d + mi / 60 + se / 3600
    if hemi in ("S", "W"):
        val = -val
    return round(val, 6)


def ring_of(coords):
    """角点列表 → [[lon,lat],…]（GeoJSON 顺序，和 bbox / center 一致）。

    工作台的角点是一条一条录的，没写归属；带 N/S 的当纬度、带 E/W 的当经度，
    其余按数值域判断（|v|≤90 是纬度）。纬度和经度各自按录入顺序配对。
    """
    lats, lons = [], []
    for c in coords or []:
        v = coord(c)
        if v is None:
            continue
        raw = str(c)
        if re.search(r"[NS]", raw, re.I):
            lats.append(v)
        elif re.search(r"[EW]", raw, re.I):
            lons.append(v)
        elif isinstance(c, dict):
            lats.append(v[0])
            lons.append(v[1])
        elif abs(v) <= 90:
            lats.append(v)
        else:
            lons.append(v)
    ring = []
    for i in range(min(len(lats), len(lons))):
        ring.append([round(lons[i], 6), round(lats[i], 6)])
    return ring


def bbox(ring):
    """[[lon,lat],…] → [minLon,minLat,maxLon,maxLat]（与 areas.json 的 bbox 同序）。"""
    if not ring:
        return None
    lo = [p[0] for p in ring]
    la = [p[1] for p in ring]
    return [min(lo), min(la), max(lo), max(la)]


def center(ring):
    """[[lon,lat],…] → [lon,lat]。"""
    if not ring:
        return None
    return [round(sum(p[0] for p in ring) / len(ring), 5),
            round(sum(p[1] for p in ring) / len(ring), 5)]


def load_areas():
    p = os.path.join(ROOT, "areas.json")
    if not os.path.exists(p):
        return []
    try:
        doc = json.load(io.open(p, encoding="utf-8"))
    except ValueError:
        return []
    return [a for a in (doc.get("areas") or doc.get("regions") or []) if a.get("id")]


def area_at(areas, lon, lat):
    for a in areas:
        b = a.get("bbox") or []
        if len(b) < 4:
            continue
        if b[1] <= lat <= b[3] and b[0] <= lon <= b[2]:
            return a["id"]
    return ""


def lic_no(app):
    for k in ("no", "licNo", "licence_no", "licenceNo", "number"):
        v = app.get(k)
        if v:
            return str(v).strip()
    area = app.get("area") or {}
    for k in ("no", "licNo", "prevLic"):
        v = area.get(k)
        if v:
            return str(v).strip()
    return ""


def commodities(app):
    raw = app.get("commodity") or app.get("commodities") or ""
    if isinstance(raw, list):
        items = raw
    else:
        items = re.split(r"[,，、/;；\s]+", str(raw))
    return [x.strip() for x in items if x.strip()]


def valid_dates(app):
    area = app.get("area") or {}
    frm = app.get("valid_from") or app.get("validFrom") or area.get("validFrom") or ""
    to = app.get("valid_to") or app.get("validTo") or area.get("validTo") or ""
    if not frm:
        for t in app.get("timeline") or []:
            if str(t.get("type") or "") in ("获批", "granted") and t.get("t"):
                frm = str(t["t"])[:10]
                break
    return str(frm)[:10], str(to)[:10]


def from_apps(doc, areas):
    companies = {c.get("id"): c for c in (doc.get("companies") or []) if c.get("id")}
    out = []
    for a in doc.get("apps") or []:
        st = STATUS.get(str(a.get("status") or "prep").lower(), str(a.get("status") or ""))
        if st in ("rejected", "abandoned"):
            continue
        area = a.get("area") or {}
        ring = ring_of(area.get("coords"))
        bb = bbox(ring)
        co = companies.get(a.get("companyId")) or {}
        holder = co.get("name") or a.get("applicantName") or ""
        no = lic_no(a)
        typ = str(a.get("type") or "")
        frm, to = valid_dates(a)
        km2 = area.get("km2")
        plac = ", ".join(x for x in (area.get("province"), area.get("district")) if x)
        info = [{"k": "持有人", "v": holder},
                {"k": "许可证类型", "v": LIC_TYPE.get(typ, typ)},
                {"k": "许可证状态", "v": st},
                {"k": "批准时间", "v": frm},
                {"k": "到期时间", "v": to},
                {"k": "地区", "v": plac},
                {"k": "产区面积", "v": "%s km²" % km2 if km2 else ""},
                {"k": "矿产", "v": ", ".join(commodities(a))}]
        ctr = center(ring)
        row = {
            "no": no,
            "name": str(a.get("label") or "").strip(),
            "holder": holder,
            "type": LIC_TYPE.get(typ, typ),
            "status": st,
            "valid_from": frm,
            "valid_to": to,
            "commodities": commodities(a),
            "area_id": area_at(areas, *ctr) if ctr else "",
            "center": ctr,
            "ring": ring,
            "bbox": bb,
            "info": [i for i in info if i["v"]],
        }
        out.append(row)
    return out


def normalize(rows):
    out, seen = [], set()
    for r in rows:
        no = str(r.get("no") or "").strip()
        if no:
            key = no.lower()
            if key in seen:
                continue
            seen.add(key)
        ring = [[float(p[0]), float(p[1])] for p in (r.get("ring") or []) if len(p) >= 2]
        bb = r.get("bbox")
        if not (isinstance(bb, list) and len(bb) == 4 and all(isinstance(x, (int, float)) for x in bb)):
            bb = bbox(ring)
        ctr = r.get("center")
        if not (isinstance(ctr, list) and len(ctr) == 2):
            ctr = center(ring)
        # 保留台账里的其它内容（地质描述 / 报告 / 项目介绍…），只覆盖程序算出来的字段
        row = dict(r)
        row.update({
            "no": no,
            "name": str(r.get("name") or "").strip(),
            "holder": str(r.get("holder") or "").strip(),
            "type": str(r.get("type") or LIC_TYPE.get(no.rsplit("-", 1)[-1], "")),
            "status": STATUS.get(str(r.get("status") or "").lower(), str(r.get("status") or "")),
            "valid_from": str(r.get("valid_from") or "")[:10],
            "valid_to": str(r.get("valid_to") or "")[:10],
            "commodities": [str(x) for x in (r.get("commodities") or []) if str(x).strip()],
            "area_id": str(r.get("area_id") or ""),
            "center": ctr,
            "ring": ring,
            "info": [{"k": str(i.get("k") or ""), "v": str(i.get("v") or "")}
                     for i in (r.get("info") or []) if i.get("k")],
        })
        if bb:
            row["bbox"] = bb   # [minLon,minLat,maxLon,maxLat]，与 areas.json 一致
            row.pop("bb", None)
        out.append(row)
    out.sort(key=lambda r: r["no"])
    return out


def main(argv):
    if not argv:
        sys.exit(__doc__)
    src = argv[0]
    check = "--check" in argv
    args = [a for a in argv if not a.startswith("--")]
    out_path = args[1] if len(args) > 1 else os.path.join(ROOT, "licences.json")

    doc = json.load(io.open(src, encoding="utf-8"))
    areas = load_areas()
    if isinstance(doc, list):
        rows = normalize(doc)
    elif isinstance(doc, dict) and doc.get("licences") is not None:
        rows = normalize(doc["licences"])
    else:
        rows = normalize(from_apps(doc, areas))

    no_ring = [r for r in rows if len(r["ring"]) < 3]
    print("矿证 %d 条 · 有边界 %d · 无边界 %d" % (len(rows), len(rows) - len(no_ring), len(no_ring)))
    for r in no_ring:
        print("  无边界：%s %s" % (r["no"] or "(无编号)", r["name"]))
    if check:
        return

    doc_out = {
        "version": 1,
        "updated": date.today().isoformat(),
        "note": "公开文件：只含可发布矿证。仅本地矿证见 licences.local.json。",
        "licences": rows,
    }
    io.open(out_path, "w", encoding="utf-8").write(
        json.dumps(doc_out, ensure_ascii=False, indent=1) + "\n")
    print("已写入 %s" % os.path.relpath(out_path, ROOT))


if __name__ == "__main__":
    main(sys.argv[1:])
