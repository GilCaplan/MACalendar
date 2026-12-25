"""Words of the source language still in a finished file.

The file is read again from the outside, not by the readers that made it: a
part they never open (a note, a text box) is what this is for. A word the
translation itself holds (a name, a title the model kept, a passage reported as
left as it was) is no leftover."""
from __future__ import annotations

import io
import re
import zipfile

from assistant.features.translate import languages, markup
from assistant.features.translate.checks import FOREIGN

WORD = re.compile(r"[^\W\d_]+(?:['’\"״׳-][^\W\d_]+)*")
PLACES = (("comments", "a note"), ("header", "the header"), ("footer", "the footer"), ("notesSlide", "the speaker notes"),
          ("chart", "a chart"), ("diagram", "a diagram"), ("drawing", "a text box"), ("footnotes", "a footnote"))
UNSEEN = re.compile(r"style|theme|settings|fontTable|numbering|slideLayout|slideMaster|notesMaster|handout|docProps|"
                    r"customXml|glossary|persons|commentAuthors|pivot|externalLink|_rels", re.I)


def _office(data: bytes):
    """(where, text) of each paragraph, cell, note and label in the package."""
    from lxml import etree
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for part in z.namelist():
            if not part.endswith(".xml") or UNSEEN.search(part):
                continue
            where = next((w for k, w in PLACES if k in part), "")
            if m := re.search(r"slides/slide(\d+)", part):
                where = f"slide {m.group(1)}"
            for el in etree.fromstring(z.read(part)).iter("{*}p", "{*}si", "{*}is", "{*}text", "{*}strCache", "{*}dataValidation",
                                                          *(f"{{*}}{a}{b}" for a in ("odd", "even", "first") for b in ("Header", "Footer"))):
                name = etree.QName(el).localname
                if name.endswith(("Header", "Footer")):
                    yield f"the {name[-6:].lower()}", re.sub(r'&"[^"]*"|&K[0-9A-Fa-f]{6}|&\d+|&.', " ", el.text or "")
                elif name == "dataValidation":
                    yield "a cell's message", " ".join(filter(None, map(el.get, ("promptTitle", "prompt", "errorTitle", "error"))))
                else:
                    yield where, "".join(t.text or "" for t in el.iter("{*}t", "{*}v")) or (el.text or "" if name == "text" else "")


def _pdf(data: bytes):
    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf_read import PDFIUM_LOCK
    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(data)
        for i, page in enumerate(doc):
            yield f"page {i + 1}", page.get_textpage().get_text_range()
        doc.close()


def find(data: bytes, fmt: str, src: str, tgt: str, translations: list[str]) -> list[tuple[str, str]]:
    """(where, word) for each word left in the source language, or (where, passage)
    when both languages are written in one alphabet and only a passage can tell."""
    if src == tgt or fmt not in ("docx", "pptx", "xlsx", "pdf"):
        return []
    ours, script = [markup.plain(t) for t in translations], languages.get(src).script
    known = {w.casefold() for t in ours for w in WORD.findall(languages.apart(t) if script.spaced else t)}
    known |= {w[::-1] for w in known}                        # a PDF gives Hebrew back as it is drawn
    whole = " ".join(ours)                                   # with no spaces, a word is as long as its line
    out = []
    for where, text in (_pdf if fmt == "pdf" else _office)(data):
        if script.id == languages.get(tgt).script.id:
            if fmt != "pdf" and len(WORD.findall(text)) > 3 and languages.surely(text, src, (src, tgt)) and text.strip() not in ours:
                out.append((where, text.strip()))
            continue
        found = FOREIGN.findall(languages.apart(text)) if script.id == "latin" else [w for w in WORD.findall(text) if len(w) > 1 and script.has(w)]
        out += [(where, w) for w in found if w.casefold() not in known and (script.spaced or w not in whole)]
    return out


def note(found: list[tuple[str, str]], src: str) -> str:
    """One line for the person: how much, where, and what it looks like."""
    if not found:
        return ""
    places = list(dict.fromkeys(w for w, _ in found if w))
    seen = list(dict.fromkeys(t if len(t) < 30 else t[:28] + "…" for _, t in found))
    return (f"some words are still in {languages.name(src)}"
            + (f" ({', '.join(places[:3])}{' and more' if len(places) > 3 else ''})" if places else "")
            + f": “{'”, “'.join(seen[:3])}”" + (f" and {len(seen) - 3} more" if len(seen) > 3 else ""))
