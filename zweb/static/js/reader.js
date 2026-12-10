import {
  $,
  api,
  apiDelete,
  esc,
  fmtTime,
  showToast,
  confirmInline,
} from "./api.js";

const PREFS_STORAGE_KEY = "ebook_zweb_reader_v21_prefs";
const LEGACY_GOAL_STORAGE_KEY = "ebook_zweb_reading_goal_v1";
const GOAL_STORAGE_PREFIX = "ebook_zweb_reading_goal_v2:";

let statsUserKey = "";
let statsSyncCallback = null;
let statsSyncTimer = null;

function goalStorageKey() {
  return statsUserKey ? (GOAL_STORAGE_PREFIX + statsUserKey) : "";
}

const DEFAULT_PREFS = {
  preset: "quiet", // original | quiet | paper | bold | calm | focus
  appearance: "dark", // light | dark | system | ambient
  pageTurn: "slide", // slide | curl | fade | scroll
  brightness: 100, // 45..100
  font: "serif", // original | sans | serif | kai | round
  boldText: false,
  fontSize: 18,
  customLayout: true,
  lineHeight: 1.75,
  charSpacing: 0, // 0..16 (%)
  wordSpacing: 0, // 0..24 (%)
  width: "medium", // narrow | medium | wide
  justify: true,
};

const FONT_LABELS = {
  original: "原始",
  sans: "苹方无衬线",
  serif: "宋体",
  kai: "楷体",
  round: "圆体",
};

const FONT_STACKS = {
  original: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Serif SC", Georgia, serif',
  sans: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
  serif: '"Noto Serif SC", "Source Han Serif SC", "Songti SC", "STSong", SimSun, Georgia, serif',
  kai: '"Kaiti SC", "STKaiti", KaiTi, "LXGW WenKai", "Noto Serif SC", serif',
  round: '"PingFang SC", "Yuanti SC", "STYuanti", "Microsoft YaHei UI", ui-rounded, sans-serif',
};

const THEME_META_COLORS = {
  dark: {
    original: "#000000",
    quiet: "#16181d",
    paper: "#24211d",
    bold: "#0f1115",
    calm: "#142033",
    focus: "#0f251e",
  },
  light: {
    original: "#ffffff",
    quiet: "#f2f4f8",
    paper: "#f4efe4",
    bold: "#ffffff",
    calm: "#e6effa",
    focus: "#e5f3ea",
  },
};

const APPEARANCE_LABELS = {
  light: "浅色",
  dark: "深色",
  system: "设备",
  ambient: "环境",
};
const QUICK_SUN_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>';
const QUICK_MOON_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/></svg>';

let currentBook = null;
let currentToc = [];
let currentBookmarks = [];
let currentAnnotations = [];
let currentChapterIdx = 0;
let currentChapterTitle = "";
let currentPrefs = loadLocalPrefs();
let customDraft = null;

// Overlay & navigation state machine: "pure" | "minimal" | "menu"
let readerState = "pure";
let orientationLocked = false;
let suppressClickUntil = 0;

// Pagination state
let currentPageIdx = 0;
let totalPages = 1;
let isSpreadActive = false;
let pageStride = 1;
let lastWheelTurnAt = 0;
let resizeTimer = null;

// Jump-back state (Apple Books 5.6)
let jumpBackTarget = null;
let jumpForwardTarget = null;

// Selection / Annotation state
let pendingSelection = null;
let editingAnnId = "";

// Timers, reading stats & caches
let prefsTimer = null;
let progressTimer = null;
let readingStatTimer = null;
let lastReadingPulseAt = 0;
let chapterCache = new Map();
let readerCallbacks = { onClose: null };
let activeTocTab = "toc";
let tocFilterQuery = "";
let lastSearchQuery = "";
let readerInitialized = false;
let openSeq = 0;

const darkMql = typeof window !== "undefined" && window.matchMedia
  ? window.matchMedia("(prefers-color-scheme: dark)")
  : null;

// ---- Daily Reading Goal Statistics (Apple Books _updateReadingStatistics) ----

function dateKeyOffset(daysOffset) {
  const d = new Date();
  if (daysOffset) d.setDate(d.getDate() + daysOffset);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return y + "-" + m + "-" + day;
}

function todayDateKey() {
  return dateKeyOffset(0);
}

function loadRawGoalStore() {
  const today = todayDateKey();
  const key = goalStorageKey();
  if (!key) {
    return { date: today, seconds: 0, targetMins: 30, history: {}, bestStreak: 0 };
  }
  try {
    const raw = JSON.parse(localStorage.getItem(key) || "{}");
    const targetMins = Math.max(5, Math.min(480, Number(raw.targetMins) || 30));
    const history = (raw.history && typeof raw.history === "object") ? { ...raw.history } : {};
    const rawTodaySecs = raw.date === today ? Math.max(0, Number(raw.seconds) || 0) : 0;
    const histTodaySecs = Math.max(0, Number(history[today]) || 0);
    const seconds = Math.max(rawTodaySecs, histTodaySecs);
    if (seconds > 0) {
      history[today] = seconds;
    }
    const bestStreak = Math.max(0, Math.round(Number(raw.bestStreak) || 0));
    return { date: today, seconds, targetMins, history, bestStreak };
  } catch (_) {
    return { date: today, seconds: 0, targetMins: 30, history: {}, bestStreak: 0 };
  }
}

function saveRawGoalStore(store) {
  const prunedHistory = {};
  const keys = Object.keys(store.history || {}).filter((k) => /^\d{4}-\d{2}-\d{2}$/.test(k)).sort().slice(-90);
  for (const k of keys) {
    const val = Math.max(0, Number(store.history[k]) || 0);
    if (val > 0) prunedHistory[k] = val;
  }
  const payload = {
    date: store.date,
    seconds: Math.max(0, Math.round(Number(store.seconds) || 0)),
    targetMins: Math.max(5, Math.min(480, Math.round(Number(store.targetMins) || 30))),
    history: prunedHistory,
    bestStreak: Math.max(0, Math.round(Number(store.bestStreak) || 0)),
  };
  const key = goalStorageKey();
  if (key) {
    try { localStorage.setItem(key, JSON.stringify(payload)); } catch (_) { }
  }
  return payload;
}

function scheduleGoalSync(immediate) {
  if (!statsSyncCallback || !statsUserKey) return;
  if (statsSyncTimer) {
    clearTimeout(statsSyncTimer);
    statsSyncTimer = null;
  }
  const run = () => {
    statsSyncTimer = null;
    if (statsSyncCallback && statsUserKey) {
      statsSyncCallback(getRawReadingGoalPayload());
    }
  };
  if (immediate) {
    run();
  } else {
    statsSyncTimer = setTimeout(run, 1800);
  }
}

export function flushGoalSyncNow() {
  if (statsSyncTimer) {
    clearTimeout(statsSyncTimer);
    statsSyncTimer = null;
    if (statsSyncCallback && statsUserKey) {
      statsSyncCallback(getRawReadingGoalPayload());
    }
  }
}

export function getRawReadingGoalPayload() {
  const store = loadRawGoalStore();
  return {
    targetMins: store.targetMins,
    history: store.history,
    bestStreak: store.bestStreak,
  };
}

export function setReadingStatsUser(userId, serverGoal, onSync) {
  if (statsSyncTimer) {
    clearTimeout(statsSyncTimer);
    statsSyncTimer = null;
  }
  statsUserKey = userId ? String(userId) : "";
  statsSyncCallback = typeof onSync === "function" ? onSync : null;
  currentPrefs = loadLocalPrefs();

  if (!userId) {
    window.dispatchEvent(new CustomEvent("zweb:reading-stats"));
    return;
  }

  let hasLocalV2 = false;
  try {
    hasLocalV2 = localStorage.getItem(goalStorageKey()) !== null;
  } catch (_) { }

  // Migrate legacy v1 local storage ONCE only when converting implicit __local__ account
  if (!hasLocalV2 && statsUserKey === "__local__") {
    try {
      const legacy = JSON.parse(localStorage.getItem(LEGACY_GOAL_STORAGE_KEY) || "null");
      if (legacy && typeof legacy === "object") {
        localStorage.setItem(goalStorageKey(), JSON.stringify(legacy));
        localStorage.removeItem(LEGACY_GOAL_STORAGE_KEY);
      }
    } catch (_) { }
  }

  if (serverGoal && typeof serverGoal === "object") {
    const cur = loadRawGoalStore();
    const srvHist = (serverGoal.history && typeof serverGoal.history === "object") ? serverGoal.history : {};
    const mergedHist = { ...cur.history };
    let localAhead = false;

    for (const [k, v] of Object.entries(srvHist)) {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(k)) continue;
      const sv = Math.max(0, Math.round(Number(v) || 0));
      const lv = Math.max(0, Math.round(Number(mergedHist[k]) || 0));
      if (sv > lv) mergedHist[k] = sv;
    }
    for (const [k, v] of Object.entries(cur.history || {})) {
      if (Math.round(Number(v) || 0) > Math.round(Number(srvHist[k]) || 0)) {
        localAhead = true;
      }
    }

    const srvTarget = Math.max(5, Math.min(480, Math.round(Number(serverGoal.targetMins) || 0)));
    const nextTarget = srvTarget || cur.targetMins;
    const today = todayDateKey();
    const nextSecs = Math.max(cur.seconds, Math.round(Number(mergedHist[today]) || 0));
    if (nextSecs > 0) mergedHist[today] = nextSecs;

    const streak = computeStreakCount(mergedHist, Math.max(60, nextTarget * 60));
    const nextBest = Math.max(cur.bestStreak, Math.round(Number(serverGoal.bestStreak) || 0), streak);
    saveRawGoalStore({
      date: today,
      seconds: nextSecs,
      targetMins: nextTarget,
      history: mergedHist,
      bestStreak: nextBest,
    });
    if (localAhead && statsSyncCallback) {
      scheduleGoalSync(false);
    }
  }
  window.dispatchEvent(new CustomEvent("zweb:reading-stats"));
}

function computeStreakCount(history, targetSecs) {
  const today = todayDateKey();
  const todayMet = (Number(history[today]) || 0) >= targetSecs;
  let streak = 0;
  let offset = todayMet ? 0 : -1;
  for (let i = 0; i < 90; i += 1) {
    const key = dateKeyOffset(offset - i);
    if ((Number(history[key]) || 0) >= targetSecs) {
      streak += 1;
    } else {
      break;
    }
  }
  return streak;
}

export function getTodayReadingStats() {
  const store = loadRawGoalStore();
  return {
    date: store.date,
    seconds: store.seconds,
    minutes: Math.floor(store.seconds / 60),
    targetMins: store.targetMins,
  };
}

export function getReadingGoalSummary() {
  const store = loadRawGoalStore();
  const targetSecs = Math.max(60, store.targetMins * 60);
  const ratio = Math.max(0, Math.min(1, store.seconds / targetSecs));
  const labels = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
  const now = new Date();
  const dow = now.getDay(); // 0 = Sun .. 6 = Sat
  const weekDays = labels.map((label, idx) => {
    const offset = idx - dow;
    const key = dateKeyOffset(offset);
    const secs = offset === 0 ? store.seconds : Math.max(0, Number(store.history[key]) || 0);
    return {
      label,
      dateKey: key,
      seconds: secs,
      minutes: Math.floor(secs / 60),
      metGoal: offset <= 0 && secs >= targetSecs,
      hasRead: offset <= 0 && secs > 0,
      isToday: offset === 0,
      isFuture: offset > 0,
    };
  });
  const currentStreak = computeStreakCount(store.history, targetSecs);
  const bestStreak = Math.max(store.bestStreak, currentStreak);
  if (bestStreak > store.bestStreak) {
    store.bestStreak = bestStreak;
    saveRawGoalStore(store);
  }
  return {
    date: store.date,
    seconds: store.seconds,
    minutes: Math.floor(store.seconds / 60),
    targetMins: store.targetMins,
    ratio,
    weekDays,
    currentStreak,
    bestStreak,
  };
}

export function setDailyReadingGoal(targetMins) {
  const store = loadRawGoalStore();
  store.targetMins = Math.max(5, Math.min(480, Math.round(Number(targetMins) || 30)));
  const streak = computeStreakCount(store.history, Math.max(60, store.targetMins * 60));
  store.bestStreak = Math.max(store.bestStreak, streak);
  saveRawGoalStore(store);
  scheduleGoalSync(true);
  window.dispatchEvent(new CustomEvent("zweb:reading-stats"));
  return getTodayReadingStats();
}

function recordActiveReadingPulse() {
  if (!isReaderOpen() || document.hidden) return;
  const now = Date.now();
  if (lastReadingPulseAt > 0) {
    const deltaSec = Math.round((now - lastReadingPulseAt) / 1000);
    // 60-second idle cutoff so leaving screen unattended never inflates minutes
    if (deltaSec > 0 && deltaSec <= 65) {
      const store = loadRawGoalStore();
      store.seconds += deltaSec;
      store.history[store.date] = store.seconds;
      const streak = computeStreakCount(store.history, Math.max(60, store.targetMins * 60));
      store.bestStreak = Math.max(store.bestStreak, streak);
      saveRawGoalStore(store);
      scheduleGoalSync(false);
      window.dispatchEvent(new CustomEvent("zweb:reading-stats"));
    }
  }
  lastReadingPulseAt = now;
}

