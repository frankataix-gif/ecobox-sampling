# -*- coding: utf-8 -*-
"""地质页图层开关：分层是系统设定（卡片写死），页面上没有任何改分类的入口。"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-26s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(2000)  # index.html 的 meta refresh 会再导航一次
    pg.evaluate("""async () => {
      await store.set('user', 'elizabeth'); await store.set('user_login', 'elizabeth');
      await store.set('recorder', 'elizabeth'); await store.set('first_setup_ok', 1);
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)

    # 1. 分类只由代码决定：没有分类面板，也没有任何编辑入口
    check("没有资料分类卡片", pg.evaluate(
        "() => ![...document.querySelectorAll('#geo_page .card h3')]"
        ".some(h => h.textContent.includes('资料分类'))"))
    for name, sel in (("没有改分类下拉", "select[data-move]"),
                      ("没有整理分类按钮", "button[data-catall]"),
                      ("没有编辑分类按钮", "button[data-editmode]"),
                      ("没有新建分类按钮", "button[data-newcat]"),
                      ("没有全部/只留底图", "button[data-all]"),
                      ("没有分类标签条", "#cat_tabs")):
        check(name, pg.evaluate("(s) => !document.querySelector('#geo_page ' + s)", sel))
    check("没有分类运行时", pg.evaluate("() => typeof CAT === 'undefined'"))

    # 2. 三档分栏，每档只列自己那几层：三档的开关加起来不重不漏
    check("三档都在", pg.evaluate(
        "() => [...document.querySelectorAll('#geo_page button[data-gtab]')].map(b => b.dataset.gtab)")
        == ["region", "national", "project"])
    # 页顶不挂大标题和说明：直接进分栏，现场少滚一屏
    check("地质页顶部没有标题", pg.evaluate(
        "() => !document.querySelector('#pg-geo h2')"))
    check("地质页顶部没有说明段", pg.evaluate(
        "() => ![...document.querySelectorAll('#pg-geo > p')].length"))
    # 戴手套点得动：三档按钮至少 44px 高（手指热区），且按下立刻高亮
    boxes = pg.evaluate("() => [...document.querySelectorAll('#geo_page button[data-gtab]')]"
                        ".map(b => Math.round(b.getBoundingClientRect().height))")
    check("三档按钮够高", all(h >= 44 for h in boxes), str(boxes))
    lit = pg.evaluate("""() => {
      const b = document.querySelector('#geo_page button[data-gtab="project"]');
      b.click();
      const on = [...document.querySelectorAll('#geo_page button[data-gtab]')]
        .filter(x => x.classList.contains('on')).map(x => x.dataset.gtab);
      return on;
    }""")
    check("按下立刻点亮", lit == ["project"], str(lit))
    pg.wait_for_timeout(1200)
    ids = pg.evaluate("() => allLayers().map(L => L.id)")
    shown = []
    for k in ("region", "national", "project"):
        pg.evaluate("(k) => geoTab(k)", k)
        pg.wait_for_timeout(1100)
        shown += pg.evaluate("() => [...document.querySelectorAll('#geo_page input[data-lay]')]"
                             ".map(e => e.dataset.lay)")
    dup = sorted({i for i in shown if shown.count(i) > 1})
    check("每层只有一个开关", not dup, str(dup))
    check("每层都有开关", sorted(ids) == sorted(shown),
          "缺 %s / 多 %s" % (sorted(set(ids) - set(shown)), sorted(set(shown) - set(ids))))

    pg.evaluate("() => geoTab('region')")
    pg.wait_for_timeout(1200)
    heads = pg.evaluate("() => [...document.querySelectorAll('#geo_page .card h3')]"
                        ".map(h => h.textContent.trim())")
    # 区域资料从上往下：先按图幅挑（一张图幅一张卡），再看地质/目标；道路/底图在全国数据，厂区在项目数据
    first_is_region = pg.evaluate(
        "() => { const c = document.querySelector('#geo_page .card');"
        " return !!c && c.hasAttribute('data-regcard') }")
    region_before_geo = pg.evaluate("""() => {
      const cards = [...document.querySelectorAll('#geo_page .card')];
      const i = cards.findIndex(c => c.hasAttribute('data-regcard'));
      const j = cards.findIndex(c => c.querySelector('h3').textContent.includes('区域地质'));
      return i >= 0 && j > i;
    }""")
    ok_order = (len(heads) >= 3 and first_is_region and region_before_geo
                and any("区域地质" in h for h in heads)
                and not any("野外目标" in h for h in heads)
                and not any("离线底图" in h or "道路" in h for h in heads)
                and not any("我在哪" in h for h in heads))
    check("区域资料档的卡片顺序", ok_order, " / ".join(heads))
    chips = pg.eval_on_selector_all("#reg_chips button[data-reg]", "els => els.map(e => e.textContent.trim())")
    check("图幅切换条在顶部", len(chips) >= 2 and chips[0] == "全部图幅", str(chips))
    regstat = pg.evaluate("""() => {
      const c = document.querySelector('#geo_page [data-regcard]');
      return {txt: c.innerText.replace(/\\s+/g, ' '), jump: !!c.querySelector('[data-regjump]')};
    }""")
    check("图幅卡带范围与数据量", "°E" in regstat["txt"] and "矿证" in regstat["txt"], regstat["txt"][:90])
    check("图幅卡能定位", regstat["jump"])
    # 矿点单独一个「矿点」会和取样点混起来：说清是图幅资料自带的那批
    check("图幅卡写「地质图矿点」", "地质图矿点" in regstat["txt"], regstat["txt"][:120])
    occ_lab = pg.evaluate("""() => {
      const i = document.querySelector('#geo_page input[data-lay="grp:occs"]');
      const row = i && (i.closest('label') || i.parentElement.parentElement);
      return row ? row.innerText.replace(/\\s+/g, ' ') : '';
    }""")
    check("图层开关写「地质图矿点」",
          "地质图矿点" in occ_lab and "矿点" not in occ_lab.replace("地质图矿点", ""),
          occ_lab[:90])
    # 实测矿脉整层下线（资料包里有 2 条，但没化验值、口径不清，现场用不上）
    check("区域地质没有矿脉一行",
          "矿脉" not in pg.inner_text("#geo_page")
          and not pg.evaluate("() => !!document.querySelector('#geo_page input[data-lay=\"grp:veins\"]')"))

    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1100)
    nat = pg.evaluate("() => [...document.querySelectorAll('#geo_page .card h3')]"
                      ".map(h => h.textContent.trim())")
    check("全国数据档是道路 + 底图",
          any("道路" in h for h in nat) and any("离线底图" in h for h in nat), " / ".join(nat))

    pg.evaluate("() => geoTab('region')")
    pg.wait_for_timeout(1100)

    # 3. 开关照常，刷新后还在（等高线归在「项目数据」档）
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(1200)
    before = pg.evaluate("() => layerOn('grp:contours')")
    pg.click('#geo_page input[data-lay="grp:contours"]')
    pg.wait_for_timeout(900)
    after = pg.evaluate("() => layerOn('grp:contours')")
    check("开关照常", after is not before, "%s -> %s" % (before, after))
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3500)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    check("刷新后保留", pg.evaluate("() => layerOn('grp:contours')") is after)
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(900)

    wide = pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check("不横向溢出", wide[0] <= wide[1] + 1, "%d / %d" % (wide[0], wide[1]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
