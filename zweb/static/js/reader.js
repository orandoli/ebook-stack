import {
  $,
  api,
  apiDelete,
  esc,
  fmtTime,
  showToast,
  confirmInline,
} from "./api.js";

let currentBook = null;
let currentToc = [];
let currentBookmarks = [];
let currentAnnotations = [];
let currentChapterIdx = 0;
let currentChapterTitle = "";
let currentPrefs = {
  theme: "obsidian",
  font: "serif",
  fontSize: 18,
  lineHeight: 1.8,
  width: "medium",
  layout: "paginated",
  pageAnim: "slide",
  letterSpacing: 0.0,
  justify: true,
  autoNight: false,
};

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
let pendingSelection = null; // { quote, prefix, suffix, color, rect }
let editingAnnId = "";

// Timers & Caches
let prefsTimer = null;
let progressTimer = null;
let chapterCache = new Map();
let readerCallbacks = { onClose: null };
let activeTocTab = "toc";
let tocFilterQuery = "";
let lastSearchQuery = "";
let readerInitialized = false;

function findAnnMarks(id) {
  return Array.from(document.querySelectorAll("mark.r-hl[data-ann-id]")).filter(
    (m) => m.getAttribute("data-ann-id") === String(id)
  );
}

const darkMql = typeof window !== "undefined" && window.matchMedia
  ? window.matchMedia("(prefers-color-scheme: dark)")
  : null;

function isReaderOpen() {
  const ov = $("#readerOverlay");
  return !!(ov && !ov.classList.contains("hide"));
}

const READER_THEME_COLORS = {
  paper: "#ffffff",
  mist: "#edf0f5",
  pine: "#111c19",
  obsidian: "#0b0d12",
};

function syncBrowserThemeColor(isClosing) {
  const meta = $("#metaThemeColor");
  if (!meta) return;
  if (isClosing || !isReaderOpen()) {
    const appTheme = document.documentElement.getAttribute("data-theme") || "dark";
    meta.setAttribute("content", appTheme === "light" ? "#f5f7fb" : "#0b0d12");
    return;
  }
  meta.setAttribute("content", READER_THEME_COLORS[getEffectiveTheme()] || "#0b0d12");
}

function getEffectiveTheme() {
  if (currentPrefs.autoNight && darkMql) {
    return darkMql.matches ? "obsidian" : "paper";
  }
  return currentPrefs.theme;
}

