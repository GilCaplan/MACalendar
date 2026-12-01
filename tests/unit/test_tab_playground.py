"""The tab playground's core (T9 a–d): a custom tab is a validated
description stored as a row; its records are checked against its fields; an
invalid description is skipped with its reason, never drawn. Invented tabs only."""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from assistant.playground.spec import TabSpec, check_row

READING_LOG = {
    "name": "reading_log", "label": "Reading log", "icon": "book",
    "fields": [{"key": "title", "type": "text", "required": True},
               {"key": "pages", "type": "number"},
               {"key": "finished", "type": "date"},
               {"key": "rating", "type": "choice", "choices": ["ok", "good", "great"]}],
    "blocks": [{"type": "heading", "text": "What I read"},
               {"type": "form", "id": "add", "fields": ["title", "pages", "rating"]},
               {"type": "list", "id": "all", "show": ["title", "rating"], "actions": ["rows.delete"]},
               {"type": "stat", "id": "total", "label": "Pages", "measure": "sum", "field": "pages"},
               {"type": "stat", "id": "books", "label": "Books", "measure": "count"}]}


@pytest.fixture
def client(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


def test_a_valid_description_validates_and_names_only_whitelisted_things():
    spec = TabSpec.model_validate(READING_LOG)
    assert [b.type for b in spec.blocks] == ["heading", "form", "list", "stat", "stat"]
    assert spec.fields[1].label == "Pages"                    # a label from the key


@pytest.mark.parametrize("change, why", [
    ({"name": "calendar"}, "built-in"),
    ({"name": "Bad Name"}, "lower-case"),
    ({"version": 99}, "newer app"),
    ({"blocks": [{"type": "script", "code": "rm -rf /"}]}, ""),
    ({"blocks": [{"type": "list", "source": "http://evil.invalid/x"}]}, "reads one of"),
    ({"blocks": [{"type": "list", "show": ["nope"]}]}, "does not have"),
    ({"blocks": [{"type": "button", "label": "Wipe", "action": "events.delete_all"}]}, "takes one of"),
    ({"blocks": [{"type": "stat", "label": "x", "measure": "sum", "field": "title"}]}, "number field"),
    ({"fields": [{"key": "ab"}, {"key": "ab"}]}, "share a key"),
])
def test_anything_outside_the_lists_is_refused(change, why):
    with pytest.raises(ValidationError) as e:
        TabSpec.model_validate({**READING_LOG, **change})
    assert why in str(e.value)


def test_a_record_is_checked_against_the_tabs_fields():
    spec = TabSpec.model_validate(READING_LOG)
    assert check_row(spec, {"title": "A novel", "pages": "320", "rating": "good", "junk": 1}) == \
        {"title": "A novel", "pages": 320, "rating": "good"}
    for bad, msg in (({"pages": 3}, "Title is required"), ({"title": "x", "pages": "many"}, "number"),
                     ({"title": "x", "finished": "soon"}, "date"), ({"title": "x", "rating": "meh"}, "choices")):
        with pytest.raises(ValueError, match=msg):
            check_row(spec, bad)
    assert check_row(spec, {"pages": 10}, partial=True) == {"pages": 10}


def test_a_tab_round_trips_and_its_view_resolves_each_block(client):
    assert client.put("/tabs/reading_log", json=READING_LOG).status_code == 200
    for t, p in (("A novel", 300), ("A play", 90)):
        assert client.post("/tabs/reading_log/rows", json={"data": {"title": t, "pages": p}}).status_code == 201
    v = client.get("/tabs/reading_log/view").get_json()
    assert v["tab"]["label"] == "Reading log"
    assert [r["data"]["title"] for r in v["data"]["all"]["items"]] == ["A novel", "A play"]
    assert v["data"]["total"]["value"] == 390 and v["data"]["books"]["value"] == 2
    rid = v["data"]["all"]["items"][1]["id"]
    assert client.patch(f"/tabs/reading_log/rows/{rid}", json={"data": {"rating": "great"}}).get_json()["data"] == \
        {"title": "A play", "pages": 90, "rating": "great"}
    assert client.delete(f"/tabs/reading_log/rows/{rid}").status_code == 200
    assert len(client.get("/tabs/reading_log/rows").get_json()["rows"]) == 1


def test_an_invalid_stored_description_is_skipped_with_its_reason_not_drawn(client, fresh_calendar):
    client.put("/tabs/reading_log", json=READING_LOG)
    with fresh_calendar._conn() as c:                         # written by hand, or by a newer app
        c.execute("INSERT INTO custom_tabs (name, spec, updated_at) VALUES (?, ?, 0)",
                  ("broken", json.dumps({**READING_LOG, "name": "broken", "version": 7})))
    got = client.get("/tabs").get_json()
    assert [t["name"] for t in got["tabs"]] == ["reading_log"]
    assert got["skipped"][0]["name"] == "broken" and "newer app" in got["skipped"][0]["why"]
    assert client.get("/tabs/broken/view").status_code == 404


def test_refusals_never_echo_what_was_sent_and_names_must_match(client):
    r = client.put("/tabs/reading_log", json={**READING_LOG, "label": "", "icon": "<script>"})
    assert r.status_code == 400 and "<script>" not in r.get_data(as_text=True)
    assert client.put("/tabs/other_name", json=READING_LOG).status_code == 400
    client.put("/tabs/reading_log", json=READING_LOG)
    r = client.post("/tabs/reading_log/rows", json={"data": {"title": "x", "pages": "<b>lots</b>"}})
    assert r.status_code == 400 and "<b>" not in r.get_data(as_text=True)


def test_deleting_a_tab_deletes_its_records(client, fresh_calendar):
    client.put("/tabs/reading_log", json=READING_LOG)
    client.post("/tabs/reading_log/rows", json={"data": {"title": "A novel"}})
    assert client.delete("/tabs/reading_log").status_code == 200
    assert fresh_calendar.tab_rows("reading_log") == []
    assert client.get("/tabs/reading_log/rows").status_code == 404


def test_a_tabs_records_replicate_like_every_other_table(fresh_calendar):
    from assistant.sync import changelog
    have = changelog.tables(changelog.connect(fresh_calendar.path))
    assert have.get("custom_tabs") == "name" and have.get("tab_rows") == "id"
