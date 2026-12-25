"""Timer's HTTP surface: `/timers*`, `/timer_sessions*`, `/counters*`, `/counter_presses*`.

A Flask blueprint rather than lines in `server.py`, per
`assistant/features/CONVENTION.md`: a surface owns a folder, declares itself
once to a registry, ships its own routes, and the generic layer never learns
its name.

| route | what |
|---|---|
| `GET/POST /timers` `PATCH/DELETE /timers/<id>` | the projects being tracked |
| `POST /timers/<id>/start` `POST /timers/<id>/stop` | the clock |
| `GET/POST /timers/<id>/sessions` | history, and logging time after the fact |
| `PATCH/DELETE /timer_sessions/<id>` | fix or drop one session |
| `GET/POST /counters` `PATCH/DELETE /counters/<id>` | the tally counters |
| `POST /counters/<id>/press` `GET /counters/<id>/presses` | count, and the log |
| `DELETE /counter_presses/<id>` | undo one press |
| `POST /counters/<id>/cashout` `GET /counters/<id>/payouts` | bank a cycle; its history |

No `url_prefix`: every path above is already absolute, and a prefix would move
all of them.

`_timer_out` and `_counter_out` are imported by `features/calendar/routes.py`
for `/sync/bootstrap`, which serves the same shapes rather than deriving a
second set.
"""

from __future__ import annotations

import datetime

from flask import Blueprint, jsonify, request

from assistant.db import DIRECTIONS, counter_press_amount, local_day, open_presses
from assistant.features.idempotency import idempotent_create

blueprint = Blueprint("timer", __name__)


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
# Timers & counters (shared with the Mac Timer tab; same DB tables)
# ------------------------------------------------------------------

def _dt(iso: str) -> datetime.datetime:
    try:
        # "…Z" is what an iOS ISO8601DateFormatter writes for GMT, and
        # `fromisoformat` only learned to read it in 3.11. Unhandled it lands in
        # the except below, which quietly answers "now" — a wrong session length
        # that looks like a right one.
        d = datetime.datetime.fromisoformat(iso.strip().replace("Z", "+00:00"))
    except Exception:
        return datetime.datetime.now().astimezone()
    return d if d.tzinfo else d.astimezone()


def _secs(start: str, end: str | None) -> float:
    e = _dt(end) if end else datetime.datetime.now().astimezone()
    return max(0.0, (e - _dt(start)).total_seconds())


def _session_out(sess: dict) -> dict:
    out = dict(sess)
    out["seconds"] = round(_secs(sess["start_time"], sess.get("end_time")), 1)
    out["running"] = sess.get("end_time") in (None, "")
    # The same instants as unambiguous numbers, beside the strings.
    #
    # `start_time` is what `datetime.now().astimezone().isoformat()` wrote,
    # which is six fractional digits — and iOS's ISO8601DateFormatter parses
    # exactly three, so the phone read nil for every running session the Mac
    # had started and its live counter sat at 00:00 while the Mac counted
    # up. The phone's parser is fixed, but a clock is the wrong place to
    # depend on a string format at all: a client that reads these needs no
    # parser, no timezone rule and no fractional-digit opinion.
    out["start_epoch"] = _dt(sess["start_time"]).timestamp()
    out["end_epoch"] = (_dt(sess["end_time"]).timestamp()
                        if sess.get("end_time") else None)
    return out


def _enforce_max(db, timer: dict, running: dict | None) -> dict | None:
    """Mirror the Mac's auto-stop: a running session past max_session_minutes is closed at the limit."""
    limit = int(timer.get("max_session_minutes") or 0)
    if running and limit > 0:
        cutoff = _dt(running["start_time"]) + datetime.timedelta(minutes=limit)
        if datetime.datetime.now().astimezone() >= cutoff:
            db.stop_timer_session(running["id"], cutoff.isoformat())
            return None
    return running


def _timer_out(db, t: dict) -> dict:
    sessions = db.get_timer_sessions(t["id"])
    running = _enforce_max(db, t, next((x for x in sessions if not x.get("end_time")), None))
    today = datetime.date.today().isoformat()
    total = sum(_secs(x["start_time"], x.get("end_time")) for x in sessions)
    today_s = sum(_secs(x["start_time"], x.get("end_time")) for x in sessions if x["start_time"][:10] == today)
    out = dict(t)
    out["running"] = _session_out(running) if running else None
    out["total_seconds"] = round(total, 1)
    out["today_seconds"] = round(today_s, 1)
    out["session_count"] = len(sessions)
    out["earnings"] = round(total / 3600 * float(t.get("hourly_rate") or 0), 2)
    return out


