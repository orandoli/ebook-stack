import {
  $,
  api,
  apiDelete,
  appState,
  esc,
  fmtTime,
  showToast,
  confirmInline,
  openDialogFocus,
  closeDialogFocus,
} from "./api.js";

const AUTH_CHANNEL_NAME = "ebook_stack_library";
const USER_SCOPED_PREFIXES = [
  "ebook_books_search_hist_v2:",
  "ebook_zweb_recent_q_v2:",
  "ebook_zweb_reading_goal_v2:",
  "ebook_zweb_reader_v21_prefs:",
];

let authCallbacks = {
  portal: "reader",
  onBeforeLogout: null,
  onAuthenticated: null,
  onLoggedOut: null,
  onAuthChange: null,
  onOpenUsersTab: null,
};
let authOverlayMode = "login"; // "login" | "setup"
let authOverlayDismissible = false;
let authEventsBound = false;
let authBroadcastCh = null;

function clearUserLocalStorage(uid) {
  if (!uid) return;
  USER_SCOPED_PREFIXES.forEach((prefix) => {
    try { localStorage.removeItem(prefix + uid); } catch (_) { }
  });
}

function broadcastAuthChanged() {
  if (typeof BroadcastChannel === "undefined") return;
  try {
    if (!authBroadcastCh) authBroadcastCh = new BroadcastChannel(AUTH_CHANNEL_NAME);
    authBroadcastCh.postMessage({ type: "auth-changed" });
  } catch (_) { }
}

function setAuthError(msg) {
  const el = $("#authErr");
  if (!el) return;
  if (!msg) {
    el.textContent = "";
    el.classList.add("hide");
  } else {
    el.textContent = String(msg);
    el.classList.remove("hide");
  }
}

export function openAuthOverlay(mode, dismissible) {
  authOverlayMode = mode === "setup" ? "setup" : "login";
  authOverlayDismissible = !!dismissible;
  const ov = $("#authOverlay");
  if (!ov) return;
  const isSetup = authOverlayMode === "setup";
  const isAdminPortal = authCallbacks.portal === "admin";
  const isUnifiedPortal = authCallbacks.portal === "unified";
  if ($("#authOverlayTitle")) {
    if (isSetup) {
      $("#authOverlayTitle").textContent = "首次初始化 · 创建管理员账号";
    } else if (isAdminPortal) {
      $("#authOverlayTitle").textContent = "管理员控制台登录";
    } else {
      $("#authOverlayTitle").textContent = "登录云书房";
    }
  }
  if ($("#authOverlaySub")) {
    if (isSetup) {
      $("#authOverlaySub").textContent = "创建系统首个管理员账号后即可进入控制台并分发读者账号；已有本地图书与进度会自动保留。";
    } else if (isAdminPortal) {
      $("#authOverlaySub").textContent = "仅限管理员账号登录书源、号池与成员管理控制台。";
    } else if (isUnifiedPortal) {
      $("#authOverlaySub").textContent = "登录进入搜书工作台与私人云书房，系统设置仅管理员可见。";
    } else {
      $("#authOverlaySub").textContent = "输入管理员为您分配的账号与密码，同步书架、藏书、阅读目标与搜索历史。";
    }
  }
  if ($("#btnAuthSubmit")) {
    if (isSetup) {
      $("#btnAuthSubmit").textContent = "创建并登录";
    } else if (isAdminPortal) {
      $("#btnAuthSubmit").textContent = "登录控制台";
    } else {
      $("#btnAuthSubmit").textContent = "登录";
    }
  }
  if ($("#authPass")) {
    $("#authPass").setAttribute("autocomplete", isSetup ? "new-password" : "current-password");
    $("#authPass").value = "";
  }
  if ($("#authPassConfirmRow")) {
    $("#authPassConfirmRow").classList.toggle("hide", !isSetup);
  }
  if ($("#authPassConfirm")) {
    $("#authPassConfirm").value = "";
    $("#authPassConfirm").required = isSetup;
  }
  if ($("#btnAuthCancel")) {
    $("#btnAuthCancel").classList.toggle("hide", !authOverlayDismissible);
    $("#btnAuthCancel").textContent = isSetup ? "暂不设置" : "稍后登录";
  }
  if ($("#btnCloseAuthOverlay")) {
    $("#btnCloseAuthOverlay").classList.toggle("hide", !authOverlayDismissible);
  }
  setAuthError("");
  ov.classList.remove("hide");
  document.body.style.overflow = "hidden";
  openDialogFocus(ov, $("#authUser"));
}

