import asyncio
import json
import os
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from zweb.adapters.clash_api import ClashClient
from zweb.adapters.zlib_cli import ZlibCliAdapter, parse_json, write_cookies
from zweb.core.auth import make_basic_auth
from zweb.core.config import Settings
from zweb.core.errors import (
    AuthExpiredError,
    NetworkRetryableError,
    QuotaExhaustedError,
    UpstreamCommandError,
    classify_error,
)
from zweb.db import Database, JobRepo, initialize_schema


class StubProcess:
    def __init__(self, stdout=b"", stderr=b"", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = returncode
        self.returncode = None
        self.finished = asyncio.Event()
        self.killed = False
        self.reaped = False

    async def wait(self):
        if self.exit_code is None:
            await self.finished.wait()
        else:
            self.returncode = self.exit_code
        self.reaped = True
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9
        self.finished.set()


def stub_cli_spawn(*processes):
    pending = iter(processes)

    async def spawn(*args, stdout, stderr, **kwargs):
        process = next(pending)
        os.write(stdout.fileno(), process.stdout)
        os.write(stderr.fileno(), process.stderr)
        return process

    return AsyncMock(side_effect=spawn)


class Stage2InfrastructureTests(TestCase):
    def setUp(self):
        if hasattr(self, "_pytest_tmp_path"):
            self.tmp_path = self._pytest_tmp_path
        else:
            directory = TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            self.tmp_path = Path(directory.name)
        self.settings = Settings.from_env({
            "ZLIB_HOME": str(self.tmp_path / "home"),
            "HARVEST_DIR": str(self.tmp_path / "harvest"),
        })

    def test_settings_reads_environment_each_time(self):
        tmp_path = self.tmp_path
        with patch.dict("os.environ", {"ZLIB_HOME": str(tmp_path / "first"),
                                       "ZWEB_DB_FILE": "", "ZWEB_DOWNLOAD_CONCURRENCY": "invalid",
                                       "HARVEST_ENABLED": "0"}):
            first = Settings.from_env()
            assert first.db_file == first.home / "state.db"
            assert first.download_concurrency == 3
            assert first.harvest_enabled is False
            with patch.dict("os.environ", {"ZLIB_HOME": str(tmp_path / "second"),
                                           "ZWEB_DB_FILE": str(tmp_path / "custom.db"),
                                           "ZWEB_DOWNLOAD_CONCURRENCY": "5", "HARVEST_ENABLED": "1"}):
                second = Settings.from_env()
        assert first.home == tmp_path / "first"
        assert second.home == tmp_path / "second"
        assert second.db_file == tmp_path / "custom.db"
        assert second.download_concurrency == 5
        assert second.harvest_enabled is True

    def test_settings_uses_legacy_paths_and_options(self):
        tmp_path = self.tmp_path
        cfg = Settings.from_env({
            "HOME": str(tmp_path / "home"), "HARVEST_DIR": str(tmp_path / "harvest"),
            "ZWEB_POOL_FILE": str(tmp_path / "old-pool.json"),
            "ZWEB_ACCOUNTS_FILE": str(tmp_path / "external.json"),
            "ZWEB_ZLIB_BIN": "alternate-cli", "ZWEB_AUTO_PRUNE": "0",
            "ZWEB_PRUNE_GRACE_SEC": "-2", "UI_UPDATE_ALLOW_LOCAL": "yes",
            "HARVEST_HOURS": "0.01", "ZWEB_PASS": "test-password",
        })
        assert cfg.pool_file == tmp_path / "old-pool.json"
        assert cfg.domains_file == tmp_path / "harvest" / "domains.json"
        assert cfg.accounts_file == tmp_path / "external.json"
        assert cfg.ui_update_file == cfg.home / "ui_update.json"
        assert cfg.proxies_file == cfg.home / "proxies.json"
        assert cfg.zlib_bin == "alternate-cli"
        assert (cfg.auto_prune, cfg.prune_grace_sec, cfg.ui_update_allow_local) == (False, 0, True)
        assert cfg.harvest_hours == 0.1
        assert "test-password" not in repr(cfg)

    def test_http_basic_dependency(self):
        app = FastAPI()
        cfg = Settings.from_env({"ZWEB_USER": "test-user", "ZWEB_PASS": "test-password"})

        @app.get("/private", dependencies=[Depends(make_basic_auth(cfg))])
        def private():
            return {"ok": True}

        @app.get("/open", dependencies=[Depends(make_basic_auth(Settings.from_env({})))])
        def public():
            return {"ok": True}

        with TestClient(app) as client:
            assert client.get("/open").status_code == 200
            denied = client.get("/private")
            assert denied.status_code == 401
            assert denied.headers["www-authenticate"] == "Basic realm=zweb"
            assert client.get("/private", auth=("test-user", "wrong")).status_code == 401
            assert client.get("/private", auth=("test-user", "test-password")).status_code == 200

    def test_error_classification(self):
        cases = (
            (3, "authorization failed: session expired", AuthExpiredError),
            (3, "daily download quota exhausted", QuotaExhaustedError),
            (3, "connection reset by peer", NetworkRetryableError),
            (403, "403 Forbidden: DiamWall challenge", NetworkRetryableError),
            (124, "", NetworkRetryableError),
            (3, "unrecognized input", UpstreamCommandError),
        )
        for status, detail, kind in cases:
            with self.subTest(kind=kind.__name__):
                error = classify_error(status, stderr=f"{detail} confidential-detail")
                assert isinstance(error, kind)
                assert error.returncode == status
                assert "confidential-detail" not in str(error)

    def test_wal_reader_sees_committed_data_and_jobs_recover(self):
        settings = self.settings
        db = Database(settings.db_file)
        try:
            initialize_schema(db)
            initialize_schema(db)
            jobs = JobRepo(db)
            for status in ("queued", "running", "done", "error", "cancelled"):
                timing = {"created_at": 5, "ended_at": None} if status == "queued" else {"createdAt": 5}
                jobs.upsert({"id": status, "ref": "fixture", "mode": "ingest", "status": status,
                             **timing})
            writer_ready = Event()
            reader_finished = Event()

            def write():
                with db.transaction() as conn:
                    conn.execute("UPDATE download_jobs SET size=22 WHERE id='done'")
                    writer_ready.set()
                    assert reader_finished.wait(5)

            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(write)
                try:
                    assert writer_ready.wait(5)
                    with closing(db.connect()) as reader:
                        for pragma, expected in (("journal_mode", "wal"), ("synchronous", 1),
                                                 ("busy_timeout", 5000), ("foreign_keys", 1)):
                            assert reader.execute(f"PRAGMA {pragma}").fetchone()[0] == expected
                        sql = "SELECT size FROM download_jobs WHERE id='done'"
                        assert reader.execute(sql).fetchone()[0] is None
                        reader_finished.set()
                        pending.result(5)
                        assert reader.execute(sql).fetchone()[0] == 22
                finally:
                    reader_finished.set()
            db.close()
            db = Database(settings.db_file)
            jobs = JobRepo(db)
            assert jobs.interrupt_pending(ended_at=90) == 2
            for key, timestamp_key in (("queued", "ended_at"), ("running", "endedAt")):
                row = jobs.get(key)
                assert (row["status"], row["error"], row[timestamp_key]) == (
                    "error", "interrupted by restart", 90,
                )
            assert [jobs.get(key)["status"] for key in ("done", "error", "cancelled")] == [
                "done", "error", "cancelled",
            ]
            assert jobs.interrupt_pending(ended_at=91) == 0
        finally:
            db.close()

    def test_cli_version_cache_and_isolated_environment(self):
        settings = self.settings
        spawn = stub_cli_spawn(StubProcess(b"zlib 9.0-test\n"), StubProcess(b'{"ok": true}', b"diagnostics\n"))

        async def run():
            adapter = ZlibCliAdapter(settings, spawn=spawn)
            assert await asyncio.gather(adapter.version(), adapter.version()) == ["zlib 9.0-test"] * 2
            code, out, err = await adapter.run(
                ["profile"], account="account-1", domain="https://books.example",
                proxy_url="http://proxy.example:8080",
            )
            assert (code, parse_json(out), err) == (0, {"ok": True}, "diagnostics\n")
            with self.assertRaises(ValueError):
                await adapter.run(["profile"], account="../account")

        asyncio.run(run())
        assert spawn.await_count == 2
        call = spawn.await_args
        assert call.args[-1] == "profile"
        env = call.kwargs["env"]
        assert Path(env["HOME"]) == settings.accounts_dir / "account-1"
        assert env["ZLIB_DOMAIN"] == "https://books.example"
        assert env["ZLIB_DOWNLOAD_DIR"] == str(settings.download_dir)
        assert {env[key] for key in ("HTTP_PROXY", "https_proxy", "ALL_PROXY", "ZLIB_PROXY")} == {
            "http://proxy.example:8080"
        }


    def test_cli_terminates_timed_out_process_and_classifies_failure(self):
        settings = self.settings
        hung = StubProcess(returncode=None)
        denied = StubProcess(stderr=b"authorization failed: fixture-credential", returncode=3)
        spawn = stub_cli_spawn(hung, denied)

        async def run():
            adapter = ZlibCliAdapter(settings, spawn=spawn)
            with self.assertRaises(NetworkRetryableError):
                await adapter.run(["version"], timeout=0.01)
            with self.assertRaises(AuthExpiredError) as error:
                await adapter.run(["profile"])
            assert "fixture-credential" not in str(error.exception)

        asyncio.run(run())
        assert hung.killed and hung.reaped


    def test_cli_cancellation_during_spawn_reaps_process_before_closing_output(self):
        child = StubProcess(returncode=None)

        async def run():
            spawning = asyncio.Event()
            created = asyncio.Event()
            output_files = []

            async def spawn(*args, stdout, stderr, **kwargs):
                output_files.extend((stdout, stderr))
                spawning.set()
                await created.wait()
                return child

            adapter = ZlibCliAdapter(self.settings, spawn=spawn)
            command = asyncio.create_task(adapter.run(["profile"]))
            await asyncio.wait_for(spawning.wait(), timeout=1)
            try:
                command.cancel()
                await asyncio.sleep(0)
                assert not command.done()
                assert all(not stream.closed for stream in output_files)
            finally:
                created.set()
                with self.assertRaises(asyncio.CancelledError):
                    await command
            assert child.killed and child.reaped
            assert all(stream.closed for stream in output_files)

        asyncio.run(run())


    def test_cli_timeout_returns_while_descendant_still_has_output_handles(self):
        wrapper = self.tmp_path / "cli wrapper.py"
        started = self.tmp_path / "child-started"
        exited = self.tmp_path / "child-exited"
        release = self.tmp_path / "release-child"
        wrapper.write_text(
            """import subprocess
import sys
import time
from pathlib import Path

started, exited, release = map(Path, sys.argv[1:4])
if len(sys.argv) == 5:
    started.touch()
    deadline = time.monotonic() + 4
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    exited.touch()
else:
    subprocess.run([sys.executable, __file__, *sys.argv[1:], "child"], check=True)
""",
            encoding="utf-8",
        )
        command = [sys.executable, str(wrapper)]
        zlib_bin = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
        adapter = ZlibCliAdapter(replace(self.settings, zlib_bin=zlib_bin))

        async def run():
            try:
                with self.assertRaises(NetworkRetryableError):
                    await adapter.run(list(map(str, (started, exited, release))), timeout=1)
                assert started.exists(), "CLI wrapper did not start its descendant"
                assert not exited.exists(), "CLI timeout waited for descendant output handles"
            finally:
                release.touch()
                for _ in range(100):
                    if not started.exists() or exited.exists():
                        break
                    await asyncio.sleep(0.02)

        asyncio.run(run())
        assert exited.exists(), "The fixture descendant did not exit"


    def test_cli_cookie_file_and_noisy_json(self):
        tmp_path = self.tmp_path
        path = tmp_path / "cookies.txt"
        write_cookies(path, "books.example", "test-user", "test-key")
        lines = path.read_text(encoding="utf-8").splitlines()
        assert lines[0] == "# Netscape HTTP Cookie File"
        assert lines[1].split("\t") == [".books.example", "TRUE", "/", "TRUE", "0", "remix_userid", "test-user"]
        assert lines[2].split("\t")[-2:] == ["remix_userkey", "test-key"]
        with self.assertRaises(ValueError):
            write_cookies(path, "books.example", "test-user", "bad\nfield")
        assert path.read_text(encoding="utf-8").splitlines() == lines
        assert parse_json('noise [bad] info {"items": []}') == {"items": []}
        assert parse_json("[" * 50_000) is None


    def test_clash_switch_escapes_group_and_sets_header(self):
        requests = []

        def open_request(req, timeout):
            requests.append(req)
            group = {"type": "Selector", "now": "first", "all": ["first", "second"]}
            return BytesIO(json.dumps(group).encode() if req.get_method() == "GET" else b"")

        client = ClashClient("http://controller.example:9090", "test-secret",
                             opener=SimpleNamespace(open=open_request))
        assert client.switch_next("Region/A") == "second"
        assert [req.get_method() for req in requests] == ["GET", "PUT"]
        assert all(req.full_url.endswith("/proxies/Region%2FA") for req in requests)
        assert requests[0].get_header("Authorization") == "Bearer test-secret"
        assert json.loads(requests[1].data) == {"name": "second"}
