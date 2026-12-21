"""Small widget-building helpers shared by the tabs that build their screens
in code (Flashcards, Ranker). They were copied verbatim into each view; one
copy here keeps them from drifting."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPushButton, QWidget


def repolish(w: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property (state, hot) changed."""
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def clear(layout) -> None:
    """Empty `layout`, nested layouts included. Each widget is hidden and
    detached at once, so the old one never ghosts under its replacement
    while it waits for deleteLater."""
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif it.layout() is not None:
            clear(it.layout())


def label(text: str = "", name: str = "", *, wrap: bool = True) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def button(text: str, name: str = "", cb: Callable | None = None, *, focus: bool = False) -> QPushButton:
    """A push button; it takes no keyboard focus unless `focus` is set."""
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if cb is not None:
        b.clicked.connect(lambda _=False: cb())
    if not focus:
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return b
