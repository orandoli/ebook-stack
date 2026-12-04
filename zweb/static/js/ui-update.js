import { $, appState, showToast, openDialogFocus, closeDialogFocus } from "./api.js";

const DEFAULT_GITHUB_REPO = "orandoli/ebook-stack";
const DEFAULT_GITHUB_BRANCH = "main";

let bootSha = "";
let bootReady = false;
let formLoaded = false;
let initialized = false;
let inlineMode = "apply"; // "apply" | "reload"
let applying = false;
let activeRepo = DEFAULT_GITHUB_REPO;
let activeBranch = DEFAULT_GITHUB_BRANCH;

function fmtVer(v) {
  const s = String(v || "").trim();
  if (!s) return "";
  return /^\d+\.\d+/.test(s) ? ("v" + s) : s;
}

function hardReloadUi() {
  const sp = new URLSearchParams(location.search);
  sp.set("_ui", String(Date.now()));
  location.replace(location.pathname + "?" + sp.toString() + (location.hash || ""));
}

function updReq(path, body, silent) {
  const opt = body === undefined
    ? { cache: "no-store" }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        cache: "no-store",
      };
  return fetch(path, opt).then((r) => {
    return r.json().catch(() => null).then((d) => {
      if (silent) return r.ok ? d : null;
      if (!r.ok) {
        return { ok: false, detail: (d && (d.detail || d.error)) || ("HTTP " + r.status), raw: d };
      }
      return d;
    });
  }).catch((err) => {
    if (silent) return null;
    return { ok: false, detail: (err && err.message) || "网络错误" };
  });
}

export function closeUpdateModal() {
  const bd = $("#updateModalBackdrop");
  const modal = $("#updateModal");
  if (bd && !bd.classList.contains("hide")) {
    bd.classList.add("hide");
    closeDialogFocus(modal);
  }
}

function renderUpdState(d, syncForm) {
  if (!d) return;
  const cfg = d.config || {};
  const local = (d.local && d.local.zweb) || {};
  const cached = d.cached || {};

  if (!bootReady && local.shortSha) {
    bootSha = local.shortSha;
    bootReady = true;
  }

  const rawCurVer = local.version || cached.lastAppliedVersion || "";
  const displayVer = rawCurVer ? fmtVer(rawCurVer) : "本地版本";
  const curVerEl = $("#updCurVer");
  if (curVerEl) {
    curVerEl.textContent = displayVer;
    curVerEl.title = local.shortSha ? ("构建指纹：" + local.shortSha) : "";
  }
  if ($("#btnRollbackUpd")) $("#btnRollbackUpd").classList.toggle("hide", !local.hasBackup);

  if (cfg.githubRepo) activeRepo = cfg.githubRepo;
  if (cfg.githubBranch) activeBranch = cfg.githubBranch;

  if (syncForm || !formLoaded) {
    formLoaded = true;
    if ($("#updEnabled")) $("#updEnabled").checked = !!cfg.enabled;
    if ($("#updIntervalHours")) {
      const hrs = Math.max(1, Math.min(168, Math.round((Number(cfg.autoCheckMinutes) || 1440) / 60)));
      $("#updIntervalHours").value = String(hrs);
    }
  }

  const localChanged = !!(bootReady && local.shortSha && bootSha && local.shortSha !== bootSha);
  const hasRemoteUpdate = !!(cached.hasUpdate && !cached.error);

  const noteEl = $("#updNote");
  if (noteEl) {
    noteEl.className = "pill";
    if (hasRemoteUpdate || localChanged) {
      noteEl.classList.add("ok");
      noteEl.textContent = "发现新版本";
    } else if (cached.error) {
      noteEl.classList.add("warn");
      noteEl.textContent = "检测未完成";
    } else if (cached.checkedAt) {
      noteEl.classList.add("ok");
      noteEl.textContent = "已是最新";
    } else {
      noteEl.textContent = "已就绪";
    }
  }

  if ($("#updTopDot")) {
    $("#updTopDot").classList.toggle("hide", !(hasRemoteUpdate || localChanged));
  }

  const availRow = $("#updAvailRow");
  if (availRow) {
    if (localChanged) {
      inlineMode = "reload";
      if ($("#updAvailTitle")) $("#updAvailTitle").textContent = "界面已有新版本";
      if ($("#updAvailVer")) $("#updAvailVer").textContent = local.shortSha;
      if ($("#updAvailTag")) $("#updAvailTag").classList.remove("hide");
      if ($("#updAvailDesc")) {
        $("#updAvailDesc").textContent = "检测到工作台前端资源已更新，点击右侧刷新即可启用最新界面。";
      }
      if ($("#btnApplyUpdInline")) {
        $("#btnApplyUpdInline").disabled = applying;
        if (!applying) $("#btnApplyUpdInline").textContent = "立即刷新应用";
      }
      availRow.classList.remove("hide");
    } else if (hasRemoteUpdate) {
      const ver = cached.remoteVersion || "new";
      const noteLine = cached.notes ? (cached.notes + " · ") : "";
      const repoLine = cfg.githubRepo ? ("via GitHub (" + cfg.githubRepo + ")") : "via Remote";
      inlineMode = "apply";
      if ($("#updAvailTitle")) $("#updAvailTitle").textContent = "发现新版本可用";
      if ($("#updAvailVer")) $("#updAvailVer").textContent = fmtVer(ver) || ver;
      if ($("#updAvailTag")) $("#updAvailTag").classList.remove("hide");
      if ($("#updAvailDesc")) $("#updAvailDesc").textContent = noteLine + repoLine;
      if ($("#btnApplyUpdInline")) {
        $("#btnApplyUpdInline").disabled = applying;
        if (!applying) $("#btnApplyUpdInline").textContent = "立即下载并更新";
      }
      availRow.classList.remove("hide");
    } else {
      inlineMode = "apply";
      availRow.classList.add("hide");
    }
  }
}

