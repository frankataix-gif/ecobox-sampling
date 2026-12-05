"""在卫星底图上截全国道路：样式探针 + 出图，改配色时用来对照。
用法: py -3.12 devtools/shot_roads_sat.py [输出名]   （BASE=light 切浅色底图，ZOOM=13 换层级）
"""
import os
import sys

from playwright.sync_api import sync_playwright

import _boot

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
out = sys.argv[1] if len(sys.argv) > 1 else "roads_sat"
base = os.environ.get("BASE", "sat")
zoom = int(os.environ.get("ZOOM", "15"))
center = (-12.695, 30.576)  # Chitambo 乡道最密的一段，全国路网在这里有几十段 track
os.makedirs(".shots", exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": 390, "height": 780}, user_agent=UA,
                       is_mobile=True, has_touch=True,
                       service_workers="block").new_page()
    pg.goto(os.environ.get("SAMPLING_URL", "http://127.0.0.1:8787/"), wait_until="load", timeout=90000)
    pg.wait_for_timeout(2000)
    _boot.as_user(pg, suppress_login=True)
    pg.evaluate("""async (cfg) => {
      await store.set('basemap', cfg.base);
      await store.set('region', ['chitambo']);
      await store.set('layers', Object.assign({}, (await store.get('layers')) || {},
                                             {'grp:nroad': 1, 'grp:roadbold': 1}));
    }""", {"base": base})
    pg.reload(wait_until="load")
    pg.wait_for_timeout(4000)
    pg.evaluate(_boot.SUPPRESS)
    pg.click('nav button[data-pg="pg-map"]')
    pg.wait_for_timeout(1500)
    print("state:", pg.evaluate("""() => ({
      cx: map.cx, cy: map.cy, z: map.z, idx: !!NROAD.idx,
      sheets: NROAD.sheets ? NROAD.sheets.size : 0, sel: REG.sel, base: BASEID})"""))
    pg.evaluate("""(cfg) => { map.centerOn(cfg.ll[0], cfg.ll[1]); map.z = cfg.z; map.draw(); }""",
                {"ll": center, "z": zoom})
    pg.wait_for_timeout(6000)
    for _ in range(15):
        n = pg.evaluate("""() => performance.getEntriesByType('resource')
            .filter(e => e.name.indexOf('World_Imagery') >= 0).length""")
        if n:
            break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(4000)
    print("tiles:", n)
    prob = pg.evaluate("""() => {
      const ctx = document.getElementById('map').getContext('2d');
      const seen = {};
      const d = Object.getOwnPropertyDescriptor(CanvasRenderingContext2D.prototype, 'strokeStyle');
      Object.defineProperty(ctx, 'strokeStyle', {
        set(v) { seen[v] = (seen[v] || 0) + 1; d.set.call(this, v); },
        get() { return d.get.call(this); }
      });
      map.draw();
      return {ver: APP_VER, style: NR_STYLE.unclassified, seen};
    }""")
    print("probe:", prob)
    pg.screenshot(path=".shots/%s.png" % out)
    print("shot:", ".shots/%s.png" % out, pg.evaluate("() => [map.z, NROAD.sheets.size]"))
    b.close()
