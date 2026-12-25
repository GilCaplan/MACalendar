"""Excel (.xlsx): the text cells, never the numbers or the formulas.

A workbook keeps its text in the shared-string table (`xl/sharedStrings.xml`,
one `si` per distinct string, plain `t` or rich `r` runs) and, rarely, inline
in a sheet (`c t="inlineStr"`). Only those are segments. Numbers, dates and
formulas are cells of another kind and are never read. Sheet names are left
alone, because formulas refer to sheets by name.

Direction: the cells stay where they are (no right-to-left sheet view); a cell's
reading order is "context" by default, so Excel lays Hebrew text right to left
inside its cell on its own.
"""
from __future__ import annotations

import copy
import functools
import io
import re
import zipfile

from lxml import etree

from assistant.features.translate import languages, markup
from assistant.features.translate.formats import Document, charts
from assistant.features.translate.formats import look as looks
from assistant.features.translate.formats.runs import WORDY, flatten, unflatten, write_zip
from assistant.features.translate.style import FONTS, ORIGINAL, ORIGINAL_FONT, Style

X = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
TEXT_PARTS = re.compile(r"xl/(sharedStrings|worksheets/sheet\d+|comments/?(comment)?\d*|threadedComments/\w+)\.xml$")
CODE = re.compile(r'(&"[^"]*"|&K[0-9A-Fa-f]{6}|&\d+|&.)')     # a header's or footer's: a font, a colour, a size, a place
HEADS = {f"{a}{b}" for a in ("odd", "even", "first") for b in ("Header", "Footer")}
PROMPTS = {"promptTitle": 32, "prompt": 255, "errorTitle": 32, "error": 225}      # and how long Excel lets each be
UNIT = 5.25                 # points to one unit of a column's width, in Excel's usual font


def x(tag: str) -> str:
    return f"{{{X}}}{tag}"


