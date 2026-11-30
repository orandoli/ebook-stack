import asyncio
import json
import os
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Event
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from zweb.core.config import Settings
from zweb.core.errors import AuthExpiredError, NetworkRetryableError, UpstreamCommandError
from zweb.db.connection import Database
from zweb.db.schema import initialize_schema
from zweb.routers.search_dl import make_router
from zweb.services.download_service import DownloadWorkerPool
from zweb.services.search_service import SearchService


class AccountPool:
    def __init__(self):
        self.accounts = []
        self.outcomes = []

    def ordered_accounts(self, prefer=None):
        return sorted(self.accounts, key=lambda account: account["id"] != prefer)

    def record_outcome(self, account_id, *, ok, error=""):
        self.outcomes.append((account_id, ok))


class FakeCli:
    def __init__(self):
        self.calls = []
        self.failures = {}
        self.started = {}
        self.released = {}
        self.cancelled = {}

    def hold(self, ref):
        self.started[ref] = Event()
        self.released[ref] = Event()
        self.cancelled[ref] = Event()

    async def run_cli(self, args, *, timeout, account, domain, download_dir=None):
        self.calls.append((args, account, domain, download_dir))
        if account in self.failures:
            raise self.failures[account]
        if args[0] == "search":
            return (
                0,
                'log\n{"books":[{"book_id":42,"hash":"abc","name":"Title","author":"Author","format":"EPUB","size":40}],"totalBooks":1}',
                "warning",
            )

        ref = args[1]
        if ref in self.started:
            self.started[ref].set()
            try:
                while not self.released[ref].is_set():
                    await asyncio.sleep(0.01)
            except asyncio.CancelledError:
                self.cancelled[ref].set()
                raise
        assert Path(args[args.index("--dir") + 1]) == download_dir
        book = download_dir / "三体全集.epub"
        book.write_bytes(ref.encode())
        return 0, json.dumps({"name": "三体全集", "path": str(book), "size": book.stat().st_size}), ""


@pytest.fixture
def download_settings(tmp_path):
    return Settings.from_env({
        "ZLIB_HOME": str(tmp_path / "home"),
        "ZLIB_DOWNLOAD_DIR": str(tmp_path / "ingest"),
        "ZLIB_LOCAL_DL_DIR": str(tmp_path / "local"),
        "ZWEB_DOWNLOAD_CONCURRENCY": "2",
    })


@contextmanager
def gateway(settings):
    db = Database(settings.db_file)
    initialize_schema(db)
    pool, cli = AccountPool(), FakeCli()
    search = SearchService(settings, pool, cli)
    downloads = DownloadWorkerPool(settings, db, search)

    @asynccontextmanager
    async def lifespan(app):
        await downloads.start()
        try:
            yield
        finally:
            await downloads.stop()
            db.close()

    app = FastAPI(lifespan=lifespan)
    app.state.search = search
    app.state.downloads = downloads
    app.include_router(make_router(lambda: True))
    with TestClient(app) as client:
        yield client, pool, cli


def wait_job(client, job_id, status="done"):
    deadline = time.monotonic() + 3
    while True:
        jobs = client.get("/api/jobs").json()["jobs"]
        job = next(row for row in jobs if row["id"] == job_id)
        if job["status"] == status or job["status"] in {"done", "cancelled", "error"}:
            assert job["status"] == status, job
            return job
        assert time.monotonic() < deadline, job
        time.sleep(0.01)


def submit(client, ref, mode="ingest"):
    response = client.post("/api/download", json={"id": ref, "mode": mode})
    assert response.status_code == 200
    assert response.json()["mode"] == mode
    return response.json()["job"]


def test_search_uses_preferred_account_then_the_eligible_pool(download_settings):
    with gateway(download_settings) as (client, pool, cli):
        pool.accounts = [
            {"id": "ordinary", "domain": "ordinary.example"},
            {"id": "preferred", "domain": "preferred.example"},
        ]
        cli.failures["preferred"] = AuthExpiredError("session expired", returncode=3)
        response = client.post("/api/search", json={
            "query": "-  title ", "account": "preferred", "page": 2, "count": 100, "ext": ["epub"],
        })
        assert response.json() == {
            "ok": True, "code": 0, "account": "ordinary", "total": 1, "stderr": "warning",
            "results": [{
                "id": "42:abc", "hash": "abc", "title": "Title", "authors": ["Author"],
                "author": "Author", "extension": "epub", "size": 40, "year": None, "language": None,
                "isbn": None, "publisher": None, "rating": None, "cover": None, "downloaded": None,
            }],
        }
        args = ["search", "title", "--json", "--count", "50", "--page", "2", "--ext", "epub"]
        assert cli.calls == [
            (args, "preferred", "preferred.example", None),
            (args, "ordinary", "ordinary.example", None),
        ]
        assert pool.outcomes == [("preferred", False), ("ordinary", True)]


def test_search_falls_back_to_existing_main_session_only_for_retryable_failure(download_settings):
    session = download_settings.home / ".config" / "zlib" / "session.json"
    session.parent.mkdir(parents=True)
    session.write_text("{}", encoding="utf-8")
    with gateway(download_settings) as (client, pool, cli):
        pool.accounts = [{"id": "one", "domain": "one.example"}]
        cli.failures["one"] = NetworkRetryableError("timeout", returncode=124)
        assert client.post("/api/search", json={"query": "title"}).json()["account"] == ""
        assert [call[1] for call in cli.calls] == ["one", None]

        cli.calls.clear()
        cli.failures["one"] = UpstreamCommandError("book missing", returncode=9)
        assert client.post("/api/search", json={"query": "title"}).json() == {
            "ok": False, "code": 9, "account": "one", "raw": "book missing", "results": [],
        }
        assert [call[1] for call in cli.calls] == ["one"]