function startReadingStatTicker() {
  stopReadingStatTicker();
  lastReadingPulseAt = Date.now();
  readingStatTimer = setInterval(() => {
    if (isReaderOpen() && !document.hidden) recordActiveReadingPulse();
  }, 15000);
}

function stopReadingStatTicker() {
  if (readingStatTimer) {
    clearInterval(readingStatTimer);
    readingStatTimer = null;
  }
  if (lastReadingPulseAt > 0) {
    recordActiveReadingPulse();
    lastReadingPulseAt = 0;
  }
}

// ---- Preferences Persistence & Mapping (100% compatible with v2.0.x backend) ----

function prefsStorageKey() {
  return statsUserKey ? (PREFS_STORAGE_KEY + ":" + statsUserKey) : "";
}

function defaultPrefsForDevice() {
  const appTheme = (typeof document !== "undefined" && document.documentElement.getAttribute("data-theme")) || "dark";
  return Object.assign({}, DEFAULT_PREFS, { appearance: appTheme === "light" ? "light" : "dark" });
}

function loadLocalPrefs() {
  const key = prefsStorageKey();
  if (!key) return defaultPrefsForDevice();
  try {
    const raw = JSON.parse(localStorage.getItem(key) || "null");
    if (raw && typeof raw === "object") {
      return Object.assign({}, defaultPrefsForDevice(), raw);
    }
  } catch (_) { }
  return defaultPrefsForDevice();
}

function saveLocalPrefs(p) {
  const key = prefsStorageKey();
  if (!key) return;
  try { localStorage.setItem(key, JSON.stringify(p)); } catch (_) { }
}

function mergeServerPrefs(serverPrefs) {
  const key = prefsStorageKey();
  const localRaw = key ? (() => {
    try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (_) { return null; }
  })() : null;
  // Seed from local-only fields (brightness, boldText, etc.) then layer synced server preferences on top
  const merged = Object.assign({}, DEFAULT_PREFS, (localRaw && typeof localRaw === "object") ? localRaw : {});
  if (!serverPrefs || typeof serverPrefs !== "object") return merged;
  const validPresets = ["original", "quiet", "paper", "bold", "calm", "focus"];
  const validAppearances = ["light", "dark", "system", "ambient"];
  const legacyPresetMap = { paper: "original", mist: "paper", pine: "focus", obsidian: "quiet" };
  const legacyAppearanceMap = { paper: "light", mist: "light", pine: "dark", obsidian: "dark" };
  const hasServerAppearance = validAppearances.includes(serverPrefs.readerAppearance);
  if (hasServerAppearance) merged.appearance = serverPrefs.readerAppearance;
  if (validPresets.includes(serverPrefs.readerPreset)) {
    // Modern backend: exact preset wins over lossy legacy theme mapping
    merged.preset = serverPrefs.readerPreset;
    if (legacyAppearanceMap[serverPrefs.theme] && !hasServerAppearance) {
      merged.appearance = legacyAppearanceMap[serverPrefs.theme];
    }
  } else if (legacyPresetMap[serverPrefs.theme]) {
    // Older backend: only remap when the local effective appearance disagrees,
    // so calm/bold/paper/focus never collapse back to quiet/original.
    const serverMode = legacyAppearanceMap[serverPrefs.theme];
    if (getEffectiveAppearance(merged) !== serverMode) {
      merged.preset = legacyPresetMap[serverPrefs.theme];
      if (!hasServerAppearance) merged.appearance = serverMode;
    }
  }
  if (serverPrefs.autoNight && !hasServerAppearance) merged.appearance = "system";
  if (serverPrefs.font === "sans" || serverPrefs.font === "serif") merged.font = serverPrefs.font;
  if (typeof serverPrefs.fontSize === "number") merged.fontSize = Math.max(14, Math.min(26, serverPrefs.fontSize));
  if (typeof serverPrefs.lineHeight === "number") merged.lineHeight = Math.max(1.2, Math.min(2.2, serverPrefs.lineHeight));
  if (typeof serverPrefs.letterSpacing === "number") merged.charSpacing = Math.max(0, Math.min(16, Math.round(serverPrefs.letterSpacing * 8)));
  if (["narrow", "medium", "wide"].includes(serverPrefs.width)) merged.width = serverPrefs.width;
  if (serverPrefs.layout === "scroll") merged.pageTurn = "scroll";
  else if (serverPrefs.pageAnim === "curl") merged.pageTurn = "curl";
  else if (serverPrefs.pageAnim === "none") merged.pageTurn = "fade";
  else merged.pageTurn = "slide";
  if (typeof serverPrefs.justify === "boolean") merged.justify = serverPrefs.justify;
  return merged;
}

function toBackendPrefsPayload(p) {
  const mode = getEffectiveAppearance(p);
  let theme = mode === "light" ? "paper" : "obsidian";
  if (p.preset === "focus") theme = mode === "dark" ? "pine" : "paper";
  else if (p.preset === "paper" || p.preset === "calm") theme = mode === "light" ? "mist" : "obsidian";
  return {
    theme,
    font: p.font === "sans" || p.font === "round" ? "sans" : "serif",
    fontSize: Math.max(14, Math.min(26, Math.round(p.fontSize))),
    lineHeight: Math.round(Math.max(1.4, Math.min(2.3, p.lineHeight)) * 100) / 100,
    width: ["narrow", "medium", "wide"].includes(p.width) ? p.width : "medium",
    layout: p.pageTurn === "scroll" ? "scroll" : "paginated",
    pageAnim: p.pageTurn === "curl" ? "curl" : (p.pageTurn === "fade" ? "none" : "slide"),
    letterSpacing: Math.round(Math.max(0, Math.min(2, p.charSpacing / 8)) * 100) / 100,
    justify: !!p.justify,
    autoNight: p.appearance === "system" || p.appearance === "ambient",
    readerPreset: validReaderPreset(p.preset),
    readerAppearance: validReaderAppearance(p.appearance),
  };
}

function validReaderPreset(v) {
  return ["original", "quiet", "paper", "bold", "calm", "focus"].includes(v) ? v : "quiet";
}

function validReaderAppearance(v) {
  return ["light", "dark", "system", "ambient"].includes(v) ? v : "dark";
}

function findAnnMarks(id) {
  return Array.from(document.querySelectorAll("mark.r-hl[data-ann-id]")).filter(
    (m) => m.getAttribute("data-ann-id") === String(id)
  );
}

function isReaderOpen() {
  const ov = $("#readerOverlay");
  return !!(ov && !ov.classList.contains("hide"));
}

function getEffectiveAppearance(prefs) {
  const p = prefs || currentPrefs;
  if (p.appearance === "light") return "light";
  if (p.appearance === "dark") return "dark";
  if (p.appearance === "ambient") {
    const hr = new Date().getHours();
    if (darkMql && darkMql.matches) return "dark";
    return (hr >= 19 || hr < 7) ? "dark" : "light";
  }
  // system
  return (darkMql && darkMql.matches) ? "dark" : "light";
}

function isPaginatedMode(prefs) {
  const p = prefs || currentPrefs;
  return p.pageTurn !== "scroll";
}

function syncBrowserThemeColor(isClosing) {
  const meta = $("#metaThemeColor");
  if (!meta) return;
  if (isClosing || !isReaderOpen()) {
    const appTheme = document.documentElement.getAttribute("data-theme") || "dark";
    meta.setAttribute("content", appTheme === "light" ? "#f5f7fb" : "#0b0d12");
    return;
  }
  const mode = getEffectiveAppearance();
  const map = THEME_META_COLORS[mode] || THEME_META_COLORS.dark;
  meta.setAttribute("content", map[currentPrefs.preset] || "#000000");
}

function applyBrightnessVeil(val) {
  const veil = $("#readerBrightVeil");
  if (!veil) return;
  const pct = Math.max(45, Math.min(100, Number(val) || 100));
  const isPdf = !!(currentBook && currentBook.ext === "pdf");
  const alpha = isPdf ? 0 : Math.max(0, Math.min(0.55, (100 - pct) / 100));
  veil.style.opacity = alpha.toFixed(3);
}

// ---- Overlay & Layer State Machine ----

function closeInlinePopovers() {
  const ptPop = $("#readerPageTurnPop");
  const apPop = $("#readerAppearancePop");
  if (ptPop) ptPop.classList.add("hide");
  if (apPop) apPop.classList.add("hide");
  if ($("#btnPageTurnPop")) $("#btnPageTurnPop").setAttribute("aria-expanded", "false");
  if ($("#btnAppearancePop")) $("#btnAppearancePop").setAttribute("aria-expanded", "false");
}

function isAnySheetOpen() {
  const ids = ["#readerCustomBackdrop", "#readerThemeBackdrop", "#readerTocBackdrop", "#readerSearchBackdrop"];
  return ids.some((sel) => {
    const el = $(sel);
    return !!(el && !el.classList.contains("hide"));
  });
}

function closeAllSheets() {
  closeInlinePopovers();
  if ($("#readerCustomBackdrop")) $("#readerCustomBackdrop").classList.add("hide");
  if ($("#readerThemeBackdrop")) $("#readerThemeBackdrop").classList.add("hide");
  if ($("#readerTocBackdrop")) $("#readerTocBackdrop").classList.add("hide");
  if ($("#readerSearchBackdrop")) $("#readerSearchBackdrop").classList.add("hide");
  customDraft = null;
}

function syncTopStatusText() {
  const topEl = $("#readerTopTitle");
  if (!topEl) return;
  if (!currentBook) {
    topEl.textContent = "正在载入…";
    return;
  }
  if (currentBook.ext === "pdf") {
    topEl.textContent = currentBook.title;
    return;
  }
  if (readerState === "menu") {
    if (isPaginatedMode()) {
      const remain = Math.max(0, totalPages - 1 - currentPageIdx);
      topEl.textContent = remain === 0 ? "本章最后一页" : ("本章还剩 " + remain + " 页");
    } else {
      topEl.textContent = "第 " + (currentChapterIdx + 1) + " / " + Math.max(1, currentToc.length) + " 章";
    }
    return;
  }
  if (readerState === "minimal") {
    topEl.textContent = currentBook.title;
    return;
  }
  topEl.textContent = currentChapterTitle || currentBook.title;
}

function setReaderState(nextState) {
  const ov = $("#readerOverlay");
  if (!ov) return;
  const isPdf = !!(currentBook && currentBook.ext === "pdf");
  const resolved = isPdf ? "minimal" : (["pure", "minimal", "menu"].includes(nextState) ? nextState : "pure");
  readerState = resolved;
  ov.setAttribute("data-rstate", resolved);
  const stack = $("#readerStackMenu");
  if (stack) stack.classList.toggle("hide", resolved !== "menu" || isPdf);
  const fab = $("#btnReaderCornerMenu");
  if (fab) fab.setAttribute("aria-expanded", String(resolved === "menu"));
  syncTopStatusText();
}

// ---- Pagination & Anchor Engine (Apple Books 5.6 saveLocationForStyleChange) ----

function getCurrentRatio() {
  if (isPaginatedMode()) {
    if (totalPages <= 1) return 0;
    return Math.max(0, Math.min(1, currentPageIdx / (totalPages - 1)));
  }
  const sc = $("#readerScroll");
  if (!sc) return 0;
  const maxScroll = sc.scrollHeight - sc.clientHeight;
  if (maxScroll <= 10) return 0;
  return Math.max(0, Math.min(1, sc.scrollTop / maxScroll));
}

function computePercent(chIdx, ratio) {
  const total = Math.max(1, currentToc.length);
  const raw = ((chIdx + Math.max(0, Math.min(1, ratio))) / total) * 100;
  return Math.max(0, Math.min(100, Math.round(raw * 10) / 10));
}

function captureAnchorPidx() {
  const art = $("#readerArticle");
  if (!art) return -1;
  const blocks = art.querySelectorAll("[data-pidx]");
  if (!blocks.length) return -1;
  if (isPaginatedMode()) {
    const stage = $("#readerPageStage");
    if (!stage) return -1;
    const sr = stage.getBoundingClientRect();
    for (const el of blocks) {
      const r = el.getBoundingClientRect();
      if (r.right > sr.left + 8 && r.left < sr.right - 8 && r.bottom > sr.top + 4) {
        return Number(el.getAttribute("data-pidx"));
      }
    }
    return 0;
  }
  const sc = $("#readerScroll");
  const topEdge = sc ? sc.getBoundingClientRect().top + 52 : 52;
  for (const el of blocks) {
    const r = el.getBoundingClientRect();
    if (r.bottom >= topEdge) {
      return Number(el.getAttribute("data-pidx"));
    }
  }
  return 0;
}

function restoreScrollAnchor(pidx) {
  const sc = $("#readerScroll");
  const art = $("#readerArticle");
  if (!sc || !art || pidx < 0) return;
  const el = art.querySelector('[data-pidx="' + pidx + '"]');
  if (el) {
    const scRect = sc.getBoundingClientRect();
    const elRect = el.getBoundingClientRect();
    sc.scrollTop = Math.max(0, sc.scrollTop + (elRect.top - scRect.top) - 62);
  }
}

