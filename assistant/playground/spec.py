"""A custom tab, as DATA (T9; `DECISION.md`). A description names building
blocks, data sources and actions from fixed lists and nothing else: no code,
no URL, no query. A description that does not validate is never rendered.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from assistant.db.todo_lists import BUILTINS as _BUILTIN_LISTS

#: The schema this code reads. A description with a higher version was written
#: by a newer app; it is skipped with that reason rather than half-drawn.
VERSION = 1
#: 60: Tasks builds up to four blocks per list it has (features/tasks/tab_lists.py)
MAX_BLOCKS = 60
MAX_FIELDS = 20
MAX_CHOICES = 30
MAX_SETS = 6
#: a switch's options at most (Today, General, Ideas and a person's own lists:
#: `todo_lists.MAX_LISTS`); past four the phone draws it as a menu
MAX_SEGMENTS = 8
_SLUG = re.compile(r"^[a-z][a-z0-9_]{1,31}$")

#: The app's own sources a block may read, each item's keys, and how each key
#: is shown: (kind, label). Kinds: text, count, money (with the item's
#: `currency`), duration (seconds; it ticks while the item is `running`), time,
#: due (a YYYY-MM-DD date coloured by how soon it is: overdue, today, this week).
#: Each source is implemented once, in code (routes.py).
SOURCE_KEYS: dict[str, dict[str, tuple[str, str]]] = {
    "todos": {"title": ("text", "Title"), "due_date": ("due", "Due"), "priority": ("text", "Priority"),
              "list": ("text", "List"), "quantity": ("count", "How many"), "tags": ("text", "Tags"),
              "linked": ("text", "Calendar"), "whose": ("text", "Whose"),
              "steps": ("text", "Steps"), "files": ("text", "Files")},
    "events_today": {"title": ("text", "Title"), "start_time": ("time", "Starts"),
                     "end_time": ("time", "Ends")},
    "events_week": {"title": ("text", "Title"), "date": ("text", "Day"), "start_time": ("time", "Starts"),
                    "end_time": ("time", "Ends"), "location": ("text", "Where")},
    "counters": {"title": ("text", "Title"), "count": ("count", "Count"),
                 "today_count": ("count", "Today"), "total_count": ("count", "All time"),
                 "payout": ("money", "Payout"), "paid_out": ("text", "Paid out"), "presses": ("count", "Presses")},
    "timers": {"title": ("text", "Title"), "today_seconds": ("duration", "Today"),
               "total_seconds": ("duration", "Total"), "earnings": ("money", "Earned"),
               "session_count": ("count", "Sessions")},
    "plans": {"title": ("text", "Plan"), "kind": ("text", "Kind"), "span": ("text", "Span"),
              "item_count": ("count", "Events")},
    "plan_applications": {"title": ("text", "Plan"), "start_date": ("text", "From"),
                          "repeat": ("count", "Times"), "events": ("count", "Events")},
    "courses": {"title": ("text", "Course"), "number": ("text", "Number"), "open": ("count", "Open"),
                "done": ("count", "Done"), "partners": ("text", "Partners")},
    "assignments": {"title": ("text", "Assignment"), "course": ("text", "Course"),
                    "due_date": ("due", "Due"), "on_calendar": ("text", "Calendar")},
    "workout_week": {"title": ("text", "Session"), "date": ("text", "Day"), "start_time": ("time", "At"),
                     "detail": ("text", "What"), "done": ("text", "Done")},
    "workout_templates": {"title": ("text", "Routine"), "exercises": ("count", "Exercises"),
                          "sets": ("count", "Sets")},
    "workout_sessions": {"title": ("text", "Workout"), "day": ("text", "Day"), "minutes": ("count", "Minutes"),
                         "sets": ("count", "Sets done"), "notes": ("text", "Notes")},
    # routines the assistant drafted, waiting for a person to approve or discard them
    "workout_drafts": {"title": ("text", "Drafted routine"), "exercises": ("count", "Exercises"),
                       "sets": ("count", "Sets")},
    # the last 7 days, the last 30 and all time: workouts, sets done, volume (kg x reps), time
    "workout_totals": {"title": ("text", "Period"), "workouts": ("count", "Workouts"), "sets": ("count", "Sets"),
                       "volume": ("text", "Volume"), "time": ("text", "Training time")},
    # per exercise: its best set and its most recent one, over every logged workout
    "workout_records": {"title": ("text", "Exercise"), "best": ("text", "Best"), "recent": ("text", "Most recent")},
    "history": {"title": ("text", "What"), "when": ("text", "When"), "how": ("text", "How"),
                "device": ("text", "Device"), "did": ("text", "Did"), "fixed": ("text", "Fixed")},
    "devices": {"title": ("text", "Device"), "kind": ("text", "Kind"), "last_seen": ("text", "Last seen"),
                "state": ("text", "State")},
    "ranker_searches": {"title": ("text", "Search"), "when": ("text", "Saved"), "rows": ("count", "Rows"),
                        "state": ("text", "State")},
    # the saved rankings (recipes) and which one ranks the table now
    "ranker_recipes": {"title": ("text", "Ranking"), "criteria": ("count", "Columns it ranks by"),
                       "conditions": ("count", "Conditions"), "state": ("text", "State")},
    # the number list read from pictures (one item), and whether it narrows the table
    "ranker_numbers": {"title": ("text", "Numbers"), "count": ("count", "How many"),
                       "numbers": ("text", "The list"), "use": ("text", "Only these numbers"),
                       "missing": ("text", "Not in the table")},
    # the table on screen ranked by the ranking in use, best first (features/ranker/rank.py)
    "ranker_result": {"title": ("text", "Row"), "rank": ("count", "Rank"), "score": ("text", "Score"),
                      "detail": ("text", "Columns")},
    "flashcard_sets": {"title": ("text", "Set"), "subject": ("text", "Subject"), "cards": ("count", "Cards"),
                       "due": ("count", "Due")},
    "jude_status": {"title": ("text", "Jude"), "state": ("text", "State"), "reason": ("text", "Why")},
    "jude_chats": {"title": ("text", "Conversation"), "mode": ("text", "Mode"), "when": ("text", "Last")},
    "tags": {"title": ("text", "Tag"), "open": ("count", "Open tasks"), "mode": ("text", "Tag mode")},
    # the to-do lists themselves (assistant/db/todo_lists.py): built-in or a person's own
    "todo_lists": {"title": ("text", "List"), "open": ("count", "Open tasks"), "kind": ("text", "Kind"),
                   "dates": ("text", "Due dates"), "pick": ("text", "Surprise me")},
    "tag_suggestions": {"title": ("text", "Suggested tag"), "status": ("text", "Answer"),
                        "when": ("text", "When")},
}
#: Where a block may READ from: this tab's own records, or one of the above.
SOURCES = ("rows", *SOURCE_KEYS)
#: DELETING one item of an app source, per source (Gil, 2026-12-02: deletes
#: in descriptions, always behind a Yes): the named action, one fixed route
#: the tab already has, and what goes with the item, said in the question.
#: One item at a time; a bulk delete is a separate action that states its count.
DELETE_ACTIONS: dict[str, tuple[str, str]] = {
    "todos": ("todo.delete", "Its steps go with it."),
    "events_today": ("event.delete", ""),
    "events_week": ("event.delete", ""),
    "timers": ("timer.delete", "Its sessions go with it."),
    "counters": ("counter.delete", "Its presses and payouts go with it."),
    "courses": ("course.delete", "Its assignments go with it."),
    "assignments": ("assignment.delete", ""),
    "plans": ("plan.delete", "Weeks it was already applied to keep their events."),
    "workout_templates": ("workout_template.delete", ""),
    "workout_drafts": ("workout_template.delete", ""),
    "workout_sessions": ("workout_session.delete", ""),
    "ranker_searches": ("ranker.delete", ""),
    "ranker_recipes": ("ranker_recipe.delete", "Past searches keep their rows."),
    "flashcard_sets": ("flashcard_set.delete", "Its cards and their progress go with it."),
    "jude_chats": ("jude_chat.delete", ""),
    "tags": ("tag.delete", "Tasks that carry it lose only this tag."),
    "todo_lists": ("todo_list.delete", "Its tasks move to General."),
}
#: What an item of an app source may DO, per source (a card's buttons). Each
#: is one fixed route (`client.request_for`); a delete is DELETE_ACTIONS'.
ITEM_ACTIONS: dict[str, tuple[str, ...]] = {
    "timers": ("timer.toggle",),
    "counters": ("counter.add", "counter.subtract", "counter.cashout", "counter.reset"),
    "plan_applications": ("plan.unapply",),
    # a drafted routine joins the routines
    "workout_drafts": ("workout_template.approve",),
    "assignments": ("assignment.toggle", "assignment.to_event"),
    "courses": ("course.up", "course.down", "course.clear_completed"),
    # todo.today: onto Today from any other list ("Do it today")
    "todos": ("todo.toggle", "todo.today", "todo.to_event", "todo.unlink", "todo.up", "todo.down"),
    "ranker_searches": ("ranker.open",),
    # rank the table on screen by this saved ranking (it becomes the one in use)
    "ranker_recipes": ("ranker_recipe.use",),
    # tag mode: every new task gets this tag (config todo.auto_tag), on or off
    "tags": ("tag.mode",),
    # a list's place on the Tasks switch
    "todo_lists": ("todo_list.up", "todo_list.down"),
    # a device that should not speak for you any more (it keeps an isolated stream of its own)
    "devices": ("device.revoke",),
    # a past suggestion's answer changed (taken back out of the tags when un-accepted), or folded away
    "tag_suggestions": ("tag_suggestion.accept", "tag_suggestion.reject", "tag_suggestion.hide"),
}
for _src, (_del, _) in DELETE_ACTIONS.items():
    ITEM_ACTIONS[_src] = (*ITEM_ACTIONS.get(_src, ()), _del)
#: item actions a renderer asks a Yes for first: they take something off the
#: calendar, settle money, or delete (every delete, No by default)
#: sources whose items may be archived and so read archived (`cards.archived`)
ARCHIVABLE = ("timers", "counters")
#: sources whose items are ticked done and so read done (`cards.completed`),
#: and the BULK action that clears the done ones (`cards.clear`; its question
#: states how many)
COMPLETABLE: dict[str, str] = {"todos": "todo.clear_completed"}
CONFIRM_ACTIONS = ("plan.unapply", "device.revoke", "counter.cashout", "counter.reset", "course.clear_completed",
                   "todo.clear_completed", "todo.clear_synced", "ranker.new",
                   *sorted({a for a, _ in DELETE_ACTIONS.values()}), "timer_session.delete", "counter_press.delete", "subtask.delete", "attachment.delete",
                   "counter_payout.delete", "photo.source_remove")
#: an item's SETTINGS a person may change from its card (an Edit button), per
#: source: the action that saves them and each key's (type, label, choices).
#: Types: text, number, bool, choice, date, colour (#rrggbb), list (a few
#: short names, typed with commas between). Nothing here deletes.
#: (Deleting an item is DELETE_ACTIONS', above.)
WHO_PAYS = ("owed_to_me", "i_owe")
ITEM_FIELDS: dict[str, dict] = {
    "todos": {"save": "todo.update", "fields": {
        "title": ("text", "Title", ()), "priority": ("choice", "Priority", ("none", "low", "medium", "high")),
        "due_date": ("date", "Due", ()), "list": ("todo_list", "List", ()),
        "notes": ("text", "Notes", ()), "quantity": ("number", "How many", ()),
        "tags": ("list", "Tags (commas between)", ())}},
    "timers": {"save": "timer.update", "fields": {
        "title": ("text", "Name", ()), "timer_type": ("choice", "Type", ("work", "personal")),
        "hourly_rate": ("number", "Hourly rate", ()), "currency": ("text", "Currency", ()),
        "color": ("colour", "Colour", ()), "max_session_minutes": ("number", "Longest session, minutes", ()),
        "direction": ("choice", "Who pays", WHO_PAYS), "archived": ("bool", "Archived", ())}},
    "counters": {"save": "counter.update", "fields": {
        "title": ("text", "Name", ()), "price_per_unit": ("number", "Price each", ()),
        "currency": ("text", "Currency", ()), "color": ("colour", "Colour", ()),
        "direction": ("choice", "Who pays", WHO_PAYS), "archived": ("bool", "Archived", ())}},
    "courses": {"save": "course.update", "fields": {
        "name": ("text", "Name", ()), "number": ("text", "Number", ()), "color": ("colour", "Colour", ()),
        "partners": ("list", "Partners (commas between)", ())}},
    "assignments": {"save": "assignment.update", "fields": {
        "title": ("text", "Title", ()), "due_date": ("date", "Due", ())}},
    # a logged workout's own words
    "workout_sessions": {"save": "workout_session.update", "fields": {"notes": ("text", "Notes", ())}},
    "ranker_searches": {"save": "ranker.update", "fields": {
        "name": ("text", "Name", ()), "archived": ("bool", "Archived", ())}},
    # the list as edited (empty clears it) and the filter switch, which keeps the list when off
    "ranker_numbers": {"save": "ranker.numbers", "fields": {
        "numbers": ("list", "Numbers (commas between)", ()), "use_numbers": ("bool", "Only these numbers", ())}},
    # the name every surface shows for what the device did (cleaned and capped by the server)
    "devices": {"save": "device.rename", "fields": {"title": ("text", "Name", ())}},
    "flashcard_sets": {"save": "flashcard_set.update", "fields": {
        "name": ("text", "Name", ()), "archived": ("bool", "Archived", ())}},
    # a built-in list keeps its own nature: Today and General stay dated, Ideas undated
    "todo_lists": {"save": "todo_list.update", "fields": {
        "title": ("text", "Name", ()), "surprise": ("bool", "Surprise me button (picks a random task)", ()),
        "dated": ("bool", "Tasks can have due dates (your own lists)", ())}},
}
#: an item's DETAIL lists a card may open (read only), per source: name ->
#: (label, each row's keys as (kind, label)). Read by fixed code (routes._detail).
DETAILS: dict[str, dict[str, tuple[str, dict[str, tuple[str, str]]]]] = {
    "timers": {"sessions": ("Sessions", {"start": ("text", "Started"), "end": ("text", "Ended"),
                                         "minutes": ("count", "Minutes"), "notes": ("text", "Notes")})},
    "counters": {
        **{by: (f"History by {by}", {"period": ("text", by.capitalize()), "presses": ("count", "Presses"),
                             "total": ("count", "Net"), "amount": ("money", "Worth")})
           for by in ("day", "week", "month")},
        "payouts": ("Payments made", {"at": ("text", "Paid"), "amount": ("money", "Amount"), "note": ("text", "Note")}),
    },
    "jude_chats": {"messages": ("Conversation", {"who": ("text", "Who"), "text": ("text", "Said")})},
    # a logged workout's sets in the order they were done
    "workout_sessions": {"sets": ("Sets", {"exercise": ("text", "Exercise"), "set": ("count", "Set"),
                                           "did": ("text", "Did")})},
    "courses": {"assignments": ("Assignments", {"title": ("text", "Assignment"), "due_date": ("due", "Due"),
                                                "done": ("text", "Done"), "on_calendar": ("text", "Calendar")})},
    # the events a to-do may be linked to (a week back to two months on), one Link each
    "todos": {"subtasks": ("Steps", {"title": ("text", "Step"), "done": ("text", "Done")}),
              # its files, kept on the hub; Open fetches (or reads this device's copy) and opens it
              "files": ("Files", {"name": ("text", "File"), "size": ("text", "Size"), "added": ("text", "Added")}),
              "link": ("Link to an event", {"title": ("text", "Event"), "date": ("text", "Day"),
                                            "start": ("text", "At"), "linked": ("text", "Linked")})},
}
#: what a detail list's ROWS may do (a detail row is one thing of the item:
#: a timer's session, a counter's press), per source and detail: Add (the
#: action and its inputs, (key, type, label); the item's id goes with it),
#: Edit (the save action and each key's (type, label, choices)), Split and
#: Delete (asked first). Types: text, number, datetime (YYYY-MM-DD HH:MM).
DETAIL_ROWS: dict[str, dict[str, dict]] = {
    "timers": {"sessions": {
        "add": ("timer_session.create", (("start_time", "datetime", "Started"), ("end_time", "datetime", "Ended"),
                                         ("notes", "text", "Notes"))),
        "edit": ("timer_session.update", {"start_time": ("datetime", "Started", ()),
                                          "end_time": ("datetime", "Ended", ()), "notes": ("text", "Notes", ())}),
        "split": "timer_session.split", "delete": "timer_session.delete"}},
    "counters": {"presses": {
        "add": ("counter_press.create", (("pressed_at", "datetime", "When"), ("delta", "number", "Count"),
                                         ("amount", "number", "Worth, if not the usual price"),
                                         ("label", "text", "Note"))),
        "edit": ("counter_press.update", {"pressed_at": ("datetime", "When", ()), "delta": ("number", "Count", ()),
                                          "label": ("text", "Note", ())}),
        "delete": "counter_press.delete"},
        "payouts": {
        "edit": ("counter_payout.update", {"payout_at": ("datetime", "Paid", ()), "amount": ("number", "Amount", ()),
                                           "note": ("text", "Note", ())}),
        "delete": "counter_payout.delete"}},
    "courses": {"assignments": {
        "edit": ("assignment.update", {"title": ("text", "Title", ()), "due_date": ("date", "Due", ())}),
        "actions": ("assignment.toggle", "assignment.to_event"), "delete": "assignment.delete"}},
    # a row's id is "<to-do id>.<event id>": the one row names both
    # a step's row id is "<to-do id>.<step id>" (routes go through the to-do)
    "todos": {"link": {"actions": ("todo.link",)},
              "subtasks": {"add": ("subtask.create", (("title", "text", "Step"),)),
                           "edit": ("subtask.update", {"title": ("text", "Step", ())}),
                           "actions": ("subtask.toggle",), "delete": "subtask.delete"},
              # Add picks a file on the device (an input of type "file", read by the client, never a path
              # sent to the server); Open is the client's own (fetch or read the copy, then open)
              "files": {"add": ("attachment.add", (("file", "file", "File"),)),
                        "actions": ("attachment.open",), "delete": "attachment.delete"}},
}
DETAILS["counters"]["presses"] = ("Every press", {"when": ("text", "When"), "delta": ("count", "Count"),
                                              "label": ("text", "Note"), "amount": ("money", "Worth")})
DETAIL_ACTIONS = tuple(dict.fromkeys(
    a for per in DETAIL_ROWS.values() for d in per.values()
    for a in (d.get("add", ("",))[0], d.get("edit", ("",))[0], *d.get("actions", ()), d.get("split", ""),
              d.get("delete", "")) if a))
#: sources whose item can be PREVIEWED on a date and then APPLIED (the
#: `apply` block): source -> (preview action, apply action)
APPLY_SOURCES: dict[str, tuple[str, str]] = {"plans": ("plan.preview", "plan.apply")}
#: sources whose item holds an ORDERED LIST a person edits in place (the
#: `list_editor` block): the list's key, each entry's keys (kind, label), and
#: the action that saves the item whole (the server validates it again)
EDITABLE: dict[str, dict] = {
    "plans": {"list": "items", "save": "plan.save", "keys": {
        "day": ("text", "Day"), "start": ("text", "Start"), "end": ("text", "End"),
        "title": ("text", "Title"), "category": ("text", "Category"), "location": ("text", "Location"),
        "notes": ("text", "Notes"), "also_todo": ("bool", "Also a to-do")}},
    # a saved ranking (features/ranker/view.py): the column naming a row, then
    # its three lists, one table each; `option` / `options` pick from the
    # columns of the table on screen, sent with the item (`options`)
    "ranker_recipe": {"save": "ranker_recipe.save", "save_as": "ranker_recipe.save_as",
                      "fields": {"key": ("option", "Rows are named by")},
                      "lists": {
                          "criteria": {"label": "Rank by", "keys": {
                              "column": ("option", "Column"), "better": ("choice:higher|lower", "Better"),
                              "weight": ("number", "Weight")}},
                          "filters": {"label": "Only rows where", "keys": {
                              "column": ("option", "Column"), "op": ("choice:>=|>|<=|<|=|!=", "Is"),
                              "value": ("text", "Value")}},
                          "derived": {"label": "Added-up columns", "keys": {
                              "name": ("text", "New column"), "sum": ("options", "Adds up")}}}},
    # a routine as one list of set rows (features/workout/view.py): an exercise
    # named (a new name joins the catalogue), what the set measures, its
    # targets; ticked rows of two exercises in a row are one superset
    "workout_template": {"save": "workout_template.save", "save_as": "workout_template.save_as",
                         "fields": {"name": ("text", "Name"),
                                    "default_rest_between_sets": ("number", "Rest between sets, seconds"),
                                    "default_rest_between_exercises": ("number", "Rest between exercises, seconds")},
                         "lists": {"sets": {"label": "Sets", "keys": {
                             "exercise": ("option_new", "Exercise"), "type": ("choice:reps|time|distance", "Kind"),
                             "reps": ("number", "Reps"), "seconds": ("number", "Seconds"),
                             "weight": ("number", "kg"), "distance": ("number", "Metres"),
                             "rest": ("number", "Rest, s"), "superset": ("bool", "Superset with next")}}}},
    # a logged workout: its times, notes and every set as it was done (or skipped)
    "workout_session": {"save": "workout_session.save",
                        "fields": {"started_at": ("text", "Started"), "ended_at": ("text", "Ended"),
                                   "notes": ("text", "Notes")},
                        "lists": {"sets": {"label": "Sets", "keys": {
                            "exercise": ("option_new", "Exercise"), "type": ("choice:reps|time", "Kind"),
                            "reps": ("number", "Reps"), "seconds": ("number", "Seconds"),
                            "weight": ("number", "kg"), "skipped": ("bool", "Skipped")}}}},
}
#: the kinds a list editor's cell may be: text, bool, number, choice:<a>|<b>
#: (labels in CHOICE_LABELS), option (one of the item's `options[key]`, sent
#: with it), option_new (one of them or a new name typed), options (several
#: of them, a list)
EDIT_KINDS = ("text", "bool", "number", "choice", "option", "option_new", "options")


def editable_lists(source: str) -> dict[str, dict]:
    """An editable source's lists: name -> {label, keys}. A source with one
    list names it `list` and its entry keys `keys` (plans)."""
    ed = EDITABLE[source]
    if "lists" in ed:
        return ed["lists"]
    return {ed["list"]: {"label": "", "keys": ed["keys"]}}


#: sources a `grid` block draws as a table whose COLUMNS come with the data
#: (each implemented in its feature's folder): source -> the action that keeps
#: which columns show ("" = chosen on the screen only)
GRID_SOURCES: dict[str, dict[str, str]] = {
    # the table on screen ranked by the ranking in use (features/ranker/view.py)
    "ranker_table": {"show": "ranker_recipe.show"},
}
#: what a `drop` block sends: action -> its ONE route, and per multipart part
#: the file kinds that go as it (by extension); anything else is refused on
#: the device before sending. `status`: a grid source whose `loaded` line says
#: what was dropped last.
UPLOADS: dict[str, dict] = {
    # a table, pictures whose numbers narrow it, or both at once
    "ranker.load": {"route": "/ranker/rank", "status": "ranker_table", "parts": {
        "table": ("html", "htm", "csv", "tsv", "json", "txt"),
        "image": ("png", "jpg", "jpeg", "heic", "heif", "gif", "bmp", "tif", "tiff", "webp")}},
}
#: sources a `query_table` sums by fixed queries: the dimensions it groups and
#: filters by, and what a group can measure (`playground/atlas.py` for code)
QUERY_SOURCES: dict[str, dict[str, tuple[str, ...]]] = {
    "code_files": {"dimensions": ("platform", "layer", "feature", "language", "category"),
                   "measures": ("lines", "files")},
}
#: What a form asks for to MAKE an item of the app's own (not a tab's
#: record): per add action its inputs, (key, type, label). Types: text, date,
#: and "pick:<source>", one item of that source picked by its title (the
#: server sends the options with the form, `routes._form`).
#: the classic colours offered as swatches (any other shade is picked as #rrggbb)
NEW_COLOURS = {"blue": "#1a6fc4", "green": "#2e7d32", "orange": "#ef6c00", "red": "#c62828",
               "purple": "#6a1b9a", "teal": "#00897b", "pink": "#d81b60", "yellow": "#f9a825",
               "brown": "#6d4c41", "grey": "#616161"}
#: the currencies a new timer or counter may count in (the first is the default)
NEW_CURRENCIES = ("ILS", "USD", "EUR", "GBP")
ADD_INPUTS: dict[str, tuple[tuple[str, str, str], ...]] = {
    # Add task (Gil, 2026-12-02): the title typed, the rest one tap each
    "todo.create": (("title", "text", "Title"), ("list_name", "todo_list", "List"),
                    ("due", "due", "Due"), ("priority", "choice:none|low|medium|high", "Priority"),
                    ("tags", "tags", "Tags"), ("quantity", "number", "How many (optional)")),
    # a new timer or counter with its settings at once, as the old Timer tab
    # asked (Gil, 2026-12-02): kinds are text, number, or choice:<a>|<b>
    # (labels in CHOICE_LABELS; a colour is named, its hex in NEW_COLOURS)
    "timer.create": (("title", "text", "Name"), ("color", "colour", "Colour"),
                     ("hourly_rate", "number", "Amount per hour (0 for none)"),
                     ("currency", "choice:" + "|".join(NEW_CURRENCIES), "Currency"),
                     ("timer_type", "choice:work|personal", "Type"),
                     ("direction", "choice:owed_to_me|i_owe", "Who pays")),
    "counter.create": (("title", "text", "Name"), ("price_per_unit", "number", "Amount each press (0 for none)"),
                       ("currency", "choice:" + "|".join(NEW_CURRENCIES), "Currency"),
                       ("direction", "choice:owed_to_me|i_owe", "Who pays"),
                       ("color", "colour", "Colour")),
    "tag.create": (("title", "text", "Tag"),),
    # a person's own to-do list (Gil, 2026-12-06: "allow user to add lists")
    "todo_list.create": (("title", "text", "Name"), ("dated", "bool", "Tasks can have due dates"),
                         ("surprise", "bool", "Surprise me button (picks a random task)")),
    "course.create": (("title", "text", "Course"), ("number", "text", "Number")),
    "assignment.create": (("title", "text", "Assignment"), ("course_id", "pick:courses", "Course"),
                          ("due_date", "date", "Due")),
    "event.create": (("title", "text", "Title"), ("date", "date", "Day"), ("start_time", "time", "Starts"),
                     ("end_time", "time", "Ends")),
    # a new routine, empty, built in its editor (features/workout/view.py)
    "workout_template.create": (("title", "text", "Name"),),
    "flashcard.create": (("front", "text", "Front"), ("back", "text", "Back"),
                         ("set_id", "pick:flashcard_sets", "Set")),
}
#: queues a `pick_queue` block works through one item at a time: what each
#: is (the labelling game's kind), the action a pick runs, and the action
#: offered when the answer says enough picks arrived to learn again
QUEUES: dict[str, dict[str, str]] = {
    "label_events": {"kind": "event", "pick": "label.record", "again": "label.retrain"},
    # the cards due across every set (then new ones), the answer shown before
    # the four grades; text cards only (pictures and ordering stay native)
    "flashcards_due": {"kind": "flashcards", "pick": "flashcard.review", "again": ""},
}
#: the lists the calendar sync may fill (Today and General: `TaskList.calendar_sync`)
_SYNCED_LISTS = tuple(n for n, lst in _BUILTIN_LISTS.items() if lst.calendar_sync)
#: what a BUTTON may run besides an add: pulling the calendar into a list
#: (`todo.sync`, values {"list": "today" | "general"}: today's events into
#: Today, the coming week's into General) and taking the synced ones off again
#: (`todo.clear_synced`, asked first)
#: and how every device keeps a task's files (`todo.attachment_copies`, values
#: {"mode": "every_device" | "on_demand"}, features/tasks/attachments.py)
#: Photo Finder's own (photo_sources): grant a folder picked on this computer,
#: remove one (asked first), read new photos, find their faces
PHOTO_ACTIONS = ("photo.source_add", "photo.source_remove", "photo.index", "photo.faces",
                 "photo.search", "photo.who", "photo.settings")
#: Ranker's new search (`ranker.new`, asked first: the table and the numbers
#: are filed in its history; saved rankings stay)
#: and Surprise me (`todo.surprise`, values {"list": <a list's name>}: an
#: empty tuple of choices means any list's name, checked by the server)
BUTTON_ACTIONS: dict[str, dict[str, tuple[str, ...]]] = {"todo.sync": {"list": _SYNCED_LISTS},
                                                        "todo.surprise": {"list": ()},
                                                        "todo.clear_synced": {},
                                                        "ranker.new": {},
                                                        "todo.attachment_copies": {
                                                            "mode": ("every_device", "on_demand")}}
#: what a cards block may order its items by on screen, per source: key -> how
#: (due: soonest first, no date last; priority: high, medium, low, none)
SORTS: dict[str, dict[str, str]] = {"todos": {"due_date": "due", "priority": "priority"}}
#: What a block may DO. Outside a tab's own rows, only DELETE_ACTIONS delete,
#: one item at a time and after a Yes.
ACTIONS = tuple(dict.fromkeys((
           "rows.add", "rows.update", "rows.delete", "todo.toggle", *ADD_INPUTS,
           *(e["save"] for e in ITEM_FIELDS.values()),
           *(a for acts in ITEM_ACTIONS.values() for a in acts),
           *(a for pair in APPLY_SOURCES.values() for a in pair), *(e["save"] for e in EDITABLE.values()),
           *(e["save_as"] for e in EDITABLE.values() if e.get("save_as")),
           *(g["show"] for g in GRID_SOURCES.values() if g.get("show")), *UPLOADS,
           *sorted({q[k] for q in QUEUES.values() for k in ("pick", "again")} - {""}), *DETAIL_ACTIONS,
           *COMPLETABLE.values(), *BUTTON_ACTIONS,
           "block.query", *PHOTO_ACTIONS)))
#: which of them each kind of block may offer (the editor reads these too)
ROW_ACTIONS = ("rows.update", "rows.delete", "todo.toggle")
ADD_ACTIONS = ("rows.add", *ADD_INPUTS)
FIELD_TYPES = ("text", "number", "date", "bool", "choice")
#: Built-in tabs' names: a custom tab may not take one.
RESERVED = frozenset({"calendar", "tasks", "coursework", "workout", "timer", "teach", "account",
                      "jude", "flashcards", "ranker", "settings", "plans", "ask"})


def _line(v, limit: int) -> str:
    """One line of plain text: no control characters, trimmed, capped."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(v or "")).split())[:limit]


