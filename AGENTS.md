# 仓库须知（给后续 agent）

单文件离线 PWA，无构建步骤。改完直接刷新页面即可，发布走 GitHub Pages。

## 结构

- `sampling_helper.html`：取样工具，全部前端（样式 + 一个内联 `<script>`）。改完必须跑 `node --check`。
- `licences.html`：**赞比亚矿权介绍**（单页应用，只有矿证这一个主题）。侧栏是项目列表（`order` 排序；`name` 为显示名，`no` 为证号），右侧是选中项目的五个分类：项目介绍 / 项目地图 / 项目地质报告 / 现场取样结果 / 工厂信息。
  侧栏顶部只有「⚙ 设置」（密码 `123`，`sessionStorage.lic_setok`，本次会话有效）。设置**只有一个入口**：先是项目列表，点某一行的「设置」就进**那个项目自己的**设置页（`#set/<证号>`），里面是这个项目的全部内容：
  · 矿证信息：字段表（改值、删字段、加字段），覆盖存 `localStorage.lic_info_v1`；未覆盖时用 `licences.json` 的 `info` 数组，再退化到由 holder/type/status/commodities 拼的默认字段。项目页「项目介绍」里展示的就是这张表。
    上方有粘贴框：把矿证网站上的文字整段粘进来，「解析并填充」按 `INFO_ALIAS` 把「许可证号 / 持有人 / 地址 / 面积 …」对到标准字段（先精确、再包含匹配，`*` 会洗掉），认出的字段高亮，认不出的行在提示里点名；改完点保存。
  · 矿证资料：上传扫描件/批文/PDF，原件存 IndexedDB `lic_files_db`（store `files`，索引 `no`）；文字记录存 `localStorage.lic_notes_v1`（输入即自动保存，可「存为 txt 资料」）。只在本机，不进仓库也不上云。
  项目页顶部只保留一行：`项目名 + 状态徽标 + 证号 · 矿区 · 公司持有`，二级菜单 `项目介绍 / 项目地图 / 项目地质报告 / 项目信息` 也在顶部栏（`#tabs` 在 `.top` 里，正文不再重复标题）。
  矿证信息固定 9 个默认字段（`INFO_LABELS`）：`公司持有 / 许可证类型 / 许可证状态 / 批准时间 / 到期时间 / 地区 / 产区面积 / 矿产 / 开发目标`；`normInfo()` 把旧的「持有人」归一成「公司持有」、丢掉已废弃字段、补空默认值，用户自己加的字段排在后面。
  英文取值只做显示翻译、不改数据：`zhStatus / zhType / zhMineral / zhRegion`（`zhVal()` 按字段名分派），列表状态列与标题徽标同样走 `zhStatus()`；公司名、证号保持原文。
  项目列表是**纯展示**：`项目名称 / 证号 / 持有人 / 状态 / 排序 / 设置`，没有任何输入框；点「设置」进该项目的设置页，名称、证号、矿区、排序和字段表、资料、留言都在那一页改，点页面底部「保存」一次性写入（`saveSettings()`）。
  「公司持有」「许可证状态」来自字段表，保存时 `syncProjectFromInfo()` 写回项目属性 `holder` / `status`（列表、项目页、导出 json 都用这两个字段，`SYNC_PAIRS` 同时认「持有人」旧名）。
  项目页（`#view`）里**没有外层卡片**：`.detail` 不设背景/边框，`.pane` 只是 `padding:14px 0 26px`，内容直接铺在页面底色上；顶部标题栏 + 二级菜单保持原样。
  矿权边界（KML）：设置页「＋ 上传 KML」或直接把文件拖到该卡片（`#kmlPanel` 的 drop 事件）读 `.kml`（`parseKml()` 按 `localName` 匹配，兼容 `<kml:Polygon>` 前缀；外环 `outerBoundaryIs` 与内环 `innerBoundaryIs` 分开，面积 = |外环| − |内环|；多块按所有顶点算 bbox），算出顶点数、外接框、中心、球面面积（`ringAreaKm2()`，km²）；结果连原始文本存 `localStorage.lic_kml_v1`（`{证号:{name,ts,rings,inner,bbox,center,area,pts,parts,kind,raw}}`）。`.kmz` 会明确提示「另存为 KML」，同名替换会先确认。项目地图优先用 KML 的 bbox 和中心自动缩放（`mapFitZoom()`；见下条），并保留 `kmlSvg()` 轮廓示意，支持「复制边界坐标」；设置页可「下载」「删除」。改证号时 `renameProject()` 一并迁移 KML 记录。
  设置页防丢：属性输入（名称/证号/矿区/排序）在重绘前用 `stashProps()` 存进 `DRAFT`，所以传 KML、加删字段都不会清掉没保存的输入；`isDirty()` 拿当前 DOM + `SROWS` 跟**已存下来的** `licByNo().info` 比，离开设置页（返回列表、点左侧项目）会 confirm 提醒。
  不重复原则：证号只有一个入口（设置页顶部「证号」），粘贴里的「许可证号」直接填那儿，不再生成「矿证号」字段；KML 只归「矿权边界」卡，资料列表过滤掉 `.kml/.kmz`；地图页两个复制按钮分别叫「复制中心坐标」「复制边界坐标」。面积以**矿业部出具的产区面积**为准，KML 算出来的只标「参考面积」互校，不自动写进字段。
  项目地图（`#gmap`）是自绘瓦片地图，不引 Leaflet/Google API：`mapMount()` 把中心 + 边界塞进 `MAP`，`mapDraw()` 按 Web 墨卡托算瓦片行列（256px，`left/top` 绝对定位铺满），SVG 层再画 `<path class="gpoly">`（多环用 `fill-rule=evenodd` 挖洞）、顶点 `circle.gv`、面积 `text.glabel`。`fit` zoom 用 `mapFitZoom()` 让 bbox 占 84% 视口。交互：指针拖动（改 center）、滚轮/双击/±（围绕光标缩放）、`⤢` 回边界、右上角切卫星/街道（存 `localStorage.map_layer_v1`）。瓦片源：卫星用 Esri `World_Imagery`（Maxar 影像，和 Google Earth 同源素材）；**不用 Google 瓦片**——那没有可嵌入的官方地址，只适合自己看看。没网时瓦片空着，边界/面积照画。
  坐标表也能直接进：设置页「＋ 粘贴坐标」把矿业部/ArcGIS 的坐标表（`13°08'48.00" S 30°04'18.00" E`、`13 08 48 S 30 04 18 E`、`-13.146667, 30.071667`）逐行读成环（`parseCoordText()`：去序号、去度分秒符号、纬度在前，缺 S 且落在 20–45°E / 0–35°N 时按南纬；明显的经,纬 顺序会自动调换），`kmlFromPts()` 去重、去闭合点、算 bbox/中心/面积后按「手工坐标（N 点）」存进同一个 `lic_kml_v1`，`raw` 就是粘贴的原文。
  改证号 = 改主键：`renameProject()` 迁移 `INFO` / `EDITS` / `ADDED` / `NOTES` / IndexedDB 里的文件 `no`；基础项目的 patch 仍按 json 原始证号存（`keyOf()` 靠 `patch.no` 找回），所以改名不会丢改动，也不会和 json 打架。
  删除基础项目记在 `DELETED`（和 `EDITS`/`ADDED` 一起存 `lic_edit_v1` 的 `deleted`），`applyEdits()` 过滤掉；「还原 json」会一并清空。
  「+ 新增项目」会建一个 `未命名-NN` 的临时项目并直接打开它的设置页，填好证号点保存即完成改名。
  动态与留言存 `localStorage.lic_feed_v1`（本机，不共享，P2 接 Worker 后才多人可见）。
  前面有登录闸门（`ecobox` / `123456`，FNV-1a 哈希 + localStorage 30 天）。**这只是挡误入**：静态站点上 JSON 仍可被直接下载，要真保护得放到带鉴权的 Worker 后面。
- `sampling_sw.js`：离线缓存。**改任何缓存内容都要同时 bump `CACHE` 版本**，否则老客户端拿不到新文件。
- `areas.json`：矿区范围（bbox），只用于把记录按坐标自动归到矿区。
- `licences.json`：矿证 + 地质背景 + 取样要点（未知字段写「待核实」，不要编）。
- `samples.json`：现场取样结果（全量）。生成链：`devtools/export_samples.py`（python-qgis.bat）从 QGIS `field_samples.gpkg` 导 7 点 → `devtools/import_ecobox_samples.py`（普通 python）从 `samples_meta.json`（Ecobox D1 全量 36 条）导入并与 QGIS 7 点按坐标就近合并（<200m），按 bbox 自动归类 `area_id`（合并 areas.json + areas.local.json），照片按 `photos/<sid>/<NN>.jpg` 重建 R2 URL；字段 sample_id/area_id/lat/lon/symbol/mineral/sample_type/description/ta2o5_pct/nb2o5_pct/li2o_pct/cs_ppm/be_ppm/sn_ppm/assays[]/photos[]/source/datetime/status/recorder/license_no。发布时 `build_public.py` 只保留 `area_id==serenje_1330nw` 的 24 条。
- `factory.json`：工厂信息（框架已建；location/equipment/capacity/plan，逐步补充）。
- `geo_packs/`：离线地图包，`index.json` 列出可用包 id。

## 数据层

- IndexedDB 库名 `field_sampling`。store：`samples`（唯一记录库，含照片 Blob）、`kv`、`tiles`、`track`、`trips`。
- **不要**再按矿区拆 store：取样是独立动作，矿区只是记录上的 `area_id` 字段，由 `areaAt(lat,lon)` 自动判定。
- 样品读写统一走 `S.*`；kv 用 `store.get/set`。
- 试验版遗留的 `samples_*` 由 `mergeLegacyStores()` 首启并回主库（标记 `kv.areas_merged_v2`）。

### 写入路径的坑（2026-11-07 修）

- `S.put()` **必须回写自增主键**。不带 `id` 的 `put()` 在 IndexedDB 里是**插入新行**；
  旧版没写回，于是「保存 → `autoSync` 又 `S.put` 一次」会给每条新记录插出两条同号记录。
  现在 `S.put` 完成后把 `r.result` 赋回 `s.id`。改这里之前先想清楚所有调用点（保存、编辑、同步、迁移）。
