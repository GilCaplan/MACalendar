"""Todo voice actions — create, complete, update, delete, query, and subtask management."""

from __future__ import annotations

import re
from typing import ClassVar

from assistant import clock as _clock  # the moment the command was SAID
from assistant.actions import register
from assistant.actions.base import BaseAction, BaseIntent
from assistant.actions.todo.intent import (
    AddSubtaskIntent,
    CompleteSubtaskIntent,
    CompleteTodoIntent,
    CreateTodoIntent,
    DeleteSubtaskIntent,
    DeleteTodoIntent,
    QueryTodoIntent,
    UpdateTodoIntent,
)
from assistant.actions.todo.tagging import auto_tags, resolve_tags
from assistant.common.naming import did_you_mean, for_another, mostly_named, says
from assistant.exceptions import TargetNotFound
from assistant.intent.context import context_memory
from assistant.intent.list_split import split_items

_ANAPHORS = {"it", "that", "this", "the task", "that task", "the last one", "the last task"}

# Mirrors calendar/action.py's _STOP_WORDS (kept as a separate copy rather than
# a shared import — the two matchers evolve independently, same as the rest of
# this module boundary). Filtering these out is what stops a title that is
# ALL filler ("do the thing") from carrying any weight, and stops two
# completely unrelated titles that happen to share only "the" or "a" from
# ever registering as a match.
_STOP_WORDS = {
    "a", "an", "the", "my", "i", "of", "to", "in", "on", "at", "for",
    "it", "is", "be", "was", "and", "or", "that", "this", "out", "off", "up", "down",
}


def _content_words(text: str) -> set[str]:
    """Tokenize for matching, without possessives fragmenting into noise.

    `\\w+` alone splits "Mark's" into {"mark", "s"} and "Ori's" into
    {"ori", "s"} — two titles sharing nothing but that stray "s" token used
    to be enough to "win" a match with no floor beyond > 0 (a real incident:
    "walk mark's dog" matched and completed "Check Ori's Haxaga Assignments").
    Stripping the "'s" before tokenizing removes the token that carried none
    of the actual meaning.
    """
    return set(re.findall(r"\w+", re.sub(r"'s\b", "", text.lower())))


def _find_todo(db, match_title: str) -> dict | None:
    """
    Find the best-matching todo by title.
    Resolves anaphoric pronouns via context memory.
    Uses token-based fuzzy scoring identical to the calendar _find_event pattern.

    Refuses (returns None) rather than guesses when nothing distinctive was
    named at all — completing, deleting or renaming the wrong task on a
    coincidental one-word overlap is worse than answering "not found".
    """
    if match_title.lower().strip() in _ANAPHORS:
        if context_memory.last_todo_id is not None:
            return db.get_todo(context_memory.last_todo_id)
        return None

    if row := context_memory.meant_row("todo", match_title, db.get_todo):
        return row

    raw_needle_words = _content_words(match_title)
    needle_words = raw_needle_words - _STOP_WORDS
    if not needle_words:
        return None

    todos = db.get_todos(include_completed=True)

    # THE WHOLE NAME FIRST, open tasks before done ones (2026-09-24): a task
    # whose title IS the named words wins outright.
    def _norm(t: str) -> str:
        return " ".join(re.findall(r"\w+", (t or "").lower()))
    whole = _norm(match_title)
    exact = [t for t in todos if _norm(t["title"]) == whole]
    if exact:
        exact.sort(key=lambda t: (t.get("completed") or 0))
        return exact[0]

    best_match = None
    best_score = 0
    tied_titles: set = set()

    for todo in todos:
        if for_another(match_title, todo["title"]):
            continue
        title_words = _content_words(todo["title"]) - _STOP_WORDS
        overlap = len(needle_words & title_words)

        clean_needle = match_title.lower().replace("-", " ")
        clean_title = todo["title"].lower().replace("-", " ")
        if says(clean_title, clean_needle) or says(clean_needle, clean_title):
            overlap += 10

        if overlap > best_score:
            best_score = overlap
            best_match = todo
            tied_titles = {_norm(todo["title"])}
        elif overlap == best_score and overlap > 0:
            tied_titles.add(_norm(todo["title"]))

    # A TIE BETWEEN DIFFERENT TASKS IS NOT AN ANSWER (2026-09-24): "delete
    # water the garden" reached here as "water", which 'water the plants' and
    # 'water the garden' match equally — and the plants were deleted. Refusing
    # ("I couldn't find") is the rule for anything that deletes or edits.
    if best_score > 0 and len(tied_titles) > 1:
        return None
    if best_match and best_score < 10 and not mostly_named(needle_words, best_match["title"]):
        return None
    return best_match if best_score > 0 else None


