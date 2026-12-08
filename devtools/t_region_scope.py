# -*- coding: utf-8 -*-
"""区域资料按图幅归类：一张地质图一条，范围内所有数据都挂在它下面。

  1. 顶部图幅切换条 = 全部 + 每张图幅
  2. 默认「全部图幅」：一张图幅一张卡，卡上有范围/地质/目标/矿证/取样点条数
  3. 选 Serenje：只剩这张卡，卡上报的矿证/取样点条数跟着收到这张图幅
  4. 图幅里的目标用范围定位（data-tgbb），不要求先上图
  5. 刷新后还停在选中的那张图幅
  6. 「全部图幅」能退回去
  7. 矿证 / 取样点两张卡在「项目数据」档，区域资料档不再列它们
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


def snap(pg):
    return pg.evaluate("""() => {
      const cards = [...document.querySelectorAll('#geo_page [data-regcard]')];
      const chip = [...document.querySelectorAll('#reg_chips button.on')].map(b => b.textContent.trim());
      const h3 = [...document.querySelectorAll('#geo_page .card h3')].map(h => h.textContent.trim());
      // 图幅卡摘要里报「矿证 N · 取样点 M」；没有 N 就是 null
      const cnt = (c, k) => {
        const m = new RegExp(k + ' (\\\\d+)').exec(c.innerText.replace(/\\s+/g, ' '));
        return m ? +m[1] : null;
      };
      return {n: cards.length, chip,
              regs: cards.map(c => c.querySelector('h3').textContent.trim()),
              heads: h3,
              lic: cards.map(c => cnt(c, '矿证')),
              samp: cards.map(c => cnt(c, '取样点')),
              tg: [...document.querySelectorAll('#geo_page button[data-tgbb]')].map(b => b.dataset.tgbb)};
    }""")


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(1800)
    as_user(pg, "elizabeth")
    pg.evaluate("async () => { await store.set('geo_region', ''); await store.set('geo_tab', 'region') }")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(2500)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    chips = pg.eval_on_selector_all("#reg_chips button[data-reg]", "els => els.map(e => e.textContent.trim())")
    check("切换条带「全部图幅」", chips[:1] == ["全部图幅"], str(chips))
    check("每张图幅一条", any("Serenje" in c for c in chips) and any("Chitambo" in c for c in chips),
          " / ".join(chips))

    allst = snap(pg)
    check("默认列全部图幅", allst["n"] >= 2, "%d 张" % allst["n"])
    check("默认选中「全部图幅」", allst["chip"] == ["全部图幅"], str(allst["chip"]))
    check("卡上写了经纬范围", pg.evaluate(
        "() => document.querySelector('#geo_page [data-regcard]').innerText.includes('°E')"))
    check("图幅卡报了矿证/取样点",
          None not in allst["lic"] and None not in allst["samp"],
          "%s / %s" % (allst["lic"], allst["samp"]))
    # 矿证 / 取样点两张卡已经挪到「项目数据」档，区域资料档只留图幅资料、地质和目标
    check("区域档不再有矿证/取样点卡",
          not any(("矿证" in h or "取样点" in h) for h in allst["heads"]), " / ".join(allst["heads"]))

    # ---- 选 Serenje：只剩这一张 ----
    idx = chips.index(next(c for c in chips if "Serenje" in c))
    pg.click('#reg_chips button[data-reg] >> nth=%d' % idx)
    pg.wait_for_timeout(2200)
    ser = snap(pg)
    check("只剩这张图幅的卡", ser["n"] == 1 and "Serenje" in ser["regs"][0], str(ser["regs"]))
    check("切换条高亮这张", ser["chip"] == [chips[idx]], str(ser["chip"]))

    real = pg.evaluate("""() => {
      const r = regions().find(x => x.name.includes('Serenje'));
      return {lic: licsIn(r).length, samp: sampsIn(r).length, allLic: LIC_ROWS.length, allSamp: PLAT.length};
    }""")
    check("矿证数与归属一致", ser["lic"] == [real["lic"]], str(ser["lic"]))
    check("取样点数与归属一致", ser["samp"] == [real["samp"]], str(ser["samp"]))
    check("确实比全部少", real["lic"] <= real["allLic"] and real["samp"] <= real["allSamp"],
          "%d/%d 证 · %d/%d 点" % (real["lic"], real["allLic"], real["samp"], real["allSamp"]))

    # ---- 按地理位置归类：图幅范围内（哪怕在资料包框外）都算这张图幅 ----
    edge = pg.evaluate("""async () => {
      const r = regions().find(x => x.name.includes('Serenje'));
      const b = r.bb;
      REC.samples.push({id:'t_edge', lat:(b[0]+b[2])/2, lon:b[3]-0.01, nm:'边界点'});
      REC.samples.push({id:'t_out',  lat:b[0]-1.2, lon:b[1], nm:'图外点'});
      await renderGeoPage();
      const ser = regions().find(x => x.name.includes('Serenje'));
      const chi = regions().find(x => x.name.includes('Chitambo'));
      return {ser: sampsIn(ser).map(s => s.id), chi: sampsIn(chi).map(s => s.id),
              serBB: ser.bb, packBB: regBB(ser.pack)};
    }""")
    check("压边点归 Serenje", "t_edge" in edge["ser"], str(len(edge["ser"])))
    check("图外点不归任何图幅",
          "t_out" not in edge["ser"] and "t_out" not in edge["chi"])
    check("归类看的是图幅范围而非资料包框",
          edge["serBB"] != edge["packBB"] and edge["serBB"][2] > edge["packBB"][2],
          "%s vs %s" % (edge["serBB"], edge["packBB"]))
    pg.wait_for_timeout(1200)
    ser3 = snap(pg)
    check("卡上的条数跟着更新", ser3["samp"] == [len(edge["ser"])], str(ser3["samp"]))
    pg.evaluate("""async () => {
      REC.samples = REC.samples.filter(s => !String(s.id).startsWith('t_'));
      await renderGeoPage();
    }""")

    # ---- 这张图幅还没上图时，目标也要能定位（按范围） ----
    if not pg.evaluate("() => REG.sel.length"):
        check("未上图时提示去选择", "选择上图" in pg.evaluate(
            "() => document.querySelector('#geo_page [data-regcard]').innerText"))
    pg.click('#geo_page [data-regcard] button[data-pack]')
    pg.wait_for_timeout(4000)
    pg.click('nav button[data-pg="pg-geo"]')   # 选完会重画，回来看一眼
    pg.wait_for_timeout(2500)
    ser2 = snap(pg)
    check("上图后可列出目标", len(ser2["tg"]) > 0, "%d 个" % len(ser2["tg"]))
    check("目标都挂在本图幅下", all(k.startswith("serenje_1330nw:") or k.startswith("pack:") is False
                                for k in ser2["tg"]) and len(ser2["tg"]) > 0, str(ser2["tg"][:3]))

    # 点第一个目标：切地图 + 目标层打开
    pg.click('#geo_page button[data-tgbb]')
    pg.wait_for_timeout(3000)
    on = pg.evaluate("() => ({map: !document.getElementById('pg-map').classList.contains('hidden'),"
                     " zone: layerOn('grp:zone') || layerOn('grp:abc'), z: map.z})")
    check("目标定位进地图", on["map"] is True)
    check("目标图层自动开", on["zone"] is True)
    check("缩到目标范围", on["z"] >= 9, "z=%s" % on["z"])

    # ---- 刷新记得这张图幅 ----
    pg.reload(wait_until="load")
    pg.wait_for_timeout(2600)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)
    kept = snap(pg)
    check("刷新后还在 Serenje", kept["n"] == 1 and "Serenje" in kept["regs"][0], str(kept["regs"]))
    check("刷新后切换条仍高亮", "Serenje" in kept["chip"][0], str(kept["chip"]))

    # ---- 退回全部 ----
    pg.click('#reg_chips button[data-reg=""]')
    pg.wait_for_timeout(2000)
    back = snap(pg)
    check("能退回全部图幅", back["n"] >= 2 and back["chip"] == ["全部图幅"], "%d 张 %s" % (back["n"], back["chip"]))

    # ---- 矿证 / 取样点两张卡在「项目数据」档 ----
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(1600)
    prj = pg.evaluate("""() => {
      const heads = [...document.querySelectorAll('#geo_page .card h3')].map(h => h.textContent.trim());
      return {heads, lic: LIC_ROWS.length, samp: PLAT.length,
              jumps: ['lic', 'samp'].every(k => {
                const b = document.querySelector('#geo_page [data-jump="' + k + '"]');
                return !!b && !!b.closest('.card');
              })};
    }""")
    check("矿证卡在项目数据档",
          any("矿证" in h and ("%d 个证" % prj["lic"]) in h for h in prj["heads"]), " / ".join(prj["heads"]))
    check("取样点卡在项目数据档",
          any("取样点" in h and ("%d 条" % prj["samp"]) in h for h in prj["heads"]), " / ".join(prj["heads"]))
    check("两张卡都带定位", prj["jumps"])
    pg.evaluate("() => geoTab('region')")
    pg.wait_for_timeout(1000)

    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
