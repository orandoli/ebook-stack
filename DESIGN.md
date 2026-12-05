---
name: Z-Library 工作台
description: A search-first personal reading instrument in Apple Studio dark graphite and light porcelain with WCAG AA verified Apple Blue accents.
colors:
  apple-accent: "#0071e3"
  apple-hover: "#005bb8"
  apple-text-dark: "#4da3ff"
  apple-text-light: "#0062c4"
  dark-canvas: "#111214"
  dark-surface: "#1c1d20"
  dark-elevated: "#222327"
  dark-control: "#282a2f"
  light-canvas: "#f2f2f5"
  light-surface: "#ffffff"
  light-control: "#e6e7ec"
  ink-on-dark: "#f5f5f7"
  muted-dark: "#a1a1a6"
  ink-on-light: "#1d1d1f"
  muted-light: "#525257"
  emerald-ok: "#30d158"
  emerald-ok-light: "#1e7e34"
  sky-notice: "#38bdf8"
  sky-notice-light: "#0369a1"
  rose-danger: "#fb7185"
  rose-danger-light: "#be123c"
typography:
  display:
    fontFamily: '"SF Pro Display", -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif'
    fontSize: "34px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  headline:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "18px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  title:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "14.5px"
    fontWeight: 660
    lineHeight: 1.38
    letterSpacing: "-0.01em"
  body:
    fontFamily: '"SF Pro Text", -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif'
    fontFeatureSettings: '"tnum"'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "0em"
  label:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.02em"
  mono:
    fontFamily: 'ui-monospace, SFMono-Regular, "Cascadia Code", Menlo, Consolas, monospace'
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.6
    letterSpacing: "0em"
rounded:
  xs: "5px"
  sm: "7px"
  md: "9px"
  lg: "16px"
  xl: "16px"
  modal: "18px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "10px"
  md: "14px"
  lg: "18px"
  xl: "22px"
components:
  button-primary:
    backgroundColor: "{colors.apple-accent}"
    textColor: "#ffffff"
    rounded: "{rounded.pill}"
    padding: "8px 18px"
  button-primary-hover:
    backgroundColor: "{colors.apple-hover}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink-on-dark}"
    rounded: "{rounded.md}"
    padding: "8px 15px"
  topbar-button:
    backgroundColor: "{colors.dark-control}"
    textColor: "{colors.ink-on-dark}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 11px"
  chip-active:
    backgroundColor: "rgba(0, 113, 227, 0.16)"
    textColor: "{colors.apple-text-dark}"
    rounded: "{rounded.pill}"
    padding: "5px 13px"
  card-surface:
    backgroundColor: "{colors.dark-surface}"
    textColor: "{colors.ink-on-dark}"
    border: "1px solid rgba(255,255,255,0.09)"
    shadow: "none"
    rounded: "{rounded.lg}"
    padding: "16px 18px"
  search-bar:
    backgroundColor: "{colors.dark-surface}"
    textColor: "{colors.ink-on-dark}"
    rounded: "{rounded.pill}"
    padding: "6px 6px 6px 18px"
  admin-status-pill:
    backgroundColor: "liquid-glass"
    textColor: "{colors.ink-on-dark}"
    rounded: "{rounded.pill}"
    padding: "5px 14px"
---

# Design System: Z-Library 工作台

## Overview

**Creative North Star: "The Quiet Reading Instrument"**

Z-Library 工作台 is a focused, single-page personal reading and book-acquisition instrument built for daily use across desktop and mobile browsers. Like a well-machined optical tool in a quiet study, the interface steps back so book titles, cover art, and a single immediate download action own the screen. Operational complexity—shared account-pool health, warm standby slots, proxy routing, diagnostics, and GitHub frontend updates—lives quietly behind a single topbar trigger in a 3-tab slide-over drawer.

Visual hierarchy relies on disciplined tonal stepping and delicate 1px hairline borders rather than drop shadows on resting cards. Dark mode (`Graphite Canvas`) and light mode (`Porcelain Canvas`) maintain identical structural rhythm, WCAG AA verified contrast (`>= 4.5:1`), tabular numerals for quotas and counts, and a single restrained Apple Blue accent. Yellow and amber accents are explicitly excluded from the palette.