def _lined(name: str, limit: int):
    """A field validator: the field as `_line(v, limit)`."""
    return field_validator(name)(lambda cls, v: _line(v, limit))


def _clamped(name: str, lo: int, hi: int):
    """A field validator: the field as an int held to lo..hi."""
    return field_validator(name)(lambda cls, v: max(lo, min(int(v), hi)))


class TabField(BaseModel):
    key: str
    label: str = ""
    type: str = "text"
    choices: list[str] = []
    required: bool = False

    @field_validator("key")
    @classmethod
    def _key(cls, v):
        if not _SLUG.match(str(v or "")):
            raise ValueError("a field key is lower-case letters, digits and _, starting with a letter")
        return v

    _label = _lined("label", 60)

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in FIELD_TYPES:
            raise ValueError("a field type is text, number, date, bool or choice")
        return v

    @field_validator("choices")
    @classmethod
    def _choices(cls, v):
        if len(v) > MAX_CHOICES:
            raise ValueError(f"at most {MAX_CHOICES} choices")
        return [_line(c, 60) for c in v if _line(c, 60)]

    @model_validator(mode="after")
    def _choice_needs_choices(self):
        if self.type == "choice" and not self.choices:
            raise ValueError(f"{self.key}: a choice field lists its choices")
        if not self.label:
            self.label = self.key.replace("_", " ").capitalize()
        return self


