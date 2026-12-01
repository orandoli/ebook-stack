"""Initial schema for persistent gateway state."""

from .connection import Database


_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS pool_accounts (
        id TEXT PRIMARY KEY,
        domain TEXT,
        label TEXT,
        enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
        cred_source TEXT,
        cred_user_id TEXT,
        has_session INTEGER CHECK (has_session IN (0, 1)),
        daily_remaining INTEGER,
        daily_allowed INTEGER,
        email TEXT,
        fail_count INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        added_at REAL,
        last_used_at REAL,
        last_ok_at REAL,
        last_checked_at REAL,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json))
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS proxies (
        id TEXT PRIMARY KEY,
        url TEXT,
        label TEXT,
        enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
        fail_count INTEGER NOT NULL DEFAULT 0,
        latency_ms INTEGER,
        last_error TEXT,
        last_used_at REAL,
        last_ok_at REAL,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json))
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS download_jobs (
        id TEXT PRIMARY KEY,
        ref TEXT,
        mode TEXT,
        status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'error', 'cancelled')),
        account_id TEXT,
        book_name TEXT,
        file_name TEXT,
        download_url TEXT,
        ingested INTEGER CHECK (ingested IN (0, 1)),
        size INTEGER,
        isbn TEXT,
        error TEXT,
        created_at REAL,
        started_at REAL,
        ended_at REAL,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json))
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS discovered_domains (
        host TEXT PRIMARY KEY,
        domain TEXT,
        official INTEGER NOT NULL DEFAULT 0 CHECK (official IN (0, 1)),
        ok INTEGER CHECK (ok IN (0, 1)),
        verdict TEXT,
        checked_at REAL,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json))
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS credential_cache (
        host TEXT,
        user_id TEXT,
        user_key TEXT,
        found_at REAL,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
        PRIMARY KEY (host, user_id)
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS kv_settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL CHECK (json_valid(value_json)),
        updated_at REAL NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS pool_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts REAL NOT NULL,
        level TEXT NOT NULL,
        stage TEXT NOT NULL,
        message TEXT NOT NULL
    ) STRICT""",
    "CREATE INDEX IF NOT EXISTS pool_accounts_enabled_idx ON pool_accounts (enabled, last_used_at)",
    "CREATE INDEX IF NOT EXISTS pool_accounts_domain_idx ON pool_accounts (domain)",
    "CREATE INDEX IF NOT EXISTS proxies_enabled_idx ON proxies (enabled, fail_count, last_used_at)",
    "CREATE INDEX IF NOT EXISTS download_jobs_status_idx ON download_jobs (status, created_at)",
    "CREATE INDEX IF NOT EXISTS download_jobs_created_idx ON download_jobs (created_at DESC, id)",
    "CREATE INDEX IF NOT EXISTS discovered_domains_ok_idx ON discovered_domains (ok, checked_at)",
    "CREATE INDEX IF NOT EXISTS credential_cache_host_idx ON credential_cache (host, found_at DESC)",
    "CREATE INDEX IF NOT EXISTS credential_cache_found_idx ON credential_cache (found_at DESC)",
    "CREATE INDEX IF NOT EXISTS pool_logs_ts_idx ON pool_logs (ts DESC, id DESC)",
)


def initialize_schema(database: Database) -> None:
    with database.transaction() as connection:
        for statement in _SCHEMA:
            connection.execute(statement)
