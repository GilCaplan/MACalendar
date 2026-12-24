"""The window's custom tabs (T9b): one sidebar row and one TabPanel per tab
description, after the built-in rows, kept in step with the list.

The list is read off the UI thread (a hub that is away costs a connect
timeout, which must not freeze the window) and applied on it: a new tab gets
a row and a panel, a deleted one loses both, a renamed one is relabelled.
`refresh()` runs at start-up and whenever the window reloads its panels —
which it does when the calendar file changes, and saving a tab changes it.
"""
from __future__ import annotations

import logging
import threading
from urllib.parse import quote

from PyQt6.QtCore import QObject, pyqtSignal

from assistant.calendar_ui.playground.panel import TabPanel
from assistant.playground import catalog
from assistant.playground.client import TabClient, TabError

logger = logging.getLogger(__name__)


#: the mode a built-in's described tab is shown under, beside the built-in's own
DESCRIBED = "~described"


#: phone symbols the Mac has its own drawing for, where the names differ
#: (a custom tab showed a plain list for each of these)
ICON_FOR = {"book": "reading", "book.closed": "reading", "text.book.closed": "reading",
            "chart.bar": "atlas", "map": "atlas", "creditcard": "wallet", "wallet.pass": "wallet",
            "photo.on.rectangle": "photo_search", "photo": "photo_search", "magnifyingglass": "search"}


def mac_icon(name: str) -> str:
    """A description names a symbol the phone knows ("book.closed"); the Mac
    draws its own library's nearest one, else a plain list."""
    from assistant.calendar_ui import icons
    for guess in (ICON_FOR.get(name, ""), name, name.replace(".", "_"), name.split(".")[0]):
        if guess and icons.exists(guess):
            return guess
    return "list"


class CustomTabs(QObject):
    _listed = pyqtSignal(object)

    def __init__(self, window, client: TabClient | None = None, *, sync: bool = False) -> None:
        super().__init__(window)
        self._w = window
        self._client = client or TabClient(getattr(window, "_config", None))
        self._sync = sync
        self._tabs: dict[str, dict] = {}       # name -> {label, icon}
        #: every one of the person's tabs from the last listing, hidden ones
        #: too: (name, label, visible), for Settings ▸ Tabs
        self.listed: list[tuple[str, str, bool]] = []
        self._listed.connect(self._apply)

    def modes(self) -> list[tuple[str, str]]:
        """(label, name) per custom tab, for the window's mode list."""
        return [(t["label"], n) for n, t in self._tabs.items()]

    def set_visible(self, name: str, on: bool) -> None:
        """Show or hide one of the person's tabs (on the hub, so every device
        follows), then list again."""
        self._client.call("PATCH", f"/tabs/{quote(name, safe='')}/visible", {"visible": bool(on)})
        self.refresh()

    def refresh(self) -> None:
        if self._sync:
            self._list()
        else:
            threading.Thread(target=self._list, daemon=True, name="custom-tabs").start()

    def _list(self) -> None:
        cfg = getattr(getattr(self._w, "_config", None), "playground", None)
        try:
            self._listed.emit(self._client.tabs(builtin=bool(getattr(cfg, "builtin_descriptions", False))))
        except TabError:
            logger.debug("custom tabs not listed: the assistant is away")
        except Exception:                      # noqa: BLE001 - never takes the window down
            logger.exception("custom tabs could not be listed")

    def _apply(self, tabs: list) -> None:
        w = self._w
        # A built-in's description is a SECOND row beside its hand-built
        # screen ("Tasks (described)"), never in its place; a user's tab never
        # takes a name a built-in panel already has.
        want = {}
        self.listed = [(str(t["name"]), str(t.get("label") or t["name"]), t.get("visible") is not False)
                       for t in tabs if isinstance(t, dict) and t.get("name") and not t.get("builtin")]
        for t in tabs:
            if not isinstance(t, dict) or not t.get("name"):
                continue
            if t.get("visible") is False:
                continue                       # switched off in Settings ▸ Tabs
            if t.get("builtin") and t["name"] in catalog.RETIRED | catalog.MAC_RETIRED:
                continue                       # it IS the built-in's own panel now, no twin
            key = t["name"] + DESCRIBED if t.get("builtin") else t["name"]
            if key in w._panels and key not in self._tabs:
                continue
            want[key] = ({**t, "label": f"{t.get('label') or t['name']} (described)"}
                         if t.get("builtin") else t)
        for name in [n for n in self._tabs if n not in want]:
            self._remove(name)
        for name, t in want.items():
            label = str(t.get("label") or name)
            icon = mac_icon(str(t.get("icon") or ""))
            btn = getattr(w, f"_view_btn_{name}", None)
            if name in self._tabs:
                if btn is not None:
                    btn.setText("  " + label)
                    btn.setProperty("glyph", icon)
                w._panels[name].title = label
            else:
                panel = TabPanel(t["name"], label, self._client, dark=getattr(w, "_dark", False),
                                 sync=self._sync)
                # a shipped tab opens read only in the editor, to be duplicated
                panel.on_edit = self._edit
                w._panels[name] = panel
                w._stack.addWidget(panel)
                btn = w._sidebar.add_nav(label, icon)
                btn.clicked.connect(lambda _=False, m=name: w._set_view(m))
                setattr(w, f"_view_btn_{name}", btn)
                panel.reload()
            self._tabs[name] = {"label": label, "icon": icon}
        w._arrange_nav()
        w._restyle_view_buttons()

    def _edit(self, name: str) -> None:
        from assistant.calendar_ui.playground.editor import TabEditor
        self.editor = TabEditor(self._client, name, self._w)
        self.editor.show()

    def _remove(self, name: str) -> None:
        w = self._w
        if getattr(w, "_view_mode", "") == name:
            w._set_view(getattr(w, "_last_calendar_mode", "month"))
        panel = w._panels.pop(name, None)
        if panel is not None:
            w._stack.removeWidget(panel)
            panel.deleteLater()
        btn = vars(w).pop(f"_view_btn_{name}", None)
        if btn is not None:
            btn.setParent(None)
            btn.deleteLater()
        self._tabs.pop(name, None)