- 一次性修复：`dedupeSamples()`（标记 `kv.dedupe_v1`）按 `sample_id` 去重，保留后写的那条，
  并把「已同步」状态和照片并过去；启动时在 `mergeLegacyStores()` 之后调用。
- `uploadSample()` 的 `captured_licence` 只能取 `s.captured_licence`。
  早期写成 `s.licence||s.license_no`（S1 已删的字段），结果把采集快照清成空串再写进 D1。
- 上传载荷里 `status` 固定为 `"synced"`：客户端的同步状态不该写进云端记录。
- 照片上传成功后把 `key/url/idx` 回写本地记录；重试/再保存时同序号照片直接复用，不再重传几 MB。
- 地图位图缓存 `tileCache` 上限 240 张（LRU），瓦片本体仍在 IndexedDB `tiles` 里。

## 验证方式

本地起 `python -m http.server`，用一个同源测试页 iframe 载入 `sampling_helper.html`，父页可直接读 `contentDocument` 和 IndexedDB 做断言（曾经的 P1 测试即此法）。注意：`indexedDB.deleteDatabase` 会被未关闭的连接阻塞，测试里要给超时兜底。

## 版本号

改完在 `ecobox-sampling/` 下跑 `py -3.12 devtools/bump_version.py`，一次同步（`--dry-run` 可先看）：
`sampling_helper.html` 里两处（`APP_VER` + 设置页 `#set_ver`）、`sampling_sw.js` 的 `CACHE`（`sampling-vNN` 必须变，否则老客户端不换缓存）、`version.txt`。

`version.txt` 是**更新探针**：页面加载 1.5 秒后、回到前台/窗口获焦、联网、每 5 分钟各 fetch 一次（`no-store`），远端版本**大于** `APP_VER` 就在底部导航上方弹出「🔄 有新版本 <版本号> / 立即更新 / 稍后」，同时弹一条 toast；远端回到一致时横幅自动收起（`checkUpdate()` 返回 `new|latest|err`）。
「稍后」只压 30 分钟（`UPD_SNOOZE`），且**换了新版本号立刻再提醒**；设置页「🔄 检查更新」按钮手动检查并告诉你「已是最新 / 发现新版本 / 检查失败」，旁边的「强制重新下载最新版」才是清缓存重载。
「立即更新」一律走 `forceAppUpdate()`（清缓存 + 注销 SW + `?r=` 重载）——不再走 skipWaiting 那条路，避免「点了没反应」；失败（离线/被拦）会把按钮还原。
设置页「🔄 版本更新」里也常驻一个 `#btn_now`「⬆️ 立即更新到 <版本>」，点「稍后」只收底部条，这个入口永远留着。
SW 侧还有第二道保险：`refreshShell()` 抓到的新页面若 `APP_VER` 与缓存里的不同，直接 `postMessage({type:"NEW_VER"})` 通知前台弹条（version.txt 被 CDN 拖住时也能提醒）。
`version.txt` 必须发布（不能进 `.gitignore`）；漏传时探针 404，横幅永远不弹。

版本号现在由 `build_public.py` 生成 `YYYYMMDD-NNNN`（`licences.html` 的 `PAGE_VER` 就是这种），`bump_version.py` 两种写法（`bYYYYMMDD-NNN` / `YYYYMMDD-NNNN`）都能识别并保持原格式；`version.txt` 与页面 `APP_VER` 必须一字不差，否则每次打开都误报「有新版本」。

## 添加到手机桌面（2026-11）

- 设置页 **📲 添加到手机桌面**（`#install_card`）：一个 56px 图标 + 机型标题 + 3 步操作清单；`display-mode: standalone` 时显示「✅ 已添加到桌面」。
- 步骤按 UA 分叉（`installGuide()`）：iOS Safari / iPhone 上的 Chrome·微信（提示改用 Safari）/ 微信内置 / 华为浏览器 / 三星 / 小米·红米 / UC·夸克 / QQ 浏览器 / 其它安卓（Chrome·Edge）/ 桌面。
- 只有浏览器真的派发 `beforeinstallprompt`（`deferredPrompt`）才显示「一键添加」；没有就只给步骤，避免点了没反应。`appinstalled` 后弹 toast 并收起横幅。
- 图标：`icon-192.png` / `icon-512.png` / `icon-maskable-512.png` / `apple-touch-icon.png` 由 `devtools/make_icons.py`（Playwright 渲染 `icon.svg` 截图）生成；`manifest.json` 里 192/512 为 `any`、512 单独一份 `maskable`，`<link rel="apple-touch-icon">` 必须指向 PNG（iOS 不认 SVG）。四个 PNG 都进了 SW 的 `STATIC`。

## 离线可用（2026-11 重构，动 SW 前必读）

目标：**关掉软件、飞行模式、完全没信号，点图标就能进**。为达成这点，几条硬规则：

- `sampling_sw.js` 的 `install` 必须真的把页面抓到：`fetchShell()` 用 `?_sw=` 拉一次，校验内容里有 `id="pg-form"` 和 `id="list_stat"`（防热点登录页/运营商劫持页被当成页面缓存），抓到才写缓存；**抓不到就 `throw`**，让新 SW 装不上、旧的继续顶着——宁可旧版本，也不能变成「没缓存」。
- 页面本体存两份：当前版本缓存 `CACHE`（`sampling-vNN`）+ `sampling-shell`。`activate` 只删 `/^sampling-v\d+$/` 且不是当前的键，**永远不删 `sampling-shell`**；导航先读 `CACHE`、再读 `sampling-shell`，两边都丢才算没缓存。
- 导航是**缓存优先**（断网秒开），后台 30 秒一次悄悄 `fetchShell()` 刷新；不再走「网络优先 + 8 秒超时」，因为弱网/热点环境下网络优先等于打不开。新版本靠 `version.txt` 探针 + 「立即更新」提示落地。
- `MAIN_PAGE` 和裸目录 `BASE`（`/ecobox-sampling/`）都存同一份页面，`?r=`/`?t=` 之类参数用 `ignoreSearch:true` 匹配，任何入口都能打开。
- 实在没缓存时返回一张内置的「还没存好离线副本」页（200），不是 503 纯文本——至少能看懂、能点重试。
- 页面侧：`offState()` 扫所有缓存确认页面本体在不在；设置页顶部 **🚦 出发前检查**（`renderPrep()`）四项：离线页面（大小/更新时间 + 重存）、离线地图（瓦片数 + 级别，点「下载」跳地图页并弹 `#dlmodal`）、定位权限（`navigator.permissions` 三态 + 试定位）、待同步记录（不影响离线用）；总结句 + 「一键准备」= 缓存页面 + 打开地图下载。未就绪时启动自动补一次，补不上就在顶栏下方常驻 `#offbar` 黄条「离线副本未就绪」+「现在缓存」按钮（`renderOffBar()`，60 秒刷新一次，缓存就绪后自动隐藏）；`cacheAllNow()` 走 `postMessage("CACHE_ALL")` → SW 回 `CACHE_ALL_DONE`，先请求 `navigator.storage.persist()` 降低被回收概率。
- `forceAppUpdate()`（设置页「强制更新」）与 `clear.html` 都会清空缓存 + 注销 SW，**离线时一律拒绝执行**；`clear.html` 清完还要先确认能重新下载到页面才跳转。
- 回归测试：`t_offline_guard.py`（联网装机 → 断网冷启动带参数/裸目录 → 删掉主缓存只留 shell → 回网一键修复 → 再断网）、`t_prep.py`（四项检查 + 一键准备弹下载面板 + 重存），`t_offline_cold.py` 可直接打线上地址复核。

## 启动守卫（2026-11，防白屏 / 防半加载）

目标：**任何情况下都不出现白屏**；真的起不来时，也要给一个能自救的界面。

- `#bootfail` 静态写在 `<header>` 之前，默认隐藏；`bootFail(why)` 负责显示原因 + 三个按钮：重新加载 / 重新下载离线副本（清缓存 + 注销 SW 后带 `?r=` 重进，**离线时拒绝执行**）/ 复制诊断信息（地址、版本、SW 支持、缓存接口、在线状态、UA）。
- 守卫脚本必须排在主脚本**之前**，只用原生 API + 行内 `onclick`：主脚本整体挂掉时按钮仍然可点。
- 主脚本最后一行 `window.__booted=true`。守卫 5 秒后检查：没 booted → 「启动超时」；booted 但没有 `#pg-form` → 「页面只下载了一半」。
- `error` / `unhandledrejection` 在 boot 之前触发会直接弹兜底页；boot 之后仍走原来的 toast，不打扰正常使用。
- 顶层元素绑定一律写 `B("id")`（缺失时返回空对象 + `console.warn` + 记入 `window.__missingIds`），**不要**写 `$("id").onclick=`——一个元素缺失不该让后面几十个按钮全部失效。函数内部取值仍用 `$()`。
- `#offbar` 是顶栏下方的离线状态条，`renderOffBar()` 三态：不支持 SW（红条，提示换 Chrome/Safari 或在微信里「在浏览器打开」）、缓存未就绪（黄条 + 现在缓存）、就绪（隐藏），60 秒刷新一次。
- 历史页共用同一套守卫（位于 `history_template.html` / `history_core.js`，重新构建会保留），锚点检查用 `#hstat`。
- 回归测试：`t_boot.py`（正常启动不遮挡、缺失 id 不抛错、状态条三态、手动触发兜底页、390/320px 无横向溢出、历史页同样）。

## 地质图层（QGIS → 网页，2026-11）

- 导出脚本：`devtools/export_qgis.py`，用 `"C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat"` 跑，**只读** gpkg，不碰 `.qgz`。
- 产物：`ecobox-sampling/geo/serenje-1330nw/`（`index.json` + 每层 `<key>.geojson` + `mag.jpg`）。
  lite ≈ 47 KB（边界/断层/靶区/矿脉/矿化点/取样点），full ≈ 1.9 MB（岩性/地质界线/构造/环状构造/接触带/磁异常）。
