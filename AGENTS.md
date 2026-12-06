# AGENTS.md · ecobox-sampling

> 给后续 agent 的最小须知：只放「怎么不犯错」和「什么不许动」。实现细节读源码，不在这里复述。

## 0. 干活方式（省时间、少出错）

1. 一次一条命令，别把 build+test+deploy 串成一长串；长命令（python 部署/构建）结束后壳子可能挂住，看到 "still running" 直接 `reset=true` 重开，不要干等。
2. PowerShell 5.1 内联中文/JSON 必乱码 → **写 `.py` 文件再跑**，脚本首部 `sys.stdout.reconfigure(encoding="utf-8")`。
3. 改文件用 file_editor；不要用 `Get-Content`/`Set-Content` 循环改 UTF-8 文件（按 GBK 读，中文不可逆损坏）。
4. 先读真实文件再断言；不确定就问，不猜。
5. 改完的标准动作：`python ops/build.py` → `node ops/test/local.mjs`（必须 `FAIL=0`，内含页面语法 + 英文覆盖率两道闸）→ `node --check ops/dist/worker.js` → `python ops/deploy.py --code-only`（token 无 D1 权限时用它，从 Worker 绑定读 D1 id）→ 核对 `https://ops.ecoboxmine.com/api/build` 时间戳。

## 1. 这个仓库是什么

单文件离线 PWA 采集工具 + 静态站 + `ops/` 运营工作台（Cloudflare Worker `ecobox-ops` = 页面 + API + D1 + R2）。

- 生产：`https://ops.ecoboxmine.com`（备用 `https://ecobox-ops.frankataix.workers.dev`）
- account `dff446b2b98a38ac2b82263e3ff14da9`；D1 `9c9f6539-a564-461c-8ba8-e04a2f7eb198`；R2 `ecobox-finance`（binding `PHOTOS`）
- 源码 `ops/index.html` + `ops/worker.js` → `python ops/build.py` → `ops/dist/worker.js`（页面内联进 worker）
- **页面渲染冒烟** `node ops/test/render.mjs [boss|mgr|fin|staff]`：用 jsdom 打开真页面，把 18 个页签和记账/调拨/取现弹层点一遍，任何渲染异常（比如 TDZ「before initialization」）都会报红。需要先 `npm i jsdom`（不进依赖，没装就 SKIP）。tabs / 弹层抛错会被 `showPaneError` 拦成「这个页面打不开 + 重试」，不再卡在「加载中…」。
- 测试 `node ops/test/local.mjs`：本地内存 D1，不碰生产

## 2. 部署

- 命令文本里必须出现 `CLOUDFLARE_OPS_TOKEN` / `CLOUDFLARE_API_TOKEN` 键名，系统才注入 token；**终端 reset 会清空环境变量**，重跑时键名要重新出现在命令里。
- 部署成功与否只看 `/api/build` 时间戳，别看退出码（`deploy.py` 走 `os._exit`，壳子无输出甚至挂住是正常的）。
- `/d1/database` 报 401 不是 token 失效（`/user/tokens/verify` 仍是 active），是缺 D1 读权限 → 用 `python ops/deploy.py --code-only` 只换代码。
- `*.workers.dev` 会被部分网络/运营商拦 → 手机打不开先换自定义域，别先怀疑 worker。

## 3. ops 结构（够用就行）

- 前端单页：全局 `S`、`render()`、模块表 `MODS` / 分组 `GROUPS`，每个模块一个 `xxxPane()`；**模块 = 独立页**（`enterApp()` / `ROOT()` / `syncChrome()`），别改回页签。
- **顶部页签只有三个**：目录（`home`，默认页）/ 动态（`status`）/ 系统（`g:系统`），在 `buildTabs()` 里写死；财务、日常协同、业务现场、资产这些分组**不进顶部**，靠目录页的卡片进（分组页仍可用 `#g:财务` 深链，`groupHtml()` 保留）。**顶部高亮要跟内容一致**：进了 `g:系统` 就亮「系统」，由 `tabCur()` 判断——本页自己就是顶部页签才亮自己，`g:财务` 这类不在顶部的组页仍算「目录」。
- 后端：`ops/worker.js` 单个 `fetch` 按前缀分派 `/api/{login,me,users,modules,posts,logs,fin,todos,att,customers,exports,licence,...}`；建表靠首次请求自迁移（`CREATE TABLE IF NOT EXISTS` + ALTER）。
- 写请求的即时反馈：`api()` 里凡是 `method !== "GET"` 都会 `busyOn()`——把用户刚点的按钮改成「处理中…」+ 禁用（`LIVEBTN` 由 document 捕获阶段点击记录），底部浮条 `showUpd(…, "wait")` 转圈且不自动消失；请求结束（含失败）`busyOff()` 还原。新增确认按钮不用自己写 loading，只要走 `api()`。
- 双语：界面走 `EN` 字典 + `tr()`（新增中文串补进 `EN`）；内容走 `*_zh / *_en` 双列 + `tx()`。
  `tr()` 命中不了的动态串写进 `EN_RULES`（数字/变量用函数式替换）。原生 `confirm()/alert()` 不在 DOM 里，**必须** `tr()`；
  其余渲染文字由 `applyLang()` + MutationObserver 兜底翻（含 `.textContent` 写入的文本节点）。
  兜底只认「整串中文精确命中字典/规则」，所以**不写 `tr()` 的静态中文也必须进 `EN`**：`node ops/test/i18n.mjs` 现在两道闸
  （`tr()` 字面量 + 未包 `tr()` 但会进 DOM 的中文），缺一条就 `FAIL`。带 `${}` 的拼接串（如「现金 X · 银行 Y」）只能靠 `EN_RULES` 正则兜。
- 角色：`staff` / `manager` / `finance` / `admin`。

### 财务账目设置（独立模块「系统 › 财务账目设置」，`k: "finacct"`）

- 基础设置只在这个页：`finAcctHtml()` + `bindFinAcct()`，路由 `#finacct`；页面渲染期初/对账基准/建删改/初始化，服务端仍只认财务负责人（`isOwner`）。
- **费用记录页（`fin`）不再放基础设置**，只留记账 + 统计；期初表单（`fo_*`）、分类（`fin_cats` / `fin_merge`）也已搬到这个页，改之前先看 `bindFinAcct()`。
- 账户行存在 `fin_accounts(uid,…)`：`__company` 是公司账户；删账户 = 删这一行，`fin_entries` 一条不动（余额回落成流水合计）。
- **银行卡只有这一个登记处（唯一口径）**：`fin_accounts.banks` 每条 `{ id, name, holder, bank, no, ccy, bal }`，`id` 由服务端发（`newBankId()` = `c` + 15 位），老数据由 `finSchema()` 里的 `finBankCardFix()` 补 id，并按「同主体 + 同账号」回填账单 / 原件的 `card_id`。**卡号全局唯一**：写账户时 `finBankClash()` 校验，撞了返回 409（一张卡只属于一个主体）。账单 / 原件 / 报表都只引用这张卡，不再各填一套银行 + 账号。
- 银行余额只认卡：`bal` = 该卡期初；`finBanksClean()` 只收有限数字（两位小数），空/脏值不写，读出来是「未分配」，绝不会被当成 0。账户的 `card` = Σbal（页面显示「各卡合计」只读）。期初口径只有两处：每人的 `cash` + 每张卡的 `bal`；**「报表期初」（`fin_cfg.opening` / `PUT /fin/opening`）已下线**，报表直接用账户期初，别再把它加回来。
- **现金跟卡解耦**：`cash` 是每人一个手工数字（「现金期初（人工）」），不绑卡、不参与卡号唯一性校验。
- 单卡增改删走 `finBankCardSheet(uid, idx)`（行尾「设置」）；改卡必须回传原 `id`，否则账单 / 原件的 `card_id` 会变孤儿。
- `name`（卡名 / 用途，≤30 字）和 `holder`（户名，≤60 字）都是**可选**：同一家银行多个户时靠 `name` 区分（经营户 / 工资户 / USD 结算），显示的优先级是「卡名 · 银行 · …尾号」；账单、原件只存 `card_id`，显示时用 `finCardFind(id)` 回查卡名，改名后老记录跟着变。
- **金额一律财务格式**：`finMoney()` = 千分位 + 两位小数（`1,000,000.00`），列表 / KPI / toast / 账户余额都用它，别再写 `toLocaleString` 或 `toFixed(0)`。金额输入框必须带 `data-money="1"`（`type="text"` + `inputmode="decimal"`）：不聚焦时显示 `1,000,000.00`，点进去自动变纯数字，失焦再格式化；**读值一律 `moneyNum()`**（能吃掉逗号），否则 `+el.value` 会得到 `NaN`。提交给 API 的仍是数字。数字量（吨 / 品位 / 人数）继续走 `num()` / `prodNum()`。CSV 导出例外：保留纯数字 `toFixed(2)`（不带逗号），免得表格分列错位。
- PWA：`/manifest.webmanifest`、`/sw.js`、`/icon-192.png`、`/icon-512.png` 由 worker 直接返回（嵌入 `worker.js`），不占静态资源路由。

