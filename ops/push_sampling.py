"""把野外取样 App 推到 ops.ecoboxmine.com/sampling/（Cloudflare，不经过 GitHub）。

做三件事：
1. 把页面/图标/离线地图等静态文件传进 R2（PHOTOS 桶的 sampling/ 前缀）
2. 上传 ecobox-sampling 这个**独立** Worker（只读 R2，不碰工作台的 D1 / 数据 / 密钥）
3. 确保 route `ops.ecoboxmine.com/sampling/*` 指向它（比工作台的域名更具体，先命中）

取样与工作台（ecobox-ops）互不影响：工作台整版重部署也不会把取样路由抹掉。

用法（token 走环境变量或参数）：
    $env:CLOUDFLARE_API_TOKEN = "..."   ;  py -3.12 ops/push_sampling.py
    py -3.12 ops/push_sampling.py --files-only   只传文件
    py -3.12 ops/push_sampling.py --code-only    只更新 Worker 代码 + route
    py -3.12 ops/push_sampling.py --force        忽略本地增量记录，全部重传
"""
import concurrent.futures
import hashlib
import io
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # ecobox-sampling/
OPS = os.path.join(ROOT, "ops")
API = "https://api.cloudflare.com/client/v4"
WORKER = "ecobox-sampling"
BUCKET = "ecobox-finance"
PREFIX = "sampling/"
BASE_URL = "https://ops.ecoboxmine.com/sampling/"
ZONE_NAME = "ecoboxmine.com"
ROUTE_PATTERN = "ops.ecoboxmine.com/sampling/*"
DOMAIN_HOST = "sampling.ecoboxmine.com"
DOMAIN_URL = "https://sampling.ecoboxmine.com/"
# 工作台的库：取样数据必须落在同一处，但脚本与 ecobox-ops 完全独立
D1_ID = os.environ.get("CF_D1_ID", "9c9f6539-a564-461c-8ba8-e04a2f7eb198")
TOKEN = os.environ.get("CLOUDFLARE_OPS_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or ""
ACCOUNT = os.environ.get("CF_ACCOUNT_ID", "")

FILES = [
    "sampling_helper.html", "sampling_history.html", "licences.html", "sampling_sw.js",
    "manifest.json", "version.txt", "clear.html", "index.html",
    "areas.json", "licences.json", "samples.json", "records.json",
    "icon-192.png", "icon-512.png", "icon-maskable-512.png", "icon.svg",
    "apple-touch-icon.png", "geo_1230se.jpg",
]
DIRS = ["geo", "geo_packs", "roads_national", "s2tiles"]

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


STATE = os.path.join(ROOT, ".cache", "uploaded.json")


def _sig(p):
    h = hashlib.sha1()
    with io.open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _remote_sizes(acc):
    """R2 上已有的对象大小：中断后靠它续传，不必从头再传 3600 张瓦片。"""
    sizes, cursor = {}, None
    while True:
        q = "/accounts/%s/r2/buckets/%s/objects?per_page=1000&prefix=%s" % (acc, BUCKET, PREFIX)
        if cursor:
            q += "&cursor=" + urllib.parse.quote(cursor)
        r = call("GET", q)
        for o in (r.get("result") or []):
            sizes[o["key"][len(PREFIX):]] = o.get("size")
        cursor = (r.get("result_info") or {}).get("cursor")
        if not cursor:
            return sizes


def upload(acc, files, force=False):
    """增量 + 并发上传。内容没变的跳过，中断后按 R2 上已有的大小接着传。"""
    state = {}
    if os.path.exists(STATE) and not force:
        try:
            state = json.load(io.open(STATE, encoding="utf-8"))
        except ValueError:
            state = {}
    if not state and not force:
        try:
            remote = _remote_sizes(acc)
        except SystemExit:
            remote = {}
        for rel, p in files:
            if remote.get(rel) == os.path.getsize(p):
                state[rel] = _sig(p)
        if state:
            print("  R2 上已有 %d 个同尺寸文件，跳过" % len(state))
    # 页面、Worker 相关的小文件每次都传：同尺寸也算变（时间戳版本号就是一例）
    always = set(FILES)
    todo = []
    for rel, p in files:
        if force or rel in always:
            todo.append((rel, p, None))
        else:
            sig = _sig(p)
            if state.get(rel) != sig:
                todo.append((rel, p, sig))
    print("  跳过未变 %d 个，需上传 %d 个" % (len(files) - len(todo), len(todo)))
    total = 0
    lock = threading.Lock()

    def put(item):
        rel, p, sig = item
        data = io.open(p, "rb").read()
        ext = os.path.splitext(p)[1].lower()
        r = call("PUT", "/accounts/%s/r2/buckets/%s/objects/%s%s" % (acc, BUCKET, PREFIX, rel),
                 raw=data, ctype=TYPES.get(ext, "application/octet-stream"))
        if not r.get("success", True):
            raise SystemExit("上传失败：%s %s" % (rel, r))
        with lock:
            state[rel] = sig or _sig(p)
            return rel, len(data)

    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for rel, n in ex.map(put, todo):
            done += 1
            total += n
            if done % 50 == 0 or len(todo) <= 40 or not rel.startswith("s2tiles/"):
                print("  ↑ %-30s %6.1f KB  [%d/%d]" % (rel, n / 1024, done, len(todo)))
                io.open(STATE, "w", encoding="utf-8").write(json.dumps(state, indent=0))
    io.open(STATE, "w", encoding="utf-8").write(json.dumps(state, indent=0))
    print("共上传 %d 个文件，%.1f MB（本地记录 %d 个）" % (len(todo), total / 1024 / 1024, len(state)))


def js_check():
    """部署前先过 node --check，避免把语法错的 Worker 推上线。"""
    import subprocess
    import tempfile

    for name in ("sampling_worker.js", "sampling_api.js"):
        src = io.open(os.path.join(OPS, name), encoding="utf-8").read()
        fd, tmp = tempfile.mkstemp(suffix=".mjs")
        os.close(fd)
        io.open(tmp, "w", encoding="utf-8").write(src)
        r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
        os.unlink(tmp)
        if r.returncode:
            raise SystemExit("%s 语法错误：\n%s" % (name, (r.stderr or "")[:800]))
        print("%s 语法 OK" % name)


def deploy(acc):
    """只上传 ecobox-sampling 自己的代码：静态托管 + 取样上行接口。

    绑同一个 D1（工作台的库）和同一个 R2 桶，但脚本与 ecobox-ops 完全独立。
    """
    mods = {}
    for name in ("sampling_worker.js", "sampling_api.js"):
        mods[name] = io.open(os.path.join(OPS, name), encoding="utf-8").read()
    meta = {
        "main_module": "sampling_worker.js",
        "compatibility_date": "2026-01-01",
        "bindings": [
            {"type": "r2_bucket", "name": "PHOTOS", "bucket_name": BUCKET},
            {"type": "d1", "name": "DB", "id": D1_ID},
        ],
        "observability": {"enabled": True},
    }
    boundary = "----sampling" + uuid.uuid4().hex
    body = io.BytesIO()
    body.write(("--%s\r\nContent-Disposition: form-data; name=\"metadata\"\r\n\r\n" % boundary).encode())
    body.write(json.dumps(meta).encode() + b"\r\n")
    for name, src in mods.items():
        body.write(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                    "Content-Type: application/javascript+module\r\n\r\n" % (boundary, name, name)).encode())
        body.write(src.encode() + b"\r\n")
    body.write(("--%s--\r\n" % boundary).encode())
    r = call("PUT", "/accounts/%s/workers/scripts/%s" % (acc, WORKER), raw=body.getvalue(),
             ctype="multipart/form-data; boundary=" + boundary)
    if not r.get("success", True):
        raise SystemExit("Worker 上传失败：%s" % r)
    print("Worker 已更新：%s（R2 %s + D1 %s，无密钥）" % (WORKER, BUCKET, D1_ID[:8] + "…"))


