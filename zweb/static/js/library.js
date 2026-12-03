import { $, api, apiDelete, apiUpload, esc, fmt, fmtTime, showToast, confirmInline } from "./api.js";
import { getTodayReadingStats, setDailyReadingGoal } from "./reader.js";

const VIEW_MODE_KEY = "ebook_zweb_lib_view";
const GOAL_PRESETS = [15, 30, 60, 120];
let libStatus = "";
let libExt = "";
let libQuery = "";
let libCollectionId = "";
let libSort = "recent";
let libViewMode = "grid";
let searchTimer = null;
let lastLibPayload = null;
let currentCollections = [];
let openMenuBookId = "";
let libraryInitialized = false;
let callbacks = { openReader: null, onBackToSearch: null };

const ICON_MORE = '<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>';
const ICON_BOOK = '<svg class="shelf-menu-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>';
const ICON_CHECK = '<svg class="shelf-menu-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>';
const ICON_DL = '<svg class="shelf-menu-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><polyline points="16 6 12 2 8 6"/><line x1="12" y1="2" x2="12" y2="15"/></svg>';
const ICON_TRASH = '<svg class="shelf-menu-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>';

function renderReadingGoalRing() {
  const stats = getTodayReadingStats();
  const arc = $("#libGoalArc");
  const txt = $("#libGoalText");
  const btn = $("#btnLibGoal");
  const circ = 65.97;
  const ratio = Math.max(0, Math.min(1, stats.seconds / Math.max(60, stats.targetMins * 60)));
  if (arc) {
    arc.style.strokeDashoffset = (circ * (1 - ratio)).toFixed(2);
  }
  if (txt) {
    txt.textContent = stats.minutes + "/" + stats.targetMins + "分";
  }
  if (btn) {
    btn.title = "今日阅读 " + stats.minutes + " / " + stats.targetMins + " 分钟（点击切换每日目标）";
  }
}

function hashPaletteIndex(bookId) {
  const s = String(bookId || "book");
  let h = 0;
  for (let i = 0; i < s.length; i += 1) {
    h = ((h << 5) - h + s.charCodeAt(i)) | 0;
  }
  return Math.abs(h) % 6;
}

function renderBookCoverHtml(book, isMini) {
  const extUpper = String(book.ext || "file").toUpperCase();
  const pct = Math.max(0, Math.min(100, Number((book.progress && book.progress.percent) || 0)));
  const pal = hashPaletteIndex(book.id);
  const genCover =
    '<div class="gen-cover pal-' + pal + (isMini ? " is-mini" : "") + (book.coverUrl ? " hide" : "") + '">' +
      '<span class="gen-cover-ext">' + esc(extUpper) + "</span>" +
      '<div class="gen-cover-title">' + esc(book.title) + "</div>" +
      '<div class="gen-cover-foot"><div class="gen-cover-author">' + esc(book.author || "私人书库") + "</div></div>" +
    "</div>";
  const imgTag = book.coverUrl
    ? '<img class="shelf-cover-img" src="' + esc(book.coverUrl) + '" alt="" loading="lazy" decoding="async">'
    : "";
  const fmtBadge = book.coverUrl && !isMini
    ? '<span class="shelf-fmt-tag">' + esc(extUpper) + "</span>"
    : "";
  const progEdge = !isMini && pct > 0
    ? '<div class="shelf-cover-prog"><span style="width:' + pct + '%"></span></div>'
    : "";
  return '<div class="book-spine-frame">' + imgTag + genCover + fmtBadge + progEdge + "</div>";
}

function bindCoverFallbacks(rootEl) {
  if (!rootEl) return;
  rootEl.querySelectorAll("img.shelf-cover-img").forEach((img) => {
    img.onerror = () => {
      img.classList.add("hide");
      const frame = img.parentElement;
      if (frame) {
        const fb = frame.querySelector(".gen-cover");
        const tag = frame.querySelector(".shelf-fmt-tag");
        if (fb) fb.classList.remove("hide");
        if (tag) tag.classList.add("hide");
      }
    };
  });
}