function getCurrentRatio() {
  if (currentPrefs.layout === "paginated") {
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
  if (currentPrefs.layout === "paginated") {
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
    sc.scrollTop = Math.max(0, sc.scrollTop + (elRect.top - scRect.top) - 68);
  }
}

function layoutPaginated(opts) {
  const ov = $("#readerOverlay");
  const sc = $("#readerScroll");
  const stage = $("#readerPageStage");
  const art = $("#readerArticle");
  const fold = $("#readerSpreadFold");
  if (!ov || !sc || !stage || !art) return;

  if (currentPrefs.layout !== "paginated" || (currentBook && currentBook.ext === "pdf")) {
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

  // Clear transform temporarily to measure exact multi-column layout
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

  // Snap stage height cleanly to whole line-height rows so bottom lines never slice in half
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

  // Force reflow so scrollWidth reflects the exact CSS multi-column geometry
  void art.offsetWidth;

  const colStep = colW + colGap;
  pageStride = exactStageW + colGap;
  const totalCols = Math.max(1, Math.round((art.scrollWidth + colGap) / colStep));
  totalPages = isSpreadActive ? Math.max(1, Math.ceil(totalCols / 2)) : totalCols;

  let nextPage = currentPageIdx;
  if (opts && opts.targetEl && opts.targetEl.isConnected) {
    const relX = opts.targetEl.getBoundingClientRect().left - stage.getBoundingClientRect().left;
    nextPage = Math.floor((relX + 8) / pageStride);
  } else if (opts && typeof opts.anchorPidx === "number" && opts.anchorPidx >= 0) {
    const anchorEl = art.querySelector('[data-pidx="' + opts.anchorPidx + '"]');
    if (anchorEl) {
      const relX = anchorEl.getBoundingClientRect().left - stage.getBoundingClientRect().left;
      nextPage = Math.floor((relX + 8) / pageStride);
    }
  } else if (opts && typeof opts.ratio === "number") {
    if (opts.ratio < 0) {
      nextPage = totalPages - 1;
    } else {
      nextPage = Math.round(Math.max(0, Math.min(1, opts.ratio)) * Math.max(0, totalPages - 1));
    }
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
  if (fromTapOrSwipe) {
    closeAaPopover();
    const ov = $("#readerOverlay");
    if (ov) ov.classList.add("chrome-hidden");
  }
  if (currentPrefs.layout !== "paginated") {
    goChapter(currentChapterIdx + (delta > 0 ? 1 : -1), 0);
    return;
  }
  const target = currentPageIdx + delta;
  if (target < 0) {
    if (currentChapterIdx > 0) {
      loadChapter(currentChapterIdx - 1, -1);
    } else {
      showToast("已经是本书第一页", "ok");
    }
    return;
  }
  if (target >= totalPages) {
    if (currentChapterIdx + 1 < currentToc.length) {
      loadChapter(currentChapterIdx + 1, 0);
    } else {
      flushProgress(false);
      showToast("已读完本书最后一页", "ok");
    }
    return;
  }
  currentPageIdx = target;
  const art = $("#readerArticle");
  if (art) {
    art.style.transform = "translate3d(" + (-currentPageIdx * pageStride) + "px, 0, 0)";
    if (currentPrefs.pageAnim === "curl") {
      art.classList.remove("curl-next", "curl-prev");
      void art.offsetWidth;
      art.classList.add(delta > 0 ? "curl-next" : "curl-prev");
    }
  }
  scheduleProgressSave();
}

function applyReaderPrefs(prefs, saveRemote) {
  const anchorPidx = isReaderOpen() && currentBook && currentBook.ext !== "pdf" ? captureAnchorPidx() : -1;
  currentPrefs = {
    theme: ["paper", "mist", "pine", "obsidian"].includes(prefs.theme) ? prefs.theme : currentPrefs.theme,
    font: ["serif", "sans"].includes(prefs.font) ? prefs.font : currentPrefs.font,
    fontSize: Math.max(14, Math.min(26, Number(prefs.fontSize ?? currentPrefs.fontSize))),
    lineHeight: Math.max(1.4, Math.min(2.3, Number(prefs.lineHeight ?? currentPrefs.lineHeight))),
    width: ["narrow", "medium", "wide"].includes(prefs.width) ? prefs.width : currentPrefs.width,
    layout: ["paginated", "scroll"].includes(prefs.layout) ? prefs.layout : currentPrefs.layout,
    pageAnim: ["slide", "curl", "none"].includes(prefs.pageAnim) ? prefs.pageAnim : currentPrefs.pageAnim,
    letterSpacing: Math.max(0, Math.min(2, Number(prefs.letterSpacing ?? currentPrefs.letterSpacing))),
    justify: prefs.justify !== undefined ? !!prefs.justify : currentPrefs.justify,
    autoNight: prefs.autoNight !== undefined ? !!prefs.autoNight : currentPrefs.autoNight,
  };

  const ov = $("#readerOverlay");
  if (ov) {
    ov.setAttribute("data-rtheme", getEffectiveTheme());
    ov.setAttribute("data-rfont", currentPrefs.font);
    ov.setAttribute("data-rwidth", currentPrefs.width);
    ov.setAttribute("data-rlayout", currentPrefs.layout);
    ov.setAttribute("data-ranim", currentPrefs.pageAnim);
    ov.setAttribute("data-rjustify", currentPrefs.justify ? "1" : "0");
    ov.style.setProperty("--r-fs", currentPrefs.fontSize + "px");
    ov.style.setProperty("--r-lh", String(currentPrefs.lineHeight));
    ov.style.setProperty("--r-ls", currentPrefs.letterSpacing + "px");
  }
  syncBrowserThemeColor(false);

  if ($("#aaFontSizeVal")) $("#aaFontSizeVal").textContent = currentPrefs.fontSize + " px";
  if ($("#aaAnimRow")) $("#aaAnimRow").classList.toggle("hide", currentPrefs.layout !== "paginated");
  if ($("#chkAaAutoNight")) $("#chkAaAutoNight").checked = currentPrefs.autoNight;
  if ($("#chkAaJustify")) $("#chkAaJustify").checked = currentPrefs.justify;

  document.querySelectorAll("#aaLayoutSeg [data-set-rlayout]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-rlayout") === currentPrefs.layout);
  });
  document.querySelectorAll("#aaAnimSeg [data-set-ranim]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-ranim") === currentPrefs.pageAnim);
  });
  document.querySelectorAll("#aaThemes [data-set-rtheme]").forEach((btn) => {
    btn.classList.toggle("active", !currentPrefs.autoNight && btn.getAttribute("data-set-rtheme") === currentPrefs.theme);
  });
  document.querySelectorAll("#aaFontSeg [data-set-rfont]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-rfont") === currentPrefs.font);
  });
  document.querySelectorAll("#aaLhSeg [data-set-rlh]").forEach((btn) => {
    const val = Number(btn.getAttribute("data-set-rlh"));
    btn.classList.toggle("active", Math.abs(val - currentPrefs.lineHeight) < 0.08);
  });
  document.querySelectorAll("#aaLsSeg [data-set-rls]").forEach((btn) => {
    const val = Number(btn.getAttribute("data-set-rls"));
    btn.classList.toggle("active", Math.abs(val - currentPrefs.letterSpacing) < 0.12);
  });
  document.querySelectorAll("#aaWidthSeg [data-set-rwidth]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-set-rwidth") === currentPrefs.width);
  });

  if (isReaderOpen() && currentBook && currentBook.ext !== "pdf") {
    requestAnimationFrame(() => layoutPaginated({ anchorPidx }));
  }

  if (saveRemote) {
    if (prefsTimer) clearTimeout(prefsTimer);
    prefsTimer = setTimeout(() => {
      api("/api/auth/prefs", currentPrefs).catch(() => {});
    }, 420);
  }
}

