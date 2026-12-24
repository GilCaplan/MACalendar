"""A renderer's way to the server (T9b): the tab list, a tab's view, and the
named actions, as HTTP calls. No Qt here, so every desktop renderer and the
editor share it, and it is testable against the Flask test client.

**Which server.** One brain (Gil, 2026-12-01): on a replica (`sync.hub` set)
a tab is read and written on the HUB, as the phone does, through
`client_route.hub_for_commands`. When the hub could
not be CONNECTED to, the call goes to this machine's own API instead: nothing
was sent, and a tab's records are calendar rows that replicate, so a record
added here reaches the hub with the next sync rather than drifting.

**What a description can make it do.** Only the named actions
(`spec.ACTIONS`), each mapped here to one fixed route; a description never
supplies a path or a URL.
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
import uuid
from urllib.parse import quote

from assistant.playground.spec import UPLOADS

logger = logging.getLogger(__name__)

AWAY = "The assistant isn't answering right now."


class TabError(Exception):
    """A sentence for the person: the server's own refusal, or that it is away."""


#: each named delete (spec.DELETE_ACTIONS) and the route it already has: the item's id is appended
DELETE_ROUTES = {
    "todo.delete": "/todos", "event.delete": "/events", "timer.delete": "/timers",
    "counter.delete": "/counters", "course.delete": "/courses", "assignment.delete": "/assignments",
    "plan.delete": "/plans", "workout_template.delete": "/workout/templates",
    "workout_session.delete": "/workout/sessions", "ranker.delete": "/ranker/history",
    "flashcard_set.delete": "/flashcards/sets", "jude_chat.delete": "/jude/chats",
    "timer_session.delete": "/timer_sessions", "counter_press.delete": "/counter_presses",
    "counter_payout.delete": "/counter_payouts", "tag.delete": "/tags",
    "todo_list.delete": "/todos/lists", "ranker_recipe.delete": "/ranker/presets",
}