@blueprint.get("/timers")
def timers_list():
    db = get_db()
    inc = request.args.get("archived") == "1"
    return jsonify({"timers": [_timer_out(db, t) for t in db.get_timers(include_archived=inc)]})


def _refuse_direction(b: dict):
    """A 400 for a `direction` that is not one of DIRECTIONS, else None."""
    if "direction" in b and b["direction"] not in DIRECTIONS:
        return jsonify({"error": f"direction must be one of {', '.join(DIRECTIONS)}", "code": 400}), 400
    return None


@blueprint.post("/timers")
def timers_create():
    b = request.get_json(silent=True) or {}
    if refused := _refuse_direction(b):
        return refused
    db = get_db()
    # Idempotent on `client_token` — the phone queues this while the Mac is
    # away and replays it, so a reply lost after the row was written would
    # otherwise land a second timer. The full object is still returned either
    # way; only the status distinguishes a fresh row from one already there.
    body, status = idempotent_create("timers", b, lambda: db.create_timer(
        title=str(b.get("title") or "Untitled Timer"), hourly_rate=float(b.get("hourly_rate") or 0),
        color=str(b.get("color") or "#1a6fc4"), timer_type=str(b.get("timer_type") or "work"),
        currency=str(b.get("currency") or "ILS"), max_session_minutes=int(b.get("max_session_minutes") or 0),
        direction=str(b.get("direction") or "owed_to_me")), db=db)
    t = next(x for x in db.get_timers(include_archived=True) if x["id"] == body["id"])
    out = _timer_out(db, t)
    if body.get("duplicate"):
        out["duplicate"] = True
    return jsonify(out), status


@blueprint.patch("/timers/<int:tid>")
def timers_update(tid: int):
    b = request.get_json(silent=True) or {}
    if refused := _refuse_direction(b):
        return refused
    db = get_db()
    db.update_timer(tid, **{k: v for k, v in b.items()})
    t = next((x for x in db.get_timers(include_archived=True) if x["id"] == tid), None)
    if not t:
        return jsonify({"error": "Not found", "code": 404}), 404
    return jsonify(_timer_out(db, t))


@blueprint.delete("/timers/<int:tid>")
def timers_delete(tid: int):
    get_db().delete_timer(tid)
    return jsonify({"ok": True})


@blueprint.post("/timers/<int:tid>/start")
def timers_start(tid: int):
    """Start the clock. `start_time` optional — WHEN it started, if not now.

    The phone sends it on every start, because a write it could not deliver is
    replayed when the Mac comes back: "start this timer", read against the Mac's
    own clock an hour later, banks an hour of work that never happened. The db
    layer always accepted an explicit instant; only this route never passed one
    through, which is what made the write unqueueable.
    """
    b = request.get_json(silent=True) or {}
    db = get_db()
    run = db.get_running_session(tid)
    if run:
        return jsonify(_session_out(run))
    sid = db.create_timer_session(tid, title=str(b.get("title") or ""),
                                  start_time=str(b.get("start_time") or "").strip() or None)
    return jsonify(_session_out(next(x for x in db.get_timer_sessions(tid) if x["id"] == sid))), 201


@blueprint.post("/timers/<int:tid>/stop")
def timers_stop(tid: int):
    """Stop the clock. `end_time` optional — WHEN it stopped, if not now.

    Same reason as `/start`: a stop that sat in the phone's queue would
    otherwise keep billing the hours it spent waiting there.
    """
    b = request.get_json(silent=True) or {}
    db = get_db()
    run = db.get_running_session(tid)
    if not run:
        return jsonify({"error": "Not running", "code": 409}), 409
    end = str(b.get("end_time") or "").strip()
    # Never before the session began: a clock the phone set wrong, or an end
    # replayed against a session the Mac had already restarted, would otherwise
    # store a negative duration.
    if end and _dt(end) < _dt(run["start_time"]):
        end = ""
    db.stop_timer_session(run["id"], end or None)
    return jsonify(_session_out(next(x for x in db.get_timer_sessions(tid) if x["id"] == run["id"])))


