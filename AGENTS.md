# AGENTS.md · ecobox-sampling

> 给后续 agent 的最小须知：只放「怎么不犯错」和「什么不许动」，实现细节读源码。
> **这里不记逐日流水。** 旧版的日期账（2026-11～12 的事故经过与逐次改动）留在 git 历史里，要考古就
> `git log -p AGENTS.md`。改完一个功能，更新对应小节，写清「现在是什么样 + 为什么不能改回去」，
> 不要再新开一段「某月某日改了什么」——那样只会越堆越臃肿、还没人看。

## 0. 干活方式

1. 一次一条命令，别把 build+test+deploy 串成一长串；长命令结束后壳子可能挂住，看到 "still running" 直接
   `reset=true` 重开，不要干等。
2. PowerShell 5.1 内联中文 / JSON 必乱码 → **写 `.py` 文件再跑**，脚本首部 `sys.stdout.reconfigure(encoding="utf-8")`。
   `py -3.12 - <<'PY'` 这种 heredoc 不支持，`py -c "…\"…\"…"` 里的引号也会被吃掉。
3. 改文件用 file_editor；不要用 `Get-Content` / `Set-Content` 循环改 UTF-8 文件（按 GBK 读，中文不可逆损坏）。
4. 先读真实文件再断言；不确定就问，不猜。
5. 本仓标准动作：改 → `py devtools/check_page.py sampling_helper.html sampling_history.html licences.html`
   （抓「同名函数声明两次」这类整页挂掉的错）→ 跑相关 `devtools/t_*.py` → `py devtools/bump_version.py`
   → `py ops/push_sampling.py` → 线上验收。
6. 临时脚本 / 截图放 `.agent_tmp/`、`.shots/`（都已 gitignore），别提交；`.commitmsg` 之类一次性文件用完删掉。
7. **`git commit -m "中文…"` 同样会乱码**（命令行按 GBK 传进去，再被当成 UTF-8 解码，提交信息变成二次乱码）：
   用 file_editor 写 `.agent_tmp/_msg.txt`（UTF-8），再 `git commit -F .agent_tmp/_msg.txt`。写错了就
   `git commit --amend -F`，别用 `-m` 补救。

## 1. 这个仓库是什么

单文件离线 PWA 采集工具 + 静态站 + 地理数据包。`ops/` 里同时躺着**取样 Worker**（`sampling_worker.js` /
`sampling_api.js`）和**工作台**页面源码（`index.html` / `worker.js` / `licence.html`）。

- 生产：`https://sampling.ecoboxmine.com/`（Worker `ecobox-sampling` 的自定义域，**对外只宣传这个**）。
  旧入口 `https://ops.ecoboxmine.com/sampling/` 仍可用：同一 Worker、不同 route，与主域**不同源**
  （IndexedDB 各自独立），但云端 D1 是同一份，所以换地址不必再导出导入。
- account `dff446b2b98a38ac2b82263e3ff14da9`；D1 `9c9f6539-a564-461c-8ba8-e04a2f7eb198`（与工作台共用）；
  R2 `ecobox-finance`（binding `PHOTOS`）。
- **不要从这个仓部署 `ecobox-ops`**：工作台的整版构建 / 财务 / 动态属于它自己的流程。这里只改
  `sampling_worker.js`、`sampling_api.js` 和 R2 里的静态文件。route 比工作台的 `ops.ecoboxmine.com/*` 更具体，
  先命中，所以工作台重部署不会打断取样。

## 2. 部署（sampling）

- 命令文本里必须出现 `CLOUDFLARE_API_TOKEN` / `CLOUDFLARE_OPS_TOKEN` 键名，系统才会注入 token；
  **终端 reset 会清空环境变量**，重跑时键名要重新出现在命令里。
- token 存本机：`py -3.12 ops/cf_env.py status|save|print|clear`（Windows DPAPI 加密，落在
  `%USERPROFILE%\.ecobox\cloudflare_api_token.bin`，仓库外）。发布前：
  `$env:CLOUDFLARE_API_TOKEN = (py -3.12 ops/cf_env.py print)` 再跑 `push_sampling.py`。
  所需权限：R2 Storage:Edit、Workers Scripts:Edit、Account Settings:Read、Zone Workers Routes:Edit、Zone:Read。
- `py -3.12 ops/push_sampling.py`：`node --check` → 按内容 SHA-1 增量上传（`.cache/uploaded.json`，本地没记录时
  先拉 R2 名单按「同名同大小」认领）→ 8 线程并发 PUT → 确保 route → 线上校验（`version.txt` == `APP_VER`、
  `.html` 必须 `no-store`、`x-served-by` 确实是本 Worker），任何一条不过就非 0 退出。
- 参数：`--files-only`（只传静态）、`--code-only`（只换 Worker）、`--no-verify`、`--check`、
  `--records-from <file>` / `--no-records`（记录表快照，见 §10）、`--force`。
- 部署成功与否只看线上校验结果 / `version.txt`，别看退出码：跨境链路偶发超时，`call()` 已做 300 s × 3 次重试，
  并把页面和 `version.txt` 排在最前面先传。中断了直接重跑，幂等。
- **新增静态文件必须同时加进 `push_sampling.py` 的 `FILES` / `DIRS`**，否则线上 404；`sampling_sw.js` 的
  `PAGES` / `STATIC` / `CONFIG` 也要对得上。
- 缓存头：`*.html`、`*.js`、`version.txt` 一律 `no-store`（否则「立即更新」永远拿不到新版本），其余 1 小时。
- 请求分流：`/api/*`（独立域）和 `/sampling/api/*`（旧路径）先进 `handleApi`，其余走静态；取样页不需要登录态。
- 工作台入口：`ops/index.html` 顶部 tab 末尾的「🧪 取样」按钮（`data-ext`）新窗口打开 `/sampling/sampling_helper.html`。

## 3. 版本号只有一个入口

- **永远只跑 `py -3.12 devtools/bump_version.py`**：它一次改页面 `const APP_VER`、设置页显示版本、
  `sampling_sw.js` 的 `CACHE=sampling-vNN`、`version.txt` 四处。手改 `version.txt` 会导致
  `checkUpdate()`（`version.txt > APP_VER`）永远为真 → 底部「有新版本」点了还弹、无限追问。
- 兜底：`push_sampling.py` 的 `version_check()` 上传前比对 `version.txt` 与 `APP_VER`，不一致直接拒绝上线。
- 用户侧：`applyUpdate()` 点完把该版本静默 30 分钟（`updSnoozedVer`）；设置页「🔄 现在更新」始终可见。
- 更新入口三处必须同时亮：底部条、导航「设置」红点（`#setdot`）、设置页 `#btn_now`，都走 `applyUpdate()`。
- 看门狗：`devtools/t_version_sync.py`（本地/线上 `version.txt`、`APP_VER`、SW 缓存名）、
  `devtools/t_update_bar.py`（打开 5 秒不弹新版条 + 版本漂移时部署被拦）、
  `devtools/t_update_fresh.py`（旧缓存顶掉普通打开但 `?fresh=` 必须穿透；落地后参数被抹掉；
  更新没生效要红条报出来）。
- **「立即更新」= 清缓存 + 注销 SW + `?fresh=<ts>` 重载**：`sampling_sw.js` 对带 `fresh` 的导航请求
  一律走网络（不走 cache-first），否则 iOS 加到桌面后会一直拿到旧页面。落地后页面自己
  `history.replaceState` 掉这个参数，别让它留在地址栏/桌面快捷方式里。
- **更新自检**：点更新前把当前版本写进 kv `upd_from`；重载后版本没变 = 老页面还在
  → `updStuck=true`，底部条变红、按钮换成「再清一次缓存」，且不能被 `checkUpdate()` 的
  定时检查冲回黄色。读一次就清标记，避免每次重载都红。

