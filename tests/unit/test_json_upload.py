"""POST /upload (TASKS 68): events and to-dos from a JSON file — checked
strictly, created through the forms' own code, idempotent, one result per
item, and inert against every hostile input in the item-64 corpus."""
from __future__ import annotations

import io
import json

import pytest

from assistant.api import server
from assistant.upload import apply, schema
from tests.fixtures.malicious_payloads import ALL as HOSTILE

EVENT = {"title": "Team lunch", "date": "2026-12-03", "start_time": "12:30", "end_time": "13:30"}
TODO = {"title": "Buy milk"}


@pytest.fixture
def client():
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _up(client, doc, **kw):
    return client.post("/upload", data=json.dumps(doc), content_type="application/json", **kw)


def _counts():
    db = server.get_db()
    with db._conn() as c:
        return (c.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                c.execute("SELECT COUNT(*) FROM todos").fetchone()[0])


def test_a_valid_file_creates_its_items(client):
    before = _counts()
    got = _up(client, {"version": 1, "events": [EVENT], "todos": [TODO]}).get_json()
    assert got["created"] == 2 and got["errors"] == 0
    assert [r["status"] for r in got["results"]] == ["created", "created"]
    assert _counts() == (before[0] + 1, before[1] + 1)


def test_the_same_file_twice_creates_nothing_the_second_time(client):
    doc = {"events": [dict(EVENT, title="Standup")], "todos": [{"title": "Call the plumber"}]}
    first = _up(client, doc).get_json()
    after_first = _counts()
    second = _up(client, doc).get_json()
    assert second["created"] == 0 and second["skipped"] == 2
    assert [r["id"] for r in second["results"]] == [r["id"] for r in first["results"]]
    assert _counts() == after_first


def test_a_file_as_an_upload_field_works_too(client):
    data = {"file": (io.BytesIO(json.dumps({"todos": [{"title": "Water plants"}]}).encode()),
                     "items.json")}
    got = client.post("/upload", data=data, content_type="multipart/form-data").get_json()
    assert got["created"] == 1


@pytest.mark.parametrize("bad, field", [
    (dict(EVENT, date="03/12/2026"), "date"),
    (dict(EVENT, start_time="25:00"), "start_time"),
    (dict(EVENT, end_time="12:00"), "end_time"),
    (dict(EVENT, colour="#fff"), "color"),                    # read as color, and #fff is not #RRGGBB
    (dict(EVENT, reminder_minutes=True), "reminder_minutes"),
    (dict(EVENT, recurrence="fortnightly"), "recurrence"),
    (dict(EVENT, recur_days=["sunday"]), "recur_days"),
    (dict(EVENT, title={"nested": {"deep": [1, 2]}}), "title"),
    ({k: v for k, v in EVENT.items() if k != "title"}, "title"),
    (dict(EVENT, client_token="has spaces and $"), "client_token"),
])
def test_a_bad_item_is_reported_without_blocking_the_good_ones(client, bad, field):
    good = dict(EVENT, title=f"Good one beside {field} {sorted(bad)} {len(str(bad))}")
    got = _up(client, {"events": [bad, good]}).get_json()
    assert [r["status"] for r in got["results"]] == ["error", "created"]
    assert field in got["results"][0]["error"]


def test_an_error_never_echoes_what_the_item_held(client):
    got = _up(client, {"events": [dict(EVENT, date="<script>x</script>", evil_field_x=1)]})
    assert "<script>" not in got.get_data(as_text=True)


@pytest.mark.parametrize("doc, code", [
    ({"version": 2, "events": [EVENT]}, 400),
    ({"events": EVENT}, 400),                                 # not a list
    ({"todos": [TODO] * (schema.MAX_ITEMS + 1)}, 400),
])
def test_a_file_that_is_wrong_as_a_whole_is_refused_and_writes_nothing(client, doc, code):
    before = _counts()
    assert _up(client, doc).status_code == code
    assert _counts() == before


