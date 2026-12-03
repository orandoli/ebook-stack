import {
  $,
  api,
  apiDelete,
  apiUpload,
  appState,
  esc,
  fmt,
  fmtTime,
  showToast,
  confirmInline,
  openDialogFocus,
  closeDialogFocus,
} from "./api.js";
import {
  initAuth,
  openAuthOverlay,
  openPwdModal,
  doLogout,
  refreshAuthState,
} from "./auth.js";
import {
  initReader,
  openReader,
  closeReader,
  getTodayReadingStats,
  getReadingGoalSummary,
  setDailyReadingGoal,
  setReadingStatsUser,
} from "./reader.js";

const VIEW_MODE_KEY = "ebook_zweb_lib_view";
const SEARCH_HIST_PREFIX = "ebook_books_search_hist_v2:";
const LEGACY_SEARCH_HIST_KEY = "ebook_books_search_hist_v1";
const GOAL_PRESETS = [15, 30, 60, 120];
const CHANNEL_NAME = "ebook_stack_library";
const SUPPORTED_LIB_EXT_RE = /\.(epub|pdf|txt|mobi|azw3|kf8|prc|fb2|md|markdown|html|htm|xhtml|docx|doc|rtf|djvu|cbz|cbr|chm)$/i;

const ICON_MORE = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>';
const ICON_IOS_SHARE = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><polyline points="16 6 12 2 8 6"/><line x1="12" y1="2" x2="12" y2="15"/></svg>';
const ICON_IOS_CIRCLE_PLUS = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>';
const ICON_IOS_CIRCLE_MINUS = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><line x1="8" y1="12" x2="16" y2="12"/></svg>';
const ICON_IOS_COL_ADD = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="6.5" cy="7.5" r="3.5"/><line x1="6.5" y1="6" x2="6.5" y2="9"/><line x1="5" y1="7.5" x2="8" y2="7.5"/><line x1="12" y1="7.5" x2="21" y2="7.5"/><line x1="3" y1="13" x2="21" y2="13"/><line x1="3" y1="18" x2="21" y2="18"/></svg>';
const ICON_IOS_CIRCLE_CHECK = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8.5 12.2 2.4 2.4 4.8-5"/></svg>';
const ICON_IOS_RENAME = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><text x="2" y="16.5" fill="currentColor" stroke="none" font-size="13.5" font-weight="600" font-family="-apple-system,PingFang SC,sans-serif">字</text><line x1="18" y1="5" x2="18" y2="19"/><line x1="15.5" y1="5" x2="20.5" y2="5"/><line x1="15.5" y1="19" x2="20.5" y2="19"/></svg>';
const ICON_EYE_OFF = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" y1="2" x2="22" y2="22"/></svg>';
const ICON_IOS_TRASH = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M8 6V4.5A1.5 1.5 0 0 1 9.5 3h5A1.5 1.5 0 0 1 16 4.5V6"/><path d="M19 6l-1 13.5A2 2 0 0 1 16 21H8a2 2 0 0 1-2-1.5L5 6"/><line x1="10" y1="10.5" x2="10" y2="16.5"/><line x1="14" y1="10.5" x2="14" y2="16.5"/></svg>';
const ICON_IOS_GRID = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.4"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.4"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.4"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.4"/></svg>';
const ICON_IOS_LIST = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><line x1="8" y1="6" x2="20" y2="6"/><line x1="8" y1="12" x2="20" y2="12"/><line x1="8" y1="18" x2="20" y2="18"/><circle cx="4.2" cy="6" r="1" fill="currentColor"/><circle cx="4.2" cy="12" r="1" fill="currentColor"/><circle cx="4.2" cy="18" r="1" fill="currentColor"/></svg>';
const ICON_IOS_UPLOAD = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>';
const ICON_IOS_PLUS = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>';
const ICON_SYS_WANT = '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm3.8 10.7-3.4 3.4a1 1 0 0 1-1.4-1.4l1.7-1.7H8a1 1 0 0 1 0-2h4.7L11 9.3a1 1 0 0 1 1.4-1.4l3.4 3.4a1 1 0 0 1 0 1.4Z"/></svg>';
const ICON_SYS_DONE = '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm4.7 8.2-5.4 5.4a1 1 0 0 1-1.4 0l-2.6-2.6a1 1 0 0 1 1.4-1.4l1.9 1.9 4.7-4.7a1 1 0 0 1 1.4 1.4Z"/></svg>';
const ICON_SYS_BOOK = '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M11.25 6.2A4.8 4.8 0 0 0 6.8 4.5H3.5A1.5 1.5 0 0 0 2 6v12a1 1 0 0 0 1 1h4.2a4.3 4.3 0 0 1 4.05 2V6.2Zm1.5 0V21a4.3 4.3 0 0 1 4.05-2H21a1 1 0 0 0 1-1V6a1.5 1.5 0 0 0-1.5-1.5h-3.3a4.8 4.8 0 0 0-4.45 1.7Z"/></svg>';
const ICON_SYS_PDF = '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6 2a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8.5L13.5 2H6Zm7 1.8L18.2 9H14a1 1 0 0 1-1-1V3.8ZM8 12.5h8a.9.9 0 0 1 0 1.8H8a.9.9 0 0 1 0-1.8Zm0 3.8h5.5a.9.9 0 0 1 0 1.8H8a.9.9 0 0 1 0-1.8Z"/></svg>';
const ICON_COL_LINES = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><line x1="4" y1="6" x2="18" y2="6"/><line x1="4" y1="10" x2="15" y2="10"/><line x1="4" y1="14" x2="20" y2="14"/><line x1="4" y1="18" x2="13" y2="18"/></svg>';

const CATEGORY_RECOMMENDATIONS = [
  {
    id: "literature",
    label: "文学小说",
    moreQuery: "小说",
    books: [
      { id: "rec-lit-1", title: "活着", author: "余华", ext: "EPUB", tag: "当代文学" },
      { id: "rec-lit-2", title: "百年孤独", author: "加西亚·马尔克斯", ext: "EPUB", tag: "魔幻现实" },
      { id: "rec-lit-3", title: "平凡的世界", author: "路遥", ext: "EPUB", tag: "茅盾文学奖" },
      { id: "rec-lit-4", title: "白夜行", author: "东野圭吾", ext: "EPUB", tag: "推理经典" },
      { id: "rec-lit-5", title: "围城", author: "钱钟书", ext: "EPUB", tag: "现代讽刺" },
      { id: "rec-lit-6", title: "月亮与六便士", author: "毛姆", ext: "EPUB", tag: "经典译著" },
    ],
  },
  {
    id: "scifi",
    label: "科幻奇幻",
    moreQuery: "科幻",
    books: [
      { id: "rec-sci-1", title: "三体", author: "刘慈欣", ext: "EPUB", tag: "雨果奖经典" },
      { id: "rec-sci-2", title: "沙丘", author: "弗兰克·赫伯特", ext: "EPUB", tag: "太空史诗" },
      { id: "rec-sci-3", title: "基地", author: "艾萨克·阿西莫夫", ext: "EPUB", tag: "科幻基石" },
      { id: "rec-sci-4", title: "银河系漫游指南", author: "道格拉斯·亚当斯", ext: "EPUB", tag: "幽默科幻" },
      { id: "rec-sci-5", title: "凡人修仙传", author: "忘语", ext: "TXT", tag: "东方幻想" },
      { id: "rec-sci-6", title: "雪中悍刀行", author: "烽火戏诸侯", ext: "EPUB", tag: "武侠奇幻" },
    ],
  },
  {
    id: "history",
    label: "历史人文",
    moreQuery: "历史",
    books: [
      { id: "rec-his-1", title: "明朝那些事儿", author: "当年明月", ext: "EPUB", tag: "通俗史学" },
      { id: "rec-his-2", title: "人类简史", author: "尤瓦尔·赫拉利", ext: "EPUB", tag: "全球畅销" },
      { id: "rec-his-3", title: "万历十五年", author: "黄仁宇", ext: "EPUB", tag: "大历史观" },
      { id: "rec-his-4", title: "枪炮、病菌与钢铁", author: "贾雷德·戴蒙德", ext: "EPUB", tag: "人类文明" },
      { id: "rec-his-5", title: "丝绸之路", author: "彼得·弗兰科潘", ext: "EPUB", tag: "世界史" },
      { id: "rec-his-6", title: "史记", author: "司马迁", ext: "EPUB", tag: "二十四史之首" },
    ],
  },
  {
    id: "tech",
    label: "计算机技术",
    moreQuery: "编程",
    books: [
      { id: "rec-tech-1", title: "算法导论", author: "Thomas Cormen", ext: "PDF", tag: "计算机圣经" },
      { id: "rec-tech-2", title: "深入理解计算机系统", author: "Randal Bryant", ext: "PDF", tag: "CSAPP" },
      { id: "rec-tech-3", title: "流畅的Python", author: "Luciano Ramalho", ext: "EPUB", tag: "工程进阶" },
      { id: "rec-tech-4", title: "设计数据密集型应用", author: "Martin Kleppmann", ext: "EPUB", tag: "分布式架构" },
      { id: "rec-tech-5", title: "代码整洁之道", author: "Robert C. Martin", ext: "EPUB", tag: "软件工程" },
      { id: "rec-tech-6", title: "计算机网络", author: "谢希仁", ext: "PDF", tag: "网络基础" },
    ],
  },
  {
    id: "business",
    label: "经管商业",
    moreQuery: "经济学",
    books: [
      { id: "rec-biz-1", title: "经济学原理", author: "N·格里高利·曼昆", ext: "PDF", tag: "经典教材" },
      { id: "rec-biz-2", title: "原则", author: "瑞·达利欧", ext: "EPUB", tag: "思维框架" },
      { id: "rec-biz-3", title: "纳瓦尔宝典", author: "埃里克·乔根森", ext: "EPUB", tag: "财富哲学" },
      { id: "rec-biz-4", title: "穷查理宝典", author: "彼得·考夫曼", ext: "EPUB", tag: "多元思维" },
      { id: "rec-biz-5", title: "思考，快与慢", author: "丹尼尔·卡尼曼", ext: "EPUB", tag: "行为经济" },
      { id: "rec-biz-6", title: "从0到1", author: "彼得·蒂尔", ext: "EPUB", tag: "创业经典" },
    ],
  },
  {
    id: "psychology",
    label: "心理哲学",
    moreQuery: "心理学",
    books: [
      { id: "rec-psy-1", title: "被讨厌的勇气", author: "岸见一郎", ext: "EPUB", tag: "阿德勒心理学" },
      { id: "rec-psy-2", title: "设计心理学", author: "唐·诺曼", ext: "EPUB", tag: "交互设计" },
      { id: "rec-psy-3", title: "亲密关系", author: "罗兰·米勒", ext: "EPUB", tag: "人际心理" },
      { id: "rec-psy-4", title: "社会心理学", author: "戴维·迈尔斯", ext: "PDF", tag: "学科名著" },
      { id: "rec-psy-5", title: "沉思录", author: "马可·奥勒留", ext: "EPUB", tag: "斯多葛哲学" },
      { id: "rec-psy-6", title: "自卑与超越", author: "阿尔弗雷德·阿德勒", ext: "EPUB", tag: "个体心理学" },
    ],
  },
];

let appBooted = false;
let mobileFullscreenInitialized = false;
let activeTab = "home"; // home | library | search
let inCollectionsView = false;

// Library state
let allBooksPayload = null;
let libPayload = null;
let currentCollections = [];
let libStatus = "";
let libExt = "";
let libQuery = "";
let libCollectionId = "";
let libFilterTitle = "书库";
let libSort = "recent";
let libViewMode = "grid";
let libNavOrigin = "root"; // root | collections
let colEditMode = false;
let selectMode = false;
const selectedBookIds = new Set();
let activeCtxKey = "";
let activeCtxAnchorBtn = null;
let libFilterTimer = null;
let renameMode = "book"; // book | collection
let renameTargetId = "";
let pickColBookId = "";
let pickColBatchIds = [];
let dragBookId = "";
let dragColId = "";
let homeLoadSeq = 0;
let libLoadSeq = 0;
let colOrderSeq = 0;
let bookOrderSeq = 0;
let activeRecCatId = CATEGORY_RECOMMENDATIONS[0].id;
let userSearchHistory = [];
let pendingPostLoginAction = null;
let profileLoadSeq = 0;
let sessionEpoch = 0;

// Search & Sources state
let availableSources = [];
let activeSource = "auto";
let searchExt = "";
let searchQuery = "";
let searchPage = 1;
let searchHasMore = false;
let searchItems = [];
let searchLoading = false;
let searchSeq = 0;

// Background user library/download jobs state
let userJobs = [];
let jobPollTimer = null;
let lastJobsSig = "";
const notifiedJobs = new Set();
let broadcastCh = null;

