"""System routes: /, /healthz, /api/status, /api/doctor, /api/ui-update/*."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
import hashlib
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

if __package__ == "routers":
    from core.errors import ZwebError
    from services.app_release_service import MAX_APK_BYTES
else:
    from ..core.errors import ZwebError
    from ..services.app_release_service import MAX_APK_BYTES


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
        return FileResponse(
            str(request.app.state.settings.static_dir / "index.html"),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/admin")
    async def admin_page(request: Request, user: Any = Depends(opt_dep)):
        _check_basic(request, user)
        if isinstance(user, dict) and user.get("role") != "admin":
            return RedirectResponse(url="/", status_code=302)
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

    @router.get("/mini")
    async def mini_pwa_entry():
        return RedirectResponse(url="/static/mini.html", status_code=302)

    @router.get("/sw.js")
    async def service_worker(request: Request):
        return FileResponse(
            str(request.app.state.settings.static_dir / "sw.js"),
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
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

    @router.get("/api/app/latest", dependencies=auth)
    async def app_latest(request: Request):
        return request.app.state.app_release.get_latest()

    @router.get("/api/app/download", dependencies=auth)
    async def app_download(request: Request):
        apk_path, meta = request.app.state.app_release.get_apk_file()
        return FileResponse(
            str(apk_path),
            media_type="application/vnd.android.package-archive",
            filename=meta["fileName"],
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "ETag": f'"{meta["sha256"]}"',
            },
        )

    @router.post("/api/admin/app/upload")
    async def admin_app_upload(
        request: Request,
        versionCode: Optional[int] = Query(default=None, ge=1, le=999999),
        versionName: str = Query(default="", max_length=32),
        notes: str = Query(default="", max_length=300),
        admin_user: dict[str, Any] = Depends(admin_dep or auth_dep),
    ):
        svc = request.app.state.app_release
        rel_dir = svc.releases_dir
        rel_dir.mkdir(parents=True, exist_ok=True)
        fd, raw_tmp = tempfile.mkstemp(prefix=".apk_upload_", suffix=".apk", dir=str(rel_dir))
        os.close(fd)
        tmp_path = Path(raw_tmp)
        hasher = hashlib.sha256()
        total = 0
        try:
            with tmp_path.open("wb") as out:
                async for chunk in request.stream():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > MAX_APK_BYTES:
                        raise HTTPException(413, "APK 文件过大（最大支持 150 MB）")
                    hasher.update(chunk)
                    out.write(chunk)
            return await asyncio.to_thread(
                svc.save_uploaded_apk,
                tmp_path,
                size=total,
                sha256=hasher.hexdigest(),
                version_code=versionCode,
                version_name=versionName,
                notes=notes,
                uploaded_by=str(admin_user.get("username") or ""),
            )
        finally:
            if tmp_path.exists():
                with suppress(OSError):
                    tmp_path.unlink()

    @router.delete("/api/admin/app/release", dependencies=admin)
    async def admin_app_delete(request: Request):
        return request.app.state.app_release.delete_release()

    return router
