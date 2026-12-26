"""Create what a checked upload holds, item by item, through the same code
POST /events and POST /todos use — so an upload can never create something
the forms could not, and the two cannot drift.

Each item is an OBJECT, and the same object uploaded again is updated, not
copied or ignored (Gil, 2026-12-08: "if i change a field within a calendar
object its still the same object"):

- an item's `id` (or `client_token`) is its identity: the same id updates the
  event or to-do it made, with the fields that changed ("updated", naming
  them), or reports it "unchanged";
- an item with no id is the same object as an event of the same title on the
  same day (a to-do: the same title in the same list, still open): the same
  start first, else the only one that day. A match that differs is updated,
  but only an object an upload made: an event made in the app is never
  rewritten by a file with no ids. Each existing object answers one item of a
  file, so two items of one title on one day stay two;
- a repeating event with an id updates its series (its date moves where the
  series starts); one with no id is added day by day as before.

Uploading the same file twice still creates nothing the second time.
"""
from __future__ import annotations

import hashlib
import json
import logging

from assistant.upload import schema

logger = logging.getLogger(__name__)

#: What makes two items "the same item" when the file gave no token.
_EVENT_KEY = ("title", "date", "start_time", "end_time", "recurrence", "recur_days", "recurrence_end")
_TODO_KEY = ("title", "list_name", "due_date")


def content_token(kind: str, clean: dict) -> str:
    fields = _EVENT_KEY if kind == "event" else _TODO_KEY
    basis = json.dumps([kind] + [clean.get(f, "") for f in fields], ensure_ascii=False)
    return "upload:" + hashlib.sha256(basis.encode()).hexdigest()[:40]


def _already_there(kind: str, clean: dict):
    """An existing row this item duplicates (`db/duplicates.py`), else None. A
    repeating event is judged per occurrence after it is made, not here."""
    from assistant.db import get_db
    db = get_db()
    if kind == "todo":
        return db.duplicate_todo(clean["title"], clean.get("list_name") or "today",
                                 clean.get("due_date") or "")
    if clean.get("recurrence"):
        return None
    return db.duplicate_event(clean["title"], clean["date"], clean.get("start_time") or "")


def _keep_new_occurrences(event_id) -> tuple[int, int]:
    from assistant.db import get_db
    return get_db().drop_duplicate_occurrences(int(event_id))


#: what an upload may change on an object it matched, as each form can
_EVENT_EDIT = ("title", "start_time", "end_time", "location", "description", "category", "attendees",
               "reminder_minutes", "color")
_SERIES_SHAPE = ("recurrence", "recurrence_end", "recur_days", "recur_every")
_TODO_EDIT = ("title", "notes", "list_name", "due_date", "priority", "tags", "quantity")
#: the token an upload gives an item with no id
_CONTENT = "upload:"


def _norm(field: str, value):
    """A value as two objects compare it: lists and comma lists alike, text trimmed."""
    if field in ("attendees", "tags", "recur_days"):
        items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
        return sorted(str(v).strip().lower() for v in items if str(v).strip())
    if value is None:
        return ""
    return str(value).strip()


def _changes(row: dict, clean: dict, fields) -> dict:
    """The fields of `clean` that differ from the object as it is (absent = keep)."""
    have = {**row, "list_name": row.get("list", row.get("list_name"))}
    return {f: clean[f] for f in fields if f in clean and _norm(f, clean[f]) != _norm(f, have.get(f))}


def _event_by_key(db, token: str):
    return db.row_by_client_token("events", token)


def _todo_by_key(db, token: str):
    get = getattr(db, "get_todo_by_client_token", None)
    return get(token) if get else None


def _same_event(db, clean: dict, taken: set):
    """The event with no id that this item is: same title and day, the same
    start first, else the only one; only an event an upload made."""
    import datetime

    from assistant.db.duplicates import norm_title
    want = norm_title(clean["title"])
    day = db.get_events_for_day(datetime.date.fromisoformat(clean["date"]))
    same = [e for e in day if norm_title(e.get("title")) == want and e["id"] not in taken
            and not e.get("recurrence")]
    mine = [e for e in same if str(e.get("client_token") or "").startswith(_CONTENT)]
    exact = [e for e in mine if str(e.get("start_time") or "")[:5] == clean["start_time"]]
    if exact:
        return exact[0]
    # an app-made event of this title at this time is left to the duplicate rule (skipped)
    return mine[0] if len(same) == 1 and mine else None


def _same_todo(db, clean: dict, taken: set):
    """The open to-do with no id this item is: same title, same list, made by an upload."""
    from assistant.db.duplicates import norm_title
    want, lst = norm_title(clean["title"]), clean.get("list_name") or "today"
    for t in db.get_todos(list_name=lst):
        if t["id"] not in taken and not t.get("completed") and norm_title(t.get("title")) == want \
                and str(t.get("client_token") or "").startswith(_CONTENT):
            return t
    return None


