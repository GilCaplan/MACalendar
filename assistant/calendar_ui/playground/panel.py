"""One tab drawn from its description (T9b): a FeaturePanel like the built-in
ones, so the window reloads, themes and switches to it the same way.

It reads GET /tabs/<name>/view — the description and what each block reads,
in one answer — and draws the blocks in order through `blocks.make`. It acts
only through the named actions (`client.request_for`), then reads the view
again. The last view it drew stays on screen when the server is away, with a
line saying so.
"""
from __future__ import annotations

import collections
import logging
import threading
from urllib.parse import quote

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import styles
from assistant.calendar_ui.feature_panel import FeaturePanel
from assistant.calendar_ui.playground import blocks
from assistant.calendar_ui.scrollbars import own_scrollbars
from assistant.playground.client import TabError

logger = logging.getLogger(__name__)


def is_long(tab: dict) -> bool:
    """A tab long enough to want a way back up: a text to read, or many
    blocks (the phone's `PlaygroundTabView.isLong` says the same)."""
    b = [x for x in tab.get("blocks") or [] if isinstance(x, dict)]
    return len(b) >= 10 or any(x.get("type") == "text_pair" for x in b)


def described(name: str, label: str) -> type:
    """A built-in tab whose hand-built Mac screen RETIRED (catalog.RETIRED, MAC_RETIRED):
    a panel the window builds like any other (`create`), drawing the shipped
    description through the API, as the phone does."""
    class Described(TabPanel):
        feature_name = name

        @classmethod
        def create(cls, db, *, config=None, dark: bool = False):
            from assistant.playground.client import TabClient
            return cls(name, label, TabClient(config), dark=dark)
    Described.__name__ = Described.__qualname__ = f"Described_{name}"
    return Described


def _gone(widget) -> bool:
    """A widget whose C++ side was deleted (a redraw retired it)."""
    try:
        return sip.isdeleted(widget)
    except TypeError:
        return True


#: a counter's + and -: drawn on the card at once, sent behind it
TAPS = {"counter.add": 1, "counter.subtract": -1}
#: the hub's own words for a minus with nothing pressed today (timer/routes.py)
NOTHING_TO_TAKE_OFF = ("Nothing pressed today to take off. To take off a press from an earlier day, "
                       "open Every press under More.")
AGAIN_MS = 5000
#: the tab is read again this long after the last tap of a run
TAP_REST_MS = 600



def said_back(action: str, got) -> str:
    """What the server said to an action, when the tab will not show it
    itself: Surprise me on an empty list answered "Ideas is empty" and the
    words were dropped, so the button looked broken (Gil, 2026-12-21)."""
    if action == "todo.surprise" and isinstance(got, dict) and not got.get("todo"):
        return str(got.get("message") or "")
    return ""

