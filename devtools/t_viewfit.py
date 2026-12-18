"""换机型 / 换方向 / 离线条出现时，采集与地图两页要自己贴住窗口，不能是固定一档。

采查看的是宽度：内容区应该等于 min(视口, 640) - 24，不能被某个子元素的最窄宽度锁死。
地图查的是高度：容器吃掉页头与导航条之间的全部空间，画布缓冲区 = 显示尺寸 × 像素比。
"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/").rstrip("/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
FORM = """() => {
  const sec = document.getElementById('pg-form');
  const r = sec.getBoundingClientRect();
  const wide = [...sec.querySelectorAll('*')].filter(e => {
    const b = e.getBoundingClientRect();
    return b.width > window.innerWidth + 1 || b.right > window.innerWidth + 1;
  }).map(e => e.id || e.className || e.tagName);
  return {w: Math.round(r.width), innerW: window.innerWidth,
          scrollW: document.documentElement.scrollWidth, wide: wide.slice(0, 3)};
}"""
MAP = """() => {
  const w = document.getElementById('mapwrap');
  const cv = document.getElementById('map');
  const nav = document.querySelector('nav').getBoundingClientRect();
  const head = document.querySelector('header').getBoundingClientRect();
  const r = w.getBoundingClientRect();
  return {gap: Math.round(nav.top - r.bottom), top: Math.round(r.top - head.bottom - 12),
          h: Math.round(r.height), cvH: Math.round(cv.getBoundingClientRect().height),
          bufW: cv.width, bufH: cv.height, dpr: devicePixelRatio,
          docH: document.documentElement.scrollHeight, innerH: window.innerHeight};
}"""
OFFBAR = """(show) => {
  const b = document.getElementById('offbar');
  b.classList.toggle('hidden', !show);
  b.textContent = '正在后台缓存离线副本…好了就不用管，断网也能打开';
}"""
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-32s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


DEVICES = [(320, 568), (360, 640), (390, 844), (412, 915), (430, 932), (768, 1024), (844, 390)]

with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in DEVICES:
        ctx = b.new_context(viewport={"width": w, "height": h}, user_agent=UA,
                            is_mobile=True, has_touch=True, device_scale_factor=3)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(BASE + "/", wait_until="load", timeout=60000)
        pg.wait_for_function("() => window.__booted === true", timeout=60000)
        as_user(pg, "elizabeth")

        pg.click('nav button[data-pg="pg-form"]')
        pg.wait_for_timeout(500)
        f = pg.evaluate(FORM)
        want = min(w, 640) - 24
        check("%dx%d 采集页吃满宽度" % (w, h), abs(f["w"] - want) <= 2,
              "实际 %d / 应为 %d" % (f["w"], want))
        check("%dx%d 采集页无横向溢出" % (w, h),
              not f["wide"] and f["scrollW"] <= f["innerW"] + 1, str(f["wide"]))

        pg.click('nav button[data-pg="pg-map"]')
        pg.wait_for_timeout(1200)
        m = pg.evaluate(MAP)
        check("%dx%d 地图贴住导航条" % (w, h), m["gap"] == 28, "距导航 %dpx" % m["gap"])
        check("%dx%d 地图不产生整页滚动" % (w, h), m["docH"] <= m["innerH"] + 1,
              "docH %d / innerH %d" % (m["docH"], m["innerH"]))
        check("%dx%d 画布按像素比铺满" % (w, h),
              abs(m["cvH"] - m["h"]) <= 1 and abs(m["bufH"] - m["h"] * m["dpr"]) <= m["dpr"],
              "容器 %d / 画布 %d / 缓冲区 %d" % (m["h"], m["cvH"], m["bufH"]))

        pg.evaluate(OFFBAR, True)
        pg.wait_for_timeout(400)
        off = pg.evaluate(MAP)
        check("%dx%d 离线条出现仍贴住" % (w, h), off["gap"] == 28, "距导航 %dpx" % off["gap"])
        pg.evaluate(OFFBAR, False)
        pg.wait_for_timeout(400)
        back = pg.evaluate(MAP)
        check("%dx%d 离线条收起仍贴住" % (w, h), back["gap"] == 28 and back["h"] == m["h"],
              "距导航 %dpx / 高 %d→%d" % (back["gap"], m["h"], back["h"]))
        check("%dx%d 没有 JS 报错" % (w, h), not errs, " ".join(errs[:2]))
        ctx.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
