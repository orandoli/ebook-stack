"""Account pool, login, and credential store routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel


class AccountReq(BaseModel):
    id: str
    domain: str = ""
    label: str = ""
    enabled: bool = True


class QuickAddReq(BaseModel):
    domain: str
    id: str = ""
    label: str = ""
    tryProvision: bool = True
    allowFallbackCreds: bool = True


class LoginReq(BaseModel):
    domain: str = ""
    cookies: str = ""
    account: str = ""


class ReplenishReq(BaseModel):
    mode: str = "grow"
    addCount: int | None = None


class PoolPolicyReq(BaseModel):
    minTarget: int | None = None
    standbyTarget: int | None = None
    defaultAddCount: int | None = None
    maxPoolSize: int | None = None
    autoReplenish: bool | None = None
    watchdogSec: int | None = None
    cooldownSec: int | None = None


def make_router(
    auth_dep: Callable[..., Any],
    admin_dep: Optional[Callable[..., Any]] = None,
) -> APIRouter:
    router = APIRouter()
    admin = [Depends(admin_dep or auth_dep)]

    @router.get("/api/pool")
    async def pool_list(request: Request, refresh: int = 0, user: Any = Depends(auth_dep)):
        if refresh:
            if isinstance(user, dict) and user.get("role") != "admin":
                raise HTTPException(403, detail="仅管理员可执行此操作")
            return await request.app.state.pool.check_pool(prune=True, ignore_grace=False)
        return request.app.state.pool.list_pool_snapshot()

    @router.post("/api/pool/check", dependencies=admin)
    async def pool_check(request: Request):
        return await request.app.state.pool.check_pool(prune=True, ignore_grace=False)

    @router.post("/api/pool/prune", dependencies=admin)
    async def pool_prune(request: Request):
        return await request.app.state.pool.prune_pool()

    @router.post("/api/pool/account", dependencies=admin)
    async def pool_add(req: AccountReq, request: Request):
        return request.app.state.pool.add_account(
            req.id, domain=req.domain, label=req.label, enabled=req.enabled,
        )

    @router.delete("/api/pool/account/{account_id}", dependencies=admin)
    async def pool_delete_account(account_id: str, request: Request):
        return request.app.state.pool.remove_account(account_id, delete_home=True)

    @router.post("/api/pool/remove", dependencies=admin)
    async def pool_remove(req: AccountReq, request: Request):
        return request.app.state.pool.remove_account(req.id, delete_home=False)

    @router.post("/api/pool/quick-add", dependencies=admin)
    async def pool_quick_add(req: QuickAddReq, request: Request):
        return await request.app.state.pool.quick_add(
            req.domain,
            account_id=req.id,
            label=req.label,
            try_provision=req.tryProvision,
            allow_fallback_creds=req.allowFallbackCreds,
        )

    @router.post("/api/login", dependencies=admin)
    async def login(req: LoginReq, request: Request):
        return await request.app.state.pool.login(
            account=req.account, domain=req.domain, cookies=req.cookies,
        )

    @router.get("/api/accounts", dependencies=admin)
    async def accounts_store(request: Request):
        return request.app.state.pool.accounts_store()

    @router.post("/api/pool/replenish", dependencies=admin)
    async def pool_replenish(req: ReplenishReq, request: Request):
        return request.app.state.sync.start_replenish(
            mode=req.mode,
            add_count=req.addCount,
            reason="manual",
        )

    @router.get("/api/pool/logs", dependencies=admin)
    async def pool_logs(request: Request, after_id: int = 0, limit: int = 120):
        return request.app.state.sync.logs_view(after_id=after_id, limit=limit)

    @router.post("/api/pool/logs/clear", dependencies=admin)
    async def pool_logs_clear(request: Request):
        request.app.state.event_log.clear()
        return {"ok": True}

    @router.get("/api/pool/policy", dependencies=admin)
    async def pool_policy_get(request: Request):
        return {"ok": True, "policy": request.app.state.sync.get_policy()}

    @router.post("/api/pool/policy", dependencies=admin)
    async def pool_policy_set(req: PoolPolicyReq, request: Request):
        updates = req.model_dump(exclude_none=True)
        policy = request.app.state.sync.update_policy(updates)
        return {"ok": True, "policy": policy}

    return router
