# -*- coding: utf-8 -*-
"""13A 理论潜力区在 App 里能看见、能点、能上图。

  1. Serenje 1330NW 卡下多出「理论潜力区（13A）」，报 412 块
  2. 默认只勾 A+B（三矿种/双矿种强叠合），列表按级从 A 往下排
  3. 点级 chips：列表和地图上的勾选跟着变，至少留一级
  4. 图层开关能上图，地图上真画出面（PZONES 有 412 条、当前级有 N 条）
  5. 点「定位」跳到地图并落在那一块的范围里
  6. 点地图上的面能弹出这块的编号/分级
"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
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
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(1500)
    as_user(pg, "elizabeth")
    # 选上 Serenje 资料包、停在区域资料档，潜力区才有数据
    pg.evaluate("""async () => {
      await store.set('geo_region', 'serenje_1330nw');
      await store.set('geo_tab', 'region');
      await store.set('pz_filt', ['A', 'B']);
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(2000)
    pg.evaluate("async () => { await selectRegion('serenje'); }")
    pg.wait_for_timeout(1500)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    st = pg.evaluate("""() => {
      const card = document.querySelector('#geo_page [data-regcard="serenje_1330nw"]');
      const chips = [...card.querySelectorAll('#pz_chips button')].map(x => x.textContent.trim());
      const onChips = [...card.querySelectorAll('#pz_chips button.on')].map(x => x.textContent.trim());
      const rows = [...card.querySelectorAll('[data-pzjump]')];
      const lay = card.querySelector('input[data-lay="grp:pz"]');
      return {
        title: (card.querySelector('div') || {}).innerText || '',
        text: card.innerText.replace(/\\s+/g, ' '),
        chips, onChips,
        rows: rows.length,
        first: rows.length ? rows[0].closest('div[style*="display:flex"]').innerText.replace(/\\s+/g, ' ') : '',
        layOn: lay ? lay.checked : null,
        pz: PZONES.length,
        filt: [...PZ_FILT].sort(),
        has412: card.innerText.includes(PZONES.length + ' 块'),
        mapLayer: allLayers().some(l => l.id === 'grp:pz' && l.count === PZONES.length),
        more: !!card.querySelector('[data-pzmore]')
      };
    }""")
    check("Serenje 卡下有潜力区块", "理论潜力区" in st["text"], st["text"][:70])
    check("条数与包体一致（412）", st["pz"] == 412 and st["has412"], "%d 条" % st["pz"])
    check("按级列出 chips", st["chips"][:2] == ["A 106", "B 49"] if st["pz"] else False, str(st["chips"]))
    check("默认勾 A+B", st["filt"] == ["A", "B"], str(st["onChips"]))
    check("列表默认列 A 级在前", st["rows"] > 0 and "A 级" in st["first"], st["first"][:80])
    check("图层清单一并收录", st["mapLayer"])
    check("图层默认已开", st["layOn"] is True, str(st["layOn"]))
    n_ab = pg.evaluate("() => PZONES.filter(z => PZ_FILT.has(z.c)).length")
    check("列表先给前 30 块", st["rows"] == min(30, n_ab) and st["more"], "%d/%d" % (st["rows"], n_ab))
    pg.click('#geo_page [data-pzmore]')
    pg.wait_for_timeout(1200)
    check("展开后列全", pg.evaluate("() => document.querySelectorAll('#geo_page [data-pzjump]').length") == n_ab,
          "%d/%d" % (pg.evaluate("() => document.querySelectorAll('#geo_page [data-pzjump]').length"), n_ab))

    # ---- 点级：只留 A，列表和地图一起收 ----
    pg.click('#pz_chips button[data-pz="B"]')
    pg.wait_for_timeout(1200)
    st2 = pg.evaluate("""() => ({
      filt: [...PZ_FILT].sort(),
      rows: document.querySelectorAll('#geo_page [data-pzjump]').length,
      a: PZONES.filter(z => z.c === 'A').length
    })""")
    check("取消 B 后只剩 A", st2["filt"] == ["A"], str(st2["filt"]))
    check("列表跟着只剩 A", st2["rows"] == min(30, st2["a"]), "%d/%d" % (st2["rows"], st2["a"]))

    # 只剩一级时不许再取消
    pg.click('#pz_chips button[data-pz="A"]')
    pg.wait_for_timeout(900)
    st3 = pg.evaluate("() => [...PZ_FILT]")
    check("至少留一级", st3 == ["A"], str(st3))

    # ---- 定位：先回到 A+B，再点第一块的定位 ----
    pg.click('#pz_chips button[data-pz="B"]')
    pg.wait_for_timeout(1200)
    first_no = pg.evaluate("() => document.querySelector('#geo_page [data-pzjump]').dataset.pzjump")
    pg.click('#geo_page [data-pzjump]')
    pg.wait_for_timeout(2200)
    jump = pg.evaluate("""(no) => {
      const Z = PZONES.find(z => z.no === no);
      const [la, lo] = map.toLL(map.cv.width / devicePixelRatio / 2, map.cv.height / devicePixelRatio / 2);
      return {no, center: [la, lo], bb: Z.bb,
              inBB: la >= Z.bb[0] - 0.02 && la <= Z.bb[2] + 0.02 && lo >= Z.bb[1] - 0.02 && lo <= Z.bb[3] + 0.02,
              page: document.querySelector('#pg-map').classList.contains('hidden') === false,
              on: layerOn('grp:pz')};
    }""", first_no)
    check("定位切到地图页", jump["page"])
    check("图上开着潜力区", jump["on"])
    check("落在这一块范围里", jump["inBB"], "%s %s" % (jump["no"], jump["center"]))

    # ---- 点地图上的面：弹出这块的信息 ----
    # 包围盒中心常落在凹多边形外、边上的点又会被 bbox 判断剔掉：在框里打网格，取离边界最远的点
    pt = pg.evaluate("""(no) => {
      const Z = PZONES.find(z => z.no === no);
      const [a1, o1, a2, o2] = Z.bb;
      const seg = (x, y, p, q) => {
        const dx = q[1] - p[1], dy = q[0] - p[0];
        const t = Math.max(0, Math.min(1, ((y - p[1]) * dx + (x - p[0]) * dy) / (dx * dx + dy * dy || 1)));
        return Math.hypot(x - (p[1] + t * dx), y - (p[0] + t * dy));
      };
      let best = null, bestD = 0;
      for (let i = 1; i < 24; i++) for (let j = 1; j < 24; j++) {
        const la = a1 + (a2 - a1) * i / 24, lo = o1 + (o2 - o1) * j / 24;
        if (!insideRing(Z.r, la, lo)) continue;
        let d = 1e9;
        for (let k = 0, m = Z.r.length - 1; k < Z.r.length; m = k++) d = Math.min(d, seg(la, lo, Z.r[m], Z.r[k]));
        if (d > bestD) { bestD = d; best = [la, lo]; }
      }
      if (!best) return null;
      const [px, py] = map.toPx(best[0], best[1]);
      const r = document.querySelector('#pg-map canvas').getBoundingClientRect();
      const at = pzAt(best[0], best[1]);
      return {x: r.left + px, y: r.top + py, no: at && at.no, best};
    }""", first_no)
    check("找得到面内的一点", bool(pt and pt.get("no")), str(pt))
    pg.mouse.click(pt["x"], pt["y"])
    pg.wait_for_timeout(900)
    pop = pg.evaluate("""() => {
      const el = document.getElementById('mappop');
      return {shown: !el.classList.contains('hidden'), text: el.innerText.replace(/\\s+/g, ' ')};
    }""")
    check("点面弹出潜力区气泡", pop["shown"] and "🎯" in pop["text"] and "级" in pop["text"],
          pop["text"][:70])
    check("气泡报的就是点中的那块", pt["no"] in pop["text"], "%s vs %s" % (pt["no"], pop["text"][:40]))

    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
