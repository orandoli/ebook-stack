const P = {
  CWA: 8083, CALIBRE: 8080, KAVITA: 5000, ABS: 13378,
  SHELFMARK: 8084, LANRARAGI: 3000, GRIMMORY: 6060, E2A: 7860, ZWEB: 8090
};
const h = location.hostname || "127.0.0.1";
document.getElementById("h").textContent = h;

function esc(s) {
  return String(s).replace(/[<>&"]/g, c => ({"<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;"}[c]));
}

const ICONS = {
  CWA: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M8 7h8"/><path d="M8 11h6"/></svg>',
  ZWEB: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8"/><path d="M3.6 15h16.8"/><path d="M12 3a14 14 0 0 1 0 18"/><path d="M12 3a14 14 0 0 0 0 18"/></svg>',
  SHELFMARK: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/><path d="M8 11h6"/></svg>',
  KAVITA: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 3v18"/><path d="M13 8h4"/><path d="M13 12h4"/></svg>',
  ABS: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="13" width="4" height="7" rx="1.5"/><rect x="17" y="13" width="4" height="7" rx="1.5"/></svg>',
  CALIBRE: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a4.5 4.5 0 0 0-5.9 5.9l-5.3 5.3a1.5 1.5 0 0 0 2.1 2.1l5.3-5.3a4.5 4.5 0 0 0 5.9-5.9l-2.3 2.3-2.1-2.1z"/></svg>',
  LANRARAGI: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="8" height="7" rx="1.5"/><rect x="13" y="4" width="8" height="10" rx="1.5"/><rect x="3" y="13" width="8" height="7" rx="1.5"/><rect x="13" y="16" width="8" height="4" rx="1.5"/></svg>',
  GRIMMORY: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5a2 2 0 0 1 2-2h3v18H6a2 2 0 0 1-2-2z"/><path d="M9 3h6v18H9z"/><path d="m15 5 4-1 2 15-4 1z"/></svg>',
  E2A: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>'
};

const EXT_ARROW = '<svg class="ext-arrow" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 11 11 5"/><path d="M6.5 5H11v4.5"/></svg>';
const SUN_ICO = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>';
const MOON_ICO = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>';

const items = [
  {k:"CWA",      n:"书库 · Calibre-Web", d:"主书库，浏览/阅读/推送 Kindle，自动导入与格式转换", core:1, badge:"核心"},
  {k:"ZWEB",     n:"Z-Library 网关",     d:"直连 Z-Library：搜索框点一下就下到投递箱", core:1, badge:"核心"},
  {k:"SHELFMARK",n:"搜书 · Shelfmark",   d:"网页端多源搜书下载，直接落进投递箱自动入库", core:1, badge:"核心"},
  {k:"KAVITA",   n:"漫画小说 · Kavita",  d:"漫画/轻小说阅读服务器，多设备进度同步", core:1, badge:"核心"},
  {k:"ABS",      n:"有声书 · Audiobookshelf", d:"有声书与播客，自带 epub 阅读器", core:1, badge:"核心"},
  {k:"CALIBRE",  n:"维护 · Calibre GUI", d:"桌面版 Calibre 网页化，装插件/洗 DRM/批量转换", core:0, badge:"维护"},
  {k:"LANRARAGI",n:"漫画库 · LANraragi", d:"漫画归档与在线阅读（profile: manga）", core:0, badge:"可选"},
  {k:"GRIMMORY", n:"综合库 · Grimmory",  d:"书/漫画/有声书三合一（profile: library）", core:0, badge:"可选"},
  {k:"E2A",      n:"转有声 · ebook2audiobook", d:"电子书转有声书，50+ TTS（profile: tts）", core:0, badge:"可选"}
];

const CAT_TITLES = {
  all: "全部服务",
  core: "核心服务",
  extra: "按需与维护",
  clients: "客户端接入"
};

let activeCat = "all";
let filterQuery = "";

const g = document.getElementById("g");
const flowBanner = document.getElementById("flowBanner");
const clientPanel = document.getElementById("clientPanel");
const viewTitle = document.getElementById("viewTitle");
const matchCount = document.getElementById("matchCount");
const svcFilter = document.getElementById("svcFilter");
const btnClearFilter = document.getElementById("btnClearFilter");

function showToast(msg) {
  const wrap = document.getElementById("toastWrap");
  if (!wrap) return;
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity .18s ease";
    setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, 200);
  }, 2200);
}

