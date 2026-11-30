# 我的书房 · 一体化电子书栈

一套 Docker Compose 跑起来，把「搜书 → 下载 → 自动入库 → 多端阅读 → 进度同步 → 转有声书」全串起来。

```
 ┌────────────┐   下载落盘     ┌──────────────┐   自动导入   ┌───────────────┐
 │ Shelfmark  │ ────────────► │ data/ingest  │ ───────────► │  data/library │
 │ 多源搜书    │               │   （投递箱）  │              │  Calibre 书库 │
 └────────────┘               └──────────────┘              └───────┬───────┘
        ▲                            ▲                             │
        │                            │ 下载                        ├──► CWA 网页书库 / OPDS / kosync
 ┌──────┴──────┐              ┌──────┴──────┐                      ├──► Kavita（漫画/小说/进度同步）
 │ Anna's 等源 │               │   zweb      │                      ├──► Audiobookshelf（有声书）
 └─────────────┘               │ 网页点一下就下│                      └──► Calibre GUI（维护/转码/洗 DRM）
                               └──────┬──────┘
                                      │ 调用
                               ┌──────┴──────┐
                               │  zlib CLI   │──► Z-Library（EAPI，自动探活域名）
                               └─────────────┘
```

---

## 一、目录结构

```
ebook-stack/
├─ docker-compose.yml          编排（含可选 profile）
├─ .env                        端口/时区/账号
├─ .env.example                模板
├─ landing/index.html          总入口首页（自动按当前主机名与 /ports.json 生成链接）
├─ landing-conf/               总入口 Nginx 模板（把 .env 端口暴露为 /ports.json）
├─ zweb/                       Z-Library 网页网关（FastAPI + 单页前端）
│  ├─ app.py                   搜索/下载/探活/登录/账号池/采集 API
│  ├─ harvest.py               入口与账号采集器（可独立跑）
│  ├─ harvest_loop.py          容器内定时采集循环
│  ├─ static/index.html        前端（含采集面板）
│  └─ Dockerfile               内含 zlib 二进制
├─ zlib/Dockerfile             纯 CLI 镜像（批量/脚本用）
├─ tests/test_zweb.py          网关回归测试（39 项）
├─ scripts/
│  ├─ _ports.ps1               从 .env 读取端口配置
│  ├─ preflight.ps1            部署前体检（Docker/WSL/端口/磁盘）
│  ├─ deploy.ps1               一键部署（自动拉起 Docker Desktop）
│  ├─ status.ps1               服务与端口体检
│  ├─ zlib.ps1                 Z-Library 命令行封装（走容器）
│  ├─ install-zlib-host.ps1    在 Windows 本机装 zlib CLI（不用 Docker）
│  └─ backup.ps1               配置+库元数据备份
└─ data/                       所有持久化数据都在这里
   ├─ library/                 Calibre 书库本体（CWA 和 Kavita 共用）
   ├─ ingest/                  投递箱：丢文件=自动入库；Shelfmark 下载也落这
   ├─ media/comics/            漫画
   ├─ media/audiobooks/        有声书
   ├─ cwa-config/ calibre-config/ kavita-config/ abs-config/ ...
```

---

## 二、端口一览（都在 .env 里改）

| 服务 | 默认端口 | 地址 | 作用 |
|---|---|---|---|
| 总入口 | 8888 | http://IP:8888 | 首页，所有服务入口（从 `/ports.json` 读取 `.env` 端口） |
| CWA 书库 | 8083 | http://IP:8083 | 主书库、阅读、推送 Kindle、OPDS、kosync |
| **Z-Library 网关** | **8090** | **http://IP:8090** | **直连 Z-Library：搜索 + 一键下载 + 自动入库** |
| Shelfmark | 8084 | http://IP:8084 | 多源（Anna's 等）搜书下载，自动入库 |
| Kavita | 5000 | http://IP:5000 | 漫画/轻小说阅读 |
| Audiobookshelf | 13378 | http://IP:13378 | 有声书 + epub |
| Calibre GUI | 8080 / 8181 / 8081 | profile: maintenance | 图形化维护（KasmVNC）／内容服务器（按需启停） |
| LANraragi | 3000 | profile: manga | 漫画库 |
| Grimmory | 6060 | profile: library | 综合库（带 MariaDB） |
| ebook2audiobook | 7860 | profile: tts | 转有声书 |

---

## 三、部署

