import { $, showToast, openDialogFocus, closeDialogFocus } from "./api.js";

let bootSha = "";
let bootReady = false;
let formLoaded = false;
let dismissedKey = "";
let modalMode = ""; // "apply" | "reload"
let modalKey = "";
let applying = false;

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

function openUpdateModal({ mode, key, currentVer, latestVer, sourceText, title, desc, applyLabel }) {
  const bd = $("#updateModalBackdrop");
  const modal = $("#updateModal");
  if (!bd || !modal) return;
  modalMode = mode;
  modalKey = key;
  if ($("#updModalTitle")) $("#updModalTitle").textContent = title || "发现新版本可用";
  if ($("#updModalDesc")) {
    $("#updModalDesc").textContent = desc || "检测到 GitHub 仓库有新版本发布，是否立即下载更新？完成后将自动刷新页面生效。";
  }
  if ($("#updModalCur")) $("#updModalCur").textContent = currentVer || "—";
  if ($("#updModalNew")) $("#updModalNew").textContent = latestVer || "new";
  if ($("#updModalSrc")) $("#updModalSrc").textContent = sourceText || "via GitHub";
  if ($("#btnUpdModalApply")) {
    $("#btnUpdModalApply").disabled = false;
    $("#btnUpdModalApply").textContent = applyLabel || "立即下载并更新";
  }
  bd.classList.remove("hide");
  openDialogFocus(modal, $("#btnUpdModalApply"));
}

export function closeUpdateModal(rememberDismiss) {
  const bd = $("#updateModalBackdrop");
  const modal = $("#updateModal");
  if (bd && !bd.classList.contains("hide")) {
    bd.classList.add("hide");
    closeDialogFocus(modal);
  }
  if (rememberDismiss && modalKey) {
    dismissedKey = modalKey;
  }
}

function renderUpdState(d, syncForm, forceOpenModal) {
  if (!d) return;
  const cfg = d.config || {};
  const local = (d.local && d.local.zweb) || {};
  const cached = d.cached || {};

  if (!bootReady && local.shortSha) {
    bootSha = local.shortSha;
    bootReady = true;
  }

  const rawCurVer = cached.lastAppliedVersion || local.version || "";
  const displayVer = rawCurVer ? fmtVer(rawCurVer) : "本地版本";
  const curVerEl = $("#updCurVer");
  if (curVerEl) {
    curVerEl.textContent = displayVer;
    curVerEl.title = local.shortSha ? ("构建指纹：" + local.shortSha) : "";
  }
  if ($("#btnRollbackUpd")) $("#btnRollbackUpd").classList.toggle("hide", !local.hasBackup);

  if (syncForm || !formLoaded) {
    formLoaded = true;
    if ($("#updEnabled")) $("#updEnabled").checked = !!cfg.enabled;
    if ($("#updIntervalHours")) {
      const hrs = Math.max(1, Math.min(168, Math.round((Number(cfg.autoCheckMinutes) || 1440) / 60)));
      $("#updIntervalHours").value = String(hrs);
    }
    if ($("#updGithubRepo")) $("#updGithubRepo").value = cfg.githubRepo || "";
    if ($("#updGithubBranch")) $("#updGithubBranch").value = cfg.githubBranch || "";
  }

  const hasRepo = !!(cfg.githubRepo || cfg.manifestUrl || cfg.zwebUrl);
  const localChanged = !!(bootReady && local.shortSha && bootSha && local.shortSha !== bootSha);
  const hasRemoteUpdate = !!(hasRepo && cached.hasUpdate && !cached.error);

  const noteEl = $("#updNote");
  if (noteEl) {
    noteEl.className = "pill";
    if (!hasRepo) {
      noteEl.textContent = "未配置仓库";
    } else if (hasRemoteUpdate || localChanged) {
      noteEl.classList.add("ok");
      noteEl.textContent = "发现新版本";
    } else if (cached.error) {
      noteEl.classList.add("warn");
      noteEl.textContent = "检测未完成";
    } else if (cached.checkedAt) {
      noteEl.classList.add("ok");
      noteEl.textContent = "已是最新";
    } else {
      noteEl.textContent = "已配置";
    }
  }

  if ($("#updTopDot")) {
    $("#updTopDot").classList.toggle("hide", !(hasRemoteUpdate || localChanged));
  }

  if (localChanged) {
    const key = "local:" + local.shortSha;
    if (forceOpenModal || dismissedKey !== key) {
      openUpdateModal({
        mode: "reload",
        key,
        currentVer: bootSha,
        latestVer: local.shortSha,
        sourceText: "本地静态文件已更新",
        title: "界面已有新版本",
        desc: "检测到工作台前端资源已更新，立即刷新即可启用最新界面。",
        applyLabel: "立即刷新应用",
      });
    }
    return;
  }

  if (hasRemoteUpdate) {
    const ver = cached.remoteVersion || "new";
    const key = "remote:" + ver;
    if (forceOpenModal || dismissedKey !== key) {
      const noteLine = cached.notes ? (cached.notes + " · ") : "";
      const repoLine = cfg.githubRepo ? ("via GitHub (" + cfg.githubRepo + ")") : "via Remote";
      openUpdateModal({
        mode: "apply",
        key,
        currentVer: rawCurVer ? fmtVer(rawCurVer) : (local.shortSha || "本地版本"),
        latestVer: fmtVer(ver) || ver,
        sourceText: noteLine + repoLine,
        title: "发现新版本可用",
        desc: "检测到有新版本发布，是否立即下载更新？完成后页面将自动刷新应用更新。",
        applyLabel: "立即下载并更新",
      });
    }
  }
}

