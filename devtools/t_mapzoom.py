# -*- coding: utf-8 -*-
"""地图交互响应：重绘不等 IndexedDB，缩放按钮 / 滚轮 / 拖动 / 双指都立刻生效。"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def make_ctx(b, seed=True):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, device_scale_factor=2)
    ctx.route("**/tile.openstreetmap.org/**", lambda r: r.abort())
    ctx.route("**/server.arcgisonline.com/**", lambda r: r.abort())
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    pg.evaluate("async () => { await store.set('user','测试'); await store.set('recorder','测试');"
                " await store.set('first_setup_ok',1); document.getElementById('loginmodal').classList.add('hidden'); }")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(2500)
    pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(1500)
    if seed:
        pg.evaluate("async () => { for (const k of zamJobs()) await T.put(k, new Blob([new Uint8Array([1])], {type:'image/png'})); }")
        pg.wait_for_timeout(1200)
    return ctx, pg


with sync_playwright() as p:
    b = p.chromium.launch()

    # 1. 真实交互：1583 张瓦片在库里，缩放/拖动/双指都要马上改视野
    ctx, pg = make_ctx(b)
    ms = pg.evaluate("""async () => {
      const out = {};
      for (const z of [12, 10, 13]) {
        map.z = z; map.pinned = true;
        const t = performance.now();
        await map.draw();
        out['z' + z] = Math.round(performance.now() - t);
      }
      return out;
    }""")
    check("重绘耗时 < 150ms", all(v < 150 for v in ms.values()), str(ms))

    pg.evaluate("() => { map.pinned = true; map.z = 12; }")
    pg.click("#mzin")
    pg.wait_for_timeout(150)
    pg.click("#mzin")
    pg.wait_for_timeout(250)
    check("连点 + 两次 → z14", pg.evaluate("() => map.z") == 14, str(pg.evaluate("() => map.z")))
    check("坐标条跟着到 z14", pg.inner_text("#mapinfo").startswith("z14"), pg.inner_text("#mapinfo"))
    pg.click("#mzout")
    pg.wait_for_timeout(250)
    check("点 - 一次 → z13", pg.evaluate("() => map.z") == 13, str(pg.evaluate("() => map.z")))

    # 滚轮：每格 ±0.5 级
    pg.mouse.move(195, 400)
    pg.mouse.wheel(0, -120)
    pg.wait_for_timeout(250)
    check("滚轮放大生效", pg.evaluate("() => map.z") > 13.2, str(pg.evaluate("() => map.z")))

    # 鼠标/单指拖动：视野中心跟着走
    before = pg.evaluate("() => [map.cx, map.cy, map.z]")
    pg.mouse.move(250, 400)
    pg.mouse.down()
    for i in range(6):
        pg.mouse.move(250 - (i + 1) * 20, 400)
        pg.wait_for_timeout(30)
    pg.mouse.up()
    pg.wait_for_timeout(250)
    after = pg.evaluate("() => [map.cx, map.cy, map.z]")
    dx = after[0] - before[0]
    exp = 120 / (256 * 2 ** (before[2] - 12))
    check("拖动 120px → 中心东移", abs(dx - exp) < exp * 0.25, "dx=%.4f exp=%.4f" % (dx, exp))

    # 双指缩放：以两指中点为锚点，间距拉大 → 放大
    pg.evaluate("() => { map.pinned = true; map.z = 12; map.draw(); }")
    pg.wait_for_timeout(200)
    z0 = pg.evaluate("() => map.z")
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [
        {"x": 145, "y": 400, "id": 1}, {"x": 245, "y": 400, "id": 2}]})
    for i in range(1, 6):
        d = 50 + i * 20
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [
            {"x": 195 - d, "y": 400, "id": 1}, {"x": 195 + d, "y": 400, "id": 2}]})
        pg.wait_for_timeout(40)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    pg.wait_for_timeout(300)
    z1 = pg.evaluate("() => map.z")
    check("双指拉开 → 放大", z1 > z0 + 0.5, "z %.2f -> %.2f" % (z0, z1))
    cx0 = pg.evaluate("() => map.cx")
    pg.mouse.move(200, 400)
    pg.mouse.down()
    pg.mouse.move(120, 400)
    pg.wait_for_timeout(60)
    pg.mouse.up()
    pg.wait_for_timeout(200)
    check("双指后单指拖动仍生效", abs(pg.evaluate("() => map.cx") - cx0) > 1e-4)
    ctx.close()

    # 2. 重绘不等 IndexedDB：把取瓦片/扫表全挂住，重绘也必须马上完成
    ctx2, pg2 = make_ctx(b, seed=False)
    res = pg2.evaluate("""async () => {
      const hang = () => new Promise(() => {});
      const oldGet = T.get, oldStat = T.stat, oldScan = window.scanStat;
      T.get = hang; T.stat = hang; window.scanStat = hang;
      const t = performance.now();
      await Promise.race([map.draw(), new Promise(r => setTimeout(() => r('timeout'), 1500))]);
      const dt = Math.round(performance.now() - t);
      const info = $('mapinfo').textContent;
      T.get = oldGet; T.stat = oldStat; window.scanStat = oldScan;
      return {dt, info};
    }""")
    check("取瓦片挂住时重绘不卡（<500ms）", res["dt"] < 500, str(res["dt"]) + "ms")
    check("视野文字正常更新", res["info"].startswith("z"), res["info"])
    miss = pg2.evaluate("() => window.__missingIds || []")
    check("没有缺元素绑定", not miss, str(miss))
    ctx2.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
