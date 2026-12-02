"""Proxy pool, Clash controller integration, and egress selection."""

from __future__ import annotations

import asyncio
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Optional

from fastapi import HTTPException

if __package__ == "services":
    from adapters.clash_api import ClashAPIError, ClashClient
    from core.config import Settings
    from core.errors import NetworkRetryableError
    from db.connection import Database
    from db.repositories import KvRepo, ProxyRepo
else:
    from ..adapters.clash_api import ClashAPIError, ClashClient
    from ..core.config import Settings
    from ..core.errors import NetworkRetryableError
    from ..db.connection import Database
    from ..db.repositories import KvRepo, ProxyRepo


PROXY_SCHEMES = ("http://", "https://", "socks5://", "socks5h://")
_UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_DEFAULT_PROXY_CONFIG = {"enabled": False, "mode": "pool"}
_DEFAULT_CLASH_CONFIG = {
    "enabled": False,
    "api": "",
    "secret": "",
    "proxyUrl": "",
    "group": "",
}


def valid_proxy_url(url: str) -> bool:
    u = (url or "").strip()
    if not u or len(u) > 500:
        return False
    if any(ch in u for ch in ("\n", "\r", " ", "\t")):
        return False
    if not u.lower().startswith(PROXY_SCHEMES):
        return False
    try:
        parsed = urllib.parse.urlsplit(u)
        return bool(parsed.hostname)
    except ValueError:
        return False


def mask_proxy_url(url: str) -> str:
    """Mask user:pass@host -> user:***@host."""
    u = (url or "").strip()
    if "@" not in u:
        return u
    head, _, tail = u.rpartition("@")
    scheme_sep = head.find("://")
    if scheme_sep >= 0:
        scheme = head[: scheme_sep + 3]
        cred = head[scheme_sep + 3 :]
    else:
        scheme, cred = "", head
    if ":" in cred:
        user, _, _pwd = cred.partition(":")
        return scheme + user + ":***@" + tail
    return scheme + "***@" + tail


def _safe_proxy_id(raw: str) -> str:
    pid = re.sub(r"[^A-Za-z0-9_\-]", "", (raw or "").strip())
    if not pid:
        raise HTTPException(400, "账号 id 只能用字母数字-_")
    return pid[:40]


def probe_proxy_url(url: str, timeout: float = 8.0) -> dict[str, Any]:
    """Probe proxy reachability and latency."""
    t0 = time.time()
    if url.lower().startswith(("socks5://", "socks5h://")):
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname
        port = parsed.port or 1080
        if not host:
            return {"ok": False, "latencyMs": None, "error": "invalid socks5 proxy host"}
        try:
            with socket.create_connection((host, port), timeout=timeout):
                pass
            return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "error": ""}
        except Exception as exc:
            return {"ok": False, "latencyMs": None, "error": str(exc)[:180]}

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": url, "https": url}),
        urllib.request.HTTPSHandler(context=ctx),
    )
    try:
        req = urllib.request.Request(
            "https://www.gstatic.com/generate_204",
            headers={"User-Agent": _UA_BROWSER},
        )
        with opener.open(req, timeout=timeout) as resp:
            resp.read(64)
        return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "error": ""}
    except urllib.error.HTTPError as exc:
        if exc.code < 500:
            return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "error": ""}
        return {"ok": False, "latencyMs": None, "error": str(exc)[:180]}
    except Exception as exc:
        return {"ok": False, "latencyMs": None, "error": str(exc)[:180]}


