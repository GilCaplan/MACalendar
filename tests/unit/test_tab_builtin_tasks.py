"""The Tasks tab as a shipped description (T9 end state, the first built-in,
finished here as far as generic blocks go): add a task, the open ones as cards
with their due date, priority and list, Done, To calendar, and Edit (title,
priority, due, list, notes). Over the /todos routes; invented tasks, the Flask
test client, never the live API.

The PARITY list is what the hand-built Tasks screen does (Mac
`todo_view.py`, phone `Features/Tasks/`), covered or missing."""
from __future__ import annotations

import datetime

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, item_settings, request_for
from assistant.playground.spec import DETAIL_ROWS, ITEM_FIELDS


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _all_cards():
    return [b for b in catalog.builtin("tasks").blocks if b.type == "cards" and b.source == "todos"]


def _blocks(kind):
    return [b for b in catalog.builtin("tasks").blocks if b.type == kind]


def _cards():
    s = catalog.builtin("tasks")
    assert s is not None, "tasks.json ships and validates"
    return next(b for b in s.blocks if b.type == "cards" and b.source == "todos")


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "add a task": lambda: any(b.type == "create" and "todo.create" in b.options for b in catalog.builtin("tasks").blocks),
    "the open tasks with due date, priority and list": lambda: {"due_date", "priority"}
    <= set(_cards().show) and {"today", "general"} <= {b.match.get("list") for b in _all_cards()},
    "Today and General as two lists; move a task between them": lambda: "list" in ITEM_FIELDS["todos"]["fields"],
    "tick a task done": lambda: "todo.toggle" in _cards().actions,
    "put a task on the calendar": lambda: "todo.to_event" in _cards().actions,
    "edit a task's title, priority, due date, list and notes": lambda: _cards().edit,
    # the Today / General switch counts each list's open tasks
    "how many are open": lambda: any(b.type == "segments" for b in catalog.builtin("tasks").blocks),
    "tags on a task: add, remove (Edit)": lambda: "tags" in ITEM_FIELDS["todos"]["fields"] and "tags" in _cards().show,
    "reorder (Up / Down in its list)": lambda: {"todo.up", "todo.down"} <= set(_cards().actions),
    "the completed ones: show, untick, clear (the count asked)": lambda: any(
        b.completed and b.clear and "todo.toggle" in b.actions for b in _all_cards()),
    "delete a task (after a Yes)": lambda: "todo.delete" in _cards().actions,
    "quantities (x5)": lambda: "quantity" in ITEM_FIELDS["todos"]["fields"] and "quantity" in _cards().show,
    "unlink a task from its event": lambda: "todo.unlink" in _cards().actions,
    # found on a second read of both old screens (2026-12-02), before any retirement:
    # "how tags are chosen" on the old screen was its tag mode (the infer switch is config only)
    "filter by one tag; manage tags (new, delete, auto-tag, how tags are chosen); the suggestion history": lambda: (
        all(b.filter == "tags" for b in _all_cards() if b.match)
        and any(b.type == "form" and b.action == "tag.create" for b in catalog.builtin("tasks").blocks)
        and {"tag.mode", "tag.delete"} <= {a for b in _blocks("cards") if b.source == "tags" for a in b.actions}
        and any(b.source == "tag_suggestions" for b in _blocks("cards"))),
    # drag is Up / Down here (the reorder line above): one place at a time, on both platforms
    "sort by priority or due date; drag to reorder": lambda: set(_cards().sorts) == {"due_date", "priority"},
    # on the hub now, not this Mac's own paths: the card's Files detail, and a setting for copies
    "attachments: add, open, remove": lambda: all("files" in b.details for b in _all_cards() if b.match) and set(
        DETAIL_ROWS["todos"]["files"]) == {"add", "actions", "delete"} and any(
        b.type == "button" and b.action == "todo.attachment_copies" for b in catalog.builtin("tasks").blocks),
    # found on a third read (2026-12-02): the Mac's task detail panel; now on both platforms
    "subtasks: add, tick, rename, delete (Mac)": lambda: all(
        "subtasks" in b.details and "steps" in b.show for b in _all_cards() if b.match) and set(
        DETAIL_ROWS["todos"]["subtasks"]) == {"add", "edit", "actions", "delete"},
    # "open its event": the card names the event (title, day); the calendar is a tab away
    "link a task to an existing event (pick it); open its event": lambda: all(
        "link" in b.details for b in _all_cards() if b.match) and DETAIL_ROWS["todos"]["link"]["actions"] == (
        "todo.link",),
    "whose: shared to-dos by person, a section each": lambda: all(
        b.sections == "whose" for b in _all_cards() if b.match),
    # found on the fourth read (2026-12-02, retiring): the tags "i", the Account grouping switch,
    # and an event's "Show in Tasks" landing on its card (Mac TabPanel.reveal, phone TaskFocus)
    "the tags explainer (how a to-do gets its tag)": lambda: any(
        b.source == "tags" for b in _blocks("cards")),
    "shared to-dos grouped by person only when Account says so": lambda: all(
        b.sections == "whose" for b in _all_cards() if b.match),
    "an event's Show in Tasks brings its to-do into view": lambda: "def reveal(" in (
        __import__("pathlib").Path(catalog.__file__).parents[1] / "calendar_ui/playground/panel.py").read_text(),
    "sync today's events into Today, the coming week into General, clear synced ones": lambda: {
        (b.action, str(b.values.get("list", ""))) for b in catalog.builtin("tasks").blocks
        if b.type == "button" and b.action not in ("todo.attachment_copies", "todo.surprise")}
    == {("todo.sync", "today"), ("todo.sync", "general"), ("todo.clear_synced", "")},
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert MISSING == []


