import { $, esc, fmt, fmtTime, showToast } from "./api.js";

let updBootSha = "";
let updBootShaReady = false;
let updFormLoaded = false;
let updLastData = null;
let updBannerMode = "";
let updDismissedRemoteVer = "";
let updDismissedLocalSha = "";

function hardReloadUi() {
  const sp = new URLSearchParams(location.search);
  sp.set("_ui", String(Date.now()));
  location.replace(location.pathname + "?" + sp.toString() + (location.hash || ""));
}

function showUpdOut(text) {
  const el = $("#updOut");
  if (!el) return;
  el.classList.remove("hide");
  el.textContent = String(text || "");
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
    if (r.status === 401) {
      if (silent) return null;
      const stateEl = $("#state");
      if (stateEl) {
        stateEl.innerHTML = '<span class="dot"></span>需要 HTTP 认证，检查 ZWEB_USER / ZWEB_PASS';
      }
      return { ok: false, detail: "HTTP 401 需要认证" };
    }
    return r.json().catch(() => null).then((d) => {
      if (silent) return r.ok ? d : null;
      if (!r.ok) {
        const errMsg = (d && (d.detail || d.error)) || ("HTTP " + r.status);
        return { ok: false, detail: errMsg, raw: d };
      }
      return d;
    });
  }).catch((err) => {
    if (silent) return null;
    return { ok: false, detail: (err && err.message) || String(err || "网络错误") };
  });
}

function syncUpdPanes() {
  const st = $("#updSourceType") ? $("#updSourceType").value : "github";
  if ($("#updPaneGithub")) $("#updPaneGithub").classList.toggle("hide", st !== "github");
  if ($("#updPaneManifest")) $("#updPaneManifest").classList.toggle("hide", st !== "manifest");
  if ($("#updPaneDirect")) $("#updPaneDirect").classList.toggle("hide", st !== "direct");
}

function targetDisplayName(t) {
  if (t === "zweb") return "网关 (:8090)";
  if (t === "landing") return "门户 (:8888)";
  return String(t || "");
}

function renderLocalBox(label, info) {
  const i = info || {};
  const statusCls = !i.exists ? "bad" : (i.writable ? "ok" : "run");
  const statusTxt = !i.exists ? "文件缺失" : (i.writable ? "可写" : "只读");
  const bakCls = i.hasBackup ? "ok" : "";
  const bakTxt = i.hasBackup ? "有 .bak" : "无";
  return '<div class="upd-target-box">' +
    '<div class="upd-target-head">' +
      '<strong style="font-size:13px">' + esc(label) + '</strong>' +
      '<span class="pill ' + statusCls + '">' + esc(statusTxt) + '</span>' +
    '</div>' +
    '<div class="small">指纹：<code class="mono">' + esc(i.shortSha || "—") + '</code>' +
      ' · 大小：<span class="num">' + esc(i.size ? fmt(i.size) : "—") + '</span>' +
    '</div>' +
    '<div class="small" style="margin-top:4px">回滚点：<span class="pill ' + bakCls + '">' + esc(bakTxt) + '</span>' +
      (i.mtime ? ' · 修改于 <span class="num">' + esc(fmtTime(i.mtime)) + '</span>' : '') +
    '</div>' +
  '</div>';
}