**Key Characteristics:**
- Search-first single canvas that expands cleanly from a centered Spotlight stage into a full-width two-column book cover grid.
- Cool neutral tonal architecture (`Graphite` dark / `Porcelain` light) paired with one disciplined WCAG AA Apple Blue voice (`#0071e3` fill / `#4da3ff` text on dark / `#0062c4` text on light).
- Signature opening morph: the Spotlight search capsule animates Line -> Squircle -> Capsule as the idle stage resolves, mirroring Apple Studio's fluid geometry.
- Pure tonal layering on resting surfaces; soft elevation shadows reserved strictly for the command search bar, floating transfer popover, drawer, modals, and toasts.
- Zero-build native CSS custom properties with zero external CDN dependencies, uniform 2px monochrome SVG iconography, and responsive touch ergonomics down to 390px viewports.

## Colors

A cool, low-glare neutral foundation anchored by a single Apple Blue accent and cool semantic signals, with zero yellow or amber tones.

### Primary
- **Apple Blue** (`#0071e3` fill, `4.7:1` with `#ffffff` ink; hover `#005bb8`, `6.4:1`): Primary action CTAs (`搜索`, `下载到本机`, `一键采集入池`, `立即下载并更新`), toggle switches, and solid accents.
- **Apple Blue Text** (`#4da3ff` dark / `#0062c4` light): Active format chips, active drawer tabs, focus rings, brand icon stroke, split-CTA select ink, and update indicator dot (`>= 4.5:1` on all containers).

### Neutral
- **Graphite Canvas / Porcelain Canvas** (`#111214` dark / `#f2f2f5` light): Application backdrop with a subtle top radial Apple Blue wash (`rgba(0, 113, 227, 0.10)` dark / `0.06` light).
- **Dark Surface / Light Surface** (`#1c1d20` dark / `#ffffff` light): Primary card, book tile, and command search bar surfaces.
- **Elevated Surface** (`#222327` dark / `#ffffff` light): Hover cards, modals, and floating transfer popover.
- **Control Surface** (`#282a2f` dark / `#e6e7ec` light): Topbar buttons, track fills, secondary pill backgrounds, and cancel controls.
- **Ink / Muted** (`#f5f5f7` / `#a1a1a6` dark; `#1d1d1f` / `#525257` light): Typographic hierarchy guaranteed `>= 4.5:1` across every canvas and surface.

### Semantic
- **Emerald OK** (`#30d158` dark / `#1e7e34` light): Live account status dots, healthy quota bars, EPUB badges, `保存文件` ready state, and `NEW` version tags.
- **Sky Notice** (`#38bdf8` dark / `#0369a1` light): Warnings, in-progress states, TXT format tags, and non-destructive attention pills (replaces yellow/amber).
- **Rose Danger** (`#fb7185` dark / `#be123c` light): Errors, depleted 0-quota bars, 2-step delete confirmation states (`确认移除?` / `确认删除?`), and PDF badges.

### Named Rules
**The One Voice Rule.** Apple Blue (`--acc` / `--acc-text`) is reserved strictly for active selections, focus states, and the single primary action per cluster—never decorative fills or secondary labels.
**The Zero-Yellow Rule.** Avoid yellow, gold, or amber across accents, warning pills, and format badges; use Sky Notice (`#38bdf8` / `#0369a1`) for warnings and Apple Blue for highlights.

## Typography

**Display Font:** `"SF Pro Display", -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif`
**Body Font:** `"SF Pro Text", -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif`
**Label/Mono Font:** `ui-monospace, SFMono-Regular, "Cascadia Code", Menlo, Consolas, monospace`

**Character:** SF Pro Display with tight `-0.025em` tracking appears once on the idle search headline (no eyebrow above it); all operational controls, book metadata, and telemetry stay in crisp SF Pro Text with `font-variant-numeric: tabular-nums` so numbers never jitter.

### Hierarchy
- **Display** (`700`, `34–44px` desktop / `28px` mobile, `1.2`, `-0.025em`): Idle Spotlight headline (`检索你的下一本书`).
- **Headline** (`700`, `18px`, `1.3`): Modal titles and centered dialog headers.
- **Title** (`660`, `14.5px`, `1.38`): Book card titles (2-line clamp), brand wordmark, and card headers.
- **Body** (`400`, `14px`, `1.55`): General prose, descriptions, and table cells.
- **Label** (`600`, `11.5px–12.5px`, `1.4`): Table column headers, telemetry labels, chips, and compact controls (minimum legible badge floor `11px`).
- **Mono** (`500`, `11.5px–12px`, `1.6`): Live Console logs, domains, version SHAs, format badges, and `<kbd>` hints.

