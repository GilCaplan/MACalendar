"""Plain text: line breaks, blank lines and indentation stay where they were.

A line is a segment, except in a file wrapped BY HAND (an old plain-text book,
an e-mail: every line broken near column 70). There a sentence runs over
several lines, and translating line by line cut each one in half (a public
Gutenberg text, 2026-12-11: 340 segments for a three-minute speech). Such
lines are joined into their paragraph, and the translation is wrapped again at
that paragraph's own width."""
from __future__ import annotations

import re
import textwrap

from assistant.features.translate import languages, markup
from assistant.features.translate.detect import decode_text
from assistant.features.translate.formats import Document
from assistant.features.translate.style import ORIGINAL, Style

#: a list item's mark: a bullet, "12." "a)" "iv." — not any short word before a
#: full stop, or a wrapped line opening "it. Anyone may…" broke its paragraph
ITEM = re.compile(r"\s*([-*•+>|#]|\(?(?:\d{1,3}|[^\W\d_]|[ivxIVX]{1,4})[.)])\s")

LOWER = re.compile(r"([^\W\d_]+)[,;:.]?(?:\s|$)")


#: a gap between a table's columns ("pyyaml tests        llvm/test/…"):
#: such a row is a line of its own, however it opens
COLUMN = re.compile(r"\S {3,}\S")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


class TextDoc(Document):
    def __init__(self, data: bytes):
        self.bom = data.startswith(b"\xef\xbb\xbf")
        text = decode_text(data)
        if text is None:
            raise ValueError("The text is in an encoding this tab cannot read.")
        text = text.lstrip("﻿")          # the translation is written as UTF-8
        self.lines = re.split(r"(\r\n|\n|\r)", text)   # line, break, line, break, …
        self.width = self._width(self.lines[::2])
        self.column = self._columns() if self.width else {}
        self.index: list[tuple[int, int, str, str]] = []   # first line, last line, lead, trail
        self.segments: list[str] = []
        i = 0
        while i < len(self.lines):
            line = self.lines[i]
            last = i
            while self.width and last + 2 < len(self.lines) and self._goes_on(last):
                last += 2
            parts = [self.lines[k].strip() for k in range(i, last + 1, 2)]
            core = languages.together(" ".join(parts))
            if re.search(r"[^\W\d_]", core):
                end = self.lines[last]
                self.index.append((i, last, line[: len(line) - len(line.lstrip())],
                                   end[len(end.rstrip()):]))
                self.segments.append(markup.escape(core))
            i = last + 2

    @staticmethod
    def _width(lines: list[str]) -> int:
        """The column a hand-wrapped file breaks at, or 0 for any other file."""
        inside = [len(a.rstrip()) for a, b in zip(lines, lines[1:]) if a.strip() and b.strip()]
        if len(inside) < 3:
            return 0
        w = sorted(inside)[int(0.85 * (len(inside) - 1))]     # not the max: one long header is not the column
        near = sum(n > 0.8 * w for n in inside)
        return w if 40 <= w <= 100 and near >= 0.6 * len(inside) else 0

    def _columns(self) -> dict[int, int]:
        """The column each paragraph is wrapped at. A section wrapped narrower
        than the file (a speech quoted inside a licence) ended its lines early
        against the file's column, so one paragraph came out as pieces that
        start mid-sentence. A block of 3+ lines, all but its last near its
        widest, is wrapped at that width; any other line keeps the file's."""
        out, block = {}, []
        for k in range(0, len(self.lines) + 1, 2):
            line = self.lines[k] if k < len(self.lines) else ""
            if line.strip() and not ITEM.match(line):
                block.append(k)
                continue
            lens = [len(self.lines[j].rstrip()) for j in block]
            if len(lens) >= 3 and max(lens) >= 40 and all(n > 0.75 * max(lens) for n in lens[:-1]) \
                    and len({_indent(self.lines[j]) for j in block}) == 1:
                out.update(dict.fromkeys(block, min(self.width, max(lens))))
            block = []
        return out

    def _goes_on(self, i: int) -> bool:
        a, b = self.lines[i].rstrip(), self.lines[i + 2]
        if not a.strip() or not b.strip() or ITEM.match(b):
            return False
        if len(a) + 1 + len(languages.apart(b).split()[0]) > self.column.get(i, self.width) - 4:
            return True
        # a line at the same indent opening on a lower-case word (not an
        # address: "http://", "name@") goes on the sentence above it
        word = LOWER.match(b.lstrip())
        return bool(word and word.group(1).islower() and _indent(a) == _indent(b)
                    and not COLUMN.search(a.strip()) and not COLUMN.search(b.strip()))

    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL,
                src: str | None = None) -> bytes:
        lines = list(self.lines)
        for (i, last, lead, trail), t in zip(self.index, translations):
            new = markup.plain(t)
            if last > i:
                br = self.lines[i + 1]
                wide = max(len(self.lines[k].rstrip()) for k in range(i, last + 1, 2))
                new = (br + lead).join(textwrap.wrap(new, max(20, wide - len(lead)),
                                                     break_long_words=not languages.get(tgt).script.spaced, break_on_hyphens=False))
            lines[i] = lead + new + trail
            for k in range(i + 1, last + 1):
                lines[k] = ""
        out = "".join(lines).encode("utf-8")
        return (b"\xef\xbb\xbf" + out) if self.bom else out
