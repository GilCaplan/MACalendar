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
_EVENT_KEY = ("title", "date", "start_time", "end_time", "recurrence")
_TODO_KEY = ("title", "list_name", "due_date")


def content_token(kind: str, clean: dict) -> str:
    fields = _EVENT_KEY if kind == "event" else _TODO_KEY
    basis = json.dumps([kind] + [clean.get(f, "") for f in fields], ensure_ascii=False)
    return "upload:" + hashlib.sha256(basis.encode()).hexdigest()[:40]


def _series_size(event_id) -> int:
    try:
        from assistant.db import get_db
        return len(get_db().get_series_events(int(event_id)))
    except Exception:                               # a count, never a reason to fail
        return 0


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
                    # "1 added" read as a failure when the one item was a
                    # year-long series: say how many events it made.
                    row["instances"] = _series_size(body["id"])
                results.append(row)
    count = {s: sum(r["status"] == s for r in results) for s in ("created", "skipped", "error")}
    logger.info("Upload: %d created, %d skipped, %d errors",
                count["created"], count["skipped"], count["error"])
    return {"results": results, "created": count["created"], "skipped": count["skipped"],
            "errors": count["error"]}
