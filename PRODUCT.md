# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary users:** The owner and a small personal circle using the tool on both desktop browsers and mobile phones (LAN/Android/iOS) to search for ebooks and download them directly to their local device.
- **Job to be done:** Search Z-Library by title, author, or ISBN, quickly verify the right edition/format (with book cover preview), download it reliably to the current device, and keep the shared Z-Library account pool healthy in the background with minimal maintenance.

## Product Purpose

Provide a self-hosted, standalone Z-Library web workstation (`:8090`, `ebook-zweb`) that turns Z-Library search, cover preview, local/ingest downloading, shared account-pool supervision, and GitHub-backed frontend updates into a fast, zero-friction single-page tool.

Success means:
- Opening the page lands directly on search with zero clutter; finding and downloading a book takes only a few taps on desktop or mobile.
- Shared public accounts that hit 0 daily quota or expire are automatically pruned and replaced via the warm standby pool without manual intervention.
- Frontend updates pushed to the user's GitHub repository can be checked and applied in one click from the web UI.

## Positioning

Unlike multi-service ebook portals or raw CLI tools, this workstation isolates Z-Library acquisition into a single focused web page backed by an automated two-tier (Active + Warm Standby) shared-pool supervisor, a container-side cover proxy that works across proxies/LAN devices, and built-in GitHub web asset hot-updating with rollback.

## Operating Context

- **Runtime:** Standalone Docker container (`ebook-zweb`, `docker-compose.zweb.yml` or `docker compose up -d zweb`) running FastAPI + SQLite WAL (`data/zlib-home/state.db`) + `zlib` CLI v0.0.16 on a Windows 11 host (often behind Clash TUN with IPv4/IPv6 Fake-IP).
- **Devices:** Desktop browser (`http://127.0.0.1:8090/`) and mobile browsers (Android/MuMu/iOS on narrow viewports).
- **Update ritual:** User pushes frontend updates to their own GitHub repository and checks/applies them directly from the web UI (`自动检查更新` + centered update confirmation dialog).

## Capabilities and Constraints

- **Confirmed capabilities:**
  - Book search by title/author/ISBN with format filter chips (`EPUB`, `PDF`, `MOBI`, `AZW3`, `TXT`), pagination, `/` keyboard shortcut, and local recent search history.
  - Lazy-loaded book cover thumbnails proxied via `/api/cover` (SSRF-guarded, Clash TUN IPv4/IPv6 Fake-IP compatible, 24h cached) with format-badge fallback.
  - Local device download (`⬇ 下载到本机`, turning into a direct `⬇ 保存文件` button once ready to prevent mobile browser download blocking) and optional ingest-folder delivery (`仅入库`), plus on-demand Transfer Center popover (`下载队列` / `已下文件`).
  - Unified slide-over admin drawer (`账号池与系统设置`) housing the 4-metric pool telemetry strip (Active pool ≥10, Warm Standby pool default 5 with `<10ms` instant promotion, total daily quota, 60s watchdog), active slot table, collapsible Live Console, policy editor, proxy/Clash controls, GitHub frontend auto-update settings + centered update confirmation modal, and domain/CLI diagnostics.
- **Hard constraints:**
  - Standalone single-page search workstation + slide-over management drawer — **no portal navigation (`:8888`), no multi-page top tab bar, and no redundant CWA library links**.
  - Zero-build native HTML, CSS, and ES Modules (`zweb/static/`) with **no external CDNs** and **no frontend build step**; all 67 existing backend/API tests and `/api/*` contracts must remain intact.
  - Simplified Chinese UI throughout; responsive on both desktop and mobile (`390px` width without horizontal overflow).

## Brand Commitments

- **Product name:** `Z-Library 工作台`
- **Binding visual constraint:** Do not use yellow/amber as a primary or brand accent color (the user explicitly rejected yellow tones).
- **Theme support:** Both dark and light themes persisted in `localStorage` (`ebook_stack_theme`).

## Evidence on Hand

- Live local instance running at `http://127.0.0.1:8090/` backed by real SQLite pool state (10–11 active accounts, 5+ standby accounts, real Z-Library search & `/api/cover` responses).
- Source files: `zweb/static/index.html`, `zweb/static/css/tokens.css`, `zweb/static/css/workstation.css`, `zweb/static/js/{api,main,search-dl,pool,network,ui-update}.js`.
- Verified backend test suite: `tests/` (67 passing tests).

## Product Principles

1. **Search owns the stage:** Book discovery and download occupy the entire primary viewport; administration, pool health, and settings stay one click away in a single drawer.
2. **Quiet reliability over noisy dashboards:** Pool supervision, standby promotion, and quota pruning run silently in the background and surface only concise telemetry unless the user opens the console.
3. **Desktop precision, mobile comfort:** Every control—especially topbar actions, book cards, transfer popover, and file saving—must work cleanly one-handed on narrow mobile screens without clipping or horizontal scroll.
4. **Zero-friction self-hosted maintenance:** Zero build tooling, zero external CDN dependencies, and one-click GitHub frontend updates with automatic rollback safety.
