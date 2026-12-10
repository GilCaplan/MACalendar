"""One handler per file format: `open_document(fmt, data)` -> an object with
`segments` (marked strings) and `rebuild(translations, tgt) -> bytes`."""
from __future__ import annotations


def open_document(fmt: str, data: bytes):
    if fmt == "docx":
        from assistant.features.translate.formats.docx import DocxDoc
        return DocxDoc(data)
    if fmt == "txt":
        from assistant.features.translate.formats.text import TextDoc
        return TextDoc(data)
    raise ValueError(f"no handler for {fmt!r} yet")
