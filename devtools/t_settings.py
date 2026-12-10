# -*- coding: utf-8 -*-
"""设置页：各块归位、恢复入口只有一个、登录能进也能退、导出按钮都在。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
WANT = ["我", "出发前", "数据", "分享给同事", "关于"]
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
    check("卡片五块各归其位", titles == WANT, " / ".join(titles))

    # 「从备份恢复」只该有一个入口（旧的 btn_migrate 已并入 btn_import）
    dup = pg.eval_on_selector_all('#pg-set button[id="btn_migrate"]', "e => e.length")
    imp = pg.eval_on_selector_all('#pg-set button[id="btn_import"]', "e => e.length")
    check("恢复入口不重复", dup == 0 and imp == 1, "migrate=%d import=%d" % (dup, imp))

    # 导出三件套：按钮在，点了不报错（无记录时只弹提示）
    pg.evaluate("() => document.querySelectorAll('#pg-set details').forEach(d => d.open = true)")
    pg.wait_for_timeout(300)
    for bid in ("btn_gpx", "btn_kml", "btn_csv"):
        check("导出按钮 %s 在" % bid, pg.is_visible("#" + bid))
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.click("#btn_csv")
    pg.wait_for_timeout(600)
    check("空数据点导出不报错", not errs, errs[0][:60] if errs else "")

    # 有数据时三件套都要真的吐出文件（这是野外唯一能把数据带出来的兜底）
    pg.evaluate("""async () => {
      await S.put({sample_id:'EXP-1', kind:'sample', sample_type:'岩屑',
        sample_time:'2026-12-05T09:10:00', latitude:-13.02, longitude:30.42, altitude:1200,
        utm:'', assays:[{element:'Ta2O5', value:'0.012', unit:'%'}], description:'导出测试',
        remark:'', recorder:'测试', photos:[], status:'pending', created_at:'2026-12-05T09:10:00'});
      await refreshSampleCache();
    }""")
    for bid, suffix in (("btn_csv", ".csv"), ("btn_gpx", ".gpx"), ("btn_kml", ".kml")):
        try:
            with pg.expect_download(timeout=20000) as dl:
                pg.click("#" + bid)
            d = dl.value
            body = open(d.path(), "rb").read().decode("utf-8", "replace")
            check("%s 导出真文件" % bid,
                  d.suggested_filename.endswith(suffix) and "EXP-1" in body,
                  "%s %dB" % (d.suggested_filename, len(body)))
        except Exception as e:
            check("%s 导出真文件" % bid, False, str(e)[:50])

    # 出发前清单还在，状态文字要短，一键准备不能少
    items = pg.eval_on_selector_all("#prep_list .prepitem", "e => e.length")
    check("出发前清单完整", items == 3, "%d 条" % items)
    lens = pg.eval_on_selector_all("#prep_list .prepitem .pt span",
                                   "els => els.map(e => e.textContent.trim().length)")
    check("清单状态够短", max(lens) <= 18, "最长 %d 字" % max(lens))
    check("一键准备仍在", pg.is_visible("#btn_prep_all"))

    # 记录人有入口，点开真的弹登录框，而且能退出
    check("记录人显示本机是谁", pg.inner_text("#set_user").strip() != "", pg.inner_text("#set_user"))
    pg.click("#btn_login")
    pg.wait_for_timeout(800)
    check("切换能打开登录框", pg.is_visible("#loginmodal"))
    chips = pg.eval_on_selector_all("#login_users button", "e => e.length")
    hint = pg.inner_text("#login_users").strip()
    check("登录框在读人员名单", chips > 0 or "名单" in hint, "chips=%d / %s" % (chips, hint[:20]))
    check("登录框给了取消出口", pg.is_visible("#login_cancel"))
    pg.click("#login_cancel")
    pg.wait_for_timeout(400)
    check("点取消能关掉登录框", not pg.is_visible("#loginmodal"))
    pg.click("#btn_login")
    pg.wait_for_timeout(600)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    check("按 Esc 也能关掉登录框", not pg.is_visible("#loginmodal"))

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
