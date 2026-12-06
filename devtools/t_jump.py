# -*- coding: utf-8 -*-
"""地质页「定位到取样点 / 定位到矿证范围」：冷启动（地图还没建）也必须能用，
且真机 GPS 迟到几秒也不能把视野拽回去。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
# 卢萨卡，离矿区几百公里；3 秒后才回调，模拟真机 GPS 比点按慢
SLOW_GPS = """
navigator.geolocation.getCurrentPosition = (ok) => setTimeout(() => ok({
  coords: {latitude: -15.4167, longitude: 28.2833, accuracy: 10, altitude: null,
           altitudeAccuracy: null, heading: null, speed: null},
  timestamp: Date.now()}), 3000);
"""
bad = 0


def check(name, cond, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        bad += 1


with sync_playwright() as p:
    br = p.chromium.launch()
    ctx = br.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                         is_mobile=True, has_touch=True, service_workers="block")
    ctx.add_init_script(SLOW_GPS)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(2500)
    as_user(pg)
    # 冷启动就停在地质页：地图对象还没建，最容易暴露「定位没反应」
    pg.evaluate("async () => { await store.set('cur_page', 'pg-geo'); await store.set('start_map', 0) }")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(3000)
    pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")

    check("冷启动停在地质页", pg.evaluate("() => !document.getElementById('pg-geo').classList.contains('hidden')"))
    check("地图确实还没建", pg.evaluate("() => map === null"))

    for jump, key, label in (("lic", "grp:lic", "矿证"), ("samp", "grp:samp", "取样点")):
        pg.click('nav button[data-pg="pg-geo"]')
        pg.wait_for_timeout(1200)
        pg.click('[data-jump="%s"]' % jump)
        pg.wait_for_timeout(1200)
        check("%s 切到地图" % label,
              pg.evaluate("() => !document.getElementById('pg-map').classList.contains('hidden')"))
        check("%s 建好地图" % label, pg.evaluate("() => !!(map && map.cx)"))
        moved = pg.evaluate("() => [map.z, map.cx, map.cy]")
        check("%s 缩放到要素" % label, moved[0] <= 12, "z=%s" % moved[0])
        check("%s 图层已打开" % label, pg.evaluate("(k) => layerOn(k)", key))
        pg.wait_for_timeout(3000)   # 慢 GPS 这时才回来
        still = pg.evaluate("() => [map.z, map.cx, map.cy]")
        check("%s 视野没被 GPS 拽走" % label, still == moved,
              "%s -> %s" % (moved, still))

    check("全程无脚本错误", not errs, errs[:1])
    br.close()

print("PASS" if not bad else "FAIL %d" % bad)
sys.exit(1 if bad else 0)
