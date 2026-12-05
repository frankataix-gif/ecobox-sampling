"""全国道路层：分片按视野加载、低缩放只用骨架、开关生效、离线不炸。

用法：py -3.12 devtools/t_nroad.py [URL]
默认打线上；本地先 `py -3.12 -m http.server 8765` 再传 http://localhost:8765/
"""
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = sys.argv[1] if len(sys.argv) > 1 else "https://sampling.ecoboxmine.com/"
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def detach(pg):
    pg.evaluate("() => { const m = $('loginmodal'); if (m) m.classList.add('hidden') }")


def goto_xy(pg, z, lon, lat):
    pg.evaluate("""([z, lon, lat]) => {
        map.z = z; map.cx = lon2x(lon, 12); map.cy = lat2y(lat, 12); map.draw();
    }""", [z, lon, lat])


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(5000)
    detach(pg)
    pg.evaluate("""() => document.querySelector('nav button[data-pg="pg-map"]')?.click()""")
    pg.wait_for_timeout(1500)

    # 1. 清单与骨架就位
    st = pg.evaluate("() => ({idx: !!NROAD.idx, sheets: NROAD.idx ? Object.keys(NROAD.idx.sheets).length : 0,"
                     " major: NROAD.major ? NROAD.major.length : 0})")
    check("图幅清单已加载", st["idx"] and st["sheets"] == 322, st)
    check("骨架路段已加载", st["major"] > 5000, "%d 段" % st["major"])

    # 2. 低缩放不该拉分片（全国视图只靠骨架）
    goto_xy(pg, 6.5, 27.8, -13.2)
    pg.wait_for_timeout(1500)
    # 清空按钮已移除（路网随 App 落地），这里直接清内存态，模拟"刚装好骨架、还没补分片"
    pg.evaluate("""() => { NROAD.sheets.clear(); NROAD.q.length = 0; NROAD.inflight.clear();
        NROAD.segs = (NROAD.major || []).length; }""")
    pg.wait_for_timeout(3000)
    low = pg.evaluate("() => ({sheets: NROAD.sheets.size, queue: NROAD.q.length, segs: NROAD.segs})")
    check("低缩放不下载分片", low["sheets"] == 0 and low["queue"] == 0, low)
    check("低缩放仍有骨架可画", low["segs"] == st["major"], low["segs"])

    # 3. 放大到 Serenje 才补图幅，且只补视野附近
    goto_xy(pg, 12.5, 30.25, -13.15)
    pg.wait_for_timeout(6000)
    mid = pg.evaluate("() => ({sheets: NROAD.sheets.size, keys: [...NROAD.sheets.keys()], segs: NROAD.segs})")
    check("放大后按需加载图幅", 0 < mid["sheets"] <= 12, mid["keys"])
    check("Serenje 所在 1330NW 已加载", "1330NW" in mid["keys"], mid["keys"])
    check("路段数随之增加", mid["segs"] > st["major"], mid["segs"])

    # 4. 关闭图层后不再绘制（计数为 0 段）
    pg.evaluate("async () => { await setLayer('grp:nroad', false) }")
    pg.wait_for_timeout(1200)
    check("关闭后图层状态为关", pg.evaluate("() => layerOn('grp:nroad')") is False)
    pg.evaluate("async () => { await setLayer('grp:nroad', true) }")
    pg.wait_for_timeout(1200)

    # 5. 离线：全国路网随 App 落盘，离线也应能出片，且不炸
    ctx.set_offline(True)
    goto_xy(pg, 12.5, 28.30, -15.40)
    pg.wait_for_timeout(3000)
    off = pg.evaluate("() => ({fail: NROAD.fail.size, sheets: NROAD.sheets.size})")
    check("离线不抛异常", not errs, errs[:2])
    check("离线只标记失败不做重试风暴", off["fail"] <= 12, off)
    check("离线靠本机缓存照样出片", off["sheets"] >= 1, off)
    ctx.set_offline(False)

    # 6. 回到线上：失败清单清空，重试不风暴
    pg.wait_for_timeout(500)
    pg.evaluate("() => dispatchEvent(new Event('online'))")
    pg.wait_for_timeout(6000)
    back = pg.evaluate("() => ({fail: NROAD.fail.size, sheets: NROAD.sheets.size})")
    check("联网后失败清单清空", back["fail"] == 0, back)
    check("联网后分片数不回退", back["sheets"] >= off["sheets"], back)

    print("FAIL %d" % bad if bad else "PASS 全国道路层")
    b.close()
    sys.exit(1 if bad else 0)
