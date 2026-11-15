"""手机端真实上传路径测试：在页面里造一条标记点，走 uploadSample 上行，再核对服务端。"""
import json
import os
import sys
import urllib.request
import uuid

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_BASE", "https://sampling.ecoboxmine.com/")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
sid = "CLI-" + uuid.uuid4().hex[:8].upper()


def api(path, method="GET", body=None, token=None):
    req = urllib.request.Request(BASE.rstrip("/") + "/api" + path,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"User-Agent": "Mozilla/5.0",
                                          **({"content-type": "application/json"} if body else {}),
                                          **({"authorization": "Bearer " + token} if token else {})},
                                 method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


before = api("/health")["counts"]
print("服务端记录数（前）:", before)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        user_agent=UA, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    bad = []
    pg.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 400 else None)
    pg.goto(BASE, wait_until="load", timeout=60000)
    pg.wait_for_timeout(3000)

    creds = pg.evaluate("(async()=>{const c=await ensureDevice();return c})()")
    print("设备:", creds.get("device_id"), "| token:", "有" if creds.get("token") else "无")

    res = pg.evaluate("""async (sid) => {
      const rec = {sample_id: sid, sample_type: "营地", kind: "marker",
        sample_time: new Date().toISOString().slice(0,19), latitude: -18.1111, longitude: 30.2222,
        altitude: 1150, gps_accuracy: 12, assays: [], description: "客户端链路自测",
        remark: "", recorder: "未署名", area_id: "", area_name: "", photos: [],
        status: "pending", created_at: new Date().toISOString()};
      await S.put(rec); await refreshSampleCache();
      try { await uploadSample(rec); } catch (e) { return {ok:false, err:String(e&&e.message||e)}; }
      return {ok: rec.status === "synced", status: rec.status, rev: rec.rev, err: rec.sync_err || ""};
    }""", sid)
    print("页面内上传:", res)
    pg.wait_for_timeout(500)
    b.close()

after = api("/health")["counts"]
print("服务端记录数（后）:", after)
print("4xx/5xx 请求:", bad[:5])

ok = bool(res.get("ok")) and after["samples"] == before["samples"] + 1
print("PASS" if ok else "FAIL")

# 收尾：软删除测试记录
if creds.get("token"):
    try:
        req = urllib.request.Request(BASE.rstrip("/") + "/api/sample/" + sid, method="DELETE",
                                     headers={"User-Agent": "Mozilla/5.0",
                                              "authorization": "Bearer " + creds["token"]})
        urllib.request.urlopen(req, timeout=60).read()
        print("已软删除测试记录")
    except Exception as e:
        print("清理失败:", e)
