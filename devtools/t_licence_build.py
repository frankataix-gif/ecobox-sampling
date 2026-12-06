# -*- coding: utf-8 -*-
"""矿证台账生成：工作台登记 → licences.json（角点解析 / 状态映射 / 矿区归属 / 幂等）。"""
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import build_licences as B

bad = 0


def check(name, cond, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        bad += 1


# 工作台矿证页的形状：公司 + 申请（granted 的那条带角点）
STATE = {
    "v": 1,
    "companies": [{"id": "co1", "name": "MAMANGA MINING LIMITED", "kind": "company"},
                  {"id": "co2", "name": "THE BIG SHOFOLO ENTERPRISES LIMITED"}],
    "apps": [
        {"id": "a1", "type": "SEL", "label": "Serenje 1330NW 小矿证", "companyId": "co1",
         "commodity": "Ta, Nb, Li", "status": "granted", "no": "36413-HQ-SEL",
         "timeline": [{"t": "2026-10-12", "type": "获批"}],
         "area": {"province": "Central", "district": "Serenje", "km2": 9.8,
                  "coords": ["13°08'48.00\"S", "30°04'18.00\"E", "13°09'36.00\"S",
                             "30°04'18.00\"E", "13°09'36.00\"S", "30°05'24.00\"E",
                             "13°08'48.00\"S", "30°05'24.00\"E"], "validTo": "2030-10-11"}},
        # 审批中：进台账（能看能搜），没有角点画不出来
        {"id": "a2", "type": "LEL", "label": "Chitambo 待批", "companyId": "co2",
         "commodity": "Cu", "status": "submitted", "area": {"province": "Central", "district": "Chitambo"}},
        # 被拒：不进台账
        {"id": "a3", "type": "LEL", "label": "旧案", "companyId": "co2",
         "commodity": "Cu", "status": "rejected", "area": {"km2": 30}},
    ],
}

print("角点解析")
check("度分秒带半球", B.coord("13°08'48.00\"S") == -13.146667, B.coord("13°08'48.00\"S"))
check("空格分隔", B.coord("13 06 18.00 S") == -13.105, B.coord("13 06 18.00 S"))
check("十进制度", B.coord("-13.146667") == -13.146667)
check("对象形式", B.coord({"lat": -13.2, "lng": 30.25}) == (-13.2, 30.25))
check("认不出来给 None", B.coord("没有坐标") is None)

ring = B.ring_of(STATE["apps"][0]["area"]["coords"])
check("角点配成经纬对", len(ring) == 4, ring)
check("ring 是 [lon,lat]", all(p[0] > 20 for p in ring) and all(p[1] < 0 for p in ring), ring[0])

print("工作台 → 台账")
rows = B.normalize(B.from_apps(STATE, B.load_areas()))
check("被拒的不进台账", len(rows) == 2, [r["no"] for r in rows])
sel = [r for r in rows if r["no"] == "36413-HQ-SEL"][0]
check("编号 / 名称 / 持有人", sel["no"] == "36413-HQ-SEL" and sel["holder"] == "MAMANGA MINING LIMITED", sel["holder"])
check("状态翻成 active", sel["status"] == "active", sel["status"])
check("证型写全称", sel["type"] == "Small Scale Exploration Licence", sel["type"])
check("矿种拆开", sel["commodities"] == ["Ta", "Nb", "Li"], sel["commodities"])
check("批准时间取时间线", sel["valid_from"] == "2026-10-12", sel["valid_from"])
check("到期时间", sel["valid_to"] == "2030-10-11", sel["valid_to"])
check("面积进 info", any(i["k"] == "产区面积" and i["v"] == "9.8 km²" for i in sel["info"]))
check("落在 Serenje 矿区", sel["area_id"] == "serenje_1330nw", sel["area_id"])
check("bbox 是 [lon,lat,lon,lat]", sel["bbox"][0] > 20 and sel["bbox"][1] < 0 and sel["bbox"][2] > sel["bbox"][0], sel["bbox"])
pend = [r for r in rows if not r["no"]][0]
check("没编号也进台账", pend["name"] == "Chitambo 待批" and pend["status"] == "pending", pend["status"])
check("没角点就不给 ring", pend["ring"] == [] and pend.get("bbox") is None)

print("幂等 + 落盘")
with tempfile.TemporaryDirectory() as td:
    src = os.path.join(td, "state.json")
    out = os.path.join(td, "licences.json")
    io.open(src, "w", encoding="utf-8").write(json.dumps(STATE, ensure_ascii=False))
    B.main([src, out])
    doc = json.load(io.open(out, encoding="utf-8"))
    check("写成 App 认的形状", doc["version"] == 1 and isinstance(doc["licences"], list))
    again = B.normalize(doc["licences"])
    check("再跑一遍不变", json.dumps(again, sort_keys=True) == json.dumps(rows, sort_keys=True))
    check("排序稳定", [r["no"] for r in doc["licences"]] == sorted(r["no"] for r in doc["licences"]))

print("现有 licences.json 能读")
cur = json.load(io.open(os.path.join(ROOT, "licences.json"), encoding="utf-8"))
norm = B.normalize(cur["licences"])
check("条目数不变", len(norm) == len(cur["licences"]), len(norm))
check("都带持有人", all(r["holder"] for r in norm))
rich = [r for r in norm if r["no"] == "42881-HQ-LEL"][0]
check("地质 / 报告等字段不丢", bool(rich.get("geology")) and bool(rich.get("reports")), sorted(rich)[:6])
sel0 = [r for r in norm if r["no"] == "36413-HQ-SEL"][0]
check("已有 bbox 不被抹掉", sel0.get("bbox") == cur["licences"][1]["bbox"], sel0.get("bbox"))

print("PASS" if not bad else "FAIL %d" % bad)
sys.exit(1 if bad else 0)
