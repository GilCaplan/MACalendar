"""Custom tabs over HTTP (T9) — routes, request shapes, CRUD; no parsing and
nothing a description says is ever run: it is validated data.

    GET    /tabs                         every valid custom tab; `skipped` lists the rest, with why
    GET    /tabs/<name>                  one description
    PUT    /tabs/<name>                  save it (validated; the body's name must match)
    DELETE /tabs/<name>                  delete it and every record it kept
    GET    /tabs/<name>/view             the description AND what each block reads, in one answer
                                         (what a renderer draws, and what a phone caches offline);
                                         a built-in's shipped description too (`catalog.py`)
    GET    /tabs/<name>/rows             its records
    POST   /tabs/<name>/rows             add one (checked against the tab's fields)
    PATCH  /tabs/<name>/rows/<id>        change some of its values
    DELETE /tabs/<name>/rows/<id>        delete one

The `todo.*` actions a description may name use the existing /todos routes.
"""
from __future__ import annotations

import datetime

from flask import jsonify, request
from pydantic import ValidationError

from assistant.db import get_db
from assistant.playground.spec import Form, ListBlock, Stat, TabSpec, check_row


def _err(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


def _why(e: ValidationError) -> str:
    """The first problem in our own words, never the value that was sent."""
    first = e.errors()[0]
    where = ".".join(str(x) for x in first.get("loc", ()) if not isinstance(x, int))
    msg = str(first.get("msg", "not a valid tab")).removeprefix("Value error, ")
    return f"{where}: {msg}" if where else msg


def _body() -> dict:
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else {}


def _source(db, spec: TabSpec, source: str, limit: int) -> list[dict]:
    """What a block reads. Each source is code reviewed once; a description
    only names one."""
    if source == "rows":
        return db.tab_rows(spec.name, limit)
    if source == "todos":
        return [{"id": t["id"], "title": t["title"], "completed": bool(t.get("completed")),
                 "due_date": t.get("due_date") or ""}
                for t in db.get_todos(include_completed=False)[:limit]]
    if source == "events_today":
        return [{"id": e["id"], "title": e["title"], "start_time": e.get("start_time") or "",
                 "end_time": e.get("end_time") or ""}
                for e in db.get_events_for_day(datetime.date.today())[:limit]]
    if source == "counters":
        return [{"id": c["id"], "title": c.get("title") or ""} for c in db.get_counters()[:limit]]
    return []


def view(db, spec: TabSpec) -> dict:
    """The description, and per block what it reads: `items` for a list,
    `value` for a stat."""
    data = {}
    for i, b in enumerate(spec.blocks):
        key = b.id or str(i)
        if isinstance(b, ListBlock):
            data[key] = {"items": _source(db, spec, b.source, b.limit)}
        elif isinstance(b, Stat):
            items = _source(db, spec, b.source, 500)
            if b.measure == "count":
                value = len(items)
            else:
                value = sum(float((r.get("data") or {}).get(b.field) or 0) for r in items)
            data[key] = {"value": value}
        elif isinstance(b, Form):
            data[key] = {}
    return {"tab": spec.model_dump(), "data": data}


def register(app) -> None:
    @app.get("/tabs")
    def tabs_list():
        good, skipped = get_db().custom_tabs()
        return jsonify({"tabs": [s.model_dump() for s in good], "skipped": skipped})

    @app.get("/tabs/<name>")
    def tabs_get(name: str):
        spec = get_db().custom_tab(name)
        return jsonify(spec.model_dump()) if spec else _err("no such tab", 404)

    @app.put("/tabs/<name>")
    def tabs_put(name: str):
        body = _body()
        try:
            spec = TabSpec.model_validate(body)
        except ValidationError as e:
            return _err(_why(e))
        if spec.name != name:
            return _err("the description's name must match the address")
        get_db().save_custom_tab(spec)
        return jsonify(spec.model_dump())

    @app.delete("/tabs/<name>")
    def tabs_delete(name: str):
        return jsonify({"deleted": name}) if get_db().delete_custom_tab(name) else _err("no such tab", 404)

    @app.get("/tabs/<name>/view")
    def tabs_view(name: str):
        from assistant.playground import catalog
        db = get_db()
        spec = catalog.find(db, name)       # a built-in's shipped file, or the user's row
        return jsonify(view(db, spec)) if spec else _err("no such tab", 404)

    @app.get("/tabs/<name>/rows")
    def tabs_rows(name: str):
        db = get_db()
        if db.custom_tab(name) is None:
            return _err("no such tab", 404)
        return jsonify({"rows": db.tab_rows(name)})

    @app.post("/tabs/<name>/rows")
    def tabs_add_row(name: str):
        db = get_db()
        spec = db.custom_tab(name)
        if spec is None:
            return _err("no such tab", 404)
        try:
            data = check_row(spec, _body().get("data", {}))
        except ValueError as e:
            return _err(str(e))
        return jsonify(db.add_tab_row(name, data)), 201

    @app.patch("/tabs/<name>/rows/<row_id>")
    def tabs_update_row(name: str, row_id: str):
        db = get_db()
        spec = db.custom_tab(name)
        if spec is None:
            return _err("no such tab", 404)
        try:
            data = check_row(spec, _body().get("data", {}), partial=True)
        except ValueError as e:
            return _err(str(e))
        got = db.update_tab_row(name, row_id, data)
        return jsonify(got) if got else _err("no such record", 404)

    @app.delete("/tabs/<name>/rows/<row_id>")
    def tabs_delete_row(name: str, row_id: str):
        if not get_db().delete_tab_row(name, row_id):
            return _err("no such record", 404)
        return jsonify({"deleted": row_id})
