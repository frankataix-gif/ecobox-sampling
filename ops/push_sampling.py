"""把野外取样 App 推到 ops.ecoboxmine.com/sampling/（Cloudflare，不经过 GitHub）。

做两件事：
1. 把页面/图标/离线地图等静态文件传进 R2（PHOTOS 桶的 sampling/ 前缀）
2. 重新构建并上传 ecobox-ops Worker（只换代码，D1 结构、数据、密钥都不动）

用法（token 走环境变量或参数）：
    $env:CLOUDFLARE_API_TOKEN = "..."   ;  py -3.12 ops/push_sampling.py
    py -3.12 ops/push_sampling.py --files-only   只传文件
    py -3.12 ops/push_sampling.py --code-only    只更新 Worker 代码
"""
import io
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request
import uuid

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # ecobox-sampling/
OPS = os.path.join(ROOT, "ops")
API = "https://api.cloudflare.com/client/v4"
WORKER = "ecobox-ops"
BUCKET = "ecobox-finance"
PREFIX = "sampling/"
BASE_URL = "https://ops.ecoboxmine.com/sampling/"
TOKEN = os.environ.get("CLOUDFLARE_OPS_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or ""
ACCOUNT = os.environ.get("CF_ACCOUNT_ID", "")

FILES = [
    "sampling_helper.html", "sampling_history.html", "licences.html", "sampling_sw.js",
    "manifest.json", "version.txt", "clear.html", "index.html",
    "areas.json", "licences.json", "samples.json",
    "icon-192.png", "icon-512.png", "icon-maskable-512.png", "icon.svg",
    "apple-touch-icon.png", "geo_1230se.jpg",
]
DIRS = ["geo", "geo_packs"]

TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".txt": "text/plain; charset=utf-8",
    ".geojson": "application/geo+json", ".png": "image/png", ".jpg": "image/jpeg",
    ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json",
}


def call(method, path, body=None, raw=None, ctype=None, timeout=300, tries=3):
    headers = {"Authorization": "Bearer " + TOKEN}
    data = None
    if raw is not None:
        data = raw
        headers["content-type"] = ctype or "application/octet-stream"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["content-type"] = "application/json"
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                txt = r.read().decode("utf-8", "replace")
                return json.loads(txt) if txt.strip().startswith("{") else {"raw": txt}
        except urllib.error.HTTPError as e:
            raise SystemExit("HTTP %s %s %s\n%s" % (e.code, method, path, e.read().decode("utf-8", "replace")[:500]))
        except (socket.timeout, TimeoutError, urllib.error.URLError) as e:
            if attempt == tries - 1:
                raise SystemExit("网络超时：%s %s（%s）" % (method, path, e))
            print("  … 超时重试 %d/%d：%s" % (attempt + 1, tries - 1, path[-60:]))
            time.sleep(2 * (attempt + 1))


def account_id():
    global ACCOUNT
    if not ACCOUNT:
        ACCOUNT = call("GET", "/accounts")["result"][0]["id"]
    return ACCOUNT


def collect():
    out = []
    for name in FILES:
        p = os.path.join(ROOT, name)
        if os.path.isfile(p):
            out.append((name, p))
    for d in DIRS:
        for dirpath, _, names in os.walk(os.path.join(ROOT, d)):
            for n in names:
                p = os.path.join(dirpath, n)
                rel = os.path.relpath(p, ROOT).replace("\\", "/")
                out.append((rel, p))
    first = ("sampling_helper.html", "sampling_history.html", "sampling_sw.js",
             "version.txt", "manifest.json")
    return sorted(out, key=lambda f: (first.index(f[0]) if f[0] in first else len(first), f[0]))


def upload(acc, files):
    total = 0
    for rel, p in files:
        data = io.open(p, "rb").read()
        ext = os.path.splitext(p)[1].lower()
        r = call("PUT", "/accounts/%s/r2/buckets/%s/objects/%s%s" % (acc, BUCKET, PREFIX, rel),
                 raw=data, ctype=TYPES.get(ext, "application/octet-stream"))
        if not r.get("success", True):
            raise SystemExit("上传失败：%s %s" % (rel, r))
        total += len(data)
        print("  ↑ %-34s %7.1f KB" % (rel, len(data) / 1024))
    print("共 %d 个文件，%.1f MB" % (len(files), total / 1024 / 1024))


def build():
    sys.path.insert(0, OPS)
    import build as b
    b.main()


