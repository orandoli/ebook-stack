import { $, api, appState, esc, fmt, showToast, confirmInline, hasOpenOverlay } from "./api.js";

let lastResults = [];
let currentPage = 1;
let lastQuery = "";
let selectedExt = "";
let searchSeq = 0;
let onLibraryIngestedHandler = null;
const RECENT_KEY_PREFIX = "ebook_zweb_recent_q_v2:";
let recentQuerySeq = 0;
const autoSaveJobs = {};
const triggeredSaveJobs = {};
const jobButtonMap = {};
const ingestButtonMap = {};
let jobsPollTimer = null;

const ICON_DL = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>';
const ICON_READ = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>';
const ICON_OK = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>';
const ICON_RING = '<svg class="dl-ring-svg" viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="10.5" fill="none" stroke="currentColor" stroke-opacity="0.28" stroke-width="3"></circle><circle cx="14" cy="14" r="10.5" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-dasharray="66" stroke-dashoffset="22"></circle></svg>';
const ICON_X = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>';

function isMobileBrowser() {
  return /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "");
}

function markCardDone(btn, downloadUrl, fileName) {
  if (!btn) return;
  btn.disabled = false;
  btn.classList.remove("btn-success");
  btn.classList.add("btn-done");
  btn.innerHTML = ICON_OK + "<span>已保存本机</span>";
  const card = btn.closest(".book-card");
  if (card) card.classList.add("is-sheen");
  btn.title = "已保存到本机，点击可重新保存（使用服务器缓存，不消耗配额）";
  btn.onclick = () => {
    triggerBrowserSave(downloadUrl, fileName || "");
    showToast("正在重新保存文件（来自服务端缓存）", "ok");
  };
}

function syncClearBtn() {
  const input = $("#q");
  const clearBtn = $("#btnClearQuery");
  if (!input || !clearBtn) return;
  clearBtn.classList.toggle("hide", !input.value);
}

function extractFirstIsbn(raw) {
  const s = String(raw || "").trim();
  if (!s) return "";
  const parts = s.split(/[,;|\s/]+/).map((p) => p.replace(/[^0-9Xx-]/g, "").replace(/^-+|-+$/g, ""));
  for (const p of parts) {
    const digits = p.replace(/-/g, "");
    if (/^(?:97[89]\d{10}|\d{9}[\dXx])$/.test(digits)) {
      return p;
    }
  }
  return "";
}

function recentStorageKey() {
  const uid = appState.currentUser && appState.currentUser.id ? String(appState.currentUser.id) : "";
  return uid ? (RECENT_KEY_PREFIX + uid) : "";
}

function loadRecentQueries(maxItems = 8) {
  const key = recentStorageKey();
  if (!key) return [];
  try {
    const raw = localStorage.getItem(key);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.filter((x) => typeof x === "string" && x.trim()).slice(0, maxItems) : [];
  } catch (_) {
    return [];
  }
}

function saveLocalRecentQueries(list) {
  const key = recentStorageKey();
  if (!key) return [];
  const clean = (Array.isArray(list) ? list : []).filter((x) => typeof x === "string" && x.trim()).slice(0, 12);
  try { localStorage.setItem(key, JSON.stringify(clean)); } catch (_) { }
  return clean;
}

function saveRecentQuery(q) {
  const clean = String(q || "").trim();
  const key = recentStorageKey();
  if (!clean || !key) return;
  recentQuerySeq += 1;
  const next = [clean].concat(loadRecentQueries(12).filter((x) => x.toLowerCase() !== clean.toLowerCase())).slice(0, 12);
  saveLocalRecentQueries(next);
  api("/api/auth/profile", { searchHistory: next }, "PUT").catch(() => {});
  renderRecentQueries();
}

export function clearRecentQueriesUi() {
  const row = $("#recentRow");
  if (row) {
    row.classList.add("hide");
    row.innerHTML = "";
  }
}

