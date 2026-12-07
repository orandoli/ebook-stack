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
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "zweb" / "static"
INDEX_HTML = STATIC_DIR / "index.html"
BOOKS_HTML = STATIC_DIR / "books.html"
MINI_HTML = STATIC_DIR / "mini.html"
APP_PY = ROOT / "zweb" / "app.py"
MANIFEST_PATH = ROOT / "ui-manifest.json"

ASSETS = (
    "mini.html",
    "mini-manifest.json",
    "sw.js",
    "icons/mini-icon.svg",
    "icons/mini-192.png",
    "icons/mini-512.png",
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
    "js/mini-standalone.js",
)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def _render_icon_rgba(size: int) -> bytes:
    bg = (0x1C, 0x1D, 0x20)
    page = (0xF5, 0xF5, 0xF7)
    accent = (0x00, 0x71, 0xE3)
    radius = size * 112 / 512
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            color = None
            fx = min(x, size - 1 - x) + 0.5
            fy = min(y, size - 1 - y) + 0.5
            if fx >= radius or fy >= radius or (fx - radius) ** 2 + (fy - radius) ** 2 <= radius * radius:
                # page card: x 128..384, y 112..400 (of 512)
                px = (x + 0.5) * 512 / size
                py = (y + 0.5) * 512 / size
                if 128 <= px <= 384 and 112 <= py <= 400:
                    color = page
                    # text lines (dark)
                    if (
                        (176 <= py <= 196 and 168 <= px <= 288)
                        or (228 <= py <= 244 and 168 <= px <= 344)
                        or (264 <= py <= 280 and 168 <= px <= 344)
                        or (300 <= py <= 316 and 168 <= px <= 288)
                    ):
                        color = bg
                # accent stripe (drawn over card): x 296..352, y 96..224
                if 296 <= px <= 352 and 96 <= py <= 224:
                    color = accent
                    # white plus on stripe
                    if (316 <= px <= 332 and 138 <= py <= 190) or (300 <= px <= 348 and 156 <= py <= 172):
                        color = page
            if color is None:
                color = bg
            row.extend(color)
            row.append(255)
        rows.append(bytes(row))
    raw = b"".join(b"\x00" + r for r in rows)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, 9))
        + _png_chunk(b"IEND", b"")
    )


def ensure_pwa_icons() -> None:
    icons_dir = STATIC_DIR / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    for name, size in (("mini-192.png", 192), ("mini-512.png", 512)):
        target = icons_dir / name
        if not target.is_file():
            target.write_bytes(_render_icon_rgba(size))
            print(f"Generated {target.relative_to(ROOT)}")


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
    _stamp_html_versions(MINI_HTML, version, ("tokens.css", "mini-reader.css"))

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

    ensure_pwa_icons()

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