function layoutPaginated(opts) {
  const ov = $("#readerOverlay");
  const sc = $("#readerScroll");
  const stage = $("#readerPageStage");
  const art = $("#readerArticle");
  const fold = $("#readerSpreadFold");
  if (!ov || !sc || !stage || !art) return;

  if (!isPaginatedMode() || (currentBook && currentBook.ext === "pdf")) {
    stage.style.width = "";
    stage.style.height = "";
    art.style.width = "";
    art.style.transform = "";
    art.style.removeProperty("--r-col-w");
    art.style.removeProperty("--r-col-gap");
    if (fold) fold.classList.add("hide");
    if (opts && typeof opts.anchorPidx === "number" && opts.anchorPidx >= 0) {
      restoreScrollAnchor(opts.anchorPidx);
    } else if (opts && opts.targetEl) {
      opts.targetEl.scrollIntoView({ block: "center" });
    } else if (opts && typeof opts.ratio === "number") {
      const r = opts.ratio < 0 ? 1 : Math.max(0, Math.min(1, opts.ratio));
      sc.scrollTop = Math.round(Math.max(0, sc.scrollHeight - sc.clientHeight) * r);
    }
    updateProgressIndicators();
    return;
  }

  const prevTrans = art.style.transition;
  art.style.transition = "none";
  art.style.transform = "translate3d(0, 0, 0)";
  stage.style.width = "";
  art.style.width = "";

  const scStyle = getComputedStyle(sc);
  const padX = (parseFloat(scStyle.paddingLeft) || 0) + (parseFloat(scStyle.paddingRight) || 0);
  const padY = (parseFloat(scStyle.paddingTop) || 0) + (parseFloat(scStyle.paddingBottom) || 0);
  const availW = Math.max(240, Math.floor(sc.clientWidth - padX - 8));
  const availH = Math.max(200, Math.floor(sc.clientHeight - padY));
  const widthCap = currentPrefs.width === "narrow" ? 640 : (currentPrefs.width === "wide" ? 1280 : 1080);
  const cappedW = Math.min(availW, widthCap);

  // Snap stage height cleanly to whole line-height rows so bottom text lines never slice
  const computedLh = parseFloat(getComputedStyle(art).lineHeight) || (currentPrefs.fontSize * currentPrefs.lineHeight);
  const safeRows = Math.max(4, Math.floor(availH / computedLh));
  const snappedH = Math.min(availH, Math.ceil(safeRows * computedLh));

  isSpreadActive = cappedW >= 860 && currentPrefs.width !== "narrow";
  const colGap = isSpreadActive ? 64 : 32;
  const colW = isSpreadActive ? Math.floor((cappedW - colGap) / 2) : cappedW;
  const exactStageW = isSpreadActive ? (colW * 2 + colGap) : colW;

  stage.style.width = exactStageW + "px";
  stage.style.height = snappedH + "px";
  art.style.width = exactStageW + "px";
  art.style.setProperty("--r-col-w", colW + "px");
  art.style.setProperty("--r-col-gap", colGap + "px");
  if (fold) fold.classList.toggle("hide", !isSpreadActive);

  void art.offsetWidth;

  const colStep = colW + colGap;
  pageStride = exactStageW + colGap;
  const totalCols = Math.max(1, Math.round((art.scrollWidth + colGap) / colStep));
  totalPages = isSpreadActive ? Math.max(1, Math.ceil(totalCols / 2)) : totalCols;

  let nextPage = currentPageIdx;
  if (opts && typeof opts.pageIdx === "number") {
    nextPage = opts.pageIdx;
  } else if (opts && opts.targetEl && opts.targetEl.isConnected) {
    const relX = opts.targetEl.getBoundingClientRect().left - stage.getBoundingClientRect().left;
    nextPage = Math.floor((relX + 8) / pageStride);
  } else if (opts && typeof opts.anchorPidx === "number" && opts.anchorPidx >= 0) {
    const anchorEl = art.querySelector('[data-pidx="' + opts.anchorPidx + '"]');
    if (anchorEl) {
      const relX = anchorEl.getBoundingClientRect().left - stage.getBoundingClientRect().left;
      nextPage = Math.floor((relX + 8) / pageStride);
    }
  } else if (opts && typeof opts.ratio === "number") {
    if (opts.ratio < 0) nextPage = totalPages - 1;
    else nextPage = Math.round(Math.max(0, Math.min(1, opts.ratio)) * Math.max(0, totalPages - 1));
  }

  currentPageIdx = Math.max(0, Math.min(totalPages - 1, nextPage));
  art.style.transform = "translate3d(" + (-currentPageIdx * pageStride) + "px, 0, 0)";
  void art.offsetWidth;
  art.style.transition = prevTrans;
  updateProgressIndicators();
}

function goPageDelta(delta, fromTapOrSwipe) {
  if (!currentBook || currentBook.ext === "pdf") return;
  hideSelectionBar();
  recordActiveReadingPulse();
  if (fromTapOrSwipe && readerState !== "pure") {
    setReaderState("pure");
  }
  if (!isPaginatedMode()) {
    goChapter(currentChapterIdx + (delta > 0 ? 1 : -1), 0);
    return;
  }
  const target = currentPageIdx + delta;
  if (target < 0) {
    if (currentChapterIdx > 0) loadChapter(currentChapterIdx - 1, -1);
    else showToast("已经是第一页", "info");
    return;
  }
  if (target >= totalPages) {
    if (currentChapterIdx < currentToc.length - 1) loadChapter(currentChapterIdx + 1, 0);
    else showToast("已读到全书末尾", "ok");
    return;
  }
  currentPageIdx = target;
  const art = $("#readerArticle");
  if (art) {
    art.classList.remove("curl-next", "curl-prev", "fade-turn");
    void art.offsetWidth;
    if (currentPrefs.pageTurn === "curl") {
      art.classList.add(delta > 0 ? "curl-next" : "curl-prev");
    } else if (currentPrefs.pageTurn === "fade") {
      art.classList.add("fade-turn");
    }
    art.style.transform = "translate3d(" + (-currentPageIdx * pageStride) + "px, 0, 0)";
  }
  scheduleProgressSave();
}

function jumpToPageInChapter(pageOneBased) {
  if (!currentBook || currentBook.ext === "pdf") return;
  const idx = Math.max(0, Math.min(totalPages - 1, Number(pageOneBased) - 1));
  if (!isPaginatedMode()) {
    const ratio = totalPages > 1 ? idx / (totalPages - 1) : 0;
    layoutPaginated({ ratio });
  } else {
    layoutPaginated({ pageIdx: idx });
  }
  scheduleProgressSave();
}

// ---- Theme, Typography & Live Customizer ----

function applyReaderPrefs(patch, persist) {
  const ov = $("#readerOverlay");
  const stage = $("#readerPageStage");
  const prevPaginated = isPaginatedMode();
  const prevTypographySig = [
    currentPrefs.font,
    currentPrefs.boldText,
    currentPrefs.fontSize,
    currentPrefs.customLayout,
    currentPrefs.lineHeight,
    currentPrefs.charSpacing,
    currentPrefs.wordSpacing,
    currentPrefs.width,
    currentPrefs.justify,
    currentPrefs.pageTurn,
  ].join("|");
  const anchorPidx = (isReaderOpen() && currentBook && currentBook.ext !== "pdf") ? captureAnchorPidx() : -1;

  currentPrefs = Object.assign({}, currentPrefs, patch || {});
  currentPrefs.fontSize = Math.max(14, Math.min(26, Math.round(Number(currentPrefs.fontSize) || 18)));
  currentPrefs.lineHeight = Math.round(Math.max(1.2, Math.min(2.2, Number(currentPrefs.lineHeight) || 1.75)) * 100) / 100;
  currentPrefs.charSpacing = Math.max(0, Math.min(16, Math.round(Number(currentPrefs.charSpacing) || 0)));
  currentPrefs.wordSpacing = Math.max(0, Math.min(24, Math.round(Number(currentPrefs.wordSpacing) || 0)));
  currentPrefs.brightness = Math.max(45, Math.min(100, Math.round(Number(currentPrefs.brightness) || 100)));

  const nextPaginated = isPaginatedMode();
  const nextTypographySig = [
    currentPrefs.font,
    currentPrefs.boldText,
    currentPrefs.fontSize,
    currentPrefs.customLayout,
    currentPrefs.lineHeight,
    currentPrefs.charSpacing,
    currentPrefs.wordSpacing,
    currentPrefs.width,
    currentPrefs.justify,
    currentPrefs.pageTurn,
  ].join("|");
  const needsRelayout = (prevPaginated !== nextPaginated) || (prevTypographySig !== nextTypographySig);

  if (ov) {
    const effMode = getEffectiveAppearance();
    ov.setAttribute("data-rpreset", currentPrefs.preset);
    ov.setAttribute("data-rmode", effMode);
    ov.setAttribute("data-rfont", currentPrefs.font);
    ov.setAttribute("data-rbold", currentPrefs.boldText ? "1" : "0");
    ov.setAttribute("data-rwidth", currentPrefs.width);
    ov.setAttribute("data-rlayout", nextPaginated ? "paginated" : "scroll");
    ov.setAttribute("data-ranim", currentPrefs.pageTurn === "scroll" ? "slide" : currentPrefs.pageTurn);
    ov.setAttribute("data-rjustify", currentPrefs.justify ? "1" : "0");

    const effLh = currentPrefs.customLayout ? currentPrefs.lineHeight : 1.75;
    const effLs = currentPrefs.customLayout ? (currentPrefs.charSpacing / 100) : 0;
    const effWs = currentPrefs.customLayout ? (currentPrefs.wordSpacing / 100) : 0;
    ov.style.setProperty("--r-fs", currentPrefs.fontSize + "px");
    ov.style.setProperty("--r-lh", String(effLh));
    ov.style.setProperty("--r-ls", effLs.toFixed(3) + "em");
    ov.style.setProperty("--r-ws", effWs.toFixed(3) + "em");
    syncBrowserThemeColor(false);
    applyBrightnessVeil(currentPrefs.brightness);
  }

  syncThemeSheetControls();

  if (needsRelayout && isReaderOpen() && currentBook && currentBook.ext !== "pdf") {
    if (stage) stage.classList.add("is-reflowing");
    requestAnimationFrame(() => {
      layoutPaginated({ anchorPidx });
      if (stage) {
        setTimeout(() => stage.classList.remove("is-reflowing"), 110);
      }
    });
  }

  saveLocalPrefs(currentPrefs);
  if (persist) {
    if (prefsTimer) clearTimeout(prefsTimer);
    prefsTimer = setTimeout(() => {
      prefsTimer = null;
      api("/api/auth/prefs", toBackendPrefsPayload(currentPrefs)).catch(() => {});
    }, 360);
  }
}

function syncThemeSheetControls() {
  if ($("#readerBrightRange")) $("#readerBrightRange").value = String(currentPrefs.brightness);
  document.querySelectorAll("#aaThemes [data-set-preset]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-preset") === currentPrefs.preset);
  });
  document.querySelectorAll("#readerPageTurnPop [data-set-pturn]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-pturn") === currentPrefs.pageTurn);
  });
  document.querySelectorAll("#readerAppearancePop [data-set-rmode]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-rmode") === currentPrefs.appearance);
  });
  document.querySelectorAll("#readerAppearanceSeg [data-set-rmode]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-rmode") === currentPrefs.appearance);
  });
  const apBtn = $("#btnAppearancePop");
  if (apBtn) {
    apBtn.setAttribute("title", "明暗外观：" + (APPEARANCE_LABELS[currentPrefs.appearance] || "深色"));
    apBtn.setAttribute("aria-label", "切换明暗外观，当前 " + (APPEARANCE_LABELS[currentPrefs.appearance] || "深色"));
  }
  const quickBtn = $("#btnReaderQuickMode");
  if (quickBtn) {
    const isDark = getEffectiveAppearance() === "dark";
    quickBtn.innerHTML = (isDark ? QUICK_MOON_SVG : QUICK_SUN_SVG) + "<span>" + (isDark ? "深色" : "浅色") + "</span>";
    quickBtn.setAttribute("title", isDark ? "切换到浅色阅读" : "切换到深色阅读");
    quickBtn.setAttribute("aria-label", isDark ? "切换到浅色阅读" : "切换到深色阅读");
  }
}

// ---- Quick Light/Dark toggle, appearance segmented bar & app theme sync ----
(function initReaderAppearanceExtras() {
  const quickBtn = $("#btnReaderQuickMode");
  if (quickBtn) {
    quickBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const eff = getEffectiveAppearance();
      applyReaderPrefs({ appearance: eff === "dark" ? "light" : "dark" }, true);
    });
  }
  document.querySelectorAll("#readerAppearanceSeg [data-set-rmode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-set-rmode") || "dark";
      if (["light", "dark", "system", "ambient"].includes(mode)) {
        applyReaderPrefs({ appearance: mode }, true);
      }
    });
  });
  window.addEventListener("ebook-theme-change", (ev) => {
    const next = ev && ev.detail ? ev.detail.theme : "";
    if (next !== "light" && next !== "dark") return;
    applyReaderPrefs({ appearance: next }, true);
  });
})();

// ---- Level-2 Custom Theme Sheet (Live Book Excerpt Preview) ----

function capturePreviewParagraphs() {
  const art = $("#readerArticle");
  const fallback = [
    "山色空蒙，晚风拂过青石板路，远处的灯火如星河般缓缓亮起。他在书案前坐下，翻开那册泛着墨香的旧卷，字里行间仿佛藏着一整座安静的江南古镇。",
    "书页翻动时的细微声响，在深夜显得格外清澈，让人忘却窗外城市的喧嚣与流年。",
  ];
  if (!art) return fallback;
  const pidx = Math.max(0, captureAnchorPidx());
  const blocks = Array.from(art.querySelectorAll(".reader-prose p"));
  if (!blocks.length) return fallback;
  const start = Math.max(0, Math.min(blocks.length - 1, pidx));
  const picked = [];
  for (let i = start; i < blocks.length && picked.length < 2; i += 1) {
    const txt = (blocks[i].textContent || "").trim();
    if (txt.length >= 12) picked.push(txt.slice(0, 180));
  }
  return picked.length ? picked : fallback;
}

