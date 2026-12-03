"""Unified pluggable book source registry with sanitized user-facing search and admin source toggles."""

from __future__ import annotations

from typing import Any, Optional
import urllib.parse

from fastapi import HTTPException

if __package__ == "services":
    from db.connection import Database
    from db.repositories import KvRepo
    from services.library_service import LibraryService, SUPPORTED_LIBRARY_EXTS, SUPPORTED_READER_EXTS
    from services.pool_service import PoolService
    from services.search_service import SearchService
else:
    from ..db.connection import Database
    from ..db.repositories import KvRepo
    from .library_service import LibraryService, SUPPORTED_LIBRARY_EXTS, SUPPORTED_READER_EXTS
    from .pool_service import PoolService
    from .search_service import SearchService

_KV_KEY = "book_sources_v1"

_BUILTIN_SOURCES: tuple[dict[str, Any], ...] = (
    {
        "id": "zlib",
        "publicId": "catalog",
        "name": "Z-Library",
        "publicName": "在线书城",
        "kind": "online",
        "description": "全球中英文电子书主书源，支持一键获取入库",
        "formats": [
            "epub", "pdf", "mobi", "azw3", "kf8", "prc", "txt",
            "fb2", "docx", "rtf", "djvu", "md", "html", "cbz", "cbr", "chm",
        ],
        "defaultEnabled": True,
        "canDisable": True,
    },
    {
        "id": "local",
        "publicId": "local",
        "name": "我的书库",
        "publicName": "我的书库",
        "kind": "local",
        "description": "检索当前云端书架中的全部藏书",
        "formats": sorted(SUPPORTED_LIBRARY_EXTS),
        "defaultEnabled": True,
        "canDisable": False,
    },
)

_SOURCE_ALIASES: dict[str, str] = {
    "zlib": "zlib",
    "catalog": "zlib",
    "local": "local",
}


def _resolve_source_id(raw: str, *, default: str = "zlib") -> str:
    sid = (raw or default).strip().lower()
    return _SOURCE_ALIASES.get(sid, sid)


