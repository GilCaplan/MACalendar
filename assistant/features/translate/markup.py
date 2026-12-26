"""The inline markup a segment carries through the model.

A document paragraph is rarely one run of text: a word in bold, a link, a
footnote mark, a picture anchored mid-sentence. The format handlers flatten a
paragraph into ONE string the model can translate, with two kinds of marks:

    <1>…</1>    a SPAN — text that carries a formatting of its own (a run of
                bold, a link). The model moves it to wherever its words land.
    <x3/>       an ATOM — something that is not text (a picture, a field, a
                bookmark, a footnote reference). It must come back exactly once.

Everything else is text. A literal `<` or `&` in the document is escaped so it
can never be read as a mark. Spans are never nested by the handlers; the parser
tolerates nesting anyway and gives a character its innermost span.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from assistant.features.translate import languages

MARK_RE = re.compile(r"<(/?)(\d+)>|<x(\d+)/>")


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def unescape(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


@dataclass(frozen=True)
class Piece:
    """One stretch of a parsed segment: text under a span (or none), or an atom."""
    text: str = ""
    span: int | None = None
    atom: int | None = None


def parse(marked: str) -> list[Piece]:
    """Marked string -> pieces, in reading order. Unmatched closers are ignored;
    an unclosed opener runs to the end. Text is unescaped."""
    out: list[Piece] = []
    stack: list[int] = []
    pos = 0
    for m in MARK_RE.finditer(marked):
        if m.start() > pos:
            out.append(Piece(unescape(marked[pos:m.start()]), stack[-1] if stack else None))
        pos = m.end()
        if m.group(3) is not None:
            out.append(Piece(atom=int(m.group(3))))
        elif m.group(1):
            n = int(m.group(2))
            if n in stack:
                while stack and stack.pop() != n:
                    pass
        else:
            stack.append(int(m.group(2)))
    if pos < len(marked):
        out.append(Piece(unescape(marked[pos:]), stack[-1] if stack else None))
    return out


def marks(marked: str) -> tuple[list[int], list[int]]:
    """(span numbers, atom numbers) in the order they appear."""
    spans = [int(m.group(2)) for m in MARK_RE.finditer(marked) if m.group(2) and not m.group(1)]
    atoms = [int(m.group(3)) for m in MARK_RE.finditer(marked) if m.group(3)]
    return spans, atoms


def marks_intact(source: str, target: str) -> bool:
    """Every span opened once and closed once, properly nested, and every atom
    present exactly once — the same set as the source, in any order."""
    s_sp, s_at = marks(source)
    t_sp, t_at = marks(target)
    if sorted(s_sp) != sorted(t_sp) or sorted(s_at) != sorted(t_at):
        return False
    closes = [int(m.group(2)) for m in MARK_RE.finditer(target) if m.group(1)]
    if sorted(closes) != sorted(s_sp):
        return False
    stack: list[int] = []
    for m in MARK_RE.finditer(target):
        if m.group(3):
            continue
        n = int(m.group(2))
        if not m.group(1):
            stack.append(n)
        elif not stack or stack.pop() != n:
            return False
    return not stack


def plain(marked: str) -> str:
    """The text alone, marks removed and unescaped."""
    return "".join(p.text for p in parse(marked))


def strip_to_atoms(marked: str) -> str:
    """Drop the spans but keep the atoms: the fallback when a translation lost
    its spans — the words survive in the base formatting, nothing non-text is lost."""
    out = []
    for p in parse(marked):
        out.append(f"<x{p.atom}/>" if p.atom is not None else escape(p.text))
    return "".join(out)


#: a closing mark, or a thing's, the model left unfinished: "South Africa.</2 The hospital".
#: Not an opening one: "<2 hours" can be the text's own.
UNFINISHED = re.compile(r"<(/\s*\d+|x\d+)(?![\d]|\s*/?\s*>)")
ANY_TAG = re.compile(r"<\s*(/?)\s*(x?)(\d+)\s*(/?)\s*>")


def tidy(source: str, target: str, src: str | None = None) -> str:
    """A model's answer with the marks it INVENTED removed and the spaces it
    swallowed at a mark's edge put back. A first real document had a visible
    "<1/>" in front of a sentence that held no mark at all, and
    "<1>35.221 </1>A" came back glued as "<1>35.221</1>A". Marks the source
    does have are left for `marks_intact` to judge."""
    spans, atoms = (set(x) for x in marks(source))
    seen: set[int] = set()

    def keep(m):
        closing, x, n, selfclosed = m.group(1), m.group(2), int(m.group(3)), m.group(4)
        if x:
            if n in atoms and n not in seen and not closing:
                seen.add(n)
                return f"<x{n}/>"
            return ""
        if n in spans and not selfclosed:
            return f"<{closing}{n}>"
        return ""
    out = ANY_TAG.sub(keep, UNFINISHED.sub(r"<\1>", target))
    for n in spans:
        m = re.search(rf"(.?)<{n}>(.*?)</{n}>(.?)", source, re.S)
        if not m:
            continue
        if (m.group(1).isspace() or m.group(2)[:1].isspace()):
            out = re.sub(rf"(?<=\w)<{n}>(?=\w)", f" <{n}>", out)
        if (m.group(3).isspace() or m.group(2)[-1:].isspace()):
            out = re.sub(rf"(?<=\w)</{n}>(?=\w)", f"</{n}> ", out)
    # "ה-Agile": in a language that joins letters to a word (`Language.glued`) a hyphen
    # ties them to a foreign one. Left in front of the word in another language it read
    # "in the -Agile world". Only a hyphen that starts a word goes: "ה-Agile" in Hebrew keeps it.
    lang = languages.get(src) if src else None
    tied = rf"[{lang.script.lower}](?:</?\d+>)?-(?:</?\d+>)?([A-Za-z][\w.+#]*)" if lang and lang.glued else r"(?!)"
    for word in set(re.findall(tied, source)):
        out = re.sub(rf"(?<![\w-])((?:<\d+>)?)-(?=(?:<\d+>)?{re.escape(word)})", r"\1", out)
    # a comma closing a span, and the model's own after it: "Roadmap, </1>, prioritizing"
    if not DOUBLED.search(source):
        out = DOUBLED.sub(r"\1\2", out)
    return re.sub(r" {2,}", " ", out).strip() if "  " not in source else out.strip()


#: punctuation, a span's end, then punctuation again
DOUBLED = re.compile(r"([,;:])(\s*</\d+>\s*)[,;:]")
