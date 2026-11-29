"""Which events of a series an edit or a delete reaches (DEVQA Q98, TASKS 71).

Gil, 2026-11-28: "series should be able to decide regarding all of it, just
current event, current going back until date X, or current going forward until
date Y". The hub has carried the four scopes since #86 (`db.update_series_range`,
`delete_series_range`, `PATCH|DELETE /events/<id>/series`); this is the Mac's
picker for them. A choice is a date span, inclusive at both ends:

    just this one        (day, day)
    back to X            (X, day)
    forward to Y         (day, Y)
    the whole series     everything (the "all" path, which may also change the
                         repeat rule)

For part of a series only the content can change (`db.RANGE_FIELDS`): the
repeat rule belongs to the whole series.
"""
from __future__ import annotations

import datetime as _dt

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QButtonGroup,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QVBoxLayout,
)

THIS, BACK, FORWARD, ALL = "this", "back", "forward", "all"


def span(choice: str, day: _dt.date, back_to: _dt.date, forward_to: _dt.date):
    """(scope, from, to) for the hub's vocabulary: "this" | "range" | "all".
    Dates are ISO strings; a reversed span is clamped to this day."""
    if choice == THIS:
        return "this", day.isoformat(), day.isoformat()
    if choice == BACK:
        return "range", min(back_to, day).isoformat(), day.isoformat()
    if choice == FORWARD:
        return "range", day.isoformat(), max(forward_to, day).isoformat()
    return "all", None, None


def range_fields(data: dict, allowed) -> dict:
    """The part of an edit that may apply to only some occurrences."""
    return {k: v for k, v in data.items() if k in allowed}


class SeriesScopeDialog(QDialog):
    """Ask which occurrences. `verb` is "Change" or "Delete"; `first` and
    `last` are the series' first and last dates (the date pickers' limits and
    defaults). After exec(), `result_span` is (scope, from, to) or None."""

    def __init__(self, parent=None, *, verb: str, day: _dt.date, first: _dt.date,
                 last: _dt.date) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{verb} a repeating event")
        self._day = day
        self.result_span = None
        lay = QVBoxLayout(self)
        ask = QLabel(f"This event repeats. {verb} which of its events?")
        ask.setWordWrap(True)
        lay.addWidget(ask)

        self.group = QButtonGroup(self)
        self.only_this = QRadioButton("Just this one")
        self.back = QRadioButton("This one and the ones before it, back to")
        self.forward = QRadioButton("This one and the ones after it, through")
        self.whole = QRadioButton("The whole series")
        self.back_date = self._date(first, first, day)
        self.forward_date = self._date(last, day, last)
        for b in (self.only_this, self.back, self.forward, self.whole):
            self.group.addButton(b)
        self.only_this.setChecked(True)
        lay.addWidget(self.only_this)
        lay.addLayout(self._row(self.back, self.back_date))
        lay.addLayout(self._row(self.forward, self.forward_date))
        lay.addWidget(self.whole)
        if verb == "Change":
            note = QLabel("For only some of the events, the title, times, place, description, "
                          "colour, category and reminder change; the repeat itself belongs to "
                          "the whole series.")
            note.setWordWrap(True)
            note.setStyleSheet("font-size:12px; color: gray;")
            lay.addWidget(note)
        # Picking a date picks its option.
        self.back_date.dateChanged.connect(lambda _=None: self.back.setChecked(True))
        self.forward_date.dateChanged.connect(lambda _=None: self.forward.setChecked(True))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText(verb)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    @staticmethod
    def _date(value: _dt.date, lo: _dt.date, hi: _dt.date) -> QDateEdit:
        d = QDateEdit(QDate(value.year, value.month, value.day))
        d.setCalendarPopup(True)
        d.setDisplayFormat("d MMM yyyy")
        d.setMinimumDate(QDate(lo.year, lo.month, lo.day))
        d.setMaximumDate(QDate(hi.year, hi.month, hi.day))
        return d

    @staticmethod
    def _row(button, date) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(button)
        row.addWidget(date)
        row.addStretch(1)
        return row

    def choice(self) -> str:
        return (THIS if self.only_this.isChecked() else BACK if self.back.isChecked()
                else FORWARD if self.forward.isChecked() else ALL)

    def _accept(self) -> None:
        self.result_span = span(self.choice(), self._day, self.back_date.date().toPyDate(),
                                self.forward_date.date().toPyDate())
        self.accept()


def series_bounds(db, series_id: int, day: _dt.date) -> tuple[_dt.date, _dt.date]:
    """The series' first and last dates (this day when it cannot tell)."""
    dates = []
    for e in db.get_series_events(series_id) or []:
        try:
            dates.append(_dt.date.fromisoformat(str(e.get("date"))))
        except ValueError:
            continue
    return (min(dates + [day]), max(dates + [day]))


def ask(parent, db, event: dict, verb: str):
    """Show the picker for `event`; (scope, from, to) or None if cancelled."""
    day = _dt.date.fromisoformat(str(event["date"]))
    first, last = series_bounds(db, int(event["series_id"]), day)
    dlg = SeriesScopeDialog(parent, verb=verb, day=day, first=first, last=last)
    dlg.exec()
    return dlg.result_span