def _safe_error_message(raw: str) -> str:
    low = (raw or "").lower()
    if "quota" in low or "limit" in low or "每日" in low:
        return "在线检索今日额度紧张，请稍后再试"
    if "timeout" in low or "timed out" in low or "connect" in low or "ssl" in low:
        return "在线检索连接波动，请稍后重试"
    if "auth" in low or "login" in low or "session" in low or "账号池为空" in raw:
        return "在线书城暂未就绪，请稍后再试"
    return "在线检索暂时不可用，请稍后重试"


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

    def list_sources(self, *, include_admin: bool = False, include_local: bool = True) -> list[dict[str, Any]]:
        overrides = self._load_overrides()
        zlib_ok, pool_counts = self._is_zlib_healthy() if include_admin else (True, {})
        out: list[dict[str, Any]] = []
        for spec in _BUILTIN_SOURCES:
            sid = spec["id"]
            if not include_admin and not include_local and sid == "local":
                continue
            ov = overrides.get(sid) if isinstance(overrides.get(sid), dict) else {}
            enabled = True if not spec["canDisable"] else bool(ov.get("enabled", spec["defaultEnabled"]))
            if include_admin:
                name = str(ov.get("name") or spec["name"]).strip()[:32] or spec["name"]
                healthy = True if sid == "local" else zlib_ok
                item: dict[str, Any] = {
                    "id": sid,
                    "name": name,
                    "publicId": spec["publicId"],
                    "publicName": spec["publicName"],
                    "kind": spec["kind"],
                    "description": spec["description"],
                    "formats": list(spec["formats"]),
                    "enabled": enabled,
                    "healthy": healthy,
                    "canDisable": bool(spec["canDisable"]),
                }
                if sid == "zlib":
                    item["stats"] = {
                        "total": int(pool_counts.get("total", 0)),
                        "enabled": int(pool_counts.get("enabled", 0)),
                        "withSession": int(pool_counts.get("withSession", 0)),
                    }
                out.append(item)
            elif enabled:
                # User-facing payload: white-labeled, zero Z-Library branding or health telemetry
                pub_name = str(ov.get("publicName") or spec["publicName"]).strip()[:32] or spec["publicName"]
                out.append({
                    "id": spec["publicId"],
                    "name": pub_name,
                    "kind": spec["kind"],
                    "formats": list(spec["formats"]),
                })
        return out

    def _source_flags(self) -> dict[str, dict[str, Any]]:
        overrides = self._load_overrides()
        flags: dict[str, dict[str, Any]] = {}
        for spec in _BUILTIN_SOURCES:
            sid = spec["id"]
            ov = overrides.get(sid) if isinstance(overrides.get(sid), dict) else {}
            enabled = True if not spec["canDisable"] else bool(ov.get("enabled", spec["defaultEnabled"]))
            flags[sid] = {
                "enabled": enabled,
                "publicId": spec["publicId"],
                "spec": spec,
                "override": ov,
            }
        return flags

    def is_source_enabled(self, source_id: str) -> bool:
        sid = _resolve_source_id(source_id, default="zlib")
        entry = self._source_flags().get(sid)
        return bool(entry and entry["enabled"])

    def update_source(
        self,
        source_id: str,
        *,
        enabled: Optional[bool] = None,
        name: Optional[str] = None,
    ) -> dict[str, Any]:
        sid = _resolve_source_id(source_id, default="")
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
            entry["publicName"] = clean_name
        overrides[sid] = entry
        self._kv.set(_KV_KEY, overrides)
        return {"ok": True, "sources": self.list_sources(include_admin=True)}

    def _search_local_items(self, user_id: str, q: str, ext_clean: str, limit: int) -> list[dict[str, Any]]:
        if not user_id:
            return []
        res = self._library.list_bookshelf(user_id, query=q, ext=ext_clean, sort="recent")
        items: list[dict[str, Any]] = []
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
                "canIngest": True,
                "canReadOnline": b["ext"] in SUPPORTED_READER_EXTS,
                "inLibraryBookId": b["id"],
                "downloadUrl": b["downloadUrl"],
            })
        return items

    async def _search_catalog_items(
        self,
        user_id: str,
        q: str,
        ext_clean: str,
        page: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], Any]:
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
        in_lib_map = self._library.map_zrefs_to_book_ids(user_id, refs) if user_id else {}

        items: list[dict[str, Any]] = []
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
                "source": "catalog",
                "title": str(b.get("title") or "").strip(),
                "author": author_str,
                "ext": b_ext,
                "year": str(b.get("year") or "").strip(),
                "size": b.get("size") or b.get("filesizeString") or b.get("filesize") or "",
                "language": str(b.get("language") or "").strip(),
                "cover": cover_proxy,
                "canIngest": (not b_ext) or (b_ext in SUPPORTED_LIBRARY_EXTS),
                "canReadOnline": b_ext in SUPPORTED_READER_EXTS,
                "inLibraryBookId": in_lib_map.get(ref, ""),
            })
        return items, raw.get("total")

    async def search(
        self,
        user_id: str,
        *,
        source: str = "auto",
        query: str = "",
        ext: str = "",
        lang: str = "",
        page: int = 1,
        limit: int = 20,
    ) -> dict[str, Any]:
        raw_src = (source or "auto").strip().lower()
        q = (query or "").strip()
        ext_clean = (ext or "").strip().lower().lstrip(".")
        known = self._source_flags()

        # Unified Apple Books search: merges user's local library + enabled online catalog seamlessly
        if raw_src == "auto":
            if not q:
                return {"ok": True, "source": "auto", "page": page, "hasMore": False, "items": []}
            all_local = self._search_local_items(user_id, q, ext_clean, limit)
            local_items = all_local if page == 1 else []
            local_ids = {it["inLibraryBookId"] for it in all_local if it.get("inLibraryBookId")}

            if not known.get("zlib", {}).get("enabled", False):
                return {
                    "ok": True,
                    "source": "auto",
                    "page": page,
                    "hasMore": False,
                    "items": local_items,
                }

            online_items: list[dict[str, Any]] = []
            total = None
            online_err: Optional[HTTPException] = None
            try:
                online_items, total = await self._search_catalog_items(user_id, q, ext_clean, page, limit)
            except HTTPException as exc:
                online_err = exc

            if online_err is not None and not local_items:
                raise online_err

            deduped_online = [
                it for it in online_items
                if not (it.get("inLibraryBookId") and it["inLibraryBookId"] in local_ids)
            ]
            merged = local_items + deduped_online
            return {
                "ok": True,
                "source": "auto",
                "page": page,
                "total": total,
                "hasMore": len(online_items) >= limit,
                "items": merged,
            }

        sid = _resolve_source_id(raw_src, default="zlib")
        if sid not in known:
            raise HTTPException(400, "未知书源")
        if not known[sid]["enabled"]:
            raise HTTPException(403, "该书源已被管理员停用")
        if not q:
            return {"ok": True, "source": known[sid]["publicId"], "page": page, "hasMore": False, "items": []}

        if sid == "local":
            items = self._search_local_items(user_id, q, ext_clean, limit)
            return {"ok": True, "source": "local", "page": 1, "hasMore": False, "items": items}

        items, total = await self._search_catalog_items(user_id, q, ext_clean, page, limit)
        return {
            "ok": True,
            "source": "catalog",
            "page": page,
            "total": total,
            "hasMore": len(items) >= limit,
            "items": items,
        }