## 4. 取样 Worker 与 API

- 端点（`sampling_api.js`，两个前缀 `/api/*` 与 `/sampling/api/*` 共用）：
  - `GET /api/health`
  - `POST /api/device` 首次登记换 token；`POST /api/device/label` 改设备名
  - `POST /api/sync` 记录 / 行程批量上行；`PUT /api/photo/<sid>/<idx>` 照片直传 R2 `sampling/photos/`
  - `DELETE /api/sample/<id>` 软删除
  - 下行：`GET /api/samples?since=<ISO>&limit<=200`（`items[]` 带 `rev`、`photos[].url`、`deleted`）、
    `GET /api/photo/<sid>/<idx>`（`<img>` 带不上 Authorization，这条公开读，靠 `sample_id`+`idx` 定位）、
    `GET /sampling/api/photos/<sid>`（只回 idx/size/url 的照片清单，给记录表/App 用）
- **表由 Worker 自建**：`ensureSchema()` 首次请求跑 `CREATE TABLE IF NOT EXISTS`，表名统一 `samp_` 前缀
  （`samp_samples` / `samp_photos` / `samp_trips` / `samp_trip_points` / `samp_devices` / `samp_revisions` /
  `samp_geo_catalog` / `samp_geo_packs` / `samp_migrations`）。加字段不需要控制台权限，发一版即可。
- **身份不挡路**：手机端本地生成 `device_id`，第一次联网静默换长期 token 存 kv `device_creds`；断网照样取样，
  记录排队；没授权时同步标 `failed` 并提示「需要访问令牌」，补上后点「同步」补传，数据不丢。
  记录人字段可空，空值落「未署名」。
- **GPS 与采样时间不可改**：接口层直接拒绝（`immutable_gps` / `immutable_time`），只允许改备注、描述、含量、照片。
- **照片 URL 必须跟入口前缀**：`handlePull` 用 `url.pathname` 判断当前是 `/api` 还是 `/sampling/api` 再拼
  `photos[].url`；写死 `/api/photo/...` 会在 `ops.ecoboxmine.com/sampling/` 上 404（那是工作台的 route）。
  `devtools/t_cloud_pull.py` 断言了这一点。
- **列表接口不许 N+1**：`handlePull` 的一页最多 200 条，照片必须一条 `IN (...)` 批量取回（D1 单语句上限
  100 个绑定参数，按 90 分批）再在内存里分组。之前逐条查 `samp_photos`，一页要 30–50 秒，手机上表现为
  「开机同步不动」；`t_cloud_pull.py` 有「拉一页 200 条在 8 秒内」的耗时断言兜底。
- 静态部分：ETag/304、防目录穿越、`x-served-by: ecobox-sampling`。

## 5. 数据模型不变式（不许动摇）

- **两个数据源互不重叠**（2026-12 模型）：
  - 「平台取样点」= 已上传到 ops 平台的公共数据，`platformPool()` 合成 = `records.json` 快照 + 本机
    `status==="synced"` 的那几条（刚传上去、快照还没更新）。地质页卡片、`grp:samp` 图层、地图蓝点
    都只读这个池子（`PLAT`）。
  - 「本机未上传」= `status` 为 `pending` / `failed` 的记录，只出现在「数据」页和地图上的橙点。
    「数据」页不列已上传的历史（`drawList()` 直接跳过 `synced`），也没有状态筛选了。
  - 已上传记录在本机留一份副本但界面不可见，需要时 `await restoreUploaded()` 把它们退回待上传。
- **地图两层分开画**：先画本机未上传（橙 `#f97316`、失败深红 `#dc2626`），再画平台蓝点
  （`#1d4ed8`），`#mapstats` 也是 `🟠 n · 🔵 m` 两段计数。
- **地质页没有「取样记录」卡**：区域汇总 / 本机 vs 记录表分组都已删除，不要再加回来。
- **`sample_id` 是唯一键**：本机 IndexedDB、云端 D1、记录表快照三处都按它对齐，改格式等于三边全断。
- **本机记录优先**：`pullCloud()` 只补不改——`sample_id` 已存在且本机 `status!=="synced"` 的一律跳过，
  服务端 `rev` 不更高的跳过，`deleted` 的本地删掉。野外录的东西绝不能被云端旧版本盖掉。
- **GPS + 采样时间不可改**（见 §4）。编辑旧记录只动备注 / 描述 / 含量 / 照片。
- **取样记录不写矿证归属**：只留 `captured_licence`（采集时所在地块快照，仅"位置参考"）。需要"证内评价"在
  分析端做点在多边形内，不写回取样表；详情 / 列表 / CSV 都没有矿证列。
- **照片两处都有**：原图 Blob 留本机 IndexedDB（离线可看），R2 存副本；`mirrorPhoto()` 再放一份到媒体库
  `ecobox-media`（记录表读那里）。断网或失败不影响取样同步，`mirrorBackfill()` 启动 8 秒后每轮补最多 8 张。
- **列表 / 地图 / 导出各走各的源**：数据页和地图橙点走 `S.all()` 里未上传的那部分，地质页和地图蓝点走
  `platformPool()`（`PLAT`）。不要反过来把两边合并成一份——合并过一次，界面上就分不清哪些传上去了。
- **删除是软删**：云端标 `deleted` 行不物理删，本机留墓碑（`samp_deleted_v1`）防止重新导入时复活。
- **kv 键名不要随手改**：老设备升级上来读不到旧数据就等于丢记录。
- **数据文件两套**：`licences.json` / `areas.json` 是公开的（随站发布）；`licences.local.json` / `areas.local.json`
  只在本地（已 gitignore），`loadData()` 用 `jgetOpt` 容错合并，`mergeBy()` 规则是**本地优先、公开兜底**。
  `devtools/build_public.py` 里对 `licences.json` 出现非公开矿证直接 `SystemExit`，别把它改成静默过滤。
  `licences.json` 由 `devtools/build_licences.py` 从工作台「资产 → 矿证」的存档 JSON 生成（字段 / 坐标顺序见 §7）。
- **换地址 / 换手机没有自动同步**：两个源不共享 IndexedDB，只能「旧地址导出完整备份 JSON → 新地址导入」
  （`applyBackup()`：按 `sample_id` 去重、照片 base64 回存 Blob、`trips` 按 `t0` 去重，重复导入幂等）。
  回归 `devtools/t_migrate.py`。

## 6. 页面结构

- 底部 5 项：`pg-form` 取样 / `pg-list` 数据 / `pg-map` 地图 / `pg-geo` 地质 / `pg-set` 设置。
  高度由 `:root{--navh:64px}` 统一控制（`nav`、`main` 的 `padding-bottom`、底部提示条全部引用它）。
- **首屏默认地图**：无 `cur_page` 时走 `kv.start_map`（默认 1）→ 进 `pg-map`；刷新仍回上次停留页。
  `kv.cur_page` 为 `pg-list` 直接落数据页，`pg-track` 映射到 `pg-form` + 行程视图（`kv.form_tab` 记住子视图）。
- 取样视图两栏（`#formtabs` 切换，`setFormTab("cur"|"trip")`）：录入表单 / 行程（轨迹 + 历史行程）。
  草稿自动保存：`kv.draft` + `kv.draft_photos`（照片 Blob），切页 / 切后台 / 刷新后恢复，保存或清空后清除，
  半天以上视为过期；**编辑旧记录期间不写草稿**（避免被当成新记录）。
  草稿里 `desc`（描述）和 `remark`（折叠备注）都要存——只存 `remark` 时，现场最常写的「描述」一刷新就没了。
  `draftEmpty()` 决定「空不空」，只有真空才把 `kv.draft` 置 `null`；注意 `#f_mark` 是没有空选项的 `<select>`
  （默认「桥」），只有 `kind==="marker"` 时它才算用户填的内容，否则每次都会留下一个「未填内容」的空壳草稿
  （数据页上就是一张点进去什么都没有的卡）。旧版存下的空壳在读到时顺手 `clearDraft()`。