function syncThemeBtn() {
  const cur = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  const ico = document.getElementById("themeIcon");
  const lbl = document.getElementById("themeLabel");
  if (ico) ico.innerHTML = cur === "light" ? MOON_ICO : SUN_ICO;
  if (lbl) lbl.textContent = cur === "light" ? "深色" : "浅色";
}

function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  const next = cur === "light" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("ebook_stack_theme", next); } catch (_) {}
  syncThemeBtn();
  showToast(next === "light" ? "已切换至暖纸浅色主题" : "已切换至暗夜书房主题");
}

function makeCard(it) {
  const url = `http://${h}:${P[it.k]}/`;
  const a = document.createElement("a");
  a.className = it.core ? "card" : "card is-extra";
  a.href = url;
  a.target = "_blank";
  a.rel = "noreferrer";
  const tagCls = it.core ? "core" : (it.badge === "维护" ? "maint" : "");
  a.innerHTML = `<div class="card-top">
      <div class="svc-icon" aria-hidden="true">${ICONS[it.k] || ""}</div>
      <span class="tag ${esc(tagCls)}">${esc(it.badge)}</span>
    </div>
    <div class="name">${esc(it.n)}</div>
    <div class="desc">${esc(it.d)}</div>
    <div class="card-foot">
      <span class="port">${esc(url)}</span>
      ${EXT_ARROW}
    </div>`;
  return a;
}

function makeSection(title, meta, list, isMaint) {
  const sec = document.createElement("section");
  sec.className = "section";
  sec.innerHTML = `<div class="sec-head">
      <h2 class="sec-title ${isMaint ? "maint" : ""}">${esc(title)}</h2>
      <span class="sec-meta">${esc(meta)}</span>
    </div>`;
  const grid = document.createElement("div");
  grid.className = "grid";
  list.forEach(it => grid.appendChild(makeCard(it)));
  sec.appendChild(grid);
  return sec;
}

function matchesFilter(it, q) {
  if (!q) return true;
  const hay = `${it.k} ${it.n} ${it.d} ${it.badge} ${P[it.k]}`.toLowerCase();
  return hay.indexOf(q) !== -1;
}

function updateNavUI() {
  const btns = document.querySelectorAll("#catNav .nav-btn");
  btns.forEach(btn => {
    btn.classList.toggle("active", btn.getAttribute("data-cat") === activeCat);
  });
  if (viewTitle) viewTitle.textContent = CAT_TITLES[activeCat] || "全部服务";
}