class _Block(BaseModel):
    id: str = ""
    #: which of the tab's record sets a block reads and writes ("" = `fields`)
    set: str = ""

    _id = _lined("id", 40)

    def check(self, types: dict[str, str]) -> None:
        """Raise ValueError when this block names a field the tab lacks, or one
        of the wrong type. `types` is field key -> field type. A block that
        names no field needs no override."""


def _needs(types: dict[str, str], key: str, kinds: tuple[str, ...], what: str) -> None:
    if types.get(key) not in kinds:
        raise ValueError(f"{what} names a {' or '.join(kinds)} field of this tab")


def _period_check(b, types: dict[str, str]) -> None:
    """A period filter reads a date field (or a YYYY-MM text field) of the
    block's record set, and only rows read it."""
    if b.period != "all":
        if getattr(b, "source", "rows") != "rows":
            raise ValueError("a period filter reads a tab's own records")
        # a date, or a month key "YYYY-MM" in a text field (what a period grid keeps)
        _needs(types, b.date_field, ("date", "text"), "a period filter's date_field")


class Heading(_Block):
    type: Literal["heading"]
    text: str
    #: a section that folds: a tap on the heading shows or hides the blocks
    #: after it, up to the next heading. "open" starts shown, "closed" folded.
    fold: Literal["", "open", "closed"] = ""
    #: a smaller heading INSIDE a section ("Timers" under a folded "Archived"):
    #: drawn smaller, and it does not end the fold it sits in
    sub: bool = False

    _t = _lined("text", 120)


