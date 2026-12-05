# -*- coding: utf-8 -*-
"""底部导航必须是「点得到」的：五个页面逐格打点，地图不许滑到它下面。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
PAGES = ["pg-form", "pg-list", "pg-map", "pg-geo", "pg-set"]

bad = []


def check(name, ok, extra=""):
    print("  %-28s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad.append(name)


HIT = """() => {
    const nav = document.querySelector('nav');
    const out = [];
    nav.querySelectorAll('button').forEach(b => {
        const r = b.getBoundingClientRect();
        const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        if (!nav.contains(el)) out.push(b.textContent.trim() + ' -> ' + (el ? el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') : 'null'));
    });
    return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, device_scale_factor=2)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(3500)
    as_user(pg, suppress_login=True)

    h = pg.eval_on_selector("nav", "e => e.getBoundingClientRect().height")
    check("导航条够高", h >= 56, "%dpx" % h)

    for page in PAGES:
        pg.tap('nav button[data-pg="%s"]' % page)
        pg.wait_for_timeout(1100)
        check("%s 切得过去" % page, pg.is_visible("#" + page))
        stuck = pg.evaluate(HIT)
        check("%s 五个都点得到" % page, not stuck, "; ".join(stuck))

    # 地图页：地图和它的浮层不能钻到导航条下面
    pg.tap('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(1500)
    geo = pg.evaluate("""() => {
        const nav = document.querySelector('nav').getBoundingClientRect();
        const w = document.getElementById('mapwrap').getBoundingClientRect();
        return {navTop: nav.top, mapBottom: w.bottom, mapH: w.height};
    }""")
    check("地图底边在导航之上", geo["mapBottom"] <= geo["navTop"] + 1,
          "map底 %.0f / nav顶 %.0f" % (geo["mapBottom"], geo["navTop"]))

    # 取样点弹窗（贴在地图底部）也要露在导航上面
    shown = pg.evaluate("""() => {
        const pop = document.getElementById('mappop');
        pop.classList.remove('hidden');
        pop.textContent = '测试弹窗';
        const nav = document.querySelector('nav').getBoundingClientRect();
        const r = pop.getBoundingClientRect();
        pop.classList.add('hidden');
        return {popBottom: r.bottom, navTop: nav.top};
    }""")
    check("地图弹窗不被压住", shown["popBottom"] <= shown["navTop"] + 1,
          "弹窗底 %.0f / nav顶 %.0f" % (shown["popBottom"], shown["navTop"]))

    # 体检自己也要报「点得动」
    pg.tap('nav button[data-pg="pg-set"]')
    pg.wait_for_timeout(1200)
    txt = pg.inner_text("#set_health")
    check("体检报告导航可用", "✅" in txt and "挡住" not in txt, txt.replace("\n", " ")[:60])

    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if not bad else "FAIL (%d)" % len(bad))
sys.exit(1 if bad else 0)
