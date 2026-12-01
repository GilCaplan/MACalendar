"""What counts as a duplicate, for the BULK ways of adding things (Gil,
2026-12-01): an upload, applying a saved plan, the Mac's calendar importer.
A form or a voice command always makes exactly what was asked; these paths
add many items at once, often the same file or plan again, and skip what is
already there, saying how many.

An EVENT is a duplicate when another event has the same title (ignoring
capitals and spacing), on the same day, starting at the same time. The end
time does not count. It is judged per single event, so each occurrence of a
repeating series is checked on its own: a series made by an upload keeps the
occurrences that are new and drops the ones already on the calendar.

A TO-DO is a duplicate when an OPEN to-do has the same title (the same
normalising), in the same list, with the same due date. A ticked-off one
never matches, so re-adding something finished still works.
"""
from __future__ import annotations

_SELECT_DAY = "SELECT id, title, start_time, series_id FROM events WHERE date = ?"
_SELECT_SERIES = "SELECT id, title, date, start_time FROM events WHERE id = ? OR series_id = ?"
_SELECT_OPEN_TODOS = ("SELECT id, title FROM todos WHERE completed = 0 AND list = ?"
                      " AND COALESCE(due_date, '') = ?")


def norm_title(title) -> str:
    """The title as the duplicate rule compares it: case and spacing ignored."""
    return " ".join(str(title or "").split()).casefold()


def event_key(title, date, start_time) -> tuple[str, str, str]:
    return (norm_title(title), str(date or "")[:10], str(start_time or "").strip()[:5])


class DuplicatesMixin:
    def duplicate_event(self, title, date, start_time, *, ignore: frozenset = frozenset()) -> int | None:
        """The id of an event that a new one with these fields would duplicate,
        or None. Rows whose id is in `ignore` (a series' own) never match."""
        want = event_key(title, date, start_time)
        with self._conn() as conn:
            for r in conn.execute(_SELECT_DAY, (want[1],)):
                if r["id"] in ignore:
                    continue
                if event_key(r["title"], want[1], r["start_time"]) == want:
                    return int(r["id"])
        return None

    def drop_duplicate_occurrences(self, first_id: int) -> tuple[int, int]:
        """After a series (or a single event) was made: delete each of its rows
        that duplicates an event OUTSIDE it. (kept, dropped)."""
        with self._conn() as conn:
            rows = [dict(r) for r in conn.execute(_SELECT_SERIES, (first_id, first_id))]
        own = frozenset(int(r["id"]) for r in rows)    # fixed now: a deleted root re-roots the rest
        dropped = 0
        for r in rows:
            if self.duplicate_event(r["title"], r["date"], r["start_time"], ignore=own) is not None:
                self.delete_event(int(r["id"]))
                dropped += 1
        return len(rows) - dropped, dropped

    def duplicate_todo(self, title, list_name: str = "today", due_date: str = "") -> int | None:
        """The id of an open to-do a new one would duplicate, or None."""
        want = norm_title(title)
        with self._conn() as conn:
            for r in conn.execute(_SELECT_OPEN_TODOS, (list_name or "today", str(due_date or ""))):
                if norm_title(r["title"]) == want:
                    return int(r["id"])
        return None


assert norm_title("  Work   at  ELBIT ") == "work at elbit"
