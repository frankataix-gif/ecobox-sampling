# -*- coding: utf-8 -*-
"""13A 理论潜力区按矿种分组：钽铌 / 铍 / 锂 三组，不列单块。

  1. Serenje 1330NW 卡下多出「理论潜力区（13A）」，报 412 块
  2. 只有三个矿种 chips（钽铌 130 / 铍 173 / 锂 109），没有单块编号
  3. 默认三个矿种全开；列表就是三行，各报块数、面积、分级构成
  4. 点 chip 取消一个矿种：地图跟着少画这个矿种，至少留一个
  5. 每行「定位」跳地图并落在该矿种全部面的范围里
  6. 点地图上的面：气泡先说矿种（铍），再报这块和铍全区的量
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
# 数画布上某种矿种颜色的像素：图层到底画了没有，肉眼容易误判，用像素说话
PX = """() => {
  const cv = document.querySelector('#pg-map canvas');
  const c = cv.getContext('2d');
  const d = c.getImageData(0, 0, cv.width, cv.height).data;
  const cnt = hex => {
    const n = parseInt(hex.slice(1), 16), R = n >> 16 & 255, G = n >> 8 & 255, B = n & 255;
    let k = 0;
    for (let i = 0; i < d.length; i += 4)
      if (Math.abs(d[i] - R) < 14 && Math.abs(d[i + 1] - G) < 14 && Math.abs(d[i + 2] - B) < 14) k++;
    return k;
  };
  return {be: cnt('#0369a1'), li: cnt('#15803d'), tanb: cnt('#a21caf')};
}"""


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
    pg.evaluate("""async () => {
      await store.set('geo_region', 'serenje_1330nw');
      await store.set('geo_tab', 'region');
      await store.set('pz_filt', ['TaNb', 'Be', 'LiCs']);
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(2000)
    pg.evaluate("async () => { await selectRegion('serenje'); }")
    pg.wait_for_timeout(1500)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    st = pg.evaluate("""() => {
      const card = document.querySelector('#geo_page [data-regcard="serenje_1330nw"]');
      const txt = card.innerText.replace(/\\s+/g, ' ');
      const chips = [...card.querySelectorAll('#pz_chips button')].map(x => x.textContent.trim());
      const onChips = [...card.querySelectorAll('#pz_chips button.on')].map(x => x.textContent.trim());
      const rows = [...card.querySelectorAll('[data-pzjump]')].map(x => x.closest('div[style*="display:flex"]').innerText.replace(/\\s+/g, ' '));
      const lay = card.querySelector('input[data-lay="grp:pz"]');
      const per = {};
      for (const z of PZONES) {
        const o = per[z.m] = per[z.m] || {n: 0, k: 0};
        o.n++; o.k += +z.k || 0;
      }
      return {
        text: txt, chips, onChips, rows,
        layOn: lay ? lay.checked : null,
        pz: PZONES.length, filt: [...PZ_FILT].sort(), per,
        has412: txt.includes(PZONES.length + ' 块'),
        mapLayer: allLayers().some(l => l.id === 'grp:pz' && l.count === PZONES.length),
        blockNo: /[A-Za-z]+-[A-Z]\\d+-\\d+/.test(txt),
      };
    }""")
    check("Serenje 卡下有潜力区块", "理论潜力区" in st["text"], st["text"][:60])
    check("条数与包体一致（412）", st["pz"] == 412 and st["has412"], "%d 条" % st["pz"])
    check("只有三个矿种 chips",
          st["chips"] == ["钽铌 130", "铍 173", "锂 109"], str(st["chips"]))
    check("默认三个矿种全开",
          st["filt"] == ["Be", "LiCs", "TaNb"] and len(st["onChips"]) == 3, str(st["onChips"]))
    check("列表就是三行，不列单块", len(st["rows"]) == 3 and not st["blockNo"], str(len(st["rows"])))
    ok_rows = all(str(st["per"][k]["n"]) + " 块" in st["rows"][i]
                  and ("%.1f km²" % st["per"][k]["k"]) in st["rows"][i]
                  for i, k in enumerate(["TaNb", "Be", "LiCs"]))
    check("每行报块数和面积", ok_rows, " | ".join(st["rows"])[:110])
    check("图层清单一并收录", st["mapLayer"])
    check("图层默认已开", st["layOn"] is True, str(st["layOn"]))

    # ---- 取消一个矿种：地图少画这一组，列表三行还在 ----
    pg.click('#pz_chips button[data-pz="LiCs"]')
    pg.wait_for_timeout(1200)
    st2 = pg.evaluate("""() => ({
      filt: [...PZ_FILT].sort(),
      drawn: PZONES.filter(z => PZ_FILT.has(z.m)).length,
      li: PZONES.filter(z => z.m === 'LiCs').length,
      rows: document.querySelectorAll('#geo_page [data-pzjump]').length,
    })""")
    check("取消锂后只剩钽铌+铍", st2["filt"] == ["Be", "TaNb"], str(st2["filt"]))
    check("地图少画锂那一组", st2["drawn"] == 412 - st2["li"],
          "%d（锂 %d 块）" % (st2["drawn"], st2["li"]))
    check("三行仍在（锂变灰）", st2["rows"] == 3, str(st2["rows"]))

    # 只剩一个矿种时不许再取消
    pg.click('#pz_chips button[data-pz="TaNb"]')
    pg.wait_for_timeout(1000)
    pg.click('#pz_chips button[data-pz="Be"]')
    pg.wait_for_timeout(900)
    left = pg.evaluate("() => [...PZ_FILT]")
    check("至少留一个矿种", left == ["Be"], str(left))

    # ---- 单勾一个矿种必须全画（这曾经是 bug：抽稀把 173 块砍到 37 块，看着像没数据）----
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(2000)
    single = pg.evaluate("""async () => {
      const out = {};
      for (const m of ['Be', 'LiCs']) {
        PZ_FILT = new Set([m]);
        map.pinned = true; map.z = 9;
        map.cx = lon2x(30.25, 12); map.cy = lat2y(-13.25, 12);
        await map.draw();
        out[m] = {minN: pzMinN(9), total: PZONES.filter(z => z.m === m).length};
      }
      return out;
    }""")
    check("单勾铍 z9 不抽稀", single["Be"]["minN"] == 1, "n≥%d / %d 块" % (single["Be"]["minN"], single["Be"]["total"]))
    check("单勾锂 z9 不抽稀", single["LiCs"]["minN"] == 1, "n≥%d / %d 块" % (single["LiCs"]["minN"], single["LiCs"]["total"]))

    # 画布上真有这个矿种颜色的像素（当前只有锂勾着）
    pg.wait_for_timeout(1200)
    px = pg.evaluate(PX)
    check("锂在图上有可见像素", px["li"] > 200, "锂 %d px" % px["li"])

    pg.evaluate("async () => { PZ_FILT = new Set(['Be']); await store.set('pz_filt', ['Be']); await map.draw(); }")
    pg.wait_for_timeout(1500)
    px2 = pg.evaluate(PX)
    check("铍在图上有可见像素", px2["be"] > 200, "铍 %d px" % px2["be"])

    # 定位单个矿种不该退到看不清的 z9
    pg.evaluate("() => goMapJump('pz', 'LiCs')")
    pg.wait_for_timeout(2000)
    zj = pg.evaluate("() => map.z")
    check("定位矿种后不缩成 z9", zj >= 10, "z%d" % zj)

    # ---- 定位：铍全部 ----
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2000)
    pg.click('#geo_page [data-pzjump="Be"]')
    pg.wait_for_timeout(2400)
    jump = pg.evaluate("""() => {
      const zs = PZONES.filter(z => z.m === 'Be');
      const bb = [Math.min(...zs.map(z => z.bb[0])), Math.min(...zs.map(z => z.bb[1])),
                  Math.max(...zs.map(z => z.bb[2])), Math.max(...zs.map(z => z.bb[3]))];
      const [la, lo] = map.toLL(map.cv.width / devicePixelRatio / 2, map.cv.height / devicePixelRatio / 2);
      return {center: [la, lo], bb, n: zs.length,
              inBB: la >= bb[0] && la <= bb[2] && lo >= bb[1] && lo <= bb[3],
              page: !document.querySelector('#pg-map').classList.contains('hidden'),
              on: layerOn('grp:pz')};
    }""")
    check("定位切到地图页", jump["page"])
    check("图上开着潜力区", jump["on"])
    check("落在铍全部面的范围里", jump["inBB"], "%d 块 %s" % (jump["n"], jump["center"]))
    lod = pg.evaluate("""async () => {
      PZ_FILT = new Set(['TaNb', 'Be', 'LiCs']);
      await map.draw();
      return {
        z: map.z, minN: pzMinN(map.z),
        dense: PZONES.filter(z => PZ_FILT.has(z.m) && +z.n >= pzMinN(map.z)).length,
        all: PZONES.filter(z => PZ_FILT.has(z.m)).length,
        z13: pzMinN(13)
      };
    }""")
    check("三矿全开时缩远才抽稀", lod["minN"] >= 2 and lod["dense"] < lod["all"],
          "z%d n≥%d：%d/%d 块" % (lod["z"], lod["minN"], lod["dense"], lod["all"]))
    check("放大到 z13 全画", lod["z13"] == 1, str(lod["z13"]))

    # ---- 点地图上的铍面：气泡先说矿种，再报这块和全区 ----
    # 缩得远只画叠合密的块，先放大到能看见所有块再点
    pg.evaluate("""() => {
      const zs = PZONES.filter(z => z.m === 'Be').sort((a, b) => (+b.k || 0) - (+a.k || 0));
      const Z = zs[0];
      map.z = 13;
      map.centerOn((Z.bb[0] + Z.bb[2]) / 2, (Z.bb[1] + Z.bb[3]) / 2);
    }""")
    pg.wait_for_timeout(1500)
    pt = pg.evaluate("""() => {
      const zs = PZONES.filter(z => z.m === 'Be').sort((a, b) => (+b.k || 0) - (+a.k || 0));
      const Z = zs[0];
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
      return {x: r.left + px, y: r.top + py, no: at && at.no, m: at && at.m};
    }""")
    check("找得到铍面内的一点", bool(pt and pt.get("m") == "Be"), str(pt and pt.get("no")))
    pg.mouse.click(pt["x"], pt["y"])
    pg.wait_for_timeout(900)
    pop = pg.evaluate("""() => {
      const el = document.getElementById('mappop');
      return {shown: !el.classList.contains('hidden'), text: el.innerText.replace(/\\s+/g, ' ')};
    }""")
    check("点面弹出潜力区气泡", pop["shown"] and "🎯" in pop["text"], pop["text"][:60])
    check("气泡先说矿种（铍）", pop["text"].startswith("🎯 铍"), pop["text"][:40])
    check("气泡带铍全区的量", "铍全区" in pop["text"] and "173 块" in pop["text"], pop["text"][:120])
    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