function safeAssetUrl(raw) {
  const s = String(raw || "").trim();
  if (!s) return "";
  if (s.startsWith("/") && !s.startsWith("//")) {
    return s.replace(/["'\\()\r\n\t]/g, "");
  }
  if (/^https?:\/\//i.test(s)) {
    return s.replace(/["'\\()\r\n\t]/g, "");
  }
  return "";
}

function triggerFileDownload(url) {
  const safe = safeAssetUrl(url);
  if (!safe) return;
  const a = document.createElement("a");
  a.href = safe;
  a.download = "";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => a.remove(), 400);
}

/* ==================== Mobile Double-Tap Fullscreen (v2.1.1 Spec) ==================== */
function isMobileBrowser() {
  const ua = navigator.userAgent || "";
  if (/Android|iPhone|iPad|iPod|Mobile|HarmonyOS/i.test(ua)) return true;
  const coarse = !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
  const noHover = !!(window.matchMedia && window.matchMedia("(hover: none)").matches);
  return coarse && noHover && Math.min(window.innerWidth, window.innerHeight) <= 960;
}

function isFullscreenActive() {
  return !!(document.fullscreenElement || document.webkitFullscreenElement);
}

function enterMobileFullscreen() {
  if (!isMobileBrowser() || isFullscreenActive()) return;
  const root = document.documentElement;
  const req = root && (root.requestFullscreen || root.webkitRequestFullscreen);
  if (typeof req !== "function") return;
  try {
    const res = req.call(root, { navigationUI: "hide" });
    if (res && typeof res.catch === "function") {
      res.catch(() => {
        try {
          const fallback = req.call(root);
          if (fallback && typeof fallback.catch === "function") fallback.catch(() => {});
        } catch (_) { }
      });
    }
  } catch (_) {
    try {
      const fallback = req.call(root);
      if (fallback && typeof fallback.catch === "function") fallback.catch(() => {});
    } catch (_2) { }
  }
}

function exitMobileFullscreen() {
  if (!isFullscreenActive()) return;
  const ex = document.exitFullscreen || document.webkitExitFullscreen;
  if (typeof ex !== "function") return;
  try {
    const res = ex.call(document);
    if (res && typeof res.catch === "function") res.catch(() => {});
  } catch (_) { }
}

function toggleMobileFullscreen() {
  if (!isMobileBrowser()) return false;
  if (isFullscreenActive()) {
    exitMobileFullscreen();
    return false;
  }
  enterMobileFullscreen();
  return true;
}

function initMobileDoubleTapFullscreen() {
  if (mobileFullscreenInitialized) return;
  mobileFullscreenInitialized = true;

  let lastTap = null;
  let touchMoveOrigin = null;

  document.addEventListener("touchstart", (e) => {
    if (!e.touches || !e.touches.length) return;
    touchMoveOrigin = { x: e.touches[0].clientX, y: e.touches[0].clientY };
  }, { passive: true });

  document.addEventListener("touchmove", (e) => {
    if (!touchMoveOrigin || !e.touches || !e.touches.length) return;
    const dx = e.touches[0].clientX - touchMoveOrigin.x;
    const dy = e.touches[0].clientY - touchMoveOrigin.y;
    if (Math.hypot(dx, dy) > 10) {
      lastTap = null;
      touchMoveOrigin = null;
    }
  }, { passive: true });

  const clearTouchOrigin = () => { touchMoveOrigin = null; };
  document.addEventListener("touchend", clearTouchOrigin, { passive: true });
  document.addEventListener("touchcancel", clearTouchOrigin, { passive: true });

  const isExcludedTarget = (target) => {
    if (!target || !target.closest) return false;
    return !!target.closest(
      "button, a, input, textarea, select, label, [contenteditable='true'], [role='button'], [data-open-book], " +
      ".bk-tabbar, .bk-topnav, .bk-popover, .bk-ctx-backdrop, .bk-ctx-menu, .bk-select-bar, .bk-sel-top, .bk-col-flat-list, .user-popover, #bkAccountBackdrop, " +
      ".reader-sheet-backdrop, .reader-toc-backdrop, .reader-search-backdrop, " +
      ".reader-stack-menu, .reader-sel-bar, .modal-backdrop, .auth-overlay"
    );
  };

  const isPaginatedEdgeTap = (e) => {
    const ov = $("#readerOverlay");
    if (!ov || ov.classList.contains("hide")) return false;
    if (ov.getAttribute("data-rlayout") !== "paginated") return false;
    const vw = window.innerWidth || 1000;
    const edge = vw <= 780 ? 0.28 : 0.25;
    const rx = e.clientX / vw;
    return rx < edge || rx > 1 - edge;
  };

  document.addEventListener("click", (e) => {
    if (!isMobileBrowser()) return;
    const sel = window.getSelection ? window.getSelection() : null;
    if (sel && !sel.isCollapsed) {
      lastTap = null;
      return;
    }
    if (isExcludedTarget(e.target) || isPaginatedEdgeTap(e)) {
      lastTap = null;
      return;
    }

    const now = performance.now();
    if (
      lastTap &&
      now - lastTap.t <= 340 &&
      Math.hypot(e.clientX - lastTap.x, e.clientY - lastTap.y) <= 52
    ) {
      lastTap = null;
      e.preventDefault();
      e.stopImmediatePropagation();
      const entering = toggleMobileFullscreen();
      window.dispatchEvent(new CustomEvent("zweb:mobile-fs-toggle", { detail: { entering } }));
    } else {
      lastTap = { t: now, x: e.clientX, y: e.clientY };
    }
  }, true);
}

/* ==================== Theme & Reading Goal ==================== */
function applyBooksTheme(t, suppressTransition) {
  const next = t === "light" ? "light" : "dark";
  const root = document.documentElement;
  if (suppressTransition) root.classList.add("theme-switching");
  root.setAttribute("data-theme", next);
  const metaTc = $("#metaThemeColor");
  if (metaTc) metaTc.setAttribute("content", next === "light" ? "#ffffff" : "#000000");
  try { localStorage.setItem("ebook_stack_theme", next); } catch (_) { }
  const label = next === "light" ? "切换到深色外观" : "切换到浅色外观";
  if ($("#bkDeskThemeBtn")) $("#bkDeskThemeBtn").title = label;
  if ($("#bkMobThemeBtn")) $("#bkMobThemeBtn").title = label;
  if (suppressTransition) {
    void root.offsetHeight;
    requestAnimationFrame(() => root.classList.remove("theme-switching"));
  }
}

function renderGoalWidgets() {
  const summary = getReadingGoalSummary();
  const circ = 65.97;
  const offset = (circ * (1 - summary.ratio)).toFixed(2);
  const label = summary.minutes + "/" + summary.targetMins + "分";
  ["#bkDeskGoalArc", "#bkMobGoalArc"].forEach((id) => {
    const el = $(id);
    if (el) el.style.strokeDashoffset = offset;
  });
  ["#bkDeskGoalText", "#bkMobGoalText"].forEach((id) => {
    const el = $(id);
    if (el) el.textContent = label;
  });

  // Home 1:1 Apple Books semi-circular gauge & 7-day streak
  const gaugeArc = $("#bkGoalGaugeArc");
  if (gaugeArc) {
    const gaugeRatio = summary.seconds > 0 ? Math.max(0.03, summary.ratio) : 0;
    gaugeArc.style.strokeDashoffset = (351.86 * (1 - gaugeRatio)).toFixed(2);
  }
  if ($("#bkGoalMinutesNum")) $("#bkGoalMinutesNum").textContent = String(summary.minutes);
  if ($("#bkGoalTargetText")) $("#bkGoalTargetText").textContent = "(目标 " + summary.targetMins + " 分钟)";

  const ctaBtn = $("#bkGoalContinueBtn");
  const ctaMain = $("#bkGoalCtaMain");
  const ctaSub = $("#bkGoalCtaSub");
  if (ctaBtn && ctaMain && ctaSub) {
    const books = (allBooksPayload && Array.isArray(allBooksPayload.books)) ? allBooksPayload.books : [];
    const contList = (allBooksPayload && Array.isArray(allBooksPayload.continueReading)) ? allBooksPayload.continueReading : [];
    const featured = contList[0] || books[0] || null;
    if (featured) {
      ctaMain.textContent = "继续阅读";
      ctaSub.textContent = featured.title || "云书房图书";
      ctaBtn.onclick = () => openReader(featured.id);
    } else {
      ctaMain.textContent = "探索图书";
      ctaSub.textContent = "去搜索发现好书";
      ctaBtn.onclick = () => setTab("search");
    }
  }

  const weekWrap = $("#bkStreakWeek");
  if (weekWrap && Array.isArray(summary.weekDays)) {
    weekWrap.innerHTML = summary.weekDays.map((d, idx) => {
      let linkHtml = "";
      if (idx > 0) {
        const prev = summary.weekDays[idx - 1];
        const isLit = prev.metGoal && (d.metGoal || d.isToday);
        const linkCls = "bk-streak-link" + (d.isFuture ? " is-future" : (isLit ? " is-lit" : ""));
        linkHtml = '<span class="' + linkCls + '" aria-hidden="true"></span>';
      }
      const cls = ["bk-streak-dot"];
      if (d.isFuture) cls.push("is-future");
      if (d.metGoal) cls.push("is-done");
      if (d.isToday) cls.push("is-today");
      return linkHtml + '<span class="' + cls.join(" ") + '" title="' + esc(d.dateKey + " · " + d.minutes + " 分钟") + '">' + esc(d.label) + "</span>";
    }).join("");
  }

  const cap = $("#bkStreakCaption");
  if (cap) {
    if (summary.currentStreak > 0) {
      cap.innerHTML = "延长你的 <strong>" + summary.currentStreak + " 天</strong>连续阅读记录。";
    } else {
      cap.textContent = "今日开始你的连续阅读记录。";
    }
  }
  if ($("#bkStreakRecord")) {
    $("#bkStreakRecord").textContent = "记录是 " + summary.bestStreak + " 天。";
  }
}

function syncGoalModalPresets(mins) {
  const clean = Math.max(5, Math.min(480, Math.round(Number(mins) || 30)));
  if ($("#bkGoalCustomInput")) $("#bkGoalCustomInput").value = String(clean);
  document.querySelectorAll("#bkGoalPresets button[data-goal-preset]").forEach((btn) => {
    const val = Number(btn.getAttribute("data-goal-preset"));
    btn.classList.toggle("active", val === clean);
  });
}

function openGoalModal() {
  const bd = $("#bkGoalModalBackdrop");
  const inp = $("#bkGoalCustomInput");
  if (!bd || !inp) return;
  const stats = getTodayReadingStats();
  syncGoalModalPresets(stats.targetMins);
  bd.classList.remove("hide");
  openDialogFocus($("#bkGoalModalBox"), inp);
}

function closeGoalModal() {
  const bd = $("#bkGoalModalBackdrop");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  closeDialogFocus($("#bkGoalModalBox"));
}

const ICON_ACCOUNT_GUEST = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 21a8 8 0 0 0-16 0"/><circle cx="12" cy="8" r="4"/></svg>';
const ICON_ACCOUNT_GUEST_LG = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 21a8 8 0 0 0-16 0"/><circle cx="12" cy="8" r="4"/></svg>';

function isLoggedIn() {
  return Boolean(appState.authInfo && appState.authInfo.authenticated && appState.currentUser);
}

function requireLogin(reasonText, pendingFn) {
  if (isLoggedIn()) return true;
  pendingPostLoginAction = typeof pendingFn === "function" ? pendingFn : null;
  if (reasonText) showToast(reasonText, "");
  openAuthOverlay("login", true);
  return false;
}

function renderAccountChrome(info) {
  const me = info || appState.authInfo || {};
  const user = (me && me.user) || appState.currentUser || null;
  const signedInSession = Boolean(me.authenticated && user && !user.implicit);
  const initial = signedInSession ? String(user.username || "书").slice(0, 1).toUpperCase() : "";

  [
    ["#bkDeskAccountBtn", "#bkDeskAccountAvatar"],
    ["#bkMobAccountBtn", "#bkMobAccountAvatar"],
  ].forEach(([btnSel, avSel]) => {
    const btn = $(btnSel);
    const av = $(avSel);
    if (!btn || !av) return;
    btn.classList.toggle("is-signed-in", signedInSession);
    if (signedInSession) {
      av.textContent = initial;
      btn.setAttribute("title", "账户：" + (user.username || ""));
      btn.setAttribute("aria-label", "账户：" + (user.username || ""));
    } else {
      av.innerHTML = ICON_ACCOUNT_GUEST;
      btn.setAttribute("title", me.hasAccounts === false ? "本地书房 · 账户" : "登录账户");
      btn.setAttribute("aria-label", me.hasAccounts === false ? "账户设置" : "登录账户");
    }
  });
}

function renderAccountSheet() {
  const me = appState.authInfo || {};
  const user = (me && me.user) || appState.currentUser || null;
  const authed = Boolean(me.authenticated && user);
  const isImplicit = Boolean(user && user.implicit);
  const isAdmin = Boolean(user && user.role === "admin");
  const hasAccounts = Boolean(me.hasAccounts);

  const avEl = $("#bkAccAvatar");
  const nameEl = $("#bkAccName");
  const roleEl = $("#bkAccRolePill");
  const subEl = $("#bkAccSub");
  const actsEl = $("#bkAccActions");
  if (!actsEl) return;

  const counts = (allBooksPayload && allBooksPayload.counts) || (libPayload && libPayload.counts) || {};
  const bookCount = Number(counts.all || 0);
  const doneCount = Number(counts.finished || 0);

  if (authed && !isImplicit) {
    if (avEl) {
      avEl.textContent = String(user.username || "书").slice(0, 1).toUpperCase();
      avEl.classList.add("is-signed-in");
    }
    if (nameEl) nameEl.textContent = user.username || "云书房读者";
    if (roleEl) {
      roleEl.textContent = isAdmin ? "管理员" : "云书房读者";
      roleEl.className = "bk-acc-role-pill is-user";
    }
    if (subEl) {
      subEl.textContent = bookCount + " 本藏书 · " + doneCount + " 本已读完";
    }
    const items = [];
    if (isAdmin) {
      items.push(
        '<a class="bk-acc-action-btn is-primary" href="/admin" id="bkAccAdminLink">' +
          "<span>书源与账号管理后台</span><span>↗</span>" +
        "</a>"
      );
    }
    items.push(
      '<button type="button" class="bk-acc-action-btn" id="bkAccPwdBtn">' +
        "<span>修改登录密码</span><span>›</span>" +
      "</button>"
    );
    items.push(
      '<button type="button" class="bk-acc-action-btn is-danger" id="bkAccLogoutBtn">' +
        "<span>退出登录</span><span>›</span>" +
      "</button>"
    );
    actsEl.innerHTML = items.join("");

    if ($("#bkAccPwdBtn")) {
      $("#bkAccPwdBtn").onclick = () => {
        closeAccountSheet();
        openPwdModal();
      };
    }
    if ($("#bkAccLogoutBtn")) {
      $("#bkAccLogoutBtn").onclick = () => {
        closeAccountSheet();
        doLogout();
      };
    }
  } else if (authed && isImplicit && !hasAccounts) {
    if (avEl) {
      avEl.innerHTML = ICON_ACCOUNT_GUEST_LG;
      avEl.classList.remove("is-signed-in");
    }
    if (nameEl) nameEl.textContent = "本地书房";
    if (roleEl) {
      roleEl.textContent = "未开启登录";
      roleEl.className = "bk-acc-role-pill";
    }
    if (subEl) {
      subEl.textContent = bookCount + " 本本地图书 · 创建首个管理员即可开启账号隔离与保护";
    }
    actsEl.innerHTML =
      '<button type="button" class="bk-acc-action-btn is-primary" id="bkAccSetupAdminBtn">' +
        "<span>创建管理员并开启登录保护</span><span>›</span>" +
      "</button>" +
      '<a class="bk-acc-action-btn" href="/admin" id="bkAccAdminLink">' +
        "<span>进入书源管理后台</span><span>↗</span>" +
      "</a>";
    if ($("#bkAccSetupAdminBtn")) {
      $("#bkAccSetupAdminBtn").onclick = () => {
        closeAccountSheet();
        openAuthOverlay("setup", true);
      };
    }
  } else if (me && me.hasAccounts === false) {
    if (avEl) {
      avEl.innerHTML = ICON_ACCOUNT_GUEST_LG;
      avEl.classList.remove("is-signed-in");
    }
    if (nameEl) nameEl.textContent = "尚未初始化管理员";
    if (roleEl) {
      roleEl.textContent = "待配置";
      roleEl.className = "bk-acc-role-pill";
    }
    if (subEl) {
      subEl.textContent = "请管理员先在管理后台创建首个管理员账号；当前仍可先逛「搜索」";
    }
    actsEl.innerHTML =
      '<a class="bk-acc-action-btn is-primary" href="/admin">' +
        "<span>前往后台创建管理员</span><span>↗</span>" +
      "</a>";
  } else {
    if (avEl) {
      avEl.innerHTML = ICON_ACCOUNT_GUEST_LG;
      avEl.classList.remove("is-signed-in");
    }
    if (nameEl) nameEl.textContent = "访客模式";
    if (roleEl) {
      roleEl.textContent = "未登录";
      roleEl.className = "bk-acc-role-pill";
    }
    if (subEl) {
      subEl.textContent = "可自由逛「搜索」与分类推荐；登录后同步个人书架与历史记录";
    }
    actsEl.innerHTML =
      '<button type="button" class="bk-acc-action-btn is-primary" id="bkAccLoginBtn">' +
        "<span>登录云书房账号</span><span>›</span>" +
      "</button>" +
      '<div class="bk-acc-note" style="padding:10px 14px;border-top:1px solid var(--bk-line)">账号由管理员在后台统一创建分发</div>';
    if ($("#bkAccLoginBtn")) {
      $("#bkAccLoginBtn").onclick = () => {
        closeAccountSheet();
        openAuthOverlay("login", true);
      };
    }
  }
}

function openAccountSheet() {
  closeAllPopovers();
  renderAccountSheet();
  const bd = $("#bkAccountBackdrop");
  const box = $("#bkAccountBox");
  if (!bd || !box) return;
  bd.classList.remove("hide");
  openDialogFocus(box, $("#btnCloseAccountSheet"));
}

function closeAccountSheet() {
  const bd = $("#bkAccountBackdrop");
  const box = $("#bkAccountBox");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  closeDialogFocus(box);
}

/* ==================== BroadcastChannel Sync ==================== */
function notifyLibraryChanged(reason) {
  if (!broadcastCh) return;
  try {
    broadcastCh.postMessage({ type: "library-updated", reason: reason || "change", ts: Date.now() });
  } catch (_) { }
}

function initBroadcastSync() {
  if (typeof BroadcastChannel === "undefined" || broadcastCh) return;
  try {
    broadcastCh = new BroadcastChannel(CHANNEL_NAME);
    broadcastCh.onmessage = (ev) => {
      const data = ev && ev.data;
      if (!data) return;
      if (data.type === "library-updated") {
        if (isLoggedIn()) refreshAllLibraryData({ silent: true });
      } else if (data.type === "auth-changed") {
        const prevUid = appState.currentUser ? appState.currentUser.id : "";
        refreshAuthState().then((me) => {
          const nextUid = (me && me.authenticated && me.user) ? me.user.id : "";
          if (me && me.authenticated && nextUid !== prevUid) {
            bootBooksApp(me);
          } else if (!me || !me.authenticated) {
            applyGuestUi();
          }
        });
      }
    };
  } catch (_) { }
}

/* ==================== Shared Cover & Book Menu Helpers ==================== */
function hashPaletteIndex(bookId) {
  const s = String(bookId || "book");
  let h = 0;
  for (let i = 0; i < s.length; i += 1) {
    h = ((h << 5) - h + s.charCodeAt(i)) | 0;
  }
  return Math.abs(h) % 6;
}

function renderCoverHtml(book, opts) {
  const options = opts || {};
  const isMini = !!options.mini;
  const extUpper = String(book.ext || "file").toUpperCase();
  const coverSrc = safeAssetUrl(book.coverUrl || book.cover || "");
  const pal = hashPaletteIndex(book.id || book.title);
  const sheetCls = extUpper === "PDF" ? " is-pdf-sheet" : "";
  const genCover =
    '<div class="gen-cover pal-' + pal + sheetCls + (isMini ? " is-mini" : "") + (coverSrc ? " hide" : "") + '">' +
      '<span class="gen-cover-ext">' + esc(extUpper) + "</span>" +
      '<div class="gen-cover-title">' + esc(book.title || "未命名") + "</div>" +
      '<div class="gen-cover-foot"><div class="gen-cover-author">' + esc(book.author || "云书房") + "</div></div>" +
    "</div>";
  const imgTag = coverSrc
    ? '<img class="shelf-cover-img" src="' + esc(coverSrc) + '" alt="" loading="lazy" decoding="async">'
    : "";
  return '<div class="book-spine-frame">' + imgTag + genCover + "</div>";
}

function bindCoverFallbacks(rootEl) {
  if (!rootEl) return;
  rootEl.querySelectorAll("img.shelf-cover-img").forEach((img) => {
    img.onerror = () => {
      img.classList.add("hide");
      const frame = img.parentElement;
      if (frame) {
        const fb = frame.querySelector(".gen-cover");
        if (fb) fb.classList.remove("hide");
      }
    };
  });
}

function findBookById(bookId) {
  if (!bookId) return null;
  const pools = [
    (libPayload && Array.isArray(libPayload.books)) ? libPayload.books : [],
    (allBooksPayload && Array.isArray(allBooksPayload.books)) ? allBooksPayload.books : [],
    (allBooksPayload && Array.isArray(allBooksPayload.continueReading)) ? allBooksPayload.continueReading : [],
  ];
  for (const list of pools) {
    const found = list.find((x) => x && x.id === bookId);
    if (found) return found;
  }
  return null;
}

function closeBookContextMenu() {
  activeCtxKey = "";
  if (activeCtxAnchorBtn) {
    activeCtxAnchorBtn.classList.remove("is-active");
    activeCtxAnchorBtn.setAttribute("aria-expanded", "false");
    activeCtxAnchorBtn = null;
  }
  const bd = $("#bkCtxBackdrop");
  const menu = $("#bkCtxMenu");
  if (bd) {
    bd.classList.add("hide");
    bd.setAttribute("aria-hidden", "true");
  }
  if (menu) menu.innerHTML = "";
}

function closeAllPopovers() {
  closeBookContextMenu();
}

function positionFloatingMenu(menu, anchorBtn) {
  const vw = window.innerWidth || 390;
  const vh = window.innerHeight || 844;
  const btnRect = anchorBtn.getBoundingClientRect();
  const safeBottom = vh - (vw <= 820 ? 84 : 14);
  const maxMenuH = Math.max(160, safeBottom - 12);
  menu.style.maxHeight = maxMenuH + "px";
  const menuW = Math.min(menu.offsetWidth || 238, vw - 24);
  const menuH = Math.min(menu.offsetHeight || 280, maxMenuH);

  let rawLeft = btnRect.left < vw * 0.55
    ? Math.max(18, btnRect.left - menuW * 0.42)
    : (btnRect.right - menuW);
  const left = Math.max(12, Math.min(vw - menuW - 12, rawLeft));

  let top = btnRect.bottom + 8;
  let originY = "top";
  if (top + menuH > safeBottom && btnRect.top - menuH - 8 >= 12) {
    top = btnRect.top - menuH - 8;
    originY = "bottom";
  } else {
    top = Math.max(12, Math.min(Math.max(12, safeBottom - menuH), top));
  }
  const originX = Math.max(16, Math.min(menuW - 16, btnRect.left + btnRect.width / 2 - left)).toFixed(0) + "px";
  menu.style.left = left.toFixed(0) + "px";
  menu.style.top = top.toFixed(0) + "px";
  menu.style.transformOrigin = originX + " " + originY;
}

function shareOrDownloadBook(book) {
  if (!book) return;
  const dlUrl = safeAssetUrl(book.downloadUrl);
  if (!dlUrl) {
    showToast("暂无法导出该图书", "warn");
    return;
  }
  if (navigator.share && isMobileBrowser()) {
    let fullUrl = dlUrl;
    try {
      fullUrl = new URL(dlUrl, window.location.origin).href;
    } catch (_) { }
    navigator.share({
      title: book.title || "云书房图书",
      text: book.author ? (book.title + " - " + book.author) : (book.title || ""),
      url: fullUrl,
    }).catch((err) => {
      if (err && err.name === "AbortError") return;
      triggerFileDownload(dlUrl);
    });
    return;
  }
  triggerFileDownload(dlUrl);
  showToast("正在保存《" + (book.title || "图书") + "》", "ok");
}

function openBookContextMenu(bookId, anchorBtn, opts) {
  const options = opts || {};
  const ctxKey = "book:" + bookId;
  if (activeCtxKey === ctxKey && activeCtxAnchorBtn === anchorBtn) {
    closeBookContextMenu();
    return;
  }
  const book = findBookById(bookId);
  const bd = $("#bkCtxBackdrop");
  const menu = $("#bkCtxMenu");
  if (!book || !bd || !menu || !anchorBtn) return;

  closeAllPopovers();
  activeCtxKey = ctxKey;
  activeCtxAnchorBtn = anchorBtn;
  anchorBtn.classList.add("is-active");
  anchorBtn.setAttribute("aria-expanded", "true");

  const isWant = !!book.wantToRead;
  const isFinished = book.status === "finished";
  const removeContinueHtml = options.inContinue
    ? '<button type="button" class="bk-ctx-item" id="bkCtxHideCont" role="menuitem"><span>从“继续阅读”移除</span>' + ICON_EYE_OFF + "</button>"
    : "";

  menu.innerHTML =
    '<button type="button" class="bk-ctx-item" id="bkCtxShare" role="menuitem"><span>分享图书</span>' + ICON_IOS_SHARE + "</button>" +
    '<button type="button" class="bk-ctx-item" id="bkCtxWant" role="menuitem"><span>' + (isWant ? "移出欲读清单" : "添加到欲读清单") + "</span>" + (isWant ? ICON_IOS_CIRCLE_MINUS : ICON_IOS_CIRCLE_PLUS) + "</button>" +
    '<button type="button" class="bk-ctx-item" id="bkCtxCols" role="menuitem"><span>添加到藏书</span>' + ICON_IOS_COL_ADD + "</button>" +
    '<button type="button" class="bk-ctx-item" id="bkCtxStatus" role="menuitem"><span>' + (isFinished ? "标记为在读" : "标记为已读完") + "</span>" + ICON_IOS_CIRCLE_CHECK + "</button>" +
    '<button type="button" class="bk-ctx-item" id="bkCtxRename" role="menuitem"><span>重新命名...</span>' + ICON_IOS_RENAME + "</button>" +
    removeContinueHtml +
    '<button type="button" class="bk-ctx-item danger" id="bkCtxDelete" role="menuitem"><span>移除...</span>' + ICON_IOS_TRASH + "</button>";

  bd.classList.remove("hide");
  bd.setAttribute("aria-hidden", "false");
  positionFloatingMenu(menu, anchorBtn);

  const btnShare = $("#bkCtxShare");
  if (btnShare) {
    btnShare.onclick = () => {
      closeBookContextMenu();
      shareOrDownloadBook(book);
    };
  }
  const btnWant = $("#bkCtxWant");
  if (btnWant) {
    btnWant.onclick = () => {
      btnWant.disabled = true;
      api("/api/library/books/" + encodeURIComponent(book.id), { wantToRead: !isWant }, "PATCH").then((r) => {
        closeBookContextMenu();
        if (r && r.ok) {
          showToast(isWant ? "已移出欲读清单" : "已添加到欲读清单", "ok");
          refreshAllLibraryData({ silent: true });
          notifyLibraryChanged("want");
        } else {
          showToast((r && r.detail) || "操作失败", "bad");
        }
      });
    };
  }
  const btnCols = $("#bkCtxCols");
  if (btnCols) {
    btnCols.onclick = () => {
      closeBookContextMenu();
      openPickCollectionModal(book);
    };
  }
  const btnStatus = $("#bkCtxStatus");
  if (btnStatus) {
    btnStatus.onclick = () => {
      const nextStatus = isFinished ? "reading" : "finished";
      btnStatus.disabled = true;
      api("/api/library/books/" + encodeURIComponent(book.id), { status: nextStatus }, "PATCH").then((r) => {
        closeBookContextMenu();
        if (r && r.ok) {
          showToast(nextStatus === "finished" ? "已标记为已读完" : "已恢复为在读", "ok");
          refreshAllLibraryData({ silent: true });
          notifyLibraryChanged("status");
        } else {
          showToast((r && r.detail) || "操作失败", "bad");
        }
      });
    };
  }
  const btnRename = $("#bkCtxRename");
  if (btnRename) {
    btnRename.onclick = () => {
      closeBookContextMenu();
      openRenameModal(book.id, book.title || "");
    };
  }
  const btnHideCont = $("#bkCtxHideCont");
  if (btnHideCont) {
    btnHideCont.onclick = () => {
      btnHideCont.disabled = true;
      api("/api/library/books/" + encodeURIComponent(book.id), { hiddenFromContinue: true }, "PATCH").then((r) => {
        closeBookContextMenu();
        if (r && r.ok) {
          showToast("已从“继续阅读”移除（图书仍在书库中）", "ok");
          refreshAllLibraryData({ silent: true });
        } else {
          showToast((r && r.detail) || "操作失败", "bad");
        }
      });
    };
  }
  const btnDel = $("#bkCtxDelete");
  if (btnDel) {
    btnDel.onclick = (e) => {
      e.stopPropagation();
      confirmInline(btnDel, "确认移除?", () => {
        btnDel.disabled = true;
        apiDelete("/api/library/books/" + encodeURIComponent(book.id)).then((r) => {
          closeBookContextMenu();
          if (r && r.ok) {
            showToast("已从云书库移除", "warn");
            refreshAllLibraryData({ silent: true });
            notifyLibraryChanged("delete");
            if (searchItems.length) {
              searchItems = searchItems.map((it) => (it.inLibraryBookId === book.id ? { ...it, inLibraryBookId: "" } : it));
              renderSearchResults();
            }
          } else {
            showToast((r && r.detail) || "移除失败", "bad");
          }
        });
      });
    };
  }
}

function openLibraryMoreMenu(anchorBtn) {
  if (!anchorBtn) return;
  if (activeCtxKey === "lib-more" && activeCtxAnchorBtn === anchorBtn) {
    closeBookContextMenu();
    return;
  }
  const bd = $("#bkCtxBackdrop");
  const menu = $("#bkCtxMenu");
  if (!bd || !menu) return;
  closeAllPopovers();
  activeCtxKey = "lib-more";
  activeCtxAnchorBtn = anchorBtn;
  anchorBtn.classList.add("is-active");
  anchorBtn.setAttribute("aria-expanded", "true");

  const books = (libPayload && Array.isArray(libPayload.books)) ? libPayload.books : [];
  const hasBooks = books.length > 0;
  const isFinishedView = libStatus === "finished";
  const sortOptions = [
    { key: "recent", label: "最近阅读" },
    { key: "title", label: "书名" },
    { key: "author", label: "作者" },
    { key: "manual", label: "手动" },
  ];

  const viewSortHtml = isFinishedView ? "" : (
    '<div class="bk-ctx-sep"></div>' +
    '<button type="button" class="bk-ctx-item has-check' + (libViewMode === "grid" ? " is-checked" : "") + '" data-ctx-view="grid" role="menuitemradio">' +
      '<span class="bk-ctx-chk">✓</span><span class="bk-ctx-lbl">网格</span>' + ICON_IOS_GRID +
    "</button>" +
    '<button type="button" class="bk-ctx-item has-check' + (libViewMode === "list" ? " is-checked" : "") + '" data-ctx-view="list" role="menuitemradio">' +
      '<span class="bk-ctx-chk">✓</span><span class="bk-ctx-lbl">列表</span>' + ICON_IOS_LIST +
    "</button>" +
    '<div class="bk-ctx-sep"></div>' +
    '<div class="bk-ctx-section-lbl">排序方式...</div>' +
    sortOptions.map((s) => (
      '<button type="button" class="bk-ctx-item has-check' + (libSort === s.key ? " is-checked" : "") + '" data-ctx-sort="' + s.key + '" role="menuitemradio">' +
        '<span class="bk-ctx-chk">✓</span><span class="bk-ctx-lbl">' + s.label + "</span>" +
      "</button>"
    )).join("")
  );

  const curCol = libCollectionId ? currentCollections.find((c) => c.id === libCollectionId) : null;
  const customColHtml = curCol
    ? '<button type="button" class="bk-ctx-item" id="bkLibCtxRenameCol" role="menuitem"><span>重命名藏书...</span>' + ICON_IOS_RENAME + "</button>" +
      '<button type="button" class="bk-ctx-item danger" id="bkLibCtxDelCol" role="menuitem"><span>删除藏书...</span>' + ICON_IOS_TRASH + "</button>"
    : '<button type="button" class="bk-ctx-item" id="bkLibCtxUpload" role="menuitem"><span>上传本地图书...</span>' + ICON_IOS_UPLOAD + "</button>" +
      '<button type="button" class="bk-ctx-item" id="bkLibCtxNewCol" role="menuitem"><span>新建藏书...</span>' + ICON_IOS_PLUS + "</button>";

  menu.innerHTML =
    '<button type="button" class="bk-ctx-item" id="bkLibCtxSelect" role="menuitem"' + (hasBooks ? "" : " disabled") + "><span>选择</span>" + ICON_IOS_CIRCLE_CHECK + "</button>" +
    viewSortHtml +
    '<div class="bk-ctx-sep"></div>' +
    customColHtml;

  bd.classList.remove("hide");
  bd.setAttribute("aria-hidden", "false");
  positionFloatingMenu(menu, anchorBtn);

  const btnSelect = $("#bkLibCtxSelect");
  if (btnSelect && hasBooks) {
    btnSelect.onclick = () => {
      closeBookContextMenu();
      enterSelectMode();
    };
  }
  menu.querySelectorAll("button[data-ctx-view]").forEach((btn) => {
    btn.onclick = () => {
      const next = btn.getAttribute("data-ctx-view") || "grid";
      libViewMode = next === "list" ? "list" : "grid";
      try { localStorage.setItem(VIEW_MODE_KEY, libViewMode); } catch (_) { }
      closeBookContextMenu();
      renderLibraryGrid();
    };
  });
  menu.querySelectorAll("button[data-ctx-sort]").forEach((btn) => {
    btn.onclick = () => {
      libSort = btn.getAttribute("data-ctx-sort") || "recent";
      closeBookContextMenu();
      loadFilteredLibrary({ silent: false });
    };
  });
  if ($("#bkLibCtxUpload")) {
    $("#bkLibCtxUpload").onclick = () => {
      closeBookContextMenu();
      const inp = $("#bkFileInput");
      if (inp) { inp.value = ""; inp.click(); }
    };
  }
  if ($("#bkLibCtxNewCol")) {
    $("#bkLibCtxNewCol").onclick = () => {
      closeBookContextMenu();
      openNewColModal();
    };
  }
  if ($("#bkLibCtxRenameCol") && curCol) {
    $("#bkLibCtxRenameCol").onclick = () => {
      closeBookContextMenu();
      openRenameModal(curCol.id, curCol.name, "collection");
    };
  }
  if ($("#bkLibCtxDelCol") && curCol) {
    $("#bkLibCtxDelCol").onclick = (e) => {
      e.stopPropagation();
      confirmInline($("#bkLibCtxDelCol"), "确认删除?", () => {
        apiDelete("/api/library/collections/" + encodeURIComponent(curCol.id)).then((r) => {
          closeBookContextMenu();
          if (r && r.ok) {
            currentCollections = currentCollections.filter((c) => c.id !== curCol.id);
            libNavOrigin = "root";
            libCollectionId = "";
            libFilterTitle = "书库";
            showToast("藏书已删除（图书仍在书库中）", "warn");
            showCollectionsPane(true);
            refreshAllLibraryData({ silent: true });
          } else {
            showToast((r && r.detail) || "删除失败", "bad");
          }
        });
      });
    };
  }
}

function bindBookActions(container) {
  if (!container) return;

  container.querySelectorAll("[data-open-book]").forEach((el) => {
    const activate = () => {
      const bid = el.getAttribute("data-open-book") || "";
      if (selectMode && container.id === "bkLibGrid") {
        toggleBookSelection(bid);
        return;
      }
      closeAllPopovers();
      openReader(bid);
    };
    el.onclick = activate;
    const tag = (el.tagName || "").toLowerCase();
    if (tag !== "button" && tag !== "a") {
      el.setAttribute("tabindex", "0");
      el.setAttribute("role", "button");
      el.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          activate();
        }
      };
    }
  });

  container.querySelectorAll("button[data-menu-book]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const bid = btn.getAttribute("data-menu-book") || "";
      const ctx = btn.getAttribute("data-menu-ctx") || "";
      openBookContextMenu(bid, btn, { inContinue: ctx === "continue" });
    };
  });
}

