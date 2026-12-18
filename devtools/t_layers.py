"""地质图入口 + 离线下载提示：勾选生效、记住选择、已下载区域可见。"""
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

    # 1. 地质图页存在且能打开
    pg.evaluate("""async () => {
      await store.set('user', 'elizabeth'); await store.set('user_login', 'elizabeth');
      await store.set('recorder', 'elizabeth'); await store.set('first_setup_ok', 1);
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
# 1.    pg.wait_for_timeout(2000)  # index.html 的 meta refresh 会再导航一次
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1200)
    check("地质图页可见", pg.is_visible("#pg-geo"))
    cards = pg.eval_on_selector_all("#geo_page .card h3", "els => els.map(e => e.textContent)")
    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1200)
    cards += pg.eval_on_selector_all("#geo_page .card h3", "els => els.map(e => e.textContent)")
    pg.evaluate("() => geoTab('region')")
    pg.wait_for_timeout(1200)
    need = ["区域地质", "离线底图"]
    has_regions = pg.eval_on_selector_all("#geo_page [data-regcard]", "els => els.length") >= 1
    check("三块内容齐全", has_regions and all(any(n in c for c in cards) for n in need),
          " / ".join(cards))
    boxes = pg.eval_on_selector_all("#geo_page input[data-lay]",
                                    "els => els.map(e => e.dataset.lay)")
    # 区域档固定这三层（图片行按资料包另有 img: 开关）；靶区/潜力分区已下线，不再出现
    check("勾选项已渲染", {"grp:litho", "grp:faults", "grp:occs"} <= set(boxes), str(boxes))
    check("区域档没有靶区/潜力分区", not {"grp:zone", "grp:abc"} & set(boxes), str(boxes))

    # 2. 关掉「岩性分区」→ 状态写入本机
    pg.eval_on_selector('input[data-lay="grp:litho"]', "e => { if (e.checked) e.click() }")
    pg.wait_for_timeout(600)
    off = pg.evaluate("async () => { const v = await store.get('layer_sel'); "
                      "return v && v.grp && v.grp.litho }")
    check("取消勾选写入 layer_sel", off == 0, "litho=%r" % (off,))
    check("地图同步关闭该层", pg.evaluate("() => layerOn('grp:litho')") is False)

    # 3. 刷新后仍然记住
    pg.reload(wait_until="load")
    pg.wait_for_timeout(4000)
    check("重开仍是关闭状态", pg.evaluate("() => layerOn('grp:litho')") is False)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(800)
    checked = pg.eval_on_selector('input[data-lay="grp:litho"]', "e => e.checked")
    check("页面勾选框同步", checked is False)

    # 4. 恢复（不影响后续使用）
    pg.eval_on_selector('input[data-lay="grp:litho"]', "e => { if (!e.checked) e.click() }")
    pg.wait_for_timeout(500)

    # 5. 从地质图页点「管理」→ 自动进地图并弹出面板，说清"还要下多少"（底图在「全国数据」档）
    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1300)
    pg.click('#geo_page button[data-dlbase]')
    pg.wait_for_timeout(3500)
    check("管理入口能打开下载面板", pg.is_visible("#dlmodal"))
    line = pg.inner_text("#dlv")
    go = pg.eval_on_selector("#dlgo", "e => ({t: e.textContent, off: e.disabled})")
    check("面板给出全部图幅张数", "全部图幅" in line and "张" in line, line[:52])
    check("按钮状态与覆盖一致",
          (go["off"] and "已下载" in go["t"]) or (not go["off"] and "下载全部图幅" in go["t"]),
          go["t"])

    # 6. 已下载区域列表：写入一条记录后可见、可跳回
    pg.evaluate("""async () => {
      await store.set('dl_log', [{label: '矿区底图', n: 428, at: Date.now(),
                                 zLo: 6, zHi: 13, bb: [29.9, -13.5, 30.9, -12.3]}]);
      await renderDlLog();
    }""")
    pg.wait_for_timeout(600)
    log = pg.inner_text("#dl_log")
    check("已下载区域有记录", "矿区底图" in log and "428" in log, log.replace("\n", " | ")[:60])
    pg.click('#dl_log button[data-goto="0"]')
    pg.wait_for_timeout(900)
    shown = pg.eval_on_selector("#dlmodal", "e => !e.classList.contains('hidden')")
    check("点查看会跳到该区域", shown is False)
    # 下载记录只留在面板里，不再往地图上画绿框（框会假装「这片能离线看」）
    check("地图不画下载范围框", pg.evaluate("() => map.dlBoxes === undefined"))
    # 7. 把全部图幅的瓦片都塞进缓存 → 面板应明确说"已下载完整"且按钮不可点
    pg.evaluate("""async () => {
      const js = await sheetJobs();
      for (const k of js) await T.put(k, new Blob([new Uint8Array([1])], {type: 'image/png'}));
      await refreshSheetsView();
    }""")
    pg.wait_for_timeout(800)
    done_line = pg.inner_text("#dlv")
    done_btn = pg.eval_on_selector("#dlgo", "e => ({t: e.textContent, off: e.disabled})")
    check("下完后提示已完整", "全部图幅已下载完整" in done_line, done_line[:44])
    check("下完后按钮锁住", done_btn["off"] and "已下载" in done_btn["t"], done_btn["t"])
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
