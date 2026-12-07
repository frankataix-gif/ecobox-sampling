"""线上验收：备份文件迁移（照片 / 行程 / 去重 / 刷新后仍在）。

    py devtools/t_migrate.py
"""
import base64
import io
import json
import os
import sys
import tempfile

from _boot import freeze_platform
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get("SAMPLING_BASE", "https://ops.ecoboxmine.com/sampling/")
HELPER = BASE + "sampling_helper.html"
HISTORY = BASE + "sampling_history.html"

# 1x1 JPEG，用来验证照片（blob）能完整搬过去
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPDU0NDP/wAALCAABAAEBAREA/8QAFAABAQAAAAAA"
    "AAAAAAAAAAAAAAv/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAA/AKp//9k=")
PHOTO_B64 = base64.b64encode(JPEG).decode()

STATE_JS = """async () => {
  const open = () => new Promise((res, rej) => {
    const r = indexedDB.open('field_sampling');
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
  const all = (db, s) => new Promise((res, rej) => {
    const q = db.transaction(s).objectStore(s).getAll();
    q.onsuccess = () => res(q.result || []); q.onerror = () => rej(q.error);
  });
  const db = await open();
  const S = await all(db, 'samples');
  const T = await all(db, 'trips');
  return {
    samples: S.map(x => ({sid: String(x.sample_id), status: x.status,
      photos: (x.photos || []).map(p => ({name: p.name, size: p.blob ? p.blob.size : 0, type: p.blob ? p.blob.type : ''}))})),
    trips: T.map(t => ({n: t.name, t0: t.t0, pts: (t.pts || []).length})),
  };
}"""


def fixture():
    payload = {
        "app": "ecobox-sampling",
        "exported_at": "2026-11-15T02:00:00.000Z",
        "areas": [],
        "samples": [
            {"sample_id": "SP-2026-001", "status": "synced", "latitude": -13.25, "longitude": 30.28,
             "sample_time": "2026-11-14 09:10:00", "sample_type": "rock chip", "note": "带照片",
             "photos": [{"name": "sp001.jpg", "kind": "field", "data": PHOTO_B64, "size": len(JPEG)}]},
            {"sample_id": "SP-2026-002", "status": "pending", "latitude": -13.26, "longitude": 30.29,
             "sample_time": "2026-11-14 09:40:00", "sample_type": "soil", "note": "没照片"},
        ],
        "trips": [{"name": "Serenje 测试行程", "t0": 1763100000000, "t1": 1763103600000,
                   "pts": [{"t": 1763100000000, "lat": -13.25, "lon": 30.28},
                           {"t": 1763103600000, "lat": -13.27, "lon": 30.3}]}],
    }
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    io.open(path, "w", encoding="utf-8").write(json.dumps(payload, ensure_ascii=False))
    return path


def login(pg):
    """首次打开会要求点一下自己的名字（名单来自后台，没有密码），按真实路径走一遍。"""
    if pg.locator("#loginmodal").is_visible():
        try:
            pg.wait_for_selector("#login_users button", timeout=15000)
            pg.click("#login_users button")
            pg.click("#login_ok")
            pg.wait_for_timeout(1200)
        except Exception:
            pg.evaluate("() => document.getElementById('loginmodal').classList.add('hidden')")
    # 首次进入还会弹「下载离线包」，测试只关心迁移，先关掉
    pg.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden'))")


def main():
    fx = fixture()
    ok = True
    fails = []

    def check(cond, label, extra=""):
        nonlocal ok
        print(("  OK   " if cond else "  FAIL ") + label + ("  [" + str(extra) + "]" if extra else ""))
        if not cond:
            ok = False
            fails.append(label)

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        freeze_platform(ctx)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        dialogs = []
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))

        pg.goto(HELPER, wait_until="load")
        pg.wait_for_timeout(1800)
        login(pg)
        pg.click('nav button[data-pg="pg-list"]')
        pg.wait_for_timeout(600)
        check(pg.locator("#btn_migrate2").count() == 1, "空库时显示「从备份文件搬数据」入口")

        pg.set_input_files("#file_import", fx)
        pg.wait_for_function("document.querySelector('#pull_info').textContent.includes('导入完成')", timeout=60000)
        msg1 = pg.inner_text("#pull_info")
        check("新增 2" in msg1, "首次导入新增 2 条", msg1)
        check("照片 1 张" in msg1, "提示里报了照片数", msg1)
        check("行程 +1" in msg1, "行程也搬过来了", msg1)

        st = pg.evaluate(STATE_JS)
        check(len(st["samples"]) == 2, "库里有 2 条记录", len(st["samples"]))
        ph = [p for s in st["samples"] for p in s["photos"]]
        check(len(ph) == 1 and ph[0]["size"] == len(JPEG), "照片按原字节还原成 blob",
              ph[0] if ph else "无")
        check(len(st["trips"]) == 1 and st["trips"][0]["pts"] == 2, "行程 1 条含 2 个轨迹点",
              st["trips"])

        # 再来一次：必须不重复
        pg.set_input_files("#file_import", fx)
        pg.wait_for_timeout(500)
        pg.wait_for_function("document.querySelector('#pull_info').textContent.includes('导入完成')", timeout=60000)
        msg2 = pg.inner_text("#pull_info")
        st2 = pg.evaluate(STATE_JS)
        check(len(st2["samples"]) == 2 and len(st2["trips"]) == 1, "重复导入不会插出重复记录",
              "%d 条 / %d 行程" % (len(st2["samples"]), len(st2["trips"])))
        check("新增 0" in msg2, "第二次报告新增 0", msg2)

        # 刷新后照片仍在（证明是存进 IDB 的 blob，不是内存）
        pg.reload(wait_until="load")
        pg.wait_for_timeout(2000)
        login(pg)
        st3 = pg.evaluate(STATE_JS)
        ph3 = [p for s in st3["samples"] for p in s["photos"]]
        check(ph3 and ph3[0]["size"] == len(JPEG), "刷新后照片还在本机",
              ph3[0] if ph3 else "无")
        pg.click('nav button[data-pg="pg-list"]')
        pg.wait_for_timeout(900)
        cards = pg.locator("#samlist .samcard").count()
        check(cards >= 2, "记录页列出 2 条（含 1 条行程卡）", cards)
        stat = pg.inner_text("#list_stat")
        # 数据页只列还没上传的：已上传那条进了平台池（地质页「取样点」），这里剩 1 条 + 1 条行程
        check("野外取样 1" in stat and "行程 1" in stat, "统计条：野外取样 1 / 行程 1", stat)

        # 历史页必须能跑起来（防止再出现重复函数名这种整页挂掉的问题）
        pg.goto(HISTORY, wait_until="load")
        pg.wait_for_timeout(2000)
        rows = pg.locator("#list .samcard, #list .card, #list .row").count()
        check(rows >= 2, "历史页渲染出记录", rows)
        check(not [e for e in errs], "无页面错误", errs[:2])

        b.close()

    os.unlink(fx)
    print("\n" + ("PASS" if ok else "FAIL: " + ", ".join(fails)))
    sys.exit(0 if ok else 1)


main()