## Layout

Single-shell sticky 56px topbar (`grid-template-columns: auto 1fr`) above a centered `1240px` max-width canvas (`padding: 20px 22px 56px`).

- **Idle Search Stage (`#view-search.is-idle`):** Vertically centered `680px` column (`min-height: calc(100vh - 150px)`) with zero auxiliary boxes and zero vertical scrollbar on `1280×800`.
- **Active Search Grid:** Compact full-width search bar with inline clear button above a 2-column `.book-grid` (`gap: 14px`), collapsing to 1 column at `<= 900px`.
- **4-Tab Slide-Over Admin Drawer:** Right-anchored `min(1040px, 96vw)` full-height sheet (`100vw` at `<= 780px`), segmented cleanly into 4 tabs (`账号池` / `策略与代理` / `更新与诊断` / `书籍管理`) visible on both desktop and mobile with full `role="tablist"` keyboard navigation and dialog focus trapping, gated behind role checks and announced by the admin-only Liquid Glass status pill.
- **Mobile (`<= 780px` / `<= 560px`):** Brand text hides at `<= 560px` (preserving `aria-label`); touch targets expand to `38–40px+`; book cards stay horizontal with `54×78px` covers and strict `min-width: 0; overflow: hidden`; Transfer Center switches to a `fixed` full-width sheet (`left: 12px; right: 12px; top: 62px`).

## Elevation & Depth

Tonal layering is the primary depth mechanism: base canvas (`--bg`), resting cards (`--surface`), and interactive controls (`--surface-2`) separate cleanly via 1px hairline borders (`rgba(255,255,255,0.09)` dark / `rgba(29,29,31,0.10)` light). Resting cards carry **zero drop shadow**; hover lifts with elevation shadow plus a subtle diagonal sheen sweep; soft shadows are reserved strictly for elevated overlays and the focal Spotlight search capsule.

### Shadow Vocabulary
- **Floating Surface (`--shadow-lg`):** `0 18px 48px -16px rgba(0, 0, 0, .75)` (light: `0 18px 44px -16px rgba(15, 23, 42, .18)`) — applied strictly to the Transfer popover, slide-over Admin Drawer, update/login modals, and toasts.
- **Command Search Bar:** `0 12px 32px -18px rgba(0, 0, 0, .48)` resting, expanding with `0 0 0 4px var(--acc-soft)` on `:focus-within`.

### Named Rules
**The Tonal-First Rule.** Do not stack drop shadows on resting cards, tables, telemetry strips, or nested setting rows—use surface stepping and 1px hairline borders instead.

## Shapes

Consistent rounded-rectangle geometry strictly on the Apple Studio radius scale:
- Micro badges & `<kbd>`: `5px` (`--rounded-xs`)
- Small buttons, cover thumbnails, rail/drawer tabs: `7px` (`--rounded-sm`)
- Standard buttons, topbar controls, inputs, split CTA, toasts: `9px` (`--rounded-md`)
- Book tiles, surface cards, telemetry tiles, Transfer popover, Live Console: `16px` (`--rounded-lg`)
- Spotlight search bar & import modal: `16px` resting (`--rounded-xl`), morphing to full capsule on idle stage entry (Line -> Squircle -> Capsule)
- Centered update dialog (`upd-modal`): `18px` (`--rounded-modal`)
- Spotlight capsule, primary buttons, format chips, Liquid Glass status pills, toggle switches: full pill (`999px`)

## Components

### Buttons
- **Shape:** Full pill (`999px`) for primary buttons; `9px` rounded rectangle for standard & topbar `32px` height controls, `7px` small.
- **Primary:** Solid Apple Blue (`#0071e3`) with `#ffffff` ink (`4.7:1`), darkening cleanly to `#005bb8` (`6.4:1`) on hover.
- **Success (Ready State):** Solid Emerald (`#1e7e34` / `#30d158` on dark) with `#ffffff` ink used for `保存文件` once a download completes.
- **Ghost:** Transparent fill, 1px `--line` border, `--txt` ink; shifts to `--surface-2` + `--line-strong` on hover.
- **Destructive Guard:** 2-step inline `confirmInline()` state (`.btn-confirm-del`, Rose tint, 3-second auto-reset) on all delete actions—no native `window.confirm()`.

