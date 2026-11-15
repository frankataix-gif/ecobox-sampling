"""抽出 ops/index.html 的内联脚本做语法检查（部署前防手滑）。"""
import io, re, subprocess, sys, os, tempfile

p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ops", "index.html")
s = io.open(p, encoding="utf-8").read()
blocks = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", s, re.S)
print("script blocks:", len(blocks))
tmp = os.path.join(tempfile.gettempdir(), "ops_page.mjs")
worst = 0
for i, b in enumerate(blocks):
    io.open(tmp, "w", encoding="utf-8").write("(async()=>{\n" + b + "\n})();\n")
    r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    print(f"  block{i} len={len(b)} -> {'OK' if r.returncode == 0 else 'FAIL'}")
    if r.returncode:
        print(r.stderr[:500])
        worst = 1
sys.exit(worst)
