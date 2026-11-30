import { $, api, appState, esc, hostOf, showToast } from "./api.js";

let hooks = {
  refreshStatus: () => {},
  onPoolRendered: () => {},
};

export function showHarvestOut(text) {
  const el = $("#harvOut");
  if (!el) return;
  el.classList.remove("hide");
  el.textContent = text;
}

export function poolIndex() {
  const map = {};
  ((appState.lastPool && appState.lastPool.accounts) || []).forEach((a) => {
    const h = hostOf(a.domain);
    if (h) map[h] = a;
  });
  return map;
}

export function updateQuotaSummary() {
  let totalLeft = 0;
  let totalCap = 0;
  let hasData = false;
  let okAcc = 0;
  const accs = (appState.lastPool && appState.lastPool.accounts) || [];

  if (accs.length > 0) {
    accs.forEach((a) => {
      if (a.ok) okAcc++;
      const pr = a.profile || {};
      const cap = pr.daily_allowed != null ? pr.daily_allowed : pr.downloadLimit;
      let left = pr.daily_remaining != null ? pr.daily_remaining : null;
      if (left == null && cap != null && pr.daily_amount != null) {
        left = Math.max(0, Number(cap) - Number(pr.daily_amount));
      }
      if (left != null && isFinite(Number(left))) {
        hasData = true;
        if (a.ok) totalLeft += Math.max(0, Number(left));
      }
      if (cap != null && isFinite(Number(cap)) && a.ok) {
        totalCap += Math.max(0, Number(cap));
      }
    });
  } else if (appState.lastStatus && appState.lastStatus.profile) {
    const sp = appState.lastStatus.profile;
    const sCap = sp.daily_allowed != null ? sp.daily_allowed : sp.downloadLimit;
    let sLeft = sp.daily_remaining != null ? sp.daily_remaining : null;
    if (sLeft == null && sCap != null && sp.daily_amount != null) {
      sLeft = Math.max(0, Number(sCap) - Number(sp.daily_amount));
    }
    if (sLeft != null && isFinite(Number(sLeft))) {
      hasData = true;
      totalLeft = Math.max(0, Number(sLeft));
      totalCap = sCap != null ? Math.max(0, Number(sCap)) : 0;
    }
  }

  const pill = $("#quotaTotalPill");
  if (pill) {
    pill.textContent = hasData
      ? ("今日余量 " + totalLeft + (totalCap ? "/" + totalCap : ""))
      : "今日余量 —";
  }
  const kpiAcc = $("#kpiOkAcc");
  if (kpiAcc) kpiAcc.textContent = okAcc + " / " + accs.length;
  const kpiQuota = $("#kpiTotalQuota");
  if (kpiQuota) kpiQuota.textContent = hasData ? String(totalLeft) : "—";
  const navPool = $("#navPoolBadge");
  if (navPool) navPool.textContent = okAcc + "/" + accs.length;
  const mobPool = $("#mobPoolBadge");
  if (mobPool) mobPool.textContent = okAcc + "/" + accs.length;
}

export function closeLogin() {
  $("#loginBox").classList.add("hide");
  $("#loginBackdrop").classList.add("hide");
}

export function openLogin(accIdValue, domainValue) {
  $("#loginBox").classList.remove("hide");
  $("#loginBackdrop").classList.remove("hide");
  const sel = $("#loginAcc");
  if (sel && accIdValue) {
    sel.value = accIdValue;
    if (sel.value !== accIdValue) {
      const opt = document.createElement("option");
      opt.value = accIdValue;
      opt.textContent = accIdValue;
      sel.appendChild(opt);
      sel.value = accIdValue;
    }
  }
  if (domainValue && $("#domain")) $("#domain").value = domainValue;
}

