"""线上截图：ops 子路径的取样页（手机尺寸）。"""
import asyncio, io, sys, os
from playwright.async_api import async_playwright

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")
os.makedirs(OUT, exist_ok=True)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        pg = await ctx.new_page()
        await pg.goto("https://ops.ecoboxmine.com/sampling/sampling_helper.html", wait_until="load")
        await pg.wait_for_timeout(2500)
        await pg.screenshot(path=os.path.join(OUT, "ops_sampling.png"))
        print("saved", os.path.join(OUT, "ops_sampling.png"))
        await b.close()


asyncio.run(main())
