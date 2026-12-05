import { $, api, appState, esc, showToast, confirmInline, openDialogFocus, closeDialogFocus } from "./api.js";

let hooks = {
  refreshStatus: () => {},
};

let logCursor = 0;
let allLogs = [];
let logTimer = null;
let wasRunning = false;
let lastPoolRevision = null;
let currentPolicy = {
  minTarget: 10,
  standbyTarget: 5,
  defaultAddCount: 3,
  maxPoolSize: 30,
  autoReplenish: true,
  watchdogSec: 60,
};

function fmtClock(ts) {
  if (!ts) return "--:--:--";
  const d = new Date(Number(ts) * 1000);
  const p = (n) => (n < 10 ? "0" + n : String(n));
  return p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds());
}

function setReplenishState(disabled, label) {
  const btn = $("#btnReplenish");
  const lbl = $("#btnReplenishLabel");
  if (btn) btn.disabled = !!disabled;
  if (lbl) lbl.textContent = label || "一键采集入池";
}

export function updateQuotaSummary() {
  const quotaStage = $("#quotaStageWrap");
  const statusPill = $("#glassStatusPill");
  if (!(appState.currentUser && appState.currentUser.role === "admin")) {
    if (quotaStage) quotaStage.classList.add("hide");
    if (statusPill) statusPill.classList.add("hide");
    return;
  }
  if (quotaStage) quotaStage.classList.remove("hide");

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

  if ($("#quotaTotalPill")) {
    $("#quotaTotalPill").textContent = hasData
      ? ("今日余量 " + totalLeft + (totalCap ? "/" + totalCap : ""))
      : "今日余量 —";
  }
  if ($("#kpiOkAcc")) $("#kpiOkAcc").textContent = okAcc + " / " + accs.length;
  if ($("#kpiTotalQuota")) $("#kpiTotalQuota").textContent = hasData ? String(totalLeft) : "—";

  if (statusPill) statusPill.classList.toggle("hide", accs.length === 0);
  const statusText = $("#glassStatusText");
  if (statusText && accs.length > 0) {
    statusText.textContent = okAcc + " / " + accs.length + " 账号池在线" +
      (hasData ? (" · 余量 " + totalLeft + (totalCap ? " / " + totalCap : "")) : "");
  }

  const stEl = $("#state");
  if (stEl && accs.length > 0) {
    const quotaSuffix = hasData ? (" · 余量 " + totalLeft) : "";
    stEl.innerHTML = '<span class="dot' + (okAcc > 0 ? " ok" : "") + '"></span><span>' +
      okAcc + " 在线" + quotaSuffix + "</span>";
  }
}

export function closeLogin() {
  const bd = $("#loginBackdrop");
  const box = $("#loginBox");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  closeDialogFocus(box);
}

export function openLogin(accIdValue, domainValue) {
  const bd = $("#loginBackdrop");
  const box = $("#loginBox");
  if (bd) bd.classList.remove("hide");
  const sel = $("#loginAcc");
  if (sel) {
    sel.value = accIdValue || "";
    if (accIdValue && sel.value !== accIdValue) {
      const opt = document.createElement("option");
      opt.value = accIdValue;
      opt.textContent = accIdValue;
      sel.appendChild(opt);
      sel.value = accIdValue;
    }
  }
  if ($("#domain")) $("#domain").value = domainValue || "";
  if ($("#cookies")) $("#cookies").value = "";
  if ($("#loginFeedbackWrap")) $("#loginFeedbackWrap").classList.add("hide");
  if (box) openDialogFocus(box, $("#domain"));
}