- 前端：`licences.html` 里 `GEO_SLUGS`（按 `area_id` 或 `no` 前缀）→ `geoInit()/geoEnsure()/geoMarkup()`；
  lite 进地图即加载，full 点「全部加载」才拉；开关状态存 `localStorage.geo_layers_v1`。
- SW 对 `geo/` 走「缓存优先 + 后台更新」，所以看过一次就离线可用。
- **坑 1**：gpkg 里多数图层本身就是 `EPSG:4326`，**不要**一律按 32736 硬转（转两次坐标成 -57/-85 乱码）。用 `layer_transform()` 读图层自身 SRS。
- **坑 2**：`OGRGeometry.GetEnvelope()` 返回 `(minX, maxX, minY, maxY)`，不是 `(minX,minY,maxX,maxY)`。
- **坑 3**：QML 的分级渲染里 `<categories>` 在 `<symbols>` **之前**，抽配色时 categories 要在全文找、symbols 只在 `<symbols>` 块里找。
- **坑 4**：`gdal.Warp` 没有 `scaleParams`；先 `gdal.Translate(scaleParams=...)` 转 8bit，再 Warp 到 4326。磁异常出 JPEG（PNG 会 2.8 MB）。
- 重新导出后：确认坐标落在 30.07~30.25 / -13.15~-13.10，再跑 `devtools/t_geo.html`（21 条断言）。
- 项目 vs 矿权：`areas.json` 的 `areas[].licences[]` 就是「一个项目挂多个矿证」；地质资料挂在 **area** 上只有一份，矿证仍各自独立（面积/有效期/持有人不合并）。

## 发布到 GitHub Pages（2026-11 起）

- 线上：`https://frankataix-gif.github.io/ecobox-sampling/licences.html`；仓库根 = 站点根。
- **只发布公开子集**：`python devtools\build_public.py` → 生成 `_deploy/public/`（只留 42881 / serenje_1330nw，`licences.json` 里其它矿证不上传）。
- 推送：`_deploy/public/*` 覆盖到仓库克隆（如 `C:\Users\25534\workspace\_repo\ecobox-sampling`）→ commit → `git push origin HEAD:main`。
  本机已存在 GitHub 凭据（GitHub Desktop 装的 credential manager），**`git push` 不会要 token**。
- Pages 推送后 30–60 秒生效；验证 `licences.html` 200 且大小 ≈92 KB。
- 线上更新后老客户端可能仍吃旧 SW：刷新两次，或 DevTools → Application → Service Workers → Unregister。

## 发布到 sampling.ecoboxmine.com（2026-11，**正式入口**）

- 为什么：`*.github.io` 在国内网络不稳（现场华为/OPPO 常打不开），Cloudflare 上的自家域名可靠得多。两处内容相同，**对外只宣传 `https://sampling.ecoboxmine.com/`**。
- 线上：`https://sampling.ecoboxmine.com/`、`.../sampling_history.html`（旧入口 `https://ops.ecoboxmine.com/sampling/` 仍在，两个源数据不互通）。
- 架构（2026-11-15 起）：**独立 Worker `ecobox-sampling`**，自定义域 `sampling.ecoboxmine.com` + 旧路径 route `ops.ecoboxmine.com/sampling/*`，源码 `ops/sampling_worker.js` + `ops/sampling_api.js`。绑 R2 `ecobox-finance` 与**工作台同一个 D1**（数据落在同一处），但脚本与 `ecobox-ops` 完全独立，**没有任何密钥**。route 比工作台的 `ops.ecoboxmine.com/*` 更具体，先命中，所以**工作台整版重部署也碰不到取样**。带 ETag/304、防目录穿越、`/api/health` 探活、`x-served-by: ecobox-sampling`。
- **不要再从这个仓部署 `ecobox-ops`**：它属于工作台（D1 9c9f6539…、财务照片、定时备份）。取样只改 `sampling_worker.js` 和 R2 里的文件。
- **独立域名**：`https://sampling.ecoboxmine.com/`（Worker 自定义域）。旧入口 `ops.ecoboxmine.com/sampling/` 继续可用；两者是不同源，本机 IndexedDB 各自独立，但云端的 D1 是同一份（开机自动补下来，见下行接口），换地址不再必须导出导入。
- **上行接口**（同一个 Worker，`sampling_api.js`）：`/api/health`、`POST /api/device`（首次登记换 token）、`POST /api/sync`（记录/行程批量上行）、`PUT /api/photo/<sid>/<idx>`（照片直传 R2 `sampling/photos/`）、`POST /api/device/label`、`DELETE /api/sample/<id>`（软删除）。跨域入口是 `/sampling/api/*`。
- **下行接口（2026-11-21 起，之前只进不出）**：`GET /api/samples?since=<ISO>&limit<=200` 返回 `since` 之后改动过的记录（`items[]` 带 `rev`、`photos[].url`、`deleted`），`GET /api/photo/<sid>/<idx>` 直接把 R2 里的照片流出来（`<img>` 带不上 Authorization，所以这条公开读，靠 `sample_id`+`idx` 定位）。两个路由都在 `handleApi` 里，路径前缀分别是 `/api/*` 和 `/sampling/api/*`。
- **下行同步是“只补不改”**：`pullCloud()` 拉回云端记录，`sample_id` 已存在且本机 `status!=="synced"` 的一律跳过（本机没传的改动优先），服务端 `rev` 不更高的跳过，`deleted` 的本地删掉；进度记在 kv `cloud_pull_at`，开机 1.5s 静默拉一次，「设置 → 从云端恢复记录」是手动入口。照片只落 R2 地址，不写 blob，避免占本机配额。
- **照片地址必须跟入口前缀**：`handlePull` 用 `url.pathname` 判断当前是 `/api` 还是 `/sampling/api` 再拼 `photos[].url`；写成写死的 `/api/photo/...` 会在 `ops.ecoboxmine.com/sampling/` 上 404（那是工作台的 route）。`devtools/t_cloud_pull.py` 断言了这一点。
- **表由 Worker 自建**：`ensureSchema()` 在首次请求时跑 `CREATE TABLE IF NOT EXISTS`，表名统一 `samp_` 前缀（`samp_samples` / `samp_photos` / `samp_trips` / `samp_trip_points` / `samp_devices` / `samp_revisions` / `samp_geo_catalog` / `samp_geo_packs` / `samp_migrations`）。所以加字段不需要控制台权限，发一版 Worker 即可。
- **身份不挡路**：手机端本地生成 `device_id`，第一次联网静默 `POST /api/device` 换长期 token，存在 kv `device_creds`；断网照样取样，记录排队。记录人字段可选，空值落为「未署名」。
- **GPS 与采样时间不可改**：接口层直接拒绝（`immutable_gps` / `immutable_time`），只允许改备注、描述、含量、照片。
- 部署：`py -3.12 ops\push_sampling.py $env:CLOUDFLARE_API_TOKEN`（`--files-only` 只传文件、`--code-only` 只更新 Worker、`--no-verify` 跳过线上校验）。走 Cloudflare API，**不需要 GitHub 写权限**。
- 新增静态文件必须同时加进 `ops/push_sampling.py` 的 `FILES`/`DIRS`，否则线上 404；`sampling_sw.js` 的 `STATIC`/`CONFIG` 也要对得上。
- 缓存头：`*.html`、`*.js`、`version.txt` 一律 `no-store`（否则「立即更新」永远拿不到新版本）；其余 1 小时。
- 请求分流：`/api/*`（独立域）与 `/sampling/api/*`（旧路径）先进 `handleApi`，其余走静态。取样页不需要登录态。
- 工作台入口：`ops/index.html` 顶部 tab 末尾追加「🧪 取样」按钮（`data-ext`），新窗口打开 `/sampling/sampling_helper.html`。
- 两个地址是不同源 ⇒ **各自独立的 IndexedDB 和离线副本**，装到桌面要认准一个；`manifest.json` 的 `id` 用 `"./"` 才能同时适配 `/ecobox-sampling/` 和 `/sampling/`。
- 发布前自检：`py devtools\check_ops_page.py`（抽 `ops/index.html` 内联脚本过 `node --check`）+ `py devtools\check_page.py sampling_helper.html sampling_history.html`（同样会抓「同名函数声明两次」这类整页挂掉的错）；线上验收 `py devtools\t_ops_live.py`、`py devtools\t_migrate.py`。
- **部署护栏（历史，2026-11-15 前）**：旧脚本曾比对本机 `ops/index.html` 与线上内联页面的长度来阻止"旧 ops 覆盖新功能"。取样改成独立 Worker 后这条已删除——本仓不再部署 `ecobox-ops`，也就无从回退工作台。要改工作台请去工作台自己的仓/流程。
- 上传走 Cloudflare API，跨境链路会偶发超时：`call()` 已有 300s + 3 次重试，且页面/`version.txt` 排在最前面先传。
- 部署脚本 `push_sampling.py` 现在的流程：`node --check sampling_worker.js` → 上传 `ecobox-sampling` → 确保 route → 线上校验（重试传播、断言 `no-store`、断言 `x-served-by` 确实是本 Worker，否则退出码非 0）。新增 `devtools/t_isolation.py` 专测"取样独立、工作台不受影响"，`devtools/t_cloud_pull.py` 专测跨设备下行同步（干净浏览器开机自动拉回、本机改动不被覆盖、云端删除跟着删、两个入口的照片地址都对）。
- **2026-11-15 事故**：07:26:51/53 有人/某流程往 `ecobox-ops` 推了一版**不含 `serveSampling`** 的 bundle（`/workers/scripts/ecobox-ops/versions` 里成对出现 `upload` + `triggered_by:secret`），线上 `/sampling/*` 全 404 十几分钟，手机端表现为黑屏/空白；07:39:59 又出现一次 `ecobox-ops` 部署。⇒ 已按上面的方式把取样剥离成独立 Worker + 独立 route，事故形态不再成立。
- Worker 里出现过两次同类 bug：正则字面量被写成 `\\.` / `^\\/+`（双反斜杠），导致条件永远不成立。已改为 `\.`，并在 `verify()` 里断言 `.html` 响应头必须是 `no-store`（否则"立即更新"永远拿不到新版，用户看到的是缓存里的旧页面）。改 `ops/worker.js` 后建议 grep `chr(92)*2` 确认没有残留。

