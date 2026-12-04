"""Server-side streaming reader engine for EPUB, TXT, MD, HTML, FB2, DOCX, RTF, MOBI/AZW3, and Range PDF (pure Python stdlib)."""

from __future__ import annotations

import base64
from collections import OrderedDict
import html
from html.parser import HTMLParser
import json
import mimetypes
from pathlib import Path
import posixpath
import re
import struct
import tempfile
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
_MAX_DOC_BYTES = 50 * 1024 * 1024
_TXT_FALLBACK_CHUNK_CHARS = 8000
_TXT_MAX_CHAPTER_CHARS = 36000
_INDEX_CACHE_MAX = 64

_FLOW_EXTS = frozenset({
    "epub", "txt",
    "md", "markdown", "html", "htm", "xhtml",
    "fb2", "docx", "rtf", "mobi", "azw3", "prc", "kf8",
})
_DOWNLOAD_ONLY_EXTS = frozenset({"djvu", "cbz", "cbr", "chm", "doc"})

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


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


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
        self.referenced_assets: list[str] = []
        self._referenced_asset_set: set[str] = set()

    def _rewrite_asset_url(self, raw_src: str) -> str:
        if not self._book_id:
            return ""
        s = (raw_src or "").strip()
        if not s or s.lower().startswith(("javascript:", "data:", "vbscript:", "http://", "https://")):
            return ""
        s_path = urllib.parse.unquote(s.split("#", 1)[0].split("?", 1)[0])
        joined = posixpath.normpath(posixpath.join(self._chapter_dir, s_path)) if self._chapter_dir else posixpath.normpath(s_path)
        joined = joined.lstrip("/")
        if not joined or joined.startswith(".."):
            return ""
        if joined not in self._referenced_asset_set:
            self._referenced_asset_set.add(joined)
            self.referenced_assets.append(joined)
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


def _split_plain_into_chapters(raw_text: str) -> list[dict[str, Any]]:
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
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
    return chapters


def _lines_to_paragraphs_html(lines: list[str]) -> str:
    paras = [f"<p>{html.escape(ln.strip())}</p>" for ln in lines if ln.strip()]
    return "\n".join(paras) or "<p>（本章无文字内容）</p>"


def _md_inline_safe(raw: str) -> str:
    escaped = html.escape(raw, quote=False)
    escaped = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def _markdown_to_safe_html(chunk: str) -> str:
    out: list[str] = []
    in_code = False
    code_lines: list[str] = []
    in_list = False
    para_lines: list[str] = []

    def _flush_para() -> None:
        if para_lines:
            out.append("<p>" + " ".join(_md_inline_safe(x) for x in para_lines) + "</p>")
            para_lines.clear()

    def _close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw_line in chunk.split("\n"):
        line = raw_line.rstrip()
        stripped = line.strip()
        if stripped.startswith("```"):
            _flush_para()
            _close_list()
            if in_code:
                out.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
                code_lines.clear()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        if not stripped:
            _flush_para()
            _close_list()
            continue
        hm = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if hm:
            _flush_para()
            _close_list()
            lvl = min(6, len(hm.group(1)))
            out.append(f"<h{lvl}>{_md_inline_safe(hm.group(2).strip())}</h{lvl}>")
            continue
        if stripped in ("---", "***", "___"):
            _flush_para()
            _close_list()
            out.append("<hr>")
            continue
        if stripped.startswith(">"):
            _flush_para()
            _close_list()
            out.append(f"<blockquote><p>{_md_inline_safe(stripped.lstrip('>').strip())}</p></blockquote>")
            continue
        lm = re.match(r"^[-*+]\s+(.+)$", stripped)
        if lm:
            _flush_para()
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_md_inline_safe(lm.group(1).strip())}</li>")
            continue
        _close_list()
        para_lines.append(stripped)

    if in_code and code_lines:
        out.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
    _flush_para()
    _close_list()
    return "\n".join(out) or "<p>（本章无文字内容）</p>"


def _sanitize_html_fragment(raw_html: str) -> tuple[str, str]:
    sanitizer = _ChapterHtmlSanitizer("", "")
    sanitizer.feed(raw_html)
    sanitizer.close()
    return sanitizer.result_html()


def _split_html_by_headings_or_size(raw_html: str, default_title: str = "正文") -> list[dict[str, Any]]:
    split_parts = re.split(
        r"(?i)(?=<h[12]\b[^>]*>|<mbp:pagebreak\b[^>]*/?>)",
        raw_html,
    )
    merged_chunks: list[dict[str, Any]] = []
    for raw_part in split_parts:
        part = raw_part.strip()
        if not part:
            continue
        clean, heading = _sanitize_html_fragment(part)
        plain_text = re.sub(r"<[^>]+>", " ", clean).strip()
        if not plain_text and "<img" not in clean:
            continue
        # Sub-split unusually large chunks so pagination never stalls
        if len(clean) > 48000 and len(plain_text) > 16000:
            paragraphs = re.findall(r"<p\b[^>]*>.*?</p>|<h[1-6]\b[^>]*>.*?</h[1-6]>|<blockquote\b[^>]*>.*?</blockquote>", clean, flags=re.I | re.S)
            if len(paragraphs) > 6:
                buf: list[str] = []
                buf_len = 0
                sub_idx = 1
                base_title = heading or f"第 {len(merged_chunks) + 1} 节"
                for p in paragraphs:
                    buf.append(p)
                    buf_len += len(p)
                    if buf_len >= 14000:
                        merged_chunks.append({
                            "index": len(merged_chunks),
                            "title": f"{base_title} ({sub_idx})" if sub_idx > 1 else base_title,
                            "html": "\n".join(buf),
                        })
                        buf = []
                        buf_len = 0
                        sub_idx += 1
                if buf:
                    merged_chunks.append({
                        "index": len(merged_chunks),
                        "title": f"{base_title} ({sub_idx})" if sub_idx > 1 else base_title,
                        "html": "\n".join(buf),
                    })
                continue
        title = heading or (default_title if not merged_chunks else f"第 {len(merged_chunks) + 1} 节")
        merged_chunks.append({"index": len(merged_chunks), "title": title[:80], "html": clean})
    return merged_chunks


