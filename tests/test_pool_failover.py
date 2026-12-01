import asyncio
import base64
import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from zweb.core.auth import make_basic_auth
from zweb.core.config import Settings
from zweb.core.errors import AuthExpiredError
from zweb.db.connection import Database
from zweb.db.repositories import CredentialRepo, PoolRepo
from zweb.db.schema import initialize_schema
from zweb.routers.pool import make_router
from zweb.services.pool_service import PoolService


class FakeProxy:
    def __init__(self, settings):
        self.settings = settings
        self.calls = []
        self.profiles = {}
        self.probes = 0
        self.max_probes = 0
        self.cli = self

    async def run_cli(self, args, *, timeout=90, account=None, domain=None):
        account_id = account.get("id") if isinstance(account, dict) else account
        self.calls.append((args[0], account_id, domain))
        if args[0] == "login":
            path = self.settings.accounts_dir / account_id / ".config" / "zlib" / "session.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"session":"new"}', encoding="utf-8")
        if args[0] == "profile":
            self.probes += 1
            self.max_probes = max(self.max_probes, self.probes)
            try:
                await asyncio.sleep(0.01)
                value = self.profiles.get(account_id, {"daily_remaining": 3, "daily_allowed": 5})
                if isinstance(value, Exception):
                    raise value
                return 0, json.dumps(value), ""
            finally:
                self.probes -= 1
        return 0, "", ""

    run = run_cli


@pytest.fixture
def pool_client(tmp_path):
    settings = Settings.from_env({
        "ZLIB_HOME": str(tmp_path / "home"),
        "ZLIB_DOWNLOAD_DIR": str(tmp_path / "downloads"),
        "ZWEB_USER": "operator",
        "ZWEB_PASS": "synthetic",
        "ZLIB_DOMAIN": "https://default.example",
    })
    db = Database(settings.db_file)
    initialize_schema(db)
    proxy = FakeProxy(settings)
    app = FastAPI()
    app.state.pool = PoolService(settings, db, proxy)
    app.include_router(make_router(make_basic_auth(settings)))
    token = base64.b64encode(b"operator:synthetic").decode("ascii")
    with TestClient(app, headers={"Authorization": f"Basic {token}"}) as client:
        yield client, settings, db, proxy
    db.close()


def add_account(db, settings, account_id, *, session=True, **fields):
    PoolRepo(db).upsert({
        "id": account_id, "domain": "https://owner.example", "label": "manual", **fields,
    })
    path = settings.accounts_dir / account_id / ".config" / "zlib" / "session.json"
    if session:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"session":"original"}', encoding="utf-8")
    return path


def test_pool_get_is_read_only_and_checks_session_file(pool_client):
    client, settings, db, proxy = pool_client
    add_account(db, settings, "available", dailyRemaining=2, dailyAllowed=5, lastCheckedAt=1)
    add_account(db, settings, "missing", session=False, hasSession=True, addedAt=1)
    before = PoolRepo(db).list()

    response = client.get("/api/pool")
    assert response.status_code == 200
    data = response.json()
    assert data["pruned"] == []
    rows = {row["id"]: row for row in data["accounts"]}
    assert rows["available"]["profile"]["daily_remaining"] == 2
    assert rows["available"]["hasSession"] is True
    assert rows["missing"]["hasSession"] is False
    assert rows["missing"]["ok"] is False
    assert proxy.calls == []
    assert PoolRepo(db).list() == before


def test_explicit_check_persists_profiles_with_bounded_concurrency(pool_client):
    client, settings, db, proxy = pool_client
    for index in range(12):
        add_account(db, settings, f"checking{index}", lastUsed=6)

    result = client.post("/api/pool/check").json()

    assert len(result["accounts"]) == 12
    assert 1 < proxy.max_probes < 12
    with db.transaction() as connection:
        state = connection.execute(
            "SELECT daily_remaining, daily_allowed, last_checked_at, last_used_at "
            "FROM pool_accounts WHERE id = 'checking0'"
        ).fetchone()
    assert tuple(state)[:2] == (3, 5)
    assert state["last_checked_at"] > 6
    assert state["last_used_at"] == 6
    assert client.get("/api/pool?refresh=1").json()["accounts"][0]["ok"] is True
    assert len(proxy.calls) == 24


