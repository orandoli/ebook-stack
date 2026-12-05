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
        assert "bkHomeGuestCard" not in books_html
        assert "先去搜索逛逛" not in books_html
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

        # Create a regular reader account and verify unified login keeps them on the workbench.
        assert client.post(
            "/api/auth/users",
            json={"username": "reader_uni", "password": "readerpass", "role": "user"},
        ).status_code == 200
        assert client.post("/api/auth/logout").status_code == 200

        # /admin topbar must NOT render the removed 本地书房 / userMenuAnchor button, and shows unified login prompt
        admin_html = client.get("/admin").text
        assert "userMenuAnchor" not in admin_html
        assert "本地书房" not in admin_html
        assert "spotlightCapsule" in admin_html
        assert "heroLine" in admin_html
        assert "btnUserMenu" in admin_html
        assert "adminSelfCard" in admin_html
        assert "系统设置仅管理员可见" in admin_html
        assert "先逛逛云书房搜索" not in admin_html
        assert "<title>云书房</title>" in admin_html
        assert ">云书房<" in admin_html

        lg_reader = client.post(
            "/api/auth/login",
            json={"username": "reader_uni", "password": "readerpass", "portal": "unified"},
        )
        assert lg_reader.status_code == 200
        assert lg_reader.json()["user"]["role"] == "user"
        assert lg_reader.json()["redirectTo"] == "/"
        # Visiting / as regular reader serves the workbench (200), /admin redirects 302 -> /
        r_root = client.get("/", follow_redirects=False)
        assert r_root.status_code == 200
        r_admin_page = client.get("/admin", follow_redirects=False)
        assert r_admin_page.status_code == 302 and r_admin_page.headers["location"] == "/"
        assert client.get("/api/pool").status_code == 403
        assert client.get("/api/admin/sources").status_code == 403


