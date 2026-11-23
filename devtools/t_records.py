# -*- coding: utf-8 -*-
"""矿点 分类里同步 records.html 的取样记录；照片同时进记录表的媒体库。"""
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
BASE = "https://sampling.ecoboxmine.com"
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-26s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    pg.evaluate("async () => await selectRegion('serenje', true)")
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(2500)

    # 1. records.json 装进页面
    n = pg.evaluate("() => REC.samples.length")
    check("记录条数", n == 40, "%d 条" % n)

    # 2. 记录块在「矿点」组里，不在别处
    in_occ = pg.evaluate("""() => {
      const g = document.getElementById('catv_occ');
      return !!g && g.textContent.includes('取样记录');
    }""")
    check("记录挂在矿点组", in_occ)

    # 3. 默认收起，点开展开全部 40 条
    rows0 = pg.evaluate("() => document.querySelectorAll('#catv_occ [data-rec]').length")
    pg.click('#catv_occ button[data-rectog]')
    pg.wait_for_timeout(900)
    rows = pg.evaluate("() => document.querySelectorAll('#catv_occ [data-rec]').length")
    check("展开列出全部记录", rows0 == 0 and rows == 40, "%d → %d" % (rows0, rows))

    # 4. 缩略图真的能显示（媒体库是公开可读的）
    pg.wait_for_timeout(2500)
    thumb = pg.evaluate("""() => {
      const img = document.querySelector('#catv_occ [data-rec] img');
      return img ? [img.complete, img.naturalWidth] : [false, 0];
    }""")
    check("缩略图能加载", thumb[0] and thumb[1] > 0, "w=%s" % thumb[1])

    # 4b. 按矿区归类，没配名字的也念得出来
    labels = pg.evaluate("""() => [...document.querySelectorAll('#catv_occ div')]
        .filter(d => /· \\d+ 条/.test(d.textContent) && d.children.length === 0)
        .map(d => d.textContent.trim())""")
    joined = " / ".join(labels[1:])
    check("按矿区分组", any("Serenje 1330NW" in x for x in labels) and any("Kalomo South" in x for x in labels), joined)
    check("未配名的矿区可读", any("Chitambo 1230SE" in x for x in labels) and any("未归属" in x for x in labels), joined)

    # 5. 点一行 → 详情弹层，带照片
    first = pg.evaluate("() => document.querySelector('#catv_occ [data-rec]').dataset.rec")
    pg.click('#catv_occ [data-rec]')
    pg.wait_for_timeout(900)
    modal = pg.evaluate("""(sid) => {
      const vis = [...document.querySelectorAll('.modal')].filter(m => m.getBoundingClientRect().width > 0);
      const hit = vis.find(m => m.textContent.includes(sid)) || null;
      if (!hit) return null;
      return {title: (hit.querySelector('h3') || {}).textContent || '',
              imgs: hit.querySelectorAll('img').length};
    }""", first)
    check("点开记录有详情", bool(modal) and first in modal["title"], "%s" % (modal or {}).get("title", ""))
    check("详情里有照片", bool(modal) and modal["imgs"] > 0, "img=%s" % (modal or {}).get("imgs"))
    ro = pg.evaluate("""() => {
      const m = [...document.querySelectorAll('.modal')].filter(x => x.getBoundingClientRect().width > 0).pop();
      return m ? {sync: m.innerText.includes('立即同步这条'),
                  link: [...m.querySelectorAll('a')].some(a => a.href.includes('records.html'))} : null;
    }""")
    check("记录表来的只读", bool(ro) and ro["sync"] is False and ro["link"] is True, "%s" % (ro or {}))
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.remove())")
    pg.wait_for_timeout(400)

    # 6. 记录表入口
    link = pg.evaluate("""() => {
      const a = [...document.querySelectorAll('#catv_occ a')].find(x => x.href.includes('records.html'));
      return a ? a.href : '';
    }""")
    check("有记录表入口", link == "https://ops.ecoboxmine.com/records.html", link)

    # 7. 开关照常（记录块不能挡住图层勾选）
    pg.click('#catv_occ input[data-lay="grp:occs"]')
    pg.wait_for_timeout(600)
    on = pg.evaluate("() => layerOn('grp:occs')")
    check("矿点开关照常", on is False, "on=%s" % on)
    pg.click('#catv_occ input[data-lay="grp:occs"]')
    pg.wait_for_timeout(400)

    # 8. 照片镜到记录表的媒体库（拦下来看请求，不真的写线上）
    hits = []
    pg.route("https://ecobox-media.frankataix.workers.dev/put*", lambda route: (
        hits.append({"url": route.request.url,
                     "tok": route.request.headers.get("x-upload-token", "")}),
        route.fulfill(status=200, content_type="application/json",
                      body='{"ok":true,"key":"photos/T-TEST/01.jpg","url":"https://ecobox-media.frankataix.workers.dev/m/photos/T-TEST/01.jpg"}')))
    res = pg.evaluate("""async () => {
      const blob = new Blob([new Uint8Array([1,2,3])], {type:'image/jpeg'});
      const url = await mirrorPhoto('T-TEST', 0, blob);
      return [url, MEDIA_TOK];
    }""")
    check("照片同时进记录表", bool(hits) and "photos%2FT-TEST%2F01.jpg" in hits[0]["url"],
          hits[0]["url"].split("?")[-1] if hits else "没发请求")
    check("回写媒体地址", res[0].endswith("/m/photos/T-TEST/01.jpg"), res[0])
    check("带上传凭证", bool(hits) and hits[0]["tok"] == res[1], "token=%s" % ("ok" if hits and hits[0]["tok"] else "空"))
    b.close()

print("PASS" if not bad else "FAIL (%d)" % bad)
sys.exit(1 if bad else 0)
