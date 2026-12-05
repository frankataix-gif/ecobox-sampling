# -*- coding: utf-8 -*-
"""设置页：四块各归其位、恢复入口只有一个、登录有入口、云端状态说实话。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
WANT = ["我", "出发前", "数据", "关于"]
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, device_scale_factor=2)
    pg = ctx.new_page()
    pg.goto(os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/"),
            wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    as_user(pg)
    pg.click('nav button[data-pg="pg-set"]')
    pg.wait_for_timeout(1200)

    titles = pg.eval_on_selector_all(
        "#pg-set .card h3",
        r"els => els.map(e => e.textContent.replace(/^[^\u4e00-\u9fa5]+/, '').trim())")
    check("卡片归为四块", titles == WANT, " / ".join(titles))

    # 「从备份恢复」只该有一个入口（旧的 btn_migrate 已并进 btn_import）
    dup = pg.eval_on_selector_all('#pg-set button[id="btn_migrate"]', "e => e.length")
    imp = pg.eval_on_selector_all('#pg-set button[id="btn_import"]', "e => e.length")
    check("恢复入口不重复", dup == 0 and imp == 1, "migrate=%d import=%d" % (dup, imp))

    # 出发前清单还在，状态文字要短，一键准备不变
    items = pg.eval_on_selector_all("#prep_list .prepitem", "e => e.length")
    check("出发前清单完好", items == 3, "%d 项" % items)
    lens = pg.eval_on_selector_all("#prep_list .prepitem .pt span",
                                   "els => els.map(e => e.textContent.trim().length)")
    check("清单状态够短", max(lens) <= 18, "最长 %d 字" % max(lens))
    check("一键准备仍在", pg.is_visible("#btn_prep_all"))

    # 记录人有入口，点开真的弹登录框
    check("记录人显示本机是谁", pg.inner_text("#set_user").strip() != "", pg.inner_text("#set_user"))
    pg.click("#btn_login")
    pg.wait_for_timeout(800)
    check("切换能打开登录框", pg.is_visible("#loginmodal"))
    chips = pg.eval_on_selector_all("#login_users button", "e => e.length")
    hint = pg.inner_text("#login_users").strip()
    check("登录框在读人员名单", chips > 0 or "名单" in hint, "chips=%d / %s" % (chips, hint[:20]))
    pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")

    # 云端状态说实话：不连网时也要有一句人话
    cloud = pg.inner_text("#cloud_state").strip()
    check("云端状态有话说", bool(cloud), cloud[:24])

    check("起始页开关在", pg.is_visible("#set_startmap"))

    # 资料入口不该再塞进设置页
    txt = pg.inner_text("#pg-set")
    check("资料入口不在设置页", "licences.html" not in txt and "sampling_history.html" not in txt)

    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
