"""Search, download queue, and file management routes."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel


class SearchReq(BaseModel):
    query: str
    page: int = 1
    count: int = 20
    ext: list[str] = []
    account: str = ""


class DownloadReq(BaseModel):
    id: str
    account: str = ""
    mode: str = "ingest"


class LocalFileRemoveReq(BaseModel):
    name: str


def make_router(auth_dep: Callable[..., bool]) -> APIRouter:
    router = APIRouter()
    auth = [Depends(auth_dep)]

    @router.post("/api/search", dependencies=auth)
    async def search(req: SearchReq, request: Request):
        return await request.app.state.search.search(
            req.query,
            page=req.page,
            count=req.count,
            ext=req.ext,
            account=req.account,
        )

    @router.post("/api/download", dependencies=auth)
    async def download(req: DownloadReq, request: Request):
        return request.app.state.downloads.submit(
            req.id,
            account=req.account,
            mode=req.mode,
        )

    @router.get("/api/jobs", dependencies=auth)
    async def jobs(request: Request):
        return {"jobs": request.app.state.downloads.list_jobs(limit=40)}

    @router.post("/api/jobs/{job_id}/cancel", dependencies=auth)
    async def cancel_job(job_id: str, request: Request):
        return request.app.state.downloads.cancel_job(job_id)

    @router.get("/api/files", dependencies=auth)
    async def files(request: Request):
        return {"files": request.app.state.downloads.list_ingest_files()}

    @router.get("/api/files/{name}", dependencies=auth)
    async def download_ingest_file(name: str, request: Request):
        return request.app.state.downloads.download_ingest_file(name)

    @router.get("/api/local-files", dependencies=auth)
    async def local_files(request: Request):
        return {"files": request.app.state.downloads.list_local_files()}

    @router.get("/api/local-files/{name}", dependencies=auth)
    async def download_local_file(name: str, request: Request):
        return request.app.state.downloads.download_local_file(name)

    @router.post("/api/local-files/remove", dependencies=auth)
    async def remove_local_file(req: LocalFileRemoveReq, request: Request):
        return request.app.state.downloads.remove_local_file(req.name)

    @router.delete("/api/local-files/{name}", dependencies=auth)
    async def delete_local_file(name: str, request: Request):
        return request.app.state.downloads.remove_local_file(name)

    return router
