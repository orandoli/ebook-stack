"""Account pool management with read/write separation and safe provisioning."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException

if __package__ == "services":
    from adapters.zlib_cli import parse_json, write_cookies
    from core.config import Settings
    from core.errors import AuthExpiredError, ZwebError
    from db.connection import Database
    from db.repositories import CredentialRepo, PoolRepo
else:
    from ..adapters.zlib_cli import parse_json, write_cookies
    from ..core.config import Settings
    from ..core.errors import AuthExpiredError, ZwebError
    from ..db.connection import Database
    from ..db.repositories import CredentialRepo, PoolRepo


_AUTH_DEAD_RE = re.compile(
    r"not logged|authoriz|unauthor|\b(401|403)\b|forbidden|session expired|"
    r"invalid token|login required",
    re.I,
)
_QUOTA_DEAD_RE = re.compile(
    r"quota|daily limit|limit reached|downloads?\s*limit|0\s*remaining",
    re.I,
)


def safe_account_id(aid: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-]", "", (aid or "").strip())
    if not cleaned:
        raise HTTPException(400, "账号 id 只能用字母数字-_")
    return cleaned[:40]


def normalize_domain(raw: str) -> str:
    d = (raw or "").strip().rstrip("/")
    if not d:
        raise HTTPException(400, "domain 不能为空")
    if not d.startswith(("http://", "https://")):
        d = "https://" + d
    host = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0].lower()
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-.]{0,251}[A-Za-z0-9])?", host) or "." not in host:
        raise HTTPException(400, "不是合法域名: " + raw[:80])
    return "https://" + host


def auto_account_id(domain: str) -> str:
    host = re.sub(r"^https?://", "", domain).split("/")[0].split(":")[0].lower()
    return safe_account_id(host.replace(".", "-"))


def mask_key(k: str) -> str:
    if not k:
        return ""
    if len(k) <= 8:
        return "***"
    return k[:4] + "***" + k[-4:]


class PoolService:
    """Manage pool accounts in SQLite with strict GET/POST read-write separation."""

    def __init__(self, settings: Settings, db: Database, proxy: Any):
        self._settings = settings
        self._db = db
        self._proxy = proxy
        self._pool = PoolRepo(db)
        self._creds = CredentialRepo(db)
        self.prune_log: list[dict[str, Any]] = []
        self._on_pool_deficit: Optional[Any] = None

    def set_on_pool_deficit(self, callback: Optional[Any]) -> None:
        self._on_pool_deficit = callback

    @staticmethod
    def _tier_of(acct: dict[str, Any]) -> str:
        return "standby" if str(acct.get("tier") or "").strip().lower() == "standby" else "active"

    def healthy_count(self, *, tier: str = "active") -> int:
        """Count enabled accounts in the given tier ('active'|'standby'|'all') with valid session & quota > 0."""
        cnt = 0
        for a in self._pool.list(enabled=True):
            if tier != "all" and self._tier_of(a) != tier:
                continue
            if not self._session_file(a["id"]).is_file():
                continue
            fails = int(a.get("failCount") or a.get("fail_count") or 0)
            if fails > 0:
                continue
            rem = a.get("dailyRemaining", a.get("daily_remaining"))
            if rem is not None:
                try:
                    if int(rem) <= 0:
                        continue
                except (TypeError, ValueError):
                    pass
            cnt += 1
        return cnt

    def promote_standby(self, count: int = 1) -> list[dict[str, Any]]:
        """Instantly (<10ms) promote up to `count` healthiest warm-standby slots into active pool."""
        need = max(0, int(count or 0))
        if need <= 0:
            return []
        candidates: list[dict[str, Any]] = []
        for a in self._pool.list(enabled=True):
            if self._tier_of(a) != "standby":
                continue
            if not self._session_file(a["id"]).is_file():
                continue
            fails = int(a.get("failCount") or a.get("fail_count") or 0)
            if fails > 0:
                continue
            rem = a.get("dailyRemaining", a.get("daily_remaining"))
            if rem is not None:
                try:
                    if int(rem) <= 0:
                        continue
                except (TypeError, ValueError):
                    pass
            candidates.append(a)

        if not candidates:
            return []

        candidates.sort(
            key=lambda a: (
                int(a.get("dailyRemaining") if a.get("dailyRemaining") is not None else (a.get("daily_remaining") if a.get("daily_remaining") is not None else 1)),
                float(a.get("lastCheckedAt") or a.get("last_checked_at") or a.get("addedAt") or 0),
            ),
            reverse=True,
        )

        promoted: list[dict[str, Any]] = []
        now = time.time()
        for a in candidates[:need]:
            a["tier"] = "active"
            if str(a.get("label") or "") == "热备槽位":
                a["label"] = "热备晋升"
            a["promotedAt"] = now
            self._pool.upsert(a)
            promoted.append(a)
        return promoted

    def _notify_deficit_if_needed(self, reason: str) -> None:
        cb = self._on_pool_deficit
        target = int(getattr(self._settings, "pool_target_size", 0) or 0)
        if cb is None or target <= 0 or not getattr(self._settings, "pool_auto_replenish", False):
            return
        if self.healthy_count(tier="active") < target:
            try:
                cb(reason)
            except Exception:
                pass

    def account_home(self, aid: Optional[str]) -> Path:
        if not aid:
            return self._settings.home
        return self._settings.accounts_dir / safe_account_id(aid)

    def _session_file(self, aid: Optional[str]) -> Path:
        return self.account_home(aid) / ".config" / "zlib" / "session.json"

    def account_domain(self, aid: Optional[str]) -> str:
        if not aid:
            return ""
        acct = self._pool.get(aid)
        return str((acct or {}).get("domain") or "").strip()

    def status_counts(self) -> dict[str, int]:
        all_accts = self._pool.list()
        active = [a for a in all_accts if self._tier_of(a) == "active"]
        enabled = [a for a in active if a.get("enabled", True)]
        with_session = sum(1 for a in enabled if self._session_file(a["id"]).is_file())
        return {
            "total": len(active),
            "enabled": len(enabled),
            "withSession": with_session,
        }

    def list_accounts(self, *, include_disabled: bool = True, tier: str = "all") -> list[dict[str, Any]]:
        rows = self._pool.list() if include_disabled else self._pool.list(enabled=True)
        if tier == "all":
            return rows
        return [a for a in rows if self._tier_of(a) == tier]

    def ordered_accounts(self, prefer: Optional[str] = None) -> list[dict[str, Any]]:
        accts = [a for a in self._pool.list(enabled=True) if self._tier_of(a) == "active"]
        if prefer:
            head = [a for a in accts if a["id"] == prefer]
            tail = [a for a in accts if a["id"] != prefer]
            return head + sorted(tail, key=lambda a: float(a.get("lastUsed") or a.get("last_used_at") or 0))
        return sorted(accts, key=lambda a: float(a.get("lastUsed") or a.get("last_used_at") or 0))

    def record_outcome(self, aid: str, *, ok: bool, error: str = "") -> None:
        if not aid:
            return
        acct = self._pool.get(aid)
        if acct is None:
            return
        now = time.time()
        acct["lastUsed"] = now
        if ok:
            acct["lastOk"] = now
            acct.pop("lastError", None)
            acct["failCount"] = 0
        else:
            acct["lastError"] = (error or "")[:300]
            acct["failCount"] = int(acct.get("failCount") or acct.get("fail_count") or 0) + 1
        self._pool.upsert(acct)

    def _snapshot_item(self, acct: dict[str, Any]) -> dict[str, Any]:
        aid = acct["id"]
        has_session = self._session_file(aid).is_file()
        rem = acct.get("dailyRemaining", acct.get("daily_remaining"))
        allowed = acct.get("dailyAllowed", acct.get("daily_allowed"))
        email = acct.get("email")
        profile: Optional[dict[str, Any]] = None
        if rem is not None or allowed is not None or email is not None:
            profile = {}
            if rem is not None:
                profile["daily_remaining"] = rem
            if allowed is not None:
                profile["daily_allowed"] = allowed
            if email is not None:
                profile["email"] = email

        last_error = str(acct.get("lastError") or acct.get("last_error") or "")
        fail_count = int(acct.get("failCount") or acct.get("fail_count") or 0)
        last_checked = acct.get("lastCheckedAt", acct.get("last_checked_at"))
        ok = bool(has_session and fail_count == 0 and not last_error and (profile is not None or last_checked))

        return {
            "id": aid,
            "domain": acct.get("domain", ""),
            "label": acct.get("label", ""),
            "enabled": bool(acct.get("enabled", True)),
            "ok": ok,
            "profile": profile,
            "hasSession": has_session,
            "lastUsed": acct.get("lastUsed", acct.get("last_used_at")),
            "lastOk": acct.get("lastOk", acct.get("last_ok_at")),
            "lastError": last_error,
            "lastCheckedAt": last_checked,
            "failCount": fail_count,
            "credSource": acct.get("credSource", acct.get("cred_source", "")),
            "error": "" if ok else last_error,
        }

    def list_pool_snapshot(self) -> dict[str, Any]:
        """Pure read-only snapshot of active pool + standby count from SQLite."""
        all_accts = self._pool.list()
        active = [a for a in all_accts if self._tier_of(a) == "active"]
        standby_ready = self.healthy_count(tier="standby")
        standby_total = sum(1 for a in all_accts if self._tier_of(a) == "standby")
        if not active:
            return {
                "accounts": [],
                "pruned": [],
                "standbyReady": standby_ready,
                "standbyTotal": standby_total,
                "note": "池是空的，走单账号模式",
            }
        return {
            "accounts": [self._snapshot_item(a) for a in active],
            "pruned": [],
            "standbyReady": standby_ready,
            "standbyTotal": standby_total,
        }

    def _should_prune(
        self,
        acct: dict[str, Any],
        probed: Optional[dict[str, Any]],
        *,
        ignore_grace: bool = False,
    ) -> str:
        if not acct or not acct.get("id"):
            return ""

        if not ignore_grace:
            # 0-quota auto accounts must be pruned immediately without waiting for grace period
            if probed is not None and probed.get("ok"):
                prof0 = probed.get("profile") or {}
                left0 = prof0.get("daily_remaining")
                lbl0 = str(acct.get("label") or "")
                cs0 = str(acct.get("credSource") or acct.get("cred_source") or "")
                if (left0 is not None and self._settings.prune_zero_quota
                        and (lbl0.startswith("harvest:") or lbl0 in ("自动入池", "热备槽位", "热备晋升") or cs0 in ("harvest", "fallback"))):
                    try:
                        if int(left0) <= 0:
                            return "今日配额已用尽(0)"
                    except (TypeError, ValueError):
                        pass
            added = float(acct.get("addedAt") or acct.get("added_at") or 0)
            if added and (time.time() - added) < self._settings.prune_grace_sec:
                return ""

        label = str(acct.get("label") or "")
        cred_source = str(acct.get("credSource") or acct.get("cred_source") or "")
        fails = int(acct.get("failCount") or acct.get("fail_count") or 0)
        is_harvest = label.startswith("harvest:") or label in ("自动入池", "热备槽位", "热备晋升") or cred_source in ("harvest", "fallback")

        if probed is not None:
            if probed.get("ok"):
                prof = probed.get("profile") or {}
                left = prof.get("daily_remaining")
                if left is not None and self._settings.prune_zero_quota:
                    try:
                        if int(left) <= 0 and (ignore_grace or is_harvest):
                            return "今日配额已用尽(0)"
                    except (TypeError, ValueError):
                        pass
                return ""

            err = str(probed.get("error") or "") + " " + str(probed.get("lastError") or "")
            if not probed.get("hasSession") or _AUTH_DEAD_RE.search(err) or probed.get("authExpired"):
                return "认证失效/未登录"
            if fails >= self._settings.prune_max_fails:
                return "连续探测失败"
            if ignore_grace:
                return "状态异常"
            return ""

        err = str(acct.get("lastError") or acct.get("last_error") or "")
        if self._settings.prune_zero_quota and _QUOTA_DEAD_RE.search(err):
            return "今日配额已用尽(0)"
        if (acct.get("lastOk") or acct.get("last_ok_at")) and _AUTH_DEAD_RE.search(err):
            return "会话已失效"
        if fails >= self._settings.prune_max_fails:
            return f"连续失败 {fails} 次"
        return ""

    def _safe_delete_home(self, aid: str, *, strict_symlink: bool = False) -> None:
        raw_dir = self._settings.accounts_dir / safe_account_id(aid)
        if raw_dir.is_symlink():
            if strict_symlink:
                raise HTTPException(409, "refusing to delete symlinked account directory")
            return
        if not raw_dir.exists():
            return
        root = self._settings.accounts_dir.resolve()
        resolved = raw_dir.resolve()
        if resolved != root and root in resolved.parents:
            shutil.rmtree(resolved, ignore_errors=True)
        elif strict_symlink:
            raise HTTPException(400, "invalid account directory")

    def _delete_account_entry(
        self,
        aid: str,
        reason: str = "",
        *,
        delete_home: bool = True,
        strict_symlink: bool = False,
    ) -> bool:
        aid = (aid or "").strip()
        if not aid:
            return False
        if self._pool.get(aid) is None:
            return False
        if delete_home:
            self._safe_delete_home(aid, strict_symlink=strict_symlink)
        with self._db.transaction() as conn:
            cursor = conn.execute("DELETE FROM pool_accounts WHERE id = ?", (aid,))
            deleted = cursor.rowcount > 0
        if deleted and reason:
            self.prune_log.append({"at": int(time.time()), "id": aid, "reason": reason[:200]})
            del self.prune_log[:-30]
        if deleted:
            self._notify_deficit_if_needed(reason or "removed")
        return deleted

    def maybe_auto_prune(self, aid: str) -> bool:
        if not self._settings.auto_prune:
            return False
        acct = self._pool.get(aid)
        if not acct:
            return False
        reason = self._should_prune(acct, None, ignore_grace=False)
        if not reason:
            return False
        return self._delete_account_entry(aid, reason, delete_home=True)

    async def _probe_one(self, acct: dict[str, Any], sem: asyncio.Semaphore) -> dict[str, Any]:
        aid = acct["id"]
        async with sem:
            info = None
            err_msg = ""
            auth_expired = False
            try:
                code, out, err = await self._proxy.run_cli(
                    ["profile", "--json"],
                    timeout=40,
                    account=acct,
                    domain=acct.get("domain"),
                )
                info = parse_json(out) if code == 0 else None
                if info is None:
                    err_msg = (err or out)[-200:]
            except AuthExpiredError as exc:
                auth_expired = True
                err_msg = str(exc)[:200]
            except ZwebError as exc:
                err_msg = str(exc)[:200]
            except Exception as exc:
                err_msg = str(exc)[:200]

        has_session = self._session_file(aid).is_file()
        ok = isinstance(info, dict)
        return {
            "id": aid,
            "domain": acct.get("domain", ""),
            "label": acct.get("label", ""),
            "enabled": bool(acct.get("enabled", True)),
            "ok": ok,
            "profile": info if ok else None,
            "hasSession": has_session,
            "authExpired": auth_expired,
            "lastUsed": acct.get("lastUsed", acct.get("last_used_at")),
            "lastOk": acct.get("lastOk", acct.get("last_ok_at")),
            "lastError": acct.get("lastError", acct.get("last_error", "")),
            "error": "" if ok else err_msg,
        }

    async def check_pool(
        self,
        *,
        prune: bool = True,
        ignore_grace: bool = False,
        concurrency: int = 4,
    ) -> dict[str, Any]:
        accts = self._pool.list()
        if not accts:
            return {"accounts": [], "pruned": [], "note": "池是空的，走单账号模式"}

        sem = asyncio.Semaphore(max(1, concurrency))
        raw_results = await asyncio.gather(
            *(self._probe_one(a, sem) for a in accts),
            return_exceptions=True,
        )

        probes: list[dict[str, Any]] = []
        now = time.time()
        for acct, res in zip(accts, raw_results):
            if isinstance(res, Exception):
                p = {
                    "id": acct["id"],
                    "domain": acct.get("domain", ""),
                    "label": acct.get("label", ""),
                    "enabled": bool(acct.get("enabled", True)),
                    "ok": False,
                    "profile": None,
                    "hasSession": self._session_file(acct["id"]).is_file(),
                    "authExpired": False,
                    "lastUsed": acct.get("lastUsed", acct.get("last_used_at")),
                    "lastOk": acct.get("lastOk", acct.get("last_ok_at")),
                    "lastError": str(res)[:200],
                    "error": str(res)[:200],
                }
            else:
                p = res
            probes.append(p)

            # Persist probe snapshot without touching lastUsed
            fresh = self._pool.get(acct["id"])
            if fresh is None:
                continue
            fresh["hasSession"] = bool(p["hasSession"])
            fresh["lastCheckedAt"] = now
            if p["ok"]:
                prof = p["profile"] or {}
                if "daily_remaining" in prof and prof["daily_remaining"] is not None:
                    fresh["dailyRemaining"] = int(prof["daily_remaining"])
                if "daily_allowed" in prof and prof["daily_allowed"] is not None:
                    fresh["dailyAllowed"] = int(prof["daily_allowed"])
                if prof.get("email"):
                    fresh["email"] = str(prof["email"])
                fresh["lastOk"] = now
                fresh["failCount"] = 0
                fresh.pop("lastError", None)
                p["lastOk"] = now
                p["lastError"] = ""
                p["failCount"] = 0
            else:
                fail_count = int(fresh.get("failCount") or fresh.get("fail_count") or 0) + 1
                err_text = str(p.get("error") or ("未登录" if not p["hasSession"] else "探测失败"))[:300]
                fresh["failCount"] = fail_count
                fresh["lastError"] = err_text
                p["lastError"] = err_text
                p["failCount"] = fail_count
            p["lastCheckedAt"] = now
            self._pool.upsert(fresh)

        pruned: list[dict[str, Any]] = []
        if prune and (self._settings.auto_prune or ignore_grace):
            for p in probes:
                aid = p["id"]
                fresh = self._pool.get(aid)
                if not fresh:
                    continue
                reason = self._should_prune(fresh, p, ignore_grace=ignore_grace)
                if reason and self._delete_account_entry(aid, reason, delete_home=True):
                    pruned.append({"id": aid, "domain": fresh.get("domain", ""), "reason": reason})
            gone = {x["id"] for x in pruned}
            probes = [p for p in probes if p["id"] not in gone]

        for p in probes:
            p.pop("authExpired", None)

        active_probes = [
            p for p in probes
            if self._tier_of(self._pool.get(p["id"]) or {}) == "active"
        ]
        all_after = self._pool.list()
        standby_total = sum(1 for a in all_after if self._tier_of(a) == "standby")
        standby_ready = self.healthy_count(tier="standby")
        return {
            "accounts": active_probes,
            "pruned": pruned,
            "standbyReady": standby_ready,
            "standbyTotal": standby_total,
        }

    async def prune_pool(self) -> dict[str, Any]:
        accts = self._pool.list()
        if not accts:
            return {"ok": True, "pruned": [], "remaining": 0}
        res = await self.check_pool(prune=True, ignore_grace=True)
        return {
            "ok": True,
            "pruned": res["pruned"],
            "remaining": len(self._pool.list()),
        }

    def add_account(
        self,
        account_id: str,
        *,
        domain: str = "",
        label: str = "",
        enabled: bool = True,
    ) -> dict[str, Any]:
        aid = safe_account_id(account_id)
        existing = self._pool.get(aid)
        if existing is not None:
            existing.update({
                "domain": domain.strip(),
                "label": label.strip(),
                "enabled": bool(enabled),
            })
            self._pool.upsert(existing)
        else:
            self._pool.upsert({
                "id": aid,
                "domain": domain.strip(),
                "label": label.strip(),
                "enabled": bool(enabled),
                "addedAt": time.time(),
                "failCount": 0,
            })
        home = self.account_home(aid)
        home.mkdir(parents=True, exist_ok=True)
        return {
            "ok": True,
            "account": aid,
            "home": str(home),
            "total": len(self._pool.list()),
        }

    def remove_account(self, account_id: str, *, delete_home: bool = False) -> dict[str, Any]:
        aid = safe_account_id(account_id)
        if delete_home:
            self._safe_delete_home(aid, strict_symlink=True)
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM pool_accounts WHERE id = ?", (aid,))
        return {
            "ok": True,
            "removed": aid,
            "total": len(self._pool.list()),
        }

    def accounts_store(self) -> dict[str, Any]:
        rows = self._creds.list()
        if not rows:
            return {"count": 0, "hosts": {}, "note": "还没采集过账号"}
        hosts: dict[str, list[dict[str, Any]]] = {}
        for rec in rows:
            host = str(rec.get("host") or "?")
            hosts.setdefault(host, []).append(rec)

        out_hosts: dict[str, Any] = {}
        for h, items in hosts.items():
            sample = []
            for item in items[:3]:
                raw_key = str(item.get("user_key") or item.get("userKey") or "")
                cleaned = {
                    k: v for k, v in item.items()
                    if k not in ("userKey", "user_key")
                }
                cleaned["userKey"] = mask_key(raw_key)
                sample.append(cleaned)
            out_hosts[h] = {"count": len(items), "sample": sample}
        return {"count": len(rows), "hosts": out_hosts}

    def _fallback_credentials(self, exclude_host: str, limit: int = 5) -> list[dict[str, str]]:
        skip_ids: set[str] = set()
        for a in self._pool.list():
            v = a.get("credUserId") or a.get("cred_user_id") or a.get("userId")
            if v:
                skip_ids.add(str(v))

        rows = []
        for rec in self._creds.list():
            host = str(rec.get("host") or "").lower()
            uid = str(rec.get("userId") or rec.get("user_id") or "")
            key = str(rec.get("userKey") or rec.get("user_key") or "")
            if not uid or not key or host == exclude_host.lower():
                continue
            rows.append({
                "host": exclude_host,
                "userId": uid,
                "userKey": key,
                "foundAt": float(rec.get("foundAt") or rec.get("found_at") or 0),
            })

        rows.sort(key=lambda r: r["foundAt"], reverse=True)
        out: list[dict[str, str]] = []
        seen: set[str] = set()
        for r in rows:
            if r["userId"] in seen or r["userId"] in skip_ids:
                continue
            seen.add(r["userId"])
            out.append({"host": exclude_host, "userId": r["userId"], "userKey": r["userKey"]})
            if len(out) >= limit:
                break
        return out

    async def provision_host_account(
        self,
        aid: str,
        host: str,
        candidates: list[dict[str, str]],
        *,
        per_host: int = 3,
    ) -> tuple[bool, Optional[dict[str, Any]], str, str]:
        """Try candidates in an isolated staging HOME; install only when profile has quota > 0."""
        acct_home = self.account_home(aid)
        acct_home.mkdir(parents=True, exist_ok=True)
        existing_sess = self._session_file(aid)

        # If already has a healthy session with quota > 0, keep it
        if existing_sess.is_file():
            try:
                code0, out0, _ = await self._proxy.run_cli(
                    ["profile", "--json"],
                    timeout=60,
                    account=aid,
                    domain="https://" + host,
                )
                prof0 = parse_json(out0) if code0 == 0 else None
                if isinstance(prof0, dict):
                    left0 = prof0.get("daily_remaining")
                    if left0 is None or int(left0) > 0:
                        return True, prof0, "", ""
            except Exception:
                pass

        mirror_err = ""
        for cand in candidates[:per_host]:
            stage_id = f"_stage_{uuid.uuid4().hex[:10]}"
            stage_home = self._settings.accounts_dir / stage_id
            stage_home.mkdir(parents=True, exist_ok=True)
            try:
                try:
                    await self._proxy.run_cli(
                        ["mirrors", "add", host, "--yes"],
                        timeout=90,
                        account=stage_id,
                        domain="https://" + host,
                    )
                except Exception as exc:
                    if not mirror_err:
                        mirror_err = "mirrors add 失败: " + str(exc)[:120]
                    continue

                ck = stage_home / f".cookie-{cand['userId']}.txt"
                write_cookies(ck, host, cand["userId"], cand["userKey"])
                try:
                    await self._proxy.run_cli(
                        ["login", "--cookies", str(ck), "--domain", "https://" + host],
                        timeout=90,
                        account=stage_id,
                        domain="https://" + host,
                    )
                except Exception:
                    continue
                finally:
                    ck.unlink(missing_ok=True)

                try:
                    code_p, out_p, _ = await self._proxy.run_cli(
                        ["profile", "--json"],
                        timeout=60,
                        account=stage_id,
                        domain="https://" + host,
                    )
                except Exception:
                    continue
                prof = parse_json(out_p) if code_p == 0 else None
                if not isinstance(prof, dict):
                    continue
                left = prof.get("daily_remaining")
                if left is not None and int(left) <= 0:
                    continue

                src_cfg = stage_home / ".config" / "zlib"
                dst_cfg = acct_home / ".config" / "zlib"
                if src_cfg.exists():
                    dst_cfg.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(src_cfg, dst_cfg, dirs_exist_ok=True)
                return True, prof, str(cand["userId"]), ""
            finally:
                shutil.rmtree(stage_home, ignore_errors=True)

        reason = mirror_err or f"试了 {min(per_host, len(candidates))} 个账号都没登上"
        return False, None, "", reason

    async def quick_add(
        self,
        domain: str,
        *,
        account_id: str = "",
        label: str = "",
        try_provision: bool = True,
        allow_fallback_creds: bool = True,
    ) -> dict[str, Any]:
        dom = normalize_domain(domain)
        host = re.sub(r"^https?://", "", dom).split("/")[0].split(":")[0]
        aid = safe_account_id(account_id) if (account_id or "").strip() else auto_account_id(dom)

        self.add_account(
            aid,
            domain=dom,
            label=(label or "").strip() or ("harvest:" + host),
            enabled=True,
        )

        provisioned = False
        note = ""
        cred_source = ""
        tried = 0

        if try_provision:
            host_creds = [
                {
                    "host": host,
                    "userId": str(r.get("userId") or r.get("user_id") or ""),
                    "userKey": str(r.get("userKey") or r.get("user_key") or ""),
                }
                for r in self._creds.list(host=host)
                if (r.get("userId") or r.get("user_id")) and (r.get("userKey") or r.get("user_key"))
            ]
            matched: list[dict[str, str]] = []
            if host_creds:
                matched = host_creds
                cred_source = "host"
                tried = len(matched)
            elif allow_fallback_creds:
                matched = self._fallback_credentials(host, limit=5)
                if matched:
                    cred_source = "fallback"
                    tried = len(matched)

            if not matched:
                note = f"凭据库里还没有可用于 {host} 的账号凭据，先采集一轮或手动导入 Cookie"
            else:
                ok, prof, used_uid, reason = await self.provision_host_account(aid, host, matched, per_host=3)
                provisioned = ok
                if ok:
                    acct = self._pool.get(aid)
                    if acct is not None:
                        acct["credSource"] = cred_source
                        acct["credTried"] = tried
                        if used_uid:
                            acct["credUserId"] = used_uid
                        acct["hasSession"] = self._session_file(aid).is_file()
                        if isinstance(prof, dict):
                            if prof.get("daily_remaining") is not None:
                                acct["dailyRemaining"] = int(prof["daily_remaining"])
                            if prof.get("daily_allowed") is not None:
                                acct["dailyAllowed"] = int(prof["daily_allowed"])
                        self._pool.upsert(acct)
                else:
                    if cred_source == "fallback":
                        note = f"已尝试 {tried} 个通用采集凭据均未登录成功，请手动导入 {host} 的 Cookie"
                    else:
                        note = reason[:160]

        has_session = self._session_file(aid).is_file()
        return {
            "ok": True,
            "account": aid,
            "domain": dom,
            "provisioned": provisioned,
            "hasSession": has_session,
            "credSource": cred_source,
            "credTried": tried,
            "total": len(self._pool.list()),
            "note": note,
        }

    async def login(
        self,
        *,
        account: str = "",
        domain: str = "",
        cookies: str = "",
    ) -> dict[str, Any]:
        args = ["login"]
        aid = safe_account_id(account) if (account or "").strip() else None
        dom = (domain or "").strip() or (self.account_domain(aid) if aid else "")
        if dom:
            args += ["--domain", dom]

        cookie_path = None
        if (cookies or "").strip():
            with tempfile.NamedTemporaryFile(
                delete=False, suffix=".txt", mode="w", encoding="utf-8",
            ) as tf:
                tf.write(cookies)
                cookie_path = tf.name
            try:
                os.chmod(cookie_path, 0o600)
            except OSError:
                pass
            args += ["--cookies", cookie_path]

        code = 0
        out = ""
        err = ""
        try:
            try:
                code, out, err = await self._proxy.run_cli(
                    args, timeout=150, account=aid, domain=dom or None,
                )
            except ZwebError as exc:
                code = exc.returncode or 1
                err = str(exc)
        finally:
            if cookie_path:
                try:
                    os.unlink(cookie_path)
                except OSError:
                    pass

        if aid:
            self.record_outcome(aid, ok=(code == 0), error=err or out)
        return {
            "code": code,
            "out": out[-3000:],
            "err": err[-3000:],
            "account": aid or "",
        }
