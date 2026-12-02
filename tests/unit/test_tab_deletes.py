"""Deletes in descriptions (Gil, 2026-12-02): one named delete per app source,
each over the route the tab already has, each asked first. Invented items,
the Flask test client, never the live API."""
from __future__ import annotations

import pytest

from assistant.playground import catalog
from assistant.playground.client import DELETE_ROUTES, TabClient, request_for
from assistant.playground.spec import (
    ACTIONS,
    CONFIRM_ACTIONS,
    DELETE_ACTIONS,
    ITEM_ACTIONS,
    SOURCE_KEYS,
    TabSpec,
)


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


def test_every_delete_is_named_routed_and_asked_first():
    names = {a for a, _ in DELETE_ACTIONS.values()}
    assert names <= set(DELETE_ROUTES)        # (a detail row's deletes too: spec.DETAIL_ROWS)
    for source, (action, note) in DELETE_ACTIONS.items():
        assert source in SOURCE_KEYS
        assert action in ITEM_ACTIONS[source] and action in ACTIONS and action in CONFIRM_ACTIONS
        assert action.endswith(".delete") and "\n" not in note
        method, path, body = request_for("t", action, None, 7)
        assert (method, body) == ("DELETE", None) and path == f"{DELETE_ROUTES[action]}/7"
    assert len(ACTIONS) == len(set(ACTIONS))


def test_a_delete_needs_an_item_and_its_id_is_quoted():
    with pytest.raises(ValueError):
        request_for("t", "todo.delete", None, None)
    assert request_for("t", "jude_chat.delete", None, "a/b?c")[1] == "/jude/chats/a%2Fb%3Fc"


def test_a_source_without_a_delete_cannot_offer_one():
    with pytest.raises(ValueError):
        TabSpec.model_validate({"version": 1, "name": "mine", "label": "Mine", "blocks": [
            {"type": "cards", "source": "devices", "actions": ["todo.delete"]}]})


def test_every_builtin_offers_the_delete_its_sources_have():
    for spec in catalog.bundled()[0]:
        for b in spec.blocks:
            if b.type == "cards" and b.source in DELETE_ACTIONS:
                assert DELETE_ACTIONS[b.source][0] in b.actions, (spec.name, b.source)


def test_named_deletes_remove_the_item_and_only_it(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Reading"})
    tabs.act("timer", "timer.create", {"title": "Writing"})
    tabs.act("coursework", "course.create", {"title": "Geometry", "number": "7"})
    course = api.get("/courses").get_json()[0]["id"]
    tabs.act("coursework", "assignment.create", {"title": "Sheet 1", "course_id": str(course)})
    tabs.act("tasks", "todo.create", {"title": "Water the plants"})

    view = tabs.view("timer")["data"]["timers"]
    assert view["delete_note"] == DELETE_ACTIONS["timers"][1]
    first = next(i for i in view["items"] if i["title"] == "Reading")
    tabs.act("timer", "timer.delete", None, first["id"])
    assert [i["title"] for i in tabs.view("timer")["data"]["timers"]["items"]] == ["Writing"]

    tabs.act("coursework", "course.delete", None, course)
    cw = tabs.view("coursework")["data"]
    assert cw["courses"]["items"] == [] and cw["assignments"]["items"] == []

    todo = tabs.view("tasks")["data"]["open"]["items"][0]
    tabs.act("tasks", "todo.delete", None, todo["id"])
    assert tabs.view("tasks")["data"]["open"]["items"] == []


def test_a_delete_of_nothing_is_said_without_echoing_the_id(tabs):
    from assistant.playground.client import TabError
    with pytest.raises(TabError) as e:
        tabs.act("tasks", "todo.delete", None, 987654)
    assert "987654" not in str(e.value)
