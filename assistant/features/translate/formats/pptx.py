"""PowerPoint (.pptx): every text paragraph on every slide, in the speaker notes,
in charts and SmartArt, out as a segment and back into its own place.

DrawingML text is `a:p` > `a:r` (`a:rPr` look + `a:t` text), `a:br` line
breaks and `a:fld` fields (slide number, date). A link is not a wrapper here
but part of the look (`a:rPr/a:hlinkClick`), so it travels as an ordinary span.
Breaks and fields are atoms. Slide layouts and masters are left alone: their
text is placeholder prompts nobody sees in the show.

Direction: to Hebrew a paragraph gets `rtl="1"` and its alignment mirrored —
DrawingML alignment is absolute (`l` is the left edge, unlike Word), so a
left-aligned English line would otherwise put Hebrew on the wrong side of its
box; centred and justified stay. Runs get `lang="he-IL"` and a complex-script
font (`a:cs`) matching their Latin one. To English the same, reversed.

The box does not move (Gil, 2026-12-10). When the translation is longer than
the source and the box does not already shrink its text, `a:normAutofit` with
a font scale is set from the length ratio, so the text is asked to fit the
box rather than spill out of it. That is an estimate; the rendered check is
what measures it.
"""
from __future__ import annotations

import copy
import io
import re
import zipfile

from lxml import etree

from assistant.features.translate import markup
from assistant.features.translate.detect import detect_language
from assistant.features.translate.formats import look as looks
from assistant.features.translate.formats.runs import flatten, place, unflatten, write_zip
from assistant.features.translate.style import ORIGINAL, Style

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
TEXT_PARTS = re.compile(r"ppt/(slides/slide|notesSlides/notesSlide|charts/chart|diagrams/(data|drawing)"
                        r"|slideLayouts/slideLayout|slideMasters/slideMaster)\d*\.xml$")
# On layouts and masters only text that is NOT a placeholder shows on the slides
# (a footer, a logo line): placeholders there are prompts like "Click to add
# title" that a slide replaces. Skipping both parts entirely left the shared
# footer in English on every slide (QA C12).
DESIGN_PARTS = re.compile(r"ppt/(slideLayouts|slideMasters)/")
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"

RPR_ORDER = ["ln", "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill",
             "effectLst", "effectDag", "highlight", "uLnTx", "uLn", "uFillTx", "uFill",
             "latin", "ea", "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst"]
BODYPR_ORDER = ["prstTxWarp", "noAutofit", "normAutofit", "spAutoFit", "scene3d", "sp3d",
                "flatTx", "extLst"]
MIRROR = {"l": "r", "r": "l"}


def a(tag: str) -> str:
    return f"{{{A}}}{tag}"


def p_(tag: str) -> str:
    return f"{{{P}}}{tag}"


