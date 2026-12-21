"""Ask's `chat` block on the desktop (T25): the conversation, a box to ask at
the bottom, and the data a question can be asked with, picked by hand.

Registered with the other blocks; `blocks.py` imports this file at its end.
The phone's twin is `PlayChat` (PlaygroundBlocks.swift).
"""
from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QDate, QSize, Qt, QTimer
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import icons
from assistant.calendar_ui import styles as _styles
from assistant.calendar_ui.playground.blocks import BlockView, _Flow, _soft, block, plain
from assistant.calendar_ui.scrollbars import own_scrollbars

#: a tool call as a person names it (the phone's PlayChat says the same)
CHAT_TOOL_WORDS = {"events": "events", "free_time": "free time", "todos": "to-dos",
                   "timer_totals": "time tracked", "assignments": "assignments", "propose": "a change"}
#: the conversation's widest line; a wider window gets margins, not longer lines
MAX_W = 780
#: the widest a question's bubble grows
BUBBLE_W = 520
#: asked with one press when a conversation is empty
SUGGESTIONS = ("What's on this week?", "When am I free tomorrow?", "What's due soon?", "What should I do first today?")


def chat_step(step: dict) -> str:
    """One tool call in a line: what it looked at and what came back."""
    what = CHAT_TOOL_WORDS.get(str(step.get("tool")), "something")
    args = step.get("args") if isinstance(step.get("args"), dict) else {}
    span = " to ".join(str(args[k]) for k in ("from", "to") if args.get(k))
    said = f"{what} {span}".strip()
    if args.get("query"):
        said += f" about \"{str(args['query'])[:40]}\""
    if step.get("tool") == "propose":
        return f"offered: {str(args.get('command') or '')[:80]}"
    if step.get("error"):
        return f"{said}: {str(step['error'])[:80]}"
    return f"{said} ({int(step.get('rows') or 0)} found)"


def _colours(dark: bool) -> dict[str, str]:
    s = _styles
    return {"card": s.D_GRAY_LIGHT if dark else "#ffffff", "line": "#2c2d34" if dark else s.GRAY_BORDER,
            "text": s.D_GRAY_DARK if dark else s.GRAY_DARK, "muted": s.D_GRAY_TEXT if dark else s.GRAY_TEXT,
            "hover": "#1f2026" if dark else "#eeedea", "accent": s.BLUE, "on": s.ON_ACCENT}


def _look(dark: bool) -> str:
    c = _colours(dark)
    return f"""
QFrame#pg_chat_composer, QFrame#pg_chat_settings, QFrame#pg_chat_queue {{
    background: {c['card']}; border: 1px solid {c['line']}; border-radius: 20px; }}
QFrame#pg_chat_composer QLabel, QFrame#pg_chat_composer QCheckBox, QFrame#pg_chat_composer QFrame,
QFrame#pg_chat_settings QLabel, QFrame#pg_chat_settings QCheckBox, QFrame#pg_chat_queue QLabel {{ background: transparent; }}
QFrame#pg_chat_rule {{ background: {c['line']}; border: none; }}
QFrame#pg_chat_turn_user {{ background: {_soft(c['accent'], 0.18)}; border: none; border-radius: 18px; }}
QFrame#pg_chat_turn_user QLabel, QFrame#pg_chat_turn_assistant QLabel {{ background: transparent; }}
QFrame#pg_chat_turn_assistant {{ background: transparent; border: none; }}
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
QToolButton#pg_chat_list {{ font-size: 16px; font-weight: 700; padding: 6px 10px; }}
QToolButton#pg_chat_list::menu-indicator {{ image: none; }}
QToolButton#pg_chat_how {{ font-size: 12px; color: {c['muted']}; padding: 2px 6px; }}
QPushButton[pill="true"] {{ background: transparent; border: 1px solid {c['line']}; border-radius: 14px;
    padding: 5px 13px; font-size: 12px; color: {c['text']}; }}
QPushButton[pill="true"]:hover {{ background: {c['hover']}; }}
QPushButton[pill="true"]:checked {{ background: {_soft(c['accent'], 0.22)}; border-color: {c['accent']}; }}
QPushButton#pg_chat_confirm {{ background: {c['accent']}; color: {c['on']}; border: none; border-radius: 15px;
    padding: 7px 16px; font-weight: 600; }}
QPushButton#pg_chat_confirm:disabled {{ background: {c['line']}; color: {c['muted']}; }}
QDateEdit, QLineEdit#pg_chat_pick_words {{ background: transparent; border: 1px solid {c['line']}; border-radius: 10px;
    padding: 5px 9px; font-size: 12px; }}
"""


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


