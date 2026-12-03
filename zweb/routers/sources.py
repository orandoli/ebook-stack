"""Unified user-facing book sources & admin source management routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field


class SourceUpdateReq(BaseModel):
    id: str = Field(..., min_length=1, max_length=32)
    enabled: Optional[bool] = None
    name: Optional[str] = None


class SourceDownloadReq(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    source: str = "catalog"
    title: str = ""
    author: str = ""


def make_router(
    require_user: Callable[..., dict[str, Any]],
    require_admin: Callable[..., dict[str, Any]],
    optional_user: Optional[Callable[..., Optional[dict[str, Any]]]] = None,
) -> APIRouter:
    router = APIRouter()
    guest_or_user = optional_user or require_user

    @router.get("/api/sources")
    async def list_user_sources(
        request: Request,
        user: Optional[dict[str, Any]] = Depends(guest_or_user),
    ):
        return {
            "ok": True,
            "authenticated": user is not None,
            "sources": request.app.state.sources.list_sources(
                include_admin=False,
                include_local=user is not None,
            ),
        }

    @router.get("/api/sources/search")
    async def search_source(
        request: Request,
        q: str = Query("", max_length=160),
        source: str = Query("auto", max_length=32),
        ext: str = Query("", max_length=16),
        lang: str = Query("", max_length=32),
        page: int = Query(1, ge=1, le=50),
        limit: int = Query(20, ge=1, le=40),
        user: Optional[dict[str, Any]] = Depends(guest_or_user),
    ):
        return await request.app.state.sources.search(
            user["id"] if user else "",
            source=source,
            query=q,
            ext=ext,
            lang=lang,
            page=page,
            limit=limit,
        )

    @router.post("/api/sources/download")
    async def download_from_source(
        req: SourceDownloadReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        src = (req.source or "zlib").strip().lower()
        if not request.app.state.sources.is_source_enabled(src):
            raise HTTPException(403, "该书源已被管理员停用")
        if src == "local":
            b = request.app.state.library.get_book_for_user(user["id"], req.id)
            return {"ok": True, "ready": True, "downloadUrl": b.get("downloadUrl", "")}
        sub = request.app.state.downloads.submit(
            req.id,
            mode="local",
            user_id=user["id"],
            book_title=req.title,
            book_author=req.author,
        )
        return {
            "ok": True,
            "ready": False,
            "job": sub["job"],
        }

    @router.get("/api/admin/sources")
    async def admin_list_sources(
        request: Request,
        _admin: dict[str, Any] = Depends(require_admin),
    ):
        return {"ok": True, "sources": request.app.state.sources.list_sources(include_admin=True)}

    @router.post("/api/admin/sources")
    async def admin_update_source(
        req: SourceUpdateReq,
        request: Request,
        _admin: dict[str, Any] = Depends(require_admin),
    ):
        return request.app.state.sources.update_source(
            req.id,
            enabled=req.enabled,
            name=req.name,
        )

    return router
