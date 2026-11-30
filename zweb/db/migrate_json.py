"""Import, verify and archive the previous JSON stores with old writers stopped."""

import hashlib
import json
import os
import sqlite3
import stat
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .connection import Database, _BUSY_TIMEOUT_SECONDS, _LOCK_RETRY_SECONDS
from .repositories import (
    CredentialRepo,
    DomainRepo,
    KvRepo,
    PoolRepo,
    ProxyRepo,
    _dump,
    _flag,
    _host,
    _number,
)

if TYPE_CHECKING:
    from ..core.config import Settings


_SOURCE_NAMES = ("pool", "proxies", "ui_update", "domains", "accounts")
_MIGRATED = "legacy_json_migrated"
_MANIFEST = "legacy_json_manifest"
_ARCHIVE_COMPLETE = "legacy_json_archive_complete"


class MigrationError(RuntimeError):
    """Migration could not verify the source files or the imported state."""


@dataclass(frozen=True)
class _Source:
    name: str
    path: Path
    raw: bytes | None
    original_present: bool

    @property
    def backup(self) -> Path:
        return _backup_path(self.path)

    @property
    def digest(self) -> str | None:
        return _digest(self.raw)


def _backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".migrated.bak")


def _digest(contents: bytes | None) -> str | None:
    return hashlib.sha256(contents).hexdigest() if contents is not None else None


def _source_paths(database: Database, settings: "Settings") -> dict[str, Path]:
    paths = {}
    reserved = {database.path.resolve()}
    reserved.update(database.path.with_name(database.path.name + suffix).resolve()
                    for suffix in ("-wal", "-shm", "-journal"))
    for name in _SOURCE_NAMES:
        configured = Path(getattr(settings, name + "_file"))
        path = configured.parent.resolve() / configured.name
        backup = _backup_path(path)
        if path in reserved or backup in reserved:
            raise MigrationError(f"{name}: legacy path overlaps another source or database")
        reserved.update((path, backup))
        paths[name] = path
    return paths


def _read_file(path: Path, name: str) -> bytes | None:
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise MigrationError(f"{name}: legacy source or backup must be a regular file")
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise MigrationError(f"{name}: cannot read legacy source or backup") from None


def _same_file(path: Path, backup: Path, name: str) -> bool:
    try:
        return path.samefile(backup)
    except OSError:
        raise MigrationError(f"{name}: cannot compare legacy source and backup") from None


def _load_sources(
    paths: dict[str, Path], manifest: dict | None = None,
) -> list[_Source]:
    if manifest is not None and (not isinstance(manifest, dict) or manifest.keys() != paths.keys()):
        raise MigrationError("invalid legacy migration manifest")
    sources = []
    for name, path in paths.items():
        raw = _read_file(path, name)
        backup = _backup_path(path)
        archived = _read_file(backup, name)
        if manifest is None:
            if archived is not None:
                raise MigrationError(f"{name}: legacy backup already exists")
            sources.append(_Source(name, path, raw, raw is not None))
            continue
        record = manifest[name]
        if not isinstance(record, dict) or record.get("path") != str(path) or "sha256" not in record:
            raise MigrationError(f"{name}: configured legacy path differs from migration manifest")
        if raw is not None and archived is not None and not _same_file(path, backup, name):
            raise MigrationError(f"{name}: legacy backup conflicts with source")
        current = raw if raw is not None else archived
        if _digest(current) != record["sha256"]:
            raise MigrationError(f"{name}: legacy source or backup changed or is missing")
        sources.append(_Source(name, path, current, raw is not None))
    return sources


def _distinct_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_: str) -> None:
    raise ValueError("non-finite JSON number")


def _object(value: object, field: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"expected object for {field}")
    return value


def _array(value: object, field: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"expected array for {field}")
    return value