## 换地址 / 换手机：数据搬家（2026-11）

- 两个源不共享 IndexedDB，**没有任何自动同步**；只能「旧地址导出 JSON → 新地址导入」。
- 路径：旧地址「设置 → 📤 导出完整备份」→ 新地址「设置 → 📥 从备份文件恢复（JSON）」（或记录页空库时那条「📥 从备份文件搬数据」）。
- `applyBackup()`：按 `sample_id` 去重（字符串比较），本机已同步的整条覆盖、本机未同步的保留但可补照片、照片 base64 → `Blob` 原样存回 IDB、`trips` 按 `t0`（缺失时 `id:` 前缀）去重；重复导入幂等。
- 测试：`py devtools\t_migrate.py`（空库入口 / 新增 2 / 照片字节一致 / 行程 / 二次导入不重复 / 刷新后照片仍在 / 历史页能渲染）。
- 若以后要「一键自动搬」，需要旧地址那版页面也带导出钩子（跨源 `postMessage` 或 `?export=1` 自动下载），**改完必须能推到 GitHub Pages 才生效**。

## 数据模型不变式（用户反复强调，不许再动摇）

1. **取样记录只对「坐标 + 地质事实」负责**：坐标、时间、观察、样品类型、化验、照片。
   **矿证不在取样记录里出现**，不是字段、不是外键、不是必填项。取样点可以落在任何矿证之外。
2. **矿证 = 分析视角（一个多边形筛选器）**，不是归属。「某点属于某证」是**读的时候算出来的**（点在多边形内），
   不是写的时候填进去的。矿证换发/拆分/改界，取样数据一个字都不用改。
3. 采集时按坐标猜出的证号只能作为 **采集快照**（`captured_*`，审计用），**不参与统计、不对外展示、不进导出**。
4. 项目/矿权分析端才做「范围内 vs 范围外」对比（点位数、元素均值、距离分布），用来判断矿权价值与扩界证据。
5. `area_id` 的语义是**工作区 / 图幅 / 项目**（离线命名空间、GPS 自动归档用），**不是矿证**。
   一个 area 可挂多个矿证；矿证也可以横跨两个 area。
6. QGIS 侧已符合：`field_samples` 字段为 Sample_ID/Symbol/Mineral/Description/Photo/Source/Ta2O5_pct/Nb2O5_pct/Sample_date，
   **没有**矿证字段 —— 同步脚本也不许加。

## 矿权分析框架（不变式之二）

**看整体，答局部。** 分析矿权不能只盯证内数据，必须从宏观大地构造往下收敛；但所有结论必须落回
「证内有没有东西 / 值不值得勘探 / 下一步怎么找」。

尺度阶梯（每一层都要有数据支撑，缺哪层标缺）：

- **L0 大陆·克拉通（1:10M）**：Congo Craton / Bangweulu Block / Irumide Belt / Mozambique Belt /
  Lufilian Arc / Mwembeshi 剪切带 —— 回答「这片大地构造位置对不对」。
- **L1 区域成矿带（1:1M）**：Irumide 期变形 + Kibaran 花岗岩 + LCT 伟晶岩带（Ta-Nb-Sn-Li-Cs）。
- **L2 图幅/矿区（1:100k）**：岩性、地质界线、构造、环形构造、接触带、磁异常（已有 geo 包）。
- **L3 矿权范围 + 1–5 km 缓冲**：边界、靶区、矿脉、已知矿化点（证内外对比）。
- **L4 点**：取样点 + 化验 + AI 照片解读。

结论载体是 **靶区台账（Target Ledger）**，不是散文：
`target_id, 名称, 层级来源, 依据[], 面积, 优先级, 状态(candidate/sampled/confirmed/refuted/drillable), 证据[sample_id…], 下次行动, 更新时间`。

数据回写规则：取样点落靶区内 → 追加证据 → 靶区状态机迁移。**AI 只汇总证据与置信度，不给"值得勘探"结论**，
go/no-go 由人拍板并记 decision log。取样点永不写入矿证归属（见第一条不变式）。

## 云基础设施（现状）

| 名称 | 值 | 说明 |
|---|---|---|
| 采样 API Worker | `https://fancy-heart-7a80.frankataix.workers.dev` | `/ping` `/sample` `/samples` `/ocr`，D1 `78e80331-66f2-486d-8d7a-d7cf906bc7a7`（表 `samples(sample_id,data,created_at,updated_at)`，整条 JSON） |
| 媒体 Worker | `https://ecobox-media.frankataix.workers.dev` | `POST /put?key=photos/<sid>/NN.jpg`（需 `X-Upload-Token`）、`GET /m/<key>`、`GET /health`、`POST /ai/desc`、`POST /ai/photo`；源码 `_deploy/worker/media-worker.js` |
| R2 桶 | `ecobox-media` | 照片/报告/图层；当前前缀白名单 `photos/ reports/ geo/ test/`，单文件 ≤16 MB |
| 上传口令 | `_deploy/worker/.media_token` | **不入库**；前端 `DEF_MEDIA_TOKEN` 内嵌（临时，见下） |
| 部署 | `$env:CLOUDFLARE_API_TOKEN=...; python devtools\deploy_media_worker.py` | 走 CF API multipart 上传，含 r2_binding + secret |

## AI（Gemini，2026-11 加）

- **端点**都在 ecobox-media Worker，需 `X-Upload-Token`；Gemini key 只存 `env.GEMINI_KEY`，前端拿不到：
  - `POST /ai/desc` `{text, sample?}` → `{description, category, subtype, assays[], notes}`
    把长描述规范化、把 `ta 0.05` / `钽0.05%` 统一成 `Ta=0.05%`，顺带定一级/二级分类。
  - `POST /ai/photo` `{key, force?}` → `{lithology, minerals[], texture, pegmatite_confidence, description, quality}`
    解读 R2 里的照片，结果缓存在 `ai/photo/<key>.json`，重复点击不重复计费。
- **模型**：文本 `gemini-3.5-flash-lite`、照片 `gemini-3.8-flash`（都有免费额度）。
  模型 ID 会下线（`gemini-2.5-flash` 已废弃并转到 3.5 Flash-Lite），worker 按 `TEXT_MODELS` / `VISION_MODELS`
  顺序自动降级，也可用 `MODEL_TEXT` / `MODEL_VISION` 环境变量钉死。
  实测（2026-11-02 真 key）：两个 ID 都在 `models` 列表内；文本 3~5 s，1024 px / 200 KB 照片约 35 s。
  热门模型会偶发 503 / 404 / 70 s 超时；`gemini()` 对 404 和任何 5xx（含超时，统一记 504）都换下一个模型，其余错误直接报回去。
- **前端**：编辑框 `✨ AI 整理描述`（结果可「撤销」）、每张照片右上角 `AI` 按钮、`AI 解读全部`；
  结果存 `localStorage.samp_photo_ai_v1`（键是照片 URL），卡片多一条 `AI：岩性 · 86%`，导出时并入 `photo_ai`。
- **照片说明**：解读完每张照片下方 `figcaption` 分三段——`岩性 · 置信 86%`（`<b>`）、`结构；矿物`（`.aimeta`）、
  模型描述（`.aidesc`，**全文显示，不做行数截断/省略号**），画质不佳再挂 `⚠ 偏暗`（`.aiq`）。由 `aiCapHTML(url)` 生成，
  `photoFig()` 初渲染和 `paintCap()` 复绘共用；没结果时返回空串，靠 `figcaption:empty{display:none}` 隐藏。
  版式是**一行一张**：`.sphotos` 纵向 flex，`figure.ph` 横向 flex（照片 124 px 定宽，手机上 96 px），
  说明占剩余宽度并在右侧留 46 px 给 `AI`/`✎` 按钮。**别改回田字格**——96 px 宽时说明会被挤成一行截断。
- **手工改说明**：解读完照片右上出现 `✎`（`data-photo-edit`），点开 `.pai-edit` 可改**岩性 / 矿物 / 描述**，
  保存写回 `samp_photo_ai_v1[url]` 并置 `edited:true`，`paintCap()` 重绘、`✎` 变绿；取消不改动。
  再跑一次 AI 会用新结果整体覆盖（`edited` 清掉），照片数据本体（`photos`/R2）不受影响。
- **忘记录入时补录**：取样页 `📷 从照片新建（自动定位）` → 选相册原图 → `exifFromBuffer()` 读 JPEG 的 APP1
  （HEIC 走 `Exif\0\0` 扫描）拿 GPS IFD + `DateTimeOriginal` → `createSampFromExif()` 建点：样号
  `M<拍摄日期>-序号`、状态 `待补录`、`source:"photo-exif"`，存 `localStorage.samp_new_v1`，再自动开编辑框补描述。
  有媒体令牌就顺手把这几张照片传上去。微信/QQ 转发、截图、压缩过的图没有 GPS，会明确报错而不是瞎猜坐标。
  **列表/地图/导出统一走 `sampAll()`**（= 本机新建 + `samples.json`），别再直接读 `SAMPLES`。
- **部署（2026-11-08 实际走通的那条）**：
  ```powershell
  cd _deploy\worker
  npx wrangler login          # 浏览器点 Allow，凭据存 %USERPROFILE%\.wrangler
  npx wrangler deploy         # 会把 script-API 传的旧代码覆盖掉，secret 保留
  (Get-Content .media_token -Raw).Trim() | npx wrangler secret put UPLOAD_TOKEN
  (Get-Content .gemini_key  -Raw).Trim() | npx wrangler secret put GEMINI_KEY
  ```
  另有 API token 路径：`python devtools\deploy_media_worker.py`。冒烟脚本 `python devtools\smoke_worker.py`
  （打线上 `/health` `/ai/desc` `/ai/photo`，只读本地令牌，不打印）。
- **实测延迟**：文本 3~5 s；**1.3 MB 原图**在 3.8-flash 上会顶到 70 s 超时，自动退到 3.5-flash-lite 才出结果（约 75 s）；
  同一张图压到 200 KB 后 3.8-flash 约 35 s。**待办：上传前在浏览器里压到 ~1600 px**，否则每张照片要等一分多钟。
