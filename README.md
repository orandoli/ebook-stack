# Z-Library 工作台（ebook-stack `v1.0.0`）

单容器独立运行的 Z-Library 搜书与下载网页工作台。基于 **FastAPI + SQLite WAL + 零构建原生 HTML/CSS/ES Modules**（无外部 CDN 依赖），开箱适配桌面端与手机浏览器，内置活跃+热备账号池、代理/Clash 切换与 GitHub 网页端一键热更新。

---

## 核心特性

- **极简搜书单页与双列封面书架**：空闲态居中聚焦搜索舞台，检索后展开双列封面书架（移动端自适应单列）；支持格式快捷筛选、最近搜索历史、`/` 快捷键与内联清空；内置 `/api/cover` 安全封面代理（SSRF 与重定向防护）。
- **桌面 & 移动端友好下载体验**：每张书卡保留单一主操作按钮——点击「下载到本机」后展示加载进度与内联「取消」，拉取就绪后自动触发保存并切换为翡翠绿「保存文件」按钮（兼容手机浏览器手势下载限制与 RFC 5987 中文文件名）；悬浮「传输中心」可随时查看队列、复下文件或二次确认清理缓存。
- **活跃池 + 后台热备账号池**：默认维持 10 活跃 + 5 热备槽位，60 秒后台监督自动检测外部配额消耗；槽位失效或额度归零时 `<10ms` 秒级晋升热备并在后台异步补齐，支持手动导入/换绑 Cookie 及折叠式实时日志控制台。
- **3-Tab 侧滑管理抽屉**：桌面端与手机端统一分为「账号池」「策略与代理」「更新与诊断」三页，集成守护策略配置、静态代理池 / Clash 自动切节点测速、单域名 EAPI 探测与 `zlib doctor` 系统自检；所有删除动作均带 2 步内联确认防止误删。
- **GitHub 网页端一键热更新**：在设置中绑定仓库后自动检测 `ui-manifest.json`，全量校验 9 个前端静态文件的 SHA-256 并原子替换（支持一键回滚上一版）；有新版本时居中弹窗提示，一键更新并自动刷新生效。
- **双主题与无障碍打磨**：Nordic Slate 暗色与 Crisp Alabaster 浅色双主题瞬时无闪烁切换，全界面遵循 WCAG AA 对比度标准与完整键盘焦点管理。

---

## 快速启动（独立单容器，推荐）

```bash
git clone https://github.com/orandoli/ebook-stack.git
cd ebook-stack
cp .env.example .env
docker compose -f docker-compose.zweb.yml up -d --build
```

启动完成后访问：`http://127.0.0.1:8090/`

> **国内网络构建加速**：若拉取 `zlib` 二进制或 PyPI 较慢，可在 `.env` 中配置 `GITHUB_MIRROR=https://ghproxy.net/` 与 `PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple` 后再执行 `--build`。
>
> **公网部署安全建议**：上线到公网服务器时，请务必在 `.env` 中设置强密码的 `ZWEB_USER` 与 `ZWEB_PASS`（开启全站含首页的 HTTP Basic 认证），并在前置反代（Nginx / Caddy）开启 HTTPS。

常用容器命令：

```bash
docker compose -f docker-compose.zweb.yml up -d          # 启动 / 后台运行
docker compose -f docker-compose.zweb.yml logs -f zweb   # 查看日志
docker compose -f docker-compose.zweb.yml down           # 停止并清理容器
```

### 可选：一键开启免费 HTTPS / HTTP/2（Caddy 自动签发证书）

不占用宿主机 `443` 端口（适合与已有 `443` 服务共存），使用 `80`（仅 ACME 证书验证）+ `8445`（HTTPS 访问）。在 `.env` 配置域名（无自有域名可用免费的 `<公网IP横杠>.sslip.io`）并启动叠加层：

