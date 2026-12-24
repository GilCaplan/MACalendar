"""Workout as its described tab edits it (`playground/builtin/workout.json`):
a routine, or a logged workout, as ONE list of set rows a `list_editor` can
hold, and back again. Exercises are named, not numbered: a name nobody has
used yet becomes a new exercise in the catalogue when it is saved.

A routine is blocks of sets: a SINGLE block is one exercise's sets in a row;
a SUPERSET alternates two exercises round by round. As rows, a set says its
exercise, and a superset's rows are ticked "with the next": consecutive
ticked rows of two exercises are one superset, their rounds in order.
"""
from __future__ import annotations

import datetime
import uuid

#: what a set measures (the set row's `type`)
SET_TYPES = ("reps", "time", "distance")
MAX_ROWS = 200


def _num(v, cast=float):
    """A typed number, or None for blank; ValueError for anything else."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        n = cast(float(str(v).strip()))
    except (TypeError, ValueError):
        raise ValueError(f"{v!r} is not a number.") from None
    if n < 0:
        raise ValueError("A set's numbers are not negative.")
    return n


def _plain(n):
    return int(n) if isinstance(n, float) and n == int(n) else n


def _names(db) -> dict[str, str]:
    return {e["id"]: e["name"] for e in db.get_workout_exercises()}


def exercise_names(db) -> list[str]:
    return sorted({n for n in _names(db).values() if n}, key=str.lower)


# ---------------------------------------------------------------- routines
def routine_rows(db, template: dict) -> list[dict]:
    """A routine's blocks as set rows, in order."""
    names = _names(db)
    rows = []
    for b in template.get("blocks") or []:
        rest = b.get("rest_between_sets_override")
        if b.get("kind") == "superset":
            a, bb = b.get("sets_a") or [], b.get("sets_b") or []
            for i in range(max(len(a), len(bb))):
                for ex, sets in ((b.get("exercise_id_a"), a), (b.get("exercise_id_b"), bb)):
                    if i < len(sets):
                        rows.append(_set_row(names.get(ex, ""), sets[i], rest, True))
        else:
            for s in b.get("sets") or []:
                rows.append(_set_row(names.get(b.get("exercise_id"), ""), s, rest, False))
    return rows


def _set_row(name: str, s: dict, rest, superset: bool) -> dict:
    row = {"exercise": name, "type": s.get("type") or "reps"}
    for key, src in (("reps", "target_reps"), ("seconds", "target_seconds"), ("weight", "weight_kg"),
                     ("distance", "distance_m")):
        if s.get(src) is not None:
            row[key] = _plain(s[src])
    if rest is not None:
        row["rest"] = _plain(rest)
    row["superset"] = superset
    if s.get("note"):
        row["note"] = s["note"]
    return row


class _Catalogue:
    """Exercise names to ids, a new name added to the catalogue once."""

    def __init__(self, db):
        self.db = db
        self.ids = {n.lower(): eid for eid, n in _names(db).items() if n}

    def __call__(self, name) -> str:
        name = " ".join(str(name or "").split())[:80]
        if not name:
            raise ValueError("Every set names its exercise.")
        if name.lower() not in self.ids:
            eid = str(uuid.uuid4())
            self.db.create_workout_exercise(id=eid, name=name, created_at=datetime.datetime.now().isoformat())
            self.ids[name.lower()] = eid
        return self.ids[name.lower()]


def _target(row: dict) -> dict:
    kind = str(row.get("type") or "reps")
    if kind not in SET_TYPES:
        raise ValueError(f"A set is {', '.join(SET_TYPES)}.")
    return {"id": str(uuid.uuid4()), "type": kind, "target_reps": _num(row.get("reps"), int),
            "target_seconds": _num(row.get("seconds"), int), "weight_kg": _num(row.get("weight")),
            "distance_m": _num(row.get("distance")), "note": " ".join(str(row.get("note") or "").split())[:200]}


def _rows(rows, what: str) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > MAX_ROWS or not all(isinstance(r, dict) for r in rows):
        raise ValueError(f"{what}'s sets are a list of rows.")
    return rows


def blocks_from_rows(db, rows: list) -> list[dict]:
    """Set rows back into blocks: one exercise's rows in a row are a single
    block; ticked rows of two exercises in a row are a superset. Every row is
    checked before any new exercise is added to the catalogue."""
    rows = _rows(rows, "A routine")
    for r in rows:
        _target(r)
        if not " ".join(str(r.get("exercise") or "").split()):
            raise ValueError("Every set names its exercise.")
        _num(r.get("rest"), int)
    ex = _Catalogue(db)
    ids = [ex(r.get("exercise")) for r in rows]
    blocks: list[dict] = []
    i = 0
    while i < len(rows):
        rest = _num(rows[i].get("rest"), int)
        j = i + 1
        if rows[i].get("superset"):
            while j < len(rows) and rows[j].get("superset"):
                j += 1
            pair = list(dict.fromkeys(ids[i:j]))
            if len(pair) != 2:
                raise ValueError("A superset alternates exactly two exercises: tick only their rows.")
            blocks.append({"id": str(uuid.uuid4()), "kind": "superset", "exercise_id_a": pair[0],
                           "exercise_id_b": pair[1], "rest_between_sets_override": rest, "rest_after_round": rest,
                           "sets_a": [_target(rows[k]) for k in range(i, j) if ids[k] == pair[0]],
                           "sets_b": [_target(rows[k]) for k in range(i, j) if ids[k] == pair[1]]})
        else:
            while j < len(rows) and not rows[j].get("superset") and ids[j] == ids[i]:
                j += 1
            blocks.append({"id": str(uuid.uuid4()), "kind": "single", "exercise_id": ids[i],
                           "rest_between_sets_override": rest, "sets": [_target(rows[k]) for k in range(i, j)]})
        i = j
    return blocks


