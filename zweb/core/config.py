"""Build gateway configuration from the environment at startup."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Settings:
    home: Path
    accounts_dir: Path
    download_dir: Path
    local_download_dir: Path
    library_dir: Path
    static_dir: Path
    landing_dir: Path
    db_file: Path
    pool_file: Path
    proxies_file: Path
    ui_update_file: Path
    domains_file: Path
    accounts_file: Path
    zlib_bin: str
    default_domain: str
    zweb_url: str
    username: str
    password: str = field(repr=False)
    zlib_proxy: str = field(repr=False)
    auto_prune: bool
    prune_max_fails: int
    prune_grace_sec: int
    prune_zero_quota: bool
    ui_update_allow_local: bool
    download_concurrency: int
    harvest_enabled: bool
    harvest_hours: float
    harvest_count: int
    harvest_workers: int
    harvest_once: bool
    harvest_provision: bool
    harvest_per_host: int
    pool_target_size: int = 10
    pool_standby_size: int = 5
    pool_auto_replenish: bool = True
    pool_replenish_cooldown_sec: int = 90
    pool_watchdog_sec: int = 60
    pool_watchdog_startup_delay_sec: int = 5
    auth_mode: str = "session"
    admin_username: str = ""
    admin_password: str = field(default="", repr=False)
    session_days: int = 30

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if environ is None else environ

        def text(key: str, default: str = "") -> str:
            return env.get(key, default).strip()

        def path(key: str, default: str | Path) -> Path:
            return Path(text(key) or default)

        def flag(key: str, default: bool) -> bool:
            return text(key, "1" if default else "0").lower() not in {"", "0", "false", "no", "off"}

        def integer(key: str, default: int, minimum: int = 1) -> int:
            try:
                return max(minimum, int(text(key)))
            except ValueError:
                return default

        home = path("ZLIB_HOME", path("HOME", "/home/zlib"))
        harvest_dir = path("HARVEST_DIR", home.parent)
        try:
            hours = float(text("HARVEST_HOURS", "6"))
            harvest_hours = max(0.1, hours) if math.isfinite(hours) else 6.0
        except ValueError:
            harvest_hours = 6.0

        return cls(
            home=home,
            accounts_dir=home / "accounts",
            download_dir=path("ZLIB_DOWNLOAD_DIR", "/downloads"),
            local_download_dir=path("ZLIB_LOCAL_DL_DIR", home / "local-downloads"),
            library_dir=path("ZLIB_LIBRARY_DIR", home / "library"),
            static_dir=path("STATIC_DIR", "/app/static"),
            landing_dir=path("LANDING_DIR", "/app/landing"),
            db_file=path("ZWEB_DB_FILE", home / "state.db"),
            pool_file=path("ZWEB_POOL_FILE", home / "pool.json"),
            proxies_file=path("ZWEB_PROXIES_FILE", home / "proxies.json"),
            ui_update_file=path("ZWEB_UI_UPDATE_FILE", home / "ui_update.json"),
            domains_file=path("ZWEB_DOMAINS_FILE", harvest_dir / "domains.json"),
            accounts_file=path("ZWEB_ACCOUNTS_FILE", harvest_dir / "accounts.json"),
            zlib_bin=text("ZLIB_BIN") or text("ZWEB_ZLIB_BIN") or "zlib",
            default_domain=text("ZLIB_DOMAIN"),
            zweb_url=text("ZWEB_URL") or "http://127.0.0.1:8090",
            username=text("ZWEB_USER"),
            password=text("ZWEB_PASS"),
            zlib_proxy=text("ZLIB_PROXY"),
            auto_prune=flag("ZWEB_AUTO_PRUNE", True),
            prune_max_fails=integer("ZWEB_AUTO_PRUNE_FAILS", 2),
            prune_grace_sec=integer("ZWEB_PRUNE_GRACE_SEC", 300, 0),
            prune_zero_quota=flag("ZWEB_PRUNE_ZERO_QUOTA", True),
            ui_update_allow_local=flag("UI_UPDATE_ALLOW_LOCAL", False),
            download_concurrency=integer("ZWEB_DOWNLOAD_CONCURRENCY", 3),
            harvest_enabled=flag("HARVEST_ENABLED", False),
            harvest_hours=harvest_hours,
            harvest_count=integer("HARVEST_COUNT", 20),
            harvest_workers=integer("HARVEST_WORKERS", 4),
            harvest_once=flag("HARVEST_ONCE", False),
            harvest_provision=flag("HARVEST_PROVISION", True),
            harvest_per_host=integer("HARVEST_PER_HOST", 3),
            pool_target_size=integer("ZWEB_POOL_TARGET_SIZE", 10, 0),
            pool_standby_size=integer("ZWEB_POOL_STANDBY_SIZE", 5, 0),
            pool_auto_replenish=flag("ZWEB_POOL_AUTO_REPLENISH", True),
            pool_replenish_cooldown_sec=integer("ZWEB_POOL_REPLENISH_COOLDOWN_SEC", 90, 5),
            pool_watchdog_sec=integer("ZWEB_POOL_WATCHDOG_SEC", 60, 15),
            pool_watchdog_startup_delay_sec=integer("ZWEB_POOL_WATCHDOG_STARTUP_DELAY_SEC", 5, 0),
            auth_mode=(text("ZWEB_AUTH_MODE", "session").lower() if text("ZWEB_AUTH_MODE", "session").lower() in {"auto", "session", "none"} else "session"),
            admin_username=text("ZWEB_ADMIN_USER"),
            admin_password=text("ZWEB_ADMIN_PASS"),
            session_days=integer("ZWEB_SESSION_DAYS", 30, 1),
        )
