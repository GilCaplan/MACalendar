"""PDF (with a text layer): every block of text re-written in the other language
in the SAME box, everything else on the page — pictures, lines, colours,
backgrounds — left exactly as it was.

`pdf_read.py` reads it and keeps a record of each page (`Page`), `pdf_remove.py`
takes the translated text off, `pdf_draw.py` sets the translation in its place.

Gil, 2026-12-10: keep each block where it is; Hebrew runs right to left in it.

Libraries are permissive on purpose (Gil, 2026-12-10: no AGPL, so no PyMuPDF):
pypdfium2 Apache/BSD, pikepdf MPL-2.0, fpdf2 LGPL-3.0, uharfbuzz Apache-2.0.

Known limits, each REPORTED by `verify` rather than hidden: a page of which no
text can be read, rotated text (left untranslated), and a block whose
translation does not fit even at 60%.
"""
from __future__ import annotations

import io
from collections import Counter

from assistant.features.translate import languages, markup
from assistant.features.translate.formats import Document, pdf_read
from assistant.features.translate.formats import scan as scans
from assistant.features.translate.formats.pdf_draw import Drawing
from assistant.features.translate.formats.pdf_read import PDFIUM_LOCK, Block, Char, Page
from assistant.features.translate.formats.pdf_remove import remove
from assistant.features.translate.style import ORIGINAL, Style


class PdfDoc(Document):
    def __init__(self, data: bytes, among: tuple[str, ...] = (), reading=None):
        self.notes: list[str] = []
        self.data, shots = pdf_read.read_scans(data, among or languages.DEFAULT, reading, self.notes)
        self.blocks: list[Block] = []
        self.segments: list[str] = []
        self.follow: list[Block] = []                  # untranslated, but moved with the text
        self.heights: dict[str, list[float]] = {}      # font -> how tall its letters look, per page
        with PDFIUM_LOCK:
            doc = pdf_read.opened(self.data)
            self.pages = [Page(shots.get(i)) for i in range(len(doc))]
            read = [scans.chars(pg.scan, Char) if pg.scan else pdf_read.read_chars(doc[i]) for i, pg in enumerate(self.pages)]
            stored = [[] if pg.scan else r for pg, r in zip(self.pages, read)]
            liars = pdf_read.lying_digits(stored)
            fixed = sum(pdf_read.read_digits(doc[i], r, liars) for i, r in enumerate(stored))
            drawn = [pdf_read.group_lines(chars) if any(chars) else [] for chars in read]
            pdf_read.turn_brackets(drawn)
            for i, (pg, chars) in enumerate(zip(self.pages, read)):
                if not any(chars):
                    if pg.scan:
                        self.notes.append(f"page {i + 1}: no text could be read on this scan")
                    elif not any(n.startswith(f"page {i + 1}:") for n in self.notes):
                        self.notes.append(f"page {i + 1}: no text layer, left as it is")
                    continue
                # (a scan's letters each carry their word's box, and its size was read from their height)
                for font, h in pdf_read._seen_height(stored[i]).items():
                    self.heights.setdefault(font, []).append(h)
                for mine, found in zip((self.blocks, self.segments, self.follow), pdf_read.read_page(pg, doc[i], i, chars, drawn[i])):
                    mine += found
            doc.close()
        if liars:
            self.notes.append(f"the numbers stored in this PDF differ from the ones it shows; {fixed} digit(s) "
                              "were read from the page instead, so check its numbers")

    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL,
                src: str | None = None) -> bytes:
        import pikepdf
        src = src or languages.source_of(self.segments, tgt)
        pdf = pikepdf.open(io.BytesIO(self.data))
        by_page: dict[int, list[tuple[Block, str]]] = {}
        for bk, seg, t in zip(self.blocks, self.segments, translations):
            if src != tgt and t == seg and languages.surely(markup.plain(seg), tgt, (src, tgt)):
                continue                                # in the target language already: not touched at all
            by_page.setdefault(bk.page, []).append((bk, t))
        for bk in self.follow:
            by_page.setdefault(bk.page, []).append((bk, markup.escape(pdf_read._text(bk.lines[0]))))
        lost = remove(self, pdf, {no: [bk for bk, _ in items] for no, items in by_page.items()}, style.signatures == "remove")
        Drawing(self, src, tgt, style).lay(pdf, by_page, lost)
        buf = io.BytesIO()
        pdf.save(buf)
        return buf.getvalue()

    def verify(self, data: bytes, tgt: str) -> list[str]:
        """Read the written PDF back: same page count, every block fitted (what the
        original left behind is looked for before the translation is drawn, by `remove`)."""
        out = list(self.notes)
        with PDFIUM_LOCK:
            res = pdf_read.opened(data)
            if len(res) != len(self.pages):
                out.append(f"page count {len(self.pages)} -> {len(res)}")
            res.close()
        unfit = Counter(bk.page for bk in self.blocks if hasattr(bk, "fit") and not bk.fit[1])
        return out + [f"page {no + 1}: {n} block(s) did not fit and were drawn smaller or on one line"
                      for no, n in sorted(unfit.items())]
