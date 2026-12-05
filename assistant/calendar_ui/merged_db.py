"""The Mac window's calendar: the logged-in user's own, plus what they may see.

The window and its views hold ONE object they call `self._db` and call the
`CalendarDB` API on it (91 call sites). So sharing reaches the Mac by handing
them this instead of a raw `CalendarDB`:

  reads   `get_events_for_*`, `search_*`, `get_todos` — every calendar the user
          can see (users.sharing.gather), each row carrying its owner's name
          and colour, other people's ids namespaced
  by id   `get_event`, `update_event`, `delete_event`, `toggle_todo_complete`, …
          — routed to the OWNER's file, as the owner, and REFUSED (not raised)
          when the user may only look: an exception escaping a Qt slot aborts
          the whole app, so a refusal returns the method's "nothing happened"
          value and tells the window, which says so in the status bar
  else    straight through to the user's own CalendarDB (tags, timers,
          courses, sources — none of those are shared)

Before the users migration (no registry) `sharing.active()` is false and
every call is simply the plain CalendarDB's. Same logic as the API — the merge
is not written twice (CLAUDE.md: the GUI once had its own pipeline copy).
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from assistant import users
from assistant.users import sharing

logger = logging.getLogger(__name__)

#: Reads that merge every visible calendar. name -> sort key (None: keep order)
_MERGED_READS: dict[str, Any] = {
    "get_events_for_month": sharing.event_order,
    "get_events_for_week": sharing.event_order,
    "get_events_for_day": sharing.event_order,
    "get_events_between": sharing.event_order,
    "search_events": sharing.event_order,
    "get_todos": None,
    "search_todos": None,
}
#: Methods whose FIRST argument is a row id: the row's owner answers them.
_BY_ID_READ = {"get_event", "get_todo", "get_series_events", "linked_todo",
               "linked_todos", "linked_event"}
_BY_ID_WRITE = {"update_event", "delete_event", "promote_to_series", "update_series", "move_series_start",
                "delete_series", "delete_series_from", "update_series_range",
                "delete_series_range", "create_linked_todo",
                "update_todo", "delete_todo", "toggle_todo_complete", "link_todo",
                "unlink_todo", "create_linked_event", "set_event_color",
                "set_event_category", "move_event"}
#: What "nothing happened" looks like for a refused write, per method.
_REFUSED = {"toggle_todo_complete": False, "link_todo": False,
            "update_series_range": 0, "delete_series_range": 0}
#: The window's writes History lists (TASKS 63d): they go straight to the file,
#: so nothing else sees them. name -> (record type, action, where the row is):
#: "arg" is the first argument (a row id as the window knows it, maybe another
#: person's), "result" is the id the call returns. A series call's first
#: argument is the series' id, which is its first event's.
_BY_HAND = {
    "create_event_from_dict": ("event", "created", "result"),
    "update_event": ("event", "changed", "arg"),
    "move_event": ("event", "changed", "arg"),
    "delete_event": ("event", "deleted", "arg"),
    "update_series": ("event", "changed", "arg"),
    "move_series_start": ("event", "changed", "arg"),
    "update_series_range": ("event", "changed", "arg"),
    "delete_series": ("event", "deleted", "arg"),
    "delete_series_range": ("event", "deleted", "arg"),
    "create_linked_event": ("event", "created", "result"),
    "create_todo": ("todo", "created", "result"),
    "update_todo": ("todo", "changed", "arg"),
    "toggle_todo_complete": ("todo", "completed", "arg"),
    "delete_todo": ("todo", "deleted", "arg"),
    "create_linked_todo": ("todo", "created", "result"),
}


class MergedCalendar:
    """A CalendarDB-shaped view over the logged-in user's visible calendars."""

    def __init__(self, own, on_refused: Callable[[str], None] | None = None) -> None:
        self._own = own
        self._on_refused = on_refused or (lambda msg: logger.info("%s", msg))

    def set_own(self, own) -> None:
        """A different user signed in: every view keeps this object, and it
        now reads their calendar."""
        self._own = own

    # the file the window watches for changes is the user's own
    @property
    def path(self) -> str:
        return self._own.path

    def __getattr__(self, name: str):
        if name in _MERGED_READS:
            return self._merged(name)
        if name in _BY_ID_READ:
            return self._by_id(name, edit=False)
        fn = self._by_id(name, edit=True) if name in _BY_ID_WRITE else getattr(self._own, name)
        return self._by_hand(name, fn) if name in _BY_HAND else fn

    # -- History: what was done here by hand (TASKS 63d) -----------------------------

    def _by_hand(self, name: str, fn):
        record_type, action, where = _BY_HAND[name]

        def call(*args, **kwargs):
            try:
                target = self._target(args[0]) if args and where == "arg" else None
                before = self._row(record_type, target) if target else None
            except Exception:    # noqa: BLE001 — an unreadable id is the write's to refuse
                logger.debug("History: no snapshot for %s", name, exc_info=True)
                target = before = None
            out = fn(*args, **kwargs)
            try:
                self._record(name, record_type, action, where, args, kwargs, target, before, out)
            except Exception:    # noqa: BLE001 — History never fails the window's write
                logger.warning("History: could not record %s", name, exc_info=True)
            return out
        return call

    def _target(self, any_id):
        """(file, row id) the window's id names, or None when this user may
        not change it (the write is then refused, and nothing happened)."""
        if not sharing.active():
            return self._own, int(any_id)
        viewer = users.current()
        try:
            owner, rid = sharing.decode(any_id)
        except (sharing.NotFound, TypeError, ValueError):
            return None
        owner = owner or viewer
        if owner == viewer:
            return self._own, rid
        if not (sharing.can_view(viewer, owner) and sharing.can_edit(viewer, owner)):
            return None
        from assistant.db import get_db
        with users.bind(owner):
            return get_db(), rid

    @staticmethod
    def _row(record_type: str, target):
        db, rid = target
        return (db.get_event(rid) if record_type == "event" else db.get_todo(rid)) or None

    def _record(self, name, record_type, action, where, args, kwargs, target, before, out) -> None:
        from assistant.features.account import activity
        if where == "result":
            if not out or isinstance(out, bool):
                return
            if name.startswith("create_linked_"):
                source = self._target(args[0]) if args else None
                if source is None:
                    return
                target = (source[0], int(out))
            else:
                target = (self._own, int(out))
            row = self._row(record_type, target)
        else:
            if target is None or before is None or out is False:
                return
            if name == "update_todo" and "completed" in kwargs and set(kwargs) <= {
                    "completed", "completed_at"}:
                action = "completed" if kwargs["completed"] else "reopened"
            elif name == "toggle_todo_complete":
                action = "reopened" if before.get("completed") else "completed"
            row = before if action == "deleted" else (self._row(record_type, target) or before)
        words = activity.describe(record_type, row)
        if name in ("update_series", "delete_series", "move_series_start"):
            words += " (the whole series)"
        elif name in ("update_series_range", "delete_series_range") and len(args) >= 3:
            words += f" (from {activity.plain(args[1])} to {activity.plain(args[2])})"
        activity.record(target[0], kind="manual", action=action, record_type=record_type,
                        row=row, record_id=target[1], what=words, source="mac",
                        machine=activity.this_machine())

    # -- reads over every visible calendar -----------------------------------

    def _merged(self, name: str):
        def call(*args, **kwargs):
            if not sharing.active():
                return getattr(self._own, name)(*args, **kwargs)
            return sharing.gather(lambda db: getattr(db, name)(*args, **kwargs),
                                  sort_key=_MERGED_READS[name])
        return call

    # -- one row, by its (possibly namespaced) id ------------------------------

    def _by_id(self, name: str, edit: bool):
        def call(any_id, *args, **kwargs):
            if not sharing.active():
                return getattr(self._own, name)(any_id, *args, **kwargs)
            viewer = users.current()
            try:
                owner, rid = sharing.decode(any_id)
            except sharing.NotFound:
                return None
            owner = owner or viewer
            if owner == viewer:
                return getattr(self._own, name)(rid, *args, **kwargs)
            if not sharing.can_view(viewer, owner):
                return None
            if edit and not sharing.can_edit(viewer, owner):
                from assistant.users import registry
                who = (registry.get(owner) or {}).get("display_name", "its owner")
                self._on_refused(f"{who} shared this with you to view only")
                return _REFUSED.get(name)
            from assistant.db import get_db
            with users.bind(owner):
                out = getattr(get_db(), name)(rid, *args, **kwargs)
                if isinstance(out, dict):
                    return sharing.decorate(out, owner, viewer)
                if isinstance(out, list):
                    return [sharing.decorate(r, owner, viewer) if isinstance(r, dict) else r
                            for r in out]
                return out
        return call


def done_prefix(row: dict) -> str:
    """"✓ " before an event whose linked to-do is ticked (TASKS 70): the
    event stays booked, and now reads as done. Display only, like owner_prefix."""
    return "✓ " if row.get("linked_todo_done") == 1 else ""


def owner_prefix(row: dict) -> str:
    """"Dana · " before a shared row's title in the views — display only, so an
    edit can never save the prefix into the title."""
    if row.get("shared") and row.get("owner_name"):
        return f"{row['owner_name']} · "
    return ""
