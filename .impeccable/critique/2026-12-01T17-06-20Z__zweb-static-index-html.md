---
target: zweb/static/index.html
total_score: 22
max_score: 40
na_heuristics: 
p0_count: 2
p1_count: 2
target_identity: "file:E:\\AI_Projects\\ebook-stack\\zweb\\static\\index.html"
target_fingerprint: "sha256:76bd19f05fad9249c0b80616e311dceb10af8e0a96179443f3d8762fef1735ad"
target_path: "E:\\AI_Projects\\ebook-stack\\zweb\\static\\index.html"
timestamp: 2026-12-01T17-06-20Z
slug: zweb-static-index-html
closed: true
---
Method: dual-agent (A: 6fdb1db3-3fa2-4ee3-9237-7edb169b0cd9 · B: fb39b566-a2c2-46b4-941e-1db62d679313)

## Design Health Score

| # | Heuristic | Score | Key Issue |
|---|-----------|------:|-----------|
| 1 | Visibility of System Status | 2 | 下载卡片拉取中仅禁用为静态「服务器拉取中…」无进度/取消；无活动任务时顶栏「传输 2」常驻误导；抽屉锚点无滚动联动 |
| 2 | Match System / Real World | 2 | 读者的主画布混入运维术语（每张卡片的「仅入库」、结果栏「由账号 standby-12 返回」、队列首行 `11033158:e5897f` ID、英文 `PERSONAL LIBRARY` 眉标、与冷靛蓝配色矛盾的「宣纸/墨韵」提示） |
| 3 | User Control and Freedom | 2 | 卡片拉取中无就地取消；搜索框无一键清空 `×`；删除缓存/账号/代理无撤销；打开管理抽屉后按 `/` 仍穿透聚焦到底层 `#q` |
| 4 | Consistency and Standards | 2 | 切换暗/浅色出现约 150ms 对比度反转闪烁；`#updEnabled` 即时自动保存而隔壁代理/策略需手动点保存；`⚡` 黄色闪电违背「无黄色」红线；缺少 `:focus-visible` 焦点环 |
| 5 | Error Prevention | 1 | 破坏性操作零确认、零撤销：手机端「已下文件」里 `×` 紧挨「保存」；账号池「移除」一点即删 50 额度健康槽位；「仅入库」点击后不禁用可重复提交 |
| 6 | Recognition Rather Than Recall | 3 | 17/20 真实封面与格式角标辨识度好；但「下载队列」把书名压在 ID 下面，「仅入库」无说明，手机端抽屉隐藏快捷锚点需盲翻 11 张卡 |
| 7 | Flexibility and Efficiency | 3 | `/` 快捷键、URL 参数直达与双阶段「下载→保存」顺手；但缺少语言/年份/大小筛选排序，且弹窗未做焦点捕获与归还 |
| 8 | Aesthetic and Minimalist Design | 3 | 未搜书首屏克制干净、单抽屉收纳思路正确；但书籍元信息未清洗（`0` 年份、连串多 ISBN、UUID、刷屏出版社）且低对比 `--dim`/半透明操作列显得发灰 |
| 9 | Error Recovery | 2 | 检索异常直接把原始 CLI `<pre>` 报错吐到搜书主区且无「重试」按钮；HTTP 401 把长文案塞进 32px 顶栏状态胶囊 |
| 10 | Help and Documentation | 2 | 主界面对「仅入库」去向、「传输队列 vs 已下文件」及配额耗尽后热备自动恢复缺少轻提示说明 |
| **Total** | | **22/40** | **Needs Work（骨架清晰，被对比度、误删风险、运维文案外泄与移动端细节拖分）** |

## Design Specificity Verdict

**LLM 独立评估**：信息架构确实为「个人搜书下载工具」量身定制（居中 Spotlight 首屏 → 双列竖版封面书架 → 运维全部收进单抽屉 → 移动端防拦截直下），但**视觉表面仍偏向通用深灰 + Tailwind Indigo-500 开发后台模板**，且存在明显的身份漂移：代码里留着「宣纸浅色 / 墨韵暗色」提示与暖色 console 残余，界面却是冷蓝灰 + 英文 SaaS 眉标 + 亮黄色 `⚡` 闪电图标。

