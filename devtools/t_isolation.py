"""隔离后的健康检查：取样在 ecobox-sampling，工作台仍在 ecobox-ops。"""
import json
import os
import urllib.error
import urllib.request

UA = {"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"}


def get(url, headers=None):
    h = dict(UA)
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


ok = True


def check(cond, label, extra=""):
    global ok
    print(("  OK   " if cond else "  FAIL ") + label + ("  [" + str(extra) + "]" if extra else ""))
    ok = ok and cond


print("取样（应全部由 ecobox-sampling 服务）：")
for u in ("https://ops.ecoboxmine.com/sampling/",
          "https://ops.ecoboxmine.com/sampling/sampling_helper.html",
          "https://ops.ecoboxmine.com/sampling/_health",
          "https://ops.ecoboxmine.com/sampling/geo_packs/index.json",
          "https://ops.ecoboxmine.com/sampling/icon-512.png"):
    s, h, b = get(u)
    check(s == 200 and h.get("x-served-by") == "ecobox-sampling", u.rsplit("/", 1)[-1],
          "%s %s" % (s, h.get("x-served-by")))
s, h, b = get("https://ops.ecoboxmine.com/sampling/_health")
check(s == 200 and json.loads(b).get("ok") is True, "_health 报文", b[:120])

print("取样 404 / 方法限制：")
s, _, _ = get("https://ops.ecoboxmine.com/sampling/nope.txt")
check(s == 404, "不存在的文件 404", s)
s, _, _ = get("https://ops.ecoboxmine.com/sampling/version.txt", {"range": "bytes=0-2"})
check(s in (200, 206), "version.txt 正常", s)

print("工作台（必须仍由 ecobox-ops 服务，且未被改动）：")
s, h, b = get("https://ops.ecoboxmine.com/")
check(s == 200 and h.get("x-served-by") != "ecobox-sampling", "工作台首页 200", s)
check(b"__OPS_PAGE__" not in b and len(b) > 500, "返回的是工作台页面", len(b))
s, h, b = get("https://ops.ecoboxmine.com/api/ping")
check(s != 404, "/api/* 仍由工作台处理", s)
s, h, b = get("https://ops.ecoboxmine.com/api/__watch")
check(s == 401, "/api/* 走工作台登录闸门（不是被取样路由抢走）", s)

tok = os.environ["CLOUDFLARE_API_TOKEN"]
acc = "dff446b2b98a38ac2b82263e3ff14da9"
r = urllib.request.Request(
    "https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts/ecobox-ops/versions" % acc,
    headers={"Authorization": "Bearer " + tok})
v = json.loads(urllib.request.urlopen(r, timeout=60).read())["result"]["items"][0]
print("  ecobox-ops 最新版本：%s @ %s" % (v["number"], v["metadata"]["created_on"]))

print("\n" + ("PASS" if ok else "FAIL"))