export function syncRecentQueriesFromAccount() {
  const key = recentStorageKey();
  if (!key) {
    clearRecentQueriesUi();
    return Promise.resolve([]);
  }
  const seq = recentQuerySeq;
  return api("/api/auth/profile").then((res) => {
    if (recentStorageKey() !== key) return [];
    if (seq !== recentQuerySeq) return loadRecentQueries();
    if (!res || !res.ok) return [];
    const srvHist = Array.isArray(res.searchHistory) ? res.searchHistory : [];
    const saved = saveLocalRecentQueries(srvHist);
    renderRecentQueries();
    return saved;
  }).catch(() => {
    if (recentStorageKey() !== key) return [];
    renderRecentQueries();
    return loadRecentQueries();
  });
}

function renderRecentQueries() {
  const row = $("#recentRow");
  if (!row) return;
  const list = loadRecentQueries(8);
  if (!list.length) {
    row.classList.add("hide");
    row.innerHTML = "";
    return;
  }
  row.classList.remove("hide");
  row.innerHTML = '<span class="recent-label">最近搜索</span>' +
    list.map((item) => '<button type="button" class="hist-chip" data-hq="' + esc(item) + '">' + esc(item) + "</button>").join("") +
    '<button type="button" class="ghost hist-clear" id="btnClearRecent">清空</button>';
  row.querySelectorAll(".hist-chip").forEach((btn) => {
    btn.onclick = () => {
      $("#q").value = btn.getAttribute("data-hq") || "";
      syncClearBtn();
      doSearch(1);
    };
  });
  const clr = $("#btnClearRecent");
  if (clr) {
    clr.onclick = () => {
      const k = recentStorageKey();
      if (k) {
        recentQuerySeq += 1;
        try { localStorage.setItem(k, "[]"); } catch (_) { }
        api("/api/auth/profile", { searchHistory: [] }, "PUT").catch(() => {});
      }
      renderRecentQueries();
    };
  }
}

export function syncExtChips(val) {
  const v = String(val || "").toLowerCase();
  selectedExt = v;
  document.querySelectorAll("#extChips .chip").forEach((c) => {
    const isActive = (c.getAttribute("data-ext") || "") === v;
    c.classList.toggle("active", isActive);
    c.setAttribute("aria-pressed", String(isActive));
  });
}

function updatePager(count, total) {
  const pager = $("#searchPager");
  if (!pager) return;
  if (!lastQuery || (!count && currentPage === 1)) {
    pager.classList.add("hide");
    return;
  }
  pager.classList.remove("hide");
  $("#btnPrevPage").disabled = currentPage <= 1;
  $("#btnNextPage").disabled = count < 20;
  $("#pageInfo").textContent = "第 " + currentPage + " 页" + (total ? " · 共约 " + total + " 条" : "");
}

function triggerBrowserSave(url, filename) {
  if (!url) return;
  const a = document.createElement("a");
  a.href = url;
  if (filename) a.setAttribute("download", filename);
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    if (a.parentNode) a.parentNode.removeChild(a);
  }, 500);
}

function resetCardButton(entry) {
  if (!entry || !entry.btn) return;
  if (entry.cancelBtn && entry.cancelBtn.parentNode) {
    entry.cancelBtn.parentNode.removeChild(entry.cancelBtn);
  }
  const btn = entry.btn;
  btn.disabled = false;
  btn.classList.remove("btn-success", "btn-done");
  btn.title = "";
  btn.innerHTML = ICON_DL + "<span>下载到本机</span>";
  btn.onclick = () => dl(entry.book, btn);
}

function dl(bookOrIdx, btnEl) {
  const b = (typeof bookOrIdx === "object" && bookOrIdx) ? bookOrIdx : lastResults[bookOrIdx];
  const id = b && (b.id || b.Id);
  if (!id) return;
  const title = String(b.title || b.name || "").trim();
  const author = String(b.author || (b.authors || []).join(", ") || "").trim();
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.classList.remove("btn-success");
    btnEl.innerHTML = ICON_RING + "<span>排队中…</span>";
  }
  api("/api/download", { id, mode: "local", title, author }).then((r) => {
    if (!r || !r.job) {
      resetCardButton({ btn: btnEl, book: b });
      showToast((r && (r.detail || r.error)) || "提交下载失败", "bad");
      return;
    }
    let cancelBtn = null;
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.innerHTML = ICON_RING + "<span>服务器拉取中…</span>";
      if (btnEl.parentElement) {
        cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "ghost btn-sm";
        cancelBtn.textContent = "取消";
        cancelBtn.onclick = () => cancelJob(r.job, cancelBtn);
        btnEl.parentElement.appendChild(cancelBtn);
      }
      jobButtonMap[r.job] = { btn: btnEl, cancelBtn, book: b };
    }
    autoSaveJobs[r.job] = true;
    showToast("已开始拉取：" + (b.title || b.name || id) + "，完成后自动保存", "ok");
    pollJobs();
  }).catch(() => {
    resetCardButton({ btn: btnEl, book: b });
    showToast("提交下载失败", "bad");
  });
}