export function renderPool(d) {
  appState.lastPool = d || { accounts: [] };
  const acc = (appState.lastPool && appState.lastPool.accounts) || [];
  const sel = $("#loginAcc");
  if (sel) {
    const cur = sel.value;
    sel.innerHTML = '<option value="">新建账号槽位（自动编号）</option>' + acc.map((a) => {
      const text = esc(a.id) + (a.domain ? " (" + esc(a.domain) + ")" : "");
      return '<option value="' + esc(a.id) + '">' + text + "</option>";
    }).join("");
    if (cur && acc.some((a) => a.id === cur)) sel.value = cur;
  }

  const prunedList = (d && d.pruned) || [];
  const sbReady = d && d.standbyReady != null ? Number(d.standbyReady) : null;
  const sbTarget = currentPolicy.standbyTarget != null ? Number(currentPolicy.standbyTarget) : 5;
  if ($("#poolNote")) {
    const sbTxt = (sbReady != null && sbTarget > 0) ? (" · 热备 " + sbReady + "/" + sbTarget) : "";
    $("#poolNote").textContent = (acc.length ? "(" + acc.length + " 个" + sbTxt + ")" : "(空" + sbTxt + ")") +
      (prunedList.length ? " · 已清理 " + prunedList.length + " 个失效号" : "");
  }
  if (sbReady != null) {
    updateStandbyCard(sbReady, sbTarget, wasRunning);
  }

  if (!acc.length) {
    $("#pool").innerHTML = '<tr><td colspan="5" class="small">池是空的，点右上「一键采集入池」自动采集并填满。</td></tr>';
  } else {
    $("#pool").innerHTML = acc.map((a) => {
      const pr = a.profile || {};
      const cap = pr.daily_allowed != null ? pr.daily_allowed : pr.downloadLimit;
      const left = pr.daily_remaining != null ? pr.daily_remaining : null;
      let used = pr.daily_amount != null ? pr.daily_amount : pr.downloadsToday;
      if (used == null && cap != null && left != null) {
        used = Math.max(0, Number(cap) - Number(left));
      }

      let quotaHtml = "—";
      if (cap != null && Number(cap) > 0 && left != null) {
        const leftNum = Math.max(0, Number(left));
        const pct = Math.max(0, Math.min(100, Math.round((leftNum / Number(cap)) * 100)));
        const barCls = pct <= 0 ? "bad" : (pct <= 25 ? "warn" : "");
        quotaHtml = '<div class="qbar-wrap">' +
          '<div class="qbar-txt">剩 ' + esc(String(leftNum)) + " / " + esc(String(cap)) + '</div>' +
          '<div class="qbar-track"><div class="qbar-fill ' + barCls + '" style="width:' + pct + '%"></div></div>' +
          '</div>';
      } else if (used != null && cap != null) {
        quotaHtml = esc(used + " / " + cap);
      }

      const exhausted = left != null && Number(left) <= 0;
      const cls = exhausted ? "warn" : (a.ok ? "ok" : "bad");
      const label = exhausted ? "配额用尽" : (a.ok ? "正常" : "异常");
      const tip = a.error ? '<div class="hint" style="margin-top:3px">' + esc(a.error) + "</div>" : "";
      const needLogin = !a.ok || !a.hasSession || exhausted;

      return '<tr>' +
        '<td class="small" data-label="槽位"><div class="slot-cell"><strong>' + esc(a.id) + '</strong>' +
          (a.label ? '<span class="hint">· ' + esc(a.label) + '</span>' : "") + '</div></td>' +
        '<td class="small mono" data-label="镜像域名">' + esc(a.domain || "—") + '</td>' +
        '<td data-label="今日配额">' + quotaHtml + '</td>' +
        '<td data-label="状态"><div><span class="pill ' + cls + '">' + label + "</span>" + tip + '</div></td>' +
        '<td class="act" data-label="操作"><div class="row-actions">' +
          '<button type="button" class="ghost btn-sm" data-login="' + esc(a.id) + '" data-dom="' + esc(a.domain || "") + '">' +
          (needLogin ? "补登" : "换绑") + "</button>" +
          '<button type="button" class="ghost btn-sm act-del" data-rm="' + esc(a.id) + '">移除</button>' +
        '</div></td></tr>';
    }).join("");
  }

  document.querySelectorAll("#pool button[data-rm]").forEach((b) => {
    b.onclick = () => {
      const id = b.getAttribute("data-rm");
      confirmInline(b, "确认移除?", () => {
        b.disabled = true;
        fetch("/api/pool/account/" + encodeURIComponent(id), { method: "DELETE" })
          .then((res) => res.json())
          .then(() => {
            showToast("已移除槽位 " + id, "warn");
            loadPool();
            hooks.refreshStatus();
            pollPoolLogs(true);
          })
          .catch(() => {
            b.disabled = false;
            showToast("移除失败", "bad");
          });
      });
    };
  });
  document.querySelectorAll("#pool button[data-login]").forEach((b) => {
    b.onclick = () => openLogin(b.getAttribute("data-login"), b.getAttribute("data-dom"));
  });

  updateQuotaSummary();
}