function buildConfigPayload() {
  const hrs = Math.max(1, Math.min(168, parseInt($("#updIntervalHours") ? $("#updIntervalHours").value : "24", 10) || 24));
  const repo = ($("#updGithubRepo") ? $("#updGithubRepo").value : "").trim();
  const branch = ($("#updGithubBranch") ? $("#updGithubBranch").value : "").trim() || "main";
  return {
    enabled: !!($("#updEnabled") && $("#updEnabled").checked),
    autoCheckMinutes: hrs * 60,
    sourceType: "github",
    githubRepo: repo,
    githubBranch: branch,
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
    renderUpdState(d, true, false);
    if (!silentToast) showToast("前端更新设置已保存", "ok");
    return d;
  });
}

function checkNow() {
  const payload = buildConfigPayload();
  if (!payload.githubRepo) {
    showToast("请先填写你的 GitHub 仓库（如 用户名/仓库名）", "warn");
    if ($("#updGithubRepo")) $("#updGithubRepo").focus();
    return;
  }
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
        renderUpdState(d, false, false);
        showToast("检查失败：" + err, "warn");
        return;
      }
      renderUpdState(d, false, true);
      if (!(d.cached && d.cached.hasUpdate)) {
        showToast("当前已是最新版本", "ok");
      }
    });
}

function applyNow() {
  if (modalMode === "reload") {
    hardReloadUi();
    return;
  }
  if (applying) return;
  applying = true;
  const btn = $("#btnUpdModalApply");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "正在下载并更新…";
  }
  updReq("/api/ui-update/apply", { targets: ["zweb"] }, false).then((d) => {
    applying = false;
    if (!d || d.ok === false) {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "重试更新";
      }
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
  return updReq("/api/ui-update/status", undefined, true).then((d) => {
    if (d) renderUpdState(d, !!syncForm, false);
  });
}

export function initUiUpdate() {
  if ($("#btnSaveUpd")) $("#btnSaveUpd").onclick = () => saveConfig(false);
  if ($("#btnCheckUpd")) $("#btnCheckUpd").onclick = checkNow;
  if ($("#btnRollbackUpd")) $("#btnRollbackUpd").onclick = rollbackNow;
  if ($("#updEnabled")) {
    $("#updEnabled").onchange = () => saveConfig(true);
  }

  if ($("#btnUpdModalCancel")) {
    $("#btnUpdModalCancel").onclick = () => closeUpdateModal(true);
  }
  if ($("#btnUpdModalApply")) {
    $("#btnUpdModalApply").onclick = applyNow;
  }
  if ($("#updateModalBackdrop")) {
    $("#updateModalBackdrop").onclick = (e) => {
      if (e.target === $("#updateModalBackdrop")) closeUpdateModal(true);
    };
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("#updateModalBackdrop") && !$("#updateModalBackdrop").classList.contains("hide")) {
      closeUpdateModal(true);
    }
  });

  setTimeout(() => pollStatus(true), 800);
  setInterval(() => {
    if (!document.hidden) pollStatus(false);
  }, 120000);
}