class TabPanel(FeaturePanel):
    _loaded = pyqtSignal(object, str, int)     # (view or None, error sentence, the taps made when it was asked for)
    _tapped = pyqtSignal(str, int, object, str)  # (item id, by, answer or None, error sentence)
    _answered = pyqtSignal(object, object, str)  # (callback, answer or None, error sentence)

    def __init__(self, name: str, label: str, client, *, dark: bool = False,
                 sync: bool = False) -> None:
        super().__init__()
        self.feature_name = name
        self.title = label
        self._client, self._dark, self._sync = client, dark, sync
        self._view: dict | None = None
        self._folds: dict[str, bool] = {}      # a folding heading's id -> shown
        self._switch_pick: dict[str, int] = {}  # a switch's id -> the option shown
        self._switch_buttons: dict[str, list] = {}
        self._switch_blocks: dict[str, list] = {}
        self._switched: dict[str, tuple[str, int]] = {}
        self._sections: dict[str, list] = {}
        self._loading = False                  # a read on its way (showEvent does not start a second)
        self._pending_reveal = None            # (item id, missing) until the first draw
        self._loaded.connect(self._on_loaded)
        self._taps = 0                         # taps ever made: a view asked for before the last one is old
        self._unsent: collections.deque = collections.deque()
        self._waiting = 0                      # taps not answered yet
        self._sender: threading.Thread | None = None
        self._tapped.connect(self._on_tapped)
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.setInterval(TAP_REST_MS)
        self._rest.timeout.connect(self._after_taps)
        self._answered.connect(self._on_answered)
        #: a tab the server did not answer for is asked for again while it is on screen
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.setInterval(AGAIN_MS)
        self._again.timeout.connect(lambda: self.isVisible() and not self._loading and self.reload())

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        #: set by the window for a tab the person may edit (`host.py`)
        self.on_edit = None
        bar = QHBoxLayout()
        bar.setContentsMargins(24, 8, 24, 0)
        bar.addStretch(1)
        self._edit_btn = QPushButton("Edit tab")
        self._edit_btn.setObjectName("pg_edit_tab")
        self._edit_btn.clicked.connect(lambda _=False: self.on_edit and self.on_edit(self.feature_name))
        self._edit_btn.hide()
        bar.addWidget(self._edit_btn)
        outer.addLayout(bar)
        self._note = QLabel()
        self._note.setObjectName("pg_note")
        self._note.setWordWrap(True)
        self._note.hide()
        outer.addWidget(self._note)
        # own scrollbars: the Back to top button reads the vertical one (scrollbars.py)
        scroll = own_scrollbars(QScrollArea())
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._body = QWidget()
        self._lay = QVBoxLayout(self._body)
        self._lay.setContentsMargins(24, 16, 24, 16)
        self._lay.setSpacing(10)
        scroll.setWidget(self._body)
        scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._scroll = scroll
        outer.addWidget(scroll, 1)

    def showEvent(self, event):                        # noqa: N802 - Qt's name
        """Shown with nothing drawn yet: read now. A tab is otherwise read when
        the window reloads its panels, which happens when the calendar file
        changes, so after a restart a retired built-in (Tasks, Timer) sat
        empty until something else was saved (Gil, 2026-12-02)."""
        super().showEvent(event)
        if (self._view is None or not self._note.isHidden()) and not self._loading:
            self.reload()

    # ------------------------------------------------------------ contract
    @property
    def wants_rail(self) -> bool:
        """While its one block has a side panel open (Ask's chats, T35)."""
        block = getattr(self, "_rail_block", None)
        return bool(block is not None and getattr(block, "wants_rail", False))

    def reload(self) -> None:
        self._loading = True
        if self._sync:
            self._fetch()
        else:
            threading.Thread(target=self._fetch, daemon=True, name=f"tab-{self.feature_name}").start()

    def reveal(self, item_id, missing=None) -> bool:
        """Scroll an item's card into view (an event's linked to-do, one tap
        away); False when no card shows it (a done one, a filter).

        A tab not drawn yet (its first read is still on its way) holds the
        request and answers it when the cards arrive, calling `missing` then
        if none shows the item; it said False before, which read an open
        to-do as a done one."""
        if self._view is None:
            self._pending_reveal = (item_id, missing)
            return True
        for card in self._body.findChildren(QFrame, "pg_card"):
            if card.property("item_id") != str(item_id):
                continue
            for sk, members in self._switch_blocks.items():        # in the list not shown: show it
                for n, w in members:
                    if w.isAncestorOf(card) and self._switch_pick.get(sk) != n:
                        self._switch_to(sk, n)
            for fk, members in self._sections.items():              # under a folded heading: open it
                if any(w.isAncestorOf(card) for w in members) and not self._folds.get(fk):
                    btn = self.findChild(QWidget, f"pg_fold_{fk}")
                    if btn is not None:
                        btn.setChecked(True)
            if card.isVisibleTo(self):
                self._scroll.ensureWidgetVisible(card)
                return True
        return False

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        if self._view is not None:
            self._draw(self._view)

    # ------------------------------------------------------------ data
    def _fetch(self) -> None:
        taps = self._taps
        try:
            view = self._client.view(self.feature_name)
            self._loaded.emit(view, "", taps)
            self._client.keep_copies(view)     # a task's files, when every device keeps them
        except TabError as e:
            self._loaded.emit(None, str(e), taps)
        except Exception:                      # noqa: BLE001 - a tab never takes the window down
            logger.exception("tab %s could not be read", self.feature_name)
            self._loaded.emit(None, "This tab could not be read.", taps)

    def _on_loaded(self, view, error: str, taps: int) -> None:
        self._loading = False
        if view is not None and (taps != self._taps or self._waiting):
            self._rest.start()                 # read before the last tap: it would undo it on screen
            return
        self._say(error)
        if error:
            self._again.start()
        self._edit_btn.setVisible(self.on_edit is not None)
        if view is not None:
            self._view = view
            self._draw(view)
            pending, self._pending_reveal = self._pending_reveal, None
            if pending is not None and not self.reveal(pending[0]) and pending[1] is not None:
                pending[1]()

    def reading_plan(self, block_id: str, body: dict | None = None) -> dict:
        """A reading's plan on this tab: read (no body) or saved, through its
        fixed route; the tab is read again after a save."""
        path = f"/tabs/{quote(self.feature_name, safe='')}/reading/{quote(block_id, safe='')}"
        got = self._client.call("POST" if body is not None else "GET", path, body)
        if body is not None:
            self.reload()
        return got

    def reading_sections(self, block_id: str, work: str) -> list:
        """One book's sections, as this tab's reading names them."""
        path = (f"/tabs/{quote(self.feature_name, safe='')}/reading/{quote(block_id, safe='')}/sections"
                f"?work={quote(work[:120], safe='')}")
        return list(self._client.call("GET", path).get("sections") or [])

    def library_search(self, words: str) -> list:
        """Books in the hub's library whose names hold the words."""
        return list(self._client.call("GET", f"/library?q={quote(words[:200], safe='')}").get("works") or [])

    def library_browse(self, path: str) -> dict:
        """One level of the hub's library, in Sefaria's order (GET /library/browse)."""
        return dict(self._client.call("GET", f"/library/browse?path={quote(path[:500], safe='')}") or {})

    def _switch_row(self, key: str, spec: dict, data: dict):
        """Today / General: a button per option with how many items its blocks
        hold; one option's blocks shown at a time (kept across redraws)."""
        row = QWidget()
        row.setObjectName("pg_switch")
        # one control, the picked side filled (Gil, 2026-12-05: "looks awkward")
        row.setStyleSheet(
            "QWidget#pg_switch { background: rgba(128,128,128,0.14); border-radius: 10px; }"
            " QWidget#pg_switch QPushButton { border: none; background: transparent; border-radius: 8px;"
            f" padding: 4px 10px; font-weight: 600; color: {styles.D_GRAY_TEXT if self._dark else styles.GRAY_TEXT}; }}"
            f" QWidget#pg_switch QPushButton:checked {{ background: {styles.BLUE};"
            f" color: {styles.on_color(styles.BLUE)}; }}")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)
        self._switch_pick.setdefault(key, 0)
        buttons = []
        for n, o in enumerate(spec.get("options") or []):
            count = sum(len((data.get(b) or {}).get("items") or []) for b in o.get("show") or [])
            b = QPushButton(f"{o.get('label')} · {count}")
            b.setObjectName(f"pg_switch_{key}_{n}")
            b.setCheckable(True)
            b.setChecked(self._switch_pick[key] == n)
            b.setMinimumHeight(32)
            b.clicked.connect(lambda _=False, n=n: self._switch_to(key, n))
            buttons.append(b)
            lay.addWidget(b, 1)
        self._switch_buttons[key] = buttons
        return row

    def _switch_to(self, key: str, n: int):
        self._switch_pick[key] = n
        for i, b in enumerate(self._switch_buttons.get(key, [])):
            b.setChecked(i == n)
        for opt, w in self._switch_blocks.get(key, []):
            w.setVisible(opt == n)

    def _fold_row(self, key: str, text: str):
        """A folding heading: its arrow and text, a click shows or hides the
        blocks under it (kept across redraws)."""
        b = QToolButton()
        b.setObjectName(f"pg_fold_{key}")
        b.setText("  " + text)
        b.setCheckable(True)
        b.setChecked(self._folds[key])
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setArrowType(Qt.ArrowType.DownArrow if self._folds[key] else Qt.ArrowType.RightArrow)
        b.setStyleSheet(blocks.fold_style(self._dark))

        def flip(on: bool):
            self._folds[key] = on
            b.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
            for w in self._sections.get(key, []):
                w.setVisible(on)
        b.toggled.connect(flip)
        return b

    def _say(self, sentence: str) -> None:
        self._note.setText(sentence)
        self._note.setVisible(bool(sentence))

    def _mark_read_button(self, tab: dict, data: dict):
        """Mark as read for the day's section at the foot of a reading (Gil,
        2026-12-06), the same mark its day squares make: None when the tab has
        no marks for a reading, or nothing to read today."""
        for spec in tab.get("blocks") or []:
            if not (isinstance(spec, dict) and spec.get("type") == "day_marks" and spec.get("reads")):
                continue
            text = data.get(spec["reads"]) or {}
            marks = data.get(spec.get("id") or "") or {}
            day = str(text.get("day") or marks.get("today") or "")
            if not text.get("items") or not day:
                return None
            got = next((d for d in marks.get("days") or [] if d.get("date") == day), {})
            b = QPushButton("Unmark" if got.get("done") else "Mark as read")
            b.setObjectName("pg_foot_mark_read")
            b.setToolTip(f"Marks {day}'s reading as read (the same as its square in the marks)")
            rs, row, field = str(spec.get("set") or ""), got.get("row") if got.get("done") else None, spec.get("field")

            def mark(_=False, row=row, rs=rs, field=field, day=day):
                if row:
                    self.act("rows.delete", None, row, rs)
                else:
                    self.act("rows.add", {field: day}, None, rs)
            b.clicked.connect(mark)
            return b
        return None

    def act(self, action: str, values: dict | None = None, row_id=None, record_set: str = "") -> bool:
        """The one door a block acts through. False (and the reason shown)
        when the server refused or is away."""
        if action in TAPS and row_id is not None:
            return self._tap(action, str(row_id))
        try:
            got = self._client.act(self.feature_name, action, values, row_id, record_set)
        except TabError as e:
            self._say(str(e))
            return False
        self.reload()
        self._say(said_back(action, got))
        return True

    def _tap(self, action: str, item_id: str) -> bool:
        """A counter's + or -. It used to hold the window until the server
        answered and then redraw the whole tab, every tap (Gil, 2026-12-21:
        "the counter is laggy"). Now the card moves at once, the taps go one
        after another behind it, and the tab is read once they stop."""
        if TAPS[action] < 0 and self._today(item_id) <= 0:
            # today never goes below zero: the hub refuses it, and the card is not moved first
            self._say(NOTHING_TO_TAKE_OFF)
            return False
        self._taps += 1
        self._waiting += 1
        self._say("")
        self._move_count(item_id, by=TAPS[action])
        self._unsent.append((action, item_id))
        if self._sync:
            self._send_taps()
        elif self._sender is None or not self._sender.is_alive():
            # not a daemon: closing the window still sends what was tapped
            self._sender = threading.Thread(target=self._send_taps, name=f"tab-{self.feature_name}-taps")
            self._sender.start()
        return True

    def _send_taps(self) -> None:
        while self._unsent:
            action, item_id = self._unsent.popleft()
            answer, error = None, ""
            try:
                answer = self._client.act(self.feature_name, action, None, item_id, "")
            except TabError as e:
                error = str(e)
            except Exception:                  # noqa: BLE001 - a tab never takes the window down
                logger.exception("tab %s: %s failed", self.feature_name, action)
                error = "That did not work. Try again in a minute."
            try:
                self._tapped.emit(item_id, TAPS[action], answer, error)
            except RuntimeError:               # the window closed meanwhile: still send the rest
                pass

    def _on_tapped(self, item_id: str, by: int, answer, error: str) -> None:
        self._waiting -= 1
        if error:                              # not counted: taken off the card again
            self._move_count(item_id, by=-by)
            self._say(error)
        elif isinstance(answer, dict):
            self._move_count(item_id, answer=answer)
            self._rest.start()
        if self._unsent and not self._sync and not (self._sender and self._sender.is_alive()):
            self._sender = threading.Thread(target=self._send_taps, name=f"tab-{self.feature_name}-taps")
            self._sender.start()               # tapped just as the last run ended

    def _today(self, item_id: str) -> int:
        """Presses today on that counter's card, as drawn now (taps not yet answered included)."""
        for w in self._body.findChildren(blocks.Cards):
            for item in (w.data.get("items") or []) if w.spec.get("source") == "counters" else []:
                if str(item.get("id")) == item_id:
                    return int(item.get("today_count") or 0)
        return 1                               # not drawn here: the hub decides

    def _move_count(self, item_id: str, by: int = 0, answer: dict | None = None) -> None:
        for w in self._body.findChildren(blocks.Cards):
            if w.spec.get("source") == "counters":
                w.move_count(item_id, by, answer)

    def _after_taps(self) -> None:
        # not under a button held down: a redraw there would swallow the click
        if self._waiting or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self._rest.start()
        else:
            self.reload()

    def ask_later(self, action: str, values: dict | None, row_id, done) -> None:
        """`ask`, off the window's thread, for an answer that takes a while (a
        larger model writing lines): `done(answer or None)` runs back on the
        window's thread, the reason shown first when refused."""
        if self._sync:
            done(self.ask(action, values, row_id))
            return

        def run():
            try:
                got = self._client.act(self.feature_name, action, values, row_id, "")
            except TabError as e:
                self._answered.emit(done, None, str(e))
                return
            except Exception:                  # noqa: BLE001 - a tab never takes the window down
                logger.exception("tab %s: %s failed", self.feature_name, action)
                self._answered.emit(done, None, "That did not work. Try again in a minute.")
                return
            self._answered.emit(done, got, "")
        threading.Thread(target=run, daemon=True, name=f"tab-{self.feature_name}-ask").start()

    def _on_answered(self, done, got, error: str) -> None:
        self._say(error)
        done(got)

    def ask(self, action: str, values: dict | None = None, row_id=None, *, reload: bool = False,
            record_set: str = ""):
        """A named action whose ANSWER the block draws (a preview, what an
        apply made). None, with the reason shown, when refused or away."""
        try:
            got = self._client.act(self.feature_name, action, values, row_id, record_set)
        except TabError as e:
            self._say(str(e))
            return None
        self._say("")
        if reload:
            self.reload()
        return got

    # ------------------------------------------------------------ drawing
    def _draw(self, view: dict) -> None:
        # Off the screen and out of the tree NOW (a redraw can come from a
        # click inside the very block being replaced), deleted by Qt later;
        # held until the next redraw so Python does not free one mid-signal.
        # The focus goes to the panel BEFORE the old blocks are hidden: hiding the
        # widget that has it makes Qt hand it to the next one in the tab order,
        # the toolbar's search box, so a click on a Timer card "opened the search
        # bar" (Gil, 2026-12-05).
        had = QApplication.focusWidget()
        if had is not None and self.isAncestorOf(had):
            self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        retired = []
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget() is not None:
                w = item.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
                retired.append(w)
        self._retired = retired
        tab = view.get("tab") or {}
        data = view.get("data") or {}
        # a tab may say how wide its content grows (Tasks: a list read top to bottom), centred
        width = int(tab.get("width") or 0)
        self._body.setMaximumWidth(width + 48 if width > 0 else QWIDGETSIZE_MAX)
        ctx = blocks.Ctx(tab=tab, act=self.act, dark=self._dark, ask=self.ask, ask_any=self.ask,
                         ask_later=self.ask_later,
                         reading_plan=self.reading_plan, reading_sections=self.reading_sections,
                         library_search=self.library_search,
                         library_browse=self.library_browse,
                         search_face=self._client.search_face, search_job=self._client.search_job,
                         photo_thumb=self._client.photo_thumb,
                         face_crop=self._client.face_crop, photo_full=self._client.photo_full,
                         reload=self.reload)
        section: list | None = None            # the blocks under a folding heading
        section_key = ""
        self._sections: dict[str, list] = {}
        # a switch (Today / General): block id -> (switch id, option); one option shown at a time
        self._switched: dict[str, tuple[str, int]] = {}
        self._switch_blocks: dict[str, list] = {}
        for i, spec in enumerate(tab.get("blocks") or []):
            if isinstance(spec, dict) and spec.get("type") == "segments":
                sk = spec.get("id") or str(i)
                for n, o in enumerate(spec.get("options") or []):
                    for bid in o.get("show") or []:
                        self._switched[str(bid)] = (sk, n)
        fills = False                          # one block that takes the whole tab
        for i, spec in enumerate(tab.get("blocks") or []):
            if not isinstance(spec, dict):
                continue
            key = spec.get("id") or str(i)
            if spec.get("type") == "heading" and not spec.get("sub"):
                section, section_key = None, ""
                if spec.get("fold") in ("open", "closed"):
                    if key not in self._folds:                  # its first draw: as described
                        self._folds[key] = spec["fold"] == "open"
                    w = self._fold_row(key, str(spec.get("text") or ""))
                    self._lay.addWidget(w)
                    section, section_key = self._sections.setdefault(key, []), key
                    continue
            if spec.get("type") == "segments":
                w = self._switch_row(key, spec, data)
                self._lay.addWidget(w)
                continue
            try:
                w = blocks.make(spec, data.get(key) or {}, ctx)
            except Exception:                  # noqa: BLE001 - one bad block, not a blank tab
                logger.exception("tab %s: a block failed to draw", self.feature_name)
                w = blocks.unknown(spec, ctx)
            fills = getattr(w, "fills", False) and len(tab["blocks"]) == 1
            self._lay.addWidget(w, 1 if fills else 0)
            if key in self._switched:
                sk, n = self._switched[key]
                self._switch_blocks.setdefault(sk, []).append((n, w))
                w.setVisible(self._switch_pick.get(sk, 0) == n)
            if section is not None:
                section.append(w)
                w.setVisible(self._folds.get(section_key, True))
        if is_long(tab):                       # a day's reading ends with the way back up
            top = QPushButton("Back to top")
            top.setObjectName("pg_back_to_top")
            bar = self._scroll.verticalScrollBar()
            top.clicked.connect(lambda _=False: bar.setValue(0))
            foot = QWidget()
            foot.setObjectName("pg_page_foot")
            fl = QHBoxLayout(foot)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.addWidget(top, 1)
            mark = self._mark_read_button(tab, data)
            if mark is not None:               # ...and, beside it, the day's reading marked read
                fl.addWidget(mark, 1)
            self._lay.addWidget(foot)
            # ...only when there is a way down to come back from (Tasks drew it under three rows)
            foot.setVisible(bar.maximum() > 0)
            bar.rangeChanged.connect(lambda _lo, hi, b=foot: b.setVisible(hi > 0) if not _gone(b) else None)
        if not fills:
            self._lay.addStretch(1)
        self._rail_block = w if fills else None    # its one block may have a side panel of its own
        refresh = getattr(self.window(), "refresh_rail", None)
        if callable(refresh):
            refresh()