function renderUpdBanner(local, cached) {
  const banner = $("#uiUpdateBanner");
  if (!banner) return;
  const zSha = (local && local.zweb && local.zweb.shortSha) || "";

  if (zSha && updBootSha && zSha !== updBootSha) {
    if (updDismissedLocalSha === zSha) {
      banner.classList.add("hide");
      return;
    }
    updBannerMode = "local";
    $("#updBannerBadge").textContent = "本地已更新";
    $("#updBannerTitle").textContent = "本地网关界面已更新";
    $("#updBannerDesc").textContent = "本地网关页面已更新（新指纹 " + zSha + "），刷新即可应用最新界面。";
    $("#btnBannerApply").textContent = "立即刷新";
    $("#btnBannerApply").disabled = false;
    banner.classList.remove("hide");
    return;
  }

  if (cached && cached.hasUpdate === true) {
    const verKey = String(cached.remoteVersion || "__update__");
    if (updDismissedRemoteVer === verKey) {
      banner.classList.add("hide");
      return;
    }
    updBannerMode = "remote";
    $("#updBannerBadge").textContent = "发现新版本";
    $("#updBannerTitle").textContent = "发现网页新版本" + (cached.remoteVersion ? " " + cached.remoteVersion : "");
    const targets = (cached.changedTargets || []).map(targetDisplayName).filter(Boolean);
    const parts = [];
    if (cached.notes) parts.push(String(cached.notes));
    if (targets.length) parts.push("涉及页面：" + targets.join("、"));
    $("#updBannerDesc").textContent = parts.join(" · ") || "点击右侧「一键更新」即可应用最新界面。";
    $("#btnBannerApply").textContent = "一键更新";
    $("#btnBannerApply").disabled = false;
    banner.classList.remove("hide");
    return;
  }

  updBannerMode = "";
  banner.classList.add("hide");
}

function renderUpdState(d, syncForm) {
  if (!d) return;
  updLastData = d;
  const cfg = d.config || {};
  const local = d.local || {};
  const cached = d.cached || {};
  const zSha = (local.zweb && local.zweb.shortSha) || "";

  if (!updBootShaReady && zSha) {
    updBootSha = zSha;
    updBootShaReady = true;
  }

  if (syncForm || !updFormLoaded) {
    updFormLoaded = true;
    if ($("#updEnabled")) $("#updEnabled").checked = !!cfg.enabled;
    if ($("#updInterval")) $("#updInterval").value = String(Math.max(5, Number(cfg.autoCheckMinutes) || 30));
    if ($("#updSourceType")) $("#updSourceType").value = cfg.sourceType || "github";
    if ($("#updGithubRepo")) $("#updGithubRepo").value = cfg.githubRepo || "";
    if ($("#updGithubBranch")) $("#updGithubBranch").value = cfg.githubBranch || "main";
    if ($("#updManifestUrl")) $("#updManifestUrl").value = cfg.manifestUrl || "";
    if ($("#updZwebUrl")) $("#updZwebUrl").value = cfg.zwebUrl || "";
    if ($("#updLandingUrl")) $("#updLandingUrl").value = cfg.landingUrl || "";
    if ($("#updMirror")) $("#updMirror").value = cfg.mirrorPrefix || "";
    if ($("#updToken")) {
      $("#updToken").value = "";
      $("#updToken").placeholder = cfg.hasToken ? "已设置，留空保留原值" : "GitHub Token（可选，留空不改）";
    }
    syncUpdPanes();
  }

  const noteEl = $("#updNote");
  if (noteEl) {
    const hasSource = !!(cfg.githubRepo || cfg.manifestUrl || cfg.zwebUrl || cfg.landingUrl);
    noteEl.className = "pill";
    if (cached.error) {
      noteEl.classList.add("bad");
      noteEl.textContent = "检查异常";
    } else if (cached.hasUpdate) {
      noteEl.classList.add("run");
      noteEl.textContent = "有新版本" + (cached.remoteVersion ? " " + cached.remoteVersion : "");
    } else if (hasSource) {
      noteEl.classList.add("ok");
      noteEl.textContent = cfg.enabled
        ? ("自动检测 · " + (cfg.autoCheckMinutes || 30) + " 分钟")
        : "已配置";
    } else {
      noteEl.textContent = "未配置";
    }
  }

  const infoEl = $("#updLocalInfo");
  if (infoEl) {
    let html = '<div class="upd-local-grid">' +
      renderLocalBox("网关界面 zweb (:8090)", local.zweb) +
      renderLocalBox("门户界面 landing (:8888)", local.landing) +
    '</div>' +
    '<div class="hint" style="margin-top:8px">' +
      '最近检查：<span class="num">' + esc(fmtTime(cached.checkedAt)) + '</span>' +
      ' · 最近应用：<span class="num">' + esc(fmtTime(cached.lastAppliedAt)) + '</span>' +
      (cached.lastAppliedVersion ? '（版本 <code class="mono">' + esc(cached.lastAppliedVersion) + '</code>）' : '') +
    '</div>';
    if (cached.error) {
      html += '<div class="hint" style="margin-top:5px;color:var(--bad)">上次检查错误：' + esc(cached.error) + '</div>';
    }
    infoEl.innerHTML = html;
  }

  renderUpdBanner(local, cached);
}

