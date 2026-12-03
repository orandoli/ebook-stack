"""Server-side streaming reader engine for EPUB, TXT, and HTTP-Range PDF (pure Python stdlib)."""

from __future__ import annotations

from collections import OrderedDict
import html
from html.parser import HTMLParser
import mimetypes
from pathlib import Path
import posixpath
import re
import threading
from typing import Any, Optional
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

_MAX_ZIP_ENTRIES = 4000
_MAX_ZIP_MEMBER_BYTES = 15 * 1024 * 1024
_MAX_TXT_BYTES = 60 * 1024 * 1024
_TXT_FALLBACK_CHUNK_CHARS = 8000
_TXT_MAX_CHAPTER_CHARS = 36000
_INDEX_CACHE_MAX = 64

_CHAPTER_HEADING_RE = re.compile(
    r"^[ \t\u3000]*("
    r"第[零〇一二三四五六七八九十百千万两0-9]{1,9}[章节回卷集部篇话][^\n]{0,60}"
    r"|(?:Chapter|CHAPTER|Part|PART)\s+[0-9IVXivx]+[^\n]{0,60}"
    r"|(?:序章|楔子|前言|引子|尾声|终章|后记|番外[^\n]{0,40})"
    r")[ \t\u3000]*$",
    re.MULTILINE,
)

_ALLOWED_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "div", "section", "article", "blockquote", "pre", "code",
    "ul", "ol", "li", "dl", "dt", "dd",
    "span", "em", "i", "strong", "b", "u", "s", "sub", "sup", "small", "mark",
    "br", "hr", "a", "img", "figure", "figcaption",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td",
    "ruby", "rt", "rp",
})
_VOID_TAGS = frozenset({"br", "hr", "img"})
_DROP_SUBTREE_TAGS = frozenset({"script", "style", "iframe", "object", "embed", "svg", "head", "form", "noscript", "template"})
_SAFE_IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"})


def _safe_zip_member(raw: str) -> str:
    cleaned = posixpath.normpath((raw or "").replace("\\", "/").lstrip("/"))
    if not cleaned or cleaned in (".", "..") or cleaned.startswith("../") or "\x00" in cleaned:
        raise HTTPException(400, "非法 EPUB 资源路径")
    return cleaned


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


def _read_zip_member_limited(zf: zipfile.ZipFile, member_name: str, limit: int = _MAX_ZIP_MEMBER_BYTES) -> bytes:
    safe_name = _safe_zip_member(member_name)
    try:
        info = zf.getinfo(safe_name)
    except KeyError:
        # Case-insensitive fallback for malformed EPUBs
        lower_map = {n.lower(): n for n in zf.namelist()}
        actual = lower_map.get(safe_name.lower())
        if not actual:
            raise HTTPException(404, "章节或资源不存在")
        info = zf.getinfo(actual)
    if info.file_size > limit:
        raise HTTPException(413, "章节资源体积超出安全限制")
    with zf.open(info, "r") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "章节资源体积超出安全限制")
    return data


def _open_safe_epub(path: Path) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise HTTPException(400, f"无法打开 EPUB 文件: {exc}") from exc
    if len(zf.infolist()) > _MAX_ZIP_ENTRIES:
        zf.close()
        raise HTTPException(400, "EPUB 条目数超出安全限制")
    return zf


