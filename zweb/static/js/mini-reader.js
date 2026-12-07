/* ebook-stack v2.7.0 · 迷你窗摸鱼阅读 — QQ-style desktop Mini Window stealth reader */
import { api, showToast, esc } from "./api.js";

/* ------------------------------------------------------------------ */
/* Icons — crisp 2px monochrome inline SVG, zero emoji                  */
/* ------------------------------------------------------------------ */
const SVG_ATTRS = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';

function icon(paths, size = 16) {
  return `<svg width="${size}" height="${size}" ${SVG_ATTRS}>${paths}</svg>`;
}

const ICONS = {
  back: '<polyline points="15 18 9 12 15 6"/>',
  forward: '<polyline points="9 6 15 12 9 18"/>',
  eye: '<path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="2.6"/>',
  sliders: '<line x1="4" y1="8" x2="20" y2="8"/><line x1="4" y1="16" x2="20" y2="16"/><circle cx="9" cy="8" r="2.1"/><circle cx="15" cy="16" r="2.1"/>',
  pin: '<path d="M12 3l4 4-1.2 1.2 3.2 3.2-2 2-3.2-3.2L11 12l-2-2 1.8-1.8L7.6 5 12 3Z"/><line x1="8" y1="16" x2="4" y2="20"/>',
  minus: '<line x1="6" y1="12" x2="18" y2="12"/>',
  close: '<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/>',
  drop: '<rect x="4" y="6" width="40" height="48" rx="8"/><line x1="34" y1="12" x2="34" y2="12.01"/><line x1="39" y1="12" x2="39" y2="12.01"/><line x1="44" y1="12" x2="44" y2="12.01"/><line x1="24" y1="24" x2="24" y2="38"/><line x1="17" y1="31" x2="31" y2="31"/>',
  continue: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5v-15Z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20v5H6.5A2.5 2.5 0 0 1 4 18.5Z"/><polyline points="10 9 13 11 10 13"/>',
  shelf: '<path d="M4 4h4v16H4z"/><path d="M9 4h4v16H9z"/><path d="M14.5 5.2l3.8-1 3.4 14.6-3.8 1z"/>',
  memo: '<rect x="5" y="3" width="14" height="18" rx="3"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="9" y1="12" x2="15" y2="12"/><line x1="9" y1="16" x2="13" y2="16"/>',
};

/* ------------------------------------------------------------------ */
/* Constants & persisted state                                          */
/* ------------------------------------------------------------------ */
const LS_GEOM = "ebook_mini_geom_v1";
const LS_SET = "ebook_mini_settings_v1";
const LS_MEMO = "ebook_mini_memo_v1";
const LS_LAST = "ebook_mini_last_v1";

const DEFAULT_SETTINGS = {
  alpha: 90,
  autoFade: true,
  idleAlpha: 18,
  fontPx: 15,
  lineHeight: 1.78,
  skin: "auto",
  pureFoot: false,
  edgePopupMode: false,
};

const MIN_W = 200, MIN_H = 120;
const SNAP_PX = 16;
function clientVW(win = window) { return (win.document && win.document.documentElement && win.document.documentElement.clientWidth) || win.innerWidth; }
const maxWinW = () => Math.max(360, clientVW() - 16);
const maxWinH = () => Math.max(260, window.innerHeight - 16);

function loadJSON(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return Object.assign({}, fallback, JSON.parse(raw));
  } catch { return fallback; }
}

function saveJSON(key, val) {
  try { localStorage.setItem(key, JSON.stringify(val)); } catch { /* ignore */ }
}

/* ------------------------------------------------------------------ */
/* Module state                                                         */
/* ------------------------------------------------------------------ */
const S = {
  mounted: false,
  callbacks: {},
  settings: loadJSON(LS_SET, DEFAULT_SETTINGS),
  win: null, pill: null,
  viewStack: ["home"],
  view: "home",           // home | reader | memo
  book: null,            // meta of the loaded book
  chapterIdx: 0,
  chapterCache: new Map(),
  pendingScrollRatio: null,
  tocOpen: false,
  pipWin: null,          // Document PiP window
  popupWin: null,        // fallback popup window
  preferInPage: false,
  unpinDocking: false,
  dockEdge: "",
  isDraggingOrResizing: false,
  edgeCollapseTimer: 0,
  saveTimer: 0,
  lastSavedKey: "",
};

/* ------------------------------------------------------------------ */
/* Mount                                                                */
/* ------------------------------------------------------------------ */
export function initMiniReader(callbacks = {}) {
  S.callbacks = callbacks || {};
  if (S.mounted) return S.win;
  S.mounted = true;

  const root = document.getElementById("miniReaderRoot") || document.body;

  /* Restore pill */
  const pill = document.createElement("button");
  pill.id = "miniRestorePill";
  pill.className = "mini-restore-pill hide";
  pill.type = "button";
  pill.textContent = "迷你窗 · Ctrl+Alt+E";
  pill.addEventListener("click", () => {
    if (hasExternalWin()) {
      try { (S.pipWin || S.popupWin).focus(); } catch { /* ignore */ }
      return;
    }
    S.pill.textContent = "迷你窗 · Ctrl+Alt+E";
    showWin();
  });
  root.appendChild(pill);
  S.pill = pill;

  /* Window */
  const win = document.createElement("section");
  win.id = "miniReaderWin";
  win.className = "mini-win hide";
  win.setAttribute("data-mini-view", "home");
  win.setAttribute("role", "dialog");
  win.setAttribute("aria-label", "迷你窗阅读");
  win.innerHTML = buildShellHTML();
  root.appendChild(win);
  S.win = win;

  applyGeometry();
  applySettings();
  bindTopbar();
  bindViews();
  bindDragResize();
  bindDnD();
  bindAutoFade();
  bindKeyboard(window);
  bindGlobalShortcut(window);
  bindUnloadFlush();

  return win;
}

