"""Search, download queue, and file management routes."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from typing import Any, Optional
import asyncio
import http.client
import ipaddress
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel

_FAKE_IP_NETS = (
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("2001:2::/48"),
)
_MAX_COVER_BYTES = 2 * 1024 * 1024
_COVER_CACHE_MAX_ITEMS = 256
_COVER_CACHE_MAX_BYTES = 16 * 1024 * 1024
_COVER_CACHE_TTL_SEC = 6 * 3600

_cover_cache_lock = threading.Lock()
_cover_cache: "OrderedDict[str, tuple[float, bytes, str]]" = OrderedDict()
_cover_cache_bytes = 0
_cover_inflight: dict[str, asyncio.Future[tuple[bytes, str]]] = {}


def _cover_cache_get(url: str) -> tuple[bytes, str] | None:
    global _cover_cache_bytes
    now = time.monotonic()
    with _cover_cache_lock:
        entry = _cover_cache.get(url)
        if entry is None:
            return None
        expires_at, data, ctype = entry
        if expires_at <= now:
            _cover_cache.pop(url, None)
            _cover_cache_bytes = max(0, _cover_cache_bytes - len(data))
            return None
        _cover_cache.move_to_end(url)
        return data, ctype


def _cover_cache_put(url: str, data: bytes, ctype: str) -> None:
    global _cover_cache_bytes
    if not data or len(data) > 512 * 1024:
        return
    expires_at = time.monotonic() + _COVER_CACHE_TTL_SEC
    with _cover_cache_lock:
        old = _cover_cache.pop(url, None)
        if old is not None:
            _cover_cache_bytes = max(0, _cover_cache_bytes - len(old[1]))
        _cover_cache[url] = (expires_at, data, ctype)
        _cover_cache_bytes += len(data)
        while len(_cover_cache) > _COVER_CACHE_MAX_ITEMS or _cover_cache_bytes > _COVER_CACHE_MAX_BYTES:
            _, (_, evicted, _) = _cover_cache.popitem(last=False)
            _cover_cache_bytes = max(0, _cover_cache_bytes - len(evicted))


def _is_forbidden_cover_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    for net in _FAKE_IP_NETS:
        if ip_obj.version == net.version and ip_obj in net:
            return False
    return bool(
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or ip_obj.is_reserved
    )


def _validate_cover_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="invalid cover url")
    host = parsed.hostname.strip("[]")
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        if _is_forbidden_cover_ip(literal_ip):
            raise HTTPException(status_code=403, detail="forbidden cover host")
    else:
        try:
            infos = socket.getaddrinfo(host, None)
        except OSError as exc:
            raise HTTPException(status_code=502, detail=f"dns failed: {exc}") from exc
        if not infos:
            raise HTTPException(status_code=502, detail="dns returned no records")
        for item in infos:
            ip_str = str(item[4][0]).split("%")[0]
            if _is_forbidden_cover_ip(ipaddress.ip_address(ip_str)):
                raise HTTPException(status_code=403, detail="forbidden cover host")
    return parsed


class _SafeCoverRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_cover_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _resolve_safe_addrs(host: str, port: int) -> list[tuple[int, int, int, str, tuple[Any, ...]]]:
    clean_host = (host or "").strip("[]")
    try:
        ip_obj = ipaddress.ip_address(clean_host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_forbidden_cover_ip(ip_obj):
            raise HTTPException(status_code=403, detail="forbidden cover host")
        infos = socket.getaddrinfo(clean_host, port, type=socket.SOCK_STREAM)
    else:
        try:
            infos = socket.getaddrinfo(clean_host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise HTTPException(status_code=502, detail=f"dns failed: {exc}") from exc
    if not infos:
        raise HTTPException(status_code=502, detail="dns returned no records")
    safe: list[tuple[int, int, int, str, tuple[Any, ...]]] = []
    for family, socktype, proto, canonname, sockaddr in infos:
        ip_str = str(sockaddr[0]).split("%")[0]
        if _is_forbidden_cover_ip(ipaddress.ip_address(ip_str)):
            raise HTTPException(status_code=403, detail="forbidden cover host")
        safe.append((family, socktype, proto, canonname, sockaddr))
    return safe


def _connect_safe_socket(
    host: str,
    port: int,
    timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address: Any = None,
) -> socket.socket:
    addrs = _resolve_safe_addrs(host, port)
    last_err: Optional[OSError] = None
    for family, socktype, proto, _canonname, sockaddr in addrs:
        sock: Optional[socket.socket] = None
        try:
            sock = socket.socket(family, socktype, proto)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT and timeout is not None:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_err = exc
            if sock is not None:
                sock.close()
    assert last_err is not None
    raise last_err


class _SafeHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = _connect_safe_socket(self.host, self.port, self.timeout, self.source_address)
        if self._tunnel_host:
            self._tunnel()


class _SafeHTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        raw_sock = _connect_safe_socket(self.host, self.port, self.timeout, self.source_address)
        if self._tunnel_host:
            self.sock = raw_sock
            self._tunnel()
            server_hostname = self._tunnel_host
        else:
            server_hostname = self.host
        self.sock = self._context.wrap_socket(raw_sock, server_hostname=server_hostname)


class _SafeHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_SafeHTTPConnection, req)


class _SafeHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_SafeHTTPSConnection, req, context=self._context)


def _fetch_cover_sync(url: str, proxy_url: str = "") -> tuple[bytes, str]:
    _validate_cover_url(url)

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    use_proxy = bool(proxy_url and proxy_url.lower().startswith(("http://", "https://")))
    if use_proxy:
        handlers: list[urllib.request.BaseHandler] = [
            _SafeCoverRedirectHandler(),
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}),
        ]
    else:
        # Pin DNS resolution directly into the connected socket so DNS rebinding cannot bypass SSRF checks
        handlers = [
            _SafeCoverRedirectHandler(),
            _SafeHTTPHandler(),
            _SafeHTTPSHandler(context=ctx),
        ]
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        },
    )
    try:
        with opener.open(req, timeout=8.0) as resp:
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
            if not ctype.startswith("image/") or ctype == "image/svg+xml":
                raise HTTPException(status_code=502, detail="upstream did not return a safe raster image")
            data = resp.read(_MAX_COVER_BYTES + 1)
            if len(data) > _MAX_COVER_BYTES:
                raise HTTPException(status_code=502, detail="cover image too large")
            return data, ctype
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)[:160]) from exc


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
    title: str = ""
    author: str = ""


class LocalFileRemoveReq(BaseModel):
    name: str


def make_router(
    auth_dep: Callable[..., Any],
    admin_dep: Optional[Callable[..., Any]] = None,
) -> APIRouter:
    router = APIRouter()
    auth = [Depends(auth_dep)]
    admin = [Depends(admin_dep or auth_dep)]

    def _is_admin_user(user: Any) -> bool:
        return not isinstance(user, dict) or user.get("role") == "admin"

    @router.post("/api/search")
    async def search(req: SearchReq, request: Request, user: Any = Depends(auth_dep)):
        is_admin = _is_admin_user(user)
        res = await request.app.state.search.search(
            req.query,
            page=req.page,
            count=req.count,
            ext=req.ext,
            account=(req.account if is_admin else ""),
        )
        if not is_admin and isinstance(res, dict):
            res = {k: v for k, v in res.items() if k not in ("account", "domain", "raw")}
            if isinstance(res.get("results"), list):
                res["results"] = [
                    {k: v for k, v in b.items() if k not in ("domain", "account")}
                    if isinstance(b, dict)
                    else b
                    for b in res["results"]
                ]
        lib = getattr(request.app.state, "library", None)
        uid = user.get("id") if isinstance(user, dict) else "__local__"
        if lib is not None and isinstance(res, dict) and isinstance(res.get("results"), list):
            refs = [str(b.get("id") or "").strip() for b in res["results"] if isinstance(b, dict)]
            in_lib = lib.map_zrefs_to_book_ids(uid, refs)
            if in_lib:
                res = dict(res)
                res["results"] = [
                    {**b, "inLibraryBookId": in_lib.get(str(b.get("id") or "").strip(), "")}
                    if isinstance(b, dict) else b
                    for b in res["results"]
                ]
        return res

    @router.get("/api/cover", dependencies=auth)
    async def cover(request: Request, url: str = Query(..., min_length=8, max_length=1200)):
        cached = _cover_cache_get(url)
        if cached is not None:
            data, ctype = cached
        else:
            existing = _cover_inflight.get(url)
            if existing is not None:
                data, ctype = await asyncio.shield(existing)
            else:
                loop = asyncio.get_running_loop()
                fut: asyncio.Future[tuple[bytes, str]] = loop.create_future()
                _cover_inflight[url] = fut
                try:
                    proxy_url = ""
                    proxy_svc = getattr(request.app.state, "proxy", None)
                    if proxy_svc is not None and hasattr(proxy_svc, "active_proxy_url"):
                        try:
                            proxy_url = str(proxy_svc.active_proxy_url() or "")
                        except Exception:
                            proxy_url = ""
                    if not proxy_url:
                        settings = getattr(request.app.state, "settings", None)
                        proxy_url = str(getattr(settings, "zlib_proxy", "") or "")
                    data, ctype = await asyncio.to_thread(_fetch_cover_sync, url, proxy_url)
                    _cover_cache_put(url, data, ctype)
                    if not fut.done():
                        fut.set_result((data, ctype))
                except BaseException as exc:
                    if not fut.done():
                        fut.set_exception(exc)
                    raise
                finally:
                    _cover_inflight.pop(url, None)
        return Response(
            content=data,
            media_type=ctype,
            headers={
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

    @router.post("/api/download")
    async def download(req: DownloadReq, request: Request, user: Any = Depends(auth_dep)):
        is_admin = _is_admin_user(user)
        uid = str(user.get("id") or "") if isinstance(user, dict) else ""
        if not is_admin and req.mode not in ("local", "library"):
            raise HTTPException(403, "仅管理员可执行服务端目录入库下载")
        return request.app.state.downloads.submit(
            req.id,
            account=(req.account if is_admin else ""),
            mode=req.mode,
            user_id=uid,
            book_title=req.title,
            book_author=req.author,
        )

    @router.get("/api/jobs")
    async def jobs(request: Request, user: Any = Depends(auth_dep)):
        if _is_admin_user(user):
            return {"jobs": request.app.state.downloads.list_jobs(limit=40)}
        return {"jobs": request.app.state.downloads.list_user_jobs(str(user.get("id") or ""), limit=40)}

    @router.post("/api/jobs/{job_id}/cancel")
    async def cancel_job(job_id: str, request: Request, user: Any = Depends(auth_dep)):
        is_admin = _is_admin_user(user)
        uid = str(user.get("id") or "") if isinstance(user, dict) else None
        return request.app.state.downloads.cancel_job(job_id, user_id=uid, is_admin=is_admin)

    @router.get("/api/files", dependencies=admin)
    async def files(request: Request):
        return {"files": request.app.state.downloads.list_ingest_files()}

    @router.get("/api/files/{name}", dependencies=admin)
    async def download_ingest_file(name: str, request: Request):
        return request.app.state.downloads.download_ingest_file(name)

    @router.get("/api/local-files")
    async def local_files(request: Request, user: Any = Depends(auth_dep)):
        if _is_admin_user(user):
            return {"files": request.app.state.downloads.list_local_files()}
        return {"files": request.app.state.downloads.list_user_local_files(str(user.get("id") or ""))}

    @router.get("/api/local-files/{name}")
    async def download_local_file(name: str, request: Request, user: Any = Depends(auth_dep)):
        if isinstance(user, dict) and user.get("role") != "admin":
            if not request.app.state.downloads.user_owns_local_file(str(user.get("id") or ""), name):
                raise HTTPException(403, "无权访问该下载文件")
        return request.app.state.downloads.download_local_file(name)

    @router.post("/api/local-files/remove")
    async def remove_local_file(req: LocalFileRemoveReq, request: Request, user: Any = Depends(auth_dep)):
        is_admin = _is_admin_user(user)
        uid = str(user.get("id") or "") if isinstance(user, dict) else None
        return request.app.state.downloads.remove_local_file(
            req.name, user_id=uid, is_admin=is_admin,
        )

    @router.delete("/api/local-files/{name}")
    async def delete_local_file(name: str, request: Request, user: Any = Depends(auth_dep)):
        is_admin = _is_admin_user(user)
        uid = str(user.get("id") or "") if isinstance(user, dict) else None
        return request.app.state.downloads.remove_local_file(
            name, user_id=uid, is_admin=is_admin,
        )

    return router