function renderContinueRow(list) {
  const sec = $("#libContinueSec");
  const row = $("#libContinueRow");
  if (!sec || !row) return;
  if (!list || !list.length) {
    sec.classList.add("hide");
    row.innerHTML = "";
    return;
  }
  sec.classList.remove("hide");
  row.innerHTML = list.map((b) => {
    const prog = b.progress || {};
    const pct = Math.round(Number(prog.percent || 0));
    const chLabel = prog.chapterTitle || (b.ext === "pdf" ? "PDF 文档" : "点击继续阅读");
    return '<div class="continue-card-wrap">' +
      '<button type="button" class="continue-card" data-open-book="' + esc(b.id) + '">' +
        '<div class="continue-cover-slot">' + renderBookCoverHtml(b, true) + "</div>" +
        '<div class="continue-info">' +
          '<div class="continue-title">' + esc(b.title) + "</div>" +
          '<div class="continue-ch">' + esc(chLabel) + "</div>" +
          '<div class="continue-prog-row">' +
            '<div class="continue-prog-track"><div class="continue-prog-fill" style="width:' + Math.min(100, Math.max(2, pct)) + '%"></div></div>' +
            '<span class="continue-prog-pct">' + (b.status === "finished" ? "已读完" : (pct + "%")) + "</span>" +
          "</div>" +
        "</div>" +
      "</button>" +
      '<div class="shelf-more-wrap continue-more-wrap">' +
        '<button type="button" class="shelf-more-btn" data-menu-btn="cont-' + esc(b.id) + '" aria-label="更多操作" title="更多操作">' + ICON_MORE + "</button>" +
        buildBookMenuHtml(b, "cont-" + b.id) +
      "</div>" +
    "</div>";
  }).join("");

  bindCoverFallbacks(row);
  bindBookMenuActions(row);
}

function renderCollectionsBar(collections, totalCount) {
  currentCollections = Array.isArray(collections) ? collections : [];
  const wrap = $("#libColChips");
  if (!wrap) return;
  const allBtn = '<button type="button" class="lib-col-chip' + (libCollectionId === "" ? " active" : "") + '" data-col-id="">' +
    '<span>全部书单</span><span class="lib-col-cnt">' + Number(totalCount || 0) + "</span></button>";
  const items = currentCollections.map((c) => {
    const active = libCollectionId === c.id;
    const delSpan = active
      ? '<span class="lib-col-del" role="button" tabindex="0" data-del-col="' + esc(c.id) + '" title="删除该书单" aria-label="删除书单">×</span>'
      : "";
    return '<button type="button" class="lib-col-chip' + (active ? " active" : "") + '" data-col-id="' + esc(c.id) + '">' +
      "<span>" + esc(c.name) + '</span><span class="lib-col-cnt">' + Number(c.bookCount || 0) + "</span>" + delSpan +
    "</button>";
  }).join("");
  wrap.innerHTML = allBtn + items;

  wrap.querySelectorAll("button[data-col-id]").forEach((btn) => {
    btn.onclick = (e) => {
      if (e.target && e.target.getAttribute && e.target.getAttribute("data-del-col")) return;
      libCollectionId = btn.getAttribute("data-col-id") || "";
      loadLibrary({ silent: false });
    };
  });
  wrap.querySelectorAll("[data-del-col]").forEach((delEl) => {
    delEl.onclick = (e) => {
      e.stopPropagation();
      const cid = delEl.getAttribute("data-del-col");
      confirmInline(delEl, "删?", () => {
        apiDelete("/api/library/collections/" + encodeURIComponent(cid)).then((r) => {
          if (r && r.ok) {
            if (libCollectionId === cid) libCollectionId = "";
            showToast("书单已删除（图书仍在书库中）", "warn");
            loadLibrary({ silent: false });
          }
        });
      });
    };
  });
}

function closeAllShelfMenus() {
  openMenuBookId = "";
  document.querySelectorAll(".shelf-menu").forEach((m) => m.classList.add("hide"));
}