### 银行水单（独立模块「银行账单」，财务组）

- 独立页（`bankPane()` / `bankPageHtml()` / `bindBank()`），路由 `#bank`；财务页底部只留一个「打开」入口（`data-go="bank"`）。模块目录在 `worker.js` 的 `MODULES` 里注册（`k: "bank"`）。模块名是**银行数字账单**（`MODULES` 里 `k:"bank"`，`t:"银行数字账单"`），风格刻意跟「银行原始单据」的档案目录区分开：卡是横向 pill（`[data-bkcard]`，默认打开第一张，公司卡在最前），上面是深色头 `bkd-hero`（卡名 + 已核笔数 / 最近期末 / 月数 + 待核角标），月份是台账行 `bkd-mrow`（左月份、中间核对进度条、右期末 + `›`），点进去是账单卡 `bkd-sheet`（左色条 + 期初/进账/出账/期末四格 + 进度条 + 看流水 / 删除），`[data-bkpath="card"]` 回到月份台账；`BANK_CARD` / `BANK_MONTH` 记路径，失效自动回退。旧版本（`old=1`）默认**折叠**成一行 `[data-bkold]`（`BANK_OLD` 控制展开），否则同一期间会同时看到两张几乎一样的单子，跟外层「N 份」对不上。另外 `POST /fin/bank` 的覆盖判定是 `uid + card_id + pf + pt`（只顶同一张卡同一期间），前端 `finBankDigitize()` 发现同一 `doc_id` 已有当前版本时先 `confirm`（取消就打开已有的那条），避免重复数字化堆历史版本。月份行 `[data-bkmonth]`，账单卡里 `[data-bankopen]` 打开逐笔核对、`[data-bkdel]` 删除；面包屑 `bkBread()` 的 `[data-bkpath]` 回上一级 / 根。月份目录就是为了月份多了不把页面淹掉。删除只给 `FIN.bankAll`（管理员 / 财务 / 负责人）渲染，服务端 `DELETE /fin/bank/:id` 同样 403 兜底；然后才是原来的行内信息：行首显示「几月到几月」（`bkRange()`：同月只写 `2026-09`，跨月 `2026-09 → 2026-10`，小字补 `09-01→09-30`）；上传弹窗解析完在期间输入框下面写一行「识别到期间：2026-09（2026-09-01 → 2026-09-30）」（`span()`）；**这一页只读，没有上传入口**（唯一上传入口是「银行原始单据」）：账单只能由原件「数字化」（`finBankDigitize()` → `finBankSheet(doc)`）产生，`finBankSheet` 从 doc 进来自动把 `doc.card_id` pin 成 hidden `#bk_card`，`pickCard()` 在 pin 时直接返回，不再让用户选卡。行上写源文件名（`s.doc_id` 回查 `FIN.docs`，`bankPane` 会用 `/fin/bankdocs` 补这份清单，拿不到就不显示）+ 期间 + 笔数，按钮是「看流水」和「删除」（`FIN.bankAll` 才渲染删除）。卡已删 / 未挂卡的账单落「没挂到卡的账单」；同期间重传的旧版本在同一月份里以 `dim` 显示。
- 解析全在浏览器：`bankParseText()` 认期初/期末/账号/币种/期间，按「上一行余额 − 本行余额」定借贷；首行日期 > 末行日期时自动 reverse 成从旧到新。逐笔只在弹窗里改，点保存才写 D1。
- 定位：**按日期把账单一笔笔列出来，人眼逐笔核对**（不做自动配对，不求跟费用记录对齐）。
- 详情弹窗 `finBankOpen()`：按 `d` 升序（同一天保持录入顺序）列出「日期 / 摘要 / 进或出 / 余额」，逐行「☐ 待核 → ✓ 已核」+「不管这行」，改动先攒在内存，点「保存核对」一次性 `POST /fin/bank/:id/tx`；全部核完自动把水单 `status=checked`。
- 期初 + 进 − 出 = 期末 由页面现算（`bk-chk` 条），和水单期末对不上就标红提示，用来发现解析错行/漏行。
- `fin_bank_stmt` 的列表查询统一走 `FIN_BANK_SEL`（带 `ok_n` 和 `gap`），`/fin` 树和 `/fin/bank` 列表都用它；`gap` = 期初 + 逐笔进 − 逐笔出 − 表头期末，列表行据此打「⚠ 缺行」。加字段时**两边一起改**，别只在 `/fin/bank` 里算——页面用的是 `/fin` 树里的 `FIN.bank`。
- 列表行右侧「0/6」= 已核笔数 / 总笔数（`ok_n` 由 SQL 子查询算，别在前端遍历）；顶部**不放大汇总**（各账户各管各的，合并没意义），也没有「全部 / 我的」切换——可见性由 `bankAll` 在服务端定。
- 后端两张表：`fin_bank_stmt`（一张水单）+ `fin_bank_tx`（逐笔，`state` = `new` / `matched` / `ignored` 正好对应 待核 / 已核 / 不管），原件进 R2 的 `bank/` 前缀；端点 `/fin/bank*`。可见性：`bank`＝自己名下，`bankAll`＝财务负责人 / admin / manager。
- 上传**只认卡**：`POST /fin/bank` 必须带 `card_id`（`finCardAny()` 反查主体，`uid` 跟着卡走），银行 / 账号 / 币种由卡派生；`PATCH` 换卡同样用 `card_id`。前端从卡的目录进来时卡已写死，只有通用入口（`finBankSheet()` 无第三参数）才给下拉选卡（`finCardOpts()`），水单解析出的账号只用来预选卡（`pickCard()`），**不能新建卡**。员工只能选自己的卡，`bankAll` 可选全部；没登记卡时弹窗给「先去财务账目设置登记」的提示。
- 同 uid + 同期间重传 → 旧记录标 `old=1` 留着（列表显示「旧版本」），不做覆盖。
- 改完跑 `node ops/test/local.mjs`：里面用页面里同一段解析代码跑两份样例（FCB 倒序 / IZB 正序）做回归，另有上传/核对/分权/删除的接口用例。另有两例覆盖真水单的坑：IZB 的余额会换行（金额在上一行末尾、余额单独一行）、摘要跨 3 行；少了尾巴时 `warn` 必须报「借方合计对不上」。
- 想离线复现真 PDF 的解析：`pdfjs-dist` 的 legacy build 在 node 里能跑（`import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs"`），把 `bankPdfText()` 那段逻辑抄过去即可；`pdftotext -layout`（Poppler）也能抽文本，但行切分跟 pdf.js 不完全一样，只能当参照。
- `deploy.py` 结尾 `os._exit(0)` 会丢掉重定向里的缓冲输出 → 看不到日志时用 `python -u ops\deploy.py --code-only`。

