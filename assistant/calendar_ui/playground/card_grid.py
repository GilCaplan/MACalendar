"""The cards of a tab laid out as a grid of capped width (critique #7, Gil
2026-12-24): as many columns as fit at CARD_MIN each, every card no wider
than CARD_MAX, a row as tall as its tallest card; a heading (or anything
added with `full=True`) takes a row of its own. Two cards at 1,920 points
used to be 800 points wide, a label at one edge and its value at the other."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, QSize
from PyQt6.QtWidgets import QLayout, QWidgetItem

#: the narrowest a card is drawn before the grid drops a column, and the widest
CARD_MIN = 300
CARD_MAX = 420


class CardGrid(QLayout):
    def __init__(self, parent=None, spacing: int = 12):
        super().__init__(parent)
        self._items: list = []
        self._full: set[int] = set()            # ids of items that take a row of their own
        self._gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    # -- QLayout
    def addItem(self, item):                       # noqa: N802 - Qt's name
        self._items.append(item)

    def add(self, widget, *, full: bool = False) -> None:
        item = QWidgetItem(widget)
        self.addChildWidget(widget)
        self._items.append(item)
        if full:
            self._full.add(id(item))
        self.invalidate()

    def count(self):
        return len(self._items)

    def itemAt(self, i):                           # noqa: N802 - Qt's name
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):                           # noqa: N802 - Qt's name
        if 0 <= i < len(self._items):
            item = self._items.pop(i)
            self._full.discard(id(item))
            return item
        return None

    def hasHeightForWidth(self):                   # noqa: N802 - Qt's name
        return True

    def heightForWidth(self, width):               # noqa: N802 - Qt's name
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect):                   # noqa: N802 - Qt's name
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self):                            # noqa: N802 - Qt's name
        return QSize(CARD_MAX, self.heightForWidth(CARD_MAX))

    def minimumSize(self):                         # noqa: N802 - Qt's name
        return QSize(min(CARD_MIN, 240), 0)

    # -- the grid
    def columns(self, width: int) -> tuple[int, int]:
        """(how many columns, each card's width) at this width."""
        cols = max(1, (width + self._gap) // (CARD_MIN + self._gap))
        each = min(CARD_MAX, (width - self._gap * (cols - 1)) // cols)
        return cols, max(each, 1)

    @staticmethod
    def _height(item, width: int) -> int:
        h = item.heightForWidth(width) if item.hasHeightForWidth() else -1
        return max(h, item.minimumSize().height(), 0 if h > 0 else item.sizeHint().height())

    def _place(self, rect, move: bool) -> int:
        cols, each = self.columns(rect.width())
        y = rect.y()
        row: list = []

        def flush(y: int) -> int:
            if not row:
                return y
            tall = max(self._height(it, each) for it in row)
            if move:
                for n, it in enumerate(row):
                    it.setGeometry(QRect(QPoint(rect.x() + n * (each + self._gap), y), QSize(each, tall)))
            row.clear()
            return y + tall + self._gap

        for it in self._items:
            if it.widget() is not None and it.widget().isHidden():
                continue
            if id(it) in self._full:
                y = flush(y)
                h = self._height(it, rect.width())
                if move:
                    it.setGeometry(QRect(QPoint(rect.x(), y), QSize(rect.width(), h)))
                y += h + self._gap
                continue
            row.append(it)
            if len(row) == cols:
                y = flush(y)
        y = flush(y)
        return max(0, y - rect.y() - self._gap)
