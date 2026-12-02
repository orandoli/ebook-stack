import { $, api, appState, esc, showToast, confirmInline } from "./api.js";

function showProxyOut(t) {
  const el = $("#proxyOut");
  if (!el) return;
  el.classList.remove("hide");
  el.textContent = t;
}

function updateProxyPanes() {
  const sel = $("#proxyMode");
  if (!sel) return;
  const mode = sel.value;
  if ($("#poolPane")) $("#poolPane").style.display = mode === "pool" ? "" : "none";
  if ($("#clashPane")) $("#clashPane").style.display = mode === "clash" ? "" : "none";
}

function renderProxies(d) {
  appState.lastProxies = d || {};
  const cfg = d || {};
  if ($("#proxyEnabled")) $("#proxyEnabled").checked = !!cfg.enabled;
  if ($("#proxyMode") && cfg.mode) $("#proxyMode").value = cfg.mode;
  const clash = cfg.clash || {};
  if ($("#clashApi") && clash.api) $("#clashApi").value = clash.api;
  if ($("#clashProxyUrl") && clash.proxyUrl && !/\*\*\*/.test(clash.proxyUrl)) {
    $("#clashProxyUrl").value = clash.proxyUrl;
  }
  if ($("#clashGroup") && clash.group) {
    const sel = $("#clashGroup");
    if (!Array.from(sel.options).some((o) => o.value === clash.group)) {
      const op = document.createElement("option");
      op.value = clash.group;
      op.textContent = clash.group;
      sel.appendChild(op);
    }
    sel.value = clash.group;
  }
  if ($("#clashSecret")) {
    $("#clashSecret").placeholder = clash.hasSecret ? "Secret（已设置，留空不改）" : "Secret（留空不改）";
  }

  const list = cfg.proxies || [];
  const okCount = cfg.enabled ? list.filter((p) => p.enabled).length : 0;
  if ($("#proxyNote")) {
    $("#proxyNote").textContent = list.length
      ? (cfg.enabled ? "已启用 · " + okCount + " 个" : "未启用 · " + list.length + " 个")
      : "(未配置)";
  }

  if (!$("#proxyRows")) return;
  if (!list.length) {
    $("#proxyRows").innerHTML = '<tr><td colspan="5" class="small">还没有代理。</td></tr>';
    updateProxyPanes();
    return;
  }

  $("#proxyRows").innerHTML = list.map((p) => {
    const lat = (p.latencyMs != null && p.latencyMs > 0) ? p.latencyMs + "ms" : "";
    const bad = !p.enabled;
    const cls = bad ? "bad" : (p.failCount > 0 ? "warn" : (p.lastOk ? "ok" : "warn"));
    const label = bad ? "已停用" : (p.lastOk ? ("可用 " + lat) : (p.failCount > 0 ? "失败 " + p.failCount : "未测"));
    const tip = p.lastError ? '<div class="hint" style="margin-top:3px">' + esc(p.lastError) + "</div>" : "";
    return '<tr><td class="small" data-label="标识"><div class="slot-cell">' + esc(p.id) +
      (p.label ? '<span class="hint">· ' + esc(p.label) + "</span>" : "") + '</div></td>' +
      '<td class="small mono" data-label="地址">' + esc(p.url) + '</td>' +
      '<td data-label="状态"><div><span class="pill ' + cls + '">' + esc(label) + "</span>" + tip + "</div></td>" +
      '<td class="small num" data-label="失败">' + (p.failCount || 0) + "</td>" +
      '<td class="act" data-label="操作"><div class="row-actions">' +
      '<button type="button" class="ghost btn-sm act-del" data-proxy-rm="' + esc(p.id) + '">移除</button>' +
      "</div></td></tr>";
  }).join("");

  document.querySelectorAll("#proxyRows button[data-proxy-rm]").forEach((b) => {
    b.onclick = () => {
      const pid = b.getAttribute("data-proxy-rm");
      confirmInline(b, "确认移除?", () => {
        b.disabled = true;
        api("/api/proxies/remove", { id: pid })
          .then((r) => {
            if (r) {
              renderProxies(r);
              showToast("已移除代理", "warn");
            }
          })
          .catch(() => { b.disabled = false; });
      });
    };
  });
  updateProxyPanes();
}

export function loadProxies() {
  return api("/api/proxies").then((d) => { if (d) renderProxies(d); }).catch(() => {});
}

function saveProxyCfg() {
  const payload = {
    enabled: !!$("#proxyEnabled").checked,
    mode: $("#proxyMode").value,
    clash: {
      enabled: $("#proxyMode").value === "clash",
      api: $("#clashApi").value.trim(),
      secret: $("#clashSecret").value.trim(),
      proxyUrl: $("#clashProxyUrl").value.trim(),
      group: $("#clashGroup").value.trim(),
    },
  };
  api("/api/proxies/config", payload).then((r) => {
    if (!r) return;
    if (r.detail) {
      showProxyOut("保存失败：" + r.detail);
      showToast("保存代理配置失败", "bad");
      return;
    }
    $("#clashSecret").value = "";
    renderProxies(r);
    showProxyOut("已保存（" + (r.enabled ? ("已启用 · " + r.mode) : "未启用") + "）");
    showToast("代理配置已保存", "ok");
  });
}

function addProxy() {
  const url = $("#proxyUrl").value.trim();
  const label = $("#proxyLabel").value.trim();
  if (!url) {
    showProxyOut("先填代理地址，例如 http://host.docker.internal:7897");
    showToast("请先填写代理地址", "warn");
    return;
  }
  api("/api/proxies/add", { url, label }).then((r) => {
    if (!r) return;
    if (r.detail) {
      showProxyOut("添加失败：" + r.detail);
      showToast("添加代理失败", "bad");
      return;
    }
    $("#proxyUrl").value = "";
    $("#proxyLabel").value = "";
    renderProxies(r);
    showProxyOut("已加入代理");
    showToast("已添加代理节点", "ok");
  });
}