def _find_subtask(db, todo_id: int, subtask_title: str) -> dict | None:
    """Find the best-matching subtask under a given todo. Same possessive/
    stop-word handling as _find_todo, and the same reasoning for it."""
    subtasks = db.get_subtasks(todo_id)
    needle_words = _content_words(subtask_title) - _STOP_WORDS
    if not needle_words:
        return None
    best_match = None
    best_score = 0
    for s in subtasks:
        title_words = _content_words(s["title"]) - _STOP_WORDS
        overlap = len(needle_words & title_words)
        clean_needle = subtask_title.lower().replace("-", " ")
        clean_title = s["title"].lower().replace("-", " ")
        if says(clean_title, clean_needle) or says(clean_needle, clean_title):
            overlap += 10
        if overlap > best_score:
            best_score = overlap
            best_match = s
    return best_match if best_score > 0 else None


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

@register
class CreateTodoAction(BaseAction):
    action_name: ClassVar[str] = "create_todo"
    view_switch: ClassVar[str] = "switch_todo"
    description: ClassVar[str] = (
        "Add one or more tasks/todos/reminders to the task list. "
        "Triggers on: 'add task X', 'remind me to X', 'add tasks X, Y, Z', "
        "'add to my list: X and Y', 'create a todo for X'. "
        "IMPORTANT: for multi-task phrases like 'add tasks: wash dishes, buy groceries', "
        "extract ALL tasks into the 'titles' array. "
        "One item per title: 'buy chicken and rice' is ['buy chicken', 'buy rice'] — "
        "repeat the shared verb, and NEVER summarise several items into one title. "
        "A quantity is NOT a repeat: 'pasta times 5' is ONE title, ['buy pasta'], "
        "never the same title five times. "
        "Supports priority ('high priority', 'urgent') and due date ('due Friday', 'by April 20')."
    )
    intent_model: ClassVar[type[BaseIntent]] = CreateTodoIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "titles": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "One or more task titles — one per thing the user has to do. "
                    "Always use an array. E.g. ['wash dishes'] or ['task A', 'task B']. "
                    "Split coordinated objects and repeat the verb: "
                    "'buy chicken and rice' → ['buy chicken', 'buy rice']; "
                    "'call mom and dad' → ['call mom', 'call dad']. "
                    "Never invent a summary title for a list of items "
                    "(chicken and rice is NOT 'buy groceries'). "
                    "Never repeat a title to express how many: 'pasta x5' is "
                    "['buy pasta'] once — the count is read from the words."
                ),
            },
            "list_name": {
                "type": "string",
                "enum": ["today", "general"],
                "description": (
                    "Which list to add to. Default: 'general'. "
                    "Use 'today' only if the user says today / tonight / this "
                    "morning, afternoon or evening, or the task is due today."
                ),
            },
            "priority": {
                "type": "string",
                "enum": ["none", "low", "medium", "high"],
                "description": (
                    "Task priority. Default: 'none'. "
                    "Use 'high' for 'urgent', 'important', 'high priority'. "
                    "Use 'medium' for 'medium priority'. Use 'low' for 'low priority'."
                ),
            },
            "due_date": {
                "type": "string",
                "description": (
                    "Due date as ISO string YYYY-MM-DD. "
                    "Extract from 'due Friday', 'by April 20', 'for next Monday', etc. "
                    "Omit if no date mentioned."
                ),
            },
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Tag names the user named explicitly ('put it on the groceries list', "
                    "'tag it as coursework'). Omit otherwise — a tag is inferred from the "
                    "title. Names that aren't real tags are ignored."
                ),
            },
        },
        "required": ["titles"],
    }

    def execute(self, intent: CreateTodoIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        todo_cfg = getattr(_config, "todo", None)
        # "Tag mode": auto-apply the configured tag to every voice-created task.
        auto_tag = getattr(todo_cfg, "auto_tag", "") or ""
        infer = getattr(todo_cfg, "auto_tag_infer", True)

        palette = [row["name"] for row in db.get_tags()]
        # Precedence: what the user said > tag mode > what the title looks like.
        said = resolve_tags(intent.tags, palette)

        created = []
        applied: list[list[str]] = []
        for index, title in enumerate(intent.titles):
            if said:
                tags = list(said)
            elif auto_tag:
                tags = [auto_tag]
            elif infer:
                # The rules, then the model stacked behind them — the same
                # labeller `POST /todos` uses, so a typed task and a spoken
                # one come out tagged alike.
                tags = auto_tags(title, palette, _config)
            else:
                tags = []
            qty = intent.quantity_for(index)
            # Stored as words; its icons (`label/title_icons`) are drawn by the views.
            todo_id = db.create_todo(
                title=title,
                list_name=db.todo_list_or_fallback(intent.list_name).name,
                priority=intent.priority,
                due_date=intent.due_date or "",
                tags=tags,
                quantity=qty,
            )
            context_memory.update_todo(todo_id, title)
            created.append(f"{title} ×{qty}" if qty > 1 else title)
            applied.append(tags)

        # the list's own name as the person sees it (a list they made, Ideas, or a renamed built-in)
        list_label = db.todo_list_or_fallback(intent.list_name).label
        priority_label = "" if intent.priority == "none" else f" ({intent.priority} priority)"
        # Name the tasks back when there are few: after "buy chicken and rice"
        # the useful confirmation is which two tasks exist, not that there are two.
        if len(created) == 1:
            what = f"'{created[0]}'"
        elif len(created) <= 3:
            what = ", ".join(f"'{t}'" for t in created[:-1]) + f" and '{created[-1]}'"
        else:
            what = f"{len(created)} tasks"
        shared = applied[0] if applied and all(t == applied[0] for t in applied) else []
        tag_label = f" tagged {shared[0]}" if len(shared) == 1 else ""
        return f"Added {what}{priority_label} to {list_label}{tag_label}."


# ---------------------------------------------------------------------------
# Complete / Uncheck
# ---------------------------------------------------------------------------

@register
class CompleteTodoAction(BaseAction):
    action_name: ClassVar[str] = "complete_todo"
    description: ClassVar[str] = (
        "Mark a task done or undo completion. "
        "Triggers on: 'mark X done', 'check off X', 'complete X', "
        "'mark X as done', 'uncheck X', 'mark X incomplete'."
    )
    intent_model: ClassVar[type[BaseIntent]] = CompleteTodoIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "match_title": {
                "type": "string",
                "description": "Title or partial title of the task to complete. Or 'it' for the last task.",
            },
            "complete": {
                "type": "boolean",
                "description": "True to mark done, False to uncheck. Default: true.",
            },
        },
        "required": ["match_title"],
    }

    def execute(self, intent: CompleteTodoIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        todo = _find_todo(db, intent.match_title)
        if todo is None:
            if intent.match_title.lower().strip() in _ANAPHORS:
                return "I don't remember the last task."
            raise TargetNotFound(f"I couldn't find a task matching '{intent.match_title}'."
                                 + did_you_mean(intent.match_title, [t["title"] for t in db.get_todos()]))

        context_memory.note_touched("todo", todo)
        context_memory.update_todo(todo["id"], todo["title"])
        if intent.complete:
            db.update_todo(todo["id"], completed=1,
                           completed_at=__import__("datetime").datetime.now(__import__("datetime").UTC).isoformat())
            return f"Marked '{todo['title']}' as done."
        else:
            db.update_todo(todo["id"], completed=0, completed_at="")
            return f"Unchecked '{todo['title']}'."


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------

@register
class DeleteTodoAction(BaseAction):
    action_name: ClassVar[str] = "delete_todo"
    description: ClassVar[str] = (
        "Remove a task from the list. "
        "Triggers on: 'delete task X', 'remove X from my list', 'delete it'."
    )
    intent_model: ClassVar[type[BaseIntent]] = DeleteTodoIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "match_title": {
                "type": "string",
                "description": "Title or partial title of the task to delete. Or 'it'.",
            },
        },
        "required": ["match_title"],
    }

    def execute(self, intent: DeleteTodoIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        todo = _find_todo(db, intent.match_title)
        if todo is None:
            if intent.match_title.lower().strip() in _ANAPHORS:
                return "I don't remember the last task."
            raise TargetNotFound(f"I couldn't find a task matching '{intent.match_title}'."
                                 + did_you_mean(intent.match_title, [t["title"] for t in db.get_todos()]))

        context_memory.note_touched("todo", todo)
        db.delete_subtasks_for_todo(todo["id"])
        db.delete_todo(todo["id"])
        context_memory.clear_todo()
        return f"Deleted '{todo['title']}'."


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------

@register
class UpdateTodoAction(BaseAction):
    action_name: ClassVar[str] = "update_todo"
    description: ClassVar[str] = (
        "Edit an existing task's title, list, priority, due date, or notes. "
        "Triggers on: 'rename task X to Y', 'move X to general list', "
        "'set X priority to high', 'set due date of X to Friday', "
        "'add note to X: ...', 'change X's due date to next Monday'."
    )
    intent_model: ClassVar[type[BaseIntent]] = UpdateTodoIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "match_title": {
                "type": "string",
                "description": "Title or partial title to find. Or 'it'.",
            },
            "new_title": {
                "type": "string",
                "description": "Replacement title. Omit if unchanged.",
            },
            "new_list": {
                "type": "string",
                "enum": ["today", "general"],
                "description": "Move to a different list. Omit if unchanged.",
            },
            "new_priority": {
                "type": "string",
                "enum": ["none", "low", "medium", "high"],
                "description": "New priority level. Omit if unchanged.",
            },
            "new_due_date": {
                "type": "string",
                "description": (
                    "New due date as ISO string (YYYY-MM-DD). "
                    "Use empty string '' to clear the due date. Omit if unchanged."
                ),
            },
            "new_notes": {
                "type": "string",
                "description": (
                    "Set or replace the task notes. "
                    "Extract from 'add note: ...', 'set notes to ...'. Omit if unchanged."
                ),
            },
        },
        "required": ["match_title"],
    }

    def execute(self, intent: UpdateTodoIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        todo = _find_todo(db, intent.match_title)
        if todo is None:
            if intent.match_title.lower().strip() in _ANAPHORS:
                return "I don't remember the last task."
            raise TargetNotFound(f"I couldn't find a task matching '{intent.match_title}'."
                                 + did_you_mean(intent.match_title, [t["title"] for t in db.get_todos()]))

        updates: dict = {}
        if intent.new_title:                        updates["title"] = intent.new_title
        if intent.new_list:                         updates["list"] = intent.new_list
        if intent.new_priority:                     updates["priority"] = intent.new_priority
        if intent.new_due_date is not None:         updates["due_date"] = intent.new_due_date
        if intent.new_notes is not None:            # added to what is written there, never over it
            updates["notes"] = "\n".join(filter(None, ((todo.get("notes") or "").strip(), intent.new_notes)))

        if not updates:
            return f"No changes specified for '{todo['title']}'."

        context_memory.note_touched("todo", todo)
        db.update_todo(todo["id"], **updates)
        context_memory.update_todo(todo["id"], updates.get("title", todo["title"]))

        # Build a human-readable summary of what changed
        changed_parts: list[str] = []
        if "title" in updates:
            changed_parts.append(f"renamed to '{updates['title']}'")
        if "list" in updates:
            changed_parts.append(f"moved to {updates['list'].capitalize()}")
        if "priority" in updates:
            changed_parts.append(f"priority set to {updates['priority']}")
        if "due_date" in updates:
            changed_parts.append("due date cleared" if updates["due_date"] == "" else f"due date set to {updates['due_date']}")
        if "notes" in updates:
            changed_parts.append("notes updated")

        display = todo["title"]
        summary = ", ".join(changed_parts) if changed_parts else "updated"
        return f"'{display}' — {summary}."


# ---------------------------------------------------------------------------
# Add subtask
# ---------------------------------------------------------------------------

@register
class AddSubtaskAction(BaseAction):
    action_name: ClassVar[str] = "add_subtask"
    view_switch: ClassVar[str] = "switch_todo"
    description: ClassVar[str] = (
        "Add a subtask to an existing task. "
        "Triggers on: 'add subtask X to task Y', 'add step X under Y', "
        "'break down Y with subtask X'."
    )
    intent_model: ClassVar[type[BaseIntent]] = AddSubtaskIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "parent_title": {
                "type": "string",
                "description": "Title or partial title of the parent task.",
            },
            "subtask_title": {
                "type": "string",
                "description": (
                    "Title of the new subtask. Several steps in one breath "
                    "('add steps chicken and rice') stay in this one string — "
                    "they are split into a subtask each."
                ),
            },
        },
        "required": ["parent_title", "subtask_title"],
    }

    def execute(self, intent: AddSubtaskIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        parent = _find_todo(db, intent.parent_title)
        if parent is None:
            raise TargetNotFound(f"I couldn't find a task matching '{intent.parent_title}'.")

        # Same rule as the task list itself: "chicken and rice" is two steps.
        titles = split_items(intent.subtask_title) or [intent.subtask_title]
        for title in titles:
            db.create_subtask(parent["id"], title)
        context_memory.update_todo(parent["id"], parent["title"])
        if len(titles) == 1:
            return f"Added subtask '{titles[0]}' to '{parent['title']}'."
        return f"Added {len(titles)} subtasks to '{parent['title']}': " + ", ".join(titles) + "."


# ---------------------------------------------------------------------------
# Complete subtask
# ---------------------------------------------------------------------------

@register
class CompleteSubtaskAction(BaseAction):
    action_name: ClassVar[str] = "complete_subtask"
    description: ClassVar[str] = (
        "Mark a subtask as done or uncomplete it. "
        "Triggers on: 'complete subtask X in Y', 'mark step X done under Y', "
        "'check off subtask X from Y'."
    )
    intent_model: ClassVar[type[BaseIntent]] = CompleteSubtaskIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "parent_title": {
                "type": "string",
                "description": "Title or partial title of the parent task.",
            },
            "subtask_title": {
                "type": "string",
                "description": "Title or partial title of the subtask to complete.",
            },
            "complete": {
                "type": "boolean",
                "description": "True to mark done, False to uncheck. Default: true.",
            },
        },
        "required": ["parent_title", "subtask_title"],
    }

    def execute(self, intent: CompleteSubtaskIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        parent = _find_todo(db, intent.parent_title)
        if parent is None:
            raise TargetNotFound(f"I couldn't find a task matching '{intent.parent_title}'.")

        subtask = _find_subtask(db, parent["id"], intent.subtask_title)
        if subtask is None:
            raise TargetNotFound(f"I couldn't find a subtask matching '{intent.subtask_title}' under '{parent['title']}'.")

        db.update_subtask(subtask["id"], completed=int(intent.complete))
        context_memory.update_todo(parent["id"], parent["title"])
        verb = "Completed" if intent.complete else "Unchecked"
        return f"{verb} subtask '{subtask['title']}' under '{parent['title']}'."


# ---------------------------------------------------------------------------
# Delete subtask
# ---------------------------------------------------------------------------

@register
class DeleteSubtaskAction(BaseAction):
    action_name: ClassVar[str] = "delete_subtask"
    description: ClassVar[str] = (
        "Remove a subtask from a task. "
        "Triggers on: 'delete subtask X from Y', 'remove step X under Y'."
    )
    intent_model: ClassVar[type[BaseIntent]] = DeleteSubtaskIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "parent_title": {
                "type": "string",
                "description": "Title or partial title of the parent task.",
            },
            "subtask_title": {
                "type": "string",
                "description": "Title or partial title of the subtask to delete.",
            },
        },
        "required": ["parent_title", "subtask_title"],
    }

    def execute(self, intent: DeleteSubtaskIntent, _config) -> str:  # type: ignore[override]
        from assistant.db import get_db
        db = get_db()

        parent = _find_todo(db, intent.parent_title)
        if parent is None:
            raise TargetNotFound(f"I couldn't find a task matching '{intent.parent_title}'.")

        subtask = _find_subtask(db, parent["id"], intent.subtask_title)
        if subtask is None:
            raise TargetNotFound(f"I couldn't find a subtask matching '{intent.subtask_title}' under '{parent['title']}'.")

        db.delete_subtask(subtask["id"])
        context_memory.update_todo(parent["id"], parent["title"])
        return f"Deleted subtask '{subtask['title']}' from '{parent['title']}'."


