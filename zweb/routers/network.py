"""Proxy, Clash, domain probe, and harvest/sync routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel


class ProxyCfgReq(BaseModel):
    enabled: bool = False
    mode: str = "pool"
    clash: dict[str, Any] = {}


class ProxyAddReq(BaseModel):
    url: str
    label: str = ""
    id: str = ""
    enabled: bool = True


class ProxyRemoveReq(BaseModel):
    id: str


class ProxyTestReq(BaseModel):
    id: str = ""


class ProbeReq(BaseModel):
    domain: str


def make_router(
    auth_dep: Callable[..., Any],
    admin_dep: Optional[Callable[..., Any]] = None,
) -> APIRouter:
    router = APIRouter()
    auth = [Depends(admin_dep or auth_dep)]

    @router.get("/api/proxies", dependencies=auth)
    async def proxies_get(request: Request):
        return request.app.state.proxy.get_view()

    @router.post("/api/proxies/config", dependencies=auth)
    async def proxies_config(req: ProxyCfgReq, request: Request):
        return request.app.state.proxy.configure(req.enabled, req.mode, req.clash)

    @router.post("/api/proxies/add", dependencies=auth)
    async def proxies_add(req: ProxyAddReq, request: Request):
        return request.app.state.proxy.add(req.url, req.label, req.id, req.enabled)

    @router.post("/api/proxies/remove", dependencies=auth)
    async def proxies_remove(req: ProxyRemoveReq, request: Request):
        return request.app.state.proxy.remove(req.id)

    @router.post("/api/proxies/test", dependencies=auth)
    async def proxies_test(req: ProxyTestReq, request: Request):
        return await request.app.state.proxy.test_proxies(req.id)

    @router.get("/api/proxies/clash-groups", dependencies=auth)
    async def proxies_clash_groups(request: Request):
        return await request.app.state.proxy.clash_groups()

    @router.get("/api/domains", dependencies=auth)
    async def domains(request: Request):
        return request.app.state.sync.domains()

    @router.post("/api/harvest", dependencies=auth)
    async def trigger_harvest(request: Request, req: Optional[dict[str, Any]] = None):
        payload = req or {}
        count = int(payload.get("count", 20) or 20)
        workers = int(payload.get("workers", 4) or 4)
        return request.app.state.sync.start(count, workers)

    @router.get("/api/harvest-state", dependencies=auth)
    async def harvest_state(request: Request):
        return request.app.state.sync.state()

    @router.get("/api/harvest-log", dependencies=auth)
    async def harvest_log(request: Request):
        return request.app.state.sync.log()

    @router.post("/api/probe", dependencies=auth)
    async def probe(req: ProbeReq, request: Request):
        return await request.app.state.probe.probe_domain(req.domain)

    @router.post("/api/probe-pool", dependencies=auth)
    async def probe_pool(request: Request):
        accts = request.app.state.pool.list_accounts(include_disabled=True)
        return await request.app.state.probe.probe_pool(accts)

    return router
