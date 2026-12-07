# -*- coding: utf-8 -*-
"""草稿：切页/刷新不丢；只选了类目、什么都没填的空草稿不能挂在数据页上装成「有内容」。

  1. 采集页写几个字 → 切到数据页 → 草稿卡写着那几个字（不是「未填内容」）
  2. 点草稿卡回到采集页，输入还在
  3. 旧版留下的空壳草稿（只有类目）→ 刷新后自动清掉，数据页不再挂卡
  4. 只有区域名（反查地址）算内容，卡上要显示地名
"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def draft_card(pg):
    return pg.evaluate("""() => {
      const c = document.getElementById('draftcard');
      return c ? c.innerText.replace(/\\s+/g, ' ').trim() : '';
    }""")


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(1800)
    as_user(pg, "elizabeth")
    pg.evaluate("async () => { await clearDraft(); await store.set('geo_tab','region') }")

    # ---- 1. 写了字：切页不丢，数据页有摘要 ----
    pg.click('nav button[data-pg="pg-form"]')
    pg.wait_for_timeout(900)
    pg.evaluate("() => setFormTab('cur')")
    pg.wait_for_timeout(500)
    pg.fill("#f_desc", "北坡露头 见孔雀石")
    pg.wait_for_timeout(1200)          # 等 600ms 的防抖落地
    d = pg.evaluate("async () => await store.get('draft')")
    check("描述也进草稿", bool(d) and d.get("desc") == "北坡露头 见孔雀石", str(d)[:80])

    # 备注是折叠的，展开再写一个字，两条都要留住
    pg.evaluate("() => { $('f_remark').closest('details').open = true }")
    pg.wait_for_timeout(300)
    pg.fill("#f_remark", "路边停车不挡道")
    pg.wait_for_timeout(1200)
    d = pg.evaluate("async () => await store.get('draft')")
    check("描述+备注都存", bool(d) and d.get("desc") == "北坡露头 见孔雀石"
          and d.get("remark") == "路边停车不挡道", str(d)[:110])

    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(1400)
    card = draft_card(pg)
    check("数据页挂出草稿卡", "有未保存的草稿" in card, card[:60])
    check("卡上写的是真内容", "孔雀石" in card and "未填内容" not in card, card[:60])
    check("备注也进摘要", "停车" in card, card[:70])

    # ---- 2. 点卡回到采集页，输入还在 ----
    pg.click("#draftcard")
    pg.wait_for_timeout(1200)
    check("点卡回到采集页", pg.is_visible("#f_desc"))
    check("描述还在", pg.input_value("#f_desc") == "北坡露头 见孔雀石")
    check("备注还在", pg.input_value("#f_remark") == "路边停车不挡道")

    # ---- 3. 空壳草稿：刷新后清掉 ----
    pg.evaluate("""async () => {
      await clearDraft();
      await store.set('draft', {kind:'litho', loc:'', mark:'', lat:'', lon:'', alt:'',
                                area:'', remark:'', assays:[], t: Date.now()});
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    check("空壳草稿被清掉", pg.evaluate("async () => await store.get('draft')") is None)
    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(1500)
    check("数据页不再挂空卡", draft_card(pg) == "", draft_card(pg)[:50])

    # ---- 4. 只有区域名也算内容 ----
    pg.evaluate("""async () => {
      await clearDraft();
      await store.set('draft', {kind:'sample', area:'Central / Serenje / Kabundi', remark:'',
                                lat:'', lon:'', loc:'', mark:'', assays:[], t: Date.now()});
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(1500)
    card = draft_card(pg)
    check("只填了区域也留草稿", "Kabundi" in card, card[:70])
    check("恢复进采集页", pg.evaluate("() => document.getElementById('f_area').value").endswith("Kabundi"))

    pg.evaluate("async () => await clearDraft()")
    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