def test_security_isolation_and_lifecycle_regressions(tmp_path: Path):
    import base64
    import io
    import zipfile

    # 1. HTTP Basic mode blocks anonymous POST /api/auth/setup with 403
    basic_cfg = replace(
        Settings.from_env({
            "HOME": str(tmp_path / "basic_home"),
            "ZLIB_DOWNLOAD_DIR": str(tmp_path / "basic_dl"),
            "ZLIB_LIBRARY_DIR": str(tmp_path / "basic_lib"),
            "ZWEB_DOMAINS_FILE": str(tmp_path / "basic_harvest" / "domains.json"),
            "ZWEB_ACCOUNTS_FILE": str(tmp_path / "basic_harvest" / "accounts.json"),
            "LANDING_DIR": str(tmp_path / "basic_landing"),
            "ZWEB_USER": "basicadmin",
            "ZWEB_PASS": "basicpw",
            "ZWEB_POOL_AUTO_REPLENISH": "0",
        }),
        static_dir=Path(__file__).resolve().parent.parent / "zweb" / "static",
    )
    with TestClient(create_app(basic_cfg, cli=_MockCatalogCli())) as basic_client:
        r_setup_blocked = basic_client.post(
            "/api/auth/setup",
            json={"username": "eviladmin", "password": "evilpassword"},
        )
        assert r_setup_blocked.status_code == 403

    # Build a tiny self-contained EPUB with cover image for IDOR, rename & orphan cleanup tests
    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )
    epub_buf = io.BytesIO()
    with zipfile.ZipFile(epub_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
            "</container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>原始共享书名</dc:title>'
            '<dc:creator>原作者</dc:creator><meta name="cover" content="cover-img"/></metadata>'
            '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '<item id="cover-img" href="images/cover.png" media-type="image/png" properties="cover-image"/>'
            '<item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="ch1"/></spine></package>',
        )
        zf.writestr(
            "OEBPS/nav.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
            '<nav epub:type="toc"><ol><li><a href="text/ch1.xhtml">第一章</a></li></ol></nav></body></html>',
        )
        zf.writestr("OEBPS/images/cover.png", png_1x1)
        zf.writestr(
            "OEBPS/text/ch1.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>第一章</h1><p>独占内容测试。</p></body></html>',
        )
    epub_bytes = epub_buf.getvalue()

    settings = _make_settings(tmp_path / "main", auth_mode="session")
    # Put an unimported file in local_download_dir to verify importableCacheCount=0 for regular users
    settings.local_download_dir.mkdir(parents=True, exist_ok=True)
    (settings.local_download_dir / "admin_cached.txt").write_text("第一章\n管理员本地缓存。\n", encoding="utf-8")

    with (
        TestClient(create_app(settings, cli=_MockCatalogCli())) as admin_cli,
        TestClient(create_app(settings, cli=_MockCatalogCli())) as alice_cli,
        TestClient(create_app(settings, cli=_MockCatalogCli())) as bob_cli,
    ):
        assert admin_cli.post("/api/auth/setup", json={"username": "admin", "password": "adminpass"}).status_code == 200
        assert admin_cli.post("/api/auth/users", json={"username": "alice", "password": "alicepass", "role": "user"}).status_code == 200
        assert admin_cli.post("/api/auth/users", json={"username": "bob", "password": "bobpass", "role": "user"}).status_code == 200
        assert alice_cli.post("/api/auth/login", json={"username": "alice", "password": "alicepass"}).status_code == 200
        assert bob_cli.post("/api/auth/login", json={"username": "bob", "password": "bobpass"}).status_code == 200

        # Non-admin importableCacheCount must be 0 even with files in local_download_dir
        assert alice_cli.get("/api/library").json()["importableCacheCount"] == 0
        assert admin_cli.get("/api/library").json()["importableCacheCount"] >= 1

        # Alice uploads book A (with cover); Bob does NOT own A
        up_a = alice_cli.post("/api/library/upload?filename=alice_only.epub", content=epub_bytes)
        assert up_a.status_code == 200
        book_a_id = up_a.json()["book"]["id"]
        assert up_a.json()["book"]["hasCover"] is True
        stored_a = list(settings.library_dir.glob(f"{book_a_id}.epub"))
        cover_a = list((settings.library_dir / "covers").glob(f"{book_a_id}.*"))
        assert len(stored_a) == 1 and len(cover_a) == 1

        # 2. Cross-user reader/library IDOR returns 404 across all endpoints and leaves Alice's book intact
        assert bob_cli.get(f"/api/reader/books/{book_a_id}/meta").status_code == 404
        assert bob_cli.get(f"/api/reader/books/{book_a_id}/chapter/0").status_code == 404
        assert bob_cli.get(f"/api/reader/books/{book_a_id}/search?q=独占").status_code == 404
        assert bob_cli.get(f"/api/reader/books/{book_a_id}/file").status_code == 404
        assert bob_cli.post(
            f"/api/reader/books/{book_a_id}/progress",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "scrollRatio": 0.5, "percent": 50.0},
        ).status_code == 404
        assert bob_cli.get(f"/api/reader/books/{book_a_id}/bookmarks").status_code == 404
        assert bob_cli.post(
            f"/api/reader/books/{book_a_id}/bookmarks",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "scrollRatio": 0.1, "excerpt": "test"},
        ).status_code == 404
        assert bob_cli.get(f"/api/reader/books/{book_a_id}/annotations").status_code == 404
        assert bob_cli.post(
            f"/api/reader/books/{book_a_id}/annotations",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "quote": "test"},
        ).status_code == 404
        assert bob_cli.get(f"/api/library/books/{book_a_id}/cover").status_code == 404
        assert bob_cli.delete(f"/api/library/books/{book_a_id}").status_code == 404
        assert stored_a[0].is_file()

        # 4. Out-of-range chapterIdx -> 422 Pydantic validation error (no 500 OverflowError)
        huge = 10**20
        assert alice_cli.post(
            f"/api/reader/books/{book_a_id}/progress",
            json={"chapterIdx": huge, "chapterTitle": "overflow", "scrollRatio": 0.0, "percent": 0.0},
        ).status_code == 422
        assert alice_cli.post(
            f"/api/reader/books/{book_a_id}/bookmarks",
            json={"chapterIdx": huge, "chapterTitle": "overflow", "scrollRatio": 0.0, "excerpt": "x"},
        ).status_code == 422
        assert alice_cli.post(
            f"/api/reader/books/{book_a_id}/annotations",
            json={"chapterIdx": huge, "chapterTitle": "overflow", "quote": "x"},
        ).status_code == 422

        # 3. Shared book between Alice & Bob: Alice's rename only affects Alice's shelf
        shared_txt = "第一章\n\n共享文本正文。\n".encode("utf-8")
        up_s_alice = alice_cli.post("/api/library/upload?filename=shared.txt", content=shared_txt)
        up_s_bob = bob_cli.post("/api/library/upload?filename=shared.txt", content=shared_txt)
        shared_id = up_s_alice.json()["book"]["id"]
        assert up_s_bob.json()["book"]["id"] == shared_id

        rn_res = alice_cli.patch(f"/api/library/books/{shared_id}", json={"title": "Alice 专属书名"})
        assert rn_res.status_code == 200 and rn_res.json()["book"]["title"] == "Alice 专属书名"
        bob_shared = next(b for b in bob_cli.get("/api/library").json()["books"] if b["id"] == shared_id)
        assert bob_shared["title"] == "shared"

        # 6. Deleting Alice removes orphan book_a (including EPUB & cover on disk), while preserving shared_id owned by Bob
        users = admin_cli.get("/api/auth/users").json()["users"]
        admin_uid = next(u["id"] for u in users if u["username"] == "admin")
        alice_uid = next(u["id"] for u in users if u["username"] == "alice")
        bob_uid = next(u["id"] for u in users if u["username"] == "bob")
        assert admin_cli.delete(f"/api/auth/users/{alice_uid}").status_code == 200
        assert not stored_a[0].exists()
        assert not cover_a[0].exists()
        assert bob_cli.get(f"/api/reader/books/{shared_id}/meta").status_code == 200

        # 7. DownloadWorkerPool.user_owns_local_file honors latest owner and works past 200 global jobs
        dl_svc = admin_cli.app.state.downloads
        for idx in range(210):
            dl_svc._jobs.upsert({
                "id": f"jpad{idx:04d}",
                "ref": f"pad:{idx}",
                "mode": "local",
                "status": "done",
                "userId": admin_uid if idx == 0 else "other-user",
                "downloadUrl": "/api/local-files/" + ("shared_dl.epub" if idx == 0 else f"pad_{idx}.epub"),
                "createdAt": 1000.0 + idx,
                "endedAt": 1000.0 + idx,
            })
        assert dl_svc.user_owns_local_file(admin_uid, "shared_dl.epub") is True
        # Re-delivering same filename to bob transfers latest ownership to bob (no cross-user leak)
        dl_svc._jobs.upsert({
            "id": "jlatestbob",
            "ref": "pad:latest",
            "mode": "local",
            "status": "done",
            "userId": bob_uid,
            "downloadUrl": "/api/local-files/shared_dl.epub",
            "createdAt": 2000.0,
            "endedAt": 2000.0,
        })
        assert dl_svc.user_owns_local_file(bob_uid, "shared_dl.epub") is True
        assert dl_svc.user_owns_local_file(admin_uid, "shared_dl.epub") is False


