import { $, api, appState, showToast } from "./api.js";
import { initSearchDl, pollJobs } from "./search-dl.js";
import { initPool, loadPool, loadPoolPolicy, pollPoolLogs, updateQuotaSummary } from "./pool.js";
import { initNetwork, loadProxies } from "./network.js";
import { initUiUpdate } from "./ui-update.js";

function applyTheme(t) {
  const next = t === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("ebook_stack_theme", next); } catch (_) { }
  const btn = $("#btnTheme");
  if (btn) {
    btn.textContent = next === "light" ? "暗色" : "浅色";
    btn.title = next === "light" ? "切换到墨韵暗色主题" : "切换到宣纸浅色主题";
  }
}

export function openAdminDrawer(jumpId) {
  const bd = $("#adminDrawerBackdrop");
  if (!bd) return;
  bd.classList.remove("hide");
  document.body.style.overflow = "hidden";
  loadPool();
  loadPoolPolicy();
  loadProxies();
  pollPoolLogs(true);
  if (jumpId) {
    setTimeout(() => jumpInDrawer(jumpId), 40);
  }
}

export function closeAdminDrawer() {
  const bd = $("#adminDrawerBackdrop");
  if (!bd) return;
  bd.classList.add("hide");
  document.body.style.overflow = "";
}

function jumpInDrawer(targetId) {
  const target = document.getElementById(targetId);
  if (!target) return;
  if (targetId === "diagCard") {
    const upd = document.getElementById("uiUpdateCard");
    if (upd && upd.tagName === "DETAILS") upd.open = true;
  }
  if (target.tagName === "DETAILS") target.open = true;
  target.scrollIntoView({ behavior: "smooth", block: "start" });
  document.querySelectorAll(".anchor-chip").forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-jump") === targetId);
  });
}

export function switchView(name) {
  if (name === "pool") {
    openAdminDrawer("secPool");
  } else if (name === "network") {
    openAdminDrawer("policyCard");
  } else {
    closeAdminDrawer();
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
  const setOpen = (open) => {
    pop.classList.toggle("hide", !open);
    btn.setAttribute("aria-expanded", String(!!open));
    if (open) pollJobs();
  };
  btn.onclick = (e) => {
    e.stopPropagation();
    setOpen(pop.classList.contains("hide"));
  };
  if (closeBtn) closeBtn.onclick = () => setOpen(false);
  document.addEventListener("click", (e) => {
    if (pop.classList.contains("hide")) return;
    if (!pop.contains(e.target) && !btn.contains(e.target)) {
      setOpen(false);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !pop.classList.contains("hide")) {
      setOpen(false);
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
}

function bootstrap() {
  applyTheme(document.documentElement.getAttribute("data-theme") || "dark");
  if ($("#btnTheme")) {
    $("#btnTheme").onclick = () => {
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      const next = cur === "light" ? "dark" : "light";
      applyTheme(next);
      showToast(next === "light" ? "已切换为宣纸浅色主题" : "已切换为墨韵暗色主题", "ok");
    };
  }

  const host = location.hostname || "127.0.0.1";
  const portalUrl = location.protocol + "//" + host + ":8888/";
  if ($("#portalLink")) $("#portalLink").href = portalUrl;

  if ($("#btnOpenAdmin")) $("#btnOpenAdmin").onclick = () => openAdminDrawer("secPool");
  if ($("#btnCloseAdmin")) $("#btnCloseAdmin").onclick = closeAdminDrawer;
  if ($("#adminDrawerBackdrop")) {
    $("#adminDrawerBackdrop").onclick = (e) => {
      if (e.target === $("#adminDrawerBackdrop")) closeAdminDrawer();
    };
  }
  document.querySelectorAll(".anchor-chip[data-jump]").forEach((btn) => {
    btn.onclick = () => jumpInDrawer(btn.getAttribute("data-jump"));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    // Close inner login modal first if open, otherwise close admin drawer
    if ($("#loginBackdrop") && !$("#loginBackdrop").classList.contains("hide")) return;
    if ($("#adminDrawerBackdrop") && !$("#adminDrawerBackdrop").classList.contains("hide")) {
      closeAdminDrawer();
    }
  });

  initTransferPopover();
  initTransferTabs();
  initSearchDl();
  initPool({ refreshStatus });
  initNetwork({ loadPool, refreshStatus });
  initUiUpdate();

  refreshStatus();
  loadPool();
  loadPoolPolicy();
  loadProxies();
  pollJobs();
  pollPoolLogs(false);
  setInterval(pollJobs, 2500);
}

bootstrap();