def zone_id():
    r = call("GET", "/zones?name=" + ZONE_NAME)
    res = r.get("result") or []
    if not res:
        raise SystemExit("找不到 zone %s（token 需要 Zone:Read）" % ZONE_NAME)
    return res[0]["id"]


def ensure_route(zid):
    """挂一条比工作台更具体的 route；已存在且指向我们就跳过。"""
    r = call("GET", "/zones/%s/workers/routes" % zid)
    for x in r.get("result") or []:
        if x.get("pattern") == ROUTE_PATTERN:
            if x.get("script") == WORKER:
                print("route 已就位：%s -> %s" % (ROUTE_PATTERN, WORKER))
                return
            raise SystemExit("route %s 已存在但指向 %s，先人工确认" % (ROUTE_PATTERN, x.get("script")))
    r = call("POST", "/zones/%s/workers/routes" % zid,
             body={"pattern": ROUTE_PATTERN, "script": WORKER})
    if not r.get("success", True):
        raise SystemExit("建 route 失败：%s" % r)
    print("route 已创建：%s -> %s" % (ROUTE_PATTERN, WORKER))


def _fetch(url):
    req = urllib.request.Request(url, headers={
        "cache-control": "no-cache",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(), (r.headers.get("cache-control") or ""), (r.headers.get("x-served-by") or "")


def _fetch_domain(url):
    """新域名刚挂上时本机会缓存 NXDOMAIN，失败一次就清缓存重试。"""
    for attempt in range(4):
        try:
            return _fetch(url)
        except urllib.error.URLError as e:
            if "getaddrinfo" not in str(e) or attempt == 3:
                raise
            os.system("ipconfig /flushdns >nul 2>&1")
            time.sleep(3)


def ensure_domain(acc, zid):
    """独立域名 sampling.ecoboxmine.com → ecobox-sampling（幂等）。"""
    r = call("GET", "/accounts/%s/workers/domains" % acc)
    for d in r.get("result") or []:
        if d.get("hostname") == DOMAIN_HOST:
            print("自定义域已就位：%s -> %s" % (DOMAIN_HOST, d.get("service")))
            return
    body = json.dumps({"environment": "production", "hostname": DOMAIN_HOST,
                       "service": WORKER, "zone_id": zid}).encode()
    r = call("PUT", "/accounts/%s/workers/domains" % acc, raw=body, ctype="application/json")
    if not r.get("success", True):
        print("警告：自定义域创建失败（可能缺 DNS 权限）：%s" % r)
        return
    print("自定义域已创建：%s -> %s" % (DOMAIN_HOST, WORKER))


def verify_domain():
    print("\n独立域名：")
    bad = []
    try:
        data, cc, who = _fetch_domain(DOMAIN_URL)
    except Exception as e:
        print("  ✗ %s 打不开：%s" % (DOMAIN_URL, e))
        bad.append("domain")
        data = None
    if data is not None:
        print("  %-26s 200 %8.1f KB  [%s]" % ("/", len(data) / 1024, who or "?"))
        if who != WORKER or "no-store" not in cc:
            print("    ✗ 首页不是本 Worker 的 no-store 响应")
            bad.append("domain(root)")
    try:
        data, cc, who = _fetch_domain(DOMAIN_URL + "api/health")
        j = json.loads(data)
        print("  %-26s 200 %s" % ("/api/health", j.get("service")))
        if not j.get("ok"):
            bad.append("domain(api)")
    except Exception as e:
        print("  ✗ /api/health 失败：%s" % e)
        bad.append("domain(api)")
    if bad:
        raise SystemExit("独立域名校验未通过：%s" % ", ".join(bad))


def verify(acc):
    print("\n线上校验：")
    bad = []
    for rel in ("version.txt", "sampling_helper.html", "sampling_history.html", "sampling_sw.js"):
        url = BASE_URL + rel + "?cb=" + str(int(time.time() * 1000))
        data = cc = who = None
        # 新 route 传播 + 边缘刷新都需要几秒，统一重试到由本 Worker 服务为止
        for attempt in range(8):
            try:
                data, cc, who = _fetch(url if attempt == 0 else url + "&n=" + str(attempt))
            except urllib.error.HTTPError as e:
                data = None
                if e.code != 404 or attempt == 7:
                    print("  %-26s HTTP %s" % (rel, e.code))
                    bad.append(rel)
                    break
            if data is not None and who == WORKER:
                break
            time.sleep(2)
        if data is None:
            continue
        extra = " = " + data.decode("utf-8", "replace").strip() if rel == "version.txt" else ""
        print("  %-26s %s %8.1f KB%s  [%s | %s]" % (rel, 200, len(data) / 1024, extra, cc, who or "?"))
        if rel.endswith(".html") and "no-store" not in cc:
            print("    ✗ 页面缓存头不是 no-store：更新会卡住")
            bad.append(rel + "(cache-control)")
        if who != WORKER:
            print("    ✗ 不是 %s 在服务（%s）：route 没生效或被别的 Worker 抢了" % (WORKER, who or "无标识"))
            bad.append(rel + "(route)")
    if bad:
        raise SystemExit("线上校验未通过：%s" % ", ".join(bad))


def build_records():
    """records.json 跟记录表是同一份快照：部署前用 samples.json 重跑一遍。

    源：--records-from <file> > $env:SAMPLES_SNAPSHOT > 仓库里的 samples.json。
    条数比现在少就不覆盖——宁可留旧的全量快照，也不能把记录表的 40 条换成 12 条。
    """
    if "--no-records" in sys.argv:
        print("跳过 records.json（--no-records）")
        return
    src = os.environ.get("SAMPLES_SNAPSHOT", "").strip()
    for i, a in enumerate(sys.argv):
        if a == "--records-from" and i + 1 < len(sys.argv):
            src = sys.argv[i + 1]
    if not src:
        src = os.path.join(ROOT, "samples.json")
    if not os.path.isfile(src):
        print("跳过 records.json（没有快照 %s，用仓库里现成的）" % src)
        return

    import subprocess

    out = os.path.join(ROOT, "records.json")
    tmp = os.path.join(ROOT, "records.tmp.json")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "devtools", "build_records.py"), src, tmp],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit("records.json 生成失败：\n" + (r.stderr or r.stdout or "")[-800:])
    try:
        new_n = len(json.load(io.open(tmp, encoding="utf-8")).get("samples") or [])
        old_n = len(json.load(io.open(out, encoding="utf-8")).get("samples") or [])
    except Exception:
        new_n = old_n = 0
    if new_n < old_n:
        os.unlink(tmp)
        print("records.json 保持 %d 条（%s 只有 %d 条，不覆盖）" % (old_n, os.path.basename(src), new_n))
        return
    os.replace(tmp, out)
    print("records.json：%d 条（源 %s）" % (new_n, os.path.basename(src)))