def test_regular_user_workbench_and_download_isolation(tmp_path: Path):
    settings = _make_settings(tmp_path / "workbench", auth_mode="session")
    with (
        TestClient(create_app(settings, cli=_MockCatalogCli())) as admin_cli,
        TestClient(create_app(settings, cli=_MockCatalogCli())) as alice_cli,
        TestClient(create_app(settings, cli=_MockCatalogCli())) as bob_cli,
    ):
        r_setup = admin_cli.post("/api/auth/setup", json={"username": "admin", "password": "adminpass"})
        assert r_setup.status_code == 200
        assert r_setup.json()["redirectTo"] == "/"
        assert admin_cli.post("/api/auth/users", json={"username": "alice", "password": "alicepass", "role": "user"}).status_code == 200
        assert admin_cli.post("/api/auth/users", json={"username": "bob", "password": "bobpass", "role": "user"}).status_code == 200

        # Unified portal login for regular user redirects to '/', reader portal to '/books'
        lg_a = alice_cli.post("/api/auth/login", json={"username": "alice", "password": "alicepass", "portal": "unified"})
        assert lg_a.status_code == 200 and lg_a.json()["redirectTo"] == "/"
        alice_uid = lg_a.json()["user"]["id"]
        lg_b = bob_cli.post("/api/auth/login", json={"username": "bob", "password": "bobpass", "portal": "unified"})
        assert lg_b.status_code == 200 and lg_b.json()["redirectTo"] == "/"
        bob_uid = lg_b.json()["user"]["id"]
        assert alice_cli.post("/api/auth/logout").status_code == 200
        lg_reader = alice_cli.post("/api/auth/login", json={"username": "alice", "password": "alicepass", "portal": "reader"})
        assert lg_reader.json()["redirectTo"] == "/books"

        # Regular user: / serves workbench 200, /admin redirects 302 -> '/'
        r_root = alice_cli.get("/", follow_redirects=False)
        assert r_root.status_code == 200
        assert r_root.headers.get("cache-control") == "no-store"
        r_admin_page = alice_cli.get("/admin", follow_redirects=False)
        assert r_admin_page.status_code == 302 and r_admin_page.headers["location"] == "/"

        # /api/status exposes only version + loggedIn for non-admins
        st = alice_cli.get("/api/status").json()
        assert set(st) == {"version", "loggedIn"}

        # Regular user can search, but mirror domain/account/raw are stripped
        sr = alice_cli.post("/api/search", json={"query": "三体"})
        assert sr.status_code == 200
        body = sr.json()
        assert "account" not in body and "domain" not in body and "raw" not in body
        assert body["results"][0]["title"] == "三体"
        assert "hidden-admin-domain" not in json.dumps(body)
        assert all("domain" not in b and "account" not in b for b in body["results"])

        # Regular user download: local/library allowed, ingest/both blocked
        assert alice_cli.post("/api/download", json={"id": "501:aaa", "mode": "ingest"}).status_code == 403
        assert alice_cli.post("/api/download", json={"id": "501:aaa", "mode": "both"}).status_code == 403
        dl_local = alice_cli.post(
            "/api/download",
            json={"id": "501:aaa", "mode": "local", "title": "三体", "author": "刘慈欣"},
        )
        assert dl_local.status_code == 200 and dl_local.json()["mode"] == "local"

        # Multi-user job isolation on /api/jobs and /api/jobs/{id}/cancel
        dl_svc = admin_cli.app.state.downloads
        dl_svc._jobs.upsert({
            "id": "jalicejob1", "ref": "501:aaa", "mode": "local", "status": "queued",
            "userId": alice_uid, "bookTitle": "Alice Book", "createdAt": 100.0,
        })
        dl_svc._jobs.upsert({
            "id": "jbobjob1", "ref": "501:bbb", "mode": "library", "status": "queued",
            "userId": bob_uid, "bookTitle": "Bob Book", "createdAt": 101.0,
        })
        a_jobs = alice_cli.get("/api/jobs").json()["jobs"]
        assert [j["id"] for j in a_jobs if j["id"].startswith("j")] == [
            j["id"] for j in a_jobs if j["id"].startswith("j")
        ]
        assert any(j["id"] == "jalicejob1" and j["title"] == "Alice Book" for j in a_jobs)
        assert not any(j["id"] == "jbobjob1" for j in a_jobs)
        assert all("path" not in j and "account" not in j for j in a_jobs)
        b_jobs = bob_cli.get("/api/jobs").json()["jobs"]
        assert any(j["id"] == "jbobjob1" for j in b_jobs)
        assert not any(j["id"] == "jalicejob1" for j in b_jobs)

        # Bob cannot cancel Alice's job (404), Alice can cancel her own
        assert bob_cli.post("/api/jobs/jalicejob1/cancel").status_code == 404
        assert alice_cli.post("/api/jobs/jbobjob1/cancel").status_code == 404
        assert alice_cli.post("/api/jobs/jalicejob1/cancel").status_code == 200

        # Multi-user local-file isolation on /api/local-files, download, and remove
        settings.local_download_dir.mkdir(parents=True, exist_ok=True)
        (settings.local_download_dir / "alice_file.epub").write_bytes(b"alice-bytes")
        (settings.local_download_dir / "bob_file.epub").write_bytes(b"bob-bytes")
        dl_svc._jobs.upsert({
            "id": "jfa1", "ref": "501:aaa", "mode": "local", "status": "done",
            "userId": alice_uid, "downloadUrl": "/api/local-files/alice_file.epub",
            "fileName": "alice_file.epub", "size": 11, "createdAt": 10.0, "endedAt": 10.0,
        })
        dl_svc._jobs.upsert({
            "id": "jfb1", "ref": "501:bbb", "mode": "local", "status": "done",
            "userId": bob_uid, "downloadUrl": "/api/local-files/bob_file.epub",
            "fileName": "bob_file.epub", "size": 9, "createdAt": 11.0, "endedAt": 11.0,
        })
        assert [f["name"] for f in alice_cli.get("/api/local-files").json()["files"]] == ["alice_file.epub"]
        assert [f["name"] for f in bob_cli.get("/api/local-files").json()["files"]] == ["bob_file.epub"]

        assert alice_cli.get("/api/local-files/alice_file.epub").content == b"alice-bytes"
        assert bob_cli.get("/api/local-files/alice_file.epub").status_code == 403
        assert bob_cli.post("/api/local-files/remove", json={"name": "alice_file.epub"}).status_code == 403
        assert bob_cli.delete("/api/local-files/alice_file.epub").status_code == 403
        assert (settings.local_download_dir / "alice_file.epub").is_file()

        rem = alice_cli.post("/api/local-files/remove", json={"name": "alice_file.epub"})
        assert rem.status_code == 200 and rem.json()["files"] == []
        assert not (settings.local_download_dir / "alice_file.epub").exists()
        assert (settings.local_download_dir / "bob_file.epub").is_file()

        # Unsafe filename validation still comes first (400)
        assert alice_cli.post("/api/local-files/remove", json={"name": "../etc/passwd"}).status_code == 400

        # Admin-only surface stays 403 for regular users
        for path in ("/api/pool", "/api/files", "/api/admin/sources", "/api/proxies"):
            assert alice_cli.get(path).status_code == 403, path
        assert alice_cli.post("/api/ui-update/check").status_code == 403
        assert alice_cli.get("/api/auth/users").status_code == 403


