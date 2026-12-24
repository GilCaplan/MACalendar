"""A person's words on screen are TEXT, never markup (TASKS 64).

Qt reads any string that LOOKS like HTML as HTML: a QLabel's default format is
AutoText, and a tooltip is always rich-text detected. So a title such as
`<img src=...>` or `<a href=...>`, arriving from the phone, an upload, a synced
or shared calendar, would draw an image, a link or styled text. Anything that
shows a title, a name, notes or a place goes through here:

    plain(label)       the label shows its text verbatim (returns it, to chain)
    tip(text)          a tooltip string that shows `text` verbatim, line breaks kept
    esc(text)          for the few labels that ARE rich text on purpose: the
                       person's part, escaped, inside markup written here

`tests/unit/test_hostile_text_mac.py` builds the window on titles made of
markup and fails on any surface that renders it.
"""
from __future__ import annotations

import html
import unicodedata

from PyQt6.QtCore import Qt


def esc(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=False)


def plain(label):
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def tip(text) -> str:
    """Tooltips have no plain mode, so the text is escaped inside markup;
    an escaped string alone would show its `&lt;` entities."""
    if not text:
        return ""
    return "<qt>" + esc(text).replace("\n", "<br>") + "</qt>"


def rtl(text) -> bool:
    """Does it read right to left: by its first letter, as a paragraph does."""
    for ch in str(text or ""):
        way = unicodedata.bidirectional(ch)
        if way in ("R", "AL"):
            return True
        if way == "L":
            return False
    return False
