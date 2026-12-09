"""Tests for v2.5.0: self-hosted Android APK release management and single-bundle offline reader downloads."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient

from zweb.app import create_app
from zweb.core.config import Settings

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
            "</metadata>"
            "<manifest>"
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '<item id="cover-img" href="images/cover.png" media-type="image/png"/>'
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
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<h1>第一章 初入山门</h1>"
            "<p>韩立背起行囊踏上山路。</p>"
            "<script>window.pwned = true;</script>"
            '<img src="../images/cover.png" onerror="alert(1)" alt="插图"/>'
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


def _make_sample_txt() -> bytes:
    return (
        "第一章 灵根初现\n山村少年偶然得到一只小绿瓶。\n\n"
        "第二章 踏入仙途\n七玄门外风云起。\n"
    ).encode("utf-8")


def _make_settings(tmp_path: Path) -> Settings:
    cfg = Settings.from_env({
        "HOME": str(tmp_path / "home"),
        "ZLIB_DOWNLOAD_DIR": str(tmp_path / "downloads"),
        "ZLIB_LIBRARY_DIR": str(tmp_path / "library"),
        "ZWEB_DOMAINS_FILE": str(tmp_path / "harvest" / "domains.json"),
        "ZWEB_ACCOUNTS_FILE": str(tmp_path / "harvest" / "accounts.json"),
        "LANDING_DIR": str(tmp_path / "landing"),
        "ZWEB_AUTH_MODE": "session",
        "ZWEB_POOL_AUTO_REPLENISH": "0",
    })
    return replace(cfg, static_dir=Path(__file__).resolve().parent.parent / "zweb" / "static")


def _make_fake_cli() -> Mock:
    cli = Mock()
    cli.version = AsyncMock(return_value="zlib test")
    cli.run = AsyncMock(return_value=(0, "{}", ""))
    return cli


def _make_minimal_axml_apk(pkg: str = "com.ebookstack.books", version_code: int = 7, version_name: str = "1.2.0") -> bytes:
    import io
    import struct
    import zipfile

    strings = ["manifest", "package", "versionCode", "versionName", pkg, version_name]
    str_bytes = b""
    offsets = []
    for s in strings:
        offsets.append(len(str_bytes))
        b = s.encode("utf-8")
        str_bytes += struct.pack("<BB", len(b), len(b)) + b + b"\x00"
    str_bytes += b"\x00" * ((-len(str_bytes)) % 4)
    str_start = 28 + 4 * len(strings)
    pool = struct.pack("<HHIIIIII", 0x0001, 28, str_start + len(str_bytes), len(strings), 0, 0x100, str_start, 0) + struct.pack(f"<{len(strings)}I", *offsets) + str_bytes
    resmap = struct.pack("<HHI", 0x0180, 8, 8 + 16) + struct.pack("<4I", 0, 0, 0x0101021B, 0x0101021C)

    def attr(name_idx, raw_idx, val_type, data):
        return struct.pack("<IIIHBBI", 0xFFFFFFFF, name_idx, raw_idx, 8, 0, val_type, data)

    elem = struct.pack("<HHIII", 0x0102, 16, 96, 1, 0xFFFFFFFF) + struct.pack("<IIHHHHHH", 0xFFFFFFFF, 0, 20, 20, 3, 0, 0, 0) + attr(1, 4, 0x03, 4) + attr(2, 0xFFFFFFFF, 0x10, int(version_code)) + attr(3, 5, 0x03, 5)
    axml = struct.pack("<HHI", 0x0003, 8, 8 + len(pool) + len(resmap) + len(elem)) + pool + resmap + elem

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", axml)
        zf.writestr("classes.dex", b"dex\n035\x00" + b"\x00" * 92)
    return buf.getvalue()


def test_app_release_auth_upload_download_and_delete(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app = create_app(settings, cli=_make_fake_cli())
    repo_root = Path(__file__).resolve().parent.parent
    apk_path = repo_root / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if apk_path.is_file():
        apk_bytes = apk_path.read_bytes()
        gradle_text = (repo_root / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        expected_version_code = int(re.search(r"\bversionCode\s*=\s*(\d+)", gradle_text).group(1))
        expected_version_name = re.search(r'\bversionName\s*=\s*"([^"]+)"', gradle_text).group(1)
    else:
        apk_bytes = _make_minimal_axml_apk()
        expected_version_code = 7
        expected_version_name = "1.2.0"
    expected_sha256 = hashlib.sha256(apk_bytes).hexdigest()

    with TestClient(app) as client:
        # Guest access blocked (401)
        assert client.get("/api/app/latest").status_code == 401
        assert client.get("/api/app/download").status_code == 401
        assert client.post("/api/admin/app/upload", content=b"not-an-apk").status_code == 401
        assert client.delete("/api/admin/app/release").status_code == 401

        # Setup admin and regular member
        assert client.post("/api/auth/setup", json={"username": "admin", "password": "secret123"}).status_code == 200
        assert client.post("/api/auth/users", json={"username": "reader", "password": "reader123", "role": "user"}).status_code == 200

        # Regular user sees available=False and 404 before release, and 403 on admin endpoints
        assert client.post("/api/auth/login", json={"username": "reader", "password": "reader123"}).status_code == 200
        r_latest_empty = client.get("/api/app/latest")
        assert r_latest_empty.status_code == 200
        assert r_latest_empty.json()["available"] is False
        assert client.get("/api/app/download").status_code == 404
        assert client.post("/api/admin/app/upload", content=apk_bytes).status_code == 403
        assert client.delete("/api/admin/app/release").status_code == 403

        # Admin rejects invalid APK
        assert client.post("/api/auth/login", json={"username": "admin", "password": "secret123"}).status_code == 200
        assert client.post("/api/admin/app/upload", content=b"invalid-zip-payload").status_code == 400

        # Admin uploads real APK (or synthetic fallback) and binary AXML metadata is parsed accurately
        r_up = client.post(
            "/api/admin/app/upload?notes=%E6%96%B0%E5%A2%9E%E5%BF%AB%E9%80%9F%E7%A6%BB%E7%BA%BF%E5%8C%85",
            content=apk_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_up.status_code == 200
        up_data = r_up.json()
        assert up_data["available"] is True
        assert up_data["versionCode"] == expected_version_code
        assert up_data["versionName"] == expected_version_name
        assert up_data["packageName"] == "com.ebookstack.books"
        assert up_data["sha256"] == expected_sha256
        assert up_data["notes"] == "新增快速离线包"

        # Regular user sees release metadata and downloads byte-exact APK
        assert client.post("/api/auth/login", json={"username": "reader", "password": "reader123"}).status_code == 200
        r_latest = client.get("/api/app/latest").json()
        assert r_latest["available"] is True
        assert r_latest["versionCode"] == expected_version_code
        assert r_latest["versionName"] == expected_version_name
        r_dl = client.get("/api/app/download", headers={"Accept-Encoding": "gzip"})
        assert r_dl.status_code == 200
        assert r_dl.headers.get("content-encoding") is None
        assert r_dl.headers.get("content-length") == str(len(apk_bytes))
        assert r_dl.headers.get("x-file-size") == str(len(apk_bytes))
        assert hashlib.sha256(r_dl.content).hexdigest() == expected_sha256

        # Verify Android client bypasses gzip and wires live byte progress for APK & offline downloads
        api_kt = (repo_root / "android" / "app" / "src" / "main" / "java" / "com" / "ebookstack" / "books" / "data" / "ZwebApiClient.kt").read_text(encoding="utf-8")
        vm_kt = (repo_root / "android" / "app" / "src" / "main" / "java" / "com" / "ebookstack" / "books" / "MainViewModel.kt").read_text(encoding="utf-8")
        assert api_kt.count('.header("Accept-Encoding", "identity")') >= 2
        assert "downloadApkRelease(target, info.sha256, info.size)" in vm_kt

        # Re-upload leaves only a single APK file in releases directory
        assert client.post("/api/auth/login", json={"username": "admin", "password": "secret123"}).status_code == 200
        r_reup = client.post(
            "/api/admin/app/upload?notes=second",
            content=apk_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_reup.status_code == 200
        apks_on_disk = list((settings.library_dir / "apk_releases").glob("*.apk"))
        assert len(apks_on_disk) == 1

        # Delete removes file and resets latest to available=False
        r_del = client.delete("/api/admin/app/release")
        assert r_del.status_code == 200
        assert r_del.json()["available"] is False
        assert list((settings.library_dir / "apk_releases").glob("*.apk")) == []
        assert client.get("/api/app/latest").json()["available"] is False


def test_offline_bundle_epub_txt_pdf_and_auth_isolation(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app = create_app(settings, cli=_make_fake_cli())
    epub_bytes = _make_sample_epub()
    txt_bytes = _make_sample_txt()

    with TestClient(app) as client:
        assert client.post("/api/auth/setup", json={"username": "admin", "password": "secret123"}).status_code == 200
        assert client.post("/api/auth/users", json={"username": "alice", "password": "alicepass", "role": "user"}).status_code == 200
        assert client.post("/api/auth/users", json={"username": "bob", "password": "bobpass12", "role": "user"}).status_code == 200

        # Upload EPUB, TXT, and minimal PDF as Alice
        assert client.post("/api/auth/login", json={"username": "alice", "password": "alicepass"}).status_code == 200
        r_epub = client.post(
            "/api/library/upload?filename=fanren.epub",
            content=epub_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_epub.status_code == 200
        epub_id = r_epub.json()["book"]["id"]

        r_txt = client.post(
            "/api/library/upload?filename=fanren.txt",
            content=txt_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_txt.status_code == 200
        txt_id = r_txt.json()["book"]["id"]

        r_pdf = client.post(
            "/api/library/upload?filename=sample.pdf",
            content=b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n",
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_pdf.status_code == 200
        pdf_id = r_pdf.json()["book"]["id"]

        # Verify EPUB offline bundle ZIP structure and contents
        r_bundle = client.get(f"/api/reader/books/{epub_id}/offline-bundle")
        assert r_bundle.status_code == 200
        assert "application/zip" in r_bundle.headers.get("content-type", "")
        with zipfile.ZipFile(io.BytesIO(r_bundle.content), "r") as zf:
            names = zf.namelist()
            assert "chapters/ch_0.json" in names
            assert "chapters/ch_1.json" in names
            assert "assets_manifest.json" in names
            assert "assets/0.bin" in names
            # assets_manifest.json must appear BEFORE assets/0.bin for single-pass Android ZipInputStream
            assert names.index("assets_manifest.json") < names.index("assets/0.bin")

            ch0 = json.loads(zf.read("chapters/ch_0.json").decode("utf-8"))
            assert ch0["ok"] is True
            assert ch0["index"] == 0
            assert ch0["total"] == 2
            assert "<script" not in ch0["html"]
            assert "韩立背起行囊踏上山路。" in ch0["html"]
            assert f"/api/reader/books/{epub_id}/asset/OEBPS/images/cover.png" in ch0["html"]

            manifest = json.loads(zf.read("assets_manifest.json").decode("utf-8"))
            assert manifest["assets/0.bin"]["relPath"] == "OEBPS/images/cover.png"
            assert manifest["assets/0.bin"]["mime"] == "image/png"
            assert zf.read("assets/0.bin") == _PNG_1X1

        # Verify TXT offline bundle
        r_txt_bundle = client.get(f"/api/reader/books/{txt_id}/offline-bundle")
        assert r_txt_bundle.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_txt_bundle.content), "r") as zf:
            assert "chapters/ch_0.json" in zf.namelist()
            ch0_txt = json.loads(zf.read("chapters/ch_0.json").decode("utf-8"))
            assert ch0_txt["ok"] is True
            assert "小绿瓶" in ch0_txt["html"]

        # PDF rejects offline-bundle (uses Range /file stream)
        assert client.get(f"/api/reader/books/{pdf_id}/offline-bundle").status_code == 400

        # Bob cannot access Alice's offline bundle (IDOR -> 404)
        assert client.post("/api/auth/login", json={"username": "bob", "password": "bobpass12"}).status_code == 200
        assert client.get(f"/api/reader/books/{epub_id}/offline-bundle").status_code == 404

        # Guest receives 401
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get(f"/api/reader/books/{epub_id}/offline-bundle").status_code == 401