export function loadPool() {
  return api("/api/pool").then(renderPool);
}

export function checkPool() {
  const btn = $("#btnCheckPool");
  const origText = btn ? btn.textContent : "巡检刷新";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "巡检中…";
  }
  return api("/api/pool/check", {}).then((d) => {
    if (btn) {
      btn.disabled = false;
      btn.textContent = origText;
    }
    if (!d || d.ok === false) {
      showToast("巡检账号池失败", "bad");
      return;
    }
    if (Array.isArray(d.accounts)) renderPool(d);
    else loadPool();
    hooks.refreshStatus();
    pollPoolLogs(true);
    const accs = d.accounts || [];
    const okCount = accs.filter((a) => a.ok).length;
    showToast("巡检完成：" + okCount + "/" + accs.length + " 可用", "ok");
  }).catch(() => {
    if (btn) {
      btn.disabled = false;
      btn.textContent = origText;
    }
    showToast("巡检请求失败", "bad");
  });
}

function updateStandbyCard(ready, target, running) {
  const valEl = $("#kpiStandbyAcc");
  const subEl = $("#kpiStandbySub");
  if (!valEl) return;
  if (!target || target <= 0) {
    valEl.textContent = "已关闭";
    if (subEl) subEl.textContent = "可在策略与代理中开启预热";
    return;
  }
  valEl.textContent = ready + " / " + target;
  if (subEl) {
    if (ready >= target) {
      subEl.textContent = "已满额待命 · 缺口 <10ms 秒级晋升";
    } else if (running) {
      subEl.textContent = "正在后台预热补齐中…";
    } else {
      subEl.textContent = "下轮巡检将自动后台补齐";
    }
  }
}

function setConsoleExpanded(expanded) {
  const box = $("#poolConsoleBox");
  const btn = $("#btnToggleConsole");
  const hdr = $("#consoleHeaderToggle");
  if (!box) return;
  box.classList.toggle("is-collapsed", !expanded);
  if (btn) btn.textContent = expanded ? "收起" : "展开";
  if (hdr) hdr.setAttribute("aria-expanded", String(!!expanded));
}

function renderLogs() {
  const body = $("#poolLogBody");
  if (!body) return;
  const errOnly = $("#chkLogErrorsOnly") && $("#chkLogErrorsOnly").checked;
  const filtered = errOnly ? allLogs.filter((x) => x.level === "warn" || x.level === "error") : allLogs;
  const prevEl = $("#consolePreview");
  if (prevEl) {
    const latest = allLogs.length ? allLogs[allLogs.length - 1] : null;
    prevEl.textContent = latest ? ("· " + fmtClock(latest.ts) + " " + (latest.message || "")) : "";
  }
  if (!filtered.length) {
    body.innerHTML = '<div class="log-empty">' +
      (errOnly ? "暂无警告或异常日志。" : "等待采集或巡检事件… 点击「一键采集入池」可实时查看每一步日志输出。") +
      "</div>";
    return;
  }
  const atBottom = (body.scrollHeight - body.scrollTop - body.clientHeight) < 48;
  body.innerHTML = filtered.map((e) => {
    const lvl = e.level || "info";
    const lvlLabel = lvl === "error" ? "ERR" : lvl.toUpperCase();
    return '<div class="log-line log-' + esc(lvl) + '">' +
      '<span class="log-ts">' + esc(fmtClock(e.ts)) + "</span>" +
      '<span class="log-lvl">[' + esc(lvlLabel) + "]</span>" +
      '<span class="log-msg">' + esc(e.message || "") + "</span>" +
      "</div>";
  }).join("");
  if (atBottom) body.scrollTop = body.scrollHeight;
}

