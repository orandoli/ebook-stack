import hashlib
import json
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient

from zweb.app import create_app


@pytest.fixture
def local_ui_server():
    routes: dict[str, bytes] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = routes.get(self.path)
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", routes
    finally:
        server.shutdown()
        server.server_close()


def _valid_zweb_html(marker: str) -> bytes:
    return (
        f'<!doctype html><html><head><title>Z-Library {marker}</title></head>'
        f'<body><input id="q"><div id="results"></div><div id="pool"></div><!-- {marker} --></body></html>'
    ).encode("utf-8")


def _valid_landing_html(marker: str) -> bytes:
    return (
        f'<!doctype html><html><head><title>Portal {marker}</title></head>'
        f'<body><div id="h"></div><script>fetch("ports.json")</script><!-- {marker} --></body></html>'
    ).encode("utf-8")


def test_ui_update_blocks_ssrf_by_default(app_client, local_ui_server):
    client, _ = app_client
    base_url, routes = local_ui_server
    routes["/ui-manifest.json"] = b"{}"

    cfg = client.post("/api/ui-update/config", json={
        "enabled": True,
        "sourceType": "manifest",
        "manifestUrl": f"{base_url}/ui-manifest.json",
        "githubToken": "secret-token-123",
    }).json()
    assert cfg["ok"] is True
    assert cfg["config"]["hasToken"] is True
    assert cfg["config"]["githubToken"] == "***"
    assert "secret-token-123" not in json.dumps(cfg)

    checked = client.post("/api/ui-update/check").json()
    assert checked["ok"] is False
    assert "SSRF" in checked["cached"]["error"]


def test_ui_update_single_file_sha256_validation_apply_and_rollback(settings, fake_cli, local_ui_server):
    base_url, routes = local_ui_server
    allow_local_settings = replace(settings, ui_update_allow_local=True)
    original_zweb = (allow_local_settings.static_dir / "index.html").read_bytes()

    new_zweb = _valid_zweb_html("v2.0")
    new_sha = hashlib.sha256(new_zweb).hexdigest()
    routes["/zweb.html"] = new_zweb
    routes["/bad.html"] = b"<html>missing markers</html>"
    routes["/ui-manifest.json"] = json.dumps({
        "version": "2.0.0",
        "notes": "Single file update",
        "files": {"zweb": {"url": "/zweb.html", "sha256": new_sha}},
    }).encode("utf-8")

    with TestClient(create_app(allow_local_settings, cli=fake_cli)) as client:
        assert client.post("/api/ui-update/config", json={
            "enabled": True,
            "sourceType": "manifest",
            "manifestUrl": f"{base_url}/ui-manifest.json",
        }).json()["ok"]

        chk = client.post("/api/ui-update/check").json()
        assert chk["ok"] is True
        assert chk["cached"]["hasUpdate"] is True
        assert chk["cached"]["changedTargets"] == ["zweb"]

        # Corrupt remote payload -> SHA-256 mismatch must fail without touching disk
        routes["/zweb.html"] = _valid_zweb_html("tampered")
        bad_apply = client.post("/api/ui-update/apply", json={"targets": ["zweb"]})
        assert bad_apply.status_code == 400
        assert (allow_local_settings.static_dir / "index.html").read_bytes() == original_zweb

        # Restore valid payload -> apply succeeds and creates .bak
        routes["/zweb.html"] = new_zweb
        applied = client.post("/api/ui-update/apply", json={"targets": ["zweb"]}).json()
        assert applied["ok"] is True
        assert applied["applied"] == ["zweb"]
        assert applied["version"] == "2.0.0"
        assert (allow_local_settings.static_dir / "index.html").read_bytes() == new_zweb
        assert (allow_local_settings.static_dir / "index.html.bak").read_bytes() == original_zweb

        # Rollback restores original HTML
        rolled = client.post("/api/ui-update/rollback", json={"targets": ["zweb"]}).json()
        assert rolled["ok"] is True
        assert rolled["restored"] == ["zweb"]
        assert (allow_local_settings.static_dir / "index.html").read_bytes() == original_zweb