def test_download_validation_preserves_legacy_errors(download_settings):
    with gateway(download_settings) as (client, _, cli):
        for data, detail in (
            ({"id": ""}, "missing id"),
            ({"id": "--help"}, "invalid id"),
            ({"id": "book", "mode": "unknown"}, "invalid download mode"),
        ):
            response = client.post("/api/download", json=data)
            assert response.status_code == 400
            assert response.json()["detail"] == detail
        assert client.post("/api/search", json={"query": "---"}).status_code == 400
        assert not cli.calls


@pytest.mark.parametrize(("mode", "listed", "ingested"), [
    ("ingest", "/api/files", True),
    ("local", "/api/local-files", False),
    ("both", "/api/local-files", True),
])
def test_download_modes_preserve_files_and_job_metadata(download_settings, mode, listed, ingested):
    with gateway(download_settings) as (client, _, _):
        job_id = submit(client, "book:42", mode)
        job = wait_job(client, job_id)
        assert job["mode"] == mode
        assert job["name"] == "三体全集"
        assert job["fileName"] == "三体全集.epub"
        assert job["ingested"] == ingested
        assert job["account"] == ""
        assert job["size"] == 7
        assert Path(job["path"]).read_bytes() == b"book:42"
        assert job["downloadUrl"] == f"{listed}/{quote('三体全集.epub')}"
        assert (download_settings.download_dir / "三体全集.epub").exists() is ingested
        assert (download_settings.local_download_dir / "三体全集.epub").exists() is (mode != "ingest")
        entry, = client.get(listed).json()["files"]
        assert entry["name"] == job["fileName"]
        assert entry["url"] == job["downloadUrl"]
        response = client.get(entry["url"])
        assert response.content == b"book:42"
        assert response.headers["content-disposition"].endswith("filename*=UTF-8''" + quote("三体全集.epub"))
        if mode != "ingest":
            response = client.post("/api/local-files/remove", json={"name": entry["name"]})
            assert response.json() == {"ok": True, "files": []}


def test_delete_local_file_endpoint_and_pruning(download_settings):
    local = download_settings.local_download_dir
    local.mkdir(parents=True)
    for i in range(55):
        f = local / f"old_{i:02d}.epub"
        f.write_bytes(b"x")
        os.utime(f, (1000 + i, 1000 + i))
    with gateway(download_settings) as (client, _, _):
        job_id = submit(client, "book:99", "local")
        job = wait_job(client, job_id)
        remaining = [p for p in local.iterdir() if p.is_file()]
        assert len(remaining) == 50
        assert client.delete(f"/api/local-files/{quote(job['fileName'])}").json()["ok"] is True


def test_concurrency_limit_and_cancellation_survive_worker_reuse(download_settings):
    with gateway(download_settings) as (client, _, cli):
        for ref in ("first", "second", "third", "fourth"):
            cli.hold(ref)
        first = submit(client, "first")
        second = submit(client, "second")
        third = submit(client, "third")
        fourth = submit(client, "fourth")
        assert cli.started["first"].wait(3)
        assert cli.started["second"].wait(3)
        wait_job(client, third, "queued")
        wait_job(client, fourth, "queued")
        assert not cli.started["third"].is_set()

        assert client.post(f"/api/jobs/{third}/cancel").status_code == 200
        assert client.post(f"/api/jobs/{first}/cancel").status_code == 200
        assert cli.cancelled["first"].wait(3)
        assert cli.started["fourth"].wait(3)
        assert not cli.started["third"].is_set()
        wait_job(client, first, "cancelled")
        wait_job(client, third, "cancelled")

        cli.released["second"].set()
        cli.released["fourth"].set()
        second_job = wait_job(client, second)
        fourth_job = wait_job(client, fourth)
        files = (Path(second_job["path"]), Path(fourth_job["path"]))
        assert files[0] != files[1]
        assert [file.read_bytes() for file in files] == [b"second", b"fourth"]
        assert client.post(f"/api/jobs/{second}/cancel").status_code == 409
        assert client.post("/api/jobs/unknown/cancel").status_code == 404
        wait_job(client, second)


def test_restart_interrupts_pending_jobs_and_keeps_terminal_history(download_settings):
    with gateway(download_settings) as (client, _, cli):
        done = submit(client, "done")
        expected = wait_job(client, done)
        cli.hold("running")
        cli.hold("other")
        running = submit(client, "running")
        submit(client, "other")
        queued = submit(client, "queued")
        assert cli.started["running"].wait(3)
        assert cli.started["other"].wait(3)
        wait_job(client, queued, "queued")
    with gateway(download_settings) as (client, _, cli):
        assert wait_job(client, done) == expected
        for job_id in (running, queued):
            assert wait_job(client, job_id, "error")["error"] == "interrupted by restart"
        assert cli.calls == []


def test_file_listing_and_removal_reject_external_symlinks(download_settings, tmp_path):
    local = download_settings.local_download_dir
    local.mkdir()
    outside = tmp_path / "private.txt"
    outside.write_bytes(b"private info")
    try:
        (local / "leak.epub").symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    (local / ".tmp_partial.epub").write_bytes(b"incomplete")
    with gateway(download_settings) as (client, _, _):
        assert client.get("/api/local-files").json() == {"files": []}
        for unsafe in ("leak.epub", ".tmp_partial.epub"):
            assert client.get(f"/api/local-files/{unsafe}").status_code == 400
            assert client.post("/api/local-files/remove", json={"name": unsafe}).status_code == 400
        assert client.post("/api/local-files/remove", json={"name": "../private.txt"}).status_code == 400
        assert outside.read_bytes() == b"private info"