def _palmdoc_decompress(data: bytes) -> bytes:
    """Decompress PalmDOC (LZ77) record payload safely with bounded output."""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        c = data[i]
        i += 1
        if 1 <= c <= 8:
            chunk = data[i:i + c]
            out.extend(chunk)
            i += len(chunk)
        elif c <= 0x7F:
            out.append(c)
        elif c >= 0xC0:
            out.append(0x20)
            out.append(c ^ 0x80)
        else:
            if i >= n:
                break
            b2 = data[i]
            i += 1
            pair = ((c << 8) | b2) & 0x3FFF
            distance = pair >> 3
            length = (pair & 0x07) + 3
            if distance <= 0 or distance > len(out):
                continue
            for _ in range(length):
                out.append(out[-distance])
        if len(out) > 256 * 1024:
            break
    return bytes(out)


def _strip_mobi_trailing(raw_rec: bytes, extra_flags: int) -> bytes:
    rec = raw_rec
    if extra_flags & 0xFFFE:
        bit = 1
        flags = extra_flags >> 1
        while flags:
            if flags & 1:
                # Variable-width backward length at record tail
                val = 0
                pos = len(rec) - 1
                shift = 0
                while pos >= 0:
                    b = rec[pos]
                    val |= (b & 0x7F) << shift
                    shift += 7
                    pos -= 1
                    if b & 0x80 or shift > 28:
                        break
                if 0 < val <= len(rec):
                    rec = rec[:-val]
            flags >>= 1
            bit += 1
    if extra_flags & 0x0001 and len(rec) > 0:
        mb = (rec[-1] & 0x03) + 1
        if mb <= len(rec):
            rec = rec[:-mb]
    return rec


def _detect_image_ext(raw_bytes: bytes) -> str:
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP":
        return "webp"
    return ""


