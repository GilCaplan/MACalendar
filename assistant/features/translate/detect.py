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
    "presentationml.presentation.main": "pptx",
    "presentationml.slideshow.main": "pptx",
    "spreadsheetml.sheet.main": "xlsx",
}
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
        return "doc"            # legacy OLE: .doc/.ppt/.xls — LibreOffice sorts which
    if head.startswith(b"{\\rtf"):
        return "rtf"
    try:
        text = data[:4096].decode("utf-8")
    except UnicodeDecodeError:
        # a multi-byte character cut at the 4096 boundary is still text
        try:
            text = data[:4096].decode("utf-8", errors="strict" if len(data) <= 4096 else "ignore")
        except UnicodeDecodeError:
            return "unknown"
    if re.search(r"[\x00-\x08\x0e-\x1f]", text):
        return "unknown"            # control bytes: a binary file that happens to decode
    t = text.lstrip("\ufeff").lstrip().lower()
    if t.startswith(("<!doctype html", "<html")):
        return "html"
    if re.match(r"\d+\s*\n\d\d:\d\d:\d\d,\d{3} --> ", t):
        return "srt"
    return "txt"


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
