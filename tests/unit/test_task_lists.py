"""The to-do lists as data (Gil, 2026-12-06): Today, General and Ideas are
subclasses of one `TaskList`, a person adds their own, and the Tasks switch
is built from whatever lists there are. Invented tasks, the Flask test
client, never the live API."""
from __future__ import annotations

import random

import pytest

from assistant.db.todo_lists import (
    BUILTINS,
    MAX_LISTS,
    CustomList,
    General,
    Ideas,
    TaskList,
    Today,
    name_for,
)
from assistant.playground.client import TabClient, item_settings, request_for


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


def _todo(api, title):
    return next(t for t in api.get("/todos?list=all").get_json() if t["title"] == title)


def _switch(view):
    seg = next(b for b in view["tab"]["blocks"] if b["type"] == "segments")
    return [o["label"] for o in seg["options"]], seg


def test_the_three_built_ins_are_one_base_class_with_small_changes():
    assert all(isinstance(lst, TaskList) for lst in BUILTINS.values())
    assert list(BUILTINS) == ["today", "general", "ideas"]
    assert (Today().dated, General().dated, Ideas().dated) == (True, True, False)
    assert (Today().calendar_sync, General().calendar_sync, Ideas().calendar_sync) == (True, True, False)
    assert Ideas().surprise and not Today().surprise
    assert Ideas().due_for("2030-01-01") == "" and Today().due_for("2030-01-01") == "2030-01-01"
    assert all(lst.builtin for lst in BUILTINS.values()) and not CustomList(name="x").builtin
    # a built-in's nature is not a setting; a person's own list's is
    assert "dated" not in Ideas.EDITABLE and "dated" in CustomList.EDITABLE


def test_a_list_name_comes_from_what_it_is_called():
    assert name_for("Reading list") == "reading_list"
    assert name_for("  Movies to watch!! ") == "movies_to_watch"
    assert name_for("2026 trips") == "trips"
    assert name_for("!!!") == ""


def test_an_idea_keeps_no_due_date_however_it_got_there(api):
    api.post("/todos", json={"title": "Try pottery", "list_name": "ideas", "due_date": "2030-05-01"})
    assert _todo(api, "Try pottery")["due_date"] == ""
    api.post("/todos", json={"title": "Renew passport", "list_name": "general", "due_date": "2030-05-01"})
    t = _todo(api, "Renew passport")
    api.patch(f"/todos/{t['id']}", json={"list_name": "ideas"})
    assert _todo(api, "Renew passport")["due_date"] == ""
    api.patch(f"/todos/{t['id']}", json={"due_date": "2030-06-01"})
    assert _todo(api, "Renew passport")["due_date"] == "", "a date set on an idea does not stick"


def test_a_list_no_one_has_lands_on_general(api):
    api.post("/todos", json={"title": "Water plants", "list_name": "gone_list"})
    assert _todo(api, "Water plants")["list"] == "general"


def test_the_tasks_switch_is_built_from_the_lists_there_are(tabs):
    labels, _ = _switch(tabs.view("tasks"))
    assert labels == ["Today", "General", "Ideas"]
    tabs.act("tasks", "todo_list.create", {"title": "Reading list", "dated": False, "surprise": True})
    view = tabs.view("tasks")
    labels, seg = _switch(view)
    assert labels == ["Today", "General", "Ideas", "Reading list"]
    blocks = {b["id"]: b for b in view["tab"]["blocks"]}
    shows = seg["options"][3]["show"]
    assert shows == ["surprise_reading_list", "list_reading_list"]
    card = blocks["list_reading_list"]
    assert card["match"] == {"list": "reading_list"} and "due_date" not in card["show"]
    assert "todo.today" in card["actions"] and "todo.today" not in blocks["open"]["actions"]
    # the shipped ids stay, so a device's cache and its saved switch keep working
    assert {"open", "general", "ideas"} <= set(blocks)
    assert "due_date" not in blocks["ideas"]["show"] and "due_date" in blocks["general"]["show"]