def test_settings_are_checked():
    assert item_settings("todos", {"priority": "high", "due_date": "2030-05-01", "notes": "line 1\nline 2",
                                   "list": "general"}) == {
        "priority": "high", "due_date": "2030-05-01", "notes": "line 1\nline 2", "list": "general"}
    # which lists there are is the server's to say (a person adds their own); the shape is checked here
    for bad in ({"priority": "urgent"}, {"due_date": "soon"}, {"list": "Some day!"}):
        with pytest.raises(ValueError):
            item_settings("todos", bad)
    assert request_for("tasks", "todo.to_event", None, 3)[:2] == ("POST", "/todos/3/event")


def test_add_edit_put_on_the_calendar_and_tick(api, tabs):
    tabs.act("tasks", "todo.create", {"title": "Renew passport"})
    data = tabs.view("tasks")["data"]
    item = data["open"]["items"][0]
    assert item["title"] == "Renew passport" and item["settings"]["priority"] == "none"
    assert len(data["open"]["items"]) == 1 and data["open"]["edit"]["save"] == "todo.update"
    day = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
    tabs.act("tasks", "todo.update", {"priority": "high", "due_date": day}, item["id"])
    got = tabs.view("tasks")["data"]["open"]["items"][0]
    assert (got["priority"], got["due_date"]) == ("high", day)
    tabs.act("tasks", "todo.to_event", None, item["id"])
    from assistant.db import get_db
    assert any(e["title"] == "Renew passport" for e in get_db().get_events_between(
        datetime.date.fromisoformat(day), datetime.date.fromisoformat(day)))
    tabs.act("tasks", "todo.toggle", None, item["id"])
    assert tabs.view("tasks")["data"]["open"]["items"] == []


def _todos(api):
    return api.get("/todos?list=all&include_completed=true").get_json()


