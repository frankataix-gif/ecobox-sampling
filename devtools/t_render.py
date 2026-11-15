"""用手机视口打开线上页面，抓渲染结果 / 控制台错误 / 截图。"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_BASE", "https://ops.ecoboxmine.com/sampling/")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")
os.makedirs(OUT, exist_ok=True)

UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        user_agent=UA, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs, logs = [], []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: logs.append(m.type + ": " + m.text))
    pg.on("requestfailed", lambda r: logs.append("FAILED " + r.url))

    r = pg.goto(BASE + "sampling_helper.html", wait_until="load", timeout=60000)
    print("status", r.status if r else None)
    pg.wait_for_timeout(3500)
    print("title", pg.title())
    print("body text len", len(pg.inner_text("body")))
    print("body text head", pg.inner_text("body")[:160].replace("\n", " | "))
    print("visible sections", pg.evaluate(
        "Array.from(document.querySelectorAll('section')).map(s=>s.id+':'+(s.offsetParent!==null)).join(', ')"))
    print("login modal visible", pg.locator("#loginmodal").is_visible())
    print("bg", pg.evaluate("getComputedStyle(document.body).backgroundColor"))
    print("errors", errs[:5])
    print("logs", logs[-6:])
    pg.screenshot(path=os.path.join(OUT, "live_phone.png"))
    print("shot shots/live_phone.png")
    b.close()