def _domain_records(latest: dict) -> list[dict]:
    records = {}

    def domain_record(value: str) -> dict:
        host = _host(value)
        url = value if "://" in value else "https://" + value
        return records.setdefault(host, {"host": host, "domain": url})

    official_domains = list(_array(latest.get("officialDomains", []), "officialDomains"))
    for name, value in _object(latest.get("entries", {}), "entries").items():
        entry = _object(value, "entries item")
        record = domain_record(name)
        if "host" in entry and _host(entry["host"]) != record["host"]:
            raise ValueError("domain entry host conflicts with its key")
        record.setdefault("entry", entry)
        official_domains.extend(_array(entry.get("officialDomains", []), "entry officialDomains"))
    for name in official_domains:
        domain_record(name)["official"] = True
    check_ranks = {}
    for index, value in enumerate(_array(latest.get("checked", []), "checked")):
        check = _object(value, "checked item")
        record = domain_record(check.get("domain"))
        checked_at = check.get("checkedAt")
        if checked_at is None:
            checked_at = latest.get("finishedAt")
        ok = check.get("ok")
        # For aliases of one authority, report a successful check if available,
        # then prefer the most recent result. The unchanged run retains every check.
        rank = (-1 if ok is None else _flag(ok),
                float("-inf") if checked_at is None else _number(checked_at), index)
        host = record["host"]
        if host in check_ranks and rank < check_ranks[host]:
            continue
        check_ranks[host] = rank
        record.update(
            domain=check["domain"], check=check, ok=ok, verdict=check.get("verdict"),
            checkedAt=checked_at,
        )
    for name in _array(latest.get("ok", []), "ok"):
        domain_record(name)["ok"] = True
    return list(records.values())


def _source_projection(name: str, data: object) -> tuple[list[dict], dict]:
    if name == "pool" and isinstance(data, list):
        return data, {}
    data = _object(data, name)
    if name in ("pool", "accounts"):
        return _array(data.get("accounts", []), "accounts"), {}
    if name == "proxies":
        values = {"proxy_config": {key: data[key] for key in ("enabled", "mode") if key in data}}
        if "clash" in data:
            values["clash_config"] = _object(data["clash"], "clash")
        return _array(data.get("proxies", []), "proxies"), values
    if name == "ui_update":
        return [], {
            "ui_update_" + key: _object(data[key], key)
            for key in ("config", "cached") if key in data
        }
    latest = data.get("latest")
    history = _array(data.get("history", []), "history")
    domains = _domain_records(_object(latest, "latest")) if latest is not None else []
    return domains, {"harvest_runs": history, "harvest_latest": latest}


_REPOSITORIES = {
    "pool": PoolRepo, "proxies": ProxyRepo, "domains": DomainRepo, "accounts": CredentialRepo,
}


def _project(sources: list[_Source]) -> tuple[dict, dict[str, str]]:
    by_repo = {}
    settings = {}
    for source in sources:
        if source.raw is None:
            continue
        try:
            raw_json = source.raw.decode("utf-8-sig")
            data = json.loads(raw_json, object_pairs_hook=_distinct_keys, parse_constant=_invalid_constant)
            records, values = _source_projection(source.name, data)
            settings["legacy_json_source." + source.name] = raw_json
            settings.update({key: _dump(value) for key, value in values.items()})
            if source.name in _REPOSITORIES:
                repo = _REPOSITORIES[source.name]
                rows = {}
                for record in records:
                    row = repo._project(record)
                    key = row[:len(repo._keys)]
                    if key in rows and row != rows[key]:
                        raise ValueError("duplicate primary key with conflicting records")
                    rows[key] = row
                by_repo[repo] = rows
        except (ValueError, RecursionError) as exc:
            # JSON parser errors contain syntax positions. Conversion errors are sanitised by the
            # converters, but decoding errors can contain part of the input.
            if isinstance(exc, (UnicodeError, RecursionError)):
                raise MigrationError(f"{source.name}: cannot decode legacy JSON") from None
            raise MigrationError(f"{source.name}: {exc}") from None
    return by_repo, settings


def _write_import(connection: sqlite3.Connection, sources: list[_Source]) -> None:
    projections, settings = _project(sources)
    for repo, rows in projections.items():
        if connection.execute(f"SELECT 1 FROM {repo._table} LIMIT 1").fetchone() is not None:
            raise MigrationError(f"{repo._table}: existing records conflict with legacy import")
        repo._write(connection, list(rows.values()), replace=False)
    settings[_MIGRATED] = "1"
    settings[_MANIFEST] = _dump({
        source.name: {"path": str(source.path), "sha256": source.digest}
        for source in sources
    })
    try:
        KvRepo._write_raw(connection, settings, replace=False)
    except sqlite3.IntegrityError:
        raise MigrationError("legacy settings conflict with SQLite settings") from None


