import { $, api, appState, esc, showToast, openDialogFocus, closeDialogFocus } from "./api.js";
import { initAuth, loadAdminUsers, refreshAuthState } from "./auth.js";
import { initSearchDl, pollJobs, syncRecentQueriesFromAccount, clearRecentQueriesUi } from "./search-dl.js";
import { initPool, loadPool, loadPoolPolicy, pollPoolLogs, updateQuotaSummary } from "./pool.js";
import { initNetwork, loadProxies } from "./network.js";
import { initUiUpdate, refreshUiUpdateStatus } from "./ui-update.js";

const DRAWER_TABS = ["pool", "policy", "update", "users"];
const CHANNEL_NAME = "ebook_stack_library";
let commonBooted = false;
let adminBooted = false;
let libBroadcastCh = null;

function applyTheme(t, suppressTransition) {
  const next = t === "light" ? "light" : "dark";
  const root = document.documentElement;
  if (suppressTransition) {
    root.classList.add("theme-switching");
  }
  root.setAttribute("data-theme", next);
  const metaTc = $("#metaThemeColor");
  if (metaTc) metaTc.setAttribute("content", next === "light" ? "#f2f2f5" : "#111214");
  try { localStorage.setItem("ebook_stack_theme", next); } catch (_) { }
  const btn = $("#btnTheme");
  if (btn) {
    btn.textContent = next === "light" ? "暗色" : "浅色";
    btn.title = next === "light" ? "切换到暗色主题" : "切换到浅色主题";
    btn.setAttribute("aria-pressed", String(next === "light"));
  }
  if (suppressTransition) {
    void root.offsetHeight;
    requestAnimationFrame(() => {
      root.classList.remove("theme-switching");
    });
  }
}

function broadcastLibraryUpdate() {
  if (!libBroadcastCh) return;
  try {
    libBroadcastCh.postMessage({ type: "library-updated", source: "admin", ts: Date.now() });
  } catch (_) { }
}

function refreshLibraryBadge() {
  return api("/api/library?sort=recent").then((res) => {
    if (!res || !res.ok || !res.counts) return;
    const total = Number(res.counts.all || 0);
    const badge = $("#navLibraryBadge");
    if (badge) {
      badge.textContent = String(total);
      badge.classList.toggle("hide", total <= 0);
    }
  });
}

function loadAdminSources() {
  const list = $("#sourcesAdminList");
  if (!list) return Promise.resolve();
  return api("/api/admin/sources").then((res) => {
    if (!res || !res.ok || !Array.isArray(res.sources)) {
      list.innerHTML = '<div class="small">未能读取书源列表</div>';
      return;
    }
    list.innerHTML = res.sources.map((s) => {
      const stats = s.stats
        ? (" · 账号池 " + Number(s.stats.withSession || 0) + "/" + Number(s.stats.enabled || 0))
        : "";
      const healthBadge = s.healthy
        ? '<span class="pill ok" style="margin-left:6px">就绪</span>'
        : '<span class="pill" style="margin-left:6px">未就绪</span>';
      const disabledAttr = s.canDisable ? "" : " disabled";
      return '<div class="upd-setting-row">' +
        '<div>' +
          '<div class="upd-row-title">' + esc(s.name) + healthBadge + "</div>" +
          '<div class="upd-row-desc">' + esc(s.description || "") + esc(stats) + "</div>" +
        "</div>" +
        '<label class="switch" aria-label="开关书源 ' + esc(s.name) + '">' +
          '<input type="checkbox" data-admin-source="' + esc(s.id) + '"' + (s.enabled ? " checked" : "") + disabledAttr + ">" +
          '<span class="switch-slider"></span>' +
        "</label>" +
      "</div>";
    }).join("");

    list.querySelectorAll("input[data-admin-source]").forEach((chk) => {
      chk.onchange = () => {
        const sid = chk.getAttribute("data-admin-source");
        const enabled = !!chk.checked;
        chk.disabled = true;
        api("/api/admin/sources", { id: sid, enabled }).then((r) => {
          chk.disabled = false;
          if (r && r.ok) {
            showToast("书源状态已更新，/books 阅读端立即生效", "ok");
          } else {
            chk.checked = !enabled;
            showToast((r && r.detail) || "更新书源状态失败", "bad");
          }
        }).catch(() => {
          chk.disabled = false;
          chk.checked = !enabled;
        });
      };
    });
  });
}

