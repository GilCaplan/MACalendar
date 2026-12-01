"""Create what a checked upload holds, item by item, through the same code
POST /events and POST /todos use — so an upload can never create something
the forms could not, and the two cannot drift.

Idempotent (TASKS 68): an item's own `client_token` is its key, as on the
forms. An item WITHOUT one gets a token derived from what it says (kind,
title, date, times, list), so uploading the same file again creates nothing:
the second time every item comes back `skipped`. Two genuinely different
items never share a key, because the key is their content.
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


def run(doc) -> dict:
    """{"results": [{"kind", "index", "status", "id"?, "error"?}], "created",
    "skipped", "errors"}. Raises ValueError for a file refused as a whole."""
    from assistant.api.server import create_event_from_body, create_todo_from_body
    events, todos = schema.document(doc)
    results = []
    for kind, items, check, create in (("event", events, schema.event, create_event_from_body),
                                       ("todo", todos, schema.todo, create_todo_from_body)):
        for i, item in enumerate(items):
            try:
                clean = check(item)
            except schema.ItemError as e:
                results.append({"kind": kind, "index": i, "status": "error", "error": str(e)})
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
    count = {s: sum(r["status"] == s for r in results) for s in ("created", "skipped", "error")}
    logger.info("Upload: %d created, %d skipped, %d errors",
                count["created"], count["skipped"], count["error"])
    return {"results": results, "created": count["created"], "skipped": count["skipped"],
            "errors": count["error"]}
