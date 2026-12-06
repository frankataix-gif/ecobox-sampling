"""底图切换：地理图 / 卫星图两套瓦片分开存、各自取图、署名正确。

用法：py -3.12 devtools/t_basemap.py [URL]
默认打线上；本地先 `py -3.12 -m http.server 8765` 再传 http://127.0.0.1:8765/sampling_helper.html
瓦片请求全部本地假响应，跑测试不烧流量、不依赖外网。
"""
import base64
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = sys.argv[1] if len(sys.argv) > 1 else "https://sampling.ecoboxmine.com/"
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")
# 1x1 图；解码按魔数走，底图响应头写成 jpeg 也不影响 createImageBitmap
JPG = PNG

bad = 0
seen = []


def check(name, ok, extra=""):
    global bad
    print("  %-32s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def serve(route):
    u = route.request.url
    seen.append(u)
    if "arcgisonline" in u:
        route.fulfill(status=200, content_type="image/jpeg", body=JPG)
    else:
        route.fulfill(status=200, content_type="image/png", body=PNG)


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


def urls_host(prefix):
    return [u for u in seen if u.startswith(prefix)]


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, service_workers="block")
    pg = ctx.new_page()
    pg.route("**/tile.openstreetmap.org/**", serve)
    pg.route("**/server.arcgisonline.com/**", serve)

    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    # 关掉首装自动下载：否则会真的去拉全国底图
    pg.evaluate("""async () => {
        await store.set('user', 'elizabeth');
        await store.set('user_login', 'elizabeth');
        await store.set('recorder', 'elizabeth');
        await store.set('first_setup_ok', 1);
        await store.set('cur_page', 'pg-map');
        await store.del('basemap');
        await idb().then(d => new Promise(r => {
            const t = d.transaction('tiles', 'readwrite');
            t.objectStore('tiles').clear(); t.oncomplete = r;
        }));
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(4000)
    pg.evaluate("() => { const m = $('loginmodal'); if (m) m.classList.add('hidden') }")
    pg.evaluate(HOOK)

    # 1. 默认还是地理图，地图右侧仍只有三个视图按钮
    check("默认底图是地理图", pg.evaluate("() => BASEID") == "map")
    check("地图右侧仍只有 3 个按钮",
          pg.evaluate("() => document.querySelectorAll('#pg-map .mapctl button').length") == 3)
    check("角标写明地理图", "地理图" in pg.evaluate("() => $('tilebadge').textContent"))

    draw_at(pg, 12, 27.8, -13.2)
    osm = urls_host("https://tile.openstreetmap.org/")
    check("走了 OSM 取图", len(osm) > 0, "n=%d" % len(osm))
    check("OSM 地址是 z/x/y.png",
          all(u.endswith(".png") and len(u.split("/")[-1].split(".")[0]) > 0 for u in osm))
    check("地理图署名是 OSM", any("OpenStreetMap" in t for t in pg.evaluate("() => window.__ft")))

    # 2. 地质页底图入口（地理图/卫星图，有瓦片包时还有最新影像），能切到卫星图
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.evaluate("() => geoTab('national')")  # 底图归在「全国数据」档
    pg.wait_for_timeout(1400)
    rows = pg.eval_on_selector_all("#geo_page button[data-base]", "els => els.map(e => e.dataset.base)")
    check("地质页列出底图入口", rows in (["map", "sat"], ["map", "sat", "fresh"]), str(rows))
    pg.click('#geo_page button[data-base="sat"]')
    pg.wait_for_timeout(1200)
    check("切到卫星图后状态记住",
          pg.evaluate("async () => (await store.get('basemap'))") == "sat")
    check("角标写成卫星图", "卫星图" in pg.evaluate("() => $('tilebadge').textContent"))

    # 3. 卫星图取的是 Esri World_Imagery，且是 z/y/x 顺序
    seen.clear()
    pg.evaluate("""async () => { await idb().then(d => new Promise(r => {
        const t = d.transaction('tiles', 'readwrite');
        t.objectStore('tiles').clear(); t.oncomplete = r; })); }""")
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(800)
    draw_at(pg, 12, 27.8, -13.2)
    sat = urls_host("https://server.arcgisonline.com/")
    check("走了卫星图取图", len(sat) > 0, "n=%d" % len(sat))
    check("卫星图地址是 tile/z/y/x",
          all("/World_Imagery/MapServer/tile/" in u and not u.endswith(".png") for u in sat))
    check("没有再去拉 OSM 瓦片", len(urls_host("https://tile.openstreetmap.org/")) == 0)
    check("卫星图署名是 Esri", any("Esri" in t for t in pg.evaluate("() => window.__ft")))

    # 4. 两份缓存互不干扰
    counts = pg.evaluate("""async () => {
        await T.put('12/100/200', new Blob([new Uint8Array([1,2,3])]));
        await T.put('s/12/100/200', new Blob([new Uint8Array([4,5,6])]));
        const m = await T.stat('map'), s = await T.stat('sat');
        return { map: m.n, sat: s.n, zoomKeys: Object.keys(s.zoom) };
    }""")
    check("地理图与卫星图分开计数", counts["map"] >= 1 and counts["sat"] >= 1,
          "map=%d sat=%d" % (counts["map"], counts["sat"]))
    check("卫星图按级别统计", all(k.isdigit() for k in counts["zoomKeys"]), str(counts["zoomKeys"]))

    # 5. 卫星图 1 m 影像只到 z17：放大到 19 级也不能去请求空瓦片
    pg.evaluate("""async () => { await idb().then(d => new Promise(r => {
        const t = d.transaction('tiles', 'readwrite');
        t.objectStore('tiles').clear(); t.oncomplete = r; })); }""")
    seen.clear()
    draw_at(pg, 19, 30.25, -13.15)
    zs = [int(u.split("/tile/")[1].split("/")[0]) for u in urls_host("https://server.arcgisonline.com/")]
    check("z19 下只取 z17 瓦片", bool(zs) and max(zs) <= 17, "z=%s" % sorted(set(zs)))
    jobs = pg.evaluate("() => [...new Set(bboxJobs(29.9,-13.5,30.9,-12.3,6,19,'sat')\n"
                       "  .map(k => +k.split('/')[0]))].sort((a,b)=>a-b).pop()")
    check("下载任务按底图截到 z17", jobs == 17, "max z=%s" % jobs)

    # 6. 来回切底图：两套缓存各自安好，地理图取回 OSM
    pg.evaluate("""async () => {
        await T.put('12/100/200', new Blob([new Uint8Array([1,2,3])]));
        await T.put('s/12/300/400', new Blob([new Uint8Array([4,5,6])]));
    }""")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1200)
    pg.click('#geo_page button[data-base="map"]')
    pg.wait_for_timeout(1000)
    check("切回地理图", pg.evaluate("async () => (await store.get('basemap'))") == "map")
    kept = pg.evaluate("""async () => ({
        map: !!(await T.get('12/100/200')), sat: !!(await T.get('s/12/300/400')) })""")
    check("切底图不删另一套缓存", kept["map"] and kept["sat"], str(kept))
    seen.clear()
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(600)
    draw_at(pg, 13, 27.9, -13.1)
    check("切回后重新用 OSM 取图", len(urls_host("https://tile.openstreetmap.org/")) > 0)

    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