def test_ui_update_versioned_multi_asset_bundle_swap_and_rollback(settings, fake_cli, local_ui_server):
    base_url, routes = local_ui_server
    allow_local_settings = replace(settings, ui_update_allow_local=True)
    static_dir = allow_local_settings.static_dir

    # Initial v1 assets
    (static_dir / "css").mkdir(parents=True, exist_ok=True)
    (static_dir / "js").mkdir(parents=True, exist_ok=True)
    (static_dir / "css" / "tokens.css").write_bytes(b":root { --v: 1; }")
    (static_dir / "js" / "main.js").write_bytes(b"window.VER = 1;")
    orig_html = (static_dir / "index.html").read_bytes()

    # Remote v2 bundle
    v2_html = _valid_zweb_html("bundle-v2")
    v2_css = b":root { --v: 2; }"
    v2_js = b"window.VER = 2;"
    routes["/v2/index.html"] = v2_html
    routes["/v2/css/tokens.css"] = v2_css
    routes["/v2/js/main.js"] = v2_js
    routes["/manifest.json"] = json.dumps({
        "version": "2.1.0",
        "notes": "Modular assets",
        "files": {
            "zweb": {
                "url": "/v2/index.html",
                "sha256": hashlib.sha256(v2_html).hexdigest(),
                "assets": [
                    {"path": "css/tokens.css", "url": "/v2/css/tokens.css", "sha256": hashlib.sha256(v2_css).hexdigest()},
                    {"path": "js/main.js", "url": "/v2/js/main.js", "sha256": hashlib.sha256(v2_js).hexdigest()},
                ],
            },
        },
    }).encode("utf-8")

    with TestClient(create_app(allow_local_settings, cli=fake_cli)) as client:
        client.post("/api/ui-update/config", json={
            "enabled": True, "sourceType": "manifest", "manifestUrl": f"{base_url}/manifest.json",
        })
        chk = client.post("/api/ui-update/check").json()
        assert chk["ok"] is True and chk["cached"]["hasUpdate"] is True

        res = client.post("/api/ui-update/apply", json={"targets": ["zweb"]}).json()
        assert res["ok"] is True
        assert (static_dir / "index.html").read_bytes() == v2_html
        assert (static_dir / "css" / "tokens.css").read_bytes() == v2_css
        assert (static_dir / "js" / "main.js").read_bytes() == v2_js
        # Versioned release copy exists
        assert (static_dir / ".releases" / "2.1.0" / "css" / "tokens.css").read_bytes() == v2_css
        assert (static_dir / ".releases" / "2.1.0" / "js" / "main.js").read_bytes() == v2_js

        # Rollback restores BOTH index.html AND v1 static assets
        rb = client.post("/api/ui-update/rollback", json={"targets": ["zweb"]}).json()
        assert rb["ok"] is True and rb["restored"] == ["zweb"]
        assert (static_dir / "index.html").read_bytes() == orig_html
        assert (static_dir / "css" / "tokens.css").read_bytes() == b":root { --v: 1; }"
        assert (static_dir / "js" / "main.js").read_bytes() == b"window.VER = 1;"


def test_desktop_qq_mini_window_reader_anti_jitter_wiring():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    mini_js = (repo_root / "zweb" / "static" / "js" / "mini-reader.js").read_text(encoding="utf-8")
    assert "autoPopBlocked" in mini_js
    assert "openingBusy" in mini_js
    assert "isPointerInsideExpandedWin" in mini_js
    assert "miniEdgeSensor" in mini_js