- **测试**：`node devtools\test_media_worker.mjs`（真跑 worker，只替换 R2 / Gemini 两个外部边界，31 断言）
  + `devtools\t_ai.html`（24 断言，只替换 `fetch`，页面解析/落盘/渲染全真跑）。

## 云端鉴权（2026-11-07 起）

- 采样 Worker 已配 `APP_TOKEN`：`/ping` `/sample` `/samples` `/sample/<id>` `/ocr` 全部要求 `X-App-Token`，没带就 401。
  改之前是**全开**的（`env.APP_TOKEN` 为空时整段鉴权被跳过），等于任何人可读、可覆盖、可删 D1 里的取样记录。
- 令牌只存本机：`_deploy/worker/.sampling_token`，**不入库、不进仓库**。泄露或丢失就在 CF 重新
  `PUT /accounts/<acc>/workers/scripts/fancy-heart-7a80/secrets` 覆盖成新值，再让设备重扫一次。
- 设备授权：打开 `sampling_helper.html?t=<令牌>` 一次即可，页面把令牌写进 IndexedDB `app_token` 并清掉地址栏的 `?t=`；
  `_deploy/bootstrap.html` 是本地二维码页（每台设备扫一次）。
- 没授权的设备照样能离线记录，只是同步标 `failed`、提示「需要访问令牌」；补上令牌后点顶部「同步」补传，数据不丢。
- 媒体 Worker 的 `UPLOAD_TOKEN` 是**另一个独立口令**（仍硬编码在前端，见 S5 待办）。两者故意不共用：
  前端是公开的，合并只会把一个泄露点放大成全部权限。

## S1（照片搬 R2 + 取样与矿证解绑）— 已上线

- D1 里 36 个样点、58 张 base64 照片已迁到 R2，`/samples` 载荷 **53.4 MB → 29 KB**（约 1840×）。
- 迁移脚本：`devtools/migrate_photos.py`（`--dry-run` / `--apply [--limit N]`），迁移前自动备份到 `_deploy/backup/samples_<ts>.json`。
- 采集页 `uploadSample()` 现在先 `POST /put` 传照片拿 `{key,url}`，`/sample` 只收 key；离线时照片仍以 Blob 存在 IndexedDB，联网同步才上传。
- 取样记录不再写 `licence/license_no/license_holder`，只留 `captured_licence`（采集时快照，仅"位置参考"）；详情页、列表、CSV 均不再输出矿证列。
- **已知临时风险**：媒体上传口令内嵌在前端（公开仓库可见），只能写 `photos/ reports/ geo/ test/` 且 ≤16 MB。后续（S5）改为经采样 Worker 服务端代理，前端不再携带口令。

## 多矿权（多证）处理

数据分两层，文件名即边界：

| 文件 | 内容 | 是否发布 |
|---|---|---|
| `licences.json` / `areas.json` | 公开矿证与工作区（当前只有 42881 / serenje） | 是（GitHub Pages） |
| `licences.local.json` / `areas.local.json` | 仅本地矿证与工作区（43004 / kalomo） | 否，已进 `.gitignore` |

- 前端 `loadData()` 同时请求四个文件，后两个用 `jgetOpt` 容错：线上 404 自动跳过，本地有则合并。
- 合并规则 `mergeBy(pub, loc, key)`：**本地优先，公开兜底**；同 `no`/`id` 以本地为准。
- `devtools/build_public.py` 有守卫：`licences.json` 里出现非公开矿证直接 `SystemExit`，不再静默过滤。
- 新增一个矿证：① 在 `licences.local.json` 加条目（`no/area_id/center/info/geology`）→ ② 在 `areas.local.json` 加工作区（`id/bbox/center`）→ ③ 有地质数据就放 `geo/<slug>/` 并在 `GEO_SLUGS` 注册 `area_id -> slug`。不改页面代码。
- 43004 现状：只有 bbox 与中心点，**没有边界 KML、没有地质图层**，所以「项目地图」只定位到中心；可在页面「设置」里上传它的 KML 补边界。

## 取样与矿证解耦（采集页）

- 采样记录不再写 `licence/license_no/license_holder`，只保留 `captured_licence`（采集时所在地块快照，仅"位置参考"，非归属）。
- 详情页/列表/CSV 均已移除矿证列；需要"证内评价"时在分析端用点在多边形内做空间关联，而不是写进取样表。

## 前端结构：项目（area）为一等对象

- 侧栏 `#plist` 只列**项目**（一个 `area_id` 一行），显示 `项目名 / N 本矿证 / 综合状态`；矿证不再出现在侧栏，`plistHtml(activeArea)` + `projRows()`。
- 页面标题 `#ttl` 是项目名，`#sub` 列该项目的矿证号与持有人；状态 = `projStatus()`（任一矿证有效则「有效」）。
- 五个页签都按项目聚合，入参统一是 `ls = projLics(PROJ)`：
  - `tabIntro(ls)`：项目介绍 + 地质背景 + 取样要点；带「更新」按钮（`#introUpd`）→ `refreshIntro(btn,ls)`：`introFacts()` 汇总矿证/地质/取样/工厂关键事实，无 worker 走 `buildIntroTemplate()` 模板聚合，有 `localStorage.worker_url` 则 POST `/summarize`（`X-App-Token: s_token`）让 Worker 用服务端 AI key 精炼；结果存 `localStorage.lic_intro_override[area_id]`（覆盖显示，不改 licences.json）
  - `tabMap(ls)` / `mapMount(ls)` / `mapDraw()`：`projBBox()`/`projCenter()` 合并所有矿证 KML 的 bbox，一图画多条边界，`MAP.ks=[{no,k}]`
  - `tabReports(ls)`：报告列表，支持 `img`（PNG 图，`<a><img class="repimg">`）与 `legend`（图例）字段；42881 现有 5 条文字报告 + 8 条 QGIS 专题图报告（`report/serenje/map_01..08.png`，存 R2 桶 ecobox-media，经 `GET /m/<key>` 公开读）
  - `tabSamples(ls)`：读 `SAMPLES`，按几何归入本项目（见下条「取样归属」；`area_id` 不再参与筛选），不属于任何项目的点单列「未归属」；顶部「取样统计」卡 + **二级分类**：一级 `category`（取样 / 标记点，`SAMP_CATEGORIES`）→ 二级 `subtype`（取样：岩石/土壤/刻槽/其他；标记点：桥/路口/道路/电线/土地/农户/其他标记），`sampCat()` 优先读数据里的 `category/subtype`，缺失时按 `sample_type` + 描述关键词回退（`markerSubCat()`），数据由 `devtools/samp_classify.py`（`classify_samples.py --force` 可重跑）补全；分段按钮 `[data-scat]`（全部/取样/标记点）同时过滤列表和地图（切项目自动重置）；每点 `sampleCard()`（照片缩略图/`nophoto` 占位、品位 `gradeFmt()`（空值返回 `-`）、`hasTaNb` 为假时整行不显示、`status==="待化验"` 时不显示状态胶囊、化验 assays、坐标、记录人、描述）。**「上传照片」按钮**（`data-upload` → `uploadPhotos(sid,btn)`）：选图 → `POST ${MEDIA_URL}/put?key=photos/<sid>/<NN>.<ext>`（`X-Upload-Token` 读 `localStorage.m_token`，首次缺则 prompt 输入）→ 成功 URL 存 `localStorage.samp_photos_v1[sid]` → 渲染时 `sampleAllPhotos()` 合并（≤6 张）。**取样点地图**：统计卡下方 `#smap`（复用 `.gmap` 瓦片地图）：`mapMountSmap(rows,ls)` 用 `smapBBox()` 取有坐标样点范围（无坐标则退回 `projBBox(ls)`），`smapDraw()` 画 Esri 瓦片 + 矿权边界（虚线背景）+ 取样点（圆点=取样、按 subtype 着色 `SUB_COLORS`；菱形=标记点），z≥14 显示样号；点标记 → 滚动/高亮对应取样卡（`data-card`），支持拖动/滚轮/±/⌖/⤢/卫星道路切换。**联动与编辑**：点卡片空白处 → `smapFocus(sid)` 地图居中放大 + 琥珀色高亮（`.liccard.focus`）；点地图标记 → 跳到卡片；照片点击 → `openLightbox()` 全屏大图（多图可翻页）；「编辑」按钮 → `editSampleDialog(sid)`（描述 / 经纬度 / 用当前定位修正 GPS / 一级分类下拉 + 二级分类**标签墙**（`.subtags`：`SUB_BY_CAT` 两组全部平铺成可点标签，取样=岩石/土壤/刻槽/其他，标记点=桥/路口/道路/电线/土地/农户/其他标记；点标签自动同步一级分类，非当前组的标签变灰）/ 记录人 / 照片上传与放大）。**Ta₂O₅、Nb₂O₅ 输入框已取消**：品位统一写在描述里，描述下方 `.insrow` 快捷插入统一代码 `Ta=` `Nb=` `Li=` `Cs=` `Be=` `Sn=` `%` `ppm`（插入到光标处），避免同一元素出现多种写法；改动写 `localStorage.samp_edit_v1[sample_id]`，渲染时 `sampData(s)` 合并覆盖（不改 `samples.json`），「导出 samples.json」→ `exportSamples()`（数据由 `exportDoc()` 生成：`{note,deleted,samples}`，`deleted` 是本机删除清单，QGIS 侧的 `sync_field.py` 靠它从 gpkg 里删点）下载合并后全量数据。**导出可直接覆盖仓库文件**：工具栏「📁 绑定保存目录」（只在 Chrome/Edge 出现，`fsSupported()`）→ `showDirectoryPicker({mode:"readwrite"})` 选一次 `workspace\_repo\ecobox-sampling`，句柄存 IndexedDB `ecobox_fs/h.dir`；此后「导出 samples.json」→ `fsWriteSamples()` 用 `getFileHandle("samples.json",{create:true})+createWritable()` 原地覆盖，不再走下载。新会话 Chrome 要一次 `requestPermission` 授权（点「允许编辑文件」）；未绑定/未授权/浏览器不支持时自动回落为下载。**删除**：卡片「删除」或编辑弹窗「删除这个点」→ `confirm` → `deleteSample(sid)` 记入 `localStorage.samp_deleted_v1`（同时清掉该点的编辑覆盖 `samp_edit_v1` 与本地照片列表 `samp_photos_v1`），`tabSamples`/地图/统计/`introFacts` 全部用 `isSampDeleted()` 过滤；**删除是一步到位的**：确认弹窗（写明"不能撤销"）→ 立刻从列表/地图/统计里消失，不再提示"导出 samples.json 后才能永久移除"（墓碑仍记在 `samp_deleted_v1`，只是用户看不到，防止 `samples.json` 重新导入时复活）；`exportSamples()` 导出的 samples.json 不含已删除点（替换文件并提交后即永久移除；R2 照片因 media worker 无 DELETE 端点，只解除页面引用）。桌面端 `.sampwrap` 左列表 + 右 440px 粘性地图（`top:98px`），窄屏（<1000px）上下堆叠。`tabFactory(ls)`（读 `FACTORY`）；旧的 `tabFeed/wireFeed` 已不用（动态入口移除，数据 `lic_feed_v1` 仍保留）