function cancelJob(jobId, btnEl) {
  if (!jobId) return;
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "取消中…";
  }
  api("/api/jobs/" + encodeURIComponent(jobId) + "/cancel", {}).then((r) => {
    delete autoSaveJobs[jobId];
    const entry = jobButtonMap[jobId];
    if (entry) {
      resetCardButton(entry);
      delete jobButtonMap[jobId];
    }
    if (r && r.ok !== false) {
      showToast("已请求取消下载任务", "warn");
    } else {
      const msg = (r && (r.detail || r.error)) || "任务可能已完成";
      showToast("取消失败：" + msg, "warn");
    }
    pollJobs();
  }).catch(() => {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = "取消";
    }
    showToast("取消下载请求失败", "bad");
  });
}

function replaceWithReadLink(btnEl, bookId, label) {
  if (!btnEl || !btnEl.parentNode || !bookId) return;
  const a = document.createElement("a");
  a.className = "btn-link btn-done";
  a.href = "/books#read/" + encodeURIComponent(bookId);
  a.title = "点击前往独立苹果图书阅读器阅读";
  a.innerHTML = ICON_OK + "<span>" + esc(label || "已入库 · 去阅读 ↗") + "</span>";
  btnEl.parentNode.replaceChild(a, btnEl);
}

function resetIngestButton(entry) {
  if (!entry || !entry.btn) return;
  const btn = entry.btn;
  btn.disabled = false;
  btn.innerHTML = ICON_READ + "<span>一键入库</span>";
  btn.onclick = () => ingestToLibrary(entry.book, btn);
}

function ingestToLibrary(bookOrIdx, btnEl) {
  const b = (typeof bookOrIdx === "object" && bookOrIdx) ? bookOrIdx : lastResults[bookOrIdx];
  const id = b && (b.id || b.Id);
  if (!id) return;
  const title = String(b.title || b.name || "").trim();
  const author = String(b.author || (b.authors || []).join(", ") || "").trim();
  const ext = String(b.extension || b.format || "").replace(".", "").toLowerCase();
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.innerHTML = '<span class="btn-spin" aria-hidden="true"></span><span>入库中…</span>';
  }
  api("/api/library/fetch", { id, source: "zlib", title, author, ext }).then((r) => {
    if (!r || !r.ok) {
      resetIngestButton({ btn: btnEl, book: b });
      showToast((r && (r.detail || r.error)) || "入库请求失败", "bad");
      return;
    }
    if (r.ready && r.book && r.book.id) {
      b.inLibraryBookId = r.book.id;
      replaceWithReadLink(btnEl, r.book.id, "已入库 · 去阅读 ↗");
      showToast("《" + (title || "图书") + "》已加入云书房", "ok");
      if (typeof onLibraryIngestedHandler === "function") onLibraryIngestedHandler();
      return;
    }
    if (r.job) {
      if (btnEl) ingestButtonMap[r.job] = { btn: btnEl, book: b, title };
      showToast("已提交后台入库：《" + (title || id) + "》", "ok");
      pollJobs();
    } else {
      resetIngestButton({ btn: btnEl, book: b });
    }
  }).catch(() => {
    resetIngestButton({ btn: btnEl, book: b });
    showToast("入库请求失败", "bad");
  });
}

