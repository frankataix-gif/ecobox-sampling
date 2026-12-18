"""串跑全部回归脚本，只报每个的结论。

本机起 `py -m http.server 8787` 跑 `SAMPLING_URL=http://127.0.0.1:8787` 时，
凡是必须打真实 Worker（/api、Cloudflare 账号、ops 域）的用例会标 SKIP 而不算失败。
"""
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
TESTS = ["t_version_sync", "t_update_bar", "t_update_prompt", "t_update_fresh", "t_sync_api", "t_isolation", "t_ops_live",
                   "t_move_notice", "t_map_points", "t_mapzoom", "t_nav", "t_navhit", "t_listfill", "t_viewfit", "t_settings", "t_layers", "t_dlpanel", "t_site_plan",
         "t_region_contours",
         "t_geo_cat", "t_projects", "t_draft", "t_records", "t_client_sync", "t_cloud_pull", "t_migrate",
         "t_nroad", "t_nroad_retry", "t_region_multi", "t_region_scope", "t_basemap", "t_s2",
         "t_licence_build", "t_licences", "t_licence_ledger", "t_jump", "t_targets", "t_pzones",
         "t_delete"]
# 本机 http.server 没有 /api、没有 D1/R2、也没有 Cloudflare 凭据
NEEDS_LIVE = {"t_sync_api", "t_client_sync", "t_cloud_pull", "t_isolation", "t_ops_live"}

base = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com")
local = any(h in base for h in ("127.0.0.1", "localhost", "0.0.0.0"))
bad = 0
for t in TESTS:
    if local and t in NEEDS_LIVE:
        print("%-16s SKIP 需要线上后端（%s）" % (t, base))
        continue
    r = subprocess.run([sys.executable, "devtools/%s.py" % t], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=900)
    lines = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
    verdict = lines[-1] if lines else "no verdict (exit %d)" % r.returncode
    if not verdict.startswith("PASS"):
        bad += 1
    print("%-16s %s" % (t, verdict))
print("ALL PASS" if bad == 0 else "%d failed" % bad)
sys.exit(0 if bad == 0 else 1)
