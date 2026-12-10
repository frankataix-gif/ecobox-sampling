# -*- coding: utf-8 -*-
"""地质页分栏：区域资料 / 全国数据 / 项目数据，以及自建项目的建、存、定位、删。

  1. 三档都在，默认停在区域资料，切走再回来还记得（geo_tab）
  2. 图层开关按档归位：道路和底图在全国数据，厂区那三层在项目数据，其余在区域资料
  3. 自建项目：起名 + 勾图层 → 存本机（带范围）→ 刷新还在 → 定位进地图并打开图层 → 能删
"""
import os
import sys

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


def ok_bb(v):
    return isinstance(v, list) and len(v) == 4 and all(isinstance(x, (int, float)) for x in v) \
        and v[0] < v[2] and v[1] < v[3]


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(2000)
    pg.evaluate("""async () => {
      await store.set('user','elizabeth'); await store.set('user_login','elizabeth');
      await store.set('recorder','elizabeth'); await store.set('first_setup_ok',1);
      await store.del('geo_projects'); await store.set('geo_tab','region');
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3200)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2200)

    # ---- 1. 三档 ----
    tabs = pg.evaluate("() => [...document.querySelectorAll('#geo_page button[data-gtab]')]"
                       ".map(b => b.textContent.trim())")
    check("三档都在", tabs == ["区域资料", "全国数据", "项目数据"], str(tabs))
    check("默认停在区域资料",
          pg.evaluate("() => document.getElementById('geo_tabs').dataset.gtabon") == "region")

    # ---- 2. 图层按档归位 ----
    def tab_layers(k):
        pg.evaluate("(k) => geoTab(k)", k)
        pg.wait_for_timeout(1200)
        return pg.evaluate("() => [...document.querySelectorAll('#geo_page input[data-lay]')]"
                           ".map(e => e.dataset.lay)")

    reg = tab_layers("region")
    nat = tab_layers("national")
    prj = tab_layers("project")
    check("道路/bold 在全国数据", {"grp:nroad", "grp:roadbold"} <= set(nat), str(nat))
    check("厂区 + 全矿证 + 矿证/取样点/土地类型在项目数据",
          set(prj) == {"grp:design", "grp:contours", "grp:regioncon",
                       "grp:parcels", "grp:lic", "grp:samp"}, str(prj))
    check("区域档不重复列厂区层", not {"grp:design", "grp:contours", "grp:regioncon"} & set(reg),
          str(reg[:6]))
    check("矿证/取样点不在区域档", not {"grp:lic", "grp:samp"} & set(reg), str(reg))
    check("岩性/断层/地质图矿点在区域档", {"grp:litho", "grp:faults", "grp:occs"} <= set(reg))

    allids = set(pg.evaluate("() => allLayers().map(L => L.id)"))
    shown = set(reg) | set(nat) | set(prj)
    # 实测矿脉已下线：包里的 veins 数据不再画，也不再给开关
    check("实测矿脉已下线", "grp:veins" not in shown and "grp:veins" not in allids)
    check("每层都还有开关", allids == shown,
          "缺 %s / 多 %s" % (sorted(allids - shown), sorted(shown - allids)))

    # ---- 2b. 分栏手感：滚下去还粘在页头下，勾开关不重排整页 ----
    pg.evaluate("() => geoTab('region')")
    pg.wait_for_timeout(1200)
    pg.evaluate("() => window.scrollTo(0, 1200)")
    pg.wait_for_timeout(400)
    stick = pg.evaluate("""() => {
      const t = document.getElementById('geo_tabs').getBoundingClientRect().top;
      const h = document.querySelector('header').getBoundingClientRect().bottom;
      return [Math.round(t), Math.round(h), window.scrollY];
    }""")
    check("分栏粘在页头下", abs(stick[0] - stick[1]) <= 2 and stick[2] > 0, str(stick))

    # 离线提示条也在顶部时，分栏得让开它，别压成一条
    pg.evaluate("() => { const b = $('offbar'); b.className = 'offbar'; "
                "$('offbar_txt').textContent = '正在后台缓存离线副本…'; }")
    pg.wait_for_timeout(300)
    pg.evaluate("() => window.scrollTo(0, 900)")
    pg.wait_for_timeout(400)
    gap = pg.evaluate("""() => {
      const bar = document.getElementById('offbar').getBoundingClientRect();
      const tabs = document.getElementById('geo_tabs').getBoundingClientRect();
      return [Math.round(bar.bottom), Math.round(tabs.top)];
    }""")
    check("分栏不压离线提示条", gap[1] >= gap[0] - 1, str(gap))
    pg.evaluate("() => renderOffBar()")
    pg.wait_for_timeout(300)
    pg.evaluate("() => geoTab('project')")   # 矿证卡在「项目数据」档
    pg.wait_for_timeout(1200)
    # 先把开关滚进视野再记位置：Playwright 点之前会自己 scrollIntoView，那不算页面跳
    pg.evaluate("() => document.querySelector('#geo_page input[data-lay=\"grp:lic\"]')"
                ".scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    y0 = pg.evaluate("() => window.scrollY")
    v0 = pg.evaluate("() => layerOn('grp:lic')")
    pg.click('#geo_page input[data-lay="grp:lic"]')
    pg.wait_for_timeout(700)
    check("勾图层不跳滚动位置", pg.evaluate("() => window.scrollY") == y0,
          "%s -> %s" % (y0, pg.evaluate("() => window.scrollY")))
    check("勾了就真的切过去", pg.evaluate("() => layerOn('grp:lic')") is (not v0))
    pg.click('#geo_page input[data-lay="grp:lic"]')
    pg.wait_for_timeout(500)
    check("再点回来", pg.evaluate("() => layerOn('grp:lic')") is v0)
    pg.evaluate("() => window.scrollTo(0, 0)")

    # ---- 2c. 资料包图幅不能当项目图层（那是区域资料，不是某块地的） ----
    check("图幅不进项目候选", pg.evaluate(
        "() => projPickable().every(L => L.kind !== 'img')"))

    # ---- 3. 自建项目 ----
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(1200)
    check("内置项目都有定位", pg.evaluate(
        "() => [...document.querySelectorAll('#geo_page button[data-pjump]')].map(b=>b.dataset.pjump)")
        == ["plant", "region5"])
    heads_board = pg.evaluate("() => [...document.querySelectorAll('#geo_page .card h3')]"
                              ".map(h=>h.textContent.trim())")
    check("两套等高线各成一张卡",
          any("Serenje 厂区" in h and "2 m" in h for h in heads_board)
          and any("全矿证" in h and "5 m" in h for h in heads_board), " / ".join(heads_board))
    check("厂区卡写明站点", any("Serenje 厂区（北区/南区）" in h for h in heads_board),
          " / ".join(heads_board))
    # 土地证地块不再挂在厂区项目里：按土地类型（Mute Farm land）单独一张卡
    land = pg.evaluate("""() => {
      const cards = [...document.querySelectorAll('#geo_page .card')];
      const card = cards.find(c => (c.querySelector('h3')||{}).textContent
                                   && c.querySelector('h3').textContent.includes('Mute Farm land'));
      const plant = cards.find(c => (c.querySelector('h3')||{}).textContent
                                    && c.querySelector('h3').textContent.includes('Serenje 厂区'));
      return {
        head: card ? card.querySelector('h3').textContent.trim() : null,
        hasBox: !!(card && card.querySelector('input[data-lay="grp:parcels"]')),
        sub: card ? card.textContent.slice(0, 80) : "",
        inPlant: !!(plant && plant.querySelector('input[data-lay="grp:parcels"]')),
        plantLays: plant ? [...plant.querySelectorAll('input[data-lay]')].map(e => e.dataset.lay) : []
      };
    }""")
    check("Mute Farm land 单独成卡", bool(land["head"]) and "土地证地块" in (land["head"] or ""),
          str(land["head"]))
    check("地块开关就在这张卡里", land["hasBox"])
    check("厂区项目不再带土地证地块", not land["inPlant"] and land["plantLays"] ==
          ["grp:design", "grp:contours"], str(land["plantLays"]))
    check("地块数按类型统计", pg.evaluate("() => layerCount('parcels')") == 113,
        str(pg.evaluate("() => layerCount('parcels')")))
    check("内置项目不能删", pg.evaluate(
        "() => !document.querySelector('#geo_page button[data-pdel]')"))

    pg.click('#geo_page button[data-pjopen]')
    pg.wait_for_timeout(900)
    check("打开新建表单", pg.is_visible("#pj_name"))
    pg.fill("#pj_name", "新工厂")
    pg.fill("#pj_note", "北区往东 3 km")
    pick = pg.evaluate("() => [...document.querySelectorAll('#geo_page input[data-pjlay]')]"
                       ".map(e => e.dataset.pjlay)")
    check("道路不能归到项目", "grp:nroad" not in pick and "grp:roadbold" not in pick, str(pick[:4]))
    pg.click('#geo_page input[data-pjlay="grp:litho"]')
    pg.wait_for_timeout(400)
    pg.click('#geo_page button[data-pjadd]')
    pg.wait_for_timeout(1500)

    saved = pg.evaluate("async () => await store.get('geo_projects')") or []
    check("项目存进本机", len(saved) == 1 and saved[0]["name"] == "新工厂", str(saved)[:70])
    check("图层跟着项目存", saved and saved[0]["layers"] == ["grp:litho"])
    check("范围跟着项目存", bool(saved) and ok_bb(saved[0]["bb"]), str(saved and saved[0].get("bb")))
    heads = pg.evaluate("() => [...document.querySelectorAll('#geo_page .card h3')].map(h=>h.textContent.trim())")
    check("列表里出现新项目", any("新工厂" in h for h in heads), " / ".join(heads))

    # 名字空的建不出来
    pg.click('#geo_page button[data-pjopen]')
    pg.wait_for_timeout(700)
    pg.click('#geo_page button[data-pjadd]')
    pg.wait_for_timeout(700)
    check("没名字不建项目",
          len(pg.evaluate("async () => await store.get('geo_projects')") or []) == 1)
    pg.click('#geo_page button[data-pjopen]')  # 收起表单
    pg.wait_for_timeout(700)

    # 刷新后：分栏位置和项目都还在
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3200)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2000)
    check("刷新后还停在项目档",
          pg.evaluate("() => document.getElementById('geo_tabs').dataset.gtabon") == "project")
    check("刷新后项目还在", pg.evaluate(
        "() => [...document.querySelectorAll('#geo_page .card h3')].some(h=>h.textContent.includes('新工厂'))"))

    # 定位：切到地图，并把项目里的图层打开
    pid = saved[0]["id"]
    pg.click('#geo_page button[data-pjump="%s"]' % pid)
    pg.wait_for_timeout(3000)
    check("定位跳到地图页",
          pg.evaluate("() => !document.getElementById('pg-map').classList.contains('hidden')"))
    check("定位时图层一起打开", pg.evaluate("() => layerOn('grp:litho')") is True)
    check("视野落在项目范围", pg.evaluate("() => map.z") >= 6, "z=%s" % pg.evaluate("() => map.z"))

    # 删除
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1800)
    pg.on("dialog", lambda d: d.accept())
    pg.click('#geo_page button[data-pdel="%s"]' % pid)
    pg.wait_for_timeout(1200)
    check("删掉后就没了", pg.evaluate("async () => await store.get('geo_projects')") == [])
    check("删项目不动图层开关", pg.evaluate("() => layerOn('grp:litho')") is True)

    wide = pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check("不横向溢出", wide[0] <= wide[1] + 1, "%d / %d" % (wide[0], wide[1]))

    # ---- 4. 本机数据被写坏 / 旧版残留也不能把页面打挂 ----
    pg.evaluate("""async () => {
      await store.set('geo_projects', [
        null, "垃圾", {id:'p1'}, {id:'px', name:'半截', layers:'oops', bb:[null,null,null,null]},
        {id:'py', name:'好项目', note:'还留着', layers:['grp:litho', 42], bb:[-13.2,30.1,-13.1,30.2]}
      ]);
      await store.set('geo_tab', 'nonsense');
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3400)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2200)
    check("坏档位回落到区域资料",
          pg.evaluate("() => document.getElementById('geo_tabs').dataset.gtabon") == "region")
    pg.evaluate("() => geoTab('project')")
    pg.wait_for_timeout(1500)
    good = pg.evaluate("async () => await store.get('geo_projects')")
    check("坏项目被洗掉，好的留下",
          [p["name"] for p in good] == ["半截", "好项目"] and good[0]["bb"] is None,
          str(good)[:120])
    check("洗过之后页面照常", pg.evaluate(
        "() => document.querySelectorAll('#geo_page .card').length") >= 2)
    pg.evaluate("() => store.set('geo_projects', [])")
    check("没有脚本报错", not errs, "; ".join(errs[:2]))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
