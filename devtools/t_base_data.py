"""基础数据（全国路网）随 App 装好就落到本机，且换版本不能被清掉。"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

import _boot

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
URL = os.environ.get("SAMPLING_URL", "http://127.0.0.1:8787/")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


COUNT = r"""async () => {
  const out = {};
  for (const n of await caches.keys()) {
    const c = await caches.open(n);
    const ks = await c.keys();
    out[n] = ks.filter(r => /roads_national\/[^_\/][^\/]*\.json$/.test(new URL(r.url).pathname)).length;
  }
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(URL, wait_until="load", timeout=60000)
    pg.wait_for_timeout(2500)
    _boot.as_user(pg, suppress_login=True)

    # 1. 服务端脚本本身是正常中文（旧的离线页文案是乱码）
    sw = pg.evaluate("async () => (await (await fetch('sampling_sw.js', {cache:'no-store'})).text())")
    check("SW 文案不乱码", "还没存好离线副本" in sw and "閲" not in sw)
    check("SW 有独立数据缓存", 'sampling-data' in sw)

    # 2. 地质页：没有「清空」，有补齐入口，说明随 App 装（路网 + 底图在「全国数据」档）
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(1500)
    pg.evaluate("() => geoTab('national')")
    pg.wait_for_timeout(1500)
    texts = pg.eval_on_selector_all("#geo_page button", "els => els.map(e => e.textContent.trim())")
    check("不再有「清空」按钮", not any(t == "清空" for t in texts), " | ".join(texts)[:60])
    check("有补齐入口或已补全",
          any("补齐" in t for t in texts) or "已存本机" in pg.inner_text("#geo_page"))
    hint = pg.inner_text("#geo_page")
    check("说明写明随 App 装", "随 App " in hint)

    # 3. 装好后台自动补：等片数涨起来
    first = 0
    deadline = time.time() + 90
    while time.time() < deadline:
        st = pg.evaluate(COUNT)
        first = st.get("sampling-data", 0)
        if first >= 40:
            break
        pg.wait_for_timeout(2000)
    check("基础数据自动落到本机", first >= 40, "sampling-data=%d 片" % first)
    check("数据不写进版本缓存",
          all(v == 0 for k, v in pg.evaluate(COUNT).items() if k != "sampling-data"),
          str(pg.evaluate(COUNT)))

    # 4. 状态句按本机缓存说真话：补完了说「已存」，还在后台补就说「正在补 x/y」，两种都算真话
    pg.wait_for_timeout(1000)
    status = pg.inner_text("#geo_page")
    check("状态句显示已存片数",
          ("片" in status and ("已存" in status or "正在补" in status)) or "已存本机" in status,
          [l for l in status.splitlines() if "片" in l][:1])

    # 4b. 补全后不该再留一个按不动的「补齐」按钮，也不该重复报同一组数字
    for _ in range(60):
        if "已存本机" in pg.inner_text("#geo_page"):
            break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(800)
    full_txt = pg.inner_text("#geo_page")
    full_btns = pg.eval_on_selector_all("#geo_page button", "els => els.map(e => e.textContent.trim())")
    check("补全后隐藏补齐按钮", not any("补齐" in t for t in full_btns), " | ".join(full_btns)[:50])
    check("补全后只说一次 322", full_txt.count("322") <= 1,
          [l for l in full_txt.splitlines() if "322" in l])

    # 5. 模拟升级：清掉所有版本缓存（等价于发新版后 activate 的行为），数据要留下
    before = pg.evaluate(COUNT).get("sampling-data", 0)
    pg.evaluate("""async () => {
      for (const n of await caches.keys()) if (/^sampling-v\\d+$/.test(n)) await caches.delete(n);
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(4000)
    after = pg.evaluate(COUNT).get("sampling-data", 0)
    check("清版本缓存后路网还在", after >= before and after >= 40, "%d -> %d 片" % (before, after))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
