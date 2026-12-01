import { $, api, appState, esc, showToast } from "./api.js";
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
    btn.title = next === "light" ? "切换到石墨暗色主题" : "切换到纯净浅色主题";
  }
}

export function switchView(name) {
  const target = (name === "pool" || name === "network") ? name : "search";
  ["search", "pool", "network"].forEach((v) => {
    const sec = $("#view-" + v);
    const nav = $("#nav-" + v);
    const mob = $("#mob-nav-" + v);
    if (sec) sec.classList.toggle("hide", v !== target);
    if (nav) nav.classList.toggle("active", v === target);
    if (mob) mob.classList.toggle("active", v === target);
  });
  if (target === "pool") {
    loadPool();
    pollPoolLogs(true);
  }
}

export function refreshStatus() {
  return api("/api/status").then((s) => {
    if (!s) return;
    appState.lastStatus = s;
    if ($("#dl")) $("#dl").textContent = s.downloadDir;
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

  document.querySelectorAll(".nav-item[data-view], .mob-tab[data-view]").forEach((btn) => {
    btn.onclick = () => switchView(btn.getAttribute("data-view"));
  });
  if ($("#state")) {
    $("#state").onclick = () => switchView("pool");
  }

  document.querySelectorAll(".settings-nav-btn[data-target]").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll(".settings-nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
      const target = document.getElementById(btn.getAttribute("data-target"));
      if (target) {
        if (target.tagName === "DETAILS") target.open = true;
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    };
  });

  initTransferTabs();
  initSearchDl();
  initPool({ refreshStatus });
  initNetwork({ refreshStatus, switchView });
  initUiUpdate();

  refreshStatus();
  loadPool();
  loadPoolPolicy();
  pollPoolLogs(true);
  loadProxies();
  pollJobs();
  setInterval(pollJobs, 4000);
}

bootstrap();