- 记录人由登录锁定：`ACCOUNTS` 写在 HTML 里（离线无后端，已知取舍），`#f_recorder` 只读，软件内无切换入口。
- 数据页（`sampling_history.html`）= 全部现场记录：本机样品 + 标记点（可编辑）、云端独有（只读，「☁️ 云端」
  标，点开自动 `ensureLocal` 落库后可编辑）、行程（可回放 / 编辑）、未保存的草稿（置顶一条）。
  筛选：搜索（编号 / 备注 / 地区 / 元素）+ 类型 / 维护状态 / 同步状态 chips；卡片显示 4 个化验值、照片数、AI 标记。
- 数据页（`#pg-list`）**必须铺满到导航条**：`fitListFrame()` 按 `window.innerHeight - 顶部 - navH - 16`
  给 `#pg-list` 设 `min-height`，`#empty_tip` 用 `margin:auto 0` 在剩余空间里居中。
  记录少 / 0 条时页面原先缩在屏幕上半截、底部跟其它 tab 对不齐（用户原话「底部往上移了很多」），
  改动后 `secBottom` 与「采集」页一致（差 5px 内），`devtools/t_listfill.py` 守着这条
  （0 条、1 条、切页回来都要 ≤40px 留白）。别把 `#pg-list` 的 `display:flex;flex-direction:column` 删掉，
  否则 `margin:auto` 失效、空状态卡片又会贴回顶部。
- 设置 4 张卡（按「我是谁 → 出门前 → 平时 → 排障」）：👤 我（`#set_user` / `#btn_login` / `#set_startmap` / `#set_device`）、
  🚦 出发前（`#prep_list` 三项 + `#btn_prep_all`，旧云端地址与令牌收在 `#adv_box`）、
  💾 数据（统计、云端状态、备份 / 恢复 / 从云端恢复、GPX/KML/CSV、体检、清空）、
  ℹ️ 关于（版本 / 检查更新 / 安装步骤 / 使用说明）。`licences.html`（赞比亚矿权介绍）不再有页面入口，只能直接访问 URL。
- 地图：`#mapstats` 显示「🟠 样品数 · ▲ 标记数 · 🔵 平台点 · 📜 矿证数」（每项为 0 就不显示，全空写「🪨 无点」），
  `map._draw()` 末尾刷新；进页面先 `refreshSampleCache()`。`showMapPop()` 只读卡片，`tapInspect()` 在 pointerup
  里按 26px 找最近点，没点中取样点再看是不是点在矿证范围里（`showLicPop()`）。
  右侧**只有三个按钮**：＋ / － / ◎定位（图层开关、文字标注、跳转全在地质页，避免两套开关不同步）。
- 旧地址条：`ops.ecoboxmine.com/sampling/*` 上出现「已搬到 sampling.ecoboxmine.com」，`bottom` 取 `nav` 实际高度 +8，
  点「知道了」写 `kv.moved_notice`。
- 坑：`$("id").onclick=…` 是顶层语句，删元素忘删绑定会抛错并让**该 script 后面所有顶层绑定全部不执行**
  （按钮集体失灵）。改完设置页 / 导航必跑一遍页面检查。

## 7. 地质页：图层、多图幅、野外目标

- `pg-geo` 顶部是三档分栏（`#geo_tabs`，状态存 `kv.geo_tab`），每档只列自己那几张卡：
  - **区域资料**（`region`，默认）：图幅切换条 `#reg_chips` → 一张图幅一张卡 → 🗺 区域地质
    （🎯 野外目标整卡已于 2026-12 下线，正在重新整理，见本节末尾）
  - **全国数据**（`national`）：🛣 道路（全国路网 + 加粗描边）→ 📥 离线底图（地理图 / 卫星图 / 最新影像）
  - **项目数据**（`project`）：📜 矿证 → 📍 取样点 → 🏭 Serenje 厂区（内置）+ 自建项目 + ➕ 新建项目
- **区域资料按地质图幅归类（不是按资料包文件）**：`regions()` 把 `areas.json` 的每条矿区当成一张图幅
  （`Serenje 1330NW` = `serenje_1330nw`，`map_pack` 挂到 `geo_packs/serenje.json`），范围取矿区 `bbox`；
  没编进 areas 的包用 `pack:id` 单列一条。**范围内的东西都挂在这张图幅下**：
  `licsIn()`（矿证按 `area.licences` 点名，没点名就用包围盒中心落在区域内）、`sampsIn()`（取样点按坐标
  落进图幅 `bb`）。图幅范围取 `areas.json` 的 `bbox`，
  **不是**资料包自己的 `b`——两者不一样时按图幅算（`t_region_scope.py` 用压边点验证这一点）。
  `areaAt()` 相邻图幅压边时取面积小的那张，和 `packAt()` 同一套规矩。
  新增一张图 = 资源包里加一个 `geo_packs/<id>.json` + `index.json` 一条 + `areas.json` 一个矿区
  （`id` / `name` / `bbox` / `map_pack`），页面不用改代码。
- **看图幅 ≠ 上图**：`#reg_chips` 里的 `GREG`（存 `kv.geo_region`，`""` = 全部图幅）只决定「在看哪一张」，
  图幅卡上报的条数（矿证/取样点）跟着收窄；地图上画什么仍由 `REG.sel`（`kv.region`）决定。
  「选择上图」/「📍 定位」才改选区。**别把两个状态合并**：合并后想查某张图幅的资料就会顺手把它画到地图上。
- **矿证 / 取样点两张卡在「项目数据」档，不随图幅收窄**：它们列的是平台上的全部数据，定位也是全局的
  （`data-jump="lic"` / `"samp"` → `JUMP.lic` / `JUMP.samp`）。图幅卡里那行「矿证 N · 取样点 M」只是这张
  图幅范围内的条数（`licsIn()` / `sampsIn()`），别把它当成列表。想按图幅看数据就点图幅卡，别再把两张卡挪回区域资料档。
- **`pg-geo` 里只有 `#geo_page`，没有第二级大标题**：页面一进来就是三档分栏，别再加 `<h2>⛰ 地质图</h2>`
  和「勾选后地图上直接显示…」那段说明——手机上白占一屏，卡片本身已经写清开关含义（`t_geo_cat.py` 盯着）。
- **分栏按钮是手指热区**：`#geo_tabs button` 单独给到 `min-height:46px / font-size:15px`（`.tabs` 基础 38px
  留给采集页的取样/行程两档，别一起改大，那边要省纵向空间）。按钮带 `touch-action:manipulation`
  （去掉 300ms 双击缩放延迟）和 `:active` 反馈；点档时先 `markTab(k)` 立刻点亮再 `renderGeoPage()`，
  否则要等读本机数据（20–40ms，弱机型更久）才变色，现场会觉得「点了没反应」。
- **分栏是 sticky 的**：`#geo_tabs` 用 `.tabs` 那套样式 + `position:sticky`，`top` 由 `stickH()` 算
  （页头 + 离线提示条的真实高度，提示条显隐时 MutationObserver 跟着改）。切档后 `geoTop()` 把页顶到分栏下面。
  **不要退回「整页重排」**：`renderGeoPage()` 会因后台补齐路网 / 换底图被反复调用，画完用 `window.scrollY`
  原样放回；勾图层只走 `setLayer()` 不重排，否则现场点一下开关就被弹回页首。
