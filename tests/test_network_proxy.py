import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from zweb.app import create_app
from zweb.core.errors import AuthExpiredError, NetworkRetryableError
from zweb.db import Database, DomainRepo, KvRepo, PoolRepo, initialize_schema
from zweb.services.probe_service import ProbeService, classify
from zweb.services.proxy_service import ProxyService
from zweb.services.sync_service import SyncService


def test_network_route_contract_cached_status_and_static_headers(app_client, settings):
    client, cli = app_client
    before = cli.run.await_count, cli.version.await_count
    for _ in range(2):
        status = client.get("/api/status").json()
        assert status["version"] == "zlib fixture"
        assert status["pool"] == {"total": 0, "enabled": 0, "withSession": 0}
        assert set(status) == {
            "version", "domain", "loggedIn", "profile", "downloadDir", "sessionFile", "pool", "jobs",
        }
    assert (cli.run.await_count, cli.version.await_count) == before
    assert set(client.get("/api/domains").json()) >= {"latest", "history", "ok", "note"}
    assert client.post("/api/probe-pool").json() == {"results": []}
    assert client.get("/api/harvest-log").json() == {"runs": []}
    hs = client.get("/api/harvest-state").json()
    assert hs["runs"] == []
    assert hs["state"]["running"] is False
    assert hs["state"]["targetSize"] == 10
    assert hs["state"]["autoReplenish"] is True
    assert client.get("/healthz").json() == {"ok": True}

    idx = client.get("/")
    assert idx.status_code == 200
    assert idx.headers.get("cache-control") == "no-store"

    (settings.static_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")
    asset = client.get("/static/app.js")
    assert asset.status_code == 200
    assert asset.headers.get("cache-control") == "no-cache"


@pytest.mark.parametrize(("status", "headers", "body", "expected"), [
    (200, {"Content-Type": "application/json"}, json.dumps({"payload": "x" * 1600}).encode(), "eapi"),
    (403, {"CF-RAY": "fixture"}, b"<html>Just a moment</html>", "cloudflare"),
    (307, {"Server": "DiamWall"}, b"", "diamwall"),
    (200, {}, b"<!DOCTYPE html>", "navsite"),
    (404, {}, b"", "notfound"),
    (None, {}, b"", "blocked"),
    (418, {}, b"", "unknown"),
])
def test_probe_classification(status, headers, body, expected):
    assert classify(status, headers, body) == expected


def test_probe_refuses_internal_targets_and_reports_fake_ip():
    fetch = Mock(return_value=(200, {"Content-Type": "application/json"}, b'{"success":1,"domains":["a.example"]}', ""))
    resolver = Mock(return_value=["198.18.0.5"])
    probe = ProbeService(resolver=resolver, fetch=fetch)
    assert asyncio.run(probe.probe_domain("127.0.0.1"))["verdict"] == "blocked"
    assert asyncio.run(probe.probe_domain("127.0.0.1", allow_fake_ip=True))["verdict"] == "blocked"
    resolver.assert_not_called()
    result = asyncio.run(probe.probe_domain("books.example"))
    assert result["fakeIp"] is True and result["ok"] is False
    fetch.assert_not_called()
    tun_result = asyncio.run(probe.probe_domain("books.example", allow_fake_ip=True))
    assert tun_result["fakeIp"] is True and tun_result["ok"] is True and tun_result["verdict"] == "eapi"
    assert fetch.call_count == 2


def test_proxies_store_redact_and_reject_unsupported_schemes(app_client):
    client, _ = app_client
    assert client.post("/api/proxies/config", json={"enabled": True, "mode": "pool"}).status_code == 200
    created = client.post("/api/proxies/add", json={
        "id": "primary", "url": "http://fixture:pw-example@proxy.example:8080",
    }).json()
    assert created["ok"] and "pw-example" not in str(created)
    assert client.get("/api/proxies").json()["activeUrl"] == "http://fixture:***@proxy.example:8080"
    for url in ("file:///etc/passwd", "ftp://example.org", "http://"):
        assert client.post("/api/proxies/add", json={"url": url}).status_code == 400
    assert client.post("/api/proxies/remove", json={"id": "primary"}).json()["removed"] == 1


def test_clash_secret_retention_and_group_query(app_client, monkeypatch):
    client, _ = app_client
    factory = Mock()
    factory.return_value.list_groups.return_value = [{"name": "test", "type": "Selector", "now": "d", "count": 2}]
    monkeypatch.setattr("zweb.services.proxy_service.ClashClient", factory)
    cfg = {"enabled": True, "mode": "clash", "clash": {
        "api": "http://controller.example:9090", "group": "test", "secret": "fixture-only",
        "proxyUrl": "http://proxy.example:8091",
    }}
    assert client.post("/api/proxies/config", json=cfg).json()["clash"]["secret"] == "***"
    for value in ("", "***"):
        cfg["clash"]["secret"] = value
        assert client.post("/api/proxies/config", json=cfg).json()["clash"]["hasSecret"]
    assert client.get("/api/proxies/clash-groups").json()["groups"][0]["count"] == 2
    factory.assert_called_with("http://controller.example:9090", "fixture-only")


def test_proxy_rotation_only_for_transport_errors(settings):
    db = Database(settings.db_file)
    try:
        initialize_schema(db)
        cli = Mock(run=AsyncMock(side_effect=[
            NetworkRetryableError("network unreachable"), (0, "ok", ""), AuthExpiredError("authentication expired"),
        ]))
        proxy = ProxyService(settings, db, cli)
        proxy.configure(True, "pool", {})
        proxy.add("http://one.example:80", "", "first", True)
        proxy.add("http://two.example:80", "", "second", True)
        assert asyncio.run(proxy.run_cli(["search", "fixture"]))[1] == "ok"
        assert [x.kwargs["proxy_url"] for x in cli.run.await_args_list] == [
            "http://one.example:80", "http://two.example:80",
        ]
        with pytest.raises(AuthExpiredError):
            asyncio.run(proxy.run_cli(["profile"]))
        assert cli.run.await_count == 3
    finally:
        db.close()


def test_sync_uses_approved_domains_and_keeps_the_old_history_shape(settings):
    db = Database(settings.db_file)
    try:
        initialize_schema(db)
        PoolRepo(db).upsert({"id": "fixture", "domain": "https://books.example"})
        probe = Mock(probe_domain=AsyncMock(return_value={
            "domain": "https://books.example", "host": "books.example", "ok": True, "verdict": "eapi",
        }))
        sync = SyncService(settings, db, probe)

        async def run():
            assert sync.start(20, 4)["started"]
            assert not sync.start(20, 4)["ok"]
            await sync.wait()
            assert sync.state()["state"]["running"] is False

        asyncio.run(run())
        probe.probe_domain.assert_awaited_once_with("https://books.example")
        assert sync.domains()["ok"] == ["https://books.example"]
        assert sync.domains()["historyCount"] == 1
        assert sync.state()["runs"][0]["code"] == 0
        assert DomainRepo(db).get("books.example")["ok"] is True
        assert KvRepo(db).get("harvest_latest")["accounts"] == []
    finally:
        db.close()


def test_application_starts_automatic_sync_only_when_enabled(settings, monkeypatch, fake_cli):
    started = []

    async def marker(self):
        started.append(True)
        await asyncio.Event().wait()

    monkeypatch.setattr(SyncService, "periodic", marker)
    with TestClient(create_app(settings, cli=fake_cli)) as client:
        assert client.get("/healthz").status_code == 200
    assert not started
    with TestClient(create_app(replace(settings, harvest_enabled=True), cli=fake_cli)) as client:
        assert client.get("/healthz").status_code == 200
    assert started == [True]