function buildShellHTML() {
  return `
    <header class="mini-topbar" id="miniTopbar">
      <button class="mini-nav-btn" id="miniBtnBack" type="button" title="返回迷你窗主页" aria-label="返回迷你窗主页">${icon(ICONS.back)}</button>
      <button class="mini-nav-btn" id="miniBtnForward" type="button" title="回到当前阅读" aria-label="回到当前阅读" disabled>${icon(ICONS.forward)}</button>
      <div class="mini-drag-zone" id="miniDragZone" title="双击切换便签伪装"><span class="mini-drag-title" id="miniDragTitle">工作便签</span></div>
      <button class="mini-ctl-btn" id="miniBtnPrivacy" type="button" title="透明度与防窥隐身" aria-label="透明度与防窥隐身">${icon(ICONS.eye)}</button>
      <button class="mini-ctl-btn" id="miniBtnSettings" type="button" title="排版与外观设置" aria-label="排版与外观设置">${icon(ICONS.sliders)}</button>
      <button class="mini-ctl-btn" id="miniBtnPin" type="button" title="置顶悬浮小窗 (跨软件画中画)" aria-label="置顶悬浮小窗" aria-pressed="false">${icon(ICONS.pin)}</button>
      <button class="mini-ctl-btn" id="miniBtnMin" type="button" title="收起迷你窗 (Ctrl+Alt+E)" aria-label="收起迷你窗">${icon(ICONS.minus)}</button>
      <button class="mini-ctl-btn" id="miniBtnClose" type="button" title="关闭迷你窗" aria-label="关闭迷你窗">${icon(ICONS.close)}</button>
    </header>
    <div class="mini-body" id="miniBody">

      <div class="mini-view" id="miniViewHome">
        <div class="mini-drop-frame">
          <div class="mini-hotkey-hint">Ctrl + Alt + E 打开或隐藏</div>
          <span class="mini-drop-icon"><svg width="44" height="56" ${SVG_ATTRS.replace('viewBox="0 0 24 24"', 'viewBox="0 0 48 60"')}>${ICONS.drop}</svg></span>
          <h2 class="mini-home-title">拖拽图书到迷你窗</h2>
          <p class="mini-home-sub">帮你守护阅读隐私</p>
          <div class="mini-divider"><span>或添加以下内容</span></div>
          <div class="mini-tile-grid">
            <button class="mini-tile" id="miniTileContinue" type="button">${icon(ICONS.continue)}<span>继续阅读</span></button>
            <button class="mini-tile" id="miniTileBooks" type="button">${icon(ICONS.shelf)}<span>小说书架</span></button>
            <button class="mini-tile" id="miniTileMemo" type="button">${icon(ICONS.memo)}<span>工作便签</span></button>
          </div>
        </div>
        <div class="mini-picker-pane hide" id="miniBookPickerPane">
          <div class="mini-picker-head">
            <button class="mini-back-link" id="miniPickerBack" type="button">‹ 返回</button>
            <input class="mini-search-input" id="miniPickerSearch" type="search" placeholder="搜索书名…" aria-label="搜索书名">
          </div>
          <div class="mini-book-list" id="miniBookList"></div>
        </div>
      </div>

      <div class="mini-view hide" id="miniViewReader">
        <div class="mini-reader-scroll" id="miniReaderScroll"></div>
        <div class="mini-reader-foot" id="miniReaderFoot">
          <button class="mini-foot-btn is-toc" id="miniBtnToc" type="button" title="章节目录">第 1 章 · 0%</button>
          <span class="mini-foot-spacer"></span>
          <button class="mini-foot-btn" id="miniBtnPrevCh" type="button">上章</button>
          <button class="mini-foot-btn" id="miniBtnNextCh" type="button">下章</button>
          <button class="mini-foot-btn" id="miniBtnCamo" type="button" title="秒切便签伪装 (Alt+W)">便签</button>
          <button class="mini-foot-btn" id="miniBtnExpand" type="button" title="在完整阅读器中打开">大屏 ↗</button>
        </div>
        <div class="mini-toc-pane hide" id="miniTocPane">
          <div class="mini-picker-head">
            <button class="mini-back-link" id="miniTocClose" type="button">‹ 收起目录</button>
            <input class="mini-search-input" id="miniTocSearch" type="search" placeholder="搜索章节…" aria-label="搜索章节">
            <button class="mini-btn" id="miniTocLocate" type="button">定位当前</button>
          </div>
          <div class="mini-toc-list" id="miniTocList"></div>
        </div>
      </div>

      <div class="mini-view hide" id="miniViewMemo">
        <div class="mini-memo-wrap">
          <textarea class="mini-memo-input" id="miniMemoInput" aria-label="工作便签" spellcheck="false"></textarea>
          <button class="mini-memo-back" id="miniMemoBack" type="button">返回阅读 (Alt+W)</button>
        </div>
      </div>

      <div class="mini-popover hide" id="miniPopPrivacy" role="group" aria-label="透明度与防窥">
        <div class="mini-pop-label">窗口透明度</div>
        <div class="mini-pop-row">
          <input type="range" id="miniAlphaRange" min="25" max="100" step="1" value="90" aria-label="窗口透明度">
          <output id="miniAlphaVal">90%</output>
        </div>
        <div class="mini-pop-row">
          <label for="miniAutoFadeToggle">鼠标移开自动变淡</label>
          <button class="mini-switch" id="miniAutoFadeToggle" role="switch" aria-checked="true" aria-label="鼠标移开自动变淡"></button>
        </div>
        <div class="mini-pop-row">
          <input type="range" id="miniIdleAlphaRange" min="5" max="70" step="1" value="18" aria-label="移开后透明度">
          <output id="miniIdleAlphaVal">18%</output>
        </div>
        <div class="mini-pop-row">
          <label for="miniEdgePopupToggle">桌面贴边伸缩窗模式</label>
          <button class="mini-switch" id="miniEdgePopupToggle" type="button" role="switch" aria-checked="false" aria-label="桌面贴边伸缩窗模式"></button>
        </div>
        <div class="mini-hotkey-row">Ctrl + Alt + E 打开/隐藏<br>Alt + W 秒切便签伪装</div>
      </div>

      <div class="mini-popover hide" id="miniPopSettings" role="group" aria-label="排版与外观">
        <div class="mini-pop-label">字号</div>
        <div class="mini-font-ctl">
          <button class="mini-btn" id="miniFontDec" type="button">小</button>
          <output id="miniFontVal">15px</output>
          <button class="mini-btn" id="miniFontInc" type="button">大</button>
        </div>
        <div class="mini-pop-label">行距</div>
        <div class="mini-seg" id="miniSpacingSeg" data-mini-spacing>
          <button type="button" data-v="1.55" aria-pressed="false">紧凑</button>
          <button type="button" data-v="1.78" aria-pressed="true">适中</button>
          <button type="button" data-v="2.0" aria-pressed="false">舒展</button>
        </div>
        <div class="mini-pop-label">皮肤</div>
        <div class="mini-seg" id="miniSkinSeg" data-mini-skin-seg>
          <button type="button" data-mini-skin="auto" aria-pressed="true">跟随</button>
          <button type="button" data-mini-skin="light" aria-pressed="false">浅透</button>
          <button type="button" data-mini-skin="dark" aria-pressed="false">暗透</button>
          <button type="button" data-mini-skin="stealth" aria-pressed="false">纯隐</button>
        </div>
        <div class="mini-pop-row">
          <label for="miniPureFootToggle">隐藏底部章节栏</label>
          <button class="mini-switch" id="miniPureFootToggle" role="switch" aria-checked="false" aria-label="隐藏底部章节栏"></button>
        </div>
      </div>

      <div class="mini-rz mini-rz-n" data-rz="n"></div>
      <div class="mini-rz mini-rz-s" data-rz="s"></div>
      <div class="mini-rz mini-rz-w" data-rz="w"></div>
      <div class="mini-rz mini-rz-e" data-rz="e"></div>
      <div class="mini-rz mini-rz-nw" data-rz="nw"></div>
      <div class="mini-rz mini-rz-ne" data-rz="ne"></div>
      <div class="mini-rz mini-rz-sw" data-rz="sw"></div>
      <div class="mini-resize-grip" id="miniResizeGrip" data-rz="se" title="拖拽调整大小">
        <svg width="10" height="10" ${SVG_ATTRS}><path d="M18 18 L10 10"/><path d="M18 12 L14 8"/></svg>
      </div>
      <div class="mini-edge-bar" id="miniEdgeBar" aria-hidden="true"><span></span></div>
    </div>`;
}

