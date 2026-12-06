# -*- coding: utf-8 -*-
"""地质页「取样记录」卡：只按区域汇总，点区域跳到地图上看点；照片同时进记录表的媒体库。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-26s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    as_user(pg)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    # 1. records.json 装进页面
    n = pg.evaluate("() => REC.samples.length")
    check("记录条数", n == 40, "%d 条" % n)

    # 2. 卡片里只有区域汇总行，明细一律不铺开
    card = pg.evaluate("""() => {
      const row = document.querySelector('#geo_page [data-recgrp]');
      const c = row && row.closest('.card');
      if (!c) return null;
      return {title: c.textContent.includes('取样记录'),
              grps: c.querySelectorAll('[data-recgrp]').length,
              rows: c.querySelectorAll('[data-rec]').length,
              imgs: c.querySelectorAll('img').length,
              btns: [...c.querySelectorAll('button')].map(x => x.textContent.trim())};
    }""")
    check("记录卡按区域汇总", bool(card) and card["title"] and card["grps"] == 4,
          "%s 组" % (card or {}).get("grps"))
    check("明细不铺在页面里", bool(card) and card["rows"] == 0 and card["imgs"] == 0,
          "rows=%s img=%s" % ((card or {}).get("rows"), (card or {}).get("imgs")))
    check("没有展开收起开关", bool(card) and not any(t in ("展开", "收起") for t in card["btns"]),
          "%s" % ((card or {}).get("btns"),))

    # 2b. 按矿区归类，没配名字的也念得出来
    labels = [g["txt"] for g in pg.evaluate("""() => [...document.querySelectorAll('#geo_page [data-recgrp]')]
        .map(d => ({area: d.dataset.recgrp, txt: d.textContent.replace(/\\s+/g, ' ').trim()}))""")]
    joined = " / ".join(labels)
    check("区域名可读", any("Serenje 1330NW" in x for x in labels) and any("Kalomo South" in x for x in labels)
          and any("Chitambo 1230SE" in x for x in labels) and any("未归属" in x for x in labels), joined)

    # 3. 点区域 → 切到地图，视野收到这一组的点
    pg.click('#geo_page [data-recgrp="serenje_1330nw"]')
    pg.wait_for_timeout(4000)
    vis = pg.evaluate("""() => {
      const cv = document.getElementById('map');
      if (!cv || !cv.getBoundingClientRect().width) return null;
      const rows = REC_ROWS.filter(r => r.area === 'serenje_1330nw' && r.lat != null);
      const w = cv.clientWidth, h = cv.clientHeight;
      let inside = 0;
      for (const r of rows) {
        const [x, y] = map.toPx(r.lat, r.lon);
        if (x > 0 && y > 0 && x < w && y < h) inside++;
      }
      return {z: map.z, n: rows.length, inside, samp: layerOn('grp:samp')};
    }""")
    check("点区域跳到地图", bool(vis) and vis["samp"] is True,
          "z=%s 图层=%s" % ((vis or {}).get("z"), (vis or {}).get("samp")))
    check("视野收到这一组", bool(vis) and vis["inside"] >= vis["n"] * 0.8,
          "%s/%s 点在视野里" % ((vis or {}).get("inside"), (vis or {}).get("n")))

    # 3b. 取样点真的画出来了（读画布像素）
    pg.wait_for_timeout(2000)
    rec = pg.evaluate("""() => {
      const r = REC.samples.find(x => x.lat != null && x.lon != null);
      map.centerOn(r.lat, r.lon);
      return {id: r.id, lat: r.lat, lon: r.lon};
    }""")
    pg.wait_for_timeout(1800)
    px = pg.evaluate("""(r) => {
      const [x, y] = map.toPx(r.lat, r.lon);
      const d = devicePixelRatio, cv = document.getElementById('map');
      const [R, G, B] = cv.getContext('2d').getImageData(Math.round(x * d), Math.round(y * d), 1, 1).data;
      return {rgb: [R, G, B], blue: B > 120 && B > R + 40};
    }""", rec)
    check("取样点画出来了", px["blue"], "rgb=%s %s" % (px["rgb"], rec["id"]))

    # 3c. 点地图上的点 → 详情弹层（这就是「在地图上展开」）
    def tap(rid):
        pg.evaluate("""(r) => {
          map.centerOn(r.lat, r.lon);
          const [x, y] = map.toPx(r.lat, r.lon);
          const cv = document.getElementById('map'), bb = cv.getBoundingClientRect();
          const opt = {clientX: bb.left + x, clientY: bb.top + y, bubbles: true, pointerId: 1, isPrimary: true};
          cv.dispatchEvent(new PointerEvent('pointerdown', opt));
          cv.dispatchEvent(new PointerEvent('pointerup', opt));
        }""", rid)
        pg.wait_for_timeout(1400)

    tap(rec)
    modal = pg.evaluate("""(sid) => {
      const vis = [...document.querySelectorAll('.modal')].filter(m => m.getBoundingClientRect().width > 0);
      const hit = vis.find(m => m.textContent.includes(sid)) || null;
      if (!hit) return null;
      return {title: (hit.querySelector('h3') || {}).textContent || '',
              imgs: hit.querySelectorAll('img').length};
    }""", rec["id"])
    check("点地图上的点开详情", bool(modal) and rec["id"] in modal["title"], "%s" % ((modal or {}).get("title", "")))
    check("详情里有照片", bool(modal) and modal["imgs"] > 0, "img=%s" % (modal or {}).get("imgs"))
    ro = pg.evaluate("""() => {
      const m = [...document.querySelectorAll('.modal')].filter(x => x.getBoundingClientRect().width > 0).pop();
      return m ? {sync: m.innerText.includes('立即同步这条'),
                  link: [...m.querySelectorAll('a')].some(a => a.href.includes('records.html'))} : null;
    }""")
    check("记录表来的只读", bool(ro) and ro["sync"] is False and ro["link"] is False, "%s" % (ro or {}))
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
    pg.wait_for_timeout(300)

    # 3d. 打开记录时补上接口里的新照片（记录表快照可能还没收到）
    pg.route("**/api/photos/*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body='{"ok":true,"sample_id":"X","photos":[{"idx":9,"url":"/sampling/api/photo/X/09.jpg"}]}'))
    tap(rec)
    live = pg.evaluate("""() => [...document.querySelectorAll('.modal img')]
        .map(i => i.getAttribute('src') || '')
        .filter(s => s.includes('/sampling/api/photo/'))""")
    check("开详情时补最新照片", len(live) == 1 and live[0].startswith("https://ops.ecoboxmine.com/sampling/api/photo/"),
          live[:1])
    pg.unroute("**/api/photos/*")
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
    pg.wait_for_timeout(300)

    # 3e. 线上照片清单接口通（记录表 / App 都靠它发现新照片）
    try:
        rq = ctx.request.get("https://ops.ecoboxmine.com/sampling/api/photos/M20261022-004", timeout=30000)
        jd = rq.json()
        check("照片清单接口", rq.ok and jd.get("ok") is True and isinstance(jd.get("photos"), list),
              "n=%s" % len(jd.get("photos") or []))
    except Exception as e:
        check("照片清单接口", False, str(e)[:80])

    # 3f. 本机点与记录点重合时，气泡里要能跳到记录详情
    res = pg.evaluate("""() => {
      const r0 = REC.samples.find(r => r.lat != null);
      const fake = {sample_id: 'T-LOCAL', kind: 'sample', status: 'synced', sample_time: '',
                    latitude: r0.lat, longitude: r0.lon};
      showMapPop(fake, r0);
      const p = document.getElementById('mappop');
      return {id: r0.id, shown: !p.classList.contains('hidden'),
              btn: !!document.getElementById('pop_rec')};
    }""")
    pg.evaluate("() => { const b = document.getElementById('pop_rec'); if (b) b.click(); }")
    pg.wait_for_timeout(900)
    opened2 = pg.evaluate("""(sid) => [...document.querySelectorAll('.modal')]
        .filter(m => m.getBoundingClientRect().width > 0)
        .some(m => m.textContent.includes(sid))""", res["id"])
    check("重合点气泡能进详情", res["shown"] and res["btn"] and opened2, "%s" % res["id"])
    pg.evaluate("""() => { document.querySelectorAll('.modal').forEach(m => m.remove());
                         document.getElementById('mappop').classList.add('hidden'); }""")
    pg.wait_for_timeout(300)

    # 4. 本机还没上传的记录也算进区域汇总，并且标出待传
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.evaluate("""async () => {
      await S.put({sample_id:'LOCAL-9001',kind:'sample',status:'pend',
        sample_time:'2026-12-05 11:00',latitude:-13.02,longitude:30.42,
        area_id:'serenje',sample_type:'岩屑',photos:[]});
      await refreshSampleCache(); await renderGeoPage();
    }""")
    pg.wait_for_timeout(1500)
    loc = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')].find(c => c.textContent.includes('取样记录'));
      const g = card && [...card.querySelectorAll('[data-recgrp]')]
        .find(d => d.textContent.includes('本机 1'));
      return {sum: card ? card.textContent.replace(/\\s+/g, ' ').trim().slice(0, 80) : '',
              grp: g ? g.textContent.replace(/\\s+/g, ' ').trim() : ''};
    }""")
    check("本机记录一起统计", "共 41 条" in loc["sum"] and "本机 1" in loc["grp"], loc["sum"][:60])
    check("本机记录标待传", "待传 1" in loc["grp"], loc["grp"][:50])
    pg.evaluate("""async () => {
      const s = (await S.all()).find(x => x.sample_id === 'LOCAL-9001');
      if (s) await S.del(s.id);
      await refreshSampleCache(); await renderGeoPage();
    }""")
    pg.wait_for_timeout(800)

    # 5. 这张卡只展示：没有刷新 / 打开记录表之类的动作，也没有跳转链接
    act = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')].find(c => c.textContent.includes('取样记录'));
      return card ? {btns: [...card.querySelectorAll('button')].map(b => b.textContent.trim()),
                     links: [...card.querySelectorAll('a')].map(a => a.href)} : null;
    }""")
    check("卡片只展示不操作", bool(act) and act["btns"] == [] and act["links"] == [], "%s" % (act or {}))

    # 6. 开关照常（区域行不能挡住图层勾选）
    pg.click('#geo_page input[data-lay="grp:occs"]')
    pg.wait_for_timeout(600)
    on = pg.evaluate("() => layerOn('grp:occs')")
    check("矿点开关照常", on is False, "on=%s" % on)
    pg.click('#geo_page input[data-lay="grp:occs"]')
    pg.wait_for_timeout(400)

    # 7. 照片镜到记录表的媒体库（拦下来看请求，不真的写线上）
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
    check("回写媒体地址", res[0].endswith("/m/photos/T-TEST/01.jpg"), res[0])
    check("带上传凭证", bool(hits) and hits[0]["tok"] == res[1], "token=%s" % ("ok" if hits and hits[0]["tok"] else "空"))
    b.close()

print("PASS" if not bad else "FAIL (%d)" % bad)
sys.exit(1 if bad else 0)