def test_active_check_respects_grace_and_manual_prune_bypasses_it(pool_client):
    client, settings, db, proxy = pool_client
    stale = add_account(db, settings, "stale", addedAt=1)
    recent = add_account(db, settings, "recent", addedAt=time.time())
    for account_id in ("stale", "recent"):
        proxy.profiles[account_id] = AuthExpiredError("expired")

    result = client.post("/api/pool/check").json()

    assert [row["id"] for row in result["pruned"]] == ["stale"]
    assert [row["id"] for row in result["accounts"]] == ["recent"]
    assert result["accounts"][0]["failCount"] == 1
    assert recent.is_file() and not stale.exists()
    result = client.post("/api/pool/prune").json()
    assert result["ok"] is True and result["remaining"] == 0
    assert [row["id"] for row in result["pruned"]] == ["recent"]
    assert not recent.exists()


def test_accounts_view_masks_both_credential_field_names(pool_client):
    client, _, db, _ = pool_client
    CredentialRepo(db).upsert({
        "host": "owner.example", "userId": "12", "user_key": "0123456789abcdef",
        "userKey": "fedcba9876543210",
    })
    response = client.get("/api/accounts")
    assert response.status_code == 200
    assert "0123456789abcdef" not in response.text
    assert "fedcba9876543210" not in response.text
    assert response.json()["hosts"]["owner.example"] == {
        "count": 1,
        "sample": [{"host": "owner.example", "userId": "12", "userKey": "0123***cdef"}],
    }


def test_quick_add_host_and_fallback_credentials_with_isolated_staging(pool_client):
    client, settings, db, proxy = pool_client
    credentials = CredentialRepo(db)
    credentials.upsert({"host": "other.example", "userId": "99", "userKey": "fallbackkey1234"})

    # When allowFallbackCreds is False and no host creds exist, nothing is attempted
    res_no_fb = client.post(
        "/api/pool/quick-add",
        json={"domain": "https://Owner.Example/", "allowFallbackCreds": False},
    ).json()
    assert res_no_fb["account"] == "owner-example"
    assert res_no_fb["domain"] == "https://owner.example"
    assert res_no_fb["provisioned"] is False and res_no_fb["credTried"] == 0
    assert proxy.calls == []

    # When allowFallbackCreds is True, fallback credential provisions the account
    res_fb = client.post(
        "/api/pool/quick-add",
        json={"domain": "owner.example", "allowFallbackCreds": True},
    ).json()
    assert res_fb["provisioned"] is True
    assert res_fb["credSource"] == "fallback"
    assert res_fb["hasSession"] is True
    path = settings.accounts_dir / "owner-example" / ".config" / "zlib" / "session.json"
    assert path.read_text(encoding="utf-8") == '{"session":"new"}'


def test_quick_add_keeps_previous_session_if_candidate_has_zero_quota(pool_client):
    client, settings, db, proxy = pool_client
    session = add_account(db, settings, "owner-example")
    CredentialRepo(db).upsert({"host": "owner.example", "userId": "12", "userKey": "synthetic"})

    class ZeroQuotaProfiles(dict):
        def get(self, account_id, default=None):
            return {"daily_remaining": 0}

    proxy.profiles = ZeroQuotaProfiles()
    response = client.post("/api/pool/quick-add", json={"domain": "owner.example"})
    assert response.json()["provisioned"] is False
    assert response.json()["hasSession"] is True
    assert session.read_text(encoding="utf-8") == '{"session":"original"}'


