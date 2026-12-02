"""Structured real-time event log for pool replenishment, probing, and maintenance."""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import closing
from typing import Any

if __package__ == "services":
    from db.connection import Database
else:
    from ..db.connection import Database


_VALID_LEVELS = {"info", "ok", "warn", "error"}
_MAX_MEMORY_LOGS = 300
_MAX_DB_LOGS = 500


class PoolEventLogger:
    """Thread-safe ring buffer backed by SQLite `pool_logs` for incremental live streaming."""

    def __init__(self, db: Database):
        self._db = db
        self._lock = threading.Lock()
        self._buf: deque[dict[str, Any]] = deque(maxlen=_MAX_MEMORY_LOGS)
        self._hydrated = False
        self._next_fallback_id = 1

    def _fetch_recent_rows(self) -> list[Any]:
        with closing(self._db.connect()) as conn:
            return conn.execute(
                "SELECT id, ts, level, stage, message FROM pool_logs ORDER BY id DESC LIMIT ?",
                (_MAX_MEMORY_LOGS,),
            ).fetchall()

    def hydrate(self) -> None:
        with self._lock:
            self._buf.clear()
            try:
                rows = self._fetch_recent_rows()
                for row in reversed(rows):
                    self._buf.append({
                        "id": int(row["id"]),
                        "ts": float(row["ts"]),
                        "level": str(row["level"]),
                        "stage": str(row["stage"]),
                        "message": str(row["message"]),
                    })
                if self._buf:
                    self._next_fallback_id = self._buf[-1]["id"] + 1
                self._hydrated = True
            except Exception:
                self._hydrated = False

    def append(self, level: str, stage: str, message: str) -> dict[str, Any]:
        lvl = level if level in _VALID_LEVELS else "info"
        stg = (stage or "pool")[:32]
        msg = (message or "").strip()[:600]
        now = time.time()

        with self._lock:
            entry_id = self._next_fallback_id
            try:
                with self._db.transaction() as conn:
                    cur = conn.execute(
                        "INSERT INTO pool_logs (ts, level, stage, message) VALUES (?, ?, ?, ?)",
                        (now, lvl, stg, msg),
                    )
                    if cur.lastrowid is not None:
                        entry_id = int(cur.lastrowid)
                    conn.execute(
                        "DELETE FROM pool_logs WHERE id NOT IN ("
                        "SELECT id FROM pool_logs ORDER BY id DESC LIMIT ?"
                        ")",
                        (_MAX_DB_LOGS,),
                    )
            except Exception:
                pass
            self._next_fallback_id = max(self._next_fallback_id + 1, entry_id + 1)
            entry = {
                "id": entry_id,
                "ts": now,
                "level": lvl,
                "stage": stg,
                "message": msg,
            }
            self._buf.append(entry)
            return entry

    def info(self, stage: str, message: str) -> dict[str, Any]:
        return self.append("info", stage, message)

    def ok(self, stage: str, message: str) -> dict[str, Any]:
        return self.append("ok", stage, message)

    def warn(self, stage: str, message: str) -> dict[str, Any]:
        return self.append("warn", stage, message)

    def error(self, stage: str, message: str) -> dict[str, Any]:
        return self.append("error", stage, message)

    def list_after(self, after_id: int = 0, limit: int = 120) -> tuple[list[dict[str, Any]], int]:
        lim = max(1, min(int(limit or 120), 300))
        cursor = max(0, int(after_id or 0))
        with self._lock:
            if not self._hydrated and not self._buf:
                try:
                    rows = self._fetch_recent_rows()
                    for row in reversed(rows):
                        self._buf.append({
                            "id": int(row["id"]),
                            "ts": float(row["ts"]),
                            "level": str(row["level"]),
                            "stage": str(row["stage"]),
                            "message": str(row["message"]),
                        })
                    if self._buf:
                        self._next_fallback_id = self._buf[-1]["id"] + 1
                    self._hydrated = True
                except Exception:
                    pass
            items = [e for e in self._buf if e["id"] > cursor]
            if len(items) > lim:
                items = items[-lim:]
            last_id = self._buf[-1]["id"] if self._buf else cursor
            return items, last_id

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()
            try:
                with self._db.transaction() as conn:
                    conn.execute("DELETE FROM pool_logs")
            except Exception:
                pass
