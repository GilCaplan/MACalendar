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
import io
import re
import zipfile

from lxml import etree

from assistant.features.translate import languages
from assistant.features.translate.formats import charts
from assistant.features.translate.formats import look as looks
from assistant.features.translate.formats.runs import flatten, unflatten, write_zip
from assistant.features.translate.style import ORIGINAL, Style

X = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
TEXT_PARTS = re.compile(r"xl/(sharedStrings|worksheets/sheet\d+)\.xml$")


def x(tag: str) -> str:
    return f"{{{X}}}{tag}"


class XlsxDoc:
    def __init__(self, data: bytes):
        self.zin = zipfile.ZipFile(io.BytesIO(data))
        self.parts: dict[str, object] = {}
        self.items: list = []                    # (si-or-is element, Flat)
        self.segments: list[str] = []
        for name in self.zin.namelist():
            if not TEXT_PARTS.match(name):
                continue
            root = etree.fromstring(self.zin.read(name))
            holders = root.iter(x("si")) if name.endswith("sharedStrings.xml") else \
                (c.find(x("is")) for c in root.iter(x("c")) if c.get("t") == "inlineStr")
            found = False
            for h in holders:
                if h is not None and self._take(h):
                    found = True
            if found:
                self.parts[name] = root
        self.charts = charts.Words(self.zin, "xl/")       # a chart's title, and its cache of the cells
        self.segments += self.charts.segments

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
        assert len(translations) == len(self.items) + len(self.charts.bits)
        self.charts.put(translations[len(self.items):], languages.get(tgt).tag)
        translations = translations[:len(self.items)]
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
        return write_zip(self.zin, {**self.parts, **self.charts.parts})

    def _rename_table_columns(self, translations: list[str]) -> None:
        """A table's column NAME must equal its header cell's text, or Excel
        "repairs" the file by dropping the table (QA C13). A translated header
        renames its column, and structured references in formulas
        (Table1[Year], [@Year]) follow."""
        from assistant.features.translate import markup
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
