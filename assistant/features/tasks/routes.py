"""Tasks' HTTP surface: `/todos*` and `/tags*`.

A Flask blueprint rather than lines in `server.py`, per
`assistant/features/CONVENTION.md`: a surface owns a folder, declares itself
once to a registry, ships its own routes, and the generic layer never learns
its name.

| route | what |
|---|---|
| `GET/POST /todos` | the list, and create (idempotent on `client_token`) |
| `PATCH/DELETE /todos/<id>` | edit one; `PATCH /todos/<id>/toggle` ticks it off |
| `PUT/DELETE /todos/<id>/link` `POST /todos/<id>/event` | link it to an event (one thing), unlink it, or put it on the calendar linked |
| `GET/POST /todos/<id>/subtasks` `PATCH/DELETE /todos/<id>/subtasks/<sid>` | a task's steps: list, add, rename or tick, delete |
| `GET/POST /todos/<id>/attachments` `GET/DELETE /todos/<id>/attachments/<fid>` | a task's files, kept on the hub (`attachments.py`) |
| `POST /todos/sync` `DELETE /todos/synced` `POST /todos/reorder` `DELETE /todos/completed` | the bulk operations |
| `GET/POST /todos/lists` `PATCH/DELETE /todos/lists/<name>` `POST /todos/lists/<name>/move` | the lists (Today, General, Ideas, a person's own) and their settings |
| `POST /todos/lists/<name>/surprise` | Surprise me: one of the list's open to-dos at random |
| `GET/POST /tags` `DELETE /tags/<name>` | the tag palette |
| `GET /tags/rules` | the classifier AS DATA, so the phone can tag offline |
| `GET/POST /tags/suggestion*` | mined new-tag proposals and their verdicts |

No `url_prefix`: every path above is already absolute, and a prefix would move
all of them.

`tag_rules()` is imported by `features/calendar/routes.py` for
`/sync/bootstrap`, which serves the same table rather than deriving a second
one — see the ordering note in its docstring for why that matters.
"""

from __future__ import annotations

import logging
import os

from flask import Blueprint, jsonify, request, send_file

from assistant.api.server import create_todo_from_body
from assistant.features.tasks import attachments
from assistant.users import sharing

logger = logging.getLogger(__name__)

blueprint = Blueprint("tasks", __name__)


def get_db():
    """Resolved through `assistant.api.server` at CALL time, never bound at
    import. server.py re-exports `assistant.db.get_db`, and a test that swaps
    it there — `tests/integration/test_api_server.py`'s `app_client` fixture —
    has to reach the feature blueprints too. A blueprint holding its own early
    binding would quietly read the REAL ~/.assistant_tools/calendar.db while
    the test watched a temp one."""
    from assistant.api import server
    return server.get_db()


# ------------------------------------------------------------------
# The lists themselves (assistant/db/todo_lists.py)
# ------------------------------------------------------------------

def list_out(lst, db=None) -> dict:
    """One list as every client reads it."""
    db = db or get_db()
    open_ = len(db.get_todos(list_name=lst.name))
    return {"name": lst.name, "label": lst.label, "position": lst.position, "dated": lst.dated,
            "surprise": lst.surprise, "calendar_sync": lst.calendar_sync, "builtin": lst.builtin,
            "blurb": lst.blurb, "open": open_}


def _flag(v) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")


@blueprint.get("/todos/lists")
def todo_lists():
    db = get_db()
    return jsonify([list_out(lst, db) for lst in db.todo_lists()])


@blueprint.post("/todos/lists")
def todo_list_create():
    """A person's own list: {label, dated?, surprise?}."""
    data = request.get_json(silent=True) or {}
    db = get_db()
    try:
        lst = db.create_todo_list(str(data.get("label") or ""), dated=_flag(data.get("dated", True)),
                                  surprise=_flag(data.get("surprise", False)))
    except ValueError as e:
        return jsonify({"error": str(e), "code": 400}), 400
    return jsonify(list_out(lst, db) | {"id": lst.name}), 201


