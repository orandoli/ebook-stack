"""End-to-end tests for v2.0.0: multi-user auth/RBAC, deduplicated cloud library, and EPUB/TXT/PDF reader."""

from __future__ import annotations

import base64
import io
import json
import time
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from zweb.app import create_app
from zweb.core.config import Settings

# 1x1 valid transparent PNG
_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def _make_sample_epub(title: str = "凡人测试卷", author: str = "忘语") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
            "</container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{title}</dc:title>"
            f"<dc:creator>{author}</dc:creator>"
            '<meta name="cover" content="cover-img"/>'
            "</metadata>"
            "<manifest>"
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '<item id="cover-img" href="images/cover.png" media-type="image/png" properties="cover-image"/>'
            '<item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="ch2" href="text/ch2.xhtml" media-type="application/xhtml+xml"/>'
            "</manifest>"
            "<spine><itemref idref=\"ch1\"/><itemref idref=\"ch2\"/></spine>"
            "</package>",
        )
        zf.writestr(
            "OEBPS/nav.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
            '<nav epub:type="toc"><ol>'
            '<li><a href="text/ch1.xhtml">第一章 初入山门</a></li>'
            '<li><a href="text/ch2.xhtml">第二章 灵草秘境</a></li>'
            "</ol></nav></body></html>",
        )
        zf.writestr("OEBPS/images/cover.png", _PNG_1X1)
        zf.writestr(
            "OEBPS/text/ch1.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第一章</title></head><body>'
            "<h1>第一章 初入山门</h1>"
            "<p>韩立背起行囊踏上山路。</p>"
            '<script>window.pwned = true;</script>'
            '<img src="../images/cover.png" onerror="alert(1)" alt="插图"/>'
            '<a href="javascript:alert(2)">危险链接</a>'
            '<iframe src="https://evil.example"></iframe>'
            "</body></html>",
        )
        zf.writestr(
            "OEBPS/text/ch2.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<h1>第二章 灵草秘境</h1>"
            "<p>山谷之中灵气氤氲。</p>"
            "</body></html>",
        )
    return buf.getvalue()


def _make_gb18030_txt() -> bytes:
    text = (
        "楔子\n这是一个简短的序言。\n\n"
        "第一章 灵根初现\n山村少年偶然得到一只小绿瓶。\n夜色静谧，星河低垂。\n\n"
        "第二章 踏入仙途\n七玄门外风云起。\n少年从此告别故乡。\n"
    )
    return text.encode("gb18030")


def _make_fake_cli(download_epub: bytes | None = None) -> Mock:
    cli = Mock()
    cli.version = AsyncMock(return_value="zlib test")

    async def fake_run(args, **kwargs):
        if args and args[0] == "download" and download_epub is not None:
            dl_dir = Path(kwargs.get("download_dir") or args[args.index("--dir") + 1])
            dl_dir.mkdir(parents=True, exist_ok=True)
            out_file = dl_dir / "fetched_book.epub"
            out_file.write_bytes(download_epub)
            payload = {"path": str(out_file), "name": "在线拉取测试书", "size": len(download_epub)}
            return 0, json.dumps(payload, ensure_ascii=False), ""
        return 0, "{}", ""

    cli.run = AsyncMock(side_effect=fake_run)
    return cli


def _make_settings(tmp_path: Path, auth_mode: str = "session") -> Settings:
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