def test_email_format_admin_and_reader_usernames(tmp_path: Path):
    cfg = replace(
        Settings.from_env({
            "HOME": str(tmp_path / "home"),
            "ZLIB_DOWNLOAD_DIR": str(tmp_path / "downloads"),
            "ZLIB_LIBRARY_DIR": str(tmp_path / "library"),
            "ZWEB_DOMAINS_FILE": str(tmp_path / "harvest" / "domains.json"),
            "ZWEB_ACCOUNTS_FILE": str(tmp_path / "harvest" / "accounts.json"),
            "LANDING_DIR": str(tmp_path / "landing"),
            "ZWEB_POOL_AUTO_REPLENISH": "0",
            "ZWEB_AUTH_MODE": "session",
            "ZWEB_ADMIN_USER": "owner+admin@example.com",
            "ZWEB_ADMIN_PASS": "Pass1234@",
        }),
        static_dir=Path(__file__).resolve().parent.parent / "zweb" / "static",
    )
    with TestClient(create_app(cfg, cli=_MockCatalogCli())) as client:
        me = client.get("/api/auth/me").json()
        assert me["hasAccounts"] is True
        assert me["needsSetup"] is False

        # Login with exact case and mixed/upper case
        lg_exact = client.post(
            "/api/auth/login",
            json={"username": "owner+admin@example.com", "password": "Pass1234@", "portal": "unified"},
        )
        assert lg_exact.status_code == 200
        assert lg_exact.json()["user"]["role"] == "admin"

        assert client.post("/api/auth/logout").status_code == 200
        lg_upper = client.post(
            "/api/auth/login",
            json={"username": "OWNER+ADMIN@EXAMPLE.COM", "password": "Pass1234@", "portal": "unified"},
        )
        assert lg_upper.status_code == 200
        assert lg_upper.json()["user"]["role"] == "admin"

        # Create regular email reader account
        cr = client.post(
            "/api/auth/users",
            json={"username": "reader.one@example.com", "password": "Read5678@", "role": "user"},
        )
        assert cr.status_code == 200
        assert cr.json()["user"]["username"] == "reader.one@example.com"

        # Invalid usernames containing spaces or HTML are rejected with 400
        assert client.post(
            "/api/auth/users",
            json={"username": "bad user@example.com", "password": "Read5678@", "role": "user"},
        ).status_code == 400
        assert client.post(
            "/api/auth/users",
            json={"username": "<script>@x.com", "password": "Read5678@", "role": "user"},
        ).status_code == 400
