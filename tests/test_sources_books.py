"""Tests for v2.2.0 route separation (/books vs /), unified sources, admin toggles, and library meta."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from zweb.app import create_app
from zweb.core.config import Settings


class FakeSourceCli:
    def __init__(self, sample_books: list[dict[str, Any]] | None = None):
        self.calls: list[list[str]] = []
        self.sample_books = sample_books or [
            {
                "id": "101:abc",
                "title": "深入理解网络编程",
                "authors": ["张三"],
                "extension": "epub",
                "year": "2024",
                "size": "2.4 MB",
                "language": "Chinese",
                "cover": "https://img.example.org/cover101.jpg",
                "domain": "https://secret-mirror.example.org",
                "account": "acc-secret-01",
            },
            {
                "id": "102:def",
                "title": "旧版 Kindle 指南",
                "authors": ["李四"],
                "extension": "mobi",
                "year": "2020",
                "size": "1.1 MB",
                "language": "Chinese",
                "cover": "",
            },
        ]

    async def version(self) -> str:
        return "zlib test"

    async def run(self, args: list[str], **kwargs: Any):
        self.calls.append(list(args))
        if args and args[0] == "search":
            return 0, json.dumps({"results": self.sample_books, "total": len(self.sample_books)}), ""
        if args and args[0] == "download":
            dl_dir = Path(kwargs.get("download_dir") or args[args.index("--dir") + 1])
            dl_dir.mkdir(parents=True, exist_ok=True)
            ref = args[1]
            ext = ".mobi" if "102" in ref else ".txt"
            out_file = dl_dir / f"fetched_{ref.replace(':', '_')}{ext}"
            out_file.write_bytes("第一章 开篇\n\n这是测试电子书正文内容。\n".encode("utf-8"))
            return 0, json.dumps({"path": str(out_file), "name": out_file.name, "size": out_file.stat().st_size}), ""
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


def test_books_route_and_non_admin_redirect(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="session")
    app = create_app(settings, cli=FakeSourceCli())

    with TestClient(app) as client:
        # Unauthenticated /books redirects cleanly to / login page
        r_books_unauth = client.get("/books", follow_redirects=False)
        assert r_books_unauth.status_code == 302
        assert r_books_unauth.headers["location"] == "/"

        # Setup admin + create non-admin reader
        assert client.post("/api/auth/setup", json={"username": "admin", "password": "secret123"}).status_code == 200
        assert client.get("/").status_code == 200
        assert client.get("/admin").status_code == 200
        assert client.post(
            "/api/auth/users",
            json={"username": "reader1", "password": "readerpass", "role": "user"},
        ).status_code == 200

        # Login as non-admin reader1 -> / serves the workbench, /admin redirects to /
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/books", follow_redirects=False).status_code == 302
        assert client.post("/api/auth/login", json={"username": "reader1", "password": "readerpass"}).status_code == 200

        r_root = client.get("/", follow_redirects=False)
        assert r_root.status_code == 200

        r_admin = client.get("/admin", follow_redirects=False)
        assert r_admin.status_code == 302
        assert r_admin.headers["location"] == "/"

        # Authenticated /books itself loads 200 and preserves Apple Books UI & zero Z-Library leaks
        r_books = client.get("/books")
        assert r_books.status_code == 200
        assert "books-main.js" in r_books.text
        assert "books.css" in r_books.text
        assert "btnCheckPool" not in r_books.text
        assert "bkCtxBackdrop" in r_books.text
        assert "bkCtxMenu" in r_books.text
        assert "bkPickColBackdrop" in r_books.text
        assert "bkDiscoverCatsSec" in r_books.text
        assert "bkGoalSection" in r_books.text
        assert "bkGoalGaugeArc" in r_books.text
        assert "bkStreakWeek" in r_books.text
        assert "bkGoalModalBackdrop" in r_books.text
        assert "bkCollectionsFlatList" in r_books.text
        assert "bkColEditBtn" in r_books.text
        assert "bkSelectBar" in r_books.text
        assert "bkSelBarTop" in r_books.text
        assert "bkLibMorePop" not in r_books.text
        assert "探索我的书库" not in r_books.text
        assert "快捷发现" not in r_books.text
        assert "bkTrendingChips" not in r_books.text
        assert "Z-Library" not in r_books.text

        # All 36 recommendation covers are bundled as valid non-empty JPEGs and served at /static/covers/
        covers_dir = Path(__file__).resolve().parent.parent / "zweb" / "static" / "covers"
        jpgs = sorted(covers_dir.glob("rec-*.jpg"))
        assert len(jpgs) >= 36
        for jpg in jpgs:
            head = jpg.read_bytes()[:4]
            assert head[:3] == b"\xff\xd8\xff", f"Invalid JPEG header in {jpg.name}"
        r_cov = client.get("/static/covers/rec-lit-1.jpg")
        assert r_cov.status_code == 200
        assert r_cov.headers.get("content-type", "").startswith("image/jpeg")

        # Admin-only routes reject non-admin
        assert client.get("/api/admin/sources").status_code == 403
        assert client.post("/api/admin/sources", json={"id": "zlib", "enabled": False}).status_code == 403
        assert client.get("/api/pool").status_code == 403
        assert client.post("/api/library/import-cache", json={}).status_code == 403

        # Regular users may list their own jobs and search, but ingest download stays admin-only
        assert client.get("/api/jobs").status_code == 200
        sr = client.post("/api/search", json={"query": "test"})
        assert sr.status_code == 200
        sr_body = sr.json()
        assert "account" not in sr_body and "domain" not in sr_body and "raw" not in sr_body
        assert "secret-mirror" not in json.dumps(sr_body)
        assert "acc-secret-01" not in json.dumps(sr_body)
        assert all("domain" not in b and "account" not in b for b in sr_body["results"])
        assert client.post("/api/download", json={"id": "101:abc", "mode": "ingest"}).status_code == 403
        assert client.post("/api/download", json={"id": "101:abc", "mode": "both"}).status_code == 403
        st_user = client.get("/api/status").json()
        assert "domain" not in st_user
        assert "pool" not in st_user
        assert "downloadDir" not in st_user


def test_sources_search_sanitization_and_admin_toggle(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="auto")
    # Provide a dummy session file so zlib reports healthy=True
    sess = settings.home / ".config" / "zlib" / "session.json"
    sess.parent.mkdir(parents=True, exist_ok=True)
    sess.write_text('{"domain": "https://secret-mirror.example.org"}', encoding="utf-8")

    app = create_app(settings, cli=FakeSourceCli())
    with TestClient(app) as client:
        # Upload a local TXT book so local source search & inLibraryBookId work
        txt_bytes = "第一章 江南夜雨\n\n夜色渐深，窗外细雨绵绵。\n".encode("utf-8")
        up = client.post("/api/library/upload?filename=江南夜读记.txt", content=txt_bytes)
        assert up.status_code == 200
        local_book_id = up.json()["book"]["id"]

        # List user-facing sources: strictly white-labeled & zero Z-Library/health leakage
        srcs = client.get("/api/sources").json()
        assert srcs["ok"] is True
        ids = [s["id"] for s in srcs["sources"]]
        assert "catalog" in ids and "local" in ids
        raw_dump = json.dumps(srcs, ensure_ascii=False)
        assert "secret-mirror" not in raw_dump
        assert "stats" not in raw_dump
        assert "healthy" not in raw_dump
        assert "Z-Library" not in raw_dump
        assert "zlib" not in raw_dump

        # Unified default search (source=auto) merges local library + online catalog cleanly without Z-Library leak
        auto_res = client.get("/api/sources/search?q=江南").json()
        assert auto_res["ok"] is True
        assert auto_res["source"] == "auto"
        assert any(it["inLibraryBookId"] == local_book_id for it in auto_res["items"])
        assert any(it["id"] == "101:abc" and it["source"] == "catalog" for it in auto_res["items"])
        assert "zlib" not in json.dumps(auto_res, ensure_ascii=False).lower()

        # Local source search finds uploaded book
        loc_res = client.get("/api/sources/search?source=local&q=江南").json()
        assert loc_res["ok"] is True
        assert len(loc_res["items"]) == 1
        assert loc_res["items"][0]["inLibraryBookId"] == local_book_id
        assert loc_res["items"][0]["canReadOnline"] is True

        # Online catalog search is sanitized (no domain/account/zlib leak, cover proxied)
        z_res = client.get("/api/sources/search?source=catalog&q=网络编程").json()
        assert z_res["ok"] is True
        assert z_res["source"] == "catalog"
        assert len(z_res["items"]) == 2
        item0 = z_res["items"][0]
        assert item0["canReadOnline"] is True
        assert item0["canIngest"] is True
        assert item0["source"] == "catalog"
        assert item0["cover"].startswith("/api/cover?url=")
        assert "secret-mirror" not in json.dumps(z_res)
        assert "acc-secret-01" not in json.dumps(z_res)
        assert "zlib" not in json.dumps(z_res).lower()
        assert z_res["items"][1]["canReadOnline"] is True
        assert z_res["items"][1]["canIngest"] is True

        # Admin disables Z-Library source -> disappears from /api/sources & blocks explicit search/fetch/download
        dis = client.post("/api/admin/sources", json={"id": "zlib", "enabled": False})
        assert dis.status_code == 200
        srcs_after = client.get("/api/sources").json()["sources"]
        assert [s["id"] for s in srcs_after] == ["local"]

        # Unified auto search falls back cleanly to local library when online is disabled
        auto_dis = client.get("/api/sources/search?q=江南").json()
        assert auto_dis["ok"] is True
        assert [it["inLibraryBookId"] for it in auto_dis["items"]] == [local_book_id]

        assert client.get("/api/sources/search?source=zlib&q=网络").status_code == 403
        assert client.get("/api/sources/search?source=catalog&q=").status_code == 403
        assert client.post("/api/library/fetch", json={"id": "101:abc", "source": "catalog", "ext": "epub"}).status_code == 403
        assert client.post("/api/sources/download", json={"id": "102:def", "source": "catalog"}).status_code == 403

        # Cannot disable built-in local source
        assert client.post("/api/admin/sources", json={"id": "local", "enabled": False}).status_code == 400

        # Re-enable zlib -> works again & download job appears in /api/library/jobs sanitized
        assert client.post("/api/admin/sources", json={"id": "zlib", "enabled": True}).status_code == 200
        dl_res = client.post("/api/sources/download", json={"id": "102:def", "source": "zlib", "title": "旧版指南"})
        assert dl_res.status_code == 200
        job_id = dl_res.json()["job"]
        assert job_id

        # Poll /api/library/jobs until done
        found_job = None
        for _ in range(30):
            jobs_resp = client.get("/api/library/jobs").json()
            found_job = next((j for j in jobs_resp["jobs"] if j["id"] == job_id), None)
            if found_job and found_job["status"] == "done":
                break
            time.sleep(0.1)
        assert found_job is not None
        assert found_job["status"] == "done"
        assert found_job["downloadUrl"].startswith("/api/local-files/")
        assert "account" not in found_job


def test_library_meta_patch_want_hidden_and_admin_search_enrichment(tmp_path: Path):
    settings = _make_settings(tmp_path, auth_mode="auto")
    app = create_app(settings, cli=FakeSourceCli())

    with TestClient(app) as client:
        # Fetch 101:abc into library
        f = client.post("/api/library/fetch", json={"id": "101:abc", "title": "深入理解网络编程", "ext": "txt"})
        assert f.status_code == 200
        job_id = f.json()["job"]

        book_id = ""
        for _ in range(30):
            jobs = client.get("/api/library/jobs").json()["jobs"]
            j = next((x for x in jobs if x["id"] == job_id), None)
            if j and j["status"] == "done":
                book_id = j["bookId"]
                break
            time.sleep(0.1)
        assert book_id

        # Admin /api/search now enriches 101:abc with inLibraryBookId
        sr = client.post("/api/search", json={"query": "网络编程"}).json()
        assert sr["ok"] is True
        hit = next(x for x in sr["results"] if x["id"] == "101:abc")
        assert hit["inLibraryBookId"] == book_id

        # PATCH: rename + wantToRead + hide from continueReading
        p1 = client.patch(
            f"/api/library/books/{book_id}",
            json={"title": "网络编程精要（修订）", "wantToRead": True, "hiddenFromContinue": True},
        )
        assert p1.status_code == 200
        assert p1.json()["book"]["title"] == "网络编程精要（修订）"
        assert p1.json()["book"]["wantToRead"] is True
        assert p1.json()["book"]["hiddenFromContinue"] is True

        # Check want filter, ebooks filter, and hiddenFromContinue exclusion
        lib_all = client.get("/api/library").json()
        assert lib_all["counts"]["want"] == 1
        assert lib_all["counts"]["ebooks"] == 1
        assert lib_all["counts"]["pdf"] == 0
        assert all(b["id"] != book_id for b in lib_all["continueReading"])

        lib_want = client.get("/api/library?status=want").json()
        assert [b["id"] for b in lib_want["books"]] == [book_id]

        lib_ebooks = client.get("/api/library?ext=ebooks").json()
        assert [b["id"] for b in lib_ebooks["books"]] == [book_id]

        # Saving progress restores the book into continueReading automatically
        sp = client.post(
            f"/api/reader/books/{book_id}/progress",
            json={"chapterIdx": 0, "chapterTitle": "第一章", "scrollRatio": 0.25, "percent": 25.0},
        )
        assert sp.status_code == 200
        lib_after = client.get("/api/library").json()
        assert any(b["id"] == book_id for b in lib_after["continueReading"])


def _build_minimal_mobi(title: str, author: str, html_body: str, *, encryption: int = 0) -> bytes:
    """Construct a valid minimal uncompressed PalmDB + MOBI + EXTH binary for unit tests."""
    import struct

    text_bytes = html_body.encode("utf-8")
    exth_records = []
    for rtype, val in ((100, author.encode("utf-8")), (503, title.encode("utf-8"))):
        rlen = 8 + len(val)
        exth_records.append(struct.pack(">II", rtype, rlen) + val)
    exth_block = b"EXTH" + struct.pack(">II", 12 + sum(len(x) for x in exth_records), len(exth_records)) + b"".join(exth_records)
    mobi_hdr_len = 232
    rec0_prefix = bytearray(16 + mobi_hdr_len)
    struct.pack_into(">HHIHHH", rec0_prefix, 0, 1, 0, len(text_bytes), 1, 4096, encryption)
    rec0_prefix[16:20] = b"MOBI"
    struct.pack_into(">I", rec0_prefix, 20, mobi_hdr_len)
    struct.pack_into(">I", rec0_prefix, 28, 65001)
    title_bytes = title.encode("utf-8")
    full_name_off = len(rec0_prefix) + len(exth_block)
    struct.pack_into(">II", rec0_prefix, 84, full_name_off, len(title_bytes))
    struct.pack_into(">I", rec0_prefix, 108, 0xFFFFFFFF)
    struct.pack_into(">I", rec0_prefix, 128, 0x40)
    rec0 = bytes(rec0_prefix) + exth_block + title_bytes + b"\x00\x00"

    pdb_hdr = bytearray(78)
    pdb_hdr[0:8] = b"TestBook"
    pdb_hdr[60:68] = b"BOOKMOBI"
    struct.pack_into(">H", pdb_hdr, 76, 2)
    off0 = 78 + 16
    off1 = off0 + len(rec0)
    rec_tbl = struct.pack(">II", off0, 0) + struct.pack(">II", off1, 1)
    return bytes(pdb_hdr) + rec_tbl + rec0 + text_bytes


def test_multiformat_upload_parse_read_and_download_fallback(tmp_path: Path):
    import io
    import zipfile

    settings = _make_settings(tmp_path, auth_mode="auto")
    app = create_app(settings, cli=FakeSourceCli())

    with TestClient(app) as client:
        # 1. Verify /books HTML exposes extended format pills and accept list
        r_html = client.get("/books")
        assert r_html.status_code == 200
        for ext_label in ("EPUB", "PDF", "MOBI", "AZW3", "TXT", "FB2", "DOCX"):
            assert ext_label in r_html.text
        assert ".mobi" in r_html.text and ".fb2" in r_html.text and ".docx" in r_html.text

        # 2. Markdown upload -> multi-chapter HTML + full-text search
        md_data = "# Markdown 手册\n\n简介。\n\n## 第一节 环境\n\n支持 **粗体** 与 `uvicorn` 命令。\n\n## 第二节 总结\n\n安全渲染结束。\n".encode("utf-8")
        up_md = client.post("/api/library/upload?filename=manual.md", content=md_data)
        assert up_md.status_code == 200
        md_id = up_md.json()["book"]["id"]
        meta_md = client.get(f"/api/reader/books/{md_id}/meta").json()
        assert meta_md["renderMode"] == "flow"
        assert len(meta_md["toc"]) >= 2
        ch_md = client.get(f"/api/reader/books/{md_id}/chapter/1").json()
        assert "<strong>粗体</strong>" in ch_md["html"]
        assert "<code>uvicorn</code>" in ch_md["html"]
        sr_md = client.get(f"/api/reader/books/{md_id}/search?q=uvicorn").json()
        assert sr_md["total"] >= 1

        # 3. HTML upload -> sanitized script stripped
        html_data = "<html><head><title>HTML 示例书</title></head><body><h1>第一章</h1><p>安全正文</p><script>alert(1)</script><h2>第二章</h2><p>次章内容</p></body></html>".encode("utf-8")
        up_html = client.post("/api/library/upload?filename=sample.html", content=html_data)
        assert up_html.status_code == 200
        html_id = up_html.json()["book"]["id"]
        ch_html = client.get(f"/api/reader/books/{html_id}/chapter/0").json()
        assert "<script" not in ch_html["html"].lower()
        assert "安全正文" in ch_html["html"]

        # 4. FB2 upload -> title, author, sections
        fb2_data = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
            "<description><title-info>"
            "<author><first-name>林</first-name><last-name>青岚</last-name></author>"
            "<book-title>FB2  测试集</book-title>"
            "</title-info></description>"
            "<body><section><title><p>序章</p></title><p>夜雨初歇。</p></section>"
            "<section><title><p>正篇</p></title><p>云散星明。</p></section></body>"
            "</FictionBook>"
        ).encode("utf-8")
        up_fb2 = client.post("/api/library/upload?filename=story.fb2", content=fb2_data)
        assert up_fb2.status_code == 200
        assert up_fb2.json()["book"]["title"] == "FB2  测试集"
        assert "青岚" in up_fb2.json()["book"]["author"]
        fb2_id = up_fb2.json()["book"]["id"]
        assert len(client.get(f"/api/reader/books/{fb2_id}/meta").json()["toc"]) == 2

        # 5. DOCX upload -> core title + headings
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "docProps/core.xml",
                '<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>DOCX 规范书</dc:title><dc:creator>作者甲</dc:creator></cp:coreProperties>',
            )
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>第一章 总览</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>DOCX 段落一。</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>第二章 细节</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>DOCX 段落二。</w:t></w:r></w:p>'
                "</w:body></w:document>",
            )
        up_docx = client.post("/api/library/upload?filename=spec.docx", content=buf.getvalue())
        assert up_docx.status_code == 200
        assert up_docx.json()["book"]["title"] == "DOCX 规范书"
        docx_id = up_docx.json()["book"]["id"]
        assert len(client.get(f"/api/reader/books/{docx_id}/meta").json()["toc"]) == 2

        # 6. RTF upload -> \u Unicode decode
        rtf_data = rb"{\rtf1\ansi\ansicpg936 \u27979?\u35797?\par \u20869?\u23481?}"
        up_rtf = client.post("/api/library/upload?filename=note.rtf", content=rtf_data)
        assert up_rtf.status_code == 200
        rtf_id = up_rtf.json()["book"]["id"]
        ch_rtf = client.get(f"/api/reader/books/{rtf_id}/chapter/0").json()
        assert "测试" in ch_rtf["html"] and "内容" in ch_rtf["html"]

        # 7. Unencrypted MOBI -> parsed into flow reader; Encrypted MOBI & DJVU -> accepted safely with renderMode="download"
        mobi_plain = _build_minimal_mobi("MOBI 奇书", "匿名作者", "<h1>第一回</h1><p>风起青萍之末。</p><script>bad()</script>")
        up_mobi = client.post("/api/library/upload?filename=book.mobi", content=mobi_plain)
        assert up_mobi.status_code == 200
        assert up_mobi.json()["book"]["title"] == "MOBI 奇书"
        mobi_id = up_mobi.json()["book"]["id"]
        assert client.get(f"/api/reader/books/{mobi_id}/meta").json()["renderMode"] == "flow"
        assert "风起青萍之末" in client.get(f"/api/reader/books/{mobi_id}/chapter/0").json()["html"]

        mobi_drm = _build_minimal_mobi("DRM 加密书", "未知", "<p>hidden</p>", encryption=2)
        up_drm = client.post("/api/library/upload?filename=drm.azw3", content=mobi_drm)
        assert up_drm.status_code == 200
        drm_id = up_drm.json()["book"]["id"]
        assert client.get(f"/api/reader/books/{drm_id}/meta").json()["renderMode"] == "download"

        up_djvu = client.post("/api/library/upload?filename=scan.djvu", content=b"AT&TFORM0000DJVM")
        assert up_djvu.status_code == 200
        djvu_id = up_djvu.json()["book"]["id"]
        assert client.get(f"/api/reader/books/{djvu_id}/meta").json()["renderMode"] == "download"

        # 8. Fetching mobi from online source succeeds (no longer rejected with 400!)
        f_mobi = client.post("/api/library/fetch", json={"id": "102:def", "source": "catalog", "title": "旧版指南", "ext": "mobi"})
        assert f_mobi.status_code == 200

        # 9. Unsafe executables remain blocked
        assert client.post("/api/library/upload?filename=malware.exe", content=b"MZ").status_code == 400


def test_collections_phase_ab_rename_reorder_manual_sort_batch_and_pdf_cover(tmp_path: Path):
    import fitz

    settings = _make_settings(tmp_path, auth_mode="auto")
    app = create_app(settings, cli=FakeSourceCli())

    with TestClient(app) as client:
        # Upload 2 TXT books + 1 real PDF (generated via PyMuPDF) to test PDF cover extraction
        b1 = client.post("/api/library/upload?filename=alpha.txt", content="正文一\n\n内容。\n".encode("utf-8")).json()["book"]
        b2 = client.post("/api/library/upload?filename=beta.txt", content="正文二\n\n内容。\n".encode("utf-8")).json()["book"]

        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 120), "LTCC Design Reference", fontsize=22)
        doc.set_metadata({"title": "LTCC PDF Cover Test", "author": "Lab"})
        pdf_bytes = doc.tobytes()
        doc.close()

        pdf_up = client.post("/api/library/upload?filename=ltcc.pdf", content=pdf_bytes)
        assert pdf_up.status_code == 200
        pdf_book = pdf_up.json()["book"]
        assert pdf_book["hasCover"] is True
        assert pdf_book["author"] == "Lab"
        cov_resp = client.get(pdf_book["coverUrl"])
        assert cov_resp.status_code == 200
        assert cov_resp.content[:3] == b"\xff\xd8\xff"

        # Create 2 collections, rename one, check 409 duplicate protection, reorder them
        c1 = client.post("/api/library/collections", json={"name": "网络编程"}).json()["collection"]
        c2 = client.post("/api/library/collections", json={"name": "考研"}).json()["collection"]
        assert c1["sortOrder"] < c2["sortOrder"]

        rn = client.patch(f"/api/library/collections/{c1['id']}", json={"name": "小说精选"})
        assert rn.status_code == 200
        assert rn.json()["collection"]["name"] == "小说精选"
        assert client.patch(f"/api/library/collections/{c2['id']}", json={"name": "小说精选"}).status_code == 409

        ro = client.patch("/api/library/collections/reorder", json={"collectionIds": [c2["id"], c1["id"]]})
        assert ro.status_code == 200
        assert [c["id"] for c in ro.json()["collections"]] == [c2["id"], c1["id"]]

        # Batch add 3 books to collection c1, then reorder inside collection c1 and check sort=manual
        ba = client.post("/api/library/books/batch", json={
            "bookIds": [b1["id"], b2["id"], pdf_book["id"]],
            "action": "add_collection",
            "collectionId": c1["id"],
        })
        assert ba.status_code == 200
        assert ba.json()["affected"] == 3

        desired_col_order = [pdf_book["id"], b2["id"], b1["id"]]
        co = client.patch(f"/api/library/collections/{c1['id']}/order", json={"bookIds": desired_col_order})
        assert co.status_code == 200
        col_lib = client.get(f"/api/library?collection={c1['id']}&sort=manual").json()
        assert [b["id"] for b in col_lib["books"]] == desired_col_order

        # Bookshelf manual order independent of collection order
        desired_shelf_order = [b2["id"], b1["id"], pdf_book["id"]]
        bo = client.patch("/api/library/books/order", json={"bookIds": desired_shelf_order})
        assert bo.status_code == 200
        shelf_lib = client.get("/api/library?sort=manual").json()
        assert [b["id"] for b in shelf_lib["books"]] == desired_shelf_order

        # Batch mark_finished -> verify finished count & finishedAt populated, then batch delete 1 book
        bf = client.post("/api/library/books/batch", json={"bookIds": [b1["id"], b2["id"]], "action": "mark_finished"})
        assert bf.status_code == 200
        assert bf.json()["affected"] == 2
        fin_lib = client.get("/api/library?status=finished").json()
        assert len(fin_lib["books"]) == 2
        assert all(b["finishedAt"] > 0 for b in fin_lib["books"])

        bd = client.post("/api/library/books/batch", json={"bookIds": [b1["id"]], "action": "delete"})
        assert bd.status_code == 200
        assert client.get("/api/library").json()["counts"]["all"] == 2
