"""A document's BRIEF: what kind of document it is, and how the words that a
translator could get wrong out of context are translated in it.

Each passage is translated alone, with its neighbours as context, so a word
that only the document as a whole explains came out in its everyday sense,
and differently from one passage to the next: in a table of results one word
came out three ways, one of them a grammar term, and a column heading as a
job. (For example: in a league table "ניקוד" is points and "מחזור" a round,
not vowel marks and recycling.) One question about the whole document
settles them once, so every passage says the same.

The answer is held to the document: a term the text does not contain is
dropped, and so is one "translated" as itself. A passage is told only the
terms it contains, the same way it is told an abbreviation's meaning.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.features.translate import languages

#: how much of the document the question shows, in characters
SAMPLE = 6000
#: the most terms kept
MOST = 12

PROMPT = ("Below is a {s} document about to be translated into {t}, one passage at a time. "
          "Write a brief for the translator, in English, and nothing else:\n"
          "SUBJECT: <one line: what kind of document this is, its field, and who it is for>\n"
          "Then up to {most} lines, one per word or phrase of the document that a translator "
          "could get wrong without knowing the whole document (ambiguous, technical, a heading "
          "or label that recurs), with the meaning it has in THIS document:\n"
          "TERM: <the {s} words exactly as written in the document> = <their {t} translation>\n\n"
          "{text}")


@dataclass
class Brief:
    subject: str = ""
    terms: dict[str, str] = field(default_factory=dict)

    def told(self, item: str) -> str:
        """The terms this passage contains, as "term = translation; ..."."""
        return "; ".join(f"{k} = {v}" for k, v in self.terms.items() if _has(item, k))

    def said(self) -> str:
        return self.subject + (f" ({len(self.terms)} terms)" if self.terms else "")


def _has(text: str, words: str) -> bool:
    """`words` stand in `text` as whole words (a Hebrew prefix letter allowed)."""
    return bool(re.search(rf"(?:(?<![^\W_])|(?<![^\W_])[והבלמשכ]{{1,3}}){re.escape(words)}(?![^\W_])", text))


def parse(answer: str, text: str, src: str, tgt: str, known: set[str] = frozenset()) -> Brief:
    """The model's brief, held to the document: SUBJECT kept as one line; a TERM
    kept only when its source words are in `text`, in the source language,
    its translation is something else, and it is not in `known` (the
    abbreviations the terms step already settled, which keep that meaning)."""
    out = Brief()
    for line in answer.splitlines():
        line = line.replace("*", "").strip().strip("-• ").strip()
        m = re.match(r"(?i)subject\s*:\s*(.+)", line)
        if m and not out.subject:
            out.subject = m.group(1).strip()[:200]
            continue
        m = re.match(r"(?i)term\s*:\s*(.+?)\s*=\s*(.+)", line)
        if not m or len(out.terms) >= MOST:
            continue
        k, v = m.group(1).strip(" \"'«»“”<>"), m.group(2).strip(" \"'«»“”<>")
        # a translation, not a gloss: "Final for now (provisional)" went into
        # the text with its brackets
        v = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", v).strip(" \"'«»“”<>")
        if k and v and k != v and k not in out.terms and k not in known and _has(text, k) \
                and languages.surely(k, src, (src, tgt)) and not languages.surely(v, src, (src, tgt)):
            out.terms[k] = v[:80]
    return out


def make(texts: list[str], src: str, tgt: str, ask: Callable[..., str],
         known: set[str] = frozenset()) -> Brief:
    """Ask once about the document's start (up to SAMPLE characters; a first
    passage longer than that is cut, not skipped)."""
    sample, n = [], 0
    for t in dict.fromkeys(x.strip() for x in texts if x.strip()):
        if n + len(t) > SAMPLE:
            break
        sample.append(t)
        n += len(t)
    if not sample:
        first = next((x.strip() for x in texts if x.strip()), "")
        if not first:
            return Brief()
        sample = [first[:SAMPLE]]
    whole = "\n".join(texts)
    question = PROMPT.format(s=languages.name(src), t=languages.name(tgt), most=MOST, text="\n".join(sample))
    return parse(ask(question, length=500), whole, src, tgt, known)