/* ------------------------------------------------------------------ */
/* Settings & geometry                                                  */
/* ------------------------------------------------------------------ */
function applySettings() {
  const s = S.settings;
  S.win.style.setProperty("--mini-win-opacity", String(s.alpha / 100));
  S.win.style.setProperty("--mini-font-size", s.fontPx + "px");
  S.win.style.setProperty("--mini-line-height", String(s.lineHeight));
  if (s.skin === "auto") S.win.removeAttribute("data-mini-skin");
  else S.win.setAttribute("data-mini-skin", s.skin);
  S.win.classList.toggle("is-purefoot", !!s.pureFoot);

  const set = (id, v) => { const el = S.win.querySelector("#" + id); if (el) el.textContent = v; };
  set("miniAlphaVal", s.alpha + "%");
  set("miniIdleAlphaVal", s.idleAlpha + "%");
  set("miniFontVal", s.fontPx + "px");
  const range = (id, v) => { const el = S.win.querySelector("#" + id); if (el) el.value = v; };
  range("miniAlphaRange", s.alpha);
  range("miniIdleAlphaRange", s.idleAlpha);
  const sw = (id, on) => { const el = S.win.querySelector("#" + id); if (el) el.setAttribute("aria-checked", String(!!on)); };
  sw("miniAutoFadeToggle", s.autoFade);
  sw("miniPureFootToggle", s.pureFoot);
  sw("miniEdgePopupToggle", s.edgePopupMode);
  S.win.querySelectorAll("[data-mini-spacing] button").forEach((b) => {
    b.setAttribute("aria-pressed", String(Math.abs(parseFloat(b.dataset.v) - s.lineHeight) < 0.001));
  });
  S.win.querySelectorAll("[data-mini-skin-seg] button").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.miniSkin === s.skin));
  });
}

function persistSettings() { saveJSON(LS_SET, S.settings); }

function applyGeometry() {
  const g = loadJSON(LS_GEOM, null);
  const w = Math.min(maxWinW(), Math.max(MIN_W, (g && g.w) || 340));
  const h = Math.min(maxWinH(), Math.max(MIN_H, (g && g.h) || 480));
  S.win.classList.toggle("is-compact", h < 210 || w < 260);
  S.dockEdge = (g && g.dockEdge) || "";
  setDockEdgeAttr(S.dockEdge);
  const vw = clientVW();
  let x = Math.max(12, Math.min(Math.max(12, vw - w - 12), (g && g.x != null) ? g.x : (vw - w - 24)));
  let y = Math.max(12, Math.min(Math.max(12, window.innerHeight - h - 12), (g && g.y != null) ? g.y : (window.innerHeight - h - 24)));
  if (S.dockEdge === "top") y = 0;
  else if (S.dockEdge === "left") x = 0;
  else if (S.dockEdge === "right") x = Math.max(0, clientVW() - w);
  S.win.style.width = w + "px";
  S.win.style.height = h + "px";
  S.win.style.left = x + "px";
  S.win.style.top = y + "px";
  S.win.style.right = "auto";
  S.win.style.bottom = "auto";
}

function persistGeometry() {
  saveJSON(LS_GEOM, {
    x: parseInt(S.win.style.left, 10) || 0,
    y: parseInt(S.win.style.top, 10) || 0,
    w: S.win.offsetWidth,
    h: S.win.offsetHeight,
    dockEdge: S.dockEdge,
  });
}

function setDockEdgeAttr(edge) {
  if (edge) {
    S.win.setAttribute("data-dock-edge", edge);
  } else {
    S.win.removeAttribute("data-dock-edge");
    S.win.classList.remove("is-edge-collapsed");
  }
}

/* ------------------------------------------------------------------ */
/* Top bar wiring                                                       */
/* ------------------------------------------------------------------ */
function bindTopbar() {
  const q = (id) => S.win.querySelector("#" + id);

  q("miniBtnBack").addEventListener("click", () => navigateBack());
  q("miniBtnForward").addEventListener("click", () => navigateForward());
  q("miniBtnMin").addEventListener("click", () => minimizeWin());
  q("miniBtnClose").addEventListener("click", () => closeMiniReader());
  q("miniBtnPin").addEventListener("click", () => togglePin());
  q("miniBtnPrivacy").addEventListener("click", () => togglePopover("miniPopPrivacy"));
  q("miniBtnSettings").addEventListener("click", () => togglePopover("miniPopSettings"));
  q("miniEdgePopupToggle").addEventListener("click", () => {
    S.settings.edgePopupMode = !S.settings.edgePopupMode;
    persistSettings();
    applySettings();
    if (hasExternalWin()) showToast("已切换窗口模式，重新弹出独立小窗即可生效");
  });

  const dz = q("miniDragZone");
  dz.addEventListener("dblclick", () => toggleMemoCamo());

  /* Privacy controls */
  q("miniAlphaRange").addEventListener("input", (e) => {
    S.settings.alpha = parseInt(e.target.value, 10);
    applySettings(); persistSettings();
  });
  q("miniAutoFadeToggle").addEventListener("click", (e) => {
    S.settings.autoFade = e.currentTarget.getAttribute("aria-checked") !== "true";
    applySettings(); persistSettings();
  });
  q("miniIdleAlphaRange").addEventListener("input", (e) => {
    S.settings.idleAlpha = parseInt(e.target.value, 10);
    applySettings(); persistSettings();
  });

  /* Settings controls */
  const stepFont = (d) => {
    S.settings.fontPx = Math.min(22, Math.max(12, S.settings.fontPx + d));
    applySettings(); persistSettings();
  };
  q("miniFontDec").addEventListener("click", () => stepFont(-1));
  q("miniFontInc").addEventListener("click", () => stepFont(1));
  q("miniSpacingSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-v]");
    if (!b) return;
    S.settings.lineHeight = parseFloat(b.dataset.v);
    applySettings(); persistSettings();
  });
  q("miniSkinSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-mini-skin]");
    if (!b) return;
    S.settings.skin = b.dataset.miniSkin;
    applySettings(); persistSettings();
  });
  q("miniPureFootToggle").addEventListener("click", (e) => {
    S.settings.pureFoot = e.currentTarget.getAttribute("aria-checked") !== "true";
    applySettings(); persistSettings();
  });

  /* Close popovers on outside click */
  document.addEventListener("pointerdown", (e) => {
    if (!S.win) return;
    if (S.win.querySelector(".mini-popover:not(.hide)") && !e.target.closest(".mini-popover, #miniBtnPrivacy, #miniBtnSettings")) {
      closePopovers();
    }
  });
}

function togglePopover(id) {
  const pop = S.win.querySelector("#" + id);
  const others = ["miniPopPrivacy", "miniPopSettings"].filter((x) => x !== id);
  others.forEach((x) => S.win.querySelector("#" + x).classList.add("hide"));
  pop.classList.toggle("hide");
}

function closePopovers() {
  S.win.querySelectorAll(".mini-popover").forEach((p) => p.classList.add("hide"));
}

/* ------------------------------------------------------------------ */
/* Views                                                                */
/* ------------------------------------------------------------------ */
function setView(view, opts = {}) {
  const prev = S.view;
  if (!opts.noHistory && prev !== view) S.viewStack.push(view);
  if (S.viewStack.length > 24) S.viewStack.shift();
  S.view = view;
  S.win.setAttribute("data-mini-view", view);
  const show = (id, on) => S.win.querySelector("#" + id).classList.toggle("hide", !on);
  show("miniViewHome", view === "home");
  show("miniViewReader", view === "reader");
  show("miniViewMemo", view === "memo");
  closePopovers();
  updateNavButtons();
  if (view === "reader") {
    S.tocOpen = false;
    S.win.querySelector("#miniTocPane").classList.add("hide");
  }
}

