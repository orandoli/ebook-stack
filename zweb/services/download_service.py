"""Bounded DownloadWorkerPool with SQLite persistence, cancellation, and safe file serving."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import stat
import time
import urllib.parse
import uuid
from contextlib import closing, suppress
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException
from fastapi.responses import FileResponse

if __package__ == "services":
    from adapters.zlib_cli import parse_json
    from core.config import Settings
    from db.connection import Database
    from db.repositories import JobRepo
else:
    from ..adapters.zlib_cli import parse_json
    from ..core.config import Settings
    from ..db.connection import Database
    from ..db.repositories import JobRepo


_REF_RE = re.compile(r"[0-9A-Za-z:_\-]+")


def _prune_local_files(local_dir: Path, limit: int = 50) -> None:
    if not local_dir.exists():
        return
    entries = []
    for p in local_dir.iterdir():
        try:
            if p.is_symlink() or p.name.startswith(".tmp_"):
                continue
            st = p.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(st.st_mode):
            entries.append((st.st_mtime, p))
    if len(entries) <= limit:
        return
    entries.sort(key=lambda x: x[0], reverse=True)
    for _, old_p in entries[limit:]:
        with suppress(OSError):
            old_p.unlink()


def resolve_safe_file(base_dir: Path, name: str) -> Path:
    if (
        not name
        or "/" in name
        or "\\" in name
        or "\x00" in name
        or name in (".", "..")
        or name.startswith(".tmp_")
        or os.path.basename(name) != name
    ):
        raise HTTPException(400, "invalid filename")
    base_resolved = base_dir.resolve()
    raw_target = base_resolved / name
    if raw_target.is_symlink():
        raise HTTPException(400, "invalid filename")
    target = raw_target.resolve()
    if target.parent != base_resolved or target.name != name:
        raise HTTPException(400, "invalid filename")
    if not target.is_file():
        raise HTTPException(404, "file not found")
    return target


def list_dir_files(base_dir: Path, url_prefix: str) -> list[dict[str, Any]]:
    if not base_dir.exists():
        return []
    entries = []
    for p in base_dir.iterdir():
        try:
            if p.is_symlink() or p.name.startswith(".tmp_"):
                continue
            st = p.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(st.st_mode):
            entries.append((st.st_mtime, st.st_size, p.name))
    entries.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "name": nm,
            "size": sz,
            "mtime": int(mt),
            "url": url_prefix + urllib.parse.quote(nm, safe=""),
        }
        for mt, sz, nm in entries[:60]
    ]


def safe_download_response(base_dir: Path, name: str) -> FileResponse:
    target = resolve_safe_file(base_dir, name)
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or ("ebook" + Path(name).suffix)
    utf8_quoted = urllib.parse.quote(name, safe="")
    cd = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_quoted}'
    return FileResponse(
        str(target),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": cd,
            "Cache-Control": "no-store",
        },
    )


def _pick_downloaded_file(target_dir: Path, reported_path: Optional[str]) -> Optional[Path]:
    if reported_path:
        rp = Path(reported_path)
        for cand in (rp, target_dir / rp.name):
            try:
                if not cand.is_symlink() and cand.is_file() and cand.resolve().parent == target_dir.resolve():
                    return cand.resolve()
            except OSError:
                pass
    if target_dir.exists():
        found = []
        for p in target_dir.iterdir():
            try:
                if p.is_symlink() or p.name.startswith(".tmp_"):
                    continue
                st = p.stat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(st.st_mode):
                found.append((st.st_mtime, p))
        if found:
            found.sort(key=lambda x: x[0], reverse=True)
            return found[0][1].resolve()
    return None


class DownloadWorkerPool:
    """Bounded asyncio.Queue worker pool with SQLite job persistence and cancellation."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        search_service: Any,
        library_service: Any = None,
    ):
        self._settings = settings
        self._db = db
        self._search = search_service
        self._library = library_service
        self._jobs = JobRepo(db)
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task[Any]] = []
        self._running_tasks: dict[str, asyncio.Task[Any]] = {}
        self._move_lock = asyncio.Lock()
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        self._jobs.interrupt_pending()
        self._started = True
        concurrency = max(1, int(self._settings.download_concurrency))
        for idx in range(concurrency):
            task = asyncio.create_task(self._worker_loop(), name=f"zweb-dl-worker-{idx}")
            self._workers.append(task)

    async def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        for task in list(self._running_tasks.values()):
            task.cancel()
        for worker in self._workers:
            worker.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        self._running_tasks.clear()

    def count_jobs(self) -> int:
        with closing(self._db.connect()) as conn:
            row = conn.execute("SELECT COUNT(*) FROM download_jobs").fetchone()
        return int(row[0]) if row else 0

    def list_jobs(self, limit: int = 40) -> list[dict[str, Any]]:
        return self._jobs.list(limit=limit)

    @staticmethod
    def sanitize_user_job(j: dict[str, Any]) -> dict[str, Any]:
        status = str(j.get("status") or "")
        err_msg = ""
        if status == "error":
            low = str(j.get("error") or "").lower()
            if "quota" in low or "limit" in low or "每日" in low:
                err_msg = "当前书源额度紧张，请稍后再试"
            else:
                err_msg = "获取图书失败，请稍后重试"
        return {
            "id": str(j.get("id") or ""),
            "ref": str(j.get("ref") or ""),
            "mode": str(j.get("mode") or "library"),
            "status": status,
            "bookId": str(j.get("bookId") or ""),
            "title": str(j.get("bookTitle") or j.get("name") or ""),
            "name": str(j.get("name") or j.get("bookTitle") or ""),
            "fileName": str(j.get("fileName") or ""),
            "size": j.get("size"),
            "author": str(j.get("bookAuthor") or ""),
            "downloadUrl": str(j.get("downloadUrl") or ""),
            "error": err_msg,
            "createdAt": j.get("createdAt") or 0,
            "endedAt": j.get("endedAt") or 0,
        }

    def list_user_library_jobs(self, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
        uid = (user_id or "").strip()
        if not uid:
            return []
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM download_jobs "
                "WHERE mode IN ('library', 'local') AND json_extract(payload_json, '$.userId') = ? "
                "ORDER BY created_at DESC, id LIMIT ?",
                (uid, max(1, int(limit))),
            ).fetchall()
        return [self.sanitize_user_job(json.loads(r[0])) for r in rows]

    def list_user_jobs(self, user_id: str, limit: int = 40) -> list[dict[str, Any]]:
        uid = (user_id or "").strip()
        if not uid:
            return []
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM download_jobs "
                "WHERE json_extract(payload_json, '$.userId') = ? "
                "ORDER BY created_at DESC, id LIMIT ?",
                (uid, max(1, int(limit))),
            ).fetchall()
        return [self.sanitize_user_job(json.loads(r[0])) for r in rows]

    def list_user_local_files(self, user_id: str) -> list[dict[str, Any]]:
        uid = str(user_id or "")
        return [it for it in self.list_local_files() if self.user_owns_local_file(uid, it["name"])]

    def user_owns_local_file(self, user_id: str, name: str) -> bool:
        uid = (user_id or "").strip()
        if not uid or not name:
            return False
        expected_url = "/api/local-files/" + urllib.parse.quote(name, safe="")
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT payload_json FROM download_jobs "
                "WHERE mode IN ('local', 'both') AND status = 'done' AND download_url = ? "
                "ORDER BY ended_at DESC, created_at DESC, id DESC LIMIT 1",
                (expected_url,),
            ).fetchone()
        if row is None:
            return False
        try:
            payload = json.loads(row[0])
        except Exception:
            return False
        return str(payload.get("userId") or "") == uid

    def submit(
        self,
        ref: str,
        *,
        account: str = "",
        mode: str = "ingest",
        user_id: str = "",
        book_title: str = "",
        book_author: str = "",
    ) -> dict[str, Any]:
        cleaned_ref = (ref or "").strip()
        if not cleaned_ref:
            raise HTTPException(400, "missing id")
        if cleaned_ref.startswith("-") or not _REF_RE.fullmatch(cleaned_ref):
            raise HTTPException(400, "invalid id")
        cleaned_mode = (mode or "ingest").strip().lower()
        if cleaned_mode not in ("ingest", "local", "both", "library"):
            raise HTTPException(400, "invalid download mode")

        self._settings.download_dir.mkdir(parents=True, exist_ok=True)
        if cleaned_mode in ("local", "both", "library"):
            self._settings.local_download_dir.mkdir(parents=True, exist_ok=True)
        if cleaned_mode == "library":
            self._settings.library_dir.mkdir(parents=True, exist_ok=True)

        now = time.time()
        job_id = "j" + uuid.uuid4().hex[:12]
        record = {
            "id": job_id,
            "ref": cleaned_ref,
            "mode": cleaned_mode,
            "status": "queued",
            "account": (account or "").strip(),
            "userId": (user_id or "").strip(),
            "bookTitle": (book_title or "").strip(),
            "bookAuthor": (book_author or "").strip(),
            "createdAt": now,
            "startedAt": now,
        }
        self._jobs.upsert(record)
        self._queue.put_nowait(job_id)
        return {"job": job_id, "mode": cleaned_mode}

    def cancel_job(self, job_id: str, user_id: Optional[str] = None, is_admin: bool = True) -> dict[str, Any]:
        job = self._jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "job not found")
        if not is_admin and str(job.get("userId") or "") != str(user_id or ""):
            raise HTTPException(404, "job not found")
        if job.get("status") in ("done", "error", "cancelled"):
            raise HTTPException(409, f"job already {job.get('status')}")

        job["status"] = "cancelled"
        job["endedAt"] = time.time()
        self._jobs.upsert(job)

        running_task = self._running_tasks.get(job_id)
        if running_task is not None and not running_task.done():
            running_task.cancel()
        return {"ok": True, "job": job_id, "status": "cancelled"}

    async def _worker_loop(self) -> None:
        while True:
            job_id = await self._queue.get()
            try:
                job = self._jobs.get(job_id)
                if job is None or job.get("status") != "queued":
                    continue
                exec_task = asyncio.create_task(self._execute_job(job_id))
                self._running_tasks[job_id] = exec_task
                try:
                    await exec_task
                except asyncio.CancelledError:
                    # Distinguish per-job cancellation vs worker pool shutdown
                    if not self._started:
                        raise
                    current = self._jobs.get(job_id)
                    if current is not None and current.get("status") not in ("done", "error", "cancelled"):
                        current["status"] = "cancelled"
                        current["endedAt"] = time.time()
                        self._jobs.upsert(current)
                finally:
                    self._running_tasks.pop(job_id, None)
            finally:
                self._queue.task_done()

    async def _place_file_uniquely(self, src: Path, dest_dir: Path) -> Path:
        async with self._move_lock:
            dest_dir.mkdir(parents=True, exist_ok=True)
            candidate = dest_dir / src.name
            if candidate.exists():
                stem = src.stem
                suffix = src.suffix
                idx = 2
                while True:
                    candidate = dest_dir / f"{stem}_{idx}{suffix}"
                    if not candidate.exists():
                        break
                    idx += 1
            src.replace(candidate)
            return candidate

    async def _execute_job(self, job_id: str) -> None:
        job = self._jobs.get(job_id)
        if job is None or job.get("status") != "queued":
            return

        ref = str(job["ref"])
        mode = str(job.get("mode") or "ingest")
        prefer = str(job.get("account") or "").strip() or None

        job["status"] = "running"
        job["startedAt"] = time.time()
        self._jobs.upsert(job)

        target_dir = (
            self._settings.local_download_dir
            if mode in ("local", "both", "library")
            else self._settings.download_dir
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        stage_dir = target_dir / f".tmp_{job_id}"
        stage_dir.mkdir(parents=True, exist_ok=True)

        try:
            aid, code, out, err = await self._search.run_pooled(
                ["download", ref, "--json", "--dir", str(stage_dir)],
                timeout=1800,
                prefer=prefer,
                download_dir=stage_dir,
            )

            # Re-check if cancelled while running
            latest = self._jobs.get(job_id)
            if latest is None or latest.get("status") == "cancelled":
                return

            job["account"] = aid or ""
            data = parse_json(out) if code == 0 else None
            if code == 0 and isinstance(data, dict):
                reported = data.get("path")
                staged_file = _pick_downloaded_file(stage_dir, reported)
                if mode == "library":
                    if self._library is None:
                        job.update(status="error", error="云书库服务未初始化", endedAt=time.time())
                    elif staged_file is None:
                        job.update(status="error", error="下载完成但未找到可入库的电子书文件", endedAt=time.time())
                    else:
                        book = await asyncio.to_thread(
                            self._library.ingest_file,
                            staged_file,
                            user_id=str(job.get("userId") or "__local__"),
                            title=str(job.get("bookTitle") or data.get("name") or ""),
                            author=str(job.get("bookAuthor") or ""),
                            z_ref=ref,
                            move=True,
                        )
                        job.update(
                            status="done",
                            bookId=book["id"],
                            name=book["title"],
                            fileName=f"{book['title']}.{book['ext']}",
                            downloadUrl=book["downloadUrl"],
                            ingested=True,
                            size=book["size"],
                            isbn=data.get("isbn"),
                            endedAt=time.time(),
                        )
                else:
                    saved: Optional[Path] = None
                    if staged_file is not None:
                        saved = await self._place_file_uniquely(staged_file, target_dir)

                    fname = saved.name if saved else (Path(reported).name if reported else "")
                    dl_url = ""
                    if fname:
                        prefix = "/api/local-files/" if mode in ("local", "both") else "/api/files/"
                        dl_url = prefix + urllib.parse.quote(fname, safe="")

                    if mode == "both" and saved and saved.is_file():
                        self._settings.download_dir.mkdir(parents=True, exist_ok=True)
                        ingest_dest = self._settings.download_dir / saved.name
                        ingest_tmp = self._settings.download_dir / (".tmp_" + uuid.uuid4().hex[:8] + "_" + saved.name)
                        try:
                            await asyncio.to_thread(shutil.copyfile, str(saved), str(ingest_tmp))
                            ingest_tmp.replace(ingest_dest)
                        finally:
                            if ingest_tmp.exists():
                                with suppress(OSError):
                                    ingest_tmp.unlink()

                    if mode in ("local", "both"):
                        _prune_local_files(self._settings.local_download_dir, limit=50)

                    file_size: Optional[int] = None
                    raw_size = data.get("size")
                    if isinstance(raw_size, int) and not isinstance(raw_size, bool) and raw_size >= 0:
                        file_size = raw_size
                    elif isinstance(raw_size, str) and raw_size.strip().isdigit():
                        file_size = int(raw_size.strip())
                    if file_size is None and saved and saved.is_file():
                        file_size = saved.stat().st_size

                    job.update(
                        status="done",
                        name=data.get("name"),
                        path=str(saved) if saved else reported,
                        fileName=fname,
                        downloadUrl=dl_url,
                        ingested=(mode in ("ingest", "both")),
                        size=file_size,
                        isbn=data.get("isbn"),
                        endedAt=time.time(),
                    )
            else:
                job.update(
                    status="error",
                    error=(err or out)[-1500:],
                    endedAt=time.time(),
                )
            self._jobs.upsert(job)
        except asyncio.CancelledError:
            if self._started:
                current = self._jobs.get(job_id)
                if current is not None and current.get("status") not in ("done", "error", "cancelled"):
                    current["status"] = "cancelled"
                    current["endedAt"] = time.time()
                    self._jobs.upsert(current)
            raise
        except Exception as exc:
            current = self._jobs.get(job_id)
            if current is not None and current.get("status") != "cancelled":
                current.update(status="error", error=str(exc)[-1500:], endedAt=time.time())
                self._jobs.upsert(current)
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)

    # ---- File management helpers for router ----

    def list_ingest_files(self) -> list[dict[str, Any]]:
        return list_dir_files(self._settings.download_dir, "/api/files/")

    def download_ingest_file(self, name: str) -> FileResponse:
        return safe_download_response(self._settings.download_dir, name)

    def list_local_files(self) -> list[dict[str, Any]]:
        return list_dir_files(self._settings.local_download_dir, "/api/local-files/")

    def download_local_file(self, name: str) -> FileResponse:
        return safe_download_response(self._settings.local_download_dir, name)

    def remove_local_file(self, name: str, *, user_id: Optional[str] = None, is_admin: bool = True) -> dict[str, Any]:
        cleaned = (name or "").strip()
        target = resolve_safe_file(self._settings.local_download_dir, cleaned)
        if not is_admin and not self.user_owns_local_file(str(user_id or ""), cleaned):
            raise HTTPException(403, "无权删除该下载文件")
        target.unlink()
        if is_admin:
            return {"ok": True, "files": self.list_local_files()}
        return {"ok": True, "files": self.list_user_local_files(str(user_id or ""))}