def test_session_auth_setup_rbac_password_and_prefs(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="session")
    app = create_app(settings, cli=_make_fake_cli())

    with TestClient(app) as client:
        # HTML index remains accessible in session mode so login screen can render
        assert client.get("/").status_code == 200
        me = client.get("/api/auth/me").json()
        assert me["authenticated"] is False
        assert me["needsSetup"] is True

        # Protected APIs require login (401 JSON, no Basic challenge header)
        r_unauth = client.get("/api/library")
        assert r_unauth.status_code == 401
        assert r_unauth.json()["detail"] == "need login"
        assert "WWW-Authenticate" not in r_unauth.headers

        # First-admin setup logs in and sets HttpOnly session cookie
        r_setup = client.post("/api/auth/setup", json={"username": "admin", "password": "secret123"})
        assert r_setup.status_code == 200
        assert r_setup.json()["user"]["role"] == "admin"
        assert "zweb_session=" in r_setup.headers.get("set-cookie", "")
        assert "httponly" in r_setup.headers.get("set-cookie", "").lower()

        # Second setup attempt is rejected
        assert client.post("/api/auth/setup", json={"username": "evil", "password": "secret123"}).status_code == 409

        # Admin creates regular member alice
        r_create = client.post(
            "/api/auth/users",
            json={"username": "alice", "password": "alicepass", "role": "user"},
        )
        assert r_create.status_code == 200
        alice_id = r_create.json()["user"]["id"]

        # Logout invalidates cookie
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/library").status_code == 401

        # Login as alice -> reader & library work, admin routes return 403
        assert client.post("/api/auth/login", json={"username": "alice", "password": "wrong"}).status_code == 401
        r_login = client.post("/api/auth/login", json={"username": "alice", "password": "alicepass"})
        assert r_login.status_code == 200
        assert r_login.json()["user"]["role"] == "user"

        assert client.get("/api/library").status_code == 200
        assert client.get("/api/sources").status_code == 200
        assert client.get("/api/pool").status_code == 403
        assert client.get("/api/pool?refresh=1").status_code == 403
        # Regular users now see only their own (empty) download job list on /api/jobs
        assert client.get("/api/jobs").json() == {"jobs": []}
        assert client.get("/api/admin/sources").status_code == 403
        assert client.post("/api/pool/check").status_code == 403
        assert client.get("/api/auth/users").status_code == 403
        assert client.get("/api/proxies").status_code == 403
        assert client.post("/api/ui-update/check").status_code == 403

        # Alice updates reader preferences (validated & clamped)
        p_res = client.post(
            "/api/auth/prefs",
            json={
                "theme": "pine",
                "font": "sans",
                "fontSize": 22,
                "lineHeight": 2.1,
                "width": "wide",
                "layout": "scroll",
                "pageAnim": "curl",
                "letterSpacing": 0.6,
                "justify": False,
                "autoNight": True,
            },
        )
        assert p_res.status_code == 200
        assert p_res.json()["prefs"] == {
            "theme": "pine",
            "font": "sans",
            "fontSize": 22,
            "lineHeight": 2.1,
            "width": "wide",
            "layout": "scroll",
            "pageAnim": "curl",
            "letterSpacing": 0.6,
            "justify": False,
            "autoNight": True,
            "readerPreset": "quiet",
            "readerAppearance": "dark",
        }

        # Alice changes own password
        assert client.post("/api/auth/password", json={"oldPassword": "wrong", "newPassword": "newpass99"}).status_code == 400
        assert client.post("/api/auth/password", json={"oldPassword": "alicepass", "newPassword": "newpass99"}).status_code == 200

    # New clients sharing the same SQLite DB: verify alice's new password works, then admin disables alice
    with (
        TestClient(create_app(settings, cli=_make_fake_cli())) as admin_cli,
        TestClient(create_app(settings, cli=_make_fake_cli())) as alice_cli,
    ):
        assert alice_cli.post("/api/auth/login", json={"username": "alice", "password": "newpass99"}).status_code == 200
        assert admin_cli.post("/api/auth/login", json={"username": "admin", "password": "secret123"}).status_code == 200

        assert admin_cli.post(f"/api/auth/users/{alice_id}", json={"enabled": False}).status_code == 200
        assert alice_cli.get("/api/library").status_code == 401


