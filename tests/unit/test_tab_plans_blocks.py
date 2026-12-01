"""Saved plans in a playground tab: the generic pieces (plans and their
applications as sources, an `apply` block with a date picker and a preview,
an ordered `list_editor`, the plan.* named actions over /plans). Invented
plans only, the Flask test client, never the live API."""
from __future__ import annotations

import pytest

from assistant.playground.client import TabClient, request_for
from assistant.playground.spec import TabSpec

PLAN = {"name": "Easy week", "kind": "sport", "span": "week",
        "items": [{"day": "monday", "start": "07:00", "end": "08:00", "title": "Swim"},
                  {"day": "thursday", "start": "18:00", "end": "19:00", "title": "Ride"}]}
TAB = {"name": "weeks", "label": "Weeks", "blocks": [
    {"type": "cards", "id": "plans", "source": "plans"},
    {"type": "apply", "id": "use", "source": "plans"},
    {"type": "list_editor", "id": "edit", "source": "plans", "show": ["day", "start", "title"]},
    {"type": "cards", "id": "used", "source": "plan_applications", "actions": ["plan.unapply"]}]}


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


def test_the_plan_actions_are_fixed_routes():
    assert request_for("weeks", "plan.preview", {"start": "2030-01-06", "repeat": 2}, "p-1") == (
        "POST", "/plans/p-1/preview", {"start": "2030-01-06", "repeat": 2})
    assert request_for("weeks", "plan.apply", {"start": "2030-01-06"}, "p-1")[:2] == ("POST", "/plans/p-1/apply")
    assert request_for("weeks", "plan.unapply", None, "a-1")[:2] == ("DELETE", "/plans/applications/a-1")
    assert request_for("weeks", "plan.save", {"name": "x"}, "p/../1")[:2] == ("PUT", "/plans/p%2F..%2F1")
    with pytest.raises(ValueError):
        request_for("weeks", "plan.apply", {"start": "2030-01-06"}, None)


def test_blocks_take_only_sources_that_can_do_it():
    with pytest.raises(ValueError, match="apply reads"):
        TabSpec.model_validate({**TAB, "blocks": [{"type": "apply", "source": "todos"}]})
    with pytest.raises(ValueError, match="edits one of"):
        TabSpec.model_validate({**TAB, "blocks": [{"type": "list_editor", "source": "timers"}]})
    with pytest.raises(ValueError, match="show only"):
        TabSpec.model_validate({**TAB, "blocks": [{"type": "list_editor", "source": "plans", "show": ["price"]}]})
    with pytest.raises(ValueError, match="only offer"):
        TabSpec.model_validate({**TAB, "blocks": [{"type": "cards", "source": "plans", "actions": ["plan.unapply"]}]})


def test_preview_apply_edit_and_take_back_through_the_tab(api, tabs):
    assert api.put("/tabs/weeks", json=TAB).status_code == 200
    pid = api.post("/plans", json=PLAN).get_json()["id"]
    view = tabs.view("weeks")
    card = view["data"]["plans"]["items"][0]
    assert (card["title"], card["item_count"]) == ("Easy week", 2)
    assert view["data"]["use"]["items"] == [{"id": pid, "title": "Easy week"}]
    ed = view["data"]["edit"]
    assert ed["list"] == "items" and [k["key"] for k in ed["keys"]] == ["day", "start", "title"]
    assert "id" not in ed["items"][0]["body"] and len(ed["items"][0]["body"]["items"]) == 2

    got = tabs.act("weeks", "plan.preview", {"start": "2030-01-06", "repeat": 1}, pid)
    assert sorted(i["title"] for i in got["items"]) == ["Ride", "Swim"]
    assert api.get("/plans/applications").get_json()["applications"] == []      # a preview makes nothing

    body = ed["items"][0]["body"]
    body["items"] = list(reversed(body["items"])) + [{"day": "friday", "title": "Run"}]
    tabs.act("weeks", "plan.save", body, pid)
    assert [i["title"] for i in api.get(f"/plans/{pid}").get_json()["items"]] == ["Ride", "Swim", "Run"]

    made = tabs.act("weeks", "plan.apply", {"start": "2030-01-06"}, pid)
    assert made["events"] == 3
    used = tabs.view("weeks")["data"]["used"]["items"]
    assert used[0]["title"] == "Easy week" and used[0]["events"] == 3
    tabs.act("weeks", "plan.unapply", None, used[0]["id"])
    assert tabs.view("weeks")["data"]["used"]["items"] == []


def test_a_bad_save_is_refused_by_the_server_in_its_own_words(api, tabs):
    from assistant.playground.client import TabError
    pid = api.post("/plans", json=PLAN).get_json()["id"]
    with pytest.raises(TabError, match="name"):
        tabs.act("weeks", "plan.save", {**PLAN, "name": ""}, pid)