@blueprint.get("/timers/<int:tid>/sessions")
def timers_sessions(tid: int):
    return jsonify({"sessions": [_session_out(x) for x in reversed(get_db().get_timer_sessions(tid))]})


@blueprint.post("/timers/<int:tid>/sessions")
def timers_session_create(tid: int):
    """Log a session that already happened ("I forgot to start the timer").

    The Mac's Timer tab has had this as "Log past time…" since the feature
    landed; this is the same thing for the phone. `start_time` is required,
    `end_time` optional (omit it to create a session that is still running).
    """
    b = request.get_json(silent=True) or {}
    start = str(b.get("start_time") or "").strip()
    if not start:
        return jsonify({"error": "start_time is required", "code": 400}), 400
    db = get_db()
    sid = db.create_timer_session(tid, title=str(b.get("title") or ""), start_time=start)
    end = str(b.get("end_time") or "").strip()
    if end:
        db.update_timer_session(sid, end_time=end)
    if b.get("notes"):
        db.update_timer_session(sid, notes=str(b["notes"])[:2000])
    session = next((x for x in db.get_timer_sessions(tid) if x["id"] == sid), None)
    if session is None:
        return jsonify({"error": "Not found", "code": 404}), 404
    return jsonify(_session_out(session)), 201


def _instant_or_none(v) -> str | None:
    """An ISO instant as sent, or None when it is not one (never stored as typed)."""
    try:
        return datetime.datetime.fromisoformat(str(v)).isoformat() if v else None
    except ValueError:
        return None


@blueprint.patch("/timer_sessions/<int:sid>")
def timer_session_update(sid: int):
    b = request.get_json(silent=True) or {}
    b = b if isinstance(b, dict) else {}
    fields: dict = {}
    for key in ("start_time", "end_time"):
        if key in b:
            fields[key] = _instant_or_none(b[key])
            if fields[key] is None:
                return jsonify({"error": "A time is an ISO date and time.", "code": 400}), 400
    for key in ("title", "notes"):
        if key in b:
            fields[key] = str(b[key] or "")[:2000]
    get_db().update_timer_session(sid, **fields)
    return jsonify({"ok": True})


@blueprint.post("/timer_sessions/<int:sid>/split")
def timer_session_split(sid: int):
    """Cut one session in two at its middle (the Mac's Split)."""
    try:
        new = get_db().split_timer_session(sid)
    except ValueError:
        return jsonify({"error": "Not found", "code": 404}), 404
    return jsonify({"id": new})


@blueprint.delete("/timer_sessions/<int:sid>")
def timer_session_delete(sid: int):
    get_db().delete_timer_session(sid)
    return jsonify({"ok": True})


def _counter_out(db, c: dict) -> dict:
    presses = db.get_counter_presses(c["id"])
    cycle = db.get_counter_cycle_start(c["id"])
    in_cycle = open_presses(presses)
    today = datetime.date.today().isoformat()
    out = dict(c)
    out["count"] = sum(int(p["delta"]) for p in in_cycle)
    out["total_count"] = sum(int(p["delta"]) for p in presses)
    out["today_count"] = sum(int(p["delta"]) for p in presses if local_day(p["pressed_at"]) == today)
    out["cycle_started_at"] = cycle
    price = float(c.get("price_per_unit") or 0)
    out["payout"] = round(sum(counter_press_amount(p, price) for p in in_cycle), 2)
    # every cash-out made, all time: what "Payout" (owed since the last one) never showed
    out["paid_out"] = round(sum(float(x.get("amount") or 0) for x in db.get_counter_payouts(c["id"])), 2)
    return out


@blueprint.get("/counters")
def counters_list():
    db = get_db()
    inc = request.args.get("archived") == "1"
    return jsonify({"counters": [_counter_out(db, c) for c in db.get_counters(include_archived=inc)]})


@blueprint.post("/counters")
def counters_create():
    b = request.get_json(silent=True) or {}
    if refused := _refuse_direction(b):
        return refused
    db = get_db()
    body, status = idempotent_create("counters", b, lambda: db.create_counter(
        title=str(b.get("title") or "Untitled Counter"), price_per_unit=float(b.get("price_per_unit") or 0),
        currency=str(b.get("currency") or "ILS"), color=str(b.get("color") or "#1a6fc4"),
        direction=str(b.get("direction") or "owed_to_me")), db=db)
    out = _counter_out(db, next(x for x in db.get_counters(include_archived=True) if x["id"] == body["id"]))
    if body.get("duplicate"):
        out["duplicate"] = True
    return jsonify(out), status