def test_library_dedup_epub_sanitization_txt_gb18030_and_pdf_range(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="session")
    app = create_app(settings, cli=_make_fake_cli())
    epub_bytes = _make_sample_epub()
    txt_bytes = _make_gb18030_txt()
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\n" + (b"0123456789ABCDEF" * 64) + b"\n%%EOF\n"

    with (
        TestClient(create_app(settings, cli=_make_fake_cli())) as admin_cli,
        TestClient(create_app(settings, cli=_make_fake_cli())) as bob_cli,
    ):
        assert admin_cli.post("/api/auth/setup", json={"username": "admin", "password": "adminpass"}).status_code == 200
        assert admin_cli.post(
            "/api/auth/users",
            json={"username": "bob", "password": "bobpass", "role": "user"},
        ).status_code == 200
        assert bob_cli.post("/api/auth/login", json={"username": "bob", "password": "bobpass"}).status_code == 200

        # Upload EPUB as admin
        up1 = admin_cli.post(
            "/api/library/upload?filename=fanren.epub",
            content=epub_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert up1.status_code == 200
        book1 = up1.json()["book"]
        assert book1["title"] == "凡人测试卷"
        assert book1["author"] == "忘语"
        assert book1["hasCover"] is True
        assert book1["chapterCount"] == 2

        # Upload identical EPUB as bob -> deduplicated to the exact same book_id & physical file
        up2 = bob_cli.post(
            "/api/library/upload?filename=fanren_copy.epub",
            content=epub_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert up2.status_code == 200
        book2 = up2.json()["book"]
        assert book2["id"] == book1["id"]
        stored_epubs = list(settings.library_dir.glob("*.epub"))
        assert len(stored_epubs) == 1

        # Cover endpoint returns safe raster PNG
        cov = admin_cli.get(book1["coverUrl"])
        assert cov.status_code == 200
        assert cov.headers["content-type"].startswith("image/png")
        assert cov.headers.get("x-content-type-options") == "nosniff"

        # Reader meta + TOC + chapter XSS sanitization + rewritten image asset
        meta = admin_cli.get(f"/api/reader/books/{book1['id']}/meta").json()
        assert meta["ok"] is True
        assert [c["title"] for c in meta["toc"]] == ["第一章 初入山门", "第二章 灵草秘境"]

        ch0 = admin_cli.get(f"/api/reader/books/{book1['id']}/chapter/0").json()
        html = ch0["html"]
        assert "韩立背起行囊踏上山路" in html
        assert "<script" not in html.lower()
        assert "onerror" not in html.lower()
        assert "javascript:" not in html.lower()
        assert "<iframe" not in html.lower()
        assert f"/api/reader/books/{book1['id']}/asset/OEBPS/images/cover.png" in html

        # Fetch internal EPUB image asset and verify traversal is rejected
        asset_ok = admin_cli.get(f"/api/reader/books/{book1['id']}/asset/OEBPS/images/cover.png")
        assert asset_ok.status_code == 200
        assert asset_ok.content == _PNG_1X1
        assert admin_cli.get(f"/api/reader/books/{book1['id']}/asset/../../etc/passwd").status_code in (400, 404)

        # Cross-user isolated progress & bookmarks
        admin_cli.post(
            f"/api/reader/books/{book1['id']}/progress",
            json={"chapterIdx": 1, "chapterTitle": "第二章 灵草秘境", "scrollRatio": 0.55, "percent": 78.0},
        )
        bm = admin_cli.post(
            f"/api/reader/books/{book1['id']}/bookmarks",
            json={"chapterIdx": 1, "chapterTitle": "第二章 灵草秘境", "scrollRatio": 0.55, "excerpt": "山谷之中灵气氤氲"},
        ).json()["bookmark"]

        admin_lib = admin_cli.get("/api/library").json()
        bob_lib = bob_cli.get("/api/library").json()
        assert admin_lib["books"][0]["status"] == "reading"
        assert admin_lib["books"][0]["progress"]["percent"] == 78.0
        assert len(admin_lib["continueReading"]) == 1
        assert bob_lib["books"][0]["status"] == "unread"
        assert bob_lib["books"][0]["progress"]["percent"] == 0.0
        assert bob_cli.get(f"/api/reader/books/{book1['id']}/bookmarks").json()["bookmarks"] == []

        # In-book full-text search on EPUB
        srch = admin_cli.get(f"/api/reader/books/{book1['id']}/search?q=灵气").json()
        assert srch["ok"] is True
        assert srch["total"] == 1
        assert srch["results"][0]["chapterIdx"] == 1
        assert "灵气氤氲" in srch["results"][0]["snippet"]

        # Highlights & notes annotations CRUD + cross-user isolation
        ann_res = admin_cli.post(
            f"/api/reader/books/{book1['id']}/annotations",
            json={
                "chapterIdx": 0,
                "chapterTitle": "第一章 初入山门",
                "quote": "韩立背起行囊踏上山路",
                "color": "mint",
                "note": "开篇名场面",
            },
        ).json()
        assert ann_res["ok"] is True
        ann_id = ann_res["annotation"]["id"]
        assert admin_cli.get(f"/api/reader/books/{book1['id']}/meta").json()["annotations"][0]["id"] == ann_id
        assert bob_cli.get(f"/api/reader/books/{book1['id']}/annotations").json()["annotations"] == []
        upd_ann = admin_cli.post(
            f"/api/reader/books/{book1['id']}/annotations/{ann_id}",
            json={"color": "sky", "note": "修订批注"},
        ).json()
        assert upd_ann["ok"] is True and upd_ann["color"] == "sky" and upd_ann["note"] == "修订批注"
        assert admin_cli.delete(f"/api/reader/books/{book1['id']}/annotations/{ann_id}").status_code == 200

        # Custom collections CRUD + bookshelf filter & sort
        col_res = admin_cli.post("/api/library/collections", json={"name": "修仙精读"}).json()
        assert col_res["ok"] is True
        col_id = col_res["collection"]["id"]
        assert admin_cli.post(f"/api/library/collections/{col_id}/books", json={"bookId": book1["id"]}).status_code == 200
        col_lib = admin_cli.get(f"/api/library?collection={col_id}&sort=title").json()
        assert len(col_lib["books"]) == 1
        assert col_id in col_lib["books"][0]["collectionIds"]
        assert admin_cli.delete(f"/api/library/collections/{col_id}/books/{book1['id']}").status_code == 200
        assert admin_cli.delete(f"/api/library/collections/{col_id}").status_code == 200

        # Mark finished when percent >= 99
        admin_cli.post(
            f"/api/reader/books/{book1['id']}/progress",
            json={"chapterIdx": 1, "chapterTitle": "第二章 灵草秘境", "scrollRatio": 1.0, "percent": 99.5},
        )
        fin_book = admin_cli.get("/api/library").json()["books"][0]
        assert fin_book["status"] == "finished"
        assert fin_book["finishedAt"] > 0
        assert admin_cli.delete(f"/api/reader/books/{book1['id']}/bookmarks/{bm['id']}").status_code == 200

        # Orphan file cleanup: admin removes -> file stays for bob; bob removes -> physical file removed
        assert admin_cli.delete(f"/api/library/books/{book1['id']}").status_code == 200
        assert stored_epubs[0].is_file()
        assert bob_cli.delete(f"/api/library/books/{book1['id']}").status_code == 200
        assert not stored_epubs[0].is_file()

        # GB18030 TXT auto-decoding & Chinese chapter splitting
        up_txt = admin_cli.post(
            "/api/library/upload?filename=修仙记.txt",
            content=txt_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert up_txt.status_code == 200
        txt_book = up_txt.json()["book"]
        assert txt_book["title"] == "修仙记"
        txt_meta = admin_cli.get(f"/api/reader/books/{txt_book['id']}/meta").json()
        titles = [c["title"] for c in txt_meta["toc"]]
        assert any("第一章" in t for t in titles)
        assert any("第二章" in t for t in titles)
        ch_idx = next(c["index"] for c in txt_meta["toc"] if "第一章" in c["title"])
        ch_txt = admin_cli.get(f"/api/reader/books/{txt_book['id']}/chapter/{ch_idx}").json()
        assert "山村少年偶然得到一只小绿瓶" in ch_txt["html"]
        assert "reader-ch-title" not in ch_txt["html"]
        txt_srch = admin_cli.get(f"/api/reader/books/{txt_book['id']}/search?q=小绿瓶").json()
        assert txt_srch["ok"] is True and txt_srch["total"] == 1

        # PDF HTTP Range (206 Partial Content & 416 Range Not Satisfiable)
        up_pdf = admin_cli.post(
            "/api/library/upload?filename=guide.pdf",
            content=pdf_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert up_pdf.status_code == 200
        pdf_book = up_pdf.json()["book"]
        r_part = admin_cli.get(
            f"/api/reader/books/{pdf_book['id']}/file?inline=1",
            headers={"Range": "bytes=0-15"},
        )
        assert r_part.status_code == 206
        assert r_part.content == pdf_bytes[:16]
        assert r_part.headers["accept-ranges"] == "bytes"
        assert "inline" in r_part.headers["content-disposition"]
        assert admin_cli.get(
            f"/api/reader/books/{pdf_book['id']}/file?inline=1",
            headers={"Range": "bytes=999999-1000000"},
        ).status_code == 416

        # Import existing cached file from local-downloads/
        settings.local_download_dir.mkdir(parents=True, exist_ok=True)
        (settings.local_download_dir / "缓存小说.txt").write_text("第一章 开篇\n测试缓存导入内容。\n", encoding="utf-8")
        assert admin_cli.get("/api/library").json()["importableCacheCount"] >= 1
        imp = admin_cli.post("/api/library/import-cache", json={}).json()
        assert imp["ok"] is True
        assert imp["count"] >= 1


def test_library_fetch_downloads_once_then_reuses_dedup_cache(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="auto")
    epub_bytes = _make_sample_epub(title="秒开缓存书", author="测试作者")
    cli = _make_fake_cli(download_epub=epub_bytes)
    app = create_app(settings, cli=cli)

    with TestClient(app) as client:
        r1 = client.post(
            "/api/library/fetch",
            json={"id": "998877:abc123", "title": "秒开缓存书", "author": "测试作者", "ext": "epub"},
        ).json()
        assert r1["ok"] is True and r1["ready"] is False
        job_id = r1["job"]

        # Wait briefly for DownloadWorkerPool to finish ingesting into permanent library
        done_job = None
        for _ in range(40):
            jobs = client.get("/api/jobs").json()["jobs"]
            j = next((x for x in jobs if x["id"] == job_id), None)
            if j and j["status"] == "done":
                done_job = j
                break
            time.sleep(0.05)

        assert done_job is not None
        assert done_job.get("bookId")

        # Second fetch for the same z_ref returns ready=True immediately without a second download
        r2 = client.post(
            "/api/library/fetch",
            json={"id": "998877:abc123", "title": "秒开缓存书", "author": "测试作者", "ext": "epub"},
        ).json()
        assert r2["ok"] is True
        assert r2["ready"] is True
        assert r2["book"]["id"] == done_job["bookId"]