class DataPick(QFrame):
    """The data a question is asked with, picked by hand: days, tabs, tags and
    words. Look shows what that finds before anything is asked. While it is
    open every question carries it, and the model gets those rows and no tools."""

    #: name on its pill -> (first day, last day) from today
    SPANS = {"Today": (0, 0), "Next 7 days": (0, 6), "Next 30 days": (0, 29), "Last 7 days": (-6, 0), "Last 30 days": (-29, 0)}

    def __init__(self, on_look: Callable[[], object], muted: str) -> None:
        super().__init__()
        self.setObjectName("pg_chat_pick")
        col = QVBoxLayout(self)
        col.setContentsMargins(8, 8, 8, 4)
        col.setSpacing(8)
        self.spans, self.tabs, self.tags = {}, {}, {}
        days = QHBoxLayout()
        self.days = {}
        for key in ("from", "to"):
            d = QDateEdit(QDate.currentDate())
            d.setObjectName(f"pg_chat_pick_{key}")
            d.setCalendarPopup(True)
            d.setDisplayFormat("ddd d MMM yyyy")
            d.dateChanged.connect(lambda _d: self._mark_span())
            self.days[key] = d
            if key == "to":
                days.addWidget(plain("to", wrap=False))
            days.addWidget(d)
        days.addStretch(1)
        self.span_row, self.tab_row = _Flow(spacing=6), _Flow(spacing=6)
        for name in self.SPANS:
            b = pill(name, "pg_chat_pick_span")
            b.clicked.connect(lambda _=False, n=name: self.set_span(n))
            self.spans[name] = b
            self.span_row.addWidget(b)
        col.addLayout(self.span_row)
        col.addLayout(days)
        col.addLayout(self.tab_row)
        last = QHBoxLayout()
        self.words = QLineEdit()
        self.words.setObjectName("pg_chat_pick_words")
        self.words.setMaxLength(80)
        self.words.setPlaceholderText("Only with these words (optional)")
        self.words.returnPressed.connect(lambda: on_look())
        last.addWidget(self.words, 1)
        look = pill("Look", "pg_chat_pick_look", checkable=False, tip="See what this finds, before asking")
        look.clicked.connect(lambda _=False: on_look())
        last.addWidget(look)
        col.addLayout(last)
        self.found = plain("")
        self.found.setObjectName("pg_chat_pick_found")
        self.found.setStyleSheet(f"color: {muted}; font-size: 12px;")
        self.found.hide()
        col.addWidget(self.found)
        self.set_span("Next 7 days")

    def set_span(self, name: str) -> None:
        a, b = self.SPANS[name]
        self.days["from"].setDate(QDate.currentDate().addDays(a))
        self.days["to"].setDate(QDate.currentDate().addDays(b))
        self._mark_span()

    def _mark_span(self) -> None:
        """The pill of the days shown is on; none for days of one's own."""
        if len(self.days) < 2:
            return
        now = tuple(QDate.currentDate().daysTo(self.days[k].date()) for k in ("from", "to"))
        for name, b in self.spans.items():
            b.setChecked(self.SPANS[name] == now)

    def offer(self, tabs: list[dict], tags: list[str]) -> None:
        """The tabs and tags there are; what is on stays on."""
        for t in tabs:
            name = str(t.get("name"))
            if name not in self.tabs:
                self.tabs[name] = pill("To-dos" if name == "tasks" else name.capitalize(), f"pg_chat_pick_tab_{name}",
                                       on=bool(t.get("on")), tip=str(t.get("about") or ""))
                self.tab_row.addWidget(self.tabs[name])
        for t in tags:
            if t not in self.tags:
                self.tags[t] = pill("#" + t, "pg_chat_pick_tag", tip="Only to-dos with one of the tags that are on")
                self.tab_row.addWidget(self.tags[t])

    def value(self) -> dict:
        return {"from": self.days["from"].date().toString("yyyy-MM-dd"), "to": self.days["to"].date().toString("yyyy-MM-dd"),
                "tabs": [n for n, b in self.tabs.items() if b.isChecked()],
                "tags": [n for n, b in self.tags.items() if b.isChecked()], "words": self.words.text().strip()}

    def say(self, look: dict) -> None:
        """What the pick finds: how many of each, and the first of them."""
        words = {"calendar": "events", "tasks": "to-dos", "timer": "timers", "coursework": "assignments"}
        found = ", ".join(f"{n} {words.get(k, k)}" for k, n in (look.get("found") or {}).items())
        rows = [x[2:] for x in str(look.get("text") or "").splitlines() if x.startswith("- ") and x != "- none"]
        self.found.setText("\n".join([f"Found {found}", *("• " + r for r in rows[:5]), *(["…"] if len(rows) > 5 else [])]))
        self.found.show()


