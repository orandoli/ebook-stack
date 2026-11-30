# `ebook-stack` 架构与业务逻辑重构方案

本方案针对当前项目在快速迭代后形成的「单文件膨胀、读写耦合、多 JSON 无锁存储、双容器状态割裂、调试产物堆积」问题，采用 **标准自托管四层架构 + 单一 SQLite 数据源 + 内置异步队列与调度器 + 零构建模块化前端** 进行系统性重构。

> [!IMPORTANT]
> **重构三大底线约束**：
> 1. **外部契约兼容**：保留现有全部 `/api/*` 路由路径与核心返回字段，前端与外部脚本平滑过渡。
> 2. **零数据丢失迁移**：首次启动在同一 SQLite 事务内导入旧 JSON 并记录完成标记，核验主键、条数和关键字段后再归档原文件。
> 3. **保持轻量零外部依赖**：仅使用 Python 3.12 标准库（`sqlite3`、`asyncio`）与现有 `fastapi` / `uvicorn` / `pydantic`，前端保持 **0 外部 CDN、0 Node 编译链**。

---

## 一、重构前后核心逻辑对比

| 维度 | 重构前现状 | 重构后目标设计 | 核心收益 |
| :--- | :--- | :--- | :--- |
| **后端代码组织** | [app.py](file:///e:/AI_Projects/ebook-stack/zweb/app.py) 单文件 2,543 行 + [harvest.py](file:///e:/AI_Projects/ebook-stack/zweb/harvest.py) 546 行双向引用且重复 | `routers` / `services` / `repositories` / `adapters` 四层分包，单文件 100–280 行 | 职责单一，改 UI/存储/底层互不牵连 |
| **状态与持久化** | 5 个零散 JSON 文件无锁覆盖写；`JOBS` 存内存字典，重启即丢 | 单文件 **SQLite (`state.db`, WAL 模式)** 统一事务读写，任务历史落库 | 彻底消除并发写覆盖，重启保留下载记录 |
| **查询接口性能** | `GET /api/pool`、`GET /api/status` 实时拉起大批外部子进程并顺带删改状态 | **严格读写分离**：`GET` 纯读 SQLite 快照（`<10ms`）；探测走后台定时或显式 `POST /api/pool/check` | 切换页面秒开，多窗口并发不再互踩 |
| **下载任务执行** | `POST /api/download` 直接 `create_task` 裸跑，无并发上限 | 内置 **`DownloadWorkerPool`**（`asyncio.Queue` + 可配并发上限，默认 3）+ 支持取消/重试 | 防止连点拉爆进程，状态流转可追踪 |
| **后台定时任务** | 通过可选的 `harvest` profile 启动 `ebook-harvester`，既改共享目录又发 HTTP 回调主容器 | 合入 `zweb` 进程内 **`Lifespan` 定时调度器**，默认关闭，启用后由内部 Service 写同一库 | 保留原默认行为，启用采集时只需一个调度器 |
| **前端代码组织** | [zweb/static/index.html](file:///e:/AI_Projects/ebook-stack/zweb/static/index.html) 3,421 行、[landing/index.html](file:///e:/AI_Projects/ebook-stack/landing/index.html) 1,671 行内联巨石 | 原生 **CSS 变量主题层 + ES Modules (`js/*.js`)** 拆分，容器热挂载即改即生效 | HTML 骨架缩减 ~90%，双端共享设计令牌 |
| **测试与工程基线** | 无 `.git`，`preview/` 占 967 MB 缓存，`tests/` 混杂 45 个临时脚本与 `.run-*` 残留 | 建 Git 基线、清理垃圾、升级 **Pytest 分模块测试套件**（`tmp_path` 自动回收） | 几秒跑完分层回归，仓库干净无凭据泄露 |

---

## 二、目标系统架构图

```mermaid
flowchart TB
    subgraph Browser["浏览器端 (PC / 移动端)"]
        UI8090["网关工作台 (:8090)<br/>index.html + ES Modules"]
        UI8888["总入口门户 (:8888)<br/>nginx + ES Modules"]
    end

    subgraph ZWeb["ebook-zweb 容器 (FastAPI + Lifespan 单进程)"]
        Routers["1. 接口路由层 (routers/)<br/>参数校验 · Basic 鉴权 · 毫秒级读快照"]
        Services["2. 领域服务层 (services/)<br/>检索服务 · 会话池管理 · 出口选路 · UI 热更"]
        Workers["3. 后台队列与调度 (workers/)<br/>DownloadWorkerPool (限流队列) · 定时巡检与同步"]
        Repo["4a. 数据存储层 (db/)<br/>SQLite WAL (state.db) + 旧 JSON 自动迁移"]
        Adapter["4b. 外部适配层 (adapters/)<br/>CLI / HTTP 统一封装 · 版本缓存 · 结构化异常"]
    end

    subgraph Storage["宿主机持久化卷 (data/)"]
        DBFile[("data/zlib-home/state.db")]
        LocalDL["data/zlib-home/local-downloads/<br/>本机直下中转目录"]
        IngestDir["data/ingest/<br/>原子投递箱 (.tmp -> replace)"]
    end

    CWA["ebook-cwa (:8083)<br/>自动监听入库 -> data/library"]

    UI8090 -->|"REST API"| Routers
    UI8888 -->|"/api/ui-update 反代"| Routers
    Routers --> Services
    Routers --> Workers
    Workers --> Services
    Services --> Repo
    Services --> Adapter
    Repo --> DBFile
    Workers --> LocalDL
    Workers --> IngestDir
    IngestDir -->|"Watch Folder"| CWA
```

---

## 三、重构后目录结构规划

```text
ebook-stack/
├── docker-compose.yml            # 移除冗余双容器重复构建，合入单容器内置调度
├── .env.example                  # 补充并发数、内置定时开关等配置项说明
├── .gitignore                    # 补齐 cookies*.txt、*.bak、*.db-wal 等规则
├── ui-manifest.example.json      # 支持单文件及多静态模块清单校验
│
├── zweb/                         # 网关核心服务包
│   ├── Dockerfile                # 拷贝完整模块目录与静态资源
│   ├── app.py                    # 应用工厂 create_app() + FastAPI lifespan (~70行)
│   ├── core/
│   │   ├── config.py             # Settings 配置类（按需从环境构造，支持测试注入）
│   │   ├── auth.py               # HTTP Basic 鉴权依赖
│   │   └── errors.py             # 结构化领域异常（AuthExpiredError, QuotaExhaustedError, NetworkRetryableError）
│   ├── db/
│   │   ├── connection.py         # SQLite 连接管理（WAL 模式、busy_timeout、事务上下文）
│   │   ├── schema.py             # 建表 DDL 与版本演进
│   │   ├── migrate_json.py       # 首次启动从旧 JSON 文件幂等导入数据
│   │   └── repositories.py       # PoolRepo / ProxyRepo / JobRepo / DomainRepo / KvConfigRepo
│   ├── adapters/
│   │   ├── zlib_cli.py           # 统一封装外部二进制调用、启动期版本缓存、JSON 提取与异常映射
│   │   └── clash_api.py          # Clash 控制器查询与节点切换客户端
│   ├── services/
│   │   ├── pool_service.py       # 会话池 CRUD、LRU 选号、健康快照探测与宽限期清理策略
│   │   ├── proxy_service.py      # 代理池选路、测速与故障切换策略
│   │   ├── probe_service.py      # 域名连通性与类型体检
│   │   ├── sync_service.py       # 后台数据源同步与隔离目录试登校验（原 harvest.py 提纯去重）
│   │   ├── search_service.py     # 检索参数规范化与结果字段统一映射
│   │   ├── download_service.py   # DownloadWorkerPool 限流队列、双目录原子落盘与文件安全清理
│   │   └── ui_update_service.py  # 远程 UI 检查、SSRF 防护、多文件/单文件原子热更与回滚
│   ├── routers/
│   │   ├── system.py             # GET /, /healthz, /api/status, /api/doctor, /api/ui-update/*
│   │   ├── search_dl.py          # /api/search, /api/download, /api/jobs, /api/files*, /api/local-files*
│   │   ├── pool.py               # /api/pool*, /api/login, /api/accounts
│   │   └── network.py            # /api/proxies*, /api/domains, /api/probe*, /api/harvest*
│   └── static/                   # 网关前端（零构建原生模块化）
│       ├── index.html            # 纯语义化 DOM 骨架 (~320行)
│       ├── css/
│       │   ├── tokens.css        # 深浅双主题变量、基础排版、通用按钮/表格/卡片/移动端断点
│       │   └── workstation.css   # 网关三视图专属布局样式
│       └── js/
│           ├── main.js           # 入口启动、视图路由、主题与全局状态刷新
│           ├── api.js            # 统一请求封装、鉴权弹窗处理与 DOM 转义工具 esc()
│           ├── search-dl.js      # 搜书、格式芯片筛选、下载队列轮询与本机文件保存
│           ├── pool.js           # 会话池状态展示、主动体检触发、快速添加与凭据导入
│           ├── network.js        # 域名列表、同步任务状态与代理/Clash 配置面板
│           └── ui-update.js      # 顶部更新通知横幅与远程更新配置面板
│
├── landing/                      # 总入口门户 (:8888)
│   ├── index.html                # 纯 HTML 骨架 (~220行)
│   ├── css/
│   │   └── portal.css            # 门户主题与响应式卡片样式
│   └── js/
│       └── portal.js             # 端口映射加载、服务过滤、快捷复制与更新横幅轮询
│
├── scripts/                      # 宿主机运维脚本
│   ├── deploy.ps1                # 对齐最新容器编排与目录结构
│   ├── status.ps1                # 服务与端口健康检查
│   ├── backup.ps1                # 备份 SQLite 与核心配置目录
│   └── archive/                  # 归档早期一次性调试脚本（可选保留或直接清理）
│
└── tests/                        # Pytest 自动化分层测试套件
    ├── conftest.py               # 独立 tmp_path Settings + SQLite Fixture + Mock CLI Adapter
    ├── test_migration.py         # 旧版 JSON 自动无损迁入 SQLite 测试
    ├── test_search_download.py   # 搜索、限流队列、ingest/local/both 三模式与路径穿越防护
    ├── test_pool_failover.py     # 快照读写分离、轮询故障转移与自动清理宽限期测试
    ├── test_network_proxy.py     # 代理池、Clash 切换与域名体检测试
    └── test_ui_update.py         # SSRF 拦截、Manifest 校验、原子热更新与回滚测试
```

---

## 四、关键业务逻辑改造细节

### 1. SQLite (`state.db`) 表结构与旧数据平滑迁移
在 `HOME / "state.db"` 中启用 `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=5000;`，设计 5 张轻量表：
- `pool_accounts`：`id PRIMARY KEY`, `domain`, `label`, `enabled`, `cred_source`, `cred_user_id`, `has_session`, `daily_remaining`, `daily_allowed`, `email`, `fail_count`, `last_error`, `added_at`, `last_used_at`, `last_ok_at`, `last_checked_at`。
- `proxies`：`id PRIMARY KEY`, `url`, `label`, `enabled`, `fail_count`, `latency_ms`, `last_error`, `last_used_at`, `last_ok_at`。
- `download_jobs`：`id PRIMARY KEY`, `ref`, `mode`, `status` (`queued` / `running` / `done` / `error` / `cancelled`), `account_id`, `book_name`, `file_name`, `download_url`, `ingested`, `size`, `isbn`, `error`, `created_at`, `started_at`, `ended_at`。
  - *注：服务启动时自动将上次异常断电遗留的 `queued`/`running` 任务标记为 `error ("interrupted by restart")`，历史 `done` 记录完整保留。*
- `discovered_domains` & `credential_cache`：替代原 `domains.json` 与 `accounts.json`，按主键去重更新。
- `kv_settings`：`key PRIMARY KEY`, `value_json`, `updated_at`（统一存 `proxy_config`、`clash_config`、`ui_update_config`、`ui_update_cached`、`harvest_runs`）。

**无感迁移机制（`migrate_json.py`）**：
- 切换前停止旧版写入方，并保留全部源文件。应用启动建表后，在事务内检查 `legacy_json_migrated` 标记。首次迁移按现有配置路径读取 `pool.json`、`proxies.json`、`ui_update.json`、`domains.json`、`accounts.json`，将数据和 `legacy_json_migrated=1` 写入同一个 SQLite 事务。
- 事务提交后，对照源文件核验主键集合、条数与关键字段，全部一致后再归档为 `*.json.migrated.bak`。核验失败时保留源文件并报告差异。
- 测试提交前中断、提交后且归档前中断、部分文件已归档后三种重启场景。未提交的数据可重新导入，已提交的数据跳过导入并从原件或已归档副本继续核验，归档操作支持重试。

### 2. 读写分离改造（消除页面卡顿）
- **`GET /api/status`**：
  - CLI 版本号在 `lifespan` 启动时异步获取一次并缓存于内存，不再每次请求拉起子进程；
  - 会话池统计直接从 `pool_accounts` 表 `COUNT(*)` 聚合返回，响应耗时从秒级降至 `<5ms`。
- **`GET /api/pool` vs 主动探测**：
  - 默认 `GET /api/pool` **只读 `pool_accounts` 表快照**并检查本地 `session.json` 是否存在，不再触发远程子进程探测，也绝不在 `GET` 请求里删数据；
  - 新增 `POST /api/pool/check`（前端点「刷新/探测状态」按钮时调用，同时为兼容旧调用保留 `GET /api/pool?refresh=1` 可选参数），并发探测后事务更新 `daily_remaining`、`last_checked_at` 并按宽限期规则执行清理；
  - 后台调度器每隔固定周期自动静默刷新一次池健康快照。

### 3. 下载并发限流队列（`DownloadWorkerPool`）
- 用 `asyncio.Queue` + 固定数量的后台 Worker 协程（环境变量 `ZWEB_DOWNLOAD_CONCURRENCY`，默认 `3`）消费下载任务：
  1. `POST /api/download` 校验参数后立即在 `download_jobs` 表插入一条 `status='queued'` 记录并入队，立刻返回 `{"job": job_id, "mode": mode}`；
  2. 空闲 Worker 取到任务后更新为 `running`，调用 `Adapter` 执行带故障转移的下载；
  3. 落盘与 `both` 模式原子复制到 `DL_DIR` 完成后更新为 `done`，前端轮询 `/api/jobs` 可清晰看到「排队中 → 下载中 → 已完成」状态变化；
  4. 新增 `POST /api/jobs/{job_id}/cancel` 支持取消排队中或卡住的下载任务。

### 4. `Lifespan` 生命周期与容器精简
- 用 `@asynccontextmanager async def lifespan(app: FastAPI)` 替代已废弃的 `@app.on_event("startup")`：
  - **启动阶段**：创建必要目录 → 初始化 SQLite 与自动迁移 → 缓存底层版本号 → 启动 `DownloadWorkerPool` → 启动 `UiUpdateLoop`。内置定时采集仅在 `HARVEST_ENABLED=1` 时启动，`.env.example` 和 Compose 默认设为 `0`。
  - **停机阶段**：向所有后台循环与 Worker 发送 `cancel()`，优雅等待当前文件原子写入收尾并关闭数据库连接。
- **[docker-compose.yml](file:///e:/AI_Projects/ebook-stack/docker-compose.yml) 收口**：
  - 将 `HARVEST_HOURS`、`HARVEST_COUNT` 迁入 `zweb` 服务。切换前先停用旧 `harvest` profile，停止并移除已有的 `ebook-harvester` 容器，确认它已停止写入后再启动新版。原先启用定时采集的部署可显式设置 `HARVEST_ENABLED=1`，切换后确认只有内置调度器在运行。

### 5. 前端零构建模块化与热更新兼容
- FastAPI 挂载 `app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")`，并为 `/static/*` 和 `/` 统一加上 `Cache-Control: no-cache`，确保宿主机改 CSS/JS 刷新即生效；[default.conf.template](file:///e:/AI_Projects/ebook-stack/landing-conf/default.conf.template) 对 `:8888` 的 `/css/`、`/js/` 同样配置 `no-cache`。
- 保持所有现有核心 DOM `id`（`#state`、`#q`、`#ext`、`#results`、`#pool`、`#domainRows`、`#proxyCard`、`#uiUpdateBanner`、`#uiUpdateCard`、`#chkAlsoIngest`、`#files`、`#jobs` 等）完全不变，避免破坏移动端适配与测试断言。
- `ui_update_service.py` 兼容旧版单文件 `index.html` 更新。多文件更新按 `ui-manifest.json` 下载并完整校验入口和静态资源，先发布带版本号的完整资源目录，再按目标页面原子替换引用该版本的 `index.html`。保留上一版入口和资源目录，回滚时原子切回上一版入口，使已打开的页面仍能加载对应版本的资源。

---

## 五、分阶段实施路线图（共 5 步，每步可独立验证）

> [!TIP]
> 采用「先建安全网 → 后端底层 → 后端路由 → 前端拆分 → 容器收口」的顺序推进，每完成一步都运行回归测试确保系统始终处于可用状态。

### 阶段 1：仓库清理、凭据保护与 Git 基线
1. 修订本计划并纳入版本跟踪。补齐 `.gitignore` 中的凭据、数据库、备份和临时产物规则，将根目录的 `cookies-zlib.txt` 原样移入 `data/zlib-home/`，核对移动前后的文件哈希。
2. 运行 `python -u tests/test_zweb.py`，确认 13 个阶段通过并清理本次测试生成的 `tests/.run-*`。执行 `git init`，检查状态、暂存清单和文件内容，排除真实凭据和二进制产物，提交 `chore: baseline before refactoring`。
3. 将 `tests/cdp_cookies.py` 移入 `scripts/`，同步更新 `scripts/export-cookies.ps1` 的引用。审查其余一次性脚本，脱敏后归档到 `scripts/archive/`，并修复仍需使用的路径引用。清理 `preview/` 的缓存及旧截图、`tests/.run-*` 和 `tests/.preview`。
4. 再次运行 `python -u tests/test_zweb.py` 并清理生成的临时文件。核验提交内容后提交 `chore: clean temp artifacts and archive legacy debug scripts`，汇报结果并等待阶段 1 验收。

### 阶段 2：构建 `core` + `db` + `adapters` 基础设施层
1. 实现 `zweb/core/{config.py, auth.py, errors.py}`。
2. 实现 `zweb/db/{connection.py, schema.py, repositories.py, migrate_json.py}`，编写并跑通 `tests/test_migration.py` 验证旧 JSON 无损导入和中断重启。
3. 实现 `zweb/adapters/{zlib_cli.py, clash_api.py}`，统一 CLI 调用、版本缓存与错误分类，消除原 `app.py` 与 `harvest.py` 重复工具函数。
4. 首次拆分引入新模块时同步更新 `zweb/Dockerfile`，让镜像包含完整模块。用干净镜像和隔离数据目录启动，验证 `GET /healthz` 返回 200，并在后续涉及镜像入口的阶段复查。

### 阶段 3：实现 `services` + `routers` 与 `Lifespan` 切换
1. 依次实现 `pool_service`（读写分离）、`proxy_service`、`probe_service`、`sync_service`、`search_service`、`download_service`（限流 Worker 池）与 `ui_update_service`。
2. 拆分挂载 4 个 `APIRouter`（`system`、`search_dl`、`pool`、`network`），重写精简版 [zweb/app.py](file:///e:/AI_Projects/ebook-stack/zweb/app.py)（`create_app` + `lifespan`），删除冗余的旧 `zweb/harvest.py` / `zweb/harvest_loop.py`（或保留极薄 CLI 转发壳以兼容 [harvest.ps1](file:///e:/AI_Projects/ebook-stack/scripts/harvest.ps1)）。
3. 编写并跑通全套 `pytest` 分层测试，验证全部 37 个接口与读写分离逻辑零回归。

### 阶段 4：前端（`:8090` 与 `:8888`）零构建模块化拆分
1. 拆分 [zweb/static/index.html](file:///e:/AI_Projects/ebook-stack/zweb/static/index.html) 为 `index.html` + `css/{tokens.css, workstation.css}` + `js/{main.js, api.js, search-dl.js, pool.js, network.js, ui-update.js}`，在前端「账号池」页对接快速快照读取与手动「刷新探测」（`POST /api/pool/check`）。
2. 拆分 [landing/index.html](file:///e:/AI_Projects/ebook-stack/landing/index.html) 为 `index.html` + `css/portal.css` + `js/portal.js`，配置 [default.conf.template](file:///e:/AI_Projects/ebook-stack/landing-conf/default.conf.template) 静态缓存头。
3. 对所有拆分后的 `.js` 模块执行语法校验，验证 0 外部 CDN 引用。验证多文件更新期间旧入口仍能加载旧版资源，并验证切换、中断和回滚。

### 阶段 5：Docker 镜像重建、线上平滑迁移与实机回归验收
1. 更新 `docker-compose.yml` 及 `scripts/deploy.ps1`、`scripts/backup.ps1`，将采集配置迁入 `zweb` 并保留默认关闭。按生命周期章节先停用旧 `ebook-harvester`，再切换到新版。
2. 重建 `ebook-zweb` 镜像并重启容器栈，核验宿主机历史 JSON 的迁移结果及归档状态，确认定时采集按配置运行。
3. 在浏览器端对 `:8090` 与 `:8888` 进行桌面端与移动端视图实测验收，最后提交干净的 Git 版本记录。
