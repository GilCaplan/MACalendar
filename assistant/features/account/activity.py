"""Things done by hand or by upload, for History (TASKS 63d, DEVQA Q97).

History is a READ VIEW over the command memory, which holds every command
(`history.py`). A write that never passes the engine leaves nothing there,
so those are recorded here, at the two doors such writes come through, and
nowhere else:

- **the API**: its own create/change/delete routes for events and to-dos, and
  POST /upload. One pair of request hooks (`install`), keyed on each route's
  RULE and method from `ROUTES`, so nothing is read out of a URL. The device
  is the one the request's headers PROVE (`model_protocol.verify`); a device
  that only names itself is "Unverified device", as in the rest of History.
- **the Mac window**, which writes its database directly through
  `calendar_ui.merged_db.MergedCalendar`; that facade calls `record` for the
  writes in its `_BY_HAND` table.

The engine's own writes come through neither door, so a command is never
listed twice. Each row keeps the item in plain words AS IT WAS (`what`), so a
deleted event keeps its name. Those are the person's own words: shown as plain
text, never acted on. Recording never fails the write it describes.
"""
from __future__ import annotations

import logging
import re
import time

logger = logging.getLogger(__name__)

KINDS = ("manual", "upload", "photo_search")
ACTIONS = ("created", "changed", "deleted", "completed", "reopened", "searched")
RECORD_TYPES = ("event", "todo", "photo")
#: a photo search keeps the WHOLE request (Photo Finder caps it at 300)
SEARCH_MAX = 320
WHAT_MAX = 200
_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_UNSAFE = re.compile(r"[\x00-\x1f\x7f‎‏‪-‮⁦-⁩]")

#: (method, route rule) -> (record type, action, where the row's id is).
#: "view:<arg>" is the route's own id argument; "json:<path>" is in its answer.
#: A series route's entry says which part of the series (`_scope_words`).
ROUTES = {
    ("POST", "/events"): ("event", "created", "json:id"),
    ("PATCH", "/events/<int:event_id>"): ("event", "changed", "view:event_id"),
    ("DELETE", "/events/<int:event_id>"): ("event", "deleted", "view:event_id"),
    ("PATCH", "/events/<int:event_id>/series"): ("event", "changed", "view:event_id"),
    ("DELETE", "/events/<int:event_id>/series"): ("event", "deleted", "view:event_id"),
    ("POST", "/events/<int:event_id>/todo"): ("todo", "created", "json:todo.id"),
    ("POST", "/todos"): ("todo", "created", "json:id"),
    ("PATCH", "/todos/<int:todo_id>"): ("todo", "changed", "view:todo_id"),
    ("PATCH", "/todos/<int:todo_id>/toggle"): ("todo", "completed", "view:todo_id"),
    ("DELETE", "/todos/<int:todo_id>"): ("todo", "deleted", "view:todo_id"),
    ("POST", "/todos/<int:todo_id>/event"): ("event", "created", "json:event.id"),
}
UPLOAD = ("POST", "/upload")


# -- words -----------------------------------------------------------------------

def plain(value) -> str:
    """One line of plain text: no control or bidi characters, single spaces."""
    return " ".join(_UNSAFE.sub(" ", str(value or "")).split())


def describe(record_type: str, row: dict | None) -> str:
    """The item as a person would name it: "Dentist, 2026-12-01 15:00"."""
    if not isinstance(row, dict):
        return ""
    title = plain(row.get("title")) or "(no title)"
    if record_type == "event":
        when = " ".join(p for p in (plain(row.get("date")), plain(row.get("start_time"))) if p)
        text = f"{title}, {when}" if when else title
    else:
        due = plain(row.get("due_date"))
        text = f"{title} (due {due})" if due else title
    return text[:WHAT_MAX]


def _scope_words(scope: str | None, frm, to) -> str:
    """Which part of a series an edit or delete reached (DEVQA Q98)."""
    scope = (scope or "all").strip()
    if scope == "all":
        return " (the whole series)"
    if scope == "this":
        return " (just this one)"
    if scope == "future":
        return " (this one and the ones after it)"
    if scope == "range":
        span = " to ".join(p for p in (plain(frm), plain(to)) if p)
        return f" (from {span})" if span else ""
    return ""