function buildBookMenuHtml(b, menuKey) {
  const key = menuKey || b.id;
  const colIds = Array.isArray(b.collectionIds) ? b.collectionIds : [];
  let colHtml = "";
  if (currentCollections.length) {
    colHtml = '<div class="shelf-menu-sep"></div><div class="shelf-menu-label">添加到藏书</div>' +
      currentCollections.map((c) => {
        const checked = colIds.includes(c.id);
        return '<button type="button" class="' + (checked ? "col-checked" : "") + '" data-toggle-col="' + esc(c.id) + '" data-book-id="' + esc(b.id) + '" data-in-col="' + (checked ? "1" : "0") + '">' +
          "<span>" + (checked ? "✓ " : "+ ") + esc(c.name) + "</span></button>";
      }).join("");
  }
  const doneBtn = b.status !== "finished"
    ? '<button type="button" data-mark-done="' + esc(b.id) + '"><span>标记为已读完</span>' + ICON_CHECK + "</button>"
    : "";
  return '<div class="shelf-menu hide" data-menu-pop="' + esc(key) + '">' +
    '<button type="button" data-open-book="' + esc(b.id) + '"><span>开始阅读</span>' + ICON_BOOK + "</button>" +
    doneBtn +
    '<a href="' + esc(b.downloadUrl) + '" download="' + esc(b.title + "." + b.ext) + '"><span>下载原文件</span>' + ICON_DL + "</a>" +
    colHtml +
    '<div class="shelf-menu-sep"></div>' +
    '<button type="button" class="danger" data-rm-book="' + esc(b.id) + '"><span>移除…</span>' + ICON_TRASH + "</button>" +
  "</div>";
}

function bindBookMenuActions(container) {
  if (!container) return;
  container.querySelectorAll("[data-open-book]").forEach((el) => {
    el.onclick = () => {
      closeAllShelfMenus();
      if (typeof callbacks.openReader === "function") {
        callbacks.openReader(el.getAttribute("data-open-book"));
      }
    };
  });

  container.querySelectorAll("button[data-menu-btn]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const bid = btn.getAttribute("data-menu-btn");
      const pop = Array.from(container.querySelectorAll("[data-menu-pop]")).find(
        (el) => el.getAttribute("data-menu-pop") === bid
      );
      const willOpen = openMenuBookId !== bid;
      closeAllShelfMenus();
      if (willOpen && pop) {
        openMenuBookId = bid;
        pop.classList.remove("hide");
      }
    };
  });

  container.querySelectorAll("button[data-mark-done]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const bid = btn.getAttribute("data-mark-done");
      btn.disabled = true;
      api("/api/reader/books/" + encodeURIComponent(bid) + "/progress", {
        chapterIdx: 0,
        chapterTitle: "已读完",
        scrollRatio: 1.0,
        percent: 100.0,
      }).then((r) => {
        closeAllShelfMenus();
        if (r && r.ok) {
          showToast("已标记为读完", "ok");
          loadLibrary({ silent: false });
        } else {
          btn.disabled = false;
        }
      });
    };
  });

  container.querySelectorAll("button[data-toggle-col]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const cid = btn.getAttribute("data-toggle-col");
      const bid = btn.getAttribute("data-book-id");
      const inCol = btn.getAttribute("data-in-col") === "1";
      btn.disabled = true;
      const req = inCol
        ? apiDelete("/api/library/collections/" + encodeURIComponent(cid) + "/books/" + encodeURIComponent(bid))
        : api("/api/library/collections/" + encodeURIComponent(cid) + "/books", { bookId: bid });
      req.then((r) => {
        closeAllShelfMenus();
        if (r && r.ok) {
          showToast(inCol ? "已从书单移除" : "已加入书单", "ok");
          loadLibrary({ silent: false });
        } else {
          btn.disabled = false;
        }
      });
    };
  });

  container.querySelectorAll("button[data-rm-book]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const bid = btn.getAttribute("data-rm-book");
      confirmInline(btn, "确认移出?", () => {
        btn.disabled = true;
        apiDelete("/api/library/books/" + encodeURIComponent(bid)).then((r) => {
          closeAllShelfMenus();
          if (r && r.ok) {
            showToast("已从我的书库移出", "warn");
            loadLibrary({ silent: false });
          } else {
            btn.disabled = false;
            showToast((r && r.detail) || "移出失败", "bad");
          }
        });
      });
    };
  });
}