export function renderPool(d) {
  appState.lastPool = d || { accounts: [] };
  const acc = (appState.lastPool && appState.lastPool.accounts) || [];
  const sel = $("#loginAcc");
  if (sel) {
    const cur = sel.value;
    const opts = '<option value="">主账号（单账号模式）</option>' + acc.map((a) => {
      const text = esc(a.id) + (a.label ? " · " + esc(a.label) : "") + (a.domain ? " (" + esc(a.domain) + ")" : "");
      return '<option value="' + esc(a.id) + '">' + text + "</option>";
    }).join("");
    sel.innerHTML = opts;
    if (cur && acc.some((a) => a.id === cur)) {
      sel.value = cur;
    }
  }
  const prunedList = (d && d.pruned) || [];
  $("#poolNote").textContent = (acc.length ? "(" + acc.length + " 个)" : "(空)") +
    (prunedList.length ? " · 已自动移除 " + prunedList.length + " 个失效号" : "");
  if (prunedList.length) {
    showHarvestOut("已自动移除 " + prunedList.length + " 个失效号：\n" +
      prunedList.map((x) => "· " + x.id + "（" + (x.domain || "—") + "）：" + (x.reason || "")).join("\n"));
  }
  if (!acc.length) {
    $("#pool").innerHTML = '<tr><td colspan="5" class="small">池是空的，走单账号模式。</td></tr>';
  } else {
    $("#pool").innerHTML = acc.map((a) => {
      const pr = a.profile || {};
      const used = pr.daily_amount != null ? pr.daily_amount : pr.downloadsToday;
      const cap = pr.daily_allowed != null ? pr.daily_allowed : pr.downloadLimit;
      const left = pr.daily_remaining != null ? pr.daily_remaining : null;
      let quotaHtml = "—";
      if (used != null && cap != null && Number(cap) > 0) {
        const leftNum = left != null ? Number(left) : Math.max(0, Number(cap) - Number(used));
        const pct = Math.max(0, Math.min(100, Math.round((leftNum / Number(cap)) * 100)));
        const barCls = pct <= 0 ? "bad" : (pct <= 25 ? "warn" : "");
        quotaHtml = '<div class="qbar-wrap">' +
          '<div class="qbar-txt">' + esc(used + " / " + cap + "（剩 " + leftNum + "）") + '</div>' +
          '<div class="qbar-track"><div class="qbar-fill ' + barCls + '" style="width:' + pct + '%"></div></div>' +
          '</div>';
      } else if (used != null && cap != null) {
        quotaHtml = esc(used + " / " + cap);
      }

      const exhausted = left != null && Number(left) <= 0;
      const cls = exhausted ? "run" : (a.ok ? "ok" : "bad");
      const label = exhausted ? "已用尽" : (a.ok ? "可用" : "异常");
      const tip = a.error ? '<div class="hint" style="margin-top:4px">' + esc(a.error) + "</div>" : "";
      const needLogin = !a.ok || !a.hasSession || exhausted;
      return '<tr><td class="small" data-label="账号"><div><strong>' + esc(a.id) + '</strong>' +
        (a.label ? ' <span class="hint">· ' + esc(a.label) + '</span>' : "") +
        '</div></td><td class="small mono" data-label="专属域名">' + esc(a.domain || "—") + '</td><td data-label="配额余量">' + quotaHtml +
        '</td><td data-label="状态"><div><span class="pill ' + cls + '">' + label + "</span>" + tip +
        '</div></td><td class="act" data-label="操作">' +
        '<button type="button" class="ghost btn-sm" data-login="' + esc(a.id) + '" data-dom="' + esc(a.domain || "") +
        '" title="' + esc(needLogin ? "这个号失效或已用尽，登录一个新号" : "换一个账号登录") + '">' +
        (needLogin ? "登录" : "换号") + "</button> " +
        '<button type="button" class="ghost btn-sm" data-rm="' + esc(a.id) + '">移除</button></td></tr>';
    }).join("");
  }

  document.querySelectorAll("#pool button[data-rm]").forEach((b) => {
    b.onclick = () => {
      const id = b.getAttribute("data-rm");
      api("/api/pool/remove", { id }).then(() => {
        showToast("已移除账号 " + id, "warn");
        loadPool();
        hooks.refreshStatus();
      });
    };
  });
  document.querySelectorAll("#pool button[data-login]").forEach((b) => {
    b.onclick = () => {
      openLogin(b.getAttribute("data-login"), b.getAttribute("data-dom"));
    };
  });

  updateQuotaSummary();
  hooks.onPoolRendered();
}

// Fast read-only snapshot load
export function loadPool() {
  return api("/api/pool").then(renderPool);
}

// Active probe / refresh via POST /api/pool/check
export function checkPool() {
  const btn = $("#btnCheckPool");
  const origText = btn ? btn.textContent : "刷新状态";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "探测中…";
  }
  return api("/api/pool/check", {}).then((d) => {
    if (btn) {
      btn.disabled = false;
      btn.textContent = origText;
    }
    if (!d || d.ok === false) {
      showToast("探测账号池失败", "bad");
      return;
    }
    if (Array.isArray(d.accounts)) {
      renderPool(d);
    } else {
      loadPool();
    }
    hooks.refreshStatus();
    const accs = d.accounts || [];
    const okCount = accs.filter((a) => a.ok).length;
    showToast("账号池探测完成：" + okCount + "/" + accs.length + " 可用", "ok");
  }).catch(() => {
    if (btn) {
      btn.disabled = false;
      btn.textContent = origText;
    }
    showToast("探测账号池请求失败", "bad");
  });
}