@blueprint.patch("/todos/lists/<name>")
def todo_list_update(name: str):
    """Rename a list or change its settings (a built-in's own nature stays)."""
    data = request.get_json(silent=True) or {}
    db = get_db()
    settings = {k: data[k] for k in ("label", "position", "dated", "surprise", "blurb") if k in data}
    for k in ("dated", "surprise"):
        if k in settings:
            settings[k] = _flag(settings[k])
    if "position" in settings:
        try:
            settings["position"] = max(0, min(int(settings["position"]), 999))
        except (TypeError, ValueError):
            return jsonify({"error": "position is a number", "code": 400}), 400
    if "blurb" in settings:
        settings["blurb"] = " ".join(str(settings["blurb"] or "").split())[:200]
    try:
        lst = db.update_todo_list(name, **settings)
    except KeyError:
        return jsonify({"error": "No such list", "code": 404}), 404
    except ValueError as e:
        return jsonify({"error": str(e), "code": 400}), 400
    return jsonify(list_out(lst, db))


@blueprint.delete("/todos/lists/<name>")
def todo_list_delete(name: str):
    """Delete a person's own list; its to-dos move to General."""
    try:
        moved = get_db().delete_todo_list(name)
    except KeyError:
        return jsonify({"error": "No such list", "code": 404}), 404
    except ValueError as e:
        return jsonify({"error": str(e), "code": 400}), 400
    return jsonify({"deleted": name, "moved": moved})


@blueprint.post("/todos/lists/<name>/move")
def todo_list_move(name: str):
    """One place left (`by` -1) or right (1) on the Tasks switch."""
    by = (request.get_json(silent=True) or {}).get("by")
    if by not in (-1, 1):
        return jsonify({"error": "by is -1 or 1", "code": 400}), 400
    db = get_db()
    try:
        order = db.move_todo_list(name, by)
    except KeyError:
        return jsonify({"error": "No such list", "code": 404}), 404
    return jsonify([lst.name for lst in order])


@blueprint.post("/todos/lists/<name>/surprise")
def todo_list_surprise(name: str):
    """Surprise me: one open to-do of the list at random (remembered, so the
    Tasks tab shows the same pick on every device until the next press)."""
    db = get_db()
    lst = db.todo_list(name)
    if lst is None:
        return jsonify({"error": "No such list", "code": 404}), 404
    pick = db.pick_from_todo_list(name)
    if pick is None:
        return jsonify({"todo": None, "message": f"{lst.label} is empty. Add a few first."})
    return jsonify({"todo": sharing.present(pick), "message": f"How about: {pick['title']}?"})


# ------------------------------------------------------------------
# Todos
# ------------------------------------------------------------------

@blueprint.get("/todos")
def todos_list():
    list_name = request.args.get("list")  # a list's name | all | None
    include_completed = request.args.get("include_completed", "false").lower() == "true"
    tag = request.args.get("tag") or None  # tag name | "__untagged__" | None

    if list_name == "all":
        list_name = None  # get_todos(None) returns everything

    # every to-do list this viewer can see, each row saying whose it is
    # (DEVQA Q65: shared to-dos sit mixed in; the client filters or groups)
    rows = sharing.gather(lambda db: db.get_todos(
        list_name=list_name, include_completed=include_completed, tag=tag))
    from assistant.engine.label.title_icons import attach
    return jsonify(attach(rows))


@blueprint.post("/todos")
def todo_create():
    """Create a task. Idempotent on `client_token` — a repeat returns 200 + the existing id."""
    # todo-create fingerprint: an unidentified localhost client has been
    # duplicating creates (34x "buy groceries"); tokened clients are now
    # idempotent, but a token-less caller still gets through - log enough
    # to name it on its next appearance.
    data = request.get_json(silent=True) or {}
    logger.info("POST /todos from %s ua=%r token=%r",
                request.remote_addr, request.headers.get("User-Agent", ""),
                data.get("client_token"))
    with sharing.creating_for(data.pop("owner_id", None)):
        payload, status = create_todo_from_body(data)
        if isinstance(payload, dict) and "id" in payload:
            payload["id"] = sharing.public_id(payload["id"])
    return jsonify(payload), status