function renderBookshelfGrid(books) {
  const grid = $("#libGrid");
  if (!grid) return;
  grid.classList.toggle("is-list", libViewMode === "list");

  if (!books || !books.length) {
    const emptyMsg = (libStatus || libExt || libQuery || libCollectionId)
      ? "当前筛选或书单下暂无图书，试试切换分类或清空关键词。"
      : "你的私人云书库还是空的。点击右上角「上传图书」（支持 EPUB / TXT / PDF），或在搜索结果页点「在线阅读」自动收录。";
    grid.innerHTML = '<div class="empty-box">' + esc(emptyMsg) + "</div>";
    return;
  }

  if (libViewMode === "list") {
    grid.innerHTML = books.map((b) => {
      const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
      const chInfo = b.chapterCount ? (b.chapterCount + " 章") : b.ext.toUpperCase();
      const finInfo = b.status === "finished" && b.finishedAt ? ("完读于 " + fmtTime(b.finishedAt).slice(0, 5)) : "";
      const progText = b.status === "finished" ? "已读完" : (pct > 0 ? ("已读 " + pct + "%") : "未读");
      return '<article class="shelf-list-row" data-book-id="' + esc(b.id) + '">' +
        '<div class="shelf-list-cover" data-open-book="' + esc(b.id) + '">' + renderBookCoverHtml(b, true) + "</div>" +
        '<div class="shelf-list-main" data-open-book="' + esc(b.id) + '">' +
          '<div class="shelf-list-title">' + esc(b.title) + "</div>" +
          '<div class="shelf-list-sub">' +
            "<span>" + esc(b.author || "未知作者") + "</span>" +
            "<span>" + esc(b.ext.toUpperCase()) + "</span>" +
            "<span>" + esc(chInfo) + "</span>" +
            (b.size ? '<span class="num">' + esc(fmt(b.size)) + "</span>" : "") +
            (finInfo ? '<span style="color:var(--ok)">' + esc(finInfo) + "</span>" : "") +
          "</div>" +
        "</div>" +
        '<div class="shelf-list-right">' +
          '<span class="shelf-status' + (b.status === "finished" ? " is-done" : "") + '">' + esc(progText) + "</span>" +
          '<button type="button" class="ghost btn-sm" data-open-book="' + esc(b.id) + '">阅读</button>' +
          '<div class="shelf-more-wrap">' +
            '<button type="button" class="shelf-more-btn" data-menu-btn="' + esc(b.id) + '" aria-label="更多操作" title="更多操作">' + ICON_MORE + "</button>" +
            buildBookMenuHtml(b) +
          "</div>" +
        "</div>" +
      "</article>";
    }).join("");
  } else {
    grid.innerHTML = books.map((b) => {
      const pct = Math.round(Number((b.progress && b.progress.percent) || 0));
      let statusHtml = '<span class="shelf-badge-new">新增</span>';
      if (b.status === "finished" || pct >= 99) {
        statusHtml = '<span class="shelf-status is-done">已读完</span>';
      } else if (pct > 0 || b.status === "reading") {
        statusHtml = '<span class="shelf-status num">' + pct + "%</span>";
      }

      return '<article class="shelf-book" data-book-id="' + esc(b.id) + '">' +
        '<button type="button" class="shelf-cover-btn" data-open-book="' + esc(b.id) + '" aria-label="在线阅读 ' + esc(b.title) + '">' +
          renderBookCoverHtml(b, false) +
        "</button>" +
        '<div class="shelf-meta">' +
          '<div class="shelf-title" data-open-book="' + esc(b.id) + '" title="' + esc(b.title) + '">' + esc(b.title) + "</div>" +
          '<div class="shelf-author">' + esc(b.author || b.ext.toUpperCase()) + "</div>" +
          '<div class="shelf-foot">' +
            statusHtml +
            '<div class="shelf-more-wrap">' +
              '<button type="button" class="shelf-more-btn" data-menu-btn="' + esc(b.id) + '" aria-label="更多操作" title="更多操作">' + ICON_MORE + "</button>" +
              buildBookMenuHtml(b) +
            "</div>" +
          "</div>" +
        "</div>" +
      "</article>";
    }).join("");
  }

  bindCoverFallbacks(grid);
  bindBookMenuActions(grid);
}

