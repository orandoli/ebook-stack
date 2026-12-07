import { api, showToast } from "./api.js";
import { initMiniReader, openMiniReader } from "./mini-reader.js";

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/static/sw.js", { scope: "/static/" }).catch(() => {});
}

const authPanel = document.getElementById("miniStandaloneAuth");
const authForm = document.getElementById("miniAuthForm");
const authUser = document.getElementById("miniAuthUser");
const authPass = document.getElementById("miniAuthPass");
const authErr = document.getElementById("miniAuthErr");
const authSubmit = document.getElementById("miniAuthSubmit");

function showAuth(show) {
  if (!authPanel) return;
  authPanel.classList.toggle("hide", !show);
  if (show && authUser) authUser.focus();
}

function showAuthError(msg) {
  if (authErr) {
    authErr.textContent = msg || "登录失败，请重试";
    authErr.classList.remove("hide");
  }
  showToast(msg || "登录失败，请重试");
}

async function bootStandaloneMini() {
  initMiniReader({ standalonePwa: true });
  const bookId = new URLSearchParams(location.search).get("bookId") || "";
  await openMiniReader({ standalonePwa: true, bookId });
}

async function handleLogin(event) {
  event.preventDefault();
  if (authErr) authErr.classList.add("hide");
  if (authSubmit) authSubmit.disabled = true;
  try {
    const res = await api("/api/auth/login", { username: authUser ? authUser.value.trim() : "", password: authPass ? authPass.value : "", portal: "reader" });
    if (!res || res.ok === false || res.detail) throw new Error((res && (res.detail || res.error)) || "账号或密码错误");
    showAuth(false);
    await bootStandaloneMini();
  } catch (err) {
    showAuthError(err && err.message ? err.message : "登录失败，请重试");
  } finally {
    if (authSubmit) authSubmit.disabled = false;
  }
}

if (authForm) authForm.addEventListener("submit", handleLogin);
window.addEventListener("zweb:auth-required", () => showAuth(true));

(async () => {
  try {
    const me = await api("/api/auth/me");
    if (!me || !me.authenticated) {
      showAuth(true);
      return;
    }
  } catch (err) {
    showAuth(true);
    return;
  }
  await bootStandaloneMini();
})();
