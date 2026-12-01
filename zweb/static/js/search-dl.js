import { $, api, esc, fmt, showToast } from "./api.js";

let lastResults = [];
let currentPage = 1;
let lastQuery = "";
let selectedExt = "";
const RECENT_KEY = "ebook_zweb_recent_q";
const autoSaveJobs = {};
const triggeredSaveJobs = {};
const jobButtonMap = {};

function loadRecentQueries() {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.filter((x) => typeof x === "string" && x.trim()).slice(0, 8) : [];
  } catch (_) {
    return [];
  }
}

function saveRecentQuery(q) {
  const clean = String(q || "").trim();
  if (!clean) return;
  const next = [clean].concat(loadRecentQueries().filter((x) => x !== clean)).slice(0, 8);
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(next)); } catch (_) { }
  renderRecentQueries();
}

function renderRecentQueries() {
  const row = $("#recentRow");
  if (!row) return;
  const list = loadRecentQueries();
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
      doSearch(1);
    };
  });
  const clr = $("#btnClearRecent");
  if (clr) {
    clr.onclick = () => {
      try { localStorage.removeItem(RECENT_KEY); } catch (_) { }
      renderRecentQueries();
    };
  }
}

export function syncExtChips(val) {
  const v = String(val || "").toLowerCase();
  selectedExt = v;
  document.querySelectorAll("#extChips .chip").forEach((c) => {
    c.classList.toggle("active", (c.getAttribute("data-ext") || "") === v);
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

function dl(i, btnEl, mode) {
  const b = lastResults[i];
  const id = b && (b.id || b.Id);
  if (!id) return;
  const dlMode = mode || "ingest";
  const origText = btnEl ? btnEl.textContent : "";
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "排队中…";
  }
  api("/api/download", { id, mode: dlMode }).then((r) => {
    if (!r || !r.job) {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origText || (dlMode === "ingest" ? "仅入库" : "⬇ 下载到本机");
      }
      showToast((r && (r.detail || r.error)) || "提交下载失败", "bad");
      return;
    }
    if (btnEl) {
      if (dlMode === "local" || dlMode === "both") {
        jobButtonMap[r.job] = btnEl;
        btnEl.disabled = true;
        btnEl.textContent = "服务器拉取中…";
      } else {
        btnEl.disabled = false;
        btnEl.textContent = "已入库队列";
      }
    }
    if (dlMode === "local" || dlMode === "both") {
      autoSaveJobs[r.job] = true;
      showToast("已开始拉取：" + (b.title || b.name || id) + "，完成后自动保存", "ok");
      setTimeout(pollJobs, 1200);
    } else {
      showToast("已加入投递箱入库队列：" + (b.title || b.name || id), "ok");
    }
    pollJobs();
  }).catch(() => {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = origText || (dlMode === "ingest" ? "仅入库" : "下载到本机");
    }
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
    const cardBtn = jobButtonMap[jobId];
    if (cardBtn) {
      cardBtn.disabled = false;
      cardBtn.textContent = "⬇ 下载到本机";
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
  const ext = selectedExt ? [selectedExt] : [];
  api("/api/search", { query: q, ext, page: currentPage, count: 20 }).then((d) => {
    $("#btnSearch").disabled = false;
    if (!d) {
      $("#resultsMeta").textContent = "请求失败或未通过认证";
      $("#results").innerHTML = '<div class="empty-box">请求失败或未通过认证。</div>';
      updatePager(0);
      return;
    }
    if (!d.ok) {
      $("#resultsMeta").textContent = "检索返回异常";
      $("#results").innerHTML = '<div class="empty-box">没解析出结果，原始输出：<pre>' +
        esc(d.raw || d.detail || "") + "</pre></div>";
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
      (d.total ? "（总计约 " + d.total + " 条）" : "") +
      (d.account ? " · 由账号 " + d.account + " 返回" : "");
    $("#results").innerHTML = lastResults.map((b, i) => {
      const title = b.title || b.name || "(无题)";
      const author = b.author || (b.authors || []).join(", ") || "未知作者";
      const year = b.year || b.publishYear || "";
      const pub = b.publisher || "";
      const isbn = b.isbn || "";
      const lang = b.language || "";
      const ext2 = String(b.extension || b.format || "").replace(".", "").toUpperCase();
      const fmtKey = ext2.toLowerCase();
      const fmtCls = (fmtKey === "epub" || fmtKey === "pdf" || fmtKey === "txt" || fmtKey === "mobi" || fmtKey === "azw3")
        ? ("fmt-" + fmtKey)
        : "";
      const size = typeof b.size === "string" ? b.size : (b.size ? fmt(b.size) : "—");
      const metaParts = [];
      if (size && size !== "—") metaParts.push(size);
      if (year) metaParts.push(String(year));
      if (pub) metaParts.push(pub);
      if (lang) metaParts.push(lang);
      if (isbn) metaParts.push("ISBN " + isbn);
      const coverUrl = String(b.cover || b.coverUrl || "").trim();
      const thumbHtml = (coverUrl && /^https?:\/\//i.test(coverUrl))
        ? '<div class="book-cover-wrap">' +
            '<img class="book-cover" src="/api/cover?url=' + encodeURIComponent(coverUrl) + '" alt="" loading="lazy">' +
            '<div class="fmt-badge ' + fmtCls + ' book-cover-fb hide">' + esc(ext2 || "FILE") + '</div>' +
            '<span class="cover-ext ' + fmtCls + '">' + esc(ext2 || "FILE") + '</span>' +
          '</div>'
        : '<div class="fmt-badge ' + fmtCls + '">' + esc(ext2 || "FILE") + '</div>';
      return '<article class="book-card">' +
        thumbHtml +
        '<div class="book-body">' +
          '<div class="book-info">' +
            '<div class="book-title">' + esc(title) + '</div>' +
            '<div class="book-author">' + esc(author) + '</div>' +
            (metaParts.length ? '<div class="book-meta">' + metaParts.map((m) => '<span>' + esc(m) + '</span>').join("") + '</div>' : '') +
          '</div>' +
          '<div class="book-actions">' +
            '<button type="button" class="btn-sm" data-dl-local="' + i + '">⬇ 下载到本机</button>' +
            '<button type="button" class="ghost btn-sm" data-i="' + i + '">仅入库</button>' +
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
      btn.onclick = () => {
        const mode = ($("#chkAlsoIngest") && $("#chkAlsoIngest").checked) ? "both" : "local";
        dl(Number(btn.getAttribute("data-dl-local")), btn, mode);
      };
    });
    document.querySelectorAll("#results button[data-i]").forEach((btn) => {
      btn.onclick = () => { dl(Number(btn.getAttribute("data-i")), btn, "ingest"); };
    });
    updatePager(lastResults.length, d.total);
  }).catch((err) => {
    $("#btnSearch").disabled = false;
    $("#resultsMeta").textContent = "网络错误";
    $("#results").innerHTML = '<div class="empty-box">网络错误：' +
      esc((err && err.message) || err || "请检查连接") + "</div>";
    updatePager(0);
  });
}

export function pollJobs() {
  api("/api/jobs").then((d) => {
    if (!d) return;
    const jobs = d.jobs || [];
    const active = jobs.filter((j) => j.status === "queued" || j.status === "running").length;
    if ($("#navJobsBadge")) $("#navJobsBadge").textContent = String(active || jobs.length);
    if ($("#mobJobsBadge")) $("#mobJobsBadge").textContent = String(active || jobs.length);
    if ($("#jobsCountPill")) $("#jobsCountPill").textContent = String(jobs.length);
    jobs.forEach((j) => {
      if (j.status === "done" && j.downloadUrl && autoSaveJobs[j.id] && !triggeredSaveJobs[j.id]) {
        triggeredSaveJobs[j.id] = true;
        delete autoSaveJobs[j.id];
        const cardBtn = jobButtonMap[j.id];
        if (cardBtn) {
          cardBtn.disabled = false;
          cardBtn.textContent = "⬇ 保存文件";
          cardBtn.onclick = () => triggerBrowserSave(j.downloadUrl, j.fileName || "");
          delete jobButtonMap[j.id];
        }
        triggerBrowserSave(j.downloadUrl, j.fileName || "");
        showToast("已就绪，正保存到本机（如手机未弹出可再点「保存文件」或顶栏「传输」）", "ok");
      } else if (j.status === "error" || j.status === "cancelled") {
        if (autoSaveJobs[j.id]) delete autoSaveJobs[j.id];
        const cardBtn = jobButtonMap[j.id];
        if (cardBtn) {
          cardBtn.disabled = false;
          cardBtn.textContent = "⬇ 下载到本机";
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
        const modeTag = j.mode === "both" ? "本机+入库" : (j.mode === "local" ? "本机" : "");
        let extra = "";
        if (j.fileName || j.path) {
          extra = '<div class="hint">' + esc(j.fileName || j.path) +
            (j.size ? ' · <span class="num">' + fmt(j.size) + "</span>" : "") +
            (modeTag ? " · " + esc(modeTag) : "") + "</div>";
        }
        if (j.status === "queued" || j.status === "running") {
          extra += '<div style="margin-top:5px"><button type="button" class="ghost btn-sm" data-cancel-job="' +
            esc(j.id) + '">取消</button></div>';
        }
        if (j.status === "done" && j.downloadUrl) {
          extra += '<div style="margin-top:5px"><a class="btn-link" href="' + esc(j.downloadUrl) +
            '" download="' + esc(j.fileName || "") + '">保存文件</a></div>';
        }
        if (j.error) extra += "<pre>" + esc(j.error) + "</pre>";
        return '<tr><td style="width:74px"><span class="pill ' + cls + '">' + esc(label) +
          '</span></td><td><div class="mono" style="font-size:12px">' + esc(j.ref) + "</div>" + extra + "</td></tr>";
      }).join("");
      document.querySelectorAll("#jobs button[data-cancel-job]").forEach((btn) => {
        btn.onclick = () => {
          cancelJob(btn.getAttribute("data-cancel-job"), btn);
        };
      });
    }
  });

  Promise.all([
    api("/api/local-files").catch(() => null),
    api("/api/files").catch(() => null),
  ]).then((pair) => {
    const lf = (pair[0] && pair[0].files)
      ? pair[0].files.map((x) => ({ name: x.name, size: x.size, url: x.url, kind: "local" }))
      : [];
    const inf = (pair[1] && pair[1].files)
      ? pair[1].files.map((x) => ({ name: x.name, size: x.size, url: x.url, kind: "ingest" }))
      : [];
    const all = lf.concat(inf);
    if ($("#filesCountPill")) $("#filesCountPill").textContent = String(all.length);
    if (!all.length) {
      $("#files").innerHTML = '<tr><td class="rail-empty">暂无已下载文件</td></tr>';
      return;
    }
    $("#files").innerHTML = all.map((x) => {
      const badge = x.kind === "local"
        ? '<span class="pill ok" style="margin-right:6px">本机可下</span>'
        : '<span class="pill run" style="margin-right:6px">待入库</span>';
      const dlBtn = x.url
        ? '<a class="btn-link ' + (x.kind === "local" ? "" : "ghost") + '" href="' + esc(x.url) +
          '" download="' + esc(x.name) + '">保存</a>'
        : "";
      const rmBtn = x.kind === "local"
        ? ' <button type="button" class="ghost btn-sm" data-rm-local="' + esc(x.name) + '" title="删除缓存">×</button>'
        : "";
      return '<tr><td class="small" style="word-break:break-all">' + badge + esc(x.name) +
        ' <span class="hint num">(' + fmt(x.size) + ')</span></td>' +
        '<td class="act" style="white-space:nowrap">' + dlBtn + rmBtn + "</td></tr>";
    }).join("");
    document.querySelectorAll("#files button[data-rm-local]").forEach((b) => {
      b.onclick = () => {
        const nm = b.getAttribute("data-rm-local");
        api("/api/local-files/remove", { name: nm }).then(() => {
          showToast("已删除缓存：" + nm, "warn");
          pollJobs();
        });
      };
    });
  });
}

export function initSearchDl() {
  renderRecentQueries();

  document.querySelectorAll("#extChips .chip").forEach((c) => {
    c.onclick = () => {
      const v = c.getAttribute("data-ext") || "";
      syncExtChips(v);
      if ($("#q").value.trim()) doSearch(1);
    };
  });

  $("#btnSearch").onclick = () => { doSearch(1); };
  $("#q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") doSearch(1);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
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

  const chk = $("#chkAlsoIngest");
  if (chk) {
    try {
      chk.checked = localStorage.getItem("ebook_zweb_also_ingest") === "1";
    } catch (_) { }
    chk.onchange = () => {
      try { localStorage.setItem("ebook_zweb_also_ingest", chk.checked ? "1" : "0"); } catch (_) { }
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
    doSearch(p0);
  }
}
