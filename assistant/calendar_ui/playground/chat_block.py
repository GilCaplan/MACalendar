"""Ask's `chat` block on the desktop (T25): the conversation, a box to ask at
the bottom, and the data a question can be asked with, picked by hand.

The look is Gil's picks of 2026-12-21: one bar on top, the question in a solid
bubble, the last three steps while it works (all of them, with their details,
when opened), an answer as a sentence with its days a press away, and what to
ask next. Every word of the steps is the server's (`features/ask/progress.py`).

Registered with the other blocks; `blocks.py` imports this file at its end.
The phone's twin is `PlayChat` (PlaygroundBlocks.swift).
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable

from PyQt6.QtCore import QDate, QEvent, QObject, QRectF, QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QFontMetrics, QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from assistant import magic_words
from assistant.calendar_ui import icons
from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.playground.blocks import BlockView, _Flow, _soft, block, plain
from assistant.calendar_ui.scrollbars import own_scrollbars

#: the conversation's widest line; a wider window gets margins, not longer lines
MAX_W = 780
#: the widest a question's bubble grows
BUBBLE_W = 520
#: the widest a step's box grows: shorter than an answer, so the two are not mixed up
STEP_W = 560
#: a detail this short shares a line with the others
FACT = 48
#: steps shown while it works; the rest open with a press
LAST = 3
#: asked with one press when a conversation is empty
SUGGESTIONS = ("What's on this week?", "When am I free tomorrow?", "What's due soon?", "What should I do first today?")


def _colours(dark: bool) -> dict[str, str]:
    s = _styles
    return {"card": s.D_GRAY_LIGHT if dark else "#ffffff", "line": "#2c2d34" if dark else s.GRAY_BORDER,
            "text": s.D_GRAY_DARK if dark else s.GRAY_DARK, "muted": s.D_GRAY_TEXT if dark else s.GRAY_TEXT,
            "hover": "#1f2026" if dark else "#eeedea", "accent": s.BLUE, "on": s.ON_ACCENT,
            "said": s.legible(s.BLUE, s.D_GRAY_LIGHT if dark else "#ffffff"), "warn": "#f0b45a" if dark else "#9a5b00"}


def _look(dark: bool) -> str:
    c = _colours(dark)
    return f"""
QFrame#pg_chat_composer, QFrame#pg_chat_settings {{
    background: {c['card']}; border: 1px solid {c['line']}; border-radius: 20px; }}
QFrame#pg_chat_composer QLabel, QFrame#pg_chat_composer QCheckBox, QFrame#pg_chat_composer QFrame,
QFrame#pg_chat_settings QLabel, QFrame#pg_chat_settings QCheckBox {{ background: transparent; }}
QFrame#pg_chat_rule {{ background: {c['line']}; border: none; }}
QFrame#pg_chat_turn_assistant QLabel, QFrame#pg_chat_guide QLabel {{ background: transparent; }}
QFrame#pg_chat_guide {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 16px; }}
QFrame#pg_chat_guide QFrame#pg_chat_day {{ background: {c['hover']}; border: none; }}
QFrame#pg_chat_guide QLabel#pg_chat_guide_icon {{ background: {_soft(c['accent'], 0.16)}; border-radius: 11px; }}
QLabel#pg_chat_guide_title {{ font-size: 15px; font-weight: 700; color: {c['text']}; }}
QLabel#pg_chat_guide_text, QLabel#pg_chat_guide_about {{ font-size: 13px; color: {c['muted']}; }}
QPushButton#pg_chat_guide_item {{ background: transparent; border: none; text-align: left; padding: 3px 0; font-size: 13px; font-weight: 600;
    color: {c['said']}; }}
QPushButton#pg_chat_guide_item:disabled {{ color: {c['text']}; }}
QLabel#pg_chat_row_more {{ font-size: 12px; color: {c['muted']}; }}
QFrame#pg_chat_day {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 14px; }}
QFrame#pg_chat_turn_assistant QFrame#pg_chat_day QLabel#pg_chat_tag {{ background: {c['line']}; border-radius: 9px; padding: 2px 9px; font-size: 12px; color: {c['text']}; }}
QLabel#pg_chat_day_name {{ font-size: 14px; font-weight: 700; color: {c['text']}; }}
QLabel#pg_chat_row {{ font-size: 14px; color: {c['text']}; }}
QLabel#pg_chat_row_at, QLabel#pg_chat_row_to {{ font-size: 13px; color: {c['muted']}; }}
QLabel#pg_chat_stuck {{ font-size: 13px; color: {c['warn']}; }}
QLabel#pg_chat_text {{ font-size: 14px; color: {c['text']}; }}
QLabel#pg_chat_hello {{ font-size: 24px; font-weight: 700; color: {c['text']}; }}
QLineEdit#pg_chat_box {{ border: none; background: transparent; padding: 10px 4px; font-size: 14px; color: {c['text']}; }}
QPushButton#pg_chat_send {{ background: {c['accent']}; color: {c['on']}; border: none; border-radius: 17px;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; padding: 0; font-size: 18px; font-weight: 700; }}
QPushButton#pg_chat_send:hover {{ background: {_styles.BLUE_HOVER}; }}
QPushButton#pg_chat_send:disabled {{ background: {c['line']}; color: {c['muted']}; }}
QToolButton {{ background: transparent; border: none; border-radius: 10px; padding: 7px; color: {c['text']}; }}
QToolButton:hover {{ background: {c['hover']}; }}
QToolButton:checked {{ background: {_soft(c['accent'], 0.2)}; }}
QToolButton#pg_chat_more {{ font-size: 18px; font-weight: 700; color: {c['muted']}; }}
QToolButton#pg_chat_list {{ font-size: 16px; font-weight: 700; padding: 6px 10px; }}
QToolButton#pg_chat_list::menu-indicator, QToolButton#pg_chat_more::menu-indicator {{ image: none; }}
QPushButton#pg_chat_how, QPushButton#pg_chat_show {{ background: transparent; border: none; padding: 4px 0; text-align: left; }}
QPushButton#pg_chat_how {{ font-size: 12px; color: {c['muted']}; padding: 6px 8px 6px 0; }}
QPushButton#pg_chat_cancel {{ background: transparent; border: none; padding: 0 0 0 10px; font-size: 13px; font-weight: 600;
    color: {c['said']}; }}
QPushButton#pg_chat_how:hover {{ color: {c['text']}; }}
QPushButton#pg_chat_show {{ font-size: 14px; font-weight: 600; color: {c['said']}; }}
QToolButton#pg_chat_answer_more, QToolButton#pg_chat_english {{
    font-size: 12px; color: {c['muted']}; padding: 4px 8px; background: transparent; border: none; }}
QToolButton#pg_chat_answer_more {{ font-size: 12px; font-weight: 600; padding: 4px 6px; }}
QToolButton#pg_chat_answer_more::menu-indicator {{ image: none; }}
QPushButton#pg_chat_span {{ background: transparent; border: none; padding: 4px 2px; font-size: 12px; color: {c['muted']}; }}
QPushButton#pg_chat_span:hover {{ color: {c['text']}; }}
QToolButton#pg_chat_answer_more:hover, QToolButton#pg_chat_english:hover {{ color: {c['text']}; }}
QPushButton#pg_chat_back {{ background: transparent; border: none; padding: 4px 0; font-size: 13px; font-weight: 600; color: {c['said']}; }}
QToolButton#pg_chat_pick_toggle {{ background: {_soft(c['accent'], 0.16)}; color: {c['said']}; border-radius: 15px;
    padding: 6px 13px 6px 10px; font-size: 13px; font-weight: 600; }}
QToolButton#pg_chat_pick_toggle:hover, QToolButton#pg_chat_pick_toggle:checked {{ background: {_soft(c['accent'], 0.3)}; }}
QFrame#pg_chat_composer QFrame#pg_chat_found {{ background: {c['hover']}; border: none; border-radius: 14px; }}
QPushButton#pg_chat_found_head {{ background: transparent; border: none; padding: 2px 0; text-align: left; font-size: 13px;
    font-weight: 600; color: {c['said']}; }}
QFrame#pg_chat_found QScrollArea, QFrame#pg_chat_found QScrollArea > QWidget > QWidget {{ background: transparent; }}
QFrame#pg_chat_composer QFrame#pg_chat_day {{ background: {c['card']}; }}
QFrame#pg_chat_composer QFrame#pg_chat_day QLabel#pg_chat_tag {{ background: {c['line']}; border-radius: 9px; padding: 2px 9px; font-size: 12px; }}
QFrame#pg_chat_composer QWidget#qt_scrollarea_vcontainer, QFrame#pg_chat_composer QScrollBar:vertical {{ background: transparent; border: none; }}
QScrollArea#pg_chat_slash, QScrollArea#pg_chat_slash > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollArea#pg_chat_scroll, QScrollArea#pg_chat_scroll > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel#pg_chat_slash_name {{ font-size: 13px; font-weight: 600; color: {c['said']}; }}
QLabel#pg_chat_slash_about {{ font-size: 13px; color: {c['muted']}; }}
QPushButton#pg_chat_slash_row {{ background: transparent; border: none; border-radius: 9px; }}
QPushButton#pg_chat_slash_row:hover, QPushButton#pg_chat_slash_row:focus {{ background: {c['hover']}; }}
QToolButton[menu="true"] {{ border: 1px solid {c['line']}; border-radius: 13px; padding: 4px 11px; font-size: 12px; }}
QToolButton[menu="true"]::menu-indicator {{ image: none; }}
QPushButton[pill="true"] {{ background: transparent; border: 1px solid {c['line']}; border-radius: 14px;
    padding: 5px 13px; font-size: 12px; color: {c['text']}; }}
