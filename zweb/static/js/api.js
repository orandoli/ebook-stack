export const appState = {
  lastPool: null,
  lastDomains: null,
  lastProxies: null,
  lastStatus: null,
  currentUser: null,
  authInfo: null,
  activeView: "search",
};

let lastAuthToastAt = 0;
const dialogFocusStack = [];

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

/**
 * Two-step inline confirmation for destructive actions (no native window.confirm popups).
 * First click arms the button for 3 seconds; second click executes onConfirm().
 */
export function confirmInline(btn, confirmLabel, onConfirm) {
  if (!btn) return;
  if (btn.dataset.armed === "1") {
    if (btn._armTimer) {
      clearTimeout(btn._armTimer);
      btn._armTimer = null;
    }
    delete btn.dataset.armed;
    btn.classList.remove("btn-confirm-del");
    if (btn._origAria !== undefined) {
      if (btn._origAria === null) btn.removeAttribute("aria-label");
      else btn.setAttribute("aria-label", btn._origAria);
    }
    onConfirm();
    return;
  }
  btn._origHtml = btn.innerHTML;
  btn._origAria = btn.getAttribute("aria-label");
  btn.dataset.armed = "1";
  btn.classList.add("btn-confirm-del");
  btn.textContent = confirmLabel || "确认删除?";
  btn.setAttribute("aria-label", confirmLabel || "再次点击确认删除");
  btn._armTimer = setTimeout(() => {
    btn._armTimer = null;
    delete btn.dataset.armed;
    btn.classList.remove("btn-confirm-del");
    if (btn._origHtml !== undefined) btn.innerHTML = btn._origHtml;
    if (btn._origAria === null) btn.removeAttribute("aria-label");
    else if (btn._origAria !== undefined) btn.setAttribute("aria-label", btn._origAria);
  }, 3000);
}

function getFocusableElements(container) {
  if (!container) return [];
  const sel = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  return Array.from(container.querySelectorAll(sel)).filter((el) => {
    if (el.closest(".hide")) return false;
    return el.offsetParent !== null;
  });
}

export function openDialogFocus(dialogEl, initialFocusEl) {
  if (!dialogEl) return;
  const existingIdx = dialogFocusStack.findIndex((item) => item.dialogEl === dialogEl);
  if (existingIdx !== -1) {
    const old = dialogFocusStack.splice(existingIdx, 1)[0];
    dialogEl.removeEventListener("keydown", old.onKeydown);
  }
  const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const onKeydown = (e) => {
    if (e.key !== "Tab") return;
    const items = getFocusableElements(dialogEl);
    if (!items.length) {
      e.preventDefault();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey) {
      if (document.activeElement === first || !dialogEl.contains(document.activeElement)) {
        e.preventDefault();
        last.focus();
      }
    } else if (document.activeElement === last || !dialogEl.contains(document.activeElement)) {
      e.preventDefault();
      first.focus();
    }
  };
  dialogEl.addEventListener("keydown", onKeydown);
  dialogFocusStack.push({ dialogEl, opener, onKeydown });

  requestAnimationFrame(() => {
    const target = initialFocusEl && initialFocusEl.offsetParent !== null
      ? initialFocusEl
      : getFocusableElements(dialogEl)[0];
    if (target) {
      target.focus();
    } else {
      if (!dialogEl.hasAttribute("tabindex")) dialogEl.setAttribute("tabindex", "-1");
      dialogEl.focus();
    }
  });
}

export function closeDialogFocus(dialogEl) {
  const idx = dialogEl
    ? dialogFocusStack.findIndex((item) => item.dialogEl === dialogEl)
    : dialogFocusStack.length - 1;
  if (idx === -1) return;
  const entry = dialogFocusStack.splice(idx, 1)[0];
  entry.dialogEl.removeEventListener("keydown", entry.onKeydown);
  if (entry.opener && entry.opener.isConnected && entry.opener.offsetParent !== null) {
    entry.opener.focus();
  }
}

export function hasOpenOverlay() {
  const ids = [
    "#adminDrawerBackdrop",
    "#loginBackdrop",
    "#updateModalBackdrop",
    "#authOverlay",
    "#pwdModalBackdrop",
    "#readerOverlay",
  ];
  return ids.some((id) => {
    const el = $(id);
    return !!(el && !el.classList.contains("hide"));
  });
}

function handleUnauthorized(r, data) {
  const detail = data && data.detail ? String(data.detail) : "";
  if (detail === "need login") {
    window.dispatchEvent(new CustomEvent("zweb:auth-required"));
    return;
  }
  const stateEl = $("#state");
  if (stateEl) {
    stateEl.innerHTML = '<span class="dot"></span><span>需认证</span>';
  }
  const now = Date.now();
  if (now - lastAuthToastAt > 5000) {
    lastAuthToastAt = now;
    showToast("需要登录认证，请重新登录后重试", "bad");
  }
}

export function api(path, body, methodOverride) {
  const opt = body === undefined
    ? (methodOverride ? { method: methodOverride } : {})
    : {
        method: methodOverride || "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      };
  return fetch(path, opt).then(async (r) => {
    const data = await r.json().catch(() => null);
    if (r.status === 401) {
      handleUnauthorized(r, data);
      return null;
    }
    if (r.status === 403 && data && data.detail) {
      showToast(String(data.detail), "warn");
    }
    return data;
  });
}

export function apiDelete(path) {
  return api(path, undefined, "DELETE");
}

export function apiUpload(path, file) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  }).then(async (r) => {
    const data = await r.json().catch(() => null);
    if (r.status === 401) {
      handleUnauthorized(r, data);
      return null;
    }
    return data;
  });
}
