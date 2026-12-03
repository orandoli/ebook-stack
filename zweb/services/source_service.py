"""Unified pluggable book source registry with sanitized user-facing search and admin source toggles."""

from __future__ import annotations

from typing import Any, Optional
import urllib.parse

from fastapi import HTTPException

if __package__ == "services":
    from db.connection import Database
    from db.repositories import KvRepo
    from services.library_service import LibraryService, SUPPORTED_READER_EXTS
    from services.pool_service import PoolService
    from services.search_service import SearchService
else:
    from ..db.connection import Database
    from ..db.repositories import KvRepo
    from .library_service import LibraryService, SUPPORTED_READER_EXTS
    from .pool_service import PoolService
    from .search_service import SearchService

_KV_KEY = "book_sources_v1"

_BUILTIN_SOURCES: tuple[dict[str, Any], ...] = (
    {
        "id": "zlib",
        "name": "Z-Library",
        "kind": "online",
        "description": "全球中英文电子书主书源，支持一键获取入库",
        "formats": ["epub", "pdf", "txt", "mobi", "azw3"],
        "defaultEnabled": True,
        "canDisable": True,
    },
    {
        "id": "local",
        "name": "我的书库",
        "kind": "local",
        "description": "检索当前云端书架中的全部藏书",
        "formats": ["epub", "pdf", "txt"],
        "defaultEnabled": True,
        "canDisable": False,
    },
)


def _safe_error_message(raw: str) -> str:
    low = (raw or "").lower()
    if "quota" in low or "limit" in low or "每日" in low:
        return "当前书源今日配额紧张，请稍后再试或切换其他书源"
    if "timeout" in low or "timed out" in low or "connect" in low or "ssl" in low:
        return "当前书源连接波动，请稍后重试或切换其他书源"
    if "auth" in low or "login" in low or "session" in low or "账号池为空" in raw:
        return "该书源暂未就绪，请联系管理员在后台检查书源配置"
    return "当前书源暂时不可用，请稍后重试"