**机械规则扫描（`impeccable detect --json zweb/static/index.html`）**：共检出 **51 项**（`40 warning`、`11 advisory`），经人工与实机渲染核对后：
- **真阳性（41 项对比度 + 5 项其他 = 46 项）**：
  - `low-contrast`：主按钮暗色 hover（`#fff` / `#818cf8`）低至 **2.98:1**（8 处 warning），常态 `#6366f1` **4.47:1** 擦线（7 处 advisory）；`--dim` `#626c7e` 在暗色/浅色均仅 **3.04:1–3.67:1**（20 处 warning，含占位符、表头、指标副文、`/` 键帽）；`.log-empty` **3.66:1**；暗色选中态 `.chip.active`（**3.79:1**）、`.anchor-chip.active`（**3.85:1**）、`.rail-tab.active .tab-cnt`（**3.28:1**）、`#replenishAddCount`（**3.47:1**）；实机浏览器还额外抓出检测器漏检的浅色模式 `.pill.ok`（**3.34:1**）与 `NEW` 标签（**3.20:1**）。
  - `undersized-ui-text`（2 项）：`10.5px` 英文眉标、`10px` `NEW` 标签（实机还发现封面角标 `.cover-ext` 仅 `9.5px`）。
  - `icon-tile-stack`（1 项）：更新弹窗顶部的 `48×48` 图标块（在居中确认对话框中属轻度语境提醒）。
  - `design-system-radius`（2 项）：`8px`（顶栏按钮）与 `10px`（搜索按钮/弹窗按钮）未对齐 `DESIGN.md` 的 `rounded` 阶梯（`5/7/9/13/15/18/999px`）。
- **误报（5 项）**：检测器把 `body` 顶部径向微光 `--bg-glow` 叠加到了白色背景（`#eff0fe`）而非 `--bg: #0b0d12`，导致 `h1`、`.stage-sub`、`#btnTheme` 被误报低对比度；实机暗色下它们实际为 **17.15:1** 与 **6.68:1**，完全达标。

**视觉叠层（Overlay）**：未执行页面脚本注入，浏览器中无 `[Human]` 叠层；采用隔离的 CLI 机械检测 JSON + 实机浏览器渲染测量（`1280×800` 暗/浅 + `390×844` 移动）作为完整佐证。

## Overall Impression

主骨架已经很克制——打开即搜、封面先行、单抽屉收纳、桌面与手机 0 横向溢出，底子比绝大多数自托管工具都好。但真正影响日常体验的不是「不够炫」，而是 **5 个扎实的细节短板**：破坏性删除零防护、暗/浅色对比度与切主题闪烁、原始书目元信息与手机端 ISBN 裁切、运维术语（`仅入库` / `standby-12` / ID 队列）外泄到读者主屏，以及手机端触控热区偏小与无障碍焦点缺失。把这批问题清干净，就能从「能用的工具」跃升为真正顺手的个人阅读工作台。

## What's Working

1. **搜索独占主舞台 + 单抽屉收敛运维**：未搜书首屏 `1280×800` 严格一屏零滚动条，把账号池、热备、代理与更新全部收进顶部 1 个按钮，不抢搜书注意力。
2. **竖版真实封面 + 语义降级徽章**：实测搜 `python` 17/20 本书通过 `/api/cover` 正常出图，无封面的 3 本平滑退回格式色块，扫书效率远高于纯文字表。
3. **移动端两段式直下机制**：点击下载后按钮转为直接可点的「⬇ 保存文件」，并在 MuMu 安卓 15 上实测 3.35 MB EPUB 直接落盘 `/sdcard/Download/`。

## Priority Issues

### 1. [P0] 破坏性删除零确认、零撤销，且手机端误触风险高
- **What**：`已下文件` 的 `×`（`data-rm-local`）紧挨 `保存` 按钮，账号池 `移除`（`data-rm`）与代理 `移除`（`data-proxy-rm`）均单击即永久删除，无二次确认也无撤销。
- **Why it matters**：手机单手保存电子书时极易误点 `×` 删掉刚下好的文件；管理抽屉里误触会直接删掉剩余 50 额度的优质账号槽位。
- **Fix**：为删除操作统一加上「点击变 `确认删除`（3 秒自动复原）」的内联二次确认；拉大 `保存` 与 `×` 间距并给 `×` 补上 `aria-label="删除缓存"`；点击 `仅入库` 后短时防重提交。
- **Suggested command**：`$impeccable harden`