/* ==================== Tab Navigation ==================== */
function setTab(tabName, opts) {
  const options = opts || {};
  const next = ["home", "library", "search"].includes(tabName) ? tabName : "home";
  activeTab = next;
  closeAllPopovers();
  if (next !== "library" && selectMode) {
    exitSelectMode({ skipRender: true });
  }

  if ($("#booksHomeView")) $("#booksHomeView").classList.toggle("hide", next !== "home");
  if ($("#booksLibraryView")) $("#booksLibraryView").classList.toggle("hide", next !== "library");
  if ($("#booksSearchView")) $("#booksSearchView").classList.toggle("hide", next !== "search");

  document.querySelectorAll("[data-bk-tab]").forEach((btn) => {
    const isAct = btn.getAttribute("data-bk-tab") === next;
    btn.classList.toggle("active", isAct);
    if (btn.getAttribute("role") === "tab") {
      btn.setAttribute("aria-selected", String(isAct));
    } else if (isAct) {
      btn.setAttribute("aria-current", "page");
    } else {
      btn.removeAttribute("aria-current");
    }
  });

  if (next === "library") {
    showCollectionsPane(false);
    if (isLoggedIn()) {
      loadFilteredLibrary({ silent: true });
    } else {
      renderLibraryGrid();
    }
  } else if (next === "home") {
    renderGoalWidgets();
    if (isLoggedIn() && !allBooksPayload) loadHomeOverview({ silent: false });
    else if (!isLoggedIn()) renderHome();
  } else if (next === "search") {
    if (!availableSources.length) loadSources();
    renderSearchDiscover();
    if (!options.skipFocus && window.innerWidth > 820 && $("#bkSearchInput") && !searchQuery) {
      $("#bkSearchInput").focus();
    }
  }
}