function renderCustomDraftPreview() {
  if (!customDraft) return;
  const txt = $("#customPreviewText");
  if (txt) {
    const effLh = customDraft.customLayout ? customDraft.lineHeight : 1.75;
    const effLs = customDraft.customLayout ? (customDraft.charSpacing / 100) : 0;
    const effWs = customDraft.customLayout ? (customDraft.wordSpacing / 100) : 0;
    txt.style.fontFamily = FONT_STACKS[customDraft.font] || FONT_STACKS.serif;
    txt.style.fontSize = customDraft.fontSize + "px";
    txt.style.fontWeight = (customDraft.boldText || customDraft.preset === "bold") ? "620" : "400";
    txt.style.lineHeight = String(effLh);
    txt.style.letterSpacing = effLs.toFixed(3) + "em";
    txt.style.wordSpacing = effWs.toFixed(3) + "em";
    txt.style.textAlign = customDraft.justify ? "justify" : "left";
  }
  if ($("#customFontName")) $("#customFontName").textContent = FONT_LABELS[customDraft.font] || "宋体";
  document.querySelectorAll("#customFontList [data-custom-font]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-custom-font") === customDraft.font);
  });
  if ($("#chkCustomBold")) $("#chkCustomBold").checked = !!customDraft.boldText;
  if ($("#chkCustomLayout")) $("#chkCustomLayout").checked = !!customDraft.customLayout;
  if ($("#customSlidersWrap")) $("#customSlidersWrap").classList.toggle("is-disabled", !customDraft.customLayout);
  if ($("#rngCustomLh")) $("#rngCustomLh").value = String(customDraft.lineHeight);
  if ($("#valCustomLh")) $("#valCustomLh").textContent = Number(customDraft.lineHeight).toFixed(2);
  if ($("#rngCustomLs")) $("#rngCustomLs").value = String(customDraft.charSpacing);
  if ($("#valCustomLs")) $("#valCustomLs").textContent = customDraft.charSpacing + "%";
  if ($("#rngCustomWs")) $("#rngCustomWs").value = String(customDraft.wordSpacing);
  if ($("#valCustomWs")) $("#valCustomWs").textContent = customDraft.wordSpacing + "%";
  if ($("#chkCustomJustify")) $("#chkCustomJustify").checked = !!customDraft.justify;
  document.querySelectorAll("#aaWidthSeg [data-set-rwidth]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-rwidth") === customDraft.width);
  });
}

function openCustomThemeSheet() {
  closeInlinePopovers();
  if ($("#readerThemeBackdrop")) $("#readerThemeBackdrop").classList.add("hide");
  customDraft = Object.assign({}, currentPrefs);
  const paras = capturePreviewParagraphs();
  if ($("#customPreviewText")) {
    $("#customPreviewText").innerHTML = paras.map((p) => "<p>" + esc(p) + "</p>").join("");
  }
  if ($("#customFontList")) $("#customFontList").classList.add("hide");
  if ($("#btnToggleFontList")) $("#btnToggleFontList").setAttribute("aria-expanded", "false");
  renderCustomDraftPreview();
  if ($("#readerCustomBackdrop")) $("#readerCustomBackdrop").classList.remove("hide");
}

function closeCustomThemeSheet(applyChanges) {
  if (applyChanges && customDraft) {
    applyReaderPrefs(customDraft, true);
  }
  customDraft = null;
  if ($("#readerCustomBackdrop")) $("#readerCustomBackdrop").classList.add("hide");
  if ($("#readerThemeBackdrop")) $("#readerThemeBackdrop").classList.remove("hide");
}

// ---- Progress Indicators, Jump-Back & Bookmark State ----

function updateProgressIndicators() {
  if (!currentBook) return;
  const totalCh = Math.max(1, currentToc.length);
  const ratio = getCurrentRatio();
  const pct = computePercent(currentChapterIdx, ratio);
  const pctInt = Math.round(pct);

  if ($("#readerBotCounter")) {
    if (isPaginatedMode()) {
      $("#readerBotCounter").textContent =
        "第 " + (currentPageIdx + 1) + " / " + totalPages + " 页 · " + pctInt + "%";
    } else {
      $("#readerBotCounter").textContent =
        "第 " + (currentChapterIdx + 1) + " / " + totalCh + " 章 · " + pctInt + "%";
    }
  }
  if ($("#menuTocPct")) $("#menuTocPct").textContent = pctInt + "%";
  if ($("#menuTocProgFill")) $("#menuTocProgFill").style.width = Math.max(4, pctInt) + "%";
  if ($("#readerTocSub")) {
    const chLabel = currentChapterTitle ? (currentChapterTitle + " · ") : "";
    $("#readerTocSub").textContent = isPaginatedMode()
      ? (chLabel + "本章第 " + (currentPageIdx + 1) + " / " + totalPages + " 页 · 共 " + totalCh + " 章 · " + pctInt + "%")
      : (chLabel + "第 " + (currentChapterIdx + 1) + " / " + totalCh + " 章 · 总进度 " + pctInt + "%");
  }
  syncTopStatusText();
}

function renderJumpBackPill() {
  const btn = $("#btnReaderJumpBack");
  const txt = $("#readerJumpBackText");
  if (!btn || !txt) return;
  if (jumpBackTarget) {
    txt.textContent = "← 返回第 " + (jumpBackTarget.chapterIdx + 1) + " 章";
    btn.classList.remove("hide");
  } else if (jumpForwardTarget) {
    txt.textContent = "回到第 " + (jumpForwardTarget.chapterIdx + 1) + " 章 →";
    btn.classList.remove("hide");
  } else {
    btn.classList.add("hide");
  }
}

function recordJumpOrigin(destChapterIdx) {
  if (!currentBook || currentBook.ext === "pdf") return;
  if (destChapterIdx === currentChapterIdx) return;
  jumpBackTarget = {
    chapterIdx: currentChapterIdx,
    chapterTitle: currentChapterTitle,
    ratio: getCurrentRatio(),
  };
  jumpForwardTarget = null;
  renderJumpBackPill();
}

function triggerJumpBack() {
  if (jumpBackTarget) {
    const dest = jumpBackTarget;
    jumpForwardTarget = {
      chapterIdx: currentChapterIdx,
      chapterTitle: currentChapterTitle,
      ratio: getCurrentRatio(),
    };
    jumpBackTarget = null;
    renderJumpBackPill();
    loadChapter(dest.chapterIdx, dest.ratio);
  } else if (jumpForwardTarget) {
    const dest = jumpForwardTarget;
    jumpBackTarget = {
      chapterIdx: currentChapterIdx,
      chapterTitle: currentChapterTitle,
      ratio: getCurrentRatio(),
    };
    jumpForwardTarget = null;
    renderJumpBackPill();
    loadChapter(dest.chapterIdx, dest.ratio);
  }
}

function syncBookmarkButtonState() {
  const btn = $("#btnReaderBookmark");
  if (!btn) return;
  const hasHere = currentBookmarks.some((bm) => Number(bm.chapterIdx) === currentChapterIdx);
  btn.classList.toggle("is-active", hasHere);
  btn.setAttribute("aria-pressed", String(hasHere));
}

function flushProgress(useBeacon) {
  if (!currentBook) return;
  const isPdf = currentBook.ext === "pdf";
  const ratio = isPdf ? 0 : getCurrentRatio();
  const prevPct = Number((currentBook.progress && currentBook.progress.percent) || 0);
  const pct = isPdf
    ? (prevPct > 0 ? prevPct : 1)
    : computePercent(currentChapterIdx, ratio);
  const payload = {
    chapterIdx: isPdf ? 0 : currentChapterIdx,
    chapterTitle: isPdf ? "PDF 文档" : (currentChapterTitle || ""),
    scrollRatio: Math.round(ratio * 10000) / 10000,
    percent: pct,
  };
  const url = "/api/reader/books/" + encodeURIComponent(currentBook.id) + "/progress";
  if (useBeacon && typeof navigator.sendBeacon === "function") {
    try {
      const blob = new Blob([JSON.stringify(payload)], { type: "application/json" });
      navigator.sendBeacon(url, blob);
      return;
    } catch (_) { }
  }
  api(url, payload).catch(() => {});
}

function scheduleProgressSave() {
  updateProgressIndicators();
  if (progressTimer) clearTimeout(progressTimer);
  progressTimer = setTimeout(() => {
    progressTimer = null;
    flushProgress(false);
  }, 1400);
}

function captureVisibleExcerpt() {
  const art = $("#readerArticle");
  if (!art) return "";
  const pidx = captureAnchorPidx();
  if (pidx >= 0) {
    const el = art.querySelector('[data-pidx="' + pidx + '"]');
    if (el) return (el.textContent || "").trim().slice(0, 90);
  }
  return (art.textContent || "").trim().slice(0, 90);
}

function cachePut(idx, data) {
  chapterCache.set(idx, data);
  while (chapterCache.size > 8) {
    const firstKey = chapterCache.keys().next().value;
    chapterCache.delete(firstKey);
  }
}

async function fetchChapterData(bookId, idx) {
  if (chapterCache.has(idx)) return chapterCache.get(idx);
  const res = await api("/api/reader/books/" + encodeURIComponent(bookId) + "/chapter/" + idx);
  if (res && res.ok) cachePut(idx, res);
  return res;
}

function prefetchNextChapter(bookId, nextIdx) {
  if (!currentBook || currentBook.id !== bookId) return;
  if (nextIdx < 0 || nextIdx >= currentToc.length || chapterCache.has(nextIdx)) return;
  api("/api/reader/books/" + encodeURIComponent(bookId) + "/chapter/" + nextIdx)
    .then((res) => {
      if (res && res.ok && currentBook && currentBook.id === bookId) cachePut(nextIdx, res);
    })
    .catch(() => {});
}

// ---- Deterministic DOM Text-Node Highlighter for Annotations & Search Hits ----

function wrapTextOccurrence(rootEl, needle, opts) {
  if (!rootEl || !needle) return null;
  const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT, null);
  const nodes = [];
  let full = "";
  let n;
  while ((n = walker.nextNode())) {
    if (n.parentElement && n.parentElement.closest("script, style")) continue;
    const t = n.nodeValue || "";
    if (!t) continue;
    const insideMark = !!(n.parentElement && n.parentElement.closest("mark.r-hl, mark.r-search-hit"));
    nodes.push({ node: n, start: full.length, end: full.length + t.length, insideMark });
    full += t;
  }
  if (!full) return null;

  const caseInsensitive = !!(opts && opts.caseInsensitive);
  const hay = caseInsensitive ? full.toLowerCase() : full;
  const q = caseInsensitive ? needle.toLowerCase() : needle;
  const targetOcc = (opts && typeof opts.occurrence === "number") ? Math.max(0, opts.occurrence) : 0;
  const prefix = (opts && opts.prefix) || "";
  const suffix = (opts && opts.suffix) || "";

  let bestIdx = -1;
  if (prefix || suffix) {
    let pos = 0;
    let bestScore = -1;
    while (true) {
      const idx = hay.indexOf(q, pos);
      if (idx === -1) break;
      let score = 0;
      if (prefix && full.slice(Math.max(0, idx - prefix.length), idx).endsWith(prefix.slice(-12))) score += 2;
      if (suffix && full.slice(idx + q.length, idx + q.length + suffix.length).startsWith(suffix.slice(0, 12))) score += 2;
      if (score > bestScore) {
        bestScore = score;
        bestIdx = idx;
      }
      pos = idx + 1;
    }
  } else {
    let pos = 0;
    for (let k = 0; k <= targetOcc; k += 1) {
      const idx = hay.indexOf(q, pos);
      if (idx === -1) break;
      bestIdx = idx;
      pos = idx + Math.max(1, q.length);
    }
  }
  if (bestIdx === -1) return null;

  const matchStart = bestIdx;
  const matchEnd = bestIdx + q.length;
  let firstMark = null;

  for (let i = nodes.length - 1; i >= 0; i -= 1) {
    const seg = nodes[i];
    if (seg.insideMark || seg.end <= matchStart || seg.start >= matchEnd) continue;
    const localStart = Math.max(0, matchStart - seg.start);
    const localEnd = Math.min(seg.node.nodeValue.length, matchEnd - seg.start);
    if (localEnd <= localStart) continue;
    const range = document.createRange();
    range.setStart(seg.node, localStart);
    range.setEnd(seg.node, localEnd);
    const mark = document.createElement("mark");
    mark.className = (opts && opts.className) || "r-hl hl-indigo";
    if (opts && opts.annId) mark.setAttribute("data-ann-id", opts.annId);
    if (opts && opts.title) mark.title = opts.title;
    try {
      range.surroundContents(mark);
      firstMark = mark;
    } catch (_) { }
  }
  return firstMark;
}

