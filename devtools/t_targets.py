# -*- coding: utf-8 -*-
"""我在哪 / 野外目标 / bbox 顺序：三条一起回归。

  1. 我在哪：GPS 点 → 所在矿证、所在图幅、最近目标的距离与方位，不联网也算
  2. 野外目标：只分取样/验证两类，按距离排序，每个能单独定位，推测画虚线
  3. bbox 顺序：数据文件是 [lon,lat,lon,lat]，进 App 统一翻成 [lat,lon,lat,lon]
"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "http://127.0.0.1:8787/sampling_helper.html")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(2000)
    pg.evaluate("""async () => {
      await store.set('user', 'elizabeth'); await store.set('user_login', 'elizabeth');
      await store.set('recorder', 'elizabeth'); await store.set('first_setup_ok', 1);
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2000)

    # ---- 3. bbox 顺序：数据文件 lon 在前，App 内部 lat 在前 ----
    conv = pg.evaluate("""async () => {
      const idx = await (await fetch('geo_packs/index.json')).json();
      const out = [];
      for (const p of idx.packs) {
        const b = regBB(p), f = p.b;
        // 文件 [lonMin,latMin,lonMax,latMax] → 内部 [latMin,lonMin,latMax,lonMax]
        out.push({id: p.id, file: f, app: b,
                  ok: b[0] === f[1] && b[1] === f[0] && b[2] === f[3] && b[3] === f[2]
                      && b[0] < b[2] && b[1] < b[3]});
      }
      return out;
    }""")
    for c in conv:
        check("bbox 翻对 %s" % c["id"], c["ok"], "file=%s -> app=%s" % (c["file"], c["app"]))

    # 证内点：L 形矿证实心的那一角
    inside = pg.evaluate("""() => {
      lastPos = {coords:{latitude:-13.1460, longitude:30.0800, accuracy:8}, timestamp:Date.now()};
      return renderGeoPage().then(() => document.querySelector('#geo_page').innerText);
    }""")
    check("认得所在矿证", "在 42881-HQ-LEL 内" in inside)
    check("认得所在图幅", "Serenje 1330NW" in inside)
    check("显示定位精度", "精度 ±8 m" in inside)

    # 证外点
    outside = pg.evaluate("""() => {
      lastPos = {coords:{latitude:-13.20, longitude:30.02, accuracy:12}, timestamp:Date.now()};
      return renderGeoPage().then(() => document.querySelector('#geo_page').innerText);
    }""")
    check("证外说清楚", "不在任何矿证内" in outside)
    check("证外给最近距离", "最近的 42881-HQ-LEL 在" in outside)

    # ---- 1. 距离换算 ----
    d = pg.evaluate("""() => {
      lastPos = null;
      const z = ZONES[0];
      const lat = z.bb[0] - 0.01, lon = z.bb[1];          // 北侧约 1.1 km
      const s = segDist(z.ring, lat, lon);
      return [Math.round(s.d), bearingTxt(lat, lon, z.bb[0], z.bb[1])];
    }""")
    check("1 km 外距离准", 900 < d[0] < 1250, "%d m" % d[0])
    check("方位算得出", d[1] in ("北", "东北", "东", "东南", "南", "西南", "西", "西北"), d[1])

    # ---- 2. 目标分组 ----
    tg = pg.evaluate("""() => {
      const all = targets();
      return {n: all.length,
              uses: [...new Set(all.map(t => t.use))].sort(),
              abc: all.filter(t => t.src === 'abc').length,
              empty: all.filter(t => !t.parts || !t.parts.length).length};
    }""")
    check("目标都有几何", tg["empty"] == 0, "%d 个" % tg["n"])
    check("只有取样/验证两类", set(tg["uses"]) <= {"sample", "verify"}, str(tg["uses"]))
    check("A/B/C 合并不重复", 1 <= tg["abc"] <= 3, "%d 条" % tg["abc"])

    body = pg.evaluate("() => document.querySelector('#geo_page').innerText")
    check("分开两组显示", "取样目标 · 去这里取样" in body and "验证目标 · 去这里核实真假" in body)
    check("标出实测/推测", ("推测" in body) or ("实测" in body))

    # 距离排序：越远的排越后
    order = pg.evaluate("""() => {
      lastPos = {coords:{latitude:-13.1460, longitude:30.0800, accuracy:5}, timestamp:Date.now()};
      const w = whereCtx(lastPos.coords.latitude, lastPos.coords.longitude);
      return w.list.map(t => Math.round(t.d));
    }""")
    check("最近的目标排第一", order == sorted(order), str(order[:4]))

    # 单独定位某一个目标
    pg.evaluate("() => renderGeoPage()")
    pg.wait_for_timeout(800)
    pg.click('#geo_page button[data-tg]')
    pg.wait_for_timeout(2500)
    on = pg.evaluate("() => ({map: !document.getElementById('pg-map').classList.contains('hidden'),"
                     " zone: layerOn('grp:zone'), z: map.z})")
    check("点定位跳到地图", on["map"] is True)
    check("目标图层自动打开", on["zone"] is True, "z=%s" % on["z"])

    # 推测画虚线、实测画实线
    try:
        ok = pg.evaluate("""() => {
          ZONES[0].certainty = 'measured';
          layerOn('grp:zone');
          return targets()[0].certainty === 'measured';
        }""")
        check("确定性字段可写", ok is True)
    except Exception as e:
        check("确定性字段可写", False, str(e)[:60])

    wide = pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check("不横向溢出", wide[0] <= wide[1] + 1, "%d / %d" % (wide[0], wide[1]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