def test_lists_order_done_and_a_counted_clear(api, tabs):
    for title, lst in (("Water the plants", "today"), ("Call the bank", "today"), ("Fix the shelf", "general")):
        tabs.act("tasks", "todo.create", {"title": title})
        tid = next(t["id"] for t in _todos(api) if t["title"] == title)
        tabs.act("tasks", "todo.update", {"list": lst}, tid)
    data = tabs.view("tasks")["data"]
    assert [i["title"] for i in data["open"]["items"]] == ["Water the plants", "Call the bank"]
    assert [i["title"] for i in data["general"]["items"]] == ["Fix the shelf"]

    second = data["open"]["items"][1]["id"]
    tabs.act("tasks", "todo.up", None, second)
    assert [i["title"] for i in tabs.view("tasks")["data"]["open"]["items"]] == ["Call the bank", "Water the plants"]

    tabs.act("tasks", "todo.update", {"quantity": "5", "tags": "home, errands"}, second)
    card = tabs.view("tasks")["data"]["open"]["items"][0]
    assert (card["quantity"], card["tags"], card["settings"]["tags"]) == (5, "home · errands", "home, errands")

    for i in tabs.view("tasks")["data"]["open"]["items"]:
        tabs.act("tasks", "todo.toggle", None, i["id"])
    done = tabs.view("tasks")["data"]["done"]
    assert len(done["items"]) == 2 and done["clear"] == {"action": "todo.clear_completed", "count": 2}
    tabs.act("tasks", "todo.toggle", None, done["items"][0]["id"])           # untick
    assert tabs.view("tasks")["data"]["done"]["clear"]["count"] == 1
    assert tabs.act("tasks", "todo.clear_completed") == {"deleted": 1}
    assert "clear" not in tabs.view("tasks")["data"]["done"] or \
        tabs.view("tasks")["data"]["done"]["clear"]["count"] == 0


def _day(d):
    return f"{d:%a} {d.day} {d:%b}"


def test_a_linked_task_is_unlinked(api, tabs):
    tabs.act("tasks", "todo.create", {"title": "Book the hall"})
    tid = _todos(api)[0]["id"]
    tabs.act("tasks", "todo.to_event", None, tid)
    data = tabs.view("tasks")["data"]
    assert [i["linked"] for i in data["open"]["items"] + data["general"]["items"]] == [
        f"On the calendar, {_day(datetime.date.today())}"]   # its own name is on the card already
    tabs.act("tasks", "todo.unlink", None, tid)
    assert _todos(api)[0]["linked_event_id"] is None


def test_the_schema_holds_done_clear_and_match_to_their_sources():
    from assistant.playground.spec import TabSpec
    bad = [{"type": "cards", "source": "timers", "completed": True},
           {"type": "cards", "source": "todos", "clear": True},
           {"type": "cards", "source": "todos", "match": {"nope": "x"}},
           {"type": "cards", "source": "todos", "match": {"title": "x"}}]
    for b in bad:
        with pytest.raises(ValueError):
            TabSpec.model_validate({"version": 1, "name": "mine", "label": "Mine", "blocks": [b]})
    ok = TabSpec.model_validate({"version": 1, "name": "mine", "label": "Mine", "blocks": [
        {"type": "cards", "source": "todos", "match": {"list": "to\x00day"}}]})
    assert ok.blocks[0].match == {"list": "to day"}


def test_move_refuses_a_bad_step(api):
    t = api.post("/todos", json={"title": "x"}).get_json()["id"]
    assert api.post(f"/todos/{t}/move", json={"by": 3}).status_code == 400
    assert api.post("/todos/987654/move", json={"by": 1}).status_code == 404


def test_sync_pulls_todays_events_into_today_and_clear_synced_takes_only_those(api, tabs):
    today = datetime.date.today().isoformat()
    api.post("/events", json={"title": "Dentist", "date": today, "start_time": "10:00", "end_time": "11:00"})
    tabs.act("tasks", "todo.create", {"title": "Typed by hand"})
    tabs.act("tasks", "todo.sync", {"list": "today"})
    titles = {t["title"]: t["list"] for t in api.get("/todos?list=all").get_json()}
    assert titles == {"Dentist": "today", "Typed by hand": titles["Typed by hand"]}
    tabs.act("tasks", "todo.clear_synced")
    assert [t["title"] for t in api.get("/todos?list=all").get_json()] == ["Typed by hand"]


