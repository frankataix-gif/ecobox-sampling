# -*- coding: utf-8 -*-
"""矿证：地质页逐张勾选，勾上的才画到地图上，点边界看登记信息。"""
import os
import sys

from _boot import as_user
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

# 把视野摆到某个证上（不经过 JUMP，免得它顺手把证勾上）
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
                         is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(3000)
    as_user(pg)
    pg.evaluate("async () => { await store.del('lic_sel') }")   # 回到默认：全选
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")

    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(3000)
    check("页面无脚本错误", not errs, errs[:1])

    total = pg.evaluate("() => LIC_ROWS.length")       # 能画的（有边界）：勾选只认这一份
    listed = pg.evaluate("() => LIC_LIST.length")      # 卡里列出的全部台账（含暂无边界的）
    rows = pg.eval_on_selector_all("#lic_list .licrow", "els => els.length")
    boxes = pg.eval_on_selector_all("#lic_list input[data-lic]", "els => els.length")
    checked = pg.eval_on_selector_all("#lic_list input[data-lic]:checked", "els => els.length")
    check("矿证卡列出全部台账", rows == listed, "%s / %s" % (rows, listed))
    check("有边界的都能勾", boxes == total, "%s / %s" % (boxes, total))
    check("默认全选", checked == total, checked)
    check("卡头写已勾选数", pg.eval_on_selector("#lic_cnt", "e => e.textContent") == str(total))
    check("有按公司分组", pg.eval_on_selector_all("#lic_list .licgrp", "e => e.length") >= 2)
    check("行里写了证型", "LEL" in pg.inner_text("#lic_list"))

    # 搜索
    pg.fill("#lic_q", "MAMANGA")
    pg.wait_for_timeout(400)
    vis = pg.eval_on_selector_all("#lic_list .licrow",
                                  "els => els.filter(e => e.style.display !== 'none').length")
    check("搜索只留匹配的证", 0 < vis < total, vis)
    pg.fill("#lic_q", "")
    pg.wait_for_timeout(400)
    check("清空搜索恢复全部", pg.eval_on_selector_all(
        "#lic_list .licrow", "els => els.filter(e => e.style.display !== 'none').length") == listed)

    # 取消勾选 -> 落库
    pg.uncheck('#lic_list input[data-lic="%s"]' % NO)
    pg.wait_for_timeout(600)
    sel = pg.evaluate("async () => await store.get('lic_sel')")
    check("取消勾选写进本机", isinstance(sel, list) and NO not in sel and len(sel) == total - 1,
          len(sel) if isinstance(sel, list) else sel)
    check("卡头计数跟着变", pg.eval_on_selector("#lic_cnt", "e => e.textContent") == str(total - 1))

    # 地图：没勾的证不画
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(3500)
    pg.evaluate(VIEW, NO)
    off = pg.evaluate(RED)
    check("没勾的证不画", off < 40, off)

    # 勾回来 -> 边界出现
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.check('#lic_list input[data-lic="%s"]' % NO)
    pg.wait_for_timeout(500)
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(2500)
    pg.evaluate(VIEW, NO)
    on = pg.evaluate(RED)
    check("勾上就画出边界", on > off + 50, "%s -> %s" % (off, on))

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
        if (licAt(la, lo, true)) hit = [la, lo];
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

    # 全不选 / 全选
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.click('[data-licall="off"]')
    pg.wait_for_timeout(1500)
    check("全不选清空", pg.eval_on_selector("#lic_cnt", "e => e.textContent") == "0")
    check("全不选后一张都不画", pg.evaluate("() => LIC_ROWS.some(L => licOn(L.no))") is False)
    pg.click('[data-licall="on"]')
    pg.wait_for_timeout(1500)
    check("全选恢复", pg.eval_on_selector("#lic_cnt", "e => e.textContent") == str(total))

    check("全程无脚本错误", not errs, errs[:1])
    br.close()

print("PASS" if not bad else "FAIL %d" % bad)
sys.exit(1 if bad else 0)