function renderSearchError(titleText, rawDetail) {
  const detailsHtml = rawDetail
    ? '<details class="err-details"><summary>查看技术详情</summary><pre>' + esc(rawDetail) + "</pre></details>"
    : "";
  $("#results").innerHTML = '<div class="empty-box">' +
    '<div>' + esc(titleText) + '</div>' +
    '<div style="margin-top:12px"><button type="button" class="btn-sm" id="btnRetrySearch">重试检索</button></div>' +
    detailsHtml +
  '</div>';
  const retry = $("#btnRetrySearch");
  if (retry) retry.onclick = () => doSearch(currentPage);
}

export function doSearch(pageArg) {
  const q = $("#q").value.trim();
  if (!q) return;
  if (typeof pageArg === "number" && pageArg >= 1) {
    currentPage = pageArg;
  } else {
    currentPage = 1;
  }
  lastQuery = q;
  saveRecentQuery(q);
  if ($("#view-search")) $("#view-search").classList.remove("is-idle");
  $("#btnSearch").disabled = true;
  $("#resultsMeta").textContent = "正在检索「" + q + "」（第 " + currentPage + " 页）…";
  $("#results").innerHTML = '<div class="book-skel"></div><div class="book-skel"></div><div class="book-skel"></div><div class="book-skel"></div>';
  const mySeq = ++searchSeq;
  const ext = selectedExt ? [selectedExt] : [];
  api("/api/search", { query: q, ext, page: currentPage, count: 20 }).then((d) => {
    if (mySeq !== searchSeq) return;
    $("#btnSearch").disabled = false;
    if (!d) {
      $("#resultsMeta").textContent = "检索未能完成";
      renderSearchError("请求未成功，请检查网络连接或账号池状态后重试。", "");
      updatePager(0);
      return;
    }
    if (!d.ok) {
      $("#resultsMeta").textContent = "检索返回异常";
      renderSearchError("本次检索未能解析到有效图书结果，可能是上游镜像波动。", d.raw || d.detail || "");
      updatePager(0);
      return;
    }
    lastResults = d.results || [];
    if (!lastResults.length) {
      $("#resultsMeta").textContent = "未找到相关图书";
      $("#results").innerHTML = '<div class="empty-box">没搜到相关图书，换个关键词或格式试试。</div>';
      updatePager(0, d.total);
      return;
    }
    $("#resultsMeta").textContent = "找到 " + lastResults.length + " 条结果" +
      (d.total ? "（总计约 " + d.total + " 条）" : "");
    $("#results").innerHTML = lastResults.map((b, i) => {
      const title = String(b.title || b.name || "(无题)").trim();
      const rawAuthor = String(b.author || (b.authors || []).join(", ") || "").trim();
      const showAuthor = rawAuthor && rawAuthor.toLowerCase() !== title.toLowerCase();
      const authorText = showAuthor ? rawAuthor : (rawAuthor ? "" : "未知作者");
      const yearNum = Number(b.year || b.publishYear || 0);
      const year = (isFinite(yearNum) && yearNum > 0 && yearNum < 3000) ? String(yearNum) : "";
      const rawPub = String(b.publisher || "").trim();
      const pub = /^(unknown|n\/a|none|null|-+)$/i.test(rawPub) ? "" : rawPub;
      const isbn = extractFirstIsbn(b.isbn);
      const lang = String(b.language || "").trim();
      const ext2 = String(b.extension || b.format || "").replace(".", "").toUpperCase();
      const fmtKey = ext2.toLowerCase();
      const fmtCls = (fmtKey === "epub" || fmtKey === "pdf" || fmtKey === "txt" || fmtKey === "mobi" || fmtKey === "azw3")
        ? ("fmt-" + fmtKey)
        : "";
      const size = typeof b.size === "string" ? b.size.trim() : (b.size ? fmt(b.size) : "");
      const metaSpans = [];
      if (size && size !== "—") metaSpans.push("<span>" + esc(size) + "</span>");
      if (year) metaSpans.push("<span>" + esc(year) + "</span>");
      if (pub) metaSpans.push('<span class="meta-pub" title="' + esc(pub) + '">' + esc(pub) + "</span>");
      if (lang) metaSpans.push("<span>" + esc(lang) + "</span>");
      if (isbn) metaSpans.push("<span>ISBN " + esc(isbn) + "</span>");
      const coverUrl = String(b.cover || b.coverUrl || "").trim();
      const tone = ["coral", "blue", "neutral"][i % 3];
      const hardcoverInner =
        '<div class="cover-motif"><span class="cover-motif-dot"></span></div>' +
        '<div><div class="cover-art-title">' + esc(title) + '</div>' +
        '<div class="cover-art-sub">' + esc(authorText || ext2 || "云书房") + '</div></div>';
      const thumbHtml = (coverUrl && /^https?:\/\//i.test(coverUrl))
        ? '<div class="book-cover-stage">' +
            '<img class="book-cover" src="/api/cover?url=' + encodeURIComponent(coverUrl) + '" alt="" loading="lazy" decoding="async">' +
            '<div class="hardcover-art cover-' + tone + ' book-cover-fb hide">' + hardcoverInner + '</div>' +
          '</div>'
        : '<div class="book-cover-stage"><div class="hardcover-art cover-' + tone + '">' + hardcoverInner + '</div></div>';
      const canIngestLib = /^(epub|pdf|txt|mobi|azw3|kf8|prc|fb2|md|markdown|html|htm|xhtml|docx|doc|rtf|djvu|cbz|cbr|chm)?$/i.test(fmtKey);
      const inLibId = String(b.inLibraryBookId || "").trim();
      let readBtnHtml = "";
      if (inLibId) {
        readBtnHtml = '<a class="btn-link btn-done" href="/books#read/' + encodeURIComponent(inLibId) +
          '" title="已在云书房中，点击直达阅读">' + ICON_OK + "<span>已在书房 · 去阅读 ↗</span></a>";
      } else if (canIngestLib) {
        readBtnHtml = '<button type="button" class="ghost btn-sm" data-ingest-lib="' + i + '">' +
          ICON_READ + "<span>一键入库</span></button>";
      }
      return '<article class="book-card">' +
        '<div class="card-sheen" aria-hidden="true"></div>' +
        thumbHtml +
        '<div class="book-body">' +
          '<div class="book-info">' +
            '<div class="book-title">' + esc(title) + '</div>' +
            '<div class="card-meta-row"><span class="book-author">' + esc(authorText) + '</span>' +
              '<span class="format-pill">' + esc(ext2 || "FILE") + '</span></div>' +
            (metaSpans.length ? '<div class="book-meta">' + metaSpans.join("") + '</div>' : '') +
          '</div>' +
          '<div class="book-actions">' +
            '<button type="button" class="btn-sm" data-dl-local="' + i + '">' + ICON_DL + '<span>下载本机</span></button>' +
            readBtnHtml +
          '</div>' +
        '</div>' +
      '</article>';
    }).join("");
    document.querySelectorAll("#results img.book-cover").forEach((img) => {
      img.onerror = () => {
        img.classList.add("hide");
        const wrap = img.parentElement;
        if (wrap) {
          const fb = wrap.querySelector(".book-cover-fb");
          const tag = wrap.querySelector(".cover-ext");
          if (fb) fb.classList.remove("hide");
          if (tag) tag.classList.add("hide");
        }
      };
    });
    document.querySelectorAll("#results button[data-dl-local]").forEach((btn) => {
      const book = lastResults[Number(btn.getAttribute("data-dl-local"))];
      btn.onclick = () => dl(book, btn);
    });
    document.querySelectorAll("#results button[data-ingest-lib]").forEach((btn) => {
      const book = lastResults[Number(btn.getAttribute("data-ingest-lib"))];
      btn.onclick = () => ingestToLibrary(book, btn);
    });
    updatePager(lastResults.length, d.total);
  }).catch((err) => {
    if (mySeq !== searchSeq) return;
    $("#btnSearch").disabled = false;
    $("#resultsMeta").textContent = "网络错误";
    renderSearchError("网络请求异常，请检查服务连接后重试。", (err && err.message) || String(err || ""));
    updatePager(0);
  });
}

function scheduleJobsPoll(activeCount) {
  if (jobsPollTimer) {
    clearTimeout(jobsPollTimer);
    jobsPollTimer = null;
  }
  const popOpen = !!($("#transferPopover") && !$("#transferPopover").classList.contains("hide"));
  if (activeCount <= 0 && !popOpen) return;
  if (document.hidden && activeCount <= 0) return;
  const delay = activeCount > 0 ? 2500 : 10000;
  jobsPollTimer = setTimeout(() => pollJobs({ includeFiles: popOpen }), delay);
}

export function pollJobs(opts) {
  const popOpen = !!($("#transferPopover") && !$("#transferPopover").classList.contains("hide"));
  const includeFiles = opts && typeof opts.includeFiles === "boolean" ? opts.includeFiles : popOpen;

  api("/api/jobs").then((d) => {
    if (!d) {
      scheduleJobsPoll(0);
      return;
    }
    const jobs = d.jobs || [];
    const active = jobs.filter((j) => j.status === "queued" || j.status === "running").length;
    const badge = $("#navJobsBadge");
    if (badge) {
      badge.textContent = String(active);
      badge.classList.toggle("hide", active <= 0);
    }
    if ($("#jobsCountPill")) $("#jobsCountPill").textContent = String(jobs.length);
    let newlyDone = false;
    jobs.forEach((j) => {
      const ingEntry = ingestButtonMap[j.id];
      if (ingEntry) {
        if (j.status === "done" && j.bookId) {
          if (ingEntry.book) {
            ingEntry.book.inLibraryBookId = j.bookId;
          }
          replaceWithReadLink(ingEntry.btn, j.bookId, "已入库 · 去阅读 ↗");
          delete ingestButtonMap[j.id];
          showToast("《" + (ingEntry.title || j.name || "图书") + "》已入库云书房", "ok");
          if (typeof onLibraryIngestedHandler === "function") onLibraryIngestedHandler();
        } else if (j.status === "error" || j.status === "cancelled") {
          resetIngestButton(ingEntry);
          delete ingestButtonMap[j.id];
          if (j.status === "error") showToast("入库失败：" + (j.error || "请稍后重试"), "bad");
        }
      }
      if (j.status === "done" && j.downloadUrl && autoSaveJobs[j.id] && !triggeredSaveJobs[j.id]) {
        newlyDone = true;
        triggeredSaveJobs[j.id] = true;
        delete autoSaveJobs[j.id];
        const entry = jobButtonMap[j.id];
        const mobile = isMobileBrowser();
        if (entry && entry.btn) {
          if (entry.cancelBtn && entry.cancelBtn.parentNode) {
            entry.cancelBtn.parentNode.removeChild(entry.cancelBtn);
          }
          if (mobile) {
            entry.btn.disabled = false;
            entry.btn.classList.remove("btn-done");
            entry.btn.classList.add("btn-success");
            entry.btn.innerHTML = ICON_DL + "<span>保存文件</span>";
            entry.btn.title = "点击保存文件到手机";
            entry.btn.onclick = () => {
              triggerBrowserSave(j.downloadUrl, j.fileName || "");
              markCardDone(entry.btn, j.downloadUrl, j.fileName || "");
            };
          } else {
            markCardDone(entry.btn, j.downloadUrl, j.fileName || "");
          }
          delete jobButtonMap[j.id];
        }
        if (mobile) {
          showToast("文件已就绪，请点卡片上的「保存文件」保存到手机", "ok");
        } else {
          triggerBrowserSave(j.downloadUrl, j.fileName || "");
          showToast("已自动开始保存到本机", "ok");
        }
      } else if (j.status === "error" || j.status === "cancelled") {
        if (autoSaveJobs[j.id]) delete autoSaveJobs[j.id];
        const entry = jobButtonMap[j.id];
        if (entry) {
          resetCardButton(entry);
          delete jobButtonMap[j.id];
        }
      }
    });
    if (!jobs.length) {
      $("#jobs").innerHTML = '<tr><td class="rail-empty">暂无进行中的下载任务</td></tr>';
    } else {
      $("#jobs").innerHTML = jobs.map((j) => {
        const cls = j.status === "done"
          ? "ok"
          : (j.status === "error" ? "bad" : (j.status === "cancelled" ? "" : "run"));
        const label = {
          queued: "排队",
          running: "下载中",
          done: "完成",
          error: "失败",
          cancelled: "已取消",
        }[j.status] || j.status;
        const mainTitle = j.fileName || j.title || j.ref || "下载任务";
        const subParts = [];
        if (j.size) subParts.push('<span class="num">' + fmt(j.size) + "</span>");
        let extra = subParts.length ? ('<div class="job-meta-sub">' + subParts.join(" · ") + "</div>") : "";
        if (j.status === "queued" || j.status === "running") {
          extra += '<div style="margin-top:6px"><button type="button" class="ghost btn-sm" data-cancel-job="' +
            esc(j.id) + '">取消</button></div>';
        }
        if (j.status === "done" && j.downloadUrl) {
          extra += '<div style="margin-top:6px"><a class="btn-link" href="' + esc(j.downloadUrl) +
            '" download="' + esc(j.fileName || "") + '">' + ICON_DL + '<span>保存文件</span></a></div>';
        }
        if (j.error) extra += "<pre>" + esc(j.error) + "</pre>";
        return '<tr><td style="width:74px;vertical-align:top"><span class="pill ' + cls + '">' + esc(label) +
          '</span></td><td><div class="job-title-main">' + esc(mainTitle) + "</div>" + extra + "</td></tr>";
      }).join("");
      document.querySelectorAll("#jobs button[data-cancel-job]").forEach((btn) => {
        btn.onclick = () => {
          cancelJob(btn.getAttribute("data-cancel-job"), btn);
        };
      });
    }
    if (newlyDone && !includeFiles) {
      loadTransferFiles();
    }
    scheduleJobsPoll(active);
  }).catch(() => {
    scheduleJobsPoll(0);
  });

  if (includeFiles) {
    loadTransferFiles();
  }
}

function loadTransferFiles() {
  const isAdmin = !!(appState.currentUser && appState.currentUser.role === "admin");
  Promise.all([
    api("/api/local-files").catch(() => null),
    isAdmin ? api("/api/files").catch(() => null) : Promise.resolve(null),
  ]).then((pair) => {
    const lf = (pair[0] && pair[0].files)
      ? pair[0].files.map((x) => ({ name: x.name, size: x.size, url: x.url, kind: "local" }))
      : [];
    const inf = (pair[1] && pair[1].files)
      ? pair[1].files.map((x) => ({ name: x.name, size: x.size, url: x.url, kind: "ingest" }))
      : [];
    const all = lf.concat(inf);
    if ($("#filesCountPill")) $("#filesCountPill").textContent = String(all.length);
    if ($("#files button[data-armed='1']")) return;
    if (!all.length) {
      $("#files").innerHTML = '<tr><td class="rail-empty">暂无已下载文件</td></tr>';
      return;
    }
    $("#files").innerHTML = all.map((x) => {
      const badge = x.kind === "local"
        ? '<span class="pill ok" style="margin-right:6px">可下载</span>'
        : '<span class="pill run" style="margin-right:6px">待入库</span>';
      const dlBtn = x.url
        ? '<a class="btn-link ' + (x.kind === "local" ? "" : "ghost") + '" href="' + esc(x.url) +
          '" download="' + esc(x.name) + '">保存</a>'
        : "";
      const rmBtn = x.kind === "local"
        ? '<button type="button" class="ghost btn-sm" data-rm-local="' + esc(x.name) + '" aria-label="删除缓存" title="删除缓存">' + ICON_X + "</button>"
        : "";
      return '<tr><td><div class="file-row-name">' + badge + esc(x.name) +
        ' <span class="hint num">(' + fmt(x.size) + ')</span></div></td>' +
        '<td class="act"><div class="file-row-acts">' + dlBtn + rmBtn + "</div></td></tr>";
    }).join("");
    document.querySelectorAll("#files button[data-rm-local]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const nm = b.getAttribute("data-rm-local");
        confirmInline(b, "确认删除?", () => {
          b.disabled = true;
          api("/api/local-files/remove", { name: nm }).then(() => {
            showToast("已删除缓存：" + nm, "warn");
            pollJobs();
          }).catch(() => {
            b.disabled = false;
          });
        });
      };
    });
  });
}