function testProxies() {
  $("#btnTestProxy").disabled = true;
  showProxyOut("正在测速…");
  api("/api/proxies/test", {}).then((r) => {
    $("#btnTestProxy").disabled = false;
    if (!r) return;
    const rows = r.results || [];
    if (!rows.length) {
      showProxyOut("没有配置可测的代理");
      return;
    }
    showProxyOut(rows.map((x) => {
      const mark = x.ok ? "✓" : "✗";
      const extra = x.ok ? ((x.latencyMs || 0) + "ms") : (x.error || "失败");
      return mark + " " + (x.id || "clash") + "  " + (x.url || "") + "  -> " + extra;
    }).join("\n"));
    showToast("代理测速完成", "ok");
    loadProxies();
  }).catch(() => {
    $("#btnTestProxy").disabled = false;
  });
}

function loadClashGroups() {
  const apiUrl = $("#clashApi").value.trim();
  if (!apiUrl) {
    showProxyOut("先填 Clash Controller API 地址");
    showToast("请先填 Clash Controller API 地址", "warn");
    return;
  }
  $("#btnClashGroups").disabled = true;
  api("/api/proxies/config", {
    enabled: !!$("#proxyEnabled").checked,
    mode: $("#proxyMode").value,
    clash: {
      enabled: $("#proxyMode").value === "clash",
      api: apiUrl,
      secret: $("#clashSecret").value.trim(),
      proxyUrl: $("#clashProxyUrl").value.trim(),
      group: $("#clashGroup").value.trim(),
    },
  }).then(() => api("/api/proxies/clash-groups")).then((r) => {
    $("#btnClashGroups").disabled = false;
    if (!r || !r.ok) {
      showProxyOut("读取 Clash 策略组失败：" + ((r && r.error) || "连不上 Controller API"));
      showToast("读取 Clash 分组失败", "bad");
      return;
    }
    const sel = $("#clashGroup");
    const cur = sel.value;
    sel.innerHTML = '<option value="">（请选择策略组）</option>' +
      (r.groups || []).map((g) => '<option value="' + esc(g.name) + '">' + esc(g.name) +
        "（当前: " + esc(g.now || "?") + "，共 " + (g.count || 0) + " 节点）</option>").join("");
    if (cur && Array.from(sel.options).some((o) => o.value === cur)) sel.value = cur;
    showProxyOut("读取到 " + (r.groups || []).length + " 个可切换策略组");
    showToast("读取到 " + (r.groups || []).length + " 个策略组", "ok");
  }).catch(() => {
    $("#btnClashGroups").disabled = false;
  });
}

function probeSingleDomain() {
  const dom = $("#probeDomainInput").value.trim();
  if (!dom) {
    showToast("请先输入要体检的域名", "warn");
    return;
  }
  const btn = $("#btnProbeDomain");
  const out = $("#probeOut");
  btn.disabled = true;
  btn.textContent = "探测中…";
  out.classList.remove("hide");
  out.innerHTML = '<span class="small">正在探测 ' + esc(dom) + ' …</span>';
  api("/api/probe", { domain: dom }).then((r) => {
    btn.disabled = false;
    btn.textContent = "开始探测";
    if (!r) {
      out.innerHTML = '<span class="pill bad">请求失败</span>';
      return;
    }
    const ok = !!r.ok;
    out.innerHTML = '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">' +
      '<span class="pill ' + (ok ? "ok" : "bad") + '">' + esc(r.verdict || (ok ? "ok" : "fail")) + '</span>' +
      '<span class="mono small">' + esc(r.domain || dom) + '</span>' +
      '</div>' +
      '<div class="small" style="margin-top:6px">' + esc(r.detail || r.label || "") + '</div>';
  }).catch(() => {
    btn.disabled = false;
    btn.textContent = "开始探测";
    out.innerHTML = '<span class="pill bad">探测请求异常</span>';
  });
}

function runDoctor() {
  const box = $("#doctorBox");
  const out = $("#doctorOut");
  if (box) box.classList.remove("hide");
  if (out) out.textContent = "探活中，稍等 5–15 秒…";
  $("#btnDoctor").disabled = true;
  api("/api/doctor").then((d) => {
    $("#btnDoctor").disabled = false;
    if (!d) return;
    if (out) {
      const text = (d.raw || ((d.out || "") + (d.err || ""))).trim();
      out.textContent = text || "（自检完成，无输出）";
    }
    showToast("域名探活完成", "ok");
  }).catch(() => {
    $("#btnDoctor").disabled = false;
  });
}

export function initNetwork() {
  if ($("#proxyMode")) $("#proxyMode").onchange = updateProxyPanes;
  if ($("#btnSaveProxy")) $("#btnSaveProxy").onclick = saveProxyCfg;
  if ($("#btnAddProxy")) $("#btnAddProxy").onclick = addProxy;
  if ($("#btnTestProxy")) $("#btnTestProxy").onclick = testProxies;
  if ($("#btnClashGroups")) $("#btnClashGroups").onclick = loadClashGroups;
  if ($("#btnProbeDomain")) $("#btnProbeDomain").onclick = probeSingleDomain;
  if ($("#probeDomainInput")) {
    $("#probeDomainInput").onkeydown = (e) => { if (e.key === "Enter") probeSingleDomain(); };
  }
  if ($("#btnDoctor")) $("#btnDoctor").onclick = runDoctor;
}