function render() {
  const q = filterQuery.trim().toLowerCase();
  const coreAll = items.filter(it => it.core);
  const extraAll = items.filter(it => !it.core);

  const cntAllEl = document.getElementById("cntAll");
  const cntCoreEl = document.getElementById("cntCore");
  const cntExtraEl = document.getElementById("cntExtra");
  if (cntAllEl) cntAllEl.textContent = String(items.length);
  if (cntCoreEl) cntCoreEl.textContent = String(coreAll.length);
  if (cntExtraEl) cntExtraEl.textContent = String(extraAll.length);

  document.getElementById("kout").textContent = `http://${h}:${P.CWA}/kosync`;
  document.getElementById("opdsout").textContent = `http://${h}:${P.CWA}/opds`;

  updateNavUI();
  g.innerHTML = "";

  if (activeCat === "clients" && !q) {
    flowBanner.classList.remove("hide");
    g.classList.add("hide");
    clientPanel.classList.remove("hide");
    clientPanel.classList.add("is-solo");
    matchCount.textContent = "3 项接入配置";
    return;
  }

  g.classList.remove("hide");
  clientPanel.classList.remove("is-solo");
  if (activeCat === "all" && !q) {
    flowBanner.classList.remove("hide");
    clientPanel.classList.remove("hide");
  } else if (activeCat === "all") {
    flowBanner.classList.add("hide");
    clientPanel.classList.remove("hide");
  } else {
    flowBanner.classList.add("hide");
    clientPanel.classList.add("hide");
  }

  const showCore = activeCat === "all" || activeCat === "core" || (activeCat === "clients" && !!q);
  const showExtra = activeCat === "all" || activeCat === "extra" || (activeCat === "clients" && !!q);

  const coreItems = showCore ? coreAll.filter(it => matchesFilter(it, q)) : [];
  const extraItems = showExtra ? extraAll.filter(it => matchesFilter(it, q)) : [];
  const totalMatched = coreItems.length + extraItems.length;

  matchCount.textContent = q ? `匹配 ${totalMatched} 项` : `${totalMatched} 项服务`;

  if (coreItems.length) {
    g.appendChild(makeSection("核心服务", `${coreItems.length} 项 · 默认启用`, coreItems, false));
  }
  if (extraItems.length) {
    g.appendChild(makeSection("按需 / 维护服务", `${extraItems.length} 项 · 按 Profile 或维护时启用`, extraItems, true));
  }
  if (!totalMatched) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.innerHTML = `未找到匹配「${esc(filterQuery.trim())}」的服务，试试清空关键词或切换分类。`;
    g.appendChild(empty);
  }
}

function fallbackCopy(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (_) {}
  document.body.removeChild(ta);
  return ok;
}

document.getElementById("btnTheme").addEventListener("click", toggleTheme);

document.getElementById("catNav").addEventListener("click", ev => {
  const btn = ev.target.closest(".nav-btn");
  if (!btn) return;
  activeCat = btn.getAttribute("data-cat") || "all";
  render();
});

svcFilter.addEventListener("input", () => {
  filterQuery = svcFilter.value || "";
  btnClearFilter.classList.toggle("show", filterQuery.length > 0);
  if (filterQuery.trim() && activeCat === "clients") {
    activeCat = "all";
  }
  render();
});

btnClearFilter.addEventListener("click", () => {
  svcFilter.value = "";
  filterQuery = "";
  btnClearFilter.classList.remove("show");
  svcFilter.focus();
  render();
});

document.addEventListener("keydown", ev => {
  if (ev.key === "/" && document.activeElement !== svcFilter && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
    ev.preventDefault();
    svcFilter.focus();
  } else if (ev.key === "Escape" && document.activeElement === svcFilter && svcFilter.value) {
    svcFilter.value = "";
    filterQuery = "";
    btnClearFilter.classList.remove("show");
    render();
  }
});

document.addEventListener("click", ev => {
  const btn = ev.target.closest(".copy-btn");
  if (!btn) return;
  const el = document.getElementById(btn.getAttribute("data-copy-target"));
  const text = el ? el.textContent.trim() : "";
  if (!text) return;
  const copyLabel = btn.getAttribute("data-copy-label") || "内容";
  const markCopied = () => {
    btn.textContent = "已复制";
    btn.classList.add("copied");
    showToast(`已复制${copyLabel}`);
    clearTimeout(btn._t);
    btn._t = setTimeout(() => {
      btn.textContent = "复制";
      btn.classList.remove("copied");
    }, 1600);
  };
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    navigator.clipboard.writeText(text).then(markCopied).catch(() => {
      if (fallbackCopy(text)) markCopied();
    });
  } else if (fallbackCopy(text)) {
    markCopied();
  }
});

syncThemeBtn();

