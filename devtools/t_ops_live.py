"""线上验收：ops.ecoboxmine.com/sampling/ 能否加载、装机、断网冷启动。"""
import asyncio, io, sys
from playwright.async_api import async_playwright

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BASE = "https://ops.ecoboxmine.com/sampling/"
ok = True


def check(c, label, extra=""):
    global ok
    print(("  OK   " if c else "  FAIL ") + label + (f"  [{extra}]" if extra else ""))
    ok &= bool(c)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 390, "height": 844})
        pg = await ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))

        r = await pg.goto(BASE + "sampling_helper.html", wait_until="load")
        check(r.status == 200, "页面 200", r.status)
        await pg.wait_for_timeout(2500)
        check(await pg.evaluate("window.__booted===true"), "boot 完成")
        check(await pg.locator("#pg-form").count() == 1, "记录页渲染")
        ver = await pg.evaluate(" (typeof APP_VER!=='undefined')?APP_VER:'' ")
        check(bool(ver), "版本号读得到", ver)

        scope = await pg.evaluate("""async()=>{
          const reg=await navigator.serviceWorker.getRegistration();
          return reg?{scope:reg.scope,state:(reg.active||{}).state||''}:null}""")
        check(scope and scope["scope"].endswith("/sampling/"), "SW 作用域在 /sampling/",
              scope and scope["scope"])
        check(scope and scope["state"] == "activated", "SW 已激活", scope and scope["state"])

        await pg.evaluate("cacheAllNow(true)")
        await pg.wait_for_timeout(2500)
        st = await pg.evaluate("offState()")
        check(st["bytes"] > 20000, "页面本体已写入缓存", f'{st["bytes"]} B')

        await ctx.set_offline(True)
        await pg.reload(wait_until="load")
        await pg.wait_for_timeout(1500)
        check(await pg.locator("#pg-form").count() == 1, "断网冷启动仍能进主页面")
        await pg.goto(BASE + "sampling_history.html", wait_until="load")
        await pg.wait_for_timeout(1500)
        check(await pg.locator("#hstat").count() == 1, "断网能进历史页")
        await ctx.set_offline(False)

        # 清单与图标
        for rel in ("manifest.json", "icon-192.png", "sampling_sw.js"):
            rr = await ctx.request.get(BASE + rel)
            check(rr.status == 200, f"{rel} 可访问", rr.status)

        await b.close()
        check(not errs, "无页面错误", errs[:2])
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


asyncio.run(main())