def check_not_regressing(acc):
    """本地页面明显比线上短，就要求显式 --force（踩过一次坑：旧 ops 页面覆盖了新功能）。"""
    if "--force" in sys.argv:
        return
    try:
        req = urllib.request.Request(
            "%s/accounts/%s/workers/scripts/%s" % (API, acc, WORKER),
            headers={"Authorization": "Bearer " + TOKEN})
        with urllib.request.urlopen(req, timeout=120) as r:
            blob = r.read().decode("utf-8", "replace")
    except (urllib.error.HTTPError, urllib.error.URLError):
        return
    m = re.search(r'globalThis\.__OPS_PAGE__ = "(.*?)";\n', blob, re.S)
    live_len = len(json.loads('"' + m.group(1) + '"')) if m else 0
    local_len = len(io.open(os.path.join(OPS, "index.html"), encoding="utf-8").read())
    print("页面长度：本地 %d / 线上 %d" % (local_len, live_len))
    if live_len and local_len < live_len * 0.95:
        raise SystemExit("本地 ops 页面比线上短 %.0f%%，可能基于旧版；确认无误再加 --force"
                         % ((1 - local_len / live_len) * 100))


def deploy(acc):
    db = (os.environ.get("CF_D1_ID") or d1_id(acc))
    if not db:
        raise SystemExit("读不到 D1 id（可设 CF_D1_ID）")
    src = io.open(os.path.join(OPS, "dist", "worker.js"), encoding="utf-8").read()
    meta = {
        "main_module": "worker.js",
        "compatibility_date": "2026-01-01",
        "bindings": [
            {"type": "d1", "name": "DB", "id": db},
            {"type": "r2_bucket", "name": "PHOTOS", "bucket_name": BUCKET},
        ],
        "observability": {"enabled": True},
    }
    boundary = "----sampling" + uuid.uuid4().hex
    body = io.BytesIO()
    body.write(("--%s\r\nContent-Disposition: form-data; name=\"metadata\"\r\n\r\n" % boundary).encode())
    body.write(json.dumps(meta).encode() + b"\r\n")
    body.write(("--%s\r\nContent-Disposition: form-data; name=\"worker.js\"; filename=\"worker.js\"\r\n"
                "Content-Type: application/javascript+module\r\n\r\n" % boundary).encode())
    body.write(src.encode() + b"\r\n")
    body.write(("--%s--\r\n" % boundary).encode())
    r = call("PUT", "/accounts/%s/workers/scripts/%s" % (acc, WORKER), raw=body.getvalue(),
             ctype="multipart/form-data; boundary=" + boundary)
    if not r.get("success", True):
        raise SystemExit("Worker 上传失败：%s" % r)
    print("Worker 已更新：%s（D1 %s，密钥未改动）" % (WORKER, db))


def d1_id(acc):
    r = call("GET", "/accounts/%s/workers/scripts/%s/settings" % (acc, WORKER))
    for b in (r.get("result") or {}).get("bindings") or []:
        if b.get("type") == "d1" and b.get("name") == "DB":
            return b.get("database_id") or b.get("id")
    return ""


def verify(acc):
    print("\n线上校验：")
    bad = []
    for rel in ("version.txt", "sampling_helper.html", "sampling_history.html", "sampling_sw.js"):
        url = BASE_URL + rel + "?cb=" + str(int(time.time() * 1000))
        req = urllib.request.Request(url, headers={
            "cache-control": "no-cache",
            "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"})
        data = cc = None
        for attempt in range(6):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data, cc = r.read(), (r.headers.get("cache-control") or "")
                break
            except urllib.error.HTTPError as e:
                if e.code != 404 or attempt == 5:
                    print("  %-26s HTTP %s" % (rel, e.code))
                    bad.append(rel)
                    break
                time.sleep(2)  # 刚部署完边缘还在传播
        if data is None:
            continue
        extra = " = " + data.decode("utf-8", "replace").strip() if rel == "version.txt" else ""
        print("  %-26s %s %8.1f KB%s  [%s]" % (rel, 200, len(data) / 1024, extra, cc))
        if rel.endswith(".html") and "no-store" not in (cc or ""):
            print("    ✗ 页面缓存头不是 no-store：更新会卡住")
            bad.append(rel + "(cache-control)")
    if bad:
        raise SystemExit("线上校验未通过：%s" % ", ".join(bad))


def main():
    if not TOKEN:
        raise SystemExit("缺 CLOUDFLARE_API_TOKEN（或 CLOUDFLARE_OPS_TOKEN）")
    acc = account_id()
    files_only = "--files-only" in sys.argv
    code_only = "--code-only" in sys.argv
    if not code_only:
        files = collect()
        print("上传 %d 个文件到 R2 %s/%s" % (len(files), BUCKET, PREFIX))
        upload(acc, files)
    if not files_only:
        check_not_regressing(acc)
        build()
        deploy(acc)
    if "--no-verify" not in sys.argv:
        verify(acc)
    print("\n入口：%s" % BASE_URL)


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # Windows 上 urllib 连接不释放会让进程挂住
