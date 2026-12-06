# -*- coding: utf-8 -*-
"""地质页「取样记录」卡：本机记录 + 记录表，只做展示；照片同时进记录表的媒体库。"""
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

    # 2. 记录块在「矿点」组里，不在别处
    in_card = pg.evaluate("""() => {
      const row = document.querySelector('#geo_page [data-rec]');
      const card = row && row.closest('.card');
      return !!card && card.textContent.includes('取样记录') && !document.getElementById('catv_occ').contains(row);
    }""")
    check("记录在自己的卡里", in_card)

    # 3. 直接全列出来，没有「展开 / 收起」开关
    rows0 = pg.evaluate("() => document.querySelectorAll('#geo_page [data-rec]').length")
    check("全部记录直接列出", rows0 == 40, "%d 条" % rows0)
    tog = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')].find(c => c.textContent.includes('取样记录'));
      return card ? [...card.querySelectorAll('button')].map(b => b.textContent.trim()) : null;
    }""")
    check("没有展开收起开关", tog is not None and not any(t in ('展开', '收起') for t in tog), "%s" % (tog,))

    # 4. 缩略图真的能显示（媒体库是公开可读的）
    pg.wait_for_timeout(2500)
    thumb = pg.evaluate("""() => {
      const img = document.querySelector('#geo_page [data-rec] img');
      return img ? [img.complete, img.naturalWidth] : [false, 0];
    }""")
    check("缩略图能加载", thumb[0] and thumb[1] > 0, "w=%s" % thumb[1])

    # 4b. 按矿区归类，没配名字的也念得出来
    labels = pg.evaluate("""() => [...document.querySelectorAll('#geo_page div')]
        .filter(d => /· \\d+ 条/.test(d.textContent) && d.children.length === 0)
        .map(d => d.textContent.trim())""")
    joined = " / ".join(labels[1:])
    check("按矿区分组", any("Serenje 1330NW" in x for x in labels) and any("Kalomo South" in x for x in labels), joined)
    check("未配名的矿区可读", any("Chitambo 1230SE" in x for x in labels) and any("未归属" in x for x in labels), joined)

    # 5. 点一行 → 详情弹层，带照片
    first = pg.evaluate("() => document.querySelector('#geo_page [data-rec]').dataset.rec")
    pg.click('#geo_page [data-rec]')
    pg.wait_for_timeout(900)
    modal = pg.evaluate("""(sid) => {
      const vis = [...document.querySelectorAll('.modal')].filter(m => m.getBoundingClientRect().width > 0);
      const hit = vis.find(m => m.textContent.includes(sid)) || null;
      if (!hit) return null;
      return {title: (hit.querySelector('h3') || {}).textContent || '',
              imgs: hit.querySelectorAll('img').length};
    }""", first)
    check("点开记录有详情", bool(modal) and first in modal["title"], "%s" % (modal or {}).get("title", ""))
    check("详情里有照片", bool(modal) and modal["imgs"] > 0, "img=%s" % (modal or {}).get("imgs"))
    ro = pg.evaluate("""() => {
      const m = [...document.querySelectorAll('.modal')].filter(x => x.getBoundingClientRect().width > 0).pop();
      return m ? {sync: m.innerText.includes('立即同步这条'),
                  link: [...m.querySelectorAll('a')].some(a => a.href.includes('records.html'))} : null;
    }""")
    check("记录表来的只读", bool(ro) and ro["sync"] is False and ro["link"] is False, "%s" % (ro or {}))
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
    pg.wait_for_timeout(400)

    # 6. 这张卡只做展示：没有刷新 / 打开记录表之类的动作
    act = pg.evaluate("""() => {
      const card = [...document.querySelectorAll('#geo_page .card')].find(c => c.textContent.includes('取样记录'));
      return card ? {btns: [...card.querySelectorAll('button')].map(b => b.textContent.trim()),
                     links: [...card.querySelectorAll('a')].map(a => a.href)} : null;
    }""")
    check("卡片只展示不操作", bool(act)
          and not any('刷新' in b for b in act["btns"])
          and not any('记录表' in b for b in act["btns"])
          and not any('records.html' in u for u in act["links"]),
          "%s" % (act or {}))

    # 6b. 打开记录时补上接口里的新照片（记录表快照可能还没收到）
    pg.route("**/api/photos/*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body='{"ok":true,"sample_id":"X","photos":[{"idx":9,"url":"/sampling/api/photo/X/09.jpg"}]}'))
    pg.click('#geo_page [data-rec]')
    pg.wait_for_timeout(1500)
    live = pg.evaluate("""() => [...document.querySelectorAll('.modal img')]
        .map(i => i.getAttribute('src') || '')
        .filter(s => s.includes('/sampling/api/photo/'))""")
    check("开详情时补最新照片", len(live) == 1 and live[0].startswith("https://ops.ecoboxmine.com/sampling/api/photo/"),
          live[:1])
    pg.unroute("**/api/photos/*")
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
    pg.wait_for_timeout(300)

    # 6c. 线上照片清单接口通（记录表 / App 都靠它发现新照片）
    try:
        rq = ctx.request.get("https://ops.ecoboxmine.com/sampling/api/photos/M20261022-004", timeout=30000)
        jd = rq.json()
        check("照片清单接口", rq.ok and jd.get("ok") is True and isinstance(jd.get("photos"), list),
              "n=%s" % len(jd.get("photos") or []))
    except Exception as e:
        check("照片清单接口", False, str(e)[:80])

    # 7. 开关照常（记录块不能挡住图层勾选）
    pg.click('#geo_page input[data-lay="grp:occs"]')
    pg.wait_for_timeout(600)
    on = pg.evaluate("() => layerOn('grp:occs')")
    check("矿点开关照常", on is False, "on=%s" % on)
    pg.click('#geo_page input[data-lay="grp:occs"]')
    pg.wait_for_timeout(400)

    # 7b. 取样点画在地图上（矿点组里的「📍 取样点」）
    check("取样点图层默认开", pg.evaluate("() => layerOn('grp:samp')") is True)
    row = pg.evaluate("""() => {
      const g = document.getElementById('catv_occ');
      const box = g.querySelector('input[data-lay="grp:samp"]');
      return box ? box.closest('label,div').textContent.replace(/\\s+/g, ' ').trim().slice(0, 40) : '';
    }""")
    check("矿点组里有取样点图层", "取样点" in row, row)

    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(2500)
    # 挑一个离本机取样点最远的记录，点按不会被本机点抢走
    rec = pg.evaluate("""() => {
      const loc = sampleCache.filter(s => s.latitude != null);
      const dist = r => Math.min(...loc.map(s => Math.hypot(
        map.toPx(s.latitude, s.longitude)[0] - map.toPx(r.lat, r.lon)[0],
        map.toPx(s.latitude, s.longitude)[1] - map.toPx(r.lat, r.lon)[1])), 1e9);
      let pick = null, far = -1;
      for (const r of REC.samples) {
        if (r.lat == null || r.lon == null) continue;
        const d = dist(r);
        if (d > far) { far = d; pick = r; }
      }
      map.centerOn(pick.lat, pick.lon);
      return {id: pick.id, lat: pick.lat, lon: pick.lon, gap: Math.round(far)};
    }""")
    pg.wait_for_timeout(2000)
    px = pg.evaluate("""(r) => {
      const [x, y] = map.toPx(r.lat, r.lon);
      const d = devicePixelRatio, cv = document.getElementById('map');
      const [R, G, B] = cv.getContext('2d').getImageData(Math.round(x * d), Math.round(y * d), 1, 1).data;
      return {rgb: [R, G, B], blue: B > 120 && B > R + 40};
    }""", rec)
    check("取样点画出来了", px["blue"], "rgb=%s %s" % (px["rgb"], rec["id"]))

    # 同一个 JS 轮次里算点并点下去：地图会被定位/重绘挪动，分开算会点空
    pg.evaluate("""(r) => {
      map.centerOn(r.lat, r.lon);
      const [x, y] = map.toPx(r.lat, r.lon);
      const cv = document.getElementById('map'), bb = cv.getBoundingClientRect();
      const opt = {clientX: bb.left + x, clientY: bb.top + y, bubbles: true, pointerId: 1, isPrimary: true};
      cv.dispatchEvent(new PointerEvent('pointerdown', opt));
      cv.dispatchEvent(new PointerEvent('pointerup', opt));
    }""", rec)
    pg.wait_for_timeout(1200)
    opened = pg.evaluate("""(sid) => [...document.querySelectorAll('.modal')]
        .filter(m => m.getBoundingClientRect().width > 0)
        .some(m => m.textContent.includes(sid))""", rec["id"])
    check("点地图上的点开详情", opened, "%s（离本机点 %spx）" % (rec["id"], rec["gap"]))
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
    pg.wait_for_timeout(300)

    # 7d. 本机点与记录点重合时，气泡里要能跳到记录详情
    res = pg.evaluate("""() => {
      const r0 = REC.samples.find(r => r.lat != null);
      const loc = sampleCache.filter(s => s.latitude != null);
      const twin = loc.find(s => Math.abs(s.latitude - r0.lat) < 0.002 && Math.abs(s.longitude - r0.lon) < 0.002);
      const fake = {sample_id: 'T-LOCAL', kind: 'sample', status: 'synced', sample_time: '',
                    latitude: r0.lat, longitude: r0.lon};
      showMapPop(twin || fake, r0); // 直接喂一个重合场景，不依赖本机有没有同点位
      const p = document.getElementById('mappop');
      return {id: r0.id, shown: !p.classList.contains('hidden'),
              btn: !!document.getElementById('pop_rec'),
              real: !!twin};
    }""")
    pg.evaluate("() => { const b = document.getElementById('pop_rec'); if (b) b.click(); }")
    pg.wait_for_timeout(900)
    opened2 = pg.evaluate("""(sid) => [...document.querySelectorAll('.modal')]
        .filter(m => m.getBoundingClientRect().width > 0)
        .some(m => m.textContent.includes(sid))""", res["id"])
    check("重合点气泡能进记录详情", res["shown"] and res["btn"] and opened2,
          "%s 本机有点=%s" % (res["id"], res["real"]))
    pg.evaluate("""() => { document.querySelectorAll('.modal').forEach(m => m.remove());
                         document.getElementById('mappop').classList.add('hidden'); }""")
    pg.wait_for_timeout(300)

    # 7e. 本机还没上传的记录也一起列出来（上传前就以本机为准）
    pg.evaluate("""async () => {
      await S.put({sample_id:'LOCAL-9001',kind:'sample',status:'pend',
        sample_time:'2026-12-05 11:00',latitude:-13.02,longitude:30.42,
        area_id:'serenje',sample_type:'岩屑',photos:[]});
      await refreshSampleCache(); await renderGeoPage();
    }""")
    pg.wait_for_timeout(1500)
    loc = pg.evaluate("""() => {
      const row = document.querySelector('#geo_page [data-rec="LOCAL-9001"]');
      return {rows: document.querySelectorAll('#geo_page [data-rec]').length,
              src: row ? row.dataset.src : '',
              txt: row ? row.textContent.replace(/\\s+/g,' ').trim() : ''};
    }""")
    check("本机记录一起列出", loc["rows"] == 41 and loc["src"] == "local",
          "rows=%s src=%s" % (loc["rows"], loc["src"]))
    check("本机记录标待传", "待传" in loc["txt"], loc["txt"][:50])
    pg.evaluate("""async () => {
      const s = (await S.all()).find(x => x.sample_id === 'LOCAL-9001');
      if (s) await S.del(s.id);
      await refreshSampleCache(); await renderGeoPage();
    }""")
    pg.wait_for_timeout(800)

    # 8. 照片镜到记录表的媒体库（拦下来看请求，不真的写线上）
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