const uiUpdateBanner = document.getElementById("uiUpdateBanner");
const updBannerTitle = document.getElementById("updBannerTitle");
const updBannerDesc = document.getElementById("updBannerDesc");
const btnBannerApply = document.getElementById("btnBannerApply");
const btnBannerDismiss = document.getElementById("btnBannerDismiss");
const btnCheckUpdate = document.getElementById("btnCheckUpdate");
const checkUpdIco = document.getElementById("checkUpdIco");
const checkUpdLabel = document.getElementById("checkUpdLabel");

let bootSha = null;
let dismissedLocalSha = "";
let dismissedRemoteVer = "";
let updBannerMode = "";
let updBannerKey = "";
let updApplying = false;

function hardReloadUi() {
  try {
    const u = new URL(location.href);
    u.searchParams.set("_ui", String(Date.now()));
    location.replace(u.toString());
  } catch (_) {
    location.reload();
  }
}

function hideUiUpdateBanner() {
  if (uiUpdateBanner) uiUpdateBanner.classList.add("hide");
}

function showLocalReloadBanner(localSha) {
  if (!uiUpdateBanner) return;
  updBannerMode = "reload";
  updBannerKey = localSha;
  if (updBannerTitle) updBannerTitle.textContent = `本地门户页已更新（${localSha}）`;
  if (updBannerDesc) {
    updBannerDesc.textContent = `检测到门户静态页面已在服务端落盘更新（当前加载指纹 ${bootSha}），点击右侧「立即刷新」即可应用最新界面。`;
  }
  if (btnBannerApply) {
    btnBannerApply.disabled = false;
    btnBannerApply.textContent = "立即刷新";
  }
  uiUpdateBanner.classList.remove("hide");
}

function showRemoteUpdateBanner(cached) {
  if (!uiUpdateBanner || !cached) return;
  const ver = cached.remoteVersion ? String(cached.remoteVersion) : "新版本";
  const targets = Array.isArray(cached.changedTargets) && cached.changedTargets.length
    ? cached.changedTargets.map(t => (t === "zweb" ? "Z-Library 网关" : t === "landing" ? "书库门户" : String(t))).join("、")
    : "";
  const notes = cached.notes ? String(cached.notes).trim() : "";
  const parts = [];
  if (targets) parts.push(`涉及：${targets}`);
  if (notes) parts.push(notes);
  updBannerMode = "apply";
  updBannerKey = ver;
  if (updBannerTitle) updBannerTitle.textContent = `发现网页新版本 ${ver}`;
  if (updBannerDesc) {
    updBannerDesc.textContent = parts.length ? parts.join(" · ") : "远端已有可用更新，点击「一键更新」即可自动下载并替换。";
  }
  if (btnBannerApply) {
    btnBannerApply.disabled = updApplying;
    btnBannerApply.textContent = updApplying ? "更新中…" : "一键更新";
  }
  uiUpdateBanner.classList.remove("hide");
}

function handleUiUpdatePayload(d, forceShow) {
  if (!d || typeof d !== "object") return "none";
  const local = d.local;
  const cached = d.cached;
  const localSha = local && local.landing && local.landing.shortSha ? String(local.landing.shortSha) : "";
  if (bootSha === null) {
    bootSha = local && local.landing && local.landing.shortSha ? String(local.landing.shortSha) : "";
  }
  if (localSha && bootSha && localSha !== bootSha) {
    if (forceShow) dismissedLocalSha = "";
    if (dismissedLocalSha !== localSha) showLocalReloadBanner(localSha);
    return "reload";
  }
  if (cached && cached.hasUpdate === true) {
    const ver = cached.remoteVersion ? String(cached.remoteVersion) : "新版本";
    if (forceShow) dismissedRemoteVer = "";
    if (dismissedRemoteVer !== ver) showRemoteUpdateBanner(cached);
    return "update";
  }
  if (updBannerMode === "apply") hideUiUpdateBanner();
  return "latest";
}

function pollUiUpdateStatus() {
  fetch("/api/ui-update/status", { cache: "no-store" })
    .then(r => (r.ok ? r.json() : null))
    .then(d => { if (d) handleUiUpdatePayload(d, false); })
    .catch(() => {});
}

