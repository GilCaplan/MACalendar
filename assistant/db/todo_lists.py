"""The to-do LISTS: what each one is, and where a person's settings for them live.

A to-do's `list` column names one. Three ship with the app, each a small
subclass of `TaskList` that changes only what makes it different:

    Today    the day's to-dos; the calendar sync can fill it
    General  everything else, dated or not; the calendar sync can fill it too
    Ideas    things to do SOME time: never dated, offers "Surprise me"

A person may add their own (`CustomList`), each with the same settings, and
may rename a built-in or change its options but never delete one. Settings
are rows in `todo_lists` in calendar.db (so `assistant/sync` carries them to
every device like any other table); a built-in with no row is its defaults,
so nothing is seeded and two machines never race to seed the same row.

Everything that names lists asks here (`TodoListsMixin.todo_lists`) instead
of keeping its own ("today", "general") tuple — that tuple was in eleven
places, and a third list would have had to be taught to each.
"""

from __future__ import annotations

import dataclasses
import datetime
import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: a list's name as stored on a to-do: lower-case letters, digits and _
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
#: how many lists a person may have, built-ins included (the Tasks switch
#: draws one option each, so this is a screen's width, not a storage limit)
MAX_LISTS = 8


@dataclass(frozen=True)
class TaskList:
    """One to-do list. The subclasses change defaults, and a method only where
    the list behaves differently."""
    name: str = ""
    label: str = ""
    #: where it sits on the Tasks switch, lowest first
    position: int = 100
    #: a to-do here may carry a due date (Ideas: no, by design)
    dated: bool = True
    #: the list offers "Surprise me", which picks one of its open to-dos
    surprise: bool = False
    #: the calendar sync (`POST /todos/sync`) may fill it
    calendar_sync: bool = False
    #: shipped with the app: renamed and re-set, never deleted
    builtin: bool = True
    #: one sentence under the switch saying what the list is for ("" for none)
    blurb: str = ""
    #: the to-do "Surprise me" last picked here (None: nothing picked yet)
    picked: int | None = None

    def due_for(self, due: str | None) -> str:
        """The due date a to-do on this list keeps."""
        return str(due or "") if self.dated else ""

    def settings(self) -> dict:
        """What a person may change, as stored."""
        return {"label": self.label, "position": self.position, "dated": self.dated,
                "surprise": self.surprise, "blurb": self.blurb}

    #: the settings a person may change on THIS kind of list (a built-in's
    #: `dated` is part of what it is, so it is not offered)
    EDITABLE = ("label", "position", "surprise", "blurb")


@dataclass(frozen=True)
class Today(TaskList):
    name: str = "today"
    label: str = "Today"
    position: int = 0
    calendar_sync: bool = True


@dataclass(frozen=True)
class General(TaskList):
    name: str = "general"
    label: str = "General"
    position: int = 1
    calendar_sync: bool = True


@dataclass(frozen=True)
class Ideas(TaskList):
    """Things to do some time, for when there is time (Gil, 2026-12-06): no
    date, nothing pulls it onto a day, and Surprise me picks one."""
    name: str = "ideas"
    label: str = "Ideas"
    position: int = 2
    dated: bool = False
    surprise: bool = True
    blurb: str = "Things to do some time, with no date. Not sure what to do? Surprise me picks one."


@dataclass(frozen=True)
class CustomList(TaskList):
    """A list a person made: every setting theirs, and it can be deleted."""
    builtin: bool = False
    position: int = 10
    EDITABLE = ("label", "position", "dated", "surprise", "blurb")


#: the built-ins, by name (their defaults; a row may change their settings)
BUILTINS: dict[str, TaskList] = {lst.name: lst for lst in (Today(), General(), Ideas())}
#: where a deleted list's to-dos go, and an unknown list's
FALLBACK = "general"


