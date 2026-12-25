"""One handler per file format: `open_document(fmt, data)` -> an object with
`segments` (marked strings) and `rebuild(translations, tgt) -> bytes`."""
from __future__ import annotations


class Document:
    """What the chain asks of a file type, beside `segments` and `rebuild`."""
    eye = None                         # shown a piece of a page, says if it is a signature
    places: dict[int, str] = {}        # segment -> where the user put it: "L", "C", "R"
    flows = False                      # does its text run onto the next page as it grows?

    def verify(self, data: bytes, tgt: str) -> list[str]:
        """What a second look at the finished file found."""
        return []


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