export function quickAdd(domain, opts) {
  const o = opts || {};
  return api("/api/pool/quick-add", {
    domain,
    id: o.id || "",
    label: o.label || "",
    tryProvision: o.tryProvision !== false,
  });
}

function addAccount() {
  const id = $("#accId").value.trim();
  const dom = $("#accDomain").value.trim();
  if (!dom) {
    showHarvestOut("请先填域名");
    showToast("请先填写域名", "warn");
    return;
  }
  quickAdd(dom, { id }).then((r) => {
    if (!r || !r.ok) {
      showHarvestOut("加入失败：" + JSON.stringify(r));
      showToast("加入失败", "bad");
      return;
    }
    $("#accId").value = "";
    $("#accDomain").value = "";
    let msg = "已加入池：" + r.account + "（" + r.domain + "）";
    if (r.provisioned) msg += " · 已自动登录";
    else if (r.hasSession) msg += " · 已有会话";
    else msg += " · 未登录，需要补登" + (r.note ? "（" + r.note + "）" : "");
    showHarvestOut(msg);
    showToast(msg, r.hasSession ? "ok" : "warn");
    loadPool();
    hooks.refreshStatus();
    if (!r.hasSession) openLogin(r.account, r.domain);
  });
}

function handleLoginResponse(r) {
  const txt = JSON.stringify(r, null, 2);
  $("#doctorBox").classList.remove("hide");
  $("#doctorOut").textContent = txt;
  if ($("#loginFeedbackWrap") && $("#loginFeedback")) {
    $("#loginFeedbackWrap").classList.remove("hide");
    $("#loginFeedback").textContent = txt;
  }
  showToast(r && r.code === 0 ? "登录成功" : "登录完成（请查看返回输出）", r && r.code === 0 ? "ok" : "warn");
  hooks.refreshStatus();
  loadPool();
}

function loginDomain() {
  api("/api/login", { domain: $("#domain").value.trim(), account: $("#loginAcc").value }).then(handleLoginResponse);
}

function loginCookies() {
  api("/api/login", {
    domain: $("#domain").value.trim(),
    cookies: $("#cookies").value,
    account: $("#loginAcc").value,
  }).then(handleLoginResponse);
}

function prunePool() {
  const btn = $("#btnPrunePool");
  btn.disabled = true;
  showHarvestOut("正在清理失效账号…");
  api("/api/pool/prune", {}).then((r) => {
    btn.disabled = false;
    if (!r || !r.ok) {
      showHarvestOut("清理失败：" + JSON.stringify(r));
      showToast("清理失效账号失败", "bad");
      return;
    }
    const pr = r.pruned || [];
    if (!pr.length) {
      showHarvestOut("清理完成：没有需要移除的账号，剩余 " + r.remaining + " 个");
      showToast("没有需要清理的失效账号", "ok");
    } else {
      showHarvestOut("清理完成：移除 " + pr.length + " 个，剩余 " + r.remaining + " 个\n" +
        pr.map((x) => "· " + x.id + "（" + (x.domain || "—") + "）：" + (x.reason || "")).join("\n"));
      showToast("已清理 " + pr.length + " 个失效账号", "warn");
    }
    loadPool();
    hooks.refreshStatus();
  }).catch((err) => {
    btn.disabled = false;
    showHarvestOut("清理失败：" + ((err && err.message) || err || "网络错误"));
  });
}

export function initPool(callbacks) {
  if (callbacks) {
    if (callbacks.refreshStatus) hooks.refreshStatus = callbacks.refreshStatus;
    if (callbacks.onPoolRendered) hooks.onPoolRendered = callbacks.onPoolRendered;
  }

  $("#btnCloseLogin").onclick = closeLogin;
  $("#loginBackdrop").onclick = closeLogin;
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#loginBox").classList.contains("hide")) {
      closeLogin();
    }
  });

  $("#btnLogin").onclick = () => {
    const closed = $("#loginBox").classList.contains("hide");
    if (closed) openLogin();
    else closeLogin();
  };
  $("#btnDomain").onclick = loginDomain;
  $("#btnCookies").onclick = loginCookies;
  $("#btnAddAcc").onclick = addAccount;
  $("#btnCheckPool").onclick = checkPool;
  $("#btnPrunePool").onclick = prunePool;

  ["#accId", "#accDomain"].forEach((sel) => {
    const el = document.querySelector(sel);
    if (el) {
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          addAccount();
        }
      });
    }
  });
}
