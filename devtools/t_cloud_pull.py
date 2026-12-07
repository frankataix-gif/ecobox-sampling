# -*- coding: utf-8 -*-
"""下行同步：一台设备传上去的记录，另一台设备（干净的浏览器）能自动/手动拉回来。"""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
STAMP = time.strftime("%H%M%S")
SID = "T-PULL-%s" % STAMP
SID2 = "T-PULLKEEP-%s" % STAMP

bad = []


def check(name, ok, extra=""):
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad.append(name)


UPLOAD = """async ({sid, desc}) => {
  const c = await store.get("device_creds");
  if (!c || !c.token) return {error: "no_token"};
  const cv = document.createElement("canvas");
  cv.width = 8; cv.height = 8;
  cv.getContext("2d").fillRect(0, 0, 8, 8);
  const blob = await new Promise(r => cv.toBlob(r, "image/jpeg", 0.7));
  const pr = await fetch(location.origin + "/api/photo/" + encodeURIComponent(sid) + "/1", {
    method: "PUT",
    headers: {"Authorization": "Bearer " + c.token, "Content-Type": "image/jpeg",
              "X-Photo-Name": "t.jpg", "X-Photo-Kind": "field"},
    body: blob});
  const pj = await pr.json().catch(() => ({}));
  if (!pr.ok || !pj.ok) return {error: "photo " + JSON.stringify(pj)};
  const r = await fetch(location.origin + "/api/sync", {
    method: "POST",
    headers: {"Content-Type": "application/json", "Authorization": "Bearer " + c.token},
    body: JSON.stringify({samples: [{
      sample_id: sid, latitude: -13.5, longitude: 28.2,
      recorded_at: "2026-11-20T08:00:00.000Z", sample_time: "2026-11-20 10:00:00",
      kind: "sample", description: desc, recorder: "自动测试",
      photos: [{idx: 1, key: pj.key, size: pj.size, name: "t.jpg", kind: "field"}],
    }]})});
  const j = await r.json().catch(() => ({}));
  return {ok: r.ok, status: (j.samples || [{}])[0], key: pj.key};
}"""

LOCAL = """async (sid) => {
  const all = await S.all();
  const s = all.find(x => x.sample_id === sid);
  return s ? {desc: s.description, status: s.status, rev: s.rev,
              photos: (s.photos || []).map(p => p.url || ""), n: all.length} : null;
}"""

