"""Custom tabs over HTTP (T9) — routes, request shapes, CRUD; no parsing and
nothing a description says is ever run: it is validated data.

    GET    /tabs                         every valid custom tab; `skipped` lists the rest, with why
    GET    /tabs/<name>                  one description
    PUT    /tabs/<name>                  save it (validated; the body's name must match)
    DELETE /tabs/<name>                  delete it and every record it kept
    POST   /tabs/preview                 a description NOT saved, with what each block would read:
                                         the editor's live preview (read only)
    GET    /tabs/<name>/view             the description AND what each block reads, in one answer
                                         (what a renderer draws, and what a phone caches offline);
                                         a built-in's shipped description too (`catalog.py`)
    POST   /tabs/<name>/blocks/<id>/query  a query_table re-read with the group-by and picks chosen
                                         on screen (fixed queries; only the block's own dimensions),
                                         or a period_grid read for another month ({period: YYYY-MM}),
                                         or a pick_queue's next batch, or a card's detail list
                                         ({item, detail}), or a session_totals read for another
                                         period and timers ({period, timers: [ids]})
    GET    /tabs/<name>/rows             its records (?set=<record set> for another of its sets;
                                         the same on the three below)
    POST   /tabs/<name>/rows             add one (checked against the tab's fields)
    PATCH  /tabs/<name>/rows/<id>        change some of its values
    DELETE /tabs/<name>/rows/<id>        delete one

The `todo.*` actions a description may name use the existing /todos routes.
"""
from __future__ import annotations

import datetime
import json
import logging
import re
import time

from flask import Response, jsonify, request
from pydantic import ValidationError

from assistant.db import get_db
from assistant.db.playground import set_key
from assistant.features.tasks import attachments
from assistant.features.workout import stats as workout_stats
from assistant.playground import atlas, catalog, daily_line, library, reading
from assistant.playground.spec import (
    ACTION_HELP,
    ADD_INPUTS,
    CHOICE_LABELS,
    COMPLETABLE,
    CREATE_LABELS,
    DELETE_ACTIONS,
    DETAIL_HELP,
    DETAIL_ROWS,
    DETAILS,
    DUE_CHOICES,
    EDITABLE,
    GRID_SOURCES,
    HELP_GROUPS,
    ITEM_FIELDS,
    NEW_COLOURS,
    QUERY_SOURCES,
    QUEUES,
    SOURCE_KEYS,
    TOTAL_PERIODS,
    UPLOADS,
    WHO_PAYS,
    TabSpec,
    card_shape,
    check_row,
    editable_lists,
)

log = logging.getLogger(__name__)

#: what a task's steps are, said by an "i" beside them on every device
STEPS_INFO = ("Steps break a task into smaller parts. Tick each one as you finish it; the task "
              "shows how many are done, like \"2/3 done\". Add a step by typing it at the bottom "
              "and pressing Enter (Return on the phone). Rename one with its pencil, remove it "
              "with its x. Steps stay with the task when it moves between lists or goes on the "
              "calendar, and are deleted with it.")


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


def _source(db, spec: TabSpec, source: str, limit: int, set_: str = "", archived: bool = False,
            completed: bool = False) -> list[dict]:
    """What a block reads. Each source is code reviewed once; a description
    only names one."""
    if source == "rows":
        return db.tab_rows(set_key(spec.name, set_), limit)
    if source == "todos":
        # every list this person can see (DEVQA Q65): shared ones carry their owner's
        # name in `whose` and namespaced ids, so their actions reach the owner's file
        from assistant.users import sharing
        got = [t for t in sharing.gather(lambda d: d.get_todos(include_completed=completed))
               if bool(t.get("completed")) == completed]
        steps = db.subtask_counts()

        def _steps(t):
            done, n = (0, 0) if t.get("shared") else steps.get(t["id"], (0, 0))
            return f"{done}/{n} done" if n else ""
        return [_item({**t, "completed": bool(t.get("completed")), "due_date": t.get("due_date") or "",
                       "priority": t.get("priority") or "none", "list": t.get("list") or "",
                       "quantity": int(t.get("quantity") or 1), "linked": _linked(db, t),
                       "whose": (t.get("owner_name") or "Shared") if t.get("shared") else "Mine",
                       "steps": _steps(t), "files": _files_word(t)}, "todos")
                | {"attachments": attachments.listed(t)}
                | {"completed": bool(t.get("completed"))}
                for t in got[:limit]]
    if source == "todo_lists":
        return [_item({"id": lst.name, "title": lst.label, "open": len(db.get_todos(list_name=lst.name)),
                       "kind": "Comes with the app" if lst.builtin else "Yours",
                       "dates": "Yes" if lst.dated else "No", "pick": "On" if lst.surprise else "Off",
                       "dated": lst.dated, "surprise": lst.surprise}, "todo_lists")
                for lst in db.todo_lists()[:limit]]
    if source == "events_today":
        return [{"id": e["id"], "title": e["title"], "start_time": e.get("start_time") or "",
                 "end_time": e.get("end_time") or ""}
                for e in db.get_events_for_day(datetime.date.today())[:limit]]
    if source == "events_week":
        today = datetime.date.today()
        return [{"id": e["id"], "title": e["title"], "date": e.get("date") or "",
                 "start_time": e.get("start_time") or "", "end_time": e.get("end_time") or "",
                 "location": e.get("location") or ""}
                for e in db.get_events_between(today, today + datetime.timedelta(days=6))[:limit]]
    if source == "counters":
        from assistant.features.timer.routes import _counter_out
        got = [c for c in db.get_counters(include_archived=archived) if bool(c.get("archived")) == archived]
        from assistant.db import open_presses
        # the presses a reset would discard: those no cash-out has paid
        def card(c):
            out = _counter_out(db, c)
            return _item({**out, "presses": len(open_presses(db.get_counter_presses(c["id"]))),
                          "paid_out": _plain_money(out["paid_out"], c.get("currency"))}, "counters")
        return [card(c) for c in got[:limit]]
    if source == "timers":
        from assistant.features.timer.routes import _timer_out
        got = [t for t in db.get_timers(include_archived=archived) if bool(t.get("archived")) == archived]
        return [_item(_timer_out(db, t), "timers") for t in got[:limit]]
    if source == "plans":
        return [_item({**p, "title": p.get("name"), "item_count": len(p.get("items") or [])}, "plans")
                for p in db.plans()[:limit]]
    if source in ("courses", "assignments"):
        return _coursework(db, source, limit)
    if source.startswith("workout_"):
        return _workout(db, source, limit)
    if source in ("history", "devices"):
        return _account(source, limit)
    if source == "flashcard_sets":
        from assistant.features.flashcards.store import FlashcardStore
        return [_item({**x, "title": x.get("name"), "subject": sub.get("name")}, source)
                for sub in FlashcardStore().library() if not sub.get("archived")
                for x in sub.get("sets") or [] if not x.get("archived")][:limit]
    if source == "jude_status":
        from assistant.integrations import registry
        j = registry.get("jude")
        st = j.status() if j is not None else {"ready": False, "reason": "Jude isn't configured here."}
        state = "Running" if st.get("running") else "Ready" if st.get("ready") else "Not available"
        return [_item({"id": "jude", "title": "Jude", "state": state, "reason": st.get("reason") or ""}, source)]
    if source == "tags":
        from assistant.config import load_config
        mode = str(getattr(load_config().todo, "auto_tag", "") or "")
        open_tags = [t.get("tags") or [] for t in db.get_todos()]
        return [_item({"id": t["name"], "title": t["name"], "color": t.get("color") or "",
                       "open": sum(t["name"] in tags for tags in open_tags),
                       "mode": "New tasks get it" if t["name"] == mode else "",
                       "on": t["name"] == mode}, "tags") | {"on": t["name"] == mode}
                for t in db.get_tags()[:limit]]
    if source == "tag_suggestions":
        from assistant.actions.todo.tag_discovery import history
        words = {"accepted": "Yes", "refused": "No"}
        return [_item({"id": h["name"].lower(), "title": h["name"], "status": words.get(h["status"], h["status"]),
                       "when": str(h.get("ts") or "")[:16].replace("T", " ")}, "tag_suggestions")
                for h in history() if not h.get("hidden")][:limit]
    if source == "jude_chats":
        # the conversations kept HERE (never Jude's own list: asking it would start Jude)
        from assistant.jude.history import JudeHistory
        return [_item({**c, "when": str(c.get("updated_at") or "")[:16].replace("T", " ")}, source)
                for c in JudeHistory().chats()[:limit]]
    if source == "ranker_searches":
        from assistant.features.ranker import store
        data = store.load()
        current = data.get("from_history")
        return [_item({**e, "title": e.get("name") or e.get("filename") or "",
                       "when": datetime.datetime.fromtimestamp(float(e.get("saved_at") or 0)).strftime(
                           "%Y-%m-%d %H:%M"),
                       "state": "On screen" if e["id"] == current else "Archived" if e.get("archived") else ""},
                      source) for e in (store.summary(x) for x in data.get("history", []))][:limit]
    if source in ("ranker_recipes", "ranker_numbers", "ranker_result"):
        return _ranker(source, limit)
    if source == "plan_applications":
        return [_item({**a, "title": a.get("plan_name")}, "plan_applications")
                for a in db.plan_applications()[:limit]]
    return []


