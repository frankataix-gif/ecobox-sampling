# -*- coding: utf-8 -*-
"""Geo page categories: 地质图 / 矿点 fixed first, user-created groups work."""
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
    pg.wait_for_timeout(3500)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.click('#geo_page button[data-catall]')
    pg.wait_for_timeout(1000)

    # 1. 两个固定组排在最前
    groups = pg.evaluate("() => CAT.groups.map(g => g.n)")
    check("固定顺序", groups[0].find("地质图") >= 0 and groups[1].find("矿点") >= 0, " / ".join(groups[:3]))
    heads = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')]
        .find(c => c.querySelector('h3') && c.querySelector('h3').textContent.includes('资料分类'));
      return [...card.querySelectorAll('div > b')].map(e => e.textContent.trim());
    }""")
    check("页面首组是地质图", heads and heads[0].find("地质图") >= 0, " / ".join(heads[:4]))

    # 2. 矿点归在「矿点」组里
    occ = pg.evaluate("() => layerGroup('grp:occs')")
    check("矿点单独成组", occ == "occ", occ)
    img = pg.evaluate("() => layerGroup('img:geo_1230se.jpg')")
    check("图幅归到地质图", img == "map", img)

    # 3. 编辑模式：每层出现归类下拉
    check("默认不显示下拉", pg.evaluate("() => !document.querySelector('#geo_page select[data-move]')"))
    pg.click('#geo_page button[data-editmode]')
    pg.wait_for_timeout(900)
    n_sel = pg.evaluate("() => document.querySelectorAll('#geo_page select[data-move]').length")
    n_lay = pg.evaluate("() => document.querySelectorAll('#geo_page input[data-lay]').length")
    check("每层都能归类", n_sel >= 9 and n_lay >= 5, "%d 层 / %d 下拉" % (n_lay, n_sel))
    # 图层开关只该有一处：卡片里。资料分类里再列一遍就是重复
    dup = pg.evaluate("""() => {
      const seen = {};
      for (const el of document.querySelectorAll('#geo_page input[data-lay]'))
        seen[el.dataset.lay] = (seen[el.dataset.lay] || 0) + 1;
      return Object.keys(seen).filter(k => seen[k] > 1);
    }""")
    check("每层只有一个开关", not dup, str(dup))
    cat_box = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')]
        .find(c => c.querySelector('h3') && c.querySelector('h3').textContent.includes('资料分类'));
      return card ? card.querySelectorAll('input[data-lay]').length : -1;
    }""")
    check("资料分类里没有开关", cat_box == 0, "%d 个" % cat_box)
    wide = pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check("编辑模式不横向溢出", wide[0] <= wide[1] + 1, "%d / %d" % (wide[0], wide[1]))

    # 4. 新建分类
    pg.once("dialog", lambda d: d.accept("物探异常"))
    pg.click('#geo_page button[data-newcat]')
    pg.wait_for_timeout(1200)
    new_id = pg.evaluate("() => CAT.groups[CAT.groups.length - 1].id")
    new_name = pg.evaluate("() => CAT.groups[CAT.groups.length - 1].n")
    check("新建分类", new_name == "物探异常", "%s=%s" % (new_id, new_name))

    # 5. 把等高线归到新分类
    pg.select_option('select[data-move="grp:contours"]', new_id)
    pg.wait_for_timeout(1200)
    check("移到新分类", pg.evaluate("() => layerGroup('grp:contours')") == new_id)
    card_txt = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')]
        .find(c => c.querySelector('h3') && c.querySelector('h3').textContent.includes('资料分类'));
      return card.innerText;
    }""")
    check("页面跟着搬家", card_txt.find("物探异常") < card_txt.find("厂区等高线 2m"),
          "新分类排在等高线前面")

    # 6. 刷新后还在
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3500)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.click('#geo_page button[data-catall]')
    pg.wait_for_timeout(800)
    kept = pg.evaluate("() => [layerGroup('grp:contours'), CAT.groups.some(g => g.n === '物探异常')]")
    check("刷新后保留", kept == [new_id, True], str(kept))

    # 7. 图层开关照常
    before = pg.evaluate("() => layerOn('grp:contours')")
    pg.click('#geo_page input[data-lay="grp:contours"]')
    pg.wait_for_timeout(900)
    after = pg.evaluate("() => layerOn('grp:contours')")
    check("开关照常", after is not before, "%s -> %s" % (before, after))
    pg.click('#geo_page input[data-lay="grp:contours"]')
    pg.wait_for_timeout(600)

    # 8. 顶部标签：编辑分类时才出现（明细只在编辑时展开），点哪个跳哪个
    check("非编辑模式不显示标签", pg.evaluate("() => !document.getElementById('cat_tabs')"))
    pg.click('#geo_page button[data-editmode]')
    pg.wait_for_timeout(900)
    n_tab = pg.evaluate("() => document.querySelectorAll('#cat_tabs button').length")
    n_grp = pg.evaluate("() => CAT.groups.length")
    names = pg.evaluate("() => [...document.querySelectorAll('#cat_tabs button')].map(b => b.textContent)")
    check("标签齐全", n_tab == n_grp and "地质图" in names[0] and "矿点" in names[1],
          "%d 个 / %s" % (n_tab, " ".join(names)))
    pg.click('#cat_tabs button[data-cattab="site"]')
    pg.wait_for_timeout(1200)
    top = pg.evaluate("() => document.getElementById('catv_site').getBoundingClientRect().top")
    check("点标签跳到该分类", -10 <= top <= 220, "top=%.0f" % top)
    lit = pg.evaluate("""() => [...document.querySelectorAll('#cat_tabs button')]
        .filter(b => getComputedStyle(b).backgroundColor === 'rgb(22, 101, 52)')
        .map(b => b.dataset.cattab)""")
    check("标签跟着高亮", lit == ["site"], str(lit))
    pg.evaluate("() => document.getElementById('catv_road').scrollIntoView()")
    pg.wait_for_timeout(700)
    bar = pg.evaluate("() => document.getElementById('cat_tabs').getBoundingClientRect().top")
    check("标签条吸顶", -10 <= bar <= 90, "top=%.0f" % bar)

    # 9. 删分类 → 回到默认分类（此时还在编辑模式）
    pg.once("dialog", lambda d: d.accept())
    pg.click('#geo_page button[data-catedit="del:%s"]' % new_id)
    pg.wait_for_timeout(1200)
    after = pg.evaluate("() => [layerGroup('grp:contours'), CAT.groups.some(g => g.id === '%s')]" % new_id)
    check("删分类回默认分类", after == ["site", False], str(after))
    txt = pg.evaluate("() => document.querySelector('#geo_page').innerText")
    check("分类从页面消失", "物探异常" not in txt)
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