```powershell
cd E:\AI_Projects\ebook-stack

# 先体检：Docker 引擎 / WSL / 端口 / 磁盘
.\scripts\preflight.ps1

# 只跑核心服务
.\scripts\deploy.ps1

# 连可选的漫画库/综合库/转有声书一起
.\scripts\deploy.ps1 -All -BuildZlib
```

脚本干的事：拉 Docker Desktop → 建目录 → 校验 compose → 拉镜像 → 启动 → 打印入口。

国内网络拉不动 GitHub / PyPI 时，在 `.env` 里填上加速：

```ini
GITHUB_MIRROR=https://ghproxy.net/
PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
```

`zweb` 和 `zlib` 的镜像构建会读这两个变量。

手动跑也行：

```bash
docker compose up -d                                  # 核心
docker compose --profile tools build zlib             # 构建 zlib CLI
docker compose --profile tts up -d ebook2audiobook    # 加可选服务
docker compose ps
```

体检：

```powershell
.\scripts\status.ps1
```

---

## 四、首次配置（按顺序做，十分钟）

### 1. CWA 书库（http://IP:8083）

- 默认账号 `admin` / `admin123` → 登录后**立刻改密码**
- `Admin → Basic Configuration` 里把 `Library` 指到 `/calibre-library`（已经挂好了）
- `CWA Settings` 页打开自动导入；投递箱是 `/cwa-book-ingest`
- 之后任何书丢进 `data/ingest/`，几分钟内自动转格式、抓元数据、进库、删源文件

### 2. Shelfmark 搜书（http://IP:8084)

- 首进按向导走，左右两件事：**Source 选源**、**Download 目录**
- 下载目录必须是 `/books`（= `data/ingest`），这样下载完自动被 CWA 吞掉，全程不用手动搬
- 源里优先开 **Anna's Archive**（镜像填 `annas-archive.gl`，`annas-archive.is` 目前不通）、**OceanofPDF**
- `Settings → Library Check` 填 CWA 的数据库/账号，搜到的书会标「已有」，防止重复下

### 3. Kavita（http://IP:5000）

- 首次登录建管理员 → `Add Library`：
  - 类型 `Comic` → 路径 `/comics`
  - 类型 `Book` → 路径 `/library`
- 手机端装 Kavita App 或 Tachiyomi 系，服务地址填 `http://IP:5000`

### 4. Audiobookshelf（http://IP:13378）

- 建管理员 → `Add Library → Books` 指向 `/audiobooks`
- 想让它当 epub 阅读器，再加一个 `Books` 库指向 `/ebooks`

### 5. Calibre GUI（http://IP:8080）——只做维护

- Calibre 已放入 `maintenance` profile，默认不随核心服务自启，防止和 CWA 抢同一个 `metadata.db` 锁库：
  ```bash
  docker compose stop cwa
  docker compose --profile maintenance up -d calibre
  ```
- 用途：装 `DeDRM_tools` 插件洗掉自己买的书、批量转 epub、修元数据、跑「Polish books」
- 弄完切回 CWA：
  ```bash
  docker compose --profile maintenance stop calibre
  docker compose start cwa
  ```

### 6. KOReader 接进来（真·打通）

在 KOReader 里：

- `进度同步` → 服务器地址 `http://IP:8083/kosync`，账号密码用 CWA 的
- `OPDS 目录` → `http://IP:8083/opds`，直接在设备上下载书

这样手机/电纸书/网页三端进度是一份。

---

## 五、Z-Library 集成（这套栈的重点）

三条路，从「最省事」到「最可控」：

| 方式 | 入口 | 适合 |
|---|---|---|
| **zweb 网页网关** | http://IP:8090 | 日常：输书名 → 点下载 → 自动入库 |
| **zlib CLI 容器** | `scripts\zlib.ps1 ...` | 精确 ISBN、批量、脚本化 |
| **Shelfmark** | http://IP:8084 | 换源兜底（Anna's / OceanofPDF / IRC / Soulseek / torrent） |

### 5.1 首次配置（只做一次）

**第 1 步：探活域名**。Z-Library 域名天天换，先让 CLI 自己测哪条通：

```powershell
.\scripts\zlib.ps1 doctor
```

或者打开网关 http://IP:8090 → 点「域名探活」，页面里直接出候选域名列表。

**第 2 步：登录**（两种，选一种）