class ProxyService:
    """Manage proxy pool, Clash config, and egress-aware CLI execution."""

    def __init__(self, settings: Settings, db: Database, cli: Any):
        self._settings = settings
        self._db = db
        self.cli = cli
        self._proxies = ProxyRepo(db)
        self._kv = KvRepo(db)

    def _load_config(self) -> dict[str, Any]:
        raw_cfg = self._kv.get("proxy_config")
        cfg = dict(_DEFAULT_PROXY_CONFIG)
        if isinstance(raw_cfg, dict):
            if "enabled" in raw_cfg:
                cfg["enabled"] = bool(raw_cfg["enabled"])
            if raw_cfg.get("mode") in ("pool", "clash"):
                cfg["mode"] = raw_cfg["mode"]

        raw_clash = self._kv.get("clash_config")
        clash = dict(_DEFAULT_CLASH_CONFIG)
        if isinstance(raw_clash, dict):
            for k in _DEFAULT_CLASH_CONFIG:
                if k in raw_clash:
                    clash[k] = raw_clash[k]
        clash["enabled"] = bool(clash.get("enabled"))

        return {
            "enabled": cfg["enabled"],
            "mode": cfg["mode"],
            "proxies": self._proxies.list(),
            "clash": clash,
        }

    def _enabled_proxies(self, cfg: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
        cfg = cfg or self._load_config()
        return [
            p for p in cfg.get("proxies", [])
            if p.get("enabled", True) and valid_proxy_url(str(p.get("url") or ""))
        ]

    def pick_proxy(self, exclude_ids: Optional[set[str] | list[str]] = None) -> Optional[dict[str, Any]]:
        cfg = self._load_config()
        if not cfg.get("enabled"):
            return None
        exclude = set(exclude_ids or ())
        cands = [p for p in self._enabled_proxies(cfg) if p.get("id") not in exclude]
        if not cands:
            return None
        cands.sort(key=lambda p: (float(p.get("lastUsed") or p.get("last_used_at") or 0),
                                  int(p.get("failCount") or p.get("fail_count") or 0)))
        return cands[0]

    def active_proxy_url(self) -> str:
        cfg = self._load_config()
        if not cfg.get("enabled"):
            return ""
        if cfg.get("mode") == "clash":
            return str((cfg.get("clash") or {}).get("proxyUrl") or "").strip()
        picked = self.pick_proxy()
        return str(picked.get("url") or "") if picked else ""

    def touch_proxy(self, pid: str, ok: bool, err: str = "", latency_ms: Optional[int] = None) -> None:
        if not pid:
            return
        record = self._proxies.get(pid)
        if record is None:
            return
        now = time.time()
        record["lastUsed"] = now
        if ok:
            record["lastOk"] = now
            record["failCount"] = 0
            record.pop("lastError", None)
            if latency_ms is not None:
                record["latencyMs"] = int(latency_ms)
        else:
            record["failCount"] = int(record.get("failCount") or record.get("fail_count") or 0) + 1
            record["lastError"] = (err or "")[:200]
        self._proxies.upsert(record)

    def public_view(self, cfg: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        cfg = cfg or self._load_config()
        clash = cfg.get("clash") or {}
        return {
            "enabled": bool(cfg.get("enabled")),
            "mode": cfg.get("mode") or "pool",
            "proxies": [
                {
                    "id": p.get("id"),
                    "url": mask_proxy_url(str(p.get("url") or "")),
                    "label": p.get("label", ""),
                    "enabled": bool(p.get("enabled", True)),
                    "lastUsed": p.get("lastUsed", p.get("last_used_at", 0)) or 0,
                    "lastOk": p.get("lastOk", p.get("last_ok_at", 0)) or 0,
                    "failCount": int(p.get("failCount") or p.get("fail_count") or 0),
                    "latencyMs": p.get("latencyMs", p.get("latency_ms")),
                    "lastError": str(p.get("lastError") or p.get("last_error") or "")[:200],
                }
                for p in cfg.get("proxies", [])
            ],
            "clash": {
                "enabled": bool(clash.get("enabled")),
                "api": str(clash.get("api") or ""),
                "hasSecret": bool(clash.get("secret")),
                "secret": "***" if clash.get("secret") else "",
                "proxyUrl": mask_proxy_url(str(clash.get("proxyUrl") or "")),
                "group": str(clash.get("group") or ""),
            },
        }

    def get_view(self) -> dict[str, Any]:
        cfg = self._load_config()
        view = self.public_view(cfg)
        view["activeUrl"] = mask_proxy_url(self.active_proxy_url())
        return view

    def configure(self, enabled: bool, mode: str, clash_in: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        cfg = self._load_config()
        new_mode = mode if mode in ("pool", "clash") else cfg["mode"]
        self._kv.set("proxy_config", {"enabled": bool(enabled), "mode": new_mode})

        incoming = clash_in or {}
        clash = dict(cfg.get("clash") or _DEFAULT_CLASH_CONFIG)
        for key in ("api", "proxyUrl", "group"):
            if key in incoming:
                val = str(incoming.get(key) or "").strip()
                if key == "proxyUrl" and val and not valid_proxy_url(val):
                    raise HTTPException(400, "代理出口协议必须是 http/https/socks5/socks5h")
                clash[key] = val
        if "enabled" in incoming:
            clash["enabled"] = bool(incoming.get("enabled"))
        if "secret" in incoming:
            sec = str(incoming.get("secret") or "").strip()
            if sec and sec != "***":
                clash["secret"] = sec
        self._kv.set("clash_config", clash)
        return {"ok": True, **self.public_view()}

    def add(self, url: str, label: str = "", proxy_id: str = "", enabled: bool = True) -> dict[str, Any]:
        cleaned = (url or "").strip()
        if not valid_proxy_url(cleaned):
            raise HTTPException(400, "代理地址必须以 http:// https:// socks5:// socks5h:// 开头")
        pid = _safe_proxy_id(proxy_id) if (proxy_id or "").strip() else "p" + uuid.uuid4().hex[:8]
        existing = self._proxies.get(pid)
        if existing is not None:
            existing.update({"url": cleaned, "label": (label or "").strip(), "enabled": bool(enabled)})
            self._proxies.upsert(existing)
        else:
            self._proxies.upsert({
                "id": pid,
                "url": cleaned,
                "label": (label or "").strip(),
                "enabled": bool(enabled),
                "lastUsed": 0,
                "lastOk": 0,
                "failCount": 0,
                "lastError": "",
            })
        return {"ok": True, "id": pid, **self.public_view()}

    def remove(self, proxy_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            cursor = conn.execute("DELETE FROM proxies WHERE id = ?", (proxy_id,))
            removed = cursor.rowcount
        return {"ok": True, "removed": removed, **self.public_view()}

    async def test_proxies(self, proxy_id: str = "") -> dict[str, Any]:
        cfg = self._load_config()
        if not proxy_id and cfg.get("mode") == "clash":
            clash_url = str((cfg.get("clash") or {}).get("proxyUrl") or "").strip()
            if clash_url and valid_proxy_url(clash_url):
                res = await asyncio.to_thread(probe_proxy_url, clash_url)
                return {
                    "ok": bool(res.get("ok")),
                    "results": [{"id": "clash", "url": mask_proxy_url(clash_url), **res}],
                }
            return {"ok": False, "results": [], "note": "请先填写 Clash 代理出口地址"}
        if proxy_id:
            targets = [p for p in cfg.get("proxies", []) if p.get("id") == proxy_id]
        else:
            targets = self._enabled_proxies(cfg)
        if not targets:
            return {"ok": False, "results": [], "note": "没有可测试的代理"}

        results = []
        for p in targets:
            res = await asyncio.to_thread(probe_proxy_url, str(p.get("url") or ""))
            self.touch_proxy(str(p["id"]), bool(res.get("ok")), str(res.get("error") or ""), res.get("latencyMs"))
            results.append({"id": p.get("id"), "url": mask_proxy_url(str(p.get("url") or "")), **res})
        return {"ok": any(x.get("ok") for x in results), "results": results}

    async def clash_groups(self) -> dict[str, Any]:
        cfg = self._load_config()
        clash = cfg.get("clash") or {}
        api = str(clash.get("api") or "").strip().rstrip("/")
        if not api:
            return {"ok": False, "error": "还没填 Clash Controller API", "groups": []}
        try:
            client = ClashClient(api, str(clash.get("secret") or ""))
            groups = await asyncio.to_thread(client.list_groups)
            return {"ok": True, "groups": groups}
        except (ValueError, ClashAPIError):
            return {"ok": False, "error": "连不上 Clash 控制器（检查地址/Secret）", "groups": []}

    async def _clash_switch_next(self, clash: dict[str, Any]) -> str:
        api = str(clash.get("api") or "").strip().rstrip("/")
        group = str(clash.get("group") or "").strip()
        if not api or not group:
            return ""
        try:
            client = ClashClient(api, str(clash.get("secret") or ""))
            return await asyncio.to_thread(client.switch_next, group)
        except (ValueError, ClashAPIError):
            return ""

    async def run_cli(
        self,
        args: list[str],
        *,
        timeout: float = 90.0,
        account: str | dict[str, Any] | None = None,
        domain: str | None = None,
        download_dir: Any = None,
    ) -> tuple[int, str, str]:
        """Run CLI with configured egress, rotating proxy or Clash node only on transport errors."""
        cfg = self._load_config()
        if not cfg.get("enabled"):
            return await self.cli.run(args, timeout=timeout, account=account, domain=domain)

        if cfg.get("mode") == "clash":
            clash = cfg.get("clash") or {}
            proxy_url = str(clash.get("proxyUrl") or "").strip()
            switched = False
            while True:
                try:
                    return await self.cli.run(
                        args, timeout=timeout, account=account, domain=domain, proxy_url=proxy_url,
                    )
                except NetworkRetryableError:
                    if switched or not (clash.get("enabled") and clash.get("api") and clash.get("group")):
                        raise
                    node = await self._clash_switch_next(clash)
                    if not node:
                        raise
                    switched = True

        # Pool mode: pick LRU proxy, rotate up to 2 times on NetworkRetryableError
        tried: list[str] = []
        rounds = 0
        while True:
            picked = self.pick_proxy(exclude_ids=tried)
            if not picked:
                return await self.cli.run(args, timeout=timeout, account=account, domain=domain)
            pid = str(picked["id"])
            url = str(picked.get("url") or "")
            try:
                res = await self.cli.run(
                    args, timeout=timeout, account=account, domain=domain, proxy_url=url,
                )
                self.touch_proxy(pid, True)
                return res
            except NetworkRetryableError as exc:
                self.touch_proxy(pid, False, str(exc))
                if pid not in tried:
                    tried.append(pid)
                enabled_count = len(self._enabled_proxies())
                if enabled_count > 1 and rounds < 2 and len(tried) < enabled_count:
                    rounds += 1
                    continue
                raise
            except Exception as exc:
                self.touch_proxy(pid, False, str(exc))
                raise
