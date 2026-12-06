"""A preview of one overlap layout, for Settings ▸ Appearance ▸ Overlapping
events (Gil, 2026-12-06: "configurable with all 4 options, like the
microphone"). It draws a sample Sunday with the real `stacked_layout`, so the
tile is what the calendar will do, not a picture of it."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QWidget

from assistant.calendar_ui.stack_layout import stacked_layout

#: work hours with three short things on it, as in the picks page
SAMPLE = [
    {"title": "Work hours", "start_time": "09:00", "end_time": "17:00", "color": "#2563eb"},
    {"title": "Standup", "start_time": "09:00", "end_time": "10:00", "color": "#3b82f6"},
    {"title": "Lunch", "start_time": "13:00", "end_time": "14:30", "color": "#e84393"},
    {"title": "Call", "start_time": "16:00", "end_time": "16:30", "color": "#f59e0b"},
]


def _min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


class OverlapTile(QWidget):
    def __init__(self, mode: str, parent=None) -> None:
        super().__init__(parent)
        self.mode = mode
        self.setFixedSize(150, 96)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event):                       # noqa: N802 - Qt's name
        from assistant.calendar_ui import styles as _styles
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0f2e2b"))
        hh = self.height() / 9.0                       # 9a..6p
        evs = [{**e, "start_time": f"{_min(e['start_time']) // 60 - 9:02d}:{_min(e['start_time']) % 60:02d}",
                "end_time": f"{_min(e['end_time']) // 60 - 9:02d}:{_min(e['end_time']) % 60:02d}"} for e in SAMPLE]
        placed = stacked_layout(evs, self.width(), hh, 8, 4, 4, 10, _min, read_step=40, mode=self.mode)
        f = QFont(self.font())
        f.setPixelSize(8)
        f.setBold(True)
        p.setFont(f)
        for pl in placed:
            r = QRectF(pl.x, pl.top, pl.w, pl.height)
            p.setPen(QColor("#0f2e2b"))
            p.setBrush(QColor(pl.event["color"]))
            p.drawRoundedRect(r, 2.5, 2.5)
            p.setPen(QColor(_styles.on_color(pl.event["color"])))
            if pl.band:
                p.save()
                p.translate(r.center().x() + 3, r.bottom() - 4)
                p.rotate(-90)
                p.drawText(0, 0, pl.event["title"])
                p.restore()
                continue
            text_w = (pl.strip or pl.w) - 6
            label = p.fontMetrics().elidedText(pl.event["title"], Qt.TextElideMode.ElideRight, int(text_w))
            p.drawText(QRectF(r.x() + 3, r.y() + pl.label_top + 1, text_w, 10),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, label)
        p.end()