class XlsxDoc(Document):
    def __init__(self, data: bytes):
        self.zin = zipfile.ZipFile(io.BytesIO(data))
        self.parts: dict[str, object] = {}
        self.items: list = []                    # (si-or-is element, Flat)
        self.segments: list[str] = []
        self.asides: list = []                   # (text, the most letters it may have, puts the translation back)
        for name in self.zin.namelist():
            if not TEXT_PARTS.match(name):
                continue
            root = etree.fromstring(self.zin.read(name))
            holders = root.iter(x("si"), x("text")) if "worksheets" not in name else \
                (c.find(x("is")) for c in root.iter(x("c")) if c.get("t") == "inlineStr")
            found = "worksheets" in name and self._around(root)
            if "threaded" in name:
                for el in root.iter("{*}text"):
                    found |= self._aside(el.text or "", 9999, functools.partial(setattr, el, "text"))
                holders = ()
            for h in holders:
                if h is not None and self._take(h):
                    found = True
            if found:
                self.parts[name] = root
        self.segments += [text for text, _, _ in self.asides]
        self.charts = charts.Words(self.zin, "xl/")       # a chart's title, and its cache of the cells
        self.segments += self.charts.segments

    def _aside(self, text: str, most: int, put) -> bool:
        if WORDY.search(text):
            self.asides.append((markup.escape(text.strip()), most, put))
        return bool(WORDY.search(text))

    def _around(self, root) -> bool:
        """What a sheet shows outside its cells: its printed header and footer,
        the note and the list of choices a cell offers."""
        found = False
        for el in root.iter():
            name = etree.QName(el).localname if isinstance(el.tag, str) else ""
            if name in HEADS:
                bits = CODE.split(el.text or "")
                def put(i, text, el=el, bits=bits):
                    new = bits[:i] + [bits[i].replace(bits[i].strip(), text)] + bits[i + 1:]
                    if len("".join(new)) <= 255:                  # more, and Excel calls the file damaged
                        bits[i], el.text = new[i], "".join(new)
                for i in range(0, len(bits), 2):
                    found |= self._aside(bits[i], 255, functools.partial(put, i))
            elif name == "dataValidation":
                for key, most in PROMPTS.items():
                    found |= self._aside(el.get(key) or "", most, functools.partial(el.set, key))
                given = el.find(x("formula1"))
                if given is not None and re.fullmatch(r'"[^"]*"', given.text or ""):
                    words = given.text.strip('"').split(",")
                    def pick(i, text, el=given, words=words):         # the same words as in the cells
                        words[i] = re.sub(r'[",،]', " ", text)
                        if len(",".join(words)) <= 255:
                            el.text = '"' + ",".join(words) + '"'
                    for i, one in enumerate(words):
                        found |= self._aside(one, 255, functools.partial(pick, i))
        return found

    def _take(self, holder) -> bool:
        items = []
        for child in holder:
            name = etree.QName(child).localname
            if name == "t":
                items.append(("text", child.text or "", None))
            elif name == "r":
                items.append(("text", child.findtext(x("t")) or "", child.find(x("rPr"))))
            # rPh / phoneticPr: kept in place by rebuild, not part of the text
        flat = flatten(items)
        if flat is None:
            return False
        self.items.append((holder, flat))
        self.segments.append(flat.marked)
        return True

    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL,
                src: str | None = None) -> bytes:
        n, m = len(self.items), len(self.items) + len(self.asides)
        assert len(translations) == m + len(self.charts.bits)
        self.charts.put(translations[m:], languages.get(tgt))
        for (_, most, put), text in zip(self.asides, translations[n:m]):
            if len(text := markup.plain(text)) <= most:
                put(text)
        translations = translations[:n]
        for (holder, flat), marked in zip(self.items, translations):
            keep = [c for c in holder if etree.QName(c).localname in ("rPh", "phoneticPr")]
            for c in list(holder):
                holder.remove(c)
            pieces = [it for it in unflatten(flat, marked) if it[0] == "text"]
            if all(it[2] is None for it in pieces):
                t = etree.SubElement(holder, x("t"))
                t.text = "".join(it[1] for it in pieces)
                t.set(XML_SPACE, "preserve")
            else:
                for _, text, look in pieces:
                    r = etree.SubElement(holder, x("r"))
                    if look is not None:
                        r.append(copy.deepcopy(look))
                    t = etree.SubElement(r, x("t"))
                    t.text = text
                    t.set(XML_SPACE, "preserve")
            for c in keep:
                holder.append(c)
        self._rename_table_columns(translations)
        looks.excel(self.zin, self.parts, style, tgt)
        self._make_room(style.font(tgt))
        return write_zip(self.zin, {**self.parts, **self.charts.parts})

    def _make_room(self, chosen: str) -> None:
        """A longer text is cut off where the next cell is filled. Text that ran on
        over empty cells goes on doing so, on the side it did; otherwise its column
        is made wider, up to twice, or its row higher; then the letters shrink."""
        styles, order = self.parts.get("xl/styles.xml"), self.parts.get("xl/sharedStrings.xml")
        if styles is None and "xl/styles.xml" in self.zin.namelist():
            styles = self.parts["xl/styles.xml"] = etree.fromstring(self.zin.read("xl/styles.xml"))
        if styles is None or styles.find(x("cellXfs")) is None:
            return
        xfs, fonts = styles.find(x("cellXfs")), list(styles.find(x("fonts")))
        known = {name.lower(): key for key, (_, name, _) in FONTS.items()}
        theirs = [known.get("".join(n.get("val", "") for n in f.iter(x("name"))).lower(), "arial")
                  for f in etree.fromstring(self.zin.read("xl/styles.xml")).find(x("fonts"))]       # before the change
        was = {id(h): markup.plain(f.marked) for h, f in self.items}
        shared = list(order.iter(x("si"))) if order is not None else []
        said = lambda h: "".join(t.text or "" for t in h.iter(x("t")))
        made: dict = {}

        def restyle(cell, **how) -> None:
            key = cell.get("s", "0"), *how.items()
            if key not in made:
                xf = copy.deepcopy(xfs[int(key[0])])
                al = xf.find(x("alignment"))
                if al is None:
                    al = etree.Element(x("alignment"))
                    xf.insert(0, al)
                for k, v in how.items():
                    al.set(k, v)
                xf.set("applyAlignment", "1")
                xfs.append(xf)
                xfs.set("count", str(len(xfs)))
                made[key] = str(len(xfs) - 1)
            cell.set("s", made[key])

        for name in [n for n in self.zin.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]:
            root = self.parts.get(name)
            root = etree.fromstring(self.zin.read(name)) if root is None else root
            view, usual, changed = root.find(f".//{x('sheetView')}"), root.find(x("sheetFormatPr")), False
            flipped = view is not None and view.get("rightToLeft") == "1"
            width = dict.fromkeys(range(1, 400), float(usual.get("defaultColWidth", 8.43)) if usual is not None else 8.43)
            for c in root.iter(x("col")):
                width.update(dict.fromkeys(range(int(c.get("min")), min(int(c.get("max")), 400) + 1),
                                           0.0 if c.get("hidden") == "1" else float(c.get("width", 8.43))))
            joined = {}
            for m in root.iter(x("mergeCell")):
                a, b = (_at(r) for r in (m.get("ref") + ":" + m.get("ref")).split(":")[:2])
                joined[a] = range(a[1], b[1] + 1)
            cells = {_at(c.get("r")): c for c in root.iter(x("c")) if c.get("r") and len(c)}
            wider: dict[int, float] = {}
            for (row, col), cell in cells.items():
                if cell.get("t") == "s":
                    holder = shared[int(cell.findtext(x("v")))]
                else:
                    holder = cell.find(x("is"))
                if holder is None or id(holder) not in was or col not in width:
                    continue
                xf = xfs[int(cell.get("s", "0"))]
                al, font = xf.find(x("alignment")), fonts[int(xf.get("fontId", "0"))]
                al = al.attrib if al is not None else {}
                font_was = theirs[int(xf.get("fontId", "0"))]
                font_now = font_was if chosen == ORIGINAL_FONT else chosen
                size = float(font.find(x("sz")).get("val")) if font.find(x("sz")) is not None else 11.0
                long = functools.partial(_long, size=size, bold=font.find(x("b")) is not None)
                here = joined.get((row, col), range(col, col + 1))
                own, new, old = sum(width.get(c, 8.43) for c in here), said(holder), was[id(holder)]
                if al.get("wrapText") == "1":
                    line = cell.getparent()
                    lines = [_lines(t, own - 0.5, functools.partial(long, font=f))
                             for t, f in ((old, font_was), (new, font_now))]
                    if line.get("ht") and lines[1] > lines[0] and len(here) == 1:
                        line.set("ht", f"{min(409.5, max(float(line.get('ht')), lines[1] * size * 1.25 + 2)):g}")
                        changed = True
                    continue

                # the width it can run on over, to the reader's left and right
                room = [_run_on(cells, width, row, here, 1 if right != flipped else -1) for right in (False, True)]
                need, side = long(new, font=font_now), al.get("horizontal")
                ran = [side == "left" if side in ("left", "right") else not languages.reads_rtl(t) for t in (old, new)]
                if need <= room[ran[1]] or long(old, font=font_was) - 1.2 > 1.05 * room[ran[0]]:
                    continue                             # it fits, or was cut in the original too
                changed = True
                if need <= room[ran[0]] and side != "center":
                    restyle(cell, horizontal="right" if not ran[0] else "left")
                    continue
                if len(here) == 1:
                    wider[col] = max(wider.get(col, 0.0), min(need, 2 * own))
                if len(here) > 1 or need > 2 * own:
                    restyle(cell, shrinkToFit="1")
            if wider:
                _set_widths(root, wider, width)
            if changed:
                self.parts[name] = root

    def _rename_table_columns(self, translations: list[str]) -> None:
        """A table's column NAME must equal its header cell's text, or Excel
        "repairs" the file by dropping the table (QA C13). A translated header
        renames its column, and structured references in formulas
        (Table1[Year], [@Year]) follow."""
        new = {}
        for (_, flat), t in zip(self.items, translations):
            src, dst = markup.plain(flat.marked).strip(), markup.plain(t).strip()
            if src and dst and src != dst:
                new[src] = dst
        if not new:
            return
        renamed = {}
        for name in self.zin.namelist():
            if not re.match(r"xl/tables/table\d+\.xml$", name):
                continue
            root = etree.fromstring(self.zin.read(name))
            changed = False
            for col in root.iter(x("tableColumn")):
                old = col.get("name", "")
                if old in new:
                    col.set("name", new[old])
                    renamed[old] = new[old]
                    changed = True
            if changed:
                self.parts[name] = root
        if not renamed:
            return
        def fix(text: str) -> str:
            for old, nw in renamed.items():
                text = text.replace(f"[{old}]", f"[{nw}]").replace(f"[@{old}]", f"[@{nw}]")
            return text
        for name in self.zin.namelist():
            if not re.match(r"xl/(worksheets/sheet\d+|tables/table\d+)\.xml$", name):
                continue
            root = self.parts.get(name)
            if root is None:
                root = etree.fromstring(self.zin.read(name))
            hit = False
            for f in list(root.iter(x("f"))) + list(root.iter(x("calculatedColumnFormula"))):
                if f.text and "[" in f.text:
                    fixed = fix(f.text)
                    if fixed != f.text:
                        f.text, hit = fixed, True
            if hit:
                self.parts[name] = root


