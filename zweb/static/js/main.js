import { $, api, appState, esc, showToast } from "./api.js";
import { initSearchDl, pollJobs } from "./search-dl.js";
import { initPool, loadPool, updateQuotaSummary } from "./pool.js";
import { initNetwork, loadDomains, loadProxies, renderDomains } from "./network.js";
import { initUiUpdate } from "./ui-update.js";

const VIEW_TITLES = {
  search: "检索与入库",
  pool: "账号与入口池",
  network: "网络与诊断",
};

function applyTheme(t) {
  const next = t === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("ebook_stack_theme", next); } catch (_) { }
  const btn = $("#btnTheme");
  if (btn) {
    btn.textContent = next === "light" ? "暗夜" : "浅色";
    btn.title = next === "light" ? "切换到暗夜书房主题" : "切换到暖纸护眼浅色主题";
  }
}

export function switchView(name) {
  const target = VIEW_TITLES[name] ? name : "search";
  ["search", "pool", "network"].forEach((v) => {
    const sec = $("#view-" + v);
    const nav = $("#nav-" + v);
    const mob = $("#mob-nav-" + v);
    if (sec) sec.classList.toggle("hide", v !== target);
    if (nav) nav.classList.toggle("active", v === target);
    if (mob) mob.classList.toggle("active", v === target);
  });
  $("#viewTitle").textContent = VIEW_TITLES[target];
  if (window.innerWidth <= 860) {
    const c = $("#sidebarCollapsible");
    if (c) c.classList.add("collapsed");
  }
}

export function refreshStatus() {
  return api("/api/status").then((s) => {
    if (!s) return;
    appState.lastStatus = s;
    $("#dl").textContent = s.downloadDir;
    if (s.pool && s.pool.total > 0) {
      const ws = s.pool.withSession || 0;
      const en = s.pool.enabled || 0;
      $("#state").innerHTML = '<span class="dot' + (ws > 0 ? " ok" : "") + '"></span>账号池 · ' +
        ws + "/" + en + " 个有 session · " + esc(s.version);
      updateQuotaSummary();
      return;
    }
    const who = s.profile && (s.profile.email || s.profile.username || s.profile.name);
    $("#state").innerHTML = s.loggedIn
      ? '<span class="dot ok"></span>已登录 · ' + esc(who || "session 有效") + " · " + esc(s.version)
      : '<span class="dot"></span>未登录 · ' + esc(s.version) + " · 点「登录设置」";
    updateQuotaSummary();
  });
}

function bootstrap() {
  // 主题切换
  applyTheme(document.documentElement.getAttribute("data-theme") || "dark");
  $("#btnTheme").onclick = () => {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    const next = cur === "light" ? "dark" : "light";
    applyTheme(next);
    showToast(next === "light" ? "已切换为暖纸浅色主题" : "已切换为暗夜书房主题", "ok");
  };

  // Portal & 书库快捷链接：动态适配当前 hostname
  const host = location.hostname || "127.0.0.1";
  const link = $("#portalLink");
  if (link) link.href = location.protocol + "//" + host + ":8888/";
  const cwa = $("#cwaLink");
  if (cwa) cwa.href = location.protocol + "//" + host + ":8083/";

  // 视图切换与移动端侧边栏折叠
  document.querySelectorAll(".nav-item[data-view], .mob-tab[data-view]").forEach((btn) => {
    btn.onclick = () => { switchView(btn.getAttribute("data-view")); };
  });
  $("#btnSidebarToggle").onclick = () => {
    const c = $("#sidebarCollapsible");
    if (c) c.classList.toggle("collapsed");
  };

  // 初始化子模块
  initSearchDl();
  initPool({
    refreshStatus,
    onPoolRendered: () => {
      if (appState.lastDomains) renderDomains(appState.lastDomains);
    },
  });
  initNetwork({ refreshStatus, switchView });
  initUiUpdate();

  // 初始数据加载（账号池使用只读快照 GET /api/pool）
  refreshStatus();
  loadPool();
  loadDomains();
  loadProxies();
  pollJobs();
  setInterval(pollJobs, 4000);
}

bootstrap();
