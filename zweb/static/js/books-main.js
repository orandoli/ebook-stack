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
import { initAuth } from "./auth.js";
import {
  initReader,
  openReader,
  getTodayReadingStats,
  getReadingGoalSummary,
  setDailyReadingGoal,
} from "./reader.js";

const VIEW_MODE_KEY = "ebook_zweb_lib_view";
const SEARCH_HIST_KEY = "ebook_books_search_hist_v1";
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
let activeCtxBookId = "";
let activeCtxAnchorBtn = null;
let libFilterTimer = null;
let renameBookId = "";
let pickColBookId = "";
let homeLoadSeq = 0;
let libLoadSeq = 0;
let activeRecCatId = CATEGORY_RECOMMENDATIONS[0].id;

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
      ".bk-tabbar, .bk-topnav, .bk-popover, .bk-ctx-backdrop, .bk-ctx-menu, .user-popover, " +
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

/* ==================== BroadcastChannel Sync ==================== */
function notifyLibraryChanged(reason) {
  if (!broadcastCh) return;
  try {
    broadcastCh.postMessage({ type: "library-updated", reason: reason || "change", ts: Date.now() });
  } catch (_) { }
}

function initBroadcastSync() {
  if (typeof BroadcastChannel === "undefined") return;
  try {
    broadcastCh = new BroadcastChannel(CHANNEL_NAME);
    broadcastCh.onmessage = (ev) => {
      if (ev && ev.data && ev.data.type === "library-updated") {
        refreshAllLibraryData({ silent: true });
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
  const genCover =
    '<div class="gen-cover pal-' + pal + (isMini ? " is-mini" : "") + (coverSrc ? " hide" : "") + '">' +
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
  activeCtxBookId = "";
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
  const libPop = $("#bkLibMorePop");
  if (libPop) libPop.classList.add("hide");
  if ($("#bkLibMoreBtn")) $("#bkLibMoreBtn").setAttribute("aria-expanded", "false");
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
  if (activeCtxBookId === bookId && activeCtxAnchorBtn === anchorBtn) {
    closeBookContextMenu();
    return;
  }
  const book = findBookById(bookId);
  const bd = $("#bkCtxBackdrop");
  const menu = $("#bkCtxMenu");
  if (!book || !bd || !menu || !anchorBtn) return;

  closeAllPopovers();
  activeCtxBookId = bookId;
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

  // Position fixed portal strictly within viewport & above mobile dock
  bd.classList.remove("hide");
  bd.setAttribute("aria-hidden", "false");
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

function bindBookActions(container) {
  if (!container) return;

  container.querySelectorAll("[data-open-book]").forEach((el) => {
    const activate = () => {
      closeAllPopovers();
      openReader(el.getAttribute("data-open-book"));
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
    loadFilteredLibrary({ silent: true });
  } else if (next === "home") {
    renderGoalWidgets();
    if (!allBooksPayload) loadHomeOverview({ silent: false });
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
  const data = allBooksPayload || { books: [], continueReading: [], counts: {} };
  const contList = Array.isArray(data.continueReading) ? data.continueReading : [];
  const books = Array.isArray(data.books) ? data.books : [];

  const contSec = $("#bkHomeContinueSec");
  const contGrid = $("#bkHomeContinueGrid");
  const recSec = $("#bkHomeRecentSec");
  const recGrid = $("#bkHomeRecentGrid");
  const emptyHero = $("#bkHomeEmpty");

  if (!books.length) {
    if (contSec) contSec.classList.add("hide");
    if (recSec) recSec.classList.add("hide");
    if (emptyHero) emptyHero.classList.remove("hide");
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
  if ($("#bkLibMainPane")) $("#bkLibMainPane").classList.toggle("hide", inCollectionsView);
  if ($("#bkCollectionsPane")) $("#bkCollectionsPane").classList.toggle("hide", !inCollectionsView);
  if (inCollectionsView) {
    renderCollectionsPane();
  }
}

function renderCollectionsPane() {
  const counts = (allBooksPayload && allBooksPayload.counts) || (libPayload && libPayload.counts) || {};
  const sysList = $("#bkSystemGroupsList");
  const customList = $("#bkCustomColsList");

  const groups = [
    { key: "all", label: "全部图书", count: Number(counts.all || 0), ico: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>' },
    { key: "want", label: "欲读清单", count: Number(counts.want || 0), ico: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="m19 21-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>' },
    { key: "finished", label: "已读完", count: Number(counts.finished || 0), ico: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>' },
    { key: "ebooks", label: "图书", count: Number(counts.ebooks || 0), ico: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>' },
    { key: "pdf", label: "PDF", count: Number(counts.pdf || 0), ico: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>' },
  ];

  if (sysList) {
    sysList.innerHTML = groups.map((g) => (
      '<button type="button" class="bk-ios-row-item" data-sys-group="' + g.key + '">' +
        '<span class="bk-ios-row-l"><span class="bk-ios-row-ico">' + g.ico + "</span><span>" + esc(g.label) + "</span></span>" +
        '<span class="bk-ios-row-r"><span class="num">' + g.count + '</span><span class="bk-chev">›</span></span>' +
      "</button>"
    )).join("");
    sysList.querySelectorAll("button[data-sys-group]").forEach((btn) => {
      btn.onclick = () => {
        const key = btn.getAttribute("data-sys-group") || "all";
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
  }

  if (customList) {
    if (!currentCollections.length) {
      customList.innerHTML =
        '<button type="button" class="bk-ios-row-item" id="bkEmptyCreateColBtn">' +
          '<span class="bk-ios-row-l"><span class="bk-ios-row-ico">+</span><span>新建第一个自定义书单…</span></span>' +
          '<span class="bk-ios-row-r"><span class="bk-chev">›</span></span>' +
        "</button>";
      const emptyBtn = $("#bkEmptyCreateColBtn");
      if (emptyBtn) emptyBtn.onclick = () => openNewColModal();
    } else {
      customList.innerHTML = currentCollections.map((c) => (
        '<div class="bk-col-item-wrap">' +
          '<button type="button" class="bk-ios-row-item" data-pick-col="' + esc(c.id) + '" data-col-name="' + esc(c.name) + '">' +
            '<span class="bk-ios-row-l">' +
              '<span class="bk-ios-row-ico"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/></svg></span>' +
              "<span>" + esc(c.name) + "</span>" +
            "</span>" +
            '<span class="bk-ios-row-r"><span class="num">' + Number(c.bookCount || 0) + '</span><span class="bk-chev">›</span></span>' +
          "</button>" +
          '<button type="button" class="bk-col-del-btn" data-del-col="' + esc(c.id) + '">删除</button>' +
        "</div>"
      )).join("");

      customList.querySelectorAll("button[data-pick-col]").forEach((btn) => {
        btn.onclick = () => {
          libCollectionId = btn.getAttribute("data-pick-col") || "";
          libStatus = "";
          libExt = "";
          libFilterTitle = btn.getAttribute("data-col-name") || "藏书";
          showCollectionsPane(false);
          loadFilteredLibrary({ silent: false });
        };
      });
      customList.querySelectorAll("button[data-del-col]").forEach((btn) => {
        btn.onclick = (e) => {
          e.stopPropagation();
          const cid = btn.getAttribute("data-del-col");
          confirmInline(btn, "确认删?", () => {
            apiDelete("/api/library/collections/" + encodeURIComponent(cid)).then((r) => {
              if (r && r.ok) {
                if (libCollectionId === cid) {
                  libCollectionId = "";
                  libFilterTitle = "书库";
                }
                showToast("书单已删除（图书仍在书库中）", "warn");
                refreshAllLibraryData({ silent: true });
              }
            });
          });
        };
      });
    }
  }
}

function updateLibraryHeaderChrome() {
  const isFiltered = !!(libStatus || libExt || libCollectionId);
  if ($("#bkLibTitle")) $("#bkLibTitle").textContent = isFiltered ? libFilterTitle : "书库";
  if ($("#bkLibBackBtn")) $("#bkLibBackBtn").classList.toggle("hide", !isFiltered);
  if ($("#bkOpenCollectionsBtn")) $("#bkOpenCollectionsBtn").classList.toggle("hide", isFiltered);
  if ($("#bkActiveFilterChip")) {
    $("#bkActiveFilterChip").classList.toggle("hide", !isFiltered);
    if ($("#bkActiveFilterText")) $("#bkActiveFilterText").textContent = libFilterTitle;
  }
  const total = Number(((allBooksPayload && allBooksPayload.counts) || (libPayload && libPayload.counts) || {}).all || 0);
  if ($("#bkLibTotalCount")) $("#bkLibTotalCount").textContent = String(total);

  if ($("#bkViewGridBtn")) $("#bkViewGridBtn").classList.toggle("active", libViewMode === "grid");
  if ($("#bkViewListBtn")) $("#bkViewListBtn").classList.toggle("active", libViewMode === "list");
  document.querySelectorAll("button[data-bk-sort]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-bk-sort") === libSort);
  });
}

function renderLibraryGrid() {
  updateLibraryHeaderChrome();
  const grid = $("#bkLibGrid");
  if (!grid) return;
  const books = (libPayload && Array.isArray(libPayload.books)) ? libPayload.books : [];
  grid.classList.toggle("is-list", libViewMode === "list");

  if (!books.length) {
    const isFiltered = !!(libStatus || libExt || libCollectionId || libQuery);
    const msg = isFiltered
      ? "当前分类或筛选下暂无图书。"
      : "云书库里还没有图书。去「搜索」一键获取，或点右上角「… → 上传本地图书」。";
    grid.innerHTML = '<div class="bk-empty-box">' + esc(msg) + "</div>";
    return;
  }

  if (libViewMode === "list") {
    grid.innerHTML = books.map((b) => {
      const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
      const isNew = b.status === "unread" && pct === 0;
      const progBadge = b.status === "finished"
        ? '<span class="bk-badge-done">已读完</span>'
        : (isNew ? '<span class="bk-badge-new">新增</span>' : '<span class="bk-badge-pct num">' + pct + "%</span>");
      const wantTag = b.wantToRead ? '<span class="bk-badge-want">欲读</span>' : "";
      return '<article class="bk-list-row">' +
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
        '<div class="bk-more-wrap">' +
          '<button type="button" class="bk-more-btn" data-menu-book="' + esc(b.id) + '" aria-label="更多操作" aria-haspopup="menu" aria-expanded="false">' + ICON_MORE + "</button>" +
        "</div>" +
      "</article>";
    }).join("");
  } else {
    grid.innerHTML = books.map((b) => {
      const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
      const isNew = b.status === "unread" && pct === 0;
      const progBadge = b.status === "finished"
        ? '<span class="bk-badge-done">已读完</span>'
        : (isNew ? '<span class="bk-badge-new">新增</span>' : '<span class="bk-badge-pct num">' + pct + "%</span>");
      const wantTag = b.wantToRead ? '<span class="bk-badge-want">欲读</span>' : "";
      return '<article class="bk-book-card">' +
        '<button type="button" class="bk-book-cover-btn" data-open-book="' + esc(b.id) + '" aria-label="阅读 ' + esc(b.title) + '">' +
          renderCoverHtml(b, { mini: false }) +
        "</button>" +
        '<div class="bk-book-title" data-open-book="' + esc(b.id) + '" title="' + esc(b.title) + '">' + esc(b.title) + "</div>" +
        '<div class="bk-book-foot">' +
          '<div class="bk-book-badges">' + progBadge + wantTag + "</div>" +
          '<div class="bk-more-wrap">' +
            '<button type="button" class="bk-more-btn" data-menu-book="' + esc(b.id) + '" aria-label="更多操作" aria-haspopup="menu" aria-expanded="false">' + ICON_MORE + "</button>" +
          "</div>" +
        "</div>" +
      "</article>";
    }).join("");
  }

  bindCoverFallbacks(grid);
  bindBookActions(grid);
}

/* ==================== Data Fetching: Home & Library ==================== */
function loadHomeOverview(opts) {
  const seq = ++homeLoadSeq;
  return api("/api/library?sort=recent").then((res) => {
    if (seq !== homeLoadSeq) return null;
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
  const seq = ++libLoadSeq;
  const qs = new URLSearchParams();
  if (libStatus) qs.set("status", libStatus);
  if (libExt) qs.set("ext", libExt);
  if (libQuery) qs.set("q", libQuery);
  if (libCollectionId) qs.set("collection", libCollectionId);
  if (libSort) qs.set("sort", libSort);
  const isUnfilteredRecent = !libStatus && !libExt && !libQuery && !libCollectionId && libSort === "recent";
  return api("/api/library?" + qs.toString()).then((res) => {
    if (seq !== libLoadSeq) return null;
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
  return Promise.all([
    loadHomeOverview(opts),
    loadFilteredLibrary(opts),
  ]);
}

/* ==================== Upload Local Files ==================== */
function handleUploadFiles(fileList) {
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

/* ==================== Modals: Rename & New Collection ==================== */
function openRenameModal(bookId, currentTitle) {
  renameBookId = bookId || "";
  const bd = $("#bkRenameBackdrop");
  const inp = $("#bkRenameInput");
  if (!bd || !inp || !renameBookId) return;
  inp.value = currentTitle || "";
  bd.classList.remove("hide");
  openDialogFocus($("#bkRenameBox"), inp);
  setTimeout(() => inp.select(), 20);
}

function closeRenameModal() {
  const bd = $("#bkRenameBackdrop");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  renameBookId = "";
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

function openPickCollectionModal(book) {
  if (!book) return;
  pickColBookId = book.id || "";
  const bd = $("#bkPickColBackdrop");
  const sub = $("#bkPickColBookName");
  const inp = $("#bkPickColNewInput");
  if (!bd || !pickColBookId) return;
  if (sub) sub.textContent = "《" + (book.title || "未命名图书") + "》";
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
  closeDialogFocus($("#bkPickColBox"));
}

function renderPickCollectionList() {
  const list = $("#bkPickColList");
  const book = findBookById(pickColBookId);
  if (!list || !book) return;
  const colIds = Array.isArray(book.collectionIds) ? book.collectionIds : [];
  if (!currentCollections.length) {
    list.innerHTML = '<div class="bk-pick-empty">还没有自定义书单，在下方输入名称即可创建并加入。</div>';
    return;
  }
  list.innerHTML = currentCollections.map((c) => {
    const checked = colIds.includes(c.id);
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
      if (!cid || !pickColBookId) return;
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

/* ==================== Search & Unified Source Switcher ==================== */
function loadSearchHistory() {
  try {
    const raw = JSON.parse(localStorage.getItem(SEARCH_HIST_KEY) || "[]");
    return Array.isArray(raw) ? raw.filter((s) => typeof s === "string" && s.trim()).slice(0, 8) : [];
  } catch (_) {
    return [];
  }
}

function pushSearchHistory(q) {
  const clean = (q || "").trim();
  if (!clean) return;
  const list = loadSearchHistory().filter((item) => item.toLowerCase() !== clean.toLowerCase());
  list.unshift(clean);
  try {
    localStorage.setItem(SEARCH_HIST_KEY, JSON.stringify(list.slice(0, 8)));
  } catch (_) { }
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

  grid.innerHTML = activeCat.books.map((b) => (
    '<button type="button" class="bk-rec-card" data-rec-title="' + esc(b.title) + '">' +
      '<div class="bk-rec-cover">' + renderCoverHtml(b, { mini: true }) + "</div>" +
      '<div class="bk-rec-body">' +
        '<div class="bk-rec-title">' + esc(b.title) + "</div>" +
        '<div class="bk-rec-author">' + esc(b.author) + "</div>" +
        '<div class="bk-rec-tags"><span class="bk-rec-tag">' + esc(b.tag) + "</span></div>" +
      "</div>" +
      '<span class="bk-rec-chev" aria-hidden="true">›</span>' +
    "</button>"
  )).join("");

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
  });

  list.querySelectorAll("button[data-res-dl]").forEach((btn) => {
    btn.onclick = () => {
      const idx = Number(btn.getAttribute("data-res-dl"));
      const item = searchItems[idx];
      if (!item) return;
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
  const retries = typeof kickRetries === "number" ? kickRetries : (kickRetries ? 4 : 0);
  if (jobPollTimer) {
    clearTimeout(jobPollTimer);
    jobPollTimer = null;
  }
  const hadActiveBefore = userJobs.some((j) => j.status === "queued" || j.status === "running");
  return api("/api/library/jobs").then((res) => {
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
      openReader(bookId);
      try { history.replaceState(null, "", window.location.pathname); } catch (_) { }
      return;
    }
  }
  if (hash === "#library") setTab("library", { skipFocus: true });
  else if (hash === "#search") setTab("search", { skipFocus: true });
  else setTab("home", { skipFocus: true });
}

function bootBooksApp() {
  const user = appState.currentUser;
  const adminLink = $("#bkAdminConsoleLink");
  if (adminLink) {
    adminLink.classList.toggle("hide", !(user && user.role === "admin"));
  }
  if (!appBooted) {
    appBooted = true;
    renderGoalWidgets();
    initBroadcastSync();
  }
  refreshAllLibraryData({ silent: true });
  loadSources();
  pollUserJobs(false);
  handleInitialHash();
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

  // Reading goal buttons & Modal
  if ($("#bkDeskGoalBtn")) $("#bkDeskGoalBtn").onclick = openGoalModal;
  if ($("#bkMobGoalBtn")) $("#bkMobGoalBtn").onclick = openGoalModal;
  if ($("#bkGoalFootBtn")) $("#bkGoalFootBtn").onclick = openGoalModal;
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

  // Library top-right `...` popover
  if ($("#bkLibMoreBtn") && $("#bkLibMorePop")) {
    $("#bkLibMoreBtn").onclick = (e) => {
      e.stopPropagation();
      const willOpen = $("#bkLibMorePop").classList.contains("hide");
      closeAllPopovers();
      if (willOpen) {
        $("#bkLibMorePop").classList.remove("hide");
        $("#bkLibMoreBtn").setAttribute("aria-expanded", "true");
      }
    };
  }
  if ($("#bkViewGridBtn")) {
    $("#bkViewGridBtn").onclick = () => {
      libViewMode = "grid";
      try { localStorage.setItem(VIEW_MODE_KEY, "grid"); } catch (_) { }
      closeAllPopovers();
      renderLibraryGrid();
    };
  }
  if ($("#bkViewListBtn")) {
    $("#bkViewListBtn").onclick = () => {
      libViewMode = "list";
      try { localStorage.setItem(VIEW_MODE_KEY, "list"); } catch (_) { }
      closeAllPopovers();
      renderLibraryGrid();
    };
  }
  document.querySelectorAll("button[data-bk-sort]").forEach((btn) => {
    btn.onclick = () => {
      libSort = btn.getAttribute("data-bk-sort") || "recent";
      closeAllPopovers();
      loadFilteredLibrary({ silent: false });
    };
  });
  if ($("#bkPopUploadBtn")) {
    $("#bkPopUploadBtn").onclick = () => {
      closeAllPopovers();
      triggerUpload();
    };
  }
  if ($("#bkPopNewColBtn")) {
    $("#bkPopNewColBtn").onclick = () => {
      closeAllPopovers();
      openNewColModal();
    };
  }

  // Collections navigation
  if ($("#bkOpenCollectionsBtn")) {
    $("#bkOpenCollectionsBtn").onclick = () => showCollectionsPane(true);
  }
  if ($("#bkColBackBtn")) {
    $("#bkColBackBtn").onclick = () => showCollectionsPane(false);
  }
  if ($("#bkColNewBtn")) {
    $("#bkColNewBtn").onclick = () => openNewColModal();
  }
  const clearLibFilter = () => {
    libStatus = "";
    libExt = "";
    libCollectionId = "";
    libFilterTitle = "书库";
    loadFilteredLibrary({ silent: false });
  };
  if ($("#bkLibBackBtn")) $("#bkLibBackBtn").onclick = clearLibFilter;
  if ($("#bkActiveFilterChip")) $("#bkActiveFilterChip").onclick = clearLibFilter;

  if ($("#bkLibFilterInput")) {
    $("#bkLibFilterInput").oninput = (e) => {
      libQuery = e.target.value.trim();
      if (libFilterTimer) clearTimeout(libFilterTimer);
      libFilterTimer = setTimeout(() => loadFilteredLibrary({ silent: true }), 200);
    };
  }

  // Rename Modal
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
      if (!newTitle || !renameBookId) return;
      const btn = $("#btnSaveRename");
      if (btn) btn.disabled = true;
      api("/api/library/books/" + encodeURIComponent(renameBookId), { title: newTitle }, "PATCH").then((r) => {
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
      if (!name || !pickColBookId) return;
      const btn = $("#btnPickColCreate");
      const targetBookId = pickColBookId;
      if (btn) btn.disabled = true;
      api("/api/library/collections", { name }).then((r) => {
        if (!r || !r.ok || !r.collection || !r.collection.id) {
          if (btn) btn.disabled = false;
          showToast((r && r.detail) || "创建书单失败", "bad");
          return;
        }
        const newCid = r.collection.id;
        return api("/api/library/collections/" + encodeURIComponent(newCid) + "/books", { bookId: targetBookId }).then((r2) => {
          if (btn) btn.disabled = false;
          if ($("#bkPickColNewInput")) $("#bkPickColNewInput").value = "";
          if (r2 && r2.ok) {
            const curBook = findBookById(targetBookId);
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
      try { localStorage.removeItem(SEARCH_HIST_KEY); } catch (_) { }
      renderSearchHistoryChips();
    };
  }
  document.querySelectorAll("#bkTrendingChips button[data-kw]").forEach((btn) => {
    btn.onclick = () => triggerSearch(btn.getAttribute("data-kw") || "");
  });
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
    if (!activeCtxBookId) return;
    if (e.target && e.target.closest && e.target.closest("#bkCtxMenu")) return;
    closeBookContextMenu();
  }, { passive: true, capture: true });
  window.addEventListener("resize", () => {
    if (activeCtxBookId) closeBookContextMenu();
  }, { passive: true });
  document.addEventListener("click", (e) => {
    if (e.target && e.target.closest && (e.target.closest("#bkCtxMenu") || e.target.closest(".bk-popover"))) return;
    closeAllPopovers();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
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
      refreshAllLibraryData({ silent: true });
    },
    onClose: () => {
      applyBooksTheme(document.documentElement.getAttribute("data-theme") || "dark", false);
      renderGoalWidgets();
      refreshAllLibraryData({ silent: true });
    },
  });

  // Init mobile double-tap fullscreen toggle
  initMobileDoubleTapFullscreen();

  // Init auth (silent in Phase 1 zero-login; ready for Phase 3 multi-user!)
  const me = await initAuth({
    onAuthenticated: () => bootBooksApp(),
    onOpenUsersTab: () => {
      window.location.href = "/admin";
    },
  });
  if (me && me.authenticated) {
    bootBooksApp();
  }
}

initBooksUi();
