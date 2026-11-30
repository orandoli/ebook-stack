"""Background domain/account synchronization service (refactored from harvest.py)."""

from __future__ import annotations

import asyncio
import json
import random
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import Any, Callable, Optional

if __package__ == "services":
    from core.config import Settings
    from db.connection import Database
    from db.repositories import CredentialRepo, DomainRepo, KvRepo, PoolRepo
else:
    from ..core.config import Settings
    from ..db.connection import Database
    from ..db.repositories import CredentialRepo, DomainRepo, KvRepo, PoolRepo


UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)
HOP_URL = "https://s.gamelives.xyz/?token={token}&r={r}"


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def http_get(url: str, *, proxy_url: str = "", timeout: float = 15.0, maxbytes: int = 400000) -> tuple[Optional[int], str]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        ctx = _ssl_context()
        handlers: list[Any] = [urllib.request.HTTPSHandler(context=ctx)]
        if proxy_url and proxy_url.lower().startswith(("http://", "https://")):
            handlers.append(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
        opener = urllib.request.build_opener(*handlers)
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(maxbytes).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read(maxbytes).decode("utf-8", "replace")
        except Exception:
            return exc.code, ""
    except Exception as exc:
        return None, str(exc)[:150]


def parse_hop(html: str) -> Optional[dict[str, str]]:
    m = re.search(r"defaultTarget\s*:\s*[\"']([^\"']+)[\"']", html)
    if not m:
        m = re.search(r"[?&]url=([^&\"'\s]+)", html)
    if not m:
        return None
    target = urllib.parse.unquote(m.group(1))
    host_m = re.match(r"https?://([^/]+)", target)
    uid = re.search(r"remix_userid=([0-9]+)", target)
    key = re.search(r"remix_userkey=([0-9a-fA-F]+)", target)
    if not host_m or not uid or not key:
        return None
    return {
        "host": host_m.group(1).lower(),
        "userId": uid.group(1),
        "userKey": key.group(1),
        "target": target,
    }


def fetch_official_domains(host: str, *, proxy_url: str = "") -> list[str]:
    st, body = http_get(f"https://{host}/eapi/info/domains", proxy_url=proxy_url, timeout=12)
    if st != 200 or not body.strip().startswith("{"):
        return []
    try:
        data = json.loads(body)
    except Exception:
        return []
    return [d.get("domain") for d in data.get("domains", []) if isinstance(d, dict) and d.get("domain")]


def _pool_id(host: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "-", host)[:30]


def _host_from_domain(domain: str) -> str:
    return re.sub(r"^https?://", "", (domain or "").strip()).split("/")[0].split(":")[0].lower()


class SyncService:
    """Coordinate domain/credential harvesting, SQLite persistence, and optional periodic loop."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        probe: Any,
        pool: Any = None,
        proxy: Any = None,
        *,
        fetcher: Optional[Callable[[int, int], list[dict[str, str]]]] = None,
    ):
        self._settings = settings
        self._db = db
        self._probe = probe
        self._pool = pool
        self._proxy = proxy
        self._fetcher = fetcher
        self._domains_repo = DomainRepo(db)
        self._creds_repo = CredentialRepo(db)
        self._pool_repo = PoolRepo(db)
        self._kv = KvRepo(db)

        self._state: dict[str, Any] = {"running": False}
        self._runs: list[dict[str, Any]] = []
        self._task: Optional[asyncio.Task[Any]] = None
        self._periodic_task: Optional[asyncio.Task[Any]] = None

    def _active_proxy(self) -> str:
        if self._proxy is not None and hasattr(self._proxy, "active_proxy_url"):
            return str(self._proxy.active_proxy_url() or "")
        return str(self._settings.zlib_proxy or "")

    def _collect_accounts_sync(self, n: int, workers: int) -> list[dict[str, str]]:
        token_path = self._settings.home / ".harvest-hop-token"
        try:
            token = token_path.read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
        pu = self._active_proxy()

        def _one_shot(_i: int) -> Optional[dict[str, str]]:
            url = HOP_URL.format(token=urllib.parse.quote(token, safe=""), r=random.randint(1, 10**7))
            st, html = http_get(url, proxy_url=pu)
            return parse_hop(html) if st == 200 else None

        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            got = list(executor.map(_one_shot, range(n)))

        out: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in got:
            if not item:
                continue
            key = (item["host"], item["userId"])
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    async def run_harvest_once(self, count: int = 20, workers: int = 4) -> dict[str, Any]:
        """Run one harvest cycle, persist to SQLite, provision pool, and optionally prune."""
        t0 = time.time()
        res: dict[str, Any] = {
            "startedAt": int(t0),
            "asked": count,
            "workers": workers,
            "accounts": [],
            "accountCount": 0,
            "yieldRate": 0.0,
            "entries": {},
            "officialDomains": [],
            "checked": [],
            "ok": [],
            "errors": [],
        }

        if self._fetcher is not None:
            accounts = await asyncio.to_thread(self._fetcher, count, workers)
        elif self._pool is None:
            # When running with only known pool/discovered domains (no external hop fetcher)
            accounts = []
        else:
            accounts = await asyncio.to_thread(self._collect_accounts_sync, count, workers)

        res["accounts"] = accounts
        res["accountCount"] = len(accounts)
        res["yieldRate"] = round(len(accounts) / count * 100, 1) if count else 0.0

        for a in accounts:
            entry = res["entries"].setdefault(a["host"], {"host": a["host"], "accounts": []})
            entry["accounts"].append({"userId": a["userId"], "userKey": a["userKey"]})

        pu = self._active_proxy()
        for host in list(res["entries"].keys()):
            doms = await asyncio.to_thread(fetch_official_domains, host, proxy_url=pu)
            res["entries"][host]["officialDomains"] = doms
            for d in doms:
                if d not in res["officialDomains"]:
                    res["officialDomains"].append(d)

        # Also include existing pool domains when probing
        candidate_hosts: list[str] = list(res["entries"].keys()) + list(res["officialDomains"])
        if not candidate_hosts:
            for acct in self._pool_repo.list():
                h = _host_from_domain(str(acct.get("domain") or ""))
                if h:
                    candidate_hosts.append(h)

        seen_hosts: set[str] = set()
        for host in candidate_hosts:
            clean_host = _host_from_domain(host)
            if not clean_host or clean_host in seen_hosts:
                continue
            seen_hosts.add(clean_host)
            try:
                pr = await self._probe.probe_domain("https://" + clean_host)
            except Exception as exc:
                pr = {
                    "domain": "https://" + clean_host,
                    "host": clean_host,
                    "verdict": "unknown",
                    "ok": False,
                    "detail": str(exc)[:150],
                }
            res["checked"].append(pr)

        res["ok"] = [c["domain"] for c in res["checked"] if c.get("ok")]
        res["finishedAt"] = int(time.time())
        res["durationSec"] = round(time.time() - t0, 1)

        store_info = self._save_results(res)

        fed: list[str] = []
        failed: list[dict[str, Any]] = []
        pruned: list[dict[str, Any]] = []

        if self._pool is not None and accounts and self._settings.harvest_provision:
            ok_hosts = {_host_from_domain(d) for d in res["ok"]}
            by_host: dict[str, list[dict[str, str]]] = {}
            for a in accounts:
                by_host.setdefault(a["host"], []).append(a)
            for host, accs in by_host.items():
                if host not in ok_hosts:
                    failed.append({"host": host, "reason": "域名体检未通过，不装"})
                    continue
                aid = _pool_id(host)
                ok, prof, used_uid, reason = await self._pool.provision_host_account(
                    aid, host, accs, per_host=self._settings.harvest_per_host,
                )
                if ok:
                    self._pool.add_account(aid, domain="https://" + host, label="harvest:" + host, enabled=True)
                    fed.append(aid)
                else:
                    failed.append({"host": host, "reason": reason})

            if self._settings.auto_prune:
                with suppress(Exception):
                    pr_res = await self._pool.check_pool(prune=True, ignore_grace=True)
                    pruned = pr_res.get("pruned") or []

        return {
            "result": res,
            "store": store_info,
            "fed": fed,
            "provisionFailed": failed,
            "pruned": pruned,
        }

    def _save_results(self, res: dict[str, Any]) -> dict[str, Any]:
        now = int(time.time())
        official_set = {_host_from_domain(d) for d in res.get("officialDomains", [])}

        for check in res.get("checked", []):
            if not isinstance(check, dict):
                continue
            dom = str(check.get("domain") or "")
            host = _host_from_domain(check.get("host") or dom)
            if not host:
                continue
            self._domains_repo.upsert({
                "host": host,
                "domain": dom or ("https://" + host),
                "official": host in official_set,
                "ok": bool(check.get("ok")),
                "verdict": check.get("verdict"),
                "checkedAt": check.get("checkedAt") or res.get("finishedAt") or now,
                "check": check,
            })

        added = 0
        for a in res.get("accounts", []):
            host = _host_from_domain(a.get("host", ""))
            uid = str(a.get("userId") or "")
            key = str(a.get("userKey") or "")
            if not host or not uid or not key:
                continue
            if self._creds_repo.get(host, uid) is None:
                added += 1
            self._creds_repo.upsert({
                "host": host,
                "userId": uid,
                "userKey": key,
                "foundAt": now,
            })

        history = self._kv.get("harvest_runs", [])
        if not isinstance(history, list):
            history = []
        history = (history + [res])[-50:]
        self._kv.set("harvest_runs", history)
        self._kv.set("harvest_latest", res)

        return {
            "accountsTotal": len(self._creds_repo.list()),
            "accountsAdded": added,
        }

    def domains(self) -> dict[str, Any]:
        latest = self._kv.get("harvest_latest")
        history = self._kv.get("harvest_runs", [])
        if not isinstance(history, list):
            history = []
        if not isinstance(latest, dict):
            return {
                "latest": None,
                "history": [],
                "ok": [],
                "note": "还没采集过，跑 scripts\\harvest.ps1",
            }
        finished = latest.get("finishedAt")
        checked = []
        for c in latest.get("checked", []) or []:
            if isinstance(c, dict):
                item = dict(c)
                item["checkedAt"] = c.get("checkedAt") or finished
                checked.append(item)
            else:
                checked.append(c)
        return {
            "latest": latest,
            "ok": latest.get("ok", []),
            "checked": checked,
            "entries": latest.get("entries", {}),
            "finishedAt": finished,
            "historyCount": len(history),
        }

    def start(self, count: int = 20, workers: int = 4) -> dict[str, Any]:
        n = max(1, min(int(count or 20), 200))
        w = max(1, min(int(workers or 4), 16))
        if self._state.get("running"):
            return {
                "ok": False,
                "error": "上一轮还没跑完",
                "since": self._state.get("since"),
            }

        self._state.pop("error", None)
        self._state.update({"running": True, "since": int(time.time()), "count": n})

        async def _bg() -> None:
            try:
                out = await self.run_harvest_once(n, w)
                res = out["result"]
                self._state.pop("error", None)
                self._state.update({
                    "running": False,
                    "lastAt": int(time.time()),
                    "accounts": res["accountCount"],
                    "yieldRate": res["yieldRate"],
                    "ok": res["ok"],
                    "store": out["store"],
                    "fed": out["fed"],
                    "provisionFailed": out["provisionFailed"],
                    "pruned": out["pruned"],
                })
                self._runs.append({
                    "at": int(time.time()),
                    "code": 0,
                    "ok": res["ok"],
                    "accounts": res["accountCount"],
                    "fed": out["fed"],
                    "failed": len(out["provisionFailed"]),
                    "pruned": len(out["pruned"]),
                })
            except asyncio.CancelledError:
                self._state["running"] = False
                raise
            except Exception as exc:
                self._state.update({"running": False, "error": str(exc)[:300]})
                self._runs.append({
                    "at": int(time.time()),
                    "code": 1,
                    "error": str(exc)[:300],
                })
            del self._runs[:-20]

        self._task = asyncio.create_task(_bg(), name="zweb-harvest-once")
        return {
            "ok": True,
            "started": True,
            "count": n,
            "workers": w,
            "poll": "/api/harvest-state",
        }

    async def wait(self) -> None:
        if self._task is not None:
            await self._task

    def state(self) -> dict[str, Any]:
        return {"state": dict(self._state), "runs": list(self._runs[-10:])}

    def log(self) -> dict[str, Any]:
        return {"runs": list(self._runs[-10:])}

    async def periodic(self) -> None:
        """Built-in periodic harvest loop (started in lifespan only when HARVEST_ENABLED=1)."""
        gap = max(360.0, float(self._settings.harvest_hours) * 3600.0)
        if not self._settings.harvest_once:
            await asyncio.sleep(20)
        while True:
            try:
                if not self._state.get("running"):
                    self.start(self._settings.harvest_count, self._settings.harvest_workers)
                    await self.wait()
            except asyncio.CancelledError:
                break
            except Exception:
                pass
            if self._settings.harvest_once:
                return
            await asyncio.sleep(gap)

    def start_periodic(self) -> Optional[asyncio.Task[Any]]:
        if not self._settings.harvest_enabled:
            return None
        self._periodic_task = asyncio.create_task(self.periodic(), name="zweb-harvest-periodic")
        return self._periodic_task

    async def stop(self) -> None:
        for t in (self._periodic_task, self._task):
            if t is not None and not t.done():
                t.cancel()
                with suppress(asyncio.CancelledError):
                    await t
        self._periodic_task = None
        self._task = None
