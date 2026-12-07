"""zweb —— Z-Library gateway application factory and FastAPI lifespan."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

if __package__:
    from .adapters.zlib_cli import ZlibCliAdapter
    from .core.auth import make_auth_deps
    from .core.config import Settings
    from .db.connection import Database
    from .db.migrate_json import migrate_legacy_json
    from .db.schema import initialize_schema
    from .routers import auth as auth_router
    from .routers import library as library_router
    from .routers import network, pool, reader as reader_router, search_dl, sources as sources_router, system
    from .services.app_release_service import AppReleaseService
    from .services.auth_service import AuthService
    from .services.download_service import DownloadWorkerPool
    from .services.event_log import PoolEventLogger
    from .services.library_service import LibraryService
    from .services.pool_service import PoolService
    from .services.probe_service import ProbeService
    from .services.proxy_service import ProxyService
    from .services.reader_service import ReaderService
    from .services.search_service import SearchService
    from .services.source_service import SourceRegistry
    from .services.sync_service import SyncService
    from .services.ui_update_service import UiUpdateService
else:
    from adapters.zlib_cli import ZlibCliAdapter
    from core.auth import make_auth_deps
    from core.config import Settings
    from db.connection import Database
    from db.migrate_json import migrate_legacy_json
    from db.schema import initialize_schema
    from routers import auth as auth_router
    from routers import library as library_router
    from routers import network, pool, reader as reader_router, search_dl, sources as sources_router, system
    from services.app_release_service import AppReleaseService
    from services.auth_service import AuthService
    from services.download_service import DownloadWorkerPool
    from services.event_log import PoolEventLogger
    from services.library_service import LibraryService
    from services.pool_service import PoolService
    from services.probe_service import ProbeService
    from services.proxy_service import ProxyService
    from services.reader_service import ReaderService
    from services.search_service import SearchService
    from services.source_service import SourceRegistry
    from services.sync_service import SyncService
    from services.ui_update_service import UiUpdateService


APP_VERSION = "2.8.1"


def create_app(settings: Optional[Settings] = None, cli: Any = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    cli_adapter = cli if cli is not None else ZlibCliAdapter(cfg)
    db = Database(cfg.db_file)
    auth_svc = AuthService(cfg, db)
    reader_svc = ReaderService()
    library_svc = LibraryService(cfg, db, reader_svc)
    event_log = PoolEventLogger(db)
    proxy_svc = ProxyService(cfg, db, cli_adapter)
    probe_svc = ProbeService()
    pool_svc = PoolService(cfg, db, proxy_svc)
    search_svc = SearchService(cfg, pool_svc, proxy_svc)
    source_svc = SourceRegistry(db, search=search_svc, pool=pool_svc, library=library_svc)
    download_svc = DownloadWorkerPool(cfg, db, search_svc, library_service=library_svc)
    sync_svc = SyncService(cfg, db, probe_svc, pool=pool_svc, proxy=proxy_svc, event_log=event_log)
    pool_svc.set_on_pool_deficit(sync_svc.request_replenish)
    ui_update_svc = UiUpdateService(cfg, db, proxy=proxy_svc)
    app_release_svc = AppReleaseService(cfg, db)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        for directory in (
            cfg.download_dir,
            cfg.local_download_dir,
            cfg.library_dir,
            cfg.home / ".config" / "zlib",
            cfg.accounts_dir,
        ):
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                print(f"[zweb] warn: cannot create {directory}: {exc}", flush=True)

        initialize_schema(db)
        migrate_legacy_json(db, cfg)
        auth_svc.ensure_env_admin()
        event_log.hydrate()

        try:
            application.state.cli_version = await cli_adapter.version()
        except Exception:
            application.state.cli_version = "unknown"

        await download_svc.start()
        ui_loop_task = asyncio.create_task(ui_update_svc.auto_loop(), name="zweb-ui-update-loop")
        harvest_task = sync_svc.start_periodic()
        sync_svc.start_pool_watchdog()

        print(
            f"[zweb] dl={cfg.download_dir} lib={cfg.library_dir} home={cfg.home} "
            f"auth={'basic' if cfg.username else cfg.auth_mode} users={auth_svc.count_users()} "
            f"pool={pool_svc.status_counts()['total']}",
            flush=True,
        )
        try:
            yield
        finally:
            ui_loop_task.cancel()
            with suppress(asyncio.CancelledError):
                await ui_loop_task
            if harvest_task is not None:
                await sync_svc.stop()
            else:
                await sync_svc.stop()
            await download_svc.stop()
            db.close()

    application = FastAPI(title="zweb", version=APP_VERSION, docs_url=None, redoc_url=None, lifespan=lifespan)
    application.state.settings = cfg
    application.state.db = db
    application.state.auth = auth_svc
    application.state.reader = reader_svc
    application.state.library = library_svc
    application.state.cli = cli_adapter
    application.state.cli_version = "unknown"
    application.state.proxy = proxy_svc
    application.state.probe = probe_svc
    application.state.pool = pool_svc
    application.state.search = search_svc
    application.state.sources = source_svc
    application.state.downloads = download_svc
    application.state.sync = sync_svc
    application.state.event_log = event_log
    application.state.ui_update = ui_update_svc
    application.state.app_release = app_release_svc

    require_user, require_admin, optional_user = make_auth_deps(cfg, auth_svc)
    application.include_router(auth_router.make_router(require_user, require_admin, optional_user))
    application.include_router(system.make_router(require_user, require_admin, optional_user))
    application.include_router(search_dl.make_router(require_user, require_admin))
    application.include_router(sources_router.make_router(require_user, require_admin, optional_user))
    application.include_router(pool.make_router(require_user, require_admin))
    application.include_router(network.make_router(require_user, require_admin))
    application.include_router(library_router.make_router(require_user, require_admin))
    application.include_router(reader_router.make_router(require_user))

    application.add_middleware(GZipMiddleware, minimum_size=512, compresslevel=5)

    @application.middleware("http")
    async def static_cache_policy(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path in ("/static/sw.js", "/sw.js"):
            response.headers["Service-Worker-Allowed"] = "/"
            response.headers["Cache-Control"] = "no-cache"
        elif path.startswith("/static/"):
            if request.query_params.get("v"):
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                response.headers["Cache-Control"] = "no-cache"
        elif (
            path.startswith(("/api/auth/", "/api/library", "/api/reader", "/api/jobs"))
            and not path.endswith("/cover")
            and "cache-control" not in {k.lower() for k in response.headers.keys()}
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    application.mount(
        "/static",
        StaticFiles(directory=str(cfg.static_dir), check_dir=False),
        name="static",
    )
    return application


app = create_app()