class PptxDoc:
    def __init__(self, data: bytes):
        self.zin = zipfile.ZipFile(io.BytesIO(data))
        self.parts: dict[str, object] = {}
        self.paras: list = []                    # (a:p, Flat)
        self.segments: list[str] = []
        self._roots: dict[str, object] = {}      # any part read, for inheritance lookups
        self._algn: dict = {}                    # a:p -> the alignment it inherits
        for name in sorted(self.zin.namelist(), key=_natural):
            if TEXT_PARTS.match(name):
                root = self._root(name)
                self.parts[name] = root
                design = bool(DESIGN_PARTS.match(name))
                for p in root.iter(a("p")):
                    if design and _in_placeholder(p):
                        continue
                    self._take(p, name)

    # ------------------------------------------------------------ inheritance
    def _root(self, name: str):
        if name not in self._roots:
            try:
                self._roots[name] = etree.fromstring(self.zin.read(name))
            except KeyError:
                self._roots[name] = None
        return self._roots[name]

    def _related(self, part: str, kind: str) -> str | None:
        """The part `part` points to with a relationship of type …/`kind`."""
        folder, base = part.rsplit("/", 1)
        rels = self._root(f"{folder}/_rels/{base}.rels")
        if rels is None:
            return None
        for r in rels.iter(f"{{{REL}}}Relationship"):
            if r.get("Type", "").endswith("/" + kind):
                target = r.get("Target", "")
                parts = (folder + "/" + target).split("/")
                out = []
                for seg in parts:
                    if seg == "..":
                        out.pop()
                    elif seg and seg != ".":
                        out.append(seg)
                return "/".join(out)
        return None

    def _inherited_algn(self, p, part: str) -> str:
        """The alignment a paragraph with no `algn` of its own SHOWS: from its
        shape's list styles, then the matching placeholder on the layout and
        the master, then the master's text styles. Read as 'l', an inherited
        centre became right-aligned in Hebrew (QA C11)."""
        lvl = int((p.find(a("pPr")).get("lvl", "0") if p.find(a("pPr")) is not None else "0") or 0)
        key = f"lvl{lvl + 1}pPr"
        sp = next((anc for anc in p.iterancestors() if etree.QName(anc).localname in ("sp", "graphicFrame")), None)

        def from_list(body):
            if body is None:
                return None
            ls = body.find(a("lstStyle"))
            el = ls.find(a(key)) if ls is not None else None
            return el.get("algn") if el is not None else None

        if sp is not None:
            got = from_list(sp.find(p_("txBody")))
            if got:
                return got
        ph = sp.find(f"{p_('nvSpPr')}/{p_('nvPr')}/{p_('ph')}") if sp is not None else None
        ph_type = ph.get("type", "body") if ph is not None else None
        ph_idx = ph.get("idx") if ph is not None else None
        layout = self._related(part, "slideLayout") if "/slides/" in part else (
            part if "slideLayouts/" in part else None)
        master = self._related(layout, "slideMaster") if layout else (
            part if "slideMasters/" in part else None)
        if ph is not None:
            for design in (layout, master):
                root = self._root(design) if design else None
                if root is None:
                    continue
                for other in root.iter(p_("sp")):
                    oph = other.find(f"{p_('nvSpPr')}/{p_('nvPr')}/{p_('ph')}")
                    if oph is None:
                        continue
                    if (ph_idx and oph.get("idx") == ph_idx) or oph.get("type", "body") == ph_type:
                        got = from_list(other.find(p_("txBody")))
                        if got:
                            return got
                        break
        mroot = self._root(master) if master else None
        if mroot is not None:
            style = {"title": "titleStyle", "ctrTitle": "titleStyle"}.get(ph_type, "bodyStyle") \
                if ph is not None else "otherStyle"
            el = mroot.find(f"{p_('txStyles')}/{p_(style)}/{a(key)}")
            if el is not None and el.get("algn"):
                return el.get("algn")
        return "l"

    def _take(self, p, part: str = "") -> None:
        items = []
        for child in p:
            name = etree.QName(child).localname
            if name in ("pPr", "endParaRPr"):
                continue
            if name == "r" and child.find(a("t")) is not None:
                items.append(("text", child.findtext(a("t")) or "", child.find(a("rPr"))))
            else:
                items.append(("atom", child))
        flat = flatten(items)
        if flat is not None:
            ppr = p.find(a("pPr"))
            if ppr is None or not ppr.get("algn"):
                self._algn[p] = self._inherited_algn(p, part)
            self.paras.append((p, flat))
            self.segments.append(flat.marked)

    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL) -> bytes:
        assert len(translations) == len(self.paras)
        grown: dict[object, list[int]] = {}           # bodyPr -> [source chars, target chars]
        for (p, flat), marked in zip(self.paras, translations):
            end = p.find(a("endParaRPr"))
            for child in list(p):
                if etree.QName(child).localname not in ("pPr", "endParaRPr"):
                    p.remove(child)
            at = list(p).index(end) if end is not None else len(p)
            for it in unflatten(flat, marked):
                el = it[1] if it[0] == "atom" else self._run(it[1], it[2], tgt)
                p.insert(at, el)
                at += 1
            self._direction(p, tgt, self._algn.get(p, "l"))
            body = p.getparent().find(a("bodyPr")) if p.getparent() is not None else None
            if body is not None:
                g = grown.setdefault(body, [0, 0])
                g[0] += len(markup.plain(flat.marked))
                g[1] += len(markup.plain(marked))
        for body, (s, t) in grown.items():
            _fit(body, s, t)
        flips = detect_language(" ".join(self.segments)) not in (tgt, None)
        looks.powerpoint(self.zin, self.parts, style, tgt, flips)
        return write_zip(self.zin, self.parts)

    @staticmethod
    def _run(text: str, rpr, tgt: str):
        r = etree.Element(a("r"))
        rpr = copy.deepcopy(rpr) if rpr is not None else etree.Element(a("rPr"))
        rpr.set("lang", "he-IL" if tgt == "he" else "en-US")
        latin, cs = rpr.find(a("latin")), rpr.find(a("cs"))
        if tgt == "he" and latin is not None and cs is None:
            el = etree.Element(a("cs"), typeface=latin.get("typeface", "+mn-cs"))
            place(rpr, el, RPR_ORDER)
        if tgt == "en" and cs is not None and latin is None:
            place(rpr, etree.Element(a("latin"), typeface=cs.get("typeface")), RPR_ORDER)
        r.append(rpr)
        etree.SubElement(r, a("t")).text = text
        return r

    @staticmethod
    def _direction(p, tgt: str, inherited: str = "l") -> None:
        ppr = p.find(a("pPr"))
        if ppr is None:
            ppr = etree.Element(a("pPr"))
            p.insert(0, ppr)
        was_rtl = ppr.get("rtl") == "1"
        now_rtl = tgt == "he"
        if was_rtl != now_rtl:
            algn = ppr.get("algn") or inherited
            if algn in MIRROR:
                ppr.set("algn", MIRROR[algn])
        if now_rtl:
            ppr.set("rtl", "1")
        else:
            ppr.attrib.pop("rtl", None)


def _in_placeholder(p) -> bool:
    for anc in p.iterancestors():
        if etree.QName(anc).localname == "sp":
            return anc.find(f"{p_('nvSpPr')}/{p_('nvPr')}/{p_('ph')}") is not None
    return False


def _fit(body, src_chars: int, tgt_chars: int) -> None:
    """Ask a fixed box to shrink its text when the translation is longer."""
    if not src_chars or tgt_chars <= src_chars * 1.1:
        return
    if body.find(a("spAutoFit")) is not None:      # the box grows itself; nothing to do
        return
    scale = max(0.5, (src_chars / tgt_chars) ** 0.5)  # area grows with the square of size
    old = body.find(a("normAutofit"))
    if old is not None:
        prev = int(old.get("fontScale", "100000")) / 100000
        scale = min(scale, prev) if old.get("fontScale") else scale
        body.remove(old)
    for n in ("noAutofit",):
        el = body.find(a(n))
        if el is not None:
            body.remove(el)
    fit = etree.Element(a("normAutofit"), fontScale=str(int(scale * 100000 // 2500 * 2500)))
    place(body, fit, BODYPR_ORDER)


def _natural(name: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]