# -- the store -----------------------------------------------------------------------

_pruned: dict[str, float] = {}


def keep_days() -> int:
    try:
        from assistant.config import load_config
        return int(load_config().history.keep_days)
    except Exception:            # noqa: BLE001 — no config is the default, not an error
        return 365


def record(db, *, kind: str, action: str, record_type: str, row: dict | None = None,
           record_id: int | None = None, what: str | None = None, source: str = "",
           device: str = "", machine: str = "") -> None:
    """One History row in `db` (the file the item lives in). Never raises."""
    try:
        if kind not in KINDS or action not in ACTIONS or record_type not in RECORD_TYPES:
            raise ValueError(f"not a History row: {kind}/{action}/{record_type}")
        text = plain(what) if what is not None else describe(record_type, row)
        rid = record_id if record_id is not None else (row or {}).get("id")
        rid = int(rid) if isinstance(rid, int) or str(rid or "").isdigit() else None
        db.add_activity(kind=kind, action=action, record_type=record_type, what=text[:WHAT_MAX],
                        event_id=rid if record_type == "event" else None,
                        todo_id=rid if record_type == "todo" else None,
                        source=plain(source)[:16], device=plain(device)[:96],
                        machine=plain(machine)[:64])
        _prune(db)
    except Exception:            # noqa: BLE001 — History never fails the write it describes
        logger.warning("History: could not record a %s %s", record_type, action, exc_info=True)


def record_photo_search(db, *, text: str, found: int, source: str = "", device: str = "",
                        machine: str = "") -> None:
    """One "Photo search" row (Gil, 2026-12-02: "Can show but doesn't get
    uploaded to GitHub or anything"): the request as typed and how many photos
    it found, in the person's own calendar file, so it syncs between their own
    devices like the rest of History and goes nowhere else. Stored as
    "<found> <text>" in `what`. Never raises."""
    try:
        n = max(0, int(found))
        db.add_activity(kind="photo_search", action="searched", record_type="photo",
                        what=f"{n} {plain(text)[:SEARCH_MAX]}", source=plain(source)[:16],
                        device=plain(device)[:96], machine=plain(machine)[:64])
        _prune(db)
    except Exception:            # noqa: BLE001 — History never fails the search it describes
        logger.warning("History: could not record a photo search", exc_info=True)


def photo_search_parts(what: str) -> tuple[int, str]:
    """(found, text) back out of a photo search row's `what`."""
    head, _, text = (what or "").partition(" ")
    return (int(head) if head.isdigit() else 0), text


def _prune(db) -> None:
    """At most once a day per file: drop what is older than `keep_days`."""
    now = time.time()
    path = str(getattr(db, "path", ""))
    if now - _pruned.get(path, 0) < 86400:
        return
    _pruned[path] = now
    db.prune_activity(now - keep_days() * 86400)


# -- who did it -------------------------------------------------------------------

def this_machine() -> str:
    try:
        from assistant.pairing.addresses import server_name
        return plain(server_name())[:64]
    except Exception:            # noqa: BLE001 — a name is a nicety
        return ""


def request_device() -> tuple[str, str, str]:
    """(source, device stream, machine) for this request: the device its
    headers PROVE, isolated when they do not; this computer for a loopback
    call that names no device (its own window); else nothing."""
    from flask import request

    from assistant import model_protocol as mp
    dev = re.sub(r"[^A-Za-z0-9_.:-]", "", request.headers.get("X-Device-Id") or "")[:64]
    if dev:
        entry = mp.devices().get(dev)
        if not isinstance(entry, dict):
            # Enrolled with another server (the hub, while this is its
            # backup), never here: say what kind of device, never its name.
            return "ios", "", ""
        src = str(entry.get("source") or "ios")
        ok = mp.verify(src, dev, request.headers.get("X-Device-Token") or "")
        return src, mp.stream_key(src, dev, trusted=ok), ""
    if (request.remote_addr or "") in _LOOPBACK:
        return "mac", "", this_machine()
    return "", "", ""


# -- the row a request is about ------------------------------------------------------