def routines(db) -> list[dict]:
    """Every routine whole (drafts after the saved ones), as the editor holds them."""
    names = exercise_names(db)
    out = []
    for t in db.get_workout_templates(include_drafts=True):
        draft = t.get("status") == "draft"
        out.append({"id": t["id"], "title": (t.get("name") or "Routine") + (" (draft)" if draft else ""),
                    "body": {"name": t.get("name") or "",
                             "default_rest_between_sets": t.get("default_rest_between_sets", 90),
                             "default_rest_between_exercises": t.get("default_rest_between_exercises", 120),
                             "sets": routine_rows(db, t)},
                    "options": {"exercise": names}, "draft": draft})
    out.sort(key=lambda x: x["draft"])
    return out


def save_routine(db, template_id: str | None, body: dict) -> str:
    """A routine from the editor: replaced whole, or made with a new id when
    `template_id` is None. Its status is kept (a draft stays a draft)."""
    name = " ".join(str(body.get("name") or "").split())[:80]
    if not name:
        raise ValueError("A routine needs a name.")
    old = None
    if template_id is not None:
        old = db.get_workout_template(template_id)
        if old is None:
            raise KeyError(template_id)
    template = {"name": name, "blocks": blocks_from_rows(db, body.get("sets") or []),
                "default_rest_between_sets": _num(body.get("default_rest_between_sets"), int) or 90,
                "default_rest_between_exercises": _num(body.get("default_rest_between_exercises"), int) or 120}
    if old is None:
        template["id"] = str(uuid.uuid4())
        db.create_workout_template(template)
        return template["id"]
    template["status"] = old.get("status", "saved")
    db.replace_workout_template(template_id, template)
    return template_id


# ---------------------------------------------------------------- logged workouts
def _when(v) -> str:
    return str(v or "")[:16].replace("T", " ")


def session_rows(db, session: dict) -> list[dict]:
    names = _names(db)
    rows = []
    for log in session.get("set_logs") or []:
        row = {"exercise": names.get(log.get("exercise_id"), ""), "type": log.get("type") or "reps"}
        for key, src in (("reps", "actual_reps"), ("seconds", "actual_seconds"), ("weight", "actual_weight_kg")):
            if log.get(src) is not None:
                row[key] = _plain(log[src])
        row["skipped"] = bool(log.get("skipped"))
        rows.append(row)
    return rows


def sessions(db, limit: int = 30) -> list[dict]:
    """The latest logged workouts whole, newest first, as the editor holds them."""
    names = {t["id"]: t.get("name") or "" for t in db.get_workout_templates(include_drafts=True)}
    ex = exercise_names(db)
    return [{"id": s["id"], "title": f"{_when(s.get('started_at'))} · {names.get(s.get('template_id')) or 'Workout'}",
             "body": {"started_at": _when(s.get("started_at")), "ended_at": _when(s.get("ended_at")),
                      "notes": s.get("notes") or "", "sets": session_rows(db, s)},
             "options": {"exercise": ex}} for s in db.get_workout_sessions(limit=limit)]


def _instant(v, what: str) -> str | None:
    v = str(v or "").strip()
    if not v:
        return None
    try:
        return datetime.datetime.fromisoformat(v.replace(" ", "T")).isoformat(timespec="minutes")
    except ValueError:
        raise ValueError(f"{what} is a date and time, like 2026-12-24 18:30.") from None


def save_session(db, session_id: str, body: dict) -> None:
    """A logged workout from the editor: its times, notes and every set, replaced."""
    old = db.get_workout_session(session_id)
    if old is None:
        raise KeyError(session_id)
    rows = _rows(body.get("sets") or [], "A workout")
    for r in rows:
        if str(r.get("type") or "reps") not in ("reps", "time"):
            raise ValueError("A logged set is reps or time.")
        for k in ("reps", "seconds"):
            _num(r.get(k), int)
        _num(r.get("weight"))
    start = _instant(body.get("started_at"), "Started") or old.get("started_at")
    end = _instant(body.get("ended_at"), "Ended")
    if end and start and end < start:
        raise ValueError("A workout ends after it starts.")
    ex = _Catalogue(db)
    logs, count = [], {}
    for r in rows:
        eid = ex(r.get("exercise"))
        logs.append({"id": str(uuid.uuid4()), "exercise_id": eid, "set_index": count.get(eid, 0),
                     "type": str(r.get("type") or "reps"),
                     "actual_reps": _num(r.get("reps"), int), "actual_seconds": _num(r.get("seconds"), int),
                     "actual_weight_kg": _num(r.get("weight")), "skipped": bool(r.get("skipped")),
                     "completed_at": end or start})
        count[eid] = count.get(eid, 0) + 1
    db.update_workout_session(session_id, started_at=start, ended_at=end,
                              notes=" ".join(str(body.get("notes") or "").split())[:1000], set_logs=logs)