def _decode_rtf_to_text(raw_bytes: bytes) -> str:
    text = raw_bytes.decode("latin-1", errors="replace")
    cpg_m = re.search(r"\\ansicpg(\d+)", text[:4096])
    cp = "cp1252"
    if cpg_m:
        cpg_num = cpg_m.group(1)
        if cpg_num in ("936", "54936"):
            cp = "gb18030"
        elif cpg_num == "950":
            cp = "big5"
        elif cpg_num == "65001":
            cp = "utf-8"
        else:
            cp = f"cp{cpg_num}"

    skip_groups = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "footer", "fldinst"}
    out: list[str] = []
    stack: list[tuple[int, bool]] = []
    uc_skip = 1
    ignorable = False
    i = 0
    n = len(text)
    hex_buf = bytearray()

    def _flush_hex() -> None:
        if hex_buf:
            try:
                out.append(hex_buf.decode(cp, errors="replace"))
            except LookupError:
                out.append(hex_buf.decode("gb18030", errors="replace"))
            hex_buf.clear()

    while i < n:
        ch = text[i]
        if ch == "{":
            _flush_hex()
            stack.append((uc_skip, ignorable))
            i += 1
        elif ch == "}":
            _flush_hex()
            if stack:
                uc_skip, ignorable = stack.pop()
            else:
                ignorable = False
            i += 1
        elif ch == "\\":
            i += 1
            if i >= n:
                break
            nxt = text[i]
            if nxt in ("\\", "{", "}"):
                _flush_hex()
                if not ignorable:
                    out.append(nxt)
                i += 1
            elif nxt == "*":
                _flush_hex()
                ignorable = True
                i += 1
            elif nxt == "'":
                hx = text[i + 1:i + 3]
                if len(hx) == 2 and all(c in "0123456789abcdefABCDEF" for c in hx):
                    if not ignorable:
                        hex_buf.append(int(hx, 16))
                    i += 3
                else:
                    i += 1
            elif nxt in ("\r", "\n"):
                _flush_hex()
                if not ignorable:
                    out.append("\n")
                i += 1
            else:
                _flush_hex()
                m = re.match(r"([a-zA-Z]+)(-?\d+)? ?", text[i:])
                if m:
                    word = m.group(1)
                    param = m.group(2)
                    i += len(m.group(0))
                    if word in skip_groups:
                        ignorable = True
                    elif word == "uc" and param is not None:
                        uc_skip = max(0, int(param))
                    elif word == "u" and param is not None:
                        code = int(param)
                        if code < 0:
                            code += 65536
                        if not ignorable and 0 < code <= 0x10FFFF:
                            out.append(chr(code))
                        # Skip ANSI fallback characters
                        skipped = 0
                        while skipped < uc_skip and i < n:
                            if text[i:i + 2] == "\\'":
                                i += 4
                            elif text[i] in ("{", "}", "\\"):
                                break
                            else:
                                i += 1
                            skipped += 1
                    elif not ignorable:
                        if word in ("par", "line"):
                            out.append("\n")
                        elif word == "tab":
                            out.append("\t")
                        elif word == "emdash":
                            out.append("—")
                        elif word == "endash":
                            out.append("–")
                else:
                    i += 1
        elif ch in ("\r", "\n"):
            i += 1
        else:
            _flush_hex()
            if not ignorable:
                out.append(ch)
            i += 1
    _flush_hex()
    return "".join(out)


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
        """Extract metadata, cover bytes (if available), renderMode, and chapter index."""
        ext_l = (ext or path.suffix.lstrip(".")).lower()
        if ext_l == "epub":
            res = self._inspect_epub(path)
            res.setdefault("renderMode", "flow")
            res.setdefault("unsupportedReason", "")
            return res
        if ext_l == "txt":
            res = self._inspect_txt(path)
            res.setdefault("renderMode", "flow")
            res.setdefault("unsupportedReason", "")
            return res
        if ext_l in ("md", "markdown"):
            return self._inspect_markdown(path)
        if ext_l in ("html", "htm", "xhtml"):
            return self._inspect_html_file(path)
        if ext_l == "fb2":
            return self._inspect_fb2(path)
        if ext_l == "docx":
            return self._inspect_docx(path)
        if ext_l == "rtf":
            return self._inspect_rtf(path)
        if ext_l in ("mobi", "azw3", "prc", "kf8"):
            return self._inspect_mobi(path)
        if ext_l == "pdf":
            return self._inspect_pdf(path)
        if ext_l in _DOWNLOAD_ONLY_EXTS:
            return self._inspect_download_only(path, ext_l)
        return self._inspect_download_only(path, ext_l)

    def _inspect_pdf(self, path: Path) -> dict[str, Any]:
        """Inspect PDF metadata and extract page-0 thumbnail JPEG if PyMuPDF (fitz) is installed."""
        title = path.stem
        author = ""
        cover_bytes: Optional[bytes] = None
        cover_ext = ""
        page_count = 1
        try:
            import fitz  # type: ignore

            with fitz.open(str(path)) as doc:
                page_count = max(1, len(doc))
                meta = doc.metadata or {}
                if str(meta.get("title") or "").strip():
                    title = str(meta["title"]).strip()[:200]
                if str(meta.get("author") or "").strip():
                    author = str(meta["author"]).strip()[:120]
                if len(doc) > 0:
                    page = doc[0]
                    rect = page.rect
                    scale = min(2.0, max(0.5, 360.0 / max(100.0, float(rect.width or 360.0))))
                    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                    raw_jpg = pix.tobytes("jpeg", jpg_quality=84)
                    if raw_jpg and len(raw_jpg) >= 512:
                        cover_bytes = raw_jpg
                        cover_ext = "jpg"
        except Exception:
            pass
        return {
            "title": title,
            "author": author,
            "coverBytes": cover_bytes,
            "coverExt": cover_ext,
            "chapters": [{"index": 0, "title": title}],
            "chapterCount": page_count,
            "encoding": "",
            "renderMode": "pdf",
            "unsupportedReason": "",
        }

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
        chapters = _split_plain_into_chapters(text)

        return {
            "title": "" if path.stem.startswith(".upload_") else path.stem,
            "author": "",
            "coverBytes": None,
            "coverExt": "",
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": enc,
            "renderMode": "flow",
            "unsupportedReason": "",
        }

    def _inspect_download_only(self, path: Path, ext: str, reason: str = "") -> dict[str, Any]:
        ext_u = ext.upper() or "FILE"
        msg = reason or f"当前 .{ext_u} 格式已收录至云书房，浏览器暂不支持直接排版，请点击下方下载原文件使用本地阅读器打开。"
        return {
            "title": "" if path.stem.startswith(".upload_") else path.stem,
            "author": "",
            "coverBytes": None,
            "coverExt": "",
            "chapters": [],
            "chapterCount": 0,
            "encoding": "",
            "renderMode": "download",
            "unsupportedReason": msg,
        }

    def _inspect_markdown(self, path: Path) -> dict[str, Any]:
        if path.stat().st_size > _MAX_TXT_BYTES:
            raise HTTPException(413, "Markdown 文件超过 60 MB 限制")
        raw = path.read_bytes()
        enc = _detect_txt_encoding(raw[:65536])
        text = raw.decode(enc, errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        doc_title = ""
        m_h1 = re.search(r"^\s*#\s+([^\n]+)", text, re.MULTILINE)
        if m_h1:
            doc_title = m_h1.group(1).strip()[:160]

        headings = list(re.finditer(r"(?m)^(#{1,2})\s+(.+)$", text))
        chapters: list[dict[str, Any]] = []
        if len(headings) >= 2:
            if headings[0].start() > 40 and text[:headings[0].start()].strip():
                chapters.append({
                    "index": 0,
                    "title": "简介 / 前言",
                    "html": _markdown_to_safe_html(text[:headings[0].start()]),
                })
            for i, hm in enumerate(headings):
                start = hm.start()
                end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
                ch_title = hm.group(2).strip()[:80]
                chapters.append({
                    "index": len(chapters),
                    "title": ch_title,
                    "html": _markdown_to_safe_html(text[start:end]),
                })
        else:
            plain_chunks = _split_plain_into_chapters(text)
            for ch in plain_chunks:
                chapters.append({
                    "index": len(chapters),
                    "title": ch["title"],
                    "html": _markdown_to_safe_html(text[ch["start"]:ch["end"]]),
                })

        return {
            "title": doc_title or ("" if path.stem.startswith(".upload_") else path.stem),
            "author": "",
            "coverBytes": None,
            "coverExt": "",
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": enc,
            "renderMode": "flow",
            "unsupportedReason": "",
        }

    def _inspect_html_file(self, path: Path) -> dict[str, Any]:
        if path.stat().st_size > _MAX_DOC_BYTES:
            raise HTTPException(413, "HTML 文件超过 50 MB 限制")
        raw = path.read_bytes()
        enc = _detect_txt_encoding(raw[:65536])
        text = raw.decode(enc, errors="replace")
        tm = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
        doc_title = html.unescape(re.sub(r"\s+", " ", tm.group(1)).strip())[:160] if tm else ""
        chapters = _split_html_by_headings_or_size(text, default_title=doc_title or "正文")
        if not chapters:
            clean, heading = _sanitize_html_fragment(text)
            chapters = [{"index": 0, "title": heading or doc_title or "正文", "html": clean or "<p>（暂无可读文本）</p>"}]
        return {
            "title": doc_title or ("" if path.stem.startswith(".upload_") else path.stem),
            "author": "",
            "coverBytes": None,
            "coverExt": "",
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": enc,
            "renderMode": "flow",
            "unsupportedReason": "",
        }

    def _inspect_fb2(self, path: Path) -> dict[str, Any]:
        if path.stat().st_size > _MAX_DOC_BYTES:
            raise HTTPException(413, "FB2 文件超过 50 MB 限制")
        raw = path.read_bytes()
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            enc = _detect_txt_encoding(raw[:65536])
            try:
                root = ET.fromstring(raw.decode(enc, errors="replace"))
            except ET.ParseError as exc:
                return self._inspect_download_only(path, "fb2", f"该 FB2 文件结构损坏或格式非标，请下载原文件打开：{exc}")

        title = ""
        author_parts: list[str] = []
        cover_bytes: Optional[bytes] = None
        cover_ext = ""
        chapters: list[dict[str, Any]] = []

        for elem in root.iter():
            tag = _strip_ns(elem.tag)
            if tag == "book-title" and not title and (elem.text or "").strip():
                title = elem.text.strip()[:200]
            elif tag == "author" and not author_parts:
                fn = ""
                ln = ""
                for ch in elem:
                    ct = _strip_ns(ch.tag)
                    val = (ch.text or "").strip()
                    if ct in ("first-name", "middle-name") and val:
                        fn = (fn + " " + val).strip()
                    elif ct in ("last-name", "nickname") and val:
                        ln = val
                joined = f"{fn} {ln}".strip()
                if joined:
                    author_parts.append(joined)
            elif tag == "binary" and cover_bytes is None:
                ctype = (elem.attrib.get("content-type") or "").lower()
                if ctype in _SAFE_IMAGE_MIMES and (elem.text or "").strip():
                    try:
                        decoded = base64.b64decode(elem.text.strip(), validate=False)
                        if 0 < len(decoded) <= 3 * 1024 * 1024:
                            cover_bytes = decoded
                            cover_ext = _detect_image_ext(decoded) or "jpg"
                    except Exception:
                        pass

        def _render_fb2_section(sec_el: ET.Element, depth: int = 0) -> None:
            sec_title = ""
            parts_html: list[str] = []
            sub_sections: list[ET.Element] = []
            for ch in sec_el:
                ct = _strip_ns(ch.tag)
                if ct == "title":
                    t_txt = re.sub(r"\s+", " ", "".join(ch.itertext())).strip()
                    if t_txt:
                        sec_title = t_txt[:90]
                        parts_html.append(f"<h2>{html.escape(sec_title)}</h2>")
                elif ct == "subtitle":
                    st_txt = "".join(ch.itertext()).strip()
                    if st_txt:
                        parts_html.append(f"<h3>{html.escape(st_txt)}</h3>")
                elif ct == "epigraph":
                    ep_txt = re.sub(r"\s+", " ", "".join(ch.itertext())).strip()
                    if ep_txt:
                        parts_html.append(f"<blockquote><p>{html.escape(ep_txt)}</p></blockquote>")
                elif ct == "p":
                    p_txt = "".join(ch.itertext()).strip()
                    if p_txt:
                        parts_html.append(f"<p>{html.escape(p_txt)}</p>")
                elif ct == "poem":
                    for stanza in ch:
                        if _strip_ns(stanza.tag) == "stanza":
                            lines = ["".join(v.itertext()).strip() for v in stanza if _strip_ns(v.tag) == "v"]
                            if lines:
                                parts_html.append("<p>" + "<br>".join(html.escape(x) for x in lines) + "</p>")
                elif ct == "empty-line":
                    parts_html.append("<hr>")
                elif ct == "section":
                    sub_sections.append(ch)

            if parts_html:
                chapters.append({
                    "index": len(chapters),
                    "title": sec_title or f"第 {len(chapters) + 1} 节",
                    "html": "\n".join(parts_html),
                })
            for sub in sub_sections:
                _render_fb2_section(sub, depth + 1)

        for body_el in root:
            if _strip_ns(body_el.tag) == "body":
                top_secs = [c for c in body_el if _strip_ns(c.tag) == "section"]
                if top_secs:
                    for sec in top_secs:
                        _render_fb2_section(sec)
                else:
                    txt_all = [re.sub(r"\s+", " ", "".join(p.itertext())).strip() for p in body_el.iter() if _strip_ns(p.tag) == "p"]
                    if txt_all:
                        chapters.append({
                            "index": len(chapters),
                            "title": title or "正文",
                            "html": _lines_to_paragraphs_html(txt_all),
                        })

        if not chapters:
            return self._inspect_download_only(path, "fb2", "未从该 FB2 文件提取到可读正文章节，请下载原文件打开。")

        return {
            "title": title or ("" if path.stem.startswith(".upload_") else path.stem),
            "author": ", ".join(author_parts)[:120],
            "coverBytes": cover_bytes,
            "coverExt": cover_ext,
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": "utf-8",
            "renderMode": "flow",
            "unsupportedReason": "",
        }

    def _inspect_docx(self, path: Path) -> dict[str, Any]:
        if path.stat().st_size > _MAX_DOC_BYTES:
            raise HTTPException(413, "DOCX 文件超过 50 MB 限制")
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if len(zf.infolist()) > _MAX_ZIP_ENTRIES:
                    return self._inspect_download_only(path, "docx", "DOCX 内部条目过多，请下载原文件使用本地办公软件打开。")
                names = set(zf.namelist())
                if "word/document.xml" not in names:
                    return self._inspect_download_only(path, "docx", "该 DOCX 文件缺少正文 document.xml，请下载原文件打开。")

                doc_title = ""
                doc_author = ""
                if "docProps/core.xml" in names:
                    try:
                        core_root = ET.fromstring(_read_zip_member_limited(zf, "docProps/core.xml", 256 * 1024))
                        for el in core_root.iter():
                            tg = _strip_ns(el.tag)
                            if tg == "title" and not doc_title and (el.text or "").strip():
                                doc_title = el.text.strip()[:200]
                            elif tg == "creator" and not doc_author and (el.text or "").strip():
                                doc_author = el.text.strip()[:120]
                    except Exception:
                        pass

                doc_raw = _read_zip_member_limited(zf, "word/document.xml", 25 * 1024 * 1024)
        except (zipfile.BadZipFile, OSError):
            return self._inspect_download_only(path, "docx", "DOCX 文件损坏或为旧版格式，请下载原文件打开。")

        doc_root = ET.fromstring(doc_raw)
        entries: list[tuple[bool, str]] = []
        for p in doc_root.iter():
            if _strip_ns(p.tag) != "p":
                continue
            is_heading = False
            for el in p.iter():
                if _strip_ns(el.tag) == "pstyle":
                    for ak, av in el.attrib.items():
                        if ak.endswith("val") and ("heading" in av.lower() or "title" in av.lower() or av in ("1", "2", "3")):
                            is_heading = True
                            break
            txt_parts = [t.text for t in p.iter() if _strip_ns(t.tag) == "t" and t.text]
            para_text = "".join(txt_parts).strip()
            if para_text:
                entries.append((is_heading, para_text))

        if not entries:
            return self._inspect_download_only(path, "docx", "该 DOCX 文档暂无可识别的文字内容（可能为纯扫描图片），请下载原文件打开。")

        heading_count = sum(1 for h, _ in entries if h)
        chapters: list[dict[str, Any]] = []
        if heading_count >= 2:
            cur_title = doc_title or "正文"
            cur_buf: list[str] = []
            for is_h, txt in entries:
                if is_h:
                    if cur_buf:
                        chapters.append({"index": len(chapters), "title": cur_title[:80], "html": "\n".join(cur_buf)})
                        cur_buf = []
                    cur_title = txt[:80]
                    cur_buf.append(f"<h2>{html.escape(cur_title)}</h2>")
                else:
                    cur_buf.append(f"<p>{html.escape(txt)}</p>")
            if cur_buf:
                chapters.append({"index": len(chapters), "title": cur_title[:80], "html": "\n".join(cur_buf)})
        else:
            joined = "\n".join(txt for _, txt in entries)
            for ch in _split_plain_into_chapters(joined):
                chunk_lines = [ln for ln in joined[ch["start"]:ch["end"]].split("\n") if ln.strip()]
                chapters.append({"index": len(chapters), "title": ch["title"], "html": _lines_to_paragraphs_html(chunk_lines)})

        return {
            "title": doc_title or ("" if path.stem.startswith(".upload_") else path.stem),
            "author": doc_author,
            "coverBytes": None,
            "coverExt": "",
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": "utf-8",
            "renderMode": "flow",
            "unsupportedReason": "",
        }

    def _inspect_rtf(self, path: Path) -> dict[str, Any]:
        if path.stat().st_size > _MAX_DOC_BYTES:
            raise HTTPException(413, "RTF 文件超过 50 MB 限制")
        raw = path.read_bytes()
        if not raw.lstrip().startswith(b"{\\rtf"):
            return self._inspect_download_only(path, "rtf", "该文件不是标准 RTF 格式，请下载原文件打开。")
        plain = _decode_rtf_to_text(raw).strip()
        if not plain:
            return self._inspect_download_only(path, "rtf", "未从该 RTF 文件提取到可读文字内容，请下载原文件打开。")
        plain_chunks = _split_plain_into_chapters(plain)
        chapters = [
            {
                "index": i,
                "title": ch["title"],
                "html": _lines_to_paragraphs_html(plain[ch["start"]:ch["end"]].split("\n")),
            }
            for i, ch in enumerate(plain_chunks)
        ]
        return {
            "title": "" if path.stem.startswith(".upload_") else path.stem,
            "author": "",
            "coverBytes": None,
            "coverExt": "",
            "chapters": chapters,
            "chapterCount": len(chapters),
            "encoding": "utf-8",
            "renderMode": "flow",
            "unsupportedReason": "",
        }

    def _inspect_mobi(self, path: Path) -> dict[str, Any]:
        ext_l = path.suffix.lstrip(".").lower() or "mobi"
        if path.stat().st_size > _MAX_DOC_BYTES:
            raise HTTPException(413, "MOBI/AZW3 文件超过 50 MB 限制")
        raw = path.read_bytes()
        try:
            if len(raw) < 96:
                raise ValueError("文件头不完整")
            num_records = struct.unpack(">H", raw[76:78])[0]
            if num_records < 2 or 78 + num_records * 8 > len(raw):
                raise ValueError("PalmDB 记录表无效")
            offsets: list[int] = [struct.unpack(">I", raw[78 + i * 8:82 + i * 8])[0] for i in range(num_records)]
            rec0_end = offsets[1] if num_records > 1 else len(raw)
            rec0 = raw[offsets[0]:rec0_end]
            if len(rec0) < 32:
                raise ValueError("Record 0 过短")

            compression = struct.unpack(">H", rec0[0:2])[0]
            text_record_count = struct.unpack(">H", rec0[8:10])[0]
            encryption = struct.unpack(">H", rec0[12:14])[0]

            if encryption != 0:
                return self._inspect_download_only(
                    path, ext_l,
                    f"该 .{ext_l.upper()} 文件受 DRM 加密保护，浏览器暂无法直接排版，请下载原文件在对应阅读设备中打开。",
                )
            if compression not in (1, 2):
                return self._inspect_download_only(
                    path, ext_l,
                    f"该 .{ext_l.upper()} 采用 HuffCDIC 特殊压缩方式，已为您收录至书库，请点击下载原文件阅读。",
                )

            mobi_title = ""
            mobi_author = ""
            text_encoding = 65001
            extra_flags = 0
            first_img_idx = 0xFFFFFFFF
            cover_rel_offset = None

            if rec0[16:20] == b"MOBI" and len(rec0) >= 132:
                mobi_hdr_len = struct.unpack(">I", rec0[20:24])[0]
                text_encoding = struct.unpack(">I", rec0[28:32])[0]
                if len(rec0) >= 92:
                    full_name_off = struct.unpack(">I", rec0[84:88])[0]
                    full_name_len = struct.unpack(">I", rec0[88:92])[0]
                    if full_name_off + full_name_len <= len(rec0):
                        mobi_title = rec0[full_name_off:full_name_off + full_name_len].decode("utf-8", errors="ignore").strip("\x00 \t\r\n")
                if len(rec0) >= 112:
                    first_img_idx = struct.unpack(">I", rec0[108:112])[0]
                if len(rec0) >= 132:
                    exth_flag = struct.unpack(">I", rec0[128:132])[0]
                    if mobi_hdr_len >= 228 and len(rec0) >= 244:
                        extra_flags = struct.unpack(">H", rec0[242:244])[0]
                    if exth_flag & 0x40:
                        exth_off = 16 + mobi_hdr_len
                        if exth_off + 12 <= len(rec0) and rec0[exth_off:exth_off + 4] == b"EXTH":
                            exth_cnt = struct.unpack(">I", rec0[exth_off + 8:exth_off + 12])[0]
                            pos = exth_off + 12
                            for _ in range(min(exth_cnt, 128)):
                                if pos + 8 > len(rec0):
                                    break
                                r_type, r_len = struct.unpack(">II", rec0[pos:pos + 8])
                                if r_len < 8 or pos + r_len > len(rec0):
                                    break
                                payload = rec0[pos + 8:pos + r_len]
                                if r_type == 100 and not mobi_author:
                                    mobi_author = payload.decode("utf-8", errors="ignore").strip("\x00 ")[:120]
                                elif r_type == 503 and payload.strip():
                                    mobi_title = payload.decode("utf-8", errors="ignore").strip("\x00 ")[:200]
                                elif r_type == 201 and len(payload) >= 4:
                                    cover_rel_offset = struct.unpack(">I", payload[:4])[0]
                                pos += r_len

            # Extract cover record if available
            cover_bytes: Optional[bytes] = None
            cover_ext = ""
            if cover_rel_offset is not None and first_img_idx < num_records:
                c_idx = first_img_idx + cover_rel_offset
                if 0 < c_idx < num_records:
                    c_end = offsets[c_idx + 1] if c_idx + 1 < num_records else len(raw)
                    c_raw = raw[offsets[c_idx]:c_end]
                    ce = _detect_image_ext(c_raw)
                    if ce and len(c_raw) <= 3 * 1024 * 1024:
                        cover_bytes = c_raw
                        cover_ext = ce

            max_rec = min(num_records - 1, text_record_count)
            decompressed_parts: list[bytes] = []
            for r_idx in range(1, max_rec + 1):
                r_start = offsets[r_idx]
                r_end = offsets[r_idx + 1] if r_idx + 1 < num_records else len(raw)
                chunk = raw[r_start:r_end]
                if not chunk:
                    continue
                chunk = _strip_mobi_trailing(chunk, extra_flags)
                if compression == 2:
                    chunk = _palmdoc_decompress(chunk)
                decompressed_parts.append(chunk)
            text_bytes = b"".join(decompressed_parts)
            if not text_bytes.strip():
                raise ValueError("正文记录为空")

            if text_encoding == 65001:
                enc = "utf-8"
            elif text_encoding == 1252:
                enc = "cp1252"
            else:
                enc = _detect_txt_encoding(text_bytes[:65536])
            decoded_html = text_bytes.decode(enc, errors="replace")

            if "<" in decoded_html and (">" in decoded_html):
                chapters = _split_html_by_headings_or_size(decoded_html, default_title=mobi_title or "正文")
                if not chapters:
                    clean, heading = _sanitize_html_fragment(decoded_html)
                    if clean:
                        chapters = [{"index": 0, "title": heading or mobi_title or "正文", "html": clean}]
            else:
                chapters = [
                    {
                        "index": i,
                        "title": ch["title"],
                        "html": _lines_to_paragraphs_html(decoded_html[ch["start"]:ch["end"]].split("\n")),
                    }
                    for i, ch in enumerate(_split_plain_into_chapters(decoded_html))
                ]

            if not chapters:
                raise ValueError("未能切分出有效章节")

            return {
                "title": mobi_title or ("" if path.stem.startswith(".upload_") else path.stem),
                "author": mobi_author,
                "coverBytes": cover_bytes,
                "coverExt": cover_ext,
                "chapters": chapters,
                "chapterCount": len(chapters),
                "encoding": enc,
                "renderMode": "flow",
                "unsupportedReason": "",
            }
        except HTTPException:
            raise
        except Exception:
            return self._inspect_download_only(
                path, ext_l,
                f"该 .{ext_l.upper()} 内部编码结构较特殊，已为您安全收录至书库，请点击下载原文件阅读。",
            )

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

    def get_render_info(self, book_id: str, path: Path, ext: str) -> dict[str, Any]:
        info = self._get_or_load_index(book_id, path, ext)
        return {
            "toc": [{"index": c["index"], "title": c["title"]} for c in info.get("chapters") or []],
            "renderMode": info.get("renderMode") or "flow",
            "unsupportedReason": info.get("unsupportedReason") or "",
        }

    def get_toc(self, book_id: str, path: Path, ext: str) -> list[dict[str, Any]]:
        info = self._get_or_load_index(book_id, path, ext)
        return [{"index": c["index"], "title": c["title"]} for c in info["chapters"]]

    @staticmethod
    def _build_txt_chapter_html(entry: dict[str, Any], full_text: str) -> str:
        chunk = full_text[entry["start"]:entry["end"]].strip()
        lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
        body_lines = lines[1:] if (lines and lines[0] == entry["title"]) else lines
        paras = [f"<p>{html.escape(ln)}</p>" for ln in body_lines]
        return "\n".join(paras) or "<p>（本章无文字内容）</p>"

    @staticmethod
    def _chapter_payload(idx: int, total: int, title: str, html_body: str) -> dict[str, Any]:
        return {
            "ok": True,
            "index": idx,
            "total": total,
            "title": title,
            "html": html_body or "<p>（本章无文字内容）</p>",
            "prev": idx - 1 if idx > 0 else None,
            "next": idx + 1 if idx + 1 < total else None,
        }

    def get_chapter(self, book_id: str, path: Path, ext: str, chapter_idx: int) -> dict[str, Any]:
        ext_l = ext.lower()
        info = self._get_or_load_index(book_id, path, ext_l)
        if info.get("renderMode") == "download":
            raise HTTPException(400, info.get("unsupportedReason") or "该格式暂不支持章节排版，请下载原文件阅读")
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
            return self._chapter_payload(chapter_idx, total, ch_title, clean_html)

        if ext_l == "txt":
            full_text = info.get("_txtContent")
            if full_text is None:
                full_text = path.read_bytes().decode(info.get("encoding") or "utf-8", errors="replace")
                full_text = full_text.replace("\r\n", "\n").replace("\r", "\n")
            return self._chapter_payload(chapter_idx, total, entry["title"], self._build_txt_chapter_html(entry, full_text))

        if "html" in entry:
            return self._chapter_payload(chapter_idx, total, entry["title"], entry["html"])

        raise HTTPException(400, f"格式 .{ext_l} 不支持按章流式接口")

    def build_offline_bundle_zip(self, book_id: str, path: Path, ext: str) -> Path:
        """Pack all sanitized flow chapters and referenced EPUB images into a single ZIP."""
        ext_l = ext.lower()
        info = self._get_or_load_index(book_id, path, ext_l)
        if info.get("renderMode") != "flow":
            raise HTTPException(400, info.get("unsupportedReason") or "该格式不支持流式离线包，请直接下载原文件")
        chapters = info.get("chapters") or []
        total = len(chapters)
        if total == 0:
            raise HTTPException(404, "书籍没有可离线章节")

        fd, tmp_name = tempfile.mkstemp(prefix="zweb-offline-", suffix=".zip")
        os_fd_closed = False
        try:
            import os
            os.close(fd)
            os_fd_closed = True
        except OSError:
            pass
        tmp_path = Path(tmp_name)

        try:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as out_zf:
                if ext_l == "epub":
                    asset_members: list[str] = []
                    asset_seen: set[str] = set()
                    with _open_safe_epub(path) as src_zf:
                        for idx, entry in enumerate(chapters):
                            raw_html = _read_zip_member_limited(src_zf, entry["href"]).decode("utf-8", errors="replace")
                            sanitizer = _ChapterHtmlSanitizer(book_id, posixpath.dirname(entry["href"]))
                            sanitizer.feed(raw_html)
                            sanitizer.close()
                            clean_html, detected_heading = sanitizer.result_html()
                            ch_title = entry["title"]
                            if ch_title.startswith("第 ") and ch_title.endswith(" 节") and detected_heading:
                                ch_title = detected_heading
                            payload = self._chapter_payload(idx, total, ch_title, clean_html)
                            out_zf.writestr(f"chapters/ch_{idx}.json", json.dumps(payload, ensure_ascii=False))
                            for rel in sanitizer.referenced_assets:
                                if rel not in asset_seen:
                                    asset_seen.add(rel)
                                    asset_members.append(rel)

                        manifest_entries: dict[str, dict[str, str]] = {}
                        collected_assets: list[tuple[str, bytes]] = []
                        for rel in asset_members:
                            try:
                                safe_member = _safe_zip_member(rel)
                                mime, _ = mimetypes.guess_type(safe_member)
                                mime = (mime or "application/octet-stream").lower()
                                if mime not in _SAFE_IMAGE_MIMES:
                                    continue
                                data = _read_zip_member_limited(src_zf, safe_member, 5 * 1024 * 1024)
                            except HTTPException:
                                continue
                            zip_name = f"assets/{len(collected_assets)}.bin"
                            manifest_entries[zip_name] = {
                                "relPath": urllib.parse.quote(rel, safe="/"),
                                "mime": mime,
                            }
                            collected_assets.append((zip_name, data))

                    # Write assets_manifest.json BEFORE assets/*.bin so streaming readers unpack in one pass
                    out_zf.writestr("assets_manifest.json", json.dumps(manifest_entries, ensure_ascii=False))
                    for zip_name, data in collected_assets:
                        out_zf.writestr(zip_name, data)

                elif ext_l == "txt":
                    full_text = info.get("_txtContent")
                    if full_text is None:
                        full_text = path.read_bytes().decode(info.get("encoding") or "utf-8", errors="replace")
                        full_text = full_text.replace("\r\n", "\n").replace("\r", "\n")
                    for idx, entry in enumerate(chapters):
                        payload = self._chapter_payload(idx, total, entry["title"], self._build_txt_chapter_html(entry, full_text))
                        out_zf.writestr(f"chapters/ch_{idx}.json", json.dumps(payload, ensure_ascii=False))
                    out_zf.writestr("assets_manifest.json", "{}")

                else:
                    if not all("html" in entry for entry in chapters):
                        raise HTTPException(400, f"格式 .{ext_l} 不支持按章流式打包")
                    for idx, entry in enumerate(chapters):
                        payload = self._chapter_payload(idx, total, entry["title"], entry["html"])
                        out_zf.writestr(f"chapters/ch_{idx}.json", json.dumps(payload, ensure_ascii=False))
                    out_zf.writestr("assets_manifest.json", "{}")
            return tmp_path
        except BaseException:
            if not os_fd_closed:
                try:
                    import os
                    os.close(fd)
                except OSError:
                    pass
            _safe_unlink(tmp_path)
            raise

    def search_book(
        self, book_id: str, path: Path, ext: str, query: str, *, limit: int = 60
    ) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            return {"query": "", "total": 0, "truncated": False, "results": []}
        if len(q) > 80:
            raise HTTPException(400, "搜索关键词过长（最多 80 字）")
        ext_l = ext.lower()
        if ext_l not in _FLOW_EXTS:
            return {"query": q, "total": 0, "truncated": False, "results": []}

        info = self._get_or_load_index(book_id, path, ext_l)
        if info.get("renderMode") != "flow":
            return {"query": q, "total": 0, "truncated": False, "results": []}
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
        else:
            tag_re = re.compile(r"<[^>]+>", re.IGNORECASE | re.DOTALL)
            for entry in chapters[:2000]:
                if len(results) >= cap:
                    truncated = True
                    break
                raw_html = str(entry.get("html") or "")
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
