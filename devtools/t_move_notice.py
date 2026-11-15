"""旧地址提示条回归：只在 ops./sampling/ 出现，可关掉且不再打扰。"""
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
SEL = "div[style*='z-index: 9999']"  # Chrome 会把内联样式规范成「z-index: 9999」
TARGETS = (
    ("https://ops.ecoboxmine.com/sampling/sampling_helper.html", True),
    ("https://sampling.ecoboxmine.com/", False),
)

bad = 0
with sync_playwright() as p:
    b = p.chromium.launch()
    for url, want in TARGETS:
        ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                            is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url, wait_until="load", timeout=60000)
        pg.wait_for_timeout(2500)
        box = pg.query_selector(SEL)
        got = box is not None
        ok = got == want and not errs
        bad += 0 if ok else 1
        print("%-56s notice=%-5s want=%-5s %s" % (url, got, want, "OK" if ok else "FAIL"))
        if got:
            box.query_selector_all("button")[-1].click()
            pg.wait_for_timeout(800)
            gone = pg.query_selector(SEL) is None
            pg.reload(wait_until="load")
            pg.wait_for_timeout(2000)
            quiet = pg.query_selector(SEL) is None
            if not (gone and quiet):
                bad += 1
            print("   dismiss -> gone=%s stays_dismissed=%s" % (gone, quiet))
        ctx.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
