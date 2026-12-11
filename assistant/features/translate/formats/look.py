"""The user's font and size written into an Office file, everywhere at once:
styles, theme, defaults and every run, so text nobody translated (a number, a
page field) looks like the text around it. Symbol and fixed-width fonts are
left alone: their letters are pictures, or code.

Word also keeps TWO sizes and two bolds per run: `sz`/`b` for Latin letters,
`szCs`/`bCs` for Hebrew. A heading style that set only `sz` drew its Hebrew at
the 10 pt default, not bold. When a document changes language the pair is
levelled here, whatever font was chosen.
"""
from __future__ import annotations

import re

from lxml import etree

from assistant.features.translate import languages
from assistant.features.translate.formats.runs import place
from assistant.features.translate.style import SYMBOLS, Style

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _roots(zin, parts: dict, pattern: str) -> dict:
    """The matching parts, read on demand and kept for writing."""
    rx = re.compile(pattern)
    for name in zin.namelist():
        if rx.match(name) and name not in parts:
            parts[name] = etree.fromstring(zin.read(name))
    return {n: r for n, r in parts.items() if rx.match(n)}


def _theme_font(zin, folder: str, which: str = "minorFont", tag: str = "latin") -> str:
    for name in zin.namelist():
        if re.match(rf"{folder}/theme/theme\d*\.xml$", name):
            el = etree.fromstring(zin.read(name)).find(f".//{A}{which}/{A}{tag}")
            if el is not None and el.get("typeface"):
                return el.get("typeface")
    return ""


def _theme(root, names: dict, by_script: dict) -> None:
    """`names`: the font per slot; `by_script`: per alphabet, by its Office tag."""
    for which in ("majorFont", "minorFont"):
        for f in root.iter(f"{A}{which}"):
            for tag, name in names.items():
                el = f.find(f"{A}{tag}")
                if name and el is not None:
                    el.attrib.clear()
                    el.set("typeface", name)
            for el in f.findall(f"{A}font"):
                if name := by_script.get(el.get("script")):
                    el.set("typeface", name)


# ---------------------------------------------------------------- Word

ATTR = {"latin": ("ascii", "hAnsi"), "cs": ("cs",), "ea": ("eastAsia",)}      # where rFonts keeps each slot
THEME = {"ascii": "asciiTheme", "hAnsi": "hAnsiTheme", "cs": "cstheme", "eastAsia": "eastAsiaTheme"}


def word(zin, parts: dict, style: Style, src: str, tgt: str, order: list[str]) -> None:
    roots = _roots(zin, parts, r"word/(styles|numbering|document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")
    names = style.slots(src, tgt)
    here, there = (languages.get(c).script.slot for c in (src, tgt))
    flips = src != tgt
    cs = there == "cs"
    main, twin = ("szCs", "sz") if cs else ("sz", "szCs")
    turns = (here == "cs") != cs                                 # the size in view was the other of the two
    source_attr = f"{W}{ATTR[here][0]}"                          # the font the SOURCE was read in
    styles = roots.get("word/styles.xml")
    default = None
    if styles is not None:
        default = styles.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr")
    base = ""
    if default is not None and default.find(f"{W}rFonts") is not None:
        base = default.find(f"{W}rFonts").get(source_attr) or ""
    base = base or _theme_font(zin, "word", tag=here) or ("Calibri" if here == "latin" else "")

    def put(rpr, name: str, val: str):
        el = rpr.find(f"{W}{name}")
        if el is None:
            el = place(rpr, etree.Element(f"{W}{name}"), order)
        el.set(f"{W}val", val)

    for part, root in roots.items():
        for rpr in root.iter(f"{W}rPr"):
            fonts = rpr.find(f"{W}rFonts")
            was = (fonts.get(source_attr) or "") if fonts is not None else ""
            symbol = fonts is not None and any(
                SYMBOLS.search(fonts.get(f"{W}{k}") or "") for k in ("ascii", "hAnsi"))
            if turns:
                seen = rpr.find(f"{W}{twin}")                 # the size (and weight) that was in view
                if seen is not None:
                    put(rpr, main, seen.get(f"{W}val"))
                if cs and part == "word/styles.xml":
                    for a, b in (("b", "bCs"), ("i", "iCs")):
                        el = rpr.find(f"{W}{a}")
                        if el is not None and rpr.find(f"{W}{b}") is None:
                            put(rpr, b, el.get(f"{W}val") or "1")
            k = style.office_scale(was or base, src, tgt) if flips else style.size
            if abs(k - 1) > 0.03 and not symbol:
                for name in ("sz", "szCs"):
                    el = rpr.find(f"{W}{name}")
                    if el is not None and (el.get(f"{W}val") or "").isdigit():
                        el.set(f"{W}val", str(max(2, round(int(el.get(f"{W}val")) * k))))
            if fonts is None or symbol or part == "word/numbering.xml":
                continue
            for slot, name in names.items():
                if name:
                    for a in ATTR[slot]:
                        fonts.attrib.pop(f"{W}{THEME[a]}", None)
                        fonts.set(f"{W}{a}", name)
    if default is None or not (any(names.values()) or style.size != 1):
        return
    fonts = default.find(f"{W}rFonts")
    if fonts is None:
        fonts = place(default, etree.Element(f"{W}rFonts"), order)
    for slot, name in names.items():
        for attr in ATTR[slot] if name else ():
            fonts.set(f"{W}{attr}", name)
    for name in ("sz", "szCs"):
        if default.find(f"{W}{name}") is None:             # Word's own default is 10 pt
            put(default, name, str(round(20 * (style.office_scale(base, src, tgt) if flips else style.size))))


