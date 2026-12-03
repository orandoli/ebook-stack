import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zweb.app import create_app
from zweb.core.config import Settings


@pytest.fixture(autouse=True)
def temporary_directory_for_unittest(request):
    if isinstance(request.instance, TestCase):
        request.instance._pytest_tmp_path = request.getfixturevalue("tmp_path")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    static_dir = tmp_path / "static"
    landing_dir = tmp_path / "landing"
    static_dir.mkdir(parents=True, exist_ok=True)
    landing_dir.mkdir(parents=True, exist_ok=True)
    (static_dir / "index.html").write_text(
        '<!doctype html><html><head><title>Z-Library</title></head>'
        '<body><input id="q"><div id="results"></div><div id="pool"></div></body></html>',
        encoding="utf-8",
    )
    (landing_dir / "index.html").write_text(
        '<!doctype html><html><head><title>Portal</title></head>'
        '<body><div id="h"></div><script>fetch("ports.json")</script></body></html>',
        encoding="utf-8",
    )
    return Settings.from_env({
        "ZLIB_HOME": str(tmp_path / "home"),
        "ZLIB_DOWNLOAD_DIR": str(tmp_path / "downloads"),
        "ZLIB_LOCAL_DL_DIR": str(tmp_path / "local-downloads"),
        "STATIC_DIR": str(static_dir),
        "LANDING_DIR": str(landing_dir),
        "HARVEST_DIR": str(tmp_path / "harvest"),
        "ZWEB_DOWNLOAD_CONCURRENCY": "2",
        "HARVEST_ENABLED": "0",
        "ZWEB_AUTH_MODE": "auto",
    })


@pytest.fixture
def fake_cli():
    cli = Mock()
    cli.version = AsyncMock(return_value="zlib fixture")
    cli.run = AsyncMock(return_value=(0, "{}", ""))
    return cli


@pytest.fixture
def app_client(settings: Settings, fake_cli):
    app = create_app(settings, cli=fake_cli)
    with TestClient(app) as client:
        yield client, fake_cli
