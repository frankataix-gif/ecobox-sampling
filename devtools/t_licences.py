# -*- coding: utf-8 -*-
"""矿证：地质页只有一个总开关，勾上就把全部矿证边界画到地图上，点红线看登记信息。"""
import os
import sys

from _boot import as_user, freeze_platform
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0
NO = "42881-HQ-LEL"   # Serenje 1330NW 里那块 29 点的小证，整块能装进屏幕


def check(name, cond, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        bad += 1


# 数画布上的矿证红（rgba(190,18,60)）
RED = """() => {
  const cv = document.getElementById('map');
  const c = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
  let n = 0;
  for (let i = 0; i < c.length; i += 4) {
    if (c[i] > 150 && c[i + 1] < 90 && c[i + 2] < 120 && c[i + 3] > 120) n++;
  }
  return n;
}"""

# 把视野摆到某个证上（不经过 JUMP，免得它顺手打开图层）
VIEW = """(no) => new Promise(r => {
  const L = LIC_ROWS.find(x => x.no === no);
  const [la1, lo1, la2, lo2] = L.bb;
  map.z = 12;
  map.cx = lon2x((lo1 + lo2) / 2, 12);
  map.cy = lat2y((la1 + la2) / 2, 12);
  map.draw(); setTimeout(r, 1500);
})"""

with sync_playwright() as p:
    br = p.chromium.launch()
    ctx = br.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                         is_mobile=True, has_touch=True, service_workers="block")
    freeze_platform(ctx)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(3000)
    as_user(pg)
    pg.evaluate("async () => { await store.set('layer_sel', {img: {}, grp: {}}) }")  # 图层回默认（矿证开）
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3500)
    pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")

    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(3000)
    check("页面无脚本错误", not errs, errs[:1])
    pg.evaluate("() => geoTab('project')")   # 矿证卡在「项目数据」档
    pg.wait_for_timeout(1500)

    total = pg.evaluate("() => LIC_ROWS.length")
    check("不再逐条列证", pg.eval_on_selector_all("#lic_list, .licrow, input[data-lic]",
                                                "els => els.length") == 0)
    check("只剩一个总开关", pg.eval_on_selector_all('input[data-lay="grp:lic"]',
                                                 "els => els.length") == 1)
    check("默认勾上", pg.is_checked('input[data-lay="grp:lic"]') and
          pg.evaluate("() => layerOn('grp:lic')") is True)
    head = pg.inner_text(".card:has(h3:has-text('矿证')) h3")
    check("卡头写证数", ("%s 个证" % total) in head, head.replace("\n", " "))
    check("卡头写公司数", "家公司" in head)
    check("有定位按钮", pg.eval_on_selector_all('[data-jump="lic"]', "els => els.length") == 1)

    # 关掉总开关 -> 一张都不画
    pg.uncheck('input[data-lay="grp:lic"]')
    pg.wait_for_timeout(800)
    check("关掉写入本机", pg.evaluate("async () => (await store.get('layer_sel')).grp.lic") == 0)
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(3500)
    pg.evaluate(VIEW, NO)
    off = pg.evaluate(RED)
    check("关掉就不画", off < 40, off)

    # 打开 -> 边界出现
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.check('input[data-lay="grp:lic"]')
    pg.wait_for_timeout(800)
    check("打开后图层生效", pg.evaluate("() => layerOn('grp:lic')") is True)
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(2500)
    pg.evaluate(VIEW, NO)
    on = pg.evaluate(RED)
    check("打开就画出全部边界", on > off + 50, "%s -> %s" % (off, on))

    # 点边界 -> 登记信息
    pg.evaluate("async () => { if (layerOn('grp:samp')) await setLayer('grp:samp', false); map.draw() }")
    pg.wait_for_timeout(800)
    popped = pg.evaluate("""(no) => {
      const cv = document.getElementById('map');
      const r = cv.getBoundingClientRect();
      const L = LIC_ROWS.find(x => x.no === no);
      const [la1, lo1, la2, lo2] = L.bb;
      // 证是多边形，包围盒中心不一定在里面：格子里找一个真正落在证内的点
      let hit = null;
      for (let i = 1; i < 10 && !hit; i++) for (let j = 1; j < 10 && !hit; j++) {
        const la = la1 + (la2 - la1) * i / 10, lo = lo1 + (lo2 - lo1) * j / 10;
        if (licAt(la, lo)) hit = [la, lo];
      }
      if (!hit) return 'NO-INSIDE-POINT';
      const [px, py] = map.toPx(hit[0], hit[1]);
      const base = {clientX: r.left + px, clientY: r.top + py, bubbles: true,
                    pointerId: 1, pointerType: 'touch', isPrimary: true, button: 0};
      cv.dispatchEvent(new PointerEvent('pointerdown', {...base, buttons: 1}));
      cv.dispatchEvent(new PointerEvent('pointerup', {...base, buttons: 0}));
      const el = document.getElementById('mappop');
      return el.classList.contains('hidden') ? '' : el.innerText;
    }""", NO)
    check("点边界弹出矿证", NO in popped, popped.replace("\n", " | ")[:70])
    check("气泡带持有人", ("MAMANGA" in popped) or ("ECOBOX" in popped))
    check("气泡带证型", "LEL" in popped)
    pg.click("#pop_close")
    pg.wait_for_timeout(300)

    # 定位按钮：切到地图并缩到矿证范围
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.click('[data-jump="lic"]')
    pg.wait_for_timeout(3000)
    check("定位会切到地图", pg.evaluate("() => !document.getElementById('pg-map').classList.contains('hidden')"))
    check("定位缩放到全部矿证", pg.evaluate("() => map.z <= 9"), pg.evaluate("() => map.z"))

    check("全程无脚本错误", not errs, errs[:1])
    br.close()

print("PASS" if not bad else "FAIL %d" % bad)
sys.exit(1 if bad else 0)
