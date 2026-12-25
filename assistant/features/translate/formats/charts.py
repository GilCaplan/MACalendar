"""The words of a chart that are not rich text.

A chart's title and axis titles are DrawingML paragraphs (`a:p`), which the
slide reader already translates. Its category labels ("North", "South") and
series names ("This year") are not: they are plain cached VALUES (`c:v`
inside `c:strCache` / `c:strLit`), the copy of the cells the chart was drawn
from that Word, PowerPoint and LibreOffice draw it with. Read as nothing,
they stayed English under a translated title.

Only the cache is changed. The workbook embedded behind the chart keeps the
original cells, so editing the chart's data in Office later shows them; a
chart is drawn from its cache until then (`autoUpdate` is off by default).
"""
from __future__ import annotations

import re

from lxml import etree

C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PARTS = re.compile(r"(word|ppt|xl)/charts/chart\d+\.xml$")
DRAWN = re.compile(r"(word|xl)/(drawings/drawing|diagrams/(data|drawing))\d+\.xml$")
LETTER = re.compile(r"[^\W\d_]")


def labels(root) -> list:
    """Each cached text value with a letter in it, in document order: a
    category, a series name, a literal label. Numbers are left alone."""
    out = []
    for v in root.iter(f"{{{C}}}v"):
        holder = v.getparent()
        cache = holder.getparent() if holder is not None else None
        if holder is None or cache is None:
            continue
        kind = etree.QName(cache).localname
        if etree.QName(holder).localname == "pt" and kind in ("strCache", "strLit") \
                and LETTER.search(v.text or ""):
            out.append(v)
    return out


def titles(root) -> list:
    """The chart's own paragraphs with words (title, axis titles, a text box):
    for a host whose reader does not know DrawingML (Word)."""
    return [p for p in root.iter(f"{{{A}}}p")
            if LETTER.search("".join(t.text or "" for t in p.iter(f"{{{A}}}t")))]


def title_text(p) -> str:
    return "".join(t.text or "" for t in p.iter(f"{{{A}}}t"))


def put_title(p, text: str, lang, turn: bool = False) -> None:
    """The translation in the paragraph's first run, keeping its look; the
    other runs go (a title is short and seldom mixes styles). `turn`: it is
    set at a side (a text box), so the side follows the language."""
    runs = p.findall(f"{{{A}}}r")
    if not runs:
        return
    first = runs[0]
    for r in runs[1:]:
        p.remove(r)
    first.find(f"{{{A}}}t").text = text
    rpr = first.find(f"{{{A}}}rPr")
    if rpr is None:
        rpr = etree.Element(f"{{{A}}}rPr")
        first.insert(0, rpr)
    rpr.set("lang", lang.tag)
    if turn:
        ppr = p.find(f"{{{A}}}pPr")
        if ppr is None:
            ppr = etree.Element(f"{{{A}}}pPr")
            p.insert(0, ppr)
        ppr.set("rtl", str(int(lang.rtl)))
        if ppr.get("algn", "l") in "lr":
            ppr.set("algn", "r" if lang.rtl else "l")


class Words:
    """Every chart of a Word or Excel file: its titles and its cached labels,
    as segments, and put back; a sheet's text boxes and a SmartArt drawing's
    words with them. (PowerPoint's reader takes chart titles with
    its own paragraphs and only needs `labels`.)"""

    def __init__(self, zin, prefix: str):
        self.parts: dict[str, object] = {}
        self.bits: list = []                        # ("title", a:p) | ("label", c:v)
        for name in sorted(n for n in zin.namelist() if n.startswith(prefix) and (PARTS.match(n) or DRAWN.match(n))):
            root = etree.fromstring(zin.read(name))
            self.parts[name] = root
            self.bits += [("box" if DRAWN.match(name) else "title", p) for p in titles(root)]
            self.bits += [("label", v) for v in labels(root)]
        self.segments = [el.text if kind == "label" else title_text(el) for kind, el in self.bits]

    def put(self, translations: list[str], lang) -> None:
        from assistant.features.translate import markup
        for (kind, el), text in zip(self.bits, translations):
            if kind == "label":
                el.text = markup.plain(text)
            else:
                put_title(el, markup.plain(text), lang, kind == "box")