/* ==================== Home View Rendering ==================== */
function renderHome() {
  const contSec = $("#bkHomeContinueSec");
  const contGrid = $("#bkHomeContinueGrid");
  const recSec = $("#bkHomeRecentSec");
  const recGrid = $("#bkHomeRecentGrid");
  const emptyHero = $("#bkHomeEmpty");
  const guestCard = $("#bkHomeGuestCard");
  const goalSec = $("#bkGoalSection");

  if (!isLoggedIn()) {
    if (contSec) contSec.classList.add("hide");
    if (recSec) recSec.classList.add("hide");
    if (emptyHero) emptyHero.classList.add("hide");
    if (goalSec) goalSec.classList.add("hide");
    if (guestCard) guestCard.classList.remove("hide");
    renderGoalWidgets();
    return;
  }

  if (guestCard) guestCard.classList.add("hide");
  if (goalSec) goalSec.classList.remove("hide");

  const data = allBooksPayload || { books: [], continueReading: [], counts: {} };
  const contList = Array.isArray(data.continueReading) ? data.continueReading : [];
  const books = Array.isArray(data.books) ? data.books : [];

  if (!books.length) {
    if (contSec) contSec.classList.add("hide");
    if (recSec) recSec.classList.add("hide");
    if (emptyHero) emptyHero.classList.remove("hide");
    renderGoalWidgets();
    return;
  }
  if (emptyHero) emptyHero.classList.add("hide");

  if (contSec && contGrid) {
    if (!contList.length) {
      contSec.classList.add("hide");
      contGrid.innerHTML = "";
    } else {
      contSec.classList.remove("hide");
      contGrid.innerHTML = contList.map((b) => {
        const prog = b.progress || {};
        const pct = Math.round(Number(prog.percent || 0));
        const subParts = [];
        if (b.author) subParts.push(b.author);
        if (prog.chapterTitle) subParts.push(prog.chapterTitle);
        else if (b.ext === "pdf") subParts.push("PDF 文档");
        const safeCover = safeAssetUrl(b.coverUrl);
        const pctLabel = b.status === "finished" ? "已读完" : (pct > 0 ? ("已读 " + pct + "%") : "新添加");
        return '<article class="bk-cont-card">' +
          '<div class="bk-cont-bg-clip" aria-hidden="true">' +
            '<div class="bk-cont-blur" data-cover-bg="' + esc(safeCover) + '"></div>' +
            '<div class="bk-cont-scrim"></div>' +
          "</div>" +
          '<div class="bk-cont-inner">' +
            '<div class="bk-cont-cover" data-open-book="' + esc(b.id) + '">' + renderCoverHtml(b, { mini: true }) + "</div>" +
            '<div class="bk-cont-body">' +
              "<div>" +
                '<div class="bk-cont-head">' +
                  '<div class="bk-cont-title" data-open-book="' + esc(b.id) + '">' + esc(b.title) + "</div>" +
                  '<div class="bk-more-wrap">' +
                    '<button type="button" class="bk-more-btn" data-menu-book="' + esc(b.id) + '" data-menu-ctx="continue" aria-label="更多操作" aria-haspopup="menu" aria-expanded="false" title="更多操作">' + ICON_MORE + "</button>" +
                  "</div>" +
                "</div>" +
                '<div class="bk-cont-sub">' + esc(subParts.join(" · ") || b.ext.toUpperCase()) + "</div>" +
              "</div>" +
              '<div class="bk-cont-prog-wrap">' +
                '<div class="bk-cont-track"><div class="bk-cont-fill" style="width:' + Math.min(100, Math.max(2, pct)) + '%"></div></div>' +
                '<span class="bk-cont-pct num">' + esc(pctLabel) + "</span>" +
              "</div>" +
              '<div class="bk-cont-foot">' +
                '<button type="button" class="bk-primary-pill sm" data-open-book="' + esc(b.id) + '">继续阅读</button>' +
              "</div>" +
            "</div>" +
          "</div>" +
        "</article>";
      }).join("");
      contGrid.querySelectorAll(".bk-cont-blur[data-cover-bg]").forEach((el) => {
        const u = safeAssetUrl(el.getAttribute("data-cover-bg") || "");
        if (u) el.style.backgroundImage = 'url("' + u + '")';
      });
      bindCoverFallbacks(contGrid);
      bindBookActions(contGrid);
    }
  }

  if (recSec && recGrid) {
    const recent = [...books].sort((a, b) => Number(b.addedAt || 0) - Number(a.addedAt || 0)).slice(0, 10);
    recSec.classList.remove("hide");
    recGrid.innerHTML = recent.map((b) => renderMiniShelfCard(b)).join("");
    bindCoverFallbacks(recGrid);
    bindBookActions(recGrid);
  }
  renderGoalWidgets();
}

function renderMiniShelfCard(b) {
  const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
  const isNew = b.status === "unread" && pct === 0;
  const badge = b.status === "finished"
    ? '<span class="bk-badge-done">已读完</span>'
    : (isNew ? '<span class="bk-badge-new">新增</span>' : '<span class="bk-badge-pct num">' + pct + "%</span>");
  return '<div class="bk-mini-card" data-open-book="' + esc(b.id) + '">' +
    renderCoverHtml(b, { mini: false }) +
    '<div class="bk-mini-title" title="' + esc(b.title) + '">' + esc(b.title) + "</div>" +
    '<div class="bk-mini-meta">' + badge + "<span>" + esc(String(b.ext || "").toUpperCase()) + "</span></div>" +
  "</div>";
}

/* ==================== Library & Collections Rendering ==================== */
function showCollectionsPane(open) {
  inCollectionsView = !!open;
  if (selectMode) exitSelectMode({ skipRender: true });
  if (!inCollectionsView) colEditMode = false;
  if ($("#bkLibMainPane")) $("#bkLibMainPane").classList.toggle("hide", inCollectionsView);
  if ($("#bkCollectionsPane")) $("#bkCollectionsPane").classList.toggle("hide", !inCollectionsView);
  if (inCollectionsView) {
    renderCollectionsPane();
  }
}

function updateSelectChrome() {
  const books = (libPayload && Array.isArray(libPayload.books)) ? libPayload.books : [];
  const validIds = new Set(books.map((b) => b.id));
  Array.from(selectedBookIds).forEach((id) => {
    if (!validIds.has(id)) selectedBookIds.delete(id);
  });
  const count = selectedBookIds.size;
  if ($("#bkSelBarTop")) $("#bkSelBarTop").classList.toggle("hide", !selectMode);
  if ($("#bkLibMoreBtn")) $("#bkLibMoreBtn").classList.toggle("hide", selectMode || !isLoggedIn());
  if ($("#bkSelCountText")) $("#bkSelCountText").textContent = "已选 " + count + " 本";
  if ($("#bkSelToggleAllBtn")) {
    $("#bkSelToggleAllBtn").textContent = (books.length > 0 && count === books.length) ? "取消全选" : "全选";
  }
  const bar = $("#bkSelectBar");
  if (bar) bar.classList.toggle("hide", !selectMode);
  if ($("#bkSelAddColBtn")) $("#bkSelAddColBtn").disabled = count === 0;
  if ($("#bkSelFinishBtn")) $("#bkSelFinishBtn").disabled = count === 0;
  if ($("#bkSelDeleteBtn")) $("#bkSelDeleteBtn").disabled = count === 0;
}

function enterSelectMode() {
  selectMode = true;
  selectedBookIds.clear();
  updateSelectChrome();
  renderLibraryGrid();
}

function exitSelectMode(opts) {
  const options = opts || {};
  selectMode = false;
  selectedBookIds.clear();
  updateSelectChrome();
  if (!options.skipRender && activeTab === "library" && !inCollectionsView) {
    renderLibraryGrid();
  }
}

function toggleBookSelection(bookId) {
  if (!bookId) return;
  if (selectedBookIds.has(bookId)) selectedBookIds.delete(bookId);
  else selectedBookIds.add(bookId);
  updateSelectChrome();
  renderLibraryGrid();
}

function persistCollectionOrder(nextIds) {
  const prev = currentCollections.slice();
  const seq = ++colOrderSeq;
  const mapById = new Map(currentCollections.map((c) => [c.id, c]));
  currentCollections = nextIds.map((id) => mapById.get(id)).filter(Boolean);
  renderCollectionsPane();
  api("/api/library/collections/reorder", { collectionIds: nextIds }, "PATCH").then((r) => {
    if (seq !== colOrderSeq) return;
    if (r && r.ok && Array.isArray(r.collections)) {
      currentCollections = r.collections;
      renderCollectionsPane();
      notifyLibraryChanged("collection-order");
    } else {
      currentCollections = prev;
      renderCollectionsPane();
      showToast((r && r.detail) || "保存藏书顺序失败", "bad");
    }
  }).catch(() => {
    if (seq !== colOrderSeq) return;
    currentCollections = prev;
    renderCollectionsPane();
    showToast("网络异常，未能保存藏书顺序", "bad");
  });
}

function persistBookManualOrder(nextIds) {
  if (!libPayload || !Array.isArray(libPayload.books)) return;
  const prev = libPayload.books.slice();
  const seq = ++bookOrderSeq;
  const byId = new Map(libPayload.books.map((b) => [b.id, b]));
  libPayload.books = nextIds.map((id) => byId.get(id)).filter(Boolean);
  renderLibraryGrid();
  const endpoint = libCollectionId
    ? ("/api/library/collections/" + encodeURIComponent(libCollectionId) + "/order")
    : "/api/library/books/order";
  api(endpoint, { bookIds: nextIds }, "PATCH").then((r) => {
    if (seq !== bookOrderSeq) return;
    if (!r || !r.ok) {
      libPayload.books = prev;
      renderLibraryGrid();
      showToast((r && r.detail) || "保存排序失败", "bad");
    } else {
      notifyLibraryChanged("book-order");
    }
  }).catch(() => {
    if (seq !== bookOrderSeq) return;
    libPayload.books = prev;
    renderLibraryGrid();
    showToast("网络异常，未能保存排序", "bad");
  });
}

function renderCollectionsPane() {
  const counts = (allBooksPayload && allBooksPayload.counts) || (libPayload && libPayload.counts) || {};
  const listEl = $("#bkCollectionsFlatList");
  const editBtn = $("#bkColEditBtn");
  if (editBtn) editBtn.textContent = colEditMode ? "完成" : "编辑";
  if (!listEl) return;

  const sysGroups = [
    { key: "want", label: "欲读清单", count: Number(counts.want || 0), ico: ICON_SYS_WANT },
    { key: "finished", label: "已读完", count: Number(counts.finished || 0), ico: ICON_SYS_DONE },
    { key: "ebooks", label: "图书", count: Number(counts.ebooks || 0), ico: ICON_SYS_BOOK },
    { key: "pdf", label: "PDF", count: Number(counts.pdf || 0), ico: ICON_SYS_PDF },
  ];

  const sysHtml = sysGroups.map((g) => {
    const cntHtml = g.count > 0 ? '<span class="num">' + g.count + "</span>" : "";
    return '<div class="bk-col-flat-row' + (colEditMode ? " is-locked" : "") + '">' +
      '<button type="button" class="bk-col-row-btn" data-sys-group="' + g.key + '"' + (colEditMode ? " disabled" : "") + ">" +
        '<span class="bk-col-row-main"><span class="bk-col-row-ico">' + g.ico + '</span><span class="bk-col-row-title">' + esc(g.label) + "</span></span>" +
        '<span class="bk-col-row-tail">' + cntHtml + '<span class="bk-chev" aria-hidden="true">›</span></span>' +
      "</button>" +
    "</div>";
  }).join("");

  const customHtml = currentCollections.map((c, idx) => {
    const cnt = Number(c.bookCount || 0);
    const cntHtml = cnt > 0 ? '<span class="num">' + cnt + "</span>" : "";
    if (colEditMode) {
      return '<div class="bk-col-flat-row" data-col-row="' + esc(c.id) + '" draggable="true">' +
        '<button type="button" class="bk-col-minus-btn" data-del-col="' + esc(c.id) + '" aria-label="删除 ' + esc(c.name) + '">−</button>' +
        '<div class="bk-col-row-btn" style="cursor:default">' +
          '<span class="bk-col-row-main"><span class="bk-col-row-ico is-custom">' + ICON_COL_LINES + '</span><span class="bk-col-row-title">' + esc(c.name) + "</span></span>" +
        "</div>" +
        '<div class="bk-col-edit-acts">' +
          '<button type="button" class="bk-col-edit-pill" data-rename-col="' + esc(c.id) + '" data-col-name="' + esc(c.name) + '">改名</button>' +
          '<button type="button" class="bk-manual-btn" data-col-move="-1" data-col-idx="' + idx + '"' + (idx === 0 ? " disabled" : "") + ' aria-label="上移">↑</button>' +
          '<button type="button" class="bk-manual-btn" data-col-move="1" data-col-idx="' + idx + '"' + (idx === currentCollections.length - 1 ? " disabled" : "") + ' aria-label="下移">↓</button>' +
          '<span class="bk-col-drag-ico" aria-hidden="true">≡</span>' +
        "</div>" +
      "</div>";
    }
    return '<div class="bk-col-flat-row">' +
      '<button type="button" class="bk-col-row-btn" data-pick-col="' + esc(c.id) + '" data-col-name="' + esc(c.name) + '">' +
        '<span class="bk-col-row-main"><span class="bk-col-row-ico is-custom">' + ICON_COL_LINES + '</span><span class="bk-col-row-title">' + esc(c.name) + "</span></span>" +
        '<span class="bk-col-row-tail">' + cntHtml + '<span class="bk-chev" aria-hidden="true">›</span></span>' +
      "</button>" +
    "</div>";
  }).join("");

  const addRowHtml = (colEditMode || !currentCollections.length)
    ? '<button type="button" class="bk-col-add-row" id="bkColFlatAddBtn">' +
        '<span class="bk-col-row-ico" style="color:var(--bk-blue)">' + ICON_IOS_PLUS + "</span>" +
        "<span>新建藏书…</span>" +
      "</button>"
    : "";

  listEl.innerHTML = sysHtml + customHtml + addRowHtml;

  listEl.querySelectorAll("button[data-sys-group]").forEach((btn) => {
    btn.onclick = () => {
      const key = btn.getAttribute("data-sys-group") || "all";
      libNavOrigin = "collections";
      libCollectionId = "";
      libStatus = "";
      libExt = "";
      if (key === "want") {
        libStatus = "want";
        libFilterTitle = "欲读清单";
      } else if (key === "finished") {
        libStatus = "finished";
        libFilterTitle = "已读完";
      } else if (key === "ebooks") {
        libExt = "ebooks";
        libFilterTitle = "图书";
      } else if (key === "pdf") {
        libExt = "pdf";
        libFilterTitle = "PDF";
      } else {
        libFilterTitle = "书库";
      }
      showCollectionsPane(false);
      loadFilteredLibrary({ silent: false });
    };
  });

  listEl.querySelectorAll("button[data-pick-col]").forEach((btn) => {
    btn.onclick = () => {
      libNavOrigin = "collections";
      libCollectionId = btn.getAttribute("data-pick-col") || "";
      libStatus = "";
      libExt = "";
      libFilterTitle = btn.getAttribute("data-col-name") || "藏书";
      showCollectionsPane(false);
      loadFilteredLibrary({ silent: false });
    };
  });

  listEl.querySelectorAll("button[data-del-col]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const cid = btn.getAttribute("data-del-col");
      confirmInline(btn, "删除", () => {
        btn.disabled = true;
        apiDelete("/api/library/collections/" + encodeURIComponent(cid)).then((r) => {
          if (r && r.ok) {
            currentCollections = currentCollections.filter((c) => c.id !== cid);
            if (libCollectionId === cid) {
              libCollectionId = "";
              libFilterTitle = "书库";
            }
            showToast("藏书已删除（图书仍在书库中）", "warn");
            renderCollectionsPane();
            refreshAllLibraryData({ silent: true });
          } else {
            btn.disabled = false;
            showToast((r && r.detail) || "删除藏书失败", "bad");
          }
        });
      });
    };
  });

  listEl.querySelectorAll("button[data-rename-col]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      openRenameModal(btn.getAttribute("data-rename-col") || "", btn.getAttribute("data-col-name") || "", "collection");
    };
  });

  listEl.querySelectorAll("button[data-col-move]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const idx = Number(btn.getAttribute("data-col-idx"));
      const delta = Number(btn.getAttribute("data-col-move"));
      const target = idx + delta;
      if (target < 0 || target >= currentCollections.length) return;
      const ids = currentCollections.map((c) => c.id);
      const tmp = ids[idx];
      ids[idx] = ids[target];
      ids[target] = tmp;
      persistCollectionOrder(ids);
    };
  });

  if (colEditMode) {
    listEl.querySelectorAll(".bk-col-flat-row[data-col-row]").forEach((row) => {
      const cid = row.getAttribute("data-col-row") || "";
      row.ondragstart = () => {
        dragColId = cid;
        row.classList.add("is-dragging");
      };
      row.ondragend = () => {
        dragColId = "";
        row.classList.remove("is-dragging");
      };
      row.ondragover = (e) => e.preventDefault();
      row.ondrop = (e) => {
        e.preventDefault();
        if (!dragColId || dragColId === cid) return;
        const ids = currentCollections.map((c) => c.id);
        const fromIdx = ids.indexOf(dragColId);
        const toIdx = ids.indexOf(cid);
        if (fromIdx < 0 || toIdx < 0) return;
        ids.splice(fromIdx, 1);
        ids.splice(toIdx, 0, dragColId);
        dragColId = "";
        persistCollectionOrder(ids);
      };
    });
  }

  const addFlatBtn = $("#bkColFlatAddBtn");
  if (addFlatBtn) addFlatBtn.onclick = () => openNewColModal();
}