@block("chat")
class Chat(BlockView):
    """The conversation, how each answer was found folded under it, a proposed
    change as a button that sends the command to the engine, the conversations
    and the settings. An answer is written on the server in the background, so
    while one is, this asks again every 1.5 s (`do: open`) and draws what it
    has, each step as it lands."""

    POLL_MS = 1500
    #: alone on its tab it takes the whole height, its box at the bottom (panel.py)
    fills = True

    def build(self):
        self.setStyleSheet(_look(self.ctx.dark))
        self.colours = _colours(self.ctx.dark)
        self.shown_how: set = set()                  # answers whose steps are unfolded
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(lambda: self.query({"do": "open"}))
        self.lay.setSpacing(10)
        self.lay.addLayout(self._header())
        self.settings = QFrame()
        self.settings.setObjectName("pg_chat_settings")
        self.settings.hide()
        self.lay.addWidget(self.settings)
        self.waiting = QFrame()                      # requests waiting for a graphics card
        self.waiting.setObjectName("pg_chat_queue")
        self.waiting.hide()
        self.lay.addWidget(self.waiting)
        self.scroll = own_scrollbars(QScrollArea())
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setMinimumHeight(200)
        self.lay.addWidget(self.scroll, 1)
        self.lay.addLayout(self._centred(self._composer()))
        self.note = plain("")
        self.note.setObjectName("pg_chat_note")
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.setStyleSheet(f"color: {self.ctx.muted}; font-size: 11px;")
        self.lay.addWidget(self.note)
        self.draw()

    # ------------------------------------------------------------ the parts that stay
    def _header(self) -> QHBoxLayout:
        top = QHBoxLayout()
        self.chats = QToolButton()
        self.chats.setObjectName("pg_chat_list")
        self.chats.setToolTip("Your conversations")
        self.chats.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.chats.setMenu(QMenu(self.chats))
        top.addWidget(self.chats)
        top.addStretch(1)
        for icon, name, tip, slot in (("pencil", "pg_chat_new", "New conversation", lambda: self.query({"do": "new"})),
                                      ("trash", "pg_chat_delete", "Delete this conversation", self.delete),
                                      ("gear", "pg_chat_settings_toggle", "Settings", self.toggle_settings)):
            b = _icon_button(icon, name, tip, self.ctx.muted)
            b.clicked.connect(lambda _=False, s=slot: s())
            top.addWidget(b)
        return top

    def _composer(self) -> QFrame:
        """One card: the data picked, when that is open, and the box under it."""
        card = QFrame()
        card.setObjectName("pg_chat_composer")
        col = QVBoxLayout(card)
        col.setContentsMargins(8, 4, 8, 4)
        col.setSpacing(4)
        self.pick = DataPick(self.look, self.ctx.muted)
        rule = QFrame()
        rule.setObjectName("pg_chat_rule")
        rule.setFixedHeight(1)
        for w in (self.pick, rule):
            w.hide()
            col.addWidget(w)
        row = QHBoxLayout()
        self.pick_button = _icon_button("search", "pg_chat_pick_toggle",
                                        "Pick the days, tabs and tags to ask about. The model gets just those, and looks "
                                        "nothing up.", self.colours["text"])
        self.pick_button.setCheckable(True)
        self.pick_button.setText("Data")
        self.pick_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.pick_button.toggled.connect(self.pick.setVisible)
        self.pick_button.toggled.connect(rule.setVisible)
        self.box = QLineEdit()
        self.box.setObjectName("pg_chat_box")
        self.box.setMaxLength(2000)
        self.box.setPlaceholderText(self.spec.get("prompt") or "Ask about your days, to-dos or time")
        self.box.returnPressed.connect(lambda: self.send())
        self.send_button = QPushButton("↑")
        self.send_button.setObjectName("pg_chat_send")
        self.send_button.setAccessibleName("Send")
        self.send_button.setToolTip("Send")
        self.send_button.clicked.connect(lambda _=False: self.send())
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
    def query(self, values: dict) -> None:
        values = {"chat": self.data.get("chat") or "", **values}
        got = self.ctx.ask("chat.query", values, self.spec.get("id") or "") if self.ctx.ask else None
        if got is not None:
            self.data = got
            self.draw()

    def send(self, text: str = "") -> None:
        text = text or self.box.text().strip()
        if not text or self.data.get("thinking"):
            return
        pick = {"pick": self.pick.value()} if self.pick_button.isChecked() else {}
        if pick and not pick["pick"]["tabs"]:
            self.note.setText("Tick what to look in: calendar, to-dos, timer or coursework.")
            return
        self.box.clear()
        self.query({"do": "send", "text": text, **pick})

    def look(self) -> None:
        """What the pick finds, without asking the model."""
        self.query({"do": "look", "pick": self.pick.value()})
        if self.data.get("look"):
            self.pick.say(self.data["look"])

    def delete(self) -> None:
        if self.data.get("chat"):
            self.query({"do": "delete"})

    def confirm(self, command: str, button) -> None:
        """A proposed change, to the engine as typed text; its reply said."""
        got = self.ctx.ask("chat.confirm", {"command": command}) if self.ctx.ask else None
        if got is not None:
            button.setEnabled(False)
            self.note.setText(str(got.get("message") or got.get("reply") or "Sent to the assistant."))

    def toggle_settings(self) -> None:
        self.settings.setVisible(not self.settings.isVisible())

    # ------------------------------------------------------------ drawing
    def draw(self) -> None:
        d = self.data
        self._draw_chats()
        self._draw_settings()
        self._draw_queue()
        opts = d.get("options") or {}
        self.pick.offer(opts.get("tabs") or [], opts.get("tags") or [])
        page = QWidget()
        page.setMaximumWidth(MAX_W)
        col = QVBoxLayout(page)
        col.setContentsMargins(4, 4, 4, 4)
        col.setSpacing(14)
        if d.get("summary"):
            folded = self._small("Earlier turns are folded into notes, to keep the model fast:\n" + str(d["summary"]))
            folded.setObjectName("pg_chat_summary")
            col.addWidget(folded)
        for t in d.get("turns") or []:
            row = QHBoxLayout()                      # not an alignment: that would cut a bubble of two lines to one
            if t.get("role") == "user":
                row.addStretch(1)
            row.addWidget(self._turn(t))
            col.addLayout(row)
        if not d.get("turns"):
            self._hello(col)
        col.addStretch(1)
        body = QWidget()
        outer = self._centred(page)
        outer.setContentsMargins(0, 0, 0, 0)
        body.setLayout(outer)
        self.scroll.setWidget(body)
        self._to_end()
        QTimer.singleShot(0, self._to_end)           # its height is known only once laid out
        thinking = bool(d.get("thinking"))
        self.send_button.setEnabled(not thinking)
        self.note.setText("Waiting for a graphics card" if d.get("waiting") else
                          "Writing an answer…" if thinking else
                          (f"Using {d['using']}" if d.get("using") else "The model is away."))
        if thinking and not self.timer.isActive():
            self.timer.start()
        elif not thinking:
            self.timer.stop()

    def _to_end(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _draw_chats(self) -> None:
        menu, title = self.chats.menu(), "New conversation"
        menu.clear()
        for c in self.data.get("chats") or []:
            cid, name = c.get("id"), str(c.get("title") or "New conversation")
            a = menu.addAction(name[:60].replace("&", "&&"))
            a.setCheckable(True)
            a.setChecked(cid == self.data.get("chat"))
            a.triggered.connect(lambda _=False, i=cid: self.query({"do": "open", "chat": i}))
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

    def _turn(self, t: dict) -> QWidget:
        mine = t.get("role") == "user"
        w = QFrame()
        w.setObjectName("pg_chat_turn_" + str(t.get("role")))
        col = QVBoxLayout(w)
        col.setContentsMargins(*((16, 10, 16, 10) if mine else (2, 0, 2, 0)))
        col.setSpacing(6)
        if t.get("picked"):
            with_ = self._small("With " + str(t["picked"]))
            with_.setObjectName("pg_chat_picked")
            col.addWidget(with_)
        if t.get("text"):
            said = plain(str(t["text"]))
            said.setObjectName("pg_chat_text")
            said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            col.addWidget(said)
        if mine:                                     # as wide as its words, up to a line that reads well
            font = self.font()
            font.setPixelSize(14)                    # what _look gives it, not applied to it yet
            wide = max((QFontMetrics(font).horizontalAdvance(line) for lab in w.findChildren(QLabel)
                        for line in lab.text().splitlines()), default=0)
            w.setFixedWidth(min(BUBBLE_W, wide + 40))
            return w
        self._how(col, t)
        for command in t.get("proposals") or []:
            b = QPushButton(f"Do it: {str(command)[:80]}")
            b.setObjectName("pg_chat_confirm")
            b.clicked.connect(lambda _=False, c=str(command), btn=b: self.confirm(c, btn))
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        return w

    def _how(self, col, t: dict) -> None:
        """What it did for this answer: open while it is being written, then
        folded under one small line."""
        doing = [str(x) for x in t.get("progress") or []]
        steps = [chat_step(s) for s in t.get("steps") or [] if isinstance(s, dict)]
        busy = t.get("status") in ("thinking", "waiting")
        if not (doing or steps):
            if busy:
                col.addWidget(self._small("…"))
            return
        told = QWidget()
        inner = QVBoxLayout(told)
        inner.setContentsMargins(8, 0, 0, 0)
        inner.setSpacing(3)
        if doing:
            # in order; the last one is where it is now
            lab = self._small("\n".join(("› " if busy and i == len(doing) - 1 else "✓ ") + x for i, x in enumerate(doing)))
            lab.setObjectName("pg_chat_progress")
            inner.addWidget(lab)
        if steps:
            lab = self._small("Looked at: " + "; ".join(steps))
            lab.setObjectName("pg_chat_steps")
            inner.addWidget(lab)
        if not busy:
            key = t.get("id")
            fold = QToolButton()
            fold.setObjectName("pg_chat_how")
            fold.setCheckable(True)
            fold.setCursor(Qt.CursorShape.PointingHandCursor)

            def show(on: bool) -> None:
                told.setVisible(on)
                fold.setText(("▾" if on else "▸") + "  How it answered")
                (self.shown_how.add if on else self.shown_how.discard)(key)
            fold.toggled.connect(show)
            fold.setChecked(key in self.shown_how)
            show(fold.isChecked())
            col.addWidget(fold, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(told)

    def _draw_queue(self) -> None:
        """Everything waiting for the model, each with its reason and a Remove."""
        rows = self.data.get("queue") or []
        if rows == getattr(self, "_queue_drawn", None):
            return
        self._queue_drawn = rows
        old = self.waiting.layout()
        if old is not None:
            QWidget().setLayout(old)
        self.waiting.setVisible(bool(rows))
        col = QVBoxLayout(self.waiting)
        col.setContentsMargins(16, 10, 10, 10)
        if rows:
            col.addWidget(plain(f"Waiting for the model ({len(rows)})"))
        for r in rows:
            line = QHBoxLayout()
            kind = "Command" if r.get("kind") == "command" else "Question"
            said = self._small(f"{kind}: {str(r.get('text') or '')[:120]}")
            said.setToolTip(str(r.get("why") or ""))
            line.addWidget(said, 1)
            b = pill("Remove", "pg_chat_queue_remove", checkable=False)
            b.clicked.connect(lambda _=False, r=r: self.query({"do": "remove", "kind": r.get("kind"), "id": r.get("id")}))
            line.addWidget(b)
            col.addLayout(line)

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
        for key, label in (("length", "Answers"), ("persona", "Manner"), ("model", "Model")):
            box = QComboBox()
            box.setObjectName(f"pg_chat_{key}")
            for v in opts.get(key + "s") or []:
                box.addItem(str(v).capitalize() if key != "model" else str(v), v)
            box.setCurrentIndex(max(0, box.findData(s.get(key))))
            box.activated.connect(lambda i, k=key, b=box: self.query({"do": "settings", k: b.itemData(i)}))
            form.addRow(label, box)
        traits = QLineEdit(str(s.get("traits") or ""))
        traits.setObjectName("pg_chat_traits")
        traits.setMaxLength(300)
        traits.setPlaceholderText("In a line, how it should talk (e.g. dry humour, short, uses emoji)")
        traits.editingFinished.connect(lambda: self.query({"do": "settings", "traits": traits.text()}))
        form.addRow("Character", traits)
        for tab in opts.get("tabs") or []:
            name = str(tab.get("name"))
            box = QCheckBox(f"{name.capitalize()}: {tab.get('about')}")
            box.setObjectName(f"pg_chat_tab_{name}")
            box.setChecked(bool(tab.get("on")))
            box.toggled.connect(lambda on, n=name: self.query({"do": "settings", "tabs": {n: on}}))
            form.addRow("" if form.rowCount() > 4 else "It may read", box)