export function closeAuthOverlay() {
  const ov = $("#authOverlay");
  if (!ov || ov.classList.contains("hide")) return;
  ov.classList.add("hide");
  document.body.style.overflow = "";
  closeDialogFocus(ov);
}

function dismissAuthOverlay() {
  closeAuthOverlay();
}

function applyUserToUi(info) {
  appState.authInfo = info || null;
  const user = (info && info.user) || null;
  appState.currentUser = user;

  const isAdmin = !!(user && user.role === "admin");
  const isImplicit = !!(user && user.implicit);

  const accountWrap = $("#acctPopWrap");
  if (accountWrap) accountWrap.classList.toggle("hide", !user || isImplicit);

  const adminBtn = $("#btnOpenAdmin");
  if (adminBtn) adminBtn.classList.toggle("hide", !isAdmin);
  if ($("#quotaStageWrap")) $("#quotaStageWrap").classList.toggle("hide", !isAdmin);
  if ($("#glassStatusPill")) $("#glassStatusPill").classList.toggle("hide", !isAdmin);

  const usersTab = $("#drawerTabUsers");
  if (usersTab) usersTab.classList.toggle("hide", !isAdmin);

  const selfCard = $("#adminSelfCard");
  if (selfCard) selfCard.classList.toggle("hide", isImplicit || !user || !isAdmin);

  const label = (user && user.username) || (info && !info.authenticated ? "未登录" : "管理员");
  const initial = label.slice(0, 1).toUpperCase();
  const roleLabel = isAdmin ? "管理员" : user ? "成员" : "未登录";
  if ($("#topUserAvatarDot")) $("#topUserAvatarDot").textContent = initial;
  if ($("#topUserName")) $("#topUserName").textContent = label;
  if ($("#topUserPopName")) $("#topUserPopName").textContent = label;
  if ($("#topUserPopRole")) $("#topUserPopRole").textContent = roleLabel;
  if ($("#userAvatarDot")) $("#userAvatarDot").textContent = initial;
  if ($("#userPopName")) $("#userPopName").textContent = label;

  const roleEl = $("#userPopRole");
  if (roleEl) {
    roleEl.textContent = roleLabel;
    roleEl.className = isAdmin ? "pill acc" : user ? "pill ok" : "pill";
  }

  if ($("#btnOpenPwdModal")) $("#btnOpenPwdModal").classList.toggle("hide", isImplicit || !user);
  if ($("#btnLogout")) $("#btnLogout").classList.toggle("hide", isImplicit || !user);

  if (typeof authCallbacks.onAuthChange === "function") {
    authCallbacks.onAuthChange(info);
  }
}