function pollUiUpdateStatus(syncForm) {
  return updReq("/api/ui-update/status", undefined, true).then((d) => {
    if (d) renderUpdState(d, !!syncForm);
    return d;
  });
}

function doSaveUpdConfig() {
  const btn = $("#btnSaveUpd");
  btn.disabled = true;
  let mins = parseInt($("#updInterval").value, 10);
  if (!isFinite(mins) || mins < 5) mins = 30;
  const payload = {
    enabled: $("#updEnabled").checked,
    autoCheckMinutes: mins,
    sourceType: $("#updSourceType").value,
    githubRepo: $("#updGithubRepo").value.trim(),
    githubBranch: $("#updGithubBranch").value.trim() || "main",
    manifestUrl: $("#updManifestUrl").value.trim(),
    zwebUrl: $("#updZwebUrl").value.trim(),
    landingUrl: $("#updLandingUrl").value.trim(),
    mirrorPrefix: $("#updMirror").value.trim(),
    githubToken: $("#updToken").value,
  };
  updReq("/api/ui-update/config", payload, false).then((r) => {
    btn.disabled = false;
    if (r && r.ok !== false) {
      renderUpdState(r, true);
      showUpdOut("更新配置已保存");
      showToast("更新配置已保存", "ok");
    } else {
      const msg = (r && r.detail) || JSON.stringify(r);
      showUpdOut("保存失败：" + msg);
      showToast("保存更新配置失败", "bad");
    }
  });
}

function doCheckUpd() {
  const btn = $("#btnCheckUpd");
  btn.disabled = true;
  showUpdOut("正在检查远端更新…");
  updReq("/api/ui-update/check", {}, false).then((r) => {
    btn.disabled = false;
    if (!r) {
      showUpdOut("检查失败：无响应");
      showToast("检查更新失败", "bad");
      return;
    }
    if (r.config || r.local || r.cached) {
      if (r.cached && r.cached.hasUpdate) updDismissedRemoteVer = "";
      renderUpdState(r, false);
    }
    const cached = r.cached || {};
    if (r.ok === false || cached.error) {
      const err = cached.error || r.detail || "检查失败";
      showUpdOut("检查失败：" + err);
      showToast("检查更新失败：" + err, "bad");
      return;
    }
    if (cached.hasUpdate) {
      const targets = (cached.changedTargets || []).join(", ") || "—";
      showUpdOut("发现新版本：" + (cached.remoteVersion || "—") +
        "\n涉及目标：" + targets +
        (cached.notes ? "\n更新说明：" + cached.notes : ""));
      showToast("发现新版本 " + (cached.remoteVersion || ""), "ok");
    } else {
      showUpdOut("当前已是最新版本" + (cached.remoteVersion ? "（远端版本 " + cached.remoteVersion + "）" : ""));
      showToast("当前已是最新版本", "ok");
    }
  });
}