- **A. 域名 + 账号**（能连通 EAPI 时）：网关页 →「登录设置」→ 填域名 → 点「用这个域名登录」，按提示输入；或终端里交互登录：
  ```powershell
  .\scripts\zlib.ps1 login --domain https://z-lib.gd
  ```
- **B. 导入 Cookie**（域名全被墙、但浏览器能打开时）：浏览器装 `Get cookies.txt` 类扩展 → 登录 z-lib 后导出 Netscape 格式 → 粘进网关的「导入 Cookie 登录」框。

登录态存在 `data/zlib-home/.config/zlib/session.json`，**zweb 和 CLI 共用同一份**，登一次两边都能用。

> 顺手在网页版 `My Account → Personal domain` 拿自己的私有域名，写进 `.env` 的 `ZLIB_DOMAIN`，以后连探活都省了。

#### 多账号池（可选）

如果有多组 Z-Library 账号（各自绑定私有域名），可以在网关页面的「账号池」区域管理：

1. 输入账号标识（如 `dad-main`）和专属域名，点「加入池」（每个账号使用独立 HOME 隔离 session）
2. 点「登录设置」，在下拉框里选择目标池账号，用域名或导入 Cookie 完成该账号登录
3. 搜索和下载时自动轮询可用账号，遇到认证失效、配额用尽或连接/超时错误时自动故障转移到下一个账号；若池内账号全部不可用且主账号已有 `session.json`，会自动回退到主账号 session

### 5.2 日常用法

网关 http://IP:8090：

1. 状态栏显示「已登录 · 你的邮箱」就绪
2. 输书名/作者/ISBN，选格式，回车
3. 结果里点「下载」→ 进队列 → 落盘到 `/downloads` = `data/ingest`
4. CWA 自动转格式、抓元数据、进库、删源文件 —— 你在书库里直接就能看

命令行等价：

```powershell
.\scripts\zlib.ps1 search "三体" --json --count 5          # 拿 id:hash
.\scripts\zlib.ps1 download "115066162:e9f13b"              # 下到投递箱
.\scripts\zlib.ps1 profile --json                           # 看今日配额
.\scripts\zlib.ps1 history                                  # 下载历史
.\scripts\zlib.ps1 tui                                      # 全屏交互界面
```

### 5.3 网关 API（想自己接脚本/别的客户端）

```bash
curl -u user:pass http://IP:8090/api/status
curl -u user:pass -X POST http://IP:8090/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"三体","ext":["epub"],"count":10}'
curl -u user:pass -X POST http://IP:8090/api/download \
  -H 'Content-Type: application/json' \
  -d '{"id":"115066162:e9f13b"}'
```

| 接口 | 方法 | 作用 |
|---|---|---|
| `/healthz` | GET | 轻量健康检查（无需认证） |
| `/api/status` | GET | 版本、登录/账号池状态、配额、下载目录 |
| `/api/pool` | GET | 探测并列出账号池各账号状态与配额 |
| `/api/pool/account` | POST | `{id, domain, label, enabled}` 新增或更新池账号 |
| `/api/pool/remove` | POST | `{id}` 从池中移除账号 |
| `/api/doctor` | GET | 域名探活 + 候选域名列表 |
| `/api/login` | POST | `{domain, cookies, account}` 登录（支持指定池账号） |
| `/api/search` | POST | `{query, page, count, ext[], account}` |
| `/api/download` | POST | `{id:"编号:hash", account}`，异步进队列 |
| `/api/jobs` | GET | 队列状态 |
| `/api/files` | GET | 已落盘文件 |

网关带 HTTP Basic 认证：`.env` 里 `ZWEB_USER`/`ZWEB_PASS` 两个都填上就生效（留空 = 不认证，只适合纯内网）。

### 5.4 后端怎么工作的

`zweb` 容器里同时装了 `zlib` 二进制和 FastAPI：

- 每个请求 → `asyncio.create_subprocess_exec` 调 `zlib`，读它的 `--json` 结构化输出
- `zlib` 走的是 **EAPI**（`/eapi/book/search`、`/eapi/book/{id}/{hash}/file`），绕开网页版的 DiamWall 挑战
- 下载走后台任务队列，前端每 4 秒轮询进度
- 登录态、下载目录通过卷共享，和 CLI 完全一致

### 5.5 不想用 Docker 也能跑 CLI

```powershell
.\scripts\install-zlib-host.ps1 -AddToPath
zlib doctor
zlib login --domain https://z-lib.gd
zlib search "三体" --json --count 5
zlib download "id:hash" --dir "E:\AI_Projects\ebook-stack\data\ingest"
```

