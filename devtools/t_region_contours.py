# -*- coding: utf-8 -*-
"""42881 矿区等高线：数据包里的区域等高线 + 地图上确实画出来。"""
import json
import os
import sys
import urllib.request

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def fetch_json(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


# 0. pack: region contours are 5 m curves over 42881 + 36413 (one employer, one rectangle)
pack = fetch_json("/geo_packs/serenje.json")
reg = [c for c in pack.get("contours") or [] if c.get("k") == "region"]
meta = (pack.get("contour_meta") or {}).get("region") or {}
check("包内有区域等高线", len(reg) > 200, "%d 条" % len(reg))
check("等高距 5 m", meta.get("interval") == 5 and all(c["e"] % 5 == 0 for c in reg),
      "levels %s-%s m" % (reg[0]["e"], reg[-1]["e"]))
check("源数据写清楚了",
      meta.get("licence") == "42881" and "copernicus" in (meta.get("src") or "").lower()
      and meta.get("vintage"), str(meta))
check("覆盖 36413", "36413" in (meta.get("covers") or []), str(meta.get("covers")))

lic = fetch_json("/licences.json")
no = [l for l in lic.get("licences") or [] if str(l.get("no")).startswith("42881")]
check("台账有 42881", len(no) == 1, no[0]["name"] if no else "")
check("高程覆盖整个矿区", reg[0]["e"] <= 1290 and reg[-1]["e"] >= 1540,
      "%s-%s m" % (reg[0]["e"], reg[-1]["e"]))

BROWN = """() => {
  const c = map.cv, d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i], g = d[i + 1], b = d[i + 2];
    if (r > 95 && r < 200 && g > 35 && g < 120 && b < 70) n++;
  }
  return n;
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    as_user(pg)

    ok = pg.evaluate("async () => await selectRegion('serenje', true)")
    check("选中 Serenje 资料包", bool(ok))
    n = pg.evaluate("() => CONTOURS.filter(c => c.k === 'region').length")
    check("应用读到区域等高线", n == len(reg), "%d 条" % n)

    # 1. region contours stay inside the two own licences, and really cross 36413
    inside = pg.evaluate("""() => {
      const l = LIC_ROWS.find(x => String(x.no).indexOf('42881') === 0);
      if (!l) return null;
      const [a1, o1, a2, o2] = l.bb, pad = 0.003;
      const out = CONTOURS.filter(c => c.k === 'region').filter(c =>
        c.b[0] < a1 - pad || c.b[2] > a2 + pad || c.b[1] < o1 - pad || c.b[3] > o2 + pad);
      return { n: out.length, bb: l.bb.map(v => Math.round(v * 1000) / 1000) };
    }""")
    check("等高线不越出矿证", bool(inside) and inside["n"] == 0,
          "越界 %s 条 %s" % (inside and inside["n"], inside and inside["bb"]))

    # 36413 不在 app 的矿证台账（LIC_ROWS 只收带几何的 40 个证），
    # 范围取自 geo/serenje-1330nw/licences.geojson
    H36413 = [-13.1314, 30.1551, -13.1181, 30.1667]
    hole = pg.evaluate("""(bb) => {
      const [a1, o1, a2, o2] = bb;
      return CONTOURS.filter(c => c.k === 'region').filter(c =>
        c.p.some(q => q[0] > a1 && q[0] < a2 && q[1] > o1 && q[1] < o2)).length;
    }""", H36413)
    # 36413 只有 1.86 km²、高差 30-40 m，5 m 间距下约 7-9 个高程级、
    # 每级 1-3 段线，所以十几条是正常的；关键是不能为 0（中间留空洞）
    check("36413 也有等高线", hole >= 12, "%d 条穿过" % hole)

    # 1. park the map in the middle of 42881 (west massif near 30.10/-13.13)
    pg.evaluate("async () => { await setLayer('grp:regioncon', true); map.centerOn(-13.128, 30.105); map.z = 13; map.draw(); }")
    pg.wait_for_timeout(2500)
    on = pg.evaluate(BROWN)
    pg.evaluate("() => setLayer('grp:regioncon', false)")
    pg.wait_for_timeout(1500)
    off = pg.evaluate(BROWN)
    check("矿区等高线画在图上", on > off + 400, "棕=%d 关=%d" % (on, off))

    # 1b. the two contour layers are independent: each counts only its own lines
    split = pg.evaluate("""() => {
      const rows = allLayers();
      const s = rows.find(o => o.id === 'grp:contours');
      const r = rows.find(o => o.id === 'grp:regioncon');
      const site = CONTOURS.filter(c => c.k !== 'region').length;
      return { site, reg: CONTOURS.length - site,
               sName: s && s.name, rName: r && r.name,
               sCount: s && s.count, rCount: r && r.count,
               sSub: s && s.sub, rSub: r && r.sub };
    }""")
    check("厂区层只数实测线", split["sCount"] == split["site"], "%d 条" % split["sCount"])
    check("全区层只数 DEM 线", split["rCount"] == split["reg"], "%d 条" % split["rCount"])
    check("两层名字分开", "2 m" in (split["sName"] or "") and "5 m" in (split["rName"] or ""),
          "%s | %s" % (split["sName"], split["rName"]))
    check("两层各自说明来源", "实测" in (split["sSub"] or "") and "copernicus" in (split["rSub"] or "").lower(),
          "%s | %s" % (split["sSub"], split["rSub"]))

    # 2. at z12 only the index curves (5 x interval = 25 m) survive, and no labels
    pg.evaluate("""
      async () => {
        await setLayer('grp:regioncon', true);
        map.centerOn(-13.128, 30.105); map.z = 12; map.draw();
      }""")
    pg.wait_for_timeout(2500)
    z12 = pg.evaluate(BROWN)
    check("z12 仍画加粗线", z12 > 200, "棕=%d" % z12)

    # 3. both layers sit in the geo page as separate switch rows with truthful counts
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1200)
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(1200)
    cnt = pg.evaluate("() => [layerCount('contours'), layerCount('regioncon')]")
    check("厂区开关只数实测线", cnt[0] == 153, str(cnt))
    check("全区开关只数 DEM 线", cnt[1] == len(reg), str(cnt))
    sub = pg.evaluate("() => (allLayers().find(o => o.id === 'grp:regioncon') || {}).sub || ''")
    check("图层行报出数据源", "5 m" in sub or "copernicus" in sub.lower(), sub)
    check("图层行点名 36413", "36413" in sub, sub)
    boxes = pg.evaluate("() => [...document.querySelectorAll('#geo_page input[data-lay]')]"
                        ".map(e => e.dataset.lay)")
    check("两套等高线各有开关", {"grp:contours", "grp:regioncon"} <= set(boxes), str(boxes))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