function buildConfigPayload() {
  const hrs = Math.max(1, Math.min(168, parseInt($("#updIntervalHours") ? $("#updIntervalHours").value : "24", 10) || 24));
  return {
    enabled: !!($("#updEnabled") && $("#updEnabled").checked),
    autoCheckMinutes: hrs * 60,
    sourceType: "github",
    githubRepo: activeRepo || DEFAULT_GITHUB_REPO,
    githubBranch: activeBranch || DEFAULT_GITHUB_BRANCH,
  };
}

function saveConfig(silentToast) {
  const payload = buildConfigPayload();
  const btn = $("#btnSaveUpd");
  if (btn) btn.disabled = true;
  return updReq("/api/ui-update/config", payload, false).then((d) => {
    if (btn) btn.disabled = false;
    if (!d || d.ok === false) {
      showToast("保存更新设置失败：" + ((d && d.detail) || "未知错误"), "bad");
      return null;
    }
    renderUpdState(d, true);
    if (!silentToast) showToast("前端更新设置已保存", "ok");
    return d;
  });
}

function checkNow() {
  const payload = buildConfigPayload();
  const btn = $("#btnCheckUpd");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "检查中…";
  }
  updReq("/api/ui-update/config", payload, false)
    .then(() => updReq("/api/ui-update/check", {}, false))
    .then((d) => {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "检查更新";
      }
      if (!d) {
        showToast("检查更新失败", "bad");
        return;
      }
      const err = (d.cached && d.cached.error) || d.detail;
      if (err) {
        renderUpdState(d, false);
        showToast("检查失败：" + err, "warn");
        return;
      }
      renderUpdState(d, false);
      if (d.cached && d.cached.hasUpdate) {
        showToast("发现新版本 " + (fmtVer(d.cached.remoteVersion) || "new") + "，请点击上方「立即下载并更新」", "ok");
      } else {
        showToast("当前已是最新版本", "ok");
      }
    });
}

function applyNow() {
  if (inlineMode === "reload") {
    hardReloadUi();
    return;
  }
  if (applying) return;
  applying = true;
  const inlineBtn = $("#btnApplyUpdInline");
  const modalBtn = $("#btnUpdModalApply");
  [inlineBtn, modalBtn].forEach((b) => {
    if (b) {
      b.disabled = true;
      b.textContent = "正在下载并更新…";
    }
  });
  updReq("/api/ui-update/apply", { targets: ["zweb"] }, false).then((d) => {
    applying = false;
    if (!d || d.ok === false) {
      [inlineBtn, modalBtn].forEach((b) => {
        if (b) {
          b.disabled = false;
          b.textContent = "重试更新";
        }
      });
      showToast("更新失败：" + ((d && d.detail) || "请稍后重试"), "bad");
      return;
    }
    showToast("前端更新成功，正在自动刷新…", "ok");
    setTimeout(hardReloadUi, 450);
  });
}

function rollbackNow() {
  const btn = $("#btnRollbackUpd");
  if (btn) btn.disabled = true;
  updReq("/api/ui-update/rollback", { targets: ["zweb"] }, false).then((d) => {
    if (btn) btn.disabled = false;
    if (!d || d.ok === false) {
      showToast("回滚失败：" + ((d && d.detail) || "无可用备份"), "bad");
      return;
    }
    showToast("已回滚到上一版，正在刷新…", "ok");
    setTimeout(hardReloadUi, 450);
  });
}

function pollStatus(syncForm) {
  if (!appState.currentUser || appState.currentUser.role !== "admin") {
    return Promise.resolve(null);
  }
  return updReq("/api/ui-update/status", undefined, true).then((d) => {
    if (d) renderUpdState(d, !!syncForm);
    return d;
  });
}

export function refreshUiUpdateStatus() {
  return pollStatus(false);
}

export function initUiUpdate() {
  if (initialized) {
    pollStatus(true);
    return;
  }
  initialized = true;

  if ($("#btnSaveUpd")) $("#btnSaveUpd").onclick = () => saveConfig(false);
  if ($("#btnCheckUpd")) $("#btnCheckUpd").onclick = checkNow;
  if ($("#btnRollbackUpd")) $("#btnRollbackUpd").onclick = rollbackNow;
  if ($("#btnApplyUpdInline")) $("#btnApplyUpdInline").onclick = applyNow;
  if ($("#updEnabled")) {
    $("#updEnabled").onchange = () => saveConfig(true);
  }

  if ($("#btnUpdModalCancel")) {
    $("#btnUpdModalCancel").onclick = () => closeUpdateModal();
  }
  if ($("#btnUpdModalApply")) {
    $("#btnUpdModalApply").onclick = applyNow;
  }
  if ($("#updateModalBackdrop")) {
    $("#updateModalBackdrop").onclick = (e) => {
      if (e.target === $("#updateModalBackdrop")) closeUpdateModal();
    };
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("#updateModalBackdrop") && !$("#updateModalBackdrop").classList.contains("hide")) {
      closeUpdateModal();
    }
  });

  setTimeout(() => pollStatus(true), 800);
  setInterval(() => {
    if (!document.hidden) pollStatus(false);
  }, 120000);
}