export function loadLibrary(opts) {
  const silent = !!(opts && opts.silent);
  const qs = new URLSearchParams();
  if (libStatus) qs.set("status", libStatus);
  if (libExt) qs.set("ext", libExt);
  if (libQuery) qs.set("q", libQuery);
  if (libCollectionId) qs.set("collection", libCollectionId);
  if (libSort) qs.set("sort", libSort);
  const url = "/api/library" + (qs.toString() ? ("?" + qs.toString()) : "");

  return api(url).then((d) => {
    if (!d || !d.ok) return null;
    lastLibPayload = d;
    const counts = d.counts || {};
    const total = Number(counts.all || 0);
    const reading = Number(counts.reading || 0);
    const finished = Number(counts.finished || 0);

    const badge = $("#navLibraryBadge");
    if (badge) {
      badge.textContent = String(total);
      badge.classList.toggle("hide", total <= 0);
    }

    if ($("#libSubtitle")) {
      $("#libSubtitle").textContent = total > 0
        ? ("共 " + total + " 本藏书 · " + reading + " 本在读 · " + finished + " 本已读完")
        : "永久云端书架 · 跨设备同步阅读进度与批注";
    }
    if ($("#libCountNote")) {
      $("#libCountNote").textContent = (d.books ? d.books.length : 0) + " 本";
    }

    const importBtn = $("#btnLibImportCache");
    const importCnt = Number(d.importableCacheCount || 0);
    if (importBtn) {
      importBtn.classList.toggle("hide", importCnt <= 0);
      importBtn.textContent = "导入已下缓存 (" + importCnt + ")";
    }

    if (!silent) {
      renderContinueRow(d.continueReading || []);
      renderCollectionsBar(d.collections || [], total);
      renderBookshelfGrid(d.books || []);
    }
    return d;
  });
}

async function uploadSelectedFiles(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const uploadBtn = $("#btnLibUpload");
  if (uploadBtn) uploadBtn.disabled = true;
  let okCount = 0;
  for (const file of files) {
    const ext = (file.name.split(".").pop() || "").toLowerCase();
    if (!["epub", "txt", "pdf"].includes(ext)) {
      showToast("暂不支持上传 ." + ext + "（仅支持 EPUB / TXT / PDF）", "warn");
      continue;
    }
    const res = await apiUpload("/api/library/upload?filename=" + encodeURIComponent(file.name), file);
    if (res && res.ok && res.book) {
      okCount += 1;
    } else {
      showToast("上传失败：" + file.name + "（" + ((res && res.detail) || "文件错误") + "）", "bad");
    }
  }
  if (uploadBtn) uploadBtn.disabled = false;
  if (okCount > 0) {
    showToast("已收录 " + okCount + " 本电子书到私人云书库", "ok");
    await loadLibrary({ silent: false });
  }
}

