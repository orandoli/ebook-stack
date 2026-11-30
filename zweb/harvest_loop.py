"""Thin standalone periodic harvest loop wrapper delegating to SyncService."""

from __future__ import annotations

import asyncio
import sys
from dataclasses import replace
from pathlib import Path

_ZWEB_DIR = Path(__file__).resolve().parent
if str(_ZWEB_DIR) not in sys.path:
    sys.path.insert(0, str(_ZWEB_DIR))

from adapters.zlib_cli import ZlibCliAdapter
from core.config import Settings
from db.connection import Database
from db.migrate_json import migrate_legacy_json
from db.schema import initialize_schema
from services.pool_service import PoolService
from services.probe_service import ProbeService
from services.proxy_service import ProxyService
from services.sync_service import SyncService


async def _run() -> int:
    settings = replace(Settings.from_env(), harvest_enabled=True)
    db = Database(settings.db_file)
    try:
        initialize_schema(db)
        migrate_legacy_json(db, settings)
        cli = ZlibCliAdapter(settings)
        proxy = ProxyService(settings, db, cli)
        probe = ProbeService()
        pool = PoolService(settings, db, proxy)
        sync = SyncService(settings, db, probe, pool=pool, proxy=proxy)
        await sync.periodic()
        return 0
    finally:
        db.close()


def main() -> int:
    return asyncio.run(_run())


if __name__ == "__main__":
    sys.exit(main())
