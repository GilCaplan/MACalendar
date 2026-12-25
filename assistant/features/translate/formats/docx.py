"""Word (.docx): every paragraph out as a marked segment, every translation back
into the same paragraph, the rest of the file untouched byte for byte.

Worked on the package's XML directly (lxml), not through a document model, so
nothing the model does not understand is lost: only the parts holding text are
rewritten, every other zip entry is copied as it was.

A paragraph becomes ONE segment:
  * runs of plain text are grouped by their formatting (`w:rPr`); the group
    holding the most characters is the BASE and needs no mark, every other
    group occurrence becomes a span <n>…</n> whose formatting is remembered;
  * a hyperlink holding only text becomes a span too, its link kept;
  * so does a field whose shown text has words (a link, a cross-reference);
  * anything else — a picture, a tab, a break, a footnote reference, a page
    number's field, a bookmark — is an ATOM <xN/>, moved back as is.

Direction (Hebrew is complex script in Word's model, which is where the traps are):
  * to Hebrew: `w:bidi` on the paragraph, `w:rtl` on each run, and the
    complex-script twins of the run's look — bold is `w:bCs`, italic `w:iCs`,
    size `w:szCs`, font `w:rFonts/@w:cs` — because Word draws Hebrew with
    THOSE and ignores `w:b`; a bold English word translated to Hebrew without
    `w:bCs` comes out not bold.
  * to English: the reverse; `w:bidi`/`w:rtl` removed, `w:b` etc. added where
    only the complex-script twin was set.
  Alignment is not swapped: Word reads `left`/`right` of a bidi paragraph as
  start/end, so a paragraph that started on its reading edge still does.
  Tables keep their column order (Gil, 2026-12-10: keep location, text RTL).
"""
from __future__ import annotations

import copy
import io
import itertools
import re
import zipfile

from lxml import etree

from assistant.features.translate import languages
from assistant.features.translate.formats import Document, charts
from assistant.features.translate.formats import look as looks
from assistant.features.translate.formats.runs import WORDY, flatten, look_key, place, unflatten, write_zip
from assistant.features.translate.style import ORIGINAL, Style

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
TEXT_PARTS = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")
# Elements that WRAP runs of text and carry meaning of their own: a link, a
# tracked insertion, a smart tag, a content control. Their text is translated
# and the wrapper kept around it (QA C14: tracked insertions, smart tags and
# content controls stayed untranslated as atoms).
WRAPPERS = {"hyperlink": None, "ins": None, "smartTag": None, "fldSimple": None, "sdt": "sdtContent"}


def w(tag: str) -> str:
    return f"{{{W}}}{tag}"


# Schema order of pPr / rPr children: Word refuses a file whose order is wrong.
PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl",
             "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens",
             "kinsoku", "wordWrap", "overflowPunct", "topLinePunct", "autoSpaceDE",
             "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind",
             "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection",
             "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
             "sectPr", "pPrChange"]
RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike",
             "dstrike", "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid",
             "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs",
             "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
             "em", "lang", "eastAsianLayout", "specVanish", "oMath"]


def _get_or_make(parent, name, order):
    found = parent.find(w(name))
    return found if found is not None else place(parent, etree.Element(w(name)), order)


def _is_text_run(r) -> bool:
    return etree.QName(r).localname == "r" and r.find(w("t")) is not None and all(
        etree.QName(c).localname in ("rPr", "t") for c in r)


def _run_text(r) -> str:
    return "".join(t.text or "" for t in r.iter(w("t")))


def _loosen(box) -> None:
    """One thing per run: "text, tab, text" in one run was carried back whole,
    in the source language. Word's note of where a page last ended goes."""
    for r in box.findall(w("r")):
        rpr, inside = r.find(w("rPr")), []
        for c in r:
            name = etree.QName(c).localname
            if name in ("rPr", "lastRenderedPageBreak", "softHyphen"):
                continue
            if name == "noBreakHyphen":
                c = etree.Element(w("t"))
                c.text = "\u2011"
            inside.append(c)
        if not any(etree.QName(c).localname == "t" for c in inside):
            continue
        for group, same in itertools.groupby(inside, lambda c: etree.QName(c).localname == "t"):
            for some in ([list(same)] if group else [[c] for c in same]):
                one = etree.Element(w("r"))
                if rpr is not None:
                    one.append(copy.deepcopy(rpr))
                one.extend(some)
                r.addprevious(one)
        box.remove(r)


def _mark(el) -> str:
    """"begin", "separate" or "end" when the element is one of a field's marks."""
    fc = el.find(w("fldChar"))
    return fc.get(w("fldCharType")) if fc is not None else ""