### 银行原始单据（独立模块「财务 › 银行原始单据」，`k: "bankdoc"`）

- **两层分工不许混**：`fin_bank_doc` = 原件档案（R2 `bankdoc/{YYYY-MM}/{sha256}.{ext}`，只读证据，软删不删字节）；`fin_bank_stmt` = 从原件读出来的数字。指针在账单侧 `fin_bank_stmt.doc_id`，一份原件可以数字化成多张账单（一份 PDF 含多账号）。
- 路由：`GET/POST /fin/bankdocs`（`POST` 必须带 `card_id`，银行 / 账号 / 币种从卡派生，不选卡 400；`PATCH` 可换卡）（列表带 `stmt_n`、`?period=YYYY-MM`、`?csv=1` 导清单）、`GET /fin/bankdocs/:id/file[?dl=1]`、`PATCH/DELETE /fin/bankdocs/:id`。`POST` 服务端算 SHA-256：同主体同 hash 直接返回 `{dup:true}` 不新建；同主体 + 同银行 + 同账号 + 同月份重传 = 新版本（旧的 `old=1`、`replaced_by` 指新的，原件永不覆盖）。
- 权限：模块 `adminOnly`，但 `modsOf()` 额外给 `role==="finance"` 和 `FIN_OWNER`（员工完全看不到）；API 侧 `bankAll` 才能读/传/改，`DELETE` 只有 `isAdmin`。
- 数字化：`finBankDigitize()` 取 R2 原件 → `bankPdfText()` 本机解析 → 复用 `finBankSheet(doc, file)`，期间按月份预填，保存时带 `doc_id` 且**不重传文件**。
- 页面是**三级目录**（`BDOC_CARD` / `BDOC_MONTH` 记路径，失效自动回退；没有全局汇总数字，原件按账户各管各的、不合并）：一级账户 → 卡（`[data-bdcardopen]`，只显示卡 + 月数/份数/未数字化），二级卡 → 月份（`[data-bdmonth]`，每月一块：份数 / 未数字化 / 该月占用），三级月份 → 原件行（`[data-bdocopen]` 打开文件，右侧 下载 / 数字化 / 删除）；面包屑 `bdocBread()` 的 `[data-bdpath]` 回上一级或根。**没有全局「＋ 上传原件」**：上传只在卡（或月份）里，`finBankDocSheet(cardId)` 把卡写死在 hidden `#bd_card`，导出清单的链接放在页面底部说明行里；每张卡右上角「上传原件」直接 `finBankDocSheet(cardId)`，弹窗里只显示这张卡、`#bd_card` 是 hidden input，**用户不再选卡**；顶部「＋ 上传原件」仍可开带下拉的通用弹窗。卡已删/未挂卡的历史单据落在「没挂到卡上的原件」一栏，不会被藏掉。
- 页面是**两级目录**：一级按账户所属人（公司账户在最前，其余按姓名），二级按卡，原件挂在卡下面（`bankDocPageHtml()` 里用 `FIN.accounts[].banks` 生成 `[data-bdcard]` 块）；每张卡右上角「上传原件」直接 `finBankDocSheet(cardId)`，弹窗里只显示这张卡、`#bd_card` 是 hidden input，**用户不再选卡**；顶部「＋ 上传原件」仍可开带下拉的通用弹窗。卡已删/未挂卡的历史单据落在「没挂到卡上的原件」一栏，不会被藏掉。
- 老数据：`finSchema()` 启动时把 `fin_bank_stmt.file_key` 非空的旧水单回填成 doc（同 key 不复制文件，id 用 `d` + stmt id 后 12 位，幂等）。
- 账期起点：`FIN_START = "2026-11-01"`（worker + 页面各一份），报表 `opening.date` 默认值、新建/初始化账户的 `since` 默认值都落这天。

### 费用记录：现金 / 银行两本账（`k: "fin"`）
- 口径：**现金 = 人录，唯一来源是人**；**银行 = 账单为准**，人先预录。`fin_entries.acct`（`cash`|`bank`）+ `card_id`（只有银行账用），老记录按 `ch` 回填，`ch` 留着兼容。
- 页面顶部「💵 现金 / 🏦 银行」分开看；银行按卡分块，卡头给「期初 / 账面 / 账单期末 / 差额」，没挂卡的历史记录落「未指定卡」一栏（能补卡）。
- 记账表单选「银行」才出现卡下拉：这户只有一张卡就自动带上；没登记卡先存「未指定卡」，核销时再补。
- `state`：`recorded`（待核）→ `linked`（已对上）→ `confirmed`（当事人确认）→ `reconciled`（财务核销）；`src`：`manual` | `auto` | `stmt`。目前只写 `recorded`/`manual`，核销是下一步（P2）。
- 统计口径（待定稿，改动前先问）：银行账只算已核销，现金账全算，预录只进「预计余额」。
- 期初：现在 `fin_accounts.cash/card` 是「人填的」，和账单 `open_bal` 对不上（公司差 6,500、frank 差 45,684），下一步要用「每张卡期初 = 最早一期账单 open_bal」重设并留痕。

- `sampling_sw.js` 的 `install` 必须真的把页面抓到：`fetchShell()` 用 `?_sw=` 拉一次，校验内容里有 `id="pg-form"` 和 `id="list_stat"`（防热点登录页/运营商劫持页被当成页面缓存），抓到才写缓存；**抓不到就 `throw`**，让新 SW 装不上、旧的继续顶着——宁可旧版本，也不能变成「没缓存」。
- 页面本体存两份：当前版本缓存 `CACHE`（`sampling-vNN`）+ `sampling-shell`。`activate` 只删 `/^sampling-v\d+$/` 且不是当前的键，**永远不删 `sampling-shell`**；导航先读 `CACHE`、再读 `sampling-shell`，两边都丢才算没缓存。
- 基础数据（`roads_national/`、`geo_packs/`、`geo/`）单独存 `sampling-data`，**不随版本号删除**。`activate` 换版本前先把旧 `sampling-vNN` 里的这些条目搬进 `sampling-data`（`adoptData()`）再删旧缓存 —— 否则每发一版用户都要重下 22 MB 全国路网。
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

