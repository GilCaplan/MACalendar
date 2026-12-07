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

    def model(about, group, groups, count, examples, request=""):
        asked.update(about=about, group=group, count=count, examples=examples, request=request)
        return [{"text": "Favourite breakfast?"}, {"text": "best meal this year?"},     # a repeat: dropped
                {"text": "Spiciest thing you ate?"}, {"text": "One too many"}]
    monkeypatch.setattr(daily_line, "_ask_model", model)
    code, got = _q(client, {"do": "suggest", "group": "food", "count": 2, "prompt": "  for a  first date "})
    assert code == 200 and got["added"] == 2 and asked["group"] == "food"
    assert asked["count"] > 2                                       # asked for more, to keep the best
    assert asked["request"] == "for a first date"
    assert asked["about"] == "questions to start a conversation" and "Best meal this year?" in asked["examples"]
    assert len(got["drafts"]) == 2 and "best meal this year?" not in [d["text"] for d in got["drafts"]]
    assert got["counts"]["food"] == 3                               # nothing reaches the lines yet
    code, got = _q(client, {"do": "accept", "ids": [got["drafts"][0]["id"]]})
    assert got["counts"]["food"] == 4 and len(got["drafts"]) == 1
    code, got = _q(client, {"do": "reject", "ids": "all"})
    assert got["counts"]["food"] == 4 and got["drafts"] == []


def test_suggest_gives_the_number_asked_dropping_near_copies_and_asking_again(client, monkeypatch):
    rounds = []

    def model(about, group, groups, count, examples, request=""):
        rounds.append(count)
        if len(rounds) == 1:                                        # two new, two reworded copies
            return [{"text": "What's the best meal you had this year?"},   # ~ "Best meal this year?"
                    {"text": "A dish you can cook??"}, {"text": "Which spice could you not live without?"},
                    {"text": "What did your grandmother always cook?"}]
        return [{"text": "Where would you go for one perfect dinner?"}, {"text": "Sweet or savoury breakfast?"}]
    monkeypatch.setattr(daily_line, "_ask_model", model)
    code, got = _q(client, {"do": "suggest", "group": "food", "count": 3})
    texts = [d["text"] for d in got["drafts"]]
    assert got["added"] == 3 and len(texts) == 3 and len(rounds) == 2      # one more round for the third
    assert "A dish you can cook??" not in texts
    assert "What's the best meal you had this year?" not in texts


def test_near_copies_score_high_and_different_lines_low():
    assert daily_line.similarity("Best meal this year?", "What's the best meal you had this year?") >= daily_line.SAME
    assert daily_line.similarity("Best meal this year?", "Which city would you live in for a year?") < 0.5


def test_the_genres_are_named_in_a_new_order_each_time(monkeypatch):
    import json as _json
    from types import SimpleNamespace
    seen = []

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": _json.dumps({"lines": []})}}

    def post(path, payload, timeout, base):
        seen.append(tuple(payload["format"]["properties"]["lines"]["items"]["properties"]["group"]["enum"]))
        assert "one of these genres" in payload["messages"][0]["content"]
        return Resp()
    from assistant import config, model_protocol
    monkeypatch.delenv("MACALENDAR_LLM_DISABLED", raising=False)
    monkeypatch.setattr(model_protocol, "route_post", post)
    monkeypatch.setattr(config, "load_config", lambda: SimpleNamespace(
        ollama=SimpleNamespace(model="m", base_url="http://127.0.0.1:11434")))
    genres = [f"g{i}" for i in range(8)]
    for _ in range(12):
        daily_line._ask_model("brief", "", genres, 3, [], "")
    assert all(sorted(o) == genres for o in seen) and len(set(seen)) > 1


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
    assert request_for("openers", "block.query", {"do": "suggest", "group": "food", "count": 3, "prompt": "dates"},
                       "today") == ("POST", "/tabs/openers/blocks/today/query",
                                    {"do": "suggest", "group": "food", "count": 3, "prompt": "dates"})
    assert request_for("openers", "block.query", {"do": "accept", "ids": "all"}, "today")[2]["ids"] == "all"
    swift = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert '"daily_line": { AnyView(PlayDailyLine(ctx: $0)) }' in swift
    models = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundModels.swift").read_text()
    assert 'case "block.query" where !r.isEmpty && values["do"] != nil:' in models


@pytest.mark.parametrize("raw, out", [
    ("ask about a book that changed them", "Ask about a book that changed them."),
    ("What do you think is the biggest misconception about hiking", "What do you think is the biggest misconception about hiking?"),
    ('"Swap your go-to coffee spot"', "Swap your go-to coffee spot."),
    ("Already done!", "Already done!"),
])
def test_a_drafted_line_is_tidied(raw, out):
    assert daily_line.tidy(raw) == out


def test_a_line_or_a_draft_is_reworded_and_a_line_removed(client, monkeypatch):
    pick = _view(client)["picks"]["food"]
    code, got = _q(client, {"do": "edit", "id": pick["id"], "text": "  Best meal of your  life? "})
    assert code == 200 and got["picks"]["food"]["text"] == "Best meal of your life?"   # kept as written
    assert _q(client, {"do": "edit", "id": pick["id"], "text": "   "})[0] == 400
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": "Favourite breakfast?"}])
    d = _q(client, {"do": "suggest", "group": "food", "count": 1})[1]["drafts"][0]
    got = _q(client, {"do": "edit", "id": d["id"], "text": "Favourite weekend breakfast?", "set": "drafts"})[1]
    assert [x["text"] for x in got["drafts"]] == ["Favourite weekend breakfast?"] and got["counts"]["food"] == 3
    code, got = _q(client, {"do": "remove", "id": pick["id"]})
    assert code == 200 and got["counts"]["food"] == 2 and got["picks"]["food"]["id"] != pick["id"]
    assert _q(client, {"do": "remove", "id": pick["id"]})[0] == 400                     # already gone


def test_the_clients_send_an_edit():
    from assistant.playground.client import request_for
    assert request_for("openers", "block.query", {"do": "edit", "id": "r-1", "text": "Hi?", "set": "drafts"},
                       "today")[2] == {"do": "edit", "group": "", "id": "r-1", "text": "Hi?", "set": "drafts"}
    swift = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert 'accessibilityIdentifier("pg-daily-edit")' in swift and 'accessibilityIdentifier("pg-daily-remove")' in swift
    assert 'accessibilityIdentifier("pg-daily-draft-edit")' in swift