function updateNavButtons() {
  const back = S.win.querySelector("#miniBtnBack");
  const fwd = S.win.querySelector("#miniBtnForward");
  const canBack = S.view !== "home" || S.viewStack.length > 1 || !S.win.querySelector("#miniBookPickerPane").classList.contains("hide");
  back.disabled = !canBack;
  let canFwd = false;
  if (S.view === "home" && S.book) canFwd = true;
  fwd.disabled = !canFwd;
}

function navigateBack() {
  const picker = S.win.querySelector("#miniBookPickerPane");
  if (S.view === "home" && !picker.classList.contains("hide")) {
    picker.classList.add("hide");
    updateNavButtons();
    return;
  }
  if (S.view === "reader") flushProgress();
  setView("home");
}

function navigateForward() {
  if (S.book) { setView("reader"); return; }
}

function bindViews() {
  S.win.querySelector("#miniTileContinue").addEventListener("click", () => continueReading());
  S.win.querySelector("#miniTileBooks").addEventListener("click", () => openBookPicker());
  S.win.querySelector("#miniTileMemo").addEventListener("click", () => setView("memo"));
  S.win.querySelector("#miniPickerBack").addEventListener("click", () => navigateBack());
  S.win.querySelector("#miniPickerSearch").addEventListener("input", renderBookPicker);
  S.win.querySelector("#miniBtnToc").addEventListener("click", toggleToc);
  S.win.querySelector("#miniTocClose").addEventListener("click", toggleToc);
  S.win.querySelector("#miniTocSearch").addEventListener("input", () => renderToc());
  S.win.querySelector("#miniTocLocate").addEventListener("click", () => {
    if (!S.book) return;
    loadChapter(S.chapterIdx, { scrollRatio: 0, force: true });
    S.win.querySelector("#miniTocSearch").value = "";
    renderToc();
  });
  S.win.querySelector("#miniBtnPrevCh").addEventListener("click", () => stepChapter(-1));
  S.win.querySelector("#miniBtnNextCh").addEventListener("click", () => stepChapter(1));
  S.win.querySelector("#miniBtnCamo").addEventListener("click", () => toggleMemoCamo());
  S.win.querySelector("#miniBtnExpand").addEventListener("click", expandToFullReader);
  S.win.querySelector("#miniMemoBack").addEventListener("click", () => toggleMemoCamo());

  const memo = S.win.querySelector("#miniMemoInput");
  memo.value = localStorage.getItem(LS_MEMO) ||
    "- 核对接口字段与返回状态码\n- 整理本周进度同步纪要\n- 跟进线上日志回归验证";
  memo.addEventListener("input", () => {
    try { localStorage.setItem(LS_MEMO, memo.value); } catch { /* ignore */ }
  });

  const scroll = S.win.querySelector("#miniReaderScroll");
  let raf = 0;
  scroll.addEventListener("scroll", () => {
    if (raf) return;
    raf = requestAnimationFrame(() => {
      raf = 0;
      updateFootProgress();
      scheduleProgressSave();
    });
  });
}

function toggleMemoCamo() {
  if (S.view === "memo") {
    setView(S.book ? "reader" : "home", { noHistory: true });
  } else {
    if (S.view === "reader") flushProgress();
    setView("memo", { noHistory: true });
  }
}

/* ------------------------------------------------------------------ */
/* Book picker & continue reading                                       */
/* ------------------------------------------------------------------ */
async function fetchBookList() {
  const data = await api("/api/library/books");
  const list = Array.isArray(data) ? data : (data.books || data.items || []);
  return list.filter((b) => !b.isPdf && !/\.pdf$/i.test(b.ext || "") &&
    String(b.ext || "").toLowerCase() !== "pdf" && b.renderMode !== "pdf");
}

async function continueReading() {
  const last = loadJSON(LS_LAST, null);
  if (last && last.bookId) {
    const ok = await openMiniBook(last.bookId, { silentNotFound: true });
    if (ok) return;
  }
  try {
    const books = await fetchBookList();
    if (!books.length) { showToast("书架暂无可阅读的小说", "warn"); return; }
    const updatedAt = (b) => Number((b.progress && b.progress.updatedAt) || b.updatedAt || b.addedAt) || 0;
    books.sort((a, b) => updatedAt(b) - updatedAt(a));
    const b = books[0];
    await openMiniBook(b.id);
  } catch {
    showToast("读取书架失败", "warn");
  }
}

let pickerBooks = null;

async function openBookPicker() {
  const pane = S.win.querySelector("#miniBookPickerPane");
  pane.classList.remove("hide");
  const list = S.win.querySelector("#miniBookList");
  list.innerHTML = '<div class="mini-empty-note">加载中…</div>';
  updateNavButtons();
  try {
    pickerBooks = await fetchBookList();
  } catch {
    pickerBooks = [];
  }
  renderBookPicker();
}

function renderBookPicker() {
  const q = (S.win.querySelector("#miniPickerSearch").value || "").trim().toLowerCase();
  const list = S.win.querySelector("#miniBookList");
  const books = (pickerBooks || []).filter((b) => !q || String(b.title || "").toLowerCase().includes(q));
  if (!books.length) {
    list.innerHTML = '<div class="mini-empty-note">没有匹配的书籍</div>';
    return;
  }
  list.innerHTML = "";
  for (const b of books) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "mini-book-item";
    const bp = b.progress || {};
    const pct = Math.max(0, Math.min(100, Math.round(Number(bp.percent != null ? bp.percent : b.percent) || 0)));
    const chTitle = bp.chapterTitle || b.chapterTitle || "";
    const sub = [b.author || "", chTitle ? "读到 " + chTitle : "", pct + "%"].filter(Boolean).join(" · ");
    btn.innerHTML = "<strong></strong><span></span>";
    btn.querySelector("strong").textContent = b.title || "未命名";
    btn.querySelector("span").textContent = sub;
    // No explicit chapterIdx: openMiniBook falls back to the server-saved progress
    // (chapterIdx + scrollRatio) so reading resumes at the exact position.
    btn.addEventListener("click", () => openMiniBook(b.id));
    list.appendChild(btn);
  }
}

/* ------------------------------------------------------------------ */
/* Open book & chapters                                                 */
/* ------------------------------------------------------------------ */
export async function openMiniReader(opts = {}) {
  initMiniReader(S.callbacks);
  showWin();
  if (!opts.inPageOnly && !S.preferInPage && !hasExternalWin()) {
    await popOutToDesktop({ silentFallback: !!opts.silentFallback });
  }
  if (opts.bookId) {
    await openMiniBook(opts.bookId, opts);
  } else if (!S.book) {
    setView("home", { noHistory: true });
  }
}

