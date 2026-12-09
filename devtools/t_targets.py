# -*- coding: utf-8 -*-
"""野外目标：区域资料重新整理期间整卡下线，但目标口径还得算得对。

  1. 页面上没有「野外目标」卡：靶区轮廓 / A/B/C 潜力分区没有开关，也没有取样/验证目标列表
  2. 页面没有目标定位按钮（data-tg / data-tgbb），也没有 JUMP.zone / JUMP.tg 这类残留
  3. 数据仍在：targets() 每条都有几何、只有取样/验证两类、A/B/C 按字母合并
  4. bbox 顺序：数据文件 [lon,lat,lon,lat]，App 统一翻成 [lat,lon,lat,lon]
  5. 没有「我在哪」卡（老规矩，别复活）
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
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(2000)
    pg.evaluate("""async () => {
      await store.set('user', 'elizabeth'); await store.set('user_login', 'elizabeth');
      await store.set('recorder', 'elizabeth'); await store.set('first_setup_ok', 1);
      await store.set('geo_tab', 'region'); await store.set('geo_region', '');
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    # ---- 1. 野外目标整卡不在页面上 ----
    page = pg.evaluate("""() => ({
      heads: [...document.querySelectorAll('#geo_page .card h3')].map(h => h.textContent.trim()),
      txt: document.querySelector('#geo_page').innerText,
      zoneBox: !!document.querySelector('#geo_page input[data-lay="grp:zone"]'),
      abcBox: !!document.querySelector('#geo_page input[data-lay="grp:abc"]'),
      tgBtns: document.querySelectorAll('#geo_page button[data-tg],#geo_page button[data-tgbb]').length,
      jumpZone: typeof JUMP.zone,
      jumpTg: typeof JUMP.tg
    })""")
    check("没有野外目标卡", not any("野外目标" in h for h in page["heads"]), " / ".join(page["heads"]))
    for word in ("靶区轮廓", "潜力分区", "取样目标 · 去这里取样", "验证目标 · 去这里核实真假"):
        check("页面没有「%s」" % word, word not in page["txt"])
    check("靶区层没有开关", not page["zoneBox"])
    check("A/B/C 层没有开关", not page["abcBox"])
    check("没有目标定位按钮", page["tgBtns"] == 0, "%d 个" % page["tgBtns"])
    check("没有 JUMP.zone / JUMP.tg", page["jumpZone"] == "undefined" and page["jumpTg"] == "undefined")

    # 图层登记表里也不该再有这两层，否则「每层都还有开关」就对不上
    ids = pg.evaluate("() => allLayers().map(L => L.id)")
    check("登记表里没有 grp:zone / grp:abc",
          "grp:zone" not in ids and "grp:abc" not in ids, str(ids))

    # ---- 2. 数据口径没动 ----
    tg = pg.evaluate("""() => {
      const all = targets();
      return {n: all.length,
              uses: [...new Set(all.map(t => t.use))].sort(),
              abc: all.filter(t => t.src === 'abc').length,
              empty: all.filter(t => !t.parts || !t.parts.length).length,
              withBB: all.filter(t => Array.isArray(t.bb) && t.bb.length === 4).length};
    }""")
    check("目标都还有几何", tg["empty"] == 0 and tg["withBB"] == tg["n"], "%d 条" % tg["n"])
    check("只有取样/验证两类", set(tg["uses"]) <= {"sample", "verify"}, str(tg["uses"]))
    check("A/B/C 按字母合并", 1 <= tg["abc"] <= 3, "%d 条" % tg["abc"])

    # ---- 3. bbox 顺序：文件 lon 在前，App 内部 lat 在前 ----
    conv = pg.evaluate("""async () => {
      const idx = await (await fetch('geo_packs/index.json')).json();
      const out = [];
      for (const p of idx.packs) {
        const b = regBB(p), f = p.b;
        out.push({id: p.id, file: f, app: b,
                  ok: b[0] === f[1] && b[1] === f[0] && b[2] === f[3] && b[3] === f[2]
                      && b[0] < b[2] && b[1] < b[3]});
      }
      return out;
    }""")
    for c in conv:
        check("bbox 置换 %s" % c["id"], c["ok"], "file=%s -> app=%s" % (c["file"], c["app"]))

    # ---- 4. 确定性字段还能改（资料重新整理后要复用）----
    ok = pg.evaluate("""() => {
      if (!ZONES.length) return null;
      ZONES[0].certainty = 'measured';
      return targets()[0].certainty === 'measured';
    }""")
    check("certainty 字段可写", ok in (True, None), str(ok))

    # ---- 5. 老规矩：没有「我在哪」 ----
    gone = pg.evaluate("""() => ({
      cards: [...document.querySelectorAll('#geo_page .card h3')].map(h => h.textContent.trim()),
      txt: document.querySelector('#geo_page').innerText,
      hasWhere: typeof whereCtx !== 'undefined',
      hasAsk: typeof askPos !== 'undefined'
    })""")
    check("没有「我在哪」卡片", not any("我在哪" in h for h in gone["cards"]), str(gone["cards"]))
    check("没有坐标读数", "距离 " not in gone["txt"])
    check("没有相关函数", gone["hasWhere"] is False and gone["hasAsk"] is False)

    wide = pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check("不横向溢出", wide[0] <= wide[1] + 1, "%d / %d" % (wide[0], wide[1]))
    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
