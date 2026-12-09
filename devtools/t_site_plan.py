# -*- coding: utf-8 -*-
"""Factory-design layers: north/south zones + 2 m contours loaded, toggled and drawn."""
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


# 0. the pack itself, straight from the server
pack = fetch_json("/geo_packs/serenje.json")
site = [c for c in pack.get("contours") or [] if c.get("k") != "region"]
region = [c for c in pack.get("contours") or [] if c.get("k") == "region"]
check("资料包带厂区设计", len(pack.get("design") or []) == 2,
      " / ".join(d["n"] for d in pack.get("design") or []))
check("资料包带 2m 等高线", len(site) == 153,
      "%d 条 %s-%s m" % (len(site), site[0]["e"], site[-1]["e"]))
check("资料包带矿区等高线", len(region) > 100,
      "%d 条 %s-%s m" % (len(region), region[0]["e"], region[-1]["e"]))
idx = fetch_json("/geo_packs/index.json")
check("区域清单带版本号", any(p.get("v") == pack.get("v") for p in idx["packs"]), "v=%s" % pack.get("v"))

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

    # 1. pack reaches the app (stale offline cache must be replaced by v2)
    ok = pg.evaluate("async () => await selectRegion('serenje', true)")
    check("选中 Serenje 资料包", bool(ok))
    n_design = pg.evaluate("() => DESIGN.length")
    n_cont = pg.evaluate("() => CONTOURS.length")
    n_reg = pg.evaluate("() => CONTOURS.filter(c => c.k === 'region').length")
    check("应用读到厂区设计", n_design == 2, "%d 个面" % n_design)
    check("应用读到等高线", n_cont == 153 + len(region), "%d 条线（矿区 %d）" % (n_cont, n_reg))
    name = pg.evaluate("() => DESIGN.map(d => d.n).join(' / ')")
    check("北区/南区都在", "北区（生活区）" in name and "南区（重选工厂）" in name, name)

    # 2. 地质图页出现两个新开关（厂区归在「项目数据」档）
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1200)
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(1300)
    labels = pg.eval_on_selector_all("#geo_page input[data-lay]", "els => els.map(e => e.dataset.lay)")
    check("新图层进了地质图页", "grp:design" in labels and "grp:contours" in labels, " ".join(labels))
    on_geo = pg.evaluate("""() => {
      const a = document.querySelector('input[data-lay="grp:design"]');
      const b = document.querySelector('input[data-lay="grp:contours"]');
      return { design: !!a, contours: !!b, designOn: a ? a.checked : null, contOn: b ? b.checked : null };
    }""")
    check("地质图页有厂区开关", on_geo["design"] and on_geo["contours"], str(on_geo))
    check("两个图层默认关闭", on_geo["designOn"] is False and on_geo["contOn"] is False, str(on_geo))

    # 3. 地图跳到厂区，等高线确实画出来
    pg.evaluate("async () => { await setLayer('grp:design', true); await setLayer('grp:contours', true); }")
    pg.wait_for_timeout(600)
    pg.click('#geo_page button[data-pjump="plant"]')  # 「项目数据」档里的厂区项目
    pg.wait_for_timeout(2500)
    z = pg.evaluate("() => map.z")
    mid = pg.evaluate("() => map.toLL(map.cv.width / devicePixelRatio / 2, map.cv.height / devicePixelRatio / 2)")
    lo_la = min(x["b"][0] for x in pack["design"]) - 0.01
    hi_la = max(x["b"][2] for x in pack["design"]) + 0.01
    lo_lo = min(x["b"][1] for x in pack["design"]) - 0.01
    hi_lo = max(x["b"][3] for x in pack["design"]) + 0.01
    inside = lo_la <= mid[0] <= hi_la and lo_lo <= mid[1] <= hi_lo
    check("🏭 按钮跳到厂区", z >= 15 and inside, "z=%s center=%s" % (z, [round(v, 4) for v in mid]))
    brown_on = pg.evaluate(BROWN)
    pg.evaluate("() => setLayer('grp:contours', false)")
    pg.wait_for_timeout(1500)
    brown_off = pg.evaluate(BROWN)
    check("等高线画在图上", brown_on > brown_off + 400, "棕=%d 关=%d" % (brown_on, brown_off))

    # 4. 关掉后不再画，且选择被记住
    pg.evaluate("() => map.draw()")
    pg.wait_for_timeout(800)
    gone = pg.evaluate("() => layerOn('grp:contours')")
    check("开关写入本机", gone is False)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(4500)
    kept = pg.evaluate("() => layerOn('grp:contours')")
    check("刷新后仍关闭", kept is False)
    pg.evaluate("() => setLayer('grp:contours', true)")
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
