"""Saved plans — HTTP only (local plan T17). No parsing, no execution of
anything a plan says: a plan is validated data, and applying it creates
ordinary events through the store.

    GET    /plans                          every saved plan
    POST   /plans                          save one (its JSON; also how a plan is imported)
    GET    /plans/<id>                     one plan, as JSON (export)
    PUT    /plans/<id>                     replace it (the editor)
    DELETE /plans/<id>                     delete it (applied events stay)
    POST   /plans/<id>/preview             {start: YYYY-MM-DD, repeat?: 1-52} -> what it would create
    POST   /plans/<id>/apply               the same body -> creates the events
    POST   /plans/capture                  {span?, anchor?, span_days?, date?, name?, kind?}
                                           -> a DRAFT plan of the events in that cycle (unsaved)
    GET    /plans/applications             what has been applied, newest first
    DELETE /plans/applications/<aid>       take a whole application back off
"""
from __future__ import annotations

import datetime

from flask import jsonify, request
from pydantic import ValidationError

from assistant.db import get_db
from assistant.plans import apply as plan_apply
from assistant.plans import capture as plan_capture
from assistant.plans.model import SavedPlan

MAX_REPEAT = 52


def _err(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


def _why(e: ValidationError) -> str:
    """The first problem, in our own words (never the value that was sent)."""
    first = e.errors()[0]
    where = ".".join(str(x) for x in first.get("loc", ()) if not isinstance(x, int))
    msg = str(first.get("msg", "not a valid plan")).removeprefix("Value error, ")
    return f"{where}: {msg}" if where else msg


def _body() -> dict:
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else {}


def _when():
    b = _body()
    try:
        start = datetime.date.fromisoformat(str(b.get("start") or ""))
    except ValueError:
        return None, None, "start must be a date, YYYY-MM-DD"
    try:
        repeat = int(b["repeat"]) if b.get("repeat") is not None else None
    except (TypeError, ValueError):
        return None, None, "repeat must be a whole number"
    if repeat is not None and not 1 <= repeat <= MAX_REPEAT:
        return None, None, f"repeat is 1 to {MAX_REPEAT}"
    return start, repeat, ""


def register(app) -> None:
    @app.get("/plans")
    def plans_list():
        return jsonify({"plans": get_db().plans()})

    @app.post("/plans")
    def plans_create():
        try:
            plan = SavedPlan.model_validate({**_body(), "id": None})
        except ValidationError as e:
            return _err(_why(e))
        return jsonify(get_db().save_plan(plan)), 201

    @app.post("/plans/capture")
    def plans_capture():
        b = _body()
        try:
            around = (datetime.date.fromisoformat(str(b["date"])) if b.get("date")
                      else datetime.date.today())
        except ValueError:
            return _err("date must be a date, YYYY-MM-DD")
        try:
            span_days = int(b["span_days"]) if b.get("span_days") is not None else None
        except (TypeError, ValueError):
            return _err("span_days must be a whole number")
        try:
            got = plan_capture.from_calendar(
                get_db(), span=str(b.get("span") or "week"), anchor=b.get("anchor"),
                around=around, span_days=span_days, name=str(b.get("name") or ""),
                kind=str(b.get("kind") or ""))
        except ValidationError as e:
            return _err(_why(e))
        return jsonify(got)

    @app.get("/plans/applications")
    def plans_applications():
        return jsonify({"applications": get_db().plan_applications()})

    @app.delete("/plans/applications/<aid>")
    def plans_unapply(aid: str):
        db = get_db()
        if not any(a["id"] == aid for a in db.plan_applications()):
            return _err("no such application", 404)
        return jsonify({"removed_events": plan_apply.remove(db, aid)})

    @app.get("/plans/<pid>")
    def plans_get(pid: str):
        db = get_db()
        got = db.plan(pid)
        if not got:
            return _err("no such plan", 404)
        # The editor shows "also change the current week/month" only when set.
        return jsonify({**got, "current_use": plan_apply.current_use(db, got)})

    @app.put("/plans/<pid>")
    def plans_put(pid: str):
        db = get_db()
        if db.plan(pid) is None:
            return _err("no such plan", 404)
        body = _body()
        also_current = bool(body.pop("also_current", False))
        body.pop("current_use", None)
        try:
            plan = SavedPlan.model_validate({**body, "id": pid})
        except ValidationError as e:
            return _err(_why(e))
        saved = db.save_plan(plan)
        # An edit changes FUTURE uses; the current period only when asked
        # (Gil, 2026-12-01).
        redone = plan_apply.redo_current(db, saved) if also_current else 0
        return jsonify({**saved, "current_redone": redone})

    @app.delete("/plans/<pid>")
    def plans_delete(pid: str):
        return jsonify({"ok": True}) if get_db().delete_plan(pid) else _err("no such plan", 404)

    @app.post("/plans/<pid>/preview")
    def plans_preview(pid: str):
        db = get_db()
        plan = db.plan(pid)
        if plan is None:
            return _err("no such plan", 404)
        start, repeat, why = _when()
        if why:
            return _err(why)
        return jsonify(plan_apply.preview(db, plan, start, repeat or plan.get("repeat") or 1))

    @app.post("/plans/<pid>/apply")
    def plans_apply(pid: str):
        db = get_db()
        plan = db.plan(pid)
        if plan is None:
            return _err("no such plan", 404)
        start, repeat, why = _when()
        if why:
            return _err(why)
        return jsonify(plan_apply.apply(db, plan, start, repeat or plan.get("repeat") or 1)), 201
