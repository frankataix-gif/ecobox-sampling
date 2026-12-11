"""数据页高度对齐：空列表 / 少量记录时，页面底部要跟其它 tab 一样收在导航条上方，
而不是缩在屏幕上半截留一大片空白。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
SEED = """async (n) => {
  await S.clear();
  for (let i = 0; i < n; i++) {
    await S.put({sample_id:'SER-'+(910+i), kind:'sample', sample_type:'岩屑',
      sample_time:'2026-12-10T08:20:00', latitude:-13.02, longitude:30.42, altitude:1210,
      gps_accuracy:6, lithology:'片岩', loc_status:'已定位', description:'褐红色片岩',
      remark:'', recorder:'elizabeth', photos:[], status:'pending', assays:[],
      created_at:'2026-12-10T08:20:00'});
  }
  await refreshSampleCache();
}"""
GEOM = """() => {
  const sec = document.getElementById('pg-list');
  const nav = document.querySelector('nav').getBoundingClientRect();
  const r = sec.getBoundingClientRect();
  return {bottom: Math.round(r.bottom), navTop: Math.round(nav.top),
          gap: Math.round(nav.top - r.bottom),
          docH: Math.round(document.documentElement.scrollHeight),
          innerH: window.innerHeight};
}"""
# 空状态卡片不能贴在上半截：卡片中心要落在列表区中间 1/3
TIPPOS = """() => {
  const sec = document.getElementById('pg-list');
  const tip = document.getElementById('empty_tip');
  if (!tip || tip.classList.contains('hidden')) return null;
  const s = sec.getBoundingClientRect(), t = tip.getBoundingClientRect();
  return {share: (t.top + t.bottom) / 2 - s.top, height: s.height};
}"""
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in [(390, 844), (360, 640)]:
        ctx = b.new_context(viewport={"width": w, "height": h}, user_agent=UA,
                            is_mobile=True, has_touch=True, device_scale_factor=2)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/"),
                wait_until="load", timeout=60000)
        pg.wait_for_function("() => window.__booted === true", timeout=60000)
        as_user(pg, "elizabeth")

        for n, label in [(0, "空列表"), (1, "1 条记录")]:
            pg.evaluate(SEED, n)
            pg.click('nav button[data-pg="pg-list"]')
            pg.wait_for_timeout(1000)
            g = pg.evaluate(GEOM)
            check("%dx%d %s 铺满到导航" % (w, h, label), 0 <= g["gap"] <= 40, "留白 %dpx" % g["gap"])
            if n == 0:
                t = pg.evaluate(TIPPOS)
                ok = bool(t) and t["height"] * 0.33 <= t["share"] <= t["height"] * 0.72
                check("%dx%d 空状态不贴顶部" % (w, h), ok,
                      "%.0f / %.0f" % (t["share"], t["height"]) if t else "没找到卡片")

        # 换到别的 tab 再回来，高度要重新算（不是只在第一次算）
        pg.click('nav button[data-pg="pg-set"]')
        pg.wait_for_timeout(500)
        pg.click('nav button[data-pg="pg-list"]')
        pg.wait_for_timeout(900)
        g = pg.evaluate(GEOM)
        check("%dx%d 切换后仍然对齐" % (w, h), 0 <= g["gap"] <= 40, "留白 %dpx" % g["gap"])

        check("%dx%d 没有 JS 报错" % (w, h), not errs, " ".join(errs[:2]))
        pg.evaluate("() => S.clear()")
        ctx.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
