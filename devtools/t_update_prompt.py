"""有新版时手机上到底会不会提示：拦一份更高的 version.txt 来验。"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-28s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/"),
            wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)

    app_ver = pg.evaluate("() => APP_VER")
    check("平时不打扰", not pg.is_visible("#update_tip"), "APP_VER=%s" % app_ver)

    # 假装服务器上出现了新版本，再手动触发一次检查（等同开 App / 切回前台）
    pg.route("**/version.txt*", lambda r: r.fulfill(status=200, content_type="text/plain",
                                                   body="29991231-9999\n"))
    pg.evaluate("() => checkUpdate(true)")
    pg.wait_for_timeout(1200)
    check("有新版本会弹条", pg.is_visible("#update_tip"))
    bar = pg.inner_text("#update_tip")
    check("条上写着新版本号", "29991231-9999" in bar, bar.replace("\n", " ")[:46])
    btns = pg.eval_on_selector_all("#update_tip button", "els => els.map(e => e.textContent.trim())")
    check("给了立即更新按钮", any("立即更新" in t for t in btns), " / ".join(btns))
    dot = pg.eval_on_selector("#setdot", "e => e.classList.contains('on')")
    check("设置页也有红点", dot is True)

    # 「稍后」只压半小时：当天多点几次也不会一直烦
    pg.click("#update_later")
    pg.wait_for_timeout(400)
    pg.evaluate("() => checkUpdate(true)")
    pg.wait_for_timeout(900)
    check("点稍后不再立刻弹", not pg.is_visible("#update_tip"))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
