#!/usr/bin/env python3
"""Update zweb UI version metadata and regenerate ui-manifest.json with exact SHA-256 checksums.

Usage:
    python scripts/update-ui-manifest.py 1.0.0 "Release notes here"
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "zweb" / "static"
INDEX_HTML = STATIC_DIR / "index.html"
BOOKS_HTML = STATIC_DIR / "books.html"
APP_PY = ROOT / "zweb" / "app.py"
MANIFEST_PATH = ROOT / "ui-manifest.json"

ASSETS = (
    "books.html",
    "css/tokens.css",
    "css/workstation.css",
    "css/reader.css",
    "css/books.css",
    "css/mini-reader.css",
    "js/api.js",
    "js/auth.js",
    "js/library.js",
    "js/reader.js",
    "js/mini-reader.js",
    "js/main.js",
    "js/books-main.js",
    "js/search-dl.js",
    "js/pool.js",
    "js/network.js",
    "js/ui-update.js",
)


_TEXT_SUFFIXES = {".html", ".htm", ".css", ".js", ".json", ".svg", ".txt", ".md"}


def sha256_file(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix.lower() in _TEXT_SUFFIXES and b"\r\n" in raw:
        raise ValueError(f"{path.relative_to(ROOT)} contains CRLF; convert to LF for GitHub raw SHA-256 parity")
    return hashlib.sha256(raw).hexdigest()


def _stamp_html_versions(html_path: Path, version: str, css_names: tuple[str, ...]) -> None:
    if not html_path.is_file():
        return
    html = html_path.read_text(encoding="utf-8")
    meta_re = re.compile(r'(<meta\s+name="zweb-ui-version"\s+content=")[^"]+(")')
    if meta_re.search(html):
        html = meta_re.sub(rf"\g<1>{version}\g<2>", html, count=1)
    else:
        html = html.replace(
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n',
            f'<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta name="zweb-ui-version" content="{version}">\n',
            1,
        )
    for css_name in css_names:
        css_sha = sha256_file(STATIC_DIR / "css" / css_name)[:6]
        html = re.sub(
            rf'(/static/css/{re.escape(css_name)})(?:\?v=[^"\']+)?',
            rf"\g<1>?v={version}-{css_sha}",
            html,
        )
    html_path.write_bytes(html.replace("\r\n", "\n").encode("utf-8"))


def update_version_tags(version: str) -> None:
    _stamp_html_versions(INDEX_HTML, version, ("tokens.css", "workstation.css", "reader.css"))
    _stamp_html_versions(BOOKS_HTML, version, ("tokens.css", "reader.css", "books.css", "mini-reader.css"))

    if APP_PY.is_file():
        app_src = APP_PY.read_text(encoding="utf-8")
        ver_re = re.compile(r'^(APP_VERSION\s*=\s*")[^"]+(")', re.MULTILINE)
        if ver_re.search(app_src):
            app_src = ver_re.sub(rf"\g<1>{version}\g<2>", app_src, count=1)
            APP_PY.write_bytes(app_src.encode("utf-8"))


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/update-ui-manifest.py <version> [notes]", file=sys.stderr)
        return 2

    raw_ver = sys.argv[1].strip().lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", raw_ver):
        print(f"Invalid semver version: {sys.argv[1]}", file=sys.stderr)
        return 2

    notes = sys.argv[2].strip() if len(sys.argv) >= 3 else f"Z-Library 工作台 v{raw_ver}"
    update_version_tags(raw_ver)

    cover_assets = []
    covers_dir = STATIC_DIR / "covers"
    if covers_dir.is_dir():
        cover_assets = sorted(
            f"covers/{p.name}"
            for p in covers_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
    all_assets = list(ASSETS) + cover_assets

    manifest = {
        "version": raw_ver,
        "publishedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "notes": notes,
        "files": {
            "zweb": {
                "url": "zweb/static/index.html",
                "sha256": sha256_file(INDEX_HTML),
                "assets": [
                    {
                        "path": rel,
                        "url": f"zweb/static/{rel}",
                        "sha256": sha256_file(STATIC_DIR / rel),
                    }
                    for rel in all_assets
                ],
            }
        },
    }

    encoded = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    MANIFEST_PATH.write_bytes(encoded)
    print(f"Updated ui-manifest.json -> v{raw_ver} ({len(all_assets) + 1} files hashed)")
    print(f"Next: git add -A && git commit -m \"release: v{raw_ver}\" && git tag -a v{raw_ver} -m \"v{raw_ver}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