# ---------------------------------------------------------------------------
# Query
# ---------------------------------------------------------------------------

@register
class QueryTodoAction(BaseAction):
    action_name: ClassVar[str] = "query_todos"
    view_switch: ClassVar[str] = "switch_todo"
    description: ClassVar[str] = (
        "Read out the user's task list. "
        "Triggers on: 'what tasks do I have', 'what's on my list', "
        "'read my todos', 'how many tasks today', 'show my tasks'."
    )
    intent_model: ClassVar[type[BaseIntent]] = QueryTodoIntent
    parameters_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "list_name": {
                "type": "string",
                "enum": ["today", "general", "all"],
                "description": "Which list to query. Default: 'all'.",
            },
            "include_completed": {
                "type": "boolean",
                "description": "Include completed tasks. Default: false.",
            },
        },
        "required": [],
    }

    def execute(self, intent: QueryTodoIntent, _config) -> str:  # type: ignore[override]
        import datetime

        from assistant.db import get_db
        db = get_db()

        list_name = None if intent.list_name == "all" else intent.list_name
        todos = db.get_todos(list_name=list_name, include_completed=intent.include_completed)

        asked = db.todo_list(intent.list_name)
        label = asked.label if asked is not None else "your lists"

        pending = [t for t in todos if not t["completed"]]

        if intent.tag:
            from assistant.actions.todo.tagging import resolve_tags
            if not (tags := resolve_tags([intent.tag])):
                return f"You have no list or tag called '{intent.tag}'."
            pending = [t for t in pending if tags[0] in (t.get("tags") or [])]
            return f"{tags[0]}: {', '.join(t['title'] for t in pending)}." if pending else f"Nothing is on your {tags[0]} list."
        if intent.finished:
            from assistant.actions.calendar.questions import _day as _named
            from assistant.db.timers import local_day
            first, last = intent.finished
            done = [t for t in db.get_todos(include_completed=True) if t.get("completed") and first <= local_day(t.get("completed_at") or "")[:10] <= last]
            days = _named(first) if first == last else f"from {_named(first)} to {_named(last)}".replace(" on ", " ")
            return f"Finished {days}: {', '.join(t['title'] for t in done)}." if done else f"No to-do was finished {days}."
        if intent.urgent:
            urgent = [t for t in pending if t.get("priority") == "high"]
            return f"Urgent: {', '.join(t['title'] for t in urgent)}." if urgent else "No to-do is marked high priority."
        if intent.due:
            from assistant.actions.calendar.action import _fmt_date as _day
            first, last = intent.due
            found = sorted((t for t in pending if first <= (t.get("due_date") or "") <= last), key=lambda t: t["due_date"])
            days = ("" if last == "9999-12-31" else f" on {_day(first)}" if first == last else f" from {_day(first)} to {_day(last)}")
            said = [t["title"] if first == last else f"{t['title']}, {_day(t['due_date'])}" for t in found]
            return f"Due{days}: {'; '.join(said)}." if found else f"No to-do is due{days}."
        if intent.overdue:
            pending = [t for t in pending if t.get("due_date") and t["due_date"] < _clock.today().isoformat()]

        def _describe(t: dict) -> str:
            title = t["title"]
            parts: list[str] = []

            # Priority — mention high/medium but not low/none to keep it brief
            priority = t.get("priority", "none") or "none"
            if priority == "high":
                parts.append("urgent")
            elif priority == "medium":
                parts.append("medium priority")

            # Due date
            due = t.get("due_date", "")
            if due:
                try:
                    due_dt = datetime.date.fromisoformat(due)
                    today = _clock.today()
                    delta = (due_dt - today).days
                    if delta == 0:
                        parts.append("due today")
                    elif delta == 1:
                        parts.append("due tomorrow")
                    elif delta < 0:
                        parts.append(f"overdue by {-delta} day{'s' if -delta != 1 else ''}")
                    else:
                        parts.append(f"due {due_dt.strftime('%b %d')}")
                except ValueError:
                    pass

            return f"{title} ({', '.join(parts)})" if parts else title

        if intent.overdue:
            return f"Overdue: {', '.join(map(_describe, pending))}." if pending else "Nothing is overdue."

        # For today/all queries also read out calendar events
        calendar_parts: list[str] = []
        if intent.list_name in ("today", "all"):
            today = _clock.today()
            events = db.get_events_for_day(today)
            if events:
                def _fmt_event(ev: dict) -> str:
                    t = ev.get("start_time", "")
                    if t:
                        try:
                            h, m = t.split(":")[:2]
                            hour = int(h)
                            suffix = "am" if hour < 12 else "pm"
                            hour12 = hour % 12 or 12
                            t = f"{hour12}:{m}{suffix}"
                        except Exception:
                            pass
                    return f"{ev['title']} at {t}" if t else ev["title"]
                calendar_parts = [_fmt_event(ev) for ev in events]

        n = len(pending)
        n_cal = len(calendar_parts)

        parts: list[str] = []

        if n == 0:
            parts.append(f"No pending tasks in {label}.")
        else:
            task_titles = [_describe(t) for t in pending]
            if n == 1:
                parts.append(f"You have one task in {label}: {task_titles[0]}.")
            elif n == 2:
                parts.append(f"You have 2 tasks in {label}: {task_titles[0]} and {task_titles[1]}.")
            else:
                parts.append(
                    f"You have {n} tasks in {label}: {', '.join(task_titles[:-1])}, and {task_titles[-1]}."
                )

        if intent.and_general and (more := db.get_todos(list_name="general")):
            parts.append(f"{len(more)} more on General: {', '.join(t['title'] for t in more[:5])}" + (", and others." if len(more) > 5 else "."))

        if calendar_parts:
            if n_cal == 1:
                parts.append(f"You also have 1 calendar event today: {calendar_parts[0]}.")
            else:
                parts.append(
                    f"You also have {n_cal} calendar events today: "
                    f"{', '.join(calendar_parts[:-1])}, and {calendar_parts[-1]}."
                )

        return " ".join(parts)
