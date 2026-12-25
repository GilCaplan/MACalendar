"""Shared by the Office handlers: a paragraph's runs -> one marked segment.

Each handler walks its own XML into ITEMS, in reading order:

    ("text", str, look)            a run of plain text and its look element
    ("link", str, holder, look)    a link holding only text (Word's w:hyperlink)
    ("atom", payload)              anything else, carried back untouched

`flatten` merges neighbouring text of the same look, makes the look with the
most characters the BASE (no mark), gives every other text stretch a span
<n>…</n>, and every atom an <xN/>.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from dataclasses import dataclass, field

from lxml import etree

from assistant.features.translate import markup

WORDY = re.compile(r"[^\W\d_]")


# What changes nothing a reader sees: spell-check and language marks, an
# editor's "dirty" flags, the font-hint attribute. 65% of the spans in the QA
# corpus differed from their base ONLY by these (QA C22), and every span is a
# tag the model must carry, so they are left out of the comparison.
NOISE_TAGS = {"lang", "noProof", "proofErr", "webHidden"}
NOISE_ATTRS = {"lang", "altLang", "dirty", "err", "noProof", "smtClean", "smtId", "bmk", "hint"}


def look_key(el) -> bytes:
    if el is None:
        return b""
    el = copy.deepcopy(el)
    for child in list(el.iter()):
        if child is not el and etree.QName(child).localname in NOISE_TAGS:
            child.getparent().remove(child)
    for node in el.iter():
        for a in list(node.attrib):
            if etree.QName(a).localname in NOISE_ATTRS:
                del node.attrib[a]
    if not len(el) and not el.attrib:
        return b""
    return etree.tostring(el, method="c14n")


@dataclass
class Flat:
    marked: str                                    # the segment, spaces at the ends removed
    base: object = None                            # look of unmarked text
    spans: dict = field(default_factory=dict)      # n -> ("run", look) | ("link", holder, look)
    atoms: dict = field(default_factory=dict)      # n -> payload
    lead: str = ""
    trail: str = ""


def flatten(items: list[tuple]) -> Flat | None:
    """None when there is nothing to translate (no letters): leave it as it is."""
    text = "".join(i[1] for i in items if i[0] in ("text", "link"))
    if not WORDY.search(text):
        return None
    merged: list[tuple] = []
    for it in items:
        if it[0] == "text" and merged and merged[-1][0] == "text" \
                and look_key(merged[-1][2]) == look_key(it[2]):
            merged[-1] = ("text", merged[-1][1] + it[1], merged[-1][2])
        else:
            merged.append(it)
    weight: Counter = Counter()
    for it in merged:
        if it[0] == "text":
            weight[look_key(it[2])] += len(it[1])
    base_key = weight.most_common(1)[0][0] if weight else b""
    flat = Flat("")
    flat.base = next((it[2] for it in merged if it[0] == "text"
                      and look_key(it[2]) == base_key), None)
    out, sn, an = [], 0, 0
    for it in merged:
        if it[0] == "text" and look_key(it[2]) == base_key:
            out.append(markup.escape(it[1]))
        elif it[0] in ("text", "link"):
            sn += 1
            flat.spans[sn] = ("run", it[2]) if it[0] == "text" else ("link", it[2], it[3])
            out.append(f"<{sn}>{markup.escape(it[1])}</{sn}>")
        else:
            an += 1
            flat.atoms[an] = it[1]
            out.append(f"<x{an}/>")
    marked = "".join(out)
    # what stands before the first word or after the last stays there: never the model's to place
    m = re.fullmatch(r"((?:\s|<x\d+/>)*)(.*?)((?:\s|<x\d+/>)*)", marked, re.S)
    flat.lead, flat.marked, flat.trail = m.groups()
    return flat


def unflatten(flat: Flat, translated: str):
    """Yield, in reading order, ("text", str, look) | ("link", str, holder, look)
    | ("atom", payload). Every atom comes out exactly once: one the translation
    lost is yielded at the end rather than dropped."""
    used = set()
    for piece in markup.parse(flat.lead + translated + flat.trail):
        if piece.atom is not None:
            if piece.atom in flat.atoms and piece.atom not in used:
                used.add(piece.atom)
                yield ("atom", flat.atoms[piece.atom])
            continue
        if not piece.text:
            continue
        span = flat.spans.get(piece.span) if piece.span else None
        if span and span[0] == "link":
            yield ("link", piece.text, span[1], span[2])
        else:
            yield ("text", piece.text, span[1] if span else flat.base)
    for n, payload in flat.atoms.items():
        if n not in used:
            yield ("atom", payload)


def place(parent, child, order: list[str]):
    """Insert `child` at its schema position among `parent`'s children —
    Office refuses a file whose element order is wrong."""
    name = etree.QName(child).localname
    rank = order.index(name) if name in order else len(order)
    for i, existing in enumerate(parent):
        en = etree.QName(existing).localname
        if (order.index(en) if en in order else len(order)) > rank:
            parent.insert(i, child)
            return child
    parent.append(child)
    return child


def write_zip(zin, replaced: dict[str, object]) -> bytes:
    """The package again: parts in `replaced` re-serialised, every other entry
    copied byte for byte in the original order."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            if info.filename in replaced:
                body = etree.tostring(replaced[info.filename], xml_declaration=True,
                                      encoding="UTF-8", standalone=True)
            else:
                body = zin.read(info.filename)
            zout.writestr(info, body)
    return buf.getvalue()
