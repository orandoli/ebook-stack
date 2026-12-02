"""Pooled failover execution, direct keep-alive EAPI fast-path search, and search caching."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import http.client
import json
import socket
import ssl
import threading
import time
from typing import Any, Optional
import urllib.parse

from fastapi import HTTPException

if __package__ == "services":
    from adapters.zlib_cli import parse_json
    from core.config import Settings
    from core.errors import (
        AuthExpiredError,
        NetworkRetryableError,
        QuotaExhaustedError,
        UpstreamCommandError,
        ZwebError,
    )
else:
    from ..adapters.zlib_cli import parse_json
    from ..core.config import Settings
    from ..core.errors import (
        AuthExpiredError,
        NetworkRetryableError,
        QuotaExhaustedError,
        UpstreamCommandError,
        ZwebError,
    )

_SEARCH_CACHE_MAX_ITEMS = 128
_SEARCH_CACHE_TTL_SEC = 300.0
_EAPI_IDLE_TTL_SEC = 75.0
_EAPI_TIMEOUT_SEC = 12.0
_UA_CLI = "Go-http-client/2.0"


def _connect_ipv4_first(host: str, port: int, timeout: float) -> socket.socket:
    """Resolve host preferring IPv4 first so dead IPv6 AAAA records never cause 21s SYN stalls."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ordered = sorted(infos, key=lambda item: 0 if item[0] == socket.AF_INET else 1)
    last_err: Optional[OSError] = None
    for family, socktype, proto, _, sockaddr in ordered:
        sock: Optional[socket.socket] = None
        try:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(timeout)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_err = exc
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    raise last_err or OSError(f"cannot connect to {host}:{port}")


