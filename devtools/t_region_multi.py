"""区域多选：勾几个就叠几个，取消就隐；换页/刷新都记得，旧单选自动迁移。

用法：py -3.12 devtools/t_region_multi.py [URL]
默认打线上；本地先 `py -3.12 -m http.server 8765` 再传 http://localhost:8765/
"""
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = sys.argv[1] if len(sys.argv) > 1 else "https://sampling.ecoboxmine.com/"
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0

STATE = """() => ({
  sel: REG.sel.slice().sort(),
  litho: GEO.litho.length, occs: GEO.occs.length, faults: GEO.faults.length,
  img: GEOIMG.length,
  btns: [...document.querySelectorAll('#geo_page button[data-pack]')]
          .map(b => [b.dataset.pack, b.textContent.trim()]),
  chips: [...document.querySelectorAll('#regbar button.on')].map(b => b.dataset.id).sort(),
})"""


def check(name, ok, extra=""):
    global bad
    print("  %-28s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def state(pg):
    return pg.evaluate(STATE)


def detach(pg):
    """无网时登录弹窗会盖住页面（本地跑测试时出现），点掉它。"""
    pg.evaluate("() => { const m = $('loginmodal'); if (m) m.classList.add('hidden') }")


def wait_settled(pg, want, ms=60000):
    """选区一致且两次数值相同：合并是异步的，包体要下载。"""
    want = sorted(want)
    prev = None
    for _ in range(ms // 400):
        st = state(pg)
        if st["sel"] == want and prev and [st[k] for k in ("litho", "occs", "img")] == \
                [prev[k] for k in ("litho", "occs", "img")]:
            pg.wait_for_timeout(400)  # 让 renderRegChips / renderGeoPage 收尾
            return state(pg)
        prev = st
        pg.wait_for_timeout(400)
    return state(pg)


def boot(pg, wait=5000):
    pg.reload(wait_until="load")
    pg.wait_for_timeout(wait)
    detach(pg)


def real_name(pg, ms=20000):
    """线上要求名字在服务端名单里，否则会强制重选。"""
    for _ in range(ms // 300):
        n = pg.evaluate("() => (PEOPLE && PEOPLE.length) ? PEOPLE[0].name : ''")
        if n:
            return n
        pg.wait_for_timeout(300)
    return "测试员"


def seeded(pg, name, region=None, page=None):
    pg.evaluate(
        "async (a) => {"
        "  await store.set('recorder',a.n);"
        "  await store.set('user',a.n);"
        "  await store.set('user_login',a.n);"
        "  await store.set('region', a.r);"
        "  if (a.p) await store.set('cur_page', a.p);"
        "}", {"n": name, "r": region, "p": page})


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    name = real_name(pg)
    seeded(pg, name)
    boot(pg)

    check("登录弹窗已消失", not pg.is_visible("#loginmodal"))
    chips = pg.eval_on_selector_all("#regbar button", "els => els.map(e => e.dataset.id)")
    check("区域芯片已渲染", len(chips) >= 2, " / ".join(chips))
    check("初始未选任何区域", state(pg)["sel"] == [])

    # 1. 地质页选第一个区域 → 只叠它
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.click('#geo_page button[data-pack="serenje"]')
    one = wait_settled(pg, ["serenje"])
    check("选 serenje 后进入选区", one["sel"] == ["serenje"])
    check("serenje 叠上岩性/断层", one["litho"] > 0 and one["faults"] > 0,
          "litho=%d faults=%d" % (one["litho"], one["faults"]))
    check("serenje 本区无图幅", one["img"] == 0, "img=%d" % one["img"])
    check("按钮显示已选", ["serenje", "✓ 已选"] in one["btns"], str(one["btns"]))

    # 2. 再选第二个区域 → 两个一起叠（数据相加）
    pg.click('#geo_page button[data-pack="chitambo"]')
    both = wait_settled(pg, ["chitambo", "serenje"])
    check("两个区域同时选中", both["sel"] == ["chitambo", "serenje"])
    check("岩性数量为两区之和", both["litho"] > one["litho"],
          "%d -> %d" % (one["litho"], both["litho"]))
    check("图幅随 chitambo 叠加", both["img"] == 1, "img=%d" % both["img"])
    check("矿点数量为两区之和", both["occs"] > one["occs"],
          "%d -> %d" % (one["occs"], both["occs"]))
    check("两个按钮都显示已选",
          all(t.startswith("✓") for _, t in both["btns"]), str(both["btns"]))

    # 3. 取消一个 → 只留另一个，数据回落
    pg.click('#geo_page button[data-pack="chitambo"]')
    after = wait_settled(pg, ["serenje"])
    check("取消 chitambo 后只剩 serenje", after["sel"] == ["serenje"])
    check("取消后数据回落", after["litho"] == one["litho"] and after["img"] == 0,
          "litho=%d img=%d" % (after["litho"], after["img"]))

    # 4. 顶部芯片同一套状态：加选 chitambo
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(800)
    pg.click('#regbar button[data-id="chitambo"]')
    mapst = wait_settled(pg, ["chitambo", "serenje"])
    check("芯片也能加选", mapst["sel"] == ["chitambo", "serenje"])
    check("芯片高亮跟随多选", mapst["chips"] == ["chitambo", "serenje"], str(mapst["chips"]))
    check("芯片加选后数据合并", mapst["litho"] == both["litho"],
          "%d / %d" % (mapst["litho"], both["litho"]))

    # 5. 芯片点第二下 → 只取消它自己
    pg.click('#regbar button[data-id="chitambo"]')
    only = wait_settled(pg, ["serenje"])
    check("再点芯片只取消自己", only["sel"] == ["serenje"] and only["chips"] == ["serenje"])

    # 6. 数据类型开关：关掉岩性只隐这一类，刷新后仍记得
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1200)
    pg.eval_on_selector('input[data-lay="grp:litho"]', "e => { if (e.checked) e.click() }")
    pg.wait_for_timeout(900)
    lit = pg.evaluate("() => [layerOn('grp:litho'), layerOn('grp:faults'), GEO.litho.length]")
    check("关掉岩性后该类不画", lit[0] is False, "litho_on=%s" % lit[0])
    check("其它类型不受影响", lit[1] is True)
    check("关掉只影响显示、数据仍在", lit[2] == only["litho"], "litho=%d" % lit[2])
    boot(pg)
    kept_lit = pg.evaluate("() => layerOn('grp:litho')")
    check("图层选择刷新后记住", kept_lit is False, "litho_on=%s" % kept_lit)
    still = wait_settled(pg, ["serenje"])
    check("停在地质页刷新也恢复数据", still["litho"] == only["litho"],
          "on=%s litho=%d" % (pg.evaluate("() => !$('pg-geo').classList.contains('hidden')"),
                              still["litho"]))

    # 7. 上次停在地质页、多个区域：刷新后数据照样合并
    seeded(pg, name, ["chitambo", "serenje"], page="pg-geo")
    boot(pg)
    mult = wait_settled(pg, ["chitambo", "serenje"])
    check("地质页刷新保留多选", mult["sel"] == ["chitambo", "serenje"])
    check("地质页刷新数据仍合并", mult["litho"] == both["litho"],
          "litho=%d / %d" % (mult["litho"], both["litho"]))

    # 8. 旧版本存的是字符串，迁移成数组
    seeded(pg, name, "serenje", page="pg-map")
    boot(pg)
    mig = wait_settled(pg, ["serenje"])
    check("旧单选存储自动迁移", mig["sel"] == ["serenje"] and mig["litho"] == one["litho"])

    b.close()

print("PASS" if bad == 0 else "FAIL")
sys.exit(0 if bad == 0 else 1)