@blueprint.patch("/counters/<int:cid>")
def counters_update(cid: int):
    b = request.get_json(silent=True) or {}
    if refused := _refuse_direction(b):
        return refused
    db = get_db()
    db.update_counter(cid, **b)
    c = next((x for x in db.get_counters(include_archived=True) if x["id"] == cid), None)
    if not c:
        return jsonify({"error": "Not found", "code": 404}), 404
    return jsonify(_counter_out(db, c))


@blueprint.delete("/counters/<int:cid>")
def counters_delete(cid: int):
    get_db().delete_counter(cid)
    return jsonify({"ok": True})


NOTHING_TO_TAKE_OFF = ("Nothing pressed today to take off. To take off a press from an earlier day, "
                       "open Every press under More.")


@blueprint.post("/counters/<int:cid>/press")
def counters_press(cid: int):
    """One tap. `pressed_at` optional — WHEN it was tapped, if not now;
    `amount` optional — what this one press is worth, if not the counter's price.

    `today_count` buckets presses by this timestamp, so a tap made before
    midnight and replayed from the phone's offline queue after it would land on
    the wrong day without one.
    """
    b = request.get_json(silent=True) or {}
    db = get_db()
    if not any(x["id"] == cid for x in db.get_counters(include_archived=True)):
        return jsonify({"error": "Not found", "code": 404}), 404
    amount = b.get("amount")
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float))):
        return jsonify({"error": "amount is a number", "code": 400}), 400
    # no delta means one tap; a delta of 0 used to read as 1 (`0 or 1`), and
    # anything not a whole number raised a 500
    delta = b.get("delta", 1)
    if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
        return jsonify({"error": "delta is a whole number, not 0", "code": 400}), 400
    pressed_at = None
    if str(b.get("pressed_at") or "").strip():
        pressed_at = _instant_or_none(str(b["pressed_at"]).strip())
        if pressed_at is None:
            return jsonify({"error": "pressed_at is an ISO date and time", "code": 400}), 400
    if delta < 0:
        # a day's count never goes below zero; an earlier day's press is taken off in Every press
        # (Gil, 2026-12-22: "shouldn't let me go to negative clicks on today")
        day = local_day(pressed_at) if pressed_at else datetime.date.today().isoformat()
        that_day = sum(int(p["delta"]) for p in db.get_counter_presses(cid) if local_day(p["pressed_at"]) == day)
        if that_day + delta < 0:
            return jsonify({"error": NOTHING_TO_TAKE_OFF, "code": 409}), 409
    db.create_counter_press(cid, delta=delta, label=str(b.get("label") or ""),
                            pressed_at=pressed_at,
                            amount=abs(float(amount)) if amount is not None else None)
    return jsonify(_counter_out(db, next(x for x in db.get_counters(include_archived=True) if x["id"] == cid)))


@blueprint.get("/counters/<int:cid>/presses")
def counters_presses(cid: int):
    """Every press, newest first; or `?group=day|week|month` for one row per
    day / week / month: its dates, how many presses, their net total and worth."""
    db = get_db()
    presses = db.get_counter_presses(cid)
    by = (request.args.get("group") or "").strip().lower()
    if not by:
        return jsonify({"presses": list(reversed(presses))})
    from assistant.features.timer import press_groups
    if by not in press_groups.GROUPS:
        return jsonify({"error": "group is day, week or month", "code": 400}), 400
    counter = next((c for c in db.get_counters(include_archived=True) if c["id"] == cid), None)
    price = float((counter or {}).get("price_per_unit") or 0)
    try:
        from assistant.config import load_config
        week_starts = load_config().ui.week_starts
    except Exception:            # noqa: BLE001 — no config: the default week
        week_starts = "sunday"
    from assistant.db import counter_press_amount
    return jsonify({"group": by, "groups": press_groups.group(
        presses, by, week_starts, amount_of=lambda p: counter_press_amount(p, price))})