function setCheckUpdLoading(loading) {
  if (btnCheckUpdate) btnCheckUpdate.disabled = !!loading;
  if (checkUpdIco) checkUpdIco.classList.toggle("upd-spin", !!loading);
  if (checkUpdLabel) checkUpdLabel.textContent = loading ? "检查中…" : "检查更新";
}

function isUpdSourceUnconfigured(cfg) {
  return !cfg || (!cfg.githubRepo && !cfg.manifestUrl && !cfg.zwebUrl && !cfg.landingUrl);
}

if (btnBannerDismiss) {
  btnBannerDismiss.addEventListener("click", () => {
    if (updBannerMode === "reload") dismissedLocalSha = updBannerKey;
    else if (updBannerMode === "apply") dismissedRemoteVer = updBannerKey;
    hideUiUpdateBanner();
  });
}

if (btnBannerApply) {
  btnBannerApply.addEventListener("click", () => {
    if (updBannerMode === "reload") {
      hardReloadUi();
      return;
    }
    if (updApplying) return;
    updApplying = true;
    btnBannerApply.disabled = true;
    btnBannerApply.textContent = "更新中…";
    fetch("/api/ui-update/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}"
    })
      .then(async r => {
        const d = await r.json().catch(() => ({}));
        if (!r.ok) {
          throw new Error((d && (d.detail || d.error)) || `HTTP ${r.status}`);
        }
        return d;
      })
      .then(() => {
        showToast("页面更新成功，正在刷新…");
        setTimeout(hardReloadUi, 450);
      })
      .catch(err => {
        updApplying = false;
        btnBannerApply.disabled = false;
        btnBannerApply.textContent = "一键更新";
        showToast(`更新失败：${err && err.message ? err.message : "请稍后重试"}`);
      });
  });
}

if (btnCheckUpdate) {
  btnCheckUpdate.addEventListener("click", () => {
    setCheckUpdLoading(true);
    fetch("/api/ui-update/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}"
    })
      .then(async r => {
        const d = await r.json().catch(() => ({}));
        if (!r.ok) {
          const st = await fetch("/api/ui-update/status", { cache: "no-store" })
            .then(sr => (sr.ok ? sr.json() : null))
            .catch(() => null);
          if (st && isUpdSourceUnconfigured(st.config)) {
            showToast("请先在 Z-Library 网关 (:8090) -> 网络与诊断 中配置更新源");
            return;
          }
          const msg = (d && (d.detail || d.error)) || `HTTP ${r.status}`;
          showToast(`检查更新失败：${msg}`);
          return;
        }
        const config = d && d.config ? d.config : null;
        if (config && !config.githubRepo && !config.manifestUrl && !config.zwebUrl && !config.landingUrl) {
          showToast("请先在 Z-Library 网关 (:8090) -> 网络与诊断 中配置更新源");
          return;
        }
        const state = handleUiUpdatePayload(d, true);
        if (state === "reload") {
          showToast("检测到本地门户页已更新，可点击立即刷新");
        } else if (state === "update") {
          const ver = d.cached && d.cached.remoteVersion ? ` ${d.cached.remoteVersion}` : "";
          showToast(`发现网页新版本${ver}`);
        } else if (d && d.cached && d.cached.error) {
          showToast(`检查更新失败：${d.cached.error}`);
        } else {
          showToast("当前已是最新版本");
        }
      })
      .catch(() => {
        showToast("暂无法连接更新服务，请确认 Z-Library 网关 (:8090) 运行正常");
      })
      .finally(() => {
        setCheckUpdLoading(false);
      });
  });
}

fetch("/ports.json")
  .then(r => (r.ok ? r.json() : null))
  .then(d => { if (d && typeof d === "object") Object.assign(P, d); })
  .catch(() => {})
  .finally(render);

pollUiUpdateStatus();
setInterval(pollUiUpdateStatus, 60000);