class Text(_Block):
    type: Literal["text"]
    text: str

    @field_validator("text")
    @classmethod
    def _t(cls, v):
        return str(v or "")[:2000]


class TickSize(_Block):
    """A slider for how big a task's tick circles are drawn, kept on this
    device like a reading's zoom (Gil, 2026-12-06: "make that configurable,
    under settings in that tab, zoom out/down similar to daily reading")."""
    type: Literal["tick_size"]
    label: str = "Task circle size"

    _l = _lined("label", 60)


class ListBlock(_Block):
    type: Literal["list"]
    source: str = "rows"
    show: list[str] = []                 # which fields a row shows, in order
    actions: list[str] = []              # per-row actions: rows.update, rows.delete, todo.toggle
    limit: int = 100
    #: a search box over the rows' shown text (every word must appear; the
    #: closest matches first: `playground/listquery.py`, the phone's copy beside it)
    search: bool = False
    #: a choice field of the rows to narrow them by (All, or one of its choices)
    filter: str = ""
    #: when above 0, "Show [k]" with k starting here: the top k after search and filter
    top: int = 0

    def check(self, types: dict[str, str]) -> None:
        if (self.search or self.filter or self.top) and self.source != "rows":
            raise ValueError("search, filter and top work on a tab's own rows")
        if self.filter:
            _needs(types, self.filter, ("choice",), "a list's filter")

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in SOURCES:
            raise ValueError(f"a list reads one of: {', '.join(SOURCES)}")
        return v

    @field_validator("actions")
    @classmethod
    def _a(cls, v):
        bad = [a for a in v if a not in ROW_ACTIONS]
        if bad:
            raise ValueError("a list row may offer rows.update, rows.delete or todo.toggle")
        return v

    _l = _clamped("limit", 1, 500)

    _t = _clamped("top", 0, 500)


class Form(_Block):
    type: Literal["form"]
    action: str = "rows.add"
    fields: list[str] = []               # keys of the tab's fields; [] = all of them
    submit: str = "Add"
    #: the id of a daily_line block of this tab: the form's input for that
    #: block's group starts on the group picked there (and follows it)
    follow: str = ""

    @field_validator("action")
    @classmethod
    def _a(cls, v):
        if v not in ADD_ACTIONS:
            raise ValueError(f"a form takes one of: {', '.join(ADD_ACTIONS)}")
        return v

    @field_validator("submit")
    @classmethod
    def _s(cls, v):
        return _line(v, 30) or "Add"


#: what a choice's values read as on screen
CHOICE_LABELS = {"work": "Work", "personal": "Personal", "owed_to_me": "They pay me", "i_owe": "I pay them",
                 "ILS": "₪ shekel", "USD": "$ dollar", "EUR": "€ euro", "GBP": "£ pound",
                 "today": "Today", "general": "General", "ideas": "Ideas", "none": "None", "low": "Low", "medium": "Medium",
                 "high": "High", "higher": "Higher is better", "lower": "Lower is better",
                 "reps": "Reps", "time": "Time", "distance": "Distance", "tomorrow": "Tomorrow", "weekend": "This weekend", "next_week": "Next week",
                 **{k: k.capitalize() for k in NEW_COLOURS}}
#: the quick picks of a "due" input (any other day is picked as YYYY-MM-DD)
DUE_CHOICES = ("none", "today", "tomorrow", "weekend", "next_week")
#: what a create block calls each kind of new thing
CREATE_LABELS = {"timer.create": "Timer", "counter.create": "Counter", "todo.create": "To-do",
                 "workout_template.create": "Routine"}


class Create(_Block):
    """One New button for several kinds of item (a timer or a counter): choose
    the kind, then fill in what that kind needs (its ADD_INPUTS)."""
    type: Literal["create"]
    options: list[str]
    submit: str = "New"

    @field_validator("options")
    @classmethod
    def _o(cls, v):
        if not v or any(a not in ADD_INPUTS for a in v):
            raise ValueError(f"a create block offers some of: {', '.join(ADD_INPUTS)}")
        return list(dict.fromkeys(v))

    @field_validator("submit")
    @classmethod
    def _s(cls, v):
        return _line(v, 30) or "New"