def known_labels() -> list[tuple[str, str]]:
    """(name, label) of the bound person's lists, for the engine reading a
    command (DEVQA Q101); the built-ins when their calendar cannot be read,
    so a parse never fails for want of it."""
    try:
        from assistant.db import get_db
        lists = get_db().todo_lists()
    except Exception:                                  # noqa: BLE001 - no store: the built-ins
        logger.debug("the to-do lists could not be read; using the built-ins", exc_info=True)
        lists = list(BUILTINS.values())
    return [(lst.name, lst.label) for lst in lists]


def name_for(label: str) -> str:
    """A new list's stored name, from what it is called: "Reading list" ->
    "reading_list". "" when nothing usable is left."""
    slug = re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_")
    slug = re.sub(r"^[0-9_]+", "", slug)[:32].rstrip("_")
    return slug if NAME_RE.match(slug) else ""


def _clean_label(label) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(label or "")).split())[:30]


def from_row(row: dict) -> TaskList:
    """A list as its row says: a built-in's defaults with the row's settings
    on top, or a person's own list."""
    base = BUILTINS.get(row["name"]) or CustomList(name=row["name"], label=row["name"])
    picked = row.get("picked")
    changes = {"picked": int(picked) if picked not in (None, "") else None}
    for key in base.EDITABLE:
        v = row.get(key)
        if v is None:
            continue
        if key in ("dated", "surprise"):
            changes[key] = bool(int(v))
        elif key == "position":
            changes[key] = int(v)
        elif key == "label":
            changes[key] = _clean_label(v) or base.label
        else:
            changes[key] = str(v)
    return dataclasses.replace(base, **changes)


_CREATE_TODO_LISTS_TABLE = """
CREATE TABLE IF NOT EXISTS todo_lists (
    name       TEXT PRIMARY KEY,
    label      TEXT,
    position   INTEGER,
    dated      INTEGER,
    surprise   INTEGER,
    blurb      TEXT,
    picked     INTEGER,
    created_at TEXT NOT NULL
)
"""