def test_repo_ui_manifest_v1_matches_real_static_assets_and_reports_up_to_date(
    settings, fake_cli, local_ui_server
):
    from pathlib import Path
    from zweb.app import APP_VERSION

    repo_root = Path(__file__).resolve().parent.parent
    manifest_path = repo_root / "ui-manifest.json"
    real_static = repo_root / "zweb" / "static"
    assert manifest_path.is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["version"] == APP_VERSION
    zweb_entry = manifest["files"]["zweb"]
    real_html = (real_static / "index.html").read_bytes()
    assert b"\r\n" not in real_html
    assert zweb_entry["sha256"] == hashlib.sha256(real_html).hexdigest()
    from zweb.services.ui_update_service import _ZWEB_STATIC_ASSETS
    assert len(zweb_entry["assets"]) == len(_ZWEB_STATIC_ASSETS)

    for asset in zweb_entry["assets"]:
        asset_bytes = (real_static / asset["path"]).read_bytes()
        if Path(asset["path"]).suffix.lower() in {".html", ".htm", ".css", ".js", ".json", ".svg", ".txt", ".md"}:
            assert b"\r\n" not in asset_bytes
        assert asset["sha256"] == hashlib.sha256(asset_bytes).hexdigest()

    # Copy real static assets into temp settings dir and verify status + check
    base_url, routes = local_ui_server
    allow_local_settings = replace(settings, ui_update_allow_local=True)
    target_static = allow_local_settings.static_dir
    (target_static / "index.html").write_bytes(real_html)
    for asset in zweb_entry["assets"]:
        dst = target_static / asset["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((real_static / asset["path"]).read_bytes())

    routes["/ui-manifest.json"] = manifest_path.read_bytes()

    with TestClient(create_app(allow_local_settings, cli=fake_cli)) as client:
        st = client.get("/api/ui-update/status").json()
        assert st["local"]["zweb"]["version"] == APP_VERSION

        client.post("/api/ui-update/config", json={
            "enabled": True,
            "sourceType": "manifest",
            "manifestUrl": f"{base_url}/ui-manifest.json",
        })
        chk = client.post("/api/ui-update/check").json()
        assert chk["ok"] is True
        assert chk["cached"]["remoteVersion"] == APP_VERSION
        assert chk["cached"]["hasUpdate"] is False
        assert chk["cached"]["changedTargets"] == []


def test_ui_update_applies_real_rebranded_index_html_without_zlibrary_marker(
    settings, fake_cli, local_ui_server
):
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    real_html = (repo_root / "zweb" / "static" / "index.html").read_bytes()
    assert b"Z-Library" not in real_html

    base_url, routes = local_ui_server
    allow_local_settings = replace(settings, ui_update_allow_local=True)
    routes["/zweb/index.html"] = real_html
    routes["/ui-manifest.json"] = json.dumps({
        "version": "2.4.7",
        "notes": "Rebranded index apply test",
        "files": {
            "zweb": {
                "url": "/zweb/index.html",
                "sha256": hashlib.sha256(real_html).hexdigest(),
            }
        },
    }).encode("utf-8")

    with TestClient(create_app(allow_local_settings, cli=fake_cli)) as client:
        assert client.post("/api/ui-update/config", json={
            "enabled": True,
            "sourceType": "manifest",
            "manifestUrl": f"{base_url}/ui-manifest.json",
        }).json()["ok"]

        chk = client.post("/api/ui-update/check").json()
        assert chk["ok"] is True
        assert chk["cached"]["hasUpdate"] is True

        applied = client.post("/api/ui-update/apply", json={"targets": ["zweb"]})
        assert applied.status_code == 200
        body = applied.json()
        assert body["ok"] is True
        assert body["applied"] == ["zweb"]
        assert (allow_local_settings.static_dir / "index.html").read_bytes() == real_html


def test_ui_update_status_reconciles_stale_cache_after_out_of_band_upgrade(settings, fake_cli):
    import sqlite3
    from pathlib import Path
    from zweb.app import APP_VERSION

    repo_root = Path(__file__).resolve().parent.parent
    manifest = json.loads((repo_root / "ui-manifest.json").read_text(encoding="utf-8"))
    real_static = repo_root / "zweb" / "static"

    target_static = settings.static_dir
    (target_static / "index.html").write_bytes((real_static / "index.html").read_bytes())
    for asset in manifest["files"]["zweb"]["assets"]:
        dst = target_static / asset["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((real_static / asset["path"]).read_bytes())

    with TestClient(create_app(settings, cli=fake_cli)) as client:
        stale_cached = {
            "checkedAt": 1700000000,
            "hasUpdate": True,
            "remoteVersion": APP_VERSION,
            "notes": "Stale cache before docker upgrade",
            "publishedAt": manifest.get("publishedAt", ""),
            "changedTargets": ["zweb"],
            "remoteFiles": manifest["files"],
            "error": "",
            "lastAppliedAt": 1700000000,
            "lastAppliedVersion": "1.0.3",
        }
        with sqlite3.connect(str(settings.db_file)) as conn:
            conn.execute(
                "INSERT INTO kv_settings (key, value_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                ("ui_update_cached", json.dumps(stale_cached), 1700000000.0),
            )
            conn.commit()

        st = client.get("/api/ui-update/status").json()
        assert st["local"]["zweb"]["version"] == APP_VERSION
        assert st["cached"]["hasUpdate"] is False
        assert st["cached"]["changedTargets"] == []
        assert st["cached"]["lastAppliedVersion"] == APP_VERSION


def test_ui_update_stays_inside_settings_panel_without_login_auto_popup():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    index_html = (repo_root / "zweb" / "static" / "index.html").read_text(encoding="utf-8")
    ui_update_js = (repo_root / "zweb" / "static" / "js" / "ui-update.js").read_text(encoding="utf-8")

    assert 'id="updAvailRow"' in index_html
    assert 'id="btnApplyUpdInline"' in index_html
    assert "openUpdateModal(" not in ui_update_js
    assert "appState.currentUser" in ui_update_js


def test_mobile_double_tap_fullscreen_removed_to_prevent_landscape_rotation():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    main_js = (repo_root / "zweb" / "static" / "js" / "main.js").read_text(encoding="utf-8")
    books_main_js = (repo_root / "zweb" / "static" / "js" / "books-main.js").read_text(encoding="utf-8")

    assert "requestFullscreen" not in main_js
    assert "requestFullscreen" not in books_main_js


def test_reader_toc_sync_and_locate_current_wiring():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    books_html = (repo_root / "zweb" / "static" / "books.html").read_text(encoding="utf-8")
    reader_js = (repo_root / "zweb" / "static" / "js" / "reader.js").read_text(encoding="utf-8")
    reader_kt = (
        repo_root / "android" / "app" / "src" / "main" / "java" / "com" / "ebookstack" / "books" / "ui" / "reader" / "ReaderScreen.kt"
    ).read_text(encoding="utf-8")

    assert 'id="btnTocLocateCurrent"' in books_html
    assert "scrollTocToActive" in reader_js
    assert 'tocFilterQuery = ""' in reader_js
    assert "toc-cur-tag" in reader_js
    assert "rememberLazyListState" in reader_kt
    assert "定位当前" in reader_kt


def test_desktop_pwa_window_controls_overlay_mini_window():
    import json
    from pathlib import Path

    static = Path(__file__).resolve().parent.parent / "zweb" / "static"
    manifest = json.loads((static / "mini-manifest.json").read_text(encoding="utf-8"))
    assert "window-controls-overlay" in manifest["display_override"]

    mini_html = (static / "mini.html").read_text(encoding="utf-8")
    books_html = (static / "books.html").read_text(encoding="utf-8")
    for html in (mini_html, books_html):
        assert 'rel="manifest" href="/static/mini-manifest.json"' in html
        assert "Z-Library" not in html
    assert 'id="miniThemeColorMeta"' in mini_html

    mini_css = (static / "css" / "mini-reader.css").read_text(encoding="utf-8")
    for marker in ("window-controls-overlay", "env(titlebar-area-width", "-webkit-app-region: drag"):
        assert marker in mini_css

    mini_js = (static / "js" / "mini-reader.js").read_text(encoding="utf-8")
    assert "beforeinstallprompt" in mini_js
    assert "mini:sync-open" in mini_js
    open_mini_reader = mini_js.split("export async function openMiniReader(", 1)[1].split(
        "export async function openMiniBook(", 1
    )[0]
    assert "popOutToDesktop" not in open_mini_reader
    assert "/api/library/books" not in mini_js
    assert 'api("/api/library")' in mini_js
    assert "loadJSON(LS_LAST" in mini_js
    assert "desktopEdgeHide" in mini_js
    assert "isPwaAppWindow" in mini_js
    assert "is-monitor-collapsed" in mini_js
    assert "is-monitor-collapsed" in mini_css
    assert "requestFullscreen" not in mini_js


def test_desktop_qq_mini_window_reader_wiring():
    import re
    from pathlib import Path

    static = Path(__file__).resolve().parent.parent / "zweb" / "static"
    books_html = (static / "books.html").read_text(encoding="utf-8")
    for marker in (
        'id="bkDeskMiniBtn"',
        'id="btnReaderMiniMode"',
        'id="miniReaderRoot"',
        "/static/css/mini-reader.css",
        "/static/js/mini-reader.js",
    ):
        assert marker in books_html
    assert "Z-Library" not in books_html

    mini_path = static / "js" / "mini-reader.js"
    assert mini_path.is_file()
    mini_js = mini_path.read_text(encoding="utf-8")
    for marker in ("documentPictureInPicture", "拖拽图书到迷你窗", "Ctrl + Alt + E", "工作便签"):
        assert marker in mini_js
    assert "requestFullscreen" not in mini_js
    assert "popOutToDesktop" in mini_js
    assert 'data-rz="nw"' in mini_js
    assert "setPointerCapture" in mini_js
    mini_css = (static / "css" / "mini-reader.css").read_text(encoding="utf-8")
    assert ".mini-rz-nw" in mini_css
    for marker in ("data-dock-edge", "is-edge-collapsed"):
        assert marker in mini_js
        assert marker in mini_css

    books_main_js = (static / "js" / "books-main.js").read_text(encoding="utf-8")
    for marker in ("initMiniReader", "toggleMiniReader", "text/x-ebook-id"):
        assert marker in books_main_js

    reader_js = (static / "js" / "reader.js").read_text(encoding="utf-8")
    for name in ("getActiveReaderSnapshot", "pulseActiveReading"):
        assert re.search(
            rf"\bexport\s+(?:(?:async\s+)?function|const)\s+{name}\b"
            rf"|\bexport\s*\{{[^}}]*\b{name}\b[^}}]*\}}",
            reader_js,
        ), f"Missing reader.js export: {name}"

