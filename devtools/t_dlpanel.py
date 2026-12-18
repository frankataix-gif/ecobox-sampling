# -*- coding: utf-8 -*-
"""下载离线地图面板：全国底图级别可选（z10–z13，带张数/体积/耗时），没有矿区范围；
首装自动下载前面板已填好（下拉框不能是空的）；本地影像包仍走自己的按钮。"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def open_ctx(b, fresh=True):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, device_scale_factor=2)
    ctx.route("**/tile.openstreetmap.org/**", lambda r: r.abort())
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    if fresh:
        pg.evaluate("async () => { await store.set('user','测试'); await store.set('recorder','测试');"
                    " await store.set('first_setup_ok',1); document.getElementById('loginmodal').classList.add('hidden'); }")
        pg.reload(wait_until="load")
        pg.wait_for_timeout(2500)
        pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")
    return ctx, pg


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx, pg = open_ctx(b)
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(1200)
    pg.evaluate("() => openDl()")
    pg.wait_for_timeout(1500)
    check("面板打开", pg.is_visible("#dlmodal"))
    check("没有矿区范围按钮", pg.query_selector("#dlmine") is None)
    opts = pg.evaluate("() => [...$('dl_zoom').options].map(o => [o.value, o.textContent])")
    check("全国级别 4 档", [o[0] for o in opts] == ["10", "11", "12", "13"], str([o[0] for o in opts]))
    counts = pg.evaluate("() => [10,11,12,13].map(z => zamJobs(z).length)")
    check("张数 z10–z13 与算的一致", counts == [1583, 6171, 24252, 96084], str(counts))
    check("选项写明张数/体积/耗时",
          all("张" in o[1] and ("MB" in o[1] or "GB" in o[1]) and ("分钟" in o[1] or "小时" in o[1]) for o in opts),
          opts[-1][1])
    check("默认选 z10", pg.evaluate("() => $('dl_zoom').value") == "10")
    check("地图底图：显示全国、隐藏本地影像",
          pg.evaluate("() => getComputedStyle($('dlzambia_blk')).display !== 'none' && getComputedStyle($('dl_local_blk')).display === 'none'"))

    pg.select_option("#dl_zoom", "13")
    pg.wait_for_timeout(900)
    btn = pg.eval_on_selector("#dlzambia", "e => ({t: e.textContent, off: e.disabled})")
    hint = pg.inner_text("#dlzambia_hint")
    check("切 z13 按钮变 96084 张 / 1.4GB", "96084" in btn["t"] and "1.4GB" in btn["t"], btn["t"])
    check("提示跟着切到 z6–z13", "z6–z13" in hint and "96084" in hint, hint[:60])
    check("切级后可点", btn["off"] is False)

    # 模拟全国 z6–z13 已下完：打标 + 抽查的 5 张都在，按钮应该置灰
    pg.evaluate("""async () => {
      await store.set('zambia_donemap', 13);
      const js = bboxJobs(ZAM_BB[0], ZAM_BB[1], ZAM_BB[2], ZAM_BB[3], 13, 13);
      for (const i of [0, Math.floor(js.length*.25), Math.floor(js.length*.5), Math.floor(js.length*.75), js.length-1])
        await T.put(js[i], new Blob([new Uint8Array([1])], {type: 'image/png'}));
      await updZambiaBtn();
    }""")
    pg.wait_for_timeout(600)
    btn = pg.eval_on_selector("#dlzambia", "e => ({t: e.textContent, off: e.disabled})")
    check("z6–z13 已下完 → 置灰", btn["off"] is True and "已下载" in btn["t"], btn["t"])
    pg.select_option("#dl_zoom", "10")
    pg.wait_for_timeout(600)
    btn10 = pg.eval_on_selector("#dlzambia", "e => ({t: e.textContent, off: e.disabled})")
    check("z13 已下时再选 z10 不报错", len(btn10["t"]) > 0, btn10["t"])

    # 最新影像：全国那一块收起，本地按钮出现、提示写 z11–z14
    pg.evaluate("async () => { await setBasemap('fresh'); await openDl(); }")
    pg.wait_for_timeout(1500)
    check("最新影像：隐藏全国、显示本地",
          pg.evaluate("() => getComputedStyle($('dlzambia_blk')).display === 'none' && getComputedStyle($('dl_local_blk')).display !== 'none'"))
    lhint = pg.inner_text("#dl_local_hint")
    check("本地影像提示写 z11–z14", "z11–z14" in lhint, lhint[:60])
    ctx.close()

    # 真实首装：firstRunSetup 自动开始下载全国 z6–z10，面板此时必须是填好的
    ctx2, pg2 = open_ctx(b, fresh=False)
    pg2.evaluate("""() => {
      window.__dlCall = null;
      window.runDl = (jobs, label, meta) => { window.__dlCall = {n: jobs.length, label, meta}; };
      window.confirm = () => true;
      document.getElementById('loginmodal').classList.add('hidden');
    }""")
    pg2.evaluate("() => firstRunSetup()")
    pg2.wait_for_timeout(2500)
    call = pg2.evaluate("() => window.__dlCall")
    check("首装自动下全国 z6–z10", bool(call) and call["n"] == 1583 and "z6–z10" in call["label"], str(call and call["label"]))
    opts2 = pg2.evaluate("() => [...$('dl_zoom').options].length")
    extra2 = pg2.evaluate("() => [...$('dl_extra').options].length")
    check("首装面板下拉框已填好（不再是空的）", opts2 == 4 and extra2 == 3, "zoom=%d extra=%d" % (opts2, extra2))
    check("首装面板打开", pg2.is_visible("#dlmodal"))
    check("首装面板有下载进度文字", "赞比亚" in pg2.inner_text("#dlzambia_hint"))
    ctx2.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