### 交付前的口径（审计后定稿，别改回去）
- **原件去重按「主体 + 卡 + hash」**：一份 PDF 里可能有几个账号，同一个文件挂到另一张卡时必须各建一条档案（R2 同一个 key，不重复存字节）。
- **原件上有账单就不能删**（`POST` 会 409）：先删账单再删原件，保证「每张账单的出处都在」。列表里返回 `stmt_n`（当前版本数，显示「已数字化 N」）和 `stmt_all_n`（含历史版本，决定删除按钮锁不锁）。
- **数字化先认原件再落库**：`doc_id` 认不出来（不存在 / 别人的 / 另一张卡的）直接 400/404，**不能先插账单**——老实现会留一条空账单并把当前版本顶成 `old=1`。
- **期间成对校验**：原件 `PATCH` 和账单 `PATCH` 都校验 `pf <= pt`、格式 `YYYY-MM-DD`；原件改期间用「改期间」弹层（`finBankDocEditSheet`），归档月改了会退回上层目录。
- **原件文件读取**：管理员 / 财务看全部；账单的主人（`doc.uid === 本人`）也能看自己那份（财务替他数字化出来的），整份档案清单仍然只有管理员 / 财务拿得到。
- **上传弹窗**：归档月份默认本地时区当月；没手动挑月份时按「期间止」那个月归档（`monthTouched`）；多文件上传失败会把第一条错误原因带出来；只重复没新增时提示「之前已经归档过了」。
- **只剩历史版本的月份仍然有入口**：月份列表把 `old=1` 的行算进去，月行显示「历史版本 N 份」，点进去只能看到历史版本（否则那批行永远点不到、也删不掉）。删掉当月最后一张当前版本时 `bankMonthBack()` 退回月份列表。


## 4. 不变式（不许动）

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
- **token 本机存档（2026-12-04 起）**：`py -3.12 ops\cf_env.py status|save|print|clear`。用 Windows DPAPI 按当前用户加密，落在 `%USERPROFILE%\.ecobox\cloudflare_api_token.bin`（**仓库外**，git 碰不到），ACL 只留当前用户。发布前：`$env:CLOUDFLARE_API_TOKEN = (py -3.12 ops\cf_env.py print)` 再跑 `push_sampling.py`。旧的一次性 token 已失效，别再翻 `secrets.json.bak`——那是应用密钥加密的密文，不是 token 本体。所需权限：R2 Storage:Edit、Workers Scripts:Edit、Account Settings:Read、Zone Workers Routes:Edit、Zone:Read。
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

## 5. 环境约束

- QGIS 4.2.2 用 `"C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat" script.py`；系统 python 无 gdal/shapely，**别 pip 装**。
- 改了缓存内容必须 bump `sampling_sw.js` 的 `CACHE`（`sampling-vNN`），否则老客户端不更新。
- QGIS 不监视磁盘上的 `.qgz`：外部改完要「关 QGIS → 不保存 → 重开」。

## 6. 未完成 / 待办（动手前先问）

- 矿证模块搬迁：`ops/licence.html` + `/_lic/*`（D1 状态 + R2 媒体）未接完。
- 首页「矿证」快捷入口仍指向外部 mine-sync。
- 公司模块：搜索收纳 + 新建时选资料。

## 7. 踩过的坑（别再踩）

- **`deploy.py` 任何不认识的参数都会走完整部署**（`--help` 也不例外：apply_schema + migrate + 上传 + 换 `SETUP_TOKEN`）。
  只更新代码用 `--code-only`，只看状态用 `--status`，别拿它试参数。
- **不要用 PowerShell `Get-Content`/`Set-Content` 改写含中文的源码**：默认按 ANSI 读，写回就是乱码。
  改文件用编辑器或 python（`encoding="utf-8"`、`newline="\n"`）。
- 线上源码可从 `ops/dist/worker.js` 反解：跳过开头 `globalThis.__OPS_PAGE__ = "…"` 和
  `globalThis.__LIC_PAGE__ = "…"` 两个赋值，剩下的就是 `ops/worker.js` 原文（与线上一致）。
- **登录限速**：`login_fail(k, at)`，`k = 账号|cf-connecting-ip`；10 分钟内满 5 次锁 10 分钟
  （429 + `Retry-After`），登录成功按该键清零。要立刻解锁某人，删对应行即可。
- 改完 worker 的顺序：`node ops/test/local.mjs` → `python ops/build.py`（会刷 BUILD 时间戳）→ 部署。
  `local.mjs` 用 node:sqlite + 真 HTTP 跑真 Worker，没有 mock。

- **视频上传链路**（`/api/feed/v/*`）：客户端 4MB 分片（`fdUploadVideo`）→ `PUT /part` 写
  `feed/v/<uid>/<i>` → `GET /status` 问服务端已到位哪几片（刷新/换设备可续传）→ `POST /finish`
  校验总字节 == 声明大小，写清单 `feed/v/<uid>/m`（每片大小 + mime），**不合并**，直接把
  `feed/v/<uid>` 当 key 返回；重发 finish 拿回同一个 key → `POST /abort` 放弃上传。
- **分片直读（不要改回合并）**：合并要把整段视频从 R2 读出来再写回去，20MB 线上要 60–70 秒，90MB 要
  几分钟，用户干等还可能超时。现在 `GET /api/fin/photo/feed/v/<uid>` 认清单，按 `Range` 算出落在第几片的
  哪几个字节，只读用到的一两片（`feedVidServe` / `feedVidRange`），完成耗时约 1.5 秒，还省一份重复存储。
- **R2 的 `put()` 只收「已知长度」的流**：自拼 `ReadableStream` 直接 `put` 线上必 500
  （`Provided readable stream must have a known length`），本地假 R2 不报——2026-11-13「片都传上去了、
  最后一步失败」就是它。以后真要合并，必须包一层 `new FixedLengthStream(total)`。
- **GC**：`feedVidGc` 只清「没有 `m` 清单、且放了 3 天以上」的组，逐组 `head` 确认清单不存在才删；已发布
  视频的分片永远不动。老布局 `feed/tmp`、`feed/done` 的残留顺带清。
- **备份到 GitHub**：`GITHUB_TOKEN` 没有写权限（只能读），`git push` 也推不上去；用 `GITHUB_DATA_TOKEN`
  （classic，repo scope）跑 `python ops/tools/backup_github.py`——按本地 HEAD 的树生成快照提交（parent 接
  远端原 head），只传有差异的文件。远端历史与本地不同源，不要指望 `git push` 能快进。
- **删媒体统一走 `feedMediaPurge`**：删动态 / 编辑去掉附件 / 删账目照片都会先查 `posts` + `fin_entries`
  的引用，只删「谁都不再用」的；`feed/old/` 是包内资源永远不动。不要改回直接 `PHOTOS.delete`，会误删共用图。
- **图片/视频体积上限**：单次直传 ≤ 8MB 走 buffer，更大走 4MB 分片；总上限 90MB（`FEED_VID_MAX`），
  分片数上限 24（`FEED_VID_PARTS`），两边要一起改。
- **视频封面（poster）**：客户端截帧 → `POST /api/feed/v/poster` 存 `feed/<月>/<uuid>.jpg` → 发动态时
  媒体项带 `p`；老动态没 `p` 的，列表里 `grabPoster` 会补截一次再 `POST /api/feed/<id>/poster` 落库
  （`FD_POSTERED` 用 `pid|key` 去重，一条动态里多个视频才会各截各的）。**`v.readyState < 2` 时不要截**：
  `drawImage` 对空视频不报错，会把一张全黑图当封面存下来。替换媒体时 `feedMediaPurge` 负责清旧 `p`。
- **「视频不报错但一直转圈/黑屏」先怀疑容器**：2026-11-14 那条 29MB `feed/2026-11/19194815-*.mp4`
  是「合并时代」留下的分片 mp4，Chrome 增量解析不了（`readyState` 永远 0、`progress` 刷不停），
  但 PyAV 能正常解码；原样重传也一样，用 PyAV 重新封装成 `+faststart` 后一切正常。判断方法：
  `pip install av`，`av.open()` 能解 → 文件没坏，是容器/解析问题，remux 一遍再换 key。