def _at(ref: str) -> tuple[int, int]:
    """"C7" -> (7, 3)."""
    letters, row = re.match(r"([A-Z]+)(\d+)", ref).groups()
    return int(row), functools.reduce(lambda n, c: 26 * n + ord(c) - 64, letters, 0)


def _run_on(cells, width: dict[int, float], row: int, here: range, step: int) -> float:
    """The width of a cell and of the empty ones after it, going `step` way."""
    total, k = sum(width.get(c, 8.43) for c in here), here[-1] + 1 if step > 0 else here[0] - 1
    while len(here) == 1 and k in width and (row, k) not in cells and total < 300:
        total, k = total + width[k], k + step
    return total


def _lines(text: str, width: float, long) -> int:
    """How many lines a cell that wraps breaks the text into, between its words."""
    n = 0
    for part in text.split("\n"):
        line, n = "", n + 1
        for word in part.split():
            joined = f"{line} {word}".strip()
            if line and long(joined) > width:
                joined, n = word, n + 1
            line = joined
        n += int(long(line) // max(1.0, width)) if " " not in line else 0        # a word wider than its cell
    return n


def _long(text: str, font: str, size: float, bold: bool) -> float:
    """How wide a line of text is, in units of a column's width, with a cell's margins."""
    from assistant.features.translate.formats.pdf import _font_path
    path = _font_path(font, "B" if bold else "",
                      next((c for c in text if WORDY.match(c)), ""))
    return _face(path).getlength(text) / 100 * size / UNIT + 1.2 if path else len(text) * size / 11


@functools.lru_cache(maxsize=16)
def _face(path: str):
    from PIL import ImageFont
    return ImageFont.truetype(path, 100)


def _set_widths(root, wider: dict[int, float], width: dict[int, float]) -> None:
    """Those columns made wider, each with a `col` of its own; the others as they were."""
    cols = root.find(x("cols"))
    if cols is None:
        cols = etree.Element(x("cols"))
        root.find(x("sheetData")).addprevious(cols)
    for c in list(cols):
        lo, hi = int(c.get("min")), int(c.get("max"))
        for k in [k for k in range(lo, min(hi, 400) + 1) if k in wider]:
            for a, b in ((lo, k - 1), (k, k)):
                if a <= b:
                    part = copy.deepcopy(c)
                    part.set("min", str(a))
                    part.set("max", str(b))
                    c.addprevious(part)
            lo = k + 1
        if lo > hi:
            cols.remove(c)
        else:
            c.set("min", str(lo))
    have = {int(c.get("min")): c for c in cols if c.get("min") == c.get("max")}
    for k, w in wider.items():
        c = have.get(k)
        if c is None:
            c = etree.SubElement(cols, x("col"), min=str(k), max=str(k))
        c.set("width", f"{max(w, width[k]):.2f}")
        c.set("customWidth", "1")
    cols[:] = sorted(cols, key=lambda c: int(c.get("min")))