def _field(els: list) -> tuple[int, int]:
    """Of a field starting at els[0]: where its shown text starts, and its end (0: in a later paragraph)."""
    depth = shown = 0
    for i, el in enumerate(els):
        kind = _mark(el)
        depth += (kind == "begin") - (kind == "end")
        if kind == "separate" and depth == 1:
            shown = i + 1
        if not depth:
            return shown, i
    return shown, 0


class DocxDoc(Document):
    flows = True
    """`segments` (marked strings) in; `rebuild(translations, tgt)` -> bytes."""

    def __init__(self, data: bytes):
        self.data = data
        self.zin = zipfile.ZipFile(io.BytesIO(data))
        self.parts: dict[str, object] = {}
        self.paras: list = []                       # (w:p, Flat)
        self.segments: list[str] = []
        for name in self.zin.namelist():
            if TEXT_PARTS.match(name):
                root = etree.fromstring(self.zin.read(name))
                self.parts[name] = root
                for p in root.iter(w("p")):
                    self._take(p)
        self.charts = charts.Words(self.zin, "word/")    # a chart's titles and labels, after the text
        self.segments += self.charts.segments

    # ---------------------------------------------------------------- extract

    def _take(self, p) -> None:
        """A paragraph, or a wrapper inside one that holds more than text (a
        line of a table of contents: a link with a tab and a page field in it)."""
        items = []           # ("text", str, rPr) | ("link", str, holder, rPr) | ("atom", [els])
        _loosen(p)
        els = [c for c in p if etree.QName(c).localname not in ("pPr", "proofErr")]
        for c in p.findall(w("proofErr")):
            p.remove(c)
        i = 0
        while i < len(els):
            child, name = els[i], etree.QName(els[i]).localname
            i += 1
            if _mark(child) == "begin":
                shown, end = _field(els[i - 1:])
                shown, end = i - 1 + (shown or 1), i - 1 + end
                inner = els[shown:end]
                worded = WORDY.search("".join("".join(e.itertext(w("t"))) for e in inner))
                if end < i or worded and not all(map(_is_text_run, inner)):
                    items.append(("atom", els[i - 1:shown]))   # it ends in a later paragraph, or holds a tab too:
                    i = shown                                  # only its code is passed over
                    continue
                if worded:
                    items.append(("link", "".join(map(_run_text, inner)), (els[i - 1:shown], els[end:end + 1]),
                                  inner[0].find(w("rPr"))))
                else:
                    items.append(("atom", els[i - 1:end + 1]))
                i = end + 1
                continue
            if _is_text_run(child):
                items.append(("text", _run_text(child), child.find(w("rPr"))))
                continue
            if name in WRAPPERS:
                inner = child.find(w(WRAPPERS[name])) if WRAPPERS[name] else child
                if inner is not None:
                    _loosen(inner)
                    runs = [r for r in inner if etree.QName(r).localname not in ("smartTagPr", "proofErr")]
                    if runs and all(map(_is_text_run, runs)):
                        items.append(("link", "".join(map(_run_text, runs)), child, runs[0].find(w("rPr"))))
                        continue
                    self._take(inner)
            items.append(("atom", [child]))
        flat = flatten(items)
        if flat is None:
            return                       # nothing to translate: leave it exactly as it is
        self.paras.append((p, flat))
        self.segments.append(flat.marked)

    # ---------------------------------------------------------------- rebuild

    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL,
                src: str | None = None) -> bytes:
        assert len(translations) == len(self.paras) + len(self.charts.bits)
        src = src or languages.source_of(self.segments, tgt)
        self.charts.put(translations[len(self.paras):], languages.get(tgt))
        translations = translations[:len(self.paras)]
        for (p, flat), marked in zip(self.paras, translations):
            for child in list(p):
                if etree.QName(child).localname not in ("pPr", "smartTagPr"):
                    p.remove(child)
            for it in unflatten(flat, marked):
                if it[0] == "atom":
                    for el in it[1]:
                        p.append(el)
                elif it[0] == "link" and isinstance(it[2], tuple):         # a field: its code, its text, its end
                    p.extend([*it[2][0], self._run(it[1], it[3], tgt, src), *it[2][1]])
                elif it[0] == "link":
                    holder = copy.deepcopy(it[2])
                    inner_name = WRAPPERS.get(etree.QName(holder).localname)
                    inner = holder.find(w(inner_name)) if inner_name else holder
                    for c in list(inner):
                        if etree.QName(c).localname not in ("sdtPr", "sdtEndPr", "smartTagPr"):
                            inner.remove(c)
                    inner.append(self._run(it[1], it[3], tgt, src))
                    p.append(holder)
                else:
                    p.append(self._run(it[1], it[2], tgt, src))
            self._direction(p if p.tag == w("p") else next(p.iterancestors(w("p"))), tgt)
        looks.word(self.zin, self.parts, style, src, tgt, RPR_ORDER)
        return write_zip(self.zin, {**self.parts, **self.charts.parts})

    @staticmethod
    def _run(text: str, rpr, tgt: str, src: str):
        r = etree.Element(w("r"))
        rpr = copy.deepcopy(rpr) if rpr is not None else etree.Element(w("rPr"))
        _direct_run(rpr, tgt, src)
        if len(rpr):
            r.append(rpr)
        t = etree.SubElement(r, w("t"))
        t.text = text
        t.set(XML_SPACE, "preserve")
        return r

    @staticmethod
    def _direction(p, tgt: str) -> None:
        ppr = p.find(w("pPr"))
        if languages.get(tgt).rtl:
            if ppr is None:
                ppr = etree.Element(w("pPr"))
                p.insert(0, ppr)
            _get_or_make(ppr, "bidi", PPR_ORDER).attrib.pop(w("val"), None)
        else:
            # Explicitly OFF, not just removed: a Hebrew document's style often
            # carries w:bidi, and an English paragraph inheriting it put its full
            # stop at the wrong end (QA C10).
            if ppr is None:
                ppr = etree.Element(w("pPr"))
                p.insert(0, ppr)
            _get_or_make(ppr, "bidi", PPR_ORDER).set(w("val"), "0")