function playIntroMorph() {
  const view = $("#view-search");
  const track = $("#morphTrack");
  const hero = $("#heroLine");
  const capsule = $("#spotlightCapsule");
  if (!view || !track || !hero || !capsule) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  track.classList.add("is-pre");
  view.classList.add("intro-reveal");
  hero.classList.add("is-visible");
  const timers = [];
  const t = (ms, fn) => timers.push(setTimeout(fn, ms));
  let running = true;
  const onPointerDown = () => finish(true);
  const onQFocus = () => finish(false);
  const onKey = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "/" || (typeof e.key === "string" && e.key.length === 1)) finish(true);
  };
  const cleanup = () => {
    track.removeEventListener("pointerdown", onPointerDown);
    if ($("#q")) $("#q").removeEventListener("focus", onQFocus);
    document.removeEventListener("keydown", onKey);
  };
  const finish = (focusInput) => {
    if (!running) return;
    running = false;
    timers.forEach((id) => clearTimeout(id));
    timers.length = 0;
    track.classList.remove("is-pre");
    view.classList.remove("intro-reveal");
    hero.classList.remove("is-visible", "is-collapsed");
    capsule.classList.remove("is-squircle");
    cleanup();
    if (focusInput && $("#q")) $("#q").focus();
  };
  track.addEventListener("pointerdown", onPointerDown);
  if ($("#q")) $("#q").addEventListener("focus", onQFocus);
  document.addEventListener("keydown", onKey);
  t(360, () => {
    hero.classList.add("is-collapsed");
    capsule.classList.add("is-squircle");
    track.classList.remove("is-pre");
  });
  t(820, () => {
    capsule.classList.remove("is-squircle");
    view.classList.remove("intro-reveal");
  });
  t(1380, () => finish(false));
}

