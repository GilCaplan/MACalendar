"""Draft with AI (T24): words in, an upload file out — written, never applied.

The model is faked; what is held is everything around it: the shape it is
given matches the upload's own fields, its answer is tidied and checked with
the upload's own validators, nothing reaches the calendar, a title the words
never said is pointed out, and the route answers 400/503 in fixed words."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pytest

from assistant.api import server
from assistant.exceptions import OllamaUnavailableError
from assistant.upload import draft, schema

ROOT = pathlib.Path(__file__).resolve().parents[2]
TODAY = dt.date(2026, 12, 21)


def _fake(answer):
    seen = {}

    def call(system, user, shape):
        seen.update(system=system, user=user, shape=shape)
        return answer
    return call, seen


def test_the_models_shape_only_names_fields_the_upload_takes():
    s = draft.json_schema()["properties"]
    ev, td = s["events"]["items"], s["todos"]["items"]
    assert set(ev["properties"]) - {"said"} <= schema._EVENT_FIELDS
    assert set(td["properties"]) - {"said"} <= schema._TODO_FIELDS
    assert ev["required"] == ["said", "title", "date", "start_time", "end_time"]
    assert ev["properties"]["recurrence"]["enum"] == list(schema.RECURRENCES)
    assert td["properties"]["priority"]["enum"] == list(schema.PRIORITIES)


def test_a_good_answer_comes_back_as_a_tidy_file_with_no_problems():
    call, seen = _fake({"events": [{"title": "Dentist", "date": "2026-12-22", "start_time": "15:00",
                                    "end_time": "16:00", "location": ""}],
                        "todos": [{"title": "Call the bank", "tags": []}]})
    out = draft.draft("dentist tomorrow at 3, call the bank", None, today=TODAY, call=call)
    doc = json.loads(out["json"])
    assert doc == {"version": 1,
                   "events": [{"title": "Dentist", "date": "2026-12-22", "start_time": "15:00",
                               "end_time": "16:00"}],
                   "todos": [{"title": "Call the bank"}]}
    assert out["problems"] == [] and out["warnings"] == [] and out["count"] == 2
    assert "Monday 2026-12-21" in seen["user"] and seen["user"].endswith("call the bank")


def test_the_draft_writes_nothing_to_the_calendar():
    db = server.get_db()

    def counts():
        with db._conn() as c:
            return (c.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                    c.execute("SELECT COUNT(*) FROM todos").fetchone()[0])
    before = counts()
    call, _ = _fake({"events": [], "todos": [{"title": "Water plants"}]})
    draft.draft("water plants", None, today=TODAY, call=call)
    assert counts() == before


def test_what_the_upload_would_refuse_is_named_before_uploading():
    call, _ = _fake({"events": [{"title": "Gym", "date": "2026-12-22", "start_time": "09:00",
                                 "end_time": "08:00"}], "todos": []})
    out = draft.draft("gym tomorrow at 9", None, today=TODAY, call=call)
    assert out["problems"] == ["Event 1: end_time must be after start_time"]


def test_a_title_the_words_never_said_is_pointed_out_not_removed():
    call, _ = _fake({"events": [], "todos": [{"title": "Buy milk"}, {"title": "Quarterly taxes"}]})
    out = draft.draft("buy milk", None, today=TODAY, call=call)
    assert out["count"] == 2
    assert out["warnings"] == ["To-do 2: it is not in your text — check it"]


def test_said_is_taken_off_and_a_series_written_day_by_day_is_one_item():
    day = {"said": "standup every weekday 9:30", "title": "Standup", "start_time": "09:30",
           "end_time": "09:45", "recur_days": ["monday", "friday"]}
    call, _ = _fake({"events": [dict(day, date=f"2026-12-{d}") for d in (21, 22, 23)], "todos": []})
    out = draft.draft("standup every weekday 9:30", None, today=TODAY, call=call)
    doc = json.loads(out["json"])
    assert len(doc["events"]) == 1 and "said" not in doc["events"][0]
    assert doc["events"][0]["recurrence"] == "weekly"         # "every" in its own words
    assert out["warnings"] == ["2 copies of the same item were left out"] and out["problems"] == []


def test_a_time_nobody_said_makes_a_to_do_on_that_day():
    call, _ = _fake({"events": [{"said": "call the bank tomorrow", "title": "Call the bank",
                                 "date": "2026-12-22", "start_time": "09:00", "end_time": "10:00"}],
                     "todos": []})
    doc = json.loads(draft.draft("call the bank tomorrow", None, today=TODAY, call=call)["json"])
    assert doc == {"version": 1, "todos": [{"title": "Call the bank", "due_date": "2026-12-22"}]}


def test_a_weekday_named_once_is_a_day_not_a_repeat_and_the_soonest_one():
    call, _ = _fake({"events": [{"said": "dinner thursday 8pm", "title": "Dinner", "date": "2026-12-31",
                                 "start_time": "20:00", "end_time": "21:00", "recur_days": ["thursday"]}],
                     "todos": [{"said": "finish the report by friday", "title": "Finish the report",
                                "due_date": "2027-01-01"},
                               {"said": "pay rent next friday", "title": "Pay rent",
                                "due_date": "2027-01-01"}]})
    doc = json.loads(draft.draft("dinner thursday 8pm, finish the report by friday, pay rent next friday",
                                 None, today=TODAY, call=call)["json"])
    assert doc["events"] == [{"title": "Dinner", "date": "2026-12-24", "start_time": "20:00",
                              "end_time": "21:00"}]
    assert [t["due_date"] for t in doc["todos"]] == ["2026-12-25", "2027-01-01"]   # "next" is left alone


def test_the_model_is_given_the_dates_not_left_to_count():
    call, seen = _fake({})
    draft.draft("gym friday 7am", None, today=TODAY, call=call)
    assert "Friday 2026-12-25" in seen["user"] and "Tuesday 2026-12-22 (tomorrow)" in seen["user"]


def test_empty_or_too_long_words_are_refused_before_the_model():
    call, seen = _fake({})
    for text in ("", "   ", "x" * (draft.MAX_TEXT + 1)):
        with pytest.raises(ValueError):
            draft.draft(text, None, today=TODAY, call=call)
    assert seen == {}


def test_an_answer_that_is_not_an_object_is_an_empty_draft():
    call, _ = _fake(["not", "a", "file"])
    out = draft.draft("anything", None, today=TODAY, call=call)
    assert out["count"] == 0 and json.loads(out["json"]) == {"version": 1}


def test_check_is_the_uploads_own_judgement_dry():
    problems, ignored = draft.check({"todos": [{"title": "x", "colour": "#ffffff"}, {}]})
    assert problems == ["To-do 2: title is required"] and ignored == ["colour"]
    assert draft.check([1, 2] * 300)[0] == [f"at most {schema.MAX_ITEMS} items per file"]


@pytest.fixture
def client():
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_the_route_answers_the_draft(client, monkeypatch):
    got = {}

    def fake(text, cfg, *, categories=None, **kw):
        got.update(text=text, categories=categories)
        return {"json": "{}", "problems": [], "ignored": [], "warnings": [], "count": 0}
    monkeypatch.setattr(draft, "draft", fake)
    r = client.post("/upload/draft", json={"text": "lunch friday at 1", "source": "test"})
    assert r.status_code == 200 and r.get_json()["count"] == 0
    assert got["text"] == "lunch friday at 1" and isinstance(got["categories"], list)


def test_the_route_refuses_in_fixed_words(client, monkeypatch):
    assert client.post("/upload/draft", json={}).status_code == 400
    assert client.post("/upload/draft", json={"text": "", "source": "test"}).status_code == 400

    def down(*a, **k):
        raise OllamaUnavailableError("offline at http://somewhere")
    monkeypatch.setattr(draft, "draft", down)
    r = client.post("/upload/draft", json={"text": "lunch", "source": "test"})
    assert r.status_code == 503 and "somewhere" not in r.get_data(as_text=True)


def test_an_unreadable_model_answer_is_the_models_failure():
    def call(*a):
        raise json.JSONDecodeError("bad", "", 0)
    from assistant.exceptions import AssistantError
    with pytest.raises(AssistantError):
        draft.draft("lunch", None, today=TODAY, call=call)


def test_both_screens_offer_it_and_apply_nothing_themselves():
    mac = (ROOT / "assistant/calendar_ui/upload_dialog.py").read_text()
    phone = (ROOT / "MACalendar-iOS/MACalendar-iOS/Views/UploadSheet.swift").read_text()
    assert '"/upload/draft"' in mac and "Draft with AI" in mac
    assert '"/upload/draft"' in phone and "Draft with AI" in phone
    # the draft fills the box; only the Upload button posts /upload
    assert phone.count('"/upload"') == 0 and "text = json" in phone


def test_a_time_said_elsewhere_in_the_text_keeps_the_event():
    # the model copied only the title into "said": the hour is still in the text
    call, _ = _fake({"events": [{"said": "standup", "title": "Standup", "date": "2026-12-21",
                                 "start_time": "09:30", "end_time": "09:45",
                                 "recur_days": ["monday", "tuesday"]},
                                {"said": "dinner", "title": "Dinner", "date": "2026-12-24",
                                 "start_time": "20:00", "end_time": "21:00"}], "todos": []})
    doc = json.loads(draft.draft("standup mon and tue 9:30, dinner thursday 8pm", None,
                                 today=TODAY, call=call)["json"])
    assert [e["title"] for e in doc["events"]] == ["Standup", "Dinner"]
    assert doc["events"][0]["recurrence"] == "weekly"     # two days: a series


def test_every_monday_written_as_one_day_becomes_the_series():
    call, _ = _fake({"events": [{"said": "piano lesson every monday 17:00", "title": "Piano lesson",
                                 "date": "2026-12-21", "start_time": "17:00", "end_time": "18:00"},
                                {"said": "piano lesson every monday 17:00", "title": "Piano lesson",
                                 "date": "2026-12-28", "start_time": "17:00", "end_time": "18:00"}],
                     "todos": []})
    out = draft.draft("piano lesson every monday 17:00", None, today=TODAY, call=call)
    ev = json.loads(out["json"])["events"]
    assert len(ev) == 1 and ev[0]["recurrence"] == "weekly" and ev[0]["recur_days"] == ["monday"]
    assert out["warnings"] == ["1 copy of the same item was left out"]
