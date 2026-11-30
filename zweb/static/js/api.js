export const appState = {
  lastPool: null,
  lastDomains: null,
  lastProxies: null,
  lastStatus: null,
};

export function $(selector) {
  return document.querySelector(selector);
}

export function esc(s) {
  return String(s).replace(/[<>&"]/g, (c) => ({
    "<": "&lt;",
    ">": "&gt;",
    "&": "&amp;",
    '"': "&quot;",
  }[c]));
}

export function fmt(n) {
  const num = Number(n) || 0;
  return num > 1048576 ? (num / 1048576).toFixed(1) + " MB" : Math.round(num / 1024) + " KB";
}

export function hostOf(u) {
  return String(u || "").replace(/^https?:\/\//, "").replace(/\/.*$/, "").split(":")[0].toLowerCase();
}

export function fmtTime(ts) {
  if (ts === null || ts === undefined || ts === "") return "—";
  const n = Number(ts);
  if (!isFinite(n) || n <= 0) return "—";
  const d = new Date(n * 1000);
  if (isNaN(d.getTime())) return "—";
  const p = (x) => (x < 10 ? "0" : "") + x;
  return (
    p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " +
    p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds())
  );
}

export function showToast(msg, type) {
  const wrap = $("#toastWrap");
  if (!wrap) return;
  const el = document.createElement("div");
  el.className = "toast" + (type ? " " + type : "");
  el.textContent = String(msg || "");
  wrap.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity .2s ease";
    setTimeout(() => {
      if (el.parentNode) el.parentNode.removeChild(el);
    }, 220);
  }, 3400);
}

export function api(path, body) {
  const opt = body === undefined
    ? {}
    : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      };
  return fetch(path, opt).then((r) => {
    if (r.status === 401) {
      const stateEl = $("#state");
      if (stateEl) {
        stateEl.innerHTML = '<span class="dot"></span>需要 HTTP 认证，检查 ZWEB_USER / ZWEB_PASS';
      }
      return null;
    }
    return r.json().catch(() => null);
  });
}