class PhotoSources(_Block):
    """Photo Finder's folders: each granted source with how many photos it
    holds, Add folder (picked on this computer: the pick is the consent),
    Remove (asked first), Read new photos and Find faces with their progress."""
    type: Literal["photo_sources"]


class PhotoSearch(_Block):
    """The one search box: words, a picture, or both. Words alone ("the beach
    last summer with Dana") narrow by time, place and person; a picture adds
    what to look for (an object circled, or a person) and the words narrow it
    (POST /photos/search/object or /face with `request`). Words alone: the request
    becomes a checked filter (POST /photos/search) and the best `k` come back
    as thumbnails, each saying why it matched (who, when, where). A name not
    among the people named in Who is this? is asked about, never guessed."""
    type: Literal["photo_search"]
    k: int = 10

    _k = _clamped("k", 1, 200)


class WhoIsThis(_Block):
    """Name the faces Photo Finder found, one card at a time: the clearest
    face of a group, suggested names, a typed name, Not a person, Skip and
    Never ask (GET/POST /photos/who). A short session; `n` cards at most
    (0 = the Photos setting)."""
    type: Literal["who_is_this"]
    n: int = 0

    _n = _clamped("n", 0, 50)


class FaceSearch(_Block):
    """Find a person by a picture of them: a picture chosen on the device, the
    folders and a period to look in, and the best `k` photos as thumbnails,
    each 'same person' or 'possibly' (POST /photos/search/face)."""
    type: Literal["face_search"]
    k: int = 10

    _k = _clamped("k", 1, 50)


class Button(_Block):
    type: Literal["button"]
    label: str
    action: str
    values: dict[str, str | int | float | bool] = {}

    _l = _lined("label", 40)

    @field_validator("action")
    @classmethod
    def _a(cls, v):
        if v not in ADD_ACTIONS and v not in BUTTON_ACTIONS:
            raise ValueError(f"a button takes one of: {', '.join((*ADD_ACTIONS, *BUTTON_ACTIONS))}")
        return v

    @model_validator(mode="after")
    def _values_fit(self):
        allowed = BUTTON_ACTIONS.get(self.action)
        from assistant.db.todo_lists import NAME_RE

        def fits(k, ch):        # () = a to-do list's name, whichever lists there are
            return NAME_RE.match(str(self.values[k])) if not ch else str(self.values[k]) in ch
        if allowed is not None and (set(self.values) != set(allowed)
                                    or not all(fits(k, ch) for k, ch in allowed.items())):
            want = "; ".join(f"{k}: {' or '.join(ch) or 'a list name'}" for k, ch in allowed.items()) or "no values"
            raise ValueError(f"this button's values are {want}")
        return self


class Stat(_Block):
    type: Literal["stat"]
    label: str
    source: str = "rows"
    measure: Literal["count", "sum"] = "count"
    field: str = ""                      # for sum: a number field of the tab
    #: only the records whose `date_field` falls in this period (today's month / year)
    period: Literal["all", "this_month", "this_year", "year_to_date"] = "all"
    date_field: str = ""

    def check(self, types):
        _period_check(self, types)

    _l = _lined("label", 60)

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in SOURCES:
            raise ValueError(f"a stat reads one of: {', '.join(SOURCES)}")
        return v


def _work_name(v) -> str:
    v = _line(v, 120)
    if any(c in v for c in "/\\") or v.startswith("."):
        raise ValueError("a work is named, not given as a path")
    return v


class ReadingPart(BaseModel):
    """One step of a reading's plan: a book, and the sections of it to read,
    `first` to `last` as a reader names them ("" = its first / its last)."""
    work: str
    first: str = ""
    last: str = ""
    model_config = {"extra": "forbid"}

    @field_validator("work")
    @classmethod
    def _w(cls, v):
        v = str(v or "").strip()
        if not v:
            raise ValueError("a part of a plan names a book")
        return v[:120]

    @field_validator("first", "last")
    @classmethod
    def _sec(cls, v):
        return str(v or "").strip()[:20]


class TextPair(_Block):
    """Two texts side by side, one section a day, the pointer moving by the
    date so it needs no state of its own.

    * source "rows": the tab's records in order, `per_day` of them from
      `start`; `left` / `right` name two text fields.
    * source "corpus": a WORK read from the texts folder the config names
      (`playground/reading.py`); `left` / `right` are two language codes,
      `per_day` sections a day from `start`, the day turning over at
      `turnover` o'clock. `on_missed`: "move_on" (the section is fixed by its
      date) or "wait" (it moves on only by days marked done in the date
      field `marks`)."""
    type: Literal["text_pair"]
    left: str
    right: str
    source: Literal["rows", "corpus"] = "rows"
    work: str = ""
    #: works read after `work`, in order, once it is finished (the rest of
    #: a book's sections, say): one reading, one pointer across all of them
    then: list[str] = []
    start: str = ""
    per_day: int = 1
    turnover: int = 6
    on_missed: Literal["move_on", "wait"] = "move_on"
    marks: str = ""
    #: where a corpus reading begins, as a reader names it: a chapter of
    #: `work` ("3"), or with numbering "daf" a page ("12a")
    begin: str = ""
    #: how a corpus work's sections are named: "chapter" (their numbers), or
    #: "daf" for a Talmud tractate, whose sections are amudim (3 is 2a)
    numbering: Literal["chapter", "daf"] = "chapter"
    #: the plan as the reader builds it (Gil, 2026-12-05): books in any order,
    #: each from a section to a section, a book more than once if wanted; when
    #: set it is the reading, and `work` / `then` / `begin` only mirror it
    parts: list[ReadingPart] = Field(default_factory=list, max_length=60)

    @field_validator("start")
    @classmethod
    def _start(cls, v):
        if v:
            import datetime
            try:
                datetime.date.fromisoformat(str(v))
            except ValueError:
                raise ValueError("start is a date, YYYY-MM-DD") from None
        return v

    _per = _clamped("per_day", 1, 50)

    _turn = _clamped("turnover", 0, 23)

    @field_validator("work")
    @classmethod
    def _work(cls, v):
        return _work_name(v)

    @field_validator("then")
    @classmethod
    def _then(cls, v):
        if len(v) > 50:
            raise ValueError("a text_pair reads at most 50 works in a row")
        return [_work_name(w) for w in v]

    def check(self, types):
        if self.source == "rows":
            _needs(types, self.left, ("text",), "a text_pair's left")
            _needs(types, self.right, ("text",), "a text_pair's right")
            return
        for lang in (self.left, self.right):
            if not re.fullmatch(r"[a-z]{2,8}", lang):
                raise ValueError("a corpus text_pair's left and right are language codes, like en")
        if not self.work:
            raise ValueError("a corpus text_pair names its work")
        if self.on_missed == "move_on" and not self.start:
            # without it every day is the first day: the reading never moves
            raise ValueError("a reading that moves on by the date names its start date")
        if not re.fullmatch(r"(\d{1,4}[ab]?)?", self.begin.strip()):
            raise ValueError("begin is a chapter number, or a daf like 12a")
        if self.on_missed == "wait" or self.marks:
            _needs(types, self.marks, ("date",), "a text_pair's marks")


class DayMarks(_Block):
    """A done / not-done mark per day, like a training log: a day is done when
    a record of this tab has that date in `field`. Tapping a day adds that
    record, or deletes it (rows.add / rows.delete)."""
    type: Literal["day_marks"]
    field: str
    days: int = 28
    label: str = ""
    #: shown behind the block's "i": how the marks work (a default says it)
    info: str = ""
    #: drawn open; by default it is one line (the run) that opens to the grid
    open: bool = False
    #: the reading it marks (a text_pair's id): a tap on a day opens that day's
    #: section to read and mark, and a day marked after it was due shows as late
    reads: str = ""

    _d = _clamped("days", 7, 371)

    _l = _lined("label", 60)

    _i = _lined("info", 400)

    def check(self, types):
        _needs(types, self.field, ("date",), "day_marks")


class Table(_Block):
    """The tab's records grouped by one field: a count per group, a sum of a
    number field when `sum` names one, and a bar per group when `chart`."""
    type: Literal["table"]
    group_by: str
    sum: str = ""
    chart: Literal["none", "bar"] = "bar"
    period: Literal["all", "this_month", "this_year", "year_to_date"] = "all"
    date_field: str = ""

    def check(self, types):
        _period_check(self, types)
        _needs(types, self.group_by, ("text", "choice", "date", "bool"), "a table's group_by")
        if self.sum:
            _needs(types, self.sum, ("number",), "a table's sum")