# ---------------------------------------------------------------- PowerPoint

def powerpoint(zin, parts: dict, style: Style, src: str, tgt: str) -> None:
    names = style.slots(src, tgt)
    by_script = {languages.get(c).script.office: style.office(c) for c in (src, tgt) if languages.get(c).script.office}
    was = _theme_font(zin, "ppt", tag=languages.get(src).script.slot) or "Calibri"
    k = style.office_scale(was, src, tgt) if src != tgt else style.size
    if not any(names.values()) and abs(k - 1) <= 0.03:
        return
    for name, root in _roots(zin, parts, r"ppt/(theme/theme\d*|presentation|(slides|slideLayouts|slideMasters|"
                                         r"notesSlides|notesMasters|charts|diagrams)/[^/]+)\.xml$").items():
        if "/theme/" in name:
            _theme(root, names, by_script)
            continue
        for tag, new in names.items():
            for el in root.iter(f"{A}{tag}"):
                face = el.get("typeface") or ""
                if new and not face.startswith("+") and not SYMBOLS.search(face):
                    el.attrib.clear()
                    el.set("typeface", new)
        if abs(k - 1) > 0.03:
            for tag in ("rPr", "defRPr", "endParaRPr"):
                for el in root.iter(f"{A}{tag}"):
                    if (el.get("sz") or "").isdigit():
                        el.set("sz", str(round(int(el.get("sz")) * k / 50) * 50))


# ---------------------------------------------------------------- Excel

def excel(zin, parts: dict, style: Style, tgt: str) -> None:
    """One font per cell here, for both alphabets: the translation's. Sizes
    follow the user's setting only, because the columns keep their width."""
    new = style.office(tgt)
    if not new and style.size == 1:
        return
    for root in _roots(zin, parts, r"xl/(styles|sharedStrings)\.xml$").values():
        for font in [*root.iter(f"{X}font"), *root.iter(f"{X}rPr")]:
            name = next((el for el in font if etree.QName(el).localname in ("name", "rFont")), None)
            if name is not None and SYMBOLS.search(name.get("val") or ""):
                continue
            if new and name is not None:
                name.set("val", new)
                for el in list(font):
                    if etree.QName(el).localname in ("scheme", "charset", "family"):
                        font.remove(el)
            sz = font.find(f"{X}sz")
            if sz is not None and style.size != 1:
                sz.set("val", f"{float(sz.get('val')) * style.size:g}")
