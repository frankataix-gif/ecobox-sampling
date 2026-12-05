"""地图第一屏：默认落点、点位计数、点按弹出点位信息。"""
import os
import sys

from _boot import as_user
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, cond, extra=""):
    global bad
    print("  %-34s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True,
                        geolocation={"latitude": -18.15, "longitude": 30.25},
                        permissions=["geolocation"])
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(3000)
    as_user(pg)

    check("无脚本错误", not errs, errs[:1])
    check("首屏是地图", pg.eval_on_selector("#pg-map", "e => !e.classList.contains('hidden')"))

    seeded = pg.evaluate("""async () => {
        const mk = (sid, kind, lat, lon, status) => ({
            sample_id: sid, kind, sample_type: kind === 'marker' ? '' : '岩石',
            marker_type: kind === 'marker' ? '营地' : '', sample_time: '2026-11-15T09:30:00',
            latitude: lat, longitude: lon, altitude: 1150, gps_accuracy: 8,
            assays: [], description: '地图点位自测', remark: '', recorder: '未署名',
            photos: [], status, created_at: '2026-11-15T09:30:00' });
        await S.put(mk('MAP-A1', 'sample', -18.1500, 30.2500, 'synced'));
        await S.put(mk('MAP-B2', 'marker', -18.1530, 30.2540, 'pending'));
        await refreshSampleCache();
        if (!map) await initMap();
        map.z = 15; map.centerOn(-18.1515, 30.2520);
        await new Promise(r => setTimeout(r, 600));
        return { stats: document.getElementById('mapstats').textContent,
                 pts: sampleCache.filter(s => s.latitude != null).length };
    }""")
    print("    mapstats =", seeded["stats"])
    check("点位计数", seeded["pts"] >= 2 and "🔴" in seeded["stats"], seeded["stats"])

    box = pg.eval_on_selector("#map", "e => { const r = e.getBoundingClientRect();"
                                       " return {x: r.left, y: r.top}; }")
    px = pg.evaluate("""() => { const [x, y] = map.toPx(-18.1530, 30.2540);
                                 return {x, y}; }""")
    pg.mouse.click(box["x"] + px["x"], box["y"] + px["y"])
    pg.wait_for_timeout(500)
    popup = pg.eval_on_selector("#mappop", "e => e.classList.contains('hidden') ? '' : e.innerText")
    check("点中标记点弹卡片", "MAP-B2" in popup, popup.replace("\n", " | ")[:80])
    check("卡片有坐标", "30.25400" in popup)
    check("卡片标出待同步", "待同步" in popup)

    pg.click("#pop_close")
    pg.wait_for_timeout(300)
    check("可关闭卡片", pg.eval_on_selector("#mappop", "e => e.classList.contains('hidden')"))

    pg.mouse.click(box["x"] + 20, box["y"] + 700)
    pg.wait_for_timeout(400)
    check("点空白不出卡片", pg.eval_on_selector("#mappop", "e => e.classList.contains('hidden')"))

    pg.evaluate("""async () => { await S.del('MAP-A1'); await S.del('MAP-B2');
                                 await refreshSampleCache(); }""")
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