function applyChapterAnnotations() {
  const prose = $("#readerArticle .reader-prose");
  if (!prose) return;
  const chAnns = currentAnnotations.filter((a) => Number(a.chapterIdx) === currentChapterIdx);
  chAnns.forEach((ann) => {
    wrapTextOccurrence(prose, ann.quote, {
      prefix: ann.prefix,
      suffix: ann.suffix,
      className: "r-hl hl-" + (ann.color || "indigo"),
      annId: ann.id,
      title: ann.note ? ("批注：" + ann.note) : "点击编辑或删除高亮",
    });
  });
}

async function loadChapter(idx, targetScrollRatio, postOpts) {
  if (!currentBook) return;
  hideSelectionBar();
  const total = Math.max(1, currentToc.length);
  const clamped = Math.max(0, Math.min(total - 1, Number(idx) || 0));
  const bookId = currentBook.id;
  const art = $("#readerArticle");
  if (art) art.innerHTML = '<div class="reader-loading">正在加载章节…</div>';

  const ch = await fetchChapterData(bookId, clamped);
  if (!currentBook || currentBook.id !== bookId) return;
  if (!ch || !ch.ok) {
    if (art) art.innerHTML = '<div class="reader-loading">章节加载失败，请重试或切换目录。</div>';
    return;
  }

  currentChapterIdx = ch.index;
  currentChapterTitle = ch.title || ("第 " + (ch.index + 1) + " 章");
  const tocEntry = currentToc.find((item) => Number(item.index) === Number(ch.index));
  if (tocEntry && ch.title && (!tocEntry.title || /^第 \d+ 节$/.test(tocEntry.title))) {
    tocEntry.title = ch.title;
  }
  const hasPrev = ch.index > 0;
  const hasNext = ch.index < (ch.total || total) - 1;

  if (art) {
    art.innerHTML =
      '<h1 class="reader-ch-title">' + esc(currentChapterTitle) + "</h1>" +
      '<div class="reader-prose">' + (ch.html || "") + "</div>" +
      '<div class="reader-ch-nav-end">' +
        '<button type="button" id="btnEndPrev"' + (hasPrev ? "" : " disabled") + ">← 上一章</button>" +
        '<span class="hint num">' + (ch.index + 1) + " / " + (ch.total || total) + "</span>" +
        '<button type="button" id="btnEndNext"' + (hasNext ? "" : " disabled") + ">下一章 →</button>" +
      "</div>";

    art.querySelectorAll(".reader-prose p, .reader-prose h1, .reader-prose h2, .reader-prose h3, .reader-prose blockquote, .reader-prose li").forEach((el, i) => {
      el.setAttribute("data-pidx", String(i));
    });

    const endPrev = $("#btnEndPrev");
    const endNext = $("#btnEndNext");
    if (endPrev) endPrev.onclick = (e) => { e.stopPropagation(); goChapter(currentChapterIdx - 1, 0); };
    if (endNext) endNext.onclick = (e) => { e.stopPropagation(); goChapter(currentChapterIdx + 1, 0); };

    applyChapterAnnotations();
  }

  let focusTargetEl = null;
  if (postOpts && postOpts.searchQuery) {
    const prose = $("#readerArticle .reader-prose");
    focusTargetEl = wrapTextOccurrence(prose, postOpts.searchQuery, {
      caseInsensitive: true,
      occurrence: postOpts.matchIndex || 0,
      className: "r-search-hit",
    });
  } else if (postOpts && postOpts.annId) {
    focusTargetEl = findAnnMarks(postOpts.annId)[0] || null;
  }

  requestAnimationFrame(() => {
    const ratioArg = typeof targetScrollRatio === "number" ? targetScrollRatio : 0;
    layoutPaginated(focusTargetEl ? { targetEl: focusTargetEl } : { ratio: ratioArg });
    syncBookmarkButtonState();
    flushProgress(false);
  });

  renderTocList();
  prefetchNextChapter(bookId, currentChapterIdx + 1);
}

function goChapter(nextIdx, ratio) {
  if (!currentBook || currentBook.ext === "pdf") return;
  const total = Math.max(1, currentToc.length);
  if (nextIdx < 0 || nextIdx >= total) return;
  loadChapter(nextIdx, typeof ratio === "number" ? ratio : 0);
}

// ---- Selection Highlight & Note Floating Bar ----

function hideSelectionBar() {
  pendingSelection = null;
  editingAnnId = "";
  const bar = $("#readerSelBar");
  if (bar) bar.classList.add("hide");
  if ($("#selNoteBox")) $("#selNoteBox").classList.add("hide");
  if ($("#selNoteInput")) $("#selNoteInput").value = "";
  if ($("#btnSelDelete")) $("#btnSelDelete").classList.add("hide");
}

function positionSelBar(rect) {
  const bar = $("#readerSelBar");
  if (!bar || !rect) return;
  bar.classList.remove("hide");
  const bw = bar.offsetWidth || 280;
  const bh = bar.offsetHeight || 44;
  let left = rect.left + rect.width / 2 - bw / 2;
  left = Math.max(10, Math.min(window.innerWidth - bw - 10, left));
  let top = rect.top - bh - 12;
  if (top < 60) top = Math.min(window.innerHeight - bh - 14, rect.bottom + 12);
  bar.style.left = Math.round(left) + "px";
  bar.style.top = Math.round(top) + "px";
}

function checkTextSelection() {
  if (!isReaderOpen() || !currentBook || currentBook.ext === "pdf") return;
  const sel = window.getSelection ? window.getSelection() : null;
  if (!sel || sel.isCollapsed) return;
  const prose = $("#readerArticle .reader-prose");
  if (!prose) return;
  const range = sel.rangeCount > 0 ? sel.getRangeAt(0) : null;
  if (!range || !prose.contains(range.commonAncestorContainer)) return;
  const quote = sel.toString().trim();
  if (quote.length < 2 || quote.length > 600) return;

  let prefix = "";
  let suffix = "";
  try {
    const preR = document.createRange();
    preR.selectNodeContents(prose);
    preR.setEnd(range.startContainer, range.startOffset);
    prefix = preR.toString().slice(-32);
    const sufR = document.createRange();
    sufR.selectNodeContents(prose);
    sufR.setStart(range.endContainer, range.endOffset);
    suffix = sufR.toString().slice(0, 32);
  } catch (_) {
    const blockText = (range.startContainer.textContent || "");
    prefix = blockText.slice(Math.max(0, range.startOffset - 32), range.startOffset);
    suffix = (range.endContainer.textContent || "").slice(range.endOffset, range.endOffset + 32);
  }
  const rect = range.getBoundingClientRect();
  if (!rect || (rect.width === 0 && rect.height === 0)) return;

  editingAnnId = "";
  pendingSelection = { quote, prefix, suffix, color: "indigo", rect };
  if ($("#selNoteBox")) $("#selNoteBox").classList.add("hide");
  if ($("#btnSelDelete")) $("#btnSelDelete").classList.add("hide");
  positionSelBar(rect);
}

function openExistingAnnotationBar(annId, markEl) {
  const ann = currentAnnotations.find((a) => a.id === annId);
  if (!ann || !markEl) return;
  editingAnnId = annId;
  pendingSelection = {
    quote: ann.quote,
    prefix: ann.prefix,
    suffix: ann.suffix,
    color: ann.color || "indigo",
    rect: markEl.getBoundingClientRect(),
  };
  if ($("#btnSelDelete")) $("#btnSelDelete").classList.remove("hide");
  if ($("#selNoteInput")) $("#selNoteInput").value = ann.note || "";
  if ($("#selNoteBox")) $("#selNoteBox").classList.toggle("hide", !ann.note);
  positionSelBar(pendingSelection.rect);
}

function saveAnnotation(color, noteText) {
  if (!currentBook) return;
  if (editingAnnId) {
    const id = editingAnnId;
    api("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/annotations/" + encodeURIComponent(id), {
      color,
      note: noteText,
    }).then((r) => {
      if (r && r.ok) {
        const idx = currentAnnotations.findIndex((a) => a.id === id);
        if (idx !== -1) {
          currentAnnotations[idx].color = r.color;
          currentAnnotations[idx].note = r.note;
        }
        findAnnMarks(id).forEach((m) => {
          m.className = "r-hl hl-" + r.color;
          m.title = r.note ? ("批注：" + r.note) : "点击编辑或删除高亮";
        });
        renderAnnotationsList();
        hideSelectionBar();
        showToast("已更新高亮与批注", "ok");
      }
    });
    return;
  }

  if (!pendingSelection) return;
  const payload = {
    chapterIdx: currentChapterIdx,
    chapterTitle: currentChapterTitle,
    quote: pendingSelection.quote,
    prefix: pendingSelection.prefix,
    suffix: pendingSelection.suffix,
    color: color || "indigo",
    note: noteText || "",
  };
  api("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/annotations", payload).then((r) => {
    if (r && r.ok && r.annotation) {
      currentAnnotations.unshift(r.annotation);
      const prose = $("#readerArticle .reader-prose");
      if (prose) {
        wrapTextOccurrence(prose, r.annotation.quote, {
          prefix: r.annotation.prefix,
          suffix: r.annotation.suffix,
          className: "r-hl hl-" + r.annotation.color,
          annId: r.annotation.id,
          title: r.annotation.note ? ("批注：" + r.annotation.note) : "点击编辑或删除高亮",
        });
      }
      if (window.getSelection) window.getSelection().removeAllRanges();
      renderAnnotationsList();
      hideSelectionBar();
      showToast(payload.note ? "高亮与批注已保存" : "已添加划线高亮", "ok");
    } else {
      showToast((r && r.detail) || "保存高亮失败", "bad");
    }
  });
}

function deleteEditingAnnotation() {
  if (!currentBook || !editingAnnId) return;
  const id = editingAnnId;
  apiDelete("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/annotations/" + encodeURIComponent(id))
    .then((r) => {
      if (r && r.ok) {
        currentAnnotations = currentAnnotations.filter((a) => a.id !== id);
        findAnnMarks(id).forEach((m) => {
          const parent = m.parentNode;
          if (!parent) return;
          while (m.firstChild) parent.insertBefore(m.firstChild, m);
          parent.removeChild(m);
          parent.normalize();
        });
        renderAnnotationsList();
        hideSelectionBar();
        showToast("已移除高亮批注", "warn");
      }
    });
}

// ---- Apple Books Rounded TOC / Bookmarks / Annotations Sheet ----

function scrollTocToActive(smooth) {
  const listEl = $("#readerTocList");
  if (!listEl) return;
  const act = listEl.querySelector(".toc-item.active");
  if (!act) return;
  const targetTop = Math.max(0, act.offsetTop - Math.max(0, (listEl.clientHeight - act.offsetHeight) / 2));
  if (typeof listEl.scrollTo === "function") {
    listEl.scrollTo({ top: targetTop, behavior: smooth ? "smooth" : "auto" });
  } else {
    listEl.scrollTop = targetTop;
  }
}

function renderTocList() {
  const listEl = $("#readerTocList");
  if (!listEl) return;
  const q = tocFilterQuery.toLowerCase();
  const items = q
    ? currentToc.filter((c) => {
        const title = String(c.title || "").toLowerCase();
        const chNum = String(Number(c.index) + 1);
        return title.includes(q) || chNum === q;
      })
    : currentToc;
  if (!items.length) {
    listEl.innerHTML = '<div class="reader-loading" style="padding:28px 10px">未找到匹配章节</div>';
    return;
  }
  const totalCh = Math.max(1, currentToc.length);
  listEl.innerHTML = items.map((c) => {
    const isActive = Number(c.index) === currentChapterIdx;
    const chPct = Math.round((Number(c.index) / totalCh) * 100);
    return '<button type="button" class="toc-item' + (isActive ? " active" : "") + '" data-toc-idx="' + c.index + '">' +
      "<span>" + esc(c.title || ("第 " + (c.index + 1) + " 章")) + "</span>" +
      '<span class="toc-item-meta">' +
        (isActive ? '<span class="toc-cur-tag">当前</span>' : "") +
        '<span class="toc-item-num">' + (Number(c.index) + 1) + (totalCh > 4 ? (" · " + chPct + "%") : "") + "</span>" +
      "</span>" +
    "</button>";
  }).join("");

  listEl.querySelectorAll("button[data-toc-idx]").forEach((btn) => {
    btn.onclick = () => {
      const idx = Number(btn.getAttribute("data-toc-idx"));
      recordJumpOrigin(idx);
      closeAllSheets();
      setReaderState("pure");
      loadChapter(idx, 0);
    };
  });
}