export async function openMiniBook(bookId, opts = {}) {
  showWin();
  try {
    // Flush the previously loaded book's progress BEFORE replacing S.book,
    // so the old chapter/scroll is never saved under the new book's id.
    flushProgress();
    const meta = await api("/api/reader/books/" + encodeURIComponent(bookId) + "/meta");
    if (!meta || meta.ok === false || (!meta.book && !Array.isArray(meta.toc) && !Array.isArray(meta.chapters))) {
      if (localStorage.getItem(LS_LAST)) {
        try { localStorage.removeItem(LS_LAST); } catch {}
      }
      if (opts && opts.silentNotFound) return false;
      showToast((meta && meta.detail) || "打开图书失败", "warn");
      setView("home");
      return false;
    }
    const bookObj = (meta && meta.book) ? meta.book : (meta || {});
    const chapters = Array.isArray(meta && meta.toc) ? meta.toc : (Array.isArray(meta && meta.chapters) ? meta.chapters : []);
    S.book = { ...bookObj, id: bookObj.id || (meta && meta.id) || bookId, renderMode: (meta && meta.renderMode) || bookObj.renderMode || "", chapters };
    S.chapterCache.clear();
    S.lastSavedKey = "";
    S.skipNextChapterFlush = true;
    if (S.book.renderMode === "pdf" || /\.pdf$/i.test(S.book.ext || "") || String(S.book.ext || "").toLowerCase() === "pdf") {
      renderPdfNotice();
      setView("reader");
      return true;
    }
    const prog = (bookObj && bookObj.progress) || (meta && meta.progress) || {};
    const rawIdx = opts.chapterIdx != null ? opts.chapterIdx : prog.chapterIdx;
    const rawRatio = opts.scrollRatio != null ? opts.scrollRatio : prog.scrollRatio;
    const idx = Math.max(0, Math.min(Math.max(0, chapters.length - 1), Math.round(Number(rawIdx) || 0)));
    await loadChapter(idx, { scrollRatio: Math.min(1, Math.max(0, Number(rawRatio) || 0)) });
    setView("reader");
    return true;
  } catch {
    showToast("打开图书失败", "warn");
    setView("home");
    return false;
  }
}

async function loadChapter(idx, opts = {}) {
  if (!S.book) return;
  const chapters = S.book.chapters || [];
  idx = Math.max(0, Math.min(Math.max(0, chapters.length - 1), idx));
  const scroll = S.win.querySelector("#miniReaderScroll");
  if (!opts.force) {
    // flush previous chapter progress before switching (never right after a book switch,
    // because S.chapterIdx/scrollRatio still belong to the previously loaded chapter DOM)
    if (idx !== S.chapterIdx && !S.skipNextChapterFlush) flushProgress();
  }
  S.skipNextChapterFlush = false;
  S.chapterIdx = idx;
  S.pendingScrollRatio = opts.scrollRatio != null ? opts.scrollRatio : 0;

  const key = S.book.id + ":" + idx;
  let ch = S.chapterCache.get(key);
  if (!ch) {
    scroll.innerHTML = '<div class="mini-empty-note">加载中…</div>';
    try {
      ch = await api("/api/reader/books/" + encodeURIComponent(S.book.id) + "/chapter/" + idx);
    } catch {
      scroll.innerHTML = '<div class="mini-empty-note">章节加载失败</div>';
      return;
    }
    if (S.chapterCache.size >= 6) {
      const first = S.chapterCache.keys().next().value;
      S.chapterCache.delete(first);
    }
    S.chapterCache.set(key, ch);
  }

  const title = ch.title || (chapters[idx] && chapters[idx].title) || ("第 " + (idx + 1) + " 章");
  const hasPrev = idx > 0;
  const hasNext = idx < chapters.length - 1;
  scroll.innerHTML =
    '<h3 class="mini-ch-title"></h3>' +
    '<div class="mini-prose"></div>' +
    '<div class="mini-ch-nav">' +
    '<button class="mini-btn" id="miniChPrev" type="button"' + (hasPrev ? "" : " disabled") + '>← 上一章</button>' +
    '<button class="mini-btn" id="miniChNext" type="button"' + (hasNext ? "" : " disabled") + '>下一章 →</button>' +
    "</div>";
  scroll.querySelector(".mini-ch-title").textContent = title;
  const prose = scroll.querySelector(".mini-prose");
  if (ch.html) prose.innerHTML = String(ch.html);
  else if (Array.isArray(ch.paragraphs)) prose.innerHTML = ch.paragraphs.map((p) => "<p>" + esc(p) + "</p>").join("");
  else prose.innerHTML = "<p>" + esc(ch.text || "") + "</p>";

  scroll.querySelector("#miniChPrev").addEventListener("click", () => stepChapter(-1));
  scroll.querySelector("#miniChNext").addEventListener("click", () => stepChapter(1));

  /* restore scroll ratio after layout */
  requestAnimationFrame(() => {
    const max = Math.max(0, scroll.scrollHeight - scroll.clientHeight);
    scroll.scrollTop = Math.round(max * currentScrollRatio());
    S.pendingScrollRatio = null;
    updateFootProgress();
    flushProgress(false);
  });

  updateFoot(idx, title);
  renderToc();

  /* prefetch next chapter */
  if (idx + 1 < chapters.length && !S.chapterCache.has(S.book.id + ":" + (idx + 1))) {
    api("/api/reader/books/" + encodeURIComponent(S.book.id) + "/chapter/" + (idx + 1))
      .then((next) => {
        if (S.chapterCache.size >= 6) S.chapterCache.delete(S.chapterCache.keys().next().value);
        S.chapterCache.set(S.book.id + ":" + (idx + 1), next);
      })
      .catch(() => {});
  }
}

function stepChapter(dir) {
  const chapters = (S.book && S.book.chapters) || [];
  const next = S.chapterIdx + dir;
  if (next < 0 || next >= chapters.length) return;
  loadChapter(next);
}

function updateFoot(idx, title) {
  const chapters = (S.book && S.book.chapters) || [];
  const tocBtn = S.win.querySelector("#miniBtnToc");
  tocBtn.textContent = "第 " + (idx + 1) + " 章";
  tocBtn.title = title;
  const prev = S.win.querySelector("#miniBtnPrevCh");
  const next = S.win.querySelector("#miniBtnNextCh");
  if (prev) prev.disabled = idx <= 0;
  if (next) next.disabled = idx >= chapters.length - 1;
}

function currentScrollRatio() {
  if (S.pendingScrollRatio != null) {
    return Math.min(1, Math.max(0, Number(S.pendingScrollRatio) || 0));
  }
  const scroll = S.win.querySelector("#miniReaderScroll");
  if (!scroll) return 0;
  const max = scroll.scrollHeight - scroll.clientHeight;
  if (max <= 0) return 0;
  return Math.min(1, Math.max(0, scroll.scrollTop / max));
}

function updateFootProgress() {
  const tocBtn = S.win.querySelector("#miniBtnToc");
  const chapters = (S.book && S.book.chapters) || [];
  const ratio = currentScrollRatio();
  const overall = chapters.length ? ((S.chapterIdx + ratio) / chapters.length) * 100 : 0;
  tocBtn.textContent = "第 " + (S.chapterIdx + 1) + " 章 · " + Math.round(overall) + "%";
}

/* ---------------- PDF notice ---------------- */
function renderPdfNotice() {
  const scroll = S.win.querySelector("#miniReaderScroll");
  scroll.innerHTML =
    '<div class="mini-pdf-notice"><p>PDF 文档不适合在迷你窗内阅读。</p>' +
    '<button class="mini-btn is-primary" id="miniPdfOpen" type="button">大屏打开 PDF ↗</button></div>';
  scroll.querySelector("#miniPdfOpen").addEventListener("click", expandToFullReader);
}

/* ---------------- Mini-TOC ---------------- */
function toggleToc() {
  if (!S.book) return;
  S.tocOpen = !S.tocOpen;
  const pane = S.win.querySelector("#miniTocPane");
  pane.classList.toggle("hide", !S.tocOpen);
  if (S.tocOpen) {
    renderToc();
    S.win.querySelector("#miniTocSearch").focus();
  }
}

