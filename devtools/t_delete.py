# -*- coding: utf-8 -*-
"""删掉的记录不许自己回来。

现场最烦的一件事：删了一条，换手机 / 清浏览器数据后又出现在清单里。
这里盯住三件事：
1. 没网也能删，本机立刻消失，并留下删除墓碑（samp_deleted_v1）
2. 下次从云端「拉回来」时，墓碑上的编号一律跳过（不复活）
3. 用同一个编号重新记一条，墓碑自动撤掉（新记录能正常同步下来）
"""
import os
import sys

from _boot import as_user, freeze_platform
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
BASE = os.environ.get("SAMPLING_URL", "https://sampling.ecoboxmine.com").rstrip("/")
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
    freeze_platform(ctx)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    as_user(pg)

    pg.evaluate("""async () => {
      const mk = (sid, st) => ({sample_id: sid, kind: 'sample', sample_type: '岩屑',
        sample_time: '2026-12-05T09:10:00', latitude: -13.02, longitude: 30.42, altitude: 1200,
        assays: [], description: '自测', remark: '', recorder: '测试', photos: [],
        status: st, rev: 3, created_at: '2026-12-05T09:10:00'});
      await S.put(mk('DEL-PEND', 'pending'));
      await S.put(mk('DEL-SYNC', 'synced'));
      await S.put({sample_id: 'EDIT-SYNC', kind: 'marker', sample_type: '矿点',
        sample_time: '2026-12-05T09:20:00', latitude: -13.03, longitude: 30.43, altitude: 1200,
        assays: [], description: '自测', remark: '', recorder: '测试', photos: [],
        status: 'synced', rev: 5, synced_at: '2026-12-05T09:30:00',
        created_at: '2026-12-05T09:20:00'});
      await refreshSampleCache();
    }""")

    # ---- 没网时从数据页删一条待上传记录 ----
    ctx.set_offline(True)
    pg.wait_for_timeout(300)
    check("切到离线", pg.evaluate("() => navigator.onLine") is False)
    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(1200)
    pg.on("dialog", lambda d: d.accept())
    pg.click('#samlist .samcard:has-text("DEL-PEND")')
    pg.wait_for_timeout(500)
    check("详情里有修改入口", pg.evaluate("() => !!document.querySelector('[data-edit]')"))
    check("详情里有删除入口", pg.evaluate("() => !!document.querySelector('[data-del]')"))
    pg.click("[data-del]")
    pg.wait_for_timeout(1200)

    gone = pg.evaluate("async () => (await S.all()).some(s => s.sample_id === 'DEL-PEND')")
    check("本机记录已删掉", gone is False)
    tomb = pg.evaluate("async () => await tombAll()")
    check("留下删除墓碑", any(x["id"] == "DEL-PEND" for x in tomb), str(tomb)[:60])

    # ---- 已同步、不在数据页里的一条：直接走删除函数 ----
    pg.evaluate("""async () => {
      const s = (await S.all()).find(x => x.sample_id === 'DEL-SYNC');
      await deleteSample(s);
      await refreshSampleCache();
    }""")
    still = pg.evaluate("async () => (await S.all()).some(s => s.sample_id === 'DEL-SYNC')")
    check("同步过的也能删", still is False)

    # ---- 云端再发来同样的编号：不许复活 ----
    dec = pg.evaluate("""async () => {
      const tombs = new Set((await tombAll()).map(x => x.id));
      return {
        alive: pullDecision({sample_id: 'DEL-PEND', rev: 9}, null, tombs),
        dead: pullDecision({sample_id: 'DEL-PEND', deleted: true}, null, tombs),
        other: pullDecision({sample_id: 'OTHER-1', rev: 1}, null, tombs),
        pending: pullDecision({sample_id: 'OTHER-1', rev: 5}, {status: 'pending', rev: 2}, tombs),
        same: pullDecision({sample_id: 'OTHER-1', rev: 2}, {status: 'synced', rev: 2}, tombs),
        newer: pullDecision({sample_id: 'OTHER-1', rev: 5}, {status: 'synced', rev: 2}, tombs),
      };
    }""")
    check("墓碑编号不复活", dec["alive"] == "tomb", dec["alive"])
    check("云端已删则清墓碑", dec["dead"] == "del", dec["dead"])
    check("别的记录正常新增", dec["other"] == "add", dec["other"])
    check("本机没传的不覆盖", dec["pending"] == "keep", dec["pending"])
    check("版本一样就跳过", dec["same"] == "skip", dec["same"])
    check("云端更新才覆盖", dec["newer"] == "upd", dec["newer"])

    # ---- 已上传的记录：编辑时坐标锁死（服务端按不变式拒绝改坐标）----
    pg.evaluate("""async () => {
      const s = (await S.all()).find(x => x.sample_id === 'EDIT-SYNC');
      openSamEdit(s);
      document.getElementById('samedit_edit').click();
    }""")
    pg.wait_for_timeout(900)
    locked = pg.evaluate("""() => ({
      pick: $('btn_pick').disabled, gps: $('btn_gps').disabled,
      sid: $('f_sid').value, lat: $('f_lat').value})""")
    check("已上传的记录不给改坐标", locked["pick"] is True and locked["gps"] is True, str(locked))
    check("编辑带出原编号", locked["sid"] == "EDIT-SYNC", locked["sid"])
    pg.evaluate("() => { $('f_lat').value = '-13.1000'; }")
    pg.click("#btn_save")
    pg.wait_for_timeout(900)
    kept = pg.evaluate("""async () => {
      const s = (await S.all()).find(x => x.sample_id === 'EDIT-SYNC');
      return {lat: s.latitude, toast: $('toast').textContent};
    }""")
    check("改坐标保存被拦下", abs(kept["lat"] - (-13.03)) < 1e-9, "lat=%s" % kept["lat"])
    check("给了明确的提示", "坐标不能改" in kept["toast"], kept["toast"][:40])
    pg.evaluate("() => exitEdit()")

    # ---- 用同一个编号重新记：墓碑撤掉 ----
    ctx.set_offline(True)
    pg.click('nav button[data-pg="pg-form"]')
    pg.wait_for_timeout(600)
    pg.evaluate("""() => {
      document.getElementById('f_kind').value = 'marker';
      applyKind();
      document.getElementById('f_sid').value = 'DEL-PEND';
      document.getElementById('f_lat').value = '-13.0200';
      document.getElementById('f_lon').value = '30.4200';
      document.getElementById('f_mark').value = '矿点';
    }""")
    pg.click("#btn_save")
    pg.wait_for_timeout(1200)
    check("保存后弹编号确认", pg.is_visible("#sidmodal"))
    pg.click("#sid_keep")
    pg.wait_for_timeout(1500)

    again = pg.evaluate("""async () => {
      const rows = await S.all();
      const tombs = await tombAll();
      return {n: rows.filter(s => s.sample_id === 'DEL-PEND').length,
              tomb: tombs.some(x => x.id === 'DEL-PEND')};
    }""")
    check("同号记录重新存好", again["n"] == 1, "%d 条" % again["n"])
    check("墓碑已撤掉", again["tomb"] is False)

    check("无脚本错误", not errs, errs[:1])

    # ---- 记录表页也认这份墓碑：删过的编号不许再出现在清单里 ----
    pg.goto(BASE + "/sampling_history.html", wait_until="load", timeout=60000)
    pg.wait_for_timeout(2500)
    hist = pg.evaluate("""async () => {
      const mk = (sid) => ({sample_id: sid, kind: 'sample', sample_type: '岩屑',
        sample_time: '2026-12-05T09:40:00', latitude: -13.04, longitude: 30.44,
        assays: [], description: 'x', remark: '', recorder: '测试', photos: [],
        status: 'synced', created_at: '2026-12-05T09:40:00'});
      await S.put(mk('HIST-DEL'));
      await S.put(mk('HIST-KEEP'));
      const t = (await store.get('samp_deleted_v1')) || [];
      t.push({id: 'HIST-DEL', at: Date.now()});
      await store.set('samp_deleted_v1', t);
      await refreshSampleCache();
      await buildRows();
      return rows.map(r => r.sample_id);
    }""")
    check("记录表页藏起删过的编号", "HIST-DEL" not in hist, str(hist[:5]))
    check("没删的记录还在", "HIST-KEEP" in hist, str(hist[:5]))

    ctx.set_offline(False)
    b.close()

print("PASS" if not bad else "FAIL (%d)" % bad)
sys.exit(1 if bad else 0)
