"""Connections to the gateway's local SQLite state."""

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Iterator


_BUSY_TIMEOUT_SECONDS = 5
_LOCK_RETRY_SECONDS = 0.025


def _enable_wal(connection: sqlite3.Connection) -> None:
    deadline = time.monotonic() + _BUSY_TIMEOUT_SECONDS
    while True:
        try:
            mode = connection.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        except sqlite3.OperationalError as exc:
            # A concurrent first opener can hold the lock needed to promote the
            # journal to WAL, and SQLite can return BUSY without calling its handler.
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                raise
            time.sleep(_LOCK_RETRY_SECONDS)
            continue
        if mode != "wal":
            raise sqlite3.OperationalError("Database requires WAL journal mode")
        return


def _create_private_file(path: Path) -> None:
    # SQLite derives POSIX sidecar modes from the database file. On Windows,
    # SQLite files inherit the configured directory's ACL.
    if os.name == "posix":
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return
        os.close(fd)


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path).absolute()
        self._lock = RLock()
        self._writer: sqlite3.Connection | None = None
        self._closed = False

    def _open(self, *, check_same_thread: bool) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("Database is closed")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _create_private_file(self.path)
        connection = sqlite3.connect(
            self.path, timeout=_BUSY_TIMEOUT_SECONDS, isolation_level=None,
            check_same_thread=check_same_thread,
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_SECONDS * 1000}")
            _enable_wal(connection)
            connection.execute("PRAGMA synchronous = NORMAL")
            connection.execute("PRAGMA foreign_keys = ON")
            return connection
        except BaseException:
            connection.close()
            raise

    def connect(self) -> sqlite3.Connection:
        """Open an independent connection that the caller must close."""
        return self._open(check_same_thread=True)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialize writes and commit on success or roll back on error."""
        with self._lock:
            if self._writer is None:
                self._writer = self._open(check_same_thread=False)
            connection = self._writer
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def close(self) -> None:
        """Release the writer owned by this Database."""
        with self._lock:
            if self._writer is not None:
                self._writer.close()
                self._writer = None
            self._closed = True