export function initSearchDl(opts) {
  onLibraryIngestedHandler = (opts && typeof opts.onLibraryIngested === "function") ? opts.onLibraryIngested : null;
  renderRecentQueries();

  document.querySelectorAll("#extChips .chip").forEach((c) => {
    c.onclick = () => {
      const v = c.getAttribute("data-ext") || "";
      syncExtChips(v);
      if ($("#q").value.trim()) doSearch(1);
    };
  });

  $("#btnSearch").onclick = () => { doSearch(1); };
  $("#q").addEventListener("input", syncClearBtn);
  $("#q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") doSearch(1);
  });

  if ($("#btnClearQuery")) {
    $("#btnClearQuery").onclick = () => {
      $("#q").value = "";
      syncClearBtn();
      $("#q").focus();
    };
  }

  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    if (hasOpenOverlay()) return;
    const tag = (document.activeElement && document.activeElement.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    const view = $("#view-search");
    if (view && !view.classList.contains("hide") && $("#q")) {
      e.preventDefault();
      $("#q").focus();
      $("#q").select();
    }
  });

  $("#btnPrevPage").onclick = () => {
    if (currentPage > 1) doSearch(currentPage - 1);
  };
  $("#btnNextPage").onclick = () => {
    doSearch(currentPage + 1);
  };
  const resetSearch = () => {
    lastQuery = "";
    lastResults = [];
    currentPage = 1;
    if ($("#q")) $("#q").value = "";
    syncClearBtn();
    if ($("#results")) $("#results").innerHTML = "";
    if ($("#resultsMeta")) $("#resultsMeta").textContent = "";
    if ($("#searchPager")) $("#searchPager").classList.add("hide");
    if ($("#view-search")) $("#view-search").classList.add("is-idle");
    if ($("#q")) $("#q").focus();
  };
  if ($("#btnResetSearch")) $("#btnResetSearch").onclick = resetSearch;
  if ($("#brandHome")) {
    $("#brandHome").onclick = (e) => {
      if ($("#view-search") && !$("#view-search").classList.contains("is-idle")) {
        e.preventDefault();
        resetSearch();
      }
    };
  }

  // 支持 ?q=书名&ext=epub&page=1
  const p = new URLSearchParams(location.search);
  const q0 = p.get("q");
  const e0 = p.get("ext");
  const p0 = parseInt(p.get("page"), 10) || 1;
  if (e0) {
    syncExtChips(e0);
  }
  if (q0) {
    $("#q").value = q0;
    syncClearBtn();
    doSearch(p0);
  } else {
    syncClearBtn();
    playIntroMorph();
  }
}