```bash
# 在 .env 中设置：
# ZWEB_SSL_DOMAIN=your-domain.example.com
# PORT_ZWEB_HTTPS=8445
# ZWEB_BIND_IP=127.0.0.1
docker compose -f docker-compose.zweb.yml -f docker-compose.zweb.ssl.yml up -d
```

放行防火墙 TCP `80` 和 `8445` 后，直接访问 `https://<ZWEB_SSL_DOMAIN>:8445/` 即可（自动申请并续期 Let's Encrypt / ZeroSSL 正式证书）。

---

## 网页端 GitHub 一键更新

### 1. 开启自动检查更新
打开工作台右上角 **「设置」→「更新与诊断」→「前端自动更新」**：
- **GitHub 仓库**：`orandoli/ebook-stack`（或你自己的 Fork `owner/repo`）
- **分支**：`main`
- 打开 **自动检查更新**，点击 **保存** 或 **检查更新**

本地文件与远端 `ui-manifest.json` 校验和一致时显示「已是最新」；检测到新版时自动弹出确认框，点击 **「立即下载并更新」** 即可完成全部静态资源的 SHA-256 校验、原子写入与页面自动刷新；如需撤销可点击 **「回滚上一版」**。

### 2. 发布新版本前端（维护者）
修改 `zweb/static/` 后，运行内置脚本自动更新版本号与全部 9 个文件的 SHA-256 清单，再提交推送：

```bash
python scripts/update-ui-manifest.py 1.0.1 "本次更新说明"
git add -A
git commit -m "release: v1.0.1"
git tag -a v1.0.1 -m "v1.0.1"
git push origin main v1.0.1
```

---

## 首次使用配置

1. **填满账号池**：点击顶栏「设置」→「账号池」→ 点击 **「一键采集入池」** 自动采集并填充活跃槽位与热备槽位；也可点击 **「手动导入」** 填写镜像域名或粘贴 Netscape 格式 Cookie。
2. **网络代理 / Clash（可选）**：在「设置」→「策略与代理」中可添加静态 HTTP/SOCKS5 代理池，或切换 **Clash 自动切节点**（容器内访问宿主机 Clash 可直接填 `http://host.docker.internal:7897` / Controller API `http://host.docker.internal:9097`，compose 已内置 `host-gateway` 映射）。
3. **诊断排错**：在「设置」→「更新与诊断」中使用 **单域名连通性探测**（区分 EAPI / Cloudflare 盾 / DiamWall / 导航站）或点击 **运行自检（zlib doctor）**。

---

## 主要环境变量（`.env`）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PORT_ZWEB` | `8090` | 宿主机映射端口 |
| `ZWEB_USER` / `ZWEB_PASS` | 留空 | HTTP Basic 认证账号密码（公网部署强烈建议设置） |
| `ZLIB_DOMAIN` | 留空 | 可选固定私有镜像域名 |
| `ZWEB_DOWNLOAD_CONCURRENCY` | `3` | 后台下载队列并发数（1–10） |
| `ZWEB_POOL_TARGET_SIZE` | `10` | 活跃账号池保底目标数量 |
| `ZWEB_POOL_STANDBY_SIZE` | `5` | 后台热备槽位预热数量 |
| `ZWEB_POOL_AUTO_REPLENISH` | `1` | 是否开启失效/0 额度自动晋升与补池 |
| `ZWEB_POOL_WATCHDOG_SEC` | `60` | 后台配额巡检间隔（秒） |
| `ZLIB_PROXY` | 留空 | 全局兜底代理地址（也可直接在网页端配置并持久化到 SQLite） |
| `TZ` | `Asia/Shanghai` | 容器时区 |

---

## 项目目录结构