QPushButton[pill="true"]:hover {{ background: {c['hover']}; }}
QPushButton[pill="true"]:checked {{ background: {_soft(c['accent'], 0.22)}; border-color: {c['accent']}; }}
QPushButton#pg_chat_next {{ background: transparent; border: 1px solid {c['accent']}; border-radius: 15px;
    padding: 6px 14px; font-size: 13px; color: {c['said']}; }}
QPushButton#pg_chat_next:hover {{ background: {_soft(c['accent'], 0.14)}; }}
QPushButton#pg_chat_confirm {{ background: {c['accent']}; color: {c['on']}; border: none; border-radius: 15px;
    padding: 7px 16px; font-weight: 600; }}
QPushButton#pg_chat_confirm:disabled {{ background: {c['line']}; color: {c['muted']}; }}
QComboBox, QLineEdit#pg_chat_traits {{ background: {c['hover']}; border: none; border-radius: 10px; padding: 7px 11px; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: url({_styles.glyph_file('down', c['muted'])}); width: 14px; height: 14px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {c['muted']}; border-radius: 5px; background: transparent; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url({_styles.glyph_file('tick', c['on'])}); }}
QLabel#pg_chat_lookup_title {{ font-size: 13px; font-weight: 700; color: {c['text']}; }}
QLabel#pg_chat_lookup_about, QLabel#pg_chat_lookup_label {{ font-size: 12px; color: {c['muted']}; }}
QPushButton#pg_chat_lookup_go {{ background: {c['accent']}; color: {c['on']}; border: none; border-radius: 14px;
    padding: 6px 16px; font-size: 13px; font-weight: 600; }}
QPushButton#pg_chat_lookup_go:hover {{ background: {_styles.BLUE_HOVER}; }}
QLineEdit[lookup="true"], QFrame#pg_chat_lookup QComboBox, QFrame#pg_chat_lookup QCheckBox {{ color: {c['text']}; }}
QDateEdit, QLineEdit#pg_chat_pick_words, QLineEdit[lookup="true"] {{ background: transparent; border: 1px solid {c['line']}; border-radius: 10px;
    padding: 5px 9px; font-size: 12px; selection-background-color: {c['accent']}; selection-color: {c['on']}; }}
"""


def _parts_look(dark: bool, looks: dict, colours: list[dict]) -> str:
    """The question, the answer and the steps, each in the shape and colour
    picked for it (`features/ask/looks.py`)."""
    c = _colours(dark)
    inks = {str(x.get("name")): (str(x.get("light")), str(x.get("dark"))) for x in colours}

    def of(part: str, shape: str, colour: str) -> tuple[str, str, str]:
        """(its shape, its ink on this screen, the same ink as a solid ground)."""
        mine = looks.get(part) or {}
        light, darker = inks.get(str(mine.get("colour") or colour)) or ("", "")
        return str(mine.get("shape") or shape), (darker if dark else light) or c["said"], light or c["accent"]
    shape, ink, solid = of("question", "bubble", "accent")
    on = c["on"] if solid == c["accent"] else "#ffffff"
    corners = {"bubble": "border-radius: 18px; border-bottom-right-radius: 6px;", "square": "border-radius: 7px;"}.get(shape, "")
    plain_ = shape == "plain"
    out = f"""
QFrame#pg_chat_turn_user {{ background: {'transparent' if plain_ else solid}; border: none; {corners} }}
QFrame#pg_chat_turn_user QLabel {{ background: transparent; color: {ink if plain_ else on}; }}
QFrame#pg_chat_turn_user QLabel#pg_chat_text {{ color: {ink if plain_ else on}; font-weight: {600 if plain_ else 500}; }}
QFrame#pg_chat_turn_assistant {{ background: transparent; border: none; }}"""
    shape, ink, solid = of("answer", "box", "grey")
    grey = str((looks.get("answer") or {}).get("colour") or "grey") == "grey"
    ground, edge = (c["card"], c["line"]) if grey else (_soft(ink, 0.12 if dark else 0.08), _soft(ink, 0.35))
    out += {"box": f"""
QFrame#pg_chat_answer {{ background: {ground}; border: 1px solid {edge}; border-radius: 18px; border-top-left-radius: 6px; }}""",
            "line": f"""
QFrame#pg_chat_answer {{ background: transparent; border: none; border-left: 3px solid {ink}; }}"""}.get(shape, """
QFrame#pg_chat_answer { background: transparent; border: none; }""")
    if shape == "box":                               # a card on a card is told apart by its ground
        out += f"""
QFrame#pg_chat_answer QFrame#pg_chat_day {{ background: {c['hover'] if grey else c['card']}; border: none; }}"""
    shape, ink, solid = of("steps", "box", "blue")
    out += {"box": f"""
QFrame#pg_chat_step_box {{ background: {_soft(ink, 0.10 if dark else 0.07)}; border: 1px solid {_soft(ink, 0.30)}; border-left: 3px solid {ink}; border-radius: 6px; }}
QFrame#pg_chat_step_box[now="true"] {{ background: {_soft(ink, 0.20 if dark else 0.15)}; border-color: {ink}; }}""",
            "line": f"""
QFrame#pg_chat_step_box {{ background: transparent; border: none; border-left: 2px solid {_soft(ink, 0.6)}; }}
QFrame#pg_chat_step_box[now="true"] {{ border-left: 3px solid {ink}; }}"""}.get(shape, """
QFrame#pg_chat_step_box { background: transparent; border: none; }""")
    return out + f"""
QFrame#pg_chat_step_box QLabel {{ background: transparent; border: none; }}
QFrame#pg_chat_step_box QLabel#pg_chat_mark {{ color: {ink}; }}
"""


_STRONG = re.compile(r"[A-Za-z\u00c0-\u024f\u0370-\u04ff\u0590-\u05ff\u0600-\u06ff\u200f]")


def _reads_rtl(words: str) -> bool:
    """Does it read right to left? By its first strong letter, as a reader takes it:
    a Hebrew question with an English name in it, or an answer put into Hebrew."""
    first = _STRONG.search(words)
    return bool(first) and ("\u0590" <= first[0] <= "\u06ff" or first[0] == "\u200f")


def pill(text: str, name: str, *, on: bool = False, tip: str = "", checkable: bool = True) -> QPushButton:
    """A rounded button; checkable, a filter that is on or off."""
    b = QPushButton(text)
    b.setObjectName(name)
    b.setProperty("pill", True)
    b.setCheckable(checkable)
    b.setChecked(on)
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def _icon_button(icon: str, name: str, tip: str, colour: str) -> QToolButton:
    b = QToolButton()
    b.setObjectName(name)
    b.setIcon(icons.icon(icon, colour, 18))
    b.setIconSize(QSize(18, 18))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class _Ring(QWidget):
    """A turning ring: this step is running. Drawn from the clock, so a redraw
    every second does not make it jump."""

    def __init__(self, colour: str, track: str) -> None:
        super().__init__()
        self.colour, self.track = QColor(colour), QColor(track)
        self.setFixedSize(16, 20)
        turn = QTimer(self)
        turn.timeout.connect(self.update)
        turn.start(60)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(2, 4, 11, 11)
        p.setPen(QPen(self.track, 2))
        p.drawEllipse(box)
        p.setPen(QPen(self.colour, 2))
        p.drawArc(box, -int(time.monotonic() * 360 % 360) * 16, 110 * 16)
        p.end()


def _day_card(g: dict) -> QFrame:
    """One day (or list) of what was found: its name, all-day things as tags, and its rows."""
    card = QFrame()
    card.setObjectName("pg_chat_day")
    grid = QVBoxLayout(card)
    grid.setContentsMargins(14, 10, 14, 10)
    grid.setSpacing(5)
    head = _Flow(spacing=8)
    name = plain(str(g.get("title")), wrap=False)
    name.setObjectName("pg_chat_day_name")
    head.addWidget(name)
    for tag in g.get("tags") or []:
        lab = plain(str(tag), wrap=False)
        lab.setObjectName("pg_chat_tag")
        head.addWidget(lab)
    grid.addLayout(head)
    for r in g.get("rows") or []:
        line = QHBoxLayout()
        line.setSpacing(12)
        if r.get("at"):
            at = plain(str(r["at"]), wrap=False)
            at.setObjectName("pg_chat_row_at")
            at.setFixedWidth(42)
            line.addWidget(at, 0, Qt.AlignmentFlag.AlignTop)
        title = plain(str(r.get("title")))
        title.setObjectName("pg_chat_row")
        # a Hebrew title starts beside its time like any other, not at the far edge
        title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignTop)
        line.addWidget(title, 1)
        if r.get("to"):
            to = plain(f"to {r['to']}", wrap=False)
            to.setObjectName("pg_chat_row_to")
            line.addWidget(to, 0, Qt.AlignmentFlag.AlignTop)
        grid.addLayout(line)
        more = [str(x) for x in r.get("more") or []]
        facts = " \u00b7 ".join(x for x in more if len(x) <= FACT and "\n" not in x)
        for words in filter(None, (facts, *(x for x in more if len(x) > FACT or "\n" in x))):
            lab = plain(words)
            lab.setObjectName("pg_chat_row_more")
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lab.setContentsMargins(54 if r.get("at") else 0, 0, 0, 3)
            grid.addWidget(lab)
    return card