@blueprint.patch("/todos/<int:todo_id>")
def todo_update(todo_id: int):
    data = request.get_json(silent=True) or {}
    db, rid = sharing.for_request(todo_id, edit=True)
    todo = db.get_todo(rid)
    if todo is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404

    # Same optimistic-concurrency check as events: a client that edited this
    # while disconnected quotes the version it worked from, and is told when
    # the task has moved on rather than overwriting the newer change.
    base = str(data.pop("base_updated_at", "") or "")
    if base and str(todo.get("updated_at") or "") not in ("", base):
        return jsonify({"error": "Task changed on the Mac since you edited it",
                        "code": 409, "current": sharing.present(todo)}), 409

    data.pop("attachments", None)             # only the attachment routes write the file list
    db.update_todo(rid, **data)
    return jsonify({"id": todo_id})


@blueprint.patch("/todos/<int:todo_id>/toggle")
def todo_toggle(todo_id: int):
    db, rid = sharing.for_request(todo_id, edit=True)
    if db.get_todo(rid) is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    new_state = db.toggle_todo_complete(rid)
    out = {"id": todo_id, "completed": int(new_state)}
    if not new_state:
        # A repeating to-do (DEVQA Q61) rolls to its series' next date instead
        # of completing; the client is told where, so it need not refetch.
        row = db.get_todo(rid) or {}
        out.update(due_date=row.get("due_date", ""), list_name=row.get("list", ""),
                   linked_event_id=sharing.public_id(row.get("linked_event_id")))
    return jsonify(out)


@blueprint.delete("/todos/<int:todo_id>")
def todo_delete(todo_id: int):
    db, rid = sharing.for_request(todo_id, edit=True)
    if db.get_todo(rid) is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    db.delete_subtasks_for_todo(rid)          # its steps go with it
    db.delete_todo(rid)
    attachments.remove_all(rid)               # and its files
    return jsonify({"deleted": todo_id})