class TodoListsMixin:
    """The `todo_lists` table: a person's settings for each list."""

    def todo_lists(self) -> list[TaskList]:
        """Every list, built-ins first where positions tie, by position."""
        with self._conn() as conn:
            rows = {r["name"]: dict(r) for r in conn.execute("SELECT * FROM todo_lists")}
        out = [from_row(rows.pop(name)) if name in rows else lst for name, lst in BUILTINS.items()]
        out += [from_row(r) for r in rows.values() if NAME_RE.match(r["name"])]
        return sorted(out, key=lambda lst: (lst.position, not lst.builtin, lst.label.lower()))

    def todo_list(self, name: str | None) -> TaskList | None:
        """The list a name means, or None for a name no list has."""
        return next((lst for lst in self.todo_lists() if lst.name == name), None)

    def todo_list_or_fallback(self, name: str | None) -> TaskList:
        """The list a name means; General for one no list has (a list deleted
        while a phone's queued create still named it lands somewhere sensible)."""
        return self.todo_list(name) or self.todo_list(FALLBACK) or BUILTINS[FALLBACK]

    def create_todo_list(self, label: str, dated: bool = True, surprise: bool = False) -> TaskList:
        """A person's new list. ValueError (said to them) when it cannot be made."""
        label = _clean_label(label)
        name = name_for(label)
        if not name:
            raise ValueError("A list needs a name with a letter in it.")
        have = self.todo_lists()
        if any(lst.name == name or lst.label.lower() == label.lower() for lst in have):
            raise ValueError(f"There is already a list called {label}.")
        if len(have) >= MAX_LISTS:
            raise ValueError(f"You can have up to {MAX_LISTS} lists.")
        position = max(lst.position for lst in have) + 1
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO todo_lists (name, label, position, dated, surprise, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, label, position, int(bool(dated)), int(bool(surprise)),
                 datetime.datetime.now().isoformat()))
        return self.todo_list(name)

    def update_todo_list(self, name: str, **settings) -> TaskList:
        """Change a list's settings (only those its kind allows). A list made
        undated loses the due dates its to-dos had. KeyError: no such list."""
        lst = self.todo_list(name)
        if lst is None:
            raise KeyError(name)
        changes = {k: v for k, v in settings.items() if k in lst.EDITABLE and v is not None}
        if "label" in changes:
            changes["label"] = _clean_label(changes["label"])
            if not changes["label"]:
                raise ValueError("A list needs a name.")
            if any(o.name != name and o.label.lower() == changes["label"].lower() for o in self.todo_lists()):
                raise ValueError(f"There is already a list called {changes['label']}.")
        for k in ("dated", "surprise"):
            if k in changes:
                changes[k] = int(bool(changes[k]) if isinstance(changes[k], bool)
                                 else str(changes[k]).lower() in ("1", "true", "yes"))
        if "position" in changes:
            changes["position"] = int(changes["position"])
        merged = {**lst.settings(), **{k: (bool(v) if k in ("dated", "surprise") else v)
                                       for k, v in changes.items()}}
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO todo_lists (name, label, position, dated, surprise, blurb, picked, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET label = excluded.label, "
                "position = excluded.position, dated = excluded.dated, surprise = excluded.surprise, "
                "blurb = excluded.blurb",
                (name, merged["label"], merged["position"], int(merged["dated"]), int(merged["surprise"]),
                 merged["blurb"], lst.picked, datetime.datetime.now().isoformat()))
            if lst.dated and not merged["dated"]:
                conn.execute("UPDATE todos SET due_date = '' WHERE list = ? AND due_date != ''", (name,))
        return self.todo_list(name)

    def move_todo_list(self, name: str, by: int) -> list[TaskList]:
        """One place left (-1) or right (1) on the Tasks switch: every list is
        numbered again in its new order. KeyError: no such list."""
        order = self.todo_lists()
        at = next((i for i, lst in enumerate(order) if lst.name == name), None)
        if at is None:
            raise KeyError(name)
        to = max(0, min(len(order) - 1, at + (1 if by > 0 else -1)))
        order.insert(to, order.pop(at))
        now = datetime.datetime.now().isoformat()
        with self._conn() as conn:
            for i, lst in enumerate(order):
                conn.execute("INSERT INTO todo_lists (name, position, created_at) VALUES (?, ?, ?) "
                             "ON CONFLICT(name) DO UPDATE SET position = excluded.position", (lst.name, i, now))
        return self.todo_lists()

    def delete_todo_list(self, name: str) -> int:
        """Delete a person's own list; its to-dos move to General. Returns how
        many moved. ValueError for a built-in, KeyError for no such list."""
        lst = self.todo_list(name)
        if lst is None:
            raise KeyError(name)
        if lst.builtin:
            raise ValueError(f"{lst.label} comes with the app and cannot be deleted; rename it instead.")
        with self._conn() as conn:
            moved = conn.execute("UPDATE todos SET list = ? WHERE list = ?", (FALLBACK, name)).rowcount
            conn.execute("DELETE FROM todo_lists WHERE name = ?", (name,))
        return moved

    def pick_from_todo_list(self, name: str, rng=None) -> dict | None:
        """Surprise me: one of the list's open to-dos at random, never the one
        picked last time when there is another, remembered so every screen
        shows the same pick. None when the list is empty."""
        import random
        lst = self.todo_list(name)
        if lst is None:
            raise KeyError(name)
        open_ = [t for t in self.get_todos(list_name=name) if not t.get("completed")]
        if not open_:
            return None
        pool = [t for t in open_ if t["id"] != lst.picked] or open_
        pick = (rng or random).choice(pool)
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO todo_lists (name, picked, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET picked = excluded.picked",
                (name, pick["id"], datetime.datetime.now().isoformat()))
        return pick