- **每张卡只写自己那几层**，全量加起来不重不漏（`allLayers()` = 三档 `input[data-lay]` 之和，`t_geo_cat.py` 盯着）。
  页面按钮和自动化都走 `geoTab(k)`（切档 + 重渲染 + 存 `kv.geo_tab`），不要在测试里点 DOM 之外另开路径。
- **`grp:veins`（实测矿脉）已下线**：资料包里仍带 `geo.veins`（Serenje 2 条），但页面不读、不画、也不给开关。
  那两条没有化验值、也没有归属说明，现场勾出来只是一条品红线；真要恢复，把 `GEO_GROUPS` 一行、
  `applyRegions()` 的合并、`geoLine` 的计数和画布上的绘制一起加回来（`t_projects.py` / `t_geo_cat.py` 盯着它别回来）。
- **`grp:occs` 叫「地质图矿点」，不许简写回「矿点」**：那层是图幅资料包里自带的矿产地记录
  （只有名称/矿种/坐标，点不动），和「📍 取样点」（我们自己采的，有化验值和照片）、
  还有记录类型里的「矿点/民采点」（一条取样记录的分类值）是三个东西。三处文案
  （图层行、图幅卡家底行、🗺 区域地质的说明段）要一起保持这个叫法（`t_geo_cat.py` 盯着）。
- **项目 = 一块地 + 一组图层**：`PROJ_BUILTIN`（Serenje 厂区，`builtin:1`，不可删）来自资料包里的
  `DESIGN` / `CONTOURS` / `PARCELS`；自建项目存 `kv.geo_projects`，每条
  `{id,name,note,layers:[layerId],bb:[latMin,lonMin,latMax,lonMax]}`。`bb` 取建项目时的地图视野
  （`viewBB()`，没进过地图就取已选区域的并集）。「📍 定位」先把 `layers` 全部打开，再
  `goMapJump(p.jump)`（内置）或 `goMapJump("bb", p.bb)`（自建）。删项目不动 `layer_sel`。
- **道路、全国底图、矿证/取样点/土地证地块不进项目**：道路是全国的，矿证/取样点/土地证地块在「项目数据」档里
  各有自己的卡（`PJ_STANDALONE` + `pjStandalone()`），`projPickable()` 把 `grp:nroad` / `grp:roadbold` /
  `grp:lic` / `grp:samp` / `grp:parcels*` 和已被别的项目占用的层都排除掉；老项目里存过的这些层渲染时也滤掉，
  免得同一层出现两个开关。
- **土地证地块按土地类型分开，一类一张卡**：包内 `parcel_meta = {default, types:[{id,name,zh,note}]}`，
  本地区只有一类 `mute-farm` /「Mute Farm land」。图层 id 由类型决定——默认类型沿用 `grp:parcels`，
  其他类型是 `grp:parcels:<id>`（`parcelKey()` / `parcelTidOfKey()`），这样老的 `kv.layer_sel`、
  项目里的图层数组不会因为改名失效。新增地区要加类型时改包里的 `parcel_meta` 就行，代码不用动；
  没带 `parcel_meta` 的老包会按默认类型兜底（`applyRegions()` 末尾），不至于把地块藏起来。
  编号里的空值/`0` 占位、以及同坐标重复的编号不画也不计数（源图里有一批）。
- **土地证 ≠ 矿证**：矿证是采矿权范围（红线），土地证是地表土地权属（绿面 + 界线），两种卡别合并、文案别混。
- **卡片顺序就是页面顺序**，现场从上往下一条条确认，不提供批量开关。
- **矿证是一个整体，不逐条列**：卡里只有「📜 矿证边界」一个开关（`grp:lic`），勾上就把
  `LIC_ROWS` 里全部有边界的证一起画到地图上，关掉一张都不画。40 多个证逐条列出没人看得完，
  曾经做过逐张勾选（`kv.lic_sel`），已经被这个总开关取代，**不要再加回逐证勾选**。
  卡头只报数量：`${LIC_ROWS.length} 个证 · N 家公司`。
- **矿证以台账为准，几何只是兜底**：`licences.json`（工作台「资产 → 矿证」导出 → `devtools/build_licences.py`）
  一条 = 一个证。`LIC_META` 是编号 → 台账行；`LIC_LIST` 是台账全部（含还没边界的证，只用来数数）；
  `LIC_ROWS` 只放有边界、能画的。内嵌的 `LICENSES` 是旧版打包的几何，台账给了 `ring` 就覆盖它。
  - 台账坐标是 **GeoJSON 顺序**（`ring=[[lon,lat],…]`、`bbox=[minLon,minLat,maxLon,maxLat]`），
    `ringFromMeta()` / `bbFromMeta()` 进 App 时翻成内部 `[lat,lon]`，别在别处再翻第二次；只给角点没给 `bbox` 时
    `bbOfRing()` 兜一个粗筛框。
  - 没有边界的证不上图（`LIC_LIST − LIC_ROWS` 那几条），卡里只在提示文案里报个数。`t_licence_ledger.py`
    就是拿一份假台账（新证 / 无 bbox / 无边界三种）跑这条链路。
- **内部 bbox 一律 `[latMin,lonMin,latMax,lonMax]`，数据文件一律 `[lonMin,latMin,lonMax,latMax]`**。
  翻只翻一次：矿证走 `bbFromMeta()`，区域包走 `regBB()`（`p.b` → 内部）。除了这两处，
  任何地方再自己索引 bbox 都是错的——两边数值都合理，顺序错了不会报错，只会「查不到」。
  `t_targets.py` 逐包断言这个置换。
- 图层开关 `LAYER = {img:{},grp:{}}` 存 `kv.layer_sel`，**缺省=显示**；`layerOn("grp:x")` / `layerOn("img:x")` 是唯一判定，
  `setLayer()` 改完立刻重绘。`DEF_OFF`（两套等高线、厂区设计、土地证地块）在新建仓 / 换设备时默认关。
- **等高线是两层两个开关，别合并**：包内 `contours[]` 用 `k` 区分——`site`（厂区实测 2 m，153 条，组 `grp:contours`）
  与 `region`（全矿证 DEM 5 m，273 条，组 `grp:regioncon`）。两者精度差一个数量级，混在一个开关里野外会把
  卫星反演的线当成实测线用。来源写在 `contour_meta.region`（licence / interval / src / vintage / covers），
  `applyRegions()` 落到全局 `CONTMETA`，图层行名字与副标题据此生成，并各自只数自己那部分（`layerCount`）。
  「项目数据」档里对应两张内置卡：Serenje 厂区（2 m 实测）、全矿证（5 m），各带定位按钮（`JUMP.plant` / `JUMP.regioncon`）。
  **计曲线步长 = `CONTMETA.interval * 5`，别写死 50**：改等高距时（10 m→5 m→2 m）不跟着变，图上就全是同色细线。
- **区域等高线只由 `devtools/build_contours.py` 生成**（默认 Copernicus GLO-30 的 COG 走 `/vsicurl/`
  只读本矿证窗口，`--interval` 定等高距，剪掉厂区，`--sheet docs/maps/xxx.pdf` 出 A3 图幅；`--dem terrarium`
  退回旧的 AWS 瓦片源），写完包会顺手把 `geo_packs/index.json` 的 `v` 一起升；只改包不改 index，老设备永远拿不到新图层。
  只重出图不改数据时加 `--no-pack`，否则白升一版 `v`、所有手机重下几百 KB。