def _plain(v) -> str:
    """A table cell as a card says it: whole numbers without a point, others to two places."""
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v if v is not None else "")


def _ranker(source: str, limit: int) -> list[dict]:
    """Ranker's saved rankings, its number list, or the table on screen ranked
    by the ranking in use (the same rank.py the Mac panel and the routes call)."""
    from assistant.features.ranker import rank as ranking
    from assistant.features.ranker import store, table
    data = store.load()
    if source == "ranker_recipes":
        return [_item({"id": name, "title": name, "criteria": len(r.get("criteria") or []),
                       "conditions": len(r.get("filters") or []),
                       "state": "In use" if name == data.get("preset") else ""}, source)
                for name, r in list(data.get("presets", {}).items())[:limit]]
    nums = [int(n) for n in data.get("numbers") or []]
    use = bool(data.get("use_numbers", True))
    lt = data.get("last_table")
    recipe = data.get("presets", {}).get(data.get("preset"))
    got = None
    if lt and recipe is not None:
        # a column is {name, label}; a table filed by an older client may name it bare
        cols = [(c["name"], c.get("label") or c["name"]) if isinstance(c, dict) else (str(c), str(c))
                for c in lt.get("columns") or []]
        try:
            got = ranking.rank(table.Table(cols, lt.get("rows") or []), recipe, nums if use else [])
        except (ranking.RecipeError, KeyError, TypeError, ValueError, IndexError):
            got = None          # a table this ranking cannot read shows nothing, never an error page
    if source == "ranker_numbers":
        # the picture's numbers with no row in the table (only while they narrow it)
        title = (f"{len(nums)} number{'s' if len(nums) != 1 else ''}" + ("" if use else ", not used")) if nums \
            else "No numbers yet"
        return [_item({"id": "numbers", "title": title, "count": len(nums),
                       "numbers": ", ".join(map(str, nums)) or "None yet",
                       "use": "On" if use else "Off", "use_numbers": use,
                       "missing": ", ".join((got or {}).get("missing") or [])}, source)]
    if got is None:
        return []
    key, shown = got["key"], [c for c in got["columns"] if c["name"] != got["key"]]
    return [_item({"id": str(r["_rank"]), "title": _plain(r.get(key)), "rank": r["_rank"],
                   "score": _plain(r["_score"]),
                   "detail": " \u00b7 ".join(f"{c['label']} {_plain(r.get(c['name']))}" for c in shown[:8])},
                  source) for r in got["rows"][:limit]]


def _grouped() -> bool:
    """Account's "group shared to-dos by person" for whoever asks; with no
    users there is nobody else's to group, so it reads as on."""
    from assistant import users
    from assistant.users import registry
    uid = users.current()
    if not uid:
        return True
    return bool(((registry.get(uid) or {}).get("settings") or {}).get("todos_group_by_owner"))


def _files_word(todo: dict) -> str:
    n = len(attachments.listed(todo))
    return "" if not n else "1 file" if n == 1 else f"{n} files"


def _linked(db, todo: dict) -> str:
    """A to-do's event as the card says it: its title and day (a shared one's
    is in its owner's file: said only as on the calendar)."""
    eid = todo.get("linked_event_id")
    if not eid:
        return ""
    e = None if todo.get("shared") else db.get_event(int(eid))
    if not e:
        return "On the calendar"
    day = datetime.date.fromisoformat(e["date"]) if e.get("date") else None
    day = f"{day:%a} {day.day} {day:%b}" if day else ""
    # its own name again says nothing: "Night fair" on the card, "Night fair, 2026-12-25" on its chip
    same = (e.get("title") or "").strip().lower() == (todo.get("title") or "").strip().lower()
    return (f"On the calendar, {day}" if same else f"{e.get('title') or ''}, {day}").strip(", ")


def _coursework(db, source: str, limit: int) -> list[dict]:
    """Courses with their open assignments counted, or every open assignment
    with its course's name, soonest due first (no date last)."""
    courses = db.get_courses()
    every = {c["id"]: db.get_assignments(c["id"]) for c in courses}
    open_by = {cid: [a for a in got if not a.get("completed")] for cid, got in every.items()}
    if source == "courses":
        return [_item({**c, "title": c.get("name"), "open": len(open_by[c["id"]]),
                       "done": len(every[c["id"]]) - len(open_by[c["id"]]),
                       "partners": _partners(c.get("partners"))}, "courses")
                for c in courses[:limit]]
    out = [_item({**a, "course": c.get("name"), "on_calendar": _on_calendar(a)}, "assignments")
           for c in courses for a in open_by[c["id"]]]
    out.sort(key=lambda a: (not a.get("due_date"), a.get("due_date") or "", a["id"]))
    return out[:limit]


def _partners(v) -> list[str]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = []
    return [str(x) for x in v if str(x).strip()] if isinstance(v, list) else []


def _on_calendar(a: dict) -> str:
    return "On the calendar" if a.get("calendar_event_id") is not None else ""


def _minutes(start: str, end: str) -> int:
    try:
        return max(0, round((datetime.datetime.fromisoformat(end) - datetime.datetime.fromisoformat(start))
                            .total_seconds() / 60))
    except (TypeError, ValueError):
        return 0


def _workout(db, source: str, limit: int) -> list[dict]:
    """The week's planned sessions (today and the six days after), the saved
    routines with their size, or the latest logged workouts, newest first."""
    names = {t["id"]: t.get("name") or "" for t in db.get_workout_templates()}
    if source == "workout_week":
        today = datetime.date.today()
        items = db.get_workout_plan_items(start_date=today.isoformat(),
                                          end_date=(today + datetime.timedelta(days=6)).isoformat())
        return [_item({**i, "done": "Done" if i.get("session_id") else ""}, source) for i in items[:limit]]
    if source in ("workout_templates", "workout_drafts"):
        out = []
        got = (db.get_workout_templates() if source == "workout_templates"
               else [t for t in db.get_workout_templates(include_drafts=True) if t.get("status") == "draft"])
        for t in got[:limit]:
            blocks = t.get("blocks") or []
            sets = sum(len(b.get(k) or []) for b in blocks for k in ("sets", "sets_a", "sets_b"))
            # exercises, not blocks: a superset is two (the old Mac screen said 3 where this said 2)
            moves = {e for b in blocks for e in (b.get("exercise_id"), b.get("exercise_id_a"), b.get("exercise_id_b")) if e}
            out.append(_item({**t, "title": t.get("name"), "exercises": len(moves), "sets": sets}, source))
        return out
    if source == "workout_totals":
        return [_item({"id": key, "title": label, **workout_stats.totals(db.get_workout_sessions(
            start_date=(datetime.date.today() - datetime.timedelta(days=days)).isoformat() if days else None))},
            source) for key, label, days in workout_stats.PERIODS]
    if source == "workout_records":
        exercises = {e["id"]: e["name"] for e in db.get_workout_exercises()}
        return [_item({"id": ex, "title": exercises.get(ex, "Exercise"), **r}, source)
                for ex, r in sorted(workout_stats.records(db.get_workout_sessions()).items(),
                                    key=lambda kv: exercises.get(kv[0], "").lower())][:limit]
    return [_item({**s, "title": names.get(s.get("template_id")) or "Workout",
                   "day": str(s.get("started_at") or "")[:10],
                   "minutes": _minutes(s.get("started_at"), s.get("ended_at")),
                   "sets": sum(1 for x in s.get("set_logs") or [] if not x.get("skipped"))}, source)
            for s in db.get_workout_sessions(limit=min(limit, 500))]


#: how a History entry came in, in words
_HOW = {"voice": "Spoken", "text": "Typed", "prompt": "Asked", "manual": "By hand", "upload": "Uploaded"}


def _account(source: str, limit: int) -> list[dict]:
    """The signed-in person's History (what was done, how, from which device,
    and who corrected it), or the enrolled devices with when each last spoke."""
    if source == "history":
        from assistant.features.account import history
        out = []
        for e in history.entries(days=30, limit=min(limit, 200)):
            fix = e.get("fixed") or {}
            out.append(_item({**e, "title": e.get("said") or e.get("did") or "",
                              "when": str(e.get("at") or "")[:16].replace("T", " "),
                              "how": _HOW.get(e.get("type"), ""), "fixed": f"by {fix['by']}" if fix.get("by")
                              else ""}, "history"))
        return out
    from assistant import model_protocol
    out = []
    for did, d in sorted(model_protocol.devices().items(), key=lambda kv: -float(kv[1].get("last_seen") or 0)):
        seen = float(d.get("last_seen") or 0)
        out.append(_item({"id": did, "title": d.get("label") or did, "kind": d.get("source") or "",
                          "last_seen": datetime.datetime.fromtimestamp(seen).strftime("%Y-%m-%d %H:%M")
                          if seen else "never", "state": "Revoked" if d.get("revoked") else "Active"}, "devices"))
    return out[:limit]


def _plain_money(amount, currency) -> str:
    """Money with no who-pays words. "Paid out" is what has already changed
    hands, so "you owe 207.50 ILS" there read as a debt still standing (Gil,
    2026-12-17: remove it, on Paid out only). Sent as text, not as a money
    value, because both renderers word every money value by direction."""
    return f"{float(amount or 0):.2f} {currency or ''}".strip()