function updateProgressIndicators() {
  if (!currentBook) return;
  const totalCh = Math.max(1, currentToc.length);
  const ratio = currentBook.ext === "pdf" ? 0 : getCurrentRatio();
  const pct = currentBook.ext === "pdf"
    ? Math.max(5, Number((currentBook.progress && currentBook.progress.percent) || 5))
    : computePercent(currentChapterIdx, ratio);
  const pctInt = Math.round(pct);

  if ($("#readerAmbChapter")) $("#readerAmbChapter").textContent = currentChapterTitle || currentBook.title;
  if ($("#readerAmbBook")) $("#readerAmbBook").textContent = currentBook.title;

  if ($("#readerAmbIndex")) {
    if (currentPrefs.layout === "paginated") {
      const rem = Math.max(0, totalPages - 1 - currentPageIdx);
      $("#readerAmbIndex").textContent = "本章第 " + (currentPageIdx + 1) + " / " + totalPages + " 页" +
        (rem > 0 ? (" · 剩余 " + rem + " 页") : " · 本章末页");
    } else {
      $("#readerAmbIndex").textContent = "第 " + (currentChapterIdx + 1) + " / " + totalCh + " 章";
    }
  }
  if ($("#readerAmbPercent")) $("#readerAmbPercent").textContent = pctInt + "%";
  if ($("#btnReaderProgLabel")) {
    $("#btnReaderProgLabel").textContent = (currentChapterIdx + 1) + " / " + totalCh + " · " + pctInt + "%";
  }

  const scrub = $("#readerScrubRange");
  if (scrub) {
    scrub.max = String(Math.max(0, totalCh - 1));
    scrub.value = String(currentChapterIdx);
  }
  if ($("#readerScrubRow")) {
    $("#readerScrubRow").classList.toggle("hide", totalCh <= 1);
  }

  const atFirst = currentChapterIdx <= 0 && (currentPrefs.layout !== "paginated" || currentPageIdx <= 0);
  const atLast = currentChapterIdx >= totalCh - 1 && (currentPrefs.layout !== "paginated" || currentPageIdx >= totalPages - 1);
  if ($("#btnReaderPrev")) $("#btnReaderPrev").disabled = atFirst;
  if ($("#btnReaderNext")) $("#btnReaderNext").disabled = atLast;
}

