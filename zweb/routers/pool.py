"""Account pool, login, and credential store routes."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, Request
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


def make_router(auth_dep: Callable[..., bool]) -> APIRouter:
    router = APIRouter()
    auth = [Depends(auth_dep)]

    @router.get("/api/pool", dependencies=auth)
    async def pool_list(request: Request, refresh: int = 0):
        if refresh:
            return await request.app.state.pool.check_pool(prune=True, ignore_grace=False)
        return request.app.state.pool.list_pool_snapshot()

    @router.post("/api/pool/check", dependencies=auth)
    async def pool_check(request: Request):
        return await request.app.state.pool.check_pool(prune=True, ignore_grace=False)

    @router.post("/api/pool/prune", dependencies=auth)
    async def pool_prune(request: Request):
        return await request.app.state.pool.prune_pool()

    @router.post("/api/pool/account", dependencies=auth)
    async def pool_add(req: AccountReq, request: Request):
        return request.app.state.pool.add_account(
            req.id, domain=req.domain, label=req.label, enabled=req.enabled,
        )

    @router.delete("/api/pool/account/{account_id}", dependencies=auth)
    async def pool_delete_account(account_id: str, request: Request):
        return request.app.state.pool.remove_account(account_id, delete_home=True)

    @router.post("/api/pool/remove", dependencies=auth)
    async def pool_remove(req: AccountReq, request: Request):
        return request.app.state.pool.remove_account(req.id, delete_home=False)

    @router.post("/api/pool/quick-add", dependencies=auth)
    async def pool_quick_add(req: QuickAddReq, request: Request):
        return await request.app.state.pool.quick_add(
            req.domain,
            account_id=req.id,
            label=req.label,
            try_provision=req.tryProvision,
            allow_fallback_creds=req.allowFallbackCreds,
        )

    @router.post("/api/login", dependencies=auth)
    async def login(req: LoginReq, request: Request):
        return await request.app.state.pool.login(
            account=req.account, domain=req.domain, cookies=req.cookies,
        )

    @router.get("/api/accounts", dependencies=auth)
    async def accounts_store(request: Request):
        return request.app.state.pool.accounts_store()

    return router