function renderToc() {
  const chapters = (S.book && S.book.chapters) || [];
  const q = (S.win.querySelector("#miniTocSearch").value || "").trim().toLowerCase();
  const list = S.win.querySelector("#miniTocList");
  list.innerHTML = "";
  const frag = document.createDocumentFragment();
  chapters.forEach((c, i) => {
    const t = String((c && c.title) || ("第 " + (i + 1) + " 章"));
    if (q && !t.toLowerCase().includes(q)) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "mini-toc-item" + (i === S.chapterIdx ? " is-current" : "");
    btn.textContent = t;
    btn.addEventListener("click", () => {
      S.tocOpen = false;
      S.win.querySelector("#miniTocPane").classList.add("hide");
      loadChapter(i, { scrollRatio: 0 });
    });
    frag.appendChild(btn);
  });
  list.appendChild(frag);
  const cur = list.querySelector(".is-current");
  if (cur) cur.scrollIntoView({ block: "center" });
}

/* ------------------------------------------------------------------ */
/* Progress sync                                                        */
/* ------------------------------------------------------------------ */
function scheduleProgressSave(immediate) {
  if (immediate) { flushProgress(); return; }
  if (S.saveTimer) return;
  S.saveTimer = setTimeout(() => { S.saveTimer = 0; flushProgress(); }, 2500);
}

function progressPayload() {
  const chapters = (S.book && S.book.chapters) || [];
  const ratio = currentScrollRatio();
  const title = (chapters[S.chapterIdx] && chapters[S.chapterIdx].title) || "";
  const percent = chapters.length ? ((S.chapterIdx + ratio) / chapters.length) * 100 : 0;
  return { chapterIdx: S.chapterIdx, chapterTitle: title, scrollRatio: ratio, percent };
}

function flushProgress(useBeacon = false) {
  if (S.saveTimer) { clearTimeout(S.saveTimer); S.saveTimer = 0; }
  if (!S.book || !S.book.id) return;
  const payload = progressPayload();
  const key = payload.chapterIdx + ":" + payload.scrollRatio.toFixed(3);
  if (key === S.lastSavedKey) return;
  S.lastSavedKey = key;
  saveJSON(LS_LAST, { bookId: S.book.id, chapterIdx: payload.chapterIdx, scrollRatio: payload.scrollRatio });
  const url = "/api/reader/books/" + encodeURIComponent(S.book.id) + "/progress";
  const viaBeacon = useBeacon === true || (useBeacon && typeof useBeacon === "object" && "type" in useBeacon);
  if (viaBeacon && navigator.sendBeacon) {
    navigator.sendBeacon(url, new Blob([JSON.stringify(payload)], { type: "application/json" }));
  } else {
    api(url, payload).then((res) => {
      if (res && res.ok && typeof S.callbacks.onProgressSaved === "function") S.callbacks.onProgressSaved();
    }).catch(() => {});
  }
}

function clampVisibleGeometry() {
  if (S.win && !S.win.classList.contains("hide") && !S.pipWin) applyGeometry();
}

function bindUnloadFlush() {
  window.addEventListener("pagehide", flushProgress);
  window.addEventListener("beforeunload", flushProgress);
  window.addEventListener("resize", clampVisibleGeometry);
}

/* ------------------------------------------------------------------ */
/* Handoff to full reader                                               */
/* ------------------------------------------------------------------ */
function expandToFullReader() {
  flushProgress();
  if (typeof S.callbacks.onOpenFullReader === "function" && S.book) {
    S.callbacks.onOpenFullReader({
      bookId: S.book.id,
      chapterIdx: S.chapterIdx,
      scrollRatio: currentScrollRatio(),
    });
  }
  closeMiniReader();
}

/* ------------------------------------------------------------------ */
/* Dragging & resizing                                                  */
/* ------------------------------------------------------------------ */
function bindDragResize() {
  const topbar = S.win.querySelector("#miniTopbar");
  const host = () => (S.pipWin && !S.pipWin.closed ? S.pipWin : (S.popupWin && !S.popupWin.closed ? S.popupWin : window));

  topbar.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    if (e.target.closest("button, input, .mini-popover")) return;
    try { topbar.setPointerCapture(e.pointerId); } catch { /* ignore */ }
    const win = host();
    const startX = e.clientX, startY = e.clientY;
    const origX = S.win.offsetLeft, origY = S.win.offsetTop;
    S.win.style.transition = "none";
    S.isDraggingOrResizing = true;
    const onMove = (ev) => {
      const vw = clientVW(win), vh = win.innerHeight;
      const w = S.win.offsetWidth, h = S.win.offsetHeight;
      let x = origX + (ev.clientX - startX);
      let y = origY + (ev.clientY - startY);
      x = Math.max(0, Math.min(vw - w, x));
      y = Math.max(0, Math.min(vh - 38, y));
      S.win.style.left = x + "px";
      S.win.style.top = y + "px";
      S.win.classList.remove("is-edge-collapsed");
      const preview = y <= SNAP_PX ? "top" : (x <= SNAP_PX ? "left" : (x + w >= vw - SNAP_PX ? "right" : ""));
      if (preview) S.win.setAttribute("data-snap-preview", preview);
      else S.win.removeAttribute("data-snap-preview");
    };
    const onUp = () => {
      S.isDraggingOrResizing = false;
      S.win.style.transition = "";
      win.removeEventListener("pointermove", onMove);
      win.removeEventListener("pointerup", onUp);
      S.win.removeAttribute("data-snap-preview");
      const x = S.win.offsetLeft, y = S.win.offsetTop, w = S.win.offsetWidth, vw = clientVW(win);
      if (y <= SNAP_PX) {
        S.dockEdge = "top";
        S.win.style.top = "0px";
      } else if (x <= SNAP_PX) {
        S.dockEdge = "left";
        S.win.style.left = "0px";
      } else if (x + w >= vw - SNAP_PX) {
        S.dockEdge = "right";
        S.win.style.left = Math.max(0, vw - w) + "px";
      } else {
        S.dockEdge = "";
      }
      setDockEdgeAttr(S.dockEdge);
      persistGeometry();
    };
    win.addEventListener("pointermove", onMove);
    win.addEventListener("pointerup", onUp);
  });

  S.win.querySelectorAll("[data-rz]").forEach((el) => {
    el.addEventListener("pointerdown", (e) => {
      if (e.button && e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      try { el.setPointerCapture(e.pointerId); } catch { /* ignore */ }
      const win = host();
      const rect = S.win.getBoundingClientRect();
      const startX = e.clientX, startY = e.clientY;
      const dir = el.getAttribute("data-rz") || "se";
      S.win.style.transition = "none";
      S.isDraggingOrResizing = true;
      const onMove = (ev) => {
        let newLeft = rect.left;
        let newTop = rect.top;
        let newW = rect.width;
        let newH = rect.height;
        if (dir.includes("e")) {
          newW = Math.max(MIN_W, Math.min(clientVW() - rect.left - 4, rect.width + (ev.clientX - startX)));
        }
        if (dir.includes("w")) {
          const rightEdge = rect.right;
          newW = Math.max(MIN_W, Math.min(rightEdge - 4, rect.width - (ev.clientX - startX)));
          newLeft = rightEdge - newW;
        }
        if (dir.includes("s")) {
          newH = Math.max(MIN_H, Math.min(window.innerHeight - rect.top - 4, rect.height + (ev.clientY - startY)));
        }
        if (dir.includes("n")) {
          const bottomEdge = rect.bottom;
          newH = Math.max(MIN_H, Math.min(bottomEdge - 4, rect.height - (ev.clientY - startY)));
          newTop = Math.max(0, bottomEdge - newH);
          newH = bottomEdge - newTop;
        }
        S.win.style.left = newLeft + "px";
        S.win.style.top = newTop + "px";
        S.win.style.width = newW + "px";
        S.win.style.height = newH + "px";
        S.win.style.right = "auto";
        S.win.style.bottom = "auto";
        S.win.classList.toggle("is-compact", newH < 210 || newW < 260);
      };
      const onUp = () => {
        S.isDraggingOrResizing = false;
        S.win.style.transition = "";
        win.removeEventListener("pointermove", onMove);
        win.removeEventListener("pointerup", onUp);
        win.removeEventListener("pointercancel", onUp);
        if (S.dockEdge === "top") {
          S.win.style.top = "0px";
        } else if (S.dockEdge === "left") {
          S.win.style.left = "0px";
        } else if (S.dockEdge === "right") {
          S.win.style.left = Math.max(0, clientVW() - S.win.offsetWidth) + "px";
        }
        persistGeometry();
      };
      win.addEventListener("pointermove", onMove);
      win.addEventListener("pointerup", onUp);
      win.addEventListener("pointercancel", onUp);
    });
  });
}