- 路由：`#proj/<area_id>` 进项目；`#lic/<no>` 仍可用（自动定位到该证所属项目）。
- 取样归属**按几何算，不看 `area_id`**：`zoneInProj(projId,lon,lat)` → `licence`（P1，点在 `geo/<slug>/licences.geojson` 的矿权多边形内，返回命中的证号）/ `sheet`（P2，点在 `areas.json` 该项目的 `bbox` 图幅范围内）/ `outside`；`sampInProj()` 只认前两者，`sampUnassigned()` 汇总不属于任何项目的点（页面底部「未归属」段）。`tabSamples`、`sampUnassigned`、取样地图、统计（矿权内 N / 图幅内·矿权外 M）、卡片徽标（`矿权内 42881` / `图幅内·矿权外`）都用它。`areas.json` 每条可加 `"geo": "<slug>"` 指向 `geo/<slug>/`；几何 fetch 失败或离线时用 `lic_geo_v1` 缓存，缓存也没有就退回图幅 bbox（不再区分矿权）。
- `geo/serenje-1330nw/licences.geojson` 由 `C:\QGIS_Local_Work\Serenje_1330NW\Serenje_licences_36413_42881.kml` 转换而来（两个矿权各一个 Polygon），properties 只有 `no` / `name`。`geo/` 不入库，线上靠 R2：`python devtools/publish_geo.py serenje-1330nw` 上传到 `geo/<slug>/licences.geojson`（`--check` 只核对；Worker 前置 CF 会挡非浏览器 UA，脚本已带 UA/Origin）。
- 版本自检：`PAGE_VER`（`build_public.py` 用 `%Y%m%d-%H%M` 替换占位 `__PAGE_VER__`，同时写 `version.txt`）对比同目录 `version.txt`（`cache:"no-store"`），不一致时页面底部弹 `.newver` 条「有新版本 X（当前 Y）· 刷新」→ `location.replace(path?v=X)` 绕开 Pages 的 10 分钟 CDN 缓存；启动时 + 每 5 分钟 + `visibilitychange` 各查一次，404/离线时静默。
- 新增/编辑/删除矿证仍在「设置」里（项目 → 矿证两层），改完侧栏只更新「N 本矿证」计数。
- 测试：`t_multilic.html`（侧栏只列项目、加证后计数变 2、两张边界卡、地图画两条环）。
## 采集页（sampling_helper.html）页面结构

- 底部导航 4 项：`pg-form`（野外取样）/ `pg-list`（历史数据）/ `pg-map`（地图）/ `pg-set`（设置）。
- 顶部栏只剩 `.netdot`（网络状态点）+「同步」按钮（`#syncbtn`），**不再有标题**；`header` padding 6px、按钮 30px 高，整条 42px，把竖向空间还给内容。
- 设置页「☁️ 云端同步」默认只显示状态句（`#cloud_state`：已连接 / 未连接）+「测试连接」；Worker 地址与令牌收进 `<details>`「高级」，`#s_token` 不再默认暴露。令牌正常走 `?t=` 链接一次性写入（`store.app_token`），401 时提示「用带 ?t= 的链接重新打开」。
- 设置页 9 个分区，按使用频率排：**🚦出发前检查 / 📲添加到桌面 / ☁️云端同步 / 📊本机数据（记录人合并进来，进页面自动统计）/ 📤备份与恢复（导出+云恢复+JSON 恢复，「更多格式 GPX/KML/CSV」折叠）/ 🗂矿证 / 🔄版本更新（`#btn_now` 立即更新 + 强制重下折叠）/ ℹ️使用说明（折叠）/ 🗑危险操作**。
  改版时删掉：单独「记录人」卡片、「刷新统计」按钮（进页面即算）、危险操作卡里重复的版本号、旧「说明」里的重复条目。回归：`t_settings.py`（18 条）。
- 有新版本时三个入口同时亮：底部条「立即更新」、导航「⚙️ 设置」上的红点（`#setdot`）、设置页 `#btn_now`；三者都走同一个 `applyUpdate()`。
- 坑：`$("id").onclick=…` 是顶层语句，删元素忘删绑定会抛错并让**该 script 后面所有顶层绑定全部不执行**（按钮集体失灵）。改设置页后必跑 `.agent_tmp/audit_ids.py` 查「JS 引用但 HTML 没有」的 id。
- `pg-form` 内两个视图，用 `#formtabs` 切换：`tab_cur`（野外取样，录入表单）、`tab_trip`（行程，轨迹记录 + 历史行程）。
  切换函数 `setFormTab("cur"|"trip")`；进行程视图才 `updTrk()/renderTrips()`。
- `pg-list` 是独立一级页面（原来的 `tab_list` 已拆出来）：点导航先 `saveDraft()` 再 `renderList()`。
  老客户端 `kv.cur_page === "pg-list"` 直接落到该页，`"pg-track"` 映射到 `pg-form` + 行程视图；`kv.form_tab` 记住上次停留的视图。
- 记录人由登录锁定：`openLogin()` / `submitLogin()`，账号 `ACCOUNTS` 写在 HTML 里（离线无后端，已知取舍）；
  `#f_recorder` 只读，值取登录身份，保存时 `recorder` 直接取该字段，软件内无「切换」入口。
- 取样视图有**草稿自动保存**：`kv.draft`（文字/含量）+ `kv.draft_photos`（照片 Blob），切页/切后台/刷新后自动恢复，保存或「清空本次输入」后清除；半天以上视为过期。编辑旧记录期间不写草稿（避免被当成新记录）。
- 历史数据页 = **全部现场记录**：样品 + 标记点（本机，可编辑）、云端独有记录（只读）、**行程**（可直接回放/编辑）、以及**未保存的草稿**（置顶一条，点它回表单）。
  `drawList(local, cloud, extra)` 三个来源合并后按时间倒序（`rowTs()`：样品用 `created_at/sample_time`，行程用 `t0`）。
  两个筛选维度：`#chips_rectype`（全部/野外取样/标记点/行程）与 `#chips_filter`（全部状态/待同步/已同步/☁️ 仅云端）；后者只作用于样品，选「行程」时整行隐藏。
  `#list_stat` 分别计数：`共 N 条 · 样品 a · 标记 b · 行程 c · 云端 d · 待同步 e 条`。
  云端独有的记录标「☁️ 云端」、只读，点「⋯ 更多」时自动落库再编辑；`#cloudbar` 给「存到本机」批量入口（`pullSamples`）。
  云端数据缓存在 `kv.cloud_samples_v1`（60 秒节流、非阻塞：先用缓存画一遍再补刷新，弱网不卡列表），离线时只用缓存。
- 列表卡片的三个 class 别混：样品/标记/云端用 `.samcard[data-sid]`，行程用 `.samcard[data-tid]`，草稿用 `.draftcard`（**不是** `.samcard`，否则测试里数卡片会多一条）。
- 行程：记录中在 `#triplive` 显示实时卡片（时长/里程/点数），`#formtabs` 的🧭上有红点；回放轨迹会在切到地图页时自动清除。
- 设置页：`#set_user` 显示当前记录人；`#set_stat` 显示本机数据（样品/待同步/照片/行程/里程/离线瓦片）。
- **云端恢复**：`pullSamples()` 用 `GET {worker}/samples`（`X-App-Token`）把 D1 里已有记录补回本机：本机没有的新增、本机已同步的覆盖、本机未同步的保留；入口在设置页「♻️ 从云端恢复记录」和空列表页的按钮。云端记录的照片只有 R2 `url`（无 blob），缩略图/详情用 url 兜底，`uploadPhoto()` 见到 `key+url` 直接复用不再重传。
- **备份导入**：设置页 `#btn_import` → `#file_import` 读取「完整备份 JSON」（`{app,samples,trips}` 或裸数组），照片 `data`(base64) 用 `unb64()` 还原成 Blob；合并规则同云端恢复（新增 / 覆盖已同步 / 保留未同步）。导出时照片同时写 `data` 与 `key/url`，保证「导出→导入」可完整往返。
  导入前每条记录过一遍 `normImported()`，**另一套软件（ecobox / QGIS）导出的 `samples.json` 可以不转换直接导入**：`lat/lon`→`latitude/longitude`、`datetime`→`sample_time`（没时间就从编号 `S20261012-003` 推日期）、`photos` 字符串 URL→带 `key` 的对象（同步时复用，不重传）、中文 `status`（待同步/已同步/失败）→`pending/synced/failed`、`category=标记点`→`kind=marker`、`ta2o5_pct` 等化验列→`assays`、`area_id` 经 `areas.json` 补 `area_name`。命令行批处理用 `devtools/import_legacy_samples.py`。
- **术语（统一）**：记录类型一律叫「**野外取样**」，与「标记点」「行程」并列；页面上不出现单独一个「取样」。数据层不动——`category`/`kind` 仍写 `取样`/`sample`，`licences.html` 只在显示时用 `catLabel()` 翻成「野外取样」。记录页三个 tab 不换行（`.tabs button{white-space:nowrap}`，≤359px 字号降到 12px）。
- 坐标区 `.gpsrow` 三个按钮（获取定位 / 地图选点 / 定位查看）一行三等宽 36px；改动后要在 320/360/414px 复测不换行。