def _update(db, kind: str, row: dict, clean: dict) -> list[str]:
    """Apply what changed to the object it is; the names of the fields changed."""
    if kind == "todo":
        ch = _changes(row, clean, _TODO_EDIT)
        if ch:
            db.update_todo(int(row["id"]), **ch)
        return sorted(ch)
    if db.is_event_locked(row):
        raise PermissionError("read-only")
    sid = row.get("series_id")
    if row.get("recurrence") and sid:                  # a series, by its id
        ch = _changes(row, clean, _EVENT_EDIT + _SERIES_SHAPE)
        moved = clean.get("date") and clean["date"] != row["date"]
        if moved:
            db.move_series_start(int(sid), clean["date"])
        if ch:
            first = db.get_series_events(int(sid))
            if "recur_days" in ch:
                ch["recur_days"] = ",".join(ch["recur_days"]) if isinstance(ch["recur_days"], list) \
                    else ch["recur_days"]
            db.update_series(int(first[0].get("series_id") or first[0]["id"]), int(first[0]["id"]), **ch)
        return sorted(ch) + (["date"] if moved else [])
    ch = _changes(row, clean, ("date",) + _EVENT_EDIT)
    if ch:
        db.update_event(int(row["id"]), **ch)
    return sorted(ch)


def run(doc) -> dict:
    """{"results": [{"kind", "index", "status", "id"?, "error"?}], "created",
    "skipped", "errors"}. Raises ValueError for a file refused as a whole."""
    from assistant.api.server import create_event_from_body, create_todo_from_body
    events, todos = schema.document(doc)
    results = []
    taken: dict[str, set] = {"event": set(), "todo": set()}    # each object answers one item
    for kind, items, check, create in (("event", events, schema.event, create_event_from_body),
                                       ("todo", todos, schema.todo, create_todo_from_body)):
        for i, item in enumerate(items):
            try:
                clean = check(item)
            except schema.ItemError as e:
                results.append({"kind": kind, "index": i, "status": "error", "error": str(e)})
                continue
            from assistant.db import get_db
            db = get_db()
            keyed = bool(clean.get("client_token"))
            if keyed:                                   # the file names the object: it is that one
                row = (_event_by_key if kind == "event" else _todo_by_key)(db, clean["client_token"])
            elif kind == "event" and not clean.get("recurrence"):
                row = _same_event(db, clean, taken[kind])
            elif kind == "todo":
                row = _same_todo(db, clean, taken[kind])
            else:
                row = None
            if row is not None:
                taken[kind].add(row["id"])
                try:
                    changed = _update(db, kind, row, clean)
                except PermissionError:
                    results.append({"kind": kind, "index": i, "status": "error",
                                    "error": "that event is read-only (a synced calendar)"})
                    continue
                except ValueError:
                    results.append({"kind": kind, "index": i, "status": "error",
                                    "error": "could not be changed that way"})
                    continue
                results.append({"kind": kind, "index": i, "id": row["id"], **(
                    {"status": "updated", "changed": changed} if changed
                    else {"status": "skipped", "why": "unchanged"})})
                continue
            clean.setdefault("client_token", content_token(kind, clean))
            already = _already_there(kind, clean)
            if already is not None:                 # the bulk duplicate rule (Gil, 2026-12-01)
                results.append({"kind": kind, "index": i, "status": "skipped", "id": already,
                                "why": "already on the calendar" if kind == "event" else "already a to-do"})
                continue
            try:
                body, status = create(clean)
            except Exception:                       # one bad item never stops the rest
                logger.warning("Upload: %s %d could not be created", kind, i, exc_info=True)
                results.append({"kind": kind, "index": i, "status": "error",
                                "error": "could not be saved"})
                continue
            if status >= 400:
                results.append({"kind": kind, "index": i, "status": "error",
                                "error": "could not be saved"})
            elif body.get("duplicate"):
                results.append({"kind": kind, "index": i, "status": "skipped", "id": body["id"]})
            else:
                taken[kind].add(body["id"])             # made by this file: not another item's object
                row = {"kind": kind, "index": i, "status": "created", "id": body["id"]}
                if kind == "event" and clean.get("recurrence"):
                    # Per single event: the series keeps the occurrences that
                    # are new and drops those already on the calendar.
                    kept, dropped = _keep_new_occurrences(body["id"])
                    row["instances"] = kept
                    if dropped:
                        row["already_there"] = dropped
                    if not kept:
                        row = {"kind": kind, "index": i, "status": "skipped",
                               "why": "every occurrence is already on the calendar"}
                results.append(row)
    count = {s: sum(r["status"] == s for r in results) for s in ("created", "updated", "skipped", "error")}
    logger.info("Upload: %d created, %d updated, %d skipped, %d errors",
                count["created"], count["updated"], count["skipped"], count["error"])
    return {"results": results, "created": count["created"], "updated": count["updated"],
            "skipped": count["skipped"], "errors": count["error"]}
