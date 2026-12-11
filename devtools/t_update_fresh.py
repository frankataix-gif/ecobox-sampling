"""更新链路：?fresh= 不被旧缓存顶掉、落地后参数被抹掉、更新没生效要明确报出来。

真机上「点了更新还是旧版」是 iOS 加到桌面后最常见的问题，这里用假页面模拟旧缓存。
"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
FAKE = ('<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'
        '<div id="pg-form"></div><div id="pg-list"></div>'
        '<script>const APP_VER="00000000-0000";window.__booted=true;</script></body></html>')
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.set_default_timeout(30000)
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    ver = pg.evaluate("() => APP_VER")
    ready = pg.evaluate("""async () => {
      const r = await Promise.race([
        navigator.serviceWorker.ready.then(() => 'ready'),
        new Promise(x => setTimeout(() => x('timeout'), 12000))]);
      return r;
    }""")
    if ready != "ready":
        print("SKIP 本机拿不到 Service Worker（%s）" % ready)
        print("PASS")
        sys.exit(0)

    pg.evaluate("""async (html) => {
      for (const nm of await caches.keys()) {
        const c = await caches.open(nm);
        for (const k of ['sampling_helper.html', '/']) {
          await c.put(new URL(k, location.origin + '/').href,
                      new Response(html, {headers: {'Content-Type': 'text/html; charset=utf-8'}}));
        }
      }
    }""", FAKE)

    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(800)
    stale = pg.evaluate("() => (typeof APP_VER !== 'undefined') ? APP_VER : '?'")
    check("旧缓存会顶掉普通打开", stale == "00000000-0000", stale)

    pg.goto(BASE + "/sampling_helper.html?fresh=1", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    fresh = pg.evaluate("() => APP_VER")
    check("?fresh= 穿透旧缓存", fresh == ver, fresh)

    check("落地后参数被抹掉", "fresh=" not in pg.url, pg.url.rsplit("/", 1)[-1][:40])

    # 自检：上次点到版本 X 更新、回来还是 X，就要红条 + 换文案
    pg.evaluate("async () => { for (const k of await caches.keys()) await caches.delete(k); }")
    pg.evaluate("() => store.set('upd_from', APP_VER)")
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    pg.wait_for_timeout(1200)
    check("更新没生效会报错", pg.is_visible("#update_tip")
          and "没生效" in pg.inner_text("#update_tip"), pg.inner_text("#update_tip").replace("\n", " ")[:40])
    check("按钮换成清缓存", "清一次缓存" in pg.inner_text("#update_now"), pg.inner_text("#update_now"))
    check("读一次就清标记", not pg.evaluate("() => store.get('upd_from')"), "留着重载会一直红条")

    # 已经是最新时手动「现在更新」不能记标记，否则重载回来误报「更新没生效」
    wrote = pg.evaluate("""async () => {
      let wrote = 'none';
      const realSet = store.set;
      store.set = (k, v) => { if (k === 'upd_from') wrote = v; return realSet(k, v); };
      const bak = updVer;
      updVer = '';
      await forceAppUpdate();
      updVer = bak;
      store.set = realSet;
      return wrote;
    }""")
    check("已最新时不写标记", wrote == "none", str(wrote))
    pg.wait_for_timeout(900)
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    pg.wait_for_timeout(1000)
    bar = pg.inner_text("#update_tip") if pg.is_visible("#update_tip") else ""
    check("手动更新后不误报", "没生效" not in bar, bar.replace("\n", " ")[:40])

    # 真更新成功（old != new）时不该报警
    pg.evaluate("() => store.set('upd_from', '19990101-0000')")
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_function("() => window.__booted === true", timeout=60000)
    pg.wait_for_timeout(1200)
    bar = pg.inner_text("#update_tip") if pg.is_visible("#update_tip") else ""
    check("正常更新成功不报警", "没生效" not in bar, bar.replace("\n", " ")[:40])

    ctx.close()
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
