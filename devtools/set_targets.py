# -*- coding: utf-8 -*-
"""给区域包里的野外目标标注「用途」和「确定性」，不改几何。

App 里目标只分两类，是按「在野外拿它做什么」分的，不是按学科分：
  sample  取样目标 · 去这里取样
  verify  验证目标 · 去这里核实真假（界线、解译结果对不对）

确定性决定线型，也是野外最要紧的一条信息：
  measured  实测（实线，走过、测过）
  inferred  推测（虚线，图面或影像推的，必须现场核实）

用法：
  py -3.12 devtools/set_targets.py                     # 看当前各包的目标
  py -3.12 devtools/set_targets.py serenje             # 只看一个包
  py -3.12 devtools/set_targets.py serenje --verify 断层推测
  py -3.12 devtools/set_targets.py serenje --measured 东北块A
  py -3.12 devtools/set_targets.py serenje --sample 南舌头

目标按 no 字段匹配，支持逗号分隔多个；改完自动给该包 v+1（设备上缓存键带版本，不涨版本不刷新）。
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "geo_packs")
USE = {"sample": "取样目标", "verify": "验证目标"}
CERT = {"measured": "实测", "inferred": "推测"}


def load(pid):
    path = os.path.join(PACKS, pid + ".json")
    if not os.path.exists(path):
        sys.exit("找不到 %s" % path)
    return path, json.load(io.open(path, encoding="utf-8"))


def save(path, doc):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")


def bump_index(pid):
    path = os.path.join(PACKS, "index.json")
    doc = json.load(io.open(path, encoding="utf-8"))
    for p in doc.get("packs", []):
        if p.get("id") == pid:
            p["v"] = int(p.get("v") or 1) + 1
            break
    else:
        sys.exit("index.json 里没有 %s" % pid)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    return [p for p in doc["packs"] if p.get("id") == pid][0]["v"]


def label(z):
    return (z.get("no") or z.get("zone") or "?").rstrip("…. ").strip() or "?"


def show(pid):
    _, doc = load(pid)
    zones = doc.get("zones") or []
    if not zones:
        print("%s：没有 zones" % pid)
    for z in zones:
        print("  %-14s %-8s %-4s %s" % (
            label(z),
            USE.get(z.get("use") or "sample"),
            CERT.get(z.get("certainty") or "inferred"),
            (z.get("name") or "")[:34]))


def main(argv):
    if not argv:
        idx = json.load(io.open(os.path.join(PACKS, "index.json"), encoding="utf-8"))
        for p in idx.get("packs", []):
            print("[%s] %s" % (p["id"], p.get("name", "")))
            show(p["id"])
        return 0

    pid = argv[0]
    ops = [(a, b) for a, b in zip(argv, argv[1:]) if a in ("--sample", "--verify", "--measured", "--inferred")]
    if not ops:
        show(pid)
        return 0

    path, doc = load(pid)
    zones = doc.get("zones") or []
    hit = 0
    allno = {label(z) for z in zones}
    for flag, names in ops:
        wanted = {s.strip() for s in names.split(",") if s.strip()}
        field, val = ("use", flag[2:]) if flag in ("--sample", "--verify") else ("certainty", flag[2:])
        for z in zones:
            if label(z) in wanted or (field == "use" and wanted == {"全部"}):
                z[field] = val
                hit += 1
                print("  %s → %s = %s" % (label(z), field, val))
        missing = wanted - allno - {"全部"}
        if missing:
            print("  ⚠ 没找到：%s" % "、".join(sorted(missing)))
    if not hit:
        print("没有任何改动")
        return 1
    save(path, doc)
    print("%s 已写回，v%d" % (pid, bump_index(pid)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