def test_direct_login_and_pool_crud(pool_client):
    client, settings, _, _ = pool_client
    added = client.post("/api/pool/account", json={"id": "direct", "domain": "https://direct.example"}).json()
    assert added["ok"] and added["account"] == "direct"

    result = client.post("/api/login", json={"account": "direct", "domain": "https://direct.example"})
    assert result.json() == {"code": 0, "out": "", "err": "", "account": "direct"}
    direct = settings.accounts_dir / "direct" / ".config" / "zlib" / "session.json"
    assert direct.read_text(encoding="utf-8") == '{"session":"new"}'

    removed = client.post("/api/pool/remove", json={"id": "direct"}).json()
    assert removed["ok"] and removed["removed"] == "direct" and removed["total"] == 0


def test_deleting_pool_home_does_not_follow_account_link(pool_client, tmp_path):
    client, settings, db, _ = pool_client
    add_account(db, settings, "alias", session=False)
    outside = tmp_path / "outside"
    outside.mkdir()
    protected = outside / "important"
    protected.touch()
    settings.accounts_dir.mkdir(parents=True, exist_ok=True)
    link = settings.accounts_dir / "alias"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")

    result = client.delete("/api/pool/account/alias")
    assert result.status_code in (400, 409)
    assert protected.is_file()
    assert PoolRepo(db).get("alias") is not None


def test_pool_order_and_outcome_use_real_persistent_counters(pool_client):
    client, settings, db, _ = pool_client
    add_account(db, settings, "oldest", lastUsed=1)
    add_account(db, settings, "preferred", lastUsed=10)
    add_account(db, settings, "disabled", enabled=False)
    service = client.app.state.pool

    assert [row["id"] for row in service.ordered_accounts()] == ["oldest", "preferred"]
    assert [row["id"] for row in service.ordered_accounts(prefer="preferred")] == ["preferred", "oldest"]
    service.record_outcome("oldest", ok=False, error="temporary failure")
    assert PoolRepo(db).get("oldest")["failCount"] == 1
    assert service.ordered_accounts()[0]["id"] == "preferred"
    service.record_outcome("oldest", ok=True)
    assert PoolRepo(db).get("oldest")["failCount"] == 0
    assert service.status_counts() == {"total": 3, "enabled": 2, "withSession": 2}


def test_pool_auto_replenish_keeps_three_accounts_and_refills_on_prune(settings, fake_cli):
    from dataclasses import replace
    from unittest.mock import AsyncMock, Mock
    from zweb.db.connection import Database
    from zweb.db.schema import initialize_schema
    from zweb.services.pool_service import PoolService
    from zweb.services.proxy_service import ProxyService
    from zweb.services.sync_service import SyncService

    cfg = replace(
        settings,
        pool_target_size=3,
        pool_auto_replenish=True,
        pool_replenish_cooldown_sec=30,
    )
    db = Database(cfg.db_file)
    initialize_schema(db)
    try:
        proxy = ProxyService(cfg, db, fake_cli)
        pool = PoolService(cfg, db, proxy)
        probe = Mock(probe_domain=AsyncMock(return_value={
            "domain": "https://mirror.example",
            "host": "mirror.example",
            "ok": True,
            "verdict": "eapi",
        }))

        batch = [
            {"host": "mirror.example", "userId": f"100{i}", "userKey": f"key{i:04d}"}
            for i in range(1, 7)
        ]

        async def fake_provision(aid, host, accs, per_host=3):
            chosen = accs[0]
            sess = pool.account_home(aid) / ".config" / "zlib" / "session.json"
            sess.parent.mkdir(parents=True, exist_ok=True)
            sess.write_text("{}", encoding="utf-8")
            return True, {"daily_remaining": 10, "daily_allowed": 10}, chosen["userId"], ""

        pool.provision_host_account = fake_provision
        sync = SyncService(cfg, db, probe, pool=pool, proxy=proxy, fetcher=lambda n, w: list(batch))
        pool.set_on_pool_deficit(sync.request_replenish)

        async def scenario():
            # 1) Initial harvest fills 3 distinct slots even on a single reachable domain
            out = await sync.run_harvest_once(10, 2)
            assert len(out["fed"]) == 3
            assert pool.status_counts()["withSession"] == 3
            initial_ids = {a["id"] for a in pool.list_accounts()}
            assert len(initial_ids) == 3

            # 2) Pruning one account drops pool to 2 -> immediately triggers replenish back to 3
            victim = next(iter(initial_ids))
            deleted = pool._delete_account_entry(victim, "会话已失效", delete_home=True)
            assert deleted is True
            await sync.wait()
            assert pool.status_counts()["withSession"] == 3
            state = sync.state()["state"]
            assert state["targetSize"] == 3
            assert state["activeCount"] == 3
            assert state["autoReplenish"] is True
            assert state["lastReplenishReason"] == "会话已失效"

        asyncio.run(scenario())
    finally:
        db.close()