def test_a_sync_button_names_a_known_list_and_nothing_else():
    from assistant.playground.spec import TabSpec
    base = {"version": 1, "name": "mine", "label": "Mine", "fields": []}
    for values in ({"list": "someday"}, {}, {"list": "today", "extra": 1}):
        with pytest.raises(ValueError):
            TabSpec.model_validate({**base, "blocks": [
                {"type": "button", "label": "Sync", "action": "todo.sync", "values": values}]})
    with pytest.raises(ValueError):
        request_for("tasks", "todo.sync", {"list": "elsewhere"})


def test_the_sync_route_takes_only_today_or_general(api):
    r = api.post("/todos/sync", json={"list_name": "x" * 50})
    assert r.status_code == 400 and "x" * 50 not in r.get_json()["error"]


def test_cards_order_only_by_what_their_source_allows():
    from assistant.playground.spec import TabSpec
    with pytest.raises(ValueError):
        TabSpec.model_validate({"version": 1, "name": "mine", "label": "Mine", "fields": [], "blocks": [
            {"type": "cards", "source": "timers", "sorts": ["due_date"]}]})


def _cards_of(tabs, block_id):
    return tabs.view("tasks")["data"][block_id]["items"]


def test_tags_are_made_set_as_tag_mode_and_deleted(api, tabs):
    from assistant.config import load_config
    tabs.act("tasks", "tag.create", {"title": "Road trip"})
    tag = next(t for t in _cards_of(tabs, "tags") if t["title"] == "Road trip")
    assert tag["id"] == "Road trip" and tag["on"] is False and tag["mode"] == ""
    tabs.act("tasks", "tag.mode", {"on": False}, tag["id"])
    assert load_config().todo.auto_tag == "Road trip"
    tabs.act("tasks", "todo.create", {"title": "Pack the car"})
    todo = next(t for t in api.get("/todos?list=all").get_json() if t["title"] == "Pack the car")
    assert todo["tags"] == ["Road trip"]
    tag = next(t for t in _cards_of(tabs, "tags") if t["title"] == "Road trip")
    assert (tag["on"], tag["mode"], tag["open"]) == (True, "New tasks get it", 1)
    tabs.act("tasks", "tag.mode", {"on": True}, tag["id"])
    assert load_config().todo.auto_tag == ""
    tabs.act("tasks", "tag.delete", None, "Road trip")
    assert "Road trip" not in {t["title"] for t in _cards_of(tabs, "tags")}
    assert next(t for t in api.get("/todos?list=all").get_json() if t["title"] == "Pack the car")["tags"] == []


def test_a_past_suggestion_is_answered_again_or_folded_away(api, tabs):
    from assistant.actions.todo.tag_discovery import answer
    answer("gardening", False)
    got = _cards_of(tabs, "suggested")
    assert [(s["title"], s["status"]) for s in got] == [("Gardening", "No")]
    tabs.act("tasks", "tag_suggestion.accept", None, got[0]["id"])
    assert _cards_of(tabs, "suggested")[0]["status"] == "Yes"
    assert any(t["name"].lower() == "gardening" for t in api.get("/tags").get_json())
    tabs.act("tasks", "tag_suggestion.hide", None, got[0]["id"])
    assert _cards_of(tabs, "suggested") == []


def test_cards_filter_only_by_a_text_key():
    from assistant.playground.spec import TabSpec
    for key in ("title", "due_date", "nope"):
        with pytest.raises(ValueError):
            TabSpec.model_validate({"version": 1, "name": "mine", "label": "Mine", "fields": [], "blocks": [
                {"type": "cards", "source": "todos", "filter": key}]})