def _read(record_type: str, any_id):
    """(db, row id, row) for the id a route takes or answers with — as the
    viewer knows it, so a shared calendar's row is read in its owner's file.
    None when it cannot be read; the route itself decides permission."""
    from assistant import users
    from assistant.db import get_db
    from assistant.users import sharing
    try:
        any_id = int(any_id)
    except (TypeError, ValueError):
        return None
    get = "get_event" if record_type == "event" else "get_todo"
    if not sharing.active():
        db = get_db()
        return db, any_id, getattr(db, get)(any_id)
    owner, rid = sharing.decode(any_id)
    viewer = users.current()
    owner = owner or viewer
    if not sharing.can_view(viewer, owner):
        return None
    with users.bind(owner):
        db = get_db()
        return db, rid, getattr(db, get)(rid)


def _dig(body, path: str):
    for key in path.split("."):
        if not isinstance(body, dict):
            return None
        body = body.get(key)
    return body


# -- the API's hooks ------------------------------------------------------------------

def _spec():
    from flask import request
    rule = request.url_rule.rule if request.url_rule is not None else ""
    return ROUTES.get((request.method, rule)), (request.method, rule)


def before():
    """Before a change or a delete: what the item is NOW, and which part of a
    series the request names (the route pops those from its body)."""
    from flask import g, request
    spec, key = _spec()
    if spec is None:
        return
    record_type, action, where = spec
    try:
        if where.startswith("view:"):
            g.activity_before = _read(record_type, (request.view_args or {}).get(where[5:]))
        if key[1].endswith("/series"):
            src = request.args if request.method == "DELETE" else (request.get_json(silent=True) or {})
            g.activity_scope = (src.get("scope"), src.get("from"), src.get("to"))
    except Exception:            # noqa: BLE001 — History never stands in a write's way
        logger.debug("History: no snapshot for %s %s", *key, exc_info=True)


def after(response):
    try:
        _after(response)
    except Exception:            # noqa: BLE001 — History never fails the write it describes
        logger.warning("History: could not record a request", exc_info=True)
    return response


def _after(response) -> None:
    from flask import g, request
    if not 200 <= response.status_code < 300:
        return
    spec, key = _spec()
    if spec is None and key != UPLOAD:
        return
    body = response.get_json(silent=True) if response.is_json else None
    source, device, machine = request_device()
    who = {"source": source, "device": device, "machine": machine}
    if key == UPLOAD:
        for item in (body or {}).get("results") or []:
            if isinstance(item, dict) and item.get("status") == "created" \
                    and item.get("kind") in RECORD_TYPES:
                found = _read(item["kind"], item.get("id"))
                if found and found[2]:
                    record(found[0], kind="upload", action="created", record_type=item["kind"],
                           row=found[2], record_id=found[1], **who)
        return
    record_type, action, where = spec
    if isinstance(body, dict) and body.get("duplicate"):
        return                   # the same create sent again (an offline resend): nothing new
    if where.startswith("json:"):
        found = _read(record_type, _dig(body, where[5:]))
        if found and found[2]:
            record(found[0], kind="manual", action=action, record_type=record_type,
                   row=found[2], record_id=found[1], **who)
        return
    before_ = g.get("activity_before")
    if not before_:
        return
    db, rid, was = before_
    if action == "completed":
        action = "reopened" if (was or {}).get("completed") else "completed"
    if action == "deleted":
        now = was                # gone now: say what it was
    else:
        again = _read(record_type, (request.view_args or {}).get(where[5:]))
        now = (again[2] if again else None) or was
    if not now:
        return
    words = describe(record_type, now)
    if key[1].endswith("/series"):
        words += _scope_words(*(g.get("activity_scope") or (None, None, None)))
    record(db, kind="manual", action=action, record_type=record_type, row=now,
           record_id=rid, what=words, **who)


def install(blueprint) -> None:
    """Hook every request of the app, from the Account feature's blueprint.
    They run after `users.routes.bind_request_user`, so the request is bound
    to its person first (registered earlier in `create_app`)."""
    blueprint.before_app_request(before)
    blueprint.after_app_request(after)
