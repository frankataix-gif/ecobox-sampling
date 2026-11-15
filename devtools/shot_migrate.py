"""给用户看的两张图：空库时的搬家入口、设置里的搬家说明。"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_BASE", "https://ops.ecoboxmine.com/sampling/")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")
os.makedirs(OUT, exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2).new_page()
    pg.goto(BASE + "sampling_helper.html", wait_until="load")
    pg.wait_for_timeout(2000)
    if pg.locator("#loginmodal").is_visible():
        pg.click('#login_users button[data-n="frank"]')
        pg.fill("#login_pwd", "123456")
        pg.click("#login_ok")
        pg.wait_for_timeout(1200)

    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(900)
    pg.screenshot(path=os.path.join(OUT, "migrate_empty.png"), full_page=False)
    print("shots/migrate_empty.png")

    pg.click('nav button[data-pg="pg-set"]')
    pg.wait_for_timeout(800)
    pg.click("text=换过网址 / 换过手机？把旧数据搬过来")
    pg.wait_for_timeout(400)
    pg.locator("text=换过网址 / 换过手机？把旧数据搬过来").scroll_into_view_if_needed()
    pg.screenshot(path=os.path.join(OUT, "migrate_settings.png"), full_page=True)
    print("shots/migrate_settings.png")
    b.close()