function closeUserPopover() {
  const pop = $("#userPopover");
  const btn = $("#btnUserMenu");
  if (pop) pop.classList.add("hide");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

export function openPwdModal() {
  closeUserPopover();
  const bd = $("#pwdModalBackdrop");
  const box = $("#pwdModalBox");
  if (!bd || !box) return;
  if ($("#pwdOld")) $("#pwdOld").value = "";
  if ($("#pwdNew")) $("#pwdNew").value = "";
  if ($("#pwdNew2")) $("#pwdNew2").value = "";
  bd.classList.remove("hide");
  openDialogFocus(box, $("#pwdOld"));
}

function closePwdModal() {
  const bd = $("#pwdModalBackdrop");
  const box = $("#pwdModalBox");
  if (!bd || bd.classList.contains("hide")) return;
  bd.classList.add("hide");
  closeDialogFocus(box);
}

export async function doLogout() {
  closeUserPopover();
  const prevUid = appState.currentUser && appState.currentUser.id ? String(appState.currentUser.id) : "";
  if (typeof authCallbacks.onBeforeLogout === "function") {
    try { await authCallbacks.onBeforeLogout(); } catch (_) { }
  }
  try {
    await fetch("/api/auth/logout", { method: "POST" });
  } catch (_) { }
  if (prevUid) clearUserLocalStorage(prevUid);
  appState.currentUser = null;
  const me = await fetch("/api/auth/me").then((r) => r.json()).catch(() => null);
  const nextInfo = me || {
    ok: true,
    authenticated: false,
    hasAccounts: !!(appState.authInfo && appState.authInfo.hasAccounts),
    authMode: (appState.authInfo && appState.authInfo.authMode) || "session",
    user: null,
  };
  applyUserToUi(nextInfo);
  broadcastAuthChanged();
  showToast("已退出登录", "ok");
  if (typeof authCallbacks.onLoggedOut === "function") {
    authCallbacks.onLoggedOut(nextInfo);
  }
  if (authCallbacks.portal !== "reader") {
    openAuthOverlay("login", false);
  }
  return nextInfo;
}

export async function refreshAuthState() {
  const me = await fetch("/api/auth/me").then((r) => r.json()).catch(() => null);
  if (me) applyUserToUi(me);
  return me;
}

export function loadAdminUsers() {
  const tbody = $("#usersTableBody");
  if (!tbody) return Promise.resolve();
  if (!appState.currentUser || appState.currentUser.role !== "admin") return Promise.resolve();

  return api("/api/auth/users").then((d) => {
    if (!d || !Array.isArray(d.users)) return;
    const users = d.users;
    if (!users.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="small">当前尚未创建 Web 登录账号（免密模式）。在上方创建首个管理员账号即可开启登录保护。</td></tr>';
      return;
    }
    const curId = appState.currentUser ? appState.currentUser.id : "";
    tbody.innerHTML = users.map((u) => {
      const isSelf = u.id === curId;
      const rolePill = u.role === "admin"
        ? '<span class="pill acc">管理员</span>'
        : '<span class="pill">普通成员</span>';
      const stPill = u.enabled
        ? '<span class="pill ok">已启用</span>'
        : '<span class="pill bad">已禁用</span>';
      const acts = [];
      if (!isSelf) {
        acts.push(
          '<button type="button" class="ghost btn-sm" data-u-toggle="' + esc(u.id) + '" data-u-en="' + (u.enabled ? "0" : "1") + '">' +
          (u.enabled ? "禁用" : "启用") + "</button>"
        );
        acts.push(
          '<button type="button" class="ghost btn-sm" data-u-role="' + esc(u.id) + '" data-u-nextrole="' + (u.role === "admin" ? "user" : "admin") + '">' +
          (u.role === "admin" ? "降为成员" : "设为管理") + "</button>"
        );
      }
      acts.push('<button type="button" class="ghost btn-sm" data-u-reset="' + esc(u.id) + '">改密</button>');
      if (!isSelf) {
        acts.push('<button type="button" class="ghost btn-sm act-del" data-u-del="' + esc(u.id) + '">删除</button>');
      }
      return '<tr>' +
        '<td data-label="用户名"><strong>' + esc(u.username) + '</strong>' + (isSelf ? ' <span class="hint">(当前)</span>' : "") + "</td>" +
        '<td data-label="角色">' + rolePill + "</td>" +
        '<td data-label="状态">' + stPill + "</td>" +
        '<td data-label="创建时间" class="small num">' + esc(fmtTime(u.createdAt)) + "</td>" +
        '<td class="act"><div class="row-actions">' + acts.join("") + '</div>' +
          '<div class="bar hide" style="justify-content:flex-end;margin-top:6px" data-reset-box="' + esc(u.id) + '">' +
            '<input type="password" data-reset-input="' + esc(u.id) + '" placeholder="输入新密码（≥4位）" style="width:150px;padding:5px 9px;font-size:12px">' +
            '<button type="button" class="btn-sm" data-reset-save="' + esc(u.id) + '">保存</button>' +
          '</div>' +
        "</td>" +
      "</tr>";
    }).join("");

    tbody.querySelectorAll("button[data-u-toggle]").forEach((btn) => {
      btn.onclick = () => {
        const uid = btn.getAttribute("data-u-toggle");
        const nextEn = btn.getAttribute("data-u-en") === "1";
        btn.disabled = true;
        api("/api/auth/users/" + encodeURIComponent(uid), { enabled: nextEn }).then((r) => {
          if (r && r.ok) {
            showToast(nextEn ? "已启用该账号" : "已禁用该账号并强制下线", "ok");
            loadAdminUsers();
          } else {
            btn.disabled = false;
            showToast((r && r.detail) || "操作失败", "bad");
          }
        });
      };
    });

    tbody.querySelectorAll("button[data-u-role]").forEach((btn) => {
      btn.onclick = () => {
        const uid = btn.getAttribute("data-u-role");
        const nextRole = btn.getAttribute("data-u-nextrole");
        btn.disabled = true;
        api("/api/auth/users/" + encodeURIComponent(uid), { role: nextRole }).then((r) => {
          if (r && r.ok) {
            showToast("角色已更新", "ok");
            loadAdminUsers();
          } else {
            btn.disabled = false;
            showToast((r && r.detail) || "更新失败", "bad");
          }
        });
      };
    });

    tbody.querySelectorAll("button[data-u-reset]").forEach((btn) => {
      btn.onclick = () => {
        const uid = btn.getAttribute("data-u-reset");
        const box = tbody.querySelector('[data-reset-box="' + uid + '"]');
        if (box) {
          box.classList.toggle("hide");
          const inp = box.querySelector("input");
          if (inp && !box.classList.contains("hide")) inp.focus();
        }
      };
    });

    tbody.querySelectorAll("button[data-reset-save]").forEach((btn) => {
      btn.onclick = () => {
        const uid = btn.getAttribute("data-reset-save");
        const inp = tbody.querySelector('[data-reset-input="' + uid + '"]');
        const pwd = inp ? inp.value : "";
        if (pwd.length < 4) {
          showToast("新密码至少 4 位", "warn");
          return;
        }
        btn.disabled = true;
        api("/api/auth/users/" + encodeURIComponent(uid), { password: pwd }).then((r) => {
          btn.disabled = false;
          if (r && r.ok) {
            showToast("密码已重置", "ok");
            loadAdminUsers();
          } else {
            showToast((r && r.detail) || "重置失败", "bad");
          }
        });
      };
    });

    tbody.querySelectorAll("button[data-u-del]").forEach((btn) => {
      btn.onclick = () => {
        const uid = btn.getAttribute("data-u-del");
        confirmInline(btn, "确认删除?", () => {
          btn.disabled = true;
          apiDelete("/api/auth/users/" + encodeURIComponent(uid)).then((r) => {
            if (r && r.ok) {
              showToast("已删除该账号", "warn");
              loadAdminUsers();
            } else {
              btn.disabled = false;
              showToast((r && r.detail) || "删除失败", "bad");
            }
          });
        });
      };
    });
  });
}

function bindAuthEvents() {
  if (authEventsBound) return;
  authEventsBound = true;

  const form = $("#authForm");
  if (form) {
    form.onsubmit = (e) => {
      e.preventDefault();
      const username = ($("#authUser") ? $("#authUser").value : "").trim();
      const password = $("#authPass") ? $("#authPass").value : "";
      if (!username || !password) {
        setAuthError("请填写用户名和密码");
        return;
      }
      if (authOverlayMode === "setup") {
        const confirmPwd = $("#authPassConfirm") ? $("#authPassConfirm").value : "";
        if (password.length < 4) {
          setAuthError("密码长度至少 4 位");
          return;
        }
        if (password !== confirmPwd) {
          setAuthError("两次输入的密码不一致");
          return;
        }
      }
      const btn = $("#btnAuthSubmit");
      if (btn) btn.disabled = true;
      setAuthError("");
      const url = authOverlayMode === "setup" ? "/api/auth/setup" : "/api/auth/login";
      const bodyPayload = authOverlayMode === "setup"
        ? { username, password }
        : { username, password, portal: authCallbacks.portal || "reader" };
      fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyPayload),
      }).then(async (r) => {
        const data = await r.json().catch(() => null);
        if (btn) btn.disabled = false;
        if (!r.ok || !data || !data.ok) {
          setAuthError((data && data.detail) || "登录失败，请检查用户名与密码");
          return;
        }
        if ($("#authPass")) $("#authPass").value = "";
        if ($("#authPassConfirm")) $("#authPassConfirm").value = "";
        closeAuthOverlay();
        showToast(authOverlayMode === "setup" ? "管理员账号已创建并登录" : "欢迎回来，" + username, "ok");
        const me = await fetch("/api/auth/me").then((x) => x.json()).catch(() => null);
        if (me) applyUserToUi(me);
        broadcastAuthChanged();
        if (typeof authCallbacks.onAuthenticated === "function") {
          authCallbacks.onAuthenticated(me);
        }
      }).catch(() => {
        if (btn) btn.disabled = false;
        setAuthError("网络请求失败，请稍后重试");
      });
    };
  }

  if ($("#btnAuthCancel")) {
    $("#btnAuthCancel").onclick = () => {
      if (authOverlayDismissible) dismissAuthOverlay();
    };
  }
  if ($("#btnCloseAuthOverlay")) {
    $("#btnCloseAuthOverlay").onclick = () => {
      if (authOverlayDismissible) dismissAuthOverlay();
    };
  }
  if ($("#authOverlay")) {
    $("#authOverlay").addEventListener("click", (e) => {
      if (authOverlayDismissible && e.target === $("#authOverlay")) {
        dismissAuthOverlay();
      }
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && authOverlayDismissible) {
      const ov = $("#authOverlay");
      if (ov && !ov.classList.contains("hide")) {
        dismissAuthOverlay();
      }
    }
  });

  const userBtn = $("#btnUserMenu");
  const userPop = $("#userPopover");
  if (userBtn && userPop) {
    userBtn.setAttribute("aria-expanded", "false");
    userBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = userPop.classList.contains("hide");
      userPop.classList.toggle("hide", !willOpen);
      userBtn.setAttribute("aria-expanded", String(willOpen));
      if (willOpen) {
        const first = userPop.querySelector("a, button");
        if (first) requestAnimationFrame(() => first.focus());
      }
    });
    userBtn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (userPop.classList.contains("hide")) {
          userPop.classList.remove("hide");
          userBtn.setAttribute("aria-expanded", "true");
          const first = userPop.querySelector("a, button");
          if (first) requestAnimationFrame(() => first.focus());
        }
      }
    });
    document.addEventListener("click", (e) => {
      if (userPop.classList.contains("hide")) return;
      const path = typeof e.composedPath === "function" ? e.composedPath() : [];
      if (!userPop.contains(e.target) && !path.includes(userPop) && !userBtn.contains(e.target) && !path.includes(userBtn)) {
        closeUserPopover();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !userPop.classList.contains("hide")) {
        closeUserPopover();
        userBtn.focus();
      }
    });
  }

  if ($("#btnEnableLogin")) {
    $("#btnEnableLogin").onclick = () => {
      closeUserPopover();
      openAuthOverlay("setup", true);
    };
  }
  if ($("#btnOpenPwdModal")) {
    $("#btnOpenPwdModal").onclick = openPwdModal;
  }
  if ($("#btnTopOpenPwd")) $("#btnTopOpenPwd").onclick = openPwdModal;
  if ($("#btnClosePwdModal")) $("#btnClosePwdModal").onclick = closePwdModal;
  if ($("#btnCancelPwd")) $("#btnCancelPwd").onclick = closePwdModal;
  if ($("#pwdModalBackdrop")) {
    $("#pwdModalBackdrop").onclick = (e) => {
      if (e.target === $("#pwdModalBackdrop")) closePwdModal();
    };
  }
  if ($("#pwdForm")) {
    $("#pwdForm").onsubmit = (e) => {
      e.preventDefault();
      const oldPassword = $("#pwdOld").value;
      const newPassword = $("#pwdNew").value;
      const new2 = $("#pwdNew2").value;
      if (newPassword.length < 4) {
        showToast("新密码至少 4 位", "warn");
        return;
      }
      if (newPassword !== new2) {
        showToast("两次输入的新密码不一致", "warn");
        return;
      }
      const btn = $("#btnSavePwd");
      if (btn) btn.disabled = true;
      api("/api/auth/password", { oldPassword, newPassword }).then((r) => {
        if (btn) btn.disabled = false;
        if (r && r.ok) {
          closePwdModal();
          showToast("登录密码已更新", "ok");
        } else {
          showToast((r && r.detail) || "修改密码失败", "bad");
        }
      });
    };
  }

  if ($("#btnOpenUsersTab")) {
    $("#btnOpenUsersTab").onclick = () => {
      closeUserPopover();
      if (typeof authCallbacks.onOpenUsersTab === "function") {
        authCallbacks.onOpenUsersTab();
      }
    };
  }

  if ($("#btnLogout")) {
    $("#btnLogout").onclick = () => {
      doLogout();
    };
  }
  if ($("#btnTopLogout")) $("#btnTopLogout").onclick = doLogout;

  if ($("#btnCreateUser")) {
    $("#btnCreateUser").onclick = () => {
      const username = ($("#newUserName") ? $("#newUserName").value : "").trim();
      const password = $("#newUserPass") ? $("#newUserPass").value : "";
      const role = $("#newUserRole") ? $("#newUserRole").value : "user";
      if (!username || password.length < 4) {
        showToast("请填写用户名和至少 4 位密码", "warn");
        return;
      }
      const btn = $("#btnCreateUser");
      btn.disabled = true;
      const hadAccounts = !!(appState.authInfo && appState.authInfo.hasAccounts);
      const endpoint = hadAccounts ? "/api/auth/users" : "/api/auth/setup";
      const payload = hadAccounts ? { username, password, role } : { username, password };
      api(endpoint, payload).then(async (r) => {
        btn.disabled = false;
        if (r && r.ok) {
          if ($("#newUserName")) $("#newUserName").value = "";
          if ($("#newUserPass")) $("#newUserPass").value = "";
          showToast(hadAccounts ? ("已创建账号：" + username) : ("首个管理员已创建：" + username), "ok");
          if (!hadAccounts) {
            const me = await fetch("/api/auth/me").then((x) => x.json()).catch(() => null);
            if (me) applyUserToUi(me);
          }
          loadAdminUsers();
        } else {
          showToast((r && r.detail) || "创建账号失败", "bad");
        }
      });
    };
  }

  window.addEventListener("zweb:auth-required", () => {
    if (authCallbacks.portal === "reader") return;
    const ov = $("#authOverlay");
    if (ov && ov.classList.contains("hide")) {
      openAuthOverlay("login", false);
    }
  });
}

export async function initAuth(callbacks) {
  authCallbacks = Object.assign({
    portal: "reader",
    onBeforeLogout: null,
    onAuthenticated: null,
    onLoggedOut: null,
    onAuthChange: null,
    onOpenUsersTab: null,
  }, callbacks || {});
  bindAuthEvents();
  const me = await fetch("/api/auth/me").then((r) => r.json()).catch(() => null);
  if (!me) {
    return { authenticated: false, user: null };
  }
  applyUserToUi(me);
  if (!me.authenticated && authCallbacks.portal !== "reader") {
    openAuthOverlay(me.needsSetup ? "setup" : "login", false);
    return me;
  }
  return me;
}