function doApplyUiUpdate(triggerBtn, forceReloadAfter) {
  if (triggerBtn) triggerBtn.disabled = true;
  const origText = triggerBtn ? triggerBtn.textContent : "";
  if (triggerBtn) triggerBtn.textContent = "更新中…";
  showUpdOut("正在拉取并校验新界面…");
  updReq("/api/ui-update/apply", {}, false).then((r) => {
    if (triggerBtn) {
      triggerBtn.disabled = false;
      triggerBtn.textContent = origText;
    }
    if (!r || r.ok === false) {
      const err = (r && (r.detail || r.error)) || JSON.stringify(r);
      showUpdOut("更新失败：" + err);
      showToast("更新失败：" + err, "bad");
      return;
    }
    if (r.config || r.local || r.cached) {
      renderUpdState(r, false);
    }
    const applied = r.applied || [];
    showUpdOut("更新成功：已应用 " + (applied.join(", ") || "无变更") +
      (r.version ? " · 版本 " + r.version : ""));
    showToast("界面更新成功，正在刷新…", "ok");
    if (forceReloadAfter || applied.indexOf("zweb") !== -1) {
      setTimeout(hardReloadUi, 500);
    }
  });
}

function doRollbackUpd() {
  const btn = $("#btnRollbackUpd");
  btn.disabled = true;
  showUpdOut("正在从 .bak 回滚上一版本…");
  updReq("/api/ui-update/rollback", {}, false).then((r) => {
    btn.disabled = false;
    if (!r || r.ok === false) {
      const err = (r && (r.detail || r.error)) || JSON.stringify(r);
      showUpdOut("回滚失败：" + err);
      showToast("回滚失败：" + err, "bad");
      return;
    }
    if (r.config || r.local || r.cached) {
      renderUpdState(r, false);
    }
    const restored = r.restored || [];
    if (!restored.length) {
      showUpdOut("没有可回滚的 .bak 备份文件");
      showToast("没有可用的 .bak 回滚点", "warn");
      return;
    }
    showUpdOut("回滚成功：已恢复 " + restored.join(", "));
    showToast("已回滚到上一版本", "ok");
    if (restored.indexOf("zweb") !== -1) {
      setTimeout(hardReloadUi, 600);
    }
  });
}

function fallbackCopy(txt) {
  try {
    const ta = document.createElement("textarea");
    ta.value = txt;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    showToast("已复制 ui-manifest.json 模板", "ok");
  } catch (_) {
    showToast("复制失败，请手动选中复制", "warn");
  }
}

export function initUiUpdate() {
  if ($("#updSourceType")) $("#updSourceType").onchange = syncUpdPanes;
  if ($("#btnSaveUpd")) $("#btnSaveUpd").onclick = doSaveUpdConfig;
  if ($("#btnCheckUpd")) $("#btnCheckUpd").onclick = doCheckUpd;
  if ($("#btnApplyUpd")) $("#btnApplyUpd").onclick = () => { doApplyUiUpdate($("#btnApplyUpd"), false); };
  if ($("#btnRollbackUpd")) $("#btnRollbackUpd").onclick = doRollbackUpd;

  if ($("#btnBannerApply")) {
    $("#btnBannerApply").onclick = () => {
      if (updBannerMode === "local") {
        hardReloadUi();
      } else {
        doApplyUiUpdate($("#btnBannerApply"), true);
      }
    };
  }

  if ($("#btnBannerDismiss")) {
    $("#btnBannerDismiss").onclick = () => {
      const local = updLastData && updLastData.local;
      const cached = updLastData && updLastData.cached;
      if (updBannerMode === "local") {
        updDismissedLocalSha = (local && local.zweb && local.zweb.shortSha) || "";
      } else {
        updDismissedRemoteVer = String((cached && cached.remoteVersion) || "__update__");
      }
      if ($("#uiUpdateBanner")) $("#uiUpdateBanner").classList.add("hide");
    };
  }

  if ($("#btnCopyManifestTpl")) {
    $("#btnCopyManifestTpl").onclick = () => {
      const txt = $("#updManifestTpl") ? $("#updManifestTpl").textContent : "";
      if (!txt) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(() => {
          showToast("已复制 ui-manifest.json 模板", "ok");
        }).catch(() => {
          fallbackCopy(txt);
        });
      } else {
        fallbackCopy(txt);
      }
    };
  }

  pollUiUpdateStatus(true);
  setInterval(() => { pollUiUpdateStatus(false); }, 60000);
}