export function setMainView(viewName) {
  if (viewName === "library") {
    window.location.href = "/books";
    return;
  }
  appState.activeView = "search";
}

export function switchDrawerTab(tabName) {
  if (!appState.currentUser || appState.currentUser.role !== "admin") return;
  const next = DRAWER_TABS.includes(tabName) ? tabName : "pool";
  document.querySelectorAll(".drawer-tab[data-drawer-tab]").forEach((btn) => {
    const active = btn.getAttribute("data-drawer-tab") === next;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  const paneMap = {
    pool: $("#drawerPanePool"),
    policy: $("#drawerPanePolicy"),
    update: $("#drawerPaneUpdate"),
    users: $("#drawerPaneUsers"),
  };
  Object.keys(paneMap).forEach((key) => {
    if (paneMap[key]) paneMap[key].classList.toggle("hide", key !== next);
  });
  if (next === "policy") {
    loadAdminSources();
  } else if (next === "update") {
    refreshUiUpdateStatus();
  } else if (next === "users") {
    loadAdminUsers();
  }
  const body = $("#adminDrawerBody");
  if (body) body.scrollTop = 0;
}

export function openAdminDrawer(tabName) {
  if (!appState.currentUser || appState.currentUser.role !== "admin") return;
  const bd = $("#adminDrawerBackdrop");
  const panel = $("#adminDrawer");
  if (!bd || !panel) return;
  const wasClosed = bd.classList.contains("hide");
  bd.classList.remove("hide");
  document.body.style.overflow = "hidden";
  if ($("#btnOpenAdmin")) $("#btnOpenAdmin").setAttribute("aria-expanded", "true");
  switchDrawerTab(tabName || "pool");
  loadPool();
  loadPoolPolicy();
  loadProxies();
  loadAdminSources();
  pollPoolLogs(true);
  if (tabName === "users") loadAdminUsers();
  if (wasClosed) {
    openDialogFocus(panel, $("#btnCloseAdmin"));
  }
}

export function closeAdminDrawer() {
  const bd = $("#adminDrawerBackdrop");
  const panel = $("#adminDrawer");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  document.body.style.overflow = "";
  if ($("#btnOpenAdmin")) $("#btnOpenAdmin").setAttribute("aria-expanded", "false");
  closeDialogFocus(panel);
}

export function switchView(name) {
  if (name === "library") {
    closeAdminDrawer();
    setMainView("library");
  } else if (name === "pool") {
    openAdminDrawer("pool");
  } else if (name === "network" || name === "policy") {
    openAdminDrawer("policy");
  } else if (name === "update") {
    openAdminDrawer("update");
  } else if (name === "users") {
    openAdminDrawer("users");
  } else {
    closeAdminDrawer();
    setMainView("search");
  }
}

export function refreshStatus() {
  return api("/api/status").then((s) => {
    if (!s) return;
    appState.lastStatus = s;
    const stEl = $("#state");
    if (stEl) {
      if (s.pool && s.pool.total > 0) {
        const ws = s.pool.withSession || 0;
        const en = s.pool.enabled || 0;
        stEl.innerHTML = '<span class="dot' + (ws > 0 ? " ok" : "") + '"></span><span>账号池 ' +
          ws + "/" + en + "</span>";
      } else {
        stEl.innerHTML = s.loggedIn
          ? '<span class="dot ok"></span><span>单账号在线</span>'
          : '<span class="dot"></span><span>账号池为空</span>';
      }
    }
    updateQuotaSummary();
  });
}

function initTransferPopover() {
  const btn = $("#btnToggleTransfer");
  const pop = $("#transferPopover");
  const closeBtn = $("#btnCloseTransfer");
  if (!btn || !pop) return;
  const setOpen = (open, restoreFocus) => {
    pop.classList.toggle("hide", !open);
    btn.setAttribute("aria-expanded", String(!!open));
    if (open) {
      pollJobs({ includeFiles: true });
      if (closeBtn) requestAnimationFrame(() => closeBtn.focus());
    } else if (restoreFocus) {
      btn.focus();
    }
  };
  btn.onclick = (e) => {
    e.stopPropagation();
    setOpen(pop.classList.contains("hide"), false);
  };
  if (closeBtn) closeBtn.onclick = () => setOpen(false, true);
  document.addEventListener("click", (e) => {
    if (pop.classList.contains("hide")) return;
    const path = typeof e.composedPath === "function" ? e.composedPath() : [];
    if (!pop.contains(e.target) && !path.includes(pop) && !btn.contains(e.target) && !path.includes(btn)) {
      setOpen(false, false);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !pop.classList.contains("hide")) {
      setOpen(false, true);
    }
  });
}

function initTransferTabs() {
  const tabJobs = $("#tabRailJobs");
  const tabFiles = $("#tabRailFiles");
  const paneJobs = $("#paneRailJobs");
  const paneFiles = $("#paneRailFiles");
  if (!tabJobs || !tabFiles || !paneJobs || !paneFiles) return;

  function setTab(which) {
    const isJobs = which !== "files";
    tabJobs.classList.toggle("active", isJobs);
    tabFiles.classList.toggle("active", !isJobs);
    tabJobs.setAttribute("aria-selected", String(isJobs));
    tabFiles.setAttribute("aria-selected", String(!isJobs));
    paneJobs.classList.toggle("hide", !isJobs);
    paneFiles.classList.toggle("hide", isJobs);
  }
  tabJobs.onclick = () => setTab("jobs");
  tabFiles.onclick = () => setTab("files");
  [tabJobs, tabFiles].forEach((tab) => {
    tab.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        const next = tab === tabJobs ? tabFiles : tabJobs;
        setTab(next === tabJobs ? "jobs" : "files");
        next.focus();
      }
    });
  });
}

