import { $, api, appState, esc, fmtTime, hostOf, showToast } from "./api.js";
import { loadPool, openLogin, poolIndex, quickAdd, showHarvestOut } from "./pool.js";

let hooks = {
  refreshStatus: () => {},
  switchView: () => {},
};

// --------------------------- 域名清单与采集 ---------------------------

export function renderDomains(d) {
  appState.lastDomains = d || { checked: [] };
  const rows = (appState.lastDomains && appState.lastDomains.checked) || [];
  const okDomainsCount = (appState.lastDomains.ok || []).length;
  if ($("#kpiOkDomains")) $("#kpiOkDomains").textContent = String(okDomainsCount);

  if (!rows.length) {
    $("#domainRows").innerHTML = '<tr><td colspan="5" class="small">还没有采集结果。</td></tr>';
    $("#btnAddAllOk").disabled = true;
    return;
  }
  const idx = poolIndex();
  let pendingOk = 0;

  $("#domainRows").innerHTML = rows.map((c) => {
    const verdictOk = c.ok ? "ok" : "bad";
    const name = String(c.domain || "").replace(/^https?:\/\//, "");
    const h = hostOf(c.domain);
    const inPool = idx[h];
    const when = c.checkedAt || appState.lastDomains.finishedAt;

    let act;
    if (inPool && inPool.ok) {
      act = '<span class="pill ok">已在池中</span>';
    } else if (inPool) {
      act = '<span class="pill run">已在池中</span> ' +
        '<button type="button" class="ghost btn-sm" data-login="' + esc(inPool.id) + '" data-dom="' + esc(c.domain) + '">去登录</button>';
    } else {
      if (c.ok) pendingOk++;
      const ents = (appState.lastDomains && appState.lastDomains.entries) || {};
      const ent = ents[h] || ents[c.domain] || {};
      const hasCred = ((ent.accounts || []).length > 0);
      let addText;
      let addTitle;
      if (hasCred) {
        addText = "加入池";
        addTitle = "已有采集凭据，点击自动登录入池";
      } else if (c.ok) {
        addText = "加入池（自动试登）";
        addTitle = "无专属凭据，将自动尝试从采集库复用 Cookie 登录，失败再手动补登";
      } else {
        addText = "加入池（需登录）";
        addTitle = "域名当前不可用，入池后需手动导入 Cookie";
      }
      act = '<button type="button" class="' + (c.ok ? "" : "ghost ") + 'btn-sm" data-add="' + esc(c.domain) +
        '" title="' + esc(addTitle) + '">' + esc(addText) + "</button>";
    }

    return '<tr><td class="small mono" data-label="域名">' + esc(name) + "</td>" +
      '<td data-label="判定"><span class="pill ' + verdictOk + '">' + esc(c.verdict || "?") + "</span></td>" +
      '<td class="small" data-label="说明">' + esc(c.detail || c.label || "") + "</td>" +
      '<td class="small num" data-label="采集时间">' + esc(fmtTime(when)) + "</td>" +
      '<td class="act" data-label="操作">' + act + "</td></tr>";
  }).join("");

  document.querySelectorAll("#domainRows button[data-add]").forEach((b) => {
    b.onclick = () => {
      const dom = b.getAttribute("data-add");
      const origText = b.textContent;
      b.disabled = true;
      b.textContent = "加入中…";
      quickAdd(dom).then((r) => {
        if (!r || !r.ok) {
          b.disabled = false;
          b.textContent = origText;
          showHarvestOut("加入失败：" + JSON.stringify(r));
          showToast("加入池失败", "bad");
          return;
        }
        let msg = "已加入池：" + r.account + "（" + r.domain + "）";
        if (r.provisioned) msg += " · 已自动登录";
        else if (r.hasSession) msg += " · 已有会话";
        else msg += " · 未登录，请补登" + (r.note ? "（" + r.note + "）" : "");
        showHarvestOut(msg);
        showToast(msg, r.hasSession ? "ok" : "warn");
        loadPool();
        hooks.refreshStatus();
        if (!r.hasSession) openLogin(r.account, r.domain);
      });
    };
  });
  document.querySelectorAll("#domainRows button[data-login]").forEach((b) => {
    b.onclick = () => {
      openLogin(b.getAttribute("data-login"), b.getAttribute("data-dom"));
    };
  });

  $("#btnAddAllOk").disabled = pendingOk === 0;
  $("#harvNote").textContent = (appState.lastDomains.ok || []).length
    ? "可用 " + appState.lastDomains.ok.length + " 个 · 历史 " + (appState.lastDomains.historyCount || 0) + " 次" +
      (appState.lastDomains.finishedAt ? " · 采集于 " + fmtTime(appState.lastDomains.finishedAt) : "")
    : "无可用域名";
}

export function loadDomains() {
  api("/api/harvest-state").then((hs) => {
    if (!hs || !hs.state) return;
    const st = hs.state;
    if (st.running) {
      $("#harvOut").classList.remove("hide");
      $("#harvOut").textContent = (st.trigger && st.trigger.startsWith("auto-replenish")
        ? "自动补齐中（目标 " + (st.targetSize || 3) + " 个）…"
        : "采集中…");
      $("#btnHarvest").disabled = true;
      pollHarvest();
    }
  }).catch(() => {});
  return api("/api/domains").then((d) => {
    if (!d) return;
    renderDomains(d);
    if (!d.latest) $("#harvNote").textContent = "还没采集过 · 自动保底 3 账号";
    else $("#harvNote").textContent += " · 自动保底 3 账号";
  });
}

function addAllOk() {
  if (!appState.lastDomains) {
    loadDomains();
    return;
  }
  const idx = poolIndex();
  const todo = (appState.lastDomains.checked || []).filter((c) => c.ok && !idx[hostOf(c.domain)]);
  if (!todo.length) {
    showHarvestOut("没有需要入池的可用域名");
    return;
  }

  $("#btnAddAllOk").disabled = true;
  showHarvestOut("正在加入 " + todo.length + " 个域名…");
  const lines = [];
  let i = 0;

  function step() {
    if (i >= todo.length) {
      showHarvestOut("批量入池完成：\n" + lines.join("\n"));
      showToast("批量入池完成（" + todo.length + " 个）", "ok");
      loadPool();
      hooks.refreshStatus();
      return;
    }
    const dom = todo[i++];
    quickAdd(dom.domain).then((r) => {
      if (!r || !r.ok) {
        lines.push("✗ " + dom.domain + "：" + JSON.stringify(r).slice(0, 80));
      } else {
        lines.push((r.provisioned || r.hasSession ? "✓ " : "△ ") + r.domain +
          " → " + r.account + (r.hasSession ? "（已登录）" : "（需补登）"));
      }
      showHarvestOut("进行中 " + i + "/" + todo.length + "…\n" + lines.join("\n"));
      step();
    });
  }
  step();
}

function pollHarvest() {
  api("/api/harvest-state").then((d) => {
    if (!d) return;
    const st = d.state || {};
    if (st.running) {
      $("#harvOut").textContent = "采集中… 已运行 " +
        Math.round(Date.now() / 1000 - (st.since || 0)) + " 秒";
      setTimeout(pollHarvest, 3000);
      return;
    }
    $("#btnHarvest").disabled = false;
    if (st.error) {
      $("#harvOut").textContent = "失败：" + st.error;
      showToast("采集失败：" + st.error, "bad");
    } else {
      $("#harvOut").textContent = "完成：拿到 " + (st.accounts || 0) + " 个账号，可用域名 " +
        ((st.ok || []).join(", ") || "无") +
        (st.fed && st.fed.length ? "，已入池 " + st.fed.join(",") : "") +
        (st.lastAt ? " · 完成于 " + fmtTime(st.lastAt) : "");
      showToast("采集完成，拿到 " + (st.accounts || 0) + " 个账号", "ok");
    }
    loadDomains();
    loadPool();
    hooks.refreshStatus();
  });
}

function runHarvest() {
  const n = parseInt($("#harvCount").value, 10) || 20;
  $("#btnHarvest").disabled = true;
  $("#harvOut").classList.remove("hide");
  $("#harvOut").textContent = "采集中（约 " + Math.ceil((n * 1.8) / 4) + " 秒）…";
  showToast("已启动入口采集（" + n + " 轮）", "ok");
  api("/api/harvest", { count: n, workers: 4 }).then((r) => {
    if (!r || !r.ok) {
      $("#harvOut").textContent = "启动失败：" + JSON.stringify(r);
      $("#btnHarvest").disabled = false;
      return;
    }
    pollHarvest();
  });
}

// --------------------------- 代理池 ---------------------------

function showProxyOut(t) {
  const el = $("#proxyOut");
  if (!el) return;
  el.classList.remove("hide");
  el.textContent = t;
}

function updateProxyPanes() {
  const mode = $("#proxyMode").value;
  $("#poolPane").style.display = mode === "pool" ? "" : "none";
  $("#clashPane").style.display = mode === "clash" ? "" : "none";
}

function renderProxies(d) {
  appState.lastProxies = d || {};
  const cfg = d || {};
  $("#proxyEnabled").checked = !!cfg.enabled;
  if (cfg.mode) $("#proxyMode").value = cfg.mode;
  const clash = cfg.clash || {};
  if (clash.api) $("#clashApi").value = clash.api;
  if (clash.proxyUrl && !/\*\*\*/.test(clash.proxyUrl)) $("#clashProxyUrl").value = clash.proxyUrl;
  if (clash.group) {
    const sel = $("#clashGroup");
    if (!Array.from(sel.options).some((o) => o.value === clash.group)) {
      const op = document.createElement("option");
      op.value = clash.group;
      op.textContent = clash.group;
      sel.appendChild(op);
    }
    sel.value = clash.group;
  }
  $("#clashSecret").placeholder = clash.hasSecret ? "Secret（已设置，留空不改）" : "Secret（留空不改）";

  const list = cfg.proxies || [];
  const okCount = cfg.enabled ? list.filter((p) => p.enabled).length : 0;
  $("#proxyNote").textContent = list.length
    ? (cfg.enabled ? "已启用 · " + okCount + " 个" : "未启用 · " + list.length + " 个")
    : "(空)";
  const badgeText = cfg.enabled
    ? (cfg.mode === "clash" ? "Clash" : okCount + "代理")
    : "直连";
  if ($("#navProxyBadge")) $("#navProxyBadge").textContent = badgeText;
  if ($("#mobProxyBadge")) $("#mobProxyBadge").textContent = badgeText;

  if (!list.length) {
    $("#proxyRows").innerHTML = '<tr><td colspan="5" class="small">还没有代理。填一个地址加进来。</td></tr>';
    updateProxyPanes();
    return;
  }

  $("#proxyRows").innerHTML = list.map((p) => {
    const lat = (p.latencyMs != null && p.latencyMs > 0) ? p.latencyMs + "ms" : "";
    const bad = !p.enabled;
    const cls = bad ? "bad" : (p.failCount > 0 ? "run" : (p.lastOk ? "ok" : "run"));
    const label = bad ? "已停用" : (p.lastOk ? ("可用 " + lat) : (p.failCount > 0 ? "失败 " + p.failCount : "未测"));
    const tip = p.lastError ? '<div class="hint" style="margin-top:3px">' + esc(p.lastError) + "</div>" : "";
    return '<tr><td class="small" data-label="标识">' + esc(p.id) + (p.label ? " · " + esc(p.label) : "") +
      '</td><td class="small mono" data-label="地址">' + esc(p.url) + '</td>' +
      '<td data-label="状态"><div><span class="pill ' + cls + '">' + esc(label) + "</span>" + tip + "</div></td>" +
      '<td class="small num" data-label="失败">' + (p.failCount || 0) + "</td>" +
      '<td class="act" data-label="操作"><button type="button" class="ghost btn-sm" data-proxy-rm="' + esc(p.id) + '">移除</button></td></tr>';
  }).join("");

  document.querySelectorAll("#proxyRows button[data-proxy-rm]").forEach((b) => {
    b.onclick = () => {
      b.disabled = true;
      api("/api/proxies/remove", { id: b.getAttribute("data-proxy-rm") })
        .then((r) => {
          if (r) {
            renderProxies(r);
            showToast("已移除代理", "warn");
          }
        })
        .catch(() => { b.disabled = false; });
    };
  });
  updateProxyPanes();
}

export function loadProxies() {
  return api("/api/proxies").then((d) => { if (d) renderProxies(d); }).catch(() => {});
}

function saveProxyCfg() {
  const btn = $("#btnSaveProxy");
  btn.disabled = true;
  const payload = {
    enabled: $("#proxyEnabled").checked,
    mode: $("#proxyMode").value,
    clash: {
      enabled: $("#proxyMode").value === "clash",
      api: $("#clashApi").value.trim(),
      secret: $("#clashSecret").value,
      proxyUrl: $("#clashProxyUrl").value.trim(),
      group: $("#clashGroup").value,
    },
  };
  api("/api/proxies/config", payload).then((r) => {
    btn.disabled = false;
    if (r && r.ok !== false) {
      $("#clashSecret").value = "";
      renderProxies(r);
      showProxyOut("设置已保存");
      showToast("代理设置已保存", "ok");
      hooks.refreshStatus();
    } else {
      showProxyOut("保存失败：" + JSON.stringify(r));
      showToast("代理设置保存失败", "bad");
    }
  }).catch((e) => {
    btn.disabled = false;
    showProxyOut("保存失败：" + e);
    showToast("代理设置保存失败", "bad");
  });
}

function addProxy() {
  const url = $("#proxyUrl").value.trim();
  if (!url) {
    showProxyOut("请填代理地址");
    return;
  }
  const btn = $("#btnAddProxy");
  btn.disabled = true;
  api("/api/proxies/add", { url, label: $("#proxyLabel").value.trim() }).then((r) => {
    btn.disabled = false;
    if (r && r.ok !== false) {
      $("#proxyUrl").value = "";
      $("#proxyLabel").value = "";
      renderProxies(r);
      showProxyOut("已添加代理");
      showToast("已添加代理", "ok");
    } else {
      showProxyOut("添加失败：" + JSON.stringify(r));
      showToast("添加代理失败", "bad");
    }
  }).catch((e) => {
    btn.disabled = false;
    showProxyOut("添加失败：" + e);
  });
}

function testProxy() {
  const btn = $("#btnTestProxy");
  btn.disabled = true;
  showProxyOut("测速中…");
  api("/api/proxies/test", {}).then((r) => {
    btn.disabled = false;
    if (!r) {
      showProxyOut("测速失败");
      return;
    }
    const rows = (r.results || []).map((x) =>
      (x.ok ? "✓ " : "✗ ") + x.id + "  " + (x.latencyMs != null ? x.latencyMs + "ms" : "—") +
      (x.error ? "  " + String(x.error).slice(0, 80) : "")
    );
    showProxyOut("测速结果：\n" + (rows.join("\n") || r.note || "无"));
    showToast(r.ok ? "代理测速完成" : "代理测速全部未通", r.ok ? "ok" : "warn");
    loadProxies();
  }).catch((e) => {
    btn.disabled = false;
    showProxyOut("测速失败：" + e);
  });
}

function loadClashGroups() {
  const btn = $("#btnClashGroups");
  btn.disabled = true;
  showProxyOut("读取分组中…");
  api("/api/proxies/clash-groups").then((r) => {
    btn.disabled = false;
    if (!r) {
      showProxyOut("读取失败");
      return;
    }
    if (!r.ok) {
      showProxyOut("读取失败：" + (r.error || ""));
      return;
    }
    const sel = $("#clashGroup");
    const cur = sel.value;
    sel.innerHTML = '<option value="">（未选择）</option>' + (r.groups || []).map((g) =>
      '<option value="' + esc(g.name) + '">' + esc(g.name) +
      " · " + esc(g.type) + (g.now ? " → " + esc(g.now) : "") + "</option>"
    ).join("");
    if (cur) sel.value = cur;
    showProxyOut("读到 " + (r.groups || []).length + " 个策略组");
    showToast("已读取 Clash 策略组", "ok");
  }).catch((e) => {
    btn.disabled = false;
    showProxyOut("读取失败：" + e);
  });
}

// --------------------------- 单域名探测与 Doctor ---------------------------

function probeSingleDomain() {
  const dom = $("#probeDomainInput").value.trim();
  if (!dom) {
    showToast("请先输入要探测的域名", "warn");
    return;
  }
  const btn = $("#btnProbeDomain");
  const box = $("#probeOut");
  btn.disabled = true;
  box.classList.remove("hide");
  box.innerHTML = '<div class="small">正在探测 ' + esc(dom) + '…</div>';
  api("/api/probe", { domain: dom }).then((r) => {
    btn.disabled = false;
    if (!r) {
      box.innerHTML = '<div class="small">探测请求失败</div>';
      return;
    }
    const cls = r.ok ? "ok" : "bad";
    const checksHtml = (r.checks || []).map((c) =>
      '<div class="probe-step">' +
        '<span><strong class="mono">' + esc(c.step || "") + '</strong>' +
        (c.status ? ' · HTTP ' + esc(c.status) : '') +
        (c.server ? ' · ' + esc(c.server) : '') +
        '</span>' +
        '<span class="pill ' + (c.ok ? "ok" : "bad") + '">' + esc(c.verdict || (c.ok ? "OK" : "FAIL")) + '</span>' +
      '</div>' +
      (c.detail || c.error ? '<div class="hint" style="padding:0 4px">' + esc(c.detail || c.error) + '</div>' : '')
    ).join("");
    box.innerHTML =
      '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">' +
        '<strong class="mono">' + esc(r.domain || dom) + '</strong>' +
        '<span class="pill ' + cls + '">' + esc((r.label || r.verdict || "未知") + " (" + (r.verdict || "?") + ")") + '</span>' +
      '</div>' +
      (r.detail ? '<div class="small" style="margin-top:6px">' + esc(r.detail) + '</div>' : '') +
      (r.advice ? '<div class="hint" style="margin-top:4px">建议：' + esc(r.advice) + '</div>' : '') +
      (checksHtml ? '<div class="probe-steps">' + checksHtml + '</div>' : '');
    showToast((r.host || dom) + " 探测：" + (r.label || r.verdict), r.ok ? "ok" : "warn");
  }).catch((e) => {
    btn.disabled = false;
    box.innerHTML = '<div class="small">探测出错：' + esc(e) + '</div>';
  });
}

function showDoctor() {
  hooks.switchView("network");
  $("#doctorBox").classList.remove("hide");
  $("#doctorOut").textContent = "探测中，最多两分钟…";
  api("/api/doctor").then((d) => {
    if (!d) return;
    $("#doctorOut").textContent =
      (d.domains.length ? "候选域名：\n" + d.domains.join("\n") + "\n\n" : "") + d.raw;
    showToast("Doctor 探活完成", d.code === 0 ? "ok" : "warn");
  });
}

export function initNetwork(callbacks) {
  if (callbacks) {
    if (callbacks.refreshStatus) hooks.refreshStatus = callbacks.refreshStatus;
    if (callbacks.switchView) hooks.switchView = callbacks.switchView;
  }

  $("#btnHarvest").onclick = runHarvest;
  $("#btnDomains").onclick = loadDomains;
  $("#btnAddAllOk").onclick = addAllOk;

  $("#btnSaveProxy").onclick = saveProxyCfg;
  $("#btnAddProxy").onclick = addProxy;
  $("#btnTestProxy").onclick = testProxy;
  $("#btnClashGroups").onclick = loadClashGroups;
  $("#proxyMode").onchange = updateProxyPanes;
  ["#proxyUrl", "#proxyLabel"].forEach((sel) => {
    const el = document.querySelector(sel);
    if (el) {
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          addProxy();
        }
      });
    }
  });

  $("#btnProbeDomain").onclick = probeSingleDomain;
  $("#probeDomainInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      probeSingleDomain();
    }
  });
  $("#btnDoctor").onclick = showDoctor;
}