function renderJumpBackPill() {
  const pill = $("#btnReaderJumpBack");
  const txt = $("#readerJumpBackText");
  if (!pill || !txt) return;
  if (jumpBackTarget) {
    pill.classList.remove("hide");
    txt.textContent = "← 返回第 " + (jumpBackTarget.chapterIdx + 1) + " 章";
  } else if (jumpForwardTarget) {
    pill.classList.remove("hide");
    txt.textContent = "前进第 " + (jumpForwardTarget.chapterIdx + 1) + " 章 →";
  } else {
    pill.classList.add("hide");
  }
}

function recordJumpOrigin(targetChapterIdx) {
  if (!currentBook || targetChapterIdx === currentChapterIdx) return;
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
}

function flushProgress(useBeacon) {
  if (!currentBook) return;
  const ratio = currentBook.ext === "pdf" ? 0 : getCurrentRatio();
  const pct = currentBook.ext === "pdf"
    ? Math.max(5, Number((currentBook.progress && currentBook.progress.percent) || 5))
    : computePercent(currentChapterIdx, ratio);
  const payload = {
    chapterIdx: currentChapterIdx,
    chapterTitle: currentChapterTitle || (currentBook.ext === "pdf" ? "PDF 文档" : ""),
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

  // Wrap intersecting unwrapped text nodes in reverse so offsets stay valid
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

    // Stamp deterministic paragraph anchor indices for saveLocationForStyleChange
    art.querySelectorAll(".reader-prose p, .reader-prose h1, .reader-prose h2, .reader-prose h3, .reader-prose blockquote, .reader-prose li").forEach((el, i) => {
      el.setAttribute("data-pidx", String(i));
    });

    const endPrev = $("#btnEndPrev");
    const endNext = $("#btnEndNext");
    if (endPrev) endPrev.onclick = (e) => { e.stopPropagation(); goChapter(currentChapterIdx - 1, 0); };
    if (endNext) endNext.onclick = (e) => { e.stopPropagation(); goChapter(currentChapterIdx + 1, 0); };

    // Apply persistent annotations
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
  if (top < 62) top = Math.min(window.innerHeight - bh - 14, rect.bottom + 12);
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

// ---- Left 3-Tab Drawer: TOC / Bookmarks / Annotations ----

function renderTocList() {
  const listEl = $("#readerTocList");
  if (!listEl) return;
  const q = tocFilterQuery.toLowerCase();
  const items = q
    ? currentToc.filter((c) => String(c.title || "").toLowerCase().includes(q))
    : currentToc;
  if (!items.length) {
    listEl.innerHTML = '<div class="reader-loading" style="padding:28px 10px">未找到匹配章节</div>';
    return;
  }
  listEl.innerHTML = items.map((c) => {
    const isActive = Number(c.index) === currentChapterIdx;
    return '<button type="button" class="toc-item' + (isActive ? " active" : "") + '" data-toc-idx="' + c.index + '">' +
      esc(c.title || ("第 " + (c.index + 1) + " 章")) +
    "</button>";
  }).join("");

  listEl.querySelectorAll("button[data-toc-idx]").forEach((btn) => {
    btn.onclick = () => {
      const idx = Number(btn.getAttribute("data-toc-idx"));
      recordJumpOrigin(idx);
      closeTocDrawer();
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
    listEl.innerHTML = addBtnHtml + '<div class="reader-loading" style="padding:24px 10px">还没有保存书签，点右上角书签或按 B 添加。</div>';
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
      closeTocDrawer();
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
      closeTocDrawer();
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
  if ($("#readerTocSearch")) $("#readerTocSearch").classList.toggle("hide", !isToc);
  if ($("#readerTocList")) $("#readerTocList").classList.toggle("hide", !isToc);
  if ($("#readerBmList")) $("#readerBmList").classList.toggle("hide", !isBm);
  if ($("#readerAnnList")) $("#readerAnnList").classList.toggle("hide", !isAnn);

  if (isToc) {
    renderTocList();
    requestAnimationFrame(() => {
      const act = $("#readerTocList .toc-item.active");
      if (act && act.scrollIntoView) act.scrollIntoView({ block: "center" });
    });
  } else if (isBm) {
    renderBookmarksList();
  } else {
    renderAnnotationsList();
  }
}

function openTocDrawer(tab) {
  closeAaPopover();
  closeSearchDrawer();
  hideSelectionBar();
  const bd = $("#readerTocBackdrop");
  if (!bd) return;
  bd.classList.remove("hide");
  setTocTab(tab || "toc");
}

function closeTocDrawer() {
  const bd = $("#readerTocBackdrop");
  if (bd) bd.classList.add("hide");
}

// ---- Right Slide-Out In-Book Full-Text Search ----

function openSearchDrawer(prefill) {
  closeAaPopover();
  closeTocDrawer();
  hideSelectionBar();
  const bd = $("#readerSearchBackdrop");
  if (!bd) return;
  bd.classList.remove("hide");
  const inp = $("#readerSearchInput");
  if (inp) {
    if (typeof prefill === "string" && prefill.trim()) {
      inp.value = prefill.trim();
      runInBookSearch();
    }
    requestAnimationFrame(() => { inp.focus(); inp.select(); });
  }
}

function closeSearchDrawer() {
  const bd = $("#readerSearchBackdrop");
  if (bd) bd.classList.add("hide");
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
        if (list) list.innerHTML = '<div class="reader-loading" style="padding:24px 10px">没有找到匹配内容，换个关键词试试。</div>';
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
            closeSearchDrawer();
            loadChapter(hit.chapterIdx, 0, { searchQuery: lastSearchQuery, matchIndex: hit.matchIndex || 0 });
          };
        });
      }
    });
}

