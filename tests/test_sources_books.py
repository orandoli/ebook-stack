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
        # Both / and /books render HTML before auth so login screen works
        r_books = client.get("/books")
        assert r_books.status_code == 200
        assert "books-main.js" in r_books.text
        assert "books.css" in r_books.text
        assert "btnCheckPool" not in r_books.text

        # Setup admin + create non-admin reader
        assert client.post("/api/auth/setup", json={"username": "admin", "password": "secret123"}).status_code == 200
        assert client.get("/").status_code == 200
        assert client.get("/admin").status_code == 200
        assert client.post(
            "/api/auth/users",
            json={"username": "reader1", "password": "readerpass", "role": "user"},
        ).status_code == 200

        # Login as non-admin reader1 -> / and /admin redirect to /books
        assert client.post("/api/auth/logout").status_code == 200
        assert client.post("/api/auth/login", json={"username": "reader1", "password": "readerpass"}).status_code == 200

        r_root = client.get("/", follow_redirects=False)
        assert r_root.status_code == 302
        assert r_root.headers["location"] == "/books"

        r_admin = client.get("/admin", follow_redirects=False)
        assert r_admin.status_code == 302
        assert r_admin.headers["location"] == "/books"

        # /books itself loads 200
        assert client.get("/books").status_code == 200

        # Admin-only routes reject non-admin
        assert client.get("/api/admin/sources").status_code == 403
        assert client.post("/api/admin/sources", json={"id": "zlib", "enabled": False}).status_code == 403
        assert client.get("/api/pool").status_code == 403
        assert client.get("/api/jobs").status_code == 403
        assert client.post("/api/search", json={"query": "test"}).status_code == 403
        assert client.post("/api/download", json={"id": "101:abc"}).status_code == 403
        assert client.post("/api/library/import-cache", json={}).status_code == 403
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
        assert item0["source"] == "catalog"
        assert item0["cover"].startswith("/api/cover?url=")
        assert "secret-mirror" not in json.dumps(z_res)
        assert "acc-secret-01" not in json.dumps(z_res)
        assert "zlib" not in json.dumps(z_res).lower()
        assert z_res["items"][1]["canReadOnline"] is False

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