function scheduleLogPoll(running) {
  if (logTimer) {
    clearTimeout(logTimer);
    logTimer = null;
  }
  const drawerOpen = !!($("#adminDrawerBackdrop") && !$("#adminDrawerBackdrop").classList.contains("hide"));
  if (!running && !drawerOpen) return;
  if (document.hidden && !running) return;
  logTimer = setTimeout(() => pollPoolLogs(false), running ? 1200 : 6000);
}

export function pollPoolLogs(forceNow) {
  if (forceNow && logTimer) {
    clearTimeout(logTimer);
    logTimer = null;
  }
  return api("/api/pool/logs?after_id=" + logCursor + "&limit=150").then((d) => {
    if (!d || !d.ok) {
      scheduleLogPoll(false);
      return;
    }
    const incoming = d.logs || [];
    if (incoming.length) {
      allLogs = allLogs.concat(incoming);
      if (allLogs.length > 300) allLogs = allLogs.slice(-300);
      logCursor = d.lastId || incoming[incoming.length - 1].id || logCursor;
      renderLogs();
      if (incoming.some((x) => x.level === "ok" && x.stage === "login")) {
        loadPool();
        hooks.refreshStatus();
      }
    } else if (!allLogs.length) {
      renderLogs();
    }

    const running = !!d.running;
    if (d.policy) applyPolicyToUI(d.policy, false);

    const wd = d.watchdog || null;
    if (wd && wd.poolRevision != null) {
      if (lastPoolRevision !== null && wd.poolRevision !== lastPoolRevision) {
        loadPool();
        hooks.refreshStatus();
      }
      lastPoolRevision = wd.poolRevision;
    }

    if ($("#liveConsoleDot")) $("#liveConsoleDot").classList.toggle("running", running);
    if (running) setConsoleExpanded(true);
    if (wd && wd.standbyReady != null) {
      updateStandbyCard(Number(wd.standbyReady), Number(wd.standbyTarget != null ? wd.standbyTarget : currentPolicy.standbyTarget), running);
    }
    if ($("#consoleStatusMeta")) {
      $("#consoleStatusMeta").textContent = running
        ? ("执行中 · 当前 " + (d.alive || 0) + " → 目标 " + (d.goal || currentPolicy.minTarget))
        : ("监督中 · 在线 " + (d.alive || 0) + " / 保底 " + (currentPolicy.minTarget || 10));
    }
    setReplenishState(running, running ? "采集中…" : "一键采集入池");
    if ($("#kpiGuardStatus")) {
      $("#kpiGuardStatus").textContent = running
        ? "正在采集补池…"
        : (currentPolicy.autoReplenish ? ("实时监督 · 每 " + (currentPolicy.watchdogSec || 60) + "s") : "仅手动模式");
    }
    if ($("#kpiGuardSub") && wd) {
      if (!wd.enabled) {
        $("#kpiGuardSub").textContent = "自动保底监督已暂停";
      } else {
        const lastTxt = wd.lastCheckAt ? ("上次巡检 " + fmtClock(wd.lastCheckAt)) : "等待首次巡检";
        const remainSec = wd.nextCheckAt ? Math.max(0, Math.round(wd.nextCheckAt - Date.now() / 1000)) : null;
        const nextTxt = remainSec != null ? (" · 下次 " + remainSec + "s 后") : "";
        $("#kpiGuardSub").textContent = lastTxt + nextTxt;
      }
    }

    if (wasRunning && !running) {
      loadPool();
      hooks.refreshStatus();
    }
    wasRunning = running;
    scheduleLogPoll(running);
  }).catch(() => {
    scheduleLogPoll(false);
  });
}

function triggerReplenish() {
  const addCount = parseInt($("#replenishAddCount") ? $("#replenishAddCount").value : "3", 10) || 3;
  setReplenishState(true, "启动中…");
  api("/api/pool/replenish", { mode: "grow", addCount }).then((r) => {
    if (!r || !r.ok) {
      showToast((r && r.error) || "启动一键采集入池失败", "warn");
      setReplenishState(false, "一键采集入池");
      pollPoolLogs(true);
      return;
    }
    wasRunning = true;
    showToast("已启动一键采集入池（目标新增 +" + addCount + " 个），请看下方实时日志", "ok");
    pollPoolLogs(true);
  }).catch(() => {
    setReplenishState(false, "一键采集入池");
    showToast("请求失败", "bad");
  });
}

