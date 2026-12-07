"""Remote UI update service with SSRF protection, SQLite storage, and atomic multi-asset swap/rollback."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException

if __package__ == "services":
    from core.config import Settings
    from db.connection import Database
    from db.repositories import KvRepo
else:
    from ..core.config import Settings
    from ..db.connection import Database
    from ..db.repositories import KvRepo


_MAX_MANIFEST_BYTES = 256 * 1024
_MAX_HTML_BYTES = 2 * 1024 * 1024
_MAX_ASSET_BYTES = 2 * 1024 * 1024
_FAKE_IP_NETS = (
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("2001:2::/48"),
)
_ZWEB_COVER_ASSETS = tuple(
    f"covers/rec-{cat}-{i}.jpg"
    for cat in ("lit", "sci", "his", "tech", "biz", "psy")
    for i in range(1, 7)
)
_ZWEB_STATIC_ASSETS = (
    "mini.html",
    "mini-manifest.json",
    "sw.js",
    "icons/mini-icon.svg",
    "icons/mini-192.png",
    "icons/mini-512.png",
    "books.html",
    "css/tokens.css",
    "css/workstation.css",
    "css/reader.css",
    "css/books.css",
    "css/mini-reader.css",
    "js/api.js",
    "js/auth.js",
    "js/library.js",
    "js/reader.js",
    "js/mini-reader.js",
    "js/main.js",
    "js/books-main.js",
    "js/search-dl.js",
    "js/pool.js",
    "js/network.js",
    "js/ui-update.js",
    "js/mini-standalone.js",
) + _ZWEB_COVER_ASSETS

_MIRROR_HOSTS = ("raw.githubusercontent.com", "github.com", "gist.githubusercontent.com")
_GITHUB_HOSTS = ("github.com", "api.github.com", "raw.githubusercontent.com", "gist.githubusercontent.com")
_HTML_MARKERS = {
    "zweb": ("<html", "</html>", 'id="q"', 'id="results"', 'id="pool"'),
    "landing": ("<html", "</html>", "ports.json", 'id="h"'),
}

_DEFAULT_GITHUB_REPO = "orandoli/ebook-stack"
_DEFAULT_GITHUB_BRANCH = "main"

_DEFAULT_CONFIG = {
    "enabled": False,
    "sourceType": "github",
    "githubRepo": _DEFAULT_GITHUB_REPO,
    "githubBranch": _DEFAULT_GITHUB_BRANCH,
    "manifestUrl": "",
    "zwebUrl": "",
    "landingUrl": "",
    "mirrorPrefix": "",
    "githubToken": "",
    "autoCheckMinutes": 1440,
}

_DEFAULT_CACHED = {
    "checkedAt": 0,
    "hasUpdate": False,
    "remoteVersion": "",
    "notes": "",
    "publishedAt": "",
    "changedTargets": [],
    "remoteFiles": {},
    "error": "",
    "lastAppliedAt": 0,
    "lastAppliedVersion": "",
}


_UI_VERSION_META_RE = re.compile(
    r'<meta\s+[^>]*name=["\']zweb-ui-version["\'][^>]*content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_UI_VERSION_META_REV_RE = re.compile(
    r'<meta\s+[^>]*content=["\']([^"\']+)["\'][^>]*name=["\']zweb-ui-version["\']',
    re.IGNORECASE,
)


def _extract_html_version(raw: bytes) -> str:
    if not raw:
        return ""
    head = raw[:4096].decode("utf-8", errors="ignore")
    m = _UI_VERSION_META_RE.search(head) or _UI_VERSION_META_REV_RE.search(head)
    return m.group(1).strip() if m else ""


def _atomic_write_bytes(dst: Path, raw: bytes, mode: int = 0o644) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=str(dst.parent), prefix="." + dst.name + ".", suffix=".tmp", delete=False,
        ) as tf:
            tmp_path = tf.name
            tf.write(raw)
        try:
            os.chmod(tmp_path, mode)
        except OSError:
            pass
        os.replace(tmp_path, str(dst))
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def _is_github_host(host: str) -> bool:
    h = (host or "").strip().lower()
    return h in _GITHUB_HOSTS or h.endswith(".github.com") or h.endswith(".githubusercontent.com")


def _normalize_github_repo(raw: str) -> str:
    s = (raw or "").strip().rstrip("/")
    if not s:
        raise ValueError("请填写 GitHub 仓库（owner/repo）")
    if s.startswith(("http://", "https://")):
        s = urllib.parse.urlparse(s).path.strip("/")
    elif s.lower().startswith("github.com/"):
        s = s[len("github.com/") :].strip("/")
    parts = [p for p in s.split("/") if p]
    if len(parts) < 2:
        raise ValueError("GitHub 仓库格式应为 owner/repo")
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", owner) or not re.fullmatch(r"[A-Za-z0-9._-]+", repo):
        raise ValueError("GitHub 仓库格式应为 owner/repo")
    return f"{owner}/{repo}"


def _safe_rel_asset_path(raw: str) -> Path:
    s = (raw or "").strip().replace("\\", "/")
    if not s or s.startswith("/") or "\x00" in s:
        raise ValueError(f"非法静态资源路径: {raw}")
    parts = [p for p in s.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError(f"非法静态资源路径: {raw}")
    if parts[0] == ".releases":
        raise ValueError(f"保留目录禁止覆盖: {raw}")
    return Path(*parts)


def _safe_version_slug(version: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", (version or "").strip()).strip("._")
    return slug[:64] or f"v{int(time.time())}"


def _parse_manifest_assets(entry: dict[str, Any], base_url: str) -> list[dict[str, str]]:
    raw_assets = entry.get("assets")
    if not raw_assets:
        return []
    out: list[dict[str, str]] = []
    if isinstance(raw_assets, dict):
        for rel_path, spec in raw_assets.items():
            _safe_rel_asset_path(str(rel_path))
            if isinstance(spec, str) and spec.strip():
                out.append({
                    "path": str(rel_path).replace("\\", "/"),
                    "url": urllib.parse.urljoin(base_url, spec.strip()),
                    "sha256": "",
                })
            elif isinstance(spec, dict) and str(spec.get("url") or "").strip():
                out.append({
                    "path": str(rel_path).replace("\\", "/"),
                    "url": urllib.parse.urljoin(base_url, str(spec["url"]).strip()),
                    "sha256": str(spec.get("sha256") or "").strip().lower(),
                })
    elif isinstance(raw_assets, list):
        for item in raw_assets:
            if not isinstance(item, dict):
                continue
            rel_path = str(item.get("path") or "").strip()
            url = str(item.get("url") or "").strip()
            if not rel_path or not url:
                continue
            _safe_rel_asset_path(rel_path)
            out.append({
                "path": rel_path.replace("\\", "/"),
                "url": urllib.parse.urljoin(base_url, url),
                "sha256": str(item.get("sha256") or "").strip().lower(),
            })
    return out


def parse_manifest_payload(raw: bytes, base_url: str) -> tuple[str, str, str, dict[str, Any]]:
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Manifest JSON 必须是对象")
    version = str(data.get("version") or "").strip()
    notes = str(data.get("notes") or "").strip()
    published_at = str(data.get("publishedAt") or "").strip()
    files = data.get("files") or {}
    if not isinstance(files, dict):
        raise ValueError("Manifest files 字段格式无效")

    remote_files: dict[str, Any] = {}
    for target in ("zweb", "landing"):
        entry = files.get(target)
        if isinstance(entry, str) and entry.strip():
            remote_files[target] = {
                "url": urllib.parse.urljoin(base_url, entry.strip()),
                "sha256": "",
                "assets": [],
            }
        elif isinstance(entry, dict) and str(entry.get("url") or "").strip():
            remote_files[target] = {
                "url": urllib.parse.urljoin(base_url, str(entry["url"]).strip()),
                "sha256": str(entry.get("sha256") or "").strip().lower(),
                "assets": _parse_manifest_assets(entry, base_url),
            }
    if not remote_files:
        raise ValueError("Manifest 中未包含 zweb 或 landing 目标文件")
    return version, notes, published_at, remote_files


class UiUpdateService:
    """Manage remote UI checks, SSRF-safe downloads, atomic single/multi-asset swaps, and rollbacks."""

    def __init__(self, settings: Settings, db: Database, proxy: Any = None):
        self._settings = settings
        self._db = db
        self._proxy = proxy
        self._kv = KvRepo(db)
        self._lock = asyncio.Lock()

    def _load_state(self) -> dict[str, Any]:
        cfg = dict(_DEFAULT_CONFIG)
        saved_cfg = self._kv.get("ui_update_config")
        if isinstance(saved_cfg, dict):
            for k, v in saved_cfg.items():
                if k in cfg:
                    cfg[k] = v
        if cfg.get("sourceType") not in ("github", "manifest", "direct"):
            cfg["sourceType"] = "github"
        if cfg.get("sourceType") == "github":
            if not str(cfg.get("githubRepo") or "").strip():
                cfg["githubRepo"] = _DEFAULT_GITHUB_REPO
            if not str(cfg.get("githubBranch") or "").strip():
                cfg["githubBranch"] = _DEFAULT_GITHUB_BRANCH
        try:
            cfg["autoCheckMinutes"] = max(5, int(cfg.get("autoCheckMinutes") or 30))
        except (TypeError, ValueError):
            cfg["autoCheckMinutes"] = 30

        cached = dict(_DEFAULT_CACHED)
        saved_cached = self._kv.get("ui_update_cached")
        if isinstance(saved_cached, dict):
            for k, v in saved_cached.items():
                if k in cached:
                    cached[k] = v
        if not isinstance(cached.get("changedTargets"), list):
            cached["changedTargets"] = []
        if not isinstance(cached.get("remoteFiles"), dict):
            cached["remoteFiles"] = {}

        return {"config": cfg, "cached": cached}

    def _save_state(self, state: dict[str, Any]) -> None:
        self._kv.set("ui_update_config", state["config"])
        self._kv.set("ui_update_cached", state["cached"])

    def _public_config(self, cfg: dict[str, Any]) -> dict[str, Any]:
        tok = str(cfg.get("githubToken") or "")
        out = dict(cfg)
        out["hasToken"] = bool(tok)
        out["githubToken"] = "***" if tok else ""
        return out

    def _target_dir(self, target: str) -> Path:
        if target == "zweb":
            return Path(self._settings.static_dir)
        if target == "landing":
            return Path(self._settings.landing_dir)
        raise HTTPException(400, f"未知更新目标: {target}")

    def _target_path(self, target: str) -> Path:
        return self._target_dir(target) / "index.html"

    def _local_info(self) -> dict[str, Any]:
        info = {}
        for target in ("zweb", "landing"):
            p = self._target_path(target)
            bak = Path(str(p) + ".bak")
            exists = p.is_file()
            writable = bool(p.parent.exists() and os.access(p.parent, os.W_OK) and (not exists or os.access(p, os.W_OK)))
            size = 0
            mtime = 0
            sha256 = ""
            version = ""
            if exists:
                try:
                    raw = p.read_bytes()
                    st = p.stat()
                    size = len(raw)
                    mtime = int(st.st_mtime)
                    sha256 = hashlib.sha256(raw).hexdigest()
                    version = _extract_html_version(raw)
                except OSError:
                    exists = False
            info[target] = {
                "exists": exists,
                "writable": writable,
                "size": size,
                "mtime": mtime,
                "sha256": sha256,
                "shortSha": sha256[:8],
                "version": version,
                "hasBackup": bak.is_file(),
            }
        return info

    def _target_matches_local(
        self,
        target: str,
        meta: dict[str, Any],
        local: dict[str, Any],
        remote_version: str,
    ) -> bool:
        tdir = self._target_dir(target)
        assets = meta.get("assets") or []
        for asset in assets:
            a_sha = str(asset.get("sha256") or "").strip().lower()
            a_path = tdir / _safe_rel_asset_path(str(asset["path"]))
            if not a_path.is_file():
                return False
            if a_sha and hashlib.sha256(a_path.read_bytes()).hexdigest().lower() != a_sha:
                return False

        expected_sha = str(meta.get("sha256") or "").strip().lower()
        local_entry = local.get(target) or {}
        if expected_sha:
            return expected_sha == str(local_entry.get("sha256") or "").lower()
        local_ver = str(local_entry.get("version") or "").strip()
        if remote_version and local_ver:
            return local_ver.lstrip("vV") == remote_version.lstrip("vV")
        return False

    def status_payload(self, state: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        st = state or self._load_state()
        local = self._local_info()
        cached = dict(st["cached"])
        dirty = False

        remote_files = cached.get("remoteFiles") or {}
        if cached.get("hasUpdate") and cached.get("changedTargets") and remote_files:
            remote_ver = str(cached.get("remoteVersion") or "")
            remaining = [
                t for t in cached["changedTargets"]
                if t not in remote_files or not self._target_matches_local(t, remote_files[t], local, remote_ver)
            ]
            if remaining != cached["changedTargets"]:
                cached["changedTargets"] = remaining
                cached["hasUpdate"] = len(remaining) > 0
                dirty = True

        local_zweb_ver = str((local.get("zweb") or {}).get("version") or "").strip()
        if local_zweb_ver and cached.get("lastAppliedVersion") != local_zweb_ver:
            cached["lastAppliedVersion"] = local_zweb_ver
            dirty = True

        if dirty:
            self._kv.set("ui_update_cached", cached)

        return {
            "config": self._public_config(st["config"]),
            "local": local,
            "cached": cached,
        }

    def _validate_url(self, url: str) -> urllib.parse.ParseResult:
        parsed = urllib.parse.urlparse((url or "").strip())
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            raise ValueError("仅支持 http:// 或 https:// 地址")
        if not self._settings.ui_update_allow_local:
            host = parsed.hostname
            try:
                infos = socket.getaddrinfo(host, None)
            except Exception as exc:
                raise ValueError(f"域名解析失败 ({host}): {str(exc)[:120]}") from exc
            if not infos:
                raise ValueError(f"域名解析无结果 ({host})")
            for item in infos:
                ip_str = str(item[4][0]).split("%")[0]
                ip_obj = ipaddress.ip_address(ip_str)
                if any(ip_obj.version == net.version and ip_obj in net for net in _FAKE_IP_NETS):
                    continue
                if (
                    ip_obj.is_loopback
                    or ip_obj.is_private
                    or ip_obj.is_link_local
                    or ip_obj.is_multicast
                    or ip_obj.is_unspecified
                    or ip_obj.is_reserved
                ):
                    raise ValueError(f"SSRF 拦截：禁止访问内网或本机地址 ({host} -> {ip_str})")
        return parsed

    def _make_redirect_handler(self) -> urllib.request.HTTPRedirectHandler:
        service = self

        class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                parsed = service._validate_url(newurl)
                new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
                if new_req is not None and not _is_github_host(parsed.hostname or ""):
                    new_req.headers.pop("Authorization", None)
                    new_req.unredirected_hdrs.pop("Authorization", None)
                return new_req

        return _SafeRedirectHandler()

    def _fetch_bytes(self, url: str, max_bytes: int, *, token: str = "", mirror_prefix: str = "") -> bytes:
        raw_url = (url or "").strip()
        orig_parsed = urllib.parse.urlparse(raw_url)
        if orig_parsed.scheme.lower() not in ("http", "https") or not orig_parsed.hostname:
            raise ValueError("仅支持 http:// 或 https:// 地址")

        fetch_url = raw_url
        mp = (mirror_prefix or "").strip()
        if mp and (orig_parsed.hostname or "").lower() in _MIRROR_HOSTS:
            prefix = mp.rstrip("/") + "/"
            if not raw_url.startswith(prefix):
                fetch_url = prefix + raw_url

        fetch_parsed = self._validate_url(fetch_url)
        handlers: list[Any] = [self._make_redirect_handler()]
        pu = self._proxy.active_proxy_url() if (self._proxy is not None and hasattr(self._proxy, "active_proxy_url")) else ""
        if pu and pu.lower().startswith(("http://", "https://")):
            handlers.append(urllib.request.ProxyHandler({"http": pu, "https": pu}))
        elif self._settings.ui_update_allow_local:
            handlers.append(urllib.request.ProxyHandler({}))

        headers = {"User-Agent": "zweb-ui-updater/1.0", "Accept": "*/*"}
        if token and _is_github_host(fetch_parsed.hostname or ""):
            headers["Authorization"] = "Bearer " + token.strip()

        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(fetch_url, headers=headers)
        with opener.open(req, timeout=20) as resp:
            data = resp.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError(f"远端文件体积超出限制（最大 {max_bytes} 字节）")
        return data

    def _validate_html(self, target: str, raw: bytes) -> None:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, f"{target} HTML 不是有效的 UTF-8 文本") from exc
        for marker in _HTML_MARKERS[target]:
            if marker not in text:
                raise HTTPException(400, f"{target} HTML 安全校验失败：缺少关键标记 {marker}")

    def _check_once_sync(self) -> dict[str, Any]:
        state = self._load_state()
        cfg = state["config"]
        cached = state["cached"]
        now = int(time.time())
        source_type = cfg.get("sourceType") or "github"
        tok = str(cfg.get("githubToken") or "").strip()
        mirror = str(cfg.get("mirrorPrefix") or "").strip()

        try:
            remote_version = ""
            notes = ""
            published_at = ""
            remote_files: dict[str, Any] = {}

            if source_type == "manifest":
                m_url = str(cfg.get("manifestUrl") or "").strip()
                if not m_url:
                    raise ValueError("请先配置 Manifest 清单地址")
                raw = self._fetch_bytes(m_url, _MAX_MANIFEST_BYTES, token=tok, mirror_prefix=mirror)
                remote_version, notes, published_at, remote_files = parse_manifest_payload(raw, m_url)

            elif source_type == "github":
                owner_repo = _normalize_github_repo(cfg.get("githubRepo") or "")
                branch = (cfg.get("githubBranch") or "main").strip() or "main"
                q_branch = urllib.parse.quote(branch, safe="/")
                m_url = f"https://raw.githubusercontent.com/{owner_repo}/{q_branch}/ui-manifest.json"
                try:
                    raw = self._fetch_bytes(m_url, _MAX_MANIFEST_BYTES, token=tok, mirror_prefix=mirror)
                    remote_version, notes, published_at, remote_files = parse_manifest_payload(raw, m_url)
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        raise
                    api_url = f"https://api.github.com/repos/{owner_repo}/commits/{q_branch}"
                    c_raw = self._fetch_bytes(api_url, _MAX_MANIFEST_BYTES, token=tok, mirror_prefix=mirror)
                    c_data = json.loads(c_raw.decode("utf-8"))
                    sha = str(c_data.get("sha") or "").strip()
                    if not sha:
                        raise ValueError("GitHub commits API 未返回有效 sha")
                    remote_version = sha[:8]
                    c_obj = c_data.get("commit") or {}
                    msg = str(c_obj.get("message") or "").strip()
                    notes = msg.splitlines()[0].strip() if msg else ""
                    published_at = str(
                        (c_obj.get("committer") or {}).get("date")
                        or (c_obj.get("author") or {}).get("date")
                        or ""
                    )
                    raw_base = f"https://raw.githubusercontent.com/{owner_repo}/{q_branch}/zweb/static"
                    remote_files = {
                        "zweb": {
                            "url": f"{raw_base}/index.html",
                            "sha256": "",
                            "assets": [
                                {"path": rel, "url": f"{raw_base}/{rel}", "sha256": ""}
                                for rel in _ZWEB_STATIC_ASSETS
                            ],
                        },
                    }

            elif source_type == "direct":
                z_url = str(cfg.get("zwebUrl") or "").strip()
                l_url = str(cfg.get("landingUrl") or "").strip()
                if z_url:
                    remote_files["zweb"] = {"url": z_url, "sha256": "", "assets": []}
                if l_url:
                    remote_files["landing"] = {"url": l_url, "sha256": "", "assets": []}
                if not remote_files:
                    raise ValueError("请至少填写一个直链 HTML 地址")
                notes = "直链 HTML 检测"
            else:
                raise ValueError(f"不支持的更新源类型: {source_type}")

            local = self._local_info()
            changed_targets: list[str] = []
            direct_versions: list[str] = []
            last_applied_version = str(cached.get("lastAppliedVersion") or "")

            for target, meta in remote_files.items():
                expected_sha = str(meta.get("sha256") or "").strip().lower()
                local_sha = str((local.get(target) or {}).get("sha256") or "").lower()
                assets = meta.get("assets") or []
                asset_changed = False
                if assets:
                    tdir = self._target_dir(target)
                    for asset in assets:
                        a_sha = str(asset.get("sha256") or "").strip().lower()
                        a_path = tdir / _safe_rel_asset_path(asset["path"])
                        if not a_path.is_file():
                            asset_changed = True
                            break
                        if a_sha and hashlib.sha256(a_path.read_bytes()).hexdigest().lower() != a_sha:
                            asset_changed = True
                            break

                if asset_changed:
                    changed_targets.append(target)
                elif expected_sha:
                    if expected_sha != local_sha:
                        changed_targets.append(target)
                elif source_type in ("manifest", "github"):
                    local_ver = str((local.get(target) or {}).get("version") or "")
                    cur_ver = local_ver or last_applied_version
                    if remote_version and remote_version.lstrip("vV") != cur_ver.lstrip("vV"):
                        changed_targets.append(target)
                else:
                    raw_html = self._fetch_bytes(meta["url"], _MAX_HTML_BYTES, token=tok, mirror_prefix=mirror)
                    r_sha = hashlib.sha256(raw_html).hexdigest().lower()
                    direct_versions.append(r_sha[:8])
                    if r_sha != local_sha:
                        changed_targets.append(target)

            if source_type == "direct" and not remote_version and direct_versions:
                remote_version = "+".join(direct_versions)

            cached.update({
                "checkedAt": now,
                "hasUpdate": len(changed_targets) > 0,
                "remoteVersion": remote_version,
                "notes": notes,
                "publishedAt": published_at,
                "changedTargets": changed_targets,
                "remoteFiles": remote_files,
                "error": "",
            })
        except Exception as exc:
            cached.update({
                "checkedAt": now,
                "hasUpdate": False,
                "changedTargets": [],
                "error": str(exc)[:300],
            })

        self._save_state(state)
        return state

    async def check_once(self) -> dict[str, Any]:
        async with self._lock:
            state = await asyncio.to_thread(self._check_once_sync)
        return {"ok": not bool(state["cached"].get("error")), **self.status_payload(state)}

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        state = self._load_state()
        cfg = state["config"]
        if updates.get("enabled") is not None:
            cfg["enabled"] = bool(updates["enabled"])
        if updates.get("sourceType") is not None:
            st = str(updates["sourceType"]).strip()
            if st not in ("github", "manifest", "direct"):
                raise HTTPException(400, "sourceType 必须是 github / manifest / direct")
            cfg["sourceType"] = st
        for field in ("githubRepo", "githubBranch", "manifestUrl", "zwebUrl", "landingUrl", "mirrorPrefix"):
            if updates.get(field) is not None:
                cfg[field] = str(updates[field]).strip()
        if not cfg.get("githubBranch"):
            cfg["githubBranch"] = "main"
        if updates.get("githubToken") is not None:
            tok = str(updates["githubToken"]).strip()
            if tok and tok != "***":
                cfg["githubToken"] = tok
        if updates.get("autoCheckMinutes") is not None:
            try:
                cfg["autoCheckMinutes"] = max(5, int(updates["autoCheckMinutes"]))
            except (TypeError, ValueError) as exc:
                raise HTTPException(400, "autoCheckMinutes 必须是整数") from exc
        state["cached"]["error"] = ""
        self._save_state(state)
        return {"ok": True, **self.status_payload(state)}

    def _apply_targets_sync(self, targets: Optional[list[str]] = None) -> tuple[list[str], str, dict[str, Any]]:
        state = self._load_state()
        cached = state["cached"]
        remote_files = cached.get("remoteFiles") or {}

        if not remote_files:
            state = self._check_once_sync()
            cached = state["cached"]
            remote_files = cached.get("remoteFiles") or {}
            if cached.get("error") or not remote_files:
                raise HTTPException(400, cached.get("error") or "没有可更新的远端目标")

        if targets:
            chosen: list[str] = []
            for t in targets:
                if t not in ("zweb", "landing"):
                    raise HTTPException(400, f"未知更新目标: {t}")
                if t not in remote_files:
                    raise HTTPException(400, f"当前更新源未配置 {t} 目标")
                if t not in chosen:
                    chosen.append(t)
        else:
            changed = [t for t in (cached.get("changedTargets") or []) if t in remote_files]
            chosen = changed or list(remote_files.keys())

        if not chosen:
            raise HTTPException(400, "没有可更新的目标")

        cfg = state["config"]
        tok = str(cfg.get("githubToken") or "").strip()
        mirror = str(cfg.get("mirrorPrefix") or "").strip()

        # Phase 1: Download & validate ALL entries + ALL assets before writing anything
        downloaded: dict[str, tuple[bytes, list[tuple[Path, bytes]]]] = {}
        for target in chosen:
            meta = remote_files[target]
            try:
                raw_html = self._fetch_bytes(meta["url"], _MAX_HTML_BYTES, token=tok, mirror_prefix=mirror)
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(400, f"拉取 {target} 失败: {str(exc)[:200]}") from exc

            expected_sha = str(meta.get("sha256") or "").strip().lower()
            if expected_sha:
                actual_sha = hashlib.sha256(raw_html).hexdigest().lower()
                if actual_sha != expected_sha:
                    raise HTTPException(400, f"{target} SHA-256 校验失败：期望 {expected_sha}，实际 {actual_sha}")

            self._validate_html(target, raw_html)

            asset_blobs: list[tuple[Path, bytes]] = []
            for asset in meta.get("assets") or []:
                rel_path = _safe_rel_asset_path(str(asset["path"]))
                try:
                    a_raw = self._fetch_bytes(str(asset["url"]), _MAX_ASSET_BYTES, token=tok, mirror_prefix=mirror)
                except Exception as exc:
                    raise HTTPException(400, f"拉取 {target} 资源 {rel_path} 失败: {str(exc)[:200]}") from exc
                a_sha = str(asset.get("sha256") or "").strip().lower()
                if a_sha:
                    actual_a_sha = hashlib.sha256(a_raw).hexdigest().lower()
                    if actual_a_sha != a_sha:
                        raise HTTPException(
                            400,
                            f"{target} 资源 {rel_path} SHA-256 校验失败：期望 {a_sha}，实际 {actual_a_sha}",
                        )
                asset_blobs.append((rel_path, a_raw))

            downloaded[target] = (raw_html, asset_blobs)

        # Phase 2: Write versioned static assets first, preserve previous version, swap index.html LAST
        ver_slug = _safe_version_slug(str(cached.get("remoteVersion") or ""))
        for target, (raw_html, asset_blobs) in downloaded.items():
            tdir = self._target_dir(target)
            dst = self._target_path(target)
            try:
                if asset_blobs:
                    # 1. Stage into versioned release directory (keeps previous releases intact)
                    rel_dir = tdir / ".releases" / ver_slug
                    for rel_path, a_raw in asset_blobs:
                        _atomic_write_bytes(rel_dir / rel_path, a_raw, mode=0o644)

                    # 2. Backup existing assets into .releases/.prev before updating live paths
                    prev_dir = tdir / ".releases" / ".prev"
                    if prev_dir.exists():
                        shutil.rmtree(prev_dir, ignore_errors=True)
                    prev_manifest: list[str] = []
                    for rel_path, _ in asset_blobs:
                        live_asset = tdir / rel_path
                        if live_asset.is_file():
                            _atomic_write_bytes(prev_dir / rel_path, live_asset.read_bytes(), mode=0o644)
                            prev_manifest.append(rel_path.as_posix())
                    if prev_manifest:
                        _atomic_write_bytes(
                            prev_dir / ".manifest.json",
                            json.dumps(prev_manifest).encode("utf-8"),
                            mode=0o644,
                        )

                    # 3. Atomically write each asset to its live path
                    for rel_path, a_raw in asset_blobs:
                        _atomic_write_bytes(tdir / rel_path, a_raw, mode=0o644)

                # 4. Backup old index.html and atomically swap new index.html LAST
                if dst.exists():
                    bak = Path(str(dst) + ".bak")
                    _atomic_write_bytes(bak, dst.read_bytes(), mode=0o644)
                _atomic_write_bytes(dst, raw_html, mode=0o644)
            except OSError as exc:
                raise HTTPException(500, f"写入 {target} 失败: {str(exc)[:200]}") from exc

        applied = list(downloaded.keys())
        remaining = [t for t in (cached.get("changedTargets") or []) if t not in applied]
        applied_ver = str(cached.get("remoteVersion") or "")
        cached["lastAppliedAt"] = int(time.time())
        cached["lastAppliedVersion"] = applied_ver
        cached["changedTargets"] = remaining
        cached["hasUpdate"] = len(remaining) > 0
        cached["error"] = ""
        self._save_state(state)
        return applied, applied_ver, state

    async def apply_targets(self, targets: Optional[list[str]] = None) -> dict[str, Any]:
        async with self._lock:
            applied, version, state = await asyncio.to_thread(self._apply_targets_sync, targets)
        return {"ok": True, "applied": applied, "version": version, **self.status_payload(state)}

    def _rollback_targets_sync(self, targets: Optional[list[str]] = None) -> tuple[list[str], dict[str, Any]]:
        state = self._load_state()
        if targets:
            chosen: list[str] = []
            for t in targets:
                if t not in ("zweb", "landing"):
                    raise HTTPException(400, f"未知回滚目标: {t}")
                if t not in chosen:
                    chosen.append(t)
        else:
            chosen = [t for t in ("zweb", "landing") if Path(str(self._target_path(t)) + ".bak").is_file()]
            if not chosen:
                raise HTTPException(400, "没有找到可回滚的 .bak 备份")

        backups: dict[str, bytes] = {}
        for t in chosen:
            dst = self._target_path(t)
            bak = Path(str(dst) + ".bak")
            if not bak.is_file():
                raise HTTPException(400, f"{t} 没有可回滚的 .bak 备份")
            backups[t] = bak.read_bytes()

        for t, raw in backups.items():
            tdir = self._target_dir(t)
            dst = self._target_path(t)
            try:
                # Restore previous multi-asset snapshot if present
                prev_dir = tdir / ".releases" / ".prev"
                manifest_file = prev_dir / ".manifest.json"
                if manifest_file.is_file():
                    prev_paths = json.loads(manifest_file.read_text(encoding="utf-8"))
                    if isinstance(prev_paths, list):
                        for rel in prev_paths:
                            rel_p = _safe_rel_asset_path(str(rel))
                            src = prev_dir / rel_p
                            if src.is_file():
                                _atomic_write_bytes(tdir / rel_p, src.read_bytes(), mode=0o644)
                # Atomically swap index.html back
                _atomic_write_bytes(dst, raw, mode=0o644)
            except OSError as exc:
                raise HTTPException(500, f"回滚 {t} 失败: {str(exc)[:200]}") from exc

        state["cached"]["lastAppliedVersion"] = ""
        state["cached"]["error"] = ""
        self._save_state(state)
        return list(backups.keys()), state

    async def rollback_targets(self, targets: Optional[list[str]] = None) -> dict[str, Any]:
        async with self._lock:
            restored, state = await asyncio.to_thread(self._rollback_targets_sync, targets)
        return {"ok": True, "restored": restored, **self.status_payload(state)}

    async def auto_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(60)
                state = self._load_state()
                cfg = state["config"]
                if not cfg.get("enabled"):
                    continue
                interval = max(5, int(cfg.get("autoCheckMinutes") or 30)) * 60
                last_chk = float(state["cached"].get("checkedAt") or 0)
                if time.time() - last_chk >= interval:
                    await self.check_once()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                try:
                    st = self._load_state()
                    st["cached"]["error"] = str(exc)[:300]
                    self._save_state(st)
                except Exception:
                    pass