- **`--merge 36413`：同一雇主的相邻证要一起算**。42881 的矩形中间挖掉了 36413，两张证并集 = 完整矩形
  （87.64 km²，0 个内部空洞，占外接矩形 99.5%），等高线必须连续覆盖，否则图上中间是一块空白，
  看图的人会以为是没数据。并集写进 `contour_meta.region.covers`；A3 图上自有证画**红色虚线界**（地形连续），
  不是自有证才打斜线填充。
- 绘制时 `region` 在 z<12 整层不画、z<13 只画计曲线（`interval*5`，5 m 时是 25 m）；
  高程标注先按屏幕距离去重（78×30 px 内只留一个）再落字，否则同一座山头能叠七八个 `1350m`。
- 相邻矿证的 `ring` 是 GeoJSON 顺序 `[lon,lat]`，画之前必须翻成 `[lat,lon]`——`build_contours.py` 早先直接
  `P(p[1],p[0])` 反着来，图上的 36413 被甩到非洲另一边。`--merge` 进来的自有证同样要翻。
- **定位的缩放按包围盒算，不写死档位**：`fitZoom()` 用要素包围盒反推级别。
  平台上 40 个取样点散在 4° 多里，写死 `z=11` 屏幕里一个点都没有。
- **「📍 定位到…」两个坑，都踩过**（`t_jump.py` 盯着）：
  1. `goMapJump()` 必须挂在顶层、并等 `JUMP[k]` 出现。它以前写在 `initMap()` 里，冷启动停在地质页
     （地图还没建）时按钮直接 ReferenceError，表现就是「点了没反应」。
  2. `initMap()` 一建图就发 GPS 请求，真机常常 1–3 秒后才回调。用户先点了定位的话，
     迟到的回调会把视野拽回当前位置。凡是用户自己动过视野（拖动、缩放、定位、底图切换、
     下载记录跳转、回放）都置 `map.pinned`，初始的 `setCenter()` 见到就放弃。
- **`labOn()` 是文字标注总开关，每一处 `fillText` 都必须过这道门**（图形照画、只省文字）。豁免只有一处：
  离线瓦片占位编号。改地图绘制后 grep `fillText` 逐条确认——本地无记录时漏门控测不出来。
- **地名 / 目标名一律走 `labDraw()`**：它带白描边、并做屏幕矩形避让（`labBox`），
  同一块地方只留一条最要紧的字。靶区名和 A/B/C 分区常落在同一个山头上，
  直接 `fillText` 会叠成一团糊（曾经就是这样，「A区·第二目标」和「B区·最优潜力」连成一串）。
  A/B/C 按 `abcDy` 错开三行，字母名只在最大那片面片上标一次。
- **没有资料分类面板**：分层是产品设定，卡片怎么写就怎么分，页面不提供改名 / 排序 / 新建。
  `kv.geo_cat` 与 `CAT` 运行时已删除；新图层直接写进对应卡片，不要再做「按类型自动归组」。
- **多图幅**：`REG.sel` 是数组（旧版存单个字符串，读取处一律 `Array.isArray(saved) ? saved : (saved ? [saved] : [])`）；
  `applyRegions()` 把每个包合并进 `GEO.*` / `ZONES` / `PARCELS` / `DESIGN` / `CONTOURS` / `GEOIMG`。
- **没勾的图幅绝不上图**：`renderRegChips()` 只渲染 `REG.list.filter(p => REG.sel.includes(p.id))`，
  不要写「一个都没选就全列出来」的兜底（历史上就是它让取消勾选的图幅又冒出来）。唯一入口是虚线 `＋ 区域` → `pg-geo`。
- **`kv.region` 存 `[]` 与「从未选过」含义不同**：`initRegions()` 只在 `saved === null` 时按视野 `autoRegion()` 勾一个；
  用户主动清空后存 `[]`，刷新必须保持空。
- `initRegions()` **启动即跑**，不能只在 `initMap()` 里（上次停在地质页刷新时地图还没建好）；`map` 为空时返回
  `false` 让 `initMap` 再补一次。
- 跳转集中在 `JUMP`（`initMap` 里赋值），地质页按钮走 `goMapJump(k, arg)`：先切页、等 `JUMP` 就绪再调用。
  `JUMP.tg(key)` 是单个野外目标，会先确保对应图层开着再缩过去。
- **图层开关只有一处**：各张卡片里的 `input[data-lay]`，没有第二份列表，
  也没有「全部显示 / 只留底图」这种批量开关（现场只该逐层确认）。

## 7.1 野外目标

这个 App 是**指导去哪取样、到现场核实**，不是地质分析工具。分类因此按「拿它做什么」分，
不按学科分（物探 / 化探 / 钻探那套在野外没用，已经砍掉）。

- **没有「我在哪」卡**：用户明确说这个功能没用，已连同 `whereCtx()` / `askPos()` /
  距离方位换算（`fmtDist`/`bearingTxt`/`segDist`/`distToParts`）/ `JUMP.me` 一起删掉。
  **别再提议加回来**，也别在目标行里偷偷塞「离我多远」——现场要知道位置就点地图上的 ◎。
- **「野外目标」整卡暂时下线（2026-12，重新整理中）**：`🎯 野外目标` 卡、`grp:zone`（靶区轮廓）、
  `grp:abc`（A/B/C 潜力分区）两个开关、取样/验证目标列表、`data-tg` / `data-tgbb` 定位、`JUMP.zone` / `JUMP.tg`
  全部从页面删掉；图幅卡也不再报「靶区 N · 野外目标 M」。**数据没删**：`zones` / `geo.abc` 照常进
  `ZONES` / `GEO.abc`，`targets()` 口径（下面几条）也留着，等用户定好新的分法再接回页面。
  `TGT_LAYERS_ON=false` 是这期间的上图总闸（`sampling_helper.html` 顶部），恢复时改 true 并加回图层行。
  `t_targets.py` / `t_region_scope.py` / `t_geo_cat.py` 盯着「别偷偷冒出来」，也盯着口径没走样。
- **野外目标只有两类**（`use`）：`sample` 取样目标 / `verify` 验证目标。
  **不设「限制区」**——用户明确说野外不需要「这块不能进」的信息，别再提议加回来。
- **不确定性决定线型**（`certainty`）：`measured` 实线（走过、测过）、`inferred` 虚线（图面 / 影像推的，
  必须现场核实）。地图上 `ZONES` 按 `certainty` 切虚线，这是野外最要紧的一条信息。
- 目标列表里 **A/B/C 潜力分区必须按字母合并成一条**（`targets()` 里那层 `abc[no]` 聚合）：
  一个分区由几十个面片拼成，逐片列出来就是六十多行。合并后**不能把各片首尾相接成一个环**
  （片与片之间没有连线，射线法会算到虚假的边上）；定位用 `bboxOf([t], s=>s.bb)` 取整组外接框。
- 标注字段用 `devtools/set_targets.py <包> --verify/--sample/--measured/--inferred <目标名>`，
  不要手改 `geo_packs/*.json`；改完脚本会自动把该包 `v+1`（设备缓存键含版本，不涨版本不更新）。
- `t_targets.py` 盯着：野外目标卡已下线（图层开关/目标列表/定位按钮/JUMP 都不许回来）、
  目标口径没走样（都有几何、只有两类、A/B/C 合并）、bbox 置换，以及「我在哪」不许复活。


## 7.2 13A 理论潜力区（pzones）

Serenje 1330NW 的 13A 物探潜力区已经进包（`geo_packs/serenje.json` 的 `pzones`，412 块，v8 起就有）。
它是**独立于 `zones` / `parcels` 的第 4 类面**：导入时只新增 `pzones`，不许覆盖原有的 `zones`、`parcels`。