function initDrawerTabs() {
  const tabs = Array.from(document.querySelectorAll(".drawer-tab[data-drawer-tab]"));
  tabs.forEach((btn, idx) => {
    btn.onclick = () => switchDrawerTab(btn.getAttribute("data-drawer-tab"));
    btn.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      const nextIdx = (idx + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      const nextBtn = tabs[nextIdx];
      switchDrawerTab(nextBtn.getAttribute("data-drawer-tab"));
      nextBtn.focus();
    });
  });
}

function bootAuthenticatedApp() {
  const user = appState.currentUser;
  if (!user) return;
  const isAdmin = user.role === "admin";

  // Preserve legacy admin deep links; members stay on the workbench.
  const h = location.hash || "";
  if (isAdmin && (h.startsWith("#read/") || h === "#library")) {
    window.location.replace("/books" + h);
    return;
  }

  document.title = "Z-Library 工作台";
  if ($("#brandTitle")) $("#brandTitle").textContent = "Z-Library 工作台";
  if ($("#brandHome")) $("#brandHome").setAttribute("aria-label", "Z-Library 工作台，返回搜索首页");

  const adminBtn = $("#btnOpenAdmin");
  const statusPill = $("#glassStatusPill");
  if (adminBtn) adminBtn.classList.toggle("hide", !isAdmin);
  if ($("#quotaStageWrap")) $("#quotaStageWrap").classList.toggle("hide", !isAdmin);
  if (statusPill) statusPill.classList.toggle("hide", !isAdmin);

  if (!commonBooted) {
    commonBooted = true;
    initTransferPopover();
    initTransferTabs();
    initSearchDl({
      onLibraryIngested: () => {
        refreshLibraryBadge();
        broadcastLibraryUpdate();
      },
    });
    if (statusPill) statusPill.onclick = () => openAdminDrawer("pool");
    if (typeof BroadcastChannel !== "undefined") {
      try {
        libBroadcastCh = new BroadcastChannel(CHANNEL_NAME);
        libBroadcastCh.onmessage = (ev) => {
          const data = ev && ev.data;
          if (!data) return;
          if (data.type === "library-updated" && appState.currentUser) {
            refreshLibraryBadge();
          } else if (data.type === "auth-changed") {
            const prevUser = appState.currentUser;
            refreshAuthState().then((me) => {
              if (!me || !me.authenticated || !me.user) {
                window.location.replace("/");
              } else if (!prevUser || me.user.id !== prevUser.id || me.user.role !== prevUser.role) {
                window.location.reload();
              }
            });
          }
        };
      } catch (_) { }
    }
  }

  if (isAdmin && !adminBooted) {
    adminBooted = true;
    initPool({ refreshStatus });
    initNetwork({ loadPool, refreshStatus });
    initUiUpdate();
  }

  if (isAdmin) {
    loadPool().then(() => {
      const accs = (appState.lastPool && appState.lastPool.accounts) || [];
      if (!accs.length) refreshStatus();
    });
    refreshUiUpdateStatus();
  } else {
    refreshStatus();
  }
  pollJobs({ includeFiles: false });
  refreshLibraryBadge();
  syncRecentQueriesFromAccount();
  api("/api/app/latest").then((release) => {
    const link = $("#topApkDownloadLink");
    if (!link || !appState.currentUser || appState.currentUser.id !== user.id) return;
    const available = !!(release && release.available);
    if (available) link.setAttribute("href", "/api/app/download");
    link.classList.toggle("hide", !available);
  });
}