- **`audit_r2.py` 认引用要按前缀**：正片 key 是 `feed/v/<uid>`，实体是 `<uid>/<i>` 和 `<uid>/m`，
  只按整串比对会把正在用的分片全当孤儿删掉（`orphan_of()` 里已经处理）。
- 线上验收视频/封面别只靠 curl：`pip install playwright`（chromium 已在 `%LOCALAPPDATA%\ms-playwright`），
  用 QA 账号 cookie 起个移动端 context，直接看 `.fd-tile` 的 `poster`、`video.readyState`、
  截图，比只看状态码靠谱。
- **Service Worker 什么都不缓存**（`PWA_SW`：install 直接 `skipWaiting`、activate `clients.claim`、fetch 空函数），
  改完部署就生效，不用 bump 版本；页面/媒体不更新只可能是浏览器 HTTP 缓存（媒体的 `cache-control` 在
  `/api/fin/photo/*` 里给）。
- **QA 探针账号** `_qa_upload_probe` 用完必须删（`DELETE FROM users WHERE login='_qa_upload_probe'`），
  并清掉它在 R2 里留下的 `feed/2026-*/*`、`feed/v/*`、`feed/tmp/*`、`feed/done/*`。
- **公司账户只有银行一本书**：`FINCO` 是资金沉淀户，没有现金。前端 `finHtml()` 用 `finch = coView ? "bank" : FINCH`
  取账本，公司账户下不渲染现金 / 银行页签、账户卡也不显示现金格；后端 `POST/PATCH /api/fin/entries` 对
  `uid=__company && acct=cash` 直接 400（`公司账户只有银行口`）。改公司记录不带 `ch` 时按原 `ch` 走，
  不会再把银行账悄悄改成现金账。测试里给公司记现金 = 400 是预期，别改回去。
- **资金保管链**（`finChainRowsHtml()`，`核对与报表` 里，`canAll` 才渲染）：每层都写
  `期初 + 流入 − 流出 = 手上`。期初取 `fin_accounts.cash + card`（对账日余额），流入 / 流出取
  `finAcct()` 的 `src − 期初` / `out`，所以等式永远成立；下面的明细只是把同一批流水按
  「公司拨入 / 同事转入 / 支出 / 转给谁 / 取现存现」拆开，拆不开的进「其它」，**不要把明细
  自己再加一遍**。`move`（取现/存现）在两个口一进一出，净额 0，只作说明，不计进「其它」。
  「费用记录」第三格 KPI 也从「备用金流转」换成了「调拨」（`sum.transfer`）。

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
- 设置页 4 张卡（2026-12 收敛），按「我是谁 → 出门前 → 平时 → 排障」排：**👤 我（使用人 +「打开先看地图」+ 本机标识）/ 🚦 出发前（离线页面 / 离线地图 / 定位权限 + 一键准备 + 高级：旧云端地址与令牌）/ 💾 数据（统计、云端状态、导出备份 / 从备份恢复 / 从云端恢复、GPX/KML/CSV、换机迁移、数据体检、清空本机）/ ℹ️ 关于（版本 + 检查更新 + 安装步骤 + 使用说明）**。
  改版时删掉：单独「记录人」卡片、「刷新统计」按钮（进页面即算）、危险操作卡里重复的版本号、旧「说明」里的重复条目。回归：`t_settings.py`（11 条）。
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
- 结构：`{id,name,v,geo{litho[{s,r,b}],bounds[{t,p,b}],abc[],faults[],veins[],occs[{p,s}]},zones[{no,zone,name,ring,bb}],rights[{no,ring,b}],geoimg[]}`；坐标一律 `[lat,lon]`，环只存外环且不闭合。
- **包里没有 `roads`（v2 起）**：早期包内嵌了 43131 周边 635 段 OSM 道路，与 `roads_national` 同源同覆盖，画两遍只是白白多 96 KB 与一层重影。2026-12-05 起删除，城市/乡道一律由全国路网那层负责；`info.v` 提版本让老设备自动重下。
- 规模：229 岩性环 / 581 界线 / 7 靶区 / 7 矿权 / 9 矿点，约 305 KB。`rings_of()` 取 2D 外环并简化，否则原始几何 >10 MB。
- **缺字段会崩**：早期包没有 `geo.abc`，`selectRegion()` 直接赋值会报 `GEO.abc is not iterable`。现在页面用 `{litho:[],bounds:[],abc:[],faults:[],veins:[],occs:[],...p.geo}` 归一化，包里也应显式写空数组。
- 校验：`validate_pack_against_sheet.py` 把每个顶点投到 `1230SE_Chitambo_georef.tif` 取灰度；界线和岩性环约 91% 落在印刷线条上（中位灰度 38）即对齐正常。`render_pack_preview.py` 输出叠加预览 PNG。
- 前端：`AREAS` 的 `chitambo_1230se`（bbox `30.4,-13.05,31.25,-12.35`，`map_pack:"chitambo"`）；`LITHO_COLOR` 必须含 `G2/G3/G4`；`geo.bounds` 与 `rights` 仅在选中该图幅时绘制。

## roads_national 全国路网（OSM 全境，2026-12-04）