### 2. [P0] 暗/浅色系统性 WCAG AA 对比度不达标 + 切主题反色闪烁 + 键盘焦点丢失
- **What**：暗色主按钮 hover（`#fff` on `#818cf8`）对比度跌至 **2.98:1**、常态 **4.47:1**；`--dim` 在暗/浅双主题下全线仅 **3.04–3.67:1**；暗色选中胶囊/页签徽标 **3.28–3.85:1**；浅色 `.pill.ok` **3.34:1**；`.row-actions` 默认 `opacity: .52` 仅 **~2.7:1**；切主题时因部分控件过渡 `150ms` 出现一帧黑底黑字/白底白字闪烁；`#replenishAddCount` 与 `#updEnabled` 开关无任何键盘焦点提示，全站按钮缺 `:focus-visible` 焦点环，且无 `prefers-reduced-motion` 适配。
- **Why it matters**：核心书目元信息、表头与选中状态发灰吃力，浅色下「正常」徽标偏淡，键盘/辅助技术用户无法定位焦点，切主题观感割裂。
- **Fix**：调整暗色 `--acc` 为 `#4f46e5` / hover `#4338ca`（或深化至 `≥5.5:1`），暗色激活胶囊文字改用高亮 `#a5b4fc`（`≥7:1`）；提亮暗色 `--dim` 至 `#8b95a8`、加深浅色 `--dim` 至 `#576375` 与浅色 `--ok` 至 `#047857`；`.row-actions` 静态透明度提到 `0.85`；切主题时加单帧 `.theme-switching * { transition: none !important }`；补齐全局 `:focus-visible`、`#updEnabled` 开关焦点环、7 个输入框 `aria-label`、弹窗焦点管理、`h3` 标题顺序与 `prefers-reduced-motion`。
- **Suggested command**：`$impeccable audit`（随后 `$impeccable polish`）

### 3. [P1] 原始书目元信息脏数据 + 手机端 ISBN 裁切与触控热区偏小
- **What**：手机 `390×844` 下长逗号多 ISBN（如 `9781775093329,9781775093336,...`）在卡片右侧被直接截断；列表直接输出 `year=0`、原始 UUID 充当 ISBN、超长未截断出版社名；手机端 29/30 个按钮/胶囊高度仅 `24–33px`（低于 `44px` 触控标准）；抽屉内手机隐藏了快捷锚点，且移动端槽位卡片 3 元素分布错位、指标副文被省略号截断。
- **Why it matters**：直接影响手机端选书与单手操作舒适度，长串脏数据也拉乱双列卡片高度节奏。
- **Fix**：在 `search-dl.js` 清洗元信息（过滤 `year<=0`、仅取首个合法 ISBN-10/13 并过滤 UUID、出版社单行截断、书名与作者重复时去重、`.book-meta span` 加 `overflow-wrap: anywhere`）；把槽位名与标签包在同一容器修复手机卡片对齐；手机端保留顶部横向可滚抽屉标签栏并放宽 `.tele-sub` 换行；将移动端高频按钮与胶囊点击热区提升至 `38–44px`；给缩略态 `#brandHome` 补 `aria-label`。
- **Suggested command**：`$impeccable adapt`

### 4. [P1] 读者主屏混入运维术语、下载队列层级倒置与拉取态焦虑
- **What**：独立版无书库却在 20 张书卡上平权展示无解释的「仅入库」；结果元信息露出「由账号 standby-12 返回」；「下载队列」把 `11033158:e5897f` ID 放首行加粗而书名缩在下方小字；无活动任务时顶栏「传输 2」长期亮着数字；点下载后按钮死锁在静态「服务器拉取中…」无转圈动画也无就地取消；打开抽屉时按 `/` 仍会把焦点偷走到底层搜索框。
- **Why it matters**：普通读者看不懂「仅入库」和账号槽位名，等待下载时不知道有没有卡死，队列里分不清哪条对应哪本书。
- **Fix**：在「下载队列」改为**书名/文件名置顶主行**、ID 弱化；顶栏「传输」徽标仅在有进行中任务时显示计数（空闲隐藏 `0`）；拉取中给按钮加轻量 CSS 转圈并允许就地取消，完成后「⬇ 保存文件」切为翡翠绿（`--ok`）明确报喜；隐藏结果栏里的内部账号名；抽屉/弹窗打开时屏蔽 `/` 快捷键；按你偏好决定「仅入库」保留弱化提示还是默认收起。
- **Suggested command**：`$impeccable clarify`（配合 `$impeccable distill`）