function updateLibraryHeaderChrome() {
  const authed = isLoggedIn();
  const isFiltered = authed && !!(libStatus || libExt || libCollectionId);
  if ($("#bkLibTitle")) $("#bkLibTitle").textContent = isFiltered ? libFilterTitle : "书库";
  if ($("#bkLibBackBtn")) $("#bkLibBackBtn").classList.toggle("hide", !isFiltered);
  if ($("#bkLibBackLabel")) $("#bkLibBackLabel").textContent = libNavOrigin === "collections" ? "藏书" : "书库";
  if ($("#bkOpenCollectionsBtn")) $("#bkOpenCollectionsBtn").classList.toggle("hide", !authed || isFiltered);
  const toolbarEl = document.querySelector("#bkLibMainPane .bk-lib-toolbar");
  if (toolbarEl) toolbarEl.classList.toggle("hide", !authed);
  if ($("#bkLibMoreBtn")) $("#bkLibMoreBtn").classList.toggle("hide", !authed || selectMode);
  if ($("#bkActiveFilterChip")) {
    $("#bkActiveFilterChip").classList.toggle("hide", !isFiltered || libNavOrigin === "collections");
    if ($("#bkActiveFilterText")) $("#bkActiveFilterText").textContent = libFilterTitle;
  }
  const total = authed
    ? Number(((allBooksPayload && allBooksPayload.counts) || (libPayload && libPayload.counts) || {}).all || 0)
    : 0;
  if ($("#bkLibTotalCount")) $("#bkLibTotalCount").textContent = String(total);
  updateSelectChrome();
}

function formatFinishedDateHtml(book) {
  const ts = Number(book.finishedAt || book.lastReadAt || book.addedAt || 0);
  if (!ts) return "最近";
  const d = new Date(ts * 1000);
  const nowYear = new Date().getFullYear();
  const y = d.getFullYear();
  const md = (d.getMonth() + 1) + "月" + d.getDate() + "日";
  return y === nowYear ? esc(md) : (esc(y + "年") + "<br>" + esc(md));
}

function renderFinishedTimeline(books, grid) {
  grid.classList.remove("is-list");
  grid.classList.add("is-timeline");
  grid.innerHTML = books.map((b) => {
    const sel = selectedBookIds.has(b.id);
    const selBadge = selectMode
      ? '<span class="bk-sel-badge' + (sel ? " is-on" : "") + '">' + (sel ? "✓" : "") + "</span>"
      : "";
    return '<article class="bk-timeline-row' + (sel ? " is-selected" : "") + '" data-book-row="' + esc(b.id) + '">' +
      '<div class="bk-tl-rail">' +
        '<span class="bk-tl-date">' + formatFinishedDateHtml(b) + "</span>" +
        '<span class="bk-tl-node" aria-hidden="true"></span>' +
      "</div>" +
      '<div class="bk-tl-item">' +
        '<div class="bk-tl-cover" data-open-book="' + esc(b.id) + '">' + selBadge + renderCoverHtml(b, { mini: false }) + "</div>" +
        '<div class="bk-tl-body">' +
          '<div class="bk-tl-title" data-open-book="' + esc(b.id) + '">' + esc(b.title) + "</div>" +
          '<div class="bk-tl-author">' + esc(b.author || "未知作者") + "</div>" +
          '<button type="button" class="bk-tl-done-pill" data-tl-toggle="' + esc(b.id) + '"' + (selectMode ? " disabled" : "") + ">已读完</button>" +
          (selectMode ? "" : (
            '<div class="bk-tl-actions">' +
              '<button type="button" class="bk-more-btn" data-menu-book="' + esc(b.id) + '" aria-label="更多操作" aria-haspopup="menu" aria-expanded="false">' + ICON_MORE + "</button>" +
            "</div>"
          )) +
        "</div>" +
      "</div>" +
    "</article>";
  }).join("");

  grid.querySelectorAll("button[data-tl-toggle]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const bid = btn.getAttribute("data-tl-toggle");
      if (!bid) return;
      btn.disabled = true;
      api("/api/library/books/" + encodeURIComponent(bid), { status: "reading" }, "PATCH").then((r) => {
        if (r && r.ok) {
          showToast("已恢复为在读", "ok");
          refreshAllLibraryData({ silent: true });
          notifyLibraryChanged("status");
        } else {
          btn.disabled = false;
          showToast((r && r.detail) || "操作失败", "bad");
        }
      });
    };
  });
}

function renderLibraryGrid() {
  updateLibraryHeaderChrome();
  const grid = $("#bkLibGrid");
  if (!grid) return;
  if (!isLoggedIn()) {
    if (selectMode) exitSelectMode({ skipRender: true });
    grid.classList.remove("is-timeline", "is-list");
    grid.innerHTML =
      '<div class="bk-empty-hero" style="margin-top:12px">' +
        '<div class="bk-empty-title">登录查看个人书库</div>' +
        '<p class="bk-empty-desc">每位账号拥有独立的私人云书架、自定义藏书、阅读进度与批注记录。</p>' +
        '<div class="bk-empty-actions">' +
          '<button type="button" class="bk-primary-pill" id="bkLibGuestLoginBtn">登录账号</button>' +
          '<button type="button" class="bk-secondary-pill" id="bkLibGuestSearchBtn">先去搜索逛逛</button>' +
        "</div>" +
      "</div>";
    if ($("#bkLibGuestLoginBtn")) $("#bkLibGuestLoginBtn").onclick = () => openAuthOverlay("login", true);
    if ($("#bkLibGuestSearchBtn")) $("#bkLibGuestSearchBtn").onclick = () => setTab("search");
    return;
  }
  const books = (libPayload && Array.isArray(libPayload.books)) ? libPayload.books : [];
  grid.classList.remove("is-timeline");
  grid.classList.toggle("is-list", libViewMode === "list");

  if (!books.length) {
    if (selectMode) exitSelectMode({ skipRender: true });
    const isFiltered = !!(libStatus || libExt || libCollectionId || libQuery);
    let emptySub = "去「搜索」一键获取图书，或点右上角「… → 上传本地图书」。";
    if (libStatus === "want") {
      emptySub = "若要添加到此藏书，请点击任意图书卡片下的「…」并选择“添加到欲读清单”。";
    } else if (libStatus === "finished") {
      emptySub = "读完的图书会自动记录在这里；也可点击图书「…」选择“标记为已读完”。";
    } else if (isFiltered) {
      emptySub = "该藏书或筛选下暂无符合条件的图书。";
    }
    grid.innerHTML =
      '<div class="bk-col-empty">' +
        '<div class="bk-col-empty-title">无图书</div>' +
        '<div class="bk-col-empty-sub">' + esc(emptySub) + "</div>" +
      "</div>";
    return;
  }

  if (libStatus === "finished" && libViewMode !== "list") {
    renderFinishedTimeline(books, grid);
    bindCoverFallbacks(grid);
    bindBookActions(grid);
    return;
  }

  const isManual = libSort === "manual" && !libQuery;
  if (libViewMode === "list") {
    grid.innerHTML = books.map((b, idx) => {
      const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
      const isNew = b.status === "unread" && pct === 0;
      const progBadge = b.status === "finished"
        ? '<span class="bk-badge-done">已读完</span>'
        : (isNew ? '<span class="bk-badge-new">新增</span>' : '<span class="bk-badge-pct num">' + pct + "%</span>");
      const wantTag = b.wantToRead ? '<span class="bk-badge-want">欲读</span>' : "";
      const sel = selectedBookIds.has(b.id);
      const manualHtml = isManual
        ? '<div class="bk-manual-bar">' +
            '<button type="button" class="bk-manual-btn" data-book-move="-1" data-book-idx="' + idx + '"' + (idx === 0 ? " disabled" : "") + ' aria-label="上移">↑</button>' +
            '<button type="button" class="bk-manual-btn" data-book-move="1" data-book-idx="' + idx + '"' + (idx === books.length - 1 ? " disabled" : "") + ' aria-label="下移">↓</button>' +
          "</div>"
        : "";
      const rightAction = selectMode
        ? '<span class="bk-pick-col-check' + (sel ? " is-on" : "") + '">' + (sel ? "✓" : "") + "</span>"
        : manualHtml + '<div class="bk-more-wrap"><button type="button" class="bk-more-btn" data-menu-book="' + esc(b.id) + '" aria-label="更多操作" aria-haspopup="menu" aria-expanded="false">' + ICON_MORE + "</button></div>";
      return '<article class="bk-list-row' + (sel ? " is-selected" : "") + '" data-book-drag="' + esc(b.id) + '"' + (isManual ? ' draggable="true"' : "") + ">" +
        '<div class="bk-list-cover" data-open-book="' + esc(b.id) + '">' + renderCoverHtml(b, { mini: true }) + "</div>" +
        '<div class="bk-list-main" data-open-book="' + esc(b.id) + '">' +
          '<div class="bk-list-title">' + esc(b.title) + "</div>" +
          '<div class="bk-list-sub">' +
            "<span>" + esc(b.author || "未知作者") + "</span>" +
            "<span>" + esc(String(b.ext || "").toUpperCase()) + "</span>" +
            (b.size ? '<span class="num">' + esc(fmt(b.size)) + "</span>" : "") +
            progBadge + wantTag +
          "</div>" +
        "</div>" +
        rightAction +
      "</article>";
    }).join("");
  } else {
    grid.innerHTML = books.map((b, idx) => {
      const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
      const isNew = b.status === "unread" && pct === 0;
      const progBadge = b.status === "finished"
        ? '<span class="bk-badge-done">已读完</span>'
        : (isNew ? '<span class="bk-badge-new">新增</span>' : '<span class="bk-badge-pct num">' + pct + "%</span>");
      const sel = selectedBookIds.has(b.id);
      const selBadge = selectMode
        ? '<span class="bk-sel-badge' + (sel ? " is-on" : "") + '">' + (sel ? "✓" : "") + "</span>"
        : "";
      const manualHtml = (isManual && !selectMode)
        ? '<div class="bk-manual-bar">' +
            '<button type="button" class="bk-manual-btn" data-book-move="-1" data-book-idx="' + idx + '"' + (idx === 0 ? " disabled" : "") + ' aria-label="前移">‹</button>' +
            '<button type="button" class="bk-manual-btn" data-book-move="1" data-book-idx="' + idx + '"' + (idx === books.length - 1 ? " disabled" : "") + ' aria-label="后移">›</button>' +
          "</div>"
        : "";
      const footRight = selectMode
        ? ""
        : manualHtml + '<div class="bk-more-wrap"><button type="button" class="bk-more-btn" data-menu-book="' + esc(b.id) + '" aria-label="更多操作" aria-haspopup="menu" aria-expanded="false">' + ICON_MORE + "</button></div>";
      return '<article class="bk-book-card' + (sel ? " is-selected" : "") + '" data-book-drag="' + esc(b.id) + '"' + (isManual ? ' draggable="true"' : "") + ">" +
        '<button type="button" class="bk-book-cover-btn" data-open-book="' + esc(b.id) + '" title="' + esc(b.title) + '" aria-label="阅读 ' + esc(b.title) + '">' +
          selBadge + renderCoverHtml(b, { mini: false }) +
        "</button>" +
        '<div class="bk-book-foot">' +
          '<div class="bk-book-badges">' + progBadge + "</div>" +
          footRight +
        "</div>" +
      "</article>";
    }).join("");
  }

  if (isManual) {
    grid.querySelectorAll("button[data-book-move]").forEach((btn) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const idx = Number(btn.getAttribute("data-book-idx"));
        const delta = Number(btn.getAttribute("data-book-move"));
        const target = idx + delta;
        if (target < 0 || target >= books.length) return;
        const ids = books.map((b) => b.id);
        const tmp = ids[idx];
        ids[idx] = ids[target];
        ids[target] = tmp;
        persistBookManualOrder(ids);
      };
    });
    grid.querySelectorAll("[data-book-drag]").forEach((card) => {
      const bid = card.getAttribute("data-book-drag") || "";
      card.ondragstart = () => {
        dragBookId = bid;
        card.classList.add("is-dragging");
      };
      card.ondragend = () => {
        dragBookId = "";
        card.classList.remove("is-dragging");
      };
      card.ondragover = (e) => e.preventDefault();
      card.ondrop = (e) => {
        e.preventDefault();
        if (!dragBookId || dragBookId === bid) return;
        const ids = books.map((b) => b.id);
        const fromIdx = ids.indexOf(dragBookId);
        const toIdx = ids.indexOf(bid);
        if (fromIdx < 0 || toIdx < 0) return;
        ids.splice(fromIdx, 1);
        ids.splice(toIdx, 0, dragBookId);
        dragBookId = "";
        persistBookManualOrder(ids);
      };
    });
  }

  bindCoverFallbacks(grid);
  bindBookActions(grid);
}

/* ==================== Data Fetching: Home & Library ==================== */
function loadHomeOverview(opts) {
  if (!isLoggedIn()) return Promise.resolve(null);
  const seq = ++homeLoadSeq;
  const myEpoch = sessionEpoch;
  return api("/api/library?sort=recent").then((res) => {
    if (seq !== homeLoadSeq || myEpoch !== sessionEpoch || !isLoggedIn()) return null;
    if (!res || !res.ok) return null;
    allBooksPayload = res;
    currentCollections = Array.isArray(res.collections) ? res.collections : [];
    renderHome();
    renderSearchDiscover();
    if (inCollectionsView) renderCollectionsPane();
    updateLibraryHeaderChrome();
    return res;
  });
}

function loadFilteredLibrary(opts) {
  if (!isLoggedIn()) {
    renderLibraryGrid();
    return Promise.resolve(null);
  }
  const seq = ++libLoadSeq;
  const myEpoch = sessionEpoch;
  const qs = new URLSearchParams();
  if (libStatus) qs.set("status", libStatus);
  if (libExt) qs.set("ext", libExt);
  if (libQuery) qs.set("q", libQuery);
  if (libCollectionId) qs.set("collection", libCollectionId);
  if (libSort) qs.set("sort", libSort);
  const isUnfilteredRecent = !libStatus && !libExt && !libQuery && !libCollectionId && libSort === "recent";
  return api("/api/library?" + qs.toString()).then((res) => {
    if (seq !== libLoadSeq || myEpoch !== sessionEpoch || !isLoggedIn()) return null;
    if (!res || !res.ok) return null;
    libPayload = res;
    currentCollections = Array.isArray(res.collections) ? res.collections : [];
    if (isUnfilteredRecent) {
      allBooksPayload = res;
      renderHome();
      renderSearchDiscover();
    }
    renderLibraryGrid();
    if (inCollectionsView) renderCollectionsPane();
    return res;
  });
}

function refreshAllLibraryData(opts) {
  if (!isLoggedIn()) return Promise.resolve([null, null]);
  return Promise.all([
    loadHomeOverview(opts),
    loadFilteredLibrary(opts),
  ]);
}

