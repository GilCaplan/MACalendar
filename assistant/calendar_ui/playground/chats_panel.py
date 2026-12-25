"""Ask's chats, on the side (T35, Gil's pick A, 2026-12-22).

Search on top, then Pinned, the folders, and the chats in no folder by Today /
This week / Earlier, every chat reachable page by page, and Recently deleted at
the bottom. A branch sits under the chat it came from.

    click / Enter     open                 Ctrl+F   search
    double-click / F2 rename in place      Ctrl+N   new chat
    drag              into a folder        Delete   into Recently deleted (Undo)
    right-click       pin, move to, delete, folders

The server does the work (`features/ask/view.py`: list, search, pin, move,
folder_*, delete, restore, purge); this draws what it says and asks again
after each change. While it is open the window folds its sidebar to a strip
of icons (`Sidebar.set_rail`), so the two are one column, not two.
"""
from __future__ import annotations

import datetime as _dt
import html

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from assistant.calendar_ui import icons
from assistant.calendar_ui.scrollbars import own_scrollbars

#: the panel's width
WIDTH = 268
#: how long Undo stays after a delete, in ms
UNDO_MS = 8000
#: how long typing rests before the search is sent, in ms
SEARCH_MS = 250

ROLE = Qt.ItemDataRole.UserRole

#: what the panel had open, kept across a redraw of the tab (which makes the
#: chat block, and this, again): the open folders, how many pages, Recently deleted
KEPT: dict = {"folders": set(), "shown": 0, "bin": False}


def _when(stamp: str, today: _dt.date) -> str:
    try:
        day = _dt.date.fromisoformat(str(stamp)[:10])
    except ValueError:
        return "Earlier"
    if day >= today:
        return "Today"
    if (today - day).days < 7:
        return "This week"
    return "Earlier"


class ChatsTree(QTreeWidget):
    """The tree. A drop is not done by Qt: the panel asks the server to move,
    then draws what the server says."""

    def __init__(self, panel: ChatsPanel) -> None:
        super().__init__()
        self.panel = panel
        self.setObjectName("pg_chats_tree")
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(16, 16))

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt's name
        target = self.itemAt(event.position().toPoint())
        moving = [it.data(0, ROLE) for it in self.selectedItems()]
        event.ignore()                               # Qt moves nothing itself
        self.panel.dropped(moving, target.data(0, ROLE) if target is not None else None)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt's name
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.state() != QAbstractItemView.State.EditingState:
            self.panel.delete_selected()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.state() != QAbstractItemView.State.EditingState:
            it = self.currentItem()
            if it is not None:
                self.panel.activated(it)
                return
        super().keyPressEvent(event)