function renderBookmarksList() {
  const listEl = $("#readerBmList");
  if (!listEl) return;
  const addBtnHtml = '<div style="padding:2px 2px 10px">' +
    '<button type="button" class="btn-sm" id="btnDrawerAddBm" style="width:100%">+ 添加当前位置书签</button>' +
  "</div>";
  if (!currentBookmarks.length) {
    listEl.innerHTML = addBtnHtml + '<div class="reader-loading" style="padding:24px 10px">还没有保存书签，点右下菜单书签钮或按 B 添加。</div>';
  } else {
    listEl.innerHTML = addBtnHtml + currentBookmarks.map((bm) => {
      return '<div class="bm-card">' +
        '<div class="bm-head">' +
          '<span class="bm-ch" data-bm-jump="' + esc(bm.id) + '">' + esc(bm.chapterTitle || ("第 " + (bm.chapterIdx + 1) + " 章")) + "</span>" +
          '<button type="button" class="ghost btn-sm" data-bm-del="' + esc(bm.id) + '">删除</button>' +
        "</div>" +
        (bm.excerpt ? '<div class="bm-excerpt" data-bm-jump="' + esc(bm.id) + '">' + esc(bm.excerpt) + "</div>" : "") +
        '<div class="hint num">' + esc(fmtTime(bm.createdAt)) + "</div>" +
      "</div>";
    }).join("");
  }

  const addBtn = $("#btnDrawerAddBm");
  if (addBtn) addBtn.onclick = () => addCurrentBookmark();

  listEl.querySelectorAll("[data-bm-jump]").forEach((el) => {
    el.onclick = () => {
      const bm = currentBookmarks.find((x) => x.id === el.getAttribute("data-bm-jump"));
      if (!bm) return;
      recordJumpOrigin(bm.chapterIdx);
      closeAllSheets();
      setReaderState("pure");
      loadChapter(bm.chapterIdx, bm.scrollRatio);
    };
  });

  listEl.querySelectorAll("button[data-bm-del]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const id = btn.getAttribute("data-bm-del");
      confirmInline(btn, "确认?", () => {
        if (!currentBook) return;
        apiDelete("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/bookmarks/" + encodeURIComponent(id))
          .then((r) => {
            if (r && r.ok) {
              currentBookmarks = currentBookmarks.filter((x) => x.id !== id);
              syncBookmarkButtonState();
              renderBookmarksList();
              showToast("书签已删除", "warn");
            }
          });
      });
    };
  });
}

function renderAnnotationsList() {
  const listEl = $("#readerAnnList");
  if (!listEl) return;
  if (!currentAnnotations.length) {
    listEl.innerHTML = '<div class="reader-loading" style="padding:28px 10px">选中正文任意文字即可划词高亮或写下批注。</div>';
    return;
  }
  listEl.innerHTML = currentAnnotations.map((a) => {
    return '<div class="bm-card">' +
      '<div class="bm-head">' +
        '<span class="bm-ch" data-ann-jump="' + esc(a.id) + '">' +
          '<span class="ann-dot hl-' + esc(a.color || "indigo") + '"></span>' +
          esc(a.chapterTitle || ("第 " + (a.chapterIdx + 1) + " 章")) +
        "</span>" +
        '<button type="button" class="ghost btn-sm" data-ann-del="' + esc(a.id) + '">删除</button>' +
      "</div>" +
      '<div class="bm-excerpt" data-ann-jump="' + esc(a.id) + '">“' + esc(a.quote) + "”</div>" +
      (a.note ? '<div class="ann-note-text">' + esc(a.note) + "</div>" : "") +
      '<div class="hint num">' + esc(fmtTime(a.createdAt)) + "</div>" +
    "</div>";
  }).join("");

  listEl.querySelectorAll("[data-ann-jump]").forEach((el) => {
    el.onclick = () => {
      const ann = currentAnnotations.find((x) => x.id === el.getAttribute("data-ann-jump"));
      if (!ann) return;
      recordJumpOrigin(ann.chapterIdx);
      closeAllSheets();
      setReaderState("pure");
      loadChapter(ann.chapterIdx, 0, { annId: ann.id });
    };
  });

  listEl.querySelectorAll("button[data-ann-del]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const id = btn.getAttribute("data-ann-del");
      confirmInline(btn, "确认?", () => {
        if (!currentBook) return;
        apiDelete("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/annotations/" + encodeURIComponent(id))
          .then((r) => {
            if (r && r.ok) {
              currentAnnotations = currentAnnotations.filter((x) => x.id !== id);
              findAnnMarks(id).forEach((m) => {
                const p = m.parentNode;
                if (!p) return;
                while (m.firstChild) p.insertBefore(m.firstChild, m);
                p.removeChild(m);
                p.normalize();
              });
              renderAnnotationsList();
              showToast("已删除高亮批注", "warn");
            }
          });
      });
    };
  });
}

function addCurrentBookmark() {
  if (!currentBook || currentBook.ext === "pdf") return;
  const payload = {
    chapterIdx: currentChapterIdx,
    chapterTitle: currentChapterTitle,
    scrollRatio: Math.round(getCurrentRatio() * 10000) / 10000,
    excerpt: captureVisibleExcerpt(),
    note: "",
  };
  api("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/bookmarks", payload).then((r) => {
    if (r && r.ok && r.bookmark) {
      currentBookmarks.unshift(r.bookmark);
      syncBookmarkButtonState();
      renderBookmarksList();
      showToast("已添加书签", "ok");
    } else {
      showToast((r && r.detail) || "添加书签失败", "bad");
    }
  });
}

function setTocTab(which) {
  activeTocTab = ["toc", "bm", "ann"].includes(which) ? which : "toc";
  const isToc = activeTocTab === "toc";
  const isBm = activeTocTab === "bm";
  const isAnn = activeTocTab === "ann";
  if ($("#tabReaderToc")) {
    $("#tabReaderToc").classList.toggle("active", isToc);
    $("#tabReaderToc").setAttribute("aria-selected", String(isToc));
  }
  if ($("#tabReaderBm")) {
    $("#tabReaderBm").classList.toggle("active", isBm);
    $("#tabReaderBm").setAttribute("aria-selected", String(isBm));
  }
  if ($("#tabReaderAnn")) {
    $("#tabReaderAnn").classList.toggle("active", isAnn);
    $("#tabReaderAnn").setAttribute("aria-selected", String(isAnn));
  }
  if ($("#readerTocSearchRow")) $("#readerTocSearchRow").classList.toggle("hide", !isToc);
  else if ($("#readerTocSearch")) $("#readerTocSearch").classList.toggle("hide", !isToc);
  if ($("#readerTocList")) $("#readerTocList").classList.toggle("hide", !isToc);
  if ($("#readerBmList")) $("#readerBmList").classList.toggle("hide", !isBm);
  if ($("#readerAnnList")) $("#readerAnnList").classList.toggle("hide", !isAnn);

  if (isToc) {
    renderTocList();
    requestAnimationFrame(() => requestAnimationFrame(() => scrollTocToActive(false)));
  } else if (isBm) {
    renderBookmarksList();
  } else {
    renderAnnotationsList();
  }
}

function openTocDrawer(tab) {
  closeAllSheets();
  hideSelectionBar();
  setReaderState("pure");
  const bd = $("#readerTocBackdrop");
  if (!bd) return;
  tocFilterQuery = "";
  if ($("#readerTocSearch")) $("#readerTocSearch").value = "";
  bd.classList.remove("hide");
  updateProgressIndicators();
  setTocTab(tab || "toc");
}

function openThemeSheet() {
  closeAllSheets();
  hideSelectionBar();
  setReaderState("pure");
  syncThemeSheetControls();
  const bd = $("#readerThemeBackdrop");
  if (bd) bd.classList.remove("hide");
}

// ---- Apple Books In-Book Search (Keyword + Direct Page / Chapter Number Jump) ----

function renderSearchQuickJump(rawVal) {
  const box = $("#readerQuickJumpBox");
  const goBtn = $("#btnDoReaderSearch");
  const q = String(rawVal || "").trim();
  if (goBtn) goBtn.classList.toggle("hide", !q);
  if (!box) return;
  const numMatch = q.match(/^第?\s*(\d+)\s*[页章]?$/);
  if (!numMatch || !currentBook || currentBook.ext === "pdf") {
    box.classList.add("hide");
    box.innerHTML = "";
    return;
  }
  const n = Number(numMatch[1]);
  const btns = [];
  if (isPaginatedMode() && n >= 1 && n <= totalPages) {
    btns.push(
      '<button type="button" class="r-quick-jump-btn" data-jump-page="' + n + '">' +
        "<span>前往本章第 " + n + " 页</span><span>共 " + totalPages + " 页 ›</span>" +
      "</button>"
    );
  }
  if (n >= 1 && n <= currentToc.length) {
    const ch = currentToc[n - 1];
    btns.push(
      '<button type="button" class="r-quick-jump-btn" data-jump-ch="' + (n - 1) + '">' +
        "<span>前往第 " + n + " 章 · " + esc((ch && ch.title) || "") + "</span><span>直达 ›</span>" +
      "</button>"
    );
  }
  if (!btns.length) {
    box.classList.add("hide");
    box.innerHTML = "";
    return;
  }
  box.innerHTML = btns.join("");
  box.classList.remove("hide");
  box.querySelectorAll("[data-jump-page]").forEach((b) => {
    b.onclick = () => {
      const p = Number(b.getAttribute("data-jump-page"));
      closeAllSheets();
      setReaderState("pure");
      jumpToPageInChapter(p);
    };
  });
  box.querySelectorAll("[data-jump-ch]").forEach((b) => {
    b.onclick = () => {
      const cIdx = Number(b.getAttribute("data-jump-ch"));
      recordJumpOrigin(cIdx);
      closeAllSheets();
      setReaderState("pure");
      loadChapter(cIdx, 0);
    };
  });
}

function openSearchDrawer(prefill) {
  closeAllSheets();
  hideSelectionBar();
  setReaderState("pure");
  const bd = $("#readerSearchBackdrop");
  if (!bd) return;
  bd.classList.remove("hide");
  const inp = $("#readerSearchInput");
  if (inp) {
    if (typeof prefill === "string" && prefill.trim()) {
      inp.value = prefill.trim();
      renderSearchQuickJump(inp.value);
      runInBookSearch();
    } else {
      renderSearchQuickJump(inp.value);
    }
    requestAnimationFrame(() => { inp.focus(); inp.select(); });
  }
}

function highlightSnippetHtml(snippet, q) {
  const safeSnip = esc(snippet);
  const safeQ = esc(q);
  if (!safeQ) return safeSnip;
  const escapedRe = safeQ.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return safeSnip.replace(new RegExp(escapedRe, "gi"), (m) => "<mark>" + m + "</mark>");
}

function runInBookSearch() {
  if (!currentBook || currentBook.ext === "pdf") return;
  const inp = $("#readerSearchInput");
  const list = $("#readerSearchList");
  const meta = $("#readerSearchMeta");
  const q = inp ? inp.value.trim() : "";
  if (!q) return;
  renderSearchQuickJump(q);
  lastSearchQuery = q;
  if (meta) meta.textContent = "正在检索全书…";
  if (list) list.innerHTML = '<div class="reader-loading" style="padding:28px 10px">逐章检索中…</div>';

  api("/api/reader/books/" + encodeURIComponent(currentBook.id) + "/search?q=" + encodeURIComponent(q))
    .then((res) => {
      if (!res || !res.ok) {
        if (meta) meta.textContent = "检索失败";
        if (list) list.innerHTML = '<div class="reader-loading" style="padding:24px 10px">搜索请求失败，请重试。</div>';
        return;
      }
      const hits = res.results || [];
      if (meta) {
        meta.textContent = hits.length
          ? ("找到 " + hits.length + " 处匹配" + (res.truncated ? "（已截取前 " + hits.length + " 条）" : ""))
          : ("未在全书中找到「" + q + "」");
      }
      if (!hits.length) {
        if (list) list.innerHTML = '<div class="reader-loading" style="padding:24px 10px">没有找到匹配正文，可直接使用上方页码/章节直跳或换个词。</div>';
        return;
      }
      if (list) {
        list.innerHTML = hits.map((h, i) => {
          return '<button type="button" class="search-hit-card" data-hit-idx="' + i + '">' +
            '<span class="search-hit-ch">' + esc(h.chapterTitle || ("第 " + (h.chapterIdx + 1) + " 章")) + "</span>" +
            '<span class="search-hit-snip">' + highlightSnippetHtml(h.snippet, q) + "</span>" +
          "</button>";
        }).join("");
        list.querySelectorAll("button[data-hit-idx]").forEach((btn) => {
          btn.onclick = () => {
            const hit = hits[Number(btn.getAttribute("data-hit-idx"))];
            if (!hit) return;
            recordJumpOrigin(hit.chapterIdx);
            closeAllSheets();
            setReaderState("pure");
            loadChapter(hit.chapterIdx, 0, { searchQuery: lastSearchQuery, matchIndex: hit.matchIndex || 0 });
          };
        });
      }
    });
}

function toggleOrientationLock() {
  const btn = $("#btnMenuOrientLock");
  orientationLocked = !orientationLocked;
  if (btn) {
    btn.classList.toggle("is-active", orientationLocked);
    btn.setAttribute("aria-pressed", String(orientationLocked));
  }
  const so = window.screen && window.screen.orientation;
  if (orientationLocked) {
    if (so && typeof so.lock === "function") {
      so.lock(so.type || "portrait").then(() => {
        showToast("已锁定当前屏幕方向", "ok");
      }).catch(() => {
        showToast("已开启阅读方向锁定", "info");
      });
    } else {
      showToast("已开启阅读方向锁定", "info");
    }
  } else {
    if (so && typeof so.unlock === "function") {
      try { so.unlock(); } catch (_) { }
    }
    showToast("已解除屏幕方向锁定", "info");
  }
}

// ---- Reader Lifecycle ----

