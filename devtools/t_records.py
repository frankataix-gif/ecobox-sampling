# -*- coding: utf-8 -*-
"""两条通路互不重叠：
- 地质页「取样点」= 平台上已上传的（快照 + 本机刚传上去的），不含本机未上传的
- 数据页 = 只剩本机没上传的（待上传 / 失败），上传成功就从清单里消失
- 地图两层分开画：平台蓝点、本机未上传橙点
"""
import os
import sys

from _boot import as_user, freeze_platform
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def modal_text(pg):
    return pg.evaluate("""() => {
      const m = [...document.querySelectorAll('.modal')].filter(x => x.getBoundingClientRect().width > 0).pop();
      return m ? m.innerText : '';
    }""")


def close_modals(pg):
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")


def tap_point(pg, lat, lon):
    pg.evaluate("""([la, lo]) => {
      map.centerOn(la, lo);
      const [x, y] = map.toPx(la, lo);
      const cv = document.getElementById('map'), bb = cv.getBoundingClientRect();
      const opt = {clientX: bb.left + x, clientY: bb.top + y, bubbles: true, pointerId: 1, isPrimary: true};
      cv.dispatchEvent(new PointerEvent('pointerdown', opt));
      cv.dispatchEvent(new PointerEvent('pointerup', opt));
    }""", [lat, lon])
    pg.wait_for_timeout(1200)


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    freeze_platform(ctx)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    as_user(pg)

    # 先塞两条本机记录：一条待上传、一条失败；两条都已上传的（模拟以前传上去的）
    pg.evaluate("""async () => {
      const mk = (sid, st, lat, lon) => ({sample_id: sid, kind: 'sample', sample_type: '岩屑',
        sample_time: '2026-12-05T09:10:00', latitude: lat, longitude: lon, altitude: 1200,
        assays: [], description: '自测', remark: '', recorder: '测试', photos: [],
        status: st, created_at: '2026-12-05T09:10:00'});
      await S.put(mk('LOCAL-PEND', 'pending', -13.0200, 30.4200));
      await S.put(mk('LOCAL-FAIL', 'failed', -13.0220, 30.4230));
      await S.put(mk('LOCAL-DONE', 'synced', -13.0240, 30.4250));
      await refreshSampleCache();
    }""")
    pg.evaluate("async () => { await selectRegion('serenje', true) }")

    # ---- 地质页：只有平台共享的取样点 ----
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)
    pg.evaluate("() => geoTab('project')")   # 取样点卡在「项目数据」档
    pg.wait_for_timeout(1500)
    geo = pg.evaluate("""() => {
      const cards = [...document.querySelectorAll('#geo_page .card')];
      const samp = cards.find(c => c.textContent.includes('取样点') && c.querySelector('[data-lay="grp:samp"]'));
      return {hasRecCard: !!cards.find(c => c.textContent.includes('取样记录')),
              grps: document.querySelectorAll('#geo_page [data-recgrp]').length,
              card: samp ? samp.textContent.replace(/\\s+/g, ' ').trim() : '',
              plat: PLAT.length};
    }""")
    check("取样记录卡已删除", geo["hasRecCard"] is False and geo["grps"] == 0, "grps=%s" % geo["grps"])
    check("取样点是独立一张卡", "取样点" in geo["card"] and "平台共享" in geo["card"], geo["card"][:60])
    check("平台池含刚上传那条", geo["plat"] == 41, "PLAT=%s" % geo["plat"])
    check("卡片条数=平台条数", "41 条" in geo["card"] or "41 个" in geo["card"], geo["card"][:70])

    # ---- 数据页：只剩没上传的 ----
    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(1200)
    lst = pg.evaluate("""() => {
      const cards = [...document.querySelectorAll('#samlist .samcard')].map(c => c.textContent.replace(/\\s+/g, ' '));
      return {n: cards.length, ids: cards.map(t => t.slice(0, 40)),
              stat: document.getElementById('list_stat').textContent,
              filters: document.querySelectorAll('#chips_filter button').length};
    }""")
    ids = " ".join(lst["ids"])
    check("数据页只列未上传", lst["n"] == 2 and "LOCAL-PEND" in ids and "LOCAL-FAIL" in ids,
          "%s %s" % (lst["n"], ids[:60]))
    check("已上传的不在数据页", "LOCAL-DONE" not in ids)
    check("统计行说清口径", "待上传 2 条" in lst["stat"] and "平台已有 41 条" in lst["stat"], lst["stat"][:70])
    check("没有状态筛选菜单", lst["filters"] == 0, "buttons=%s" % lst["filters"])

    # ---- 地图：两层分开 ----
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(4000)
    pg.evaluate("""async () => {
      if (!layerOn('grp:samp')) await setLayer('grp:samp', true);
      map.z = 15; map.centerOn(-13.022, 30.423); 
      await new Promise(r => setTimeout(r, 500));
    }""")
    pg.wait_for_timeout(1500)
    px = pg.evaluate("""() => {
      const d = devicePixelRatio, cv = document.getElementById('map');
      const get = (lat, lon) => {
        const [x, y] = map.toPx(lat, lon);
        return [...cv.getContext('2d').getImageData(Math.round(x * d), Math.round(y * d), 1, 1).data];
      };
      return {pend: get(-13.0200, 30.4200), done: get(-13.0240, 30.4250)};
    }""")
    check("未上传画成橙点", px["pend"][0] > 180 and px["pend"][1] < 170, "rgb=%s" % px["pend"])
    check("已上传画成蓝点", px["done"][2] > 120 and px["done"][2] > px["done"][0] + 40, "rgb=%s" % px["done"])
    stats = pg.eval_on_selector("#mapstats", "e => e.innerText")
    check("计数分开写", "🟠 2" in stats and "🔵" in stats, stats.replace("\n", " ")[:50])

    # 点橙色点 → 气泡说「未上传」，不是平台记录
    tap_point(pg, -13.0200, 30.4200)
    pop = pg.eval_on_selector("#mappop", "e => e.classList.contains('hidden') ? '' : e.innerText")
    check("橙点气泡标未上传", "LOCAL-PEND" in pop and "未上传" in pop, pop.replace("\n", " | ")[:70])
    check("橙点气泡不再挂记录表入口",
          pg.evaluate("() => !document.getElementById('pop_rec')"))
    pg.click("#pop_close")
    pg.wait_for_timeout(300)

    # 点蓝点 → 平台详情（只读，不能同步）
    plat_id = pg.evaluate("""() => {
      const r = PLAT.find(x => x.lat != null && String(x.id).indexOf('LOCAL') !== 0) || PLAT[0];
      return [r.id, r.lat, r.lon];
    }""")
    tap_point(pg, plat_id[1], plat_id[2])
    txt = modal_text(pg)
    check("蓝点开平台详情", plat_id[0] in txt, txt.replace("\n", " | ")[:60])
    check("平台详情只读", "立即同步这条" not in txt and "records.html" not in txt, "")
    close_modals(pg)
    pg.wait_for_timeout(300)

    # ---- 上传成功后：从数据页消失，地图变蓝 ----
    pg.evaluate("async () => { await store.set('device_creds', {token: 'test-token', device_id: 'dtest'}) }")
    pg.route("**/api/sync*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body='{"ok":true,"samples":[{"ok":true,"sample_id":"LOCAL-PEND","rev":2}]}'))
    pg.evaluate("""async () => {
      const s = (await S.all()).find(x => x.sample_id === 'LOCAL-PEND');
      await uploadSample(s);
      await refreshSampleCache();
    }""")
    pg.unroute("**/sampling/api/**")
    after = pg.evaluate("""async () => {
      const rows = (await S.all()).filter(s => s.status !== 'synced').map(s => s.sample_id);
      return {rows, plat: PLAT.some(r => r.id === 'LOCAL-PEND'),
              stillStored: (await S.all()).some(s => s.sample_id === 'LOCAL-PEND')};
    }""")
    check("上传后移出待上传", "LOCAL-PEND" not in after["rows"], str(after["rows"]))
    check("上传后进平台池", after["plat"] is True)
    check("本机仍留一份（可恢复）", after["stillStored"] is True)
    restored = pg.evaluate("async () => await restoreUploaded()")
    check("restoreUploaded 能恢复", restored >= 1, "%d 条" % restored)
    pg.evaluate("""async () => {
      for (const s of await S.all()) {
        if (s.sample_id === 'LOCAL-PEND') { s.status = 'pending'; await S.put(s); }
        if (s.sample_id === 'LOCAL-DONE') { s.status = 'synced'; await S.put(s); }
      }
      await refreshSampleCache();
    }""")

    # ---- 照片镜到记录表的媒体库（拦下来看请求，不写线上）----
    hits = []
    pg.route("https://ecobox-media.frankataix.workers.dev/put*", lambda route: (
        hits.append({"url": route.request.url,
                     "tok": route.request.headers.get("x-upload-token", "")}),
        route.fulfill(status=200, content_type="application/json",
                      body='{"ok":true,"key":"photos/T-TEST/01.jpg","url":"https://ecobox-media.frankataix.workers.dev/m/photos/T-TEST/01.jpg"}')))
    res = pg.evaluate("""async () => {
      const blob = new Blob([new Uint8Array([1,2,3])], {type:'image/jpeg'});
      const url = await mirrorPhoto('T-TEST', 0, blob);
      return [url, MEDIA_TOK];
    }""")
    check("照片同时进记录表", bool(hits) and "photos%2FT-TEST%2F01.jpg" in hits[0]["url"],
          hits[0]["url"].split("?")[-1] if hits else "没发请求")
    check("带上传凭证", bool(hits) and hits[0]["tok"] == res[1], "token=%s" % ("ok" if hits and hits[0]["tok"] else "空"))

    pg.evaluate("""async () => {
      for (const s of await S.all()) if (String(s.sample_id).indexOf('LOCAL-') === 0) await S.del(s.id);
      await refreshSampleCache();
    }""")
    check("无脚本错误", not errs, errs[:1])
    b.close()

print("PASS" if not bad else "FAIL (%d)" % bad)
sys.exit(1 if bad else 0)