def _item(full: dict, source: str) -> dict:
    """An app source's item as a block reads it: its id, the keys the source
    declares (spec.SOURCE_KEYS) and the few a renderer needs to draw them —
    `currency` for money; `running` and `as_of` (when it was read, as epoch
    seconds) so a running duration ticks on from what was read."""
    out = {"id": full["id"], **{k: full.get(k) for k in SOURCE_KEYS[source]}}
    out["title"] = str(out.get("title") or "")
    out["currency"] = str(full.get("currency") or "")
    colour = str(full.get("color") or "")
    out["color"] = colour if re.fullmatch(r"#[0-9a-fA-F]{6}", colour) else ""   # the card is drawn in it
    out["running"] = bool(full.get("running"))
    # who pays: a money value reads "owed to you" or "you owe" (the old cards' words)
    out["direction"] = str(full.get("direction") or "") if full.get("direction") in WHO_PAYS else ""
    out["as_of"] = round(time.time(), 1)
    if source in ITEM_FIELDS:                # what its Edit dialog starts from
        out["settings"] = {k: ", ".join(_partners(full.get(k))) if t == "list" else full.get(k)
                           for k, (t, _lab, _ch) in ITEM_FIELDS[source]["fields"].items()}
    for k, (kind, _lab) in SOURCE_KEYS[source].items():
        if isinstance(out.get(k), list):     # a list shows as its names; "none" is no tag
            out[k] = " \u00b7 ".join(str(x) for x in out[k] if str(x).strip().lower() != "none")
    return out


def _form(db, spec, b) -> dict:
    """An app add action's inputs (spec.ADD_INPUTS), each pick with its options
    (id and title) read from its source. A tab's own record form reads nothing."""
    if b.action not in ADD_INPUTS:
        d = next((x for x in spec.blocks if x.type == "daily_line" and b.follow and x.id == b.follow), None)
        return {"follow_field": d.group, "follow_block": d.id} if d else {}
    return {"inputs": _inputs(db, spec, b.action)}


def _inputs(db, spec, action: str) -> list[dict]:
    """An add action's inputs: a pick with its options read from its source, a
    choice with its values and how each reads."""
    inputs = []
    for key, kind, label in ADD_INPUTS[action]:
        one = {"key": key, "label": label, "type": kind.split(":")[0]}
        if kind.startswith("pick:"):
            one["options"] = [{"id": str(i["id"]), "title": i["title"]}
                              for i in _source(db, spec, kind.split(":", 1)[1], 200)]
        elif kind == "due":                            # quick picks, or a day picked as YYYY-MM-DD
            one["choices"] = list(DUE_CHOICES)
            one["choice_labels"] = {c: CHOICE_LABELS.get(c, c) for c in DUE_CHOICES}
        elif kind == "todo_list":                      # the lists there are, by name (Today, General, Ideas, ...)
            one.update(_list_choices(db))
        elif kind == "tags":                           # the person's tags to tap, or a new one typed
            one["options"] = [str(t["name"]) for t in db.get_tags()][:60]
        elif kind == "colour":                         # classic swatches, or any shade as #rrggbb
            one["presets"] = NEW_COLOURS
        elif kind.startswith("choice:"):
            one["choices"] = kind.split(":", 1)[1].split("|")
            one["choice_labels"] = {c: CHOICE_LABELS.get(c, c) for c in one["choices"]}
        inputs.append(one)
    return inputs


def _list_choices(db) -> dict:
    """A to-do list picked by its label: a choice input, whatever lists there are."""
    lists = db.todo_lists()
    return {"type": "choice", "choices": [lst.name for lst in lists],
            "choice_labels": {lst.name: lst.label for lst in lists}}


def _photo_sources(db, spec, b) -> dict:
    """The folders Photo Finder reads, what it holds, and how its runs are going."""
    from assistant.photos import consent, faces, indexer, objects, people
    from assistant.photos.routes import _public_source
    from assistant.photos.store import PhotoStore
    store = PhotoStore()
    return {"sources": [_public_source(s, store) for s in store.sources()], "counts": store.counts(),
            "paused": consent.paused(store), "index": indexer.state(), "faces": people.state(),
            "objects": objects.state(), "face_models": faces.available() or objects.available(),
            "info": ("Photo Finder reads only what you add here, and keeps everything on your own "
                     "machines. A folder is added on the computer that has it; a phone adds its own "
                     "photos (all of them, or the ones you choose) and sends reduced copies to the PC, "
                     "while the originals stay on the phone. Read new photos looks through folders for "
                     "photos and their dates; Look inside then finds the faces and objects in them, which "
                     "a search by picture needs.")}


def _face_search(db, spec, b) -> dict:
    """What a search by picture may pick from: the sources, the periods, how
    many, and whether an object (not only a face) can be looked for."""
    from assistant.photos import objects
    from assistant.photos.store import PhotoStore
    return {"sources": [{"id": s["id"], "label": s.get("label") or s.get("path") or s["id"]}
                        for s in PhotoStore().sources() if s.get("kind") in ("folder", "phone")],
            "periods": ["week", "month", "year", "all"], "k": b.k, "objects": objects.available()}


def _photo_search(db, spec, b) -> dict:
    """The one search box: how many to bring back, the names it can find, and
    whether a picture may look for an object (not only a face)."""
    from assistant.photos import consent, objects, query
    from assistant.photos.store import PhotoStore
    store = PhotoStore()
    return {"k": b.k, "people": sorted(query.people(store).values()), "objects": objects.available(),
            "hide_shirtless": bool(consent.settings(store).get("hide_shirtless", True)),
            # what More options may narrow to (none picked by default): the folders and phones
            "sources": [{"id": s["id"], "label": s.get("label") or s.get("path") or s["id"]}
                        for s in store.sources()]}


def _who_is_this(db, spec, b) -> dict:
    """The next Who is this? cards, most informative first (people.cards)."""
    from assistant.photos import people
    from assistant.photos.store import PhotoStore
    return people.cards(PhotoStore(), b.n or None)


def _create(db, spec, b) -> dict:
    """A create block: per kind it offers, its name and its inputs."""
    return {"options": [{"action": a, "label": CREATE_LABELS.get(a, a.split(".")[0].capitalize()),
                         "inputs": _inputs(db, spec, a)} for a in b.options]}


def _list(db, spec, b) -> dict:
    return {"items": _source(db, spec, b.source, b.limit, b.set)}


_MONTH_KEY = re.compile(r"^\d{4}-\d{2}")


def in_period(rows: list[dict], b, today: datetime.date | None = None) -> list[dict]:
    """The records whose `date_field` (a date, or a YYYY-MM month key) is in
    the block's period: this month, this year, or this year up to this month."""
    if getattr(b, "period", "all") == "all":
        return rows
    today = today or datetime.date.today()
    month, year = today.isoformat()[:7], today.isoformat()[:4]
    out = []
    for r in rows:
        v = str((r.get("data") or {}).get(b.date_field) or "")
        if not _MONTH_KEY.match(v):
            continue
        if (b.period == "this_month" and v[:7] == month) or (b.period == "this_year" and v[:4] == year) \
                or (b.period == "year_to_date" and v[:4] == year and v[:7] <= month):
            out.append(r)
    return out


def _stat(db, spec, b) -> dict:
    items = in_period(_source(db, spec, b.source, 5000, b.set), b)
    if b.measure == "count":
        return {"value": len(items)}
    return {"value": sum(_num((r.get("data") or {}).get(b.field)) for r in items),
            "currency": spec.settings.currency}


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _text_pair(db, spec, b, on: datetime.date | None = None) -> dict:
    if b.source == "corpus":
        done = len({str((r.get("data") or {}).get(b.marks) or "")[:10]
                    for r in db.tab_rows(set_key(spec.name, b.set), 5000)} - {""}) if b.marks else 0
        got = reading.today(reading.corpus_root(), b, done, on=on)
        if on:
            return {**got, "on": on.isoformat()}
        # the day this section is for (it turns over at `turnover`, not midnight):
        # what the Mark as read at the foot of the page marks
        return {**got, "day": reading.reading_day(datetime.datetime.now(), b.turnover).isoformat()}
    rows = db.tab_rows(set_key(spec.name, b.set), 5000)
    day = 0
    if b.start:
        day = max(0, (datetime.date.today() - datetime.date.fromisoformat(b.start)).days)
    first = min(day * b.per_day, max(len(rows) - 1, 0))
    return {"items": rows[first:first + b.per_day], "index": first, "total": len(rows),
            "finished": bool(rows) and day * b.per_day >= len(rows)}