国内网络拉不到 GitHub 时加 `-Mirror https://ghproxy.net/`。

### 5.6 入口采集器（自动找可用域名和账号）

**为什么需要**：Z-Library 的入口域名、跳板站都在轮换。上个月能用的域名，这个月就挂在 DiamWall 后面了。手工找不现实。

**它怎么工作**（2026-11-29 实测确认）：

```
s.gamelives.xyz/?token=...&r=<随便什么>
   ↑ 这个跳板站是个「随机发号器」
   · r / token 完全不校验：填错、负数、字母、不填 → 一律 200
   · 每次请求返回一套不同的 {remix_userid, remix_userkey}
   · 15 次请求 → 15 个不同账号，命中率 100%
   ↓ 响应页 JS 里写死 defaultTarget
https://<入口域名>/?remix_userid=X&remix_userkey=Y
   ↓ 打该域名的官方接口
/eapi/info/domains → 服务器自己报的可用域名清单
   ↓ 逐个体检
data/domains.json + data/accounts.json
```

**三种跑法**：

```powershell
# A. 网页点按钮
#    http://IP:8090 → 「入口采集」→ 填次数 → 采集一轮

# B. 命令行
.\scripts\harvest.ps1                      # 采 20 个
.\scripts\harvest.ps1 -Count 60 -Workers 8 -FeedPool

# C. 容器内定时（部署在服务器上时用这个）
docker compose --profile harvest up -d harvester

# D. Windows 计划任务
.\scripts\register-harvest-task.ps1 -Hours 6
```

**产物**：

| 文件 | 内容 |
|---|---|
| `data/domains.json` | 最近一次结果 + 最近 50 次历史 |
| `data/accounts.json` | 账号库，累积去重（`{host, userId, userKey, foundAt}`） |

**接口**：

| 接口 | 方法 | 作用 |
|---|---|---|
| `/api/harvest` | POST | `{count, workers}` 触发一轮（后台线程） |
| `/api/harvest-state` | GET | 进度 + 结果 + 最近 10 轮日志 |
| `/api/domains` | GET | 域名清单 + 体检结论 |
| `/api/accounts` | GET | 账号库（按入口分组） |
| `/api/probe` | POST | `{domain}` 单独体检一个域名 |

**配置**（`.env`）：

```ini
HARVEST_HOURS=6       # 容器内采集间隔
HARVEST_COUNT=20      # 每轮请求次数
HARVEST_WORKERS=4     # 并发线程
```

### 5.7 不用 Docker 先看效果（预览模式）

想先看看界面长什么样，不用等 Docker：

```powershell
python scripts\archive\serve_stub.py
# 浏览器开 http://127.0.0.1:8091/?q=三体
```

这是**桩数据预览**：界面、搜索流程、下载队列、落盘列表全是真的，
只有「zlib 实际去 Z-Library 抓书」这一层被替换成假数据，用来确认 UI 和链路正常。
真实数据要跑起 `zweb` 容器（`docker compose up -d zweb`）并在页面里登录。

```
打开 http://127.0.0.1:8091              → 空状态，状态栏提示未登录/已登录
打开 http://127.0.0.1:8091/?q=三体       → 直接带搜索结果（?ext=epub 还能锁格式）
```

### 5.8 预览服务怎么起停（重要）

**别用 `python scripts\archive\serve_stub.py` 直接跑**——它会挂在当前终端/会话的进程树上，
终端一关或会话回收就被杀掉（表现为无输出、exit code 1）。

用分离式启动：

```powershell
.\scripts\archive\start-preview.ps1     # 脱离进程树启动 + 写 PID 文件 + 等端口就绪
.\scripts\archive\stop-preview.ps1      # 按 PID 文件停，不碰别人的 python
```

启动后：

| 位置 | 内容 |
|---|---|
| `tests\.preview\server.pid` | 进程号 |
| `tests\.preview\server.log` | 标准输出 |
| `tests\.preview\server.log.err` | 错误输出 |

验证它真的独立了：父进程应该已经退出。

```powershell
$sid = (Get-Content "tests\.preview\server.pid").Trim()
Get-CimInstance Win32_Process -Filter "ProcessId=$sid" |
  Select-Object ProcessId,Name,ParentProcessId
# ParentProcessId 指向一个已退出的进程 = 独立了
```

