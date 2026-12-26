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
    assert set(ev["properties"]) - set(draft.MODEL_ONLY) <= schema._EVENT_FIELDS
    assert set(td["properties"]) - set(draft.MODEL_ONLY) <= schema._TODO_FIELDS
    assert ev["required"] == ["said", "repeats", "title", "date", "start_time", "end_time"]
    assert ev["properties"]["repeats"]["enum"] == ["once", *schema.RECURRENCES]
    assert list(ev["properties"])[:2] == ["said", "repeats"]     # decided before the date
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
                                 "end_time": "10:00", "recurrence": "weekly", "recur_days": ["funday"]}],
                     "todos": []})
    out = draft.draft("gym every week at 9", None, today=TODAY, call=call)
    assert out["problems"] == ["Event 1: recur_days must be weekday names, e.g. sunday"]


def test_an_end_not_after_the_start_and_a_date_that_is_not_one_are_dropped():
    call, _ = _fake({"events": [{"said": "dinner thursday 8pm", "title": "Dinner", "date": "2026-12-24",
                                 "start_time": "20:00", "end_time": "20:00", "recurrence_end": "never"}],
                     "todos": []})
    out = draft.draft("dinner thursday 8pm", None, today=TODAY, call=call)
    assert json.loads(out["json"])["events"] == [{"title": "Dinner", "date": "2026-12-24",
                                                  "start_time": "20:00"}]
    assert out["problems"] == []                  # the upload gives it an hour


def test_the_clause_beside_a_bare_said_decides_the_repeat():
    evs = [{"said": "standup", "repeats": "daily", "title": "standup", "date": "2026-12-21",
            "start_time": "09:30", "end_time": "09:45"},
           {"said": "pay rent", "repeats": "yearly", "title": "pay rent", "date": "2027-01-01",
            "start_time": "09:00", "end_time": "10:00"},
           {"said": "swim", "repeats": "once", "title": "swim", "date": "2026-12-21",
            "start_time": "06:30", "end_time": "07:30"}]
    call, _ = _fake({"events": evs, "todos": [{"said": "pay rent", "title": "pay rent",
                                               "due_date": "2027-01-01"}]})
    out = draft.draft("standup every weekday 9:30, pay rent on the 1st of every month, "
                      "swim mondays and thursdays at 6:30", None, today=TODAY, call=call)
    doc = json.loads(out["json"])
    standup, swim = doc["events"]
    assert standup["recurrence"] == "weekly" and standup["recur_days"] == \
        ["sunday", "monday", "tuesday", "wednesday", "thursday"]
    assert swim["recurrence"] == "weekly" and swim["recur_days"] == ["monday", "thursday"]
    # rent's 09:00 was never said: one to-do, not an event and a to-do
    assert doc["todos"] == [{"title": "pay rent", "due_date": "2027-01-01"}]


def test_every_other_week_is_two_weeks_apart():
    call, _ = _fake({"events": [{"said": "sync every other tuesday 10am", "repeats": "weekly",
                                 "title": "Sync", "date": "2026-12-22", "start_time": "10:00",
                                 "end_time": "11:00", "recur_days": ["tuesday"]}], "todos": []})
    out = draft.draft("sync every other tuesday 10am", None, today=TODAY, call=call)
    assert out["warnings"] == [] and [(e["recurrence"], e["recur_every"]) for e in json.loads(out["json"])["events"]] == [("weekly", 2)]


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
    assert out["warnings"] == ["2 copies of the same item were folded into one (a series is one item)"] and out["problems"] == []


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
    assert out["warnings"] == ["1 copy of the same item was folded into one (a series is one item)"]


def test_a_series_written_out_day_by_day_is_put_back_as_one_series():
    # different words per copy, no recurrence: the days it fell on make the series
    evs = [{"said": f"gym every sunday and wednesday 7am ({d})", "repeats": "once", "title": "Gym",
            "date": d, "start_time": "07:00", "end_time": "08:00"}
           for d in ("2026-12-27", "2026-12-23", "2026-12-30", "2027-01-03")]
    call, _ = _fake({"events": evs, "todos": []})
    out = draft.draft("gym every sunday and wednesday 7am", None, today=TODAY, call=call)
    ev = json.loads(out["json"])["events"]
    assert ev == [{"title": "Gym", "date": "2026-12-23", "start_time": "07:00", "end_time": "08:00",
                   "recurrence": "weekly", "recur_days": ["wednesday", "sunday"]}]
    assert out["problems"] == []


def test_repeats_is_the_recurrence_and_once_is_none():
    call, _ = _fake({"events": [{"said": "yoga daily 6am", "repeats": "daily", "title": "Yoga",
                                 "date": "2026-12-22", "start_time": "06:00", "end_time": "07:00"},
                                {"said": "lunch friday 1pm", "repeats": "once", "title": "Lunch",
                                 "date": "2026-12-25", "start_time": "13:00", "end_time": "14:00"}],
                     "todos": []})
    ev = json.loads(draft.draft("yoga daily 6am, lunch friday 1pm", None, today=TODAY, call=call)["json"])["events"]
    assert ev[0]["recurrence"] == "daily" and "recurrence" not in ev[1] and "repeats" not in ev[1]


def test_two_exams_with_one_title_and_hour_stay_two():
    evs = [{"said": f"exam {d} at 9", "repeats": "once", "title": "Exam", "date": d,
            "start_time": "09:00", "end_time": "12:00"} for d in ("2027-01-12", "2027-01-19")]
    call, _ = _fake({"events": evs, "todos": []})
    ev = json.loads(draft.draft("exam jan 12 at 9 and jan 19 at 9", None, today=TODAY, call=call)["json"])["events"]
    assert [e["date"] for e in ev] == ["2027-01-12", "2027-01-19"] and "recurrence" not in ev[0]



def test_a_priority_nobody_gave_is_dropped():
    call, _ = _fake({"events": [], "todos": [{"said": "call mom", "title": "Call mom", "priority": "low"},
                                             {"said": "urgent: file taxes", "title": "File taxes",
                                              "priority": "high"}]})
    doc = json.loads(draft.draft("call mom, urgent: file taxes", None, today=TODAY, call=call)["json"])
    assert doc["todos"] == [{"title": "Call mom"}, {"title": "File taxes", "priority": "high"}]


def test_days_from_one_date_to_another_are_not_hours():
    call, _ = _fake({"events": [{"said": "trip to porto from 10 to 14 january", "title": "Trip to Porto", "date": "2027-01-10",
                                 "start_time": "10:00", "end_time": "14:00"}], "todos": []})
    out = draft.draft("Trip to Porto from 10 to 14 January; pack the camera", None, today=TODAY, call=call)
    assert json.loads(out["json"])["events"] == [{"title": "Trip to Porto", "date": "2027-01-10", "start_time": "00:00",
                                                  "end_time": "23:59", "recurrence": "daily", "recurrence_end": "2027-01-14"}]
    assert out["problems"] == []
