"""版本必须三处一致（页面 / version.txt / SW），否则「立即更新」永远关不掉。"""
import io
import re
import os
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/") + "/"
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0",
                                                       "Cache-Control": "no-cache"})
    return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")


local_ver = io.open("version.txt", encoding="utf-8-sig").read().strip()
local_html = io.open("sampling_helper.html", encoding="utf-8").read()
local_app = re.search(r'const APP_VER="([^"]+)"', local_html).group(1)
local_sw = re.search(r'"sampling-v(\d+)"', io.open("sampling_sw.js", encoding="utf-8").read()).group(1)

check("本地 version.txt == APP_VER", local_ver == local_app, "%s / %s" % (local_ver, local_app))

live_ver = fetch("version.txt").strip()
live_html = fetch("sampling_helper.html")
live_app = re.search(r'const APP_VER="([^"]+)"', live_html).group(1)
live_sw = re.search(r'"sampling-v(\d+)"', fetch("sampling_sw.js")).group(1)

check("线上 version.txt == APP_VER", live_ver == live_app, "%s / %s" % (live_ver, live_app))
check("线上与本地同版本", live_ver == local_ver, "%s / %s" % (live_ver, local_ver))
check("线上 SW 缓存名同本地", live_sw == local_sw, "v%s / v%s" % (live_sw, local_sw))

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
