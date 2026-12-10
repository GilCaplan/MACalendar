"""Plain text: every non-blank line is a segment; line breaks, blank lines,
indentation and the file's encoding marks stay exactly where they were."""
from __future__ import annotations

import re

from assistant.features.translate import markup
from assistant.features.translate.detect import decode_text


class TextDoc:
    def __init__(self, data: bytes):
        self.bom = data.startswith(b"\xef\xbb\xbf")
        text = decode_text(data)
        if text is None:
            raise ValueError("The text is in an encoding this tab cannot read.")
        text = text.lstrip("\ufeff")          # the translation is written as UTF-8
        self.lines = re.split(r"(\r\n|\n|\r)", text)   # keeps the separators
        self.index: list[tuple[int, str, str]] = []
        self.segments: list[str] = []
        for i in range(0, len(self.lines), 2):
            line = self.lines[i]
            core = line.strip()
            if not re.search(r"[^\W\d_]", core):
                continue
            lead = line[: len(line) - len(line.lstrip())]
            trail = line[len(line.rstrip()):]
            self.index.append((i, lead, trail))
            self.segments.append(markup.escape(core))

    def rebuild(self, translations: list[str], tgt: str) -> bytes:
        lines = list(self.lines)
        for (i, lead, trail), t in zip(self.index, translations):
            lines[i] = lead + markup.plain(t) + trail
        out = "".join(lines).encode("utf-8")
        return (b"\xef\xbb\xbf" + out) if self.bom else out