export function fetchAndOpenBook(bookMeta, btnEl) {
  const id = bookMeta && (bookMeta.id || bookMeta.Id);
  if (!id) return;
  const title = String(bookMeta.title || bookMeta.name || "").trim();
  const author = String(
    bookMeta.author || (Array.isArray(bookMeta.authors) ? bookMeta.authors.join(", ") : "") || ""
  ).trim();
  const ext = String(bookMeta.extension || bookMeta.format || "").replace(".", "").toLowerCase();

  const origHtml = btnEl ? btnEl.innerHTML : "";
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.innerHTML = '<span class="btn-spin" aria-hidden="true"></span><span>准备阅读…</span>';
  }

  api("/api/library/fetch", { id, title, author, ext }).then((res) => {
    if (!res || !res.ok) {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.innerHTML = origHtml;
      }
      showToast((res && res.detail) || "加入云书库失败", "bad");
      return;
    }
    if (res.ready && res.book) {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.innerHTML = "<span>继续阅读</span>";
      }
      loadLibrary({ silent: true });
      if (typeof callbacks.openReader === "function") {
        callbacks.openReader(res.book.id);
      }
      return;
    }
    const jobId = res.job;
    if (!jobId) {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.innerHTML = origHtml;
      }
      return;
    }
    if (btnEl) {
      btnEl.innerHTML = '<span class="btn-spin" aria-hidden="true"></span><span>拉取入库中…</span>';
    }
    showToast("正在拉取《" + (title || id) + "》到云书库，完成后自动打开阅读器", "ok");

    let tries = 0;
    const pollForBook = () => {
      tries += 1;
      if (tries > 120) {
        if (btnEl) {
          btnEl.disabled = false;
          btnEl.innerHTML = origHtml;
        }
        showToast("拉取时间较长，可在右上角「传输」或「书库」查看进度", "warn");
        return;
      }
      api("/api/jobs").then((d) => {
        const jobs = (d && d.jobs) || [];
        const j = jobs.find((item) => item.id === jobId);
        if (!j || j.status === "queued" || j.status === "running") {
          setTimeout(pollForBook, 1600);
          return;
        }
        if (j.status === "done" && j.bookId) {
          if (btnEl) {
            btnEl.disabled = false;
            btnEl.innerHTML = "<span>继续阅读</span>";
          }
          loadLibrary({ silent: true });
          if (typeof callbacks.openReader === "function") {
            callbacks.openReader(j.bookId);
          }
          return;
        }
        if (btnEl) {
          btnEl.disabled = false;
          btnEl.innerHTML = origHtml;
        }
        showToast("拉取入库失败：" + (j.error || "请重试"), "bad");
      }).catch(() => {
        setTimeout(pollForBook, 2200);
      });
    };
    setTimeout(pollForBook, 1400);
  });
}

function setViewMode(mode) {
  libViewMode = mode === "list" ? "list" : "grid";
  try { localStorage.setItem(VIEW_MODE_KEY, libViewMode); } catch (_) { }
  if ($("#btnLibViewGrid")) {
    $("#btnLibViewGrid").classList.toggle("active", libViewMode === "grid");
    $("#btnLibViewGrid").setAttribute("aria-pressed", String(libViewMode === "grid"));
  }
  if ($("#btnLibViewList")) {
    $("#btnLibViewList").classList.toggle("active", libViewMode === "list");
    $("#btnLibViewList").setAttribute("aria-pressed", String(libViewMode === "list"));
  }
  if (lastLibPayload && Array.isArray(lastLibPayload.books)) {
    renderBookshelfGrid(lastLibPayload.books);
  }
}