class DataPick(QFrame):
    """The data a question is asked with, picked by hand, on ONE line: days,
    where to look, tags and words, each a small menu. (It was a wall of pills
    that pushed the box off the window, 2026-12-21.) What it finds is listed
    under it and follows every change. While it is open every question carries
    it, and the model gets those rows and no tools."""

    #: the results box grows to this and scrolls after it
    FOUND_H = 220

    #: name in the days menu -> (first day, last day) from today
    SPANS = {"Today": (0, 0), "Next 7 days": (0, 6), "Next 30 days": (0, 29), "Last 7 days": (-6, 0), "Last 30 days": (-29, 0)}

    def __init__(self, on_look: Callable[[], object]) -> None:
        super().__init__()
        self.soon = QTimer(self)                     # typing a word is one look, not one a letter
        self.soon.setSingleShot(True)
        self.soon.setInterval(250)
        self.soon.timeout.connect(lambda: on_look())
        self.looked: dict = {}                       # the pick the list under it is of
        self.setObjectName("pg_chat_pick")
        col = QVBoxLayout(self)
        col.setContentsMargins(6, 6, 6, 2)
        col.setSpacing(6)
        self.tabs, self.tags = {}, {}
        line = _Flow(spacing=6)
        self.day_menu, self.tab_menu, self.tag_menu = (self._menu(n) for n in ("days", "tabs", "tags"))
        self.spans = {name: self.day_menu.menu().addAction(name, lambda n=name: self.set_span(n)) for name in self.SPANS}
        self.day_menu.menu().addSeparator()
        self.own = self.day_menu.menu().addAction("Other days…", lambda: self.show_days(True))
        for b in (self.day_menu, self.tab_menu, self.tag_menu):
            line.addWidget(b)
        self.tag_menu.hide()
        self.words = QLineEdit()
        self.words.setObjectName("pg_chat_pick_words")
        self.words.setMaxLength(80)
        self.words.setFixedWidth(170)
        self.words.setPlaceholderText("Only with these words")
        self.words.textChanged.connect(lambda _t: self.look_soon())
        line.addWidget(self.words)
        col.addLayout(line)
        self.day_row = QWidget()
        days = QHBoxLayout(self.day_row)
        days.setContentsMargins(0, 0, 0, 0)
        self.days = {}
        for key in ("from", "to"):
            d = QDateEdit(QDate.currentDate())
            d.setObjectName(f"pg_chat_pick_{key}")
            d.setCalendarPopup(True)
            d.setDisplayFormat("ddd d MMM yyyy")
            d.dateChanged.connect(lambda _d: self._say())
            self.days[key] = d
            if key == "to":
                days.addWidget(plain("to", wrap=False))
            days.addWidget(d)
        days.addStretch(1)
        self.day_row.hide()
        col.addWidget(self.day_row)
        self.found = QFrame()
        self.found.setObjectName("pg_chat_found")
        inside = QVBoxLayout(self.found)
        inside.setContentsMargins(14, 8, 8, 8)
        inside.setSpacing(6)
        self.head = QPushButton()
        self.head.setObjectName("pg_chat_found_head")
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.clicked.connect(lambda _=False: self.fold(not self.folded))
        inside.addWidget(self.head)
        self.list = own_scrollbars(QScrollArea())
        self.list.setWidgetResizable(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        inside.addWidget(self.list)
        self.folded, self.said = False, ""
        self.found.hide()
        col.addWidget(self.found)
        self.set_span("Next 7 days")

    @staticmethod
    def _menu(name: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName(f"pg_chat_pick_{name}")
        b.setProperty("menu", True)
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setMenu(QMenu(b))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def show_days(self, on: bool) -> None:
        self.day_row.setVisible(on)

    def set_span(self, name: str) -> None:
        a, b = self.SPANS[name]
        self.days["from"].setDate(QDate.currentDate().addDays(a))
        self.days["to"].setDate(QDate.currentDate().addDays(b))
        self.show_days(False)
        self._say()

    def span(self) -> str:
        """The name of the days picked, or the days themselves."""
        now = tuple(QDate.currentDate().daysTo(self.days[k].date()) for k in ("from", "to"))
        return next((n for n, v in self.SPANS.items() if v == now),
                    " to ".join(self.days[k].date().toString("d MMM") for k in ("from", "to")))

    def _say(self) -> None:
        """Each menu's button says what is picked in it."""
        if len(self.days) < 2:
            return
        on = [b.text() for b in self.tabs.values() if b.isChecked()]
        tags = [b.text() for b in self.tags.values() if b.isChecked()]
        self.day_menu.setText(self.span() + "  ▾")
        self.tab_menu.setText((", ".join(on) if len(on) < 3 else f"{len(on)} places") + "  ▾" if on else "Nothing to look in  ▾")
        self.tag_menu.setText((", ".join(tags) if len(tags) < 3 else f"{len(tags)} tags") + "  ▾" if tags else "Any tag  ▾")
        self.look_soon()

    def look_soon(self) -> None:
        """Something in the pick changed: what it finds is read again."""
        if self.isVisible() and (now := self.value()) != self.looked:
            self.looked = now
            self.soon.start()

    def fold(self, on: bool) -> None:
        self.folded = on
        self.list.setVisible(not on and self.list.widget() is not None)
        self.head.setText(self.said + ("  ▾" if on else "  ▴"))

    def _tick(self, menu: QMenu, text: str, name: str, on: bool, tip: str) -> QCheckBox:
        """A box in a menu: unlike a menu's own ticks, it does not close it."""
        box = QCheckBox(text)
        box.setObjectName(name)
        box.setChecked(on)
        box.setToolTip(tip)
        box.setStyleSheet("padding: 6px 14px;")
        box.toggled.connect(lambda _on: self._say())
        act = QWidgetAction(menu)
        act.setDefaultWidget(box)
        menu.addAction(act)
        return box

    def offer(self, tabs: list[dict], tags: list[str]) -> None:
        """The tabs and tags there are; what is on stays on."""
        for t in tabs:
            name = str(t.get("name"))
            if name not in self.tabs:
                self.tabs[name] = self._tick(self.tab_menu.menu(), "To-dos" if name == "tasks" else name.capitalize(),
                                             f"pg_chat_pick_tab_{name}", bool(t.get("on")), str(t.get("about") or ""))
        for t in tags:
            if t not in self.tags:
                self.tags[t] = self._tick(self.tag_menu.menu(), "#" + t, "pg_chat_pick_tag", False,
                                          "Only to-dos with one of the tags that are on")
        self.tag_menu.setVisible(bool(self.tags))
        self._say()

    def value(self) -> dict:
        return {"from": self.days["from"].date().toString("yyyy-MM-dd"), "to": self.days["to"].date().toString("yyyy-MM-dd"),
                "tabs": [n for n, b in self.tabs.items() if b.isChecked()],
                "tags": [n for n, b in self.tags.items() if b.isChecked()], "words": self.words.text().strip()}

    def say(self, look: dict) -> None:
        """What the pick finds, in the same cards as an answer's days."""
        c = look.get("cards") or {}
        self.said = f"{c.get('count') or 'Nothing'}, {c.get('span') or ''}".rstrip(", ")
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(8)
        for g in c.get("groups") or []:
            col.addWidget(_day_card(g))
        if c.get("left"):
            col.addWidget(plain(f"and {c['left']} more"))
        if not c.get("groups"):
            col.addWidget(plain("Nothing there. Try other days or places."))
        col.addStretch(1)
        self.list.setWidget(page)
        self.list.setFixedHeight(min(self.FOUND_H, page.sizeHint().height() + 4))
        self.found.show()
        self.fold(self.folded)


class LookupForm(QFrame):
    """`/mcp`: one of the model's look-ups run by hand, no model (T28). Its
    fields are built from the look-up's own (`ask/lookups.py` `forms`): a day,
    a time, a number, a switch, a choice or words. Empty means the look-up's
    own default. The server checks every value; a refusal is said under the
    chat and the form stays as it was."""

    def __init__(self, on_run: Callable[[str, dict], bool], on_close: Callable[[], object]) -> None:
        super().__init__()
        self.setObjectName("pg_chat_lookup")
        self.on_run = on_run
        self.forms: list[dict] = []
        self.inputs: dict[str, QWidget] = {}
        col = QVBoxLayout(self)
        col.setContentsMargins(6, 6, 6, 4)
        col.setSpacing(6)
        top = QHBoxLayout()
        title = plain("Look up", wrap=False)
        title.setObjectName("pg_chat_lookup_title")
        self.which = QComboBox()
        self.which.setObjectName("pg_chat_lookup_which")
        self.which.setAccessibleName("Which look-up")
        self.which.currentIndexChanged.connect(lambda _i: self._fields())
        shut = QToolButton()
        shut.setObjectName("pg_chat_lookup_close")
        shut.setText("✕")
        shut.setToolTip("Close")
        shut.clicked.connect(lambda _=False: on_close())
        top.addWidget(title)
        top.addWidget(self.which, 1)
        top.addWidget(shut)
        col.addLayout(top)
        self.about = plain("")
        self.about.setObjectName("pg_chat_lookup_about")
        col.addWidget(self.about)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(6)
        col.addLayout(self.grid)
        go_row = QHBoxLayout()
        go_row.addStretch(1)
        self.go = QPushButton("Look up")
        self.go.setObjectName("pg_chat_lookup_go")
        self.go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go.clicked.connect(lambda _=False: self.run())
        go_row.addWidget(self.go)
        col.addLayout(go_row)

    def offer(self, forms: list[dict]) -> None:
        """The look-ups the server offers; the one picked stays picked."""
        if forms == self.forms:
            return
        now = self.name()
        self.forms = list(forms)
        self.which.blockSignals(True)
        self.which.clear()
        for f in self.forms:
            self.which.addItem(str(f["label"]) + ("" if f.get("on") else " (off in settings)"), f["name"])
            if not f.get("on"):
                self.which.model().item(self.which.count() - 1).setEnabled(False)
        names = [f["name"] for f in self.forms]
        first_on = next((i for i, f in enumerate(self.forms) if f.get("on")), 0)
        self.which.setCurrentIndex(names.index(now) if now in names else first_on)
        self.which.blockSignals(False)
        self._fields()

    def name(self) -> str:
        return str(self.which.currentData() or "")

    def _form(self) -> dict:
        return next((f for f in self.forms if f["name"] == self.name()), {})

    def _fields(self) -> None:
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:                        # out of the tree now: a stale field is never found by name
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.inputs = {}
        f = self._form()
        self.about.setText(str(f.get("about") or ""))
        self.go.setEnabled(bool(f.get("on")))
        for i, x in enumerate(f.get("fields") or []):
            kind, hint = x.get("kind"), str(x.get("hint") or "")
            if kind == "switch":
                w = QCheckBox(str(x["label"]))
            elif kind == "choice":
                w = QComboBox()
                w.addItem("Any", "")
                for o in x.get("options") or []:
                    w.addItem(str(o).capitalize(), o)
            else:
                w = QLineEdit()
                w.setProperty("lookup", True)
                w.setMaxLength(200)
                w.setPlaceholderText({"date": "2027-03-08", "time": "22:00" if x["name"].endswith("end") else "08:00",
                                      "number": "a number"}.get(kind, "words"))
                w.returnPressed.connect(lambda: self.run())
            w.setObjectName(f"pg_chat_lookup_{x['name']}")
            self.inputs[x["name"]] = w
            w.setToolTip(hint)
            w.setAccessibleName(str(x["label"]))
            if kind != "switch":
                lab = plain(str(x["label"]), wrap=False)
                lab.setObjectName("pg_chat_lookup_label")
                self.grid.addWidget(lab, i // 2, (i % 2) * 2)
            self.grid.addWidget(w, i // 2, (i % 2) * 2 + 1)

    def value(self) -> dict:
        """What is filled in; empty is left out, so the look-up's default is used."""
        out: dict = {}
        for name, w in self.inputs.items():
            if isinstance(w, QCheckBox):
                if w.isChecked():
                    out[name] = True
            elif isinstance(w, QComboBox):
                if w.currentData():
                    out[name] = w.currentData()
            elif w.text().strip():
                out[name] = w.text().strip()
        return out

    def run(self) -> None:
        if self.name() and self.go.isEnabled():
            self.on_run(self.name(), self.value())




class _OutsidePress(QObject):
    """Calls `close` on a mouse press outside `inside`, not in a popup window."""

    def __init__(self, inside: QWidget, close: Callable[[], None]) -> None:
        super().__init__()
        self.inside, self.close = inside, close

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget) and self.inside.isVisible():
            # its type, not a bit test: Popup's bits include Window's, so every window "was" one
            popup = obj.window().windowType() == Qt.WindowType.Popup
            # by where it landed: a press nobody inside takes is passed up to the parents,
            # which are outside, so the receiver alone would close it on a press inside
            at = self.inside.mapFromGlobal(event.globalPosition().toPoint())
            if not popup and not self.inside.rect().contains(at):
                QTimer.singleShot(0, self.close)
        return False


@block("chat")
class Chat(BlockView):
    """The conversation, how each answer was found folded under it, a proposed
    change as a button that sends the command to the engine, the conversations
    and the settings. An answer is written on the server in the background, so
    while one is, this asks again every second (`do: open`) and draws what it
    has, each step as it lands."""

    POLL_MS = 1000
    #: alone on its tab it takes the whole height, its box at the bottom (panel.py)
    fills = True

    def build(self):
        self._dressed = None                         # the looks its stylesheet was made for
        self.guide: list[dict] | None = None         # "What MAChatbot can do", while it is open
        self.colours = _colours(self.ctx.dark)
        self._seen, self._hold = None, False         # what was drawn last; a press keeps the page where it is
        self.shown_how: set = set()                  # given answers whose steps are open
        self.shown_now: set = set()                  # the one being written: every step, not the last three
        self.shown_rows: set = set()                 # answers whose days are open
        self.shown_english: set = set()              # answers put into Hebrew, shown in the English they were written in
        self.editing: int | None = None              # the question being asked again in other words
        self.missed = 0                              # polls in a row nobody answered
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(lambda: self.query({"do": "open"}))
        self.focus_turn = None                       # a message to bring into sight (a search found it)
        self._side_seen = None                       # the chats the panel last drew
        from assistant.calendar_ui.playground import chats_panel as _side
        outer = QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)
        self.lay.addLayout(outer, 1)
        self.side = _side.ChatsPanel(self._ask_quietly, self.query, self.open_chat, self.colours)
        self.side.setVisible(self.side_open)
        outer.addWidget(self.side)
        main = QVBoxLayout()
        outer.addLayout(main, 1)
        self._keys = _side.shortcuts(self, self.side, lambda: self.query({"do": "new"}))
        toggle = QShortcut(QKeySequence("Ctrl+B"), self)
        toggle.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        toggle.activated.connect(self.toggle_side)
        self._keys.append(toggle)
        main.setSpacing(10)
        main.addLayout(self._header())
        self.settings = QFrame()
        self.settings.setObjectName("pg_chat_settings")
        self.settings.hide()
        main.addWidget(self.settings)
        self.scroll = own_scrollbars(QScrollArea())
        self.scroll.setObjectName("pg_chat_scroll")    # see-through: answers have no box of their own now (pick A)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setMinimumHeight(120)
        # it gives way, not the box: what it would like to be is no reason to scroll the whole tab
        self.scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        main.addWidget(self.scroll, 1)
        main.addLayout(self._centred(self._composer()))
        self.note = plain("")
        self.note.setObjectName("pg_chat_note")
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
        main.addWidget(self.note)
        self.draw()

    # ------------------------------------------------------------ the chats panel (T35)
    @property
    def side_open(self) -> bool:
        """Is the chats panel shown? Kept on this computer between runs."""
        return str(QSettings("MACalendar", "ask").value("chats_panel", "true")).lower() != "false"

    @property
    def wants_rail(self) -> bool:
        """The window folds its sidebar to icons while the chats panel is open."""
        return self.side_open

    def toggle_side(self) -> None:
        on = not self.side_open
        QSettings("MACalendar", "ask").setValue("chats_panel", "true" if on else "false")
        self.side.setVisible(on)
        self.side_button.setChecked(on)
        if on:
            self.side.reload()
        refresh = getattr(self.window(), "refresh_rail", None)
        if callable(refresh):
            refresh()

    def _ask_quietly(self, values: dict):
        """The server's answer, drawing nothing: the panel's lists and searches."""
        values = {"chat": self.data.get("chat") or "", **values}
        return self.ctx.ask("chat.query", values, self.spec.get("id") or "") if self.ctx.ask else None

    def open_chat(self, cid: str, turn=None) -> None:
        self.focus_turn = turn
        self.query({"do": "open", "chat": cid})

    # ------------------------------------------------------------ the parts that stay
    def _header(self) -> QHBoxLayout:
        """One bar: everything about this conversation, its name in the middle
        with the others behind it, and a new one."""
        top = QHBoxLayout()
        self.side_button = _icon_button("folder", "pg_chats_toggle", "Your chats   Ctrl+B", self.ctx.muted)
        self.side_button.setCheckable(True)
        self.side_button.setChecked(self.side_open)
        self.side_button.clicked.connect(lambda _=False: self.toggle_side())
        top.addWidget(self.side_button)
        self.more = _icon_button("list", "pg_chat_more", "This conversation, and MAChatbot's settings", self.ctx.muted)
        self.more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.more.setText("•••")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.more)
        self.more.setMenu(menu)
        menu.addAction("Settings", self.toggle_settings)
        menu.addAction("What MAChatbot can do", self.open_guide)
        menu.addSeparator()
        self.before = menu.addMenu("Conversations")
        menu.addSeparator()
        self.of_chat = [menu.addAction("Rename…", self.rename), menu.addAction("Copy the conversation", self.copy_all)]
        self.shorten = menu.addAction("Shorten for the model", lambda: self.send("/compact"))
        self.shorten.setToolTip("Older messages become short notes the model keeps. You still see all of them.")
        forget = menu.addAction("Clear: start a new chat", lambda: self.send("/clear"))
        forget.setToolTip("Opens a new, empty chat. This one stays in your chats.")
        menu.setToolTipsVisible(True)
        self.of_chat += [self.shorten, forget]
        sure = menu.addMenu("Delete the conversation")
        sure.addAction("Yes, delete it", self.delete)
        self.of_chat.append(sure.menuAction())
        self.chats = QToolButton()
        self.chats.setObjectName("pg_chat_list")
        self.chats.setToolTip("Your conversations")
        self.chats.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.chats.setMenu(QMenu(self.chats))
        new = _icon_button("pencil", "pg_chat_new", "New conversation", self.colours["said"])
        new.clicked.connect(lambda _=False: self.query({"do": "new"}))
        top.addWidget(self.more)
        top.addStretch(1)
        top.addWidget(self.chats)
        top.addStretch(1)
        top.addWidget(new)
        return top

    def _composer(self) -> QFrame:
        """One card: the data picked, when that is open, and the box under it."""
        card = QFrame()
        card.setObjectName("pg_chat_composer")
        col = QVBoxLayout(card)
        col.setContentsMargins(8, 4, 8, 4)
        col.setSpacing(4)
        self.pick = DataPick(self.look)
        self.lookup = LookupForm(self.run_lookup, lambda: self.lookup.hide())
        rule = QFrame()
        rule.setObjectName("pg_chat_rule")
        rule.setFixedHeight(1)
        self.slash = own_scrollbars(QScrollArea())
        self.slash.setObjectName("pg_chat_slash")
        self.slash.setWidgetResizable(True)
        self.slash.setFrameShape(QFrame.Shape.NoFrame)
        for w in (self.pick, self.lookup, rule, self.slash):
            w.hide()
            col.addWidget(w)
        row = QHBoxLayout()
        self.pick_button = _icon_button("search", "pg_chat_pick_toggle",
                                        "Pick the days, tabs and tags to ask about. The model gets just those, and looks "
                                        "nothing up.", self.colours["said"])
        self.pick_button.setCheckable(True)
        self.pick_button.setAccessibleName("Pick data")
        self.pick_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)   # its icon: pick A
        self.pick_button.toggled.connect(lambda on: (self.pick.setVisible(on), self.pick.look_soon()))
        self.pick_button.toggled.connect(rule.setVisible)
        self.box = QLineEdit()
        self.box.setObjectName("pg_chat_box")
        self.box.setMaxLength(2000)
        self.box.setPlaceholderText(self.spec.get("prompt") or "Ask about your days, to-dos or time")
        self.box.returnPressed.connect(lambda: self.send())
        self.box.textChanged.connect(self.offer_commands)
        self.send_button = QPushButton("↑")
        self.send_button.setObjectName("pg_chat_send")
        self.send_button.setAccessibleName("Send")
        self.send_button.setToolTip("Send")
        self.send_button.clicked.connect(lambda _=False: self.stop() if self.data.get("thinking") else self.send())
        self.box.installEventFilter(self)
        row.addWidget(self.pick_button)
        row.addWidget(self.box, 1)
        row.addWidget(self.send_button)
        col.addLayout(row)
        return card

    @staticmethod
    def _centred(w: QWidget) -> QHBoxLayout:
        """`w` in the middle, no wider than MAX_W."""
        row = QHBoxLayout()
        w.setMaximumWidth(MAX_W)
        row.addStretch(1)
        row.addWidget(w, 100)
        row.addStretch(1)
        return row

    # ------------------------------------------------------------ talking to the server
    def query(self, values: dict):
        """The server's answer drawn, and returned; None when refused or away."""
        values = {"chat": self.data.get("chat") or "", **values}
        if values.get("do") in ("send", "edit"):
            values["runs"] = True
        got = self.ctx.ask("chat.query", values, self.spec.get("id") or "") if self.ctx.ask else None
        if got is not None:
            self.missed = 0
            self.data = got
            self.draw()
            if got.get("run"):
                self.run_command(str(got.get("chat") or ""), got["run"])
        elif self.data.get("thinking"):
            self.missed += 1
            if self.missed >= 3:                     # the answer goes on where it is written
                self.note.setText("Can't reach the computer that answers. It goes on there; this looks again every second.")
        return got

    def offer_commands(self, typed: str) -> None:
        """While a command is being typed: those it could be, and what each does."""
        fits = [c for c in (self.data.get("options") or {}).get("commands") or []
                if typed.startswith("/") and " " not in typed and str(c.get("name")).startswith(typed[1:].lower())]
        page = QWidget()
        rows = QVBoxLayout(page)
        rows.setContentsMargins(0, 4, 0, 4)
        rows.setSpacing(0)
        for c in fits:
            b = QPushButton()
            b.setAccessibleName(f"/{c['name']}")
            b.setMinimumHeight(30)
            line = QHBoxLayout(b)
            line.setContentsMargins(10, 0, 10, 0)
            for words, name, wide in ((f"/{c['name']}", "pg_chat_slash_name", 86), (c["about"], "pg_chat_slash_about", 0)):
                lab = plain(str(words), wrap=False)
                lab.setObjectName(name)
                lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                if wide:
                    lab.setFixedWidth(wide)
                line.addWidget(lab, 0 if wide else 1)
            b.setObjectName("pg_chat_slash_row")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, c=c: self.take_command(c))
            rows.addWidget(b)
        self.slash.setWidget(page)
        self.slash.setFixedHeight(min(188, page.sizeHint().height()))
        self.slash.setVisible(bool(fits))

    def take_command(self, c: dict) -> None:
        """One picked from the list: sent, or waiting for what comes after it.
        /mcp opens its form instead (it can still be typed in full)."""
        if c.get("name") == "mcp":
            self.box.clear()
            self.open_lookup()
            return
        if c.get("takes"):
            self.box.setText(f"/{c['name']} ")
            self.box.setFocus()
        else:
            self.send(f"/{c['name']}")
            self.box.clear()

    def open_lookup(self) -> None:
        self.lookup.offer((self.data.get("options") or {}).get("lookups") or [])
        self.lookup.show()

    def run_lookup(self, name: str, args: dict) -> bool:
        """The form's look-up, run on the server; the form closes once it has run."""
        if self.data.get("thinking"):
            self.note.setText("Wait for the answer being written.")
            return False
        got = self.query({"do": "lookup", "name": name, "args": args})
        if got is not None:
            self.lookup.hide()
        return got is not None

    def run_command(self, chat: str, run: dict) -> None:
        """A slash command, to the engine as typed text, off the window's thread;
        what it said is written under it."""
        def done(got) -> None:
            said = "It did not get there, so nothing was changed." if got is None else self.engine_said(got)
            magic_words.made_rows((got or {}).get("committed") or [])
            self.query({"do": "ran", "chat": chat, "id": run.get("id"), "text": said})
        self.ctx.ask_later("chat.confirm", {"command": run.get("command")}, None, done)

    @staticmethod
    def engine_said(got: dict) -> str:
        """The engine's answer in words. A command that changed nothing can come back silent."""
        return str(got.get("message") or "") or ("Done." if got.get("committed") else "Nothing was changed. Try saying it another way.")

    def eventFilter(self, obj, event) -> bool:
        """In the box: Tab finishes a command, Escape leaves an edit, Up on an empty box edits the last question."""
        if obj is self.box and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Tab and self.slash.isVisible():
                first = self.slash.widget().findChildren(QPushButton)[0].accessibleName()
                self.box.setText(first + " ")
                return True
            if event.key() == Qt.Key.Key_Escape and self.editing is not None:
                self.edit(None)
                return True
            if event.key() == Qt.Key.Key_Up and not self.box.text():
                last = next((t for t in reversed(self.data.get("turns") or []) if t.get("role") == "user"), None)
                if last:
                    self.edit(last)
                    return True
        return super().eventFilter(obj, event)

    def edit(self, turn: dict | None) -> None:
        """Take a question back into the box; None gives it up. Sent, it is
        asked in a new conversation with all that came before it."""
        self.editing = turn.get("id") if turn else None
        self.box.setText(str(turn.get("text") or "") if turn else "")
        self.box.setFocus()
        self.note.setText("Editing. It is asked in a new conversation; this one stays. Esc to leave it." if turn else "")

    def stop(self) -> None:
        """Take back the question being answered."""
        t = next((t for t in reversed(self.data.get("turns") or []) if t.get("status") in ("thinking", "waiting")), None)
        if t:
            self.query({"do": "remove", "kind": "ask", "id": t.get("id")})

    def rename(self) -> None:
        now = next((str(c.get("title") or "") for c in self.data.get("chats") or [] if c.get("id") == self.data.get("chat")), "")
        name, ok = QInputDialog.getText(self, "Rename", "Name of this conversation", text=now)
        if ok and name.strip():
            self.query({"do": "rename", "title": name.strip()})

    def copy_all(self) -> None:
        said = [("You: " if t.get("role") == "user" else "MAChatbot: ") + str(t.get("text") or "") for t in self.data.get("turns") or []]
        QApplication.clipboard().setText("\n\n".join(said))
        self.note.setText("Copied.")

    def send(self, text: str = "") -> None:
        text = text or self.box.text().strip()
        if not text or self.data.get("thinking"):
            return
        self.guide = None
        if self.editing is None and magic_words.heard(text, bare=True):
            self.box.clear()                         # played, and not sent: as everywhere else in the app
            self.note.setText("A magic word on its own is only played. Add something to ask about it.")
            return
        pick = {"pick": self.pick.value()} if self.pick_button.isChecked() else {}
        if pick and not pick["pick"]["tabs"]:
            self.note.setText("Tick what to look in: calendar, to-dos, timer or coursework.")
            return
        self.box.clear()
        magic_words.heard(text, bare=False)
        if self.editing is not None:
            now, self.editing = self.editing, None
            self.query({"do": "edit", "id": now, "text": text})
            return
        self.query({"do": "send", "text": text, **pick})

    def look(self) -> None:
        """What the pick finds, without asking the model, off the window's thread."""
        asked = self.pick.value()
        if not asked["tabs"]:
            self.pick.say({"cards": {"count": "Nothing to look in"}})
            return

        def done(got) -> None:
            if got and got.get("look") and asked == self.pick.value():      # not one from before the last change
                self.pick.say(got["look"])
        self.ctx.ask_later("chat.query", {"chat": self.data.get("chat") or "", "do": "look", "pick": asked},
                           self.spec.get("id") or "", done)

    def delete(self) -> None:
        if self.data.get("chat"):
            self.query({"do": "delete"})

    def confirm(self, command: str, button) -> None:
        """A proposed change, to the engine as typed text; its reply said."""
        got = self.ctx.ask("chat.confirm", {"command": command}) if self.ctx.ask else None
        if got is not None:
            button.setEnabled(False)
            self.note.setText(self.engine_said(got))

    def toggle_settings(self) -> None:
        self.show_settings(not self.settings.isVisible())

    def show_settings(self, on: bool) -> None:
        """Open or closed; while open, a press anywhere outside it closes it
        (Gil, 2026-12-22: "when I press settings the moment I press to open
        something else close that"). Its own lists and menus open in popup
        windows of their own, which do not count as outside."""
        self.settings.setVisible(on)
        app = QApplication.instance()
        if app is None:
            return
        if on and not getattr(self, "_closer", None):
            self._closer = _OutsidePress(self.settings, lambda: self.show_settings(False))
            app.installEventFilter(self._closer)
        elif not on and getattr(self, "_closer", None):
            app.removeEventFilter(self._closer)
            self._closer = None

    def open_guide(self) -> None:
        got = self.ctx.ask("chat.query", {"chat": self.data.get("chat") or "", "do": "guide"}, self.spec.get("id") or "") if self.ctx.ask else None
        if got and got.get("guide"):
            self.guide = got["guide"]
            self.draw()

    def shut_guide(self, then=None) -> None:
        self.guide = None
        QTimer.singleShot(0, lambda: (self.draw(), then() if then else None))     # not from inside a button it takes away

    # ------------------------------------------------------------ drawing
    def _dress(self) -> None:
        """The stylesheet, made again only when a look was changed."""
        looks = (self.data.get("settings") or {}).get("looks") or {}
        if looks == self._dressed:
            return
        self._dressed = looks
        colours = ((self.data.get("options") or {}).get("looks") or {}).get("colours") or []
        self.setStyleSheet(_look(self.ctx.dark) + _parts_look(self.ctx.dark, looks, colours))

    def draw(self) -> None:
        d = self.data
        self._dress()
        self._draw_chats()
        self.side.set_current(str(d.get("chat") or ""))
        seen = tuple((c.get("id"), c.get("title"), c.get("folder"), c.get("pinned")) for c in d.get("chats") or [])
        if seen != self._side_seen:                  # a chat came, went, was renamed or moved: the panel asks again
            self._side_seen = seen
            if self.side_open:
                self.side.reload_soon()
        self._draw_settings()
        opts = d.get("options") or {}
        self.pick.offer(opts.get("tabs") or [], opts.get("tags") or [])
        if self.lookup.isVisibleTo(self):
            self.lookup.offer(opts.get("lookups") or [])
        bar = self.scroll.verticalScrollBar()        # reading further up is not pulled down by a poll
        turns, at = d.get("turns") or [], bar.value()
        same = (d.get("chat"), len(turns), bool(d.get("thinking")), self.guide is not None)
        stay = same == self._seen and (self._hold or self.guide is not None or at < bar.maximum() - 40)
        self._seen, self._hold = same, False
        page = QWidget()
        page.setMaximumWidth(MAX_W)
        col = QVBoxLayout(page)
        col.setContentsMargins(4, 4, 4, 4)
        col.setSpacing(14)
        (self._conversation if self.guide is None else self._guide)(col)
        col.addStretch(1)
        body = QWidget()
        outer = self._centred(page)
        outer.setContentsMargins(0, 0, 0, 0)
        body.setLayout(outer)
        self.scroll.setWidget(body)
        go = (lambda: bar.setValue(at)) if stay else (lambda: bar.setValue(0)) if self.guide is not None else self._to_end
        if self.focus_turn is not None:              # a search found it: that message, not the end
            want, self.focus_turn = self.focus_turn, None
            hit = next((f for f in body.findChildren(QFrame) if f.property("turn") == want), None)
            if hit is not None:
                go = lambda h=hit: self.scroll.ensureWidgetVisible(h, 0, 60)  # noqa: E731
        go()
        QTimer.singleShot(0, go)                     # its height is known only once laid out
        thinking = bool(d.get("thinking"))
        self.send_button.setText("■" if thinking else "↑")
        self.send_button.setToolTip("Stop" if thinking else "Send")
        self.send_button.setAccessibleName("Stop" if thinking else "Send")
        for a in self.of_chat:
            a.setEnabled(bool(turns) and not thinking)
        full = int(d.get("full") or 0)
        self.shorten.setText("Shorten for the model" + (f" ({full}% full)" if full else ""))
        if self.editing is None:
            self.note.setText("" if thinking or d.get("using") else "The model is away.")
        if thinking and not self.timer.isActive():
            self.timer.start()
        elif not thinking:
            self.timer.stop()

    def _conversation(self, col) -> None:
        d, turns = self.data, self.data.get("turns") or []
        if d.get("summary"):
            col.addWidget(self._fold("kept", self.shown_how, "pg_chat_how", "What it remembers from earlier",
                                     "What it remembers from earlier"), 0, Qt.AlignmentFlag.AlignLeft)
            if "kept" in self.shown_how:
                kept = self._small(str(d["summary"]))
                kept.setObjectName("pg_chat_summary")
                col.addWidget(kept)
        for t in turns:
            row = QHBoxLayout()                      # not an alignment: that would cut a bubble of two lines to one
            if t.get("role") == "user":
                row.addStretch(1)
            turn = self._turn(t, t is turns[-1])
            # no pencil or buttons beside every message (Gil's pick A, 2026-12-22): right-click it
            for lab in turn.findChildren(QLabel):    # selectable words would show their own menu over it
                lab.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            turn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            turn.customContextMenuRequested.connect(
                lambda at, t=t, w=turn, last=t is turns[-1]: self._menu_at(self._turn_menu(t, last), w.mapToGlobal(at)))
            row.addWidget(turn)
            col.addLayout(row)
        if not turns:
            self._hello(col)
        self._ask_next(col)
        self._go_back(col)
        self._also_waiting(col)

    def _to_end(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _draw_chats(self) -> None:
        menu, title = self.chats.menu(), "New conversation"
        menu.clear()
        self.before.clear()
        for c in self.data.get("chats") or []:
            cid, name = c.get("id"), str(c.get("title") or "New conversation")
            a = menu.addAction(name[:60].replace("&", "&&"))
            a.setCheckable(True)
            a.setChecked(cid == self.data.get("chat"))
            a.triggered.connect(lambda _=False, i=cid: self.query({"do": "open", "chat": i}))
            self.before.addAction(a)                 # the one menu has them too
            if a.isChecked():
                title = name
        self.chats.setText((title[:40] + "…" if len(title) > 40 else title).replace("&", "&&") + "  ▾")

    def _small(self, text: str) -> QLabel:
        lab = plain(text)
        lab.setStyleSheet(f"color: {self.ctx.muted}; font-size: 12px;")
        return lab

    def _hello(self, col) -> None:
        """An empty conversation: what to ask, one press away."""
        col.addStretch(1)
        hello = plain("What do you want to know?")
        hello.setObjectName("pg_chat_hello")
        said = self._small("It looks at your own data, and changes nothing until you say so.")
        for w in (hello, said):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(w)
        row = None
        for i, s in enumerate(SUGGESTIONS):
            if i % 2 == 0:
                row = QHBoxLayout()
                row.addStretch(1)
                col.addLayout(row)
            b = pill(s, "pg_chat_suggestion", checkable=False)
            b.clicked.connect(lambda _=False, s=s: self.send(s))
            row.addWidget(b)
            if i % 2:
                row.addStretch(1)

    def _turn(self, t: dict, last: bool = False) -> QWidget:
        mine = t.get("role") == "user"
        w = QFrame()
        w.setObjectName("pg_chat_turn_" + str(t.get("role")))
        w.setProperty("turn", t.get("id"))
        col = QVBoxLayout(w)
        col.setContentsMargins(*((16, 10, 16, 10) if mine else (0, 0, 0, 0)))
        col.setSpacing(8)
        outer = col
        if not mine:                                 # the answer in its own box; the steps and buttons are not part of it
            box = QFrame()
            box.setObjectName("pg_chat_answer")
            col = QVBoxLayout(box)
            boxed = str(((self.data.get("settings") or {}).get("looks") or {}).get("answer", {}).get("shape") or "plain")
            col.setContentsMargins(*{"box": (16, 12, 16, 12), "line": (14, 2, 4, 2)}.get(boxed, (2, 0, 2, 0)))
            col.setSpacing(8)
            box.setVisible(bool(t.get("text")))
            outer.addWidget(box)
        if t.get("picked"):
            with_ = plain("With " + str(t["picked"]))
            with_.setObjectName("pg_chat_picked")
            with_.setStyleSheet("font-size: 12px;")
            col.addWidget(with_)
        if t.get("text"):
            english = str(t.get("english") or "")
            words = english if english and t.get("id") in self.shown_english else str(t["text"])
            if _reads_rtl(words) and not words.startswith("\u200f"):
                words = "\u200f" + words               # Qt took the line as left to right, its "?" on the wrong end
            said = plain(words)
            said.setObjectName("pg_chat_text")
            said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if _reads_rtl(words):                     # Hebrew (T27): it reads, and sits, right to left
                said.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                # absolute: a plain AlignRight is mirrored to the left under right to left
                said.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)
            col.addWidget(said)
        if mine:                                     # as wide as its words, up to a line that reads well
            font = self.font()
            font.setPixelSize(14)                    # what _look gives it, not applied to it yet
            font.setWeight(font.Weight.Medium)
            wide = max((QFontMetrics(font).horizontalAdvance(line) for lab in w.findChildren(QLabel)
                        for line in lab.text().splitlines()), default=0)
            w.setFixedWidth(min(BUBBLE_W, wide + 40))
            return w
        if t.get("status") in ("thinking", "waiting"):
            self._working(outer, t)
            return w
        for command in t.get("proposals") or []:
            b = QPushButton(f"Do it: {str(command)[:80]}")
            b.setObjectName("pg_chat_confirm")
            b.clicked.connect(lambda _=False, c=str(command), btn=b: self.confirm(c, btn))
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        if t.get("cards"):
            self._days(col, t)
        self._under(outer, t, last)
        return w

    # ------------------------------------------------------------ while it works, and how it did
    def _steps(self, col, steps: list[dict], all_of_it: bool) -> None:
        """Steps in order, a small box each: a tick, the running one stronger with
        its seconds, and with `all_of_it` what each one did and found."""
        pile = QVBoxLayout()
        pile.setSpacing(5)
        for s in steps:
            row = QHBoxLayout()                      # its widest is its own, not everything's around it
            row.addWidget(self._step(s, all_of_it), 100)
            row.addStretch(1)
            pile.addLayout(row)
        col.addLayout(pile)

    def _step(self, s: dict, all_of_it: bool) -> QFrame:
        running, waits = s.get("state") != "done", s.get("state") == "waiting"
        box = QFrame()
        box.setObjectName("pg_chat_step_box")
        box.setProperty("now", running)
        box.setMaximumWidth(STEP_W)
        col = QVBoxLayout(box)
        col.setContentsMargins(10, 5, 10, 5)
        col.setSpacing(2)
        line = QHBoxLayout()
        line.setSpacing(8)
        mark = _Ring(self.colours["said"], self.colours["line"]) if running and not waits else plain("◷" if waits else "✓", wrap=False)
        mark.setFixedWidth(16)
        if not isinstance(mark, _Ring):
            mark.setObjectName("pg_chat_mark")
            mark.setStyleSheet(f"font-size: {16 if waits else 13}px;")
        said = plain(str(s.get("say")))
        said.setObjectName("pg_chat_step")
        said.setStyleSheet(f"font-size: 13px; color: {self.colours['text']};" + (" font-weight: 600;" if running else ""))
        line.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        line.addWidget(said, 1)
        secs = float(s.get("secs") or 0)
        if running or secs >= 0.5:
            line.addWidget(self._small(f"{secs:.0f} s" if running or secs >= 10 else f"{secs:.1f} s"), 0, Qt.AlignmentFlag.AlignTop)
        if running:
            stop = QPushButton("Cancel")
            stop.setObjectName("pg_chat_cancel")
            stop.setCursor(Qt.CursorShape.PointingHandCursor)
            stop.clicked.connect(lambda _=False: self.stop())
            line.addWidget(stop, 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(line)
        more = [str(x) for x in s.get("more") or []]
        if more and (all_of_it or running):
            lab = self._small("\n".join(more if all_of_it else more[-1:]))
            lab.setObjectName("pg_chat_step_more")
            lab.setContentsMargins(24, 0, 0, 1)
            col.addWidget(lab)
        if s.get("note"):
            lab = self._small(str(s["note"]))
            lab.setObjectName("pg_chat_stuck" if s.get("stuck") else "pg_chat_step_note")
            if s.get("stuck"):
                lab.setStyleSheet("")
            lab.setContentsMargins(24, 0, 0, 1)
            col.addWidget(lab)
        return box

    # ------------------------------------------------------------ what Ask can do
    def _guide(self, col) -> None:
        """Every part of Ask, a card each, shown with the pieces it is made of."""
        top = QHBoxLayout()
        name = plain("What MAChatbot can do", wrap=False)
        name.setObjectName("pg_chat_hello")
        top.addWidget(name)
        top.addStretch(1)
        shut = pill("Close", "pg_chat_guide_close", checkable=False)
        shut.clicked.connect(lambda _=False: self.shut_guide())
        top.addWidget(shut)
        col.addLayout(top)
        for g in self.guide or []:
            col.addWidget(self._guide_card(g))

    def _guide_card(self, g: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("pg_chat_guide")
        across = QHBoxLayout(card)
        across.setContentsMargins(16, 14, 16, 14)
        across.setSpacing(14)
        tile = QLabel()
        tile.setObjectName("pg_chat_guide_icon")
        tile.setFixedSize(40, 40)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setPixmap(icons.icon(str(g.get("icon")), self.colours["said"], 22).pixmap(QSize(22, 22)))
        across.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(8)
        across.addLayout(col, 1)
        for words, name in ((g.get("title"), "pg_chat_guide_title"), (g.get("text"), "pg_chat_guide_text")):
            lab = plain(str(words))
            lab.setObjectName(name)
            col.addWidget(lab)
        if g.get("question"):
            row = QHBoxLayout()
            row.addWidget(self._turn({"role": "user", "text": g["question"]}))
            row.addStretch(1)
            col.addLayout(row)
        if g.get("steps"):
            self._steps(col, g["steps"], True)
        for day in (g.get("cards") or {}).get("groups") or []:
            col.addWidget(_day_card(day))
        if g.get("button"):
            b = QPushButton(str(g["button"]))
            b.setObjectName("pg_chat_confirm")
            b.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)      # a picture of one: it does nothing
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        if g.get("items"):
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(1)
            grid.setColumnStretch(1, 1)
            for i, it in enumerate(g["items"]):
                b = QPushButton(str(it.get("name")))
                b.setObjectName("pg_chat_guide_item")
                b.setEnabled(bool(it.get("type")))
                if it.get("type"):
                    b.setToolTip("Put it in the box")
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.clicked.connect(lambda _=False, t=str(it["type"]): self.shut_guide(lambda: (self.box.setText(t), self.box.setFocus())))
                about = plain(str(it.get("about")) + (" (switched off)" if it.get("off") else ""))
                about.setObjectName("pg_chat_guide_about")
                grid.addWidget(b, i, 0)
                grid.addWidget(about, i, 1)
            col.addLayout(grid)
        if g.get("pills") or g.get("tries"):
            row = _Flow(spacing=8)
            for x in g.get("pills") or []:
                b = pill(str(x), "pg_chat_guide_pill", checkable=False)
                b.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                row.addWidget(b)
            for x in g.get("tries") or []:
                b = QPushButton(str(x))
                b.setObjectName("pg_chat_next")
                b.setToolTip("Ask it")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, x=str(x): self.shut_guide(lambda: self.send(x)))
                row.addWidget(b)
            col.addLayout(row)
        return card

    def _fold(self, key, kept: set, name: str, shut: str, opened: str) -> QPushButton:
        """A press opens or shuts something and it is remembered over a redraw."""
        b = QPushButton()
        b.setObjectName(name)
        b.setCheckable(True)
        b.setChecked(key in kept)
        b.setText((opened + "  ▴") if key in kept else (shut + "  ▾"))
        b.setCursor(Qt.CursorShape.PointingHandCursor)

        b.clicked.connect(lambda _=False: self._flip(kept, key))
        return b

    def _flip(self, kept: set, key) -> None:
        """Open or shut one answer's part, and leave the page where it is."""
        (kept.discard if key in kept else kept.add)(key)
        self._hold = True
        QTimer.singleShot(0, self.draw)              # not from inside the button it takes away

    def _working(self, col, t: dict) -> None:
        """The last three steps, or all of them with their details; Cancel beside.
        They fold away once the answer is there, however they were left."""
        steps, key = t.get("trace") or [], t.get("id")
        opened = key in self.shown_now
        if not steps:
            col.addWidget(self._small("Starting…"))
        self._steps(col, steps if opened else steps[-LAST:], opened)
        col.addWidget(self._fold(key, self.shown_now, "pg_chat_how", "Show every step", "Show less"), 0, Qt.AlignmentFlag.AlignLeft)

    def _days(self, col, t: dict) -> None:
        """The answer's list: a press opens it, one card a day."""
        c, key = t["cards"], t.get("id")
        col.addWidget(self._fold(key, self.shown_rows, "pg_chat_show", f"Show {c.get('count')}", f"Hide {c.get('count')}"),
                      0, Qt.AlignmentFlag.AlignLeft)
        if key not in self.shown_rows:
            return
        for g in c.get("groups") or []:
            col.addWidget(_day_card(g))
        if c.get("left"):
            col.addWidget(self._small(f"and {c['left']} more"))

    def _under(self, col, t: dict, last: bool) -> None:
        """Under an answer: the days it covers, how it got there, and what can
        be done with it."""
        row, key, steps = _Flow(spacing=8), t.get("id"), t.get("trace") or []
        # one chip, "2 free times · Wed 23 Dec": two that opened the same list read as two things
        said = " · ".join(filter(None, ((t.get("cards") or {}).get("count"), (t.get("cards") or {}).get("span"))))
        if said:
            chip = pill(said + (" ⌃" if key in self.shown_rows else " ›"), "pg_chat_span", checkable=False, tip="Show them")
            chip.clicked.connect(lambda _=False: self._flip(self.shown_rows, key))
            row.addWidget(chip)
        if t.get("lookup"):                          # a look-up run by hand: is the model given it?
            seen = t["lookup"]
            tokens = int(seen.get("tokens") or 0)
            count = pill(f"Count in the conversation · about {tokens} tokens", "pg_chat_lookup_count",
                         on=bool(seen.get("counted")),
                         tip="On: the model is given what this found when you ask next. Off: it is only shown here.")
            count.setEnabled(not self.data.get("thinking"))
            count.toggled.connect(lambda on, key=key: self.query({"do": "count", "id": key, "on": on}))
            row.addWidget(count)
        if steps:
            secs = int(t.get("secs") or 0)
            row.addWidget(self._fold(key, self.shown_how, "pg_chat_how", f"{secs} s" if secs else "How it answered",
                                     "How it answered"))
        if t.get("english"):                         # put into Hebrew: the English it was written in, a click away
            flip = QToolButton()
            flip.setObjectName("pg_chat_english")
            flip.setText("Hebrew" if key in self.shown_english else "English")
            flip.setToolTip("Show this answer as the model wrote it" if key not in self.shown_english else "Show it in Hebrew")
            flip.setCursor(Qt.CursorShape.PointingHandCursor)
            flip.clicked.connect(lambda _=False, key=key: self._flip(self.shown_english, key))
            row.addWidget(flip)
        more = QToolButton()
        more.setObjectName("pg_chat_answer_more")
        more.setText("•••")
        more.setToolTip("Copy, write it again, or go on from here (or right-click the answer)")
        more.setAccessibleName("This answer: copy, again, branch")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more.setMenu(self._turn_menu(t, last, more))
        row.addWidget(more)
        col.addLayout(row)
        if key in self.shown_how:
            self._steps(col, steps, True)

    @staticmethod
    def _menu_at(menu: QMenu, at) -> None:
        """Shown without waiting on it (exec would hold the poll and a redraw up), and gone once shut."""
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(at)

    def _turn_menu(self, t: dict, last: bool, parent=None) -> QMenu:
        """What can be done with one message: its ••• menu, and a right-click on it."""
        menu, key, busy = QMenu(parent or self), t.get("id"), bool(self.data.get("thinking"))
        text = str(t.get("text") or "")
        if t.get("role") == "user":
            again = menu.addAction("Ask again in other words", lambda: self.edit(t))
            again.setObjectName("pg_chat_edit")
            again.setEnabled(not busy)
        copy = menu.addAction("Copy", lambda: (QApplication.clipboard().setText(text), self.note.setText("Copied.")))
        copy.setObjectName("pg_chat_copy")
        if t.get("role") != "user":
            if last and not t.get("aside"):
                a = menu.addAction("Write it again", lambda: self.query({"do": "retry"}))
                a.setObjectName("pg_chat_retry")
                a.setEnabled(not busy)
            if t.get("status") == "done":
                a = menu.addAction("Go on from here in a new conversation", lambda: self.query({"do": "fork", "id": key}))
                a.setObjectName("pg_chat_fork")
                a.setEnabled(not busy)
            if t.get("trace"):
                menu.addAction("Hide how it answered" if key in self.shown_how else "How it answered",
                               lambda: self._flip(self.shown_how, key))
            if t.get("status") == "done":
                # kept with its question for the weekly review, so the next fix is aimed at real misses
                on = not t.get("flagged")
                a = menu.addAction("This answer is wrong" if on else "Not wrong after all",
                                   lambda: (self.query({"do": "flag", "id": key, "on": on}),
                                            self.note.setText("Marked wrong: it goes into the weekly review." if on
                                                              else "No longer marked wrong.")))
                a.setObjectName("pg_chat_flag")
        return menu

    def _ask_next(self, col) -> None:
        """Two or three things to ask after the last answer."""
        if self.data.get("thinking") or not self.data.get("next") or (self.data.get("turns") or [{}])[-1].get("aside"):
            return
        row = _Flow(spacing=8)
        for q in self.data["next"]:
            b = QPushButton(str(q))
            b.setObjectName("pg_chat_next")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, q=str(q): self.send(q))
            row.addWidget(b)
        col.addLayout(row)

    def _go_back(self, col) -> None:
        """A branch nothing has been said in yet can be taken back."""
        if not self.data.get("before"):
            return
        row = QHBoxLayout()
        row.setSpacing(12)
        said = self._small(f"This is a branch of \u201c{str(self.data['before'])[:60]}\u201d.")
        said.setWordWrap(False)
        row.addWidget(said)
        b = QPushButton("↩  Go back")
        b.setObjectName("pg_chat_back")
        b.setToolTip("Drop this branch and go back. Possible until you send something here.")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _=False: self.query({"do": "back"}))
        row.addWidget(b)
        row.addStretch(1)
        col.addLayout(row)

    def _also_waiting(self, col) -> None:
        """What else waits for the model: saved commands, and questions of other
        conversations. This one's own is already said under its question."""
        here = {t.get("id") for t in self.data.get("turns") or []}
        for r in self.data.get("queue") or []:
            if r.get("kind") == "ask" and r.get("id") in here:
                continue
            line = QHBoxLayout()
            kind = "Command" if r.get("kind") == "command" else "Question"
            said = self._small(f"Also waiting. {kind}: {str(r.get('text') or '')[:120]}")
            said.setObjectName("pg_chat_queue")
            said.setToolTip(str(r.get("why") or ""))
            line.addWidget(said, 1)
            b = pill("Cancel", "pg_chat_queue_remove", checkable=False)
            b.clicked.connect(lambda _=False, r=r: self.query({"do": "remove", "kind": r.get("kind"), "id": r.get("id")}))
            line.addWidget(b)
            col.addLayout(line)

    def _files_row(self, s: dict) -> QHBoxLayout:
        """Every chat kept as a file too, in folders like the panel's, on the
        computer that answers (T35). One way: changing the files changes nothing here."""
        import os

        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        files = self.data.get("files") or {}
        row = QHBoxLayout()
        row.setSpacing(8)
        keep = QCheckBox("Keep")
        keep.setObjectName("pg_chat_files_on")
        keep.setChecked(bool(s.get("files_on", True)))
        keep.setToolTip("One file per chat, in folders like your chat folders, on the computer that answers. "
                        "Changing the files there does not change your chats.")
        # sent once the click is over: the answer redraws this form, and the box with it
        keep.toggled.connect(lambda on: QTimer.singleShot(0, lambda: self.query({"do": "settings", "files_on": on})))
        place = QLineEdit(str(s.get("files_at") or ""))
        place.setObjectName("pg_chat_files_at")
        place.setPlaceholderText(str(files.get("default") or ""))
        place.setToolTip("A folder inside your home folder. Empty: the one shown.")
        place.setEnabled(keep.isChecked())
        def placed() -> None:
            typed = place.text().strip()
            if typed != str(s.get("files_at") or ""):
                QTimer.singleShot(0, lambda: self.query({"do": "settings", "files_at": typed}))
        place.editingFinished.connect(placed)
        at = str(files.get("at") or "")
        show = QPushButton("Open")
        show.setObjectName("pg_chat_files_open")
        show.setToolTip(at)
        show.setVisible(bool(at) and os.path.isdir(at))          # only where the files are: this computer
        show.clicked.connect(lambda _=False: QDesktopServices.openUrl(QUrl.fromLocalFile(at)))
        row.addWidget(keep)
        row.addWidget(place, 1)
        row.addWidget(show)
        return row

    def _draw_settings(self) -> None:
        now = (self.data.get("settings"), self.data.get("options"))
        if now == getattr(self, "_settings_drawn", None):
            return                                  # a poll must not take the line being typed
        self._settings_drawn = now
        old = self.settings.layout()
        if old is not None:
            QWidget().setLayout(old)                # drop the old form
        form = QFormLayout(self.settings)
        form.setContentsMargins(18, 14, 18, 14)
        form.setVerticalSpacing(9)
        s, opts = self.data.get("settings") or {}, self.data.get("options") or {}
        for key, label in (("length", "Answer length"), ("persona", "Tone"), ("tongue", "Answers in"), ("model", "Model"),
                           ("keep", "Keep chats")):
            box = QComboBox()
            box.setObjectName(f"pg_chat_{key}")
            named = opts.get(key + "s") or []          # a list, or {value: words} (tongues)
            for v in named:
                box.addItem(named[v] if isinstance(named, dict) else
                            (opts.get("said") or {}).get(v) or (str(v) if key == "model" else str(v).capitalize()), v)
            box.setCurrentIndex(max(0, box.findData(s.get(key))))
            box.activated.connect(lambda i, k=key, b=box: self.query({"do": "settings", k: b.itemData(i)}))
            if key == "keep":
                box.setToolTip("A chat with nothing said in it for this long goes to Recently deleted, and is gone "
                               "30 days later. Pinned chats and chats in a folder are always kept.")
            form.addRow(label, box)
        traits = QLineEdit(str(s.get("traits") or ""))
        traits.setObjectName("pg_chat_traits")
        traits.setMaxLength(300)
        traits.setPlaceholderText("In a line, how it should talk (e.g. dry humour, short, uses emoji)")
        traits.editingFinished.connect(lambda: self.query({"do": "settings", "traits": traits.text()}))
        form.addRow("In your words", traits)
        may_read = QGridLayout()                     # two side by side: a row each pushed the conversation away
        may_read.setHorizontalSpacing(18)
        may_read.setVerticalSpacing(10)
        for i, tab in enumerate(opts.get("tabs") or []):
            name = str(tab.get("name"))
            box = QCheckBox(name.capitalize())
            box.setToolTip(str(tab.get("about") or ""))
            box.setObjectName(f"pg_chat_tab_{name}")
            box.setChecked(bool(tab.get("on")))
            box.toggled.connect(lambda on, n=name: self.query({"do": "settings", "tabs": {n: on}}))
            may_read.addWidget(box, i // 3, i % 3)
        form.addRow("It may read", may_read)
        form.addRow("Chats as files", self._files_row(s))
        looks = opts.get("looks") or {}
        for part in looks.get("parts") or []:        # what each looks like: its shape, then its colour
            name, row = str(part.get("name")), QHBoxLayout()
            row.setSpacing(8)
            for key, rows in (("shape", part.get("shapes")), ("colour", looks.get("colours"))):
                box = QComboBox()
                box.setObjectName(f"pg_chat_look_{name}_{key}")
                for x in rows or []:
                    box.addItem(str(x.get("label")), x.get("name"))
                box.setCurrentIndex(max(0, box.findData(((s.get("looks") or {}).get(name) or {}).get(key))))
                box.activated.connect(lambda i, n=name, k=key, b=box: self.query({"do": "settings", "looks": {n: {k: b.itemData(i)}}}))
                row.addWidget(box, 1)
            form.addRow(str(part.get("label")), row)