def instant(text, label: str) -> str:
    """'YYYY-MM-DD HH:MM' as typed, as an ISO instant in this machine's zone."""
    t = str(text or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", t):
        raise ValueError(f"{label} is a date and a time, YYYY-MM-DD HH:MM.")
    try:
        return datetime.datetime.fromisoformat(t.replace("T", " ")).astimezone().isoformat()
    except ValueError:
        raise ValueError(f"{label} is a date and a time, YYYY-MM-DD HH:MM.") from None


def _amount(v, label: str) -> float:
    try:
        n = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{label} is a number.") from None
    if n < 0 or n != n:
        raise ValueError(f"{label} is a number, zero or more.")
    return n


def _detail_row(action: str, values: dict, rid) -> tuple[str, str, dict]:
    """A detail row added or changed (spec.DETAIL_ROWS): each value checked."""
    v = dict(values or {})
    rid = quote(str(rid if rid is not None else ""), safe="")
    if not rid:
        raise ValueError("not an action a tab may take")
    body: dict = {}
    if action == "counter_payout.update":
        if v.get("payout_at"):
            body["payout_at"] = instant(v["payout_at"], "Paid")
        if v.get("amount") not in (None, ""):
            body["amount"] = _amount(v["amount"], "Amount")
        if "note" in v:
            body["note"] = " ".join(str(v.get("note") or "").split())[:200]
        return "PATCH", f"/counter_payouts/{rid}", body
    if action in ("counter_press.update", "counter_press.create"):
        if v.get("pressed_at"):
            body["pressed_at"] = instant(v["pressed_at"], "When")
        if v.get("delta") not in (None, ""):
            try:
                body["delta"] = int(float(v["delta"]))
            except (TypeError, ValueError):
                raise ValueError("Count is a whole number.") from None
        if "label" in v:
            body["label"] = " ".join(str(v.get("label") or "").split())[:200]
        if action == "counter_press.create":
            if v.get("amount") not in (None, ""):
                body["amount"] = _amount(v["amount"], "Worth")
            body.setdefault("delta", 1)
            return "POST", f"/counters/{rid}/press", body
        return "PATCH", f"/counter_presses/{rid}", body
    for key, label in (("start_time", "Started"), ("end_time", "Ended")):
        if v.get(key):
            body[key] = instant(v[key], label)
    if "notes" in v:
        body["notes"] = str(v.get("notes") or "")[:2000]
    if body.get("start_time") and body.get("end_time") and body["end_time"] < body["start_time"]:
        raise ValueError("It ends before it starts.")
    if action == "timer_session.create":
        if not body.get("start_time"):
            raise ValueError("A session needs when it started.")
        return "POST", f"/timers/{rid}/sessions", body
    return "PATCH", f"/timer_sessions/{rid}", body


def _subtask(action: str, values: dict, row_id) -> tuple[str, str, dict | None]:
    """A task's step (spec.DETAIL_ROWS todos.subtasks): an add carries the
    task's id, the rest a row id "<to-do id>.<step id>"."""
    if action == "subtask.create":
        if not re.fullmatch(r"\d+", str(row_id or "")):
            raise ValueError("not an action a tab may take")
        title = " ".join(str(values.get("title") or "").split())[:200]
        if not title:
            raise ValueError("A step needs a title.")
        return "POST", f"/todos/{row_id}/subtasks", {"title": title}
    m = re.fullmatch(r"(\d+)\.(\d+)", str(row_id or ""))
    if not m or action not in ("subtask.update", "subtask.toggle", "subtask.delete"):
        raise ValueError("not an action a tab may take")
    path = f"/todos/{m.group(1)}/subtasks/{m.group(2)}"
    if action == "subtask.delete":
        return "DELETE", path, None
    if action == "subtask.toggle":
        return "PATCH", path, {"toggle": True}
    title = " ".join(str(values.get("title") or "").split())[:200]
    if not title:
        raise ValueError("A step needs a title.")
    return "PATCH", path, {"title": title}


def attachment_row(row_id) -> tuple[str, str]:
    """A file row's id "<to-do id>.<file id>" as its two parts (the file id is
    the 32 hex characters the hub made)."""
    m = re.fullmatch(r"(\d+)\.([0-9a-f]{32})", str(row_id or ""))
    if not m:
        raise ValueError("pick a file")
    return m.group(1), m.group(2)


def due_date(choice: str, today: datetime.date | None = None) -> str:
    """A due pick as a day: today, tomorrow, this weekend (the coming Friday, the
    start of the weekend here), next week (the coming Sunday, its first day),
    or a day given as YYYY-MM-DD; "" for none or anything else."""
    today = today or datetime.date.today()
    choice = str(choice or "").strip()
    if choice == "today":
        return today.isoformat()
    if choice == "tomorrow":
        return (today + datetime.timedelta(days=1)).isoformat()
    if choice == "weekend":
        return (today + datetime.timedelta(days=(4 - today.weekday()) % 7)).isoformat()
    if choice == "next_week":
        return (today + datetime.timedelta(days=(6 - today.weekday()) % 7 or 7)).isoformat()
    try:
        return datetime.date.fromisoformat(choice).isoformat()
    except ValueError:
        return ""


def is_list_name(v) -> bool:
    """A to-do list's name as stored (Today, General, Ideas, or one a person made)."""
    from assistant.db.todo_lists import NAME_RE
    return isinstance(v, str) and bool(NAME_RE.match(v))


def todo_details(values: dict) -> dict:
    """An Add task form's choices, each checked; anything else is left out."""
    out: dict = {}
    if is_list_name(values.get("list_name")):     # which lists there are, the server checks
        out["list_name"] = values["list_name"]
    if values.get("priority") in ("none", "low", "medium", "high"):
        out["priority"] = values["priority"]
    if day := due_date(values.get("due") or ""):
        out["due_date"] = day
    raw = values.get("tags") or []
    tags = raw.split(",") if isinstance(raw, str) else raw if isinstance(raw, list) else []
    tags = [t.strip().lstrip("#")[:40] for t in tags if isinstance(t, str) and t.strip()]
    if tags:
        out["tags"] = list(dict.fromkeys(tags))[:10]
    try:
        q = int(values.get("quantity") or 0)
    except (TypeError, ValueError):
        q = 0
    if 1 < q <= 999:
        out["quantity"] = q
    return out


def photo_options(raw) -> dict:
    """A photo search's More options, the ones set, each of its shape (the
    hub checks them again: which people and folders exist, the dates' order)."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for key in ("date_from", "date_to"):
        v = str(raw.get(key) or "").strip()
        if v:
            out[key] = datetime.date.fromisoformat(v).isoformat()
    for key, cap in (("people", 5), ("sources", 50), ("places", 3)):
        v = raw.get(key) or []
        v = [v] if isinstance(v, str) else v
        names = [" ".join(str(x).split())[:60] for x in v if str(x).strip()][:cap]
        if names:
            out[key] = names
    if raw.get("people_mode") in ("all", "any") and out.get("people"):
        out["people_mode"] = raw["people_mode"]
    if raw.get("sort") in ("newest", "oldest"):
        out["sort"] = raw["sort"]
    return out


def _block_query_body(values: dict) -> dict:
    """What a block.query sends, told apart by the keys the block filled in."""
    if "do" in values:                                 # a daily line's Shuffle, Suggest, Accept
        body = {"do": str(values.get("do") or "")[:10], "group": str(values.get("group") or "")[:60]}
        if isinstance(values.get("count"), int):
            body["count"] = values["count"]
        for k, cap in (("id", 64), ("text", 200), ("set", 10)):
            if values.get(k):
                body[k] = str(values[k])[:cap]
        if str(values.get("prompt") or "").strip():
            body["prompt"] = " ".join(str(values["prompt"]).split())[:200]
        ids = values.get("ids")
        if ids == "all" or isinstance(ids, list):
            body["ids"] = ids if ids == "all" else [str(i)[:64] for i in ids[:200]]
        return body
    if "detail" in values:                             # a card's detail list
        return {"item": str(values.get("item") or "")[:64], "detail": str(values.get("detail") or "")[:20]}
    if "timers" in values:                             # a session_totals' period and timers
        picked = values.get("timers") if isinstance(values.get("timers"), list) else []
        return {"period": str(values.get("period") or "")[:10],
                "timers": [int(i) for i in picked[:500] if str(i).isdigit()]}
    if "date" in values:                               # another day's reading
        return {"date": str(values.get("date") or "")[:10]}
    if "period" in values:
        return {"period": str(values.get("period") or "")[:7]}
    where = values.get("where") if isinstance(values.get("where"), dict) else {}
    return {"group_by": str(values.get("group_by") or ""), "where": {str(k): str(v) for k, v in where.items()}}


def upload_part(action: str, name: str) -> str:
    """Which part of an upload a file goes as, by its kind; "" = refused."""
    ext = os.path.splitext(str(name or ""))[1].lower().lstrip(".")
    return next((part for part, kinds in UPLOADS.get(action, {}).get("parts", {}).items() if ext in kinds), "")


def upload_parts(action: str, files: list) -> list:
    """[(part, (name, bytes))] for requests' `files`; TabError when there is
    nothing to send or a file is of a kind the action does not take."""
    if action not in UPLOADS:
        raise TabError("That is not something a tab can send.")
    out, refused = [], []
    for name, data in files:
        part = upload_part(action, name)
        if not part:
            refused.append(os.path.basename(str(name)))
        else:
            out.append((part, (os.path.basename(str(name)), bytes(data))))
    if refused:
        kinds = ", ".join("." + k for ks in UPLOADS[action]["parts"].values() for k in ks)
        raise TabError(f"Can't read {', '.join(refused)}: it takes {kinds}.")
    if not out:
        raise TabError("Nothing to send.")
    return out


def request_for(tab: str, action: str, values: dict | None = None,
                row_id: str | int | None = None, record_set: str = "") -> tuple[str, str, dict | None]:
    """(method, path, body) for a named action. ValueError for anything else.
    `record_set` picks which of the tab's record sets a rows.* action writes."""
    if action.startswith("rows.") and record_set:
        method, path, body = request_for(tab, action, values, row_id)
        return method, f"{path}?set={quote(str(record_set), safe='')}", body
    values = dict(values or {})
    t = quote(str(tab), safe="")
    rid = quote(str(row_id if row_id is not None else ""), safe="")
    if action == "rows.add":
        return "POST", f"/tabs/{t}/rows", {"data": values}
    if action == "rows.update" and rid:
        return "PATCH", f"/tabs/{t}/rows/{rid}", {"data": values}
    if action == "rows.delete" and rid:
        return "DELETE", f"/tabs/{t}/rows/{rid}", None
    if action in ("course.update", "assignment.update") and rid:
        source = "courses" if action == "course.update" else "assignments"
        return "PATCH", f"/{source}/{rid}", item_settings(source, values)
    if action in ("course.up", "course.down") and rid:
        return "POST", f"/courses/{rid}/move", {"by": -1 if action == "course.up" else 1}
    if action == "course.clear_completed" and rid:
        return "DELETE", f"/assignments/completed?course_id={rid}", None
    if action == "assignment.to_event" and rid:
        return "POST", f"/assignments/{rid}/event", {}
    if action == "counter.reset" and rid:
        return "POST", f"/counters/{rid}/reset", {}
    if action in ("timer_session.create", "timer_session.update", "counter_press.update", "counter_press.create",
                  "counter_payout.update"):
        return _detail_row(action, values, rid)
    if action == "timer_session.split" and rid:
        return "POST", f"/timer_sessions/{rid}/split", {}
    if action in DELETE_ROUTES and rid:
        return "DELETE", f"{DELETE_ROUTES[action]}/{rid}", None
    if action.startswith("subtask."):
        return _subtask(action, values, row_id)
    if action == "todo.link":
        # a link row's id names both: "<to-do id>.<event id>"
        m = re.fullmatch(r"(\d+)\.(\d+)", str(row_id or ""))
        if not m:
            raise ValueError("pick an event to link")
        return "PUT", f"/todos/{m.group(1)}/link", {"event_id": int(m.group(2))}
    if action == "tag.create":
        name = str(values.get("title") or "").strip()[:60]
        if not name:
            raise ValueError("A tag needs a name.")
        return "POST", "/tags", {"name": name}
    if action == "todo_list.create":
        label = " ".join(str(values.get("title") or "").split())[:30]
        if not label:
            raise ValueError("A list needs a name.")
        return "POST", "/todos/lists", {"label": label, "dated": bool(values.get("dated", True)),
                                        "surprise": bool(values.get("surprise", False))}
    if action == "todo_list.update" and rid:
        out = item_settings("todo_lists", values)
        if "title" in out:
            out["label"] = out.pop("title")
        return "PATCH", f"/todos/lists/{rid}", out
    if action in ("todo_list.up", "todo_list.down") and rid:
        return "POST", f"/todos/lists/{rid}/move", {"by": -1 if action == "todo_list.up" else 1}
    if action == "todo.surprise":
        lst = values.get("list")
        if not is_list_name(lst):
            raise ValueError("Surprise me names a list.")
        return "POST", f"/todos/lists/{lst}/surprise", {}
    if action == "tag.mode" and rid:
        # tag mode on (every new task gets this tag) or, when it is on, off
        name = "" if values.get("on") else str(row_id)[:60]
        return "PATCH", "/config", {"todo": {"auto_tag": name}}
    if action.startswith("tag_suggestion.") and rid:
        name = str(row_id)[:60]
        if action == "tag_suggestion.hide":
            return "POST", "/tags/suggestions/revise", {"name": name, "hidden": True}
        return "POST", "/tags/suggestions/revise", {"name": name, "accept": action == "tag_suggestion.accept"}
    if action == "todo.create":
        title = str(values.get("title") or "").strip()
        if not title:
            raise ValueError("A to-do needs a title.")
        body = {"title": title[:200], "source": "mac", "client_token": uuid.uuid4().hex}
        body.update(todo_details(values))
        return "POST", "/todos", body
    if action == "todo.toggle" and rid:
        return "PATCH", f"/todos/{rid}/toggle", {}
    if action in ("timer.create", "counter.create"):
        title = str(values.get("title") or "").strip()
        if not title:
            raise ValueError("It needs a title.")
        body = {"title": title[:200], "client_token": uuid.uuid4().hex}
        # the details a New form asks for, each checked; anything else is ignored
        if values.get("timer_type") in ("work", "personal") and action == "timer.create":
            body["timer_type"] = values["timer_type"]
        if values.get("direction") in ("owed_to_me", "i_owe"):
            body["direction"] = values["direction"]
        from assistant.playground.spec import NEW_COLOURS, NEW_CURRENCIES
        colour = str(values.get("color") or "").strip()
        if colour in NEW_COLOURS:
            body["color"] = NEW_COLOURS[colour]
        elif re.fullmatch(r"#[0-9a-fA-F]{6}", colour):     # a shade picked by hand
            body["color"] = colour.lower()
        if values.get("currency") in NEW_CURRENCIES:
            body["currency"] = values["currency"]
        rate_key = "hourly_rate" if action == "timer.create" else "price_per_unit"
        if values.get(rate_key) not in (None, ""):
            try:
                rate = float(values[rate_key])
            except (TypeError, ValueError):
                raise ValueError("The rate is a number.") from None
            if not 0 <= rate <= 1_000_000:
                raise ValueError("The rate is a number from 0 up.")
            body[rate_key] = rate
        return "POST", "/timers" if action == "timer.create" else "/counters", body
    if action == "event.create":
        title = str(values.get("title") or "").strip()
        day = str(values.get("date") or "").strip()
        start, end = (str(values.get(k) or "").strip() for k in ("start_time", "end_time"))
        try:
            day = datetime.date.fromisoformat(day).isoformat()
        except ValueError:
            raise ValueError("Day is a date, YYYY-MM-DD.") from None
        if not title or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in (start, end)):
            raise ValueError("An event needs a title, and its times as HH:MM.")
        if end < start:
            raise ValueError("It ends before it starts.")
        return "POST", "/events", {"title": title[:200], "date": day, "start_time": start, "end_time": end,
                                   "client_token": uuid.uuid4().hex}
    if action == "course.create":
        name = str(values.get("title") or "").strip()
        if not name:
            raise ValueError("A course needs a name.")
        return "POST", "/courses", {"name": name[:200], "number": str(values.get("number") or "").strip()[:40],
                                    "client_token": uuid.uuid4().hex}
    if action == "assignment.create":
        title = str(values.get("title") or "").strip()
        course = str(values.get("course_id") or "").strip()
        if not title or not course.isdigit():
            raise ValueError("An assignment needs a title and a course.")
        due = str(values.get("due_date") or "").strip()
        try:
            due = datetime.date.fromisoformat(due).isoformat() if due else ""
        except ValueError:
            raise ValueError("Due is a date, YYYY-MM-DD.") from None
        return "POST", "/assignments", {"title": title[:200], "course_id": int(course), "due_date": due,
                                        "client_token": uuid.uuid4().hex}
    if action == "flashcard.review":
        card, grade = str(values.get("card_id") or ""), values.get("grade")
        if not card.isdigit() or grade not in (1, 2, 3, 4):
            raise ValueError("A review needs the card and a grade, 1 to 4.")
        return "POST", "/flashcards/review", {"card_id": int(card), "item": str(values.get("item") or "")[:20],
                                              "grade": grade, "at": datetime.datetime.now().astimezone().isoformat(),
                                              "client_token": uuid.uuid4().hex}
    if action == "flashcard.create":
        front, back = str(values.get("front") or "").strip(), str(values.get("back") or "").strip()
        set_id = str(values.get("set_id") or "").strip()
        if not front or not back or not set_id.isdigit():
            raise ValueError("A card needs a front, a back and a set.")
        return "POST", f"/flashcards/sets/{set_id}/cards", {
            "card": {"type": "basic", "front": front[:2000], "back": back[:2000]}, "client_token": uuid.uuid4().hex}
    if action == "flashcard_set.update" and rid:
        return "PATCH", f"/flashcards/sets/{rid}", item_settings("flashcard_sets", values)
    if action in ("label.record", "label.retrain"):
        kind = "task" if values.get("kind") == "task" else "event"
        if action == "label.retrain":
            return "POST", "/labels/retrain", {"kind": kind}
        text, label = str(values.get("text") or "").strip(), str(values.get("label") or "").strip()
        if not text or not label:
            raise ValueError("A pick needs the item and its label.")
        current = values.get("current")
        return "POST", "/labels", {"kind": kind, "text": text[:500], "label": label[:80],
                                   "current": str(current)[:80] if current else None}
    if action == "assignment.toggle" and rid:
        return "PATCH", f"/assignments/{rid}/toggle", {}
    if action in ("timer.update", "counter.update") and rid:
        source = "timers" if action == "timer.update" else "counters"
        return "PATCH", f"/{source}/{rid}", item_settings(source, values)
    if action == "todo.update" and rid:
        return "PATCH", f"/todos/{rid}", item_settings("todos", values)
    if action == "todo.today" and rid:
        return "PATCH", f"/todos/{rid}", {"list_name": "today"}
    if action == "todo.unlink" and rid:
        return "DELETE", f"/todos/{rid}/link", None
    if action in ("todo.up", "todo.down") and rid:
        return "POST", f"/todos/{rid}/move", {"by": -1 if action == "todo.up" else 1}
    if action == "todo.sync":
        from assistant.playground.spec import BUTTON_ACTIONS
        lst = str(values.get("list") or "")
        if lst not in BUTTON_ACTIONS["todo.sync"]["list"]:
            raise ValueError("a sync names a list: today or general")
        return "POST", "/todos/sync", {"list_name": lst}
    if action == "todo.clear_synced":
        return "DELETE", "/todos/synced", None
    if action == "todo.attachment_copies":
        mode = str(values.get("mode") or "")
        if mode not in ("every_device", "on_demand"):
            raise ValueError("files are kept on every device or fetched when opened")
        return "PATCH", "/config", {"todo": {"attachment_copies": mode}}
    if action == "attachment.delete":
        todo, fid = attachment_row(row_id)
        return "DELETE", f"/todos/{todo}/attachments/{fid}", None
    if action in ("attachment.add", "attachment.open"):
        raise ValueError("not an action a tab may take")    # TabClient's own: a file, not a JSON body
    if action == "todo.clear_completed":
        return "DELETE", "/todos/completed", None
    if action == "todo.to_event" and rid:
        return "POST", f"/todos/{rid}/event", {}
    if action == "device.rename" and rid:
        label = " ".join(str(values.get("title") or "").split())[:64]
        if not label:
            raise ValueError("A device needs a name.")
        return "POST", f"/devices/{rid}/rename", {"label": label}
    if action == "device.revoke" and rid:
        return "POST", f"/devices/{rid}/revoke", {}
    if action == "workout_template.approve" and rid:
        return "PATCH", f"/workout/templates/{rid}/approve", {}
    if action == "workout_session.update" and rid:
        return "PATCH", f"/workout/sessions/{rid}", item_settings("workout_sessions", values)
    if action == "ranker.update" and rid:
        return "PATCH", f"/ranker/history/{rid}", item_settings("ranker_searches", values)
    if action == "ranker.open" and rid:
        return "POST", f"/ranker/history/{rid}/open", {}
    # a saved ranking is named by its own name
    if action == "ranker_recipe.use" and rid:
        return "POST", "/ranker/rank", {"preset": str(row_id)}
    if action == "ranker.numbers":
        return "PUT", "/ranker/numbers", item_settings("ranker_numbers", {"numbers": "", **values})
    if action == "ranker.new":
        return "POST", "/ranker/new", {}
    # a ranking saved whole (the list editor), or as a copy under a new name; its columns shown
    if action in ("ranker_recipe.save", "ranker_recipe.save_as"):
        from assistant.features.ranker.view import clean_recipe
        name = str(values.get("name") or "").strip() if action.endswith("save_as") else str(row_id or "")
        if not name or len(name) > 80 or "/" in name:
            raise ValueError("A ranking needs a name (no /).")
        return "PUT", f"/ranker/presets/{quote(name, safe='')}", clean_recipe(values)
    # a routine or a logged workout saved whole from its editor, as set rows (features/workout/view.py)
    if action in ("workout_template.save", "workout_template.save_as", "workout_template.create",
                  "workout_session.save"):
        body = {k: values[k] for k in ("name", "default_rest_between_sets", "default_rest_between_exercises",
                                       "started_at", "ended_at", "notes", "sets") if k in values}
        if action == "workout_template.create":
            body = {"name": str(values.get("title") or "").strip(), "sets": []}
        if "sets" in body and not (isinstance(body["sets"], list) and all(isinstance(r, dict) for r in body["sets"])):
            raise ValueError("Its sets are a list of rows.")
        if action.startswith("workout_template") and not str(body.get("name") or "").strip():
            raise ValueError("A routine needs a name.")
        if action == "workout_template.save" and rid:
            return "PUT", f"/workout/templates/{rid}/rows", body
        if action == "workout_session.save" and rid:
            return "PUT", f"/workout/sessions/{rid}/rows", body
        if action in ("workout_template.save_as", "workout_template.create"):
            return "POST", "/workout/templates/rows", body
    if action == "ranker_recipe.show" and rid:
        show = values.get("show")
        if not isinstance(show, list):
            raise ValueError("Send the columns to show as a list.")
        return "PATCH", f"/ranker/presets/{rid}", {"show": [str(c)[:80] for c in show][:200]}
    if action == "counter.cashout" and rid:
        return "POST", f"/counters/{rid}/cashout", {"cashed_at": datetime.datetime.now().astimezone().isoformat()}
    # The instant goes WITH the request, as the phone's queued writes send it:
    # a tap read against the server's clock later would land at the wrong time.
    now = datetime.datetime.now().astimezone().isoformat()
    if action == "timer.toggle" and rid:
        if values.get("running"):
            return "POST", f"/timers/{rid}/stop", {"end_time": now}
        return "POST", f"/timers/{rid}/start", {"start_time": now}
    if action in ("counter.add", "counter.subtract") and rid:
        return "POST", f"/counters/{rid}/press", {"delta": 1 if action == "counter.add" else -1,
                                                  "pressed_at": now}
    if action in ("plan.preview", "plan.apply") and rid:
        body = {"start": str(values.get("start") or "")[:10]}
        if values.get("repeat") is not None:
            body["repeat"] = values["repeat"]
        return "POST", f"/plans/{rid}/{action.split('.')[1]}", body
    if action == "plan.unapply" and rid:
        return "DELETE", f"/plans/applications/{rid}", None
    if action == "plan.save" and rid:
        return "PUT", f"/plans/{rid}", values
    if action == "chat.query" and rid:                 # Ask's chat block (features/ask/view.py says what `do` may be)
        body = {"do": str(values.get("do") or "open")[:16]}       # folder_rename is 13
        for k, cap in (("chat", 12), ("text", 2000), ("length", 10), ("persona", 10), ("tongue", 10),
                       ("traits", 300), ("model", 80), ("kind", 10), ("id", 20), ("title", 80),
                       ("folder", 12), ("parent", 12), ("q", 200), ("offset", 8), ("files_at", 300)):
            if k in values and values[k] is not None:
                body[k] = str(values[k])[:cap]
        if values.get("runs") is True:                     # it passes a slash command to the engine (ask/commands.py)
            body["runs"] = True
        if values.get("name") is not None:                 # a look-up run by hand (/mcp), or a folder's name
            body["name"] = str(values["name"])[:60]
        if isinstance(values.get("chats"), list):          # the chats one press moves, deletes or brings back (T35)
            body["chats"] = [str(x)[:12] for x in values["chats"][:500]]
        for k in ("deleted", "files_on"):                  # Recently deleted; chats kept as files
            if isinstance(values.get(k), bool):
                body[k] = values[k]
        if isinstance(values.get("position"), int) and not isinstance(values.get("position"), bool):
            body["position"] = values["position"]          # where a folder goes among its neighbours
        if isinstance(values.get("args"), dict):
            # not cut short here: a value too long is refused by the server in words
            body["args"] = {str(k)[:40]: v if isinstance(v, bool | int) else str(v)[:1000]
                            for k, v in list(values["args"].items())[:12]}
        if isinstance(values.get("on"), bool):             # a look-up's "Count in the conversation"
            body["on"] = values["on"]
        if isinstance(values.get("tabs"), dict):
            body["tabs"] = {str(k)[:20]: bool(v) for k, v in list(values["tabs"].items())[:20]}
        if isinstance(values.get("looks"), dict):          # {part: {shape, colour}} (ask/looks.py)
            body["looks"] = {str(k)[:10]: {str(a)[:10]: str(b)[:10] for a, b in list(v.items())[:4]}
                             for k, v in list(values["looks"].items())[:5] if isinstance(v, dict)}
        if isinstance(values.get("pick"), dict):           # the days, tabs, tags and words picked for a question
            p = values["pick"]
            body["pick"] = {**{k: str(p.get(k) or "")[:80] for k in ("from", "to", "words")},
                            **{k: [str(x)[:40] for x in (p.get(k) or [])[:40]] for k in ("tabs", "tags")}}
        return "POST", f"/tabs/{t}/blocks/{rid}/query", body
    if action == "chat.confirm":                       # a change Ask proposed: to the engine, as typed
        return "POST", "/voice/text", {"transcript": " ".join(str(values.get("command") or "").split())[:200],
                                       "source": "mac", "input": "text"}
    if action == "block.query" and rid:
        return "POST", f"/tabs/{t}/blocks/{rid}/query", _block_query_body(values)
    if action == "photo.source_add":
        path = str(values.get("path") or "").strip()
        if not path:
            raise ValueError("Pick a folder.")
        return "POST", "/photos/sources", {"kind": "folder", "path": path[:1000], "consent": True,
                                           "label": str(values.get("label") or "")[:80]}
    if action == "photo.source_remove" and rid:
        return "DELETE", f"/photos/sources/{rid}", None
    if action == "photo.index":
        return "POST", "/photos/index", {}
    if action == "photo.faces":
        return "POST", "/photos/faces", {}
    if action == "photo.search":
        words = " ".join(str(values.get("request") or "").split())[:300]
        options = photo_options(values.get("options"))
        if not words and not options:
            raise ValueError("Type what to look for, or pick an option.")
        k = values.get("k")
        body = {"request": words, "k": k if isinstance(k, int) and 1 <= k <= 200 else 10}
        if options:
            body["options"] = options
        if values.get("show_all") is True:
            body["show_all"] = True
        return "POST", "/photos/search", body
    if action == "photo.settings":
        if not isinstance(values.get("hide_shirtless"), bool):
            raise ValueError("Say whether to hide shirtless photos.")
        return "PATCH", "/photos/settings", {"hide_shirtless": values["hide_shirtless"]}
    if action == "photo.who" and rid:
        body = {"face_id": str(rid)[:64], "action": str(values.get("answer") or "")[:12]}
        if values.get("person_id"):
            body["person_id"] = str(values["person_id"])[:64]
        elif values.get("name"):
            body["name"] = " ".join(str(values["name"]).split())[:60]
        return "POST", "/photos/who", body
    raise ValueError("not an action a tab may take")


