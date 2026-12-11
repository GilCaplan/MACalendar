"""Pages on the Translate tab: one you can zoom into, and the documents of a
project with every page you can take out before translating."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui.scrollbars import own_scrollbars

ZOOMS = (1.0, 1.25, 1.5, 2.0, 3.0, 4.0)
THUMB = QSize(104, 146)


def page_ranges(pages: list[int]) -> str:
    """[0, 1, 2, 5] -> "1-3, 6"."""
    out: list[list[int]] = []
    for p in sorted(pages):
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return ", ".join(str(a + 1) if a == b else f"{a + 1}-{b + 1}" for a, b in out)


def read_ranges(text: str, count: int) -> list[int] | None:
    """"1-3, 6" -> [0, 1, 2, 5]; None when it is not a list of this document's pages."""
    out: set[int] = set()
    for piece in text.replace("–", "-").replace(";", ",").split(","):
        piece = piece.strip()
        if not piece:
            continue
        a, dash, b = (x.strip() for x in piece.partition("-"))
        if not a.isdecimal() or (dash and not b.isdecimal()):
            return None
        lo, hi = int(a), int(b) if dash else int(a)
        if not 1 <= lo <= hi <= count:
            return None
        out.update(range(lo - 1, hi))
    return sorted(out) or None


class _PageArea(QScrollArea):
    """Wheel with Ctrl zooms, dragging moves the page, a double click zooms in
    where you clicked and back out."""
    zoom_step = pyqtSignal(int, QPoint)                # in or out, with the pointer here
    zoom_toggle = pyqtSignal(QPoint)

    def __init__(self):
        super().__init__()
        self._grab: QPoint | None = None

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_step.emit(1 if e.angleDelta().y() > 0 else -1, e.position().toPoint())
            e.accept()
            return
        super().wheelEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._grab = e.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            at = e.position().toPoint()
            d, self._grab = at - self._grab, at
            for bar, by in ((self.horizontalScrollBar(), d.x()), (self.verticalScrollBar(), d.y())):
                bar.setValue(bar.value() - by)

    def mouseReleaseEvent(self, e):
        self._grab = None
        self.viewport().unsetCursor()

    def mouseDoubleClickEvent(self, e):
        self.zoom_toggle.emit(e.position().toPoint())


