"""抽出 HTML 里的内联脚本，逐个过 node --check。

    py devtools/check_page.py sampling_helper.html [sampling_history.html ...]
"""
import io
import os
import re
import subprocess
import sys
import tempfile

def main(paths):
    bad = 0
    for p in paths:
        html = io.open(p, encoding="utf-8").read()
        blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
        print("%-28s %d 个内联脚本" % (os.path.basename(p), len(blocks)))
        for i, code in enumerate(blocks):
            if not code.strip():
                continue
            fd, tmp = tempfile.mkstemp(suffix=".mjs")
            os.close(fd)
            io.open(tmp, "w", encoding="utf-8").write(code)
            r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
            os.unlink(tmp)
            print("  block%d len=%d -> %s" % (i, len(code), "OK" if r.returncode == 0 else "FAIL"))
            if r.returncode:
                bad += 1
                print(r.stderr[:800])
    sys.exit(1 if bad else 0)


main(sys.argv[1:] or ["sampling_helper.html"])