- 生成：`devtools/build_roads.py` 扫 Geofabrik `zambia-latest.osm.pbf`（252 MB，下载到 `%LOCALAPPDATA%\Temp`），RDP 抽稀（干线 6 m / 支线 12 m）后按 1:10 万图幅（0.5°×0.5°，代码形如 `1330NW`）切片。
- 产物：402,752 段 → 322 个 `<图幅>.json` + `_major.json` + `_index.json`。raw 22.4 MB，brotli 6.97 MB；`_major`（trunk/primary/secondary/tertiary）8,547 段 932 KB。纯 JSON，**不预压**——Cloudflare 对 Worker 返回的 JSON 自动上 brotli（线上实测 `content-encoding: br`）。
- 编码：`{n:[路名...], p:[[class, nameIdx, lat0*1e5, lon0*1e5, dLat, dLon, ...], ...]}`，坐标存 1e-5 度整数增量；`index.sheets[code].b = [lonW, latN, lonE, latS]`。
- 前端 `NROAD`（`sampling_helper.html` 里 `nrBoot`/`nrWant`/`nrDraw`）：z<10 只画 `_major` 骨架；z≥10 按视野拉图幅，并发 4。`_index`/`_major` 存 IndexedDB（`nroad_idx`/`nroad_major`），图幅本身**不存**——SW 已经缓存了 `roads_national/`，再存一份等于 7 MB 变 14 MB。
- 性能：坐标用 `Float32Array`（ULP≈0.2 m，远小于 12 m 抽稀容差，内存减半）；投影内联（经度在墨卡托里线性），别在循环里调 `map.toPx`——全国视图 25 ms → 2.8 ms。低缩放按步长抽点（z<9 每 4 点取 1）。
- 已移除 `nrClear()`：它只清内存不清缓存，数字归零后一拖又回来；要腾空间只能删应用数据。
- **地图页右侧只有三个按钮**：`＋ / － / ◎定位`。原来的「▤ 图层」和「⋯ 更多」两个抽屉已删除——图层开关、文字标注、四个「跳到…」全部收进地质页，避免两个入口互相不同步（历史上勾了分类却看不到路就是这么来的）。
- 地质页对应三块：`资料分类`（勾选即上图，含 `grp:lab` 文字标注）、`标注与定位`（文字标注 + 取样点/矿证/验证区/厂区四个跳转）、`离线底图 / 全国道路`（补齐按钮，没有「清空」）。
- **「农村道路（区域资料包）」整层已删（2026-12-05）**：那 635 段本来就出自同一份 OSM，落地全国路网后它在 Chitambo 包 bbox 内的 2145 段里 100% 被覆盖，只是同色重画一遍。核查脚本思路：按 `index.sheets[code].b` 取 bbox 内的图幅路段，检查包内每段是否落在某段全国路上（最近顶点距离中位数 0 m）。现在道路只有一处数据源，加道路样式只改 `nrDraw()`。
- **基础数据随 App 装**：`nrAutoFill()` 在启动 3.5 秒后把 322 片全部拉进 `sampling-data`（只写缓存、不解码，`NR_FILL_PAR=6` 并发）；`navigator.connection.saveData` 为真时跳过，交给用户点「补齐全国路网」。
- 「已存 N 片」一律读 `nrCached()`（扫 `sampling-data` 的 key），**不要用内存里的 `NROAD.sheets.size`** —— 那个只算当前视野解码过的片，刷新就归零，会骗人。同理没有「清空」按钮：之前那个只清内存不清缓存。
- 跳转逻辑集中在 `JUMP`（`initMap` 里赋值），地质页按钮走 `goMapJump(k)`：先切页、再延时 80 ms 调用，因为地图对象是切页时才建的。
- 地图顶部 `#regbar` 的区域芯片是**选择状态的快捷开关**，不是新入口，保留在图上；「＋ 区域」跳地质页。
- **`_index`/`_major` 只能自愈，不能靠一次性标志**：`nrBoot()` 用 `NROAD.busy` 防并发、`NROAD.nextTry` 做 4 s 冷却重试，`nrDraw` 每次都会再调一次；早先用 `NROAD._booted` 一次性闩锁，结果 932 KB 的 `_major` 在弱网下超时一次，整层就永久空白且无提示。
- **缓存里的坏数据必须能丢**：`store.get` 拿到的东西先过 `nrOkIdx`/`nrOkMajor` 校验，不合格直接 `store.del` 再重下。SW 侧 `isGeo` 也校验 `Content-Type`，非 JSON 的响应绝不入缓存（`_index`/`_major` 走网络优先），否则一次坏响应会被缓存永久复用。
- 失败时界面必须说明白：地图左下角画「🛣 …，正在重试…」的提示条，地质页给出状态文案和「重试加载」按钮。别让用户对着一张空白地图猜。
- 离线：断网请求标记进 `NROAD.fail`（不重试、不报错），`online` 事件清空后自动重来。
- **新增静态目录必须同时加进 `ops/push_sampling.py` 的 `DIRS`**，`roads_national` 已加。首次全量上传是 322 次 R2 PUT，慢但幂等。
- 预览页：`preview/roads_viewer.html` + `preview/serve.cmd`（`py -3 -m http.server 8099`），数据路径是 `../roads_national/`。
- 回归：`devtools/t_nroad.py`（本地跑 `py -3.12 devtools/t_nroad.py http://127.0.0.1:8099/`）。
- 数据缺口：西部/SW 大片 OSM 空白，20 个图幅近乎无数据，要按需补（ODbL 署名已画在地图右下角）。


## 多区域选区与图层开关（2026-12-04）

- **`REG.sel` 是数组**，存所有已选区域 id；`applyRegions()` 把每个包合并进全局图层（`GEO.*` / `ZONES` / `PARCELS` / `DESIGN` / `CONTOURS` / `GEOIMG`）。旧版本存的是单个字符串，读取处一律 `Array.isArray(saved) ? saved : (saved ? [saved] : [])` 迁移，别直接赋值。区域包里没有道路（见上节），所以这里不合并 `ROADS`。
- **没勾的区域绝不上图**：`renderRegChips()` 只渲染 `REG.list.filter(p => REG.sel.includes(p.id))`。**不要写"一个都没选就全列出来"的兜底**——2026-12-04 之前就是这个兜底，导致地质页取消勾选的 Chitambo 1230SE 又出现在地图上。唯一入口是虚线 `＋ 区域` 按钮跳 `pg-geo`。
- **`kv.region` 存 `[]` 与"从未选过"含义不同**：`initRegions()` 只在 `saved === null` 时按视野 `autoRegion()` 自动勾一个；用户主动清空后存的是 `[]`，刷新必须保持空，不能又替他勾回来。
- **`initRegions()` 不能只在 `initMap()` 里跑**：上次停在地质页刷新时地图还没建好，选区就恢复不了。现在启动即跑，`map` 为空时返回 `false` 让 `initMap` 再补一次。
- **`labOn()` 是文字标注总开关**（图层菜单 `grp:lab`）。**每一处 `fillText` 都必须过这道门**，图形照画、只省文字。2026-12-04 线上回归抓到 `sampleCache` 的 `s.sample_id` 和 `REC.samples` 的 `r.id` 两处漏了门控——本地无记录所以本地测试全绿，线上有 40 条记录才暴露。改地图绘制后建议 grep `fillText` 逐条确认；只有两处豁免：「✅ 已下载」徽标（UI 提示）与离线瓦片占位编号。

## 野外端首屏与地图点位（2026-11）

- **首屏默认是地图**：启动时若无 `cur_page`，走 `kv.start_map`（默认 1）→ 进 `pg-map`；设置页「打开 App 先看哪一页」可改回先开表单。刷新仍回到上次停留页，不受影响。
- **地图点位**：`showMapPop(s)` 渲染只读卡片（编号 / 类型 / 时间 / 坐标+精度 / 同步状态），「居中」把视野挪到该点；`tapInspect()` 在 pointerup 里按 26px 半径找最近的点，点空白处收起。只有非选点模式（`pickMode`）才触发，不干扰地图选坐标。
- **右上角计数**：`#mapstats` 显示「🪨 取样数 · ▲ 标记数 · 🔴 待传数」，在 `map._draw()` 末尾刷新；进入地图页会先 `refreshSampleCache()` 再重绘，保证刚存的点立刻可见。
- **旧地址提示**：`ops.ecoboxmine.com/sampling/*` 上出现「已搬到 sampling.ecoboxmine.com」条，
  `bottom` 取 `nav` 实际高度 +8（压在底栏之上，不挡按钮），点「知道了」写 `kv.moved_notice` 不再打扰。
- **一键回归**：`py -3.12 devtools/run_tests.py` 串跑 `t_sync_api` / `t_isolation` / `t_ops_live` /
  `t_move_notice` / `t_map_points` / `t_layers` / `t_site_plan` / `t_client_sync` / `t_migrate`，只报结论；
  需要 `$env:CLOUDFLARE_API_TOKEN`（`t_isolation` 用）。`t_site_plan` 抓地图画布的棕色/蓝色/橙色像素数，
  确认等高线与厂区面真的画出来了（关图层后归零）。`t_base_data` 专测基础数据落地：
  `sampling-data` 自动攒片、不进版本缓存、删掉 `sampling-vNN` 后仍在。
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

## 底图：地理图 + 卫星图 + 最新影像（2026-12-05）