async function bootstrap() {
  applyTheme(document.documentElement.getAttribute("data-theme") || "dark", false);
  if ($("#btnTheme")) {
    $("#btnTheme").onclick = () => {
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      applyTheme(cur === "light" ? "dark" : "light", true);
    };
  }

  if ($("#btnOpenAdmin")) $("#btnOpenAdmin").onclick = () => openAdminDrawer("pool");
  if ($("#btnCloseAdmin")) $("#btnCloseAdmin").onclick = closeAdminDrawer;
  if ($("#adminDrawerBackdrop")) {
    $("#adminDrawerBackdrop").onclick = (e) => {
      if (e.target === $("#adminDrawerBackdrop")) closeAdminDrawer();
    };
  }
  initDrawerTabs();

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if ($("#readerOverlay") && !$("#readerOverlay").classList.contains("hide")) return;
    if ($("#authOverlay") && !$("#authOverlay").classList.contains("hide")) return;
    if ($("#pwdModalBackdrop") && !$("#pwdModalBackdrop").classList.contains("hide")) return;
    if ($("#updateModalBackdrop") && !$("#updateModalBackdrop").classList.contains("hide")) return;
    if ($("#loginBackdrop") && !$("#loginBackdrop").classList.contains("hide")) return;
    if ($("#adminDrawerBackdrop") && !$("#adminDrawerBackdrop").classList.contains("hide")) {
      closeAdminDrawer();
    }
  });

  const me = await initAuth({
    portal: "unified",
    onAuthenticated: bootAuthenticatedApp,
    onLoggedOut: () => {
      closeAdminDrawer();
      if ($("#topApkDownloadLink")) $("#topApkDownloadLink").classList.add("hide");
      appState.lastPool = null;
      appState.lastDomains = null;
      appState.lastProxies = null;
      appState.lastStatus = null;
      document.title = "云书房";
      if ($("#brandTitle")) $("#brandTitle").textContent = "云书房";
      if ($("#brandHome")) $("#brandHome").setAttribute("aria-label", "云书房，返回首页");
      clearRecentQueriesUi();
    },
    onOpenUsersTab: () => openAdminDrawer("users"),
  });
  if (me && me.authenticated) bootAuthenticatedApp();
}

bootstrap();