def test_v2_pool_grow_policy_and_live_logs(settings, fake_cli):
    from fastapi.testclient import TestClient
    from unittest.mock import AsyncMock, Mock
    from zweb.app import create_app

    app = create_app(settings, cli=fake_cli)
    batch = [
        {"host": "mirror.example", "userId": f"200{i}", "userKey": f"key{i:04d}"}
        for i in range(1, 12)
    ]
    app.state.probe = Mock(probe_domain=AsyncMock(return_value={
        "domain": "https://mirror.example",
        "host": "mirror.example",
        "ok": True,
        "verdict": "eapi",
    }))
    app.state.sync._probe = app.state.probe
    app.state.sync._fetcher = lambda n, w: list(batch)

    async def fake_provision(aid, host, accs, per_host=3):
        chosen = accs[0]
        sess = app.state.pool.account_home(aid) / ".config" / "zlib" / "session.json"
        sess.parent.mkdir(parents=True, exist_ok=True)
        sess.write_text("{}", encoding="utf-8")
        return True, {"daily_remaining": 10, "daily_allowed": 10}, chosen["userId"], ""

    app.state.pool.provision_host_account = fake_provision

    with TestClient(app) as client:
        # 1) Policy GET / POST persists dynamically (default minTarget=10, watchdogSec=60)
        pol0 = client.get("/api/pool/policy").json()["policy"]
        assert pol0["minTarget"] == 10
        assert pol0["watchdogSec"] == 60
        pol1 = client.post("/api/pool/policy", json={"minTarget": 3, "defaultAddCount": 3, "watchdogSec": 180}).json()["policy"]
        assert pol1["minTarget"] == 3
        assert pol1["watchdogSec"] == 180

        # 2) First grow: 0 -> 3 (slot-1..slot-3)
        r1 = client.post("/api/pool/replenish", json={"mode": "grow", "addCount": 3}).json()
        assert r1["ok"] is True and r1["started"] is True
        for _ in range(50):
            lv = client.get("/api/pool/logs").json()
            if not lv["running"]:
                break
            time.sleep(0.05)
        assert lv["alive"] == 3
        assert len(lv["logs"]) >= 4
        cursor = lv["lastId"]
        ids1 = {a["id"] for a in client.get("/api/pool").json()["accounts"]}
        assert ids1 == {"slot-1", "slot-2", "slot-3"}

        # 3) Second grow when already at 3 -> expands to 6 (slot-1..slot-6)
        r2 = client.post("/api/pool/replenish", json={"mode": "grow", "addCount": 3}).json()
        assert r2["ok"] is True and r2["started"] is True
        for _ in range(50):
            lv2 = client.get(f"/api/pool/logs?after_id={cursor}").json()
            if not lv2["running"]:
                break
            time.sleep(0.05)
        assert lv2["alive"] == 6
        assert len(lv2["logs"]) >= 3
        ids2 = {a["id"] for a in client.get("/api/pool").json()["accounts"]}
        assert ids2 == {"slot-1", "slot-2", "slot-3", "slot-4", "slot-5", "slot-6"}

        # 4) Clear logs works cleanly
        assert client.post("/api/pool/logs/clear").json()["ok"] is True
        assert client.get("/api/pool/logs").json()["logs"] == []


