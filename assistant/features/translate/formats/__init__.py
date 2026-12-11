"""One handler per file format: `open_document(fmt, data)` -> an object with
`segments` (marked strings) and `rebuild(translations, tgt) -> bytes`."""
from __future__ import annotations


def open_document(fmt: str, data: bytes, among: tuple[str, ...] = (), reading=None):
    """`among`: the languages it may be in, for pages that must be read from a
    picture; `reading(page, of)` is told as those go by."""
    if fmt == "docx":
        from assistant.features.translate.formats.docx import DocxDoc
        return DocxDoc(data)
    if fmt == "pptx":
        from assistant.features.translate.formats.pptx import PptxDoc
        return PptxDoc(data)
    if fmt == "xlsx":
        from assistant.features.translate.formats.xlsx import XlsxDoc
        return XlsxDoc(data)
    if fmt == "pdf":
        from assistant.features.translate.formats.pdf import PdfDoc
        return PdfDoc(data, among, reading)
    if fmt == "txt":
        from assistant.features.translate.formats.text import TextDoc
        return TextDoc(data)
    raise ValueError(f"no handler for {fmt!r} yet")
