"""Which format is this file, and which language is it in? Both deterministic.

The FORMAT is read from the bytes, never the name: a .docx renamed .pdf is
still a Word file, and an Office file is a zip whose `[Content_Types].xml`
says which one it is. The LANGUAGE is read from the alphabet — Hebrew letters
against Latin ones — which is all the two directions this tab serves need.
"""
from __future__ import annotations

import io
import re
import zipfile

HEBREW = re.compile(r"[\u0590-\u05FF\uFB1D-\uFB4F]")
LATIN = re.compile(r"[A-Za-z\u00C0-\u024F]")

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
    | 'html' | 'srt' | 'txt' | 'unknown'."""
    head = data[:8]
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
    """Plain text in the encodings Hebrew and English files really come in:
    UTF-8 (with or without BOM), UTF-16 with a BOM, and Windows-1255, the
    Hebrew code page older Israeli files use (QA C19: both were refused or
    crashed). None when it is none of them. `partial`: a multi-byte character
    may be cut at the end."""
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
    try:
        text = data.decode("cp1255")
    except UnicodeDecodeError:
        return None
    return text if HEBREW.search(text) else None


def detect_language(text: str) -> str | None:
    """'he' or 'en' by which alphabet dominates; None with no letters at all."""
    h, l = len(HEBREW.findall(text)), len(LATIN.findall(text))
    if h + l == 0:
        return None
    return "he" if h >= l else "en"


def is_target_script(text: str, lang: str, share: float = 0.6) -> bool:
    """Are the LETTERS mostly the target's? Names and acronyms stay Latin inside
    Hebrew prose, so the bar is a share, not all. No letters at all passes."""
    h, l = len(HEBREW.findall(text)), len(LATIN.findall(text))
    if h + l == 0:
        return True
    return (h if lang == "he" else l) / (h + l) >= share
