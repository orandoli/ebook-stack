"""Tests for v2.4.0 separate admin/reader login, __local__ migration, guest search browsing, and per-user profile sync."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from zweb.app import create_app
from zweb.core.config import Settings


class _MockCatalogCli:
    def __init__(self):
        self.calls: list[list[str]] = []

    async def version(self) -> str:
        return "zlib test"

    async def run(self, args: list[str], **kwargs: Any):
        self.calls.append(list(args))
        if args and args[0] == "search":
            return 0, json.dumps({
                "results": [
                    {
                        "id": "501:aaa",
                        "title": "三体",
                        "authors": ["刘慈欣"],
                        "extension": "epub",
                        "year": "2008",
                        "size": "1.8 MB",
                        "language": "Chinese",
                        "cover": "",
                        "domain": "https://hidden-admin-domain.example.com",
                    }
                ],
                "total": 1,
            }), ""
        return 0, "{}", ""


def _make_settings(tmp_path: Path, *, auth_mode: str = "auto") -> Settings:
    cfg = Settings.from_env({
        "HOME": str(tmp_path / "home"),
        "ZLIB_DOWNLOAD_DIR": str(tmp_path / "downloads"),
        "ZLIB_LIBRARY_DIR": str(tmp_path / "library"),
        "ZWEB_DOMAINS_FILE": str(tmp_path / "harvest" / "domains.json"),
        "ZWEB_ACCOUNTS_FILE": str(tmp_path / "harvest" / "accounts.json"),
        "LANDING_DIR": str(tmp_path / "landing"),
        "ZWEB_AUTH_MODE": auth_mode,
        "ZWEB_POOL_AUTO_REPLENISH": "0",
    })
    return replace(cfg, static_dir=Path(__file__).resolve().parent.parent / "zweb" / "static")


def test_setup_migrates_local_data_atomically(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="auto")
    app = create_app(settings, cli=_MockCatalogCli())

    with TestClient(app) as client:
        # Pre-create __local__ books, collections, progress, bookmark, annotation, prefs, and profile
        up = client.post("/api/library/upload?filename=local_alpha.txt", content="第一章\n\n本地原始正文内容。\n".encode("utf-8"))
        assert up.status_code == 200
        book_id = up.json()["book"]["id"]

        col = client.post("/api/library/collections", json={"name": "本地精选"})
        assert col.status_code == 200
        col_id = col.json()["collection"]["id"]
        assert client.post(f"/api/library/collections/{col_id}/books", json={"bookId": book_id}).status_code == 200

        assert client.post(
            f"/api/reader/books/{book_id}/progress",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "scrollRatio": 0.4, "percent": 40.0},
        ).status_code == 200
        assert client.post(
            f"/api/reader/books/{book_id}/bookmarks",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "scrollRatio": 0.4, "excerpt": "本地原始"},
        ).status_code == 200
        assert client.post(
            f"/api/reader/books/{book_id}/annotations",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "quote": "本地原始正文内容", "note": "重要批注"},
        ).status_code == 200
        assert client.put(
            "/api/auth/profile",
            json={"searchHistory": ["三体"], "readingGoal": {"targetMins": 45, "history": {"2026-12-03": 600}, "bestStreak": 3}},
        ).status_code == 200

        # Setup first admin -> all __local__ rows migrate atomically to new admin uid
        setup_res = client.post("/api/auth/setup", json={"username": "owner", "password": "ownerpass"})
        assert setup_res.status_code == 200
        admin_uid = setup_res.json()["user"]["id"]

        lib = client.get("/api/library").json()
        assert [b["id"] for b in lib["books"]] == [book_id]
        assert any(c["id"] == col_id and c["bookCount"] == 1 for c in lib["collections"])

        meta = client.get(f"/api/reader/books/{book_id}/meta").json()
        assert meta["book"]["progress"]["percent"] == 40.0
        assert len(meta["bookmarks"]) == 1
        assert len(meta["annotations"]) == 1

        prof = client.get("/api/auth/profile").json()
        assert prof["searchHistory"] == ["三体"]
        assert prof["readingGoal"]["targetMins"] == 45
        assert prof["readingGoal"]["history"]["2026-12-03"] == 600

        # Verify zero __local__ rows remain in SQLite
        with sqlite3.connect(str(settings.db_file)) as conn:
            for tbl in ("user_bookshelf", "user_collections", "reading_progress", "reading_bookmarks", "reading_annotations"):
                cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE user_id = '__local__'").fetchone()[0]
                assert cnt == 0, f"{tbl} still contains __local__ rows"
            kv_local = conn.execute("SELECT COUNT(*) FROM kv_settings WHERE key LIKE '%__local__'").fetchone()[0]
            assert kv_local == 0
            owned = conn.execute("SELECT COUNT(*) FROM user_bookshelf WHERE user_id = ?", (admin_uid,)).fetchone()[0]
            assert owned == 1


def test_portal_separation_admin_only_signup_guest_search_and_profile_isolation(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="auto")
    app = create_app(settings, cli=_MockCatalogCli())

    with TestClient(app) as client:
        # Setup admin and create two isolated reader accounts (no public signup endpoint exists)
        assert client.post("/api/auth/setup", json={"username": "admin", "password": "adminpass"}).status_code == 200
        assert client.post("/api/auth/users", json={"username": "alice", "password": "alicepass", "role": "user"}).status_code == 200
        assert client.post("/api/auth/users", json={"username": "bob", "password": "bobpass", "role": "user"}).status_code == 200

        # Verify no public registration endpoint exists
        assert client.post("/api/auth/register", json={"username": "hacker", "password": "pw123"}).status_code in (404, 405)

        # Admin uploads a private book
        up_admin = client.post("/api/library/upload?filename=admin_secret.txt", content="机密笔记\n\n仅管理员可见。\n".encode("utf-8"))
        assert up_admin.status_code == 200

        # Admin logs out -> /books and /api/sources* MUST require login (no guest browsing)
        assert client.post("/api/auth/logout").status_code == 200
        me_guest = client.get("/api/auth/me").json()
        assert me_guest["authenticated"] is False

        # Guest cannot access /books directly (redirects 302 -> / login) or sources APIs (401)
        r_books_guest = client.get("/books", follow_redirects=False)
        assert r_books_guest.status_code == 302 and r_books_guest.headers["location"] == "/"
        assert client.get("/api/sources").status_code == 401
        assert client.get("/api/sources/search?q=三体").status_code == 401
        assert client.get("/api/sources/search?source=local&q=admin_secret").status_code == 401

        # Guest cannot access library, ingest, or profile APIs
        assert client.get("/api/library").status_code == 401
        assert client.post("/api/library/fetch", json={"id": "501:aaa", "source": "catalog"}).status_code == 401
        assert client.get("/api/auth/profile").status_code == 401

        # Reader 'alice' CANNOT log into portal="admin" (403, no session cookie issued!)
        r_admin_portal = client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "alicepass", "portal": "admin"},
        )
        assert r_admin_portal.status_code == 403
        assert "zweb_session" not in r_admin_portal.cookies
        assert client.get("/api/auth/me").json()["authenticated"] is False

        # Reader 'alice' logs into portal="reader" -> isolated profile, catalog access (zero admin leak), & bookshelf
        assert client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "alicepass", "portal": "reader"},
        ).status_code == 200
        a_srcs = client.get("/api/sources").json()
        assert a_srcs["ok"] is True
        a_search = client.get("/api/sources/search?q=三体").json()
        assert a_search["ok"] is True and len(a_search["items"]) == 1
        assert "hidden-admin-domain" not in json.dumps(a_search)
        a_local = client.get("/api/sources/search?source=local&q=admin_secret").json()
        assert a_local["ok"] is True and a_local["items"] == []
        assert client.put(
            "/api/auth/profile",
            json={"searchHistory": ["活着", "三体"], "readingGoal": {"targetMins": 60, "history": {"2026-12-03": 900}, "bestStreak": 5}},
        ).status_code == 200

        # Taking max() on per-day reading seconds never regresses
        merge_res = client.put(
            "/api/auth/profile",
            json={"readingGoal": {"history": {"2026-12-03": 300}}},
        ).json()
        assert merge_res["readingGoal"]["history"]["2026-12-03"] == 900

        # Reader 'bob' logs in -> completely clean empty searchHistory, readingGoal & empty bookshelf
        assert client.post("/api/auth/logout").status_code == 200
        assert client.post(
            "/api/auth/login",
            json={"username": "bob", "password": "bobpass", "portal": "reader"},
        ).status_code == 200
        bob_prof = client.get("/api/auth/profile").json()
        assert bob_prof["searchHistory"] == []
        assert bob_prof["readingGoal"]["history"] == {}
        assert client.get("/api/library").json()["counts"]["all"] == 0

        # Account entry HTML assertions on /books and /admin
        books_html = client.get("/books").text
        assert "bkDeskAccountBtn" in books_html
        assert "bkMobAccountBtn" in books_html
        assert "bkAccountBackdrop" in books_html
        assert "bkHomeGuestCard" in books_html
        assert "Z-Library" not in books_html

        # Verify alice's cleared searchHistory stays [] (no resurrection on subsequent profile GET)
        assert client.post("/api/auth/logout").status_code == 200
        assert client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "alicepass", "portal": "reader"},
        ).status_code == 200
        assert client.get("/api/auth/profile").json()["searchHistory"] == ["活着", "三体"]
        assert client.put("/api/auth/profile", json={"searchHistory": []}).json()["searchHistory"] == []
        assert client.get("/api/auth/profile").json()["searchHistory"] == []

        # Verify static Web JS bundles enforce per-user history & prefs keys without resurrection
        static_js_dir = Path(__file__).resolve().parent.parent / "zweb" / "static" / "js"
        books_js = (static_js_dir / "books-main.js").read_text(encoding="utf-8")
        search_dl_js = (static_js_dir / "search-dl.js").read_text(encoding="utf-8")
        reader_js = (static_js_dir / "reader.js").read_text(encoding="utf-8")
        assert "syncSearchHistoryToServer(localHist)" not in books_js
        assert "ebook_zweb_recent_q_v2:" in search_dl_js and 'const RECENT_KEY = "ebook_zweb_recent_q"' not in search_dl_js
        assert "prefsStorageKey()" in reader_js

        # Delete bob by admin -> bob profile removed cleanly
        assert client.post("/api/auth/logout").status_code == 200
        assert client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "adminpass", "portal": "admin"},
        ).status_code == 200
        users = client.get("/api/auth/users").json()["users"]
        bob_id = next(u["id"] for u in users if u["username"] == "bob")
        assert client.delete(f"/api/auth/users/{bob_id}").status_code == 200
        with sqlite3.connect(str(settings.db_file)) as conn:
            rem = conn.execute("SELECT COUNT(*) FROM kv_settings WHERE key = ?", (f"user_profile:{bob_id}",)).fetchone()[0]
            assert rem == 0


def test_login_rate_limiter_blocks_repeated_failures(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="session")
    app = create_app(settings, cli=_MockCatalogCli())

    with TestClient(app) as client:
        assert client.post("/api/auth/setup", json={"username": "admin", "password": "adminpass"}).status_code == 200
        assert client.post("/api/auth/logout").status_code == 200

        for _ in range(10):
            r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong", "portal": "admin"})
            assert r.status_code == 401

        r_locked = client.post("/api/auth/login", json={"username": "admin", "password": "wrong", "portal": "admin"})
        assert r_locked.status_code == 429


def test_default_session_auth_mode_startup_env_admin_and_clean_admin_topbar(tmp_path: Path):
    # Default Settings.from_env({}) must use 'session' auth_mode (no passwordless 本地书房 fallback by default)
    default_cfg = Settings.from_env({})
    assert default_cfg.auth_mode == "session"

    # When ZWEB_ADMIN_USER + ZWEB_ADMIN_PASS are set, admin account exists immediately from startup
    cfg = replace(
        Settings.from_env({
            "HOME": str(tmp_path / "home"),
            "ZLIB_DOWNLOAD_DIR": str(tmp_path / "downloads"),
            "ZLIB_LIBRARY_DIR": str(tmp_path / "library"),
            "ZWEB_DOMAINS_FILE": str(tmp_path / "harvest" / "domains.json"),
            "ZWEB_ACCOUNTS_FILE": str(tmp_path / "harvest" / "accounts.json"),
            "LANDING_DIR": str(tmp_path / "landing"),
            "ZWEB_POOL_AUTO_REPLENISH": "0",
            "ZWEB_ADMIN_USER": "chief",
            "ZWEB_ADMIN_PASS": "chiefpass",
        }),
        static_dir=Path(__file__).resolve().parent.parent / "zweb" / "static",
    )
    app = create_app(cfg, cli=_MockCatalogCli())
    with TestClient(app) as client:
        me = client.get("/api/auth/me").json()
        assert me["hasAccounts"] is True
        assert me["authMode"] == "session"
        assert me["needsSetup"] is False
        assert me["authenticated"] is False

        # Log into /admin portal immediately with the startup-seeded admin
        lg = client.post("/api/auth/login", json={"username": "chief", "password": "chiefpass", "portal": "unified"})
        assert lg.status_code == 200
        assert lg.json()["user"]["role"] == "admin"
        assert lg.json()["redirectTo"] == "/"

        # Create a regular reader account and verify unified portal login routes them ONLY to /books
        assert client.post(
            "/api/auth/users",
            json={"username": "reader_uni", "password": "readerpass", "role": "user"},
        ).status_code == 200
        assert client.post("/api/auth/logout").status_code == 200

        # /admin topbar must NOT render the removed 本地书房 / userMenuAnchor button, and shows unified login prompt
        admin_html = client.get("/admin").text
        assert "userMenuAnchor" not in admin_html
        assert "本地书房" not in admin_html
        assert "adminSelfCard" in admin_html
        assert "普通用户登录将自动进入私人云书房" in admin_html
        assert "先逛逛云书房搜索" in admin_html

        lg_reader = client.post(
            "/api/auth/login",
            json={"username": "reader_uni", "password": "readerpass", "portal": "unified"},
        )
        assert lg_reader.status_code == 200
        assert lg_reader.json()["user"]["role"] == "user"
        assert lg_reader.json()["redirectTo"] == "/books"
        # Visiting / or /admin while logged in as regular reader redirects 302 -> /books and blocks admin APIs
        r_root = client.get("/", follow_redirects=False)
        assert r_root.status_code == 302 and r_root.headers["location"] == "/books"
        assert client.get("/api/pool").status_code == 403
        assert client.get("/api/admin/sources").status_code == 403
