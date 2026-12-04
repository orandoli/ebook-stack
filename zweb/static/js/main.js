import { $, api, appState, esc, showToast, openDialogFocus, closeDialogFocus } from "./api.js";
import { initAuth, loadAdminUsers, refreshAuthState } from "./auth.js";
import { initSearchDl, pollJobs, syncRecentQueriesFromAccount, clearRecentQueriesUi } from "./search-dl.js";
import { initPool, loadPool, loadPoolPolicy, pollPoolLogs, updateQuotaSummary } from "./pool.js";
import { initNetwork, loadProxies } from "./network.js";
import { initUiUpdate, refreshUiUpdateStatus } from "./ui-update.js";

const DRAWER_TABS = ["pool", "policy", "update", "users"];
const CHANNEL_NAME = "ebook_stack_library";
let appBooted = false;
let mobileFullscreenInitialized = false;
let libBroadcastCh = null;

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

export function enterMobileFullscreen() {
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

export function exitMobileFullscreen() {
  if (!isFullscreenActive()) return;
  const ex = document.exitFullscreen || document.webkitExitFullscreen;
  if (typeof ex !== "function") return;
  try {
    const res = ex.call(document);
    if (res && typeof res.catch === "function") res.catch(() => {});
  } catch (_) { }
}

export function toggleMobileFullscreen() {
  if (!isMobileBrowser()) return false;
  if (isFullscreenActive()) {
    exitMobileFullscreen();
    return false;
  }
  enterMobileFullscreen();
  return true;
}

function initMobileTapFullscreen() {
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

  const isExcludedTarget = (target) => {
    if (!target || !target.closest) return false;
    return !!target.closest(
      "button, a, input, textarea, select, label, [contenteditable='true'], [role='button'], .reader-sheet-backdrop, .reader-toc-backdrop, .reader-search-backdrop, .reader-stack-menu, .reader-sel-bar, .modal-backdrop, .drawer-backdrop"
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

function applyTheme(t, suppressTransition) {
  const next = t === "light" ? "light" : "dark";
  const root = document.documentElement;
  if (suppressTransition) {
    root.classList.add("theme-switching");
  }
  root.setAttribute("data-theme", next);
  const metaTc = $("#metaThemeColor");
  if (metaTc) metaTc.setAttribute("content", next === "light" ? "#f5f7fb" : "#0b0d12");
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
  const isAdmin = !!(appState.currentUser && appState.currentUser.role === "admin");
  // Non-admin users logging in on / are routed straight to the pure Apple Books /books app
  if (!isAdmin) {
    window.location.replace("/books");
    return;
  }

  // Legacy deep-link compatibility (#read/<bookId> or #library -> /books)
  const h = location.hash || "";
  if (h.startsWith("#read/") || h === "#library") {
    window.location.replace("/books" + h);
    return;
  }

  if (!appBooted) {
    appBooted = true;
    document.title = "Z-Library 工作台";
    if ($("#brandTitle")) $("#brandTitle").textContent = "Z-Library 工作台";
    if ($("#brandHome")) $("#brandHome").setAttribute("aria-label", "Z-Library 工作台，返回搜索首页");
    initTransferPopover();
    initTransferTabs();
    initSearchDl({
      onLibraryIngested: () => {
        refreshLibraryBadge();
        broadcastLibraryUpdate();
      },
    });
    initPool({ refreshStatus });
    initNetwork({ loadPool, refreshStatus });
    initUiUpdate();
    if (typeof BroadcastChannel !== "undefined") {
      try {
        libBroadcastCh = new BroadcastChannel(CHANNEL_NAME);
        libBroadcastCh.onmessage = (ev) => {
          const data = ev && ev.data;
          if (!data) return;
          if (data.type === "library-updated") {
            refreshLibraryBadge();
          } else if (data.type === "auth-changed") {
            const prevUid = appState.currentUser ? appState.currentUser.id : "";
            refreshAuthState().then((me) => {
              if (!me || !me.authenticated || !me.user) {
                window.location.replace("/");
              } else if (me.user.role !== "admin") {
                window.location.replace("/books");
              } else if (me.user.id !== prevUid) {
                window.location.reload();
              }
            });
          }
        };
      } catch (_) { }
    }
  } else {
    document.title = "Z-Library 工作台";
    if ($("#brandTitle")) $("#brandTitle").textContent = "Z-Library 工作台";
    if ($("#brandHome")) $("#brandHome").setAttribute("aria-label", "Z-Library 工作台，返回搜索首页");
    refreshUiUpdateStatus();
  }

  loadPool().then(() => {
    const accs = (appState.lastPool && appState.lastPool.accounts) || [];
    if (!accs.length) refreshStatus();
  });
  pollJobs({ includeFiles: false });
  refreshLibraryBadge();
  syncRecentQueriesFromAccount();
}

async function bootstrap() {
  applyTheme(document.documentElement.getAttribute("data-theme") || "dark", false);
  initMobileTapFullscreen();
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
    onAuthenticated: (nextMe) => {
      if (nextMe && nextMe.user && nextMe.user.role !== "admin") {
        window.location.replace("/books");
        return;
      }
      bootAuthenticatedApp();
    },
    onLoggedOut: () => {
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
  if (me && me.authenticated) {
    if (me.user && me.user.role !== "admin") {
      window.location.replace("/books");
      return;
    }
    bootAuthenticatedApp();
  }
}

bootstrap();