- 三套底图都在 `BASEMAPS` 表里（`map` = OSM、`sat` = Esri World Imagery、`fresh` = 自建 Sentinel-2），字段 `url(z,x,y)` / `key(z,x,y)` / `maxZ` / `zMin` / `kb`（单张估算，用于算体积）/ `attrib`。切换靠 `BASEID` + `kv.basemap`，地质页「离线底图」三行（`fresh` 只在瓦片包 manifest 拉到后才出现）、各带「切换 / 下载」。
- **卫星图瓦片 key 带 `s/` 前缀，地理图不带**。老用户已下的地理图 `z/x/y` 原样可用，两套互不覆盖；`T.stat(id)` 按前缀分开数，`T.count()`/`T.byZoom()` 只反映当前底图。新加底图记得给新前缀，别复用空串。
- **Esri 是 `tile/{z}/{y}/{x}`，顺序和 OSM 相反**（OSM 是 `{z}/{x}/{y}.png`）。写反了不报错，只是地图错位到别处。
- **卫星图 native 只到 z17**：赞比亚 z18/19 返回 2.5 KB 的空白片。`drawTile` 里超过 `maxZ` 就改用 z17 瓦片裁小块放大（`sr` 源矩形），`bboxJobs` 按 `maxZ` 截顶，不然会把一堆空片下进缓存、还白占配额。
- 署名必须跟着底图走：`attrib` 画在右下角，卫星图白字加黑描边（卫星底色太杂），全国路网开着时 OSM 那行叠在上面。**别删署名**，Esri/OSM 条款都要求。估算体积用 `B.kb`（OSM 15 KB、卫星 34 KB/张）。
- 切底图**不迁移、不删除**另一套缓存；`dl_log` 每条记 `base`，「重下」「核对仍在」都按记录里的 base 算，别用当前底图。

## 最新影像（Sentinel-2 10 m，2026-11-24）

- 第三套底图 `fresh`：自建瓦片包，只覆盖两个矿权及周边。`devtools/build_s2_tiles.py` 从本地 `.tif`（Copernicus Sentinel-2 L2A，2026-11-24）切 z11–z14 的 JPEG（3595 张，约 42 MB），输出 `s2tiles/{z}/{x}/{y}.jpg` + `manifest.json`。`s2tiles/` 不进 git，线上走 R2。
- `manifest.json` 的 `cols` 必须是**实有瓦片**的 x → [yMin, yMax]，不是理论包围盒：矿权边界斜切过瓦片，按包围盒生成会在角上留下 404 空洞（早期版本就是这样，表现为边缘一片黑）。边界瓦片用影像均色补齐，所以 `packJobs` 的片数要和 manifest 对得上（实测 3595 = 3595）。
- `fresh` 的 `maxZ` 是 14（原生分辨率），`zMin` 是 11。缩放上限用 `maxZoom()`：局部影像包允许放到 `maxZ + 2`，再往里就是把 10 m 像素拉大，没有信息量。切到这一套时若当前缩放比 `zMin` 还远，自动跳到覆盖区中心，否则用户对着一片空白。
- `tileInBB` 在请求前先判断瓦片是否落在覆盖范围内，范围外直接留空，不打 404。
- 署名：`Contains modified Copernicus Sentinel data 2026-11-24`。哥白尼数据条款要求署名，换日期时一并换。
- 回归：`devtools/t_s2.py`（已进 `devtools/run_tests.py`）。除三套底图能出现/切换，还校验瓦片 URL 形状 `/s2tiles/z/x/y.jpg`、z18 下只取 z14 瓦片、缩放上限 z16、范围外不发请求、瓦片包不存在时这一项自动隐藏（GitHub Pages 部署）。

## 上传：增量 + 并发 + 可续传（2026-12-05）

- `ops/push_sampling.py` 按内容 SHA-1 比对，`.cache/uploaded.json` 记已传文件；本地没有记录时先拉 R2 对象列表，按**同名同大小**认领，中断后不必重传 3600 张瓦片。
- 8 线程并发 PUT。串行传 42 MB 瓦片包要 40 分钟以上（大文件 + R2 单连接慢），并发后约 10 分钟；中断了直接重跑即可。
- 页面与 Worker 相关的小文件（`FILES` 列表）每次都传：版本号是时间戳，同尺寸也可能内容变了。

## 地质图页与离线下载记账（2026-11）

- **新页 `pg-geo`（底部 ⛏ 地质图）**：三块内容 —— 区域资料包（✅ 已存本机 / ⬇ 未下载）、资料分类、
  离线底图（地理图 / 卫星图两行，各自「切换 / 下载 + 张数」）。资料怎么分组见下面「资料分类」一节（地质图 / 矿点固定在前，其余自建）。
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

## 设置页结构（2026-12 收敛成四张卡）

👤 我 / 🚦 出发前 / 💾 数据 / ℹ️ 关于。脚本锚点一个没删，只是重新分组。

- **「我」**：`#set_user` 显示当前记录人 + `#btn_login`「更换」（点开 `#loginmodal`，里面是人员名单按钮，
  点名字 + `#login_ok` 即换人，**没有密码框**）；`#set_startmap` 控制「打开 App 先看地图」；`#set_device` 是本机标识。
- **「出发前」**：`#prep_list` 三项（📱 离线页面 / 🗺 离线地图 / 📍 定位权限）+ `#prep_sum` + `#btn_prep_all`
  一键准备；旧云端 `#s_worker` / `#s_token` / `#btn_synctest` 收在 `#adv_box` 折叠里。
- **「数据」**：`#set_stat` 统计、`#cloud_state` 状态句、`#btn_backup` / `#btn_import` / `#file_import` /
  `#btn_pull` / `#pull_info` 备份与恢复、`#btn_gpx/kml/csv` 导出、`#btn_health` 体检、`#btn_wipe` 清空。
  旧的 `#btn_migrate` 已并进 `#btn_import`（`btn_migrate2` 只在数据页空态用）。
- **「关于」**：`#set_ver` / `#set_build` / `#btn_now` / `#btn_update` / `#btn_force_update` / `#install_card` / `#help_box`。
- 资料入口不在这里：`licences.html` 在地质页底部，`sampling_history.html` 在数据页底部。
- 回归：`devtools/t_settings.py`（四卡标题、恢复入口唯一、出发前清单、登录框有名单没密码、云端状态、起始页开关、资料入口位置）。

## 回归测试怎么跑（2026-12）

- 公用开场 `devtools/_boot.py`：`as_user(pg)` 先把 `store` 里的 `user/user_login/recorder` 写成名单里的名字再刷新；
  **不写就会撞「你是谁」弹层**（`#loginmodal`）把点击全吃掉。纯 UI 测试用 `suppress_login=True` 彻底压住弹层。
- 纯前端测试跑本地：`py -3.12 -m http.server 8787` 后 `$env:SAMPLING_URL="http://127.0.0.1:8787/"`；
  跑之前先 `py -3.12 devtools/bump_version.py` 让版本一致，否则 `t_update_bar` / `t_version_sync` 会拦。
- 走 Worker 的 `t_cloud_pull` / `t_client_sync` / `t_sync_api` 必须打线上（`https://sampling.ecoboxmine.com/`），
  它们会真的写 D1 再自己删掉。
- 需要 Cloudflare 权限的（`t_isolation` / `t_update_bar`）：`$env:CLOUDFLARE_API_TOKEN = (py -3.12 ops/cf_env.py print)`。
- `t_render.py` 只是抓图工具（没有 PASS/FAIL），默认抓 `https://ops.ecoboxmine.com/sampling/`。

## 取样记录同步：「矿点」组直接列出记录表的内容（2026-11-24）

- 数据源：`records.json`（随 App 上传，`sampling_sw.js` 的 `CONFIG` 网络优先、断网回退缓存）。
  生成：`py -3.12 devtools/build_records.py <ops 的 samples.json>` → 只留页面要用的短字段
  （`id/at/lat/lon/area/cat/sub/mineral/desc/assays/lic/by/st/photos`），按时间倒序。
  **记录表的快照变了就重跑一次再 push**，App 不会自己去 ops 拉（两站不同源，ops 还要登录）。
