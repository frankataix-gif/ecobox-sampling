"""更新提示不该再自己冒出来；版本漂移时部署脚本必须拦住。"""
import io
import shutil
import subprocess
import os
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com/"),
            wait_until="load", timeout=60000)
    pg.wait_for_timeout(5000)
    shown = pg.eval_on_selector("#update_tip", "e => getComputedStyle(e).display !== 'none'")
    ver = pg.evaluate("() => APP_VER")
    check("打开5秒后不弹新版条", not shown, "APP_VER=%s" % ver)
    b.close()

# 负例：把 version.txt 改坏，部署脚本应在上传前退出
shutil.copyfile("version.txt", "version.txt.bak")
try:
    io.open("version.txt", "w", encoding="utf-8", newline="\n").write("20261231-9999\n")
    r = subprocess.run([sys.executable, "ops/push_sampling.py", "dummy-token"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    check("版本漂移时部署被拦", r.returncode != 0 and "版本不一致" in out,
          out.strip().splitlines()[-1][:60] if out.strip() else "(无输出)")
finally:
    shutil.move("version.txt.bak", "version.txt")

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