def test_shared_pool_watchdog_prunes_zero_quota_and_keeps_10_alive(settings, fake_cli):
    from dataclasses import replace
    from unittest.mock import AsyncMock, Mock
    from zweb.db.connection import Database
    from zweb.db.schema import initialize_schema
    from zweb.services.pool_service import PoolService
    from zweb.services.proxy_service import ProxyService
    from zweb.services.sync_service import SyncService

    cfg = replace(
        settings,
        pool_target_size=10,
        pool_auto_replenish=True,
        pool_watchdog_sec=60,
        prune_grace_sec=300,
    )
    db = Database(cfg.db_file)
    initialize_schema(db)
    try:
        proxy = ProxyService(cfg, db, fake_cli)
        pool = PoolService(cfg, db, proxy)
        probe = Mock(probe_domain=AsyncMock(return_value={
            "domain": "https://mirror.example",
            "host": "mirror.example",
            "ok": True,
            "verdict": "eapi",
        }))
        batch = [
            {"host": "mirror.example", "userId": f"900{i}", "userKey": f"key{i:04d}"}
            for i in range(1, 30)
        ]

        async def fake_provision(aid, host, accs, per_host=3):
            chosen = accs[0]
            sess = pool.account_home(aid) / ".config" / "zlib" / "session.json"
            sess.parent.mkdir(parents=True, exist_ok=True)
            sess.write_text("{}", encoding="utf-8")
            return True, {"daily_remaining": 10, "daily_allowed": 10}, chosen["userId"], ""

        pool.provision_host_account = fake_provision
        sync = SyncService(cfg, db, probe, pool=pool, proxy=proxy, fetcher=lambda n, w: list(batch))
        pool.set_on_pool_deficit(sync.request_replenish)

        # Simulate external consumption: slot-1 hits 0/10, slot-2 drops 10->4
        quota_map = {f"slot-{i}": 10 for i in range(1, 20)}

        async def fake_run_cli(args, timeout=40, account=None, domain=None):
            aid = account["id"] if isinstance(account, dict) else str(account or "")
            left = quota_map.get(aid, 10)
            return 0, json.dumps({"daily_remaining": left, "daily_allowed": 10}), ""

        proxy.run_cli = fake_run_cli

        async def scenario():
            # 1) Startup sweep fills active pool to 10 AND pre-warms standby pool to 5!
            res1 = await sync.run_watchdog_sweep(first=True)
            assert res1["alive"] == 10
            assert pool.healthy_count(tier="active") == 10
            assert pool.healthy_count(tier="standby") == 5

            # 2) External users drain slot-1 to 0/10 and slot-2 to 4/10
            quota_map["slot-1"] = 0
            quota_map["slot-2"] = 4
            rev_before = sync.logs_view()["watchdog"]["poolRevision"]
            res2 = await sync.run_watchdog_sweep(first=False)
            # slot-1 pruned immediately, standby promoted in <10ms, and standby refilled back to 5!
            assert res2["pruned"] == 1
            assert res2["drops"] == 1
            assert res2["replenished"] is True
            assert res2["alive"] == 10
            assert pool.healthy_count(tier="active") == 10
            assert pool.healthy_count(tier="standby") == 5
            lv = sync.logs_view()
            assert lv["watchdog"]["poolRevision"] > rev_before
            assert lv["watchdog"]["standbyReady"] == 5
            assert any("外部" in e["message"] for e in lv["logs"])
            assert any("秒级晋升热备槽位" in e["message"] for e in lv["logs"])

        asyncio.run(scenario())
    finally:
        db.close()