class PagePreview(QFrame):
    """A captioned page. Fitted to its space, or zoomed in and moved about."""
    zoom_step = pyqtSignal(int, QPoint)
    zoom_toggle = pyqtSignal(QPoint)
    moved = pyqtSignal(float, float)                   # where it is scrolled to, 0-1 each way

    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("translatePage")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.caption = QLabel(caption)
        self.caption.setObjectName("translateCaption")
        lay.addWidget(self.caption)
        self.image = QLabel()
        self.image.setObjectName("translatePageImage")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        self.area = _PageArea()
        self.area.setObjectName("translatePageArea")
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setWidgetResizable(True)
        self.area.setMinimumSize(QSize(160, 220))
        self.area.setWidget(self.image)
        self.area.setToolTip("Double-click to zoom in and out, or turn the wheel with Ctrl held. Drag to move.")
        own_scrollbars(self.area)
        self.area.zoom_step.connect(self.zoom_step)
        self.area.zoom_toggle.connect(self.zoom_toggle)
        for bar in (self.area.horizontalScrollBar(), self.area.verticalScrollBar()):
            bar.valueChanged.connect(self._scrolled)
        lay.addWidget(self.area, 1)
        self._pm: QPixmap | None = None
        self.zoom = 1.0
        self._quiet = False

    def pixmap(self):
        return self.image.pixmap()

    def clear(self):
        self._pm = None
        self.image.clear()

    def setText(self, text: str):
        self._pm = None
        self.area.setWidgetResizable(True)
        self.image.setText(text)

    def setPixmap(self, pm: QPixmap):
        self._pm = pm
        self._fit()

    def wanted_width(self) -> int:
        """Dots across to ask for, so a zoomed page is sharp, not enlarged."""
        return int(min(4000, max(700, self.area.viewport().width() * self.zoom * self.devicePixelRatioF())))

    def set_zoom(self, zoom: float, held: tuple | None = None) -> None:
        """`held` (from `under`) stays where it is; without one, the middle does."""
        at = self.position()
        self.zoom = zoom
        self._fit()
        if held is None:
            self.move_to(*at)
            return
        (x, y), (px, py) = held
        self._quiet = True
        pm, label = self.image.pixmap(), self.image
        for bar, part, size, whole, p in (
                (self.area.horizontalScrollBar(), x, pm.width(), label.width(), px),
                (self.area.verticalScrollBar(), y, pm.height(), label.height(), py)):
            bar.setValue(round((whole - size) / 2 + part * size - p))
        self._quiet = False

    def under(self, at: QPoint) -> tuple | None:
        """What of the page is under the pointer: (its share of the page each
        way, where that is in the window)."""
        pm = self.image.pixmap()
        if pm is None or pm.isNull():
            return None
        p = self.image.mapFrom(self.area.viewport(), at)
        x = (p.x() - (self.image.width() - pm.width()) / 2) / pm.width()
        y = (p.y() - (self.image.height() - pm.height()) / 2) / pm.height()
        return (min(1, max(0, x)), min(1, max(0, y))), (at.x(), at.y())

    def position(self) -> tuple[float, float]:
        """The middle of what is on show, as a share of the page."""
        out = []
        for bar in (self.area.horizontalScrollBar(), self.area.verticalScrollBar()):
            whole = bar.maximum() + bar.pageStep()
            out.append((bar.value() + bar.pageStep() / 2) / whole if bar.maximum() else 0.5)
        return out[0], out[1]

    def move_to(self, x: float, y: float) -> None:
        self._quiet = True
        for bar, v in ((self.area.horizontalScrollBar(), x), (self.area.verticalScrollBar(), y)):
            bar.setValue(round(v * (bar.maximum() + bar.pageStep()) - bar.pageStep() / 2))
        self._quiet = False

    def _scrolled(self):
        if not self._quiet and self.zoom > 1:
            self.moved.emit(*self.position())

    def _fit(self):
        if self._pm is None or self._pm.isNull():
            return
        room = self.area.maximumViewportSize()
        size = self._pm.size().scaled(max(50, room.width() - 8), max(50, room.height() - 8),
                                      Qt.AspectRatioMode.KeepAspectRatio)
        if self.zoom > 1:
            size = QSize(round(size.width() * self.zoom), round(size.height() * self.zoom))
        pm = self._pm.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._quiet = True
        self.area.setWidgetResizable(self.zoom <= 1)
        self.image.setPixmap(pm)
        if self.zoom > 1:
            self.image.resize(max(pm.width(), room.width()), max(pm.height(), room.height()))
        self._quiet = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class PartCard(QFrame):
    """One document of a project: its name, its pages, and what goes in. A click
    on a page takes it out, another puts it back."""
    changed = pyqtSignal()
    remove = pyqtSignal(int)
    shift = pyqtSignal(int, int)                       # part id, -1 up or 1 down
    look_at = pyqtSignal(int, int)                     # part id, page
    refused = pyqtSignal(str)                          # why a choice was not taken

    def __init__(self, part: dict, first: bool, last: bool, alone: bool, accent: str):
        super().__init__()
        self.setObjectName("translateCard")
        self.part, self.accent = part, accent
        n = part["count"]
        self.kept = set(range(n)) if part["pages"] is None else set(part["pages"])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(6)
        name = QLabel(part["name"])
        name.setObjectName("translateJobName")
        name.setToolTip(part["name"])
        head.addWidget(name, 1)
        self.count = QLabel("")
        self.count.setObjectName("translateMuted")
        head.addWidget(self.count)
        self.up, self.down = QPushButton("↑"), QPushButton("↓")
        for b, step, off, tip in ((self.up, -1, first, "Earlier in the translation"),
                                  (self.down, 1, last, "Later in the translation")):
            b.setFixedWidth(32)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setEnabled(not off)
            b.setVisible(not alone)
            b.clicked.connect(lambda _c=False, s=step: self.shift.emit(part["id"], s))
            head.addWidget(b)
        self.take_out = QPushButton("Remove")
        self.take_out.setToolTip("Take this document out of the project")
        self.take_out.setVisible(not alone)
        self.take_out.clicked.connect(lambda: self.remove.emit(part["id"]))
        head.addWidget(self.take_out)
        lay.addLayout(head)
        if part["error"]:
            err = QLabel(part["error"])
            err.setObjectName("translateStatus")
            err.setWordWrap(True)
            lay.addWidget(err)
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = QLabel("Pages to translate")
        lab.setObjectName("translateMuted")
        row.addWidget(lab)
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("1-3, 6")
        self.ranges.setToolTip("Type the pages to keep, for example 1-3, 6. Or click a page below to take it out.")
        self.ranges.setMaximumWidth(220)
        self.ranges.editingFinished.connect(self._typed)
        row.addWidget(self.ranges)
        self.all_btn = QPushButton("All pages")
        self.all_btn.clicked.connect(lambda: self._keep(set(range(n))))
        row.addWidget(self.all_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.pages = QListWidget()
        self.pages.setObjectName("translateThumbs")
        self.pages.setViewMode(QListView.ViewMode.IconMode)
        self.pages.setResizeMode(QListView.ResizeMode.Adjust)
        self.pages.setMovement(QListView.Movement.Static)
        self.pages.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.pages.setIconSize(THUMB)
        self.pages.setGridSize(QSize(THUMB.width() + 20, THUMB.height() + 34))
        self.pages.setToolTip("Click a page to take it out or put it back. Right-click to look at it closely.")
        self.pages.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pages.customContextMenuRequested.connect(self._look)
        own_scrollbars(self.pages)
        self._pm: dict[int, QPixmap] = {}
        for i in range(n):
            it = QListWidgetItem(str(i + 1))
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.pages.addItem(it)
        self.pages.itemClicked.connect(lambda it: self._toggle(self.pages.row(it)))
        self.pages.setFixedHeight(THUMB.height() + 52 if n <= 6 else 2 * (THUMB.height() + 40))
        self.pages.setVisible(n > 0)
        for w in (lab, self.ranges, self.all_btn):
            w.setVisible(n > 1)
        lay.addWidget(self.pages)
        self._show()

    def _look(self, at) -> None:
        it = self.pages.itemAt(at)
        if it is not None:
            self.look_at.emit(self.part["id"], self.pages.row(it))

    def _toggle(self, i: int) -> None:
        self._keep(self.kept ^ {i})

    def _typed(self) -> None:
        got = read_ranges(self.ranges.text(), self.part["count"])
        if got is None:
            self._show()                               # not pages of this document: back to what it was
            self.refused.emit(f"Type pages from 1 to {self.part['count']}, for example 1-3, 6.")
        elif set(got) != self.kept:
            self._keep(set(got))

    def _keep(self, kept: set[int]) -> None:
        if not kept or kept == self.kept:
            self._show()
            if not kept:
                self.refused.emit("At least one page stays. To leave out the whole document, remove or delete it.")
            return
        self.kept = kept
        self._show()
        self.changed.emit()

    def _show(self) -> None:
        n = self.part["count"]
        self.ranges.setText(page_ranges(sorted(self.kept)))
        self.count.setText("" if not n else f"{n} page{'s' * (n != 1)}" if len(self.kept) == n
                           else f"{len(self.kept)} of {n} pages")
        self.all_btn.setEnabled(len(self.kept) < n)
        for i in range(n):
            self._paint(i)

    def set_page(self, i: int, pm: QPixmap) -> None:
        self._pm[i] = pm
        self._paint(i)

    def _paint(self, i: int) -> None:
        it, out = self.pages.item(i), i not in self.kept
        it.setText(f"{i + 1} · left out" if out else str(i + 1))
        canvas = QPixmap(THUMB)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pm = self._pm.get(i)
        box = canvas.rect().adjusted(1, 1, -1, -1)
        if pm is not None and not pm.isNull():
            s = pm.scaled(box.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            box = s.rect().translated((THUMB.width() - s.width()) // 2, THUMB.height() - s.height())       # on its number
            p.setOpacity(0.25 if out else 1.0)
            p.drawPixmap(box.topLeft(), s)
            p.setOpacity(1.0)
        p.setPen(QPen(QColor("#d9534f" if out else self.accent), 1.5))
        p.drawRect(box.adjusted(0, 0, -1, -1))
        if out:
            p.setPen(QPen(QColor("#d9534f"), 4))
            c, r = box.center(), 18
            p.drawLine(c.x() - r, c.y() - r, c.x() + r, c.y() + r)
            p.drawLine(c.x() - r, c.y() + r, c.x() + r, c.y() - r)
        p.end()
        it.setIcon(QIcon(canvas))

    def choice(self) -> dict:
        n = self.part["count"]
        return {"id": self.part["id"], "pages": None if len(self.kept) == n else sorted(self.kept)}


class DraftPanel(QWidget):
    """A project before it is translated: its documents, their pages, Translate."""
    add = pyqtSignal()
    start = pyqtSignal(bool)                           # joined into one?
    arranged = pyqtSignal(list)
    delete = pyqtSignal()
    back = pyqtSignal()                                # leave the finished translation as it was
    look_at = pyqtSignal(int, int)
    refused = pyqtSignal(str)
    kinds_changed = pyqtSignal()                       # what it can come back as may be different now

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 0, 0, 0)
        lay.setSpacing(10)
        head = QHBoxLayout()
        self.title = QLabel("")
        self.title.setObjectName("translateJobTitle")
        head.addWidget(self.title, 1)
        self.back_btn = QPushButton("‹ Back to the translation")
        self.back_btn.setToolTip("Leave the translation as it is")
        self.back_btn.clicked.connect(lambda: self.back.emit())
        self.back_btn.hide()
        head.addWidget(self.back_btn)
        self.add_btn = QPushButton("Add documents…")
        self.add_btn.clicked.connect(lambda: self.add.emit())
        self.del_btn = QPushButton("Delete")
        self.del_btn.clicked.connect(lambda: self.delete.emit())
        for b in (self.add_btn, self.del_btn):
            head.addWidget(b)
        lay.addLayout(head)
        self.hint = QLabel("")
        self.hint.setObjectName("translateMuted")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self.area = QScrollArea()
        self.area.setObjectName("translateParts")
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        own_scrollbars(self.area)
        lay.addWidget(self.area, 1)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.joined = QRadioButton("Join into one file")
        self.apart = QRadioButton("A translation for each")
        for b, on in ((self.joined, True), (self.apart, False)):
            b.clicked.connect(lambda _c=False, j=on: self._join(j))
            foot.addWidget(b)
        foot.addStretch(1)
        self.go = QPushButton("Translate")
        self.go.setObjectName("translatePrimary")
        self.go.clicked.connect(lambda: self.start.emit(self.joined.isChecked()))
        foot.addWidget(self.go)
        lay.addLayout(foot)
        for b in (self.back_btn, self.add_btn, self.del_btn, self.joined, self.apart, self.go):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cards: list[PartCard] = []
        self.joined.setChecked(True)

    def _join(self, joined: bool) -> None:
        self.joined.setChecked(joined)
        self.apart.setChecked(not joined)
        self._explain()
        self.kinds_changed.emit()

    def show_parts(self, name: str, parts: list[dict], accent: str) -> None:
        self.title.setText(name)
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(10)
        self.cards = []
        for i, p in enumerate(parts):
            card = PartCard(p, i == 0, i == len(parts) - 1, len(parts) == 1, accent)
            card.changed.connect(self._changed)
            card.remove.connect(self._remove)
            card.shift.connect(self._shift)
            card.look_at.connect(self.look_at)
            card.refused.connect(self.refused)
            self.cards.append(card)
            col.addWidget(card)
        col.addStretch(1)
        at = self.area.verticalScrollBar().value()
        self.area.setWidget(body)
        self.area.verticalScrollBar().setValue(at)
        self.go.setEnabled(not any(p["error"] for p in parts))
        self._explain()
        self.kinds_changed.emit()

    def kinds(self) -> list[str]:
        """What is translated, as kinds of file: pages picked or joined are a PDF."""
        kinds = ["pdf" if c.choice()["pages"] is not None else c.part["fmt"] for c in self.cards]
        return ["pdf"] if len(kinds) > 1 and self.joined.isChecked() else kinds

    def _explain(self) -> None:
        many = len(self.cards) > 1
        for b in (self.joined, self.apart):
            b.setVisible(many)
        some = any(c.choice()["pages"] is not None for c in self.cards)
        if any(c.part["error"] for c in self.cards):
            text = ("One of these cannot be opened. Remove it to go on." if many else
                    "This document cannot be opened. Delete it, or add another and remove this one.")
        elif not self.back_btn.isHidden():
            text = "The translation you have stays until you press Translate. Click a page to leave it out."
        elif many and self.joined.isChecked():
            text = "Nothing is translated yet. These documents are joined in this order into one translation."
        elif some and not all(c.part["fmt"] == "pdf" for c in self.cards):
            text = "Nothing is translated yet. With pages left out, a document comes back as a PDF."
        else:
            text = ("Nothing is translated yet. Click a page to leave it out, right-click to see it large, "
                    "then press Translate.")
        self.hint.setText(text)

    def choices(self) -> list[dict]:
        return [c.choice() for c in self.cards]

    def _changed(self) -> None:
        self._explain()
        self.kinds_changed.emit()
        self.arranged.emit(self.choices())

    def _remove(self, pid: int) -> None:
        self.arranged.emit([c for c in self.choices() if c["id"] != pid])

    def _shift(self, pid: int, step: int) -> None:
        order = self.choices()
        i = next(k for k, c in enumerate(order) if c["id"] == pid)
        order.insert(max(0, i + step), order.pop(i))
        self.arranged.emit(order)
