import hashlib
import json
import os
import sqlite3
import stat
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

from zweb.db import (
    CredentialRepo,
    Database,
    DomainRepo,
    JobRepo,
    KvRepo,
    PoolRepo,
    ProxyRepo,
    initialize_schema,
)
from zweb.db import migrate_json
from zweb.db.migrate_json import MigrationError, migrate_legacy_json


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.root = getattr(self, "_pytest_tmp_path", None)
        if self.root is None:
            temporary = TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            self.root = Path(temporary.name)
        self.db = Database(self.root / "state.db")
        self.addCleanup(self.db.close)
        initialize_schema(self.db)
        self.sources = {
            "pool": {
                "accounts": [
                    {
                        "id": "a1", "domain": "https://entry.example", "label": "entry",
                        "enabled": False, "credSource": "direct", "credUserId": "42",
                        "hasSession": True, "daily_remaining": 3, "daily_allowed": 10,
                        "email": "example@example.test", "failCount": 2, "lastError": "timeout",
                        "addedAt": 10.5, "lastUsed": 11, "lastOk": 12, "lastCheckedAt": 13,
                        "extension": {"保留": [1, None]},
                    },
                ],
                "poolMetadata": ["example"],
            },
            "proxies": {
                "enabled": True, "mode": "clash",
                "clash": {"enabled": True, "secret": "synthetic", "extension": [1]},
                "proxies": [
                    {
                        "id": "p1", "url": "socks5://u:example@proxy.example:8080",
                        "label": "test", "enabled": True, "failCount": 2, "latencyMs": 45,
                        "lastError": "", "lastUsed": 20, "lastOk": 21, "extension": [None],
                    },
                ],
                "otherSetting": "preserve",
            },
            "ui_update": {
                "config": {"githubToken": "synthetic", "sourceType": "direct", "other": 2},
                "cached": {"remoteFiles": {"gateway": {}}, "unknown": {"state": True}},
                "metadata": [3],
            },
            "domains": {
                "latest": {
                    "entries": {
                        "entry.example": {"host": "entry.example", "accounts": [], "extra": True},
                    },
                    "officialDomains": ["official.example"],
                    "checked": [
                        {"domain": "https://entry.example", "ok": True, "verdict": "eapi"},
                        {
                            "domain": "https://official.example", "ok": False,
                            "verdict": "blocked", "checkedAt": 29,
                        },
                    ],
                    "ok": ["https://entry.example", "https://ok-only.example"],
                    "finishedAt": 30, "unknownRunField": 42,
                },
                "history": [{"finishedAt": 25, "entries": {"old.example": {"extra": 3}}}],
                "metadata": {"extension": True},
            },
            "accounts": {
                "accounts": [
                    {
                        "host": "entry.example", "userId": "007", "userKey": "synthetic",
                        "foundAt": 31, "unknown": ["preserve"],
                    },
                    {"host": "entry.example", "userId": 8, "userKey": "synthetic2"},
                ],
                "count": 2, "repositoryVersion": 3,
            },
        }
        self.paths = {
            name: self.root / "legacy" / (name + ".json")
            for name in self.sources
        }
        self.settings = SimpleNamespace(**{name + "_file": path for name, path in self.paths.items()})
        self.paths["pool"].parent.mkdir()
        for name, source in self.sources.items():
            self.write_source(name, source)

    def write_source(self, name, value):
        self.paths[name].write_bytes(json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n")

    def backup(self, name):
        path = self.paths[name]
        return path.with_name(path.name + ".migrated.bak")

    def assert_all_originals(self):
        for name, path in self.paths.items():
            self.assertTrue(path.is_file(), name)
            self.assertFalse(self.backup(name).exists(), name)

    def test_connections_enforce_pragmas_and_roll_back_failed_transactions(self):
        with self.assertRaisesRegex(RuntimeError, "fail before commit"):
            with self.db.transaction() as connection:
                connection.execute("INSERT INTO kv_settings VALUES (?, ?, ?)", ("test", '"value"', 0))
                raise RuntimeError("fail before commit")
        with closing(self.db.connect()) as independent:
            result = {
                pragma: independent.execute("PRAGMA " + pragma).fetchone()[0]
                for pragma in ("journal_mode", "synchronous", "busy_timeout", "foreign_keys")
            }
            self.assertEqual(result, {
                "journal_mode": "wal", "synchronous": 1, "busy_timeout": 5000, "foreign_keys": 1,
            })
            self.assertIsNone(KvRepo(self.db).get("test"))
            self.db.close()
            self.assertEqual(independent.execute("SELECT 1").fetchone()[0], 1)
        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")

    def test_migrates_all_fields_and_archives_byte_exactly_across_two_starts(self):
        contents = {name: path.read_bytes() for name, path in self.paths.items()}
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        self.assertEqual(PoolRepo(self.db).get("a1"), self.sources["pool"]["accounts"][0])
        self.assertEqual(ProxyRepo(self.db).get("p1"), self.sources["proxies"]["proxies"][0])
        self.assertEqual(
            CredentialRepo(self.db).get("entry.example", "007"),
            self.sources["accounts"]["accounts"][0],
        )
        self.assertEqual(CredentialRepo(self.db).get("entry.example", "8")["userId"], 8)
        self.assertEqual(DomainRepo(self.db).get("entry.example")["checkedAt"], 30)
        with closing(self.db.connect()) as connection:
            self.assertEqual(tuple(connection.execute(
                "SELECT enabled, has_session, daily_remaining, daily_allowed, cred_user_id, "
                "added_at, fail_count, last_checked_at FROM pool_accounts"
            ).fetchone()), (0, 1, 3, 10, "42", 10.5, 2, 13.0))
            self.assertEqual(tuple(connection.execute(
                "SELECT latency_ms, last_used_at, last_ok_at FROM proxies"
            ).fetchone()), (45, 20.0, 21.0))
            self.assertEqual([tuple(row) for row in connection.execute(
                "SELECT host, official, ok, verdict, checked_at FROM discovered_domains ORDER BY host"
            )], [
                ("entry.example", 0, 1, "eapi", 30.0),
                ("official.example", 1, 0, "blocked", 29.0),
                ("ok-only.example", 0, 1, None, None),
            ])
            self.assertEqual([tuple(row) for row in connection.execute(
                "SELECT host, user_id, found_at FROM credential_cache ORDER BY user_id"
            )], [("entry.example", "007", 31.0), ("entry.example", "8", None)])
        kv = KvRepo(self.db)
        self.assertEqual(kv.get("proxy_config"), {"enabled": True, "mode": "clash"})
        self.assertEqual(kv.get("clash_config"), self.sources["proxies"]["clash"])
        self.assertEqual(kv.get("ui_update_config"), self.sources["ui_update"]["config"])
        self.assertEqual(kv.get("ui_update_cached"), self.sources["ui_update"]["cached"])
        self.assertEqual(kv.get("harvest_runs"), self.sources["domains"]["history"])
        self.assertEqual(kv.get("harvest_latest"), self.sources["domains"]["latest"])
        self.assertEqual(kv.get("legacy_json_migrated"), 1)
        self.assertEqual(kv.get("legacy_json_archive_complete"), 1)
        for name, source in self.sources.items():
            self.assertEqual(kv.get("legacy_json_source." + name), source)
            self.assertFalse(self.paths[name].exists(), name)
            self.assertEqual(self.backup(name).read_bytes(), contents[name])
        self.db.close()
        with closing(Database(self.root / "state.db")) as reopened:
            initialize_schema(reopened)
            self.assertFalse(migrate_legacy_json(reopened, self.settings))
            self.assertEqual(len(PoolRepo(reopened).list()), 1)

    def test_supports_list_shaped_pool_and_missing_sources(self):
        self.write_source("pool", [{"id": "old-shape", "lastUsed": 7}])
        for name, path in self.paths.items():
            if name != "pool":
                path.unlink()
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        self.assertEqual(PoolRepo(self.db).get("old-shape"), {"id": "old-shape", "lastUsed": 7})
        self.assertEqual(KvRepo(self.db).get("legacy_json_source.pool"),
                         [{"id": "old-shape", "lastUsed": 7}])
        self.assertFalse(migrate_legacy_json(self.db, self.settings))

    def test_windows_bom_sources_preserve_snapshot_and_archive_bytes(self):
        source = self.paths["pool"]
        contents = b"\xef\xbb\xbf" + source.read_bytes()
        source.write_bytes(contents)
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        settings = KvRepo(self.db)
        self.assertEqual(settings.get("legacy_json_source.pool"), self.sources["pool"])
        self.assertEqual(settings.get("legacy_json_manifest")["pool"]["sha256"],
                         hashlib.sha256(contents).hexdigest())
        self.assertEqual(self.backup("pool").read_bytes(), contents)

    def test_busy_checkpoint_preserves_sources_until_committed_import_is_durable(self):
        with closing(self.db.connect()) as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT COUNT(*) FROM kv_settings").fetchone()
            with self.assertRaisesRegex(MigrationError, "checkpoint"):
                migrate_legacy_json(self.db, self.settings)
            self.assert_all_originals()
            self.assertEqual(KvRepo(self.db).get("legacy_json_migrated"), 1)
            self.assertIsNone(KvRepo(self.db).get("legacy_json_archive_complete"))
        self.assertTrue(migrate_legacy_json(self.db, self.settings))

    def test_domain_aliases_merge_without_losing_port_qualified_identities(self):
        latest = self.sources["domains"]["latest"]
        latest["entries"]["entry.example:443"] = {"host": "entry.example:443"}
        latest["checked"].extend([
            {
                "domain": "https://ENTRY.example", "host": "ENTRY.example", "ok": False,
                "verdict": "unknown", "checkedAt": 32,
            },
            {
                "domain": "https://entry.example:443", "host": "entry.example", "ok": False,
                "verdict": "blocked", "checkedAt": 35,
            },
        ])
        self.sources["accounts"]["accounts"].append({
            "host": "ENTRY.example:443", "userId": "007", "userKey": "separate synthetic key",
        })
        self.sources["accounts"]["count"] += 1
        self.write_source("domains", self.sources["domains"])
        self.write_source("accounts", self.sources["accounts"])
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        domains = DomainRepo(self.db)
        self.assertEqual(domains.get("ENTRY.example")["verdict"], "eapi")
        self.assertEqual(domains.get("entry.example:443")["verdict"], "blocked")
        self.assertEqual(KvRepo(self.db).get("harvest_latest")["checked"], latest["checked"])
        credentials = CredentialRepo(self.db)
        self.assertEqual(credentials.get("entry.example", "007")["userKey"], "synthetic")
        self.assertEqual(credentials.get("entry.example:443", "007")["userKey"],
                         "separate synthetic key")

    def test_credential_cache_preserves_trailing_dot_and_explicit_port_digits(self):
        hosts = ("entry.example", "entry.example.", "entry.example:443", "entry.example:0443")
        entries = [
            {"host": host, "userId": "007", "userKey": f"synthetic{number}"}
            for number, host in enumerate(hosts, start=1)
        ]
        self.write_source("accounts", {"accounts": entries, "count": len(entries)})
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        repo = CredentialRepo(self.db)
        self.assertCountEqual(repo.list(), entries)
        for entry in entries:
            host = entry["host"].upper()
            self.assertEqual(repo.get(host, "007"), entry)
            self.assertEqual(repo.list(host="https://" + host), [entry])
        for invalid in ("https://name@entry.example", "https://entry.example:443x"):
            with self.assertRaisesRegex(ValueError, "invalid host"):
                repo.get(invalid, "007")

    @unittest.skipUnless(os.name == "posix", "POSIX file modes")
    def test_new_database_and_wal_sidecars_are_owner_access_only(self):
        for path in (
            self.db.path, self.db.path.with_name("state.db-wal"), self.db.path.with_name("state.db-shm"),
        ):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path.name)
        self.db.close()
        self.db.path.chmod(0o640)
        with closing(Database(self.db.path)) as existing:
            initialize_schema(existing)
            self.assertEqual(stat.S_IMODE(existing.path.stat().st_mode), 0o640)

    def test_interruption_before_commit_reimports_and_leaves_sources_intact(self):
        store = migrate_json._write_import

        def write_then_interrupt(*args):
            store(*args)
            raise RuntimeError("before commit")

        with patch.object(migrate_json, "_write_import", side_effect=write_then_interrupt):
            with self.assertRaisesRegex(RuntimeError, "before commit"):
                migrate_legacy_json(self.db, self.settings)
        self.assert_all_originals()
        self.assertIsNone(KvRepo(self.db).get("legacy_json_migrated"))
        self.assertIsNone(PoolRepo(self.db).get("a1"))
        self.assertTrue(migrate_legacy_json(self.db, self.settings))

    def test_interruption_after_commit_reverifies_without_reimporting(self):
        with patch.object(migrate_json, "_verify_import", side_effect=RuntimeError("after commit")):
            with self.assertRaisesRegex(RuntimeError, "after commit"):
                migrate_legacy_json(self.db, self.settings)
        self.assert_all_originals()
        self.assertEqual(KvRepo(self.db).get("legacy_json_migrated"), 1)
        self.assertIsNone(KvRepo(self.db).get("legacy_json_archive_complete"))
        self.assertIsNotNone(PoolRepo(self.db).get("a1"))
        with patch.object(migrate_json, "_write_import", side_effect=AssertionError("reimport")):
            self.assertTrue(migrate_legacy_json(self.db, self.settings))

    def test_interruption_during_archive_reuses_verified_backups(self):
        archive = migrate_json._archive_file
        archived = []

        def archive_then_interrupt(source):
            archive(source)
            archived.append(source.path)
            if len(archived) == 2:
                raise RuntimeError("partway through archive")

        with patch.object(migrate_json, "_archive_file", side_effect=archive_then_interrupt):
            with self.assertRaisesRegex(RuntimeError, "partway through archive"):
                migrate_legacy_json(self.db, self.settings)
        self.assertEqual(sum(self.backup(name).exists() for name in self.paths), 2)
        self.assertEqual(sum(path.exists() for path in self.paths.values()), 3)
        self.assertIsNone(KvRepo(self.db).get("legacy_json_archive_complete"))
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        self.assertTrue(all(self.backup(name).exists() for name in self.paths))

    def test_interruption_between_link_and_unlink_reuses_same_file(self):
        source_path = self.paths["pool"]
        unlink = Path.unlink

        def stop_unlink(path, *args, **kwargs):
            if path == source_path:
                raise RuntimeError("before unlink")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", stop_unlink):
            with self.assertRaisesRegex(RuntimeError, "before unlink"):
                migrate_legacy_json(self.db, self.settings)
        self.assertTrue(source_path.samefile(self.backup("pool")))
        self.assertTrue(migrate_legacy_json(self.db, self.settings))
        self.assertFalse(source_path.exists())
        self.assertTrue(self.backup("pool").exists())

    def test_malformed_json_rolls_back_and_leaves_all_sources_intact(self):
        self.paths["accounts"].write_bytes(b'{"accounts": [}')
        with self.assertRaisesRegex(MigrationError, "accounts"):
            migrate_legacy_json(self.db, self.settings)
        self.assert_all_originals()
        self.assertIsNone(PoolRepo(self.db).get("a1"))
        self.assertIsNone(KvRepo(self.db).get("legacy_json_migrated"))

    def test_conflicting_legacy_keys_roll_back_and_preserve_files(self):
        self.write_source("accounts", {"accounts": [
            {"host": "entry.example", "userId": 7, "userKey": "first"},
            {"host": "entry.example", "userId": "7", "userKey": "second"},
        ]})
        with self.assertRaisesRegex(MigrationError, "duplicate"):
            migrate_legacy_json(self.db, self.settings)
        self.assert_all_originals()
        self.assertIsNone(KvRepo(self.db).get("legacy_json_migrated"))

    def test_changed_source_after_commit_prevents_archiving_any_source(self):
        with patch.object(migrate_json, "_verify_import", side_effect=RuntimeError("after commit")):
            with self.assertRaises(RuntimeError):
                migrate_legacy_json(self.db, self.settings)
        self.write_source("ui_update", {"config": {"sourceType": "manifest"}})
        with self.assertRaisesRegex(MigrationError, "ui_update.*changed"):
            migrate_legacy_json(self.db, self.settings)
        self.assert_all_originals()
        self.assertIsNone(KvRepo(self.db).get("legacy_json_archive_complete"))

    def test_changed_projection_after_commit_prevents_archiving_any_source(self):
        with patch.object(migrate_json, "_verify_import", side_effect=RuntimeError("after commit")):
            with self.assertRaises(RuntimeError):
                migrate_legacy_json(self.db, self.settings)
        with self.db.transaction() as connection:
            connection.execute("UPDATE pool_accounts SET fail_count = 9 WHERE id = 'a1'")
        with self.assertRaisesRegex(MigrationError, "pool_accounts"):
            migrate_legacy_json(self.db, self.settings)
        self.assert_all_originals()

    def test_existing_backup_is_never_overwritten_or_adopted(self):
        self.backup("domains").write_bytes(b"existing backup")
        with self.assertRaisesRegex(MigrationError, "domains.*backup"):
            migrate_legacy_json(self.db, self.settings)
        self.assertEqual(self.backup("domains").read_bytes(), b"existing backup")
        self.assertTrue(all(path.exists() for path in self.paths.values()))
        self.assertIsNone(KvRepo(self.db).get("legacy_json_migrated"))

    def test_concurrent_migrators_serialize_import_and_archive(self):
        def migrate():
            with closing(Database(self.root / "state.db")) as database:
                return migrate_legacy_json(database, self.settings)

        with ThreadPoolExecutor(2) as workers:
            self.assertEqual(sorted(workers.map(lambda _: migrate(), range(2))), [False, True])
        self.assertEqual(len(PoolRepo(self.db).list()), 1)
        self.assertTrue(all(self.backup(name).exists() for name in self.paths))

    def test_concurrent_first_boots_initialize_new_database(self):
        with ThreadPoolExecutor(2) as workers:
            for attempt in range(12):
                barrier = Barrier(2)
                path = self.root / str(attempt) / "state.db"

                def initialize(_):
                    with closing(Database(path)) as database:
                        barrier.wait()
                        initialize_schema(database)

                list(workers.map(initialize, range(2)))

    def test_job_interruption_preserves_terminal_jobs_and_updates_pending_jobs(self):
        jobs = JobRepo(self.db)
        for status in ("queued", "running", "done", "error", "cancelled"):
            jobs.upsert({
                "id": status, "status": status, "ref": "ref", "mode": "both",
                "fileName": "book.epub", "createdAt": 2.5, "ingested": status == "done",
                "extra": {"preserve": True},
            })
        before = {status: jobs.get(status) for status in ("done", "error", "cancelled")}
        self.assertEqual(jobs.interrupt_pending(ended_at=17.5), 2)
        for status in ("queued", "running"):
            current = jobs.get(status)
            self.assertEqual(current["status"], "error")
            self.assertEqual(current["error"], "interrupted by restart")
            self.assertEqual(current["endedAt"], 17.5)
            self.assertEqual(current["fileName"], "book.epub")
            self.assertEqual(current["extra"], {"preserve": True})
        for status, original in before.items():
            self.assertEqual(jobs.get(status), original)
        with closing(self.db.connect()) as connection:
            self.assertEqual(tuple(connection.execute(
                "SELECT status, file_name, ingested, created_at, ended_at FROM download_jobs "
                "WHERE id = 'running'"
            ).fetchone()), ("error", "book.epub", 0, 2.5, 17.5))
        self.assertEqual(jobs.interrupt_pending(), 0)


if __name__ == "__main__":
    unittest.main()