def test_surprise_me_picks_an_open_idea_and_every_screen_shows_the_same_pick(api, tabs):
    for title in ("Try pottery", "Learn a card trick", "Visit the old port"):
        tabs.act("tasks", "todo.create", {"title": title, "list_name": "ideas"})
    random.seed(4)
    r = api.post("/todos/lists/ideas/surprise").get_json()
    picked = r["todo"]["title"]
    assert r["message"] == f"How about: {picked}?"
    view = tabs.view("tasks")
    blocks = {b["id"]: b for b in view["tab"]["blocks"]}
    assert blocks["picked_ideas"]["text"] == f"How about: {picked}?"
    assert "picked_ideas" in _switch(view)[1]["options"][2]["show"]
    again = api.post("/todos/lists/ideas/surprise").get_json()["todo"]["title"]
    assert again != picked, "never the same idea twice in a row while there is another"
    assert request_for("tasks", "todo.surprise", {"list": "ideas"})[:2] == ("POST", "/todos/lists/ideas/surprise")
    assert api.post("/todos/lists/today/surprise").get_json()["todo"] is None


def test_do_it_today_moves_a_task_onto_today(api, tabs):
    tabs.act("tasks", "todo.create", {"title": "Try pottery", "list_name": "ideas"})
    t = _todo(api, "Try pottery")
    tabs.act("tasks", "todo.today", None, t["id"])
    assert _todo(api, "Try pottery")["list"] == "today"


def test_a_persons_list_is_made_renamed_moved_and_deleted(api, tabs):
    tabs.act("tasks", "todo_list.create", {"title": "Movies", "dated": True, "surprise": False})
    tabs.act("tasks", "todo.create", {"title": "Watch a classic", "list_name": "movies", "due": "tomorrow"})
    assert _todo(api, "Watch a classic")["due_date"]
    lists = tabs.view("tasks")["data"]["lists"]["items"]
    assert [x["title"] for x in lists] == ["Today", "General", "Ideas", "Movies"]
    mine = lists[-1]
    assert (mine["kind"], mine["open"], mine["dates"], mine["pick"]) == ("Yours", 1, "Yes", "Off")
    tabs.act("tasks", "todo_list.update", {"title": "Films", "surprise": True, "dated": False}, "movies")
    assert _todo(api, "Watch a classic")["due_date"] == "", "a list made undated drops its dates"
    tabs.act("tasks", "todo_list.up", None, "movies")
    assert _switch(tabs.view("tasks"))[0] == ["Today", "General", "Films", "Ideas"]
    tabs.act("tasks", "todo_list.delete", None, "movies")
    assert _todo(api, "Watch a classic")["list"] == "general"
    assert _switch(tabs.view("tasks"))[0] == ["Today", "General", "Ideas"]


def test_a_built_in_is_renamed_but_never_deleted(api, tabs):
    r = api.delete("/todos/lists/ideas")
    assert r.status_code == 400 and "cannot be deleted" in r.get_json()["error"]
    api.patch("/todos/lists/ideas", json={"label": "Someday", "dated": True})
    ideas = next(x for x in api.get("/todos/lists").get_json() if x["name"] == "ideas")
    assert (ideas["label"], ideas["dated"]) == ("Someday", False), "renamed, still undated"
    assert _switch(tabs.view("tasks"))[0] == ["Today", "General", "Someday"]


def test_lists_are_refused_when_they_clash_or_there_are_too_many(api):
    assert api.post("/todos/lists", json={"label": "general"}).status_code == 400
    assert api.post("/todos/lists", json={"label": "???"}).status_code == 400
    for i in range(MAX_LISTS - 3):
        assert api.post("/todos/lists", json={"label": f"List {chr(97 + i)}"}).status_code == 201
    r = api.post("/todos/lists", json={"label": "One too many"})
    assert r.status_code == 400 and str(MAX_LISTS) in r.get_json()["error"]


def test_add_task_and_edit_offer_every_list_by_its_name(api, tabs):
    api.post("/todos/lists", json={"label": "Reading list"})
    view = tabs.view("tasks")
    lst = next(i for i in view["data"]["new"]["options"][0]["inputs"] if i["key"] == "list_name")
    assert lst["type"] == "choice" and lst["choices"] == ["today", "general", "ideas", "reading_list"]
    assert lst["choice_labels"]["reading_list"] == "Reading list"
    edit = next(f for f in view["data"]["open"]["edit"]["fields"] if f["key"] == "list")
    assert edit["type"] == "choice" and "reading_list" in edit["choices"]
    assert item_settings("todos", {"list": "reading_list"}) == {"list": "reading_list"}
    tabs.act("tasks", "todo.create", {"title": "Read a novel", "list_name": "reading_list"})
    assert _todo(api, "Read a novel")["list"] == "reading_list"


def test_the_calendar_sync_fills_only_the_lists_that_take_it(api):
    assert api.post("/todos/sync", json={"list_name": "ideas"}).status_code == 400
    assert api.post("/todos/sync", json={"list_name": "today"}).status_code == 200