class _ChapterHtmlSanitizer(HTMLParser):
    """Strict allowlist HTML sanitizer for untrusted EPUB chapter XHTML."""

    def __init__(self, book_id: str, chapter_dir: str):
        super().__init__(convert_charrefs=False)
        self._book_id = book_id
        self._chapter_dir = chapter_dir
        self._out: list[str] = []
        self._drop_depth = 0
        self._in_body = False
        self._saw_body = False
        self._first_heading = ""
        self._capture_heading = False

    def _rewrite_asset_url(self, raw_src: str) -> str:
        s = (raw_src or "").strip()
        if not s or s.lower().startswith(("javascript:", "data:", "vbscript:", "http://", "https://")):
            return ""
        s_path = urllib.parse.unquote(s.split("#", 1)[0].split("?", 1)[0])
        joined = posixpath.normpath(posixpath.join(self._chapter_dir, s_path)) if self._chapter_dir else posixpath.normpath(s_path)
        joined = joined.lstrip("/")
        if not joined or joined.startswith(".."):
            return ""
        return f"/api/reader/books/{urllib.parse.quote(self._book_id, safe='')}/asset/{urllib.parse.quote(joined, safe='/')}"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "body":
            self._in_body = True
            self._saw_body = True
            return
        if self._drop_depth > 0:
            if t not in _VOID_TAGS:
                self._drop_depth += 1
            return
        if t in _DROP_SUBTREE_TAGS:
            if t not in _VOID_TAGS:
                self._drop_depth = 1
            return
        if self._saw_body and not self._in_body:
            return
        if t not in _ALLOWED_TAGS:
            return
        if t in ("h1", "h2", "h3") and not self._first_heading:
            self._capture_heading = True

        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        safe_attrs: list[str] = []
        if t == "img":
            src = self._rewrite_asset_url(attr_map.get("src", ""))
            if not src:
                return
            safe_attrs.append(f'src="{html.escape(src, quote=True)}"')
            safe_attrs.append('loading="lazy"')
            safe_attrs.append('decoding="async"')
            alt = attr_map.get("alt", "").strip()
            if alt:
                safe_attrs.append(f'alt="{html.escape(alt[:200], quote=True)}"')
        elif t == "a":
            href = attr_map.get("href", "").strip()
            if href.startswith("#"):
                safe_attrs.append(f'href="{html.escape(href, quote=True)}"')
            elif href.lower().startswith(("http://", "https://")):
                safe_attrs.append(f'href="{html.escape(href, quote=True)}"')
                safe_attrs.append('target="_blank"')
                safe_attrs.append('rel="noopener noreferrer"')
        else:
            for k in ("colspan", "rowspan"):
                v = attr_map.get(k, "").strip()
                if v.isdigit():
                    safe_attrs.append(f'{k}="{v}"')

        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        self._out.append(f"<{t}{attr_str}>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "body":
            self._in_body = False
            return
        if self._drop_depth > 0:
            if t not in _VOID_TAGS:
                self._drop_depth = max(0, self._drop_depth - 1)
            return
        if self._saw_body and not self._in_body:
            return
        if t in ("h1", "h2", "h3"):
            self._capture_heading = False
        if t in _ALLOWED_TAGS and t not in _VOID_TAGS:
            self._out.append(f"</{t}>")

    def handle_data(self, data: str) -> None:
        if self._drop_depth > 0:
            return
        if self._saw_body and not self._in_body:
            return
        if self._capture_heading and len(self._first_heading) < 80:
            self._first_heading = (self._first_heading + data).strip()[:80]
        self._out.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._drop_depth > 0 or (self._saw_body and not self._in_body):
            return
        self._out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._drop_depth > 0 or (self._saw_body and not self._in_body):
            return
        self._out.append(f"&#{name};")

    def result_html(self) -> tuple[str, str]:
        return "".join(self._out).strip(), self._first_heading


def _detect_txt_encoding(raw_sample: bytes) -> str:
    if raw_sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw_sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    for enc in ("utf-8", "gb18030", "big5"):
        try:
            raw_sample.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "utf-8"


def _split_long_text(title: str, text: str, base_offset: int) -> list[dict[str, Any]]:
    if len(text) <= _TXT_MAX_CHAPTER_CHARS:
        return [{"title": title, "start": base_offset, "end": base_offset + len(text)}]
    parts: list[dict[str, Any]] = []
    pos = 0
    part_no = 1
    total = len(text)
    while pos < total:
        end = min(total, pos + _TXT_FALLBACK_CHUNK_CHARS)
        if end < total:
            nl = text.rfind("\n", pos + int(_TXT_FALLBACK_CHUNK_CHARS * 0.6), end)
            if nl > pos:
                end = nl + 1
        suffix = f" ({part_no})" if part_no > 1 or end < total else ""
        parts.append({"title": f"{title}{suffix}", "start": base_offset + pos, "end": base_offset + end})
        pos = end
        part_no += 1
    return parts


class ReaderService:
    """Parse EPUB/TXT table of contents, stream sanitized single chapters, and serve Range PDFs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: "OrderedDict[tuple[str, float], dict[str, Any]]" = OrderedDict()

    def _cache_get(self, key: tuple[str, float]) -> Optional[dict[str, Any]]:
        with self._lock:
            val = self._cache.get(key)
            if val is not None:
                self._cache.move_to_end(key)
            return val

    def _cache_put(self, key: tuple[str, float], val: dict[str, Any]) -> None:
        with self._lock:
            self._cache.pop(key, None)
            self._cache[key] = val
            while len(self._cache) > _INDEX_CACHE_MAX:
                self._cache.popitem(last=False)

    def inspect_book(self, path: Path, ext: str) -> dict[str, Any]:
        """Extract metadata, cover bytes (if EPUB), and chapter index."""
        ext_l = (ext or path.suffix.lstrip(".")).lower()
        if ext_l == "epub":
            return self._inspect_epub(path)
        if ext_l == "txt":
            return self._inspect_txt(path)
        if ext_l == "pdf":
            return {
                "title": path.stem,
                "author": "",
                "coverBytes": None,
                "coverExt": "",
                "chapters": [{"index": 0, "title": path.stem}],
                "chapterCount": 1,
                "encoding": "",
            }
        raise HTTPException(400, f"暂不支持在线阅读 .{ext_l} 格式")

    def _inspect_epub(self, path: Path) -> dict[str, Any]:
        with _open_safe_epub(path) as zf:
            container_raw = _read_zip_member_limited(zf, "META-INF/container.xml", 512 * 1024)
            c_root = ET.fromstring(container_raw)
            opf_path = ""
            for elem in c_root.iter():
                if _strip_ns(elem.tag) == "rootfile":
                    opf_path = (elem.attrib.get("full-path") or "").strip()
                    if opf_path:
                        break
            if not opf_path:
                raise HTTPException(400, "EPUB 缺少 OPF 清单")
            opf_path = _safe_zip_member(opf_path)
            opf_dir = posixpath.dirname(opf_path)

            opf_raw = _read_zip_member_limited(zf, opf_path, 2 * 1024 * 1024)
            opf_root = ET.fromstring(opf_raw)

            title = ""
            author = ""
            cover_id = ""
            manifest: dict[str, dict[str, str]] = {}
            spine_ids: list[str] = []
            nav_href = ""
            ncx_href = ""

            for elem in opf_root.iter():
                tag = _strip_ns(elem.tag)
                if tag == "title" and not title and (elem.text or "").strip():
                    title = elem.text.strip()[:200]
                elif tag == "creator" and not author and (elem.text or "").strip():
                    author = elem.text.strip()[:120]
                elif tag == "meta":
                    if (elem.attrib.get("name") or "").lower() == "cover" and elem.attrib.get("content"):
                        cover_id = elem.attrib["content"].strip()
                elif tag == "item":
                    iid = (elem.attrib.get("id") or "").strip()
                    href = urllib.parse.unquote((elem.attrib.get("href") or "").strip())
                    mtype = (elem.attrib.get("media-type") or "").strip().lower()
                    props = (elem.attrib.get("properties") or "").strip().lower()
                    if iid and href:
                        full_href = _safe_zip_member(posixpath.join(opf_dir, href) if opf_dir else href)
                        manifest[iid] = {"href": full_href, "mediaType": mtype, "properties": props}
                        if "nav" in props.split():
                            nav_href = full_href
                        if mtype == "application/x-dtbncx+xml" or full_href.lower().endswith(".ncx"):
                            ncx_href = full_href
                        if "cover-image" in props.split() and not cover_id:
                            cover_id = iid
                elif tag == "itemref":
                    idref = (elem.attrib.get("idref") or "").strip()
                    if idref:
                        spine_ids.append(idref)

            # Parse TOC labels mapping normalized zip path -> human title
            toc_titles: dict[str, str] = {}
            if nav_href:
                try:
                    nav_raw = _read_zip_member_limited(zf, nav_href, 2 * 1024 * 1024)
                    nav_dir = posixpath.dirname(nav_href)
                    nav_root = ET.fromstring(nav_raw)
                    for elem in nav_root.iter():
                        if _strip_ns(elem.tag) == "a" and elem.attrib.get("href"):
                            href_part = urllib.parse.unquote(elem.attrib["href"].split("#", 1)[0]).strip()
                            label = "".join(elem.itertext()).strip()
                            if href_part and label:
                                resolved = _safe_zip_member(posixpath.join(nav_dir, href_part) if nav_dir else href_part)
                                toc_titles.setdefault(resolved, label[:100])
                except Exception:
                    pass
            if not toc_titles and ncx_href:
                try:
                    ncx_raw = _read_zip_member_limited(zf, ncx_href, 2 * 1024 * 1024)
                    ncx_dir = posixpath.dirname(ncx_href)
                    ncx_root = ET.fromstring(ncx_raw)
                    for np in ncx_root.iter():
                        if _strip_ns(np.tag) != "navpoint":
                            continue
                        lbl = ""
                        src = ""
                        for ch in np:
                            ct = _strip_ns(ch.tag)
                            if ct == "navlabel":
                                lbl = "".join(ch.itertext()).strip()
                            elif ct == "content":
                                src = urllib.parse.unquote((ch.attrib.get("src") or "").split("#", 1)[0]).strip()
                        if lbl and src:
                            resolved = _safe_zip_member(posixpath.join(ncx_dir, src) if ncx_dir else src)
                            toc_titles.setdefault(resolved, lbl[:100])
                except Exception:
                    pass

            chapters: list[dict[str, Any]] = []
            for idx, sid in enumerate(spine_ids):
                item = manifest.get(sid)
                if not item:
                    continue
                href = item["href"]
                ch_title = toc_titles.get(href) or f"第 {len(chapters) + 1} 节"
                chapters.append({"index": len(chapters), "title": ch_title, "href": href})

            if not chapters:
                raise HTTPException(400, "EPUB 未解析出可读章节")

            # Extract cover image bytes if present
            cover_bytes: Optional[bytes] = None
            cover_ext = ""
            cover_item = manifest.get(cover_id) if cover_id else None
            if cover_item is None:
                for iid, item in manifest.items():
                    if item["mediaType"] in _SAFE_IMAGE_MIMES and "cover" in (iid + item["href"]).lower():
                        cover_item = item
                        break
            if cover_item and cover_item["mediaType"] in _SAFE_IMAGE_MIMES:
                try:
                    c_raw = _read_zip_member_limited(zf, cover_item["href"], 3 * 1024 * 1024)
                    if c_raw:
                        cover_bytes = c_raw
                        cover_ext = Path(cover_item["href"]).suffix.lstrip(".").lower() or "jpg"
                        if cover_ext not in ("jpg", "jpeg", "png", "webp", "gif"):
                            cover_ext = "jpg"
                except Exception:
                    pass

            return {
                "title": title or ("" if path.stem.startswith(".upload_") else path.stem),
                "author": author,
                "coverBytes": cover_bytes,
                "coverExt": cover_ext,
                "chapters": chapters,
                "chapterCount": len(chapters),
                "encoding": "utf-8",
            }

    def _inspect_txt(self, path: Path) -> dict[str, Any]:
        st = path.stat()
        if st.st_size > _MAX_TXT_BYTES:
            raise HTTPException(413, "TXT 文件超过 60 MB 限制")
        with path.open("rb") as f:
            sample = f.read(65536)
        enc = _detect_txt_encoding(sample)
        text = path.read_bytes().decode(enc, errors="replace").replace("\r\n", "\n").replace("\r", "\n")

        matches = list(_CHAPTER_HEADING_RE.finditer(text))
        chapters: list[dict[str, Any]] = []
        if len(matches) >= 2:
            first_start = matches[0].start()
            if first_start > 120 and text[:first_start].strip():
                chapters.extend(_split_long_text("简介 / 序", text[:first_start], 0))
            for i, m in enumerate(matches):
                start = m.start()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
                heading = m.group(1).strip()[:80]
                chapters.extend(_split_long_text(heading, text[start:end], start))
        else:
            chapters.extend(_split_long_text("正文", text, 0))

        for i, ch in enumerate(chapters):
            ch["index"] = i

        return {
            "title": "" if path.stem.startswith(".upload_") else path.stem,
            "author": "",
            "coverBytes": None,
            "coverExt": "",
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": enc,
        }

    def _get_or_load_index(self, book_id: str, path: Path, ext: str) -> dict[str, Any]:
        mtime = path.stat().st_mtime
        key = (book_id, mtime)
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        info = self.inspect_book(path, ext)
        # Do not keep large coverBytes in memory cache
        info["coverBytes"] = None
        if ext.lower() == "txt":
            raw_text = path.read_bytes().decode(info["encoding"] or "utf-8", errors="replace")
            info["_txtContent"] = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        self._cache_put(key, info)
        return info

    def get_toc(self, book_id: str, path: Path, ext: str) -> list[dict[str, Any]]:
        info = self._get_or_load_index(book_id, path, ext)
        return [{"index": c["index"], "title": c["title"]} for c in info["chapters"]]

    def get_chapter(self, book_id: str, path: Path, ext: str, chapter_idx: int) -> dict[str, Any]:
        ext_l = ext.lower()
        info = self._get_or_load_index(book_id, path, ext_l)
        chapters = info["chapters"]
        total = len(chapters)
        if total == 0 or chapter_idx < 0 or chapter_idx >= total:
            raise HTTPException(404, "章节索引越界")
        entry = chapters[chapter_idx]

        if ext_l == "epub":
            with _open_safe_epub(path) as zf:
                raw_html = _read_zip_member_limited(zf, entry["href"]).decode("utf-8", errors="replace")
            ch_dir = posixpath.dirname(entry["href"])
            sanitizer = _ChapterHtmlSanitizer(book_id, ch_dir)
            sanitizer.feed(raw_html)
            sanitizer.close()
            clean_html, detected_heading = sanitizer.result_html()
            ch_title = entry["title"]
            if ch_title.startswith("第 ") and ch_title.endswith(" 节") and detected_heading:
                ch_title = detected_heading
            return {
                "index": chapter_idx,
                "total": total,
                "title": ch_title,
                "html": clean_html or "<p>（本章无文字内容）</p>",
                "prev": chapter_idx - 1 if chapter_idx > 0 else None,
                "next": chapter_idx + 1 if chapter_idx + 1 < total else None,
            }

        if ext_l == "txt":
            full_text = info.get("_txtContent")
            if full_text is None:
                full_text = path.read_bytes().decode(info.get("encoding") or "utf-8", errors="replace")
                full_text = full_text.replace("\r\n", "\n").replace("\r", "\n")
            chunk = full_text[entry["start"]:entry["end"]].strip()
            lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
            body_lines = lines
            if lines and lines[0] == entry["title"]:
                body_lines = lines[1:]
            paras = [f"<p>{html.escape(ln)}</p>" for ln in body_lines]
            return {
                "index": chapter_idx,
                "total": total,
                "title": entry["title"],
                "html": "\n".join(paras) or "<p>（本章无文字内容）</p>",
                "prev": chapter_idx - 1 if chapter_idx > 0 else None,
                "next": chapter_idx + 1 if chapter_idx + 1 < total else None,
            }

        raise HTTPException(400, f"格式 .{ext_l} 不支持按章流式接口")

    def search_book(
        self, book_id: str, path: Path, ext: str, query: str, *, limit: int = 60
    ) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            return {"query": "", "total": 0, "truncated": False, "results": []}
        if len(q) > 80:
            raise HTTPException(400, "搜索关键词过长（最多 80 字）")
        ext_l = ext.lower()
        if ext_l not in ("epub", "txt"):
            return {"query": q, "total": 0, "truncated": False, "results": []}

        info = self._get_or_load_index(book_id, path, ext_l)
        chapters = info["chapters"]
        cap = max(1, min(100, int(limit or 60)))
        q_low = q.lower()
        results: list[dict[str, Any]] = []
        truncated = False

        def _scan_text(ch_idx: int, ch_title: str, plain: str) -> None:
            nonlocal truncated
            low = plain.lower()
            pos = 0
            per_ch = 0
            while per_ch < 3:
                found = low.find(q_low, pos)
                if found == -1:
                    break
                start = max(0, found - 26)
                end = min(len(plain), found + len(q) + 38)
                snippet = re.sub(r"\s+", " ", plain[start:end]).strip()
                if start > 0:
                    snippet = "…" + snippet
                if end < len(plain):
                    snippet = snippet + "…"
                results.append({
                    "chapterIdx": ch_idx,
                    "chapterTitle": ch_title,
                    "snippet": snippet,
                    "matchIndex": per_ch,
                })
                per_ch += 1
                pos = found + max(1, len(q))
                if len(results) >= cap:
                    truncated = True
                    return

        if ext_l == "txt":
            full_text = info.get("_txtContent")
            if full_text is None:
                full_text = path.read_bytes().decode(info.get("encoding") or "utf-8", errors="replace")
                full_text = full_text.replace("\r\n", "\n").replace("\r", "\n")
            for entry in chapters[:3000]:
                if len(results) >= cap:
                    truncated = True
                    break
                chunk = full_text[entry["start"]:entry["end"]]
                if q_low in chunk.lower():
                    _scan_text(int(entry["index"]), str(entry["title"]), chunk)
        elif ext_l == "epub":
            tag_re = re.compile(r"<(?:script|style)[^>]*>.*?</(?:script|style)>|<[^>]+>", re.IGNORECASE | re.DOTALL)
            with _open_safe_epub(path) as zf:
                for entry in chapters[:2000]:
                    if len(results) >= cap:
                        truncated = True
                        break
                    try:
                        raw_html = _read_zip_member_limited(zf, entry["href"], 2 * 1024 * 1024).decode(
                            "utf-8", errors="replace"
                        )
                    except HTTPException:
                        continue
                    plain = html.unescape(tag_re.sub(" ", raw_html))
                    if q_low in plain.lower():
                        _scan_text(int(entry["index"]), str(entry["title"]), plain)

        return {
            "query": q,
            "total": len(results),
            "truncated": truncated,
            "results": results,
        }

    def get_epub_asset(self, path: Path, rel_path: str) -> Response:
        safe_member = _safe_zip_member(rel_path)
        mime, _ = mimetypes.guess_type(safe_member)
        mime = (mime or "application/octet-stream").lower()
        if mime not in _SAFE_IMAGE_MIMES:
            raise HTTPException(403, "仅允许加载安全图片资源")
        with _open_safe_epub(path) as zf:
            data = _read_zip_member_limited(zf, safe_member, 5 * 1024 * 1024)
        return Response(
            content=data,
            media_type=mime,
            headers={
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

    def serve_book_file(self, path: Path, display_name: str, request: Request, *, inline: bool = False) -> Response:
        if not path.is_file():
            raise HTTPException(404, "书籍文件不存在")
        ext = path.suffix.lstrip(".").lower()
        file_size = path.stat().st_size
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", display_name).strip("._") or f"book.{ext}"
        utf8_quoted = urllib.parse.quote(display_name, safe="")
        disp = "inline" if inline else "attachment"
        cd = f'{disp}; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_quoted}'
        media_type = "application/pdf" if (inline and ext == "pdf") else "application/octet-stream"

        range_hdr = request.headers.get("range")
        if inline and ext == "pdf" and range_hdr:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", range_hdr.strip())
            if not m or (not m.group(1) and not m.group(2)):
                raise HTTPException(416, headers={"Content-Range": f"bytes */{file_size}"})
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else min(file_size - 1, start + 2 * 1024 * 1024 - 1)
            else:
                suffix_len = int(m.group(2))
                start = max(0, file_size - suffix_len)
                end = file_size - 1
            if start >= file_size or end < start:
                raise HTTPException(416, headers={"Content-Range": f"bytes */{file_size}"})
            end = min(end, file_size - 1)
            length = end - start + 1

            def _iter_chunk():
                with path.open("rb") as fh:
                    fh.seek(start)
                    rem = length
                    while rem > 0:
                        buf = fh.read(min(65536, rem))
                        if not buf:
                            break
                        rem -= len(buf)
                        yield buf

            return StreamingResponse(
                _iter_chunk(),
                status_code=206,
                media_type=media_type,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(length),
                    "Content-Disposition": cd,
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, max-age=3600",
                },
            )

        return FileResponse(
            str(path),
            media_type=media_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Disposition": cd,
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=3600" if inline else "no-store",
            },
        )
