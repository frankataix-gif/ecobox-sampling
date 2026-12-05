"""截一张地质页「全国道路」卡片的图（填满前 / 填满后各一张）。"""
import os
import sys

from playwright.sync_api import sync_playwright

import _boot

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
os.makedirs(".shots", exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": 390, "height": 780}, user_agent=UA,
                       is_mobile=True, has_touch=True).new_page()
    pg.goto(os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/"), wait_until="load", timeout=90000)
    pg.wait_for_timeout(2500)
    _boot.as_user(pg, suppress_login=True)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    card = pg.locator("#geo_page .card", has_text="全国道路").first
    card.scroll_into_view_if_needed()
    card.screenshot(path=".shots/roads_filling.png")
    print("filling:", card.inner_text().replace("\n", " | ")[:120])

    for _ in range(120):
        if "已存本机" in card.inner_text():
            break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(500)
    card.screenshot(path=".shots/roads_ready.png")
    print("ready:", card.inner_text().replace("\n", " | ")[:120])
    b.close()