def test_a_task_is_linked_to_an_event_picked_from_its_list(api, tabs):
    day = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
    api.post("/events", json={"title": "Recital", "date": day, "start_time": "18:00", "end_time": "19:00"})
    tabs.act("tasks", "todo.create", {"title": "Buy flowers"})
    tid = api.get("/todos?list=all").get_json()[0]["id"]
    got = tabs.act("tasks", "block.query", {"item": tid, "detail": "link"}, "general")
    row = next(r for r in got["rows"] if r["title"] == "Recital")
    assert row["id"].startswith(f"{tid}.") and row["linked"] == "" and got["row_actions"] == ["todo.link"]
    tabs.act("tasks", "todo.link", None, row["id"])
    data = tabs.view("tasks")["data"]
    item = next(i for i in data["open"]["items"] + data["general"]["items"] if i["id"] == tid)
    assert item["linked"] == f"Recital, {_day(datetime.date.fromisoformat(day))}" and item["whose"] == "Mine"
    again = tabs.act("tasks", "block.query", {"item": tid, "detail": "link"}, "general")
    assert next(r for r in again["rows"] if r["title"] == "Recital")["linked"] == "Linked"


def test_a_link_row_id_names_a_task_and_an_event_or_nothing():
    assert request_for("tasks", "todo.link", None, "4.17") == ("PUT", "/todos/4/link", {"event_id": 17})
    for bad in ("4", "4.x", "../4.1", ""):
        with pytest.raises(ValueError):
            request_for("tasks", "todo.link", None, bad)


def test_a_tasks_steps_are_added_renamed_ticked_and_deleted(api, tabs):
    tabs.act("tasks", "todo.create", {"title": "Paint the fence"})
    tid = api.get("/todos?list=all").get_json()[0]["id"]
    tabs.act("tasks", "subtask.create", {"title": "Buy  paint"}, tid)
    tabs.act("tasks", "subtask.create", {"title": "Sand it"}, tid)
    got = tabs.act("tasks", "block.query", {"item": tid, "detail": "subtasks"}, "general")
    assert [(r["title"], r["done"]) for r in got["rows"]] == [("Buy paint", ""), ("Sand it", "")]
    assert got["row_actions"] == ["subtask.toggle", "subtask.delete"] and got["add"]["action"] == "subtask.create"
    first, second = (r["id"] for r in got["rows"])
    tabs.act("tasks", "subtask.toggle", None, first)
    tabs.act("tasks", "subtask.update", {"title": "Buy white paint"}, first)
    data = tabs.view("tasks")["data"]
    item = next(i for i in data["open"]["items"] + data["general"]["items"] if i["id"] == tid)
    assert item["steps"] == "1/2 done"
    tabs.act("tasks", "subtask.delete", None, second)
    rows = api.get(f"/todos/{tid}/subtasks").get_json()
    assert [(r["title"], r["completed"]) for r in rows] == [("Buy white paint", 1)]
    api.delete(f"/todos/{tid}")
    assert api.get(f"/todos/{tid}/subtasks").status_code == 404


def test_step_routes_check_their_inputs_and_their_task(api):
    a = api.post("/todos", json={"title": "Alpha", "client_token": "t-a"}).get_json()["id"]
    b = api.post("/todos", json={"title": "Beta", "client_token": "t-b"}).get_json()["id"]
    assert api.post(f"/todos/{a}/subtasks", json={"title": "  "}).status_code == 400
    assert api.post("/todos/99999/subtasks", json={"title": "x"}).status_code == 404
    sid = api.post(f"/todos/{a}/subtasks", json={"title": "x" * 500}).get_json()["id"]
    assert len(api.get(f"/todos/{a}/subtasks").get_json()[0]["title"]) == 200
    # a step is reached only through its own task
    assert api.patch(f"/todos/{b}/subtasks/{sid}", json={"title": "y"}).status_code == 404
    assert api.delete(f"/todos/{b}/subtasks/{sid}").status_code == 404
    assert api.patch(f"/todos/{a}/subtasks/{sid}", json={"completed": "yes"}).status_code == 400
    assert api.patch(f"/todos/{a}/subtasks/{sid}", json={}).status_code == 400
    err = api.patch(f"/todos/{a}/subtasks/{sid}", json={"title": "<b>"}).get_json()
    assert err["title"] == "<b>"          # stored as plain text; never echoed in an error
    assert "<b>" not in api.post(f"/todos/{a}/subtasks", json={"title": ""}).get_data(as_text=True)


