"""设置页：七块各归其位、重复入口只留一个、无入口的登录已接上。"""
import sys

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
UA = ("Mozilla/5.0 (Linux; Android 12; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
WANT = ["出发前", "桌面图标", "同步与云端", "备份与恢复", "记录人与本机", "本机数据", "版本与帮助"]
bad = 0


def check(name, ok, extra=""):
    global bad
    print("  %-30s %s %s" % (name, "OK" if ok else "FAIL", extra))
    if not ok:
        bad += 1


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA,
                        is_mobile=True, has_touch=True, device_scale_factor=2)
    pg = ctx.new_page()
    pg.goto("https://sampling.ecoboxmine.com/", wait_until="load", timeout=60000)
    pg.wait_for_timeout(4000)
    pg.click('nav button[data-pg="pg-set"]')
    pg.wait_for_timeout(1200)

    titles = pg.eval_on_selector_all("#pg-set .card h3", "els => els.map(e => e.textContent.replace(/^[^\\u4e00-\\u9fa5]+/, '').trim())")
    check("卡片归为七块", titles == WANT, " / ".join(titles))

    # 备份卡片里「从文件恢复」只该有一个入口
    dup = pg.eval_on_selector_all('#pg-set button[id="btn_migrate"]', "e => e.length")
    imp = pg.eval_on_selector_all('#pg-set button[id="btn_import"]', "e => e.length")
    check("恢复入口不重复", dup == 0 and imp == 1, "migrate=%d import=%d" % (dup, imp))

    # 出发前清单仍在，且能一键准备
    items = pg.eval_on_selector_all("#prep_list .prepitem", "e => e.length")
    check("出发前清单完好", items >= 4, "%d 项" % items)
    lens = pg.eval_on_selector_all("#prep_list .prepitem .pt span", "els => els.map(e => e.textContent.trim().length)")
    check("清单状态够短", max(lens) <= 18, "最长 %d 字" % max(lens))
    check("一键准备仍在", pg.is_visible("#btn_prep_all"))

    # 记录人可切换（原来有弹窗但没有入口）
    pg.click("#btn_login")
    pg.wait_for_timeout(600)
    check("切换能打开登录框", pg.is_visible("#loginmodal"))
    pg.click('#login_users button[data-n="frank"]')
    pg.fill("#login_pwd", "123456")
    pg.click("#login_ok")
    pg.wait_for_timeout(900)
    who = pg.inner_text("#set_user")
    check("切完记录人同步显示", who.strip() == "frank", who)

    # 云端状态说人话，且「测试旧云端连接」收进折叠里
    st = pg.inner_text("#cloud_state")
    inside = pg.eval_on_selector("#btn_synctest", "e => !!e.closest('#adv_box')")
    check("云端状态说清楚", any(k in st for k in ("云端已就绪", "还没登记", "当前离线")), st[:20])
    check("旧云端测试收进折叠", inside)

    # 起始页偏好仍在
    before = pg.evaluate("async () => await store.get('start_map')")
    pg.click("#set_startmap")
    pg.wait_for_timeout(700)
    after = pg.evaluate("async () => await store.get('start_map')")
    check("起始页开关生效", before != after, "%r -> %r" % (before, after))
    pg.click("#set_startmap")
    pg.wait_for_timeout(500)

    # 资料入口搬到了各自该在的地方
    pg.click('nav button[data-pg="pg-list"]')
    pg.wait_for_timeout(700)
    hist = pg.eval_on_selector_all('a[href="sampling_history.html"]', "e => e.length")
    check("数据页有完整历史入口", hist >= 1, "%d 个" % hist)
    pg.click('nav button[data-pg="pg-geo"]')
    pg.wait_for_timeout(900)
    lic = pg.eval_on_selector_all('a[href="licences.html"]', "e => e.length")
    check("地质页有资料入口", lic == 1, "%d 个" % lic)

    # 设置页不再有资料链接（原来的重复点）
    pg.click('nav button[data-pg="pg-set"]')
    pg.wait_for_timeout(800)
    inside = pg.eval_on_selector_all('#pg-set a[href="licences.html"], #pg-set a[href="sampling_history.html"]', "e => e.length")
    check("设置页不再重复资料链接", inside == 0, "%d 个" % inside)
    check("危险操作仍在最后", pg.is_visible("#btn_wipe"))
    b.close()

print("PASS" if bad == 0 else "FAIL (%d)" % bad)
sys.exit(0 if bad == 0 else 1)
