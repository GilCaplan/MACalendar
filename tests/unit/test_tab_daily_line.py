"""A `daily_line` block (Gil, 2026-12-07: a tab that comes up every day with
a line to try, a shuffle for a new one, genres to pick from, and the model
suggesting new lines that wait to be accepted, one at a time or all, as many
as asked for). An invented tab; the model is a stand-in."""
from __future__ import annotations

import pathlib

import pytest
from pydantic import ValidationError

from assistant.playground import daily_line
from assistant.playground.spec import TabSpec

ROOT = pathlib.Path(__file__).resolve().parents[2]
KINDS = ["food", "travel"]
TAB = {"name": "openers", "label": "Openers",
       "fields": [{"key": "line", "type": "text"}, {"key": "kind", "type": "choice", "choices": KINDS}],
       "sets": {"drafts": [{"key": "line", "type": "text"},
                           {"key": "kind", "type": "choice", "choices": KINDS}]},
       "blocks": [{"type": "daily_line", "id": "today", "text": "line", "group": "kind",
                   "drafts": "drafts", "about": "questions to start a conversation"}]}


@pytest.fixture
def client(fresh_calendar):
    from assistant.api.server import create_app
    c = create_app().test_client()
    assert c.put("/tabs/openers", json=TAB).status_code in (200, 201)
    for text, kind in (("Best meal this year?", "food"), ("A dish you can cook?", "food"),
                       ("Street food you miss?", "food"), ("Next trip?", "travel")):
        c.post("/tabs/openers/rows", json={"data": {"line": text, "kind": kind}})
    return c


def _view(c) -> dict:
    return c.get("/tabs/openers/view").get_json()["data"]["today"]


def _q(c, body) -> tuple[int, dict]:
    r = c.post("/tabs/openers/blocks/today/query", json=body)
    return r.status_code, r.get_json()


@pytest.mark.parametrize("change, why", [
    ({"text": "kind"}, "daily line's text"),
    ({"group": "line"}, "daily line's group"),
    ({"drafts": "nope"}, "drafts names another record set"),
])
def test_it_names_only_fields_and_sets_the_tab_has(change, why):
    with pytest.raises(ValidationError, match=why):
        TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], **change}]})


def test_one_line_a_day_per_genre_the_same_on_every_read(client):
    got = _view(client)
    assert got["groups"] == KINDS and got["counts"] == {"": 4, "food": 3, "travel": 1}
    assert got["picks"]["food"]["group"] == "food" and got["picks"]["travel"]["text"] == "Next trip?"
    assert _view(client)["picks"] == got["picks"]                   # worked out, not random


def test_shuffle_gives_another_line_and_today_keeps_it(client):
    before = _view(client)["picks"]["food"]["id"]
    code, got = _q(client, {"do": "shuffle", "group": "food"})
    assert code == 200 and got["picks"]["food"]["id"] != before
    assert _view(client)["picks"]["food"]["id"] == got["picks"]["food"]["id"]   # kept for the day
    assert _q(client, {"do": "shuffle", "group": "nowhere"})[0] == 400


def test_suggest_keeps_drafts_until_accepted_one_or_all(client, monkeypatch):
    asked = {}

    def model(about, group, groups, count, examples):
        asked.update(about=about, group=group, count=count, examples=examples)
        return [{"text": "Favourite breakfast?"}, {"text": "best meal this year?"},     # a repeat: dropped
                {"text": "Spiciest thing you ate?"}, {"text": "One too many"}]
    monkeypatch.setattr(daily_line, "_ask_model", model)
    code, got = _q(client, {"do": "suggest", "group": "food", "count": 2})
    assert code == 200 and got["added"] == 2 and asked["count"] == 2 and asked["group"] == "food"
    assert asked["about"] == "questions to start a conversation" and "Best meal this year?" in asked["examples"]
    assert [d["text"] for d in got["drafts"]] == ["Favourite breakfast?", "Spiciest thing you ate?"]
    assert got["counts"]["food"] == 3                               # nothing reaches the lines yet
    code, got = _q(client, {"do": "accept", "ids": [got["drafts"][0]["id"]]})
    assert got["counts"]["food"] == 4 and len(got["drafts"]) == 1
    code, got = _q(client, {"do": "reject", "ids": "all"})
    assert got["counts"]["food"] == 4 and got["drafts"] == []


def test_suggest_for_any_genre_keeps_only_known_genres_and_caps_the_count(client, monkeypatch):
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [
        {"text": "A city you'd live in?", "group": "travel"}, {"text": "Made-up genre", "group": "sport"}])
    code, got = _q(client, {"do": "suggest", "group": "", "count": 99})
    assert [(d["text"], d["group"]) for d in got["drafts"]] == [("A city you'd live in?", "travel")]
    _q(client, {"do": "accept", "ids": "all"})
    assert _view(client)["counts"]["travel"] == 2


def test_a_model_that_is_away_is_said_plainly(client, monkeypatch):
    def away(*a):
        raise RuntimeError("connection refused")
    monkeypatch.setattr(daily_line, "_ask_model", away)
    code, got = _q(client, {"do": "suggest", "group": "food", "count": 3})
    assert code == 503 and "Try again" in got["error"] and _view(client)["drafts"] == []


def test_both_clients_send_it_and_draw_it():
    from assistant.playground.client import request_for
    assert request_for("openers", "block.query", {"do": "suggest", "group": "food", "count": 3}, "today") == \
        ("POST", "/tabs/openers/blocks/today/query", {"do": "suggest", "group": "food", "count": 3})
    assert request_for("openers", "block.query", {"do": "accept", "ids": "all"}, "today")[2]["ids"] == "all"
    swift = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert '"daily_line": { AnyView(PlayDailyLine(ctx: $0)) }' in swift
    models = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundModels.swift").read_text()
    assert 'case "block.query" where !r.isEmpty && values["do"] != nil:' in models