class _EapiKeepAlivePool:
    """Thread-safe pool of warm IPv4-first TLS keep-alive connections to Z-Library EAPI mirrors."""

    def __init__(self, max_per_host: int = 4):
        self._lock = threading.Lock()
        self._conns: dict[tuple[str, int], list[tuple[http.client.HTTPSConnection, float]]] = {}
        self._max_per_host = max_per_host
        self._ctx = ssl.create_default_context()
        self._ctx.check_hostname = False
        self._ctx.verify_mode = ssl.CERT_NONE

    def _borrow(self, host: str, port: int) -> Optional[http.client.HTTPSConnection]:
        now = time.monotonic()
        with self._lock:
            bucket = self._conns.get((host, port))
            while bucket:
                conn, last_used = bucket.pop()
                if now - last_used <= _EAPI_IDLE_TTL_SEC and conn.sock is not None:
                    return conn
                try:
                    conn.close()
                except Exception:
                    pass
        return None

    def _return(self, host: str, port: int, conn: http.client.HTTPSConnection) -> None:
        if conn.sock is None:
            return
        with self._lock:
            bucket = self._conns.setdefault((host, port), [])
            if len(bucket) >= self._max_per_host:
                try:
                    conn.close()
                except Exception:
                    pass
                return
            bucket.append((conn, time.monotonic()))

    def _open_new(self, host: str, port: int, timeout: float) -> http.client.HTTPSConnection:
        raw = _connect_ipv4_first(host, port, timeout)
        try:
            tls_sock = self._ctx.wrap_socket(raw, server_hostname=host)
        except Exception:
            try:
                raw.close()
            except OSError:
                pass
            raise
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=self._ctx)
        conn.sock = tls_sock
        return conn

    def post_form(
        self,
        domain: str,
        path: str,
        form_pairs: list[tuple[str, str]],
        cookie_header: str,
        timeout: float = _EAPI_TIMEOUT_SEC,
    ) -> tuple[int, bytes]:
        parsed = urllib.parse.urlparse(domain)
        host = (parsed.hostname or "").strip()
        if not host:
            raise ValueError("invalid domain")
        port = parsed.port or 443
        body = urllib.parse.urlencode(form_pairs).encode("utf-8")
        headers = {
            "User-Agent": _UA_CLI,
            "Cookie": cookie_header,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json, */*",
            "Connection": "keep-alive",
        }

        last_exc: Optional[Exception] = None
        for attempt in range(2):
            conn = self._borrow(host, port) if attempt == 0 else None
            reused = conn is not None
            try:
                if conn is None:
                    conn = self._open_new(host, port, timeout)
                conn.request("POST", path, body=body, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                status = resp.status
                will_close = resp.will_close
                if will_close:
                    conn.close()
                else:
                    self._return(host, port, conn)
                return status, raw
            except Exception as exc:
                last_exc = exc
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                if not reused:
                    break
        raise last_exc or OSError("EAPI request failed")


def _normalize_books(data: Any) -> tuple[list[dict[str, Any]], Any]:
    if isinstance(data, dict):
        items = data.get("books") or data.get("results") or []
        pag = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
        total = data.get("total") or data.get("totalBooks") or pag.get("total_results")
    else:
        items, total = data, None

    norm: list[dict[str, Any]] = []
    for b in items or []:
        if not isinstance(b, dict):
            continue
        authors = b.get("authors") or b.get("author") or []
        if isinstance(authors, str):
            authors = [authors]
        raw_id = b.get("id")
        raw_hash = str(b.get("hash") or "").strip()
        if raw_id is not None and raw_hash and ":" not in str(raw_id):
            book_id = f"{raw_id}:{raw_hash}"
        elif raw_id is not None and str(raw_id).strip():
            book_id = str(raw_id)
        else:
            book_id = f"{b.get('book_id', '')}:{raw_hash}"
        norm.append({
            "id": book_id,
            "hash": b.get("hash"),
            "title": b.get("name") or b.get("title"),
            "authors": authors,
            "author": ", ".join(authors) if authors else "",
            "year": b.get("year"),
            "extension": (b.get("extension") or b.get("format") or "").lower(),
            "size": b.get("filesizeString") or b.get("filesize") or b.get("size"),
            "language": b.get("language"),
            "isbn": b.get("isbn") or b.get("identifier"),
            "publisher": b.get("publisher"),
            "rating": b.get("rating"),
            "cover": b.get("cover"),
            "downloaded": b.get("downloaded"),
        })
    return norm, total


class SearchService:
    """Execute pooled CLI commands with account rotation, direct EAPI keep-alive search, and caching."""

    def __init__(self, settings: Settings, pool: Any, proxy: Any):
        self._settings = settings
        self._pool = pool
        self._proxy = proxy
        self._http = _EapiKeepAlivePool()
        self._cache_lock = threading.Lock()
        self._cache: "OrderedDict[tuple[Any, ...], tuple[float, dict[str, Any]]]" = OrderedDict()
        self._domain_ema_ms: dict[str, float] = {}

    def _cache_get(self, key: tuple[Any, ...]) -> Optional[dict[str, Any]]:
        now = time.monotonic()
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, payload = entry
            if expires_at <= now:
                self._cache.pop(key, None)
                return None
            self._cache.move_to_end(key)
            return dict(payload)

    def _cache_put(self, key: tuple[Any, ...], payload: dict[str, Any]) -> None:
        expires_at = time.monotonic() + _SEARCH_CACHE_TTL_SEC
        with self._cache_lock:
            self._cache.pop(key, None)
            self._cache[key] = (expires_at, dict(payload))
            while len(self._cache) > _SEARCH_CACHE_MAX_ITEMS:
                self._cache.popitem(last=False)

    def _record_domain_latency(self, domain: str, elapsed_ms: float) -> None:
        key = (domain or "").strip().lower()
        if not key:
            return
        prev = self._domain_ema_ms.get(key)
        self._domain_ema_ms[key] = elapsed_ms if prev is None else (prev * 0.65 + elapsed_ms * 0.35)

    def _read_eapi_session(self, aid: str, fallback_domain: str) -> Optional[tuple[str, str]]:
        if not hasattr(self._pool, "account_home"):
            return None
        try:
            sess_path = self._pool.account_home(aid) / ".config" / "zlib" / "session.json"
            if not sess_path.is_file():
                return None
            raw = json.loads(sess_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(raw, dict) or raw.get("mode") != "eapi":
            return None
        cookies = raw.get("cookies")
        if not isinstance(cookies, dict):
            return None
        uid = str(cookies.get("remix_userid") or "").strip()
        ukey = str(cookies.get("remix_userkey") or "").strip()
        domain = str(raw.get("domain") or fallback_domain or "").strip().rstrip("/")
        if not uid or not ukey or not domain.startswith("https://"):
            return None
        cookie_parts = [f"{k}={v}" for k, v in cookies.items() if v is not None and str(v).strip()]
        return domain, "; ".join(cookie_parts)

    def _has_active_proxy(self) -> bool:
        if getattr(self._settings, "zlib_proxy", ""):
            return True
        if self._proxy is not None and hasattr(self._proxy, "active_proxy_url"):
            try:
                return bool(str(self._proxy.active_proxy_url() or "").strip())
            except Exception:
                return False
        return False

    async def _search_eapi_direct(
        self,
        query: str,
        *,
        page: int,
        count: int,
        ext: list[str],
        prefer: Optional[str],
    ) -> Optional[dict[str, Any]]:
        """Fast-path EAPI search over warm IPv4-first TLS keep-alive sockets (0 subprocess overhead)."""
        if self._has_active_proxy():
            return None
        if not hasattr(self._pool, "account_home"):
            return None

        accts = self._pool.ordered_accounts(prefer=prefer)
        if not accts:
            return None

        # Sort candidates by fastest observed mirror EMA while preserving explicit `prefer`
        if not prefer and self._domain_ema_ms:
            accts = sorted(
                accts,
                key=lambda a: (
                    self._domain_ema_ms.get(str(a.get("domain") or "").strip().lower(), 1500.0),
                    float(a.get("lastUsed") or a.get("last_used_at") or 0),
                ),
            )

        form_pairs: list[tuple[str, str]] = [
            ("message", query),
            ("limit", str(max(1, min(count, 50)))),
            ("page", str(max(1, page))),
        ]
        for e in ext[:6]:
            if e:
                form_pairs.append(("extensions[]", str(e).lower()))

        tried = 0
        for acct in accts:
            if tried >= 3:
                break
            aid = acct["id"]
            sess = self._read_eapi_session(aid, str(acct.get("domain") or ""))
            if sess is None:
                continue
            domain, cookie_hdr = sess
            tried += 1
            t0 = time.monotonic()
            try:
                status, raw_bytes = await asyncio.to_thread(
                    self._http.post_form, domain, "/eapi/book/search", form_pairs, cookie_hdr, _EAPI_TIMEOUT_SEC,
                )
            except Exception as exc:
                self._record_domain_latency(domain, 15000.0)
                self._pool.record_outcome(aid, ok=False, error=str(exc)[:200])
                continue

            elapsed_ms = (time.monotonic() - t0) * 1000.0
            if status in (401, 403):
                self._pool.record_outcome(aid, ok=False, error=f"HTTP {status}")
                if hasattr(self._pool, "maybe_auto_prune"):
                    self._pool.maybe_auto_prune(aid)
                continue
            if status != 200:
                self._record_domain_latency(domain, max(elapsed_ms, 8000.0))
                continue

            data = parse_json(raw_bytes.decode("utf-8", "replace"))
            if not isinstance(data, dict) or (data.get("success") == 0):
                continue
            if "books" not in data and "results" not in data:
                continue

            self._record_domain_latency(domain, elapsed_ms)
            self._pool.record_outcome(aid, ok=True)
            norm, total = _normalize_books(data)
            return {
                "ok": True,
                "code": 0,
                "account": aid,
                "results": norm,
                "total": total,
                "stderr": "",
            }
        return None

    async def run_pooled(
        self,
        args: list[str],
        *,
        timeout: float = 90.0,
        prefer: Optional[str] = None,
        download_dir: Any = None,
    ) -> tuple[Optional[str], int, str, str]:
        """Run a CLI command across ordered pool accounts with failover and main HOME fallback."""
        accts = self._pool.ordered_accounts(prefer=prefer)
        if not accts:
            try:
                code, out, err = await self._proxy.run_cli(
                    args, timeout=timeout, account=None, domain=None, download_dir=download_dir,
                )
                return None, code, out, err
            except ZwebError as exc:
                return None, exc.returncode or 1, "", str(exc)

        last: tuple[Optional[str], int, str, str] = (None, 1, "", "no account tried")
        broke = False

        for acct in accts:
            aid = acct["id"]
            domain = acct.get("domain")
            try:
                code, out, err = await self._proxy.run_cli(
                    args,
                    timeout=timeout,
                    account=aid,
                    domain=domain,
                    download_dir=download_dir,
                )
                self._pool.record_outcome(aid, ok=True)
                return aid, code, out, err
            except (AuthExpiredError, QuotaExhaustedError, NetworkRetryableError) as exc:
                code = exc.returncode or 1
                err_msg = str(exc)
                last = (aid, code, "", err_msg)
                self._pool.record_outcome(aid, ok=False, error=err_msg)
                if hasattr(self._pool, "maybe_auto_prune"):
                    self._pool.maybe_auto_prune(aid)
                continue
            except UpstreamCommandError as exc:
                code = exc.returncode or 1
                err_msg = str(exc)
                last = (aid, code, "", err_msg)
                self._pool.record_outcome(aid, ok=False, error=err_msg)
                if hasattr(self._pool, "maybe_auto_prune"):
                    self._pool.maybe_auto_prune(aid)
                broke = True
                break
            except ZwebError as exc:
                code = exc.returncode or 1
                err_msg = str(exc)
                last = (aid, code, "", err_msg)
                self._pool.record_outcome(aid, ok=False, error=err_msg)
                broke = True
                break

        main_session = self._settings.home / ".config" / "zlib" / "session.json"
        if not broke and main_session.is_file():
            try:
                code, out, err = await self._proxy.run_cli(
                    args, timeout=timeout, account=None, domain=None, download_dir=download_dir,
                )
                if code == 0:
                    return None, code, out, err
                last = (None, code, out, err)
            except ZwebError as exc:
                last = (None, exc.returncode or 1, "", str(exc))

        return last

    async def search(
        self,
        query: str,
        *,
        page: int = 1,
        count: int = 20,
        ext: Optional[list[str]] = None,
        account: str = "",
    ) -> dict[str, Any]:
        q = (query or "").strip().lstrip("-").strip()
        if not q:
            raise HTTPException(400, "empty query")

        norm_count = max(1, min(count, 50))
        norm_ext = [str(e).strip().lower() for e in (ext or [])[:6] if str(e).strip()]
        prefer = (account or "").strip() or None
        cache_key = (q.lower(), page, norm_count, tuple(sorted(norm_ext)))

        if prefer is None:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

        # 1) Fast-path direct IPv4-first keep-alive EAPI search (~0.6s instead of 5-21s CLI cold start)
        fast_res = await self._search_eapi_direct(
            q, page=page, count=norm_count, ext=norm_ext, prefer=prefer,
        )
        if fast_res is not None:
            if prefer is None and fast_res.get("account"):
                self._cache_put(cache_key, fast_res)
            return fast_res

        # 2) Fallback to pooled zlib CLI with tighter timeout (30s instead of 150s)
        args = ["search", q, "--json", "--count", str(norm_count)]
        if page > 1:
            args += ["--page", str(page)]
        for e in norm_ext:
            args += ["--ext", e]

        aid, code, out, err = await self.run_pooled(
            args, timeout=30, prefer=prefer,
        )
        data = parse_json(out) if code == 0 else None
        if data is None:
            return {
                "ok": False,
                "code": code,
                "account": aid or "",
                "raw": (out + err)[-3000:],
                "results": [],
            }

        norm, total = _normalize_books(data)
        result = {
            "ok": True,
            "code": code,
            "account": aid or "",
            "results": norm,
            "total": total,
            "stderr": (err or "")[-800:],
        }
        if prefer is None and aid:
            self._cache_put(cache_key, result)
        return result
