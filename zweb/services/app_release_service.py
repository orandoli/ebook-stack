"""Self-hosted Android APK release storage, AXML manifest parser, and SHA-256 verification."""

from __future__ import annotations

from contextlib import suppress
import os
from pathlib import Path
import re
import struct
import time
from typing import Any, Optional
import zipfile

from fastapi import HTTPException

if __package__ == "services":
    from core.config import Settings
    from db.connection import Database
    from db.repositories import KvRepo
else:
    from ..core.config import Settings
    from ..db.connection import Database
    from ..db.repositories import KvRepo

MAX_APK_BYTES = 150 * 1024 * 1024
EXPECTED_PACKAGE = "com.ebookstack.books"
_KV_KEY = "android_apk_release"
_SAFE_VER_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _read_len_utf8(data: bytes, pos: int) -> tuple[int, int]:
    b = data[pos]
    if b & 0x80:
        return (((b & 0x7F) << 8) | data[pos + 1]), pos + 2
    return b, pos + 1


def _read_len_utf16(data: bytes, pos: int) -> tuple[int, int]:
    n = struct.unpack_from("<H", data, pos)[0]
    if n & 0x8000:
        hi = n & 0x7FFF
        lo = struct.unpack_from("<H", data, pos + 2)[0]
        return ((hi << 16) | lo), pos + 4
    return n, pos + 2


def parse_apk_manifest(apk_path: Path) -> tuple[Optional[int], Optional[str], Optional[str]]:
    """Extract (versionCode, versionName, package) from binary AndroidManifest.xml inside an APK."""
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            if "AndroidManifest.xml" not in names:
                raise ValueError("APK 缺少 AndroidManifest.xml")
            if "classes.dex" not in names:
                raise ValueError("APK 缺少 classes.dex")
            data = zf.read("AndroidManifest.xml")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"无效的 APK 安装包: {exc}") from exc

    if len(data) < 8 or struct.unpack_from("<H", data, 0)[0] != 0x0003:
        return None, None, None

    pos = struct.unpack_from("<H", data, 2)[0]
    strings: list[str] = []
    res_ids: list[int] = []
    ver_code: Optional[int] = None
    ver_name: Optional[str] = None
    pkg_name: Optional[str] = None

    while pos + 8 <= len(data):
        ctype, hdr_sz, csize = struct.unpack_from("<HHI", data, pos)
        if csize < 8 or pos + csize > len(data):
            break

        if ctype == 0x0001 and pos + 28 <= len(data):
            str_cnt, _, flags, str_start, _ = struct.unpack_from("<IIIII", data, pos + 8)
            is_utf8 = bool(flags & (1 << 8))
            offsets_end = pos + hdr_sz + str_cnt * 4
            if offsets_end <= pos + csize:
                offsets = struct.unpack_from(f"<{str_cnt}I", data, pos + hdr_sz)
                pool_base = pos + str_start
                for off in offsets:
                    p = pool_base + off
                    if p >= pos + csize:
                        strings.append("")
                        continue
                    if is_utf8:
                        _, p = _read_len_utf8(data, p)
                        n, p = _read_len_utf8(data, p)
                        strings.append(data[p : p + n].decode("utf-8", errors="replace"))
                    else:
                        n, p = _read_len_utf16(data, p)
                        strings.append(data[p : p + n * 2].decode("utf-16-le", errors="replace"))

        elif ctype == 0x0180 and csize >= hdr_sz:
            cnt = (csize - hdr_sz) // 4
            res_ids = list(struct.unpack_from(f"<{cnt}I", data, pos + hdr_sz))

        elif ctype == 0x0102 and pos + hdr_sz + 14 <= len(data):
            name_idx = struct.unpack_from("<i", data, pos + hdr_sz + 4)[0]
            elem_name = strings[name_idx] if 0 <= name_idx < len(strings) else ""
            if elem_name == "manifest":
                attr_start, attr_sz, attr_cnt = struct.unpack_from("<HHH", data, pos + hdr_sz + 8)
                base = pos + hdr_sz + attr_start
                for i in range(attr_cnt):
                    ao = base + i * attr_sz
                    if ao + 20 > pos + csize:
                        break
                    a_name_idx = struct.unpack_from("<i", data, ao + 4)[0]
                    a_raw_idx = struct.unpack_from("<i", data, ao + 8)[0]
                    a_val_type = data[ao + 15]
                    a_val_data = struct.unpack_from("<i", data, ao + 16)[0]
                    aname = strings[a_name_idx] if 0 <= a_name_idx < len(strings) else ""
                    rid = res_ids[a_name_idx] if 0 <= a_name_idx < len(res_ids) else 0

                    if aname == "versionCode" or rid == 0x0101021B:
                        ver_code = int(a_val_data)
                    elif aname == "versionName" or rid == 0x0101021C:
                        if a_val_type == 0x03 and 0 <= a_val_data < len(strings):
                            ver_name = strings[a_val_data]
                        elif 0 <= a_raw_idx < len(strings):
                            ver_name = strings[a_raw_idx]
                    elif aname == "package":
                        if a_val_type == 0x03 and 0 <= a_val_data < len(strings):
                            pkg_name = strings[a_val_data]
                        elif 0 <= a_raw_idx < len(strings):
                            pkg_name = strings[a_raw_idx]
                break

        pos += csize

    return ver_code, ver_name, pkg_name