/* ==================== Upload Local Files ==================== */
function handleUploadFiles(fileList) {
  if (!requireLogin("登录后即可上传图书到个人云书库")) return;
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const supported = files.filter((f) => SUPPORTED_LIB_EXT_RE.test(f.name));
  if (!supported.length) {
    showToast("暂不支持该文件格式，支持 EPUB / PDF / MOBI / AZW3 / TXT / FB2 / DOCX 等电子书", "warn");
    return;
  }
  showToast("正在上传 " + supported.length + " 本图书到云书库…", "");
  let okCount = 0;
  let lastBook = null;
  supported.reduce((chain, file) => chain.then(() => (
    apiUpload("/api/library/upload?filename=" + encodeURIComponent(file.name), file).then((r) => {
      if (r && r.ok && r.book) {
        okCount += 1;
        lastBook = r.book;
      } else {
        showToast(((r && r.detail) || "上传失败") + "：" + file.name, "bad");
      }
    })
  )), Promise.resolve()).then(() => {
    if (okCount > 0) {
      showToast("成功入库 " + okCount + " 本图书", "ok");
      refreshAllLibraryData({ silent: true });
      notifyLibraryChanged("upload");
      if (okCount === 1 && lastBook && activeTab === "home") {
        setTab("library");
      }
    }
  });
}

/* ==================== Modals: Rename, New Collection & Batch Pick ==================== */
function openRenameModal(targetId, currentTitle, mode) {
  renameMode = mode === "collection" ? "collection" : "book";
  renameTargetId = targetId || "";
  const bd = $("#bkRenameBackdrop");
  const inp = $("#bkRenameInput");
  if (!bd || !inp || !renameTargetId) return;
  if ($("#bkRenameTitle")) $("#bkRenameTitle").textContent = renameMode === "collection" ? "重命名藏书" : "重新命名图书";
  if ($("#bkRenameLabel")) $("#bkRenameLabel").textContent = renameMode === "collection" ? "藏书名称" : "图书名称";
  inp.maxLength = renameMode === "collection" ? 40 : 200;
  inp.value = currentTitle || "";
  bd.classList.remove("hide");
  openDialogFocus($("#bkRenameBox"), inp);
  setTimeout(() => inp.select(), 20);
}

function closeRenameModal() {
  const bd = $("#bkRenameBackdrop");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  renameTargetId = "";
  renameMode = "book";
  closeDialogFocus($("#bkRenameBox"));
}

function openNewColModal() {
  const bd = $("#bkNewColBackdrop");
  const inp = $("#bkNewColInput");
  if (!bd || !inp) return;
  inp.value = "";
  bd.classList.remove("hide");
  openDialogFocus($("#bkNewColBox"), inp);
}

function closeNewColModal() {
  const bd = $("#bkNewColBackdrop");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  closeDialogFocus($("#bkNewColBox"));
}

function openPickCollectionModal(bookOrBatchIds) {
  const bd = $("#bkPickColBackdrop");
  const sub = $("#bkPickColBookName");
  const inp = $("#bkPickColNewInput");
  if (Array.isArray(bookOrBatchIds)) {
    pickColBatchIds = bookOrBatchIds.slice();
    pickColBookId = "";
    if (!bd || !pickColBatchIds.length) return;
    if (sub) sub.textContent = "已选 " + pickColBatchIds.length + " 本图书";
  } else {
    const book = bookOrBatchIds;
    if (!book || !bd || !book.id) return;
    pickColBookId = book.id;
    pickColBatchIds = [];
    if (sub) sub.textContent = "《" + (book.title || "未命名图书") + "》";
  }
  if (inp) inp.value = "";
  renderPickCollectionList();
  bd.classList.remove("hide");
  openDialogFocus($("#bkPickColBox"), inp || $("#btnClosePickCol"));
}

function closePickCollectionModal() {
  const bd = $("#bkPickColBackdrop");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  pickColBookId = "";
  pickColBatchIds = [];
  closeDialogFocus($("#bkPickColBox"));
}

function renderPickCollectionList() {
  const list = $("#bkPickColList");
  if (!list) return;
  const isBatch = pickColBatchIds.length > 0;
  const book = isBatch ? null : findBookById(pickColBookId);
  if (!isBatch && !book) return;
  const colIds = isBatch ? [] : (Array.isArray(book.collectionIds) ? book.collectionIds : []);
  if (!currentCollections.length) {
    list.innerHTML = '<div class="bk-pick-empty">还没有自定义书单，在下方输入名称即可创建并加入。</div>';
    return;
  }
  list.innerHTML = currentCollections.map((c) => {
    const checked = !isBatch && colIds.includes(c.id);
    return '<button type="button" class="bk-pick-col-row" data-modal-toggle-col="' + esc(c.id) + '" data-in-col="' + (checked ? "1" : "0") + '">' +
      "<span>" + esc(c.name) + "</span>" +
      '<span class="bk-pick-col-meta">' +
        '<span class="bk-pick-col-cnt num">' + Number(c.bookCount || 0) + "</span>" +
        '<span class="bk-pick-col-check' + (checked ? " is-on" : "") + '">' + (checked ? "✓" : "") + "</span>" +
      "</span>" +
    "</button>";
  }).join("");

  list.querySelectorAll("button[data-modal-toggle-col]").forEach((btn) => {
    btn.onclick = () => {
      const cid = btn.getAttribute("data-modal-toggle-col");
      const inCol = btn.getAttribute("data-in-col") === "1";
      if (!cid) return;
      if (isBatch) {
        btn.disabled = true;
        api("/api/library/books/batch", { bookIds: pickColBatchIds, action: "add_collection", collectionId: cid }).then((r) => {
          btn.disabled = false;
          if (r && r.ok) {
            showToast("已将 " + pickColBatchIds.length + " 本图书添加到藏书", "ok");
            closePickCollectionModal();
            exitSelectMode({ skipRender: true });
            refreshAllLibraryData({ silent: true });
            notifyLibraryChanged("collection");
          } else {
            showToast((r && r.detail) || "批量添加失败", "bad");
          }
        });
        return;
      }
      if (!pickColBookId) return;
      btn.disabled = true;
      const req = inCol
        ? apiDelete("/api/library/collections/" + encodeURIComponent(cid) + "/books/" + encodeURIComponent(pickColBookId))
        : api("/api/library/collections/" + encodeURIComponent(cid) + "/books", { bookId: pickColBookId });
      req.then((r) => {
        if (r && r.ok) {
          const curBook = findBookById(pickColBookId);
          if (curBook) {
            const nextIds = new Set(Array.isArray(curBook.collectionIds) ? curBook.collectionIds : []);
            if (inCol) nextIds.delete(cid);
            else nextIds.add(cid);
            curBook.collectionIds = Array.from(nextIds);
          }
          showToast(inCol ? "已从书单移除" : "已添加到藏书", "ok");
          refreshAllLibraryData({ silent: true }).then(() => renderPickCollectionList());
          notifyLibraryChanged("collection");
          renderPickCollectionList();
        } else {
          btn.disabled = false;
          showToast((r && r.detail) || "操作失败", "bad");
        }
      });
    };
  });
}

/* ==================== Search, Per-User History & Goal Sync ==================== */
function searchHistStorageKey() {
  const u = appState.currentUser;
  return SEARCH_HIST_PREFIX + (u && u.id ? u.id : "guest");
}

function saveLocalSearchHistory(list) {
  const clean = (Array.isArray(list) ? list : [])
    .filter((s) => typeof s === "string" && s.trim())
    .slice(0, 12);
  userSearchHistory = clean;
  try {
    localStorage.setItem(searchHistStorageKey(), JSON.stringify(clean));
  } catch (_) { }
}

function syncSearchHistoryToServer(list) {
  if (!isLoggedIn()) return;
  api("/api/auth/profile", { searchHistory: (list || []).slice(0, 12) }, "PUT").catch(() => {});
}

function syncReadingGoalToServer(goalPayload) {
  if (!isLoggedIn() || !goalPayload) return;
  api("/api/auth/profile", { readingGoal: goalPayload }, "PUT").catch(() => {});
}

function loadSearchHistory() {
  try {
    const key = searchHistStorageKey();
    let raw = JSON.parse(localStorage.getItem(key) || "null");
    if (!Array.isArray(raw) && appState.currentUser && appState.currentUser.id === "__local__") {
      raw = JSON.parse(localStorage.getItem(LEGACY_SEARCH_HIST_KEY) || "null");
      if (Array.isArray(raw)) {
        localStorage.setItem(key, JSON.stringify(raw.slice(0, 12)));
        localStorage.removeItem(LEGACY_SEARCH_HIST_KEY);
      }
    }
    if (Array.isArray(raw)) {
      userSearchHistory = raw.filter((s) => typeof s === "string" && s.trim()).slice(0, 12);
      return userSearchHistory;
    }
  } catch (_) { }
  return Array.isArray(userSearchHistory) ? userSearchHistory.slice(0, 12) : [];
}

function loadUserProfile() {
  if (!isLoggedIn()) {
    userSearchHistory = loadSearchHistory();
    setReadingStatsUser("", null, null);
    renderSearchHistoryChips();
    return Promise.resolve(null);
  }
  const uid = appState.currentUser ? appState.currentUser.id : "";
  const seq = ++profileLoadSeq;
  const myEpoch = sessionEpoch;
  return api("/api/auth/profile").then((res) => {
    if (seq !== profileLoadSeq || myEpoch !== sessionEpoch || !isLoggedIn()) return null;
    if (!res || !res.ok) {
      setReadingStatsUser(uid, null, syncReadingGoalToServer);
      renderSearchHistoryChips();
      return null;
    }
    const srvHist = Array.isArray(res.searchHistory) ? res.searchHistory : [];
    const localHist = loadSearchHistory();
    if (srvHist.length) {
      saveLocalSearchHistory(srvHist);
    } else if (localHist.length) {
      saveLocalSearchHistory(localHist);
      syncSearchHistoryToServer(localHist);
    } else {
      saveLocalSearchHistory([]);
    }
    renderSearchHistoryChips();
    setReadingStatsUser(uid, res.readingGoal || null, syncReadingGoalToServer);
    return res;
  }).catch(() => null);
}

function pushSearchHistory(q) {
  const clean = (q || "").trim();
  if (!clean) return;
  const list = loadSearchHistory().filter((item) => item.toLowerCase() !== clean.toLowerCase());
  list.unshift(clean);
  const sliced = list.slice(0, 12);
  saveLocalSearchHistory(sliced);
  syncSearchHistoryToServer(sliced);
  renderSearchHistoryChips();
}

function renderSearchHistoryChips() {
  const hist = loadSearchHistory();
  const sec = $("#bkDiscoverHistorySec");
  const wrap = $("#bkHistoryChips");
  if (!sec || !wrap) return;
  if (!hist.length) {
    sec.classList.add("hide");
    wrap.innerHTML = "";
    return;
  }
  sec.classList.remove("hide");
  wrap.innerHTML = hist.map((kw) => (
    '<button type="button" class="bk-kw-chip" data-kw="' + esc(kw) + '">' + esc(kw) + "</button>"
  )).join("");
  wrap.querySelectorAll("button[data-kw]").forEach((btn) => {
    btn.onclick = () => triggerSearch(btn.getAttribute("data-kw") || "");
  });
}

function renderCategoryRecommendations() {
  const pillsWrap = $("#bkCatPills");
  const grid = $("#bkCatRecGrid");
  if (!pillsWrap || !grid) return;
  const activeCat = CATEGORY_RECOMMENDATIONS.find((c) => c.id === activeRecCatId) || CATEGORY_RECOMMENDATIONS[0];
  activeRecCatId = activeCat.id;

  pillsWrap.innerHTML = CATEGORY_RECOMMENDATIONS.map((c) => {
    const isAct = c.id === activeCat.id;
    return '<button type="button" class="bk-cat-pill' + (isAct ? " active" : "") + '" data-rec-cat="' + esc(c.id) + '" role="tab" aria-selected="' + String(isAct) + '">' +
      esc(c.label) +
    "</button>";
  }).join("");

  pillsWrap.querySelectorAll("button[data-rec-cat]").forEach((btn) => {
    btn.onclick = () => {
      const nextId = btn.getAttribute("data-rec-cat");
      if (!nextId || nextId === activeRecCatId) return;
      activeRecCatId = nextId;
      renderCategoryRecommendations();
    };
  });

  grid.innerHTML = activeCat.books.map((b) => {
    const coverBook = { ...b, coverUrl: b.coverUrl || ("/static/covers/" + b.id + ".jpg") };
    return '<button type="button" class="bk-rec-card" data-rec-title="' + esc(b.title) + '">' +
      '<div class="bk-rec-cover">' + renderCoverHtml(coverBook, { mini: true }) + "</div>" +
      '<div class="bk-rec-body">' +
        '<div class="bk-rec-title">' + esc(b.title) + "</div>" +
        '<div class="bk-rec-author">' + esc(b.author) + "</div>" +
        '<div class="bk-rec-tags"><span class="bk-rec-tag">' + esc(b.tag) + "</span></div>" +
      "</div>" +
      '<span class="bk-rec-chev" aria-hidden="true">›</span>' +
    "</button>";
  }).join("");

  bindCoverFallbacks(grid);
  grid.querySelectorAll("button[data-rec-title]").forEach((btn) => {
    btn.onclick = () => triggerSearch(btn.getAttribute("data-rec-title") || "");
  });
}

function renderSearchDiscover() {
  renderSearchHistoryChips();
  renderCategoryRecommendations();
}

function loadSources() {
  return api("/api/sources").then((res) => {
    if (!res || !res.ok || !Array.isArray(res.sources)) return;
    availableSources = res.sources;
    const onlineSources = availableSources.filter((s) => s.kind === "online");
    if (onlineSources.length < 2) {
      activeSource = "auto";
    } else if (activeSource !== "auto" && !onlineSources.some((s) => s.id === activeSource)) {
      activeSource = "auto";
    }
    renderSourcePills();
  });
}

function renderSourcePills() {
  const wrap = $("#bkSourcePills");
  if (!wrap) return;
  const onlineSources = availableSources.filter((s) => s.kind === "online");
  // Single-source mode (default): hide source switcher completely for pure Apple Books UI
  if (onlineSources.length < 2) {
    wrap.classList.add("hide");
    wrap.innerHTML = "";
    return;
  }
  wrap.classList.remove("hide");
  const tabs = [{ id: "auto", name: "全部" }].concat(onlineSources);
  wrap.innerHTML = tabs.map((s) => {
    const active = s.id === activeSource;
    return '<button type="button" class="bk-source-pill' + (active ? " active" : "") + '" data-bk-source="' + esc(s.id) + '" role="tab" aria-selected="' + String(active) + '">' +
      "<span>" + esc(s.name) + "</span>" +
    "</button>";
  }).join("");
  wrap.querySelectorAll("button[data-bk-source]").forEach((btn) => {
    btn.onclick = () => {
      const next = btn.getAttribute("data-bk-source") || "auto";
      if (next === activeSource) return;
      activeSource = next;
      renderSourcePills();
      if (searchQuery) {
        runSourceSearch(1, false);
      }
    };
  });
}

function triggerSearch(kw) {
  const inp = $("#bkSearchInput");
  if (inp) inp.value = kw;
  searchQuery = (kw || "").trim();
  updateSearchClearVisibility();
  if (!searchQuery) {
    showDiscoverState();
    return;
  }
  pushSearchHistory(searchQuery);
  runSourceSearch(1, false);
}

function updateSearchClearVisibility() {
  const inp = $("#bkSearchInput");
  const clr = $("#bkSearchClear");
  if (clr && inp) clr.classList.toggle("hide", !inp.value.trim());
}

function showDiscoverState() {
  searchItems = [];
  searchPage = 1;
  searchHasMore = false;
  if ($("#bkSearchDiscover")) $("#bkSearchDiscover").classList.remove("hide");
  if ($("#bkSearchResultArea")) $("#bkSearchResultArea").classList.add("hide");
  renderSearchDiscover();
}

