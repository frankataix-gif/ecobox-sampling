# -*- coding: utf-8 -*-
"""野外目标 / bbox 顺序：回归。

  1. 野外目标：只分取样/验证两类，每个能单独定位，推测画虚线
  2. bbox 顺序：数据文件是 [lon,lat,lon,lat]，进 App 统一翻成 [lat,lon,lat,lon]
  3. 「我在哪」已删除：地质页不再有定位/距离卡，也不该残留坐标读数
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

    # ---- 3. 「我在哪」已删除：没有卡片、没有坐标读数、没有遗留按钮 ----
    gone = pg.evaluate("""() => {
      const box = document.querySelector('#geo_page');
      return {txt: box.innerText,
              cards: [...box.querySelectorAll('.card h3')].map(h => h.textContent.trim()),
              btns: [...box.querySelectorAll('button')].map(b => b.textContent.trim()),
              hasWhere: typeof whereCtx !== 'undefined',
              hasAsk: typeof askPos !== 'undefined'};
    }""")
    check("没有「我在哪」卡片", not any("我在哪" in h for h in gone["cards"]), str(gone["cards"]))
    check("没有坐标读数", "精度 ±" not in gone["txt"] and "°N" not in gone["txt"])
    check("没有定位按钮", "定位我" not in " ".join(gone["btns"]))
    check("函数已清掉", gone["hasWhere"] is False and gone["hasAsk"] is False)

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