def item_settings(source: str, values: dict) -> dict:
    """The settings an Edit sends, each checked against its declared type
    (spec.ITEM_FIELDS): unknown keys dropped, ValueError naming the setting."""
    from assistant.playground.spec import ITEM_FIELDS
    out = {}
    for key, (kind, label, choices) in ITEM_FIELDS[source]["fields"].items():
        if key not in values or values[key] is None:
            continue
        v = values[key]
        if kind == "bool":
            out[key] = bool(v) if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
        elif kind == "number":
            try:
                out[key] = max(0.0, float(v))
            except (TypeError, ValueError):
                raise ValueError(f"{label} is a number.") from None
        elif kind == "todo_list":               # a list's name; which lists there are, the server checks
            if not is_list_name(v):
                raise ValueError(f"{label} is one of your lists.")
            out[key] = str(v)
        elif kind == "choice":
            if str(v) not in choices:
                raise ValueError(f"{label} is one of: {', '.join(choices)}.")
            out[key] = str(v)
        elif kind == "date":
            try:
                out[key] = datetime.date.fromisoformat(str(v).strip()).isoformat() if str(v).strip() else ""
            except ValueError:
                raise ValueError(f"{label} is a date, YYYY-MM-DD.") from None
        elif key == "numbers":                  # a picture's numbers: whole, as many as it held
            got = v if isinstance(v, list) else str(v).replace(",", " ").split()
            try:
                out[key] = [int(str(n).strip().lstrip("#")) for n in got if str(n).strip()][:2000]
            except ValueError:
                raise ValueError(f"{label}: whole numbers, commas between.") from None
        elif kind == "list":
            names = v if isinstance(v, list) else str(v).split(",")
            out[key] = [" ".join(str(x).split())[:80] for x in names if str(x).strip()][:20]
        elif kind == "colour":
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
                raise ValueError(f"{label} is a colour like #1a6fc4.")
            out[key] = str(v)
        elif key == "notes":
            out[key] = str(v)[:2000]                        # its own lines kept
        else:
            text = " ".join(str(v).split())[:200]
            if key in ("title", "name") and not text:
                raise ValueError("It needs a name.")
            out[key] = text
    if "quantity" in out:
        out["quantity"] = max(1, int(out["quantity"]))
    if "max_session_minutes" in out:
        out["max_session_minutes"] = int(out["max_session_minutes"])
    if "currency" in out and not re.fullmatch(r"[A-Za-z]{3}", out["currency"]):
        raise ValueError("Currency is a three-letter code.")
    if "currency" in out:
        out["currency"] = out["currency"].upper()
    return out