class AppReleaseService:
    """Manage self-hosted Android APK packages and release metadata."""

    def __init__(self, settings: Settings, db: Database):
        self._settings = settings
        self._kv = KvRepo(db)

    @property
    def releases_dir(self) -> Path:
        return self._settings.library_dir / "apk_releases"

    def _safe_apk_path(self, file_name: str) -> Optional[Path]:
        clean = os.path.basename((file_name or "").strip())
        if not clean or clean in (".", "..") or not clean.lower().endswith(".apk"):
            return None
        base = self.releases_dir.resolve()
        candidate = (base / clean).resolve()
        if candidate.parent != base or not candidate.is_file():
            return None
        return candidate

    def get_latest(self) -> dict[str, Any]:
        meta = self._kv.get(_KV_KEY)
        if not isinstance(meta, dict) or not meta.get("fileName"):
            return {"ok": True, "available": False}
        apk_path = self._safe_apk_path(str(meta.get("fileName") or ""))
        if apk_path is None:
            return {"ok": True, "available": False}
        return {
            "ok": True,
            "available": True,
            "versionCode": int(meta.get("versionCode") or 0),
            "versionName": str(meta.get("versionName") or ""),
            "packageName": str(meta.get("packageName") or EXPECTED_PACKAGE),
            "fileName": apk_path.name,
            "size": int(meta.get("size") or apk_path.stat().st_size),
            "sha256": str(meta.get("sha256") or ""),
            "notes": str(meta.get("notes") or ""),
            "uploadedAt": float(meta.get("uploadedAt") or 0.0),
            "uploadedBy": str(meta.get("uploadedBy") or ""),
            "downloadUrl": "/api/app/download",
        }

    def get_apk_file(self) -> tuple[Path, dict[str, Any]]:
        latest = self.get_latest()
        if not latest.get("available"):
            raise HTTPException(404, "尚未发布 Android 客户端安装包")
        apk_path = self._safe_apk_path(str(latest.get("fileName") or ""))
        if apk_path is None:
            raise HTTPException(404, "Android 客户端安装包不存在")
        return apk_path, latest

    def save_uploaded_apk(
        self,
        tmp_path: Path,
        *,
        size: int,
        sha256: str,
        version_code: Optional[int] = None,
        version_name: str = "",
        notes: str = "",
        uploaded_by: str = "",
    ) -> dict[str, Any]:
        if size <= 0 or size > MAX_APK_BYTES:
            raise HTTPException(400, "APK 文件大小无效")
        try:
            axml_code, axml_name, pkg_name = parse_apk_manifest(tmp_path)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        if pkg_name and pkg_name.strip() != EXPECTED_PACKAGE:
            raise HTTPException(400, f"包名不匹配（期望 {EXPECTED_PACKAGE}，实际 {pkg_name}）")

        final_code = axml_code if (axml_code is not None and axml_code > 0) else version_code
        final_name = (axml_name or version_name or "").strip().lstrip("vV")
        if not final_code or int(final_code) < 1 or not final_name:
            raise HTTPException(400, "未能从 APK 解析出有效的版本号，请提供 versionCode 和 versionName")

        safe_ver = _SAFE_VER_RE.sub("_", final_name).strip("._")[:32] or str(int(final_code))
        target_name = f"cloud-books-v{safe_ver}-{int(final_code)}.apk"
        rel_dir = self.releases_dir
        rel_dir.mkdir(parents=True, exist_ok=True)
        dest_path = rel_dir / target_name

        for existing in rel_dir.glob("*.apk"):
            if existing != tmp_path and existing != dest_path:
                with suppress(OSError):
                    existing.unlink()

        for attempt in range(5):
            try:
                os.replace(str(tmp_path), str(dest_path))
                break
            except PermissionError:
                if attempt == 4:
                    if os.name != "nt":
                        raise
                    alt_dest = rel_dir / f"cloud-books-v{safe_ver}-{int(final_code)}-{int(time.time() * 1000)}.apk"
                    os.replace(str(tmp_path), str(alt_dest))
                    target_name = alt_dest.name
                else:
                    time.sleep(0.05)

        meta = {
            "versionCode": int(final_code),
            "versionName": final_name,
            "packageName": (pkg_name or EXPECTED_PACKAGE).strip(),
            "fileName": target_name,
            "size": int(size),
            "sha256": str(sha256 or "").lower(),
            "notes": (notes or "").strip()[:300],
            "uploadedAt": time.time(),
            "uploadedBy": (uploaded_by or "").strip(),
        }
        self._kv.set(_KV_KEY, meta)
        return self.get_latest()

    def delete_release(self) -> dict[str, Any]:
        if self.releases_dir.is_dir():
            for existing in self.releases_dir.glob("*.apk"):
                with suppress(OSError):
                    existing.unlink()
        self._kv.set(_KV_KEY, {})
        return {"ok": True, "available": False}
