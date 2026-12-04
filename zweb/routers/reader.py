"""Streaming online reader routes: metadata/TOC, single chapter, EPUB assets, Range PDF, progress & bookmarks."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask


def _cleanup_temp_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class ProgressReq(BaseModel):
    chapterIdx: int = Field(default=0, ge=0, le=100000)
    chapterTitle: str = ""
    scrollRatio: float = 0.0
    percent: float = 0.0


class BookmarkReq(BaseModel):
    chapterIdx: int = Field(default=0, ge=0, le=100000)
    chapterTitle: str = ""
    scrollRatio: float = 0.0
    excerpt: str = ""
    note: str = ""


class AnnotationReq(BaseModel):
    chapterIdx: int = Field(default=0, ge=0, le=100000)
    chapterTitle: str = ""
    quote: str
    prefix: str = ""
    suffix: str = ""
    color: str = "indigo"
    note: str = ""


class AnnotationUpdateReq(BaseModel):
    color: Optional[str] = None
    note: Optional[str] = None


def make_router(require_user: Callable[..., dict[str, Any]]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/reader/books/{book_id}/meta")
    async def reader_meta(
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        lib = request.app.state.library
        reader = request.app.state.reader
        path, row = lib.get_book_path_and_meta(book_id, user["id"])
        book = lib.get_book_for_user(user["id"], book_id)
        r_info = await asyncio.to_thread(reader.get_render_info, book_id, path, str(row["ext"]))
        bookmarks = lib.list_bookmarks(user["id"], book_id)
        annotations = lib.list_annotations(user["id"], book_id)
        prefs = request.app.state.auth.get_prefs(user["id"])
        return {
            "ok": True,
            "book": book,
            "toc": r_info["toc"],
            "renderMode": r_info["renderMode"],
            "unsupportedReason": r_info["unsupportedReason"],
            "bookmarks": bookmarks,
            "annotations": annotations,
            "prefs": prefs,
        }

    @router.get("/api/reader/books/{book_id}/search")
    async def reader_search(
        book_id: str,
        request: Request,
        q: str = Query("", max_length=80),
        limit: int = Query(60, ge=1, le=100),
        user: dict[str, Any] = Depends(require_user),
    ):
        lib = request.app.state.library
        reader = request.app.state.reader
        path, row = lib.get_book_path_and_meta(book_id, user["id"])
        res = await asyncio.to_thread(reader.search_book, book_id, path, str(row["ext"]), q, limit=limit)
        return {"ok": True, **res}

    @router.get("/api/reader/books/{book_id}/chapter/{chapter_idx}")
    async def reader_chapter(
        book_id: str,
        chapter_idx: int,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        lib = request.app.state.library
        reader = request.app.state.reader
        path, row = lib.get_book_path_and_meta(book_id, user["id"])
        ch = await asyncio.to_thread(reader.get_chapter, book_id, path, str(row["ext"]), chapter_idx)
        return {"ok": True, **ch}

    @router.get("/api/reader/books/{book_id}/offline-bundle")
    async def reader_offline_bundle(
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        lib = request.app.state.library
        reader = request.app.state.reader
        path, row = lib.get_book_path_and_meta(book_id, user["id"])
        zip_path = await asyncio.to_thread(reader.build_offline_bundle_zip, book_id, path, str(row["ext"]))
        return FileResponse(
            str(zip_path),
            media_type="application/zip",
            filename=f"{book_id}-offline.zip",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
            background=BackgroundTask(_cleanup_temp_file, zip_path),
        )

    @router.get("/api/reader/books/{book_id}/asset/{asset_path:path}")
    async def reader_asset(
        book_id: str,
        asset_path: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        lib = request.app.state.library
        reader = request.app.state.reader
        path, _row = lib.get_book_path_and_meta(book_id, user["id"])
        return await asyncio.to_thread(reader.get_epub_asset, path, asset_path)

    @router.get("/api/reader/books/{book_id}/file")
    async def reader_file(
        book_id: str,
        request: Request,
        inline: int = 0,
        user: dict[str, Any] = Depends(require_user),
    ):
        lib = request.app.state.library
        reader = request.app.state.reader
        path, _row = lib.get_book_path_and_meta(book_id, user["id"])
        book = lib.get_book_for_user(user["id"], book_id)
        display = f"{book['title']}.{book['ext']}"
        return reader.serve_book_file(path, display, request, inline=bool(inline))

    @router.post("/api/reader/books/{book_id}/progress")
    async def save_progress(
        book_id: str,
        req: ProgressReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.save_progress(
            user["id"],
            book_id,
            chapter_idx=req.chapterIdx,
            chapter_title=req.chapterTitle,
            scroll_ratio=req.scrollRatio,
            percent=req.percent,
        )

    @router.get("/api/reader/books/{book_id}/bookmarks")
    async def list_bookmarks(
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return {"ok": True, "bookmarks": request.app.state.library.list_bookmarks(user["id"], book_id)}

    @router.post("/api/reader/books/{book_id}/bookmarks")
    async def add_bookmark(
        book_id: str,
        req: BookmarkReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.add_bookmark(
            user["id"],
            book_id,
            chapter_idx=req.chapterIdx,
            chapter_title=req.chapterTitle,
            scroll_ratio=req.scrollRatio,
            excerpt=req.excerpt,
            note=req.note,
        )

    @router.delete("/api/reader/books/{book_id}/bookmarks/{bookmark_id}")
    async def delete_bookmark(
        book_id: str,
        bookmark_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.delete_bookmark(user["id"], bookmark_id)

    @router.get("/api/reader/books/{book_id}/annotations")
    async def list_annotations(
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return {"ok": True, "annotations": request.app.state.library.list_annotations(user["id"], book_id)}

    @router.post("/api/reader/books/{book_id}/annotations")
    async def add_annotation(
        book_id: str,
        req: AnnotationReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.add_annotation(
            user["id"],
            book_id,
            chapter_idx=req.chapterIdx,
            chapter_title=req.chapterTitle,
            quote=req.quote,
            prefix=req.prefix,
            suffix=req.suffix,
            color=req.color,
            note=req.note,
        )

    @router.post("/api/reader/books/{book_id}/annotations/{ann_id}")
    async def update_annotation(
        book_id: str,
        ann_id: str,
        req: AnnotationUpdateReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.update_annotation(
            user["id"], ann_id, color=req.color, note=req.note,
        )

    @router.delete("/api/reader/books/{book_id}/annotations/{ann_id}")
    async def delete_annotation(
        book_id: str,
        ann_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.delete_annotation(user["id"], ann_id)

    return router
