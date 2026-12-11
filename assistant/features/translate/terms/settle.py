"""Which meaning is the one in THIS document.

A list alone does as much harm as good: an abbreviation has many meanings, and
often the one listed is not the one meant (ה"ל is a clause number here, "the
Holy One" there). So each is settled once per document:

    1. the document explains it itself, in brackets: that wins
    2. otherwise the model is asked what it takes it for. When that is one of the
       listed meanings it knows this one, and is told nothing: telling it what it
       knows only made good sentences stiffer ("Lag BaOmer" -> "the 33rd of Omer").
       The everyday ones of a language (`Language.everyday`) are never told either
    3. when it does not know, it CHOOSES, from the listed meanings and the sentences
       it stands in, and "none of these" is one of the answers
    4. none, or not clear: nothing is said, and it is translated as without a list

A meaning the model makes up is never used, and each sentence is told only of what
occurs in it.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from assistant.features.translate import languages
from assistant.features.translate.terms.lists import Lists, Meaning

SHOWN = 3                  # sentences the model is shown for one abbreviation
OPTIONS = 24               # meanings it is offered
IN_IT = "explained in the document"
START = 5000               # how much of the document says what it is about


@dataclass
class Term:
    short: str                         # as it is listed: תמ"א, without what is joined to it
    meaning: str
    gloss: str = ""
    why: str = "list"                  # "document": explained in it; "list"; "you": the user's own
    count: int = 1
    told: bool = True                  # does the model need telling, or does it know this one
    options: list[str] = field(default_factory=list)      # the other meanings there were

    def said(self) -> str:
        return f"{self.short} = {self.meaning}" + (f" ({self.gloss})" if self.gloss and self.gloss != self.meaning
                                                   else "")


def found(text: str, src: str) -> list[list[tuple[str, str]]]:
    """The abbreviations in a text; for each, every way of reading it: (joined
    letters, abbreviation), the whole word first."""
    lang = languages.get(src)
    out = []
    for m in re.finditer(lang.abbreviation, text) if lang.abbreviation else ():
        word, ways = m.group(0), [("", m.group(0))]
        for i in range(1, 4):
            if len(word) - i >= 3 and all(c in lang.glued for c in word[:i]):
                ways.append((word[:i], word[i:]))
        out.append(ways)
    return out


def _letters(text: str) -> str:
    return "".join(c for c in text if c.isalpha())


def fits(short: str, phrase: str, src: str) -> bool:
    """Can `phrase` be what `short` stands for? Its letters are in the phrase in
    order, and its words begin with them, one at most excepted."""
    lang = languages.get(src)
    want, words = _letters(lang.fold(short)), [w for w in (_letters(lang.fold(x)) for x in phrase.split()) if w]
    if not want or not 2 <= len(words) <= len(want) + 1:
        return False
    rest = iter("".join(words))
    if not all(c in rest for c in want):
        return False
    at, odd = 0, 0
    for n, w in enumerate(words):
        starts = {w[0]} | ({w[1]} if len(w) > 2 and w[0] in lang.glued else set())
        here = next((i for i in range(at, len(want)) if want[i] in starts), None)
        if here is None or (n == 0 and here):
            if n == 0:
                return False
            odd += 1
        else:
            at = here + 1
    return odd <= 1


def explained(short: str, texts: list[str], src: str) -> str:
    """What the document itself says it stands for: "… Name Spelled Out (NSO)"
    or "NSO (Name Spelled Out)"; "" when it does not."""
    s, lang = re.escape(short), languages.get(src)
    for t in texts:
        for m in re.finditer(rf"\((?:[^()\s]+\s+){{0,2}}[\"'“”‘’«]?{s}[\"'“”‘’»]?\)", t):
            words = t[:m.start()].split()
            for k in range(2, len(_letters(short)) + 2):
                if k <= len(words) and fits(short, " ".join(words[-k:]), src):
                    said = " ".join(words[-k:]).strip(" ,.;:\"'“”")
                    joined = lang.fold(said[0]) != lang.fold(short[0]) and said[0] in lang.glued
                    return said[1:] if joined else said
        for m in re.finditer(rf"{s}\s*\(([^()]{{4,80}})\)", t):
            if fits(short, m.group(1), src):
                return m.group(1).strip()
    return ""


class Terms:
    """What was settled for a document, and what each of its sentences is told."""

    def __init__(self, src: str, tgt: str, terms: dict[str, Term] | None = None, subject: str = ""):
        self.src, self.tgt, self.terms, self.subject = src, tgt, terms or {}, subject

    def of(self, text: str) -> list[Term]:
        out = []
        for ways in found(text, self.src):
            t = next((self.terms[w] for _, w in ways if w in self.terms), None)
            if t and t not in out:
                out.append(t)
        return out

    def told(self, text: str) -> str:
        """What the model is told with this sentence; "" when there is nothing it needs."""
        return "; ".join(t.said() for t in self.of(text) if t.told)

    def dump(self) -> list[dict]:
        return [asdict(t) for t in sorted(self.terms.values(), key=lambda t: (not t.told, -t.count, t.short))]


def settle(texts: list[str], src: str, tgt: str, lists: Lists, ask: Callable[[str], str],
           yours: dict[str, str] | None = None) -> Terms:
    """`texts` are the document's sentences, plain. `ask` puts one question to
    the model. `yours`: what the user said one means ("" = leave it alone)."""
    yours = yours or {}
    listed: dict[str, list[Meaning]] = {}
    where: dict[tuple[str, ...], list[str]] = {}       # every reading of a word that means something -> its sentences
    for t in texts:
        for ways in found(t, src):
            for _, w in ways:
                if w not in listed:
                    said = explained(w, texts, src)
                    listed[w] = lists.meanings(w, src, tgt)
                    if said:
                        same = next((x for x in listed[w] if _same(x.text, said, src)), None)
                        listed[w] = [Meaning(said, same.gloss if same else "", IN_IT)]
            known = tuple(w for _, w in ways if listed[w] or w in yours)
            if known:
                where.setdefault(known, []).append(t)
    out = Terms(src, tgt)
    for words, at in where.items():
        options: list[tuple[str, Meaning]] = []
        for w, m in ((x, m) for x in words for m in listed[x]):
            if len(options) < OPTIONS and not any(_same(m.text, o.text, src) for _, o in options):
                options.append((w, m))
        mine, told = next((w for w in words if w in yours), None), True
        said = next(((w, m) for w, m in options if m.field == IN_IT), None)
        if mine:
            w, m, why = mine, Meaning(yours[mine]), "you"
        elif said:
            (w, m), why = said, "document"
        elif words[0] in out.terms and len(words) == 1:
            w, m, why = words[0], None, ""
        else:
            out.subject = out.subject or _subject(texts, src, ask)
            shown = list(dict.fromkeys(at))
            shown = shown if len(shown) <= SHOWN else [shown[0], shown[len(shown) // 2], shown[-1]]
            k = _known(words[0], [m for _, m in options], shown, src, ask)
            told = k is None
            if told:
                k = _choose(words[0], [m for _, m in options], shown, out.subject, ask)
            w, m, why = (*options[k], "list") if k is not None else (words[0], None, "")
            told = told and w not in languages.get(src).everyday
        if w in out.terms:
            out.terms[w].count += len(at)
        elif m and (m.text or why == "you"):            # (left alone by the user: still listed, to be changed back)
            out.terms[w] = Term(w, m.text, m.gloss, why, len(at), told and bool(m.text),
                                [o.text for _, o in options if o.text != m.text])
    return out


def _same(a: str, b: str, src: str) -> bool:
    """The same words, whatever is joined to the front of each ("the")."""
    lang = languages.get(src)

    def key(x):
        words = [_letters(lang.fold(w)) for w in x.split()]
        return [w[1:] if len(w) > 2 and w[0] in lang.glued else w for w in words if w]
    return key(a) == key(b)


def _subject(texts: list[str], src: str, ask) -> str:
    start = "\n".join(texts)[:START]
    return ask(f"Below is the start of a document in {languages.name(src)}. In ONE English line say its "
               "field, its topic and what kind of document it is. Nothing else.\n\n" + start).split("\n")[0].strip()


def _around(text: str, short: str, reach: int = 200) -> str:
    i = max(text.find(short), 0)
    return text[max(0, i - reach):i + reach]


def _close(said: str, meaning: str, src: str) -> bool:
    """Does an answer say this meaning, whatever the endings ("metres square")?"""
    lang = languages.get(src)

    def words(x):                      # each as it stands, and without what may be joined to its front
        got = [_letters(lang.fold(w)) for w in x.split()]
        return [{w, w[1:]} if len(w) > 3 and w[0] in lang.glued else {w} for w in got if len(w) > 1]
    a, b = words(said), words(meaning)
    return bool(b) and len(a) <= len(b) + 2 and all(
        any(w[:max(2, len(w) - 2)] == x[:max(2, len(w) - 2)] for x in set().union(*a) for w in ways) for ways in b)


def _known(short: str, options: list[Meaning], shown: list[str], src: str, ask) -> int | None:
    got = ask(f"Sentences from a {languages.name(src)} document:\n" + "\n".join(f"- {_around(t, short)}" for t in shown)
              + f"\n\nWhat does {short} stand for here? Answer with the words it abbreviates, in "
              f"{languages.name(src)}, and nothing else.")
    return next((i for i, m in enumerate(options) if _close(got, m.text, src)), None)


def _choose(short: str, options: list[Meaning], shown: list[str], subject: str, ask) -> int | None:
    lines = [f"{i}. {m.text}" + (f" = {m.gloss}" if m.gloss and m.gloss != m.text else "")
             + (f" [{m.field}]" if m.field else "") for i, m in enumerate(options, 1)]
    got = ask(f"Document: {subject}\nIt says:\n" + "\n".join(f"- {_around(t, short)}" for t in shown)
              + f"\n\nWhat does {short} stand for here?\n" + "\n".join(lines)
              + "\n0. something else (another meaning, a number, a letter, a name), or it is not clear"
              "\nAnswer with the number only.")
    n = re.search(r"\d+", got)
    k = int(n.group(0)) if n else 0
    return k - 1 if 1 <= k <= len(options) else None