def _day_marks(db, spec, b) -> dict:
    today = datetime.date.today()
    done = {}
    late: set[str] = set()
    turnover = next((x.turnover for x in spec.blocks if x.type == "text_pair" and x.id == b.reads), 0) \
        if b.reads else 0
    for r in db.tab_rows(set_key(spec.name, b.set), 5000):
        d = str((r.get("data") or {}).get(b.field) or "")[:10]
        if d:
            done.setdefault(d, r["id"])
            # marked after its own day (a missed day caught up): drawn as late
            made = datetime.datetime.fromtimestamp(float(r.get("created_at") or 0)) - datetime.timedelta(hours=turnover)
            if r.get("created_at") and made.date().isoformat() > d:
                late.add(d)
    days = [(today - datetime.timedelta(days=n)).isoformat() for n in range(b.days - 1, -1, -1)]
    streak, n = 0, 0 if today.isoformat() in done else 1     # today not yet done keeps yesterday's run
    while (today - datetime.timedelta(days=n)).isoformat() in done:
        streak, n = streak + 1, n + 1
    try:
        from assistant.config import load_config
        week_starts = load_config().ui.week_starts
    except Exception:                          # noqa: BLE001 - no config: the default week
        week_starts = "sunday"
    return {"days": [{"date": d, "done": d in done, "row": done.get(d), "late": d in late} for d in days],
            "reads": b.reads,
            "streak": streak, "today": today.isoformat(), "week_starts": week_starts,
            "marked": sum(1 for d in days if d in done),
            "info": b.info or (READING_MARKS_INFO if b.reads else DAY_MARKS_INFO)}


#: what a day_marks block's "i" says when its description gives nothing
DAY_MARKS_INFO = ("One square per day, the last weeks by date, under their weekday. Tap a day to mark it "
                  "done; tap it again to take the mark back. \"In a row\" counts the days marked up to "
                  "today; today not marked yet keeps yesterday's run going until the day is over. "
                  "A day marked after it had passed shows in a lighter, amber shade: done, but late.")
#: the same, for marks of a reading (a tap opens that day's section)
READING_MARKS_INFO = ("One square per day, under its weekday. Tap a day to open that day's section: read it, "
                      "then Mark as read. A day read on its own day is filled in the accent; one caught up "
                      "later is amber. \"In a row\" counts the days read up to today.")


def _table(db, spec, b) -> dict:
    groups: dict[str, dict] = {}
    for r in in_period(db.tab_rows(set_key(spec.name, b.set), 5000), b):
        data = r.get("data") or {}
        v = data.get(b.group_by)
        key = "" if v is None else (("yes" if v else "no") if isinstance(v, bool) else str(v))
        g = groups.setdefault(key, {"key": key, "count": 0, "sum": 0.0})
        g["count"] += 1
        if b.sum:
            g["sum"] += _num(data.get(b.sum))
    return {"groups": sorted(groups.values(), key=lambda g: g["key"])}


def _card_help(b) -> dict:
    """Per option of a card (its actions, Edit, its detail lists) its group
    and a sentence saying what it does: what a More menu is sorted by."""
    out = {a: {"group": g, "help": h} for a in b.actions if (gh := ACTION_HELP.get(a)) for g, h in [gh]}
    for a in b.actions:
        out.setdefault(a, {"group": "Manage" if a.endswith(".delete") else "More", "help": ""})
    if b.edit:
        g, h = ACTION_HELP["edit"]
        out["edit"] = {"group": g, "help": h}
    for d in b.details:
        g, h = DETAIL_HELP.get((b.source, d), ("History", ""))
        out["detail:" + d] = {"group": g, "help": h}
    return out


def _cards(db, spec, b) -> dict:
    """The items, and per key it shows (`show`, else every key but the
    title) its kind and label, so a renderer needs no copy of SOURCE_KEYS."""
    keys = SOURCE_KEYS[b.source]
    show = b.show or [k for k in keys if k != "title"]
    items = _source(db, spec, b.source, 1000 if b.match else b.limit, archived=b.archived, completed=b.completed)
    if b.match:                              # equal on the source's own keys, as shown
        items = [i for i in items if all(str(i.get(k) or "") == v for k, v in b.match.items())][:b.limit]
    shown = [{"key": k, "kind": keys[k][0], "label": keys[k][1]} for k in show if k != "title"]
    out = {"items": items, "keys": shown, "help": _card_help(b), "groups": list(HELP_GROUPS),
           # the one card design: its figure, facts and primary option, for both apps
           "shape": card_shape(shown, b.actions, b.details)}
    if b.edit:
        ed = ITEM_FIELDS[b.source]
        out["edit"] = {"save": ed["save"], "fields": [
            {"key": k, "type": t, "label": lab, "choices": list(ch), **({"presets": NEW_COLOURS} if t == "colour" else {}),
             **(_list_choices(db) if t == "todo_list" else {})}
            for k, (t, lab, ch) in ed["fields"].items()]}
    if b.source == "todos":                  # how devices keep a task's files (every one, or when opened)
        out["copies"] = attachments.mode()
    if b.source == "tags":                   # how a to-do gets its tags, the Mac's own words (the "i")
        from assistant.actions.todo import tagging
        from assistant.config import load_config
        out["info"] = tagging.explain(load_config())
    if b.sections:                           # the person's own switch: shared to-dos grouped by person, or mixed in
        out["grouped"] = _grouped()
    if b.details:
        out["details"] = [{"name": d, "label": DETAILS[b.source][d][0]} for d in b.details]
    if b.clear:                              # how many a Clear all would delete, said in its question
        out["clear"] = {"action": COMPLETABLE[b.source],
                        "count": len(_source(db, spec, b.source, 100000, completed=True))}
    gone = DELETE_ACTIONS.get(b.source)
    if gone and gone[0] in b.actions:        # said in the delete's question, after the title
        out["delete_note"] = gone[1]
    return out