### 5.9 预览服务挂了怎么办

常见原因是**上一个进程刚退出，8091 还在 TIME_WAIT**，新进程抢绑失败直接退（exit code 1）。

```powershell
# 看端口被谁占着
Get-NetTCPConnection -LocalPort 8091 -State Listen

# 清掉残留的预览进程
Get-Process python | Where-Object { $_.Path -like '*anaconda3*' } | Stop-Process -Force

# 再起（serve_stub.py 现在会自己等端口释放，最多 30 秒）
python scripts\archive\serve_stub.py

# 或者直接上守护，挂了自动拉起
.\scripts\archive\watch-preview.ps1
```

### 5.10 网关自测

```powershell
python tests\test_zweb.py
```

39 项断言：页面渲染、登录态、域名解析、搜索参数拼接、下载任务、落盘、文件列表、账号池故障转移、超时轮换、主号兜底、`parse_json` 性能、健康检查、参数校验。改网关代码后先跑这个。


## 六、把书导进来（三条路，任选）

1. **投递箱**：把文件拖进 `data/ingest/` —— 最省事
2. **Shelfmark**：网页搜书点下载 —— 自动落箱
3. **CWA 网页上传**：`+ Add books` 直接传

支持：epub / pdf / mobi / azw3 / fb2 / cbz / cbr / txt / docx / rtf 等。

---

## 七、备份

```powershell
.\scripts\backup.ps1
```

产物在 `backup/ebook-stack-<时间戳>.tar.gz`，含所有配置和书库元数据（不含书本身，书在 `data/library` 里，单独用 rsync/网盘同步即可）。

恢复：解包覆盖回 `data/`，然后 `docker compose up -d`。

---

## 八、常见坑

| 现象 | 原因 | 处理 |
|---|---|---|
| CWA 起来但库里没书 | 投递箱路径没挂对 | 确认 `.\data\ingest` 挂在 `/cwa-book-ingest` |
| Calibre 打开报库被锁 | 和 CWA 同时开 | `docker compose stop cwa` 再开 Calibre |
| Kavita 找不到目录 | 卷没挂或路径写错 | `docker compose exec kavita ls /library` |
| 文件权限报错 | PUID/PGID 不匹配 | `.env` 里 `PUID=0 PGID=0` 试一把（仅本地自用） |
| Shelfmark 下载失败 | 源被墙/需要代理 | 它的 `Settings` 里有 proxy 与 DNS 选项，或者改走 Anna's Archive 镜像 |
| 端口被占 | 本机已有服务 | 改 `.env` 里对应 `PORT_*`，然后 `docker compose up -d` |
| `docker info` 报 pipe 找不到 | Docker Desktop 没启动 | `Start-Service com.docker.service`，或点开 Docker Desktop 等鲸鱼变绿 |
| WSL 报 `E_ACCESSDENIED` | WSL 后端权限异常 / 受限会话 | `wsl --update`，重启机器；或在 Docker Desktop 里切 Hyper-V 后端 |
| `zweb` 建不起来 | 拉 GitHub 超时 | `.env` 填 `GITHUB_MIRROR`，再 `docker compose build zweb` |
| 网关显示未登录 | 没登录 / 域名失效 | 点「域名探活」换域名，或导入 Cookie |
| 搜索结果为空且 raw 里是登录页 HTML | EAPI 被墙或域名不通 | 换域名重试；实在不行走 Shelfmark 的 Anna's 源 |
| 下载成功但书库没变化 | CWA 的 ingest 路径没对上 | 确认 `./data/ingest` 同时挂给了 CWA(`/cwa-book-ingest`) 和 zweb(`/downloads`) |
| 内存吃紧 | Calibre GUI + Grimmory 很重 | 只用核心 6 个；Grimmory/E2A 只在需要时 `--profile` 开 |

---

## 九、开机自启

所有服务都是 `restart: unless-stopped`，Docker Desktop 设为开机启动，机器重启后整栈自动回来。

---

## 十、许可与来源

全部为开源项目，各自许可见仓库：Calibre-Web-Automated (GPL-3.0)、Calibre (GPL-3.0)、Kavita (GPL-3.0)、
Audiobookshelf (GPL-3.0)、Shelfmark (MIT)、koreader/kosync (AGPL-3.0)、LANraragi (MIT)、
Grimmory (AGPL-3.0)、ebook2audiobook (Apache-2.0)、heartleo/zlib (MIT)。