- 界面：`renderGeoPage()` 里「📋 取样记录」卡片拼 `recBlock()`；**默认展开**（`REC_OPEN` 默认 true，
  用户点「收起」后写 `rec_open`，下次照样收起），按图幅分组列出全部记录（时间 · 类别 · 照片数），
  点整行看详情，底部「在记录表中打开 ↗」，落到 `https://ops.ecoboxmine.com/records.html`。
- **列表 = 本机记录 + 记录表快照**（2026-12-05）：野外录完就进本机 IndexedDB，上传前也必须在列表里，
  所以 `mergeRecs()` 先把 `S.all()` 的每条都摊成记录表结构（`localRec()`），再拿 `records.json` 补本机没有的编号。
  同一编号只留本机那条——它带同步状态（待传/已同步/失败）和最新照片，记录表那条只是上次部署时的副本，
  行尾标「记录表」以便区分。本机老记录的 `area_id` 可能是包名（`serenje`），`localRec()` 按坐标用 `areaAt()`
  归到图幅（`serenje_1330nw`），否则会和记录表分成两组。地图「📍 取样点」的计数同样用合并后的条数。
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
- **快照刷新**：`ops/push_sampling.py` 部署前会跑 `devtools/build_records.py`（源：`--records-from <file>` >
  `$env:SAMPLES_SNAPSHOT` > 仓库里的 `samples.json`），生成到临时文件后**条数不减少才覆盖**——
  `samples.json` 里现在就是那 40 条定点记录（61 张照片），但哪天被换成 App 自己的 12 条，也只是跳过刷新、不会把记录表清空。
- 回归：`devtools/t_records.py`（40 条、挂在矿点组、默认展开 40 行、点「收起」能合起来、本机未上传记录也一起列出并标「待传」、
  缩略图能加载、详情有照片且只读、入口地址、
  开详情时补最新照片、线上照片清单接口、矿区分组与命名、地图「取样点」图层能画出来（读画布像素）、
  点地图上的点开详情、重合点气泡入口、开关不受影响、`mirrorPhoto` 的 key/凭证/回写地址）——
  媒体库/照片清单那两步用 `page.route` 拦下来，不写真线上。
  地图点按要在**同一个 `page.evaluate` 里**算坐标并派发 `pointerdown/up`：地图会被定位/重绘挪动，分开算会点空。

## 本机环境坑（PowerShell）

- `py -3.12 - <<'PY'` 这种 heredoc **不支持**；`py -c "...\"...\"..."` 里的引号会被 PowerShell 吃掉。
  改 HTML 一律写临时 `.py` 文件（用 file_editor 创建），跑完删掉。
- `sampling_helper.html` 工作区是 **CRLF**；用 Python 改写时 `read(newline="")` → 统一成 `\n` 处理 →
  写回前 `replace("\n","\r\n")`，否则文件里会混进 LF 行。
- 不要用 `Set-Content -Encoding utf8` 改代码文件：会给中文加 BOM/改编码，`run_tests.py` 就是这么被弄坏过一次。

## 工作台 ecobox-ops（origin/main 备份里的备注，与取样 App 无关）

<!-- 2026-11-24 合并 origin/main 时整段冲突：正文保留取样 App 的写法，工作台这几段原样附在这里 -->

### 公司动态：图片 + 视频（`k: "status"`）
- 图片走 `finUpload` → `/api/fin/photo`（先 canvas 压到 1280 再转 JPEG）；**视频不能走这条**（会被画成静态 JPEG），走 `POST /api/feed/v`：请求体就是原文件，`content-type` 必须是 `video/mp4|quicktime|x-m4v|webm|3gpp`，上限 60MB，直接 `R2.put` 流进 `feed/YYYY-MM/<uuid>.<ext>`。
- 播放地址统一 `/api/fin/photo/<key>`；这个 GET **必须支持 Range**（206 + `content-range`），否则 iOS Safari 点开黑屏、安卓拖不动进度。改它之前先想清楚。
- 发/改动态的 `photos` 字段是 `[{t:"i"|"v", u:key}]`，最多 9 个；老动态里 `t:"v"` 的是旧 media worker 的外链。
- 删动态会顺手删掉它自己的 `feed/` 对象（`feed/old/` 是包内资源，不动）。
### 期间（几月到几月）
- 原件 `fin_bank_doc` 也有 `pf` / `pt`（不只是 `period` 归档月）：上传弹窗收「归档月份 + 期间起/止」，没填就按归档月补整月；`pf > pt` 直接 400。
- 数字化时把账单读出来的真实区间**回写**到原件（整月默认值 `pf=period||'-01'` 会被覆盖），所以原件行显示的区间就是账单的区间；归档月份不跟着改，用户选的目录不动。
- 两页都按「月份 + 起止」显示：原件行 `2026-11 · 11-01 → 11-13`，卡 / 月目录带区间汇总；数字账单卡头 `2026-09` + `09-01 → 09-30`，月份台账行也带区间汇总。`bkSpanCn()` / `bkSpanOf()` 是统一格式（`MM-DD → MM-DD`，别用中文，否则 i18n 检查会报未包 `tr()` 的中文）。
- `GET /fin/bankdocs?csv=1` 的清单里带「期间起 / 期间止」两列。

- **`login` 是关联键**（`fin_entries.uid`、`todos.owner`、`todo_notes.uid`…）。改名走 `renameLogin()`，**不要直接改 D1 的 login**。
- 人员**软删**：`deleted=1`、清会话、login 改 `<原>#del<id>`；不能删自己、不能删最后一个管理员。
- **待办完成权**：只有创建人能确认完成；执行人只能「提交完成」→ 创建人审核通过才 `done`；自排任务（creator=owner）提交即完成；公司事项管理层提交即完成；非创建人 `PATCH status=done` 一律 403。
- 待办删除只给 `creator` / `admin`；汇报只认 `owner`（admin/manager 也不能代报）。
- 打卡迟到/早退只认本人本地的 `in_hm / out_hm`（服务端 UTC 不算钟点）。
- 附件/照片只收白名单 MIME、≤25MB；HTML/SVG 一律 `attachment` 回，不在本域执行。
- **记账只记自己**：`POST /fin/entries` 的 `uid` 一律取本人（传别人直接 403），权限再大也一样；
  唯一例外是公司账户 `__company`（只有 `finance` / `admin` / 负责人能往里记）。调拨 / 备用金的
  出方也只能是自己或公司账户。**删只能删自己的**（公司账户看 `canCo`，财务负责人例外）；
  改别人的记录时**金额、收支渠道、转入方锁死**（403），只能改分类 / 备注 / 发票 / 日期。
- **备用金（`float`）入口已下线**：前端不再渲染「🤝 给员工」按钮、账户卡上的「给员工」、
  记账表单里的「发备用金」（`finSheet` 的 `kind=float` 只剩历史记录编辑时可见）。业务上
  「只换保管人、下家自己向公司报账」一律用**调拨**（`transfer`）；备用金只适用于「一个人发、
  同一个人收账」的预付待报账，用不到就别再引导用户去点。
- **公司账户 `__company`**：只有 `finance` / `admin` / 负责人能直接把费用记在公司账上（`canCo`），
  管理层和员工记账会被 403。公司账户只有银行口（选中后渠道锁死为「银行」）。对账基准
  （对账日 + 银行余额）仍只有负责人能改。
- **账目可见范围**（`finVisible`，worker.js）：管理员 / 财务 / 财务负责人看全局；负责人看
  「负责人 + 员工」的账（人员列表、账户余额同样只到这一层）；员工只看自己的。跨层的记录
  （如管理员 → 员工 的转账）只要涉及这一层的人就可见，改 / 删 / 补票仍需落在可见范围内。
