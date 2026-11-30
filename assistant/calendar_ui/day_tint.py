"""Each kind of Jewish day tinted, the whole day, on the Mac's calendar (TASKS 78).

The colours and kinds are `observance.display_kind` / `day_colors()`: the
same answer the phone gets from `GET /observance/days`. Display only: what the
engine may book on the day is the Q60 switches' business, not this.
"""
from __future__ import annotations

import datetime

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QColor, QPainter


def enabled(hebrew_config) -> bool:
    """On with the Jewish calendar's holidays, unless tint_days is turned off."""
    return bool(hebrew_config and getattr(hebrew_config, "show_holidays", False)
                and getattr(hebrew_config, "tint_days", True))


def colors_for(start: datetime.date, end: datetime.date, israel: bool = True) -> dict[datetime.date, str]:
    """date -> "#rrggbb" for every tinted day in [start, end]; ordinary days absent."""
    from assistant import observance as ob
    colors = ob.day_colors()
    out, cur = {}, start
    while cur <= end:
        c = colors.get(ob.display_kind(cur, israel), "")
        if c:
            out[cur] = c
        cur += datetime.timedelta(days=1)
    return out


def paint(painter: QPainter, rect: QRect, color: str, dark: bool) -> None:
    """A faint wash of the day's colour: the events stay readable on it."""
    if not color:
        return
    c = QColor(color)
    if not c.isValid():
        return
    c.setAlpha(64 if dark else 40)
    painter.fillRect(rect, c)