## 取样历史记录页（sampling_history.html，2026-11 拆分）

- **职责拆分**：`sampling_helper.html` 只管现场取样（录入、定位、拍照、保存、只读详情）；「完善历史」全部搬到 `sampling_history.html`——维护状态、化验项（Ta₂O₅/Nb₂O₅ 等）、照片说明与 AI 标签、AI 整理描述 / AI 解读、维护记录、数据体检 / 镜像修复 / 完整备份 / 化验 CSV。
- 两页**共用同一份 `field_sampling` IndexedDB**（`samples` / `kv`），不复制、不迁移数据；`store` 的 `worker_url`、`app_token`、`media_token`、`cloud_samples_v1` 也是同一批键。所以历史页改完，取样页立刻能看到。
- 入口三处：设置页「🗂 矿证 / 地质资料」卡里的「取样历史记录」、列表记录详情弹窗里的「🧪 完善化验结果」（带 `?sid=` 深链直接打开那条）、以及直接访问 URL。
- **坑（必须记住）**：`sampling_sw.js` 里导航请求的兜底是「返回主页面缓存」，新页面**不加进 `PAGES` 就会打开成 sampling_helper**（现象：URL 是 history，DOM 却是取样页）。加页面时同步改 `PAGES`，并 bump `CACHE`。
- 历史页列表：搜索框（编号/备注/地区/元素）、类型 chips（全部/野外取样/标记点）、维护状态 chips、同步状态 chips；卡片直接显示 4 个化验值 + 照片数 + AI 标记；云端独有记录标「☁️ 云端」，点开自动 `ensureLocal` 落库后可编辑。
- 结果面板 `openResultSheet()` 的 DOM 从取样页整体搬过来（`#ressheet`），只做了两处适配：去掉「🗺 地图上看」按钮、`renderList()` 直接调用。
- 测试：`.agent_tmp/t_history_page.py`（列表/搜索/筛选/编辑保存/同库校验）、`t_history_ui.py`（390+320px 无重复 id、无横向溢出、面板分区）。

## geo_packs 离线地质包（Chitambo 1230SE，2026-11）

- 生成：`build_geo_pack_chitambo.py`（QGIS Python，只读 `C:\QGIS_Local_Work\Chitambo_1230SE\1230SE_data.gpkg`），先写本地 `geo_packs/chitambo.json`，再复制到仓库同名路径。
- 结构：`{id,name,geo{litho[{s,r,b}],bounds[{t,p,b}],abc[],faults[],veins[],occs[{p,s}]},zones[{no,zone,name,ring,bb}],rights[{no,ring,b}],roads[{t}],geoimg[]}`；坐标一律 `[lat,lon]`，环只存外环且不闭合。
- 规模：229 岩性环 / 581 界线 / 7 靶区 / 7 矿权 / 635 道路 / 9 矿点，约 373 KB。`rings_of()` 取 2D 外环并简化，否则原始几何 >10 MB。
- **缺字段会崩**：早期包没有 `geo.abc`，`selectRegion()` 直接赋值会报 `GEO.abc is not iterable`。现在页面用 `{litho:[],bounds:[],abc:[],faults:[],veins:[],occs:[],...p.geo}` 归一化，包里也应显式写空数组。
- 校验：`validate_pack_against_sheet.py` 把每个顶点投到 `1230SE_Chitambo_georef.tif` 取灰度；界线和岩性环约 91% 落在印刷线条上（中位灰度 38）即对齐正常。`render_pack_preview.py` 输出叠加预览 PNG。
- 前端：`AREAS` 的 `chitambo_1230se`（bbox `30.4,-13.05,31.25,-12.35`，`map_pack:"chitambo"`）；`LITHO_COLOR` 必须含 `G2/G3/G4`；`geo.bounds` 与 `rights` 仅在选中该图幅时绘制。

## 野外端首屏与地图点位（2026-11）

- **首屏默认是地图**：启动时若无 `cur_page`，走 `kv.start_map`（默认 1）→ 进 `pg-map`；设置页「打开 App 先看哪一页」可改回先开表单。刷新仍回到上次停留页，不受影响。
- **地图点位**：`showMapPop(s)` 渲染只读卡片（编号 / 类型 / 时间 / 坐标+精度 / 同步状态），「居中」把视野挪到该点；`tapInspect()` 在 pointerup 里按 26px 半径找最近的点，点空白处收起。只有非选点模式（`pickMode`）才触发，不干扰地图选坐标。
- **右上角计数**：`#mapstats` 显示「🪨 取样数 · ▲ 标记数 · 🔴 待传数」，在 `map._draw()` 末尾刷新；进入地图页会先 `refreshSampleCache()` 再重绘，保证刚存的点立刻可见。
- **旧地址提示**：`ops.ecoboxmine.com/sampling/*` 上出现「已搬到 sampling.ecoboxmine.com」条，
  `bottom` 取 `nav` 实际高度 +8（压在底栏之上，不挡按钮），点「知道了」写 `kv.moved_notice` 不再打扰。
- **一键回归**：`py -3.12 devtools/run_tests.py` 串跑 `t_sync_api` / `t_isolation` / `t_ops_live` /
  `t_move_notice` / `t_map_points` / `t_layers` / `t_site_plan` / `t_client_sync` / `t_migrate`，只报结论；
  需要 `$env:CLOUDFLARE_API_TOKEN`（`t_isolation` 用）。`t_site_plan` 抓地图画布的棕色/蓝色/橙色像素数，
  确认等高线与厂区面真的画出来了（关图层后归零）。
- 测线上页面时用手机 UA 抓 `geo_packs/*.json`：裸 `urllib` 的 UA 会被 Cloudflare 挡成 403。
- 内联样式写成的浮层在 Chrome 里会被规范化成 `z-index: 9999`（冒号后有空格），Playwright 的
  `[style*='z-index:9999']` 匹配不到，写选择器时要带空格。

## 版本号只有一处入口（2026-11 事故）

- 症状：底部「🔄 有新版本」点了「立即更新」还是弹，反复出现。
- 原因：`version.txt` 被单独升到 `20261115-1200`，而页面里 `const APP_VER="20261115-1001"` 没动。
  `checkUpdate()` 用 `version.txt > APP_VER` 判断，于是永远为真；`forceAppUpdate()` 清缓存重载回来
  拿到的还是同一个旧 `APP_VER`，于是无限追问。
- 规矩：**永远只跑 `py -3.12 devtools/bump_version.py`**，它同步改页面 `APP_VER`、设置页显示版本、
  `sampling_sw.js` 的 `CACHE=sampling-vNN`、`version.txt` 四处。不要手改 `version.txt`。
- 兜底：`ops/push_sampling.py` 的 `version_check()` 在上传前比对 `version.txt` 与 `APP_VER`，
  不一致直接退出（不带你上线）。
- 用户侧兜底：`applyUpdate()` 点完就把该版本静默 30 分钟（`updSnoozedVer`），万一拿到 CDN 旧页面
  也不会刷回来又弹；设置页的「🔄 现在更新」入口始终可见，不靠底部条。
- 看门狗：`devtools/t_version_sync.py` 比对本地/线上 `version.txt`、`APP_VER`、SW 缓存名；
  `devtools/t_update_bar.py` 验证打开 5 秒不弹新版条 + 版本漂移时部署被拦。

## 地质图页与离线下载记账（2026-11）

- **新页 `pg-geo`（底部 ⛏ 地质图）**：三块内容 —— 区域资料包（✅ 已存本机 / ⬇ 未下载）、资料分类、
  离线底图（瓦片数 + 管理入口）。资料怎么分组见下面「资料分类」一节（地质图 / 矿点固定在前，其余自建）。
  选择写进 `kv.layer_sel = {img:{src:0|1}, grp:{...}}`，**缺省=显示**，启动时读回；地图绘制靠 `layerOn("img:xxx")` /
  `layerOn("grp:litho")` 逐层判断，`setLayer()` 改完立刻重绘。
- 地图上的 `⛏` 按钮（`#mgeo`）改为**跳转地质图页**，不再原地开关整层——入口只有一个，避免两套开关打架。
- 该页不依赖地图：`REG.list` 为空时自己拉 `geo_packs/index.json`；没选区域时开关照常可点（只是不显示要素数），
  选了区域后 `selectRegion()` 会回刷这一页的数量。
- 新增资料 = 在 `geo_packs/<id>.json` 里加 `geoimg` 条目（`name/src/n/s/e/w/rot`，图片放 `geo_packs/img/`）或加 `geo` 图层，
  页面自动出现开关，不用改代码。
- **离线下载记账**：`viewJobs()` 算当前视野 + `dl_extra` 的瓦片集合，`refreshDlView()` 显示
  「本次 z×–z× 共 N 张，已缓存 M 张，还要下 K 张（约 X MB）」；**K=0 时按钮置灰写「✅ 无需重复下载」**。
  `runDl(jobs,label,meta)` 成功后写 `kv.dl_log`（保留 10 条：label / 张数 / z 范围 / bbox / 时间），
  面板底部「📚 已下载的区域」列出并带「查看」跳回；赞比亚与矿区按钮也用同一套判定置灰。
- 坑：`openDl()` 从地质图页调用时 `map` 还是 null（地图只在进 pg-map 时初始化），已改成先切到地图页再开面板。

## 厂区设计图层：北区/南区 + 2m 等高线（2026-11-23）

- 来源：QGIS 导出的三个 KML（WGS84 经纬度），`北区_生活区.kml`、`南区_重选工厂.kml`、`厂区等高线2m.kml`（153 条线，线名就是高程 `1272m`）。
- 生成：`devtools/build_site_plan.py --src <KML 目录>` 把三个文件写进 `geo_packs/serenje.json` 的
  `design[{n,k,r,b}]`（面，k=north/south）与 `contours[{e,p,b}]`（线，e=高程），RDP 抽稀 1e-5°（约 1.1 m），
  面积误差 <0.05%（北区 2960→249 点、南区 1261→128 点）；同一目录里别家公司矿证的 KML 按文件名「北/南」过滤掉。
