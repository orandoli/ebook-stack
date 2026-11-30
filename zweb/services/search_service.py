"""Pooled failover execution and normalized book search."""

from __future__ import annotations

from typing import Any, Optional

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


class SearchService:
    """Execute pooled CLI commands with account rotation and normalize search results."""

    def __init__(self, settings: Settings, pool: Any, proxy: Any):
        self._settings = settings
        self._pool = pool
        self._proxy = proxy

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

        args = ["search", q, "--json", "--count", str(max(1, min(count, 50)))]
        if page > 1:
            args += ["--page", str(page)]
        for e in (ext or [])[:6]:
            if e:
                args += ["--ext", str(e)]

        aid, code, out, err = await self.run_pooled(
            args, timeout=150, prefer=(account or "").strip() or None,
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

        if isinstance(data, dict):
            items = data.get("books") or data.get("results") or []
            total = data.get("total") or data.get("totalBooks")
        else:
            items, total = data, None

        norm = []
        for b in items or []:
            if not isinstance(b, dict):
                continue
            authors = b.get("authors") or b.get("author") or []
            if isinstance(authors, str):
                authors = [authors]
            norm.append({
                "id": b.get("id") or f"{b.get('book_id', '')}:{b.get('hash', '')}",
                "hash": b.get("hash"),
                "title": b.get("name") or b.get("title"),
                "authors": authors,
                "author": ", ".join(authors) if authors else "",
                "year": b.get("year"),
                "extension": (b.get("extension") or b.get("format") or "").lower(),
                "size": b.get("filesize") or b.get("size"),
                "language": b.get("language"),
                "isbn": b.get("isbn"),
                "publisher": b.get("publisher"),
                "rating": b.get("rating"),
                "cover": b.get("cover"),
                "downloaded": b.get("downloaded"),
            })

        return {
            "ok": True,
            "code": code,
            "account": aid or "",
            "results": norm,
            "total": total,
            "stderr": (err or "")[-800:],
        }
