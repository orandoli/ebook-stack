"""SQLite projections with lossless JSON representation of repository records."""

import json
import math
import sqlite3
import time
from contextlib import closing
from typing import Callable, ClassVar
from urllib.parse import urlsplit

from .connection import Database


def _dump(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("expected text")
    value.encode("utf-8")
    return value


def _identity(value: object) -> str:
    value = _text(value)
    if not value.strip() or "\0" in value:
        raise ValueError("expected nonempty identity")
    return value


def _integer(value: object) -> int:
    if type(value) not in (int, str):
        raise ValueError("expected integer")
    try:
        number = int(value)
    except ValueError:
        raise ValueError("expected integer") from None
    if not -(2**63) <= number < 2**63:
        raise ValueError("integer exceeds SQLite range")
    return number


def _id_text(value: object) -> str:
    return str(value) if type(value) is int else _identity(value)


def _flag(value: object) -> int:
    if type(value) not in (bool, int) or value not in (0, 1):
        raise ValueError("expected boolean")
    return int(value)


def _number(value: object) -> float:
    if type(value) not in (int, float, str):
        raise ValueError("expected timestamp")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise ValueError("expected timestamp") from None
    if not math.isfinite(number):
        raise ValueError("expected finite timestamp")
    return number


def _parse_authority(value: object) -> tuple[str, str, int | None]:
    value = _identity(value).strip()
    if any(char.isspace() for char in value):
        raise ValueError("invalid host identity")
    try:
        parsed = urlsplit(value if "://" in value else "//" + value)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ValueError("invalid host identity") from None
    if parsed.scheme not in ("", "http", "https") or parsed.username is not None:
        raise ValueError("invalid host identity")
    if not host or not host.rstrip("."):
        raise ValueError("invalid host identity")
    return parsed.netloc, host, port


def _host(value: object) -> str:
    _, host, port = _parse_authority(value)
    host = host.rstrip(".")
    if ":" in host:
        host = f"[{host}]"
    return f"{host}:{port}" if port is not None else host


def _credential_host(value: object) -> str:
    authority, _, _ = _parse_authority(value)
    # The legacy credential store uses case-insensitive authority matching.
    return authority.lower()


def _status(value: object) -> str:
    if value not in ("queued", "running", "done", "error", "cancelled"):
        raise ValueError("invalid job status")
    return value


# Each projection defines the SQLite column, converter and an optional legacy JSON key.
Projection = tuple[str, Callable, str] | tuple[str, Callable]


class _RecordRepo:
    _table: ClassVar[str]
    _keys: ClassVar[tuple[str, ...]] = ("id",)
    _fields: ClassVar[tuple[Projection, ...]]
    _required: ClassVar[frozenset[str]] = frozenset()
    _defaults: ClassVar[dict[str, object]] = {}
    _order: ClassVar[str] = "id"

    def __init__(self, database: Database):
        self._db = database

    @classmethod
    def _columns(cls) -> tuple[str, ...]:
        return tuple(field[0] for field in cls._fields) + ("payload_json",)

    @classmethod
    def _project(cls, record: dict) -> tuple:
        if not isinstance(record, dict):
            raise ValueError("expected record object")
        values = []
        for column, convert, *legacy_keys in cls._fields:
            value = record.get(column, cls._defaults.get(column))
            if legacy_keys and column not in record:
                value = record.get(legacy_keys[0], value)
            if value is None:
                if column in cls._keys or column in cls._required:
                    raise ValueError(f"missing {column}")
            else:
                try:
                    value = convert(value)
                except ValueError:
                    raise ValueError(f"invalid {column}") from None
            values.append(value)
        return (*values, _dump(record))

    @classmethod
    def _write(
        cls, connection: sqlite3.Connection, rows: list[tuple], *, replace: bool,
    ) -> None:
        columns = cls._columns()
        parameters = ", ".join("?" for _ in columns)
        query = f"INSERT INTO {cls._table} ({', '.join(columns)}) VALUES ({parameters})"
        if replace:
            assignments = ", ".join(
                f"{column} = excluded.{column}" for column in columns if column not in cls._keys
            )
            query += f" ON CONFLICT ({', '.join(cls._keys)}) DO UPDATE SET {assignments}"
        connection.executemany(query, rows)

    def upsert(self, record: dict) -> None:
        row = self._project(record)
        with self._db.transaction() as connection:
            self._write(connection, [row], replace=True)

    def _get(self, *keys: str) -> dict | None:
        where = " AND ".join(f"{key} = ?" for key in self._keys)
        with closing(self._db.connect()) as connection:
            row = connection.execute(
                f"SELECT payload_json FROM {self._table} WHERE {where}", keys,
            ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def _list(self, where: str = "", arguments: tuple = (), *, limit: int | None = None) -> list[dict]:
        query = f"SELECT payload_json FROM {self._table}"
        if where:
            query += f" WHERE {where}"
        query += f" ORDER BY {self._order}"
        if limit is not None:
            query += " LIMIT ?"
            arguments = (*arguments, limit)
        with closing(self._db.connect()) as connection:
            return [json.loads(row[0]) for row in connection.execute(query, arguments)]

    def list(self) -> list[dict]:
        return self._list()


class PoolRepo(_RecordRepo):
    _table = "pool_accounts"
    _required = frozenset({"enabled", "fail_count"})
    _defaults = {"enabled": True, "fail_count": 0}
    _fields = (
        ("id", _identity), ("domain", _text), ("label", _text), ("enabled", _flag),
        ("cred_source", _text, "credSource"), ("cred_user_id", _id_text, "credUserId"),
        ("has_session", _flag, "hasSession"), ("daily_remaining", _integer, "dailyRemaining"),
        ("daily_allowed", _integer, "dailyAllowed"), ("email", _text),
        ("fail_count", _integer, "failCount"), ("last_error", _text, "lastError"),
        ("added_at", _number, "addedAt"), ("last_used_at", _number, "lastUsed"),
        ("last_ok_at", _number, "lastOk"), ("last_checked_at", _number, "lastCheckedAt"),
    )

    def get(self, account_id: str) -> dict | None:
        return self._get(account_id)

    def list(self, *, enabled: bool | None = None) -> list[dict]:
        if enabled is None:
            return self._list()
        return self._list("enabled = ?", (_flag(enabled),))


class ProxyRepo(_RecordRepo):
    _table = "proxies"
    _required = frozenset({"enabled", "fail_count"})
    _defaults = {"enabled": True, "fail_count": 0}
    _fields = (
        ("id", _identity), ("url", _text), ("label", _text), ("enabled", _flag),
        ("fail_count", _integer, "failCount"), ("latency_ms", _integer, "latencyMs"),
        ("last_error", _text, "lastError"), ("last_used_at", _number, "lastUsed"),
        ("last_ok_at", _number, "lastOk"),
    )

    def get(self, proxy_id: str) -> dict | None:
        return self._get(proxy_id)

    def list(self, *, enabled: bool | None = None) -> list[dict]:
        if enabled is None:
            return self._list()
        return self._list("enabled = ?", (_flag(enabled),))


class JobRepo(_RecordRepo):
    _table = "download_jobs"
    _required = frozenset({"status"})
    _order = "created_at DESC, id"
    _fields = (
        ("id", _identity), ("ref", _text), ("mode", _text), ("status", _status),
        ("account_id", _text, "account"), ("book_name", _text, "name"),
        ("file_name", _text, "fileName"), ("download_url", _text, "downloadUrl"),
        ("ingested", _flag), ("size", _integer), ("isbn", _id_text), ("error", _text),
        ("created_at", _number, "createdAt"), ("started_at", _number, "startedAt"),
        ("ended_at", _number, "endedAt"),
    )

    def get(self, job_id: str) -> dict | None:
        return self._get(job_id)

    def list(self, *, status: str | None = None, limit: int | None = None) -> list[dict]:
        if status is None:
            return self._list(limit=limit)
        return self._list("status = ?", (_status(status),), limit=limit)

    def interrupt_pending(self, *, ended_at: float | None = None) -> int:
        ended_at = time.time() if ended_at is None else _number(ended_at)
        error = "interrupted by restart"
        with self._db.transaction() as connection:
            pending = connection.execute(
                "SELECT id, payload_json FROM download_jobs WHERE status IN ('queued', 'running')",
            ).fetchall()
            replacements = []
            for job_id, payload_json in pending:
                payload = json.loads(payload_json)
                payload.update(status="error", error=error)
                if "ended_at" in payload:
                    payload["ended_at"] = ended_at
                if "endedAt" in payload or "ended_at" not in payload:
                    payload["endedAt"] = ended_at
                replacements.append((error, ended_at, _dump(payload), job_id))
            connection.executemany(
                "UPDATE download_jobs SET status = 'error', error = ?, ended_at = ?, "
                "payload_json = ? WHERE id = ?", replacements,
            )
            return len(replacements)


class DomainRepo(_RecordRepo):
    _table = "discovered_domains"
    _keys = ("host",)
    _required = frozenset({"official"})
    _defaults = {"official": False}
    _order = "host"
    _fields = (
        ("host", _host), ("domain", _text), ("official", _flag), ("ok", _flag),
        ("verdict", _text), ("checked_at", _number, "checkedAt"),
    )

    def get(self, host: str) -> dict | None:
        return self._get(_host(host))

    def list(self, *, ok: bool | None = None) -> list[dict]:
        if ok is None:
            return self._list()
        return self._list("ok = ?", (_flag(ok),))


class CredentialRepo(_RecordRepo):
    _table = "credential_cache"
    _keys = ("host", "user_id")
    _order = "found_at DESC, host, user_id"
    _fields = (
        ("host", _credential_host), ("user_id", _id_text, "userId"), ("user_key", _text, "userKey"),
        ("found_at", _number, "foundAt"),
    )

    def get(self, host: str, user_id: str | int) -> dict | None:
        return self._get(_credential_host(host), _id_text(user_id))

    def list(self, *, host: str | None = None) -> list[dict]:
        if host is None:
            return self._list()
        return self._list("host = ?", (_credential_host(host),))


class KvRepo:
    def __init__(self, database: Database):
        self._db = database

    @staticmethod
    def _read_raw(connection: sqlite3.Connection, key: str) -> str | None:
        row = connection.execute("SELECT value_json FROM kv_settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row is not None else None

    @staticmethod
    def _write_raw(
        connection: sqlite3.Connection, entries: dict[str, str], *, replace: bool,
    ) -> None:
        now = time.time()
        query = "INSERT INTO kv_settings (key, value_json, updated_at) VALUES (?, ?, ?)"
        if replace:
            query += " ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json, "+                     "updated_at = excluded.updated_at"
        connection.executemany(query, ((key, value, now) for key, value in entries.items()))

    def get(self, key: str, default: object = None) -> object:
        with closing(self._db.connect()) as connection:
            value = self._read_raw(connection, key)
        return default if value is None else json.loads(value)

    def set(self, key: str, value: object) -> None:
        entries = {_identity(key): _dump(value)}
        with self._db.transaction() as connection:
            self._write_raw(connection, entries, replace=True)
