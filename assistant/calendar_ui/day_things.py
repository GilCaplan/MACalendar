"""What a day holds beside its events: the to-dos due then, its holidays and
occasions, and when Shabbat or yom tov begins and ends. Read once for a range
of days, for the views that write them out (Agenda, the Day view's side)."""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from assistant.calendar_ui import holy_times
from assistant.calendar_ui.occasion_ui import banners_between
from assistant.hebrew_calendar import enumerate_holidays


@dataclass(frozen=True)
class Named:
    """A holiday, a parasha or an occasion: a name for the day."""
    text: str
    color: str


class DayThings:
    TODO_COLOR = "#0e9f8c"          # the deadline teal, as in Month and Week

    def __init__(self, db, start: datetime.date, end: datetime.date, hebrew_config=None):
        from assistant.calendar_ui.month_view import _HOLIDAY_COLORS
        self._named: dict[str, list[Named]] = {}
        self._todos: dict[str, list[dict]] = {}
        self._windows: list = []
        israel = getattr(hebrew_config, "israel_holidays", True) if hebrew_config else True
        if hebrew_config and hebrew_config.show_holidays:
            from assistant.occasions.feed import shown_holidays
            for h in shown_holidays(enumerate_holidays(start, end, israel=israel)):
                day = h.gregorian_erev_start
                while day <= h.gregorian_end:
                    name = f"Erev {h.name_en}" if day == h.gregorian_erev_start else h.name_en
                    self._named.setdefault(day.isoformat(), []).append(
                        Named(name, _HOLIDAY_COLORS.get(h.category, "#c9a227")))
                    day += datetime.timedelta(days=1)
        for day, banners in banners_between(start, end).items():
            for b in banners:
                self._named.setdefault(day, []).append(Named(b.get("title") or "", b.get("color") or "#8b5cf6"))
        for t in db.get_todos(include_completed=False):
            due = (t.get("due_date") or "")[:10]
            if due and not t.get("linked_event_id"):        # its event stands for it (TASKS 70)
                self._todos.setdefault(due, []).append(t)
        if holy_times.enabled(hebrew_config):
            self._windows = holy_times.windows_for(start, end, israel)

    def named(self, day: datetime.date) -> list[Named]:
        return self._named.get(day.isoformat(), [])

    def todos(self, day: datetime.date) -> list[dict]:
        return self._todos.get(day.isoformat(), [])

    def overdue(self, today: datetime.date) -> list[dict]:
        """Open to-dos whose day has passed, the oldest first."""
        return [t for due in sorted(self._todos) if due < today.isoformat() for t in self._todos[due]]

    def holy_lines(self, day: datetime.date) -> list[str]:
        """"Candle lighting · 16:21", for a day Shabbat or yom tov begins or ends."""
        out = []
        for w in holy_times.for_day(self._windows, day):
            if w.start.date() == day:
                out.append(w.start_label)
            if w.end.date() == day:
                out.append(w.end_label)
        return out