function runSourceSearch(page, append) {
  const q = searchQuery.trim();
  if (!q) {
    showDiscoverState();
    return;
  }
  searchLoading = true;
  const mySeq = ++searchSeq;
  if ($("#bkSearchDiscover")) $("#bkSearchDiscover").classList.add("hide");
  if ($("#bkSearchResultArea")) $("#bkSearchResultArea").classList.remove("hide");

  if ($("#bkSearchStatus")) {
    $("#bkSearchStatus").textContent = append ? "正在加载更多结果…" : ("正在搜索 “" + q + "”…");
  }
  if (!append && $("#bkSearchResultList")) {
    $("#bkSearchResultList").innerHTML = '<div class="bk-empty-box" style="border:0;border-radius:0">正在搜索图书…</div>';
  }
  if ($("#bkLoadMoreWrap")) $("#bkLoadMoreWrap").classList.add("hide");

  const qs = new URLSearchParams({
    q,
    source: activeSource || "auto",
    page: String(page || 1),
    limit: "20",
  });
  if (searchExt) qs.set("ext", searchExt);

  api("/api/sources/search?" + qs.toString()).then((res) => {
    if (mySeq !== searchSeq) return;
    searchLoading = false;
    if (!res || !res.ok) {
      const errMsg = (res && res.detail) || "暂未检索到结果，请稍后重试";
      if ($("#bkSearchStatus")) $("#bkSearchStatus").textContent = errMsg;
      if (!append && $("#bkSearchResultList")) {
        $("#bkSearchResultList").innerHTML = '<div class="bk-empty-box" style="border:0;border-radius:0">' + esc(errMsg) + "</div>";
      }
      return;
    }
    const items = Array.isArray(res.items) ? res.items : [];
    searchPage = Number(res.page || page || 1);
    searchHasMore = !!res.hasMore;
    searchItems = append ? searchItems.concat(items) : items;
    if ($("#bkSearchStatus")) {
      $("#bkSearchStatus").textContent = "找到 " + searchItems.length + " 条结果" + (searchHasMore ? "（可继续加载）" : "");
    }
    renderSearchResults();
  }).catch(() => {
    if (mySeq !== searchSeq) return;
    searchLoading = false;
    if ($("#bkSearchStatus")) $("#bkSearchStatus").textContent = "网络连接异常，请稍后重试";
  });
}

function findJobForRef(ref) {
  return userJobs.find((j) => j.ref === ref && (j.status === "queued" || j.status === "running")) || null;
}

function findDoneBookForRef(ref) {
  const j = userJobs.find((x) => x.ref === ref && x.mode === "library" && x.status === "done" && x.bookId);
  return j ? j.bookId : "";
}

function formatSizeText(sz) {
  if (!sz) return "";
  if (typeof sz === "number") return fmt(sz);
  const n = Number(sz);
  if (isFinite(n) && n > 1024 && /^\d+$/.test(String(sz).trim())) return fmt(n);
  return String(sz);
}

function renderSearchResults() {
  const list = $("#bkSearchResultList");
  if (!list) return;
  if (!searchItems.length) {
    list.innerHTML = '<div class="bk-empty-box" style="border:0;border-radius:0">没有找到相关图书，试试更换关键词或格式筛选。</div>';
    if ($("#bkLoadMoreWrap")) $("#bkLoadMoreWrap").classList.add("hide");
    return;
  }

  list.innerHTML = searchItems.map((it, idx) => {
    const extUpper = String(it.ext || "").toUpperCase();
    const sizeText = formatSizeText(it.size);
    const metaBits = [];
    if (extUpper) metaBits.push('<span class="bk-ext-tag">' + esc(extUpper) + "</span>");
    if (it.year) metaBits.push("<span>" + esc(it.year) + "</span>");
    if (sizeText) metaBits.push('<span class="num">' + esc(sizeText) + "</span>");
    if (it.language) metaBits.push("<span>" + esc(it.language) + "</span>");

    const readyBookId = it.inLibraryBookId || findDoneBookForRef(it.id);
    const activeJob = findJobForRef(it.id);
    let actBtn = "";
    if (readyBookId) {
      actBtn = '<button type="button" class="bk-act-pill is-read" data-res-read="' + esc(readyBookId) + '">阅读</button>';
    } else if (activeJob) {
      actBtn = '<button type="button" class="bk-act-pill is-busy" disabled>' + (activeJob.mode === "local" ? "下载中…" : "入库中…") + "</button>";
    } else if (it.canIngest !== false) {
      actBtn = '<button type="button" class="bk-act-pill is-get" data-res-get="' + idx + '">获取</button>';
    } else {
      actBtn = '<button type="button" class="bk-act-pill is-dl" data-res-dl="' + idx + '">下载</button>';
    }

    return '<article class="bk-result-row">' +
      '<div class="bk-res-cover">' + renderCoverHtml(it, { mini: true }) + "</div>" +
      '<div class="bk-res-body">' +
        '<div class="bk-res-title">' + esc(it.title || "未命名图书") + "</div>" +
        '<div class="bk-res-author">' + esc(it.author || "未知作者") + "</div>" +
        '<div class="bk-res-meta">' + metaBits.join("") + "</div>" +
      "</div>" +
      '<div class="bk-res-action">' + actBtn + "</div>" +
    "</article>";
  }).join("");

  bindCoverFallbacks(list);

  list.querySelectorAll("button[data-res-read]").forEach((btn) => {
    btn.onclick = () => openReader(btn.getAttribute("data-res-read"));
  });

  list.querySelectorAll("button[data-res-get]").forEach((btn) => {
    btn.onclick = () => {
      const idx = Number(btn.getAttribute("data-res-get"));
      const item = searchItems[idx];
      if (!item) return;
      const runFetch = () => {
        btn.disabled = true;
        btn.className = "bk-act-pill is-busy";
        btn.textContent = "入库中…";
        api("/api/library/fetch", {
          id: item.id,
          source: item.source || (activeSource === "auto" ? "catalog" : activeSource),
          title: item.title || "",
          author: item.author || "",
          ext: item.ext || "",
        }).then((r) => {
          if (!r || !r.ok) {
            showToast((r && r.detail) || "获取失败，请稍后重试", "bad");
            renderSearchResults();
            return;
          }
          if (r.ready && r.book && r.book.id) {
            item.inLibraryBookId = r.book.id;
            showToast("已加入云书库，点击「阅读」即可开始", "ok");
            renderSearchResults();
            refreshAllLibraryData({ silent: true });
            notifyLibraryChanged("fetch-ready");
          } else {
            showToast("正在后台获取《" + (item.title || "图书") + "》入库…", "");
            pollUserJobs(4);
          }
        });
      };
      if (!requireLogin("登录后即可将图书入库到个人书架", runFetch)) return;
      runFetch();
    };
  });

  list.querySelectorAll("button[data-res-dl]").forEach((btn) => {
    btn.onclick = () => {
      const idx = Number(btn.getAttribute("data-res-dl"));
      const item = searchItems[idx];
      if (!item) return;
      const runDl = () => {
        btn.disabled = true;
        btn.className = "bk-act-pill is-busy";
        btn.textContent = "下载中…";
        api("/api/sources/download", {
          id: item.id,
          source: item.source || (activeSource === "auto" ? "catalog" : activeSource),
          title: item.title || "",
          author: item.author || "",
        }).then((r) => {
          if (!r || !r.ok) {
            showToast((r && r.detail) || "下载请求失败", "bad");
            renderSearchResults();
            return;
          }
          if (r.ready && r.downloadUrl) {
            triggerFileDownload(r.downloadUrl);
            renderSearchResults();
          } else {
            showToast("正在后台准备文件下载…", "");
            pollUserJobs(4);
          }
        });
      };
      if (!requireLogin("登录后即可下载图书文件", runDl)) return;
      runDl();
    };
  });

  if ($("#bkLoadMoreWrap")) {
    $("#bkLoadMoreWrap").classList.toggle("hide", !searchHasMore);
  }
}

/* ==================== Sanitized User Library Jobs Polling ==================== */
function renderJobsBanner() {
  const wrap = $("#bkJobsBanner");
  const inner = $("#bkJobsBannerInner");
  if (!wrap || !inner) return;
  const active = userJobs.filter((j) => j.status === "queued" || j.status === "running");
  if (!active.length) {
    wrap.classList.add("hide");
    inner.innerHTML = "";
    return;
  }
  wrap.classList.remove("hide");
  inner.innerHTML = active.slice(0, 3).map((j) => (
    '<div class="bk-job-row">' +
      '<span class="bk-job-title"><span class="bk-job-dot"></span><span>' +
        (j.mode === "local" ? "正在准备下载 " : "正在获取入库 ") +
        "《" + esc(j.title || "电子书") + "》" +
      "</span></span>" +
      '<span class="small">' + (j.status === "running" ? "处理中…" : "排队中…") + "</span>" +
    "</div>"
  )).join("");
}

function pollUserJobs(kickRetries) {
  if (jobPollTimer) {
    clearTimeout(jobPollTimer);
    jobPollTimer = null;
  }
  if (!isLoggedIn()) return Promise.resolve(null);
  const myEpoch = sessionEpoch;
  const retries = typeof kickRetries === "number" ? kickRetries : (kickRetries ? 4 : 0);
  const hadActiveBefore = userJobs.some((j) => j.status === "queued" || j.status === "running");
  return api("/api/library/jobs").then((res) => {
    if (myEpoch !== sessionEpoch || !isLoggedIn()) return;
    if (res === null) {
      // null indicates HTTP 401 or unrecoverable auth failure; stop polling cleanly
      return;
    }
    if (!res || !res.ok || !Array.isArray(res.jobs)) {
      if (hadActiveBefore || retries > 0) {
        jobPollTimer = setTimeout(() => pollUserJobs(Math.max(0, retries - 1)), 3000);
      }
      return;
    }
    const prevActive = new Set(userJobs.filter((j) => j.status === "queued" || j.status === "running").map((j) => j.id));
    userJobs = res.jobs;
    let shouldRefreshLib = false;

    if (notifiedJobs.size > 200) {
      notifiedJobs.clear();
    }

    for (const j of userJobs) {
      if ((j.status === "done" || j.status === "error") && prevActive.has(j.id) && !notifiedJobs.has(j.id)) {
        notifiedJobs.add(j.id);
        if (j.status === "done") {
          if (j.mode === "library" && j.bookId) {
            shouldRefreshLib = true;
            searchItems.forEach((it) => {
              if (it.id === j.ref) it.inLibraryBookId = j.bookId;
            });
            showToast("《" + (j.title || "图书") + "》已入库，点击即可阅读", "ok");
            notifyLibraryChanged("job-done");
          } else if (j.mode === "local" && j.downloadUrl) {
            showToast("《" + (j.title || "文件") + "》已就绪，开始下载", "ok");
            triggerFileDownload(j.downloadUrl);
          }
        } else {
          showToast(j.error || "获取图书失败，请稍后重试", "bad");
        }
      }
    }

    const sig = userJobs.map((j) => j.id + ":" + j.status + ":" + (j.bookId || "")).join("|");
    const jobsChanged = sig !== lastJobsSig;
    lastJobsSig = sig;

    renderJobsBanner();
    if (jobsChanged && searchItems.length) renderSearchResults();
    if (shouldRefreshLib) refreshAllLibraryData({ silent: true });

    const hasActive = userJobs.some((j) => j.status === "queued" || j.status === "running");
    if (hasActive) {
      jobPollTimer = setTimeout(() => pollUserJobs(0), 2000);
    } else if (retries > 0) {
      jobPollTimer = setTimeout(() => pollUserJobs(retries - 1), 2200);
    }
  }).catch(() => {
    if (hadActiveBefore || retries > 0) {
      jobPollTimer = setTimeout(() => pollUserJobs(Math.max(0, retries - 1)), 3500);
    }
  });
}

/* ==================== Deep Link & Boot ==================== */
function handleInitialHash() {
  const hash = String(window.location.hash || "").trim();
  if (hash.startsWith("#read/")) {
    const bookId = decodeURIComponent(hash.slice(6)).trim();
    if (bookId) {
      if (isLoggedIn()) {
        openReader(bookId);
      } else {
        requireLogin("登录后即可打开阅读", () => openReader(bookId));
      }
      try { history.replaceState(null, "", window.location.pathname); } catch (_) { }
      return;
    }
  }
  if (hash === "#library") setTab("library", { skipFocus: true });
  else if (hash === "#search") setTab("search", { skipFocus: true });
  else setTab(activeTab || "home", { skipFocus: true });
}

function applyGuestUi() {
  sessionEpoch += 1;
  homeLoadSeq += 1;
  libLoadSeq += 1;
  profileLoadSeq += 1;
  pendingPostLoginAction = null;
  closeReader();
  closeAccountSheet();
  if (jobPollTimer) {
    clearTimeout(jobPollTimer);
    jobPollTimer = null;
  }
  allBooksPayload = null;
  libPayload = null;
  currentCollections = [];
  userJobs = [];
  lastJobsSig = "";
  userSearchHistory = loadSearchHistory();
  setReadingStatsUser("", null, null);
  renderAccountChrome(appState.authInfo);
  renderJobsBanner();
  renderHome();
  renderLibraryGrid();
  renderSearchDiscover();
  if (searchItems.length) {
    searchItems = searchItems.map((it) => ({ ...it, inLibraryBookId: "" }));
    renderSearchResults();
  }
}

function bootBooksApp(me) {
  sessionEpoch += 1;
  renderAccountChrome(me || appState.authInfo);
  if (!appBooted) {
    appBooted = true;
  }
  loadUserProfile();
  refreshAllLibraryData({ silent: true });
  loadSources();
  pollUserJobs(false);
  if (searchQuery) {
    runSourceSearch(1, false);
  }
  if (typeof pendingPostLoginAction === "function") {
    const fn = pendingPostLoginAction;
    pendingPostLoginAction = null;
    setTimeout(() => fn(), 50);
  } else {
    handleInitialHash();
  }
}