export async function openReader(bookId, initialPos) {
  const ov = $("#readerOverlay");
  if (!ov || !bookId) return;
  const myOpenSeq = ++openSeq;

  chapterCache = new Map();
  currentBook = null;
  currentToc = [];
  currentBookmarks = [];
  currentAnnotations = [];
  currentChapterIdx = 0;
  currentChapterTitle = "";
  currentPageIdx = 0;
  totalPages = 1;
  jumpBackTarget = null;
  jumpForwardTarget = null;
  renderJumpBackPill();
  tocFilterQuery = "";
  if ($("#readerTocSearch")) $("#readerTocSearch").value = "";
  if ($("#readerSearchInput")) $("#readerSearchInput").value = "";
  if ($("#readerSearchList")) $("#readerSearchList").innerHTML = "";
  if ($("#readerQuickJumpBox")) {
    $("#readerQuickJumpBox").classList.add("hide");
    $("#readerQuickJumpBox").innerHTML = "";
  }

  closeAllSheets();
  hideSelectionBar();
  ov.classList.remove("hide");
  document.body.style.overflow = "hidden";
  setReaderState("minimal");

  if ($("#readerTopTitle")) $("#readerTopTitle").textContent = "正在载入…";
  if ($("#readerArticle")) $("#readerArticle").innerHTML = '<div class="reader-loading">正在解析图书目录…</div>';

  try {
    history.replaceState(null, "", "#read/" + encodeURIComponent(bookId));
  } catch (_) { }

  const meta = await api("/api/reader/books/" + encodeURIComponent(bookId) + "/meta");
  if (myOpenSeq !== openSeq) return;
  if (!meta || !meta.ok || !meta.book) {
    showToast((meta && meta.detail) || "无法打开该图书", "bad");
    closeReader();
    return;
  }

  currentBook = meta.book;
  currentToc = Array.isArray(meta.toc) ? meta.toc : [];
  currentBookmarks = Array.isArray(meta.bookmarks) ? meta.bookmarks : [];
  currentAnnotations = Array.isArray(meta.annotations) ? meta.annotations : [];
  applyReaderPrefs(mergeServerPrefs(meta.prefs), false);

  if ($("#readerTocBookTitle")) $("#readerTocBookTitle").textContent = currentBook.title;
  const coverSlot = $("#readerTocCoverSlot");
  if (coverSlot) {
    if (currentBook.coverUrl) {
      coverSlot.innerHTML = '<img src="' + esc(currentBook.coverUrl) + '" alt="">';
      const img = coverSlot.querySelector("img");
      if (img) img.onerror = () => { coverSlot.textContent = String(currentBook.ext || "BOOK").toUpperCase(); };
    } else {
      coverSlot.textContent = String(currentBook.ext || "BOOK").toUpperCase();
    }
  }
  const dlName = currentBook.title + "." + currentBook.ext;
  if ($("#btnReaderDownload")) {
    $("#btnReaderDownload").href = currentBook.downloadUrl;
    $("#btnReaderDownload").setAttribute("download", dlName);
  }
  if ($("#btnMenuDownload")) {
    $("#btnMenuDownload").href = currentBook.downloadUrl;
    $("#btnMenuDownload").setAttribute("download", dlName);
  }

  const isPdf = currentBook.ext === "pdf" || meta.renderMode === "pdf";
  const isDownloadOnly = meta.renderMode === "download";
  if ($("#btnReaderMiniMode")) $("#btnReaderMiniMode").classList.toggle("hide", isPdf || isDownloadOnly);
  if ($("#readerScroll")) $("#readerScroll").classList.toggle("hide", isPdf);
  if ($("#readerMinimalBot")) $("#readerMinimalBot").classList.toggle("hide", isPdf || isDownloadOnly);
  if ($("#btnReaderCornerMenu")) $("#btnReaderCornerMenu").classList.toggle("hide", isPdf || isDownloadOnly);
  if ($("#readerPdfWrap")) $("#readerPdfWrap").classList.toggle("hide", !isPdf);
  if ($("#btnReaderOpenPdf")) {
    $("#btnReaderOpenPdf").classList.toggle("hide", !isPdf);
    if (isPdf) $("#btnReaderOpenPdf").href = currentBook.inlineUrl;
  }
  if ($("#btnReaderDownload")) {
    $("#btnReaderDownload").classList.toggle("hide", !(isPdf || isDownloadOnly));
  }
  applyBrightnessVeil(currentPrefs.brightness);

  if (isDownloadOnly) {
    setReaderState("minimal");
    if ($("#readerTopTitle")) $("#readerTopTitle").textContent = currentBook.title;
    if ($("#readerBotCounter")) $("#readerBotCounter").textContent = "";
    const art = $("#readerArticle");
    if (art) {
      const extUpper = String(currentBook.ext || "FILE").toUpperCase();
      const reason = meta.unsupportedReason || "该格式已安全收录至云书房，浏览器暂不支持直接排版，请下载原文件使用本地阅读器打开。";
      const dlHref = currentBook.downloadUrl || "#";
      art.innerHTML =
        '<div class="reader-dl-card">' +
          '<div class="reader-dl-badge">' + esc(extUpper) + "</div>" +
          '<h2 class="reader-dl-title">' + esc(currentBook.title) + "</h2>" +
          (currentBook.author ? '<div class="reader-dl-author">' + esc(currentBook.author) + "</div>" : "") +
          '<p class="reader-dl-desc">' + esc(reason) + "</p>" +
          '<a class="reader-dl-btn" href="' + esc(dlHref) + '" download="' + esc(dlName) + '">下载原文件 (' + esc(extUpper) + ")</a>" +
        "</div>";
    }
    return;
  }

  startReadingStatTicker();

  if (isPdf) {
    setReaderState("minimal");
    if ($("#readerPdfFrame")) $("#readerPdfFrame").src = currentBook.inlineUrl;
    flushProgress(false);
    return;
  }

  setReaderState("pure");
  const saved = currentBook.progress || {};
  const startCh = (initialPos && typeof initialPos.chapterIdx === "number") ? initialPos.chapterIdx : (saved.chapterIdx || 0);
  const startRatio = (initialPos && typeof initialPos.scrollRatio === "number") ? initialPos.scrollRatio : (saved.scrollRatio || 0);
  await loadChapter(startCh, startRatio);
}

export function pulseActiveReading() { recordActiveReadingPulse(); }

export function getActiveReaderSnapshot() {
  if (!isReaderOpen() || !currentBook) return null;
  flushProgress(false);
  return {
    bookId: currentBook.id,
    ext: currentBook.ext,
    title: currentBook.title,
    chapterIdx: currentChapterIdx,
    chapterTitle: currentChapterTitle,
    scrollRatio: getCurrentRatio(),
  };
}

export function closeReader() {
  openSeq += 1;
  const ov = $("#readerOverlay");
  if (!ov || ov.classList.contains("hide")) return;
  stopReadingStatTicker();
  if (progressTimer) {
    clearTimeout(progressTimer);
    progressTimer = null;
  }
  if (currentBook) flushProgress(false);
  closeAllSheets();
  hideSelectionBar();
  if ($("#readerPdfFrame")) $("#readerPdfFrame").src = "about:blank";
  ov.classList.add("hide");
  document.body.style.overflow = "";
  currentBook = null;
  syncBrowserThemeColor(true);
  try {
    if (location.hash.startsWith("#read/")) {
      history.replaceState(null, "", location.pathname + location.search);
    }
  } catch (_) { }
  if (typeof readerCallbacks.onClose === "function") {
    readerCallbacks.onClose();
  }
}

// ---- Initialization & Event Wiring ----