function toggleAaPopover(forceOpen) {
  const pop = $("#readerAaPopover");
  const btn = $("#btnReaderAa");
  if (!pop) return;
  const willOpen = typeof forceOpen === "boolean" ? forceOpen : pop.classList.contains("hide");
  pop.classList.toggle("hide", !willOpen);
  if (btn) {
    btn.classList.toggle("is-active", willOpen);
    btn.setAttribute("aria-expanded", String(willOpen));
  }
}

function closeAaPopover() {
  toggleAaPopover(false);
}

export async function openReader(bookId) {
  const ov = $("#readerOverlay");
  if (!ov || !bookId) return;

  chapterCache = new Map();
  currentBook = null;
  currentToc = [];
  currentBookmarks = [];
  currentAnnotations = [];
  jumpBackTarget = null;
  jumpForwardTarget = null;
  renderJumpBackPill();
  tocFilterQuery = "";
  if ($("#readerTocSearch")) $("#readerTocSearch").value = "";
  if ($("#readerSearchInput")) $("#readerSearchInput").value = "";
  if ($("#readerSearchList")) $("#readerSearchList").innerHTML = "";

  ov.classList.remove("hide", "chrome-hidden");
  document.body.style.overflow = "hidden";
  closeAaPopover();
  closeTocDrawer();
  closeSearchDrawer();
  hideSelectionBar();

  if ($("#readerTopTitle")) $("#readerTopTitle").textContent = "正在载入…";
  if ($("#readerArticle")) $("#readerArticle").innerHTML = '<div class="reader-loading">正在解析图书目录…</div>';

  try {
    history.replaceState(null, "", "#read/" + encodeURIComponent(bookId));
  } catch (_) { }

  const meta = await api("/api/reader/books/" + encodeURIComponent(bookId) + "/meta");
  if (!meta || !meta.ok || !meta.book) {
    showToast((meta && meta.detail) || "无法打开该图书", "bad");
    closeReader();
    return;
  }

  currentBook = meta.book;
  currentToc = Array.isArray(meta.toc) ? meta.toc : [];
  currentBookmarks = Array.isArray(meta.bookmarks) ? meta.bookmarks : [];
  currentAnnotations = Array.isArray(meta.annotations) ? meta.annotations : [];
  if (meta.prefs) applyReaderPrefs(meta.prefs, false);

  if ($("#readerTopTitle")) $("#readerTopTitle").textContent = currentBook.title;
  if ($("#readerTocBookTitle")) $("#readerTocBookTitle").textContent = currentBook.title;
  if ($("#btnReaderDownload")) {
    $("#btnReaderDownload").href = currentBook.downloadUrl;
    $("#btnReaderDownload").setAttribute("download", currentBook.title + "." + currentBook.ext);
  }

  const isPdf = currentBook.ext === "pdf";
  if ($("#readerScroll")) $("#readerScroll").classList.toggle("hide", isPdf);
  if ($("#readerBottomDock")) $("#readerBottomDock").classList.toggle("hide", isPdf);
  if ($("#readerAmbientTop")) $("#readerAmbientTop").classList.toggle("hide", isPdf);
  if ($("#readerAmbientBot")) $("#readerAmbientBot").classList.toggle("hide", isPdf);
  if ($("#btnReaderBookmark")) $("#btnReaderBookmark").classList.toggle("hide", isPdf);
  if ($("#btnReaderSearch")) $("#btnReaderSearch").classList.toggle("hide", isPdf);
  if ($("#btnReaderCornerMenu")) $("#btnReaderCornerMenu").classList.toggle("hide", isPdf);
  if ($("#readerPdfWrap")) $("#readerPdfWrap").classList.toggle("hide", !isPdf);
  if ($("#btnReaderOpenPdf")) {
    $("#btnReaderOpenPdf").classList.toggle("hide", !isPdf);
    if (isPdf) $("#btnReaderOpenPdf").href = currentBook.inlineUrl;
  }

  if (isPdf) {
    if ($("#readerPdfFrame")) $("#readerPdfFrame").src = currentBook.inlineUrl;
    flushProgress(false);
    return;
  }

  const saved = currentBook.progress || {};
  await loadChapter(saved.chapterIdx || 0, saved.scrollRatio || 0);
}