function applyPolicyToUI(pol, overwriteInputs) {
  if (!pol) return;
  currentPolicy = Object.assign({}, currentPolicy, pol);
  if ($("#kpiMinTargetSub")) {
    $("#kpiMinTargetSub").textContent = currentPolicy.autoReplenish
      ? ("自动保底基线 ≥ " + currentPolicy.minTarget + " 个")
      : "自动保底已关闭（手动扩容）";
  }
  if ($("#policyBadge")) {
    $("#policyBadge").textContent = currentPolicy.autoReplenish ? "自动补齐已开启" : "已关闭自动补齐";
    $("#policyBadge").className = "pill " + (currentPolicy.autoReplenish ? "ok" : "warn");
  }
  if (overwriteInputs) {
    if ($("#polMinTarget")) $("#polMinTarget").value = String(currentPolicy.minTarget);
    if ($("#polStandbyTarget")) $("#polStandbyTarget").value = String(currentPolicy.standbyTarget != null ? currentPolicy.standbyTarget : 5);
    if ($("#polAddCount")) $("#polAddCount").value = String(currentPolicy.defaultAddCount);
    if ($("#polWatchdogSec")) $("#polWatchdogSec").value = String(Math.max(15, Number(currentPolicy.watchdogSec || 60)));
    if ($("#polMaxPool")) $("#polMaxPool").value = String(currentPolicy.maxPoolSize || 30);
    if ($("#polAutoReplenish")) $("#polAutoReplenish").checked = !!currentPolicy.autoReplenish;
    if ($("#replenishAddCount")) {
      const v = String(currentPolicy.defaultAddCount);
      if (Array.from($("#replenishAddCount").options).some((o) => o.value === v)) {
        $("#replenishAddCount").value = v;
      }
    }
  }
}

export function loadPoolPolicy() {
  return api("/api/pool/policy").then((r) => {
    if (r && r.policy) applyPolicyToUI(r.policy, true);
  }).catch(() => {});
}

function savePoolPolicy() {
  const payload = {
    minTarget: parseInt($("#polMinTarget").value, 10) || 0,
    standbyTarget: parseInt($("#polStandbyTarget") ? $("#polStandbyTarget").value : "5", 10) || 0,
    defaultAddCount: parseInt($("#polAddCount").value, 10) || 3,
    watchdogSec: Math.max(15, parseInt($("#polWatchdogSec").value, 10) || 60),
    maxPoolSize: parseInt($("#polMaxPool").value, 10) || 30,
    autoReplenish: !!$("#polAutoReplenish").checked,
  };
  $("#btnSavePolicy").disabled = true;
  api("/api/pool/policy", payload).then((r) => {
    $("#btnSavePolicy").disabled = false;
    if (r && r.ok && r.policy) {
      applyPolicyToUI(r.policy, true);
      showToast("池保底与扩容策略已保存并生效", "ok");
      pollPoolLogs(true);
    } else {
      showToast("保存策略失败", "bad");
    }
  }).catch(() => {
    $("#btnSavePolicy").disabled = false;
    showToast("保存策略请求失败", "bad");
  });
}

function showModalFeedback(text) {
  if ($("#loginFeedbackWrap")) $("#loginFeedbackWrap").classList.remove("hide");
  if ($("#loginFeedback")) $("#loginFeedback").textContent = text;
}

