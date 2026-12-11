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

from assistant.features.translate import markup
from assistant.features.translate.detect import decode_text
from assistant.features.translate.style import ORIGINAL, Style

ITEM = re.compile(r"\s*([-*•+>|#]|\(?\w{1,3}[.)])\s")


class TextDoc:
    def __init__(self, data: bytes):
        self.bom = data.startswith(b"\xef\xbb\xbf")
        text = decode_text(data)
        if text is None:
            raise ValueError("The text is in an encoding this tab cannot read.")
        text = text.lstrip("﻿")          # the translation is written as UTF-8
        self.lines = re.split(r"(\r\n|\n|\r)", text)   # line, break, line, break, …
        self.width = self._width(self.lines[::2])
        self.index: list[tuple[int, int, str, str]] = []   # first line, last line, lead, trail
        self.segments: list[str] = []
        i = 0
        while i < len(self.lines):
            line = self.lines[i]
            last = i
            while self.width and last + 2 < len(self.lines) and self._goes_on(last):
                last += 2
            parts = [self.lines[k].strip() for k in range(i, last + 1, 2)]
            core = " ".join(parts)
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

    def _goes_on(self, i: int) -> bool:
        a, b = self.lines[i].rstrip(), self.lines[i + 2]
        if not a.strip() or not b.strip() or ITEM.match(b):
            return False
        return len(a) + 1 + len(b.split()[0]) > self.width - 4

    def rebuild(self, translations: list[str], tgt: str, style: Style = ORIGINAL,
                src: str | None = None) -> bytes:
        lines = list(self.lines)
        for (i, last, lead, trail), t in zip(self.index, translations):
            new = markup.plain(t)
            if last > i:
                br = self.lines[i + 1]
                wide = max(len(self.lines[k].rstrip()) for k in range(i, last + 1, 2))
                new = (br + lead).join(textwrap.wrap(new, max(20, wide - len(lead)),
                                                     break_long_words=False, break_on_hyphens=False))
            lines[i] = lead + new + trail
            for k in range(i + 1, last + 1):
                lines[k] = ""
        out = "".join(lines).encode("utf-8")
        return (b"\xef\xbb\xbf" + out) if self.bom else out
