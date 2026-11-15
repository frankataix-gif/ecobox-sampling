"""取样上行接口端到端测试（打线上，测试数据用完即软删除）。"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_BASE", "https://sampling.ecoboxmine.com/").rstrip("/")
_u = urllib.parse.urlsplit(BASE)
API = "%s://%s%s/api" % (_u.scheme, _u.netloc, _u.path.rstrip("/"))
ok = True


def call(method, path, body=None, headers=None, raw=False):
    h = {"user-agent": "Mozilla/5.0 ecobox-test"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = body if raw else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def check(cond, label, extra=""):
    global ok
    ok = ok and cond
    print(("  OK   " if cond else "  FAIL ") + label + ("  [" + str(extra) + "]" if extra else ""))


print("1. 健康检查 + 建表")
st, j = call("GET", "/health")
check(st == 200 and j.get("ok"), "health 200", st)
check(isinstance(j.get("counts"), dict), "表已就绪", j.get("counts"))

print("2. 设备注册（无登录）")
dev = "devtest-" + uuid.uuid4().hex[:12]
st, j = call("POST", "/device", {"device_id": dev, "label": "自动化测试"})
check(st == 200 and j.get("token"), "拿到 token", st)
token = j.get("token", "")
auth = {"authorization": "Bearer " + token}

st, j = call("POST", "/device", {"device_id": dev})
check(st == 409, "重复注册被拒", st)

print("3. 未带令牌必须 401")
st, j = call("POST", "/sync", {"samples": []})
check(st == 401, "无令牌 401", st)

print("4. 上送一条记录")
sid = "TEST-" + uuid.uuid4().hex[:8].upper()
sample = {
    "sample_id": sid, "sample_type": "探槽", "sample_time": "2026-11-15T09:30:00+02:00",
    "kind": "sample", "latitude": -18.123456, "longitude": 30.654321, "altitude": 1200,
    "gps_accuracy": 8, "assays": [{"element": "Au", "value": "0.5", "unit": "g/t"}],
    "description": "接口自测", "remark": "auto", "recorder": "测试机",
    "area_id": "test", "area_name": "自测区", "created_at": "2026-11-15T09:31:00Z",
}
st, j = call("POST", "/sync", {"samples": [sample]}, auth)
res = (j.get("samples") or [{}])[0]
check(st == 200 and res.get("ok"), "同步成功", j)

print("5. 重复同步（幂等，不产生新记录）")
before = call("GET", "/health")[1].get("counts", {}).get("samples")
st2, j2 = call("POST", "/sync", {"samples": [sample]}, auth)
res2 = (j2.get("samples") or [{}])[0]
check(res2.get("ok") and res2.get("rev") == res.get("rev", 0) + 1, "rev 递增而非新建", res2)
after = call("GET", "/health")[1].get("counts", {}).get("samples")
check(before == after, "总条数不变", "%s -> %s" % (before, after))

print("6. 照片上传")
png = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6360000002000100ffff03000006000557bfabd40000000049454e44ae426082")
st, j = call("PUT", "/photo/%s/1" % sid, png,
             {**auth, "content-type": "image/png", "x-photo-name": "t.png"}, raw=True)
check(st == 200 and j.get("size") == len(png), "照片落库", j)
st, j = call("GET", "/_nope")
photo_url = None
st, j2 = call("POST", "/sync", {"samples": [{**sample, "photos": [
    {"idx": 1, "key": "sampling/photos/%s/01.jpg" % sid, "size": len(png), "name": "t.png"}]}]}, auth)
check(st == 200, "带照片元数据再同步", j2)

print("7. GPS 不可修改")
bad = dict(sample)
bad["latitude"] = -18.999999
st, j = call("POST", "/sync", {"samples": [bad]}, auth)
err = (j.get("samples") or [{}])[0].get("error")
check(err == "immutable_gps", "改坐标被拒", err)

print("8. 采样时间不可修改")
bad2 = dict(sample)
bad2["sample_time"] = "2026-11-16T09:30:00+02:00"
st, j = call("POST", "/sync", {"samples": [bad2]}, auth)
check((j.get("samples") or [{}])[0].get("error") == "immutable_time", "改时间被拒")

print("9. 行程 + 轨迹点")
trip = {"trip_id": "TRIP-" + sid, "started_at": "2026-11-15T08:00:00Z",
        "ended_at": "2026-11-15T12:00:00Z",
        "points": [{"lat": -18.12, "lon": 30.65, "ts": "2026-11-15T08:00:00Z"},
                   {"lat": -18.13, "lon": 30.66, "ts": "2026-11-15T08:10:00Z"}]}
st, j = call("POST", "/sync", {"trips": [trip]}, auth)
check(st == 200 and (j.get("trips") or [{}])[0].get("ok"), "行程入库", j.get("trips"))

print("10. 收尾（软删除测试记录）")
st, j = call("DELETE", "/sample/" + sid, headers=auth)
check(st == 200 and j.get("deleted"), "软删除成功", j)

print("\n" + ("PASS" if ok else "FAIL"))
