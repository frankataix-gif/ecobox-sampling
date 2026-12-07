# -*- coding: utf-8 -*-
"""测试公用开场：第一次打开会被「你是谁」弹层挡住，先登记一个记录人再刷新。"""

BOOT = """async (n) => {
  await store.set('user', n);
  await store.set('user_login', n);
  await store.set('recorder', n);
  await store.set('first_setup_ok', 1);
}"""

SUPPRESS = """() => {
  const m = document.getElementById('loginmodal');
  if (!m) return;
  m.classList.add('hidden');
  new MutationObserver(() => {
    if (!m.classList.contains('hidden')) m.classList.add('hidden');
  }).observe(m, {attributes: true, attributeFilter: ['class']});
}"""

HIDE = "() => document.getElementById('loginmodal').classList.add('hidden')"

# UI 用例的输入必须是确定的：线上 D1 里还有别人的记录（含历史测试残留），
# 一拉下来 PLAT 就不再等于「打包快照 + 本机刚传的」。要测同步本身的用例别调这个。
def freeze_platform(ctx):
    """挡掉开机自动下拉，让平台池只由 records.json 快照 + 本机记录决定。"""
    ctx.route("**/api/samples*", lambda route: route.abort())
    ctx.route("**/sampling/api/samples*", lambda route: route.abort())



def as_user(pg, name=None, wait=2500, suppress_login=False):
    """登记一个记录人再刷新。name 留空就用人员名单里的第一个。"""
    if not name:
        name = pg.evaluate("() => ((window.PEOPLE || [])[0] || {}).name || '测试记录人'")
    pg.evaluate(BOOT, name)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(wait)
    # 名单来自后台，名字不在名单里会再弹一次
    pg.evaluate(SUPPRESS if suppress_login else HIDE)
    return name