def _detail(db, source: str, item_id, name: str) -> dict:
    """One item's detail list (spec.DETAILS), newest first (a conversation
    oldest first), read only."""
    label, keys = DETAILS[source][name]
    rows: list[dict] = []
    if source == "jude_chats":
        from assistant.jude.history import JudeHistory
        rows = [{"who": "You" if m.get("role") == "user" else "Jude", "text": str(m.get("content") or "")}
                for m in JudeHistory().messages(str(item_id))]
        return {"label": label, "rows": rows[:500], "currency": "",
                "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    if source == "todos" and name == "files":      # its files on the hub, as listed
        from assistant.users import sharing
        db_, rid = sharing.for_request(int(item_id))
        got = attachments.listed(db_.get_todo(rid))
        rows = [{"id": f"{item_id}.{a['id']}", "name": a["name"], "size": attachments.human_size(a["size"]),
                 "added": a["added"].replace("T", " ")[:16], "file": a} for a in got]
        return {"label": label, "rows": rows[:500], "currency": "", "copies": attachments.mode(),
                **_row_meta(source, name),
                "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    if source == "todos" and name == "subtasks":   # its steps, in their order
        rows = [{"id": f"{item_id}.{x['id']}", "title": str(x.get("title") or ""),
                 "done": "Done" if x.get("completed") else "", "settings": {"title": str(x.get("title") or "")}}
                for x in db.get_subtasks(item_id)]
        # drawn as a checklist, with what steps are for (Gil, 2026-12-05: "looks awkward")
        return {"label": label, "rows": rows[:500], "currency": "", **_row_meta(source, name),
                "checklist": True, "info": STEPS_INFO,
                "done_count": sum(1 for r in rows if r["done"]),
                "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    if source == "todos":                    # the events it may link to, soonest first
        today = datetime.date.today()
        todo = db.get_todo(item_id) or {}
        events = db.get_events_between(today - datetime.timedelta(days=7), today + datetime.timedelta(days=60))
        rows = [{"id": f"{item_id}.{e['id']}", "title": str(e.get("title") or ""), "date": str(e.get("date") or ""),
                 "start": str(e.get("start_time") or ""),
                 "linked": "Linked" if e["id"] == todo.get("linked_event_id") else ""} for e in events]
        return {"label": label, "rows": rows[:500], "currency": "", **_row_meta(source, name),
                "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    if source == "workout_sessions":       # its sets, in the order they were done
        exercises = {e["id"]: e["name"] for e in db.get_workout_exercises()}
        logs = (db.get_workout_session(str(item_id)) or {}).get("set_logs") or []
        rows = [{"id": x.get("id") or str(i), "exercise": exercises.get(x.get("exercise_id"), "Exercise"),
                 "set": int(x.get("set_index") or 0) + 1, "did": workout_stats.said(x)} for i, x in enumerate(logs)]
        return {"label": label, "rows": rows[:500], "currency": "",
                "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    if source == "timers":
        sessions = db.get_timer_sessions(item_id)
        rows = [{"id": x["id"], "start": _when(x.get("start_time")), "end": _ended(x) or "running",
                 "minutes": _minutes(x.get("start_time"), x.get("end_time")) if x.get("end_time") else None,
                 "notes": str(x.get("notes") or ""),
                 "settings": {"start_time": _clock(x.get("start_time")), "end_time": _clock(x.get("end_time")),
                              "notes": str(x.get("notes") or "")}} for x in reversed(sessions)]
    elif name == "presses":
        from assistant.db import counter_press_amount
        counter = next((c for c in db.get_counters(include_archived=True) if c["id"] == item_id), None)
        price = float((counter or {}).get("price_per_unit") or 0)
        rows = [{"id": x["id"], "when": _when(x.get("pressed_at")), "delta": x.get("delta"),
                 "label": str(x.get("label") or ""), "amount": counter_press_amount(x, price),
                 "settings": {"pressed_at": _clock(x.get("pressed_at")), "delta": x.get("delta"),
                              "label": str(x.get("label") or "")}}
                for x in reversed(db.get_counter_presses(item_id))]
    elif source == "courses":
        rows = [{"id": a["id"], "title": str(a.get("title") or ""), "due_date": str(a.get("due_date") or ""),
                 "done": "Done" if a.get("completed") else "", "on_calendar": _on_calendar(a),
                 "settings": {"title": str(a.get("title") or ""), "due_date": str(a.get("due_date") or "")}}
                for a in db.get_assignments(item_id)]
        return {"label": label, "rows": rows[:500], "currency": "", **_row_meta(source, name),
                "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    elif name == "payouts":
        rows = [{"id": x["id"], "at": _when(x.get("payout_at")), "amount": x.get("amount"),
                 "note": str(x.get("note") or ""),
                 "settings": {"payout_at": _clock(x.get("payout_at")), "amount": x.get("amount"),
                              "note": str(x.get("note") or "")}} for x in db.get_counter_payouts(item_id)]
    else:
        from assistant.db import counter_press_amount
        from assistant.features.timer import press_groups
        counter = next((c for c in db.get_counters(include_archived=True) if c["id"] == item_id), None)
        price = float((counter or {}).get("price_per_unit") or 0)
        rows = press_groups.group(db.get_counter_presses(item_id), name, _week_starts(),
                                  amount_of=lambda p: counter_press_amount(p, price))
        for r in rows:                       # one span in words, not two ISO dates
            r["period"] = _period(r["start"], r["end"], name)
    currency = next((str(x.get("currency") or "") for x in
                     (db.get_timers(include_archived=True) if source == "timers"
                      else db.get_counters(include_archived=True)) if x["id"] == item_id), "")
    out = {"label": label, "rows": rows[:500], "currency": currency,
           "keys": [{"key": k, "kind": kind, "label": lab} for k, (kind, lab) in keys.items()]}
    return {**out, **_row_meta(source, name)}


def _row_meta(source: str, name: str) -> dict:
    """What a detail list's rows may do (spec.DETAIL_ROWS), drawn by the renderer."""
    can = DETAIL_ROWS.get(source, {}).get(name)
    if not can:
        return {}
    out: dict = {}
    if "add" in can:
        out["add"] = {"action": can["add"][0], "inputs": [
            {"key": k, "type": t, "label": lab} for k, t, lab in can["add"][1]]}
    if "edit" in can:
        out["edit"] = {"save": can["edit"][0], "fields": [
            {"key": k, "type": t, "label": lab, "choices": list(ch)} for k, (t, lab, ch) in can["edit"][1].items()]}
    out["row_actions"] = [a for a in (*can.get("actions", ()), can.get("split"), can.get("delete")) if a]
    return out


def _clock(iso) -> str:
    """A stored instant as the person reads and types it: YYYY-MM-DD HH:MM, local."""
    if not iso:
        return ""
    try:
        t = datetime.datetime.fromisoformat(str(iso))
    except ValueError:
        return str(iso)[:16].replace("T", " ")
    if t.tzinfo is not None:
        t = t.astimezone()
    return t.strftime("%Y-%m-%d %H:%M")


def _ended(session: dict) -> str:
    """When a session ended: the time alone when it ended the day it started."""
    end, start = session.get("end_time"), session.get("start_time")
    if not end:
        return ""
    full = _when(end)
    same = _when(start).split(", ")[0] == full.split(", ")[0]
    return full.split(", ")[-1] if same else full


def _day_words(d: datetime.date, today: datetime.date) -> str:
    """A day as people say it: Today, Yesterday, Tomorrow, a weekday within the
    last week, else "Mon 14 Dec" (the year only when it is not this one)."""
    left = (d - today).days
    if left in (-1, 0, 1):
        return {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}[left]
    if -7 < left < 0:
        return d.strftime("%A")
    return f"{d:%a} {d.day} {d:%b}" + ("" if d.year == today.year else f" {d.year}")


def _when(iso, today: datetime.date | None = None) -> str:
    """A stored instant as a list row shows it: "Today, 14:05", "Mon 14 Dec,
    08:00". Rows read "2026-12-17 14:05" (Gil, 2026-12-17: "looks ugly");
    the Edit form keeps `_clock`'s spelling, which is what it types."""
    if not iso:
        return ""
    try:
        t = datetime.datetime.fromisoformat(str(iso))
    except ValueError:
        return str(iso)[:16].replace("T", " ")
    if t.tzinfo is not None:
        t = t.astimezone()
    return f"{_day_words(t.date(), today or datetime.date.today())}, {t:%H:%M}"


def _period(start: str, end: str, by: str, today: datetime.date | None = None) -> str:
    """A history row's span in words: a day as `_day_words`, a week "14 – 20 Dec"
    (or "28 Dec – 3 Jan"), a month "December" (the year when not this one)."""
    today = today or datetime.date.today()
    try:
        a, b = datetime.date.fromisoformat(start), datetime.date.fromisoformat(end)
    except ValueError:
        return f"{start} – {end}" if end and end != start else start
    year = "" if b.year == today.year else f" {b.year}"
    if by == "day":
        return _day_words(a, today)
    if by == "month":
        return f"{a:%B}{year}"
    if a <= today <= b:
        return "This week"
    if a.month == b.month:
        return f"{a.day} – {b.day} {b:%b}{year}"
    return f"{a.day} {a:%b} – {b.day} {b:%b}{year}"


def _week_starts() -> str:
    try:
        from assistant.config import load_config
        return load_config().ui.week_starts
    except Exception:            # noqa: BLE001 - no config: the default week
        return "sunday"


def _apply(db, spec, b) -> dict:
    """What can be picked: each item's id and title."""
    return {"items": [{"id": i["id"], "title": i["title"]} for i in _source(db, spec, b.source, 200)]}


#: the keys a plan carries that are not the plan itself (never sent back on save)
_PLAN_META = ("id", "created_at", "updated_at", "current_use")


def _list_editor(db, spec, b) -> dict:
    """Each item WHOLE (`body`, what its save action sends back, the server
    validating it again), and per list it edits its key, label and each entry
    key's kind and label; item-level `fields` and a `save_as` when the source
    has them. `list` / `keys` stay for a one-list source (the phone reads them)."""
    ed = EDITABLE[b.source]
    every = editable_lists(b.source)
    names = b.lists or list(every)
    items = []
    if b.source == "plans":
        items = [{"id": p["id"], "title": p.get("name") or "",
                  "body": {k: v for k, v in p.items() if k not in _PLAN_META}} for p in db.plans()]
    elif b.source == "ranker_recipe":
        from assistant.features.ranker import view as ranker_view
        items = ranker_view.recipes()
    elif b.source in ("workout_template", "workout_session"):
        from assistant.features.workout import view as workout_view
        items = workout_view.routines(db) if b.source == "workout_template" else workout_view.sessions(db)

    def keys_of(keys: dict, show: list) -> list:
        return [{"key": k, "kind": keys[k][0], "label": keys[k][1],
                 **({"labels": {c: CHOICE_LABELS.get(c, c) for c in keys[k][0][7:].split("|")}}
                    if keys[k][0].startswith("choice:") else {})} for k in show]
    lists = [{"list": n, "label": every[n]["label"],
              "keys": keys_of(every[n]["keys"], b.show or list(every[n]["keys"]))} for n in names]
    return {"items": items, "list": lists[0]["list"], "keys": lists[0]["keys"], "lists": lists,
            "fields": keys_of(ed.get("fields", {}), list(ed.get("fields", {}))),
            "save": ed["save"], "save_as": ed.get("save_as", "")}


def _grid(db, spec, b) -> dict:
    """A grid source's columns and rows (GRID_SOURCES), and the action that
    keeps which columns show."""
    got = {}
    if b.source == "ranker_table":
        from assistant.features.ranker import view as ranker_view
        got = ranker_view.grid()
    return {**got, "show_action": GRID_SOURCES[b.source].get("show", "")}


def _drop(db, spec, b) -> dict:
    """What a drop takes (each part's file kinds) and what was dropped last
    (its `status` grid source's `loaded` line)."""
    up = UPLOADS[b.action]
    status = ""
    if up.get("status") == "ranker_table":
        from assistant.features.ranker import view as ranker_view
        status = ranker_view.grid(limit=0).get("loaded", "")
    return {"parts": {k: list(v) for k, v in up["parts"].items()}, "status": status}


def _query_table(db, spec, b, group_by: str | None = None, where: dict | None = None) -> dict:
    """Groups by the fixed queries of the block's source, by the block's own
    group_by unless the screen picked another; `where` only on its picks."""
    got = atlas.query(group_by or b.group_by, {k: v for k, v in (where or {}).items() if k in b.picks})
    got["options"] = {k: v for k, v in got["options"].items() if k in b.picks}
    # "all" first: no grouping, everything that matches in one row
    return {**got, "measure": b.measure, "dimensions": ["all", *QUERY_SOURCES[b.source]["dimensions"]]}


def _num_or_none(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _compute(op: str, a, b):
    if a is None or b is None:
        return None
    if op == "minus":
        return round(a - b, 2)
    if op == "plus":
        return round(a + b, 2)
    return round(a / b * 100, 1) if b else None          # percent


def _shift(period: str, months: int) -> str:
    y, m = int(period[:4]), int(period[5:7])
    n = y * 12 + (m - 1) + months
    return f"{n // 12:04d}-{n % 12 + 1:02d}"


def _period_grid(db, spec, b, period: str | None = None) -> dict:
    """One month of the grid: per active row its stored numbers (or what they
    are pre-filled with, marked so), its computed columns, and the totals."""
    period = period or datetime.date.today().isoformat()[:7]
    rows = [r for r in db.tab_rows(set_key(spec.name, b.rows_set), 5000)
            if not b.active_field or (r.get("data") or {}).get(b.active_field) is not False]
    entries = db.tab_rows(set_key(spec.name, b.set), 20000)
    def by_row(p):
        return {str((e.get("data") or {}).get("row")): e for e in entries
                if (e.get("data") or {}).get("period") == p}
    now, last = by_row(period), by_row(_shift(period, -1))
    out, totals = [], {c: 0.0 for c in b.columns}
    for r in rows:
        rd = r.get("data") or {}
        e = now.get(r["id"])
        ed = (e or {}).get("data") or {}
        values, filled = {}, {}
        for c in b.columns:
            v = _num_or_none(ed.get(c))
            if v is None and c in b.defaults:
                v, filled[c] = _num_or_none(rd.get(b.defaults[c])), True
            elif v is None and r["id"] in last:
                v, filled[c] = _num_or_none((last[r["id"]].get("data") or {}).get(c)), True
            values[c] = v
            totals[c] += v or 0
        for k in b.computed:
            values[k.key] = _compute(k.op, values.get(k.of[0]), values.get(k.of[1]))
        out.append({"id": r["id"], "label": str(rd.get(b.label_field) or ""), "entry": (e or {}).get("id"),
                    "data": rd,
                    "values": values, "filled": filled, "note": str(ed.get(b.note) or "") if b.note else None})
    total_values = {c: round(v, 2) for c, v in totals.items()}
    for k in b.computed:
        total_values[k.key] = _compute(k.op, total_values.get(k.of[0]), total_values.get(k.of[1]))
    fields = {f.key: f for f in spec.fields_of(b.set)}
    cols = [{"key": c, "label": fields[c].label, "computed": False} for c in b.columns] + \
        [{"key": k.key, "label": k.label or k.key.replace("_", " ").capitalize(), "computed": True}
         for k in b.computed]
    return {"period": period, "rows": out, "columns": cols, "colour": b.colour, "note": b.note, "bars": b.bars,
            "editable": b.editable, "rows_set": b.rows_set, "label_field": b.label_field,
            "active_field": b.active_field,
            # switched-off rows, for Edit only (to switch one back on): never in a total
            "inactive": [{"id": r["id"], "label": str((r.get("data") or {}).get(b.label_field) or ""),
                          "data": r.get("data") or {}}
                         for r in db.tab_rows(set_key(spec.name, b.rows_set), 5000)
                         if b.editable and b.active_field and (r.get("data") or {}).get(b.active_field) is False],
            "currency": spec.settings.currency,
            "totals": total_values if b.totals else None}


def _time_chart(db, spec, b, today: datetime.date | None = None) -> dict:
    """Per series, its sum in each of the last `months` months (oldest first)."""
    this = (today or datetime.date.today()).isoformat()[:7]
    months = [_shift(this, -n) for n in range(b.months - 1, -1, -1)]
    sums = {k: dict.fromkeys(months, 0.0) for k in b.series}
    for r in db.tab_rows(set_key(spec.name, b.set), 20000):
        d = r.get("data") or {}
        m = str(d.get(b.period_field) or "")[:7]
        if m in sums[b.series[0]]:
            for k in b.series:
                sums[k][m] += _num_or_none(d.get(k)) or 0
    labels = {f.key: f.label for f in spec.fields_of(b.set)}
    return {"months": months, "style": b.style,
            "series": [{"key": k, "label": labels.get(k, k), "values": [round(sums[k][m], 2) for m in months]}
                       for k in b.series]}


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.2f}"


def _flags(db, spec, b, today: datetime.date | None = None) -> dict:
    """What stands out in a period grid's months, from its STORED actuals
    (a budget not stored falls back to the row's default). Each section is a
    fixed computation (spec.FLAG_CHECKS); its lines say which row, what and
    how much. The window ends at the latest month with an actual."""
    g = next(x for x in spec.blocks if x.type == "period_grid" and x.id == b.grid)
    this = (today or datetime.date.today()).isoformat()[:7]
    window = [_shift(this, -n) for n in range(b.months - 1, -1, -1)]
    rows = [r for r in db.tab_rows(set_key(spec.name, g.rows_set), 5000)
            if not g.active_field or (r.get("data") or {}).get(g.active_field) is not False]
    label = {r["id"]: str((r.get("data") or {}).get(g.label_field) or "") for r in rows}
    default = {r["id"]: _num_or_none((r.get("data") or {}).get(g.defaults.get(b.budget, ""))) for r in rows}
    cell: dict[tuple, tuple] = {}              # (row, month) -> (budget, actual), actual stored
    for e in db.tab_rows(set_key(spec.name, g.set), 20000):
        d = e.get("data") or {}
        row, month = str(d.get("row") or ""), str(d.get("period") or "")
        actual = _num_or_none(d.get(b.actual))
        if row in label and month in window and actual is not None:
            budget = _num_or_none(d.get(b.budget))
            cell[(row, month)] = (default.get(row) if budget is None else budget, actual)
    filled = [m for m in window if any((r, m) in cell for r in label)]
    if not filled:
        return {"latest": None, "sections": [], "currency": spec.settings.currency}
    latest = filled[-1]
    window = window[:window.index(latest) + 1]
    over = {k: round(a - bud, 2) for k, (bud, a) in cell.items() if bud is not None and a > bud}
    sections = []
    for check in b.checks:
        lines = []
        if check == "over_running":
            for r in label:
                run, spent = 0, 0.0
                for m in reversed(window):
                    if (r, m) not in over:
                        break
                    run, spent = run + 1, spent + over[(r, m)]
                if run >= 2:
                    lines.append({"label": label[r], "detail": f"over budget {run} months running",
                                  "amount": round(spent, 2), "tone": "over", "_sort": (-run, -spent)})
            lines.sort(key=lambda x: x["_sort"])
            title = "Over budget two months or more running"
        elif check == "biggest_over":
            worst = sorted(over.items(), key=lambda kv: (-kv[1], kv[0][1]))[:b.top]
            lines = [{"label": label[r], "detail": m, "amount": v, "tone": "over"} for (r, m), v in worst]
            title = "Biggest overspends"
        else:
            recent, before = window[-3:], window[-6:-3]
            def spent(months, rs):
                return round(sum(cell[(r, m)][1] for r in rs for m in months if (r, m) in cell), 2)
            moves = [("", spent(recent, label), spent(before, label))]
            moves += sorted(((r, spent(recent, [r]), spent(before, [r])) for r in label),
                            key=lambda x: -abs(x[1] - x[2]))[:b.top]
            for r, now, was in moves:
                if r and now == was:
                    continue
                change = round(now - was, 2)
                pct = f" ({change / was * 100:+.0f}%)" if was else ""
                lines.append({"label": label[r] if r else "Total", "amount": change,
                              "detail": f"last 3 months {_fmt(now)} against {_fmt(was)} the 3 before{pct}",
                              "tone": "over" if change > 0 else "under" if change < 0 else ""})
            title = "Last 3 months against the 3 before"
        sections.append({"key": check, "title": title,
                         "lines": [{k: v for k, v in x.items() if k != "_sort"} for x in lines]})
    return {"latest": latest, "sections": sections, "currency": spec.settings.currency}


def _session_totals(db, spec, b, period: str = "week", picked: list[int] | None = None) -> dict:
    """The timers' totals over a period and the timers picked on screen
    (features/timer/totals.py): the periods to pick from, the active timers to
    tick, the four totals, today's line (the old top bar) and, when the block
    exports, the CSV text."""
    from assistant.features.timer import totals
    days = TOTAL_PERIODS[period][1]
    timers = db.get_timers(include_archived=False)
    known = {t["id"] for t in timers}
    chosen = {i for i in (picked or []) if i in known}
    out = {"periods": [{"key": k, "label": lab} for k, (lab, _d) in TOTAL_PERIODS.items()],
           "period": period, "picked": sorted(chosen),
           "timer_list": [{"id": t["id"], "title": str(t.get("title") or ""),
                       "color": c if re.fullmatch(r"#[0-9a-fA-F]{6}", c := str(t.get("color") or "")) else ""}
                      for t in timers],
           **totals.totals(db, days, chosen), "today": totals.today(db),
           # read at: a session still running is counted up to now, and a screen adds
           # the time since for each one `ticking`, so the totals keep up with its card
           "as_of": time.time()}
    if b.export:
        out["csv"] = totals.to_csv(db, days, chosen)
        out["filename"] = "timer_export.csv"
    return out


def _pick_queue(db, spec, b) -> dict:
    """The next batch of a queue: per item its text (and `answer`, shown
    before the options when the queue reveals), what a pick sends (`send`,
    plus the option under `pick_key`, as `option_values` maps it), the
    options, and the actions a pick and a re-learn run."""
    q = QUEUES[b.source]
    if q["kind"] == "flashcards":
        return {**_flash_queue(b.size), "pick": q["pick"], "again": q["again"]}
    from assistant.features.teach.routes import label_queue
    got = label_queue(q["kind"], b.size)
    return {"items": [{"id": i.get("id"), "text": str(i.get("text") or ""), "suggestion": i.get("suggestion"),
                       "send": {"kind": q["kind"], "text": str(i.get("text") or ""), "current": i.get("current")}}
                      for i in got["items"]],
            "options": [str(o) for o in got["options"]], "pick_key": "label", "reveal": False,
            "remaining": got["remaining"], "labelled": got["labelled"], "kind": q["kind"],
            "pick": q["pick"], "again": q["again"]}


#: the card types a described study session draws (text only)
_TEXT_CARDS = ("basic", "typed", "mc", "cloze")


def _card_sides(card: dict, item: str) -> tuple[str, str]:
    """A text card's question and answer for one of its study items."""
    from assistant.features.flashcards.cardformat import CLOZE
    kind = card.get("type")
    if kind == "cloze":
        n = int(item[1:] or 0) if item.startswith("c") and item[1:].isdigit() else 0
        count = iter(range(1000))
        ask = CLOZE.sub(lambda m: "[...]" if next(count) == n else m.group(1), card.get("text") or "")
        return ask, CLOZE.sub(lambda m: m.group(1), card.get("text") or "")
    if kind == "mc":
        return (f"{card.get('question') or ''}\n" + " / ".join(card.get("choices") or [])), str(card.get("answer") or "")
    back = card.get("back") if kind == "basic" else card.get("answer")
    front = str(card.get("front") or "")
    return (str(back or ""), front) if item == "rev" else (front, str(back or ""))


def _flash_queue(size: int) -> dict:
    from assistant.features.flashcards.store import FlashcardStore
    store = FlashcardStore()
    ids = [x["id"] for sub in store.library() if not sub.get("archived")
           for x in sub.get("sets") or [] if not x.get("archived")]
    queue = store.study(ids, mode="smart", types=list(_TEXT_CARDS), limit=size) if ids else []
    items = []
    for e in queue:
        ask, answer = _card_sides(e.get("card") or {}, str(e.get("item") or ""))
        items.append({"id": f"{e['card_id']}:{e.get('item') or ''}", "text": ask, "answer": answer,
                      "suggestion": e.get("set"), "send": {"card_id": e["card_id"], "item": e.get("item") or ""}})
    return {"items": items, "options": ["Again", "Hard", "Good", "Easy"], "option_values": [1, 2, 3, 4],
            "pick_key": "grade", "reveal": True, "remaining": 0, "labelled": 0, "kind": "flashcards"}


def _chat(db, spec, b) -> dict:
    from assistant.features.ask import view as ask
    return ask.view(db, spec, b)


def _daily_line(db, spec, b) -> dict:
    return daily_line.view(db, spec, b)


#: block type -> what the server resolves for it. A block with no entry reads
#: nothing (heading, text, button).
RESOLVERS = {"form": _form, "create": _create, "photo_sources": _photo_sources, "face_search": _face_search, "photo_search": _photo_search, "who_is_this": _who_is_this, "list": _list, "stat": _stat, "text_pair": _text_pair, "day_marks": _day_marks,
             "table": _table, "cards": _cards, "apply": _apply, "list_editor": _list_editor,
             "query_table": _query_table, "period_grid": _period_grid,
             "time_chart": _time_chart, "flags": _flags, "pick_queue": _pick_queue, "daily_line": _daily_line,
             "session_totals": _session_totals, "chat": _chat, "grid": _grid, "drop": _drop}


def tab_key(name: str) -> str:
    """A person's tab in the `features:` visibility map: prefixed, so a tab
    can never share a key with a built-in feature."""
    return f"tab:{name}"


def catalog_builtin_names() -> set[str]:
    return {sp.name for sp in catalog.bundled()[0]}


def _reading_block(name: str, block_id: str):
    """(a person's tab, its corpus text_pair named `block_id`), or (None, None)."""
    spec = get_db().custom_tab(name)
    b = next((x for x in (spec.blocks if spec else []) if x.type == "text_pair" and x.id == block_id
              and x.source == "corpus"), None)
    return (spec, b) if b is not None else (None, None)


def built(db, spec: TabSpec) -> TabSpec:
    """A description with its `each` switches built from what there is now
    (Tasks: one option per to-do list, `features/tasks/tab_lists.py`)."""
    if any(getattr(b, "each", "") == "todo_lists" for b in spec.blocks):
        from assistant.features.tasks.tab_lists import expand
        return expand(db, spec)
    return spec


def view(db, spec: TabSpec) -> dict:
    """The description, and per block what it reads (`RESOLVERS`)."""
    spec = built(db, spec)
    data = {}
    for i, b in enumerate(spec.blocks):
        resolve = RESOLVERS.get(b.type)
        data[b.id or str(i)] = resolve(db, spec, b) if resolve else {}
    return {"tab": spec.model_dump(), "data": data}


#: blocks the screen may ask again with what was picked on it
_QUERYABLE = ("query_table", "period_grid", "pick_queue", "cards", "session_totals", "text_pair", "daily_line",
              "chat")


def _start_day(said: str, b, now=None) -> str:
    """A plan's start as sent: a date, or "today" / "tomorrow" read as the
    READING's day, which turns over at its `turnover` hour, not at midnight.
    Gil chose Today at 00:02 and the phone sent the calendar date, a day
    ahead of the reading, so it said "Starts Sunday" (2026-12-06)."""
    if said in ("today", "tomorrow"):
        day = reading.reading_day(now or datetime.datetime.now(), b.turnover)
        return (day + datetime.timedelta(days=1 if said == "tomorrow" else 0)).isoformat()
    return said


def _sections_of(root, b, work: str) -> list[str]:
    """A book's sections as the reading names them (chapters, or amudim as 2a, 2b)."""
    if root is None:
        return []
    f = reading.find(root, b.left, work)
    return [reading.label(sec, b.numbering) for sec, _ in reading.sections(f)] if f is not None else []


def register(app) -> None:
    @app.get("/library")
    def library_search():
        """Search the texts folder by name (and the folders a work sits in):
        the works holding every word, the work before its commentaries."""
        root = reading.corpus_root()
        if root is None:
            return jsonify({"works": [], "folder": False})
        q = str(request.args.get("q") or "")[:200]
        return jsonify({"works": library.search(root, q), "folder": True})

    @app.get("/library/browse")
    def library_browse():
        """One level of the texts folder: its folders, each with its Hebrew
        name and how many works it holds, and the works in it."""
        root = reading.corpus_root()
        if root is None:
            return jsonify({"path": "", "folders": [], "works": [], "folder": False})
        got = library.browse(root, str(request.args.get("path") or "")[:500])
        if got is None:
            return _err("No such folder in the texts folder.", 404)
        return jsonify({**got, "folder": True})

    @app.get("/tabs/<name>/reading/<block_id>")
    def tabs_reading_plan(name: str, block_id: str):
        """A daily reading's plan, for the screen that builds it: its parts in
        order, each a book (with its Hebrew name) read from a section to a
        section, with the book's sections to pick from; and the day it starts.
        `works` and `begin` are the same plan in the older shape."""
        spec, b = _reading_block(name, block_id)
        if b is None:
            return _err("no such reading", 404)
        root = reading.corpus_root()
        he = library.titles(root)[0] if root else {}
        parts = [{"work": w, "he": he.get(w, ""), "first": f, "last": t,
                  "sections": _sections_of(root, b, w)} for w, f, t in reading.plan_parts(b)]
        return jsonify({"parts": parts, "works": [{"name": p["work"], "he": p["he"]} for p in parts],
                        "begin": parts[0]["first"] if parts else "", "start": b.start, "numbering": b.numbering,
                        "chapters": parts[0]["sections"] if parts else [], "languages": [b.left, b.right]})

    @app.get("/tabs/<name>/reading/<block_id>/sections")
    def tabs_reading_sections(name: str, block_id: str):
        """One book's sections as this reading names them, for a part's From and To."""
        spec, b = _reading_block(name, block_id)
        if b is None:
            return _err("no such reading", 404)
        work = str(request.args.get("work") or "")[:120]
        root = reading.corpus_root()
        if root is None or reading.find(root, b.left, work) is None:
            return _err("That book is not in the texts folder.", 404)
        return jsonify({"work": work, "sections": _sections_of(root, b, work)})

    @app.post("/tabs/<name>/reading/<block_id>")
    def tabs_reading_plan_save(name: str, block_id: str):
        """Save a daily reading's plan from the screen: `parts`, the books in
        order, each from a section to a section (a book may come more than
        once), and the day it starts. The older shape (`works`, the first read
        from `begin`) is still taken. Only a person's own tab; checked as any
        description is, and every book must be in the texts folder."""
        spec, b = _reading_block(name, block_id)
        if b is None:
            return _err("no such reading", 404)
        if spec.name in catalog_builtin_names():
            return _err("a built-in tab's reading is not changed here")
        body = _body()
        parts = body.get("parts")
        if parts is None and isinstance(body.get("works"), list):
            works = body["works"]
            parts = [{"work": w, "first": str(body.get("begin") or "") if i == 0 else "", "last": ""}
                     for i, w in enumerate(works)]
        if not isinstance(parts, list) or not parts or not all(
                isinstance(p, dict) and isinstance(p.get("work"), str) and p["work"].strip() for p in parts):
            return _err("parts is a list of books, each {work, first, last}, the first read now")
        clean = [{"work": str(p["work"]).strip(), "first": str(p.get("first") or "").strip(),
                  "last": str(p.get("last") or "").strip()} for p in parts]
        root = reading.corpus_root()
        if root is not None:
            missing = [p["work"] for p in clean if reading.find(root, b.left, p["work"]) is None]
            if missing:
                return _err(f"Not in the texts folder: {missing[0][:120]}")
        raw = spec.model_dump()
        for blk in raw["blocks"]:
            if blk.get("id") == block_id:
                blk["parts"] = clean
                # the older fields mirror the plan, for anything that still reads them
                blk["work"], blk["then"] = clean[0]["work"], [p["work"] for p in clean[1:]]
                blk["begin"] = clean[0]["first"]
                if body.get("start"):
                    blk["start"] = _start_day(str(body["start"]), b)
        try:
            new = TabSpec.model_validate(raw)
        except ValidationError as e:
            return _err(_why(e))
        nb = next(x for x in new.blocks if getattr(x, "id", "") == block_id)
        if root is not None:
            got = reading.today(root, nb, 0)
            if not got["items"] and any(x in str(got.get("heading") or "")
                                        for x in ("is not a ", "not in the texts folder")):
                return _err(str(got["heading"]))        # a From or To the book does not have
        get_db().save_custom_tab(new)
        return jsonify({"saved": True})

    @app.get("/library/<lang>/<path:work>")
    def library_text(lang: str, work: str):
        """One work's text in one language, found by name (never a path), for
        a phone to keep (Settings > Books on this phone)."""
        root = reading.corpus_root()
        if root is None:
            return _err("No texts folder is set on this computer.", 404)
        f = reading.find(root, lang, work[:120])
        if f is None:
            return _err("That work is not in the texts folder in that language.", 404)
        if f.stat().st_size > library.MAX_BYTES:
            return _err("That work is too large to send.", 413)
        return Response(f.read_bytes(), mimetype="text/plain; charset=utf-8")

    @app.get("/tabs")
    def tabs_list():
        """Every tab of the person's, each with `visible`: a hidden tab is
        still LISTED, so Settings can offer its switch (Settings ▸ Tabs lists
        every tab by itself, a new one included)."""
        from assistant.features import settings as visibility
        good, skipped = get_db().custom_tabs()
        return jsonify({"tabs": [{**s.model_dump(), "visible": visibility.is_visible(tab_key(s.name))}
                                 for s in good],
                        "skipped": skipped})

    @app.patch("/tabs/<name>/visible")
    def tabs_visible(name: str):
        """Show or hide one of the person's tabs, in the same `features:` map
        the built-in tabs' switches use (key `tab:<name>`), so every device
        reads one answer."""
        from assistant.features import settings as visibility
        if get_db().custom_tab(name) is None:
            return _err("no such tab", 404)
        body = _body()
        if not isinstance(body.get("visible"), bool):
            return _err("'visible' must be true or false")
        visibility.set_visible(tab_key(name), body["visible"])
        return jsonify({"name": name, "visible": body["visible"]})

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

    @app.post("/tabs/preview")
    def tabs_preview():
        # Read only: nothing is saved, and the blocks read only what a saved
        # tab of this name would. A built-in's shipped name is allowed here so
        # the editor can show one (it never saves one).
        try:
            spec = TabSpec.model_validate(_body(), context={"builtin": True})
        except ValidationError as e:
            return _err(_why(e))
        return jsonify(view(get_db(), spec))

    @app.get("/tabs/<name>/view")
    def tabs_view(name: str):
        db = get_db()
        spec = catalog.find(db, name)       # a built-in's shipped file, or the user's row
        return jsonify(view(db, spec)) if spec else _err("no such tab", 404)

    @app.post("/tabs/<name>/blocks/<block_id>/query")
    def tabs_block_query(name: str, block_id: str):
        # A query table re-read with what was picked on screen. Only the
        # block's own dimensions; the queries themselves are fixed.
        spec = catalog.find(get_db(), name)
        spec = built(get_db(), spec) if spec else spec
        b = next((x for x in (spec.blocks if spec else [])
                  if x.type in _QUERYABLE and x.id == block_id), None)
        if b is None:
            return _err("no such table", 404)
        if b.type == "cards":                          # one item's detail list
            body = _body()
            item, name = str(body.get("item") or ""), str(body.get("detail") or "")
            numeric = b.source in ("timers", "counters", "courses", "todos")
            if name not in b.details or not (item.isdigit() if numeric else re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", item)):
                return _err("that card has no such detail")
            return jsonify(_detail(get_db(), b.source, int(item) if numeric else item, name))
        if b.type == "pick_queue":                     # the next batch
            return jsonify(_pick_queue(get_db(), spec, b))
        body = _body()
        if b.type == "chat":                           # open, send, new, delete, settings (features/ask/view.py)
            from assistant.features.ask import view as ask
            try:
                return jsonify(ask.act(get_db(), spec, b, body))
            except ValueError as e:
                return _err(str(e))
        if b.type == "daily_line":                     # Shuffle, Suggest, Accept, Reject
            if spec.name in catalog_builtin_names():
                return _err("a built-in tab keeps no lines")
            try:
                return jsonify(daily_line.act(get_db(), spec, b, body))
            except ValueError as e:
                return _err(str(e))
            except Exception as e:                     # noqa: BLE001 - the model is away or answered badly
                log.warning("daily line suggest failed: %s", e)
                return _err("The model could not write lines just now. Try again in a minute.", 503)
        if b.type == "text_pair":                      # another day's section (a missed day, read late)
            try:
                on = datetime.date.fromisoformat(str(body.get("date") or ""))
            except ValueError:
                return _err("date is a day, YYYY-MM-DD")
            return jsonify(_text_pair(get_db(), spec, b, on))
        if b.type == "session_totals":
            period, picked = str(body.get("period") or ""), body.get("timers")
            if period not in TOTAL_PERIODS:
                return _err("period is one of: " + ", ".join(TOTAL_PERIODS))
            if not isinstance(picked, list) or len(picked) > 500 \
                    or not all(isinstance(i, int) and not isinstance(i, bool) for i in picked):
                return _err("timers is a list of timer ids")
            return jsonify(_session_totals(get_db(), spec, b, period, picked))
        if b.type == "period_grid":
            period = str(body.get("period") or "")
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
                return _err("period is a month, YYYY-MM")
            return jsonify(_period_grid(get_db(), spec, b, period))
        group_by = str(body.get("group_by") or b.group_by)
        if group_by not in QUERY_SOURCES[b.source]["dimensions"] and group_by != "all":
            return _err("that is not something this table groups by")
        where = body.get("where") if isinstance(body.get("where"), dict) else {}
        try:
            return jsonify(_query_table(get_db(), spec, b, group_by, where))
        except ValueError as e:
            return _err(str(e))

    def _set_of(spec):
        """The record set a request names (?set=), checked against the tab's."""
        rs = str(request.args.get("set") or "")
        if rs and rs not in spec.sets:
            raise ValueError("that tab has no such record set")
        return rs

    def _rows_target(db, name: str):
        """(spec, record set, None) for a rows route, or (None, "", the refusal)."""
        spec = db.custom_tab(name)
        if spec is None:
            return None, "", _err("no such tab", 404)
        try:
            return spec, _set_of(spec), None
        except ValueError as e:
            return None, "", _err(str(e))

    @app.get("/tabs/<name>/rows")
    def tabs_rows(name: str):
        db = get_db()
        _spec, rs, refused = _rows_target(db, name)
        if refused:
            return refused
        return jsonify({"rows": db.tab_rows(set_key(name, rs))})

    @app.post("/tabs/<name>/rows")
    def tabs_add_row(name: str):
        db = get_db()
        spec, rs, refused = _rows_target(db, name)
        if refused:
            return refused
        try:
            data = check_row(spec, _body().get("data", {}), record_set=rs)
        except ValueError as e:
            return _err(str(e))
        return jsonify(db.add_tab_row(set_key(name, rs), data)), 201

    @app.patch("/tabs/<name>/rows/<row_id>")
    def tabs_update_row(name: str, row_id: str):
        db = get_db()
        spec, rs, refused = _rows_target(db, name)
        if refused:
            return refused
        try:
            data = check_row(spec, _body().get("data", {}), partial=True, record_set=rs)
        except ValueError as e:
            return _err(str(e))
        got = db.update_tab_row(set_key(name, rs), row_id, data)
        return jsonify(got) if got else _err("no such record", 404)

    @app.delete("/tabs/<name>/rows/<row_id>")
    def tabs_delete_row(name: str, row_id: str):
        db = get_db()
        _spec, rs, refused = _rows_target(db, name)
        if refused:
            return refused
        if not db.delete_tab_row(set_key(name, rs), row_id):
            return _err("no such record", 404)
        return jsonify({"deleted": row_id})