with sync_playwright() as p:
    br = p.chromium.launch()

    # --- 设备 A：像手机一样采集两条 ---
    actx = br.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                          is_mobile=True, has_touch=True)
    a = actx.new_page()
    a.goto(URL, wait_until="load", timeout=60000)
    a.wait_for_timeout(4000)
    up1 = a.evaluate(UPLOAD, {"sid": SID, "desc": "云端来的记录"})
    up2 = a.evaluate(UPLOAD, {"sid": SID2, "desc": "云端版本"})
    check("设备 A 上传成功", bool(up1.get("ok") and up2.get("ok")), json.dumps(up1)[:90])

    cost = a.evaluate("""async () => {
      const c = await store.get("device_creds");
      const t = performance.now();
      const r = await fetch(location.origin + "/api/samples?since=&limit=200",
                            {headers: {Authorization: "Bearer " + c.token}});
      const j = await r.json().catch(() => ({}));
      return {ms: Math.round(performance.now() - t), n: (j.items || []).length};
    }""")
    # 一页 200 条曾经因为逐条查照片（N+1）要 30 秒以上，手机上看起来就是同步卡死
    check("拉一页 200 条在 8 秒内", cost["ms"] < 8000, "%d ms / %d 条" % (cost["ms"], cost["n"]))

    # --- 设备 B：全新浏览器，只等它自己同步 ---
    bctx = br.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                          is_mobile=True, has_touch=True)
    bp = bctx.new_page()
    errs = []
    bp.on("pageerror", lambda e: errs.append(str(e)))
    bp.goto(URL, wait_until="load", timeout=60000)
    auto = True
    deadline = time.time() + 45
    while time.time() < deadline:
        if bp.evaluate("async () => (await S.all()).some(s => s.sample_id === '%s')" % SID):
            break
        bp.wait_for_timeout(800)
    else:
        auto = False
    check("开机自己就拉回来了", auto)
    # 等开机那轮上传跑完，免得下面的操作被顺手传上去
    end = time.time() + 25
    while time.time() < end:
        if bp.evaluate("async () => (await S.all()).filter(s => s.status !== 'synced').length") == 0:
            break
        bp.wait_for_timeout(600)

    got = bp.evaluate(LOCAL, SID) or {}
    check("别人传的字段照原样落地", got.get("desc") == "云端来的记录" and got.get("status") == "synced",
          json.dumps(got, ensure_ascii=False)[:80])
    check("照片只存地址不存 blob", any(u.startswith("/api/photo/") for u in got.get("photos", [])),
          "; ".join(got.get("photos", [])))

    img = bp.evaluate("""async (sid) => {
      const r = await fetch("/api/photo/" + encodeURIComponent(sid) + "/1");
      const b = await r.blob();
      return {ok: r.ok, type: b.type, size: b.size};
    }""", SID)
    check("照片能直接打开", img["ok"] and img["size"] > 0, json.dumps(img))

    # 本机改了没传 + 云端又更新一版：本机改动必须保住
    bp.evaluate("""async (sid) => {
      const all = await S.all(); const s = all.find(x => x.sample_id === sid);
      s.status = "pending"; s.description = "本机改动";
      await S.put(s); await refreshSampleCache();
    }""", SID2)
    a.evaluate(UPLOAD, {"sid": SID2, "desc": "云端版本二"})
    keptRun = bp.evaluate("async () => await pullCloud({quiet:true})")
    kept = bp.evaluate(LOCAL, SID2) or {}
    check("本机未上传的改动不被覆盖",
          kept.get("desc") == "本机改动" and kept.get("status") == "pending",
          json.dumps(kept, ensure_ascii=False)[:70] + " " + json.dumps(keptRun))

    again = bp.evaluate("async () => await pullCloud({quiet:true})")
    check("重复拉取不重复插入", again.get("add") == 0 and again.get("upd") == 0, json.dumps(again))

    # --- 云端删除，本地跟着消失 ---
    killed = a.evaluate("""async (sid) => {
      const c = await store.get("device_creds");
      const r = await fetch("/api/sample/" + encodeURIComponent(sid),
        {method: "DELETE", headers: {"Authorization": "Bearer " + c.token}});
      return {ok: r.ok, body: await r.json().catch(() => ({}))};
    }""", SID)
    check("设备 A 能删自己的记录", bool(killed.get("ok")), json.dumps(killed)[:90])

    bp.evaluate("async () => await pullCloud({quiet:true})")
    check("云端删了本地也跟着删", bp.evaluate(LOCAL, SID) is None)
    # 第二条只为了验证「本机未上传的改动不被覆盖」，验完就删，别在线上越堆越多
    a.evaluate("""async (sid) => {
      const c = await store.get("device_creds");
      await fetch("/api/sample/" + encodeURIComponent(sid),
        {method: "DELETE", headers: {"Authorization": "Bearer " + c.token}});
    }""", SID2)
    check("测试记录已清理", bp.evaluate("""async (sid) => {
      await pullCloud({quiet:true});
      return (await S.all()).every(s => s.sample_id !== sid);
    }""", SID2))
    check("没有脚本报错", not errs, "; ".join(errs[:2]))

    # ops 入口（/sampling/api）的照片地址必须带自己的前缀，否则会打到工作台
    tok = a.evaluate("async () => (await store.get('device_creds')).token")
    r = actx.request.get("https://ops.ecoboxmine.com/sampling/api/samples?since=&limit=6",
                         headers={"Authorization": "Bearer " + tok})
    j = r.json()
    urls = [ph.get("url") for it in (j.get("items") or []) for ph in (it.get("photos") or [])]
    check("ops 入口的照片地址带前缀",
          bool(urls) and all(u.startswith("/sampling/api/photo/") for u in urls), str(urls[:2]))
    if urls:
        rr = actx.request.get("https://ops.ecoboxmine.com" + urls[0])
        check("ops 入口的照片能打开", rr.status == 200 and len(rr.body()) > 0, rr.status)

    a.evaluate("""async (sid) => {
      const c = await store.get("device_creds");
      await fetch("/api/sample/" + encodeURIComponent(sid),
        {method: "DELETE", headers: {"Authorization": "Bearer " + c.token}});
    }""", SID2)
    br.close()

print("PASS" if not bad else "FAIL (%d)" % len(bad))
sys.exit(1 if bad else 0)