#: what a card's options are for, by group, with a sentence each (Gil,
#: 2026-12-02: "mark as paid and the by-day views don't go together", and an
#: i to say what each does). A detail list (DETAILS) is History unless named.
ACTION_HELP: dict[str, tuple[str, str]] = {
    "counter.cashout": ("Money", "Record a payment for everything owed so far and start counting what is "
                                 "owed from zero. The presses stay in History."),
    "counter.reset": ("Manage", "Throw away the presses since the last cash-out and start the count at zero. No payment is "
                      "recorded; cashed-out presses and their payments stay."),
    "counter.delete": ("Manage", "Delete this counter with its presses and payments."),
    "timer.delete": ("Manage", "Delete this timer with its sessions."),
    "todo.up": ("Order", "Move this task one place up its list."),
    "todo.down": ("Order", "Move this task one place down its list."),
    "todo.today": ("Do", "Move this task onto Today."),
    "todo.to_event": ("Calendar", "Put this task on the calendar as an event at its due day."),
    "todo.unlink": ("Calendar", "Stop linking this task to its calendar event (both stay)."),
    "todo.link": ("Calendar", "Link this task to an event on the calendar."),
    "todo.delete": ("Manage", "Delete this task, with its steps and files."),
    "todo.toggle": ("Do", "Tick this task done, or back to open."),
    "todo_list.up": ("Order", "Move this list one place left on the Tasks switch."),
    "todo_list.down": ("Order", "Move this list one place right on the Tasks switch."),
    "todo_list.delete": ("Manage", "Delete this list; its tasks move to General. Today, General and Ideas "
                                   "come with the app and stay."),
    "edit": ("Manage", "Change this item's settings: its name, amounts, colour and the rest."),
}
#: a detail list's sentence (source, detail) -> (group, sentence)
DETAIL_HELP: dict[tuple[str, str], tuple[str, str]] = {
    ("counters", "presses"): ("History", "Every press, with when it happened; add, change or remove one."),
    ("counters", "day"): ("History", "How many presses, and what they were worth, each day."),
    ("counters", "week"): ("History", "How many presses, and what they were worth, each week."),
    ("counters", "month"): ("History", "How many presses, and what they were worth, each month."),
    ("counters", "payouts"): ("History", "Every cash out: when, and how much."),
    ("timers", "sessions"): ("History", "Every session: when it started and stopped, and its notes."),
    ("todos", "subtasks"): ("Details", "The task's steps, each ticked on its own."),
    ("todos", "files"): ("Details", "Files kept with the task."),
    ("todos", "link"): ("Calendar", "Pick a calendar event to link this task to."),
}
#: the order the groups are shown in
HELP_GROUPS = ("Do", "Money", "History", "Details", "Calendar", "Order", "Manage")
#: actions a compact card draws as its tick, at the start of the row
TICK_ACTIONS = ("todo.toggle", "assignment.toggle", "subtask.toggle")

#: One card design for every tab (Gil, 2026-12-24, critique #7): a title, one
#: big FIGURE, at most CARD_FACTS facts written "label value", one PRIMARY
#: action, everything else behind the card's ⋯. Decided here, once, so the
#: Mac and the phone draw the same card from the same answer (`card_shape`).
#: The figure is the first shown key of one of these kinds.
FIGURE_KINDS = ("duration", "count", "money", "due")
CARD_FACTS = 3
#: an action that is never a card's primary: moves, bulk ones and anything
#: asked first (a delete is never drawn as prominently as Done)
_NOT_PRIMARY = (".up", ".down", ".delete")
#: an action whose partner is drawn beside it as an equal (a counter's + and -)
PRIMARY_PAIRS = {"counter.add": "counter.subtract"}


def card_shape(keys: list[dict], actions: list[str], details: list[str]) -> dict:
    """Which shown key is a card's figure, which keys are its facts (in
    order, at most CARD_FACTS; the rest go behind ⋯ as `more_facts`), and
    its primary option: the first action that is not a move, a delete or
    one asked first, else its first detail list ("detail:<name>"), else none."""
    figure = next((k["key"] for k in keys if k.get("kind") in FIGURE_KINDS), "")
    facts = [k["key"] for k in keys if k["key"] != figure]
    primary = [a for a in actions if not a.endswith(_NOT_PRIMARY) and a not in CONFIRM_ACTIONS][:1]
    if primary and primary[0] in PRIMARY_PAIRS and PRIMARY_PAIRS[primary[0]] in actions:
        primary.append(PRIMARY_PAIRS[primary[0]])
    if not primary and details:
        primary = ["detail:" + details[0]]
    return {"figure": figure, "facts": facts[:CARD_FACTS], "more_facts": facts[CARD_FACTS:],
            "primary": primary}


class Segments(_Block):
    """A switch between groups of blocks (Today / General): one group shown at
    a time, each option naming the block ids it shows; a count beside each
    label is its blocks' items."""
    type: Literal["segments"]
    options: list[dict[str, str | list[str]]]
    #: one option PER ITEM of a source, built by the server when the tab is
    #: read (`features/tasks/tab_lists.py` for "todo_lists": one per to-do list,
    #: with Surprise me where the list offers it); `options` is then what a
    #: device draws before it has read the tab once
    each: Literal["", "todo_lists"] = ""
    #: with `each`: the cards block each option's cards are copied from
    template: str = ""

    @field_validator("options")
    @classmethod
    def _o(cls, v):
        if not 2 <= len(v) <= MAX_SEGMENTS:
            raise ValueError(f"a switch has two to {MAX_SEGMENTS} options")
        out = []
        for o in v:
            label, show = o.get("label"), o.get("show")
            if not isinstance(label, str) or not isinstance(show, list) or not all(isinstance(x, str) for x in show):
                raise ValueError("each option is {label, show: [block ids]}")
            out.append({"label": _line(label, 30), "show": show[:10]})
        return out

    @model_validator(mode="after")
    def _each(self):
        if self.each and not self.template:
            raise ValueError("a switch with `each` names its template cards block")
        return self


class Cards(_Block):
    """The items of one of the app's sources as cards: each item's title, the
    keys `show` names (each drawn as its kind: a duration ticks while the item
    runs), and the buttons `actions` names, from what that source allows
    (ITEM_ACTIONS)."""
    type: Literal["cards"]
    source: str
    show: list[str] = []
    actions: list[str] = []
    limit: int = 50
    #: an Edit button per card for the item's settings (ITEM_FIELDS)
    edit: bool = False
    #: only the ARCHIVED items (a source in ARCHIVABLE), to look at or unarchive
    archived: bool = False
    #: only the DONE items (a source in COMPLETABLE), to look at or untick
    completed: bool = False
    #: a "Clear all" button over the done items (with `completed`), asked first with the count
    clear: bool = False
    #: only the items whose key equals the value, e.g. {"list": "today"} (keys of the source)
    match: dict[str, str] = {}
    #: detail lists a card can open (DETAILS of its source), read only
    details: list[str] = []
    #: keys the screen may order the cards by (SORTS of its source), besides as listed
    sorts: list[str] = []
    #: a key whose values the screen filters the cards by (chips: All, each value, None)
    filter: str = ""
    #: a key the cards are grouped by, a heading per value, when more than one value shows
    sections: str = ""
    #: one line per item: a tick (its TICK_ACTIONS action) at the start, the
    #: title and small chips for `show`, every other option behind its More
    compact: bool = False

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in SOURCE_KEYS:
            raise ValueError(f"cards read one of: {', '.join(SOURCE_KEYS)}")
        return v

    _l = _clamped("limit", 1, 200)

    @model_validator(mode="after")
    def _fits_source(self):
        keys = SOURCE_KEYS[self.source]
        bad = [k for k in self.show if k not in keys]
        if bad:
            raise ValueError(f"{self.source} items show only: {', '.join(keys)}")
        allowed = ITEM_ACTIONS.get(self.source, ())
        if any(a not in allowed for a in self.actions):
            raise ValueError(f"{self.source} cards may only offer: {', '.join(allowed) or 'nothing'}")
        if self.edit and self.source not in ITEM_FIELDS:
            raise ValueError(f"{self.source} items have no settings to edit")
        known = DETAILS.get(self.source, {})
        if any(d not in known for d in self.details):
            raise ValueError(f"{self.source} cards open only: {', '.join(known) or 'nothing'}")
        if (self.completed or self.clear) and self.source not in COMPLETABLE:
            raise ValueError(f"only {', '.join(COMPLETABLE)} keep done items")
        if self.clear and not self.completed:
            raise ValueError("clear empties the done items: it needs completed")
        if any(k not in keys or k == "title" for k in self.match) or len(self.match) > 3:
            raise ValueError(f"match takes up to three of: {', '.join(k for k in keys if k != 'title')}")
        self.match = {k: _line(v, 80) for k, v in self.match.items()}
        if self.filter and (self.filter not in keys or keys[self.filter][0] != "text" or self.filter == "title"):
            raise ValueError(f"{self.source} cards filter by a text key other than the title")
        if self.sections and (self.sections not in keys or keys[self.sections][0] != "text"
                              or self.sections == "title"):
            raise ValueError(f"{self.source} cards are grouped by a text key other than the title")
        if any(k not in SORTS.get(self.source, {}) for k in self.sorts):
            raise ValueError(f"{self.source} cards order by: {', '.join(SORTS.get(self.source, {})) or 'nothing'}")
        if self.archived and self.source not in ARCHIVABLE:
            raise ValueError(f"only {', '.join(ARCHIVABLE)} keep archived items")
        if self.details and not self.id:
            raise ValueError("cards with details need an id (the screen asks for a detail by it)")
        return self


class Apply(_Block):
    """Pick an item of a source that can be applied (APPLY_SOURCES), a start
    date on a date picker and how many times; Preview shows what it would
    make and what each would overlap; Apply makes it."""
    type: Literal["apply"]
    source: str
    label: str = ""
    repeat: bool = True

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in APPLY_SOURCES:
            raise ValueError(f"apply reads one of: {', '.join(APPLY_SOURCES)}")
        return v

    _l = _lined("label", 60)


class ListEditor(_Block):
    """An ordered list editor: pick an item of an editable source (EDITABLE),
    and edit its list in place: entries moved up and down, added, changed,
    removed; Save sends the item whole through the source's save action."""
    type: Literal["list_editor"]
    source: str
    show: list[str] = []
    #: which of the item's lists it edits, one table each (a source with
    #: several, `editable_lists`); empty = all of them
    lists: list[str] = []

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in EDITABLE:
            raise ValueError(f"a list editor edits one of: {', '.join(EDITABLE)}")
        return v

    @model_validator(mode="after")
    def _keys(self):
        every = editable_lists(self.source)
        if any(n not in every for n in self.lists):
            raise ValueError(f"its lists are: {', '.join(every)}")
        if self.show and len(every) > 1:
            raise ValueError("show picks the keys of a single list; this source has several (lists)")
        keys = next(iter(every.values()))["keys"]
        if any(k not in keys for k in self.show):
            raise ValueError(f"its entries show only: {', '.join(keys)}")
        return self


