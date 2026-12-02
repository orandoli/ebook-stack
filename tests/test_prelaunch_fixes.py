"""Regression tests for pre-launch security, reliability, and UX bug fixes."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from zweb.app import create_app
from zweb.db.connection import Database
from zweb.db.schema import initialize_schema
from zweb.routers.search_dl import _SafeCoverRedirectHandler, _validate_cover_url
from zweb.services.event_log import PoolEventLogger
from zweb.services.probe_service import ProbeService
from zweb.services.proxy_service import ProxyService


def test_event_log_hydrate_reloads_persisted_sqlite_logs(tmp_path):
    db = Database(tmp_path / "state.db")
    initialize_schema(db)
    try:
        logger1 = PoolEventLogger(db)
        e1 = logger1.info("pool", "boot ok")
        e2 = logger1.warn("watchdog", "slot expired")

        # Fresh instance (simulating container restart) must hydrate from SQLite
        logger2 = PoolEventLogger(db)
        logger2.hydrate()
        items, last_id = logger2.list_after(0)
        assert [x["message"] for x in items] == ["boot ok", "slot expired"]
        assert last_id == e2["id"]
        assert e1["id"] < e2["id"]
    finally:
        db.close()


def test_index_requires_basic_auth_when_configured_while_healthz_stays_open(settings, fake_cli):
    auth_settings = replace(settings, username="admin", password="s3cret-password")
    with TestClient(create_app(auth_settings, cli=fake_cli)) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/").status_code == 401
        assert client.get("/", auth=("admin", "wrong")).status_code == 401
        ok_res = client.get("/", auth=("admin", "s3cret-password"))
        assert ok_res.status_code == 200


def test_cover_proxy_blocks_ssrf_and_redirects_to_private_ips(app_client, monkeypatch):
    client, _ = app_client
    # Direct private IP blocked
    with pytest.raises(HTTPException) as exc:
        _validate_cover_url("http://127.0.0.1:8090/api/status")
    assert exc.value.status_code == 403

    # Redirect handler blocks redirect to loopback / metadata IP
    handler = _SafeCoverRedirectHandler()
    with pytest.raises(HTTPException) as exc2:
        handler.redirect_request(None, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")
    assert exc2.value.status_code == 403

    # Route calls proxy_svc.active_proxy_url() and sets hardened response headers
    seen = {}

    def fake_fetch(url: str, proxy_url: str = ""):
        seen["url"] = url
        seen["proxy_url"] = proxy_url
        return b"\x89PNG\r\n\x1a\n", "image/png"

    monkeypatch.setattr("zweb.routers.search_dl._fetch_cover_sync", fake_fetch)
    client.post("/api/proxies/add", json={"url": "http://127.0.0.1:7897", "label": "local"})
    client.post("/api/proxies/config", json={"enabled": True, "mode": "pool"})

    resp = client.get("/api/cover", params={"url": "https://example.com/cover.png"})
    assert resp.status_code == 200
    assert seen["proxy_url"] == "http://127.0.0.1:7897"
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert "sandbox" in (resp.headers.get("content-security-policy") or "")
    assert "private" in (resp.headers.get("cache-control") or "")


def test_proxy_test_supports_clash_mode(settings, fake_cli, monkeypatch):
    db = Database(settings.db_file)
    initialize_schema(db)
    try:
        svc = ProxyService(settings, db, fake_cli)
        svc.configure(
            enabled=True,
            mode="clash",
            clash_in={"enabled": True, "proxyUrl": "http://host.docker.internal:7897"},
        )
        monkeypatch.setattr(
            "zweb.services.proxy_service.probe_proxy_url",
            lambda url: {"ok": True, "latencyMs": 42, "error": ""},
        )
        import asyncio

        res = asyncio.run(svc.test_proxies())
        assert res["ok"] is True
        assert len(res["results"]) == 1
        assert res["results"][0]["id"] == "clash"
        assert res["results"][0]["latencyMs"] == 42
    finally:
        db.close()


def test_probe_recognizes_ipv6_clash_fake_ip():
    svc = ProbeService(
        resolver=lambda _host: ["2001:2::1234"],
        fetch=lambda url, _ua: (200, {"Content-Type": "application/json"}, b'{"domains":[]}', ""),
    )
    blocked = svc.probe_domain_sync("https://example.org", allow_fake_ip=False)
    assert blocked["ok"] is False
    assert blocked.get("fakeIp") is True

    allowed = svc.probe_domain_sync("https://example.org", allow_fake_ip=True)
    assert allowed["ok"] is True
    assert allowed["verdict"] == "eapi"


def test_gzip_static_caching_and_cover_lru_cache(settings, fake_cli, monkeypatch):
    from zweb.routers import search_dl as sd_mod

    (settings.static_dir / "css").mkdir(parents=True, exist_ok=True)
    (settings.static_dir / "css" / "tokens.css").write_text(":root{--bg:#0b0d12;}\n" * 60, encoding="utf-8")

    sd_mod._cover_cache.clear()
    sd_mod._cover_cache_bytes = 0
    calls = {"n": 0}

    def fake_fetch(url: str, proxy_url: str = ""):
        calls["n"] += 1
        return b"\x89PNG\r\n\x1a\n" + b"x" * 100, "image/png"

    monkeypatch.setattr("zweb.routers.search_dl._fetch_cover_sync", fake_fetch)

    with TestClient(create_app(settings, cli=fake_cli)) as client:
        r_ver = client.get("/static/css/tokens.css?v=1.0.1", headers={"Accept-Encoding": "gzip"})
        assert r_ver.status_code == 200
        assert "immutable" in (r_ver.headers.get("cache-control") or "")
        assert r_ver.headers.get("content-encoding") == "gzip"

        r_raw = client.get("/static/css/tokens.css")
        assert r_raw.status_code == 200
        assert r_raw.headers.get("cache-control") == "no-cache"

        c1 = client.get("/api/cover", params={"url": "https://example.com/cached-book.png"})
        c2 = client.get("/api/cover", params={"url": "https://example.com/cached-book.png"})
        assert c1.status_code == 200 and c2.status_code == 200
        assert calls["n"] == 1


def test_direct_eapi_search_fast_path_normalizes_and_caches(settings, monkeypatch):
    import asyncio
    import json
    from zweb.services.search_service import SearchService

    acct_home = settings.accounts_dir / "slot-fast"
    sess_file = acct_home / ".config" / "zlib" / "session.json"
    sess_file.parent.mkdir(parents=True, exist_ok=True)
    sess_file.write_text(
        json.dumps({
            "mode": "eapi",
            "domain": "https://mirror.example",
            "cookies": {"remix_userid": "12345", "remix_userkey": "abcdef"},
        }),
        encoding="utf-8",
    )

    class _FakePool:
        def __init__(self):
            self.outcomes = []

        def ordered_accounts(self, prefer=None):
            return [{"id": "slot-fast", "domain": "https://mirror.example"}]

        def account_home(self, aid):
            return settings.accounts_dir / aid

        def record_outcome(self, aid, *, ok, error=""):
            self.outcomes.append((aid, ok))

    class _NoCli:
        def active_proxy_url(self):
            return ""

        async def run_cli(self, *args, **kwargs):
            raise AssertionError("CLI should not be invoked when direct EAPI succeeds")

    svc = SearchService(settings, _FakePool(), _NoCli())
    calls = {"n": 0, "form": None}

    def fake_post(domain, path, form_pairs, cookie_header, timeout):
        calls["n"] += 1
        calls["form"] = form_pairs
        assert domain == "https://mirror.example"
        assert path == "/eapi/book/search"
        assert "remix_userid=12345" in cookie_header
        payload = {
            "success": 1,
            "books": [{
                "id": 15752649,
                "hash": "90b7ac",
                "title": "斗破苍穹",
                "author": "天蚕土豆",
                "extension": "epub",
                "filesizeString": "9.40 MB",
                "identifier": "9787535451234",
                "year": 2018,
                "cover": "https://covers.example/1.jpg",
            }],
        }
        return 200, json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(svc._http, "post_form", fake_post)

    r1 = asyncio.run(svc.search("斗破苍穹", ext=["epub"], page=1, count=20))
    assert r1["ok"] is True
    assert r1["account"] == "slot-fast"
    assert r1["results"][0]["id"] == "15752649:90b7ac"
    assert r1["results"][0]["isbn"] == "9787535451234"
    assert r1["results"][0]["size"] == "9.40 MB"
    assert ("extensions[]", "epub") in calls["form"]

    # Second identical search hits 5-min LRU cache with 0 extra network calls
    r2 = asyncio.run(svc.search("斗破苍穹", ext=["epub"], page=1, count=20))
    assert r2 == r1
    assert calls["n"] == 1


