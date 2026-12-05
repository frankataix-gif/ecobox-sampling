"""底部导航：够高、五个短名、不挤、不挡内容。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
WANT = ["采集", "数据", "地图", "地质", "设置"]
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-26s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def run(width):
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": width, "height": 760}, user_agent=UA,
                            is_mobile=True, has_touch=True, device_scale_factor=2)
        pg = ctx.new_page()
        pg.goto(os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/"),
            wait_until="load", timeout=60000)
        pg.wait_for_timeout(3500)
        as_user(pg)
        info = pg.evaluate("""() => {
          const nav = document.querySelector('nav');
          const btns = [...nav.querySelectorAll('button')];
          const r = nav.getBoundingClientRect();
          return {
            h: Math.round(r.height), top: Math.round(r.top),
            labels: btns.map(b => b.textContent.trim()),
            w: btns.map(b => Math.round(b.getBoundingClientRect().width)),
            skew: document.documentElement.scrollWidth - innerWidth,
            fs: getComputedStyle(btns[0]).fontSize,
          };
        }""")
        check("%d 宽：导航高度" % width, info["h"] >= 60, "%dpx, 字号 %s" % (info["h"], info["fs"]))
        check("%d 宽：五个短名" % width, info["labels"] == WANT, " / ".join(info["labels"]))
        check("%d 宽：每格够点" % width, min(info["w"]) >= 58, "min %dpx" % min(info["w"]))
        check("%d 宽：横向不溢出" % width, info["skew"] <= 0, "skew %dpx" % info["skew"])

        # 最后一屏内容不该被导航栏盖住
        pg.click('nav button[data-pg="pg-set"]')
        pg.wait_for_timeout(900)
        pg.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        pg.wait_for_timeout(500)
        gap = pg.evaluate("""() => {
          const navTop = document.querySelector('nav').getBoundingClientRect().top;
          const cards = [...document.querySelectorAll('#pg-set .card')];
          const last = cards[cards.length - 1].getBoundingClientRect();
          return Math.round(navTop - last.bottom);
        }""")
        check("%d 宽：内容不被遮" % width, gap >= 0, "留白 %dpx" % gap)
        b.close()


run(390)
run(360)
print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
