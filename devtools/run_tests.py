"""串跑全部回归脚本，只报每个的结论。"""
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
TESTS = ["t_version_sync", "t_update_bar", "t_update_prompt", "t_sync_api", "t_isolation", "t_ops_live",
         "t_move_notice", "t_map_points", "t_nav", "t_navhit", "t_settings", "t_layers", "t_site_plan",
         "t_geo_cat", "t_projects", "t_records", "t_client_sync", "t_cloud_pull", "t_migrate", "t_nroad",
         "t_nroad_retry", "t_region_multi", "t_basemap", "t_s2",
         "t_licence_build", "t_licences", "t_licence_ledger", "t_jump", "t_targets"]
bad = 0
for t in TESTS:
    r = subprocess.run([sys.executable, "devtools/%s.py" % t], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=900)
    lines = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
    verdict = lines[-1] if lines else "no verdict (exit %d)" % r.returncode
    if not verdict.startswith("PASS"):
        bad += 1
    print("%-16s %s" % (t, verdict))
print("ALL PASS" if bad == 0 else "%d failed" % bad)
sys.exit(0 if bad == 0 else 1)
