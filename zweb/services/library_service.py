"""Persistent deduplicated personal cloud library, bookshelf, reading progress, and bookmarks."""

from __future__ import annotations

from contextlib import closing, suppress
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import time
from typing import Any, Optional
import urllib.parse
import uuid

from fastapi import HTTPException
from fastapi.responses import FileResponse

if __package__ == "services":
    from core.config import Settings
    from db.connection import Database
    from services.reader_service import ReaderService
else:
    from ..core.config import Settings
    from ..db.connection import Database
    from .reader_service import ReaderService

SUPPORTED_LIBRARY_EXTS = frozenset({
    "epub", "pdf", "txt", "mobi", "azw3", "kf8", "prc", "fb2",
    "md", "markdown", "html", "htm", "xhtml", "docx", "rtf",
    "djvu", "cbz", "cbr", "chm", "doc",
})
SUPPORTED_READER_EXTS = frozenset({
    "epub", "txt", "pdf",
    "md", "markdown", "html", "htm", "xhtml",
    "fb2", "docx", "rtf", "mobi", "azw3", "prc", "kf8",
})
_MAX_UPLOAD_BYTES = 120 * 1024 * 1024


def _sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class LibraryService:
    """Manage persistent deduplicated books, per-user bookshelves, reading progress, and bookmarks."""

    def __init__(self, settings: Settings, db: Database, reader: ReaderService):
        self._settings = settings
        self._db = db
        self._reader = reader

    @property
    def library_dir(self) -> Path:
        return self._settings.library_dir

    @property
    def covers_dir(self) -> Path:
        return self._settings.library_dir / "covers"

    def _book_file_path(self, book_row: sqlite3.Row | dict[str, Any]) -> Path:
        rel = str(book_row["file_path"] if isinstance(book_row, sqlite3.Row) else book_row["filePath"])
        base = self.library_dir.resolve()
        target = (base / rel).resolve()
        if target.parent != base:
            raise HTTPException(400, "非法书籍文件路径")
        return target

    def _serialize_book(self, row: sqlite3.Row) -> dict[str, Any]:
        bid = str(row["id"])
        cover_path = str(row["cover_path"] or "")
        ext = str(row["ext"] or "").lower()
        custom_title = ""
        if "custom_title" in row.keys() and row["custom_title"]:
            custom_title = str(row["custom_title"]).strip()
        return {
            "id": bid,
            "zRef": str(row["z_ref"] or ""),
            "title": custom_title or str(row["title"]),
            "author": str(row["author"] or ""),
            "ext": ext,
            "size": int(row["size"] or 0),
            "chapterCount": int(row["chapter_count"] or 0),
            "hasCover": bool(cover_path),
            "canReadOnline": ext in SUPPORTED_READER_EXTS,
            "coverUrl": f"/api/library/books/{urllib.parse.quote(bid, safe='')}/cover" if cover_path else "",
            "downloadUrl": f"/api/reader/books/{urllib.parse.quote(bid, safe='')}/file",
            "inlineUrl": f"/api/reader/books/{urllib.parse.quote(bid, safe='')}/file?inline=1",
            "status": str(row["status"]) if "status" in row.keys() else "unread",
            "addedAt": float(row["added_at"]) if "added_at" in row.keys() else float(row["created_at"]),
            "lastReadAt": float(row["last_read_at"]) if "last_read_at" in row.keys() else 0.0,
            "finishedAt": float(row["finished_at"]) if "finished_at" in row.keys() else 0.0,
            "wantToRead": bool(row["want_to_read"]) if ("want_to_read" in row.keys() and row["want_to_read"] is not None) else False,
            "hiddenFromContinue": bool(row["hidden_from_continue"]) if ("hidden_from_continue" in row.keys() and row["hidden_from_continue"] is not None) else False,
            "collectionIds": [],
            "progress": {
                "chapterIdx": int(row["chapter_idx"]) if ("chapter_idx" in row.keys() and row["chapter_idx"] is not None) else 0,
                "chapterTitle": str(row["chapter_title"] or "") if "chapter_title" in row.keys() else "",
                "scrollRatio": float(row["scroll_ratio"] or 0.0) if "scroll_ratio" in row.keys() else 0.0,
                "percent": round(float(row["percent"] or 0.0), 1) if "percent" in row.keys() else 0.0,
                "updatedAt": float(row["prog_updated_at"] or 0.0) if "prog_updated_at" in row.keys() else 0.0,
            },
        }

    def get_book_record(self, book_id: str) -> Optional[sqlite3.Row]:
        with closing(self._db.connect()) as conn:
            return conn.execute("SELECT * FROM library_books WHERE id = ?", (book_id,)).fetchone()

    def ensure_on_shelf(self, user_id: str, book_id: str) -> None:
        """Raise 404 unless book_id is on user_id's own bookshelf (prevents cross-user IDOR)."""
        uid = (user_id or "").strip()
        bid = (book_id or "").strip()
        if not uid or not bid:
            raise HTTPException(404, "书库中未找到该书")
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT 1 FROM user_bookshelf WHERE user_id = ? AND book_id = ?",
                (uid, bid),
            ).fetchone()
        if row is None:
            raise HTTPException(404, "书库中未找到该书")

    def get_book_for_user(self, user_id: str, book_id: str) -> dict[str, Any]:
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT b.*, s.status, s.added_at, s.last_read_at, s.finished_at, "
                "s.want_to_read, s.hidden_from_continue, s.custom_title, "
                "p.chapter_idx, p.chapter_title, p.scroll_ratio, p.percent, p.updated_at AS prog_updated_at "
                "FROM library_books b "
                "JOIN user_bookshelf s ON s.book_id = b.id AND s.user_id = ? "
                "LEFT JOIN reading_progress p ON p.book_id = b.id AND p.user_id = ? "
                "WHERE b.id = ?",
                (user_id, user_id, book_id),
            ).fetchone()
        if row is None:
            raise HTTPException(404, "书库中未找到该书")
        return self._serialize_book(row)

    def map_zrefs_to_book_ids(self, user_id: str, z_refs: list[str]) -> dict[str, str]:
        cleaned = [str(r or "").strip() for r in z_refs if str(r or "").strip()]
        if not cleaned:
            return {}
        placeholders = ",".join("?" for _ in cleaned)
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                f"SELECT b.z_ref, b.id FROM library_books b "
                f"JOIN user_bookshelf s ON s.book_id = b.id AND s.user_id = ? "
                f"WHERE b.z_ref IN ({placeholders})",
                [user_id, *cleaned],
            ).fetchall()
        return {str(r["z_ref"]): str(r["id"]) for r in rows if r["z_ref"]}

    def update_book_meta(
        self,
        user_id: str,
        book_id: str,
        *,
        title: Optional[str] = None,
        want_to_read: Optional[bool] = None,
        hidden_from_continue: Optional[bool] = None,
        status: Optional[str] = None,
    ) -> dict[str, Any]:
        with self._db.transaction() as conn:
            srow = conn.execute(
                "SELECT book_id FROM user_bookshelf WHERE user_id = ? AND book_id = ?",
                (user_id, book_id),
            ).fetchone()
            if srow is None:
                raise HTTPException(404, "书库中未找到该书")
            if title is not None:
                clean_title = title.strip()
                if not clean_title or len(clean_title) > 240:
                    raise HTTPException(400, "书名长度需为 1–240 字")
                # Per-user rename: never mutate the shared, deduplicated library_books row
                conn.execute(
                    "UPDATE user_bookshelf SET custom_title = ? WHERE user_id = ? AND book_id = ?",
                    (clean_title, user_id, book_id),
                )
            if want_to_read is not None:
                conn.execute(
                    "UPDATE user_bookshelf SET want_to_read = ? WHERE user_id = ? AND book_id = ?",
                    (1 if want_to_read else 0, user_id, book_id),
                )
            if hidden_from_continue is not None:
                conn.execute(
                    "UPDATE user_bookshelf SET hidden_from_continue = ? WHERE user_id = ? AND book_id = ?",
                    (1 if hidden_from_continue else 0, user_id, book_id),
                )
            if status is not None:
                st = status.strip().lower()
                if st not in ("unread", "reading", "finished"):
                    raise HTTPException(400, "非法阅读状态")
                fin_ts = time.time() if st == "finished" else 0.0
                conn.execute(
                    "UPDATE user_bookshelf SET status = ?, finished_at = ? WHERE user_id = ? AND book_id = ?",
                    (st, fin_ts, user_id, book_id),
                )
        return {"ok": True, "book": self.get_book_for_user(user_id, book_id)}

    def find_by_zref(self, z_ref: str) -> Optional[dict[str, Any]]:
        cleaned = (z_ref or "").strip()
        if not cleaned:
            return None
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT * FROM library_books WHERE z_ref = ? ORDER BY created_at DESC LIMIT 1",
                (cleaned,),
            ).fetchone()
        if row is None:
            return None
        path = self._book_file_path(row)
        if not path.is_file():
            return None
        return self._serialize_book(row)

    def add_to_bookshelf(self, user_id: str, book_id: str) -> None:
        now = time.time()
        with self._db.transaction() as conn:
            exists = conn.execute("SELECT 1 FROM library_books WHERE id = ?", (book_id,)).fetchone()
            if exists is None:
                raise HTTPException(404, "书库中未找到该书")
            conn.execute(
                "INSERT INTO user_bookshelf (user_id, book_id, status, added_at, last_read_at) "
                "VALUES (?, ?, 'unread', ?, 0) "
                "ON CONFLICT (user_id, book_id) DO NOTHING",
                (user_id, book_id, now),
            )

    def ingest_file(
        self,
        src_path: Path,
        *,
        user_id: str,
        title: str = "",
        author: str = "",
        z_ref: str = "",
        fallback_title: str = "",
        move: bool = False,
    ) -> dict[str, Any]:
        if not src_path.is_file():
            raise HTTPException(404, "源文件不存在")
        ext = src_path.suffix.lstrip(".").lower()
        if ext not in SUPPORTED_LIBRARY_EXTS:
            raise HTTPException(
                400,
                f"不支持的文件格式 .{ext or '未知'}，支持 EPUB / PDF / MOBI / AZW3 / TXT / FB2 / DOCX / MD / HTML / RTF / DJVU 等电子书格式",
            )
        size = src_path.stat().st_size
        if size <= 0:
            raise HTTPException(400, "文件为空")
        if size > _MAX_UPLOAD_BYTES:
            raise HTTPException(413, "文件体积超出 120 MB 上限")

        self.library_dir.mkdir(parents=True, exist_ok=True)
        self.covers_dir.mkdir(parents=True, exist_ok=True)
        digest = _sha256_path(src_path)

        with closing(self._db.connect()) as conn:
            existing = conn.execute("SELECT * FROM library_books WHERE sha256 = ?", (digest,)).fetchone()
        if existing is not None and self._book_file_path(existing).is_file():
            bid = str(existing["id"])
            try:
                if z_ref and not str(existing["z_ref"] or ""):
                    with self._db.transaction() as conn:
                        conn.execute("UPDATE library_books SET z_ref = ? WHERE id = ?", (z_ref.strip(), bid))
                self.add_to_bookshelf(user_id, bid)
                if move:
                    with suppress(OSError):
                        src_path.unlink()
                return self.get_book_for_user(user_id, bid)
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                existing = None

        if existing is not None:
            # Existing DB record whose physical file is missing on disk: repair in place without violating sha256 UNIQUE
            info = self._reader.inspect_book(src_path, ext)
            bid = str(existing["id"])
            rel_name = f"{bid}.{ext}"
            dst_path = self.library_dir / rel_name
            old_cover_rel = str(existing["cover_path"] or "")
            cover_rel = old_cover_rel if (old_cover_rel and (self.covers_dir / old_cover_rel).is_file()) else ""
            cover_file: Optional[Path] = None
            try:
                if move:
                    shutil.move(str(src_path), str(dst_path))
                else:
                    shutil.copyfile(str(src_path), str(dst_path))

                if info.get("coverBytes"):
                    cext = info.get("coverExt") or "jpg"
                    cover_rel = f"{bid}.{cext}"
                    cover_file = self.covers_dir / cover_rel
                    cover_file.write_bytes(info["coverBytes"])

                now = time.time()
                meta_str = json.dumps({"encoding": info.get("encoding") or ""}, separators=(",", ":"))
                with self._db.transaction() as conn:
                    still = conn.execute("SELECT 1 FROM library_books WHERE id = ?", (bid,)).fetchone()
                    if still is not None:
                        conn.execute(
                            "UPDATE library_books SET ext = ?, size = ?, file_path = ?, cover_path = ?, "
                            "chapter_count = ?, meta_json = ?, "
                            "z_ref = CASE WHEN z_ref = '' THEN ? ELSE z_ref END WHERE id = ?",
                            (
                                ext, size, rel_name, cover_rel,
                                int(info.get("chapterCount") or 1), meta_str,
                                (z_ref or "").strip(), bid,
                            ),
                        )
                        conn.execute(
                            "INSERT INTO user_bookshelf (user_id, book_id, status, added_at, last_read_at) "
                            "VALUES (?, ?, 'unread', ?, 0) "
                            "ON CONFLICT (user_id, book_id) DO NOTHING",
                            (user_id, bid, now),
                        )
                        return self.get_book_for_user(user_id, bid)
                with suppress(OSError):
                    dst_path.unlink()
                if cover_file is not None:
                    with suppress(OSError):
                        cover_file.unlink()
            except Exception:
                with suppress(OSError):
                    dst_path.unlink()
                if cover_file is not None:
                    with suppress(OSError):
                        cover_file.unlink()
                raise

        info = self._reader.inspect_book(src_path, ext)
        bid = "b" + uuid.uuid4().hex[:12]
        rel_name = f"{bid}.{ext}"
        dst_path = self.library_dir / rel_name
        cover_rel = ""
        cover_file: Optional[Path] = None

        try:
            if move:
                shutil.move(str(src_path), str(dst_path))
            else:
                shutil.copyfile(str(src_path), str(dst_path))

            if info.get("coverBytes"):
                cext = info.get("coverExt") or "jpg"
                cover_rel = f"{bid}.{cext}"
                cover_file = self.covers_dir / cover_rel
                cover_file.write_bytes(info["coverBytes"])

            final_title = (
                (title or "").strip()
                or (info.get("title") or "").strip()
                or (fallback_title or "").strip()
                or src_path.stem
            )
            final_author = (author or "").strip() or (info.get("author") or "").strip()
            now = time.time()
            meta_str = json.dumps({"encoding": info.get("encoding") or ""}, separators=(",", ":"))

            with self._db.transaction() as conn:
                conn.execute(
                    "INSERT INTO library_books "
                    "(id, sha256, z_ref, title, author, ext, size, file_path, cover_path, chapter_count, meta_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        bid, digest, (z_ref or "").strip(), final_title[:240], final_author[:160],
                        ext, size, rel_name, cover_rel, int(info.get("chapterCount") or 1), meta_str, now,
                    ),
                )
                conn.execute(
                    "INSERT INTO user_bookshelf (user_id, book_id, status, added_at, last_read_at) "
                    "VALUES (?, ?, 'unread', ?, 0)",
                    (user_id, bid, now),
                )
            return self.get_book_for_user(user_id, bid)
        except sqlite3.IntegrityError:
            with suppress(OSError):
                dst_path.unlink()
            if cover_file is not None:
                with suppress(OSError):
                    cover_file.unlink()
            with closing(self._db.connect()) as conn:
                winner = conn.execute("SELECT id FROM library_books WHERE sha256 = ?", (digest,)).fetchone()
            if winner is None:
                raise
            win_id = str(winner["id"])
            self.add_to_bookshelf(user_id, win_id)
            return self.get_book_for_user(user_id, win_id)
        except Exception:
            with suppress(OSError):
                dst_path.unlink()
            if cover_file is not None:
                with suppress(OSError):
                    cover_file.unlink()
            raise

    def upload_bytes(self, user_id: str, filename: str, data: bytes) -> dict[str, Any]:
        if not data:
            raise HTTPException(400, "上传文件为空")
        if len(data) > _MAX_UPLOAD_BYTES:
            raise HTTPException(413, "上传文件超过 120 MB 上限")
        clean_name = Path(filename or "").name
        ext = Path(clean_name).suffix.lstrip(".").lower()
        if ext not in SUPPORTED_LIBRARY_EXTS:
            raise HTTPException(
                400,
                f"不支持的文件格式 .{ext or '未知'}，支持 EPUB / PDF / MOBI / AZW3 / TXT / FB2 / DOCX / MD / HTML / RTF / DJVU 等电子书格式",
            )
        self.library_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.library_dir / f".upload_{uuid.uuid4().hex[:10]}.{ext}"
        try:
            tmp.write_bytes(data)
            meta_title_exts = ("epub", "fb2", "mobi", "azw3", "prc", "kf8", "docx")
            return self.ingest_file(
                tmp,
                user_id=user_id,
                title="" if ext in meta_title_exts else Path(clean_name).stem,
                fallback_title=Path(clean_name).stem,
                move=True,
            )
        finally:
            if tmp.exists():
                with suppress(OSError):
                    tmp.unlink()

    def import_local_cache(self, user_id: str, filename: str = "") -> dict[str, Any]:
        local_dir = self._settings.local_download_dir
        if not local_dir.exists():
            return {"ok": True, "imported": [], "skipped": 0}
        candidates: list[Path] = []
        if filename:
            clean = Path(filename).name
            p = (local_dir / clean).resolve()
            if p.parent == local_dir.resolve() and p.is_file():
                candidates.append(p)
            else:
                raise HTTPException(404, "未找到该本地缓存文件")
        else:
            for p in sorted(local_dir.iterdir(), key=lambda x: x.stat().st_mtime if x.is_file() else 0, reverse=True):
                if p.is_file() and not p.is_symlink() and not p.name.startswith(".tmp_"):
                    if p.suffix.lstrip(".").lower() in SUPPORTED_LIBRARY_EXTS:
                        candidates.append(p)

        imported: list[dict[str, Any]] = []
        skipped = 0
        for p in candidates:
            try:
                imported.append(self.ingest_file(p, user_id=user_id, title=p.stem, move=False))
            except Exception:
                skipped += 1
        return {"ok": True, "imported": imported, "count": len(imported), "skipped": skipped}

    def list_collections(self, user_id: str) -> list[dict[str, Any]]:
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT c.id, c.name, c.sort_order, c.created_at, COUNT(cb.book_id) AS book_count "
                "FROM user_collections c "
                "LEFT JOIN collection_books cb ON cb.collection_id = c.id "
                "WHERE c.user_id = ? "
                "GROUP BY c.id "
                "ORDER BY c.sort_order ASC, c.created_at ASC",
                (user_id,),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "name": str(r["name"]),
                "sortOrder": int(r["sort_order"] or 0),
                "bookCount": int(r["book_count"] or 0),
                "createdAt": float(r["created_at"]),
            }
            for r in rows
        ]

    def create_collection(self, user_id: str, name: str) -> dict[str, Any]:
        clean = (name or "").strip()
        if not clean or len(clean) > 40:
            raise HTTPException(400, "书单名称需为 1–40 字")
        cid = "col" + uuid.uuid4().hex[:10]
        now = time.time()
        try:
            with self._db.transaction() as conn:
                row = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_pos FROM user_collections WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                sort_order = int(row["next_pos"] if row is not None else 0)
                conn.execute(
                    "INSERT INTO user_collections (id, user_id, name, sort_order, created_at) VALUES (?, ?, ?, ?, ?)",
                    (cid, user_id, clean, sort_order, now),
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "已有同名书单") from exc
        return {
            "ok": True,
            "collection": {"id": cid, "name": clean, "sortOrder": sort_order, "bookCount": 0, "createdAt": now},
        }

    def rename_collection(self, user_id: str, collection_id: str, name: str) -> dict[str, Any]:
        clean = (name or "").strip()
        if not clean or len(clean) > 40:
            raise HTTPException(400, "书单名称需为 1–40 字")
        try:
            with self._db.transaction() as conn:
                row = conn.execute(
                    "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                    (collection_id, user_id),
                ).fetchone()
                if row is None:
                    raise HTTPException(404, "书单不存在")
                conn.execute(
                    "UPDATE user_collections SET name = ? WHERE id = ? AND user_id = ?",
                    (clean, collection_id, user_id),
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "已有同名书单") from exc
        cols = self.list_collections(user_id)
        updated = next((c for c in cols if c["id"] == collection_id), {"id": collection_id, "name": clean})
        return {"ok": True, "collection": updated}

    def reorder_collections(self, user_id: str, collection_ids: list[str]) -> dict[str, Any]:
        ordered_in = [str(cid or "").strip() for cid in collection_ids if str(cid or "").strip()]
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT id FROM user_collections WHERE user_id = ? ORDER BY sort_order ASC, created_at ASC",
                (user_id,),
            ).fetchall()
            existing = [str(r["id"]) for r in rows]
            seen = set()
            final_order = []
            for cid in ordered_in:
                if cid in existing and cid not in seen:
                    final_order.append(cid)
                    seen.add(cid)
            for cid in existing:
                if cid not in seen:
                    final_order.append(cid)
            for idx, cid in enumerate(final_order):
                conn.execute(
                    "UPDATE user_collections SET sort_order = ? WHERE id = ? AND user_id = ?",
                    (idx, cid, user_id),
                )
        return {"ok": True, "collections": self.list_collections(user_id)}

    def delete_collection(self, user_id: str, collection_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                (collection_id, user_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "书单不存在")
            conn.execute("DELETE FROM collection_books WHERE collection_id = ?", (collection_id,))
            conn.execute("DELETE FROM user_collections WHERE id = ?", (collection_id,))
        return {"ok": True, "deleted": collection_id}

    def add_book_to_collection(self, user_id: str, collection_id: str, book_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            crow = conn.execute(
                "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                (collection_id, user_id),
            ).fetchone()
            if crow is None:
                raise HTTPException(404, "书单不存在")
            brow = conn.execute(
                "SELECT book_id FROM user_bookshelf WHERE user_id = ? AND book_id = ?",
                (user_id, book_id),
            ).fetchone()
            if brow is None:
                raise HTTPException(404, "书库中未找到该书")
            prow = conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos FROM collection_books WHERE collection_id = ?",
                (collection_id,),
            ).fetchone()
            next_pos = int(prow["next_pos"] if prow is not None else 0)
            conn.execute(
                "INSERT INTO collection_books (collection_id, book_id, position, added_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (collection_id, book_id) DO NOTHING",
                (collection_id, book_id, next_pos, time.time()),
            )
        return {"ok": True, "collectionId": collection_id, "bookId": book_id}

    def remove_book_from_collection(self, user_id: str, collection_id: str, book_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            crow = conn.execute(
                "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                (collection_id, user_id),
            ).fetchone()
            if crow is None:
                raise HTTPException(404, "书单不存在")
            conn.execute(
                "DELETE FROM collection_books WHERE collection_id = ? AND book_id = ?",
                (collection_id, book_id),
            )
        return {"ok": True, "collectionId": collection_id, "bookId": book_id}

    def reorder_collection_books(self, user_id: str, collection_id: str, book_ids: list[str]) -> dict[str, Any]:
        ordered_in = [str(bid or "").strip() for bid in book_ids if str(bid or "").strip()]
        with self._db.transaction() as conn:
            crow = conn.execute(
                "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                (collection_id, user_id),
            ).fetchone()
            if crow is None:
                raise HTTPException(404, "书单不存在")
            rows = conn.execute(
                "SELECT book_id FROM collection_books WHERE collection_id = ? ORDER BY position ASC, added_at ASC",
                (collection_id,),
            ).fetchall()
            existing = [str(r["book_id"]) for r in rows]
            seen = set()
            final_order = []
            for bid in ordered_in:
                if bid in existing and bid not in seen:
                    final_order.append(bid)
                    seen.add(bid)
            for bid in existing:
                if bid not in seen:
                    final_order.append(bid)
            for idx, bid in enumerate(final_order):
                conn.execute(
                    "UPDATE collection_books SET position = ? WHERE collection_id = ? AND book_id = ?",
                    (idx, collection_id, bid),
                )
        return {"ok": True, "collectionId": collection_id, "order": final_order}

    def reorder_bookshelf(self, user_id: str, book_ids: list[str]) -> dict[str, Any]:
        ordered_in = [str(bid or "").strip() for bid in book_ids if str(bid or "").strip()]
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT book_id FROM user_bookshelf WHERE user_id = ? ORDER BY manual_order ASC, added_at DESC",
                (user_id,),
            ).fetchall()
            existing = [str(r["book_id"]) for r in rows]
            seen = set()
            final_order = []
            for bid in ordered_in:
                if bid in existing and bid not in seen:
                    final_order.append(bid)
                    seen.add(bid)
            for bid in existing:
                if bid not in seen:
                    final_order.append(bid)
            for idx, bid in enumerate(final_order):
                conn.execute(
                    "UPDATE user_bookshelf SET manual_order = ? WHERE user_id = ? AND book_id = ?",
                    (idx + 1, user_id, bid),
                )
        return {"ok": True, "order": final_order}

    def batch_update_books(
        self,
        user_id: str,
        book_ids: list[str],
        action: str,
        collection_id: str = "",
    ) -> dict[str, Any]:
        clean_ids = list(dict.fromkeys(str(bid or "").strip() for bid in book_ids if str(bid or "").strip()))
        if not clean_ids:
            raise HTTPException(400, "请先选择至少一本图书")
        if len(clean_ids) > 500:
            raise HTTPException(400, "单次批量操作最多支持 500 本图书")
        act = (action or "").strip().lower()
        cid = (collection_id or "").strip()
        if act in ("add_collection", "remove_collection") and not cid:
            raise HTTPException(400, "请指定目标藏书书单")
        if act not in (
            "add_collection", "remove_collection", "mark_finished", "mark_reading",
            "add_want", "remove_want", "delete",
        ):
            raise HTTPException(400, f"不支持的批量操作: {action}")

        if act == "delete":
            placeholders = ",".join("?" for _ in clean_ids)
            orphans_to_unlink: list[tuple[str, str]] = []
            with self._db.transaction() as conn:
                owned_rows = conn.execute(
                    f"SELECT book_id FROM user_bookshelf WHERE user_id = ? AND book_id IN ({placeholders})",
                    [user_id, *clean_ids],
                ).fetchall()
                owned = [str(r["book_id"]) for r in owned_rows]
                if not owned:
                    return {"ok": True, "action": act, "affected": 0}
                owned_ph = ",".join("?" for _ in owned)
                cur = conn.execute(
                    f"DELETE FROM user_bookshelf WHERE user_id = ? AND book_id IN ({owned_ph})",
                    [user_id, *owned],
                )
                removed = int(cur.rowcount or 0)
                conn.execute(f"DELETE FROM reading_progress WHERE user_id = ? AND book_id IN ({owned_ph})", [user_id, *owned])
                conn.execute(f"DELETE FROM reading_bookmarks WHERE user_id = ? AND book_id IN ({owned_ph})", [user_id, *owned])
                conn.execute(f"DELETE FROM reading_annotations WHERE user_id = ? AND book_id IN ({owned_ph})", [user_id, *owned])
                conn.execute(
                    f"DELETE FROM collection_books WHERE book_id IN ({owned_ph}) AND collection_id IN "
                    "(SELECT id FROM user_collections WHERE user_id = ?)",
                    [*owned, user_id],
                )
                for bid in owned:
                    remaining = conn.execute(
                        "SELECT COUNT(*) FROM user_bookshelf WHERE book_id = ?", (bid,)
                    ).fetchone()[0]
                    if int(remaining) == 0:
                        orow = conn.execute(
                            "SELECT file_path, cover_path FROM library_books WHERE id = ?", (bid,)
                        ).fetchone()
                        conn.execute("DELETE FROM library_books WHERE id = ?", (bid,))
                        if orow is not None:
                            orphans_to_unlink.append((str(orow["file_path"] or ""), str(orow["cover_path"] or "")))
            for fp, cp in orphans_to_unlink:
                if fp:
                    with suppress(Exception):
                        f = (self.library_dir / fp).resolve()
                        if f.parent == self.library_dir.resolve() and f.is_file():
                            f.unlink()
                if cp:
                    with suppress(Exception):
                        c = (self.covers_dir / cp).resolve()
                        if c.parent == self.covers_dir.resolve() and c.is_file():
                            c.unlink()
            return {"ok": True, "action": act, "affected": removed}

        now = time.time()
        affected = 0
        with self._db.transaction() as conn:
            placeholders = ",".join("?" for _ in clean_ids)
            owned_rows = conn.execute(
                f"SELECT book_id FROM user_bookshelf WHERE user_id = ? AND book_id IN ({placeholders})",
                [user_id, *clean_ids],
            ).fetchall()
            owned = [str(r["book_id"]) for r in owned_rows]
            if not owned:
                return {"ok": True, "action": act, "affected": 0}
            owned_ph = ",".join("?" for _ in owned)

            if act == "add_collection":
                crow = conn.execute(
                    "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                    (cid, user_id),
                ).fetchone()
                if crow is None:
                    raise HTTPException(404, "书单不存在")
                prow = conn.execute(
                    "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos FROM collection_books WHERE collection_id = ?",
                    (cid,),
                ).fetchone()
                pos = int(prow["next_pos"] if prow is not None else 0)
                for bid in owned:
                    cur = conn.execute(
                        "INSERT INTO collection_books (collection_id, book_id, position, added_at) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT (collection_id, book_id) DO NOTHING",
                        (cid, bid, pos, now),
                    )
                    if cur.rowcount:
                        pos += 1
                        affected += 1
            elif act == "remove_collection":
                crow = conn.execute(
                    "SELECT id FROM user_collections WHERE id = ? AND user_id = ?",
                    (cid, user_id),
                ).fetchone()
                if crow is None:
                    raise HTTPException(404, "书单不存在")
                cur = conn.execute(
                    f"DELETE FROM collection_books WHERE collection_id = ? AND book_id IN ({owned_ph})",
                    [cid, *owned],
                )
                affected = int(cur.rowcount or 0)
            elif act == "mark_finished":
                cur = conn.execute(
                    f"UPDATE user_bookshelf SET status = 'finished', finished_at = CASE WHEN finished_at > 0 THEN finished_at ELSE ? END "
                    f"WHERE user_id = ? AND book_id IN ({owned_ph})",
                    [now, user_id, *owned],
                )
                affected = int(cur.rowcount or 0)
            elif act == "mark_reading":
                cur = conn.execute(
                    f"UPDATE user_bookshelf SET status = 'reading', finished_at = 0 "
                    f"WHERE user_id = ? AND book_id IN ({owned_ph})",
                    [user_id, *owned],
                )
                affected = int(cur.rowcount or 0)
            elif act == "add_want":
                cur = conn.execute(
                    f"UPDATE user_bookshelf SET want_to_read = 1 WHERE user_id = ? AND book_id IN ({owned_ph})",
                    [user_id, *owned],
                )
                affected = int(cur.rowcount or 0)
            elif act == "remove_want":
                cur = conn.execute(
                    f"UPDATE user_bookshelf SET want_to_read = 0 WHERE user_id = ? AND book_id IN ({owned_ph})",
                    [user_id, *owned],
                )
                affected = int(cur.rowcount or 0)
        return {"ok": True, "action": act, "affected": affected}

    def list_bookshelf(
        self,
        user_id: str,
        *,
        status: str = "",
        ext: str = "",
        query: str = "",
        collection_id: str = "",
        sort: str = "recent",
        include_importable: bool = False,
    ) -> dict[str, Any]:
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT b.*, s.status, s.added_at, s.last_read_at, s.finished_at, "
                "s.want_to_read, s.hidden_from_continue, s.manual_order, s.custom_title, "
                "p.chapter_idx, p.chapter_title, p.scroll_ratio, p.percent, p.updated_at AS prog_updated_at "
                "FROM user_bookshelf s "
                "JOIN library_books b ON b.id = s.book_id "
                "LEFT JOIN reading_progress p ON p.book_id = b.id AND p.user_id = s.user_id "
                "WHERE s.user_id = ? "
                "ORDER BY CASE WHEN s.last_read_at > 0 THEN s.last_read_at ELSE s.added_at END DESC",
                (user_id,),
            ).fetchall()
            cb_rows = conn.execute(
                "SELECT cb.collection_id, cb.book_id, cb.position, cb.added_at AS col_added_at "
                "FROM collection_books cb "
                "JOIN user_collections c ON c.id = cb.collection_id "
                "WHERE c.user_id = ? "
                "ORDER BY cb.position ASC, cb.added_at ASC",
                (user_id,),
            ).fetchall()

        book_col_map: dict[str, list[str]] = {}
        col_pos_map: dict[str, tuple[int, float]] = {}
        col_clean = (collection_id or "").strip()
        for r in cb_rows:
            bid_s = str(r["book_id"])
            cid_s = str(r["collection_id"])
            book_col_map.setdefault(bid_s, []).append(cid_s)
            if col_clean and cid_s == col_clean:
                col_pos_map[bid_s] = (int(r["position"] or 0), float(r["col_added_at"] or 0.0))

        all_books = []
        for r in rows:
            item = self._serialize_book(r)
            item["collectionIds"] = book_col_map.get(item["id"], [])
            item["manualOrder"] = int(r["manual_order"] or 0)
            all_books.append(item)

        counts = {
            "all": len(all_books),
            "reading": sum(1 for b in all_books if b["status"] == "reading"),
            "unread": sum(1 for b in all_books if b["status"] == "unread"),
            "finished": sum(1 for b in all_books if b["status"] == "finished"),
            "want": sum(1 for b in all_books if b.get("wantToRead")),
            "ebooks": sum(1 for b in all_books if b["ext"] != "pdf"),
            "epub": sum(1 for b in all_books if b["ext"] == "epub"),
            "txt": sum(1 for b in all_books if b["ext"] == "txt"),
            "pdf": sum(1 for b in all_books if b["ext"] == "pdf"),
        }
        continue_reading = [
            b for b in sorted(all_books, key=lambda x: x["lastReadAt"], reverse=True)
            if b["lastReadAt"] > 0 and not b.get("hiddenFromContinue")
        ][:6]

        filtered = all_books
        if col_clean:
            filtered = [b for b in filtered if col_clean in b["collectionIds"]]
        st_clean = (status or "").strip().lower()
        if st_clean == "want":
            filtered = [b for b in filtered if b.get("wantToRead")]
        elif st_clean in ("unread", "reading", "finished"):
            filtered = [b for b in filtered if b["status"] == st_clean]
        ext_clean = (ext or "").strip().lower()
        if ext_clean == "ebooks":
            filtered = [b for b in filtered if b["ext"] != "pdf"]
        elif ext_clean in SUPPORTED_LIBRARY_EXTS:
            filtered = [b for b in filtered if b["ext"] == ext_clean]
        q_clean = (query or "").strip().lower()
        if q_clean:
            filtered = [
                b for b in filtered
                if q_clean in b["title"].lower() or q_clean in b["author"].lower()
            ]

        sort_key = (sort or "recent").strip().lower()
        if sort_key == "added":
            filtered.sort(key=lambda x: x["addedAt"], reverse=True)
        elif sort_key == "title":
            filtered.sort(key=lambda x: x["title"].lower())
        elif sort_key == "author":
            filtered.sort(key=lambda x: (x["author"] or "zzz").lower())
        elif sort_key == "manual":
            if col_clean:
                filtered.sort(key=lambda x: col_pos_map.get(x["id"], (999999, x["addedAt"])))
            else:
                filtered.sort(
                    key=lambda x: (
                        0 if x["manualOrder"] > 0 else 1,
                        x["manualOrder"],
                        -(x["addedAt"] or 0.0),
                    )
                )
        elif st_clean == "finished":
            filtered.sort(
                key=lambda x: x["finishedAt"] if x["finishedAt"] > 0 else (x["lastReadAt"] if x["lastReadAt"] > 0 else x["addedAt"]),
                reverse=True,
            )
        else:
            filtered.sort(key=lambda x: x["lastReadAt"] if x["lastReadAt"] > 0 else x["addedAt"], reverse=True)

        importable = 0
        if include_importable and self._settings.local_download_dir.exists():
            for p in self._settings.local_download_dir.iterdir():
                if p.is_file() and not p.name.startswith(".tmp_") and p.suffix.lstrip(".").lower() in SUPPORTED_LIBRARY_EXTS:
                    importable += 1

        return {
            "ok": True,
            "continueReading": continue_reading,
            "books": filtered,
            "counts": counts,
            "collections": self.list_collections(user_id),
            "importableCacheCount": importable,
        }

    def remove_from_bookshelf(self, user_id: str, book_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            cur = conn.execute("DELETE FROM user_bookshelf WHERE user_id = ? AND book_id = ?", (user_id, book_id))
            if int(cur.rowcount or 0) == 0:
                raise HTTPException(404, "书库中未找到该书")
            conn.execute("DELETE FROM reading_progress WHERE user_id = ? AND book_id = ?", (user_id, book_id))
            conn.execute("DELETE FROM reading_bookmarks WHERE user_id = ? AND book_id = ?", (user_id, book_id))
            conn.execute("DELETE FROM reading_annotations WHERE user_id = ? AND book_id = ?", (user_id, book_id))
            conn.execute(
                "DELETE FROM collection_books WHERE book_id = ? AND collection_id IN "
                "(SELECT id FROM user_collections WHERE user_id = ?)",
                (book_id, user_id),
            )
            remaining = conn.execute(
                "SELECT COUNT(*) FROM user_bookshelf WHERE book_id = ?", (book_id,)
            ).fetchone()[0]
            orphan_row = None
            if int(remaining) == 0:
                orphan_row = conn.execute("SELECT file_path, cover_path FROM library_books WHERE id = ?", (book_id,)).fetchone()
                conn.execute("DELETE FROM library_books WHERE id = ?", (book_id,))

        if orphan_row is not None:
            with suppress(Exception):
                f = (self.library_dir / str(orphan_row["file_path"])).resolve()
                if f.parent == self.library_dir.resolve() and f.is_file():
                    f.unlink()
            if orphan_row["cover_path"]:
                with suppress(Exception):
                    c = (self.covers_dir / str(orphan_row["cover_path"])).resolve()
                    if c.parent == self.covers_dir.resolve() and c.is_file():
                        c.unlink()
        return {"ok": True, "removed": book_id}

    def serve_cover(self, book_id: str) -> FileResponse:
        row = self.get_book_record(book_id)
        if row is None or not row["cover_path"]:
            raise HTTPException(404, "暂无封面")
        base = self.covers_dir.resolve()
        target = (base / str(row["cover_path"])).resolve()
        if target.parent != base or not target.is_file():
            raise HTTPException(404, "封面不存在")
        return FileResponse(
            str(target),
            headers={
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
            },
        )

    def get_book_path_and_meta(self, book_id: str, user_id: Optional[str] = None) -> tuple[Path, sqlite3.Row]:
        if user_id is not None:
            self.ensure_on_shelf(user_id, book_id)
        row = self.get_book_record(book_id)
        if row is None:
            raise HTTPException(404, "书库中未找到该书")
        path = self._book_file_path(row)
        if not path.is_file():
            raise HTTPException(404, "电子书文件已丢失")
        return path, row

    def save_progress(
        self,
        user_id: str,
        book_id: str,
        *,
        chapter_idx: int,
        chapter_title: str = "",
        scroll_ratio: float = 0.0,
        percent: float = 0.0,
    ) -> dict[str, Any]:
        self.ensure_on_shelf(user_id, book_id)
        row = self.get_book_record(book_id)
        if row is None:
            raise HTTPException(404, "书库中未找到该书")
        ch_idx = max(0, int(chapter_idx))
        ratio = max(0.0, min(1.0, float(scroll_ratio or 0.0)))
        pct = max(0.0, min(100.0, float(percent or 0.0)))
        now = time.time()
        next_status = "finished" if pct >= 98.5 else "reading"
        fin_ts = now if next_status == "finished" else 0.0

        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE user_bookshelf SET status = ?, last_read_at = ?, hidden_from_continue = 0, "
                "finished_at = CASE WHEN ? = 'finished' THEN "
                "CASE WHEN finished_at > 0 THEN finished_at ELSE ? END "
                "ELSE 0 END "
                "WHERE user_id = ? AND book_id = ?",
                (next_status, now, next_status, fin_ts, user_id, book_id),
            )
            if int(cur.rowcount or 0) == 0:
                raise HTTPException(404, "书库中未找到该书")
            conn.execute(
                "INSERT INTO reading_progress (user_id, book_id, chapter_idx, chapter_title, scroll_ratio, percent, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (user_id, book_id) DO UPDATE SET "
                "chapter_idx = excluded.chapter_idx, chapter_title = excluded.chapter_title, "
                "scroll_ratio = excluded.scroll_ratio, percent = excluded.percent, updated_at = excluded.updated_at",
                (user_id, book_id, ch_idx, (chapter_title or "")[:160], ratio, pct, now),
            )
        return {
            "ok": True,
            "status": next_status,
            "progress": {
                "chapterIdx": ch_idx,
                "chapterTitle": (chapter_title or "")[:160],
                "scrollRatio": ratio,
                "percent": round(pct, 1),
                "updatedAt": now,
            },
        }

    def list_bookmarks(self, user_id: str, book_id: str) -> list[dict[str, Any]]:
        self.ensure_on_shelf(user_id, book_id)
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM reading_bookmarks WHERE user_id = ? AND book_id = ? ORDER BY created_at DESC",
                (user_id, book_id),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "chapterIdx": int(r["chapter_idx"]),
                "chapterTitle": str(r["chapter_title"]),
                "scrollRatio": float(r["scroll_ratio"]),
                "excerpt": str(r["excerpt"]),
                "note": str(r["note"]),
                "createdAt": float(r["created_at"]),
            }
            for r in rows
        ]

    def add_bookmark(
        self,
        user_id: str,
        book_id: str,
        *,
        chapter_idx: int,
        chapter_title: str = "",
        scroll_ratio: float = 0.0,
        excerpt: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        self.ensure_on_shelf(user_id, book_id)
        if self.get_book_record(book_id) is None:
            raise HTTPException(404, "书库中未找到该书")
        bm_id = "bm" + uuid.uuid4().hex[:12]
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO reading_bookmarks "
                "(id, user_id, book_id, chapter_idx, chapter_title, scroll_ratio, excerpt, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    bm_id, user_id, book_id, max(0, int(chapter_idx)),
                    (chapter_title or "")[:160], max(0.0, min(1.0, float(scroll_ratio or 0.0))),
                    (excerpt or "").strip()[:240], (note or "").strip()[:500], now,
                ),
            )
        return {
            "ok": True,
            "bookmark": {
                "id": bm_id,
                "chapterIdx": max(0, int(chapter_idx)),
                "chapterTitle": (chapter_title or "")[:160],
                "scrollRatio": max(0.0, min(1.0, float(scroll_ratio or 0.0))),
                "excerpt": (excerpt or "").strip()[:240],
                "note": (note or "").strip()[:500],
                "createdAt": now,
            },
        }

    def delete_bookmark(self, user_id: str, bookmark_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM reading_bookmarks WHERE id = ? AND user_id = ?", (bookmark_id, user_id))
        return {"ok": True, "deleted": bookmark_id}

    # ---- Highlights & Notes (Annotations) ----

    def list_annotations(self, user_id: str, book_id: str) -> list[dict[str, Any]]:
        self.ensure_on_shelf(user_id, book_id)
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM reading_annotations WHERE user_id = ? AND book_id = ? "
                "ORDER BY chapter_idx ASC, created_at DESC",
                (user_id, book_id),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "chapterIdx": int(r["chapter_idx"]),
                "chapterTitle": str(r["chapter_title"]),
                "quote": str(r["quote"]),
                "prefix": str(r["prefix"]),
                "suffix": str(r["suffix"]),
                "color": str(r["color"]),
                "note": str(r["note"]),
                "createdAt": float(r["created_at"]),
                "updatedAt": float(r["updated_at"]),
            }
            for r in rows
        ]

    def add_annotation(
        self,
        user_id: str,
        book_id: str,
        *,
        chapter_idx: int,
        chapter_title: str = "",
        quote: str,
        prefix: str = "",
        suffix: str = "",
        color: str = "indigo",
        note: str = "",
    ) -> dict[str, Any]:
        self.ensure_on_shelf(user_id, book_id)
        if self.get_book_record(book_id) is None:
            raise HTTPException(404, "书库中未找到该书")
        clean_quote = (quote or "").strip()
        if not clean_quote:
            raise HTTPException(400, "划线内容不能为空")
        clean_color = color if color in ("indigo", "mint", "sky", "rose") else "indigo"
        ann_id = "an" + uuid.uuid4().hex[:12]
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO reading_annotations "
                "(id, user_id, book_id, chapter_idx, chapter_title, quote, prefix, suffix, color, note, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ann_id, user_id, book_id, max(0, int(chapter_idx)),
                    (chapter_title or "")[:160], clean_quote[:600],
                    (prefix or "")[-48:], (suffix or "")[:48],
                    clean_color, (note or "").strip()[:1000], now, now,
                ),
            )
        return {
            "ok": True,
            "annotation": {
                "id": ann_id,
                "chapterIdx": max(0, int(chapter_idx)),
                "chapterTitle": (chapter_title or "")[:160],
                "quote": clean_quote[:600],
                "prefix": (prefix or "")[-48:],
                "suffix": (suffix or "")[:48],
                "color": clean_color,
                "note": (note or "").strip()[:1000],
                "createdAt": now,
                "updatedAt": now,
            },
        }

    def update_annotation(
        self, user_id: str, ann_id: str, *, color: Optional[str] = None, note: Optional[str] = None
    ) -> dict[str, Any]:
        now = time.time()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM reading_annotations WHERE id = ? AND user_id = ?",
                (ann_id, user_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "高亮批注不存在")
            next_color = color if color in ("indigo", "mint", "sky", "rose") else str(row["color"])
            next_note = str(row["note"]) if note is None else str(note).strip()[:1000]
            conn.execute(
                "UPDATE reading_annotations SET color = ?, note = ?, updated_at = ? WHERE id = ?",
                (next_color, next_note, now, ann_id),
            )
        return {"ok": True, "id": ann_id, "color": next_color, "note": next_note, "updatedAt": now}

    def delete_annotation(self, user_id: str, ann_id: str) -> dict[str, Any]:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM reading_annotations WHERE id = ? AND user_id = ?", (ann_id, user_id))
        return {"ok": True, "deleted": ann_id}