class Grid(_Block):
    """A table whose columns come WITH the data (GRID_SOURCES): a header to
    sort by on screen, a Columns menu (kept by the source's `show` action),
    Copy the rows as shown, Export them as CSV, and a row's `why` when it is
    pointed at or tapped. A summary line, notes and a missing line above."""
    type: Literal["grid"]
    source: str
    copy_rows: bool = True
    export: bool = True
    columns: bool = True
    #: said when there are no rows yet
    empty: str = ""

    _e = _lined("empty", 200)

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in GRID_SOURCES:
            raise ValueError(f"a grid reads one of: {', '.join(GRID_SOURCES)}")
        return v

    @model_validator(mode="after")
    def _named(self):
        if not self.id:
            raise ValueError("a grid needs an id (the screen keeps its sort and columns by it)")
        return self


class Drop(_Block):
    """Files dropped, chosen or pasted, sent through ONE upload action
    (UPLOADS): each file as the part its kind names, anything else refused on
    the device. While it sends it says so; then the tab is read again."""
    type: Literal["drop"]
    action: str
    label: str = ""
    hint: str = ""

    _l = _lined("label", 80)
    _h = _lined("hint", 200)

    @field_validator("action")
    @classmethod
    def _a(cls, v):
        if v not in UPLOADS:
            raise ValueError(f"a drop sends one of: {', '.join(UPLOADS)}")
        return v


class QueryTable(_Block):
    """A source summed in groups by fixed queries (QUERY_SOURCES): grouped by
    one dimension, filtered by a value picked on screen for each dimension in
    `picks`, measured in `measure`, with a bar per group. No query, column or
    path is ever written in a description: only these names."""
    type: Literal["query_table"]
    source: str
    group_by: str
    measure: str = ""
    picks: list[str] = []

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in QUERY_SOURCES:
            raise ValueError(f"a query table reads one of: {', '.join(QUERY_SOURCES)}")
        return v

    @model_validator(mode="after")
    def _fits(self):
        q = QUERY_SOURCES[self.source]
        if not self.id:
            raise ValueError("a query table needs an id (the screen asks for it again by it)")
        if self.group_by not in q["dimensions"] or any(p not in q["dimensions"] for p in self.picks):
            raise ValueError(f"it groups and picks by: {', '.join(q['dimensions'])}")
        if not self.measure:
            self.measure = q["measures"][0]
        if self.measure not in q["measures"]:
            raise ValueError(f"it measures: {', '.join(q['measures'])}")
        return self


class PickQueue(_Block):
    """One item of a queue (QUEUES) at a time: its text, the app's guess shown
    after it, the options as buttons and Skip. A pick runs the queue's action
    and moves on; at the end, Keep going reads the next batch, and Learn again
    appears when the answer says enough picks arrived."""
    type: Literal["pick_queue"]
    source: str
    prompt: str = ""
    size: int = 20

    @field_validator("source")
    @classmethod
    def _s(cls, v):
        if v not in QUEUES:
            raise ValueError(f"a pick queue reads one of: {', '.join(QUEUES)}")
        return v

    _p = _lined("prompt", 120)

    _n = _clamped("size", 1, 100)


#: how much a daily line may tell the model about its lines (the tab's own brief)
ABOUT_MAX = 1500


class DailyLine(_Block):
    """One line a day from the block's record set, per group when `group`
    names a choice field (a genre switch, plus Any); Shuffle picks another
    and today keeps it. With `drafts` (a record set holding the same two
    fields), Suggest asks the model for a few new lines, which wait there
    until accepted one at a time or all at once (playground/daily_line.py).
    `about` says what the lines are, for the model; never code."""
    type: Literal["daily_line"]
    text: str = "line"
    group: str = ""
    drafts: str = ""
    about: str = ""
    #: the hint in Suggest's request box, in the tab's own words ("" = a plain one)
    hint: str = ""
    #: the hour a new day's line arrives (0 = midnight)
    turnover: int = 0

    _h = _lined("hint", 80)

    @field_validator("about")
    @classmethod
    def _a(cls, v):
        return _line(v, ABOUT_MAX)

    _t = _clamped("turnover", 0, 23)

    def check(self, types: dict[str, str]) -> None:
        _needs(types, self.text, ("text",), "a daily line's text")
        if self.group:
            _needs(types, self.group, ("choice",), "a daily line's group")


class Computed(BaseModel):
    """A column worked out from two others: a minus b, a plus b, a as a percent of b."""
    key: str
    label: str = ""
    op: Literal["minus", "plus", "percent"]
    of: list[str]

    @field_validator("key")
    @classmethod
    def _k(cls, v):
        if not _SLUG.match(str(v or "")):
            raise ValueError("a computed column's key is lower-case letters, digits and _")
        return v

    @field_validator("of")
    @classmethod
    def _of(cls, v):
        if len(v) != 2:
            raise ValueError("a computed column works on two columns")
        return v


class PeriodGrid(_Block):
    """Rows of one record set (`rows_set`, e.g. categories) against a month
    picked on screen. The number `columns` are kept in the block's own set
    (`set`), one record per month and row (its text fields `period` and
    `row`), and pre-filled from a field of the row (`defaults`) or else from
    last month. Computed columns and a totals row; `colour` names the computed
    column drawn green when at least zero and red below."""
    type: Literal["period_grid"]
    rows_set: str = ""
    label_field: str
    active_field: str = ""
    columns: list[str]
    defaults: dict[str, str] = {}
    computed: list[Computed] = []
    colour: str = ""
    totals: bool = True
    #: a text field of the block's set shown as an editable note per row ("" = none)
    note: str = ""
    #: two of its columns, [budget, actual]: per row a pair of bars, the actual
    #: green when at most the budget and red above it ([] = no bars)
    bars: list[str] = []
    #: an Edit switch at the grid's top: the rows themselves (rows_set) changed
    #: in place, a label renamed, a row's other fields, a row removed or added
    editable: bool = False


class TimeChart(_Block):
    """Sums of number fields of a record set by month, over the last `months`
    months, as bars or lines. A record's month is its `period_field`: a date
    field, or a text field holding YYYY-MM (what a period grid keeps)."""
    type: Literal["time_chart"]
    period_field: str
    series: list[str]
    months: int = 12
    style: Literal["bars", "lines"] = "bars"
    label: str = ""

    _m = _clamped("months", 2, 60)

    _l = _lined("label", 60)

    def check(self, types):
        _needs(types, self.period_field, ("date", "text"), "a time chart's period_field")
        if not self.series or len(self.series) > 4:
            raise ValueError("a time chart draws one to four series")
        for k in self.series:
            _needs(types, k, ("number",), "a time chart's series")


#: what a flags block may look for in a period grid's months (each a fixed
#: computation in routes.py, never an expression)
FLAG_CHECKS = ("over_running", "biggest_over", "trend")


class Flags(_Block):
    """What stands out in a period grid's months (`grid`, the id of a
    period_grid block of this tab), comparing its `budget` and `actual`
    columns over the last `months` months: rows over budget two or more months
    running, the biggest overspends (`top` of them), and the last three months
    against the three before."""
    type: Literal["flags"]
    grid: str
    budget: str
    actual: str
    checks: list[Literal["over_running", "biggest_over", "trend"]] = list(FLAG_CHECKS)
    months: int = 12
    top: int = 3
    label: str = ""

    _m = _clamped("months", 6, 36)

    _t = _clamped("top", 1, 10)

    _l = _lined("label", 60)


class SessionTotals(_Block):
    """Totals of the timers' sessions (the Mac's old Stats view): over a
    period picked on screen (`periods`: the last 7 days, the last 30, or all
    time) and the active timers ticked on screen (none ticked = all of them),
    the time tracked, the earnings per currency, how many timers and how many
    sessions. `export` offers the sessions behind those totals as a CSV file.
    Each total is a fixed computation in routes.py."""
    type: Literal["session_totals"]
    export: bool = True
    label: str = ""

    _l = _lined("label", 60)


class Chat(_Block):
    """A conversation with the model about the person's own data (the Ask
    tab, T25): the turns, each answer's tool calls folded under it, a
    proposed change as a button that sends it to the engine like typed text,
    a box to ask, the conversation list, and the tab's settings. `source`
    names the backend from a whitelist (`assistant/features/ask/view.py`)."""
    type: Literal["chat"]
    source: Literal["ask"] = "ask"
    prompt: str = ""

    @field_validator("prompt")
    @classmethod
    def _p(cls, v):
        return _line(v, 120)


#: the periods a session_totals block picks between: key -> (label, days back; 0 = all time)
TOTAL_PERIODS: dict[str, tuple[str, int]] = {"week": ("Week", 7), "month": ("Month", 30), "all": ("All time", 0)}


Block = Annotated[Heading | Text | ListBlock | Form | Create | Segments | PhotoSources | FaceSearch | PhotoSearch | WhoIsThis | Button | Stat | TextPair | DayMarks | Table | Cards
                  | Apply | ListEditor | QueryTable | PeriodGrid | TimeChart | Flags | PickQueue
                  | SessionTotals | TickSize | DailyLine | Chat | Grid | Drop,
                  Field(discriminator="type")]
