"""Which format is this file, and which language is it in? Both deterministic.

The FORMAT is read from the bytes, never the name: a .docx renamed .pdf is
still a Word file, and an Office file is a zip whose `[Content_Types].xml`
says which one it is. Which LANGUAGE it is in: `languages.identify`.
"""
from __future__ import annotations

import io
import re
import zipfile

from assistant.features.translate import languages

HIGH_CONTROL = re.compile(r"[\x80-\x9f]")

OFFICE = {
    "wordprocessingml.document.main": "docx",
    "wordprocessingml.template.main": "docx",
    "ms-word.document.macroEnabled.main": "docx",
    "ms-word.template.macroEnabledTemplate.main": "docx",
    "presentationml.presentation.main": "pptx",
    "presentationml.slideshow.main": "pptx",
    "presentationml.template.main": "pptx",
    "ms-powerpoint.presentation.macroEnabled.main": "pptx",
    "spreadsheetml.sheet.main": "xlsx",
    "spreadsheetml.template.main": "xlsx",
    "ms-excel.sheet.macroEnabled.main": "xlsx",
}
OLE_STREAMS = (("WordDocument", "doc"), ("Workbook", "xls"), ("Book", "xls"),
               ("PowerPoint Document", "ppt"))
OPENDOC = {
    b"application/vnd.oasis.opendocument.text": "odt",
    b"application/vnd.oasis.opendocument.presentation": "odp",
    b"application/vnd.oasis.opendocument.spreadsheet": "ods",
}


def detect_format(data: bytes) -> str:
    """'pdf' | 'docx' | 'pptx' | 'xlsx' | 'odt' | 'odp' | 'ods' | 'doc' | 'rtf'
    | 'html' | 'srt' | 'txt' | a picture ('png', 'jpg', 'heic', ...) | 'unknown'."""
    from assistant.features.translate.formats.image import detect as picture
    head = data[:8]
    if pic := picture(data):
        return pic
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK"):
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            return "unknown"
        names = set(z.namelist())
        if "mimetype" in names:
            return OPENDOC.get(z.read("mimetype").strip(), "unknown")
        if "[Content_Types].xml" in names:
            ct = z.read("[Content_Types].xml").decode("utf-8", "replace")
            for key, fmt in OFFICE.items():
                if key in ct:
                    return fmt
        return "unknown"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        # legacy OLE: which program wrote it is in its stream names (UTF-16 in
        # the directory); calling every one "doc" made .xls and .ppt fail (QA C18)
        for name, fmt in OLE_STREAMS:
            if name.encode("utf-16-le") in data:
                return fmt
        return "doc"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    text = decode_text(data[:4096], partial=len(data) > 4096)
    if text is None or re.search(r"[\x00-\x08\x0e-\x1f]", text):
        return "unknown"            # control bytes: a binary file that happens to decode
    t = text.lstrip("\ufeff").lstrip().lower()
    if t.startswith(("<!doctype html", "<html")):
        return "html"
    if re.match(r"\d+\s*\n\d\d:\d\d:\d\d,\d{3} --> ", t):
        return "srt"
    return "txt"


def decode_text(data: bytes, partial: bool = False) -> str | None:
    """Plain text in the encodings it really comes in: UTF-8 (with or without
    BOM), UTF-16 with a BOM, then the older code pages of the languages we know,
    each believed only when it yields that language's letters (QA C19: an old
    Israeli file was refused or crashed). None when it is none of them.
    `partial`: a multi-byte character may be cut at the end."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        if partial and e.start >= len(data) - 3:
            return data[:e.start].decode("utf-8-sig", errors="strict")
    best: tuple[float, str] | None = None
    for lang in languages.registry().values():
        for enc in lang.encodings:
            try:
                text = data.decode(enc)
            except UnicodeDecodeError:
                continue
            # every code page turns every byte into SOME letter: the right one
            # gives letters of one alphabet, the wrong one a mixture
            high = [c for c in text if ord(c) > 127 and c.isalpha()]
            own = sum(lang.script.has(c) for c in high) / len(high) if high else 0.0
            if own > 0.5 and (not HIGH_CONTROL.search(text)):
                words = re.findall(r"[^\W\d_]+", languages.apart(text.lower()))
                marks = sum(c.lower() in lang.marks for c in high) / len(high)
                score = own + 0.15 * marks + sum(w in lang.common for w in words) / max(len(words), 1) \
                    - sum(a.isascii() != b.isascii() for a, b in re.findall(r"([^\W\d_])([^\W\d_])", text)) \
                    / max(len(text), 1) - (0.2 if lang.script.id == "latin" else 0.0)
                if best is None or score > best[0]:
                    best = (score, text)
    return best[1] if best else None