def _verify_import(connection: sqlite3.Connection, sources: list[_Source]) -> None:
    projections, settings = _project(sources)
    for repo, expected in projections.items():
        columns = repo._columns()
        actual = {
            tuple(row[:len(repo._keys)]): tuple(row)
            for row in connection.execute(f"SELECT {', '.join(columns)} FROM {repo._table}")
        }
        if actual.keys() != expected.keys():
            raise MigrationError(
                f"{repo._table}: primary keys differ (expected {len(expected)}, found {len(actual)})",
            )
        differences = [
            column for index, column in enumerate(columns)
            if any(actual[key][index] != row[index] for key, row in expected.items())
        ]
        if differences:
            raise MigrationError(f"{repo._table}: verification mismatch in {', '.join(differences)}")
    for key, expected in settings.items():
        if KvRepo._read_raw(connection, key) != expected:
            raise MigrationError(f"{key}: verification mismatch")


def _checkpoint_import(database: Database) -> None:
    # WAL commits under synchronous=NORMAL can be lost on power failure.
    # A successful FULL checkpoint flushes the committed import before any rename.
    deadline = time.monotonic() + _BUSY_TIMEOUT_SECONDS
    with closing(database.connect()) as connection:
        while True:
            busy, frames, written = connection.execute("PRAGMA wal_checkpoint(FULL)").fetchone()
            if not busy and frames == written and frames >= 0:
                return
            # A different checkpointer can return BUSY immediately with no frame
            # counts. An older reader can block a checkpoint after its busy timeout.
            if frames >= 0 or time.monotonic() >= deadline:
                raise MigrationError("legacy migration WAL checkpoint could not complete")
            time.sleep(_LOCK_RETRY_SECONDS)


def _sync_directory(directory: Path) -> None:
    if os.name == "posix":
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _archive_file(source: _Source) -> None:
    if not source.original_present:
        return
    try:
        if _digest(_read_file(source.path, source.name)) != source.digest:
            raise MigrationError(f"{source.name}: legacy source changed during archive")
        if _read_file(source.backup, source.name) is None:
            # Linking fails if the destination already exists. Unlink the original only after
            # the backup is available. A retry safely resumes when both names reference one file.
            os.link(source.path, source.backup, follow_symlinks=False)
        if not _same_file(source.path, source.backup, source.name):
            raise MigrationError(f"{source.name}: legacy backup conflicts with source")
        if _digest(_read_file(source.backup, source.name)) != source.digest:
            raise MigrationError(f"{source.name}: legacy backup changed during archive")
        _sync_directory(source.path.parent)
        source.path.unlink()
        _sync_directory(source.path.parent)
    except OSError:
        raise MigrationError(f"{source.name}: could not archive legacy source") from None


def migrate_legacy_json(database: Database, settings: "Settings") -> bool:
    """Complete the one-time import, returning whether this call completed archiving."""
    with database.transaction() as connection:
        complete = KvRepo._read_raw(connection, _ARCHIVE_COMPLETE)
        migrated = KvRepo._read_raw(connection, _MIGRATED)
        if complete == "1" and migrated == "1":
            return False
        if complete is not None or migrated not in (None, "1"):
            raise MigrationError("invalid legacy migration markers")
        paths = _source_paths(database, settings)
        if migrated is None:
            _write_import(connection, _load_sources(paths))

    _checkpoint_import(database)

    # A separate write transaction verifies the committed rows and excludes other migrators
    # until archiving has finished. Archive work can be retried if this transaction rolls back.
    with database.transaction() as connection:
        if KvRepo._read_raw(connection, _ARCHIVE_COMPLETE) == "1":
            return False
        try:
            manifest = json.loads(KvRepo._read_raw(connection, _MANIFEST))
        except (ValueError, TypeError):
            raise MigrationError("invalid legacy migration manifest") from None
        if not isinstance(manifest, dict):
            raise MigrationError("invalid legacy migration manifest")
        sources = _load_sources(paths, manifest)
        _verify_import(connection, sources)
        for source in sources:
            _archive_file(source)
        KvRepo._write_raw(connection, {_ARCHIVE_COMPLETE: "1"}, replace=False)
    return True
