"""System routes: /, /healthz, /api/status, /api/doctor, /api/ui-update/*."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

if __package__ == "routers":
    from core.errors import ZwebError
else:
    from ..core.errors import ZwebError


class UiUpdateConfigReq(BaseModel):
    enabled: Optional[bool] = None
    sourceType: Optional[str] = None
    githubRepo: Optional[str] = None
    githubBranch: Optional[str] = None
    manifestUrl: Optional[str] = None
    zwebUrl: Optional[str] = None
    landingUrl: Optional[str] = None
    mirrorPrefix: Optional[str] = None
    githubToken: Optional[str] = None
    autoCheckMinutes: Optional[int] = None


class UiUpdateTargetsReq(BaseModel):
    targets: Optional[list[str]] = None


def make_router(
    auth_dep: Callable[..., Any],
    admin_dep: Optional[Callable[..., Any]] = None,
    optional_user_dep: Optional[Callable[..., Any]] = None,
) -> APIRouter:
    router = APIRouter()
    auth = [Depends(auth_dep)]
    admin = [Depends(admin_dep or auth_dep)]
    opt_dep = optional_user_dep or auth_dep

    def _check_basic(request: Request, user: Any) -> None:
        settings = request.app.state.settings
        if settings.username and user is None:
            raise HTTPException(401, detail="need auth", headers={"WWW-Authenticate": "Basic realm=zweb"})

    @router.get("/")
    async def index(request: Request, user: Any = Depends(opt_dep)):
        _check_basic(request, user)
        if isinstance(user, dict) and user.get("role") != "admin":
            return RedirectResponse(url="/books", status_code=302)
        return FileResponse(
            str(request.app.state.settings.static_dir / "index.html"),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/admin")
    async def admin_page(request: Request, user: Any = Depends(opt_dep)):
        _check_basic(request, user)
        if isinstance(user, dict) and user.get("role") != "admin":
            return RedirectResponse(url="/books", status_code=302)
        return FileResponse(
            str(request.app.state.settings.static_dir / "index.html"),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/books")
    async def books_page(request: Request, user: Any = Depends(opt_dep)):
        _check_basic(request, user)
        if user is None:
            return RedirectResponse(url="/", status_code=302)
        books_html = request.app.state.settings.static_dir / "books.html"
        target = books_html if books_html.is_file() else (request.app.state.settings.static_dir / "index.html")
        return FileResponse(
            str(target),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/healthz")
    async def healthz():
        return {"ok": True}

    @router.get("/api/status")
    async def status(request: Request, user: Any = Depends(auth_dep)):
        settings = request.app.state.settings
        pool_counts = request.app.state.pool.status_counts()
        session = settings.home / ".config" / "zlib" / "session.json"
        session_exists = session.is_file()
        logged = pool_counts["withSession"] > 0 if pool_counts["total"] > 0 else session_exists
        if isinstance(user, dict) and user.get("role") != "admin":
            return {
                "version": getattr(request.app.state, "cli_version", "unknown"),
                "loggedIn": logged,
            }
        return {
            "version": getattr(request.app.state, "cli_version", "unknown"),
            "loggedIn": logged,
            "profile": None,
            "domain": settings.default_domain,
            "downloadDir": str(settings.download_dir),
            "sessionFile": session_exists,
            "pool": pool_counts,
            "jobs": request.app.state.downloads.count_jobs(),
        }

    @router.get("/api/doctor", dependencies=admin)
    async def doctor(request: Request):
        try:
            code, out, err = await request.app.state.proxy.run_cli(["doctor"], timeout=150)
        except ZwebError as exc:
            code, out, err = exc.returncode or 1, "", str(exc)
        text = (out + "\n" + err).strip()
        urls = sorted(set(re.findall(r"https?://[a-z0-9.\-]+\.[a-z]{2,}", text.lower())))
        return {"code": code, "raw": text[-5000:], "domains": urls}

    @router.get("/api/ui-update/status", dependencies=admin)
    async def ui_update_status(request: Request):
        return request.app.state.ui_update.status_payload()

    @router.post("/api/ui-update/config", dependencies=admin)
    async def ui_update_config(req: UiUpdateConfigReq, request: Request):
        return request.app.state.ui_update.update_config(req.model_dump())

    @router.post("/api/ui-update/check", dependencies=admin)
    async def ui_update_check(request: Request):
        return await request.app.state.ui_update.check_once()

    @router.post("/api/ui-update/apply", dependencies=admin)
    async def ui_update_apply(request: Request, req: Optional[UiUpdateTargetsReq] = None):
        targets = req.targets if req else None
        return await request.app.state.ui_update.apply_targets(targets)

    @router.post("/api/ui-update/rollback", dependencies=admin)
    async def ui_update_rollback(request: Request, req: Optional[UiUpdateTargetsReq] = None):
        targets = req.targets if req else None
        return await request.app.state.ui_update.rollback_targets(targets)

    return router
