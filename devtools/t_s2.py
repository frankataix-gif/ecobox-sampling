"""最新影像（Sentinel-2 10 m 瓦片包）底图：第三套底图能出现、能切、能离线取、能按包范围截断。

用法：py -3.12 devtools/t_s2.py [URL]
默认本地 http://127.0.0.1:8787/sampling_helper.html（先在该目录起 py -3.12 -m http.server 8787）。

瓦片包缺失时（GitHub Pages 那种部署）这一项必须自动隐藏，而不是留个点了没反应的按钮。
"""
import base64
import os
import sys

from _boot import freeze_platform
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = (sys.argv[1] if len(sys.argv) > 1 else
       os.environ.get("SAMPLING_URL") or "http://127.0.0.1:8787/sampling_helper.html")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "s2tiles")

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")

bad = 0
seen = []


def check(name, ok, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def serve(route):
    seen.append(route.request.url)
    if route.request.url.endswith("/manifest.json"):
        route.fulfill(status=200, content_type="application/json",
                      body=open(os.path.join(PACK, "manifest.json"), "rb").read())
        return
    route.fulfill(status=200, content_type="image/jpeg", body=PNG)


HOOK = """() => {
  window.__ft = [];
  if (window.__ftHooked) return;
  const o = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function (t, ...a) {
    window.__ft.push(String(t));
    return o.call(this, t, ...a);
  };
  window.__ftHooked = 1;
}"""

DRAW_AT = """(o) => new Promise(res => {
  map.z = o.z;
  map.cx = lon2x(o.lon, 12); map.cy = lat2y(o.lat, 12);
  window.__ft = [];
  map.draw();
  setTimeout(res, 900);
})"""


def draw_at(pg, z, lon, lat):
    pg.evaluate(DRAW_AT, {"z": z, "lon": lon, "lat": lat})
    pg.wait_for_timeout(500)


def clear_tiles(pg):
    pg.evaluate("""async () => { await idb().then(d => new Promise(r => {
        const t = d.transaction('tiles', 'readwrite');
        t.objectStore('tiles').clear(); t.oncomplete = r; })); }""")


if not os.path.isdir(PACK):
    sys.exit("没有 s2tiles/，先跑 py -3.12 devtools/build_s2_tiles.py")

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, service_workers="block")
    freeze_platform(ctx)
    pg = ctx.new_page()
    pg.route("**/s2tiles/**", serve)
    pg.route("**/tile.openstreetmap.org/**", serve)
    pg.route("**/server.arcgisonline.com/**", serve)

    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(3500)
    pg.evaluate("""async () => {
        await store.set('user', 'elizabeth');
        await store.set('user_login', 'elizabeth');
        await store.set('recorder', 'elizabeth');
        await store.set('first_setup_ok', 1);
        await store.set('cur_page', 'pg-geo');
        await store.del('basemap');
        await store.del('layer_sel');
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3500)
    pg.evaluate("() => { const m = $('loginmodal'); if (m) m.classList.add('hidden') }")
    pg.evaluate(HOOK)

    # 1. 地质页出现第三套底图，且名字/日期来自 manifest（底图归在「全国数据」档）
    pg.wait_for_timeout(1500)
    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1500)
    rows = pg.evaluate("() => [...document.querySelectorAll('#geo_page [data-base]')].map(b => b.dataset.base)")
    check("地质页列出三套底图", rows == ["map", "sat", "fresh"], str(rows))
    rowtxt = pg.evaluate("""() => {
        const b = document.querySelector('#geo_page [data-base="fresh"]');
        return b ? b.parentElement.parentElement.textContent : '';
    }""")
    check("显示最新影像与拍摄日期", "最新影像" in rowtxt and "2026-11-24" in rowtxt, rowtxt.strip()[:60])
    check("manifest 被拉取过", any("/s2tiles/manifest.json" in u for u in seen))

    # 2. 切过去：记住选择、按 s2tiles 路径取图、署名写 Copernicus
    pg.click('#geo_page [data-base="fresh"]')
    pg.wait_for_timeout(1200)
    check("切换后记住选择", pg.evaluate("async () => (await store.get('basemap'))") == "fresh")
    clear_tiles(pg)
    seen.clear()
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(800)
    draw_at(pg, 13, 30.25, -13.15)
    tiles = [u for u in seen if "/s2tiles/" in u]
    check("从瓦片包取图", len(tiles) > 0, "n=%d" % len(tiles))
    check("路径形如 s2tiles/z/x/y.jpg",
          all("/s2tiles/13/" in u and u.endswith(".jpg") for u in tiles), str(tiles[:1]))
    check("署名写 Copernicus", any("Copernicus" in t for t in pg.evaluate("() => window.__ft")))
    check("角标写最新影像", "最新影像" in pg.evaluate("() => $('tilebadge').textContent"))

    # 3. 包里只到 z14：放大到 z18 也只请求 z14，靠放大画，不去打 404
    clear_tiles(pg)
    seen.clear()
    draw_at(pg, 18, 30.25, -13.15)
    zs = sorted({int(u.split("/s2tiles/")[1].split("/")[0]) for u in seen if "/s2tiles/" in u})
    check("z18 下只取 z14 瓦片", bool(zs) and max(zs) <= 14, "z=%s" % zs)
    pg.evaluate("() => { map.z = 13 }")
    for _ in range(10):
        pg.evaluate("() => map.zoomBy(1)")
    check("最新影像最多放到 z16", pg.evaluate("() => map.z") == 16,
          "z=%s" % pg.evaluate("() => map.z"))

    # 4. 覆盖范围外（基特韦城区以西）不请求，留空而不是打一堆 404
    clear_tiles(pg)
    seen.clear()
    draw_at(pg, 14, 28.6, -12.9)
    outside = [u for u in seen if "/s2tiles/" in u]
    check("范围外不请求瓦片", not outside, "n=%d" % len(outside))

    # 5. 下载面板：全国底图那一块对它隐藏，矿区范围按包自带的 z11–z14
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1200)
    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1300)
    pg.click('#geo_page [data-dlbase="fresh"]')
    pg.wait_for_timeout(1500)
    disp = pg.evaluate("() => getComputedStyle($('dlzambia_blk')).display")
    check("下载面板隐藏全国底图", disp == "none", disp)
    hint = pg.evaluate("() => $('dl_local_hint').textContent")
    check("最新影像提示写 z11–z14", "z11–z14" in hint, hint.strip()[:70])
    jobs = pg.evaluate("() => bboxJobs(29.9,-13.5,30.9,-12.3,11,14).length")
    expect = pg.evaluate("async () => (await (await fetch('s2tiles/manifest.json')).json()).tiles")
    pj = pg.evaluate("() => packJobs(11,14).length")
    check("下载任务数等于实有瓦片", pj == expect, "pack=%d man=%d 矩形=%d" % (pj, expect, jobs))
    pg.click('#dlcancel')
    pg.wait_for_timeout(300)

    # 6. 换回地理图，确认没有把别的底图带坏
    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1300)
    pg.click('#geo_page [data-base="map"]')
    pg.wait_for_timeout(1000)
    clear_tiles(pg)
    seen.clear()
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(600)
    draw_at(pg, 13, 27.9, -13.1)
    check("切回后仍用 OSM 取图", any("tile.openstreetmap.org" in u for u in seen))
    check("切回后不再碰瓦片包", not [u for u in seen if "/s2tiles/" in u])

    # 7. 瓦片包不在（换一个没有 s2tiles 的站点）：这一项不出现，回落到原底图
    seen.clear()
    pg2 = ctx.new_page()
    pg2.route("**/s2tiles/**", lambda r: r.fulfill(status=404, body="not found"))
    pg2.route("**/tile.openstreetmap.org/**", serve)
    pg2.route("**/server.arcgisonline.com/**", serve)
    pg2.goto(URL, wait_until="load", timeout=60000)
    pg2.wait_for_timeout(3000)
    pg2.evaluate("""async () => {
        await store.set('first_setup_ok', 1);
        await store.set('cur_page', 'pg-geo');
        await store.set('basemap', 'fresh');
    }""")
    pg2.reload(wait_until="load")
    pg2.wait_for_timeout(3500)
    pg2.evaluate("() => { const m = $('loginmodal'); if (m) m.classList.add('hidden') }")
    pg2.evaluate("() => geoTab('national')")
    pg2.wait_for_timeout(1600)
    rows2 = pg2.evaluate("() => [...document.querySelectorAll('#geo_page [data-base]')].map(b => b.dataset.base)")
    check("无瓦片包时只列两套", rows2 == ["map", "sat"], str(rows2))
    check("无瓦片包时回落到地理图", pg2.evaluate("() => BASEID") == "map", pg2.evaluate("() => BASEID"))
    pg2.close()

    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
