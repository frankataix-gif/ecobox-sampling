# -*- coding: utf-8 -*-
"""Build records.json (the same records /records.html shows) for the sampling app."""
import io
import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "samples.json")
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "records.json")

snap = json.load(io.open(src, encoding="utf-8"))
raw = snap.get("samples") or []
deleted = set(snap.get("deleted") or [])

areas = {}
ap = os.path.join(ROOT, "areas.json")
if os.path.exists(ap):
    a = json.load(io.open(ap, encoding="utf-8"))
    for r in a.get("regions") or a.get("areas") or []:
        if isinstance(r, dict) and r.get("id"):
            areas[r["id"]] = r.get("name") or r["id"]


def num(v):
    try:
        return round(float(v), 6)
    except (TypeError, ValueError):
        return None


rows = []
for s in raw:
    sid = s.get("sample_id") or s.get("id")
    if not sid or sid in deleted:
        continue
    photos = [p if isinstance(p, str) else (p or {}).get("url") for p in (s.get("photos") or [])]
    rows.append({
        "id": sid,
        "at": (s.get("datetime") or s.get("sample_time") or "").replace("T", " ")[:16],
        "lat": num(s.get("lat") if s.get("lat") is not None else s.get("latitude")),
        "lon": num(s.get("lon") if s.get("lon") is not None else s.get("longitude")),
        "area": s.get("area_id") or "",
        "cat": s.get("category") or s.get("sample_type") or "",
        "sub": s.get("subtype") or "",
        "mineral": s.get("mineral") or "",
        "desc": s.get("description") or "",
        "assays": s.get("assays") or [],
        "lic": s.get("license_no") or "",
        "by": s.get("recorder") or "",
        "st": s.get("status") or "",
        "photos": [p for p in photos if p],
    })
rows.sort(key=lambda r: r["at"], reverse=True)

ver = ""
vp = os.path.join(ROOT, "version.txt")
if os.path.exists(vp):
    ver = io.open(vp, encoding="utf-8").read().strip()

doc = {
    "v": ver,
    "built_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    "source": os.path.basename(src),
    "count": len(rows),
    "areas": areas,
    "samples": rows,
}
io.open(out, "w", encoding="utf-8", newline="\n").write(
    json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
print("records.json: %d 条 → %s (%.1f KB)" % (len(rows), out, os.path.getsize(out) / 1024))