class SourceRegistry:
    """Manage user-visible book sources while keeping domains, proxies, and accounts strictly hidden."""

    def __init__(
        self,
        db: Database,
        *,
        search: SearchService,
        pool: PoolService,
        library: LibraryService,
    ):
        self._kv = KvRepo(db)
        self._search = search
        self._pool = pool
        self._library = library

    def _load_overrides(self) -> dict[str, dict[str, Any]]:
        raw = self._kv.get(_KV_KEY, {})
        return raw if isinstance(raw, dict) else {}

    def _is_zlib_healthy(self) -> tuple[bool, dict[str, Any]]:
        counts = self._pool.status_counts()
        total = int(counts.get("total", 0))
        with_session = int(counts.get("withSession", 0))
        if total > 0:
            return with_session > 0, counts
        session_file = self._pool._settings.home / ".config" / "zlib" / "session.json"
        return session_file.is_file(), counts

    def list_sources(self, *, include_admin: bool = False) -> list[dict[str, Any]]:
        overrides = self._load_overrides()
        zlib_ok, pool_counts = self._is_zlib_healthy()
        out: list[dict[str, Any]] = []
        for spec in _BUILTIN_SOURCES:
            sid = spec["id"]
            ov = overrides.get(sid) if isinstance(overrides.get(sid), dict) else {}
            enabled = True if not spec["canDisable"] else bool(ov.get("enabled", spec["defaultEnabled"]))
            name = str(ov.get("name") or spec["name"]).strip()[:32] or spec["name"]
            healthy = True if sid == "local" else zlib_ok
            item: dict[str, Any] = {
                "id": sid,
                "name": name,
                "kind": spec["kind"],
                "description": spec["description"],
                "formats": list(spec["formats"]),
                "enabled": enabled,
                "healthy": healthy,
            }
            if include_admin:
                item["canDisable"] = bool(spec["canDisable"])
                if sid == "zlib":
                    item["stats"] = {
                        "total": int(pool_counts.get("total", 0)),
                        "enabled": int(pool_counts.get("enabled", 0)),
                        "withSession": int(pool_counts.get("withSession", 0)),
                    }
            if include_admin or enabled:
                out.append(item)
        return out

    def is_source_enabled(self, source_id: str) -> bool:
        sid = (source_id or "zlib").strip().lower()
        for s in self.list_sources(include_admin=True):
            if s["id"] == sid:
                return bool(s["enabled"])
        return False

    def update_source(
        self,
        source_id: str,
        *,
        enabled: Optional[bool] = None,
        name: Optional[str] = None,
    ) -> dict[str, Any]:
        sid = (source_id or "").strip().lower()
        spec = next((s for s in _BUILTIN_SOURCES if s["id"] == sid), None)
        if spec is None:
            raise HTTPException(404, "未找到该书源")
        overrides = self._load_overrides()
        entry = dict(overrides.get(sid) or {})
        if enabled is not None:
            if not spec["canDisable"] and not enabled:
                raise HTTPException(400, "内置本地书库不支持停用")
            entry["enabled"] = bool(enabled)
        if name is not None:
            clean_name = name.strip()
            if not clean_name or len(clean_name) > 32:
                raise HTTPException(400, "书源名称需为 1–32 字")
            entry["name"] = clean_name
        overrides[sid] = entry
        self._kv.set(_KV_KEY, overrides)
        return {"ok": True, "sources": self.list_sources(include_admin=True)}

    async def search(
        self,
        user_id: str,
        *,
        source: str = "zlib",
        query: str = "",
        ext: str = "",
        lang: str = "",
        page: int = 1,
        limit: int = 20,
    ) -> dict[str, Any]:
        sid = (source or "zlib").strip().lower()
        q = (query or "").strip()
        ext_clean = (ext or "").strip().lower().lstrip(".")

        known = {s["id"]: s for s in self.list_sources(include_admin=True)}
        if sid not in known:
            raise HTTPException(400, "未知书源")
        if not known[sid]["enabled"]:
            raise HTTPException(403, "该书源已被管理员停用，请切换其他书源")
        if not q:
            return {"ok": True, "source": sid, "page": page, "hasMore": False, "items": []}

        if sid == "local":
            res = self._library.list_bookshelf(user_id, query=q, ext=ext_clean, sort="recent")
            items = []
            for b in res.get("books", [])[:limit]:
                items.append({
                    "id": b["id"],
                    "source": "local",
                    "title": b["title"],
                    "author": b["author"],
                    "ext": b["ext"],
                    "year": "",
                    "size": b["size"],
                    "language": "",
                    "cover": b["coverUrl"],
                    "canReadOnline": b["ext"] in SUPPORTED_READER_EXTS,
                    "inLibraryBookId": b["id"],
                    "downloadUrl": b["downloadUrl"],
                })
            return {"ok": True, "source": "local", "page": 1, "hasMore": False, "items": items}

        # Online source: Z-Library (runs through pooled search engine, output strictly sanitized)
        try:
            raw = await self._search.search(
                q,
                page=page,
                count=limit,
                ext=[ext_clean] if ext_clean else None,
            )
        except HTTPException as exc:
            raise HTTPException(exc.status_code, _safe_error_message(str(exc.detail))) from exc
        except Exception as exc:
            raise HTTPException(502, _safe_error_message(str(exc))) from exc

        if not isinstance(raw, dict) or not raw.get("ok"):
            err_raw = str((raw or {}).get("raw") or (raw or {}).get("stderr") or "") if isinstance(raw, dict) else ""
            raise HTTPException(502, _safe_error_message(err_raw))

        books = raw.get("results") or raw.get("books") or []
        if not isinstance(books, list):
            books = []
        refs = [str(b.get("id") or "").strip() for b in books if isinstance(b, dict)]
        in_lib_map = self._library.map_zrefs_to_book_ids(user_id, refs)

        items = []
        for b in books:
            if not isinstance(b, dict):
                continue
            ref = str(b.get("id") or "").strip()
            if not ref:
                continue
            b_ext = str(b.get("extension") or b.get("ext") or "").strip().lower().lstrip(".")
            cover_raw = str(b.get("cover") or "").strip()
            cover_proxy = (
                f"/api/cover?url={urllib.parse.quote(cover_raw, safe='')}"
                if cover_raw.startswith(("http://", "https://"))
                else ""
            )
            authors_raw = b.get("authors")
            if isinstance(authors_raw, list):
                author_str = ", ".join(str(a).strip() for a in authors_raw if str(a).strip())
            else:
                author_str = str(b.get("author") or authors_raw or "").strip()
            items.append({
                "id": ref,
                "source": "zlib",
                "title": str(b.get("title") or "").strip(),
                "author": author_str,
                "ext": b_ext,
                "year": str(b.get("year") or "").strip(),
                "size": b.get("size") or b.get("filesizeString") or b.get("filesize") or "",
                "language": str(b.get("language") or "").strip(),
                "cover": cover_proxy,
                "canReadOnline": b_ext in SUPPORTED_READER_EXTS,
                "inLibraryBookId": in_lib_map.get(ref, ""),
            })
        return {
            "ok": True,
            "source": "zlib",
            "page": page,
            "total": raw.get("total"),
            "hasMore": len(items) >= limit,
            "items": items,
        }