- 地图：`DESIGN` 蓝(#0ea5e9)/橙(#f59e0b) 半透明面 + 虚线边 + 名称；`CONTOURS` 棕色线（`e%10==0` 加粗，
  z<13 只画 10m 整数倍，z≥15 才标高程），两者都**不受 ⛏ 地质开关影响**。
- 地图新增 `🏭` 按钮（`#mplant`）：视野直接跳到北区+南区范围（z=16）。
- 资料包带版本号：`geo_packs/index.json` 每个包写 `v`，`regPack()` 发现本机缓存的 `p.v` 比清单旧就重新下载
  （否则手机上一直用老包，新图层永远不出现）。

## 资料分类：地质图 / 矿点固定，其余自建（2026-11-23）

- 用户定的优先级：**地质图永远第一、矿点第二**，剩下的类型由使用者自己建、自己归类（文件以后会很多）。
- 状态存 `kv.geo_cat = {groups:[{id,n,lock?}], map:{layerId: groupId}}`；`CAT_FIXED` 里两个 `lock:1` 的组
  （`map`=🗺 地质图、`occ`=⛏ 矿点）由 `normCat()` 强制排在最前，且没有改名/删除/上下移按钮。
- 资料 id 与 `layerOn()` 同一套：`img:<src>` / `grp:<key>`，所以「归类」和「显示开关」互不干扰。
- `layerGroup(id)`：用户指定（`CAT.map`）优先；否则按 `CAT_DEF` 给默认组
  （litho/faults/veins→geo、abc→pred、design/contours→site、parcels→right、roads→road、occs→occ、`img:*`→map），
  都没有就落到「📦 未分类」（只在有内容时出现）。
- 页面交互：点「✏️ 编辑分类」后，每行出现原生 `<select>`（手机上就是系统选择器），可换分类 / 归到未分类 /
  ＋新建分类；组头出现 ✏️ ↑ ↓ 🗑。**删除分类 = 里面的资料按 `CAT_DEF` 回到默认组，不删数据**（`confirm()` 有提示）。
- **顶部标签条**（`#cat_tabs`）：每个分类一个 chip，横向可滑、`position:sticky` 吸在卡片顶；点一下 `gotoCat(id)`
  滚到对应分区（落在标签条下面，不再手动翻）。滚动时 `scrollBox()` 找真正能滚的容器（页面或 `main`），
  rAF 节流算「标签条底部下面第一个分区」决定高亮；`CAT_LOCK` 让平滑滚动那 900ms 不被监听抢走高亮。
- 新建分类用 `prompt()`、删除用 `confirm()`，和全站其它地方一致，没有另造弹层组件。
- 加新资料不用改代码：往 `geo_packs/<id>.json` 加图层（`geo.*` / `geoimg`）后自动落到默认组，再在页面里选一次分类即可。
- 测试：`devtools/t_geo_cat.py`（固定顺序、矿点独立成组、图幅归地质图、新建/移动/刷新保留/删除回默认、开关照常）。

## 底部导航（2026-11 改版）

- 高度由 `:root{--navh:64px}` 统一控制：`nav{height:var(--navh)}`、`main` 的 `padding-bottom:calc(var(--navh)+28px)`、
  `#update_tip` / `#off_tip` 的 `bottom:calc(var(--navh)+env(safe-area-inset-bottom))` 全部引用它，**改高度只改一个值**。
- 五个标签用两字短名：取样 / 数据 / 地图 / 地质 / 设置（`data-pg` 不变，脚本里的 `.click()` 选择器照旧）。
- 页面内子标签（`✏️ 取样` / `🧭 行程`）保留 emoji，和底部短名分层。窄屏 ≤360px 字号降到 13.5px。
- `#setdot` 用 `top:50% + translateY(-50%)`、`left:calc(50% + 18px)` 贴住两字标签。

## 设置页结构（2026-11 重排）

七张卡，按“出门前 → 平时 → 排障”排：🚦 出发前 / 📲 桌面图标 / ☁️ 同步与云端 / 💾 备份与恢复 /
👤 记录人与本机 / 📊 本机数据 / 🔄 版本与帮助（末尾单独一张危险操作）。

- **删掉的重复**：备份卡里「选备份文件，开始搬」与「从备份文件恢复」是同一个 `#file_import`，删掉前者及其绑定
  `B("btn_migrate")`（`btn_migrate2` 在数据页空态里仍在用）。
- **修好的死代码**：`openLogin()` / `#loginmodal` 原本全站没有入口（记录人只能显示不能换），现在设置页
  「记录人与本机」有关联的 `#btn_login`「切换」按钮。
- **云端状态说实话**：`renderCloudState()` 原来依据旧的 `app_token`（workers.dev 时代）判断，新同步走
  `device_creds.token` + 同源 `/api`，所以老逻辑会误报“没连上”。现在读 `ensureDevice()` 的 token 和
  `S.all()` 的待传条数，输出“云端已就绪 / 还没登记 / 当前离线”。
- **遗留东西收进折叠**：`#s_worker` / `#s_token` / `#btn_synctest` 只服务旧云端（AI 识别 `/ocr`、历史 `/samples`），
  连同「测试旧云端连接」一起放进 `#adv_box`，并说明“日常同步不用管”。
- **资料入口归位**：`licences.html` 挪到地质页底部，`sampling_history.html` 挪到数据页底部，设置页不再重复。
- 现存给脚本的锚点都保留了：`prep_list/sum`、`btn_prep_all`、`install_card/inst_state/inst_sub/inst_steps/btn_install`、
  `cloud_state`、`btn_backup/btn_import/btn_pull/pull_info/file_import`、`btn_gpx/kml/csv/trk_clear`、
  `set_user/set_devlabel/btn_devlabel/set_device/set_startmap`、`set_stat/set_health/btn_health`、
  `set_ver/btn_now/now_ver/btn_update/btn_force_update/help_box`、`btn_wipe`。
- 回归：`devtools/t_settings.py`（七卡标题、恢复入口唯一、出发前清单、切换记录人可登录、云端状态文案、
  起始页开关、资料入口位置）；`devtools/t_nav.py`（两种宽度的导航高度/名称/不溢出/不挡内容）。

## 取样记录同步：「矿点」组直接列出记录表的内容（2026-11-24）

- 数据源：`records.json`（随 App 上传，`sampling_sw.js` 的 `CONFIG` 网络优先、断网回退缓存）。
  生成：`py -3.12 devtools/build_records.py <ops 的 samples.json>` → 只留页面要用的短字段
  （`id/at/lat/lon/area/cat/sub/mineral/desc/assays/lic/by/st/photos`），按时间倒序。
  **记录表的快照变了就重跑一次再 push**，App 不会自己去 ops 拉（两站不同源，ops 还要登录）。
- 界面：`renderGeoPage()` 里「⛏ 矿点」组末尾拼 `recBlock()`；默认收起，点「展开」按矿区分组列出全部记录
  （时间 · 类别 · 照片数），点整行复用现成的 `viewDetail()` 弹层看详情和照片，底部「在记录表中打开 ↗」，
  落到 `https://ops.ecoboxmine.com/records.html`。
- 字段两套都认：`recNorm()` 先读 `records.json` 的短字段，再退回 ops 快照的 `sample_id/datetime/area_id/...`。
- **地图上也有一层**：「⛏ 矿点」组里的「📍 取样点」画这 40 个蓝点（标记点偏青），默认打开，
  点一下开详情；本机取样点离得近时优先弹本机的气泡，气泡里多一个「📋 记录表详情」入口。
  区域名没配中文的按 id 念（`kalomo_south`→Kalomo South、`chitambo_1230se`→Chitambo 1230SE）。
- **照片归拢**：记录表读的是媒体库 `ecobox-media`（`/m/photos/<样品号>/NN.jpg`），取样 App 传的是自己 worker，
  所以 `mirrorPhoto()` 在同一张照片上传后**再放一份**到媒体库，地址回写 `p.url`（备份/记录表就带上它）；
  断网或失败不影响取样同步，下次 `mirrorBackfill()`（启动 8 秒后跑，每次最多 8 张）接着补。
- **照片发现**：采样 API 有公开的 `GET /sampling/api/photos/<样品号>`（只回 idx/size/url，照片本就公开），
  记录表/App 靠它知道有哪些新照片；App 里 `openRec()` 开记录详情前先问一次，快照里没有的新照片直接补上。
  加它是因为 `/api/samples` 要设备授权，浏览器里的记录表用不了。
- **快照刷新**：`ops/push_sampling.py` 部署前会重跑 `devtools/build_records.py`，但**只在给了源快照时**：
  `--records-from <samples.json>` 或 `$env:SAMPLES_SNAPSHOT`。不给就原样上传仓库里的 `records.json`——
  仓库里的 `samples.json` 只有 App 自己的 12 条，拿它当源会把记录表的 40 条盖掉（2026-11-24 踩过一次）。
- 回归：`devtools/t_records.py`（40 条、挂在矿点组、展开 40 行、缩略图能加载、详情有照片且只读、入口地址、
  矿区分组与命名、地图「取样点」图层能画出来（读画布像素）、点地图上的点开详情、重合点气泡入口、
  开关不受影响、`mirrorPhoto` 的 key/凭证/回写地址）——媒体库那步用 `page.route` 拦下来，不写真线上。
  地图点按要在**同一个 `page.evaluate` 里**算坐标并派发 `pointerdown/up`：地图会被定位/重绘挪动，分开算会点空。

## 本机环境坑（PowerShell）

- `py -3.12 - <<'PY'` 这种 heredoc **不支持**；`py -c "...\"...\"..."` 里的引号会被 PowerShell 吃掉。
  改 HTML 一律写临时 `.py` 文件（用 file_editor 创建），跑完删掉。
- `sampling_helper.html` 工作区是 **CRLF**；用 Python 改写时 `read(newline="")` → 统一成 `\n` 处理 →
  写回前 `replace("\n","\r\n")`，否则文件里会混进 LF 行。
- 不要用 `Set-Content -Encoding utf8` 改代码文件：会给中文加 BOM/改编码，`run_tests.py` 就是这么被弄坏过一次。