export function closeReader() {
  const ov = $("#readerOverlay");
  if (!ov || ov.classList.contains("hide")) return;
  if (progressTimer) {
    clearTimeout(progressTimer);
    progressTimer = null;
  }
  if (currentBook) flushProgress(false);
  closeAaPopover();
  closeTocDrawer();
  closeSearchDrawer();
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

export function initReader(callbacks) {
  readerCallbacks = callbacks || {};
  if (readerInitialized) return;
  readerInitialized = true;

  if ($("#btnReaderClose")) $("#btnReaderClose").onclick = closeReader;
  if ($("#btnReaderBookmark")) $("#btnReaderBookmark").onclick = addCurrentBookmark;
  if ($("#btnReaderSearch")) $("#btnReaderSearch").onclick = () => openSearchDrawer("");
  if ($("#btnReaderToc")) $("#btnReaderToc").onclick = () => openTocDrawer("toc");
  if ($("#btnReaderProgLabel")) $("#btnReaderProgLabel").onclick = () => openTocDrawer("toc");
  if ($("#btnReaderPrev")) $("#btnReaderPrev").onclick = () => goPageDelta(-1);
  if ($("#btnReaderNext")) $("#btnReaderNext").onclick = () => goPageDelta(1);
  if ($("#btnReaderJumpBack")) $("#btnReaderJumpBack").onclick = triggerJumpBack;
  if ($("#btnReaderCornerMenu")) {
    $("#btnReaderCornerMenu").onclick = (e) => {
      e.stopPropagation();
      const ov = $("#readerOverlay");
      if (ov) ov.classList.remove("chrome-hidden");
    };
  }
  if ($("#btnReaderAa")) {
    $("#btnReaderAa").onclick = (e) => {
      e.stopPropagation();
      toggleAaPopover();
    };
  }

  // Bottom Scrubber with Live Callout Bubble (BKScrubberCalloutView)
  const scrub = $("#readerScrubRange");
  const callout = $("#readerScrubCallout");
  if (scrub) {
    scrub.addEventListener("input", () => {
      const idx = Math.max(0, Math.min(currentToc.length - 1, Number(scrub.value) || 0));
      const ch = currentToc[idx];
      const pct = Math.round(((idx + 1) / Math.max(1, currentToc.length)) * 100);
      if (callout) {
        callout.textContent = "第 " + (idx + 1) + " 章 · " + ((ch && ch.title) || "") + " · " + pct + "%";
        callout.classList.remove("hide");
      }
    });
    scrub.addEventListener("change", () => {
      if (callout) callout.classList.add("hide");
      const idx = Math.max(0, Math.min(currentToc.length - 1, Number(scrub.value) || 0));
      if (idx !== currentChapterIdx) {
        recordJumpOrigin(idx);
        loadChapter(idx, 0);
      }
    });
  }

  // Modern iOS 16–18 aA Themes & Settings Controls
  document.querySelectorAll("#aaLayoutSeg [data-set-rlayout]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ layout: btn.getAttribute("data-set-rlayout") }, true);
  });
  document.querySelectorAll("#aaAnimSeg [data-set-ranim]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ pageAnim: btn.getAttribute("data-set-ranim") }, true);
  });
  if ($("#btnAaSmaller")) {
    $("#btnAaSmaller").onclick = () => applyReaderPrefs({ fontSize: currentPrefs.fontSize - 1 }, true);
  }
  if ($("#btnAaLarger")) {
    $("#btnAaLarger").onclick = () => applyReaderPrefs({ fontSize: currentPrefs.fontSize + 1 }, true);
  }
  document.querySelectorAll("#aaThemes [data-set-rtheme]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ theme: btn.getAttribute("data-set-rtheme"), autoNight: false }, true);
  });
  if ($("#chkAaAutoNight")) {
    $("#chkAaAutoNight").onchange = () => applyReaderPrefs({ autoNight: $("#chkAaAutoNight").checked }, true);
  }
  if ($("#chkAaJustify")) {
    $("#chkAaJustify").onchange = () => applyReaderPrefs({ justify: $("#chkAaJustify").checked }, true);
  }
  document.querySelectorAll("#aaFontSeg [data-set-rfont]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ font: btn.getAttribute("data-set-rfont") }, true);
  });
  document.querySelectorAll("#aaLhSeg [data-set-rlh]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ lineHeight: Number(btn.getAttribute("data-set-rlh")) }, true);
  });
  document.querySelectorAll("#aaLsSeg [data-set-rls]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ letterSpacing: Number(btn.getAttribute("data-set-rls")) }, true);
  });
  document.querySelectorAll("#aaWidthSeg [data-set-rwidth]").forEach((btn) => {
    btn.onclick = () => applyReaderPrefs({ width: btn.getAttribute("data-set-rwidth") }, true);
  });

  if (darkMql && typeof darkMql.addEventListener === "function") {
    darkMql.addEventListener("change", () => {
      if (currentPrefs.autoNight && $("#readerOverlay")) {
        $("#readerOverlay").setAttribute("data-rtheme", getEffectiveTheme());
      }
    });
  }

  // Left 3-Tab TOC / Bookmarks / Annotations Drawer
  if ($("#btnCloseReaderToc")) $("#btnCloseReaderToc").onclick = closeTocDrawer;
  if ($("#readerTocBackdrop")) {
    $("#readerTocBackdrop").onclick = (e) => {
      if (e.target === $("#readerTocBackdrop")) closeTocDrawer();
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

  // Right In-Book Search Drawer
  if ($("#btnCloseReaderSearch")) $("#btnCloseReaderSearch").onclick = closeSearchDrawer;
  if ($("#readerSearchBackdrop")) {
    $("#readerSearchBackdrop").onclick = (e) => {
      if (e.target === $("#readerSearchBackdrop")) closeSearchDrawer();
    };
  }
  if ($("#btnDoReaderSearch")) $("#btnDoReaderSearch").onclick = runInBookSearch;
  if ($("#readerSearchInput")) {
    $("#readerSearchInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") runInBookSearch();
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

  // Canvas Interaction: Scroll, Tap Zones (Left 25% / Center 50% / Right 25%), Touch Swipe, Wheel, Text Selection
  const sc = $("#readerScroll");
  if (sc) {
    sc.addEventListener("scroll", () => {
      if (currentBook && currentBook.ext !== "pdf" && currentPrefs.layout === "scroll") {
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
      if (currentPrefs.layout !== "paginated" || !e.changedTouches || !e.changedTouches.length) return;
      const dx = e.changedTouches[0].clientX - touchStartX;
      const dy = e.changedTouches[0].clientY - touchStartY;
      if (Math.abs(dx) > 36 && Math.abs(dx) > Math.abs(dy) * 1.35) {
        if (typeof window.__zwebEnterMobileFullscreen === "function") {
          window.__zwebEnterMobileFullscreen();
        }
        goPageDelta(dx < 0 ? 1 : -1, true);
      }
    }, { passive: true });

    sc.addEventListener("wheel", (e) => {
      if (!isReaderOpen() || !currentBook || currentBook.ext === "pdf" || currentPrefs.layout !== "paginated") return;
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
      const sel = window.getSelection ? String(window.getSelection()) : "";
      if (sel.trim()) return;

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

      const aaPop = $("#readerAaPopover");
      if (aaPop && !aaPop.classList.contains("hide")) {
        closeAaPopover();
        return;
      }

      // Apple Books Tap Zones in Paginated Mode: Mobile 28/44/28, Desktop 25/50/25
      if (currentPrefs.layout === "paginated") {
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

      const ov = $("#readerOverlay");
      if (ov) ov.classList.toggle("chrome-hidden");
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

  // Flush progress when tab hides or closes
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && isReaderOpen() && currentBook) flushProgress(true);
  });
  window.addEventListener("pagehide", () => {
    if (isReaderOpen() && currentBook) flushProgress(true);
  });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (!isReaderOpen()) return;
    const tag = (document.activeElement && document.activeElement.tagName || "").toLowerCase();
    if (e.key === "Escape") {
      if ($("#readerSelBar") && !$("#readerSelBar").classList.contains("hide")) {
        e.preventDefault();
        hideSelectionBar();
        return;
      }
      if ($("#readerAaPopover") && !$("#readerAaPopover").classList.contains("hide")) {
        e.preventDefault();
        closeAaPopover();
        return;
      }
      if ($("#readerSearchBackdrop") && !$("#readerSearchBackdrop").classList.contains("hide")) {
        e.preventDefault();
        closeSearchDrawer();
        return;
      }
      if ($("#readerTocBackdrop") && !$("#readerTocBackdrop").classList.contains("hide")) {
        e.preventDefault();
        closeTocDrawer();
        return;
      }
      e.preventDefault();
      closeReader();
      return;
    }
    if (tag === "input" || tag === "textarea") return;
    if (e.key === "ArrowLeft" || e.key === "PageUp") {
      e.preventDefault();
      goPageDelta(-1);
    } else if (e.key === "ArrowRight" || e.key === "PageDown" || (e.key === " " && currentPrefs.layout === "paginated")) {
      e.preventDefault();
      goPageDelta(1);
    } else if (e.key === "t" || e.key === "T") {
      e.preventDefault();
      const tocBd = $("#readerTocBackdrop");
      if (tocBd && !tocBd.classList.contains("hide")) closeTocDrawer();
      else openTocDrawer("toc");
    } else if (e.key === "f" || e.key === "F") {
      e.preventDefault();
      openSearchDrawer("");
    } else if (e.key === "b" || e.key === "B") {
      e.preventDefault();
      addCurrentBookmark();
    } else if (e.key === "m" || e.key === "M") {
      e.preventDefault();
      const ov = $("#readerOverlay");
      if (ov) ov.classList.toggle("chrome-hidden");
    }
  });
}