class ChatsPanel(QFrame):
    """`ask(values)` gets the server's answer and draws nothing; `act(values)`
    sends a change through the chat block, which draws the chat it answers with;
    `open_chat(id, turn)` opens a chat (at a message, from a search)."""

    loose_shown = property(lambda self: KEPT["shown"], lambda self, v: KEPT.__setitem__("shown", v),
                           doc="how many chats in no folder are drawn (pages)")
    bin_open = property(lambda self: KEPT["bin"], lambda self, v: KEPT.__setitem__("bin", v))

    def __init__(self, ask, act, open_chat, colours: dict) -> None:
        super().__init__()
        self.setObjectName("pg_chats_panel")
        self.setFixedWidth(WIDTH)
        self._ask, self._act, self._open = ask, act, open_chat
        self.colours = colours
        self.current = ""                            # the chat on screen
        self.data: dict = {}                         # the last `list` answer
        self.folder_rows: dict[str, list] = {}       # an open folder's chats
        self.open_folders: set[str] = KEPT["folders"]   # the same set: kept across a redraw
        self.bin_rows: list = []
        self.undo_ids: list[str] = []
        self._drawing = False
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(0)
        self._soon.timeout.connect(self.reload)

        col = QVBoxLayout(self)
        col.setContentsMargins(10, 4, 8, 8)
        col.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(4)
        self.search = QLineEdit()
        self.search.setObjectName("pg_chats_search")
        self.search.setPlaceholderText("Search chats   Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", colours["muted"], 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(lambda _t: self._wait.start())
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(SEARCH_MS)
        self._wait.timeout.connect(self.run_search)
        top.addWidget(self.search, 1)
        self.new_folder_button = self._tool("folder", "pg_chats_new_folder", "New folder")
        self.new_folder_button.clicked.connect(lambda _=False: self.new_folder(""))
        self.new_chat_button = self._tool("pencil", "pg_chats_new", "New chat   Ctrl+N")
        self.new_chat_button.clicked.connect(lambda _=False: self._act({"do": "new"}))
        top.addWidget(self.new_folder_button)
        top.addWidget(self.new_chat_button)
        col.addLayout(top)

        self.tree = own_scrollbars(ChatsTree(self))
        self.tree.itemClicked.connect(lambda it, _c: self.activated(it))
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.start_rename(it))
        self.tree.itemExpanded.connect(self._expanded)
        self.tree.itemCollapsed.connect(self._collapsed)
        self.tree.itemChanged.connect(self._renamed)
        self.tree.customContextMenuRequested.connect(self._menu)
        col.addWidget(self.tree, 1)

        self.found = own_scrollbars(QListWidget())
        self.found.setObjectName("pg_chats_found")
        self.found.setFrameShape(QFrame.Shape.NoFrame)
        self.found.setWordWrap(True)
        self.found.itemClicked.connect(self._open_found)
        self.found.itemActivated.connect(self._open_found)
        self.found.hide()
        col.addWidget(self.found, 1)
        self.nothing = QLabel("Nothing found")
        self.nothing.setObjectName("pg_chats_nothing")
        self.nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nothing.hide()
        col.addWidget(self.nothing)

        self.undo_bar = QFrame()
        self.undo_bar.setObjectName("pg_chats_undo")
        bar = QHBoxLayout(self.undo_bar)
        bar.setContentsMargins(10, 6, 6, 6)
        self.undo_text = QLabel("")
        bar.addWidget(self.undo_text, 1)
        self.undo_button = QPushButton("Undo")
        self.undo_button.setObjectName("pg_chats_undo_button")
        self.undo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_button.clicked.connect(lambda _=False: self.undo())
        bar.addWidget(self.undo_button)
        self.undo_bar.hide()
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.timeout.connect(self.undo_bar.hide)
        col.addWidget(self.undo_bar)
        self.restyle(colours)

    # ------------------------------------------------------------ looks
    def _tool(self, icon: str, name: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName(name)
        b.setProperty("icon_name", icon)
        b.setIcon(icons.icon(icon, self.colours["muted"], 18))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.setAccessibleName(tip.split("   ")[0])
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def restyle(self, colours: dict) -> None:
        self.colours = c = colours
        for b in (self.new_folder_button, self.new_chat_button):
            b.setIcon(icons.icon(b.property("icon_name"), c["said"] if b is self.new_chat_button else c["muted"], 18))
        self.setStyleSheet(f"""
QFrame#pg_chats_panel {{ background: transparent; border: none; border-right: 1px solid {c['line']}; }}
QLineEdit#pg_chats_search {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 10px;
    padding: 5px 8px; color: {c['text']}; font-size: 13px; }}
QLineEdit#pg_chats_search:focus {{ border-color: {c['accent']}; }}
QToolButton#pg_chats_new_folder, QToolButton#pg_chats_new {{ background: transparent; border: none; border-radius: 8px; padding: 5px; }}
QToolButton#pg_chats_new_folder:hover, QToolButton#pg_chats_new:hover {{ background: {c['hover']}; }}
QTreeWidget#pg_chats_tree, QListWidget#pg_chats_found {{ background: transparent; border: none; color: {c['text']};
    font-size: 13px; outline: 0; }}
QTreeWidget#pg_chats_tree::item, QListWidget#pg_chats_found::item {{ padding: 4px 2px; border-radius: 7px; }}
QTreeWidget#pg_chats_tree::item:hover, QListWidget#pg_chats_found::item:hover {{ background: {c['hover']}; }}
QTreeWidget#pg_chats_tree::item:selected, QListWidget#pg_chats_found::item:selected {{
    background: {_soft(c['accent'], 0.18)}; color: {c['text']}; }}
/* the space left of a chat's name is not a tile of its own: only the name is marked */
QTreeWidget#pg_chats_tree::branch:selected, QTreeWidget#pg_chats_tree::branch:hover {{ background: transparent; }}
QLabel#pg_chats_nothing {{ color: {c['muted']}; font-size: 12px; padding: 12px; }}
QFrame#pg_chats_undo {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 10px; }}
QFrame#pg_chats_undo QLabel {{ color: {c['text']}; font-size: 12px; background: transparent; }}
QPushButton#pg_chats_undo_button {{ background: transparent; border: none; color: {c['said']}; font-weight: 700; padding: 2px 8px; }}
""")
        # the arrows' column of a chosen row is painted from the palette, not the
        # style sheet: the same soft colour, or a block of the system's blue shows there
        from PyQt6.QtGui import QColor, QPalette
        soft = QColor(c["accent"])
        soft.setAlphaF(0.18)
        for view in (self.tree, self.found):
            pal = view.palette()
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                pal.setColor(group, QPalette.ColorRole.Highlight, soft)
                pal.setColor(group, QPalette.ColorRole.HighlightedText, QColor(c["text"]))
            view.setPalette(pal)
        if self.data:
            self.draw()

    # ------------------------------------------------------------ loading
    def reload_soon(self) -> None:
        """Ask again once the screen is drawn; several calls in a row ask once."""
        self._soon.start()

    def reload(self) -> None:
        """Ask again: the page, every open folder, and Recently deleted if open.
        Not while a name is being typed in place: that would throw it away."""
        if self.tree.state() == QAbstractItemView.State.EditingState:
            self._soon.start(400)
            return
        got = self._ask({"do": "list"})
        if not got or "panel" not in got:
            return
        self.data = got["panel"]
        rows = list(self.data.get("chats") or [])
        more, offset = bool(self.data.get("more")), len(rows)
        while more and offset < self.loose_shown:       # the pages already scrolled to stay drawn
            nxt = self._ask({"do": "list", "offset": offset}) or {}
            page = nxt.get("panel") or {}
            rows += page.get("chats") or []
            more, offset = bool(page.get("more")), len(rows)
            if not page.get("chats"):
                break
        self.data["chats"], self.data["more"] = rows, more
        self.loose_shown = max(self.loose_shown, len(rows))
        known = {f["id"] for f in self.data.get("folders") or []}
        self.open_folders &= known
        self.folder_rows = {}
        for fid in self.open_folders:
            self._load_folder(fid)
        if self.bin_open:
            self._load_bin()
        self.draw()

    def _load_folder(self, fid: str) -> None:
        got = self._ask({"do": "list", "folder": fid}) or {}
        self.folder_rows[fid] = list((got.get("panel") or {}).get("chats") or [])

    def _load_bin(self) -> None:
        got = self._ask({"do": "list", "deleted": True}) or {}
        self.bin_rows = list((got.get("panel") or {}).get("chats") or [])

    def load_more(self) -> None:
        got = self._ask({"do": "list", "offset": len(self.data.get("chats") or [])}) or {}
        page = got.get("panel") or {}
        self.data["chats"] = list(self.data.get("chats") or []) + list(page.get("chats") or [])
        self.data["more"] = bool(page.get("more"))
        self.loose_shown = len(self.data["chats"])
        self.draw()

    def set_current(self, cid: str) -> None:
        """The chat on screen, in bold. Only the rows change: a redraw here
        would delete the row a double-click is still on."""
        if cid == self.current:
            return
        self.current = cid
        self._drawing = True
        for it in _all_items(self.tree):
            role = it.data(0, ROLE) or ()
            if role and role[0] == "chat":
                f = QFont(it.font(0))
                f.setBold(role[1] == cid)
                it.setFont(0, f)
        self._drawing = False

    # ------------------------------------------------------------ drawing
    def _item(self, parent, words: str, role: tuple, *, icon: str = "", bold: bool = False,
              muted: bool = False, editable: bool = False) -> QTreeWidgetItem:
        it = QTreeWidgetItem(parent, [words])
        it.setData(0, ROLE, role)
        flags = Qt.ItemFlag.ItemIsEnabled
        if role[0] in ("chat", "folder"):
            flags |= Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled
        if role[0] in ("folder", "section", "chat"):
            flags |= Qt.ItemFlag.ItemIsDropEnabled
        if role[0] == "deleted":
            flags |= Qt.ItemFlag.ItemIsSelectable
        if editable:
            flags |= Qt.ItemFlag.ItemIsEditable
        it.setFlags(flags)
        if icon:
            it.setIcon(0, icons.icon(icon, self.colours["muted"], 16))
        if bold or muted:
            f = QFont(it.font(0))
            f.setBold(bold)
            it.setFont(0, f)
        if muted:
            it.setForeground(0, _brush(self.colours["muted"]))
        return it

    def _section(self, words: str, role: tuple) -> QTreeWidgetItem:
        it = self._item(self.tree, words.upper(), role)
        f = QFont(it.font(0))
        f.setPointSizeF(max(7.0, f.pointSizeF() - 2))
        f.setBold(True)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
        it.setFont(0, f)
        it.setForeground(0, _brush(self.colours["muted"]))
        it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        return it

    def _chats_into(self, parent, rows: list[dict]) -> None:
        """Chats under `parent`, each branch under the chat it came from when that one is here too."""
        ids = {r["id"] for r in rows}
        made: dict[str, QTreeWidgetItem] = {}
        for r in rows:
            up = r.get("branch_of") or ""
            if up in ids and up != r["id"]:
                continue
            made[r["id"]] = self._chat_item(parent, r)
        left = [r for r in rows if r["id"] not in made]
        for _ in range(8):                             # branches of branches
            still = []
            for r in left:
                host = made.get(r.get("branch_of") or "")
                if host is None:
                    still.append(r)
                    continue
                made[r["id"]] = self._chat_item(host, r, branch=True)
                host.setExpanded(True)
            if not still or len(still) == len(left):
                for r in still:
                    made[r["id"]] = self._chat_item(parent, r)
                break
            left = still

    def _chat_item(self, parent, r: dict, branch: bool = False) -> QTreeWidgetItem:
        name = str(r.get("title") or "New conversation")
        it = self._item(parent, name, ("chat", r["id"], r.get("folder") or ""),
                        icon="pin" if r.get("pinned") else ("link" if branch else ""),
                        bold=r["id"] == self.current, editable=True)
        it.setToolTip(0, name + ("\nA branch of the chat above it" if branch else ""))
        if r["id"] == self.current:
            it.setSelected(True)
            self.tree.setCurrentItem(it)
        return it

    def _folder_items(self, parent, folders: list[dict], up: str) -> None:
        for f in [f for f in folders if (f.get("parent") or "") == up]:
            n = int(f.get("count") or 0)
            it = self._item(parent, str(f["name"]), ("folder", f["id"]), icon="folder", editable=True)
            it.setToolTip(0, f"{f['name']} · {n} chat{'s' if n != 1 else ''}")
            it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            self._folder_items(it, folders, f["id"])
            if f["id"] in self.folder_rows:
                self._chats_into(it, self.folder_rows[f["id"]])
            if f["id"] in self.open_folders:
                it.setExpanded(True)

    def draw(self) -> None:
        d = self.data
        self._drawing = True
        top = self.tree.verticalScrollBar().value()
        self.tree.clear()
        pinned = d.get("pinned") or []
        if pinned:
            sec = self._section("Pinned", ("section", "pinned"))
            self._chats_into(sec, pinned)
            sec.setExpanded(True)
        folders = d.get("folders") or []
        if folders:
            sec = self._section("Folders", ("section", "folders"))
            self._folder_items(sec, folders, "")
            sec.setExpanded(True)
        today = _dt.date.today()
        by: dict[str, list] = {}
        for r in d.get("chats") or []:
            if not r.get("pinned"):
                by.setdefault(_when(r.get("updated_at") or "", today), []).append(r)
        for when in ("Today", "This week", "Earlier"):
            if by.get(when):
                sec = self._section(when, ("section", "loose"))
                self._chats_into(sec, by[when])
                sec.setExpanded(True)
        if d.get("more"):
            more = self._item(self.tree, "Show more", ("more",), muted=True)
            more.setToolTip(0, "The next chats, older ones")
        n = int(d.get("binned") or 0)
        if n:
            sec = self._item(self.tree, f"Recently deleted · {n}", ("bin",), icon="trash", muted=True)
            sec.setToolTip(0, f"Kept {d.get('keep_days', 30)} days, then gone for good")
            sec.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            for r in self.bin_rows if self.bin_open else []:
                it = self._item(sec, str(r.get("title") or "New conversation"), ("deleted", r["id"]), muted=True)
                it.setToolTip(0, "Right-click to put it back")
            sec.setExpanded(self.bin_open)
        if not (pinned or folders or d.get("chats") or n):
            self._item(self.tree, "No chats yet", ("empty",), muted=True)
        self._drawing = False
        QTimer.singleShot(0, lambda: self.tree.verticalScrollBar().setValue(top))

    # ------------------------------------------------------------ what the tree does
    def activated(self, it: QTreeWidgetItem) -> None:
        role = it.data(0, ROLE) or ()
        if role and role[0] == "chat":
            self._open(role[1], None)
        elif role and role[0] == "more":
            self.load_more()
        elif role and role[0] in ("folder", "bin"):
            it.setExpanded(not it.isExpanded())

    def _expanded(self, it: QTreeWidgetItem) -> None:
        if self._drawing:
            return
        role = it.data(0, ROLE) or ()
        if role and role[0] == "folder" and role[1] not in self.open_folders:
            self.open_folders.add(role[1])
            self._load_folder(role[1])
            self.draw()
        elif role and role[0] == "bin" and not self.bin_open:
            self.bin_open = True
            self._load_bin()
            self.draw()

    def _collapsed(self, it: QTreeWidgetItem) -> None:
        if self._drawing:
            return
        role = it.data(0, ROLE) or ()
        if role and role[0] == "folder":
            self.open_folders.discard(role[1])
        elif role and role[0] == "bin":
            self.bin_open = False

    def start_rename(self, it: QTreeWidgetItem) -> None:
        role = it.data(0, ROLE) or ()
        if role and role[0] in ("chat", "folder"):
            self.tree.editItem(it, 0)

    def _renamed(self, it: QTreeWidgetItem, _col: int) -> None:
        if self._drawing:
            return
        role = it.data(0, ROLE) or ()
        name = " ".join(it.text(0).split())
        if not role or not name:
            self.reload()
            return
        if role[0] == "chat":
            self._act({"do": "rename", "chat": role[1], "title": name})
        elif role[0] == "folder":
            self._act({"do": "folder_rename", "folder": role[1], "name": name})
        self.reload()

    def _selected_chats(self) -> list[str]:
        return [r[1] for r in (it.data(0, ROLE) for it in self.tree.selectedItems()) if r and r[0] == "chat"]

    def delete_selected(self) -> None:
        ids = self._selected_chats()
        if ids:
            self.delete(ids)
            return
        roles = [it.data(0, ROLE) for it in self.tree.selectedItems()]
        gone = [r[1] for r in roles if r and r[0] == "deleted"]
        if gone:
            self._act({"do": "purge", "chats": gone})
            self.reload()

    def delete(self, ids: list[str]) -> None:
        if self._act({"do": "delete", "chats": ids}) is None:
            return
        self.undo_ids = ids
        self.undo_text.setText("Moved to Recently deleted" if len(ids) == 1 else f"{len(ids)} chats moved to Recently deleted")
        self.undo_bar.show()
        self._undo_timer.start(UNDO_MS)
        self.reload()

    def undo(self) -> None:
        if self.undo_ids:
            self._act({"do": "restore", "chats": self.undo_ids})
            self.undo_ids = []
        self.undo_bar.hide()
        self.reload()

    def new_folder(self, parent: str) -> None:
        names = {f["name"] for f in self.data.get("folders") or []}
        name, k = "New folder", 2
        while name in names:
            name, k = f"New folder {k}", k + 1
        if self._act({"do": "folder_new", "name": name, "parent": parent}) is None:
            return
        if parent:
            self.open_folders.add(parent)
        self.reload()
        made = next((f for f in self.data.get("folders") or [] if f["name"] == name and (f.get("parent") or "") == parent), None)
        if made is not None:                            # named straight away, in place
            it = self._find(("folder", made["id"]))
            if it is not None:
                self.tree.scrollToItem(it)
                self.tree.editItem(it, 0)

    def _find(self, role: tuple) -> QTreeWidgetItem | None:
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            r = it.data(0, ROLE) or ()
            if r[:2] == role[:2]:
                return it
            stack += [it.child(i) for i in range(it.childCount())]
        return None

    def dropped(self, moving: list, target) -> None:
        """Chats dropped into a folder (or out of every folder), or a folder into another."""
        if target is None:
            return
        if target[0] == "folder":
            into = target[1]
        elif target[0] == "chat":
            into = target[2] if len(target) > 2 else ""
        elif target[0] == "section" and target[1] in ("loose", "folders"):
            into = ""
        else:
            return
        chats = [m[1] for m in moving if m and m[0] == "chat"]
        folders = [m[1] for m in moving if m and m[0] == "folder" and m[1] != into]
        if chats:
            self._act({"do": "move", "chats": chats, "folder": into})
        for fid in folders:
            self._act({"do": "folder_move", "folder": fid, "parent": into})
        if into:
            self.open_folders.add(into)
        self.reload()

    def _move_menu(self, menu: QMenu, ids: list[str]) -> None:
        to = menu.addMenu("Move to")
        to.setObjectName("pg_chats_move_to")
        to.addAction("No folder", lambda: self._moved(ids, ""))
        folders = self.data.get("folders") or []

        def add(up: str, depth: int) -> None:
            for f in [f for f in folders if (f.get("parent") or "") == up]:
                to.addAction("    " * depth + str(f["name"]).replace("&", "&&"), lambda i=f["id"]: self._moved(ids, i))
                add(f["id"], depth + 1)
        if folders:
            to.addSeparator()
            add("", 0)

    def _moved(self, ids: list[str], folder: str) -> None:
        self._act({"do": "move", "chats": ids, "folder": folder})
        if folder:
            self.open_folders.add(folder)
        self.reload()

    def _menu(self, at) -> None:
        it = self.tree.itemAt(at)
        role = it.data(0, ROLE) if it is not None else None
        menu = QMenu(self)
        menu.setObjectName("pg_chats_menu")
        if role and role[0] == "chat":
            if not it.isSelected():
                self.tree.clearSelection()
                it.setSelected(True)
            ids = self._selected_chats()
            if len(ids) == 1:
                row = next((r for r in self._rows() if r["id"] == ids[0]), {})
                menu.addAction("Open", lambda: self._open(ids[0], None))
                menu.addAction("Rename", lambda: self.start_rename(it))
                menu.addAction("Unpin" if row.get("pinned") else "Pin",
                               lambda: (self._act({"do": "pin", "chat": ids[0], "on": not row.get("pinned")}), self.reload()))
            self._move_menu(menu, ids)
            menu.addSeparator()
            menu.addAction("Delete" if len(ids) == 1 else f"Delete {len(ids)} chats", lambda: self.delete(ids))
        elif role and role[0] == "folder":
            menu.addAction("New folder inside", lambda: self.new_folder(role[1]))
            menu.addAction("Rename", lambda: self.start_rename(it))
            if role[1] in {f["id"] for f in self.data.get("folders") or [] if f.get("parent")}:
                menu.addAction("Move to the top", lambda: (self._act({"do": "folder_move", "folder": role[1], "parent": ""}),
                                                           self.reload()))
            menu.addSeparator()
            sure = menu.addMenu("Delete folder")
            sure.setToolTip("Its chats and folders move up one. No chat is deleted.")
            sure.addAction("Yes, delete the folder (its chats stay)",
                           lambda: (self._act({"do": "folder_delete", "folder": role[1]}), self.reload()))
            menu.setToolTipsVisible(True)
        elif role and role[0] == "deleted":
            gone = [r[1] for r in (x.data(0, ROLE) for x in self.tree.selectedItems()) if r and r[0] == "deleted"] or [role[1]]
            menu.addAction("Put back", lambda: (self._act({"do": "restore", "chats": gone}), self.reload()))
            sure = menu.addMenu("Delete for good")
            sure.addAction("Yes, it cannot be undone", lambda: (self._act({"do": "purge", "chats": gone}), self.reload()))
        elif role and role[0] == "bin":
            sure = menu.addMenu("Empty Recently deleted")
            sure.addAction("Yes, delete them for good", lambda: (self._act({"do": "purge"}), self.reload()))
        else:
            menu.addAction("New chat", lambda: self._act({"do": "new"}))
            menu.addAction("New folder", lambda: self.new_folder(""))
        menu.exec(self.tree.viewport().mapToGlobal(at))

    def _rows(self) -> list[dict]:
        out = list(self.data.get("pinned") or []) + list(self.data.get("chats") or [])
        for rows in self.folder_rows.values():
            out += rows
        return out

    # ------------------------------------------------------------ search
    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def run_search(self) -> None:
        q = self.search.text().strip()
        if not q:
            self.found.hide()
            self.nothing.hide()
            self.tree.show()
            return
        got = self._ask({"do": "search", "q": q}) or {}
        rows = (got.get("found") or {}).get("found") or []
        self.found.clear()
        for r in rows:
            item = QListWidgetItem()
            item.setData(ROLE, (r["chat"], (r.get("lines") or [{}])[0].get("turn")))
            label = QLabel(self._found_html(r))
            label.setObjectName("pg_chats_found_row")
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setContentsMargins(8, 6, 8, 6)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            label.setStyleSheet("background: transparent;")
            label.setFixedWidth(WIDTH - 40)
            label.adjustSize()
            item.setSizeHint(QSize(WIDTH - 30, label.sizeHint().height() + 4))
            self.found.addItem(item)
            self.found.setItemWidget(item, label)
        self.tree.hide()
        self.found.setVisible(bool(rows))
        self.nothing.setVisible(not rows)

    def _found_html(self, r: dict) -> str:
        c = self.colours
        lit = f"background: {_soft(c['accent'], 0.28)}; color: {c['text']}; font-weight: 600;"
        title = html.escape(str(r.get("title") or "New conversation"))
        out = f"<div style='color: {c['text']}; font-weight: 600;'>{title}</div>"
        for line in r.get("lines") or []:
            bits = "".join(f"<span style='{lit}'>{html.escape(p['t'])}</span>" if p.get("hit") else html.escape(p["t"])
                           for p in line.get("parts") or [])
            out += f"<div style='color: {c['muted']}; font-size: 12px;'>{bits}</div>"
        return out

    def _open_found(self, item: QListWidgetItem) -> None:
        cid, turn = item.data(ROLE)
        self._open(cid, turn)


def _all_items(tree: QTreeWidget) -> list[QTreeWidgetItem]:
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    out = []
    while stack:
        it = stack.pop()
        out.append(it)
        stack += [it.child(i) for i in range(it.childCount())]
    return out


def _soft(colour: str, alpha: float) -> str:
    from PyQt6.QtGui import QColor
    q = QColor(colour)
    return f"rgba({q.red()},{q.green()},{q.blue()},{alpha})"


def _brush(colour: str):
    from PyQt6.QtGui import QBrush, QColor
    return QBrush(QColor(colour))


def shortcuts(owner, panel: ChatsPanel, new_chat) -> list[QShortcut]:
    """Ctrl+F and Ctrl+N while the chat is on screen."""
    out = []
    for keys, do in (("Ctrl+F", panel.focus_search), ("Ctrl+N", new_chat)):
        s = QShortcut(QKeySequence(keys), owner)
        s.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        s.activated.connect(do)
        out.append(s)
    return out
