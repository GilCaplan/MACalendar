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
  * anything else — a picture, a tab, a break, a footnote reference, a whole
    field from begin to end, a bookmark — is an ATOM <xN/>, moved back as is.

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
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field

from lxml import etree

from assistant.features.translate import markup

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
TEXT_PARTS = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$")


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


def _place(parent, child, order):
    """Insert `child` into `parent` at its schema position."""
    name = etree.QName(child).localname
    rank = order.index(name) if name in order else len(order)
    for i, existing in enumerate(parent):
        en = etree.QName(existing).localname
        if (order.index(en) if en in order else len(order)) > rank:
            parent.insert(i, child)
            return child
    parent.append(child)
    return child


def _get_or_make(parent, name, order):
    found = parent.find(w(name))
    return found if found is not None else _place(parent, etree.Element(w(name)), order)


def _is_text_run(r) -> bool:
    return all(etree.QName(c).localname in ("rPr", "t") for c in r) and r.find(w("t")) is not None


def _run_text(r) -> str:
    return "".join(t.text or "" for t in r.findall(w("t")))


def _rpr_key(rpr) -> bytes:
    return b"" if rpr is None else etree.tostring(rpr, method="c14n")


@dataclass
class Para:
    p: object
    pieces: list = field(default_factory=list)     # template per span / atom
    base_rpr: object = None
    spans: dict = field(default_factory=dict)      # n -> ("run", rPr) | ("link", hyperlink, rPr)
    atoms: dict = field(default_factory=dict)      # n -> [elements]
    lead: str = ""
    trail: str = ""


class DocxDoc:
    """`segments` (marked strings) in; `rebuild(translations, tgt)` -> bytes."""

    def __init__(self, data: bytes):
        self.data = data
        self.zin = zipfile.ZipFile(io.BytesIO(data))
        self.parts: dict[str, object] = {}
        self.paras: list[Para] = []
        self.segments: list[str] = []
        for name in self.zin.namelist():
            if TEXT_PARTS.match(name):
                root = etree.fromstring(self.zin.read(name))
                self.parts[name] = root
                for p in root.iter(w("p")):
                    self._take(p)

    # ---------------------------------------------------------------- extract

    def _take(self, p) -> None:
        items = []           # ("text", str, rPr) | ("link", str, el, rPr) | ("atom", [els])
        field_depth, field_els = 0, []
        for child in list(p):
            name = etree.QName(child).localname
            if name == "pPr":
                continue
            if name in ("proofErr",):
                p.remove(child)
                continue
            if name == "r":
                fc = child.find(w("fldChar"))
                kind = fc.get(w("fldCharType")) if fc is not None else None
                if kind == "begin":
                    field_depth += 1
                if field_depth:
                    field_els.append(child)
                    if kind == "end":
                        field_depth -= 1
                        if not field_depth:
                            items.append(("atom", field_els))
                            field_els = []
                    continue
                if _is_text_run(child):
                    items.append(("text", _run_text(child), child.find(w("rPr"))))
                    continue
            elif field_depth:
                field_els.append(child)
                continue
            elif name == "hyperlink":
                runs = list(child)
                if runs and all(etree.QName(r).localname == "r" and _is_text_run(r) for r in runs):
                    items.append(("link", "".join(_run_text(r) for r in runs), child,
                                  runs[0].find(w("rPr"))))
                    continue
            items.append(("atom", [child]))
        if field_els:
            items.append(("atom", field_els))

        text = "".join(i[1] for i in items if i[0] in ("text", "link"))
        if not re.search(r"[^\W\d_]", text):
            return                       # nothing to translate: leave it exactly as it is

        # merge adjacent text runs of the same look
        merged = []
        for it in items:
            if it[0] == "text" and merged and merged[-1][0] == "text" \
                    and _rpr_key(merged[-1][2]) == _rpr_key(it[2]):
                merged[-1] = ("text", merged[-1][1] + it[1], merged[-1][2])
            else:
                merged.append(it)

        weight = Counter()
        for it in merged:
            if it[0] == "text":
                weight[_rpr_key(it[2])] += len(it[1])
        base_key = weight.most_common(1)[0][0] if weight else b""
        para = Para(p)
        para.base_rpr = next((it[2] for it in merged if it[0] == "text"
                              and _rpr_key(it[2]) == base_key), None)
        out, sn, an = [], 0, 0
        for it in merged:
            if it[0] == "text" and _rpr_key(it[2]) == base_key:
                out.append(markup.escape(it[1]))
            elif it[0] in ("text", "link"):
                sn += 1
                para.spans[sn] = ("run", it[2]) if it[0] == "text" else ("link", it[2], it[3])
                out.append(f"<{sn}>{markup.escape(it[1])}</{sn}>")
            else:
                an += 1
                para.atoms[an] = it[1]
                out.append(f"<x{an}/>")
        marked = "".join(out)
        # leading/trailing spaces stay where they are, outside the model
        core = marked.strip()
        para.lead = marked[: len(marked) - len(marked.lstrip())]
        para.trail = marked[len(marked.rstrip()):]
        self.paras.append(para)
        self.segments.append(core)

    # ---------------------------------------------------------------- rebuild

    def rebuild(self, translations: list[str], tgt: str) -> bytes:
        assert len(translations) == len(self.paras)
        for para, marked in zip(self.paras, translations):
            self._put(para, para.lead + marked + para.trail, tgt)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zout:
            for info in self.zin.infolist():
                if info.filename in self.parts:
                    body = etree.tostring(self.parts[info.filename], xml_declaration=True,
                                          encoding="UTF-8", standalone=True)
                else:
                    body = self.zin.read(info.filename)
                zout.writestr(info, body)
        return buf.getvalue()

    def _put(self, para: Para, marked: str, tgt: str) -> None:
        p = para.p
        for child in list(p):
            if etree.QName(child).localname != "pPr":
                p.remove(child)
        used = set()
        for piece in markup.parse(marked):
            if piece.atom is not None:
                if piece.atom in para.atoms and piece.atom not in used:
                    used.add(piece.atom)
                    for el in para.atoms[piece.atom]:
                        p.append(el)
                continue
            if not piece.text:
                continue
            span = para.spans.get(piece.span) if piece.span else None
            if span and span[0] == "link":
                link = copy.deepcopy(span[1])
                for c in list(link):
                    link.remove(c)
                link.append(self._run(piece.text, span[2], tgt))
                p.append(link)
            else:
                p.append(self._run(piece.text, span[1] if span else para.base_rpr, tgt))
        for n, els in para.atoms.items():        # a lost atom is put back, never dropped
            if n not in used:
                for el in els:
                    p.append(el)
        self._direction(p, tgt)

    @staticmethod
    def _run(text: str, rpr, tgt: str):
        r = etree.Element(w("r"))
        rpr = copy.deepcopy(rpr) if rpr is not None else etree.Element(w("rPr"))
        _direct_run(rpr, tgt)
        if len(rpr):
            r.append(rpr)
        t = etree.SubElement(r, w("t"))
        t.text = text
        t.set(XML_SPACE, "preserve")
        return r

    @staticmethod
    def _direction(p, tgt: str) -> None:
        ppr = p.find(w("pPr"))
        if tgt == "he":
            if ppr is None:
                ppr = etree.Element(w("pPr"))
                p.insert(0, ppr)
            _get_or_make(ppr, "bidi", PPR_ORDER).attrib.pop(w("val"), None)
        elif ppr is not None:
            b = ppr.find(w("bidi"))
            if b is not None:
                ppr.remove(b)


