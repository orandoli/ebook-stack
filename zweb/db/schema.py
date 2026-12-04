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
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
        enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
        prefs_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(prefs_json)),
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS user_sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        expires_at REAL NOT NULL,
        user_agent TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS library_books (
        id TEXT PRIMARY KEY,
        sha256 TEXT NOT NULL UNIQUE,
        z_ref TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL,
        author TEXT NOT NULL DEFAULT '',
        ext TEXT NOT NULL,
        size INTEGER NOT NULL DEFAULT 0,
        file_path TEXT NOT NULL,
        cover_path TEXT NOT NULL DEFAULT '',
        chapter_count INTEGER NOT NULL DEFAULT 0,
        meta_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta_json)),
        created_at REAL NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS user_bookshelf (
        user_id TEXT NOT NULL,
        book_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'unread' CHECK (status IN ('unread', 'reading', 'finished')),
        added_at REAL NOT NULL,
        last_read_at REAL NOT NULL DEFAULT 0,
        finished_at REAL NOT NULL DEFAULT 0,
        want_to_read INTEGER NOT NULL DEFAULT 0 CHECK (want_to_read IN (0, 1)),
        hidden_from_continue INTEGER NOT NULL DEFAULT 0 CHECK (hidden_from_continue IN (0, 1)),
        PRIMARY KEY (user_id, book_id)
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS reading_progress (
        user_id TEXT NOT NULL,
        book_id TEXT NOT NULL,
        chapter_idx INTEGER NOT NULL DEFAULT 0,
        chapter_title TEXT NOT NULL DEFAULT '',
        scroll_ratio REAL NOT NULL DEFAULT 0,
        percent REAL NOT NULL DEFAULT 0,
        updated_at REAL NOT NULL,
        PRIMARY KEY (user_id, book_id)
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS reading_bookmarks (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        book_id TEXT NOT NULL,
        chapter_idx INTEGER NOT NULL DEFAULT 0,
        chapter_title TEXT NOT NULL DEFAULT '',
        scroll_ratio REAL NOT NULL DEFAULT 0,
        excerpt TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS reading_annotations (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        book_id TEXT NOT NULL,
        chapter_idx INTEGER NOT NULL DEFAULT 0,
        chapter_title TEXT NOT NULL DEFAULT '',
        quote TEXT NOT NULL,
        prefix TEXT NOT NULL DEFAULT '',
        suffix TEXT NOT NULL DEFAULT '',
        color TEXT NOT NULL DEFAULT 'indigo' CHECK (color IN ('indigo', 'mint', 'sky', 'rose')),
        note TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS user_collections (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        name TEXT NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_at REAL NOT NULL,
        UNIQUE (user_id, name)
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS collection_books (
        collection_id TEXT NOT NULL,
        book_id TEXT NOT NULL,
        position INTEGER NOT NULL DEFAULT 0,
        added_at REAL NOT NULL,
        PRIMARY KEY (collection_id, book_id)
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
    "CREATE INDEX IF NOT EXISTS user_sessions_user_idx ON user_sessions (user_id, expires_at)",
    "CREATE INDEX IF NOT EXISTS library_books_zref_idx ON library_books (z_ref)",
    "CREATE INDEX IF NOT EXISTS library_books_created_idx ON library_books (created_at DESC)",
    "CREATE INDEX IF NOT EXISTS bookshelf_user_idx ON user_bookshelf (user_id, last_read_at DESC, added_at DESC)",
    "CREATE INDEX IF NOT EXISTS progress_user_idx ON reading_progress (user_id, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS bookmarks_user_book_idx ON reading_bookmarks (user_id, book_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS annotations_user_book_idx ON reading_annotations (user_id, book_id, chapter_idx, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS collections_user_idx ON user_collections (user_id, created_at DESC)",
)


def initialize_schema(database: Database) -> None:
    with database.transaction() as connection:
        for statement in _SCHEMA:
            connection.execute(statement)
        cols = {
            row[1]
            for row in connection.execute("PRAGMA table_info(user_bookshelf)").fetchall()
        }
        if "finished_at" not in cols:
            connection.execute("ALTER TABLE user_bookshelf ADD COLUMN finished_at REAL NOT NULL DEFAULT 0")
        if "want_to_read" not in cols:
            connection.execute("ALTER TABLE user_bookshelf ADD COLUMN want_to_read INTEGER NOT NULL DEFAULT 0")
        if "hidden_from_continue" not in cols:
            connection.execute("ALTER TABLE user_bookshelf ADD COLUMN hidden_from_continue INTEGER NOT NULL DEFAULT 0")
        if "manual_order" not in cols:
            connection.execute("ALTER TABLE user_bookshelf ADD COLUMN manual_order INTEGER NOT NULL DEFAULT 0")
        if "custom_title" not in cols:
            connection.execute("ALTER TABLE user_bookshelf ADD COLUMN custom_title TEXT NOT NULL DEFAULT ''")
        col_cols = {row[1] for row in connection.execute("PRAGMA table_info(user_collections)").fetchall()}
        if "sort_order" not in col_cols:
            connection.execute("ALTER TABLE user_collections ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
        cb_cols = {row[1] for row in connection.execute("PRAGMA table_info(collection_books)").fetchall()}
        if "position" not in cb_cols:
            connection.execute("ALTER TABLE collection_books ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS collection_books_pos_idx ON collection_books (collection_id, position, added_at)"
        )