def version_check():
    """version.txt 与页面里的 APP_VER 必须一致，否则用户永远看到「有新版本」。"""
    import re

    ver = io.open(os.path.join(ROOT, "version.txt"), encoding="utf-8-sig").read().strip()
    html = io.open(os.path.join(ROOT, "sampling_helper.html"), encoding="utf-8").read()
    m = re.search(r'const APP_VER="([^"]+)"', html)
    if not m:
        raise SystemExit("sampling_helper.html 里找不到 const APP_VER")
    if m.group(1) != ver:
        raise SystemExit(
            "版本不一致：version.txt=%s，页面 APP_VER=%s。\n"
            "先跑 py -3.12 devtools/bump_version.py，它会同时改页面 / SW / version.txt。"
            % (ver, m.group(1)))
    print("版本一致：%s" % ver)


def main():
    version_check()  # 本地自己就不一致时，先在本地拦住，不必等 token / 网络
    if not TOKEN:
        raise SystemExit("缺 CLOUDFLARE_API_TOKEN（或 CLOUDFLARE_OPS_TOKEN）")
    acc = account_id()
    if "--code-only" not in sys.argv:
        build_records()
    files_only = "--files-only" in sys.argv
    code_only = "--code-only" in sys.argv
    if not code_only:
        files = collect()
        print("上传 %d 个文件到 R2 %s/%s" % (len(files), BUCKET, PREFIX))
        upload(acc, files, force="--force" in sys.argv)
    if not files_only:
        js_check()
        deploy(acc)
        zid = zone_id()
        ensure_route(zid)
        ensure_domain(acc, zid)
    if "--no-verify" not in sys.argv:
        verify(acc)
        verify_domain()
    print("\n入口：%s\n独立域：%s" % (BASE_URL, DOMAIN_URL))


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # Windows 上 urllib 连接不释放会让进程挂住