/* ------------------------------------------------------------------ */
/* Drag & drop from book cards                                          */
/* ------------------------------------------------------------------ */
function bindDnD() {
  S.win.addEventListener("dragover", (e) => {
    e.preventDefault();
    S.win.classList.add("is-dragover");
  });
  S.win.addEventListener("dragleave", () => S.win.classList.remove("is-dragover"));
  S.win.addEventListener("drop", (e) => {
    e.preventDefault();
    S.win.classList.remove("is-dragover");
    const id = e.dataTransfer.getData("text/x-ebook-id") || e.dataTransfer.getData("text/plain");
    if (id) openMiniBook(String(id).trim());
    else showToast("无法识别拖入的图书", "warn");
  });
}

/* ------------------------------------------------------------------ */
/* Auto-fade (mouse-leave dimming)                                      */
/* ------------------------------------------------------------------ */
function bindAutoFade() {
  const setOpacity = (v) => S.win.style.setProperty("--mini-win-opacity", String(v));
  const expandFromEdge = () => {
    clearTimeout(S.edgeCollapseTimer);
    S.edgeCollapseTimer = 0;
    S.win.classList.remove("is-edge-collapsed");
    setOpacity(S.settings.alpha / 100);
  };
  S.win.addEventListener("pointerleave", () => {
    if (S.isDraggingOrResizing) return;
    const ae = (S.pipWin && S.pipWin.document.activeElement) || document.activeElement;
    if (ae && S.win.contains(ae) && /^(INPUT|TEXTAREA)$/.test(ae.tagName) && ae.type !== "range") return;
    if (S.win.querySelector(".mini-popover:not(.hide)")) return;
    if (S.dockEdge && !S.win.classList.contains("is-pip-hosted")) {
      clearTimeout(S.edgeCollapseTimer);
      S.edgeCollapseTimer = setTimeout(() => {
        S.edgeCollapseTimer = 0;
        S.win.classList.add("is-edge-collapsed");
      }, 180);
      return;
    }
    if (S.settings.autoFade) setOpacity(S.settings.idleAlpha / 100);
  });
  S.win.addEventListener("pointerenter", expandFromEdge);
  S.win.addEventListener("focusin", expandFromEdge);
}

/* ------------------------------------------------------------------ */
/* Show / hide / toggle                                                 */
/* ------------------------------------------------------------------ */
function showWin() {
  S.win.classList.remove("hide");
  S.pill.classList.add("hide");
  if (!S.pipWin) applyGeometry();
}

function minimizeWin() {
  flushProgress();
  S.win.classList.add("hide");
  S.pill.classList.remove("hide");
}

export function toggleMiniReader() {
  initMiniReader(S.callbacks);
  if (hasExternalWin()) { closeMiniReader(); return; }
  if (!S.win.classList.contains("hide")) { minimizeWin(); return; }
  showWin();
  if (!S.preferInPage) popOutToDesktop({ silentFallback: false });
}

export function closeMiniReader() {
  flushProgress();
  if (S.pipWin && !S.pipWin.closed) { try { S.pipWin.close(); } catch { /* ignore */ } }
  if (S.popupWin && !S.popupWin.closed) { try { S.popupWin.close(); } catch { /* ignore */ } }
  dockBackToMainPage();
  S.win.classList.add("hide");
  S.pill.classList.add("hide");
}

export function isMiniReaderOpen() {
  return !!S.win && !S.win.classList.contains("hide");
}

/* ------------------------------------------------------------------ */
/* Always-on-Top pin (Document PiP / popup fallback)                    */
/* ------------------------------------------------------------------ */
function hasExternalWin() {
  return Boolean((S.pipWin && !S.pipWin.closed) || (S.popupWin && !S.popupWin.closed));
}

function handleExternalWinClosed() {
  if (!S.win || !S.win.classList.contains("is-pip-hosted")) return;
  if (S.unpinDocking) {
    S.unpinDocking = false;
    dockBackToMainPage();
    S.pill.textContent = "迷你窗 · Ctrl+Alt+E";
    showWin();
    return;
  }
  // User closed the OS desktop window with the native × button.
  flushProgress();
  dockBackToMainPage();
  S.pill.textContent = "迷你窗 · Ctrl+Alt+E";
  S.win.classList.add("hide");
  S.pill.classList.add("hide");
}

async function popOutToDesktop(opts = {}) {
  if (hasExternalWin()) {
    try { (S.pipWin || S.popupWin).focus(); } catch { /* ignore */ }
    return true;
  }
  const g = loadJSON(LS_GEOM, null);
  const curW = Math.max(MIN_W, Math.round((g && g.w) || S.win.offsetWidth || 340));
  const curH = Math.max(MIN_H, Math.round((g && g.h) || S.win.offsetHeight || 480));
  const theme = document.documentElement.getAttribute("data-theme") || "dark";
  const btn = S.win.querySelector("#miniBtnPin");
  let extWin = null;
  if (!S.settings.edgePopupMode && "documentPictureInPicture" in window) {
    try {
      extWin = await window.documentPictureInPicture.requestWindow({ width: curW, height: curH });
      S.pipWin = extWin;
    } catch { extWin = null; }
  }
  if (!extWin) {
    extWin = window.open("", "ebook_mini_pip",
      "popup=yes,resizable=yes,width=" + curW + ",height=" + curH +
      ",left=" + Math.max(20, ((window.screen && window.screen.availWidth) || 1440) - curW - 40) +
      ",top=" + Math.max(40, ((window.screen && window.screen.availHeight) || 900) - curH - 80));
    S.popupWin = extWin;
  }
  if (!extWin) {
    applyGeometry();
    if (btn) {
      btn.setAttribute("aria-pressed", "false");
      btn.setAttribute("title", "弹出独立桌面悬浮窗（可拖到桌面任意位置）");
    }
    if (!opts.silentFallback) {
      showToast("当前内置预览限制外部窗口，用系统 Chrome / Edge 打开即可脱离网页在桌面任意位置悬浮", "warn");
    }
    return false;
  }
  if (extWin === S.popupWin) {
    extWin.document.open();
    extWin.document.write(
      "<!DOCTYPE html><html data-theme=\"" + esc(theme) + "\"><head><meta charset=\"utf-8\"><title>便签</title></head><body class=\"mini-pip-body\"></body></html>"
    );
    extWin.document.close();
  } else {
    extWin.document.documentElement.setAttribute("data-theme", theme);
  }
  copyStylesInto(extWin.document);
  extWin.document.title = "便签";
  extWin.document.body.className = "mini-pip-body";
  S.win.classList.add("is-pip-hosted");
  extWin.document.body.appendChild(S.win);
  if (btn) {
    btn.setAttribute("aria-pressed", "true");
    btn.setAttribute("title", "收回网页内嵌小窗");
  }
  bindKeyboard(extWin);
  bindGlobalShortcut(extWin);
  S.pill.textContent = "迷你窗已在桌面独立悬浮 · 点击定位";
  S.pill.classList.remove("hide");
  const edgeState = { collapsed: false, box: null, timer: 0 };
  if (extWin === S.popupWin) bindPopupMonitorEdgeSnap(extWin, edgeState);
  let rzTimer = 0;
  extWin.addEventListener("resize", () => {
    clearTimeout(rzTimer);
    if (edgeState.collapsed) return;
    rzTimer = setTimeout(() => {
      saveJSON(LS_GEOM, {
        ...(loadJSON(LS_GEOM, {}) || {}),
        w: Math.max(MIN_W, extWin.innerWidth),
        h: Math.max(MIN_H, extWin.innerHeight),
      });
      S.win.classList.toggle("is-compact", extWin.innerHeight < 210 || extWin.innerWidth < 260);
    }, 120);
  });
  extWin.document.addEventListener("dragover", (e) => e.preventDefault());
  extWin.document.addEventListener("drop", (e) => {
    e.preventDefault();
    const id = e.dataTransfer && (e.dataTransfer.getData("text/x-ebook-id") || e.dataTransfer.getData("text/plain"));
    if (id) openMiniBook(String(id).trim());
  });
  extWin.addEventListener("pagehide", handleExternalWinClosed);
  extWin.addEventListener("beforeunload", handleExternalWinClosed);
  return true;
}