def _never_connected(e: Exception) -> bool:
    """Refused, no route, no such host or a connect timeout: nothing was sent."""
    import requests

    from assistant.client_route import _never_connected as before_sending
    return isinstance(e, requests.exceptions.ConnectTimeout) or (
        isinstance(e, requests.exceptions.ConnectionError) and before_sending(e))


class TabClient:
    """`transport(method, path, body) -> (status, json)` replaces HTTP (tests)."""

    def __init__(self, config=None, *, transport=None, raw=None, timeout: float = 15) -> None:
        self._config = config
        self._transport = transport
        #: `raw(method, path, files) -> (status, bytes)`: a file up or down (tests)
        self._raw = raw
        self._timeout = timeout

    # ------------------------------------------------------------ where
    def targets(self) -> list[tuple[str, dict]]:
        """[(base URL, headers)], the hub first when this machine is a replica."""
        c = self._config
        out = []
        from assistant.client_route import hub_for_commands
        hub = hub_for_commands(c) if c is not None else None
        if hub:
            key = getattr(getattr(c, "sync", None), "api_key", "") or ""
            out.append((hub, {"X-API-Key": key} if key else {}))
        api = getattr(c, "api", None)
        port = getattr(api, "port", 8080) or 8080
        key = getattr(api, "key", "") or ""
        headers = {"X-API-Key": key} if key else {}
        try:
            from assistant.users import local_session
            headers.update(local_session.headers())
        except Exception:                      # noqa: BLE001 - one person, the default
            logger.debug("no local session headers", exc_info=True)
        out.append((f"http://127.0.0.1:{port}", headers))
        return out

    # ------------------------------------------------------------ calls
    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        if self._transport is not None:
            status, payload = self._transport(method, path, body)
        else:
            status, payload = self._http(method, path, body)
        if status >= 400:
            msg = payload.get("error") if isinstance(payload, dict) else ""
            raise TabError(str(msg or f"The assistant answered {status}."))
        return payload if isinstance(payload, dict) else {}

    def _http(self, method: str, path: str, body):
        import requests
        last = None
        # a request that runs the model waits for it (model_protocol.client_wait: Suggest,
        # follow-ups, photo search); photo search was given the usual 15s against the model's 30
        from assistant.model_protocol import client_wait
        wait = max(self._timeout, client_wait(path, body) or 0)
        for base, headers in self.targets():
            try:
                r = requests.request(method, base + path, json=body, headers=headers,
                                     timeout=(3, wait))
            except requests.exceptions.RequestException as e:
                if _never_connected(e):
                    last = e
                    continue                   # nothing was sent: the next server is safe
                raise TabError(AWAY) from e
            try:
                return r.status_code, r.json()
            except ValueError:
                return r.status_code, {}
        raise TabError(AWAY) from last

    def tabs(self, *, builtin: bool = False) -> list[dict]:
        """Every tab to list, bundled built-ins first (only with `builtin`,
        while their descriptions sit behind a flag), then the user's from
        GET /tabs. Each is the description plus `builtin`."""
        out = []
        if builtin:
            from assistant.playground import catalog
            out = [{**s.model_dump(), "builtin": True} for s in catalog.bundled()[0]]
        have = {t["name"] for t in out}
        for t in self.call("GET", "/tabs").get("tabs", []):
            if isinstance(t, dict) and t.get("name") not in have:
                out.append({**t, "builtin": False})
        return out

    def view(self, name: str) -> dict:
        return self.call("GET", f"/tabs/{quote(name, safe='')}/view")

    def act(self, tab: str, action: str, values: dict | None = None,
            row_id: str | int | None = None, record_set: str = "") -> dict:
        if action == "attachment.add":
            return self.attach(row_id, str((values or {}).get("file") or ""))
        if action == "attachment.open":
            return {"open_path": self.copy_of(row_id, (values or {}).get("file") or {}, (values or {}).get("copies"))}
        if action in UPLOADS:
            return self.upload(action, (values or {}).get("files") or [])
        try:
            method, path, body = request_for(tab, action, values, row_id, record_set)
        except ValueError as e:
            raise TabError(str(e)) from None
        return self.call(method, path, body)

    # ------------------------------------------------------------ a drop block's files
    def upload(self, action: str, files: list) -> dict:
        """Files a `drop` block took — each (name, bytes) — sent through the
        action's ONE route, each as the part its kind names (spec.UPLOADS)."""
        parts = upload_parts(action, files)
        status, body = self._bytes("POST", UPLOADS[action]["route"], files=parts)
        if status >= 400:
            raise self._refusal(status, body)
        try:
            return json.loads(body or b"{}")
        except ValueError:
            return {}

    # ------------------------------------------------------------ a task's files
    def _bytes(self, method: str, path: str, files=None) -> tuple[int, bytes]:
        if self._raw is not None:
            return self._raw(method, path, files)
        import requests
        last = None
        for base, headers in self.targets():
            try:
                r = requests.request(method, base + path, files=files, headers=headers,
                                     timeout=(3, max(self._timeout, 120)))
            except requests.exceptions.RequestException as e:
                if _never_connected(e):
                    last = e
                    continue
                raise TabError(AWAY) from e
            return r.status_code, r.content
        raise TabError(AWAY) from last

    @staticmethod
    def _refusal(status: int, body: bytes) -> TabError:
        try:
            msg = json.loads(body or b"{}").get("error")
        except (ValueError, AttributeError):
            msg = ""
        return TabError(str(msg or f"The assistant answered {status}."))

    def search_face(self, image: bytes, name: str, *, sources: list[str], period: str, k: int,
                    object: bool = False, points: list | None = None, request: str = "",
                    show_all: bool = False, job: bool = False, options: dict | None = None) -> dict:
        """Photos with the face in `image` (a picture chosen on this computer), or with
        the object circled by `points` (0..1; None = the whole picture); sent once, never kept."""
        files = {"image": (name or "picture.jpg", image, "application/octet-stream"),
                 "sources": (None, ",".join(sources)), "period": (None, period), "k": (None, str(k))}
        if show_all:
            files["show_all"] = (None, "1")
        if job:                                               # answered at once: {"job": id}, steps read after
            files["job"] = (None, "1")
        if request.strip():                                   # words that narrow the picture search
            files["request"] = (None, " ".join(request.split())[:300])
        opts = photo_options(options)
        if opts:                                              # More options: dates, people, place, folders
            files["options"] = (None, json.dumps(opts))
            files["since"] = (None, opts.get("date_from", ""))
            files["until"] = (None, opts.get("date_to", ""))
        if points:                                            # the line round the object or the person
            files["points"] = (None, json.dumps([[round(float(x), 4), round(float(y), 4)] for x, y in points[:2000]]))
        route = "/photos/search/object" if object else "/photos/search/face"
        status, body = self._bytes("POST", route, files)
        if status >= 400:
            raise self._refusal(status, body)
        return json.loads(body or b"{}")

    def search_job(self, job_id: str) -> dict:
        """A picture search started as a job: its steps so far, and its answer when done."""
        got = self.call("GET", f"/photos/search/jobs/{quote(str(job_id), safe='')}")
        return dict(got or {})

    def _image(self, route: str) -> bytes:
        """A JPEG the hub serves at `route`; TabError when it refuses."""
        status, body = self._bytes("GET", route)
        if status >= 400:
            raise self._refusal(status, body)
        return body

    def face_crop(self, face_id: str) -> bytes:
        """One found face, cropped (JPEG), for a Who is this? card."""
        return self._image(f"/photos/face/{quote(str(face_id), safe='')}")

    def photo_full(self, photo_id: str) -> bytes:
        """One photo to look at and share (up to 2048 px, JPEG), read from the hub on request."""
        return self._image(f"/photos/full/{quote(str(photo_id), safe='')}")

    def photo_thumb(self, photo_id: str) -> bytes:
        """One indexed photo's small thumbnail (JPEG)."""
        return self._image(f"/photos/thumb/{quote(str(photo_id), safe='')}")

    def attach(self, todo_id, local_path: str) -> dict:
        """Send a file this person picked on this device to the hub, under the task."""
        from assistant.features.tasks import attachments
        if not re.fullmatch(r"\d+", str(todo_id or "")):
            raise TabError("Pick a task first.")
        if not local_path or not os.path.isfile(local_path):
            raise TabError("Pick a file.")
        if os.path.getsize(local_path) > attachments.MAX_FILE_BYTES:
            raise TabError(f"A file is at most {attachments.MAX_FILE_BYTES // (1024 * 1024)} MB.")
        with open(local_path, "rb") as f:
            data = f.read()
        status, body = self._bytes("POST", f"/todos/{todo_id}/attachments",
                                   {"file": (attachments.safe_name(os.path.basename(local_path)), data)})
        if status >= 400:
            raise self._refusal(status, body)
        try:
            return json.loads(body or b"{}")
        except ValueError:
            return {}

    def copy_of(self, row_id, entry: dict, copies=None) -> str:
        """This device's copy of a file, fetched from the hub first unless the
        files are kept on every device and the copy is already whole."""
        from assistant.features.tasks import attachments
        try:
            todo, fid = attachment_row(row_id)
        except ValueError as e:
            raise TabError(str(e)) from None
        entry = {"id": fid, "name": attachments.safe_name((entry or {}).get("name")),
                 "size": int((entry or {}).get("size") or -1)}
        if copies == "every_device" and attachments.have_copy(todo, entry):
            return attachments.cached_path(todo, entry)
        status, body = self._bytes("GET", f"/todos/{todo}/attachments/{fid}")
        if status >= 400:
            raise self._refusal(status, body)
        try:
            return attachments.keep_copy(todo, entry, body)
        except attachments.AttachmentError as e:
            raise TabError(str(e)) from None

    def keep_copies(self, view: dict) -> int:
        """When files are kept on every device: fetch the ones this device has
        no whole copy of, and drop copies the hub no longer lists. How many
        were fetched; a file that cannot be fetched now is tried next time."""
        from assistant.features.tasks import attachments
        fetched = 0
        for block in (view or {}).get("data", {}).values():
            if not isinstance(block, dict) or block.get("copies") != "every_device":
                continue
            for item in block.get("items") or []:
                files = [a for a in item.get("attachments") or [] if isinstance(a, dict)]
                tid = str(item.get("id"))
                try:
                    attachments.prune(tid, files)
                    for a in files:
                        if not attachments.have_copy(tid, a):
                            self.copy_of(f"{tid}.{a.get('id')}", a)
                            fetched += 1
                except (TabError, attachments.AttachmentError, OSError):
                    logger.info("a task's file could not be kept on this device now", exc_info=True)
        return fetched