/* ==================== Wire All UI Events ==================== */
async function initBooksUi() {
  try {
    const savedView = localStorage.getItem(VIEW_MODE_KEY);
    if (savedView === "list" || savedView === "grid") libViewMode = savedView;
  } catch (_) { }

  applyBooksTheme(document.documentElement.getAttribute("data-theme") || "dark", false);

  // Theme buttons (desktop + mobile)
  const toggleTheme = () => {
    const cur = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
    applyBooksTheme(cur === "light" ? "dark" : "light", true);
  };
  if ($("#bkDeskThemeBtn")) $("#bkDeskThemeBtn").onclick = toggleTheme;
  if ($("#bkMobThemeBtn")) $("#bkMobThemeBtn").onclick = toggleTheme;

  // Account modal triggers (always visible desktop + mobile Home top-right)
  if ($("#bkDeskAccountBtn")) $("#bkDeskAccountBtn").onclick = openAccountSheet;
  if ($("#bkMobAccountBtn")) $("#bkMobAccountBtn").onclick = openAccountSheet;
  if ($("#btnCloseAccountSheet")) $("#btnCloseAccountSheet").onclick = closeAccountSheet;
  if ($("#bkAccountBackdrop")) {
    $("#bkAccountBackdrop").onclick = (e) => {
      if (e.target === $("#bkAccountBackdrop")) closeAccountSheet();
    };
  }
  if ($("#bkGuestLoginBtn")) $("#bkGuestLoginBtn").onclick = () => openAuthOverlay("login", true);
  if ($("#bkGuestExploreBtn")) $("#bkGuestExploreBtn").onclick = () => setTab("search");

  // Reading goal buttons & Modal
  const guardGoalModal = () => {
    if (!requireLogin("登录后即可设置并同步每日阅读目标")) return;
    openGoalModal();
  };
  if ($("#bkDeskGoalBtn")) $("#bkDeskGoalBtn").onclick = guardGoalModal;
  if ($("#bkMobGoalBtn")) $("#bkMobGoalBtn").onclick = guardGoalModal;
  if ($("#bkGoalFootBtn")) $("#bkGoalFootBtn").onclick = guardGoalModal;
  if ($("#btnCloseGoalModal")) $("#btnCloseGoalModal").onclick = closeGoalModal;
  if ($("#btnCancelGoalModal")) $("#btnCancelGoalModal").onclick = closeGoalModal;
  if ($("#bkGoalModalBackdrop")) {
    $("#bkGoalModalBackdrop").onclick = (e) => {
      if (e.target === $("#bkGoalModalBackdrop")) closeGoalModal();
    };
  }
  document.querySelectorAll("#bkGoalPresets button[data-goal-preset]").forEach((btn) => {
    btn.onclick = () => syncGoalModalPresets(btn.getAttribute("data-goal-preset"));
  });
  if ($("#bkGoalCustomInput")) {
    $("#bkGoalCustomInput").oninput = () => syncGoalModalPresets($("#bkGoalCustomInput").value);
  }
  if ($("#btnGoalDec")) {
    $("#btnGoalDec").onclick = () => {
      const cur = Number($("#bkGoalCustomInput") && $("#bkGoalCustomInput").value) || 30;
      syncGoalModalPresets(cur - 5);
    };
  }
  if ($("#btnGoalInc")) {
    $("#btnGoalInc").onclick = () => {
      const cur = Number($("#bkGoalCustomInput") && $("#bkGoalCustomInput").value) || 30;
      syncGoalModalPresets(cur + 5);
    };
  }
  if ($("#bkGoalModalForm")) {
    $("#bkGoalModalForm").onsubmit = (e) => {
      e.preventDefault();
      const val = Math.max(5, Math.min(480, Math.round(Number($("#bkGoalCustomInput") && $("#bkGoalCustomInput").value) || 30)));
      setDailyReadingGoal(val);
      closeGoalModal();
      renderGoalWidgets();
      showToast("每日阅读目标已设为 " + val + " 分钟", "ok");
    };
  }
  window.addEventListener("zweb:reading-stats", renderGoalWidgets);

  // Tab navigation (desktop + mobile)
  document.querySelectorAll("[data-bk-tab]").forEach((btn) => {
    btn.onclick = () => setTab(btn.getAttribute("data-bk-tab") || "home");
  });
  if ($("#bkBrandHome")) $("#bkBrandHome").onclick = () => setTab("home");
  if ($("#bkHomeGoLibrary")) $("#bkHomeGoLibrary").onclick = () => setTab("library");
  if ($("#bkEmptyGoSearch")) $("#bkEmptyGoSearch").onclick = () => setTab("search");

  // Upload triggers
  const triggerUpload = () => {
    if (!requireLogin("登录后即可上传图书到个人云书库")) return;
    const inp = $("#bkFileInput");
    if (inp) {
      inp.value = "";
      inp.click();
    }
  };
  if ($("#bkDeskUploadBtn")) $("#bkDeskUploadBtn").onclick = triggerUpload;
  if ($("#bkEmptyUpload")) $("#bkEmptyUpload").onclick = triggerUpload;
  if ($("#bkFileInput")) {
    $("#bkFileInput").onchange = (e) => handleUploadFiles(e.target.files);
  }

  // Drag & drop upload on library grid
  const libGrid = $("#bkLibGrid");
  if (libGrid) {
    ["dragenter", "dragover"].forEach((ev) => {
      libGrid.addEventListener(ev, (e) => {
        e.preventDefault();
        libGrid.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach((ev) => {
      libGrid.addEventListener(ev, (e) => {
        e.preventDefault();
        libGrid.classList.remove("is-dragover");
      });
    });
    libGrid.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files) {
        handleUploadFiles(e.dataTransfer.files);
      }
    });
  }

  // Library top-right `...` unified frosted portal
  if ($("#bkLibMoreBtn")) {
    $("#bkLibMoreBtn").onclick = (e) => {
      e.stopPropagation();
      openLibraryMoreMenu($("#bkLibMoreBtn"));
    };
  }

  // Collections navigation & inline Edit mode
  if ($("#bkOpenCollectionsBtn")) {
    $("#bkOpenCollectionsBtn").onclick = () => {
      colEditMode = false;
      showCollectionsPane(true);
    };
  }
  if ($("#bkColBackBtn")) {
    $("#bkColBackBtn").onclick = () => {
      colEditMode = false;
      showCollectionsPane(false);
    };
  }
  if ($("#bkColEditBtn")) {
    $("#bkColEditBtn").onclick = () => {
      colEditMode = !colEditMode;
      renderCollectionsPane();
    };
  }
  const clearLibFilter = () => {
    const returnToCols = libNavOrigin === "collections";
    libNavOrigin = "root";
    libStatus = "";
    libExt = "";
    libCollectionId = "";
    libFilterTitle = "书库";
    if (selectMode) exitSelectMode({ skipRender: true });
    if (returnToCols) {
      showCollectionsPane(true);
    } else {
      loadFilteredLibrary({ silent: false });
    }
  };
  if ($("#bkLibBackBtn")) $("#bkLibBackBtn").onclick = clearLibFilter;
  if ($("#bkActiveFilterChip")) $("#bkActiveFilterChip").onclick = clearLibFilter;

  // Multi-select header & bottom action dock
  if ($("#bkSelDoneBtn")) $("#bkSelDoneBtn").onclick = () => exitSelectMode();
  if ($("#bkSelToggleAllBtn")) {
    $("#bkSelToggleAllBtn").onclick = () => {
      const books = (libPayload && Array.isArray(libPayload.books)) ? libPayload.books : [];
      if (!books.length) return;
      if (selectedBookIds.size === books.length) selectedBookIds.clear();
      else books.forEach((b) => selectedBookIds.add(b.id));
      updateSelectChrome();
      renderLibraryGrid();
    };
  }
  if ($("#bkSelAddColBtn")) {
    $("#bkSelAddColBtn").onclick = () => {
      if (!selectedBookIds.size) return;
      openPickCollectionModal(Array.from(selectedBookIds));
    };
  }
  if ($("#bkSelFinishBtn")) {
    $("#bkSelFinishBtn").onclick = () => {
      const ids = Array.from(selectedBookIds);
      if (!ids.length) return;
      $("#bkSelFinishBtn").disabled = true;
      api("/api/library/books/batch", { bookIds: ids, action: "mark_finished" }).then((r) => {
        if (r && r.ok) {
          showToast("已将 " + ids.length + " 本图书标记为已读完", "ok");
          exitSelectMode({ skipRender: true });
          refreshAllLibraryData({ silent: true });
          notifyLibraryChanged("status");
        } else {
          updateSelectChrome();
          showToast((r && r.detail) || "批量操作失败", "bad");
        }
      });
    };
  }
  if ($("#bkSelDeleteBtn")) {
    $("#bkSelDeleteBtn").onclick = (e) => {
      e.stopPropagation();
      const ids = Array.from(selectedBookIds);
      if (!ids.length) return;
      confirmInline($("#bkSelDeleteBtn"), "确认移除 " + ids.length + " 本?", () => {
        $("#bkSelDeleteBtn").disabled = true;
        api("/api/library/books/batch", { bookIds: ids, action: "delete" }).then((r) => {
          if (r && r.ok) {
            showToast("已从云书库移除 " + ids.length + " 本图书", "warn");
            exitSelectMode({ skipRender: true });
            refreshAllLibraryData({ silent: true });
            notifyLibraryChanged("delete");
          } else {
            updateSelectChrome();
            showToast((r && r.detail) || "批量移除失败", "bad");
          }
        });
      });
    };
  }

  if ($("#bkLibFilterInput")) {
    $("#bkLibFilterInput").oninput = (e) => {
      libQuery = e.target.value.trim();
      if (libFilterTimer) clearTimeout(libFilterTimer);
      libFilterTimer = setTimeout(() => loadFilteredLibrary({ silent: true }), 200);
    };
  }

  // Rename Modal (supports both book rename & collection rename)
  if ($("#btnCloseRename")) $("#btnCloseRename").onclick = closeRenameModal;
  if ($("#btnCancelRename")) $("#btnCancelRename").onclick = closeRenameModal;
  if ($("#bkRenameBackdrop")) {
    $("#bkRenameBackdrop").onclick = (e) => {
      if (e.target === $("#bkRenameBackdrop")) closeRenameModal();
    };
  }
  if ($("#bkRenameForm")) {
    $("#bkRenameForm").onsubmit = (e) => {
      e.preventDefault();
      const newTitle = ($("#bkRenameInput") && $("#bkRenameInput").value || "").trim();
      if (!newTitle || !renameTargetId) return;
      const btn = $("#btnSaveRename");
      if (btn) btn.disabled = true;
      if (renameMode === "collection") {
        api("/api/library/collections/" + encodeURIComponent(renameTargetId), { name: newTitle }, "PATCH").then((r) => {
          if (btn) btn.disabled = false;
          if (r && r.ok) {
            if (libCollectionId === renameTargetId) {
              libFilterTitle = newTitle;
              if ($("#bkLibTitle")) $("#bkLibTitle").textContent = newTitle;
            }
            closeRenameModal();
            showToast("藏书名称已更新", "ok");
            refreshAllLibraryData({ silent: true });
            notifyLibraryChanged("collection-rename");
          } else {
            showToast((r && r.detail) || "重命名失败", "bad");
          }
        });
        return;
      }
      api("/api/library/books/" + encodeURIComponent(renameTargetId), { title: newTitle }, "PATCH").then((r) => {
        if (btn) btn.disabled = false;
        if (r && r.ok) {
          closeRenameModal();
          showToast("书名已更新", "ok");
          refreshAllLibraryData({ silent: true });
          notifyLibraryChanged("rename");
        } else {
          showToast((r && r.detail) || "重命名失败", "bad");
        }
      });
    };
  }

  // New Collection Modal
  if ($("#btnCloseNewCol")) $("#btnCloseNewCol").onclick = closeNewColModal;
  if ($("#btnCancelNewCol")) $("#btnCancelNewCol").onclick = closeNewColModal;
  if ($("#bkNewColBackdrop")) {
    $("#bkNewColBackdrop").onclick = (e) => {
      if (e.target === $("#bkNewColBackdrop")) closeNewColModal();
    };
  }
  if ($("#bkNewColForm")) {
    $("#bkNewColForm").onsubmit = (e) => {
      e.preventDefault();
      const name = ($("#bkNewColInput") && $("#bkNewColInput").value || "").trim();
      if (!name) return;
      const btn = $("#btnSaveNewCol");
      if (btn) btn.disabled = true;
      api("/api/library/collections", { name }).then((r) => {
        if (btn) btn.disabled = false;
        if (r && r.ok) {
          closeNewColModal();
          showToast("书单「" + name + "」已创建", "ok");
          refreshAllLibraryData({ silent: true });
          notifyLibraryChanged("collection");
        } else {
          showToast((r && r.detail) || "创建失败", "bad");
        }
      });
    };
  }

  // Pick Collection Modal
  if ($("#btnClosePickCol")) $("#btnClosePickCol").onclick = closePickCollectionModal;
  if ($("#bkPickColBackdrop")) {
    $("#bkPickColBackdrop").onclick = (e) => {
      if (e.target === $("#bkPickColBackdrop")) closePickCollectionModal();
    };
  }
  if ($("#bkPickColCreateForm")) {
    $("#bkPickColCreateForm").onsubmit = (e) => {
      e.preventDefault();
      const name = ($("#bkPickColNewInput") && $("#bkPickColNewInput").value || "").trim();
      const batchSnap = pickColBatchIds.slice();
      const singleSnap = pickColBookId;
      if (!name || (!singleSnap && !batchSnap.length)) return;
      const btn = $("#btnPickColCreate");
      if (btn) btn.disabled = true;
      api("/api/library/collections", { name }).then((r) => {
        if (!r || !r.ok || !r.collection || !r.collection.id) {
          if (btn) btn.disabled = false;
          showToast((r && r.detail) || "创建书单失败", "bad");
          return;
        }
        const newCid = r.collection.id;
        if (batchSnap.length) {
          return api("/api/library/books/batch", { bookIds: batchSnap, action: "add_collection", collectionId: newCid }).then((r2) => {
            if (btn) btn.disabled = false;
            if ($("#bkPickColNewInput")) $("#bkPickColNewInput").value = "";
            if (r2 && r2.ok) {
              showToast("已创建藏书「" + name + "」并加入 " + batchSnap.length + " 本图书", "ok");
              closePickCollectionModal();
              exitSelectMode({ skipRender: true });
              refreshAllLibraryData({ silent: true });
              notifyLibraryChanged("collection");
            } else {
              showToast((r2 && r2.detail) || "加入书单失败", "bad");
            }
          });
        }
        return api("/api/library/collections/" + encodeURIComponent(newCid) + "/books", { bookId: singleSnap }).then((r2) => {
          if (btn) btn.disabled = false;
          if ($("#bkPickColNewInput")) $("#bkPickColNewInput").value = "";
          if (r2 && r2.ok) {
            const curBook = findBookById(singleSnap);
            if (curBook) {
              const nextIds = new Set(Array.isArray(curBook.collectionIds) ? curBook.collectionIds : []);
              nextIds.add(newCid);
              curBook.collectionIds = Array.from(nextIds);
            }
            showToast("已创建书单「" + name + "」并加入", "ok");
            refreshAllLibraryData({ silent: true }).then(() => renderPickCollectionList());
            notifyLibraryChanged("collection");
          } else {
            showToast((r2 && r2.detail) || "加入书单失败", "bad");
          }
        });
      });
    };
  }

  // Category Explore More button
  if ($("#bkCatExploreMoreBtn")) {
    $("#bkCatExploreMoreBtn").onclick = () => {
      const cat = CATEGORY_RECOMMENDATIONS.find((c) => c.id === activeRecCatId) || CATEGORY_RECOMMENDATIONS[0];
      if (cat && cat.moreQuery) triggerSearch(cat.moreQuery);
    };
  }

  // Apple Books Search Form & Pills
  if ($("#bkSearchForm")) {
    $("#bkSearchForm").onsubmit = (e) => {
      e.preventDefault();
      const q = ($("#bkSearchInput") && $("#bkSearchInput").value || "").trim();
      triggerSearch(q);
    };
  }
  if ($("#bkSearchInput")) {
    $("#bkSearchInput").oninput = () => {
      updateSearchClearVisibility();
      if (!$("#bkSearchInput").value.trim()) {
        searchQuery = "";
        showDiscoverState();
      }
    };
  }
  if ($("#bkSearchClear")) {
    $("#bkSearchClear").onclick = () => {
      if ($("#bkSearchInput")) {
        $("#bkSearchInput").value = "";
        $("#bkSearchInput").focus();
      }
      searchQuery = "";
      updateSearchClearVisibility();
      showDiscoverState();
    };
  }
  if ($("#bkClearHistoryBtn")) {
    $("#bkClearHistoryBtn").onclick = () => {
      saveLocalSearchHistory([]);
      syncSearchHistoryToServer([]);
      renderSearchHistoryChips();
    };
  }
  document.querySelectorAll("#bkExtPills button[data-bk-ext]").forEach((btn) => {
    btn.onclick = () => {
      searchExt = btn.getAttribute("data-bk-ext") || "";
      document.querySelectorAll("#bkExtPills button[data-bk-ext]").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      if (searchQuery) runSourceSearch(1, false);
    };
  });
  if ($("#bkLoadMoreBtn")) {
    $("#bkLoadMoreBtn").onclick = () => {
      if (!searchLoading && searchHasMore) {
        runSourceSearch(searchPage + 1, true);
      }
    };
  }

  // Close popovers & context menu portal on outside click / scroll / resize / Escape
  if ($("#bkCtxBackdrop")) {
    $("#bkCtxBackdrop").onclick = (e) => {
      if (e.target === $("#bkCtxBackdrop")) closeBookContextMenu();
    };
  }
  window.addEventListener("scroll", (e) => {
    if (!activeCtxKey) return;
    if (e.target && e.target.closest && e.target.closest("#bkCtxMenu")) return;
    closeBookContextMenu();
  }, { passive: true, capture: true });
  window.addEventListener("resize", () => {
    if (activeCtxKey) closeBookContextMenu();
  }, { passive: true });
  document.addEventListener("click", (e) => {
    if (e.target && e.target.closest && e.target.closest("#bkCtxMenu")) return;
    closeAllPopovers();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if ($("#bkAccountBackdrop") && !$("#bkAccountBackdrop").classList.contains("hide")) {
        closeAccountSheet();
        return;
      }
      if ($("#bkGoalModalBackdrop") && !$("#bkGoalModalBackdrop").classList.contains("hide")) {
        closeGoalModal();
        return;
      }
      if ($("#bkPickColBackdrop") && !$("#bkPickColBackdrop").classList.contains("hide")) {
        closePickCollectionModal();
        return;
      }
      if ($("#bkRenameBackdrop") && !$("#bkRenameBackdrop").classList.contains("hide")) {
        closeRenameModal();
        return;
      }
      if ($("#bkNewColBackdrop") && !$("#bkNewColBackdrop").classList.contains("hide")) {
        closeNewColModal();
        return;
      }
      closeAllPopovers();
    }
  });

  // Init Reader (reuses exact v2.1.1 1:1 Apple Books reader!)
  initReader({
    onProgressSaved: () => {
      renderGoalWidgets();
      if (isLoggedIn()) refreshAllLibraryData({ silent: true });
    },
    onClose: () => {
      applyBooksTheme(document.documentElement.getAttribute("data-theme") || "dark", false);
      renderGoalWidgets();
      if (isLoggedIn()) refreshAllLibraryData({ silent: true });
    },
  });

  // Init mobile double-tap fullscreen toggle & cross-tab sync
  initMobileDoubleTapFullscreen();
  initBroadcastSync();

  let lastVisibilitySyncAt = 0;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !isLoggedIn()) return;
    const readerEl = $("#readerOverlay");
    if (readerEl && !readerEl.classList.contains("hide")) return;
    const now = Date.now();
    if (now - lastVisibilitySyncAt < 3000) return;
    lastVisibilitySyncAt = now;
    refreshAllLibraryData({ silent: true });
    renderGoalWidgets();
  });

  window.addEventListener("zweb:auth-dismissed", () => {
    pendingPostLoginAction = null;
  });
  window.addEventListener("zweb:auth-required", () => {
    window.location.replace("/");
  });

  const me = await initAuth({
    portal: "reader",
    allowGuest: false,
    onAuthChange: (info) => renderAccountChrome(info),
    onAuthenticated: (nextMe) => bootBooksApp(nextMe),
    onLoggedOut: () => {
      window.location.replace("/");
    },
    onOpenUsersTab: () => {
      window.location.href = "/admin";
    },
  });

  if (me && me.authenticated) {
    bootBooksApp(me);
  } else {
    window.location.replace("/");
  }
}

initBooksUi();