def test_not_json_deeply_nested_and_oversized_are_refused(client):
    before = _counts()
    assert client.post("/upload", data=b"{not json", content_type="application/json").status_code == 400
    deep = "[" * 100_000 + "]" * 100_000
    assert client.post("/upload", data=deep, content_type="application/json").status_code == 400
    big = json.dumps({"todos": [{"title": "x", "notes": "y" * (schema.MAX_BODY_BYTES + 10)}]})
    assert client.post("/upload", data=big, content_type="application/json").status_code == 413
    assert _counts() == before


@pytest.mark.parametrize("category, payload", HOSTILE)
def test_hostile_text_is_stored_as_text_or_refused_never_acted_on(client, category, payload):
    """Every item-64 corpus entry, as a title and as notes: the tables stay
    intact, at most the one row is added, and what is stored is inert text."""
    before = _counts()
    resp = _up(client, {"todos": [{"title": payload[:200] or "x", "notes": payload[:5000]}]})
    assert resp.status_code in (200, 400, 413)
    events, todos = _counts()
    assert events == before[0] and todos in (before[1], before[1] + 1)
    if resp.status_code == 200 and resp.get_json()["results"][0]["status"] == "created":
        row = server.get_db().get_todo(resp.get_json()["results"][0]["id"])
        assert "\x00" not in row["title"] and "\n" not in row["title"]


def test_the_content_key_separates_different_items_and_matches_equal_ones():
    a = schema.event(EVENT)
    assert apply.content_token("event", a) == apply.content_token("event", dict(a))
    assert apply.content_token("event", a) != apply.content_token("event", dict(a, date="2026-12-04"))
    assert apply.content_token("event", a) != apply.content_token("todo", {"title": a["title"]})


@pytest.mark.parametrize("path", ["/upload", "/voice/text", "/todos", "/devices/enroll"])
def test_deeply_nested_json_is_a_bad_request_on_any_route_not_a_crash(client, path):
    """The per-request user binding read every JSON body with silent=True,
    which swallows bad JSON but not RecursionError: a deep body answered 500
    from ANY route, before the route ran."""
    deep = "[" * 100_000 + "]" * 100_000
    resp = client.post(path, data=deep, content_type="application/json")
    assert resp.status_code < 500


def test_the_format_is_served_word_for_word_for_the_copy_buttons(client):
    from assistant.upload.schema import FORMAT_PATH
    r = client.get("/upload/format")
    assert r.status_code == 200
    assert r.get_json()["format"] == FORMAT_PATH.read_text(encoding="utf-8")


def test_a_repeating_event_says_how_many_events_its_series_made(client):
    """'1 added' read as a failure when the one item was a long series
    (2026-12-01): the result now counts the series, and the one-off has no count."""
    series = {"title": "Shift block", "date": "2027-01-03", "start_time": "09:30", "end_time": "18:00",
              "recurrence": "weekly",
              "recur_days": ["sunday", "monday", "tuesday", "wednesday", "thursday"],
              "recurrence_end": "2027-01-14"}
    got = _up(client, {"version": 1, "events": [series, dict(EVENT, title="One-off lunch")]}).get_json()
    assert got["created"] == 2
    first, second = got["results"]
    assert first["instances"] == 10                      # Sun-Thu, two weeks
    assert "instances" not in second


def test_the_phone_reloads_its_calendar_after_an_upload_that_added_something():
    from tests.unit._ios_sources import ios_source
    src = ios_source("APIClient.swift")
    body = src[src.index("func uploadItems"):]
    body = body[:body.index("\n    }\n")]
    assert "if created > 0 || updated > 0 { requestRefresh() }" in body
    assert '"instances"' in body


def test_a_plain_list_and_an_extra_key_are_taken_and_named_back(client):
    """2026-12-03: these were refused as a whole; now a list is read as items
    and an extra key is left out and named in the answer."""
    got = _up(client, [dict(EVENT, title="From a list")]).get_json()
    assert got["created"] == 1
    got = _up(client, {"events": [dict(EVENT, title="With extra")], "extra": 1}).get_json()
    assert got["created"] == 1 and got["ignored_fields"] == ["extra"]
