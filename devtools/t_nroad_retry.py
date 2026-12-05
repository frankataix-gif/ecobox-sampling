"""全国路网首拉失败后必须能自愈：_major 大文件在弱网下超时，不能把整层永久卡死。

用例：把目标文件一直拦到人为放行，确认这期间图层确实是空的、且给了失败提示；
放行后只靠用户拖动/缩放（不刷新页面）就要自己补回来。

用法：py -3.12 devtools/t_nroad_retry.py [URL]
默认打线上；本地先 `py -3.12 -m http.server 8765` 再传 http://127.0.0.1:8765/sampling_helper.html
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


def nudge(pg, n=3):
    """模拟用户拖动/缩放，每次绘制都会尝试重试。"""
    for i in range(n):
        pg.evaluate("""([z,lo,la]) => { map.z=z; map.cx=lon2x(lo,12); map.cy=lat2y(la,12); map.draw() }""",
                    [6.5, 27.8, -13.2 + i * 0.05])
        pg.wait_for_timeout(2500)


def run_case(p, label, block_match, probe, min_ok):
    """block_match 一直拦到放行为止；放行后靠拖动触发重试，不刷新页面。"""
    b = p.chromium.launch()
    # SW 会绕过 page.route，测试必须关掉它，否则拦不住
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    net = {"open": False}

    def route(r):
        if block_match in r.request.url and not net["open"]:
            r.abort()
        else:
            r.continue_()

    pg.route("**/*", route)
    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(6000)
    pg.evaluate("() => { const m=$('loginmodal'); if(m) m.classList.add('hidden') }")
    pg.evaluate("""() => document.querySelector('nav button[data-pg="pg-map"]')?.click()""")
    nudge(pg, 3)  # 至少走过一轮重试冷却

    blocked = pg.evaluate(probe)
    check(label + "·拦着时没有数据", blocked["val"] == 0, blocked)
    check(label + "·给出失败提示", bool(blocked.get("err")), blocked.get("err"))

    net["open"] = True  # 网络恢复，用户继续看图
    nudge(pg, 4)

    after = pg.evaluate(probe)
    check(label + "·恢复后自愈", after["val"] >= min_ok, after)
    check(label + "·无 JS 异常", not errs, errs[:2])
    b.close()


def run_poison_case(p):
    """设备上缓存过坏响应（HTML 当 JSON）时，必须靠网络纠正，而不是永久坏掉。"""
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)  # 这里要真开 SW
    pg = ctx.new_page()
    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(6000)
    pg.evaluate("() => { const m=$('loginmodal'); if(m) m.classList.add('hidden') }")

    # 模拟历史上被写坏的缓存 + 清掉本地 kv，逼它必须走 SW 那条路
    poisoned = pg.evaluate("""async () => {
        for (const k of await caches.keys()) {
          const c = await caches.open(k);
          await c.put(location.origin + '/roads_national/_major.json',
            new Response('<html>404 not found</html>', {status: 200,
              headers: {'Content-Type': 'text/html'}}));
        }
        const d = await idb();
        await new Promise(r => { const t = d.transaction('kv','readwrite');
          t.objectStore('kv').delete('nroad_major'); t.oncomplete = r; });
        return (await caches.keys()).length;
      }""")
    check("投毒坏缓存已写入", poisoned > 0, poisoned)

    pg.reload(wait_until="load")
    pg.wait_for_timeout(7000)
    pg.evaluate("() => { const m=$('loginmodal'); if(m) m.classList.add('hidden') }")
    pg.evaluate("""() => document.querySelector('nav button[data-pg="pg-map"]')?.click()""")
    pg.wait_for_timeout(2000)
    pg.evaluate("() => { map.z=6.5; map.cx=lon2x(27.8,12); map.cy=lat2y(-13.2,12); map.draw() }")
    pg.wait_for_timeout(4000)

    after = pg.evaluate("() => ({major: NROAD.major ? NROAD.major.length : 0, err: NROAD.err || ''})")
    check("坏缓存能被纠正", after["major"] > 5000, after)
    b.close()


with sync_playwright() as p:
    MAJOR = "() => ({val: NROAD.major ? NROAD.major.length : 0, err: NROAD.err || ''})"
    INDEX = "() => ({val: NROAD.idx ? Object.keys(NROAD.idx.sheets).length : 0, err: NROAD.err || ''})"
    run_case(p, "骨架失败", "_major.json", MAJOR, 5000)
    run_case(p, "清单失败", "_index.json", INDEX, 300)
    run_poison_case(p)

print("PASS 路网自愈" if bad == 0 else "FAIL %d 项" % bad)
sys.exit(0 if bad == 0 else 1)
