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
    from services.event_log import PoolEventLogger
else:
    from ..core.config import Settings
    from ..db.connection import Database
    from ..db.repositories import CredentialRepo, DomainRepo, KvRepo, PoolRepo
    from .event_log import PoolEventLogger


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
        event_log: Optional[PoolEventLogger] = None,
        fetcher: Optional[Callable[[int, int], list[dict[str, str]]]] = None,
    ):
        self._settings = settings
        self._db = db
        self._probe = probe
        self._pool = pool
        self._proxy = proxy
        self._event_log = event_log if event_log is not None else PoolEventLogger(db)
        self._fetcher = fetcher
        self._domains_repo = DomainRepo(db)
        self._creds_repo = CredentialRepo(db)
        self._pool_repo = PoolRepo(db)
        self._kv = KvRepo(db)

        self._state: dict[str, Any] = {"running": False}
        self._runs: list[dict[str, Any]] = []
        self._task: Optional[asyncio.Task[Any]] = None
        self._periodic_task: Optional[asyncio.Task[Any]] = None
        self._watchdog_task: Optional[asyncio.Task[Any]] = None
        self._cooldown_until: float = 0.0
        self._last_replenish_reason: str = ""
        self._replenish_in_flight: bool = False
        self._last_seen_quota: dict[str, int] = {}
        self._pool_revision: int = 1
        self._last_watchdog_at: float = 0.0
        self._next_watchdog_at: float = 0.0
        self._sweep_count: int = 0

    def get_policy(self) -> dict[str, Any]:
        defaults = {
            "minTarget": max(0, int(getattr(self._settings, "pool_target_size", 10) or 0)),
            "standbyTarget": max(0, int(getattr(self._settings, "pool_standby_size", 5) or 0)),
            "defaultAddCount": 3,
            "maxPoolSize": 30,
            "autoReplenish": bool(getattr(self._settings, "pool_auto_replenish", True)),
            "watchdogSec": max(15, int(getattr(self._settings, "pool_watchdog_sec", 60) or 60)),
            "cooldownSec": max(5, int(getattr(self._settings, "pool_replenish_cooldown_sec", 90) or 90)),
        }
        try:
            saved = self._kv.get("pool_policy")
        except Exception:
            saved = None
        if isinstance(saved, dict):
            out = dict(defaults)
            if "minTarget" in saved:
                out["minTarget"] = max(0, min(int(saved["minTarget"]), 30))
            if "standbyTarget" in saved:
                out["standbyTarget"] = max(0, min(int(saved["standbyTarget"]), 20))
            if "defaultAddCount" in saved:
                out["defaultAddCount"] = max(1, min(int(saved["defaultAddCount"]), 15))
            if "maxPoolSize" in saved:
                out["maxPoolSize"] = max(max(1, out["minTarget"]), min(int(saved["maxPoolSize"]), 50))
            if "autoReplenish" in saved:
                out["autoReplenish"] = bool(saved["autoReplenish"])
            if "watchdogSec" in saved:
                out["watchdogSec"] = max(15, min(int(saved["watchdogSec"]), 86400))
            if "cooldownSec" in saved:
                out["cooldownSec"] = max(5, min(int(saved["cooldownSec"]), 3600))
            return out
        return defaults

    def update_policy(self, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_policy()
        if "minTarget" in updates and updates["minTarget"] is not None:
            cur["minTarget"] = max(0, min(int(updates["minTarget"]), 30))
        if "standbyTarget" in updates and updates["standbyTarget"] is not None:
            cur["standbyTarget"] = max(0, min(int(updates["standbyTarget"]), 20))
        if "defaultAddCount" in updates and updates["defaultAddCount"] is not None:
            cur["defaultAddCount"] = max(1, min(int(updates["defaultAddCount"]), 15))
        if "maxPoolSize" in updates and updates["maxPoolSize"] is not None:
            cur["maxPoolSize"] = max(max(1, cur["minTarget"]), min(int(updates["maxPoolSize"]), 50))
        if "autoReplenish" in updates and updates["autoReplenish"] is not None:
            cur["autoReplenish"] = bool(updates["autoReplenish"])
        if "watchdogSec" in updates and updates["watchdogSec"] is not None:
            cur["watchdogSec"] = max(15, min(int(updates["watchdogSec"]), 86400))
        if "cooldownSec" in updates and updates["cooldownSec"] is not None:
            cur["cooldownSec"] = max(5, min(int(updates["cooldownSec"]), 3600))
        self._kv.set("pool_policy", cur)
        self._event_log.info(
            "policy",
            f"已更新池策略：活跃保底 {cur['minTarget']} · 热备保底 {cur['standbyTarget']} · "
            f"每次扩充 +{cur['defaultAddCount']} · 自动补齐={'开' if cur['autoReplenish'] else '关'} · 巡检 {cur['watchdogSec']}s",
        )
        return cur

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
            fed_h, failed_h = await self._provision_to_target(ok_hosts, by_host)
            fed.extend(fed_h)
            failed.extend(failed_h)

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

    def _active_count(self, *, tier: str = "active") -> int:
        if self._pool is None:
            return 0
        if hasattr(self._pool, "healthy_count"):
            try:
                return int(self._pool.healthy_count(tier=tier))
            except TypeError:
                return int(self._pool.healthy_count())
        return int(self._pool.status_counts().get("withSession", 0))

    def _standby_total(self) -> int:
        if self._pool is None:
            return 0
        return sum(
            1
            for a in self._pool.list_accounts(include_disabled=True)
            if str(a.get("tier") or "").strip().lower() == "standby"
        )

    def _next_slot_id(self, host: str, existing_ids: set[str], *, tier: str = "active") -> str:
        del host
        prefix = "standby-" if tier == "standby" else "slot-"
        for idx in range(1, 200):
            cand = f"{prefix}{idx}"
            if cand not in existing_ids:
                return cand
        return f"{prefix}{int(time.time()) % 100000}"

    async def _provision_to_target(
        self,
        ok_hosts: set[str],
        by_host: dict[str, list[dict[str, str]]],
        *,
        goal: Optional[int] = None,
        tier: str = "active",
    ) -> tuple[list[str], list[dict[str, Any]]]:
        """Provision distinct healthy accounts into given tier ('active'|'standby') until tier reaches goal."""
        if self._pool is None:
            return [], []
        policy = self.get_policy()
        default_goal = policy["standbyTarget"] if tier == "standby" else (policy["minTarget"] or 10)
        target = max(1, int(goal if goal is not None else default_goal))
        fed: list[str] = []
        failed: list[dict[str, Any]] = []

        existing = self._pool.list_accounts(include_disabled=True)
        existing_ids = {str(a["id"]) for a in existing}
        used_uids = {
            str(a.get("credUserId") or a.get("cred_user_id") or "")
            for a in existing
            if a.get("credUserId") or a.get("cred_user_id")
        }

        for host in list(by_host.keys()):
            if host not in ok_hosts:
                failed.append({"host": host, "reason": "域名体检未通过，不装"})

        valid_hosts = [h for h in by_host.keys() if h in ok_hosts]
        if not valid_hosts:
            return fed, failed

        active = self._standby_total() if tier == "standby" else self._active_count(tier=tier)
        host_idx = 0
        max_attempts = max(len(valid_hosts) * 2, (target - active) * 4 + 2)
        attempts = 0
        while active < target and attempts < max_attempts:
            host = valid_hosts[host_idx % len(valid_hosts)]
            host_idx += 1
            attempts += 1
            candidates = [a for a in by_host.get(host, []) if str(a.get("userId") or "") not in used_uids]
            if not candidates:
                if all(not [a for a in by_host.get(h, []) if str(a.get("userId") or "") not in used_uids] for h in valid_hosts):
                    break
                continue
            aid = self._next_slot_id(host, existing_ids, tier=tier)
            tag_label = "热备槽位" if tier == "standby" else "自动入池"
            self._event_log.info("login", f"正在预热/试登 {aid} ← https://{host}（候选 {len(candidates)} 组）")
            ok, prof, used_uid, reason = await self._pool.provision_host_account(
                aid, host, candidates, per_host=self._settings.harvest_per_host,
            )
            if ok:
                existing_ids.add(aid)
                if used_uid:
                    used_uids.add(str(used_uid))
                self._pool.add_account(aid, domain="https://" + host, label=tag_label, enabled=True)
                rem_txt = ""
                acct = self._pool.list_accounts(include_disabled=True)
                for row in acct:
                    if row.get("id") == aid:
                        row["tier"] = tier
                        row["credSource"] = "harvest"
                        if used_uid:
                            row["credUserId"] = str(used_uid)
                        if isinstance(prof, dict):
                            if prof.get("daily_remaining") is not None:
                                row["dailyRemaining"] = int(prof["daily_remaining"])
                            if prof.get("daily_allowed") is not None:
                                row["dailyAllowed"] = int(prof["daily_allowed"])
                            if prof.get("daily_remaining") is not None and prof.get("daily_allowed") is not None:
                                rem_txt = f" · 余量 {prof['daily_remaining']}/{prof['daily_allowed']}"
                        self._pool_repo.upsert(row)
                        break
                fed.append(aid)
                self._pool_revision += 1
                active = self._standby_total() if tier == "standby" else self._active_count(tier=tier)
                uid_tag = f" (uid={str(used_uid)[:4]}***)" if used_uid else ""
                verb = "预热热备成功" if tier == "standby" else "入池成功"
                self._event_log.ok("login", f"{verb} {aid} ← https://{host}{uid_tag}{rem_txt}（当前 {active}/{target}）")
            else:
                failed.append({"host": host, "reason": reason})
                self._event_log.warn("login", f"跳过 https://{host}：{reason}")
                valid_hosts = [h for h in valid_hosts if h != host]
                if not valid_hosts:
                    break

        return fed, failed

    def start_replenish(
        self,
        *,
        mode: str = "grow",
        add_count: Optional[int] = None,
        reason: str = "manual",
    ) -> dict[str, Any]:
        """Unified one-click replenish/grow orchestrator with real-time event logging."""
        if self._pool is None:
            return {"ok": False, "error": "账号池服务未就绪"}
        if self._state.get("running") or self._replenish_in_flight:
            return {
                "ok": False,
                "error": "上一轮采集/补池正在进行中",
                "since": self._state.get("since"),
            }

        policy = self.get_policy()
        clean_mode = mode if mode in ("grow", "ensure_min", "warm_standby") else "grow"
        target_tier = "standby" if clean_mode == "warm_standby" else "active"
        step_add = max(1, min(int(add_count if add_count is not None else policy["defaultAddCount"]), 15))
        min_target = int(policy["minTarget"])
        standby_target = int(policy["standbyTarget"])
        max_pool = int(policy["maxPoolSize"])

        now = time.time()
        self._replenish_in_flight = True
        self._last_replenish_reason = reason
        self._state.pop("error", None)
        self._state.update({
            "running": True,
            "since": int(now),
            "trigger": f"{clean_mode}:{reason}",
            "mode": clean_mode,
            "addCount": step_add,
        })

        async def _orchestrate() -> None:
            t0 = time.time()
            try:
                # 1) Prune dead/0-quota accounts first on manual grow (ensure_min/warm_standby follow watchdog/prune)
                pruned: list[dict[str, Any]] = []
                if clean_mode == "grow" and self._active_count(tier="active") > 0:
                    self._event_log.info("probe", "开始巡检存量账号，自动清理失效或 0 配额槽位…")
                    with suppress(Exception):
                        pr_res = await self._pool.check_pool(prune=True, ignore_grace=False)
                        pruned = pr_res.get("pruned") or []
                    for item in pruned:
                        self._event_log.warn(
                            "prune",
                            f"已清理失效账号 {item.get('id')}（{item.get('domain', '—')}）：{item.get('reason', '')}",
                        )

                alive_before = self._active_count(tier=target_tier)
                if clean_mode == "grow":
                    goal = min(max_pool, max(min_target, alive_before + step_add))
                    self._event_log.info(
                        "harvest",
                        f"触发一键采集扩容（当前 {alive_before} 个 → 目标 {goal} 个，计划新增 +{max(0, goal - alive_before)} 个）",
                    )
                elif clean_mode == "warm_standby":
                    goal = standby_target
                    sb_total = self._standby_total()
                    if alive_before >= goal or sb_total >= goal:
                        self._state.update({"running": False, "lastAt": int(time.time()), "goal": goal})
                        return
                    self._event_log.info(
                        "watchdog",
                        f"后台预热热备池（当前热备 {alive_before} → 目标 {goal} 个）",
                    )
                else:
                    goal = min_target
                    if alive_before >= goal:
                        self._event_log.ok("watchdog", f"当前可用 {alive_before} 个，已满足保底目标 {goal} 个")
                        self._state.update({"running": False, "lastAt": int(time.time()), "goal": goal})
                        return
                    self._event_log.info(
                        "watchdog",
                        f"触发自动保底补齐（原因：{reason}，当前 {alive_before} 个 → 保底 {goal} 个）",
                    )

                self._state["goal"] = goal
                if alive_before >= goal:
                    self._event_log.warn("harvest", f"已达容量上限 {goal} 个，无需继续扩容")
                    self._state.update({"running": False, "lastAt": int(time.time()), "goal": goal})
                    return

                fed_all: list[str] = []
                failed_all: list[dict[str, Any]] = []

                # 1.5) Instant (<10ms) promotion from Warm Standby Pool when filling active pool!
                if target_tier == "active" and hasattr(self._pool, "promote_standby"):
                    need_now = max(0, goal - self._active_count(tier="active"))
                    if need_now > 0:
                        promoted = self._pool.promote_standby(need_now)
                        for p_acct in promoted:
                            fed_all.append(str(p_acct["id"]))
                            self._pool_revision += 1
                            rem = p_acct.get("dailyRemaining", p_acct.get("daily_remaining"))
                            cap = p_acct.get("dailyAllowed", p_acct.get("daily_allowed"))
                            rem_s = f"（余量 {rem}/{cap}）" if rem is not None and cap is not None else ""
                            self._event_log.ok(
                                "login",
                                f"秒级晋升热备槽位 {p_acct['id']} → 活跃池{rem_s}",
                            )

                # 2) Fast-path from cached verified domains + healthy active-pool hosts + unused credentials in SQLite
                if self._active_count(tier=target_tier) < goal:
                    ok_domains = [d for d in self._domains_repo.list() if d.get("ok")]
                    ok_hosts = {_host_from_domain(str(d.get("host") or d.get("domain") or "")) for d in ok_domains}
                    if self._pool is not None:
                        for acct in self._pool.list_accounts():
                            rem = acct.get("dailyRemaining", acct.get("daily_remaining"))
                            if acct.get("enabled", True) and (rem is None or int(rem) > 0):
                                h = _host_from_domain(str(acct.get("domain") or ""))
                                if h:
                                    ok_hosts.add(h)
                    ok_hosts.discard("")
                    if ok_hosts:
                        by_host: dict[str, list[dict[str, str]]] = {}
                        total_cached = 0
                        for host in ok_hosts:
                            creds = [
                                {
                                    "host": host,
                                    "userId": str(r.get("userId") or r.get("user_id") or ""),
                                    "userKey": str(r.get("userKey") or r.get("user_key") or ""),
                                }
                                for r in self._creds_repo.list(host=host)
                                if (r.get("userId") or r.get("user_id")) and (r.get("userKey") or r.get("user_key"))
                            ]
                            if creds:
                                by_host[host] = creds
                                total_cached += len(creds)
                        if by_host:
                            self._event_log.info(
                                "harvest",
                                f"优先检查本地凭据缓存：命中 {len(by_host)} 个可用域名、{total_cached} 组候选凭据",
                            )
                            fed_c, fail_c = await self._provision_to_target(ok_hosts, by_host, goal=goal, tier=target_tier)
                            fed_all.extend(fed_c)
                            failed_all.extend(fail_c)

                # 3) If still below goal, harvest fresh hop batch + probe EAPI domains + provision
                res_summary: dict[str, Any] = {}
                if self._active_count(tier=target_tier) < goal:
                    deficit = max(1, goal - self._active_count(tier=target_tier))
                    req_n = max(self._settings.harvest_count, min(80, deficit * 8))
                    self._event_log.info(
                        "harvest",
                        f"本地缓存尚缺 {deficit} 个，开始抓取跳板新凭据（{req_n} 轮 / {self._settings.harvest_workers} 线程）…",
                    )
                    if self._fetcher is not None:
                        accounts = await asyncio.to_thread(self._fetcher, req_n, self._settings.harvest_workers)
                    else:
                        accounts = await asyncio.to_thread(self._collect_accounts_sync, req_n, self._settings.harvest_workers)
                    self._event_log.info("harvest", f"跳板抓取完成：拿到 {len(accounts)} 组去重凭据")

                    pu = self._active_proxy()
                    entries: dict[str, dict[str, Any]] = {}
                    for a in accounts:
                        ent = entries.setdefault(a["host"], {"host": a["host"], "accounts": []})
                        ent["accounts"].append({"userId": a["userId"], "userKey": a["userKey"]})

                    official: list[str] = []
                    for host in list(entries.keys()):
                        doms = await asyncio.to_thread(fetch_official_domains, host, proxy_url=pu)
                        entries[host]["officialDomains"] = doms
                        for d in doms:
                            if d not in official:
                                official.append(d)

                    candidate_hosts = list(entries.keys()) + official
                    checked: list[dict[str, Any]] = []
                    seen_h: set[str] = set()
                    for host in candidate_hosts:
                        ch = _host_from_domain(host)
                        if not ch or ch in seen_h:
                            continue
                        seen_h.add(ch)
                        try:
                            try:
                                pr = await self._probe.probe_domain("https://" + ch, allow_fake_ip=True)
                            except TypeError:
                                pr = await self._probe.probe_domain("https://" + ch)
                        except Exception as exc:
                            pr = {"domain": "https://" + ch, "host": ch, "verdict": "unknown", "ok": False, "detail": str(exc)[:120]}
                        checked.append(pr)
                        if pr.get("ok"):
                            self._event_log.ok("probe", f"域名体检通过 https://{ch} ({pr.get('verdict', 'eapi')})")
                        else:
                            self._event_log.warn("probe", f"域名不可用 https://{ch}：{pr.get('verdict', '?')} {pr.get('detail', '')[:80]}")

                    ok_list = [c["domain"] for c in checked if c.get("ok")]
                    res_summary = {
                        "startedAt": int(t0),
                        "finishedAt": int(time.time()),
                        "durationSec": round(time.time() - t0, 1),
                        "asked": req_n,
                        "workers": self._settings.harvest_workers,
                        "accounts": accounts,
                        "accountCount": len(accounts),
                        "yieldRate": round(len(accounts) / req_n * 100, 1) if req_n else 0.0,
                        "entries": entries,
                        "officialDomains": official,
                        "checked": checked,
                        "ok": ok_list,
                        "errors": [],
                    }
                    store_info = self._save_results(res_summary)
                    ok_hosts_fresh = {_host_from_domain(d) for d in ok_list}
                    by_host_fresh: dict[str, list[dict[str, str]]] = {}
                    for a in accounts:
                        by_host_fresh.setdefault(a["host"], []).append(a)
                    fed_f, fail_f = await self._provision_to_target(ok_hosts_fresh, by_host_fresh, goal=goal, tier=target_tier)
                    fed_all.extend(fed_f)
                    failed_all.extend(fail_f)
                else:
                    store_info = {"accountsTotal": len(self._creds_repo.list()), "accountsAdded": 0}

                alive_after = self._active_count(tier=target_tier)
                elapsed = round(time.time() - t0, 1)
                if clean_mode == "warm_standby" and alive_after >= goal:
                    self._event_log.ok(
                        "watchdog",
                        f"热备池预热完成：当前热备 {alive_after}/{goal} 就绪（耗时 {elapsed}s）",
                    )
                elif clean_mode == "warm_standby":
                    self._cooldown_until = time.time() + float(policy["cooldownSec"])
                    self._event_log.warn(
                        "watchdog",
                        f"热备池预热未满：本次新增 {len(fed_all)} 个，当前热备 {alive_after}/{goal}（耗时 {elapsed}s）",
                    )
                elif alive_after >= goal:
                    self._event_log.ok(
                        "harvest",
                        f"补池完成：本次新增 {len(fed_all)} 个，当前活跃在线 {alive_after} 个（耗时 {elapsed}s）",
                    )
                else:
                    self._cooldown_until = time.time() + float(policy["cooldownSec"])
                    self._event_log.warn(
                        "harvest",
                        f"本轮结束：新增 {len(fed_all)} 个，当前在线 {alive_after}/{goal} 个（耗时 {elapsed}s；"
                        f"若直连受阻请检查代理设置）",
                    )

                self._state.update({
                    "running": False,
                    "lastAt": int(time.time()),
                    "goal": goal,
                    "accounts": res_summary.get("accountCount", 0),
                    "yieldRate": res_summary.get("yieldRate", 0.0),
                    "ok": res_summary.get("ok", []),
                    "store": store_info,
                    "fed": fed_all,
                    "provisionFailed": failed_all,
                    "pruned": pruned,
                })
                self._runs.append({
                    "at": int(time.time()),
                    "code": 0,
                    "trigger": f"{clean_mode}:{reason}",
                    "fed": fed_all,
                    "failed": len(failed_all),
                    "pruned": len(pruned),
                })
            except asyncio.CancelledError:
                self._state["running"] = False
                self._event_log.warn("harvest", "补池任务已取消")
                raise
            except Exception as exc:
                self._cooldown_until = time.time() + float(policy["cooldownSec"])
                self._state.update({"running": False, "error": str(exc)[:300]})
                self._event_log.error("harvest", f"补池异常：{str(exc)[:240]}")
                self._runs.append({
                    "at": int(time.time()),
                    "code": 1,
                    "trigger": f"{clean_mode}:{reason}",
                    "error": str(exc)[:300],
                })
            finally:
                self._replenish_in_flight = False
                del self._runs[:-20]

        self._task = asyncio.create_task(_orchestrate(), name="zweb-pool-replenish")
        return {
            "ok": True,
            "started": True,
            "mode": clean_mode,
            "addCount": step_add,
            "poll": "/api/pool/logs",
        }

    def request_replenish(self, reason: str = "deficit") -> bool:
        """Event-driven auto-replenish: top up pool back to minTarget on expiry/prune."""
        policy = self.get_policy()
        target = int(policy["minTarget"])
        if target <= 0 or not policy["autoReplenish"]:
            return False
        if self._pool is None or self._state.get("running") or self._replenish_in_flight:
            return False
        if self._active_count() >= target:
            return False
        if time.time() < self._cooldown_until:
            return False
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return False
        res = self.start_replenish(mode="ensure_min", reason=reason)
        return bool(res.get("started"))

    def logs_view(self, after_id: int = 0, limit: int = 120) -> dict[str, Any]:
        logs, last_id = self._event_log.list_after(after_id=after_id, limit=limit)
        policy = self.get_policy()
        alive = self._active_count(tier="active")
        standby_ready = self._active_count(tier="standby")
        return {
            "ok": True,
            "running": bool(self._state.get("running")),
            "goal": self._state.get("goal", policy["minTarget"]),
            "alive": alive,
            "policy": policy,
            "watchdog": {
                "enabled": bool(policy["autoReplenish"]) and int(policy["minTarget"]) > 0,
                "intervalSec": int(policy["watchdogSec"]),
                "lastCheckAt": int(self._last_watchdog_at) if self._last_watchdog_at else None,
                "nextCheckAt": int(self._next_watchdog_at) if self._next_watchdog_at else None,
                "healthyCount": alive,
                "minTarget": int(policy["minTarget"]),
                "standbyReady": standby_ready,
                "standbyTarget": int(policy["standbyTarget"]),
                "poolRevision": self._pool_revision,
            },
            "logs": logs,
            "lastId": last_id,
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
        st = dict(self._state)
        st["targetSize"] = int(getattr(self._settings, "pool_target_size", 3) or 0)
        st["activeCount"] = self._active_count()
        st["autoReplenish"] = bool(getattr(self._settings, "pool_auto_replenish", True))
        if self._cooldown_until > time.time():
            st["cooldownUntil"] = int(self._cooldown_until)
        if self._last_replenish_reason:
            st["lastReplenishReason"] = self._last_replenish_reason
        return {"state": st, "runs": list(self._runs[-10:])}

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

    async def run_watchdog_sweep(self, *, first: bool = False) -> dict[str, Any]:
        """Run one shared-pool supervision sweep: detect external quota drops, prune 0-quota/dead, refill to minTarget."""
        policy = self.get_policy()
        target = int(policy["minTarget"])
        interval = max(15, int(policy["watchdogSec"]))
        self._last_watchdog_at = time.time()
        self._next_watchdog_at = self._last_watchdog_at + interval

        if not policy["autoReplenish"] or target <= 0 or self._pool is None:
            return {"skipped": True}
        if self._state.get("running") or self._replenish_in_flight:
            return {"skipped": True, "busy": True}

        self._sweep_count += 1
        changed = False
        pruned: list[dict[str, Any]] = []
        drops: list[str] = []

        # 1) Probe existing accounts to detect external shared-pool quota consumption
        accts_before = self._pool.list_accounts(include_disabled=True)
        if accts_before:
            for a in accts_before:
                aid = str(a.get("id") or "")
                rem = a.get("dailyRemaining", a.get("daily_remaining"))
                if aid and rem is not None and aid not in self._last_seen_quota:
                    with suppress(TypeError, ValueError):
                        self._last_seen_quota[aid] = int(rem)

            pr_res = await self._pool.check_pool(prune=True, ignore_grace=False, concurrency=4)
            pruned = pr_res.get("pruned") or []
            probed_accounts = pr_res.get("accounts") or []

            for item in pruned:
                aid = str(item.get("id") or "")
                self._last_seen_quota.pop(aid, None)
                changed = True
                self._event_log.warn(
                    "watchdog",
                    f"外部消耗/失效剔除 {aid}（{item.get('domain', '—')}）：{item.get('reason', '')}",
                )

            total_quota = 0
            for a in probed_accounts:
                aid = str(a.get("id") or "")
                prof = a.get("profile") or {}
                rem = prof.get("daily_remaining")
                if rem is not None:
                    with suppress(TypeError, ValueError):
                        rem_i = int(rem)
                        total_quota += max(0, rem_i)
                        prev_i = self._last_seen_quota.get(aid)
                        if prev_i is not None and rem_i < prev_i:
                            changed = True
                            drops.append(f"{aid}: {prev_i}→{rem_i}")
                        self._last_seen_quota[aid] = rem_i

            if drops:
                self._event_log.warn(
                    "watchdog",
                    f"检测到公用池外部配额消耗：{', '.join(drops[:6])}"
                    + (f" 等 {len(drops)} 个槽位" if len(drops) > 6 else ""),
                )

            if changed:
                self._pool_revision += 1
        else:
            total_quota = 0

        # 2) Ensure alive active accounts >= minTarget (promote from warm standby in <10ms first!)
        alive = self._active_count(tier="active")
        replenished = False
        if self._state.get("running") and self._task is not None:
            replenished = True
            await self.wait()
            self._pool_revision += 1
            alive = self._active_count(tier="active")
        elif alive < target:
            reason = "startup-deficit" if first else "watchdog-deficit"
            started = self.request_replenish(reason)
            if started:
                replenished = True
                await self.wait()
                self._pool_revision += 1
                alive = self._active_count(tier="active")

        # 3) Silently pre-warm standby pool back to standbyTarget (default 5) when active is healthy
        standby_target = int(policy.get("standbyTarget") or 0)
        standby_ready = self._active_count(tier="standby")
        standby_total = self._standby_total()
        if (standby_target > 0 and alive >= target and standby_ready < standby_target
                and standby_total < standby_target
                and not self._state.get("running") and not self._replenish_in_flight
                and time.time() >= self._cooldown_until):
            res_sb = self.start_replenish(mode="warm_standby", reason="watchdog-standby")
            if res_sb.get("started"):
                await self.wait()
                self._pool_revision += 1
                standby_ready = self._active_count(tier="standby")
        elif not changed and not replenished and (first or self._sweep_count % 10 == 0):
            self._event_log.info(
                "watchdog",
                f"实时监督正常：活跃 {alive}/{target} · 热备 {standby_ready}/{standby_target} · "
                f"合计剩余配额 {total_quota} 次（每 {interval}s 巡检）",
            )

        self._last_watchdog_at = time.time()
        self._next_watchdog_at = self._last_watchdog_at + interval
        return {
            "skipped": False,
            "alive": alive,
            "target": target,
            "pruned": len(pruned),
            "drops": len(drops),
            "replenished": replenished,
        }

    async def pool_watchdog(self) -> None:
        """Continuously supervise shared-pool survival & quota and keep >= minTarget accounts alive."""
        if self._pool is None:
            return
        startup_delay = max(0, int(getattr(self._settings, "pool_watchdog_startup_delay_sec", 5)))
        if startup_delay > 0:
            self._next_watchdog_at = time.time() + startup_delay
            await asyncio.sleep(startup_delay)
        first = True
        while True:
            policy = self.get_policy()
            interval = max(15, int(policy["watchdogSec"]))
            try:
                await self.run_watchdog_sweep(first=first)
                first = False
            except asyncio.CancelledError:
                break
            except Exception as exc:
                first = False
                self._event_log.warn("watchdog", f"监督巡检异常：{str(exc)[:160]}")
            self._next_watchdog_at = time.time() + interval
            await asyncio.sleep(interval)

    def start_pool_watchdog(self) -> Optional[asyncio.Task[Any]]:
        if self._pool is None:
            return None
        self._watchdog_task = asyncio.create_task(self.pool_watchdog(), name="zweb-pool-watchdog")
        return self._watchdog_task

    async def stop(self) -> None:
        for t in (self._watchdog_task, self._periodic_task, self._task):
            if t is not None and not t.done():
                t.cancel()
                with suppress(asyncio.CancelledError):
                    await t
        self._watchdog_task = None
        self._periodic_task = None
        self._task = None
