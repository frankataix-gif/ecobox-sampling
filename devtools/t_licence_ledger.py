# -*- coding: utf-8 -*-
"""矿证台账（licences.json）进 App：新证只写在台账里也能画、能勾、能看；没有边界的只在卡里列。"""
import json
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0
NEW = "99001-HQ-LEL"      # 台账里新加的（有边界，GeoJSON 顺序 [lon,lat]）
NOBB = "99003-HQ-LEL"     # 只给了角点、没给 bbox：粗筛框要自己算
WATCH = "99002-HQ-SEL"    # 关注矿证：还在审批，没有边界


def check(name, cond, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        bad += 1


# 台账：ring 用 GeoJSON 顺序（经度在前），App 内部翻成 [lat,lon]；位置放在 Chitambo，避开已有的证
DOC = {
    "version": 1, "updated": "2026-12-04", "note": "测试台账",
    "licences": [
        {"no": NEW, "name": "Chitambo 测试新增区块", "holder": "MAMANGA MINING LIMITED",
         "type": "Large Scale Exploration Licence", "status": "active",
         "valid_from": "2026-11-01", "valid_to": "2029-10-31",
         "commodities": ["Ta", "Nb"], "area_id": "chitambo_1230se",
         "center": [30.90, -12.62],
         "ring": [[30.88, -12.64], [30.92, -12.64], [30.92, -12.60], [30.88, -12.60]],
         "bbox": [30.88, -12.64, 30.92, -12.60],
         "info": [{"k": "持有人", "v": "MAMANGA MINING LIMITED"}]},
        {"no": NOBB, "name": "Serenje 只给角点", "holder": "ECOBOX MINING INVESTMENT ZAMBIA LIMITED",
         "status": "active", "commodities": ["Cu"],
         "ring": [[30.30, -13.30], [30.32, -13.30], [30.32, -13.28], [30.30, -13.28]]},
        {"no": WATCH, "name": "Chitambo 关注区块", "holder": "FRANCOPAT MINING LIMITED",
         "type": "Small Scale Exploration Licence", "status": "pending",
         "commodities": ["Cu"], "ring": [], "info": []},
    ],
}

RED = """() => {
  const cv = document.getElementById('map');
  const c = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
  let n = 0;
  for (let i = 0; i < c.length; i += 4) {
    if (c[i] > 150 && c[i + 1] < 90 && c[i + 2] < 120 && c[i + 3] > 120) n++;
  }
  return n;
}"""

with sync_playwright() as p:
    br = p.chromium.launch()
    ctx = br.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                         is_mobile=True, has_touch=True, service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.route("**/licences.json*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps(DOC, ensure_ascii=False)))
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(2500)
    as_user(pg)
    pg.evaluate("async () => { await store.del('lic_sel'); await store.del('lic_doc') }")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(3000)
    check("页面无脚本报错", not errs, errs[:1])

    rows = pg.evaluate("() => LIC_LIST.map(l => l.no)")
    drawable = pg.evaluate("() => LIC_ROWS.map(l => l.no)")
    check("新证进了台账", NEW in rows and WATCH in rows, "%s 条" % len(rows))
    check("有边界的能画", NEW in drawable and WATCH not in drawable, "%s 个" % len(drawable))
    nobb = pg.evaluate("(no) => LIC_ROWS.find(l => l.no === no).bb", NOBB)
    check("没给 bbox 也能粗筛", nobb == [-13.30, 30.30, -13.28, 30.32], nobb)

    first = pg.evaluate("(no) => LIC_ROWS.find(l => l.no === no).ring[0]", NEW)
    check("ring 翻成 [lat,lon]", -12.65 < first[0] < -12.59 and 30.87 < first[1] < 30.93, first)

    box = pg.eval_on_selector_all("#lic_list .licrow", """els => els.map(e => ({
        t: e.textContent,
        ck: !!e.querySelector('input[data-lic]'),
        no: e.querySelector('input[data-lic]') ? e.querySelector('input[data-lic]').dataset.lic : ''}))""")
    hit = [b for b in box if NEW in b["t"]]
    watch = [b for b in box if WATCH in b["t"]]
    check("卡里能搜到新证", len(hit) == 1 and hit[0]["ck"], hit[0]["no"] if hit else "")
    check("没有边界的没勾选框", len(watch) == 1 and not watch[0]["ck"] and "暂无边界" in watch[0]["t"], "")

    check("默认算勾上", pg.evaluate("(no) => licOn(no)", NEW) is True)

    pg.evaluate("async (no) => { await setLicSel(no, false) }", NEW)
    pg.evaluate("() => setLayer('grp:lic', true)")
    pg.evaluate("""() => new Promise(r => {
        map.z = 12; map.cx = lon2x(30.90, 12); map.cy = lat2y(-12.62, 12);
        map.draw(); setTimeout(r, 2500);
    })""")
    off = pg.evaluate(RED)
    pg.evaluate("async (no) => { await setLicSel(no, true) }", NEW)
    pg.evaluate("""() => new Promise(r => { map.draw(); setTimeout(r, 2000) })""")
    on = pg.evaluate(RED)
    check("取消勾选就不画", off < 500, off)   # 视窗里还有别的红（相邻证/标注），只看有没有多出这一块
    check("勾上就画出来", on > 500 and on > off + 500, "%d -> %d" % (off, on))

    pg.evaluate("""() => new Promise(r => {
        const cv = document.getElementById('map'), b = cv.getBoundingClientRect();
        const [px, py] = map.toPx(-12.62, 30.90);
        for (const t of ['pointerdown', 'pointerup'])
          cv.dispatchEvent(new PointerEvent(t, {clientX: b.left + px, clientY: b.top + py,
            bubbles: true, pointerId: 1, pointerType: 'touch', isPrimary: true}));
        setTimeout(r, 800);
    })""")
    pop = pg.evaluate("() => (document.getElementById('mappop') || {}).textContent || ''")
    check("点边界出登记信息", NEW in pop and "MAMANGA" in pop, pop.replace("\n", " | ")[:70])
    check("全程无脚本报错", not errs, errs[:1])
    br.close()

print("PASS" if not bad else "FAIL %d" % bad)
sys.exit(1 if bad else 0)