- 数据字段：`{no, c(A–F 级), m(矿种 TaNb/Be/LiCs), t(构造单元), k(面积 km²), n(叠合矿种数), e(平均高程), d(距 42851 米), r(环), bb}`
  口径与桌面端导出一致，**别在外面重算坐标或重算面积**；`pzones_meta` 里写了分级含义。
- **野外按矿种找，不列单块**（用户明确要求）：App 只分钽铌 / 铍 / 锂三组（`PZ_MIN`），
  一块面只归最主的一个矿种（包里的 `m`）。图幅卡里就是三行：块数、面积、A–F 构成，各带「定位」。
  **不要把单块编号重新列进页面**——412 行在手机上没有用。
- chips 也是三个矿种，勾哪个画哪个（选择存 `pz_filt`，默认三种全开）；`PZ_FILT` 装的是矿种码。
- `PZ_MIN_COLOR` 管配色：钽铌紫 / 铍蓝 / 锂绿；线宽按 `n`（这块叠了几种矿），三种都叠的最粗。
  `A–F 级`只是叠合强度说明，参与文案不参与筛选。
- **抽稀只在多矿种同开时做**（`pzMinN`）：只看一个矿种一律全画，两个矿种 z<10 才留 `n≥2`，
  三个矿种 z<10 留 `n≥3`、z10–11 留 `n≥2`、z≥12 全画。单看一个矿种时永远填色。
  **单矿种被抽稀会让人以为没数据（踩过）**；`pzAt` 用同一把尺子，免得点在空白处却弹出没画出来的面。
- 潜力区「定位」之后最低给到 z10：整组范围铺满整张图幅时 `fitZoom` 会退到 z9，块小得看不见。
- 图层 id 是 `grp:pz`，不属于 `DEF_OFF`，所以默认开。
- 点地图上任意位置：先看取样点，再看潜力区（`pzAt` 在勾上的矿种里取**面积最小**的那块），最后看矿证；
  气泡头一行是「矿种 + 块号」，末尾带该矿种全区的块数与面积，并有「看X全部」直接定位整组。
- 顶上提示写清「理论、零实测支撑」，别让人当成矿体边界。
- `devtools/t_pzones.py` 盯着：条数 412、三个 chips、三行汇总、取消一个矿种后地图少画、定位落点、点面气泡。

## 8. 数据包与全国路网

- **`geo_packs/<id>.json`** 结构：`{id,name,v,geo{litho[{s,r,b}],bounds[{t,p,b}],abc[],faults[],veins[],occs[{p,s}]},
  zones[{no,zone,name,ring,bb,use,certainty}], rights[{no,ring,b}], geoimg[], design[], contours[],
  pzones[{no,c,m,t,k,n,e,d,r,bb}], pzones_meta{src,n,classes}`；坐标一律 `[lat,lon]`，环只存外环且不闭合。
  `use` 缺省 `sample`，`certainty` 缺省 `inferred`；两者都只影响显示与排序，缺了不会崩。
- **包里没有 `roads`**：早期 Chitambo 包内嵌的 635 段 OSM 道路与 `roads_national` 同源同覆盖（最近顶点距离中位数 0 m），
  只是同色重画一遍 + 96 KB。道路只有一处数据源，加道路样式只改 `nrDraw()`。
- **`v` 必须随内容升**：`regPack()` 发现本机缓存的 `v` 比 `index.json` 旧就重下，否则老设备一直用老包、新图层永远不出现。
- **缺字段会崩**：早期包没有 `geo.abc`，`selectRegion()` 直接赋值会报 `GEO.abc is not iterable`。页面用
  `{litho:[],bounds:[],abc:[],faults:[],veins:[],occs:[],...p.geo}` 归一化，包里也应显式写空数组。
- 生成：`build_geo_pack_chitambo.py` / `devtools/build_site_plan.py`（QGIS Python，读 gpkg / KML），
  校验 `validate_pack_against_sheet.py`（顶点投到 georef tif 看灰度）、预览 `render_pack_preview.py`。
- **`roads_national/`**（`devtools/build_roads.py` 扫 Geofabrik `zambia-latest.osm.pbf`，RDP 抽稀 6 m / 12 m，
  按 1:10 万图幅 0.5°×0.5° 切片）：402,752 段 → 322 个 `<图幅>.json` + `_major.json` + `_index.json`，raw 22.4 MB。
  编码 `{n:[路名], p:[[class, nameIdx, lat*1e5, lon*1e5, dLat, dLon, …]]}`；纯 JSON 不预压，CF 自动上 brotli。
- 前端 `NROAD`（`nrBoot` / `nrWant` / `nrDraw`）：z<10 只画 `_major` 骨架，z≥10 按视野拉图幅、并发 4。
  `_index` / `_major` 存 IndexedDB（`nroad_idx` / `nroad_major`），**图幅本身不存**——SW 已缓存 `roads_national/`，
  再存一份等于 7 MB 变 14 MB。坐标用 `Float32Array`、投影内联（别在循环里调 `map.toPx`）、低缩放按步长抽点。
- **「已存 N 片」一律读 `nrCached()`**（扫 `sampling-data` 的 key），不要用内存里的 `NROAD.sheets.size`——那个只算
  当前视野解码过的，刷新就归零，会骗人。**没有「清空」按钮**：`nrClear()` 只清内存不清缓存，数字归零后一拖又回来。
- **基础数据随 App 装**：`nrAutoFill()` 启动 3.5 秒后把 322 片全部拉进 `sampling-data`（只写缓存不解码，
  `NR_FILL_PAR=6`）；`navigator.connection.saveData` 为真则跳过，交给「补齐全国路网」。
- **只能自愈，不能靠一次性闩锁**：`nrBoot()` 用 `NROAD.busy` 防并发 + `NROAD.nextTry` 4 s 冷却重试，`nrDraw` 每次都补调一次。
  早先用 `NROAD._booted`，弱网下 932 KB 的 `_major` 超时一次就整层永久空白。
- **坏缓存必须能丢**：`store.get` 出来的先过 `nrOkIdx` / `nrOkMajor`，不合格直接 `store.del` 再重下；
  SW 的 `isGeo` 校验 `Content-Type`，非 JSON 绝不入缓存（`_index` / `_major` 走网络优先）。
- 失败要说明白：地图左下角「🛣 …，正在重试…」提示条 + 地质页状态文案与「重试加载」按钮，别让用户对着空白地图猜。
  离线时请求记进 `NROAD.fail`（不重试不报错），`online` 事件清空后自动重来。
- 预览：`preview/roads_viewer.html` + `preview/serve.cmd`（`py -3.12 -m http.server 8099`，数据路径 `../roads_national/`）。
  回归：`devtools/t_nroad.py`。
- 数据缺口：西部 / SW 大片 OSM 空白，约 20 个图幅近乎无数据，按需补（ODbL 署名已画在地图右下角）。

## 9. 底图（地理图 / 卫星图 / 最新影像）

- 三套都在 `BASEMAPS` 表：`map`=OSM、`sat`=Esri World Imagery、`fresh`=自建 Sentinel-2。字段
  `url(z,x,y)` / `key(z,x,y)` / `maxZ` / `zMin` / `kb`（单张估算，算体积用）/ `attrib`；切换靠 `BASEID` + `kv.basemap`。
- **瓦片 key 前缀分开**：卫星图带 `s/`，地理图不带。老用户已下的 `z/x/y` 原样可用，两套互不覆盖；
  `T.stat(id)` 按前缀分开数，`T.count()` / `T.byZoom()` 只反映当前底图。新加底图记得给新前缀，别复用空串。