```text
ebook-stack/
├─ docker-compose.zweb.yml     独立 Z-Library 工作台编排（推荐）
├─ docker-compose.yml          完整多服务电子书栈编排（可选）
├─ ui-manifest.json            前端一键更新清单（版本号 + 9 文件 SHA-256）
├─ .env.example                环境变量模板
├─ PRODUCT.md / DESIGN.md      产品上下文与设计系统规范
├─ zweb/                       Z-Library 工作台服务（FastAPI + SQLite + 原生前端）
│  ├─ app.py                   应用入口与生命周期管理（v1.0.0）
│  ├─ Dockerfile               Alpine + zlib CLI v0.0.16 + FastAPI 镜像
│  ├─ core/                    配置与 HTTP Basic 认证
│  ├─ db/                      SQLite WAL 连接、Schema 与仓储层
│  ├─ adapters/                zlib CLI 与 Clash API 适配器
│  ├─ services/                搜书、下载队列、账号池、热备监督、代理、探活、UI 更新
│  ├─ routers/                 REST API 路由（system / search_dl / pool / network）
│  └─ static/                  零构建原生前端（index.html + css/ + js/）
├─ scripts/
│  ├─ update-ui-manifest.py    前端发版脚本（同步版本号与 SHA-256 清单）
│  ├─ deploy.ps1 / status.ps1  Windows 辅助运维脚本
│  └─ backup.ps1 / zlib.ps1    数据备份与 CLI 封装
└─ tests/                      自动化回归测试（pytest）
```

---

## 常用 API 概览

若开启了 `ZWEB_USER`/`ZWEB_PASS`，除 `/healthz` 外所有路由均需携带 Basic Auth：

| 路径 | 方法 | 说明 |
|---|---|---|
| `/healthz` | `GET` | 轻量健康检查（免认证） |
| `/api/status` | `GET` | 服务状态、账号池计数与任务计数 |
| `/api/search` | `POST` | `{query, page, count, ext[]}` 检索图书 |
| `/api/cover` | `GET` | `?url=...` 安全代理图书封面（含 SSRF/重定向拦截） |
| `/api/download` | `POST` | `{id, mode}` 提交下载任务（`local` / `ingest` / `both`） |
| `/api/jobs` / `/api/jobs/{id}/cancel` | `GET` / `POST` | 查询下载队列 / 取消进行中任务 |
| `/api/local-files` / `/api/local-files/{name}` | `GET` | 列出 / 保存已缓存电子书 |
| `/api/pool` / `/api/pool/check` / `/api/pool/replenish` | `GET` / `POST` | 查看账号池、巡检刷新、一键采集补池 |
| `/api/pool/policy` / `/api/pool/logs` | `GET` / `POST` | 读写保底与热备策略、增量拉取实时日志 |
| `/api/proxies*` / `/api/probe` / `/api/doctor` | `GET` / `POST` | 代理池 & Clash 配置测速、单域名探测、CLI 自检 |
| `/api/ui-update/*` | `GET` / `POST` | 前端版本状态、配置、检查更新、原子应用与回滚 |

---

## 可选：完整多服务电子书栈

除独立运行的 `docker-compose.zweb.yml` 外，仓库保留了 `docker-compose.yml`，可按需联动 Calibre-Web-Automated（`:8083`）、Shelfmark（`:8084`）、Kavita（`:5000`）、Audiobookshelf（`:13378`）以及可选 profile（`portal`、`maintenance`、`manga`、`library`、`tts`、`tools`）：

```bash
docker compose up -d
```

---

## 开发与测试

```bash
python -m pytest -q
```

当前包含 **73 项自动化回归测试**（覆盖账号池故障转移、热备晋升、下载队列与取消、SQLite 迁移与持久化日志、封面代理 SSRF 防护、代理/Clash 测速、以及前端多资源一键更新与回滚）。

---

## 许可与致谢

本项目依赖与参考以下开源项目，各自许可遵循原仓库协议：[heartleo/zlib](https://github.com/heartleo/zlib) (MIT)、FastAPI (MIT)；完整栈可选组件包括 Calibre-Web-Automated、Kavita、Audiobookshelf、Shelfmark 等。