@blueprint.patch("/counter_presses/<int:pid>")
def counter_press_update(pid: int):
    """Change one press: when, how many (a whole number), its note."""
    b = request.get_json(silent=True) or {}
    b = b if isinstance(b, dict) else {}
    fields: dict = {}
    if "pressed_at" in b:
        fields["pressed_at"] = _instant_or_none(b["pressed_at"])
        if fields["pressed_at"] is None:
            return jsonify({"error": "When is an ISO date and time.", "code": 400}), 400
    if "delta" in b:
        if isinstance(b["delta"], bool) or not isinstance(b["delta"], int):
            return jsonify({"error": "Count is a whole number.", "code": 400}), 400
        fields["delta"] = b["delta"]
    if "label" in b:
        fields["label"] = str(b["label"] or "")[:200]
    get_db().update_counter_press(pid, **fields)
    return jsonify({"ok": True})


@blueprint.delete("/counter_presses/<int:pid>")
def counter_press_delete(pid: int):
    get_db().delete_counter_press(pid)
    return jsonify({"ok": True})


@blueprint.post("/counters/<int:cid>/cashout")
def counters_cashout(cid: int):
    b = request.get_json(silent=True) or {}
    db = get_db()
    c = next((x for x in db.get_counters(include_archived=True) if x["id"] == cid), None)
    if not c:
        return jsonify({"error": "Not found", "code": 404}), 404
    # `cashed_at` optional, for the same reason as `pressed_at`: a cash-out the
    # phone queued names the moment it was asked for, and pays the presses
    # owed up to then. Anything stamped later stays owed, on top of the new
    # cycle. Nothing owed means nothing written, so a second tap, or a replay
    # whose first reply was lost, is harmless: 200 instead of 201.
    now = datetime.datetime.now().astimezone().isoformat()
    if str(b.get("cashed_at") or "").strip():
        # a stamp that is not one was stored as typed ("soon") and, compared
        # as text, paid every press and became the next cycle's start
        now = _instant_or_none(str(b["cashed_at"]).strip())
        if now is None:
            return jsonify({"error": "cashed_at is an ISO date and time", "code": 400}), 400
    amount = b.get("amount")
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount < 0):
        return jsonify({"error": "amount is a number, zero or more", "code": 400}), 400
    paid = db.cash_out_counter(cid, now, amount=float(amount) if amount is not None else None,
                               note=str(b.get("note") or ""))
    out = _counter_out(db, c)
    if paid is None:
        out["nothing_owed"] = True
        return jsonify(out), 200
    return jsonify(out), 201


@blueprint.post("/counters/<int:cid>/reset")
def counters_reset(cid: int):
    """Reset the open cycle: the presses not yet paid are discarded, no payout
    logged (a data-entry correction; Cash out is the way that keeps a record).

    Presses a cash-out paid stay, with the cash-out: reset used to discard
    every press ever made, so "Paid out" kept its total while the presses
    behind it were gone (Gil, 2026-12-17: the open cycle, history kept)."""
    db = get_db()
    if not any(x["id"] == cid for x in db.get_counters(include_archived=True)):
        return jsonify({"error": "Not found", "code": 404}), 404
    presses = open_presses(db.get_counter_presses(cid))
    for p in presses:
        db.delete_counter_press(p["id"])
    return jsonify({"discarded": len(presses)})


@blueprint.patch("/counter_payouts/<int:pid>")
def counter_payout_update(pid: int):
    """Change one payout: when it was paid, how much, its note."""
    b = request.get_json(silent=True) or {}
    b = b if isinstance(b, dict) else {}
    fields: dict = {}
    if "payout_at" in b:
        fields["payout_at"] = _instant_or_none(b["payout_at"])
        if fields["payout_at"] is None:
            return jsonify({"error": "Paid is an ISO date and time.", "code": 400}), 400
    if "amount" in b:
        if isinstance(b["amount"], bool) or not isinstance(b["amount"], (int, float)) or b["amount"] < 0:
            return jsonify({"error": "Amount is a number, zero or more.", "code": 400}), 400
        fields["amount"] = float(b["amount"])
    if "note" in b:
        fields["note"] = str(b["note"] or "")[:200]
    get_db().update_counter_payout(pid, **fields)
    return jsonify({"ok": True})


@blueprint.delete("/counter_payouts/<int:pid>")
def counter_payout_delete(pid: int):
    get_db().delete_counter_payout(pid)
    return jsonify({"ok": True})


@blueprint.get("/counters/<int:cid>/payouts")
def counters_payouts(cid: int):
    return jsonify({"payouts": get_db().get_counter_payouts(cid)})