SLOT = {"latin": ("ascii", "hAnsi"), "cs": ("cs",), "ea": ("eastAsia",)}       # Word's rFonts, per alphabet
LANG = {"latin": "val", "cs": "bidi", "ea": "eastAsia"}                        # and its w:lang


def _direct_run(rpr, tgt: str, src: str) -> None:
    """Give a run the look its new language is drawn with (see module doc)."""
    lang = languages.get(tgt)
    slot = lang.script.slot
    for latin, cs in (("b", "bCs"), ("i", "iCs"), ("sz", "szCs")):
        have, want = (latin, cs) if slot == "cs" else (cs, latin)
        seen, twin = rpr.find(w(have)), rpr.find(w(want))
        if twin is not None and slot == "cs" and languages.get(src).script.slot != "cs":
            rpr.remove(twin)                   # never seen: the source's letters were drawn with the other
            twin = None
        if seen is not None and twin is None:
            el = copy.deepcopy(seen)
            el.tag = w(want)
            place(rpr, el, RPR_ORDER)
    fonts = rpr.find(w("rFonts"))
    if fonts is not None and fonts.get(w(SLOT[slot][0])) is None:
        was = next((fonts.get(w(at[0])) for s, at in SLOT.items() if s != slot and fonts.get(w(at[0]))), None)
        if was:
            for at in SLOT[slot]:
                fonts.set(w(at), was)
    if lang.rtl:
        _get_or_make(rpr, "rtl", RPR_ORDER).attrib.pop(w("val"), None)
    else:
        _get_or_make(rpr, "rtl", RPR_ORDER).set(w("val"), "0")     # a style's rtl, switched off
        cs = rpr.find(w("cs"))
        if cs is not None and slot != "cs":
            rpr.remove(cs)
    said = _get_or_make(rpr, "lang", RPR_ORDER) if slot != "latin" else rpr.find(w("lang"))
    if said is not None:
        if slot != "cs":
            said.attrib.pop(w("bidi"), None)
        said.set(w(LANG[slot]), lang.tag)


def char_looks(data: bytes) -> list[list[tuple[str, bytes]]]:
    """Per paragraph with text: each character with its look (rPr, minus the
    direction marks this module adds). The identity test's invariant: a
    round trip must give every character back the look it had."""
    z = zipfile.ZipFile(io.BytesIO(data))
    out = []
    for name in sorted(n for n in z.namelist() if TEXT_PARTS.match(n)):
        root = etree.fromstring(z.read(name))
        for p in root.iter(w("p")):
            row = []
            for r in p.iter(w("r")):
                rpr = r.find(w("rPr"))
                rpr = copy.deepcopy(rpr) if rpr is not None else None
                if rpr is not None:
                    for n in ("rtl", "bCs", "iCs", "szCs", "lang"):
                        el = rpr.find(w(n))
                        if el is not None:
                            rpr.remove(el)
                    f = rpr.find(w("rFonts"))
                    if f is not None:
                        f.attrib.pop(w("cs"), None)
                    if not len(rpr) and not rpr.attrib:
                        rpr = None
                k = look_key(rpr)
                for t in r.findall(w("t")):
                    row.extend((c, k) for c in (t.text or ""))
            if row:
                out.append(row)
    return out
