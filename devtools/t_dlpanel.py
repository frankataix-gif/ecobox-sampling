# -*- coding: utf-8 -*-
"""下载离线地图面板：统一逻辑 —— 全国底图固定 z6–z10（首装自动下）；
详细地图 z6–z13 只下全部图幅覆盖的区域。没有矿区范围、没有级别/概览下拉。"""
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
    print("  %-36s %s %s" % (name, "OK" if ok else "FAIL", extra))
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
    pg.wait_for_timeout(1800)
    check("面板打开", pg.is_visible("#dlmodal"))
    check("没有矿区范围按钮", pg.query_selector("#dlmine") is None)
    check("没有级别下拉", pg.query_selector("#dl_zoom") is None)
    check("没有概览下拉", pg.query_selector("#dl_extra") is None)
    check("没有当前视野按钮", pg.query_selector("#dlgo") is not None and
          "全部图幅" in pg.inner_text("#dlgo"), pg.inner_text("#dlgo")[:40])

    # 全国底图：固定 z6–z10，1583 张
    zbtn = pg.eval_on_selector("#dlzambia", "e => ({t: e.textContent, off: e.disabled})")
    zhint = pg.inner_text("#dlzambia_hint")
    n_zam = pg.evaluate("() => zamJobs().length")
    check("全国底图张数 1583", n_zam == 1583, str(n_zam))
    check("全国底图写 z6–z10", "z6–z10" in zhint and "1583" in zhint, zhint[:60])
    check("全国底图按钮可点且带张数", (not zbtn["off"]) and "1583" in zbtn["t"], zbtn["t"])

    # 详细地图：只覆盖全部图幅，z6–z13
    shint = pg.inner_text("#dlsheets_hint")
    sl = pg.inner_text("#dlv")
    sbtn = pg.eval_on_selector("#dlgo", "e => ({t: e.textContent, off: e.disabled})")
    n_sheet = pg.evaluate("() => sheetJobs().then(j => j.length)")
    zs = pg.evaluate("() => sheetJobs().then(j => [...new Set(j.map(k => +k.split('/')[0]))])")
    check("详细地图张数 656", n_sheet == 656, str(n_sheet))
    check("详细地图级别 z6–z13", zs == list(range(6, 14)), str(zs))
    check("提示列出全部图幅", "Serenje 1330NW" in shint and "Chitambo 1230SE" in shint and "z6–z13" in shint, shint[:70])
    check("面板给出张数与还差多少", "656" in sl and "还要下 656 张" in sl, sl[:70])
    check("按钮显示还差张数", (not sbtn["off"]) and "656" in sbtn["t"], sbtn["t"])

    # 图幅之外一张不下：每个任务都贴着某个图幅 bbox（瓦片跨边，允许半张瓦片）
    outside = pg.evaluate("""async () => {
      const packs = await sheetList();
      const js = await sheetJobs();
      let bad = 0;
      for (const k of js) {
        const [z, x, y] = k.split('/').map(Number);
        const lon = (x + 0.5) / (1 << z) * 360 - 180;
        const lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * (y + 0.5) / (1 << z)))) * 180 / Math.PI;
        const half = 180 / (1 << z) + 0.01;
        const ok = packs.some(p => lon >= p.b[0] - half && lon <= p.b[2] + half &&
                                   lat >= p.b[1] - half && lat <= p.b[3] + half);
        if (!ok) bad++;
      }
      return bad;
    }""")
    check("图幅外没有瓦片", outside == 0, "n=%d" % outside)
    env_only = pg.evaluate("""async () => {
      const js = new Set(await sheetJobs());
      const packs = await sheetList();
      let n = 0;
      // 外包框里但不在任何图幅的瓦片：一份都不该在
      const bb = [Math.min(...packs.map(p => p.b[0])), Math.min(...packs.map(p => p.b[1])),
                  Math.max(...packs.map(p => p.b[2])), Math.max(...packs.map(p => p.b[3]))];
      for (const k of bboxJobs(bb[0], bb[1], bb[2], bb[3], 6, 13)) if (!js.has(k)) n++;
      return n;
    }""")
    check("外包框多出的区域没下", env_only > 0, "env-only=%d" % env_only)

    # 全国底图下完后置灰
    pg.evaluate("""async () => {
      await store.set('zambia_donemap', true);
      const js = bboxJobs(ZAM_BB[0], ZAM_BB[1], ZAM_BB[2], ZAM_BB[3], ZAM_MIN, ZAM_MAX);
      for (const i of [0, Math.floor(js.length*.25), Math.floor(js.length*.5), Math.floor(js.length*.75), js.length-1])
        await T.put(js[i], new Blob([new Uint8Array([1])], {type: 'image/png'}));
      await updZambiaBtn();
    }""")
    pg.wait_for_timeout(600)
    zbtn = pg.eval_on_selector("#dlzambia", "e => ({t: e.textContent, off: e.disabled})")
    check("全国底图已下完 → 置灰", zbtn["off"] is True and "已下载" in zbtn["t"], zbtn["t"])

    # 图幅下完后提示完整并置灰
    pg.evaluate("""async () => {
      for (const k of await sheetJobs()) await T.put(k, new Blob([new Uint8Array([1])], {type: 'image/png'}));
      await refreshSheetsView();
    }""")
    pg.wait_for_timeout(900)
    sl2 = pg.inner_text("#dlv")
    sbtn2 = pg.eval_on_selector("#dlgo", "e => ({t: e.textContent, off: e.disabled})")
    check("全部图幅下完 → 提示完整", "全部图幅已下载完整" in sl2, sl2[:60])
    check("全部图幅下完 → 按钮锁住", sbtn2["off"] is True and "已下载" in sbtn2["t"], sbtn2["t"])

    # 最新影像：全国 + 图幅两块收起，只留本地影像
    pg.evaluate("async () => { await setBasemap('fresh'); await openDl(); }")
    pg.wait_for_timeout(1500)
    disp = pg.evaluate("""() => ({
      z: getComputedStyle($('dlzambia_blk')).display,
      s: getComputedStyle($('dlsheets_blk')).display,
      l: getComputedStyle($('dl_local_blk')).display })""")
    check("最新影像：收起全国和图幅", disp["z"] == "none" and disp["s"] == "none" and disp["l"] != "none", str(disp))
    lhint = pg.inner_text("#dl_local_hint")
    check("本地影像提示写 z11–z14", "z11–z14" in lhint, lhint[:60])
    ctx.close()

    # 真实首装：firstRunSetup 自动下载全国 z6–z10，面板打开时已填好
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
    check("首装自动下全国 z6–z10", bool(call) and call["n"] == 1583 and call["label"] == "赞比亚底图 z6–z10",
          str(call and call["label"]))
    check("首装面板打开", pg2.is_visible("#dlmodal"))
    check("首装面板说明非空（无空下拉）",
          "全部图幅" in pg2.inner_text("#dlv") and "656" in pg2.inner_text("#dlv"),
          pg2.inner_text("#dlv")[:60])
    check("首装面板没有下拉框", pg2.query_selector("#dlmodal select") is None)
    miss = pg2.evaluate("() => window.__missingIds || []")
    check("没有缺元素绑定", not miss, str(miss))
    ctx2.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
