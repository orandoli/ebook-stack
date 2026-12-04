"""Cloud library & bookshelf routes: list, upload, import cache, fetch-from-zlibrary, cover, remove."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

if __package__ == "routers":
    from services.library_service import SUPPORTED_LIBRARY_EXTS
else:
    from ..services.library_service import SUPPORTED_LIBRARY_EXTS


class FetchToLibraryReq(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    source: str = "catalog"
    title: str = ""
    author: str = ""
    ext: str = ""


class BookMetaPatchReq(BaseModel):
    title: Optional[str] = None
    wantToRead: Optional[bool] = None
    hiddenFromContinue: Optional[bool] = None
    status: Optional[str] = None


class ImportCacheReq(BaseModel):
    name: str = ""


class CollectionReq(BaseModel):
    name: str


class CollectionBookReq(BaseModel):
    bookId: str


class ReorderCollectionsReq(BaseModel):
    collectionIds: list[str] = Field(default_factory=list)


class ReorderBooksReq(BaseModel):
    bookIds: list[str] = Field(default_factory=list)


class BatchBooksReq(BaseModel):
    bookIds: list[str] = Field(default_factory=list)
    action: str
    collectionId: str = ""


def make_router(
    require_user: Callable[..., dict[str, Any]],
    require_admin: Optional[Callable[..., dict[str, Any]]] = None,
) -> APIRouter:
    router = APIRouter()
    admin_dep = require_admin or require_user

    @router.get("/api/library")
    async def list_library(
        request: Request,
        status: str = Query(""),
        ext: str = Query(""),
        q: str = Query(""),
        collection: str = Query(""),
        sort: str = Query("recent"),
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.list_bookshelf(
            user["id"], status=status, ext=ext, query=q, collection_id=collection, sort=sort,
            include_importable=user.get("role") == "admin",
        )

    @router.get("/api/library/collections")
    async def list_collections(request: Request, user: dict[str, Any] = Depends(require_user)):
        return {"ok": True, "collections": request.app.state.library.list_collections(user["id"])}

    @router.post("/api/library/collections")
    async def create_collection(
        req: CollectionReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.create_collection(user["id"], req.name)

    @router.patch("/api/library/collections/reorder")
    async def reorder_collections(
        req: ReorderCollectionsReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.reorder_collections(user["id"], req.collectionIds)

    @router.patch("/api/library/collections/{collection_id}")
    async def rename_collection(
        collection_id: str,
        req: CollectionReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.rename_collection(user["id"], collection_id, req.name)

    @router.patch("/api/library/collections/{collection_id}/order")
    async def reorder_collection_books(
        collection_id: str,
        req: ReorderBooksReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.reorder_collection_books(user["id"], collection_id, req.bookIds)

    @router.delete("/api/library/collections/{collection_id}")
    async def delete_collection(
        collection_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.delete_collection(user["id"], collection_id)

    @router.post("/api/library/collections/{collection_id}/books")
    async def add_book_to_collection(
        collection_id: str,
        req: CollectionBookReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.add_book_to_collection(user["id"], collection_id, req.bookId)

    @router.delete("/api/library/collections/{collection_id}/books/{book_id}")
    async def remove_book_from_collection(
        collection_id: str,
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.remove_book_from_collection(user["id"], collection_id, book_id)

    @router.post("/api/library/fetch")
    async def fetch_to_library(
        req: FetchToLibraryReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        src = (req.source or "zlib").strip().lower()
        sources_svc = getattr(request.app.state, "sources", None)
        if sources_svc is None:
            raise HTTPException(503, "书源服务暂未就绪")
        if not sources_svc.is_source_enabled(src):
            raise HTTPException(403, "该书源已被管理员停用")
        if src == "local":
            return {"ok": True, "ready": True, "book": request.app.state.library.get_book_for_user(user["id"], req.id)}
        ext_l = (req.ext or "").strip().lower().lstrip(".")
        if ext_l and ext_l not in SUPPORTED_LIBRARY_EXTS:
            raise HTTPException(400, f"暂不支持自动入库 .{ext_l} 格式，请使用「下载到本机」")
        lib = request.app.state.library
        existing = lib.find_by_zref(req.id)
        if existing is not None:
            lib.add_to_bookshelf(user["id"], existing["id"])
            return {"ok": True, "ready": True, "book": lib.get_book_for_user(user["id"], existing["id"])}

        sub = request.app.state.downloads.submit(
            req.id,
            mode="library",
            user_id=user["id"],
            book_title=req.title,
            book_author=req.author,
        )
        return {"ok": True, "ready": False, "job": sub["job"]}

    @router.get("/api/library/jobs")
    async def list_user_library_jobs(
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return {"ok": True, "jobs": request.app.state.downloads.list_user_library_jobs(user["id"], limit=30)}

    @router.post("/api/library/upload")
    async def upload_book(
        request: Request,
        filename: str = Query(..., min_length=1, max_length=240),
        user: dict[str, Any] = Depends(require_user),
    ):
        # Raw binary upload (zero python-multipart dependency required!)
        max_bytes = 120 * 1024 * 1024
        declared = request.headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > max_bytes:
                    raise HTTPException(413, "单个文件最大支持 120 MB")
            except ValueError:
                raise HTTPException(400, "无效的 Content-Length")
        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(413, "单个文件最大支持 120 MB")
            chunks.append(chunk)
        body = b"".join(chunks)
        book = await asyncio.to_thread(request.app.state.library.upload_bytes, user["id"], filename, body)
        return {"ok": True, "book": book}

    @router.post("/api/library/import-cache")
    async def import_cache(
        request: Request,
        req: Optional[ImportCacheReq] = None,
        user: dict[str, Any] = Depends(admin_dep),
    ):
        name = (req.name if req else "").strip()
        return await asyncio.to_thread(request.app.state.library.import_local_cache, user["id"], name)

    @router.get("/api/library/books/{book_id}/cover")
    async def book_cover(
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        request.app.state.library.get_book_for_user(user["id"], book_id)
        return request.app.state.library.serve_cover(book_id)

    @router.post("/api/library/books/batch")
    async def batch_update_books(
        req: BatchBooksReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.batch_update_books(
            user["id"], req.bookIds, req.action, collection_id=req.collectionId,
        )

    @router.patch("/api/library/books/order")
    async def reorder_bookshelf(
        req: ReorderBooksReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.reorder_bookshelf(user["id"], req.bookIds)

    @router.patch("/api/library/books/{book_id}")
    async def update_book_meta(
        book_id: str,
        req: BookMetaPatchReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.update_book_meta(
            user["id"],
            book_id,
            title=req.title,
            want_to_read=req.wantToRead,
            hidden_from_continue=req.hiddenFromContinue,
            status=req.status,
        )

    @router.delete("/api/library/books/{book_id}")
    async def remove_book(
        book_id: str,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        return request.app.state.library.remove_from_bookshelf(user["id"], book_id)

    return router