function doModalQuickAdd() {
  const dom = ($("#domain").value || "").trim();
  const aid = ($("#loginAcc").value || "").trim();
  if (!dom) {
    showToast("请先填写镜像域名", "warn");
    return;
  }
  $("#btnDomain").disabled = true;
  showModalFeedback("正在用域名自动试登并入池…");
  api("/api/pool/quick-add", { domain: dom, id: aid, tryProvision: true, allowFallbackCreds: true })
    .then((r) => {
      $("#btnDomain").disabled = false;
      if (!r || !r.ok) {
        showModalFeedback("失败：" + JSON.stringify(r));
        showToast("自动试登失败", "bad");
        return;
      }
      const msg = "槽位 " + r.account + "（" + r.domain + "）" +
        (r.hasSession ? " · 已成功登录入池" : (" · 已建槽位但未登录" + (r.note ? "：" + r.note : "")));
      showModalFeedback(msg);
      showToast(msg, r.hasSession ? "ok" : "warn");
      loadPool();
      hooks.refreshStatus();
      if (r.hasSession) setTimeout(closeLogin, 700);
    })
    .catch(() => {
      $("#btnDomain").disabled = false;
      showToast("请求失败", "bad");
    });
}

function doModalCookieLogin() {
  const dom = ($("#domain").value || "").trim();
  const ck = ($("#cookies").value || "").trim();
  const aid = ($("#loginAcc").value || "").trim();
  if (!dom) {
    showToast("请填写镜像域名", "warn");
    return;
  }
  if (!ck) {
    doModalQuickAdd();
    return;
  }
  $("#btnCookies").disabled = true;
  showModalFeedback("正在导入 Cookie 并登录…");
  const ensureSlot = aid
    ? Promise.resolve(aid)
    : api("/api/pool/quick-add", { domain: dom, tryProvision: false }).then((r) => (r && r.account) || "");

  ensureSlot.then((slotId) => {
    return api("/api/login", { account: slotId, domain: dom, cookies: ck });
  }).then((r) => {
    $("#btnCookies").disabled = false;
    if (!r) return;
    showModalFeedback((r.out || "") + (r.err || "") || (r.code === 0 ? "登录成功" : "退出码 " + r.code));
    showToast(r.code === 0 ? "Cookie 登录成功" : "登录失败（code=" + r.code + "）", r.code === 0 ? "ok" : "bad");
    loadPool();
    hooks.refreshStatus();
    if (r.code === 0) setTimeout(closeLogin, 700);
  }).catch(() => {
    $("#btnCookies").disabled = false;
    showToast("登录请求失败", "bad");
  });
}

export function initPool(nextHooks) {
  hooks = Object.assign(hooks, nextHooks || {});

  if ($("#btnCheckPool")) $("#btnCheckPool").onclick = checkPool;
  if ($("#btnReplenish")) $("#btnReplenish").onclick = triggerReplenish;
  if ($("#btnOpenImport")) $("#btnOpenImport").onclick = () => openLogin("", "");
  if ($("#btnCloseLogin")) $("#btnCloseLogin").onclick = closeLogin;
  if ($("#loginBackdrop")) {
    $("#loginBackdrop").onclick = (e) => {
      if (e.target === $("#loginBackdrop")) closeLogin();
    };
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("#loginBackdrop") && !$("#loginBackdrop").classList.contains("hide")) {
      closeLogin();
    }
  });

  if ($("#btnDomain")) $("#btnDomain").onclick = doModalQuickAdd;
  if ($("#btnCookies")) $("#btnCookies").onclick = doModalCookieLogin;
  if ($("#chkLogErrorsOnly")) $("#chkLogErrorsOnly").onchange = renderLogs;
  if ($("#btnClearLogs")) {
    $("#btnClearLogs").onclick = () => {
      api("/api/pool/logs/clear", {}).then(() => {
        allLogs = [];
        renderLogs();
        showToast("已清空控制台日志", "ok");
      });
    };
  }
  const toggleConsole = () => {
    const box = $("#poolConsoleBox");
    if (!box) return;
    setConsoleExpanded(box.classList.contains("is-collapsed"));
  };
  if ($("#btnToggleConsole")) $("#btnToggleConsole").onclick = toggleConsole;
  if ($("#consoleHeaderToggle")) {
    $("#consoleHeaderToggle").onclick = toggleConsole;
    $("#consoleHeaderToggle").onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggleConsole();
      }
    };
  }
  if ($("#btnSavePolicy")) $("#btnSavePolicy").onclick = savePoolPolicy;
}