- **Esri 是 `tile/{z}/{y}/{x}`，顺序与 OSM 相反**（OSM 是 `{z}/{x}/{y}.png`）。写反不报错，只是地图错位。
- **卫星图 native 只到 z17**：赞比亚 z18/19 返回 2.5 KB 空白片。`drawTile` 超过 `maxZ` 改用 z17 裁剪放大（`sr` 源矩形），
  `bboxJobs` 按 `maxZ` 截顶，否则一堆空片进缓存、白占配额。
- **署名不能删**：`attrib` 画右下角，卫星图白字黑描边，全国路网开着时 OSM 那行叠在上面（Esri / OSM 条款要求）。
  体积估算用 `B.kb`（OSM 15 KB、卫星 34 KB/张）。
- 切底图**不迁移、不删除**另一套缓存；`dl_log` 每条记 `base`，「重下」「核对仍在」都按记录里的 base 算。
- **`fresh`**：`devtools/build_s2_tiles.py` 从本地 Sentinel-2 L2A 的 `.tif` 切 z11–z14（3595 张 ≈ 42 MB）
  到 `s2tiles/{z}/{x}/{y}.jpg` + `manifest.json`（`s2tiles/` 不进 git，线上走 R2）。
  `manifest.cols` 必须是**实有瓦片**的 x → [yMin,yMax]，不是理论包围盒（否则斜切边界留 404 空洞 = 边缘一片黑）；
  边界瓦片用影像均色补齐。`maxZ=14`、`zMin=11`，缩放上限走 `maxZoom()`（影像包允许 `maxZ + 2`）；切进来时视野太远
  自动跳到覆盖区中心。`tileInBB` 先判断覆盖范围，范围外留空不发 404。署名
  `Contains modified Copernicus Sentinel data <日期>`，换日期一并换。
- 回归：`devtools/t_s2.py`（三套底图出现 / 切换、URL 形状、z18 只取 z14、缩放上限、范围外不发请求、
  瓦片包不存在时该项自动隐藏）。需要先起 `py -3.12 -m http.server 8787`。
- **离线下载记账**：`viewJobs()` 算当前视野 + `dl_extra` 的瓦片集合，`refreshDlView()` 显示「本次 z×–z× 共 N 张，
  已缓存 M 张，还要下 K 张（约 X MB）」；K=0 时按钮置灰写「✅ 无需重复下载」。`runDl()` 成功后写 `kv.dl_log`（留 10 条），
  面板底部「📚 已下载的区域」可跳回。
- **下载过的区域不画在地图上**（2026-12 用户要求删掉）：以前会给每条 `dl_log` 画绿色虚框 + 「✅ 已下载 · 视野下载」，
  但框只证明「记过一笔」，不校验瓦片还在不在，换底图也不跟着变（地理图的框会挂在卫星图上），
  野外看到 ✅ 反而误判「这片能离线看」。查哪儿下过统一走下载面板的「📚 已下载的区域」，那里会抽查缓存并标
  `✅ 全部仍在` / `⚠️ 只剩 M/N` / `❌ 缓存已失效`。别再往画布上加下载范围框。

## 10. 取样点：平台共享池 vs 本机未上传

- **两个池子不合并**（2026-12 模型，用户确认）：
  - **平台取样点**（`PLAT`，`platformPool()`）= `records.json` 快照 + 本机 `status==="synced"` 的那几条
    （刚传上去、快照还没更新）。地质页「📍 取样点」卡、`grp:samp` 图层、地图蓝点都只读这一份。
  - **本机未上传** = `status` 为 `pending` / `failed`。只在「数据」页和地图橙点出现。
- **地质页卡片**：「项目数据」档里一张「📍 取样点 · 平台共享 · N 条」+ 一个「定位到取样点」按钮 + 一句口径说明。
  「📋 取样记录」卡（区域汇总、本机 vs 记录表分组、`goMapRec`）已整块删除，别加回来。
- **数据页**（`drawList()`）= 本机还没上传的取样 / 标记 / 行程。`synced` 的直接跳过，不列历史；
  状态筛选（待同步 / 已同步 / 仅云端）连同 `cloudCache`、`hydrateCloud`、`listFilter` 一起删了。
  统计行口径：`待上传 N 条 · 野外取样 · 标记点 · 行程 · 其中失败 · 平台已有 M 条`。
  点开一条本机记录 → 详情里能「✏️ 修改这条」「🗑 删除这条记录」；已上传副本（`synced_at`/`rev`）只能改
  描述 / 备注 / 含量 / 照片，坐标按钮是锁死的（服务端 `immutable_gps` 会拒），要改位置就删掉重记。
- **地图两层**：先画本机未上传（橙 `#f97316`，失败深红 `#dc2626`），再画平台蓝点（`#1d4ed8`）。
  点橙点只弹本机气泡（标「未上传」，没有记录表入口）；点蓝点走 `openRec()` → ops 只读详情。
  `#mapstats` 写 `🟠 n · ▲ n · 🔵 m`，两段计数分开。
- **已上传的本机副本**：界面里看不到，数据仍在 IndexedDB。需要找回时控制台 `await restoreUploaded()`。
- 字段两套都认：`recNorm()` 先读 `records.json` 的短字段（`id/at/lat/lon/area/cat/sub/mineral/desc/assays/lic/by/st/photos`），
  再退回 ops 快照的 `sample_id/datetime/area_id/...`。
- **快照刷新**：`ops/push_sampling.py` 部署前跑 `devtools/build_records.py`（源：`--records-from <file>` >
  `$env:SAMPLES_SNAPSHOT` > 仓库 `samples.json`），生成到临时文件后**条数不减少才覆盖**；记录表变了就重跑一次再 push，
  App 不会自己去 ops 拉（两站不同源，ops 还要登录）。`--no-records` 可跳过。
- **照片发现**：`openRec()` 开详情前先问 `GET /sampling/api/photos/<sid>`（`REC_API` 指向
  `https://ops.ecoboxmine.com/sampling/api`），快照里没有的新照片直接补上。
- 回归：`devtools/t_records.py`（取样记录卡已删、平台池条数 = 快照 + 本机已上传、数据页只列未上传、
  `synced` 不进清单、画布像素验橙 / 蓝两层、橙点气泡标「未上传」且无记录表入口、蓝点开只读详情、
  `uploadSample()` 后从数据页消失并进平台池、`restoreUploaded()` 可找回、`mirrorPhoto` 的 key / 凭证）。
  媒体库那步用 `page.route` 拦下，不写线上。地图点按要在**同一个 `page.evaluate` 里**算坐标并派发
  `pointerdown/up`：地图会被定位挪动，分开算会点空。本地跑：先 `py -3.12 -m http.server 8787`，
  `SAMPLING_URL=http://127.0.0.1:8787/`（结尾斜杠不能少）。
- 回归：`devtools/t_delete.py`（没网也能删、删完留 `samp_deleted_v1` 墓碑、云端再发同号不复活、
  `pullDecision` 六种判定、已上传副本不能改坐标、同号重记会撤墓碑、记录表页也认这份墓碑）。
- 回归：`devtools/t_settings.py`（五块卡片、恢复入口只有一个、GPX/KML/CSV 三件套真的吐出文件、
  登录框能取消 / Esc 能关、出发前清单）。

## 11. 云上资源与 AI

| 名称 | 值 | 说明 |
|---|---|---|
| 媒体 Worker | `https://ecobox-media.frankataix.workers.dev` | `POST /put?key=photos/<sid>/NN.jpg`（需 `X-Upload-Token`）、`GET /m/<key>`、`GET /health`、`POST /ai/desc`、`POST /ai/photo` |
| R2 桶 | `ecobox-media` | 照片 / 报告 / 图层；白名单前缀 `photos/ reports/ geo/ test/`，单文件 ≤16 MB |
| 上传口令 | `_deploy/worker/.media_token` | **不入库**；前端 `DEF_MEDIA_TOKEN` 内嵌（临时，见「待办」） |