### Chips
- **Style:** Pill (`999px`), `5px 13px`, `--surface` background with 1px `--line` border and `aria-pressed`.
- **State:** Active chip switches to `--acc-soft` fill, `--acc-text` ink (`>= 4.5:1`), and `--acc-bd` border (`640` weight).

### Cards / Containers
- **Corner Style:** `16px` radius, pure tonal `--surface` fill + 1px `--line` stroke (zero resting drop shadow; hover elevation + sheen).
- **Book Card (Signature Component):** Horizontal flexbox (`gap: 14px`, `padding: 14px`) pairing a `68×98px` (`54×78px` mobile) proxied cover thumbnail with a bottom-right `11px` frosted format badge, 2-line clamped title, sanitized single-line author, cleaned metadata row (valid year > 0, clamped publisher, single primary ISBN), and a single focused `下载到本机` CTA (spinner + inline `取消` while fetching, Emerald `保存文件` when ready).

### Inputs / Fields
- **Style:** Recessed `--inset` background, 1px `--line` stroke, `9px` radius (`padding: 8px 12px`), themed `caret-color` and `::selection`.
- **Spotlight Search Capsule (Signature Component):** Full-pill `999px` container housing a borderless input, left search icon, conditional inline clear SVG button (`#btnClearQuery`), `/` `<kbd>` cue, and flush-right `40px` pill primary search button. On page open it performs the Line -> Squircle -> Capsule morph animation (respects `prefers-reduced-motion`).
- **Liquid Glass Status Pill (Admin-Only):** Frosted translucent pill (`backdrop-filter: blur(20px) saturate(1.4)`, hairline inner highlight) showing pool status and the 4-tab drawer entry; hidden for non-admin roles.
- **Focus:** Universal `:focus-visible` ring (`2px solid var(--acc-text)`, `outline-offset: 2px`) across all buttons, tabs, switches, and inputs.

### Navigation & Overlays
- **Topbar:** Sticky `56px` frosted bar (`backdrop-filter: blur(16px)`). Left: brand mark + title (`aria-label` preserved when text hides at `<= 560px`). Right: uniform `32px` height / `9px` radius controls—unified `[● Online · Quota | ⚙ 设置]` drawer trigger (with optional update dot), `[⬇ 传输]` popover trigger (badge shown only when active jobs > 0), hairline divider, and flash-free theme toggle.
- **Dialogs:** Centered `396px` update confirmation modal (`upd-modal`, clean horizontal `.upd-modal-head` without decorative icon tiles) and `520px` manual import modal (`modal-box`), layered above the 4-tab slide-over drawer (`z-index: 230` over `160`) with stacked focus trapping, opener focus restoration, and single-layer `Escape` dismissal.

## Do's and Don'ts

### Do:
- **Do** keep all topbar controls aligned to uniform `32px` height (desktop) / `38px` (mobile) and `9px` radius.
- **Do** enforce `confirmInline()` 2-step inline confirmation on every destructive delete action.
- **Do** apply `min-width: 0; max-width: 100%; overflow: hidden` to flex/grid card items so long titles or strings never overflow `390px` viewports.
- **Do** use uniform 2px monochrome inline SVGs for icons and `tabular-nums` (`.num`) on all quotas and counts.
- **Do** preserve zero-build native HTML/CSS/ES Modules with zero external CDN requests and respect `prefers-reduced-motion`.

### Don't:
- **Don't** introduce yellow, gold, or amber accents anywhere in the interface (confirmed user rejection).
- **Don't** place eyebrows above headings, decorative icon tiles above modal titles, emoji icons inside UI chrome, or `> 1px` accent `border-left` stripes.
- **Don't** wrap the primary search input inside an extra outer bordered card or add secondary `仅入库` buttons back onto book cards.
- **Don't** restore multi-page top navigation tabs, portal links, or permanently docked sidebars onto the main search canvas.
