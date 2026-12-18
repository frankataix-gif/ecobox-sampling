"""数据页高度对齐：空列表 / 少量记录时，页面底部要跟其它 tab 一样收在导航条上方，
而不是缩在屏幕上半截留一大片空白。

关键回归项是「开机直接落在数据页」这条：以前靠 JS 量一次高度，量的时候页头
下面还挂着离线条 / 安装横幅，等它们收起来高度就放旧了，于是开机不对齐、切一圈
tab 再回来才对。现在撑满由 CSS flex 负责，量高度这条路不能再回来。
"""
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
OFFBAR = """(show) => {
  const b = document.getElementById('offbar');
  b.classList.toggle('hidden', !show);
  b.textContent = '正在后台缓存离线副本…好了就不用管，断网也能打开';
}"""
# 长列表滚到底：最后一张卡片不能被底部导航压住
LASTCARD = """() => {
  window.scrollTo(0, document.body.scrollHeight);
  const cards = [...document.querySelectorAll('#samlist .samcard, #samlist .card')];
  const last = cards[cards.length - 1];
  const nav = document.querySelector('nav').getBoundingClientRect();
  return {n: cards.length,
          gap: last ? Math.round(nav.top - last.getBoundingClientRect().bottom) : -9999};
}"""
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def fits(g, may_scroll=False):
    """内容底部离导航条 20~34px（= main 的 28px 下内边距）。离线条把内容顶到
    比屏幕还长时可以滚动，此时只要没被压扁就算过。"""
    if 20 <= g["gap"] <= 34:
        return True
    return may_scroll and g["docH"] > g["innerH"] and g["gap"] >= 0


with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in [(390, 844), (360, 640), (320, 568)]:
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
            check("%dx%d %s 铺满到导航" % (w, h, label), fits(g), "留白 %dpx" % g["gap"])
            if n == 0:
                t = pg.evaluate(TIPPOS)
                ok = bool(t) and t["height"] * 0.33 <= t["share"] <= t["height"] * 0.72
                check("%dx%d 空状态不贴顶部" % (w, h), ok,
                      "%.0f / %.0f" % (t["share"], t["height"]) if t else "没找到卡片")

        # 开机直接落在数据页（cur_page 记着上次停在这），不经过任何别的 tab
        pg.evaluate(SEED, 0)
        pg.evaluate("() => store.set('cur_page', 'pg-list')")
        pg.reload(wait_until="load")
        pg.wait_for_function("() => window.__booted === true", timeout=60000)
        pg.wait_for_timeout(600)
        boot = pg.evaluate(GEOM)
        check("%dx%d 开机直达也对齐" % (w, h), fits(boot), "留白 %dpx" % boot["gap"])

        # 页头下面那条离线条一出现就会把内容顶下去：高度必须跟着走，不能放旧
        pg.evaluate(OFFBAR, True)
        pg.wait_for_timeout(300)
        off = pg.evaluate(GEOM)
        check("%dx%d 离线条出现仍对齐" % (w, h), fits(off, may_scroll=True), "留白 %dpx" % off["gap"])
        pg.evaluate(OFFBAR, False)
        pg.wait_for_timeout(300)
        back = pg.evaluate(GEOM)
        check("%dx%d 离线条收起不留空" % (w, h), fits(back), "留白 %dpx" % back["gap"])

        # 换到别的 tab 再回来，位置要和开机时一模一样
        for tab in ("pg-set", "pg-geo", "pg-form"):
            pg.click('nav button[data-pg="%s"]' % tab)
            pg.wait_for_timeout(300)
        pg.click('nav button[data-pg="pg-list"]')
        pg.wait_for_timeout(900)
        g = pg.evaluate(GEOM)
        check("%dx%d 切换后与开机一致" % (w, h), abs(g["gap"] - boot["gap"]) <= 2,
              "开机 %dpx / 回来 %dpx" % (boot["gap"], g["gap"]))
        check("%dx%d 没有多余可滚动区" % (w, h), g["docH"] <= g["innerH"] + 1,
              "docH %d / innerH %d" % (g["docH"], g["innerH"]))

        # 列表超过一屏时，滚到底最后一张卡片也要能被看见（别被导航条压住）
        pg.evaluate(SEED, 12)
        pg.click('nav button[data-pg="pg-set"]')
        pg.wait_for_timeout(300)
        pg.click('nav button[data-pg="pg-list"]')
        pg.wait_for_timeout(1000)
        lc = pg.evaluate(LASTCARD)
        check("%dx%d 长列表底部不被导航压住" % (w, h), lc["n"] >= 12 and lc["gap"] >= 8,
              "%d 张 / 距导航 %dpx" % (lc["n"], lc["gap"]))
        check("%dx%d 没有 JS 报错" % (w, h), not errs, " ".join(errs[:2]))
        pg.evaluate("() => S.clear()")
        ctx.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