export function initLibrary(opts) {
  callbacks = opts || {};
  if (libraryInitialized) return;
  libraryInitialized = true;
  try {
    const saved = localStorage.getItem(VIEW_MODE_KEY);
    if (saved === "list" || saved === "grid") setViewMode(saved);
  } catch (_) { }

  if ($("#btnLibBackSearch")) {
    $("#btnLibBackSearch").onclick = () => {
      if (typeof callbacks.onBackToSearch === "function") callbacks.onBackToSearch();
    };
  }

  document.querySelectorAll("#libStatusTabs .lib-seg-btn").forEach((btn) => {
    btn.onclick = () => {
      libStatus = btn.getAttribute("data-lstatus") || "";
      document.querySelectorAll("#libStatusTabs .lib-seg-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      loadLibrary({ silent: false });
    };
  });

  document.querySelectorAll("#libExtChips .chip").forEach((c) => {
    c.onclick = () => {
      libExt = c.getAttribute("data-lext") || "";
      document.querySelectorAll("#libExtChips .chip").forEach((b) => {
        const active = b === c;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      loadLibrary({ silent: false });
    };
  });

  if ($("#libSortSelect")) {
    $("#libSortSelect").onchange = () => {
      libSort = $("#libSortSelect").value || "recent";
      loadLibrary({ silent: false });
    };
  }
  if ($("#btnLibViewGrid")) $("#btnLibViewGrid").onclick = () => setViewMode("grid");
  if ($("#btnLibViewList")) $("#btnLibViewList").onclick = () => setViewMode("list");

  // Inline create collection UI (zero window.prompt!)
  const showColBtn = $("#btnShowNewCol");
  const colInline = $("#newColInline");
  const colInput = $("#newColName");
  const saveColBtn = $("#btnSaveNewCol");
  const cancelColBtn = $("#btnCancelNewCol");
  const setColFormOpen = (open) => {
    if (showColBtn) showColBtn.classList.toggle("hide", open);
    if (colInline) colInline.classList.toggle("hide", !open);
    if (open && colInput) {
      colInput.value = "";
      colInput.focus();
    }
  };
  const submitNewCol = () => {
    const name = colInput ? colInput.value.trim() : "";
    if (!name) return;
    if (saveColBtn) saveColBtn.disabled = true;
    api("/api/library/collections", { name }).then((r) => {
      if (saveColBtn) saveColBtn.disabled = false;
      if (r && r.ok) {
        setColFormOpen(false);
        showToast("已创建书单「" + name + "」", "ok");
        loadLibrary({ silent: false });
      } else {
        showToast((r && r.detail) || "创建书单失败", "bad");
      }
    });
  };
  if (showColBtn) showColBtn.onclick = () => setColFormOpen(true);
  if (cancelColBtn) cancelColBtn.onclick = () => setColFormOpen(false);
  if (saveColBtn) saveColBtn.onclick = submitNewCol;
  if (colInput) {
    colInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") submitNewCol();
      else if (e.key === "Escape") setColFormOpen(false);
    });
  }

  if ($("#libSearchInput")) {
    $("#libSearchInput").addEventListener("input", () => {
      libQuery = $("#libSearchInput").value.trim();
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(() => loadLibrary({ silent: false }), 220);
    });
  }

  const uploadBtn = $("#btnLibUpload");
  const uploadInp = $("#libUploadInput");
  if (uploadBtn && uploadInp) {
    uploadBtn.onclick = () => uploadInp.click();
    uploadInp.onchange = () => {
      if (uploadInp.files && uploadInp.files.length) {
        uploadSelectedFiles(uploadInp.files);
        uploadInp.value = "";
      }
    };
  }

  if ($("#btnLibImportCache")) {
    $("#btnLibImportCache").onclick = () => {
      const btn = $("#btnLibImportCache");
      btn.disabled = true;
      api("/api/library/import-cache", {}).then((r) => {
        btn.disabled = false;
        if (r && r.ok) {
          const cnt = typeof r.count === "number" ? r.count : (Array.isArray(r.imported) ? r.imported.length : 0);
          showToast("已导入 " + cnt + " 本已下载电子书到云书库", "ok");
          loadLibrary({ silent: false });
        } else {
          showToast((r && r.detail) || "导入失败", "bad");
        }
      });
    };
  }

  const viewLib = $("#view-library");
  if (viewLib) {
    let dragDepth = 0;
    viewLib.addEventListener("dragenter", (e) => {
      e.preventDefault();
      dragDepth += 1;
      viewLib.classList.add("is-dragover");
    });
    viewLib.addEventListener("dragover", (e) => {
      e.preventDefault();
    });
    viewLib.addEventListener("dragleave", () => {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) viewLib.classList.remove("is-dragover");
    });
    viewLib.addEventListener("drop", (e) => {
      e.preventDefault();
      dragDepth = 0;
      viewLib.classList.remove("is-dragover");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        uploadSelectedFiles(e.dataTransfer.files);
      }
    });
  }

  document.addEventListener("click", (e) => {
    if (!openMenuBookId) return;
    const target = e.target;
    if (target && target.closest && target.closest(".shelf-more-wrap")) return;
    closeAllShelfMenus();
  });

  renderReadingGoalRing();
  window.addEventListener("zweb:reading-stats", renderReadingGoalRing);
  if ($("#btnLibGoal")) {
    $("#btnLibGoal").onclick = () => {
      const cur = getTodayReadingStats();
      const idx = GOAL_PRESETS.indexOf(cur.targetMins);
      const next = GOAL_PRESETS[(idx + 1) % GOAL_PRESETS.length];
      setDailyReadingGoal(next);
      showToast("每日阅读目标已设为 " + next + " 分钟", "ok");
    };
  }
}

export function getLastLibraryPayload() {
  return lastLibPayload;
}
