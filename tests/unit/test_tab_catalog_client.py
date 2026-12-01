"""Where a renderer gets its tabs and how it acts (T9b): built-in
descriptions ship as files and the user's are rows, through one list; a tab
can only take the five named actions; on a replica the hub is asked first and
this machine only when the hub could not be connected to. Invented tabs only."""
from __future__ import annotations

import json
import types

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, TabError, request_for

PACKING = {"name": "packing", "label": "Packing list",
           "fields": [{"key": "item", "type": "text", "required": True}, {"key": "packed", "type": "bool"}],
           "blocks": [{"type": "list", "id": "all", "show": ["item"]}]}
BUILTIN_TIMER = {"name": "timer", "label": "Timer", "order": 50,
                 "blocks": [{"type": "heading", "text": "Timers"}]}


@pytest.fixture
def client(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


def transport_for(flask_client):
    def go(method, path, body):
        r = flask_client.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return go


@pytest.mark.parametrize("action, row, want", [
    ("rows.add", None, ("POST", "/tabs/packing/rows")),
    ("rows.update", "r-1", ("PATCH", "/tabs/packing/rows/r-1")),
    ("rows.delete", "r-1", ("DELETE", "/tabs/packing/rows/r-1")),
    ("todo.toggle", 7, ("PATCH", "/todos/7/toggle")),
    ("rows.delete", "../../events", ("DELETE", "/tabs/packing/rows/..%2F..%2Fevents")),
])
def test_each_named_action_is_one_fixed_route(action, row, want):
    assert request_for("packing", action, {"item": "x"}, row)[:2] == want


@pytest.mark.parametrize("action, row", [("events.delete", 1), ("rows.update", None),
                                         ("http://x.invalid/", None), ("todo.create", None)])
def test_anything_else_is_refused(action, row):
    with pytest.raises(ValueError):
        request_for("packing", action, {}, row)


def test_a_built_in_ships_as_a_file_and_a_user_name_cannot(tmp_path):
    (tmp_path / "timer.json").write_text(json.dumps(BUILTIN_TIMER))
    (tmp_path / "packing.json").write_text(json.dumps(PACKING))           # not a built-in
    (tmp_path / "tasks.json").write_text(json.dumps(BUILTIN_TIMER))       # names another built-in
    (tmp_path / "coursework.json").write_text("{not json")
    good, skipped = catalog.bundled(tmp_path)
    assert [s.name for s in good] == ["timer"]
    assert sorted(s["name"] for s in skipped) == ["coursework", "packing", "tasks"]


def test_one_list_built_ins_first_and_the_view_serves_both(client, tmp_path, monkeypatch):
    (tmp_path / "timer.json").write_text(json.dumps(BUILTIN_TIMER))
    monkeypatch.setattr(catalog, "BUILTIN_DIR", tmp_path)
    client.put("/tabs/packing", json=PACKING)
    tc = TabClient(transport=transport_for(client))
    assert [(t["name"], t["builtin"]) for t in tc.tabs(builtin=True)] == [("timer", True), ("packing", False)]
    assert [t["name"] for t in tc.tabs()] == ["packing"]                  # behind the flag
    assert tc.view("timer")["tab"]["label"] == "Timer"
    assert client.put("/tabs/timer", json=BUILTIN_TIMER).status_code == 400   # a user's never may


def test_acting_goes_through_the_routes_and_a_refusal_is_a_sentence(client):
    client.put("/tabs/packing", json=PACKING)
    tc = TabClient(transport=transport_for(client))
    tc.act("packing", "rows.add", {"item": "Socks"})
    rid = tc.view("packing")["data"]["all"]["items"][0]["id"]
    tc.act("packing", "rows.update", {"packed": True}, rid)
    assert tc.view("packing")["data"]["all"]["items"][0]["data"] == {"item": "Socks", "packed": True}
    with pytest.raises(TabError, match="Item is required"):
        tc.act("packing", "rows.add", {})
    tc.act("packing", "todo.create", {"title": "Buy a padlock"})
    assert any(t["title"] == "Buy a padlock" for t in client.get("/todos?list=all").get_json())


def _config(hub=""):
    return types.SimpleNamespace(sync=types.SimpleNamespace(hub=hub, api_key="hk"),
                                 api=types.SimpleNamespace(port=18080, key=""))


def test_a_replica_asks_the_hub_and_falls_back_only_when_it_never_connected(monkeypatch):
    import requests
    from urllib3.exceptions import NewConnectionError

    tc = TabClient(_config("http://hub.invalid:8080"))
    assert [b for b, _ in tc.targets()] == ["http://hub.invalid:8080", "http://127.0.0.1:18080"]
    assert tc.targets()[0][1] == {"X-API-Key": "hk"}
    assert [b for b, _ in TabClient(_config()).targets()] == ["http://127.0.0.1:18080"]

    asked = []

    class Answer:
        status_code = 200

        def json(self):
            return {"tabs": []}

    def refused(method, url, **kw):
        asked.append(url)
        if "hub.invalid" in url:
            raise requests.exceptions.ConnectionError(
                types.SimpleNamespace(reason=NewConnectionError(None, "refused")))
        return Answer()

    monkeypatch.setattr(requests, "request", refused)
    assert tc.call("GET", "/tabs") == {"tabs": []}
    assert asked == ["http://hub.invalid:8080/tabs", "http://127.0.0.1:18080/tabs"]

    asked.clear()

    def dropped(method, url, **kw):               # the hub took it, then the line dropped
        asked.append(url)
        raise requests.exceptions.ReadTimeout("slow")

    monkeypatch.setattr(requests, "request", dropped)
    with pytest.raises(TabError):
        tc.call("POST", "/tabs/packing/rows", {"data": {"item": "x"}})
    assert asked == ["http://hub.invalid:8080/tabs/packing/rows"]          # never sent twice


def test_every_shipped_built_in_description_validates():
    good, skipped = catalog.bundled()
    assert skipped == [] and "tasks" in [s.name for s in good]