export function initReader(callbacks) {
  readerCallbacks = callbacks || {};
  if (readerInitialized) return;
  readerInitialized = true;

  if ($("#btnReaderClose")) $("#btnReaderClose").onclick = (e) => { e.stopPropagation(); closeReader(); };
  if ($("#btnReaderJumpBack")) $("#btnReaderJumpBack").onclick = (e) => { e.stopPropagation(); triggerJumpBack(); };
  if ($("#btnReaderMiniMode")) {
    $("#btnReaderMiniMode").onclick = (e) => {
      e.stopPropagation();
      const snap = getActiveReaderSnapshot();
      closeReader();
      if (snap && typeof readerCallbacks.onEnterMiniReader === "function") {
        readerCallbacks.onEnterMiniReader(snap);
      }
    };
  }

  // Bottom-right ≡ corner button opens the 4-row stacked pill menu
  if ($("#btnReaderCornerMenu")) {
    $("#btnReaderCornerMenu").onclick = (e) => {
      e.stopPropagation();
      closeAllSheets();
      setReaderState(readerState === "menu" ? "pure" : "menu");
    };
  }

  // 4-Row Stacked Menu Actions
  if ($("#btnMenuToc")) {
    $("#btnMenuToc").onclick = (e) => { e.stopPropagation(); openTocDrawer("toc"); };
  }
  if ($("#btnMenuSearch")) {
    $("#btnMenuSearch").onclick = (e) => { e.stopPropagation(); openSearchDrawer(""); };
  }
  if ($("#btnMenuThemes")) {
    $("#btnMenuThemes").onclick = (e) => { e.stopPropagation(); openThemeSheet(); };
  }
  if ($("#btnMenuOrientLock")) {
    $("#btnMenuOrientLock").onclick = (e) => { e.stopPropagation(); toggleOrientationLock(); };
  }
  if ($("#btnReaderBookmark")) {
    $("#btnReaderBookmark").onclick = (e) => { e.stopPropagation(); addCurrentBookmark(); };
  }

  // Level-1 Theme Sheet & Inline Popovers
  if ($("#btnCloseThemeSheet")) {
    $("#btnCloseThemeSheet").onclick = () => { closeAllSheets(); setReaderState("pure"); };
  }
  if ($("#readerThemeBackdrop")) {
    $("#readerThemeBackdrop").onclick = (e) => {
      if (e.target === $("#readerThemeBackdrop")) {
        closeAllSheets();
        setReaderState("pure");
      } else if (!e.target.closest(".r-pop-anchor")) {
        closeInlinePopovers();
      }
    };
  }
  if ($("#btnAaSmaller")) {
    $("#btnAaSmaller").onclick = () => applyReaderPrefs({ fontSize: currentPrefs.fontSize - 1 }, true);
  }
  if ($("#btnAaLarger")) {
    $("#btnAaLarger").onclick = () => applyReaderPrefs({ fontSize: currentPrefs.fontSize + 1 }, true);
  }
  if ($("#btnPageTurnPop")) {
    $("#btnPageTurnPop").onclick = (e) => {
      e.stopPropagation();
      const pop = $("#readerPageTurnPop");
      const willOpen = pop && pop.classList.contains("hide");
      closeInlinePopovers();
      if (pop && willOpen) {
        pop.classList.remove("hide");
        $("#btnPageTurnPop").setAttribute("aria-expanded", "true");
      }
    };
  }
  if ($("#btnAppearancePop")) {
    $("#btnAppearancePop").onclick = (e) => {
      e.stopPropagation();
      const pop = $("#readerAppearancePop");
      const willOpen = pop && pop.classList.contains("hide");
      closeInlinePopovers();
      if (pop && willOpen) {
        pop.classList.remove("hide");
        $("#btnAppearancePop").setAttribute("aria-expanded", "true");
      }
    };
  }
  document.querySelectorAll("#readerPageTurnPop [data-set-pturn]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      applyReaderPrefs({ pageTurn: btn.getAttribute("data-set-pturn") }, true);
      closeInlinePopovers();
    };
  });
  document.querySelectorAll("#readerAppearancePop [data-set-rmode]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      applyReaderPrefs({ appearance: btn.getAttribute("data-set-rmode") }, true);
      closeInlinePopovers();
    };
  });
  if ($("#readerBrightRange")) {
    $("#readerBrightRange").addEventListener("input", () => {
      const val = Number($("#readerBrightRange").value) || 100;
      currentPrefs.brightness = val;
      applyBrightnessVeil(val);
      saveLocalPrefs(currentPrefs);
    });
  }
  document.querySelectorAll("#aaThemes [data-set-preset]").forEach((btn) => {
    btn.onclick = () => {
      const preset = btn.getAttribute("data-set-preset") || "quiet";
      applyReaderPrefs({ preset, boldText: preset === "bold" }, true);
    };
  });
  if ($("#btnOpenCustomTheme")) {
    $("#btnOpenCustomTheme").onclick = () => openCustomThemeSheet();
  }

  // Level-2 Custom Theme Full Sheet
  if ($("#btnCustomCancel")) $("#btnCustomCancel").onclick = () => closeCustomThemeSheet(false);
  if ($("#btnCustomDone")) $("#btnCustomDone").onclick = () => closeCustomThemeSheet(true);
  if ($("#readerCustomBackdrop")) {
    $("#readerCustomBackdrop").onclick = (e) => {
      if (e.target === $("#readerCustomBackdrop")) closeCustomThemeSheet(false);
    };
  }
  if ($("#btnToggleFontList")) {
    $("#btnToggleFontList").onclick = () => {
      const list = $("#customFontList");
      if (!list) return;
      const open = list.classList.toggle("hide") === false;
      $("#btnToggleFontList").setAttribute("aria-expanded", String(open));
    };
  }
  document.querySelectorAll("#customFontList [data-custom-font]").forEach((btn) => {
    btn.onclick = () => {
      if (!customDraft) return;
      customDraft.font = btn.getAttribute("data-custom-font") || "serif";
      renderCustomDraftPreview();
    };
  });
  if ($("#chkCustomBold")) {
    $("#chkCustomBold").onchange = () => {
      if (!customDraft) return;
      customDraft.boldText = $("#chkCustomBold").checked;
      renderCustomDraftPreview();
    };
  }
  if ($("#chkCustomLayout")) {
    $("#chkCustomLayout").onchange = () => {
      if (!customDraft) return;
      customDraft.customLayout = $("#chkCustomLayout").checked;
      renderCustomDraftPreview();
    };
  }
  if ($("#rngCustomLh")) {
    $("#rngCustomLh").addEventListener("input", () => {
      if (!customDraft) return;
      customDraft.lineHeight = Number($("#rngCustomLh").value) || 1.75;
      renderCustomDraftPreview();
    });
  }
  if ($("#rngCustomLs")) {
    $("#rngCustomLs").addEventListener("input", () => {
      if (!customDraft) return;
      customDraft.charSpacing = Number($("#rngCustomLs").value) || 0;
      renderCustomDraftPreview();
    });
  }
  if ($("#rngCustomWs")) {
    $("#rngCustomWs").addEventListener("input", () => {
      if (!customDraft) return;
      customDraft.wordSpacing = Number($("#rngCustomWs").value) || 0;
      renderCustomDraftPreview();
    });
  }
  document.querySelectorAll("#aaWidthSeg [data-set-rwidth]").forEach((btn) => {
    btn.onclick = () => {
      if (!customDraft) return;
      customDraft.width = btn.getAttribute("data-set-rwidth") || "medium";
      renderCustomDraftPreview();
    };
  });
  if ($("#chkCustomJustify")) {
    $("#chkCustomJustify").onchange = () => {
      if (!customDraft) return;
      customDraft.justify = $("#chkCustomJustify").checked;
      renderCustomDraftPreview();
    };
  }
  if ($("#btnCustomReset")) {
    $("#btnCustomReset").onclick = () => {
      if (!customDraft) return;
      Object.assign(customDraft, {
        font: "serif",
        boldText: customDraft.preset === "bold",
        customLayout: true,
        lineHeight: 1.75,
        charSpacing: 0,
        wordSpacing: 0,
        width: "medium",
        justify: true,
      });
      renderCustomDraftPreview();
      showToast("已还原当前主题默认排版", "info");
    };
  }

  // System dark/light listener
  if (darkMql && typeof darkMql.addEventListener === "function") {
    darkMql.addEventListener("change", () => {
      if (isReaderOpen() && (currentPrefs.appearance === "system" || currentPrefs.appearance === "ambient")) {
        const ov = $("#readerOverlay");
        if (ov) ov.setAttribute("data-rmode", getEffectiveAppearance());
        syncBrowserThemeColor(false);
      }
    });
  }

  // TOC Sheet Events
  if ($("#btnCloseReaderToc")) $("#btnCloseReaderToc").onclick = () => { closeAllSheets(); setReaderState("pure"); };
  if ($("#readerTocBackdrop")) {
    $("#readerTocBackdrop").onclick = (e) => {
      if (e.target === $("#readerTocBackdrop")) { closeAllSheets(); setReaderState("pure"); }
    };
  }
  if ($("#tabReaderToc")) $("#tabReaderToc").onclick = () => setTocTab("toc");
  if ($("#tabReaderBm")) $("#tabReaderBm").onclick = () => setTocTab("bm");
  if ($("#tabReaderAnn")) $("#tabReaderAnn").onclick = () => setTocTab("ann");
  if ($("#readerTocSearch")) {
    $("#readerTocSearch").addEventListener("input", () => {
      tocFilterQuery = $("#readerTocSearch").value.trim();
      renderTocList();
    });
  }
  if ($("#btnTocLocateCurrent")) {
    $("#btnTocLocateCurrent").onclick = () => {
      tocFilterQuery = "";
      if ($("#readerTocSearch")) $("#readerTocSearch").value = "";
      renderTocList();
      requestAnimationFrame(() => scrollTocToActive(true));
    };
  }

  // Search Sheet Events
  if ($("#btnCloseReaderSearch")) $("#btnCloseReaderSearch").onclick = () => { closeAllSheets(); setReaderState("pure"); };
  if ($("#readerSearchBackdrop")) {
    $("#readerSearchBackdrop").onclick = (e) => {
      if (e.target === $("#readerSearchBackdrop")) { closeAllSheets(); setReaderState("pure"); }
    };
  }
  if ($("#btnDoReaderSearch")) $("#btnDoReaderSearch").onclick = runInBookSearch;
  if ($("#readerSearchInput")) {
    $("#readerSearchInput").addEventListener("input", () => {
      renderSearchQuickJump($("#readerSearchInput").value);
    });
    $("#readerSearchInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        const q = $("#readerSearchInput").value.trim();
        const pureNum = q.match(/^(\d+)$/);
        if (pureNum && isPaginatedMode()) {
          const n = Number(pureNum[1]);
          if (n >= 1 && n <= totalPages) {
            closeAllSheets();
            setReaderState("pure");
            jumpToPageInChapter(n);
            return;
          }
        }
        runInBookSearch();
      }
    });
  }

  // Floating Text Selection Toolbar Events
  document.querySelectorAll("#readerSelBar [data-hl-color]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const color = btn.getAttribute("data-hl-color") || "indigo";
      const note = $("#selNoteBox") && !$("#selNoteBox").classList.contains("hide")
        ? ($("#selNoteInput") ? $("#selNoteInput").value : "")
        : (editingAnnId ? ($("#selNoteInput") ? $("#selNoteInput").value : "") : "");
      saveAnnotation(color, note);
    };
  });
  if ($("#btnSelNote")) {
    $("#btnSelNote").onclick = (e) => {
      e.stopPropagation();
      const box = $("#selNoteBox");
      if (box) {
        box.classList.toggle("hide");
        if (!box.classList.contains("hide") && $("#selNoteInput")) $("#selNoteInput").focus();
      }
    };
  }
  if ($("#btnSelNoteCancel")) $("#btnSelNoteCancel").onclick = () => hideSelectionBar();
  if ($("#btnSelNoteSave")) {
    $("#btnSelNoteSave").onclick = (e) => {
      e.stopPropagation();
      const note = $("#selNoteInput") ? $("#selNoteInput").value : "";
      saveAnnotation((pendingSelection && pendingSelection.color) || "indigo", note);
    };
  }
  if ($("#btnSelCopy")) {
    $("#btnSelCopy").onclick = (e) => {
      e.stopPropagation();
      const q = pendingSelection ? pendingSelection.quote : "";
      if (q && navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(q).then(() => showToast("已复制到剪贴板", "ok")).catch(() => {});
      }
      hideSelectionBar();
    };
  }
  if ($("#btnSelSearch")) {
    $("#btnSelSearch").onclick = (e) => {
      e.stopPropagation();
      const q = pendingSelection ? pendingSelection.quote.slice(0, 40) : "";
      hideSelectionBar();
      if (q) openSearchDrawer(q);
    };
  }
  if ($("#btnSelDelete")) {
    $("#btnSelDelete").onclick = (e) => {
      e.stopPropagation();
      deleteEditingAnnotation();
    };
  }

  // Reading Canvas Interaction (Gesture Arbitration + Tap Zones + Swipe Suppression)
  const sc = $("#readerScroll");
  if (sc) {
    sc.addEventListener("scroll", () => {
      if (currentBook && currentBook.ext !== "pdf" && !isPaginatedMode()) {
        recordActiveReadingPulse();
        scheduleProgressSave();
      }
    }, { passive: true });

    sc.addEventListener("mouseup", () => setTimeout(checkTextSelection, 20));

    let touchStartX = 0;
    let touchStartY = 0;
    sc.addEventListener("touchstart", (e) => {
      if (!e.touches || !e.touches.length) return;
      touchStartX = e.touches[0].clientX;
      touchStartY = e.touches[0].clientY;
    }, { passive: true });
    sc.addEventListener("touchend", (e) => {
      setTimeout(checkTextSelection, 60);
      if (!isPaginatedMode() || !e.changedTouches || !e.changedTouches.length) return;
      if (isAnySheetOpen() || readerState === "menu") return;
      const dx = e.changedTouches[0].clientX - touchStartX;
      const dy = e.changedTouches[0].clientY - touchStartY;
      if (Math.abs(dx) > 36 && Math.abs(dx) > Math.abs(dy) * 1.35) {
        suppressClickUntil = Date.now() + 320;
        goPageDelta(dx < 0 ? 1 : -1, true);
      }
    }, { passive: true });

    sc.addEventListener("wheel", (e) => {
      if (!isReaderOpen() || !currentBook || currentBook.ext === "pdf" || !isPaginatedMode()) return;
      if (isAnySheetOpen() || readerState === "menu") return;
      if (Math.abs(e.deltaY) < 12 && Math.abs(e.deltaX) < 12) return;
      e.preventDefault();
      const now = Date.now();
      if (now - lastWheelTurnAt < 260) return;
      lastWheelTurnAt = now;
      const dir = (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY) > 0 ? 1 : -1;
      goPageDelta(dir);
    }, { passive: false });

    sc.addEventListener("click", (e) => {
      if (!isReaderOpen()) return;
      if (Date.now() < suppressClickUntil) return;
      const sel = window.getSelection ? String(window.getSelection()) : "";
      if (sel.trim()) return;

      // Gesture arbitration: dismiss open stacked menu / selection bar / highlight first
      if (readerState === "menu") {
        setReaderState("pure");
        return;
      }
      const target = e.target;
      const hlMark = target && target.closest ? target.closest("mark.r-hl[data-ann-id]") : null;
      if (hlMark) {
        e.stopPropagation();
        openExistingAnnotationBar(hlMark.getAttribute("data-ann-id"), hlMark);
        return;
      }
      const selBar = $("#readerSelBar");
      if (selBar && !selBar.classList.contains("hide")) {
        hideSelectionBar();
        return;
      }
      if (target && target.closest && target.closest("a, button, input, .reader-ch-nav-end")) return;

      // Tap zones in paginated mode: Mobile 28/44/28, Desktop 25/50/25
      if (isPaginatedMode()) {
        const vw = window.innerWidth || 1000;
        const edge = vw <= 780 ? 0.28 : 0.25;
        const rx = e.clientX / vw;
        if (rx < edge) {
          goPageDelta(-1, true);
          return;
        }
        if (rx > 1 - edge) {
          goPageDelta(1, true);
          return;
        }
      }

      setReaderState(readerState === "pure" ? "minimal" : "pure");
    });
  }

  // Preserve reading anchor on window resize / screen rotation / fullscreen toggle
  const scheduleRelayout = (delayMs) => {
    if (!isReaderOpen() || !currentBook || currentBook.ext === "pdf") return;
    if (resizeTimer) clearTimeout(resizeTimer);
    const anchorPidx = captureAnchorPidx();
    resizeTimer = setTimeout(() => {
      resizeTimer = null;
      layoutPaginated({ anchorPidx });
    }, delayMs);
  };
  window.addEventListener("resize", () => scheduleRelayout(120));
  const onFullscreenChange = () => {
    if (!isReaderOpen() || !currentBook || currentBook.ext === "pdf") return;
    const anchorPidx = captureAnchorPidx();
    requestAnimationFrame(() => layoutPaginated({ anchorPidx }));
    scheduleRelayout(180);
  };
  document.addEventListener("fullscreenchange", onFullscreenChange);
  document.addEventListener("webkitfullscreenchange", onFullscreenChange);

  // Flush progress & stats when tab hides or closes
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && isReaderOpen() && currentBook) {
      recordActiveReadingPulse();
      flushProgress(true);
    } else if (!document.hidden && isReaderOpen()) {
      lastReadingPulseAt = Date.now();
    }
  });
  window.addEventListener("pagehide", () => {
    if (isReaderOpen() && currentBook) {
      recordActiveReadingPulse();
      flushProgress(true);
    }
  });

  // Layered Escape & Desktop Keyboard Shortcuts
  document.addEventListener("keydown", (e) => {
    if (!isReaderOpen()) return;
    const tag = (document.activeElement && document.activeElement.tagName || "").toLowerCase();
    if (e.key === "Escape") {
      e.preventDefault();
      if ($("#readerSelBar") && !$("#readerSelBar").classList.contains("hide")) {
        hideSelectionBar();
        return;
      }
      if (
        ($("#readerPageTurnPop") && !$("#readerPageTurnPop").classList.contains("hide")) ||
        ($("#readerAppearancePop") && !$("#readerAppearancePop").classList.contains("hide"))
      ) {
        closeInlinePopovers();
        return;
      }
      if ($("#readerCustomBackdrop") && !$("#readerCustomBackdrop").classList.contains("hide")) {
        closeCustomThemeSheet(false);
        return;
      }
      if (isAnySheetOpen()) {
        closeAllSheets();
        setReaderState("pure");
        return;
      }
      if (readerState === "menu") {
        setReaderState("pure");
        return;
      }
      closeReader();
      return;
    }
    if (tag === "input" || tag === "textarea") return;
    if (e.key === "ArrowLeft" || e.key === "PageUp") {
      e.preventDefault();
      goPageDelta(-1);
    } else if (e.key === "ArrowRight" || e.key === "PageDown" || (e.key === " " && isPaginatedMode())) {
      e.preventDefault();
      goPageDelta(1);
    } else if (e.key === "t" || e.key === "T") {
      e.preventDefault();
      if ($("#readerTocBackdrop") && !$("#readerTocBackdrop").classList.contains("hide")) {
        closeAllSheets();
      } else {
        openTocDrawer("toc");
      }
    } else if (e.key === "f" || e.key === "F") {
      e.preventDefault();
      openSearchDrawer("");
    } else if (e.key === "b" || e.key === "B") {
      e.preventDefault();
      addCurrentBookmark();
    } else if (e.key === "m" || e.key === "M") {
      e.preventDefault();
      setReaderState(readerState === "menu" ? "pure" : "menu");
    }
  });
}