### 5. [P2] 视觉细节漂移、违背「无黄色」规则的 `⚡` 图标与字号/圆角微小偏差
- **What**：主按钮「⚡ 一键采集入池」的原生 Emoji `⚡` 是高饱和亮黄色，违背 `PRODUCT.md`/`DESIGN.md` 的无黄色红线；主题切换提示仍写「宣纸浅色 / 墨韵暗色」且每次切换都弹多余 Toast；中文界面里出现 `10.5px` 英文眉标 `PERSONAL LIBRARY · Z-LIBRARY`；`NEW` 标签 `10px`、封面角标 `9.5px` 低于 `11px` 清晰下限；`8px`/`10px` 圆角未写入 `DESIGN.md` `rounded` 标尺；`workstation.css` 残留已废弃的多页样式。
- **Why it matters**：打断「静谧书房工具」的统一精致感，并触发机械规则告警。
- **Fix**：将 `⚡` 换成单色线性 SVG；删掉切主题多余 Toast 并统一文案为「深色/浅色模式」；将英文眉标改为极简中文或去掉；把 `NEW` / `.cover-ext` 字号提到 `11px`；统一圆角标尺并清理死 CSS 与 `#chkAlsoIngest` 残留。
- **Suggested command**：`$impeccable polish`

## Persona Red Flags

- **高频搜书读者（桌面批量找书）**：搜 `python` 返回多语种混排结果却没有语言/年份筛选；多 ISBN 与超长出版社拉歪双列卡片；打开管理抽屉后误按 `/` 焦点跳到底层搜索框。
- **初次使用/家人用户（非技术局域网读者）**：每张书卡都有看不懂的「仅入库」；结果栏出现「由账号 standby-12 返回」；点「传输」看到的标题是 `11033158:e5897f` 而非书名；切主题出现一帧反色闪烁；搜书异常直接弹出原始命令行 `<pre>` 且没有「重试」按钮。
- **手机通勤用户（`390×844` 单手操作）**：29/30 控件小于 `44px`；长 ISBN 在卡片右边缘被截断；「已下文件」里 `×` 紧挨「保存」一键误删；进管理抽屉后快捷锚点消失，要滑过 11 张长卡片才能改设置。

## Minor Observations

- `workstation.css` 残留未使用的旧 V2 多页/底栏/更新横幅 CSS，`search-dl.js` 仍检查已删的 `#chkAlsoIngest`。
- 抽屉里 `#updEnabled` 开关即切即存，而 `#proxyEnabled` / `#polAutoReplenish` 需要点保存，保存语义不统一；`#updGithubBranch` HTML 默认 `master` 而后端默认 `main`。
- 搜书骨架屏 `.book-skel` 为 4 个扁平 `124px` 灰块，真实卡片高度 `136–170px` 加载时有轻微跳动；且 `传输中心` 悬浮面板打开时缺少柔和底衬分隔。
- 更新弹窗与手动导入弹窗未将初始焦点移入弹窗并锁定 `Tab` 循环。

## Questions to Consider

1. **既然已经去掉门户和 CWA 书库链接，每张书籍卡片上的「仅入库」按钮是否还要保留？** 隐藏或收进次级设置后，搜书卡片会立刻清爽一半。
2. **点开顶栏「设置」抽屉后，38 个按钮和 16 个输入框全部纵向铺开是不是过重？** 如果在抽屉顶部改为真正的 **3 页签切换（`账号池` / `策略与代理` / `更新与诊断`）**，手机和桌面都不用长距离滚动，而且锚点高亮问题自然消失。
3. **当前冷炭 + 靛蓝（`#6366f1`）偏通用开发工具风，要在「绝不用黄色」前提下更有「静谧书房」气质，你想微调到更沉稳的靛青/冷石色阶，还是保持当前靛蓝只修对比度？**