#: every block type this schema knows, read off the union above
BLOCK_TYPES = tuple(m.model_fields["type"].annotation.__args__[0]
                    for m in (Heading, Text, ListBlock, Form, Create, Segments, PhotoSources, FaceSearch, PhotoSearch, WhoIsThis, Button, Stat, TextPair, DayMarks, Table, Cards,
                              Apply, ListEditor, QueryTable, PeriodGrid, TimeChart, Flags, PickQueue,
                              SessionTotals, TickSize, DailyLine, Chat, Grid, Drop))


class TabSettings(BaseModel):
    """A tab's own settings, each a fixed key. `currency`: an ISO 4217 code
    (three capital letters) that money amounts are shown in, or "" for none."""
    currency: str = ""

    @field_validator("currency")
    @classmethod
    def _cur(cls, v):
        v = str(v or "").strip().upper()
        if v and not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("a currency is a three-letter code, like EUR")
        return v


class TabSpec(BaseModel):
    version: int = VERSION
    name: str
    label: str
    icon: str = "square.grid.2x2"
    order: int = 900
    fields: list[TabField] = []
    #: more record sets beside `fields`, each its own fields (a list of
    #: categories AND the month's entries against them, say)
    sets: dict[str, list[TabField]] = {}
    settings: TabSettings = TabSettings()
    #: the widest its content grows on a big screen, in points, centred (0:
    #: the whole window). A list read top to bottom (Tasks) reads badly 1,600
    #: points wide (critique #16); a phone is narrower than any of these.
    width: int = 0
    blocks: list[Block] = []

    @field_validator("width")
    @classmethod
    def _w(cls, v):
        v = int(v or 0)
        return 0 if v <= 0 else max(480, min(v, 1600))

    @field_validator("version")
    @classmethod
    def _v(cls, v):
        if int(v) > VERSION:
            raise ValueError(f"written by a newer app (version {int(v)}; this one reads {VERSION})")
        return int(v)

    @field_validator("name")
    @classmethod
    def _n(cls, v, info: ValidationInfo):
        if not _SLUG.match(str(v or "")):
            raise ValueError("a tab's name is lower-case letters, digits and _, starting with a letter")
        # A built-in's own description ships with the app (`catalog.bundled`)
        # and is validated with context {"builtin": True}; a user's never is.
        if v in RESERVED and not (info.context or {}).get("builtin"):
            raise ValueError("that name belongs to a built-in tab")
        return v

    @field_validator("label")
    @classmethod
    def _lab(cls, v):
        v = _line(v, 30)
        if not v:
            raise ValueError("a tab needs a label")
        return v

    @field_validator("icon")
    @classmethod
    def _icon(cls, v):
        v = str(v or "")
        if not re.match(r"^[a-z0-9.]{1,60}$", v):
            raise ValueError("an icon is a symbol name, like square.grid.2x2")
        return v

    @field_validator("fields")
    @classmethod
    def _f(cls, v):
        if len(v) > MAX_FIELDS:
            raise ValueError(f"at most {MAX_FIELDS} fields")
        keys = [f.key for f in v]
        if len(keys) != len(set(keys)):
            raise ValueError("two fields share a key")
        return v

    @field_validator("sets")
    @classmethod
    def _sets(cls, v):
        if len(v) > MAX_SETS:
            raise ValueError(f"at most {MAX_SETS} record sets")
        for name, fields in v.items():
            if not _SLUG.match(str(name)):
                raise ValueError("a record set's name is lower-case letters, digits and _")
            if len(fields) > MAX_FIELDS:
                raise ValueError(f"at most {MAX_FIELDS} fields")
            keys = [f.key for f in fields]
            if len(keys) != len(set(keys)):
                raise ValueError(f"two fields of {name} share a key")
        return v

    def fields_of(self, record_set: str = "") -> list[TabField]:
        return self.sets.get(record_set, []) if record_set else self.fields

    @field_validator("blocks")
    @classmethod
    def _b(cls, v):
        if len(v) > MAX_BLOCKS:
            raise ValueError(f"at most {MAX_BLOCKS} blocks")
        return v

    @model_validator(mode="after")
    def _references_resolve(self):
        """Every field a block names is one of the tab's, so a renderer never
        meets a dangling name."""
        for i, b in enumerate(self.blocks):
            try:
                if b.set and b.set not in self.sets:
                    raise ValueError("names a record set this tab does not have")
                fields = self.fields_of(b.set)
                keys = {f.key for f in fields}
                types = {f.key: f.type for f in fields}
                self._check_block(b, keys, types)
            except ValueError as e:
                # where, in words a person can find: the editor marks the block
                raise ValueError(f"block {i + 1} ({b.type}): {e}") from None
        return self

    def _check_block(self, b, keys: set, types: dict) -> None:
        named = []
        if isinstance(b, ListBlock) and b.source == "rows":
            named = b.show
        elif isinstance(b, Form) and b.action == "rows.add":
            named = b.fields
        elif isinstance(b, Button) and b.action == "rows.add":
            named = list(b.values)
        elif isinstance(b, Stat) and b.measure == "sum":
            if b.source != "rows" or types.get(b.field) != "number":
                raise ValueError("a sum adds up a number field of this tab")
        missing = [k for k in named if k not in keys]
        if missing:
            raise ValueError(f"names fields this tab does not have: {', '.join(missing)}")
        if isinstance(b, Form) and b.action == "rows.add" and not keys:
            raise ValueError("a form that adds rows needs the tab to declare fields")
        b.check(types)
        if isinstance(b, PeriodGrid):
            self._check_grid(b, types)
        if isinstance(b, Form) and b.follow:
            d = next((x for x in self.blocks if isinstance(x, DailyLine) and x.id == b.follow), None)
            if d is None or not d.group or d.set != b.set:
                raise ValueError("follow names a daily line of the same records that has a group")
        if isinstance(b, DailyLine) and b.drafts:
            if b.drafts not in self.sets or b.drafts == b.set:
                raise ValueError("drafts names another record set of this tab")
            dtypes = {f.key: f.type for f in self.sets[b.drafts]}
            for k in (b.text, b.group):
                if k and dtypes.get(k) != types.get(k):
                    raise ValueError(f"its drafts set holds the same '{k}' field as its lines")
        if isinstance(b, Flags):
            g = next((x for x in self.blocks if isinstance(x, PeriodGrid) and x.id and x.id == b.grid), None)
            if g is None:
                raise ValueError("grid names the id of a period grid of this tab")
            if b.budget not in g.columns or b.actual not in g.columns or b.budget == b.actual:
                raise ValueError("budget and actual name two of that grid's columns")

    def _check_grid(self, b, entry_types: dict) -> None:
        if not b.set:
            raise ValueError("a period grid keeps its numbers in a record set of their own (set)")
        if b.rows_set and b.rows_set not in self.sets:
            raise ValueError("its rows_set is not a record set of this tab")
        row_types = {f.key: f.type for f in self.fields_of(b.rows_set)}
        _needs(row_types, b.label_field, ("text", "choice"), "a period grid's label_field")
        if b.active_field:
            _needs(row_types, b.active_field, ("bool",), "a period grid's active_field")
        for key in ("period", "row"):
            _needs(entry_types, key, ("text",), f"its set's '{key}' field")
        if not b.columns:
            raise ValueError("a period grid has at least one column")
        for c in b.columns:
            _needs(entry_types, c, ("number",), "a period grid's column")
        for c, src in b.defaults.items():
            if c not in b.columns:
                raise ValueError("a default fills one of its columns")
            _needs(row_types, src, ("number",), "a column's default")
        known = list(b.columns)
        for c in b.computed:
            if any(x not in known for x in c.of) or c.key in known:
                raise ValueError("a computed column works on columns before it, under a new key")
            known.append(c.key)
        if b.note:
            _needs(entry_types, b.note, ("text",), "a period grid's note")
        if b.bars and (len(b.bars) != 2 or any(c not in b.columns for c in b.bars)):
            raise ValueError("bars names two of its columns: the budget, then the actual")
        if b.colour and b.colour not in [c.key for c in b.computed]:
            raise ValueError("colour names one of its computed columns")


def check_row(spec: TabSpec, data: dict, *, partial: bool = False, record_set: str = "") -> dict:
    """A record for this tab, checked against its fields: unknown keys
    dropped, each value of its field's type, required ones present (unless
    `partial`, for an update). ValueError says which field and why, never the value."""
    if not isinstance(data, dict):
        raise ValueError("a record is an object of field values")
    out = {}
    for f in spec.fields_of(record_set):
        if f.key not in data:
            if f.required and not partial:
                raise ValueError(f"{f.label} is required")
            continue
        v = data[f.key]
        if v is None or v == "":
            if f.required:
                raise ValueError(f"{f.label} is required")
            out[f.key] = None
            continue
        if f.type == "text":
            out[f.key] = str(v)[:2000]
        elif f.type == "number":
            if isinstance(v, bool):
                raise ValueError(f"{f.label} is a number")
            try:
                out[f.key] = float(v) if "." in str(v) else int(v)
            except (TypeError, ValueError):
                raise ValueError(f"{f.label} is a number") from None
        elif f.type == "date":
            import datetime
            try:
                out[f.key] = datetime.date.fromisoformat(str(v)[:10]).isoformat()
            except ValueError:
                raise ValueError(f"{f.label} is a date, YYYY-MM-DD") from None
        elif f.type == "bool":
            if not isinstance(v, bool):
                raise ValueError(f"{f.label} is true or false")
            out[f.key] = v
        else:
            if str(v) not in f.choices:
                raise ValueError(f"{f.label} is one of its choices")
            out[f.key] = str(v)
    return out