def _direct_run(rpr, tgt: str) -> None:
    """Give a run the look its new language is drawn with (see module doc)."""
    pairs = (("b", "bCs"), ("i", "iCs"), ("sz", "szCs"))
    if tgt == "he":
        for latin, cs in pairs:
            src = rpr.find(w(latin))
            if src is not None and rpr.find(w(cs)) is None:
                el = copy.deepcopy(src)
                el.tag = w(cs)
                _place(rpr, el, RPR_ORDER)
        fonts = rpr.find(w("rFonts"))
        if fonts is not None and fonts.get(w("cs")) is None and fonts.get(w("ascii")):
            fonts.set(w("cs"), fonts.get(w("ascii")))
        _get_or_make(rpr, "rtl", RPR_ORDER).attrib.pop(w("val"), None)
        _get_or_make(rpr, "lang", RPR_ORDER).set(w("bidi"), "he-IL")
    else:
        for latin, cs in pairs:
            src = rpr.find(w(cs))
            if src is not None and rpr.find(w(latin)) is None:
                el = copy.deepcopy(src)
                el.tag = w(latin)
                _place(rpr, el, RPR_ORDER)
        fonts = rpr.find(w("rFonts"))
        if fonts is not None and fonts.get(w("ascii")) is None and fonts.get(w("cs")):
            fonts.set(w("ascii"), fonts.get(w("cs")))
            fonts.set(w("hAnsi"), fonts.get(w("cs")))
        for name in ("rtl", "cs"):
            el = rpr.find(w(name))
            if el is not None:
                rpr.remove(el)
        lang = rpr.find(w("lang"))
        if lang is not None:
            lang.attrib.pop(w("bidi"), None)
            lang.set(w("val"), "en-US")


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
                k = _rpr_key(rpr)
                for t in r.findall(w("t")):
                    row.extend((c, k) for c in (t.text or ""))
            if row:
                out.append(row)
    return out