def test_a_step_row_id_names_a_task_and_a_step_or_nothing():
    assert request_for("tasks", "subtask.toggle", None, "4.17") == ("PATCH", "/todos/4/subtasks/17", {"toggle": True})
    assert request_for("tasks", "subtask.delete", None, "4.17") == ("DELETE", "/todos/4/subtasks/17", None)
    assert request_for("tasks", "subtask.create", {"title": "a"}, 4) == ("POST", "/todos/4/subtasks", {"title": "a"})
    for action, rid in (("subtask.toggle", "4"), ("subtask.delete", "../4.1"), ("subtask.create", "4.1"),
                        ("subtask.update", ""), ("subtask.nope", "4.1")):
        with pytest.raises(ValueError):
            request_for("tasks", action, {"title": "a"}, rid)


def test_the_tags_cards_carry_the_explainer_and_sections_follow_the_account_switch(api, tabs, monkeypatch):
    from assistant import users
    from assistant.playground import routes
    data = tabs.view("tasks")["data"]
    assert data["tags"]["info"].startswith("How a to-do gets its tag:")
    assert data["open"]["grouped"] is True                     # nobody else's to group
    monkeypatch.setattr(users, "current", lambda: "u1")
    monkeypatch.setattr("assistant.users.registry.get", lambda uid: {"settings": {"todos_group_by_owner": False}})
    assert routes._grouped() is False
    monkeypatch.setattr("assistant.users.registry.get", lambda uid: {"settings": {"todos_group_by_owner": True}})
    assert routes._grouped() is True


def test_add_task_takes_its_list_due_day_priority_tags_and_quantity(api, tabs):
    """Gil, 2026-12-02: press Add task, then fill everything in by tapping."""
    import datetime

    from assistant.playground.client import due_date
    new = tabs.view("tasks")["data"]["new"]["options"][0]
    assert new["action"] == "todo.create"
    kinds = {i["key"]: i["type"] for i in new["inputs"]}
    assert kinds == {"title": "text", "list_name": "choice", "due": "due", "priority": "choice",
                     "tags": "tags", "quantity": "number"}
    due = next(i for i in new["inputs"] if i["key"] == "due")
    assert due["choice_labels"]["weekend"] == "This weekend"
    tabs.act("tasks", "todo.create", {"title": "Pack for the trip", "list_name": "general", "due": "tomorrow",
                                      "priority": "high", "tags": "travel, #home", "quantity": "2"})
    t = next(x for x in api.get("/todos?list=all").get_json() if x["title"] == "Pack for the trip")
    tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    assert (t.get("list_name", t.get("list")), t["due_date"], t["priority"], t["quantity"]) == (
        "general", tomorrow, "high", 2)
    assert sorted(t["tags"]) == ["home", "travel"]
    wed = datetime.date(2026, 12, 2)
    assert [due_date(c, wed) for c in ("weekend", "next_week", "2026-12-25", "none")] == [
        "2026-12-04", "2026-12-06", "2026-12-25", ""]


def test_every_more_option_of_a_task_and_a_counter_says_what_it_does(tabs):
    from assistant.playground.spec import HELP_GROUPS
    open_ = tabs.view("tasks")["data"]["open"]
    help_ = open_["help"]
    assert open_["groups"] == list(HELP_GROUPS)
    for key in ("todo.to_event", "todo.delete", "edit", "detail:subtasks", "detail:link"):
        assert help_[key]["help"] and help_[key]["group"] in HELP_GROUPS, key
    counters = tabs.view("timer")["data"]["counters"]["help"]
    assert counters["counter.cashout"]["group"] == "Money" and "payment" in counters["counter.cashout"]["help"]
    assert counters["detail:day"]["group"] == "History" and counters["counter.reset"]["group"] == "Manage"