- AI 端点都在媒体 Worker，需 `X-Upload-Token`；Gemini key 只存 `env.GEMINI_KEY`，前端拿不到：
  `/ai/desc`（规范化描述 + 定分类）、`/ai/photo`（解读照片，结果缓存在 `ai/photo/<key>.json`，重复点击不重复计费）。
- 模型按 `TEXT_MODELS` / `VISION_MODELS` 顺序自动降级（404 / 5xx / 超时换下一个），可用 `MODEL_TEXT` / `MODEL_VISION` 钉死。
- 前端：编辑框「✨ AI 整理描述」（可撤销）、每张照片的 `AI` 按钮、「AI 解读全部」；结果存 `localStorage.samp_photo_ai_v1`（键是照片 URL）。
- 照片说明 `aiCapHTML(url)`：岩性 + 置信、结构 / 矿物、模型描述（**全文显示，不截断**），画质不佳挂 `⚠ 偏暗`；
  `.sphotos` 一行一张（照片 124 px / 手机 96 px），**别改回田字格**（说明会被挤成一行）。
  手册改说明走 `✎`（`data-photo-edit`），写回同一份 map 并置 `edited:true`。
- 补录：`📷 从照片新建（自动定位）` → `exifFromBuffer()` 读 JPEG APP1 / HEIC 的 `Exif\0\0` 拿 GPS + `DateTimeOriginal`
  → `createSampFromExif()` 建点（样号 `M<拍摄日期>-序号`、状态「待补录」）。转发 / 截图没有 GPS 要明确报错，不许猜坐标。

## 12. 回归测试怎么跑

- 公用开场 `devtools/_boot.py`：`as_user(pg)` 先把 `store` 里的 `user/user_login/recorder` 写成名单里的名字再刷新；
  **不写就会撞「你是谁」弹层**（`#loginmodal`）把点击全吃掉。纯 UI 测试用 `suppress_login=True` 压住。
- **UI 用例的输入要固定**：线上 D1 里除了打包快照，还有别的设备（含历史测试残留）的记录，开机自动下拉一跑，
  `PLAT` 就不是「快照 + 本机刚传的」了，条数/坐标断言全跟着漂。所以断言平台池的用例统一先
  `freeze_platform(ctx)`（`_boot.py`，把 `/api/samples` abort 掉）。要测同步本身的用例（`t_cloud_pull` /
  `t_client_sync` / `t_sync_api`）**不要**调它。
- 纯前端测试跑本地：`py -3.12 -m http.server 8787` 后 `$env:SAMPLING_URL="http://127.0.0.1:8787/"`；
  跑之前先 `bump_version.py` 让版本一致，否则 `t_update_bar` / `t_version_sync` 会拦。`t_s2` 也走 `SAMPLING_URL`。
- 走 Worker 的 `t_cloud_pull` / `t_client_sync` / `t_sync_api` **必须打线上**（`https://sampling.ecoboxmine.com/`），
  它们会真的写 D1，跑完自己删（`t_cloud_pull` 两条都要清，否则线上越堆越多）。
- 需要 Cloudflare 权限的（`t_isolation` / `t_update_bar`）：`$env:CLOUDFLARE_API_TOKEN = (py -3.12 ops/cf_env.py print)`。
- 一键：`py -3.12 devtools/run_tests.py`（串跑全部，只报结论）。`SAMPLING_URL` 指向本机时，
  `NEEDS_LIVE` 里的用例（`t_sync_api` / `t_client_sync` / `t_cloud_pull` / `t_isolation` / `t_ops_live`）
  标 **SKIP** 不算失败——它们要真实 `/api`、D1/R2 或 Cloudflare 凭据，本机 `http.server` 给不了。
  发版前必须再对线上跑一遍，SKIP 不等于通过。`t_render.py` 只是抓图工具，没有 PASS/FAIL。
- 草稿：`t_draft.py`（描述/备注都进草稿、点卡回填、空壳草稿不进数据页、只填区域也算内容）。
- 数据页高度：`t_listfill.py`（0 条 / 1 条 / 切页回来，`#pg-list` 底边都要落在导航条上方 0–40px）。
- 更新链路：`t_update_fresh.py`（旧缓存顶掉普通打开、`?fresh=` 必须穿透、落地抹参数、更新没生效要报红）。
- 我加在 / 野外目标：`t_targets.py`（证内证外、距离误差、A/B/C 合并、分组、单目标定位、bbox 置换）。
- 地质页分档：`t_projects.py`（三档位置、图层按档归位、建项目 → 存本机 → 刷新还在 → 定位开图层 → 删除）。
- 区域资料按图幅：`t_region_scope.py`（切换条、一张图幅一张卡、卡上的矿证/取样点条数按图幅收窄、目标按范围定位、刷新记住、退回全部、两张数据卡在项目数据档）。
  它在「全部图幅」下断言 `[data-regcard]` 至少 2 张，所以 `areas.json` 里少于两个矿区要改这条。
  改动分档或项目结构时，`t_geo_cat` / `t_layers` / `t_basemap` / `t_s2` / `t_site_plan` / `t_base_data`
  里点按钮前都要先 `geoTab(...)` 切到对应档。
- 测线上页面时用手机 UA 抓 `geo_packs/*.json`：裸 `urllib` 的 UA 会被 Cloudflare 挡成 403。
- 内联样式写的浮层在 Chrome 里会被规范化成 `z-index: 9999`（冒号后有空格），Playwright 的
  `[style*='z-index:9999']` 匹配不到，写选择器要带空格。

## 13. 本机环境坑

- QGIS 4.2.2 用 `"C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat" script.py`；系统 python 没有 gdal / shapely，
  **别 pip 装**。QGIS 不监视磁盘上的 `.qgz`：外部改完要「关 QGIS → 不保存 → 重开」。
- `sampling_helper.html` 工作区是 **CRLF**；用 Python 改写时 `read(newline="")` → 统一成 `\n` 处理 →
  写回前 `replace("\n","\r\n")`，否则文件里混进 LF 行。
- 不要用 `Set-Content -Encoding utf8` 改代码文件：会加 BOM / 改编码（`run_tests.py` 就这么被弄坏过一次）。
- 改缓存内容必须 bump `sampling_sw.js` 的 `CACHE`（`sampling-vNN`，`bump_version.py` 会做）。
- 本机 `py -m http.server` 没有后端：页面对 `/api/*` 的 POST 会回 **501 Unsupported method ('POST')**，
  控制台里那几条 501 是这台服务器给的，不是 App 的 bug——别去修页面。要验接口就打线上。
- `*_deploy` 的 `deploy.py` 任何不认识的参数都会走完整部署（`--help` 也一样）；取样这边只用 `push_sampling.py`。

## 14. 待办（动手前先问）

- **上传前在浏览器里把照片压到 ~1600 px**：现在 1.3 MB 原图在 3.8-flash 上会顶到 70 s 超时，退回 3.5-flash-lite 才出结果
  （约 75 s），压到 200 KB 后约 35 s。
- 媒体上传口令内嵌在前端（公开仓库可见），后续改为经采样 Worker 代理，前端不再携带口令。
- 矿证模块搬迁：`ops/licence.html` + `/_lic/*`（D1 状态 + R2 媒体）未接完；首页「矿证」快捷入口仍指向外部 mine-sync。
- 主仓前端 `licences.html` 仍按「项目（area）为一等对象」聚合（侧栏只列项目、五页签都吃 `projLics(PROJ)`、
  取样归属按几何算 `zoneInProj()`），与取样 App 的图幅制不是一套，改动前先确认要动哪一边。