/* ------------------------------------------------------------------ */
/* Popup window monitor-edge auto-collapse & hover dropdown             */
/* ------------------------------------------------------------------ */
function bindPopupMonitorEdgeSnap(extWin, st) {
  const hasOpenPop = () => !!S.win.querySelector(".mini-popover:not(.hide)");
  const inputFocused = () => {
    const ae = extWin.document.activeElement;
    return !!(ae && S.win.contains(ae) && /^(INPUT|TEXTAREA)$/.test(ae.tagName) && ae.type !== "range");
  };
  extWin.document.addEventListener("mouseleave", () => {
    if (st.collapsed || hasOpenPop() || inputFocused()) return;
    clearTimeout(st.timer);
    st.timer = setTimeout(() => {
      st.timer = 0;
      if (st.collapsed || hasOpenPop() || inputFocused()) return;
      const availTop = (extWin.screen && extWin.screen.availTop) || 0;
      const availLeft = (extWin.screen && extWin.screen.availLeft) || 0;
      const availW = (extWin.screen && extWin.screen.availWidth) || extWin.screen.width || 1920;
      st.box = { x: extWin.screenX, y: extWin.screenY, w: extWin.outerWidth, h: extWin.outerHeight, edge: "" };
      if (extWin.screenY <= availTop + 20) {
        st.box.edge = "top";
        st.collapsed = true;
        S.win.classList.add("is-compact");
        try { extWin.resizeTo(st.box.w, 48); extWin.moveTo(st.box.x, availTop); } catch { /* ignore */ }
      } else if (extWin.screenX <= availLeft + 20 || extWin.screenX + extWin.outerWidth >= availLeft + availW - 20) {
        st.box.edge = extWin.screenX <= availLeft + 20 ? "left" : "right";
        st.collapsed = true;
        try {
          extWin.resizeTo(120, st.box.h);
          extWin.moveTo(st.box.edge === "left" ? availLeft : (availLeft + availW - 120), st.box.y);
        } catch { /* ignore */ }
      } else {
        st.box = null;
      }
    }, 220);
  });
  const expand = () => {
    clearTimeout(st.timer);
    st.timer = 0;
    if (st.collapsed && st.box) {
      st.collapsed = false;
      S.win.classList.toggle("is-compact", st.box.h < 210 || st.box.w < 260);
      try { extWin.moveTo(st.box.x, st.box.y); extWin.resizeTo(st.box.w, st.box.h); } catch { /* ignore */ }
    }
  };
  extWin.document.addEventListener("mouseenter", expand);
  extWin.document.addEventListener("pointerenter", expand);
}

async function togglePin() {
  if (hasExternalWin()) {
    S.preferInPage = true;
    S.unpinDocking = true;
    try { (S.pipWin || S.popupWin).close(); } catch { /* ignore */ }
    return;
  }
  S.preferInPage = false;
  await popOutToDesktop({ silentFallback: false });
}

function copyStylesInto(doc) {
  document.querySelectorAll('link[rel="stylesheet"]').forEach((link) => {
    const clone = doc.createElement("link");
    clone.rel = "stylesheet";
    clone.href = link.href;
    doc.head.appendChild(clone);
  });
}

function dockBackToMainPage() {
  const root = document.getElementById("miniReaderRoot") || document.body;
  S.win.classList.remove("is-pip-hosted");
  root.appendChild(S.win);
  const btn = S.win.querySelector("#miniBtnPin");
  if (btn) btn.setAttribute("aria-pressed", "false");
  S.pipWin = null;
  S.popupWin = null;
}

/* ------------------------------------------------------------------ */
/* Keyboard shortcuts                                                   */
/* ------------------------------------------------------------------ */
function bindGlobalShortcut(target) {
  target.addEventListener("keydown", (e) => {
    if (e.ctrlKey && e.altKey && (e.key === "e" || e.key === "E")) {
      e.preventDefault();
      toggleMiniReader();
    }
  });
}

function bindKeyboard(target) {
  target.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey) return;
    const active = target.document.activeElement;
    if (active && /^(INPUT|TEXTAREA)$/.test(active.tagName)) return;
    if (!isMiniReaderOpen()) return;
    const inPip = target !== window;

    if (e.altKey && (e.key === "w" || e.key === "W")) {
      e.preventDefault();
      toggleMemoCamo();
      return;
    }
    if (S.view !== "reader") return;

    const scroll = S.win.querySelector("#miniReaderScroll");
    const step = () => Math.max(40, Math.round(scroll.clientHeight * 0.82));
    if (e.key === "ArrowDown" || e.key === "PageDown" || e.key === " ") {
      e.preventDefault();
      const atBottom = scroll.scrollTop + scroll.clientHeight >= scroll.scrollHeight - 4;
      if (atBottom && (e.key === " " || e.key === "PageDown")) { stepChapter(1); return; }
      scroll.scrollBy({ top: step(), behavior: "smooth" });
      return;
    }
    if (e.key === "ArrowUp" || e.key === "PageUp") {
      e.preventDefault();
      scroll.scrollBy({ top: -step(), behavior: "smooth" });
      return;
    }
    if (e.key === "[" || e.key === "ArrowLeft") {
      e.preventDefault();
      stepChapter(-1);
      return;
    }
    if (e.key === "]" || e.key === "ArrowRight") {
      e.preventDefault();
      stepChapter(1);
      return;
    }
    if (e.key === "Escape") {
      if (S.tocOpen) { toggleToc(); return; }
      closePopovers();
      return;
    }
    void inPip;
  });
}
