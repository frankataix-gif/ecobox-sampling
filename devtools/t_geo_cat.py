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

    # 2. 每张卡都写死自己那一层：开关不重不漏
    ids = pg.evaluate("() => allLayers().map(L => L.id)")
    shown = pg.evaluate("() => [...document.querySelectorAll('#geo_page input[data-lay]')]"
                        ".map(e => e.dataset.lay)")
    dup = sorted({i for i in shown if shown.count(i) > 1})
    check("每层只有一个开关", not dup, str(dup))
    check("每层都有开关", sorted(ids) == sorted(shown),
          "缺 %s / 多 %s" % (sorted(set(ids) - set(shown)), sorted(set(shown) - set(ids))))

    heads = pg.evaluate("() => [...document.querySelectorAll('#geo_page .card h3')]"
                        ".map(h => h.textContent.trim())")
    # 现场从上往下看的顺序：先挑图幅，再挑要下载的底图；「我在哪」已按用户要求删除
    ok_order = (len(heads) >= 2 and "区域资料包" in heads[0]
                and "离线底图" in heads[-1]
                and any("野外目标" in h for h in heads[:-1])
                and not any("我在哪" in h for h in heads))
    check("卡片顺序固定", ok_order, " / ".join(heads))

    # 3. 开关照常，刷新后还在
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

    wide = pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check("不横向溢出", wide[0] <= wide[1] + 1, "%d / %d" % (wide[0], wide[1]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