@blueprint.put("/todos/<int:todo_id>/link")
def todo_link(todo_id: int):
    """Link this to-do to `event_id`: from now on they are one thing (see
    db "A to-do and an event linked as ONE THING")."""
    data = request.get_json(silent=True) or {}
    try:
        event_id = int(data.get("event_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "event_id is required", "code": 400}), 400
    db, rid = sharing.for_request(todo_id, edit=True)
    if not db.link_todo(rid, sharing.same_owner_id(event_id)):
        return jsonify({"error": "Todo or event not found", "code": 404}), 404
    return jsonify(sharing.present(db.get_todo(rid)))


@blueprint.delete("/todos/<int:todo_id>/link")
def todo_unlink(todo_id: int):
    db, rid = sharing.for_request(todo_id, edit=True)
    if db.get_todo(rid) is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    db.unlink_todo(rid)
    return jsonify(sharing.present(db.get_todo(rid)))


@blueprint.post("/todos/<int:todo_id>/event")
def todo_to_event(todo_id: int):
    """Put this to-do on the calendar as its linked event — on `date` (else its
    due date, else today) at `start_time` (else 09:00). Returns the existing
    linked event if it already has one."""
    data = request.get_json(silent=True) or {}
    db, rid = sharing.for_request(todo_id, edit=True)
    event_id = db.create_linked_event(
        rid, date=str(data.get("date") or ""),
        start_time=str(data.get("start_time") or "09:00"),
        end_time=str(data.get("end_time") or ""))
    if event_id is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    return jsonify({"event": sharing.present(db.get_event(event_id)),
                    "todo": sharing.present(db.get_todo(rid))}), 201


# ------------------------------------------------------------------
# Subtasks: a task's steps, always addressed through their task, so the
# task's owner (and whether this viewer may edit it) is checked first
# ------------------------------------------------------------------

SUBTASK_TITLE_MAX = 200


def _subtask_title(data: dict):
    title = " ".join(str(data.get("title") or "").split())[:SUBTASK_TITLE_MAX]
    return title or None


@blueprint.get("/todos/<int:todo_id>/subtasks")
def subtasks_list(todo_id: int):
    db, rid = sharing.for_request(todo_id)
    if db.get_todo(rid) is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    return jsonify([{"id": s["id"], "title": s["title"], "completed": int(s["completed"] or 0),
                     "position": s["position"]} for s in db.get_subtasks(rid)])


@blueprint.post("/todos/<int:todo_id>/subtasks")
def subtask_create(todo_id: int):
    title = _subtask_title(request.get_json(silent=True) or {})
    if title is None:
        return jsonify({"error": "A step needs a title", "code": 400}), 400
    db, rid = sharing.for_request(todo_id, edit=True)
    if db.get_todo(rid) is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    return jsonify({"id": db.create_subtask(rid, title)}), 201


def _own_subtask(todo_id: int, subtask_id: int):
    """(db, the step) when the step belongs to that task, else (db, None)."""
    db, rid = sharing.for_request(todo_id, edit=True)
    step = next((s for s in db.get_subtasks(rid) if s["id"] == subtask_id), None)
    return db, step


@blueprint.patch("/todos/<int:todo_id>/subtasks/<int:subtask_id>")
def subtask_update(todo_id: int, subtask_id: int):
    """Rename (`title`) or tick (`completed` true/false; `toggle` true flips it)."""
    data = request.get_json(silent=True) or {}
    db, step = _own_subtask(todo_id, subtask_id)
    if step is None:
        return jsonify({"error": "Step not found", "code": 404}), 404
    fields: dict = {}
    if "title" in data:
        title = _subtask_title(data)
        if title is None:
            return jsonify({"error": "A step needs a title", "code": 400}), 400
        fields["title"] = title
    if data.get("toggle") is True:
        fields["completed"] = 0 if step["completed"] else 1
    elif "completed" in data:
        if not isinstance(data["completed"], (bool, int)):
            return jsonify({"error": "completed is true or false", "code": 400}), 400
        fields["completed"] = 1 if data["completed"] else 0
    if not fields:
        return jsonify({"error": "Nothing to change", "code": 400}), 400
    db.update_subtask(subtask_id, **fields)
    return jsonify({"id": subtask_id, **fields})


@blueprint.delete("/todos/<int:todo_id>/subtasks/<int:subtask_id>")
def subtask_delete(todo_id: int, subtask_id: int):
    db, step = _own_subtask(todo_id, subtask_id)
    if step is None:
        return jsonify({"error": "Step not found", "code": 404}), 404
    db.delete_subtask(subtask_id)
    return jsonify({"deleted": subtask_id})


# ------------------------------------------------------------------
# Attachments: a task's files, kept on the hub; a file is named in a request
# only by the id this server made for it, checked against the task's list
# ------------------------------------------------------------------

@blueprint.get("/todos/<int:todo_id>/attachments")
def attachments_list(todo_id: int):
    db, rid = sharing.for_request(todo_id)
    todo = db.get_todo(rid)
    if todo is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    return jsonify({"files": attachments.listed(todo), "copies": attachments.mode(),
                    "max_bytes": attachments.MAX_FILE_BYTES})


@blueprint.post("/todos/<int:todo_id>/attachments")
def attachment_add(todo_id: int):
    """multipart field `file`; its name is cleaned, its bytes capped."""
    f = request.files.get("file")
    if f is None:
        return jsonify({"error": "Send the file as multipart field 'file'", "code": 400}), 400
    db, rid = sharing.for_request(todo_id, edit=True)
    todo = db.get_todo(rid)
    if todo is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    try:
        entry = attachments.add(db, todo, f.filename, f.stream)
    except attachments.TooLarge as e:
        return jsonify({"error": str(e), "code": 413}), 413
    except attachments.AttachmentError as e:
        return jsonify({"error": str(e), "code": 400}), 400
    return jsonify(entry), 201


def _attachment(todo_id: int, file_id: str, edit: bool = False):
    db, rid = sharing.for_request(todo_id, edit=edit)
    todo = db.get_todo(rid)
    entry = next((a for a in attachments.listed(todo) if a["id"] == file_id), None) if todo else None
    return db, todo, entry


@blueprint.get("/todos/<int:todo_id>/attachments/<file_id>")
def attachment_get(todo_id: int, file_id: str):
    """The bytes, always as a download (never rendered by a browser)."""
    _db, todo, entry = _attachment(todo_id, file_id)
    path = attachments.path_of(todo["id"], file_id) if entry else ""
    if not entry or not path or not os.path.isfile(path):
        return jsonify({"error": "File not found", "code": 404}), 404
    resp = send_file(path, mimetype="application/octet-stream", as_attachment=True,
                     download_name=entry["name"], max_age=0)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@blueprint.delete("/todos/<int:todo_id>/attachments/<file_id>")
def attachment_delete(todo_id: int, file_id: str):
    db, todo, entry = _attachment(todo_id, file_id, edit=True)
    if not entry or not attachments.remove(db, todo, file_id):
        return jsonify({"error": "File not found", "code": 404}), 404
    return jsonify({"deleted": file_id})


@blueprint.post("/todos/sync")
def todos_sync():
    data = request.get_json(silent=True) or {}
    list_name = data.get("list_name", "today")
    db = get_db()
    lst = db.todo_list(list_name) if isinstance(list_name, str) else None
    if lst is None or not lst.calendar_sync:
        names = " or ".join(x.name for x in db.todo_lists() if x.calendar_sync)
        return jsonify({"error": f"list_name is {names}", "code": 400}), 400
    count = db.sync_calendar_to_todos(list_name=list_name)
    return jsonify({"synced": count, "list": list_name})


@blueprint.delete("/todos/synced")
def todos_clear_synced():
    """Take the to-dos the calendar sync made off every list (the old Tasks
    tab's "Clear synced tasks"); ones typed by hand stay."""
    return jsonify({"deleted": get_db().delete_todos_by_source("calendar_sync")})


@blueprint.post("/todos/reorder")
def todos_reorder():
    data = request.get_json(silent=True) or {}
    list_name = data.get("list")
    ids = data.get("ids", [])
    if not list_name or not isinstance(ids, list):
        return jsonify({"error": "Missing 'list' or 'ids'", "code": 400}), 400
    db = get_db()
    db.reorder_todos(list_name, [int(i) for i in ids])
    return jsonify({"ok": True})


@blueprint.post("/todos/<int:todo_id>/move")
def todo_move(todo_id: int):
    """One place up (`by` -1) or down (1) among the open to-dos of its list."""
    by = (request.get_json(silent=True) or {}).get("by")
    if by not in (-1, 1):
        return jsonify({"error": "by is -1 or 1", "code": 400}), 400
    db, rid = sharing.for_request(todo_id, edit=True)
    todo = db.get_todo(rid)
    if todo is None:
        return jsonify({"error": "Todo not found", "code": 404}), 404
    ids = [t["id"] for t in db.get_todos(list_name=todo.get("list"))]
    i = ids.index(rid)
    j = min(max(i + by, 0), len(ids) - 1)
    ids[i], ids[j] = ids[j], ids[i]
    db.reorder_todos(todo.get("list"), ids)
    return jsonify({"ok": True})


@blueprint.delete("/todos/completed")
def todos_clear_completed():
    list_name = request.args.get("list")  # optional filter
    db = get_db()
    count = db.delete_completed_todos(list_name=list_name or None)
    return jsonify({"deleted": count})


# ------------------------------------------------------------------
# Todo tags
# ------------------------------------------------------------------

@blueprint.get("/tags")
def tags_list():
    return jsonify(get_db().get_tags())


@blueprint.post("/tags")
def tag_create():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Missing 'name' field", "code": 400}), 400
    row = get_db().create_tag(name, color=data.get("color", ""))
    return jsonify(row), 201


@blueprint.delete("/tags/<path:name>")
def tag_delete(name: str):
    get_db().delete_tag(name)
    return jsonify({"deleted": name})


@blueprint.get("/tags/rules")
def tag_rules():
    """The task-tag classifier, as data, so a client can run it offline.

    `assistant/actions/todo/tagging.py` is the one classifier — but it
    only runs where the database is, so a task typed on the phone with the
    Mac away was created untagged and stayed that way. The phone carries a
    port of the scorer (`TagClassifier.swift`); this endpoint hands it the
    table the scorer reads, so the two agree by construction instead of by
    a second list nobody remembers to update.

    Served, not hardcoded on the phone, for the same reason the palette is:
    `personal_labels` is the user's OWN vocabulary labels ("Haxaga" is a
    course), which no shipped list can contain. `rev` changes whenever any
    of it does, so a client can tell in one comparison whether its copy is
    current.
    """
    import hashlib
    import json as _json

    from assistant.actions.todo import tagging

    palette = [row["name"] for row in get_db().get_tags()]

    # ORDERED, and that is not cosmetic. `infer_tag` keeps the best score
    # with a strict `>`, so a tie goes to whichever tag came first — and
    # "buy twelve eggs and book haircut" is exactly that tie (Groceries 1.5,
    # Errands 1.5). In Python the order is KEYWORDS' insertion order. In
    # JSON it is whatever the serialiser felt like (Flask sorts keys), and
    # in Swift a Dictionary has no order at all and is not even stable
    # between runs — so the phone would break ties at random and disagree
    # with the Mac about one title in five hundred. Measured: 20 of 10,200
    # real strings, every one of them a tie. The order travels with the
    # table.
    personal: list = []
    try:
        from assistant.stt.vocab import get_vocab
        # Exactly the order `vocab.label_for` considers them in: longest
        # word first, over an `entries` list that is already sorted by
        # word, and Python's sort is stable — so ties resolve identically
        # on both sides instead of "whichever the dictionary yields".
        for entry in sorted(get_vocab().entries, key=lambda e: -len(e.word)):
            if entry.label:
                personal.append({"word": entry.word.lower(), "label": entry.label})
    except Exception:      # no vocabulary yet, or it cannot be read
        personal = []

    payload = {
        "keywords": tagging.KEYWORDS,
        "order": list(tagging.KEYWORDS),
        "never_infer": sorted(tagging._NEVER_INFER),
        "palette": palette,
        "personal_labels": personal,
    }
    # The "i" text (TASKS 72e), outside the rev: wording is not the table.
    try:
        from assistant.config import load_config
        explain = tagging.explain(load_config())
    except Exception:            # noqa: BLE001
        explain = tagging.explain()
    payload["rev"] = hashlib.sha1(
        _json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    payload["explain"] = explain
    return jsonify(payload)


@blueprint.get("/tags/suggestion")
def tag_suggestion():
    """A new-tag proposal mined from the user's untagged history, or {}.

    {"name": "Pharmacy", "evidence": 6, "samples": [...]} when enough
    distinct untagged tasks share a theme no existing class covers.
    Server-side politeness: handing one out costs the week's cooldown even
    if it goes unanswered, refused names never return, and clients call
    this only while the app is actively in the foreground — the server
    never pushes."""
    from assistant.actions.todo.tag_discovery import candidate, record_ask
    c = candidate()
    if not c:
        return jsonify({})
    record_ask()
    return jsonify(c)


@blueprint.post("/tags/suggestion/answer")
def tag_suggestion_answer():
    """{"name": "...", "accept": true|false} — yes adds the class to the
    registry; no is remembered forever."""
    from assistant.actions.todo.tag_discovery import answer
    body = request.get_json(silent=True) or {}
    name = str(body.get("name", "")).strip()
    if not name:
        return jsonify({"error": "Missing 'name'", "code": 400}), 400
    created = answer(name, bool(body.get("accept")))
    return jsonify({"name": name, "accepted": bool(body.get("accept")),
                    "tag": created})


@blueprint.get("/tags/suggestions/history")
def tag_suggestion_history():
    """Every past suggestion + verdict, newest first, incl. hidden flags —
    the reviewable record behind the app's history view."""
    from assistant.actions.todo.tag_discovery import history
    return jsonify(history())


@blueprint.post("/tags/suggestions/revise")
def tag_suggestion_revise():
    """{"name": ..., "accept": bool} changes a past verdict (un-accepting
    removes the class from the registry again); {"name": ..., "hidden":
    bool} folds an entry out of the visible history without deleting it."""
    from assistant.actions.todo.tag_discovery import change_answer, set_hidden
    body = request.get_json(silent=True) or {}
    name = str(body.get("name", "")).strip()
    if not name:
        return jsonify({"error": "Missing 'name'", "code": 400}), 400
    if "hidden" in body:
        set_hidden(name, bool(body.get("hidden")))
        return jsonify({"name": name, "hidden": bool(body.get("hidden"))})
    created = change_answer(name, bool(body.get("accept")))
    return jsonify({"name": name, "accepted": bool(body.get("accept")),
                    "tag": created})
