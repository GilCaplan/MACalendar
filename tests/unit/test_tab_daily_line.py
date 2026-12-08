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
    assert asked["about"] == "questions to start a conversation"
    assert "Best meal this year?" in [e["text"] for e in asked["examples"]]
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


def _fake_model(monkeypatch, sent, answer=None, missing=()):
    """route_post and load_config stood in for: `sent` collects each payload;
    a model named in `missing` answers 404, as ollama does for one not pulled."""
    import json as _json
    from types import SimpleNamespace

    class Resp:
        def __init__(self, code, content):
            self.status_code, self._content = code, content

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return {"message": {"content": _json.dumps(self._content)}}

    def post(path, payload, timeout, base):
        sent.append(payload)
        if payload["model"] in missing:
            return Resp(404, {})
        return Resp(200, answer(payload) if answer else {"lines": []})
    from assistant import config, model_protocol
    monkeypatch.delenv("MACALENDAR_LLM_DISABLED", raising=False)
    monkeypatch.setattr(model_protocol, "route_post", post)
    monkeypatch.setattr(config, "load_config", lambda: SimpleNamespace(
        ollama=SimpleNamespace(model="everyday", base_url="http://127.0.0.1:11434"),
        playground=SimpleNamespace(suggest_model="larger")))


def test_under_any_each_genre_gets_its_slots_in_a_new_order_each_time(monkeypatch):
    sent = []

    def answer(payload):
        props = payload["format"]["properties"]
        return {g: [f"A line for {g} number {n}?" for n in range(p["maxItems"])] for g, p in props.items()}
    _fake_model(monkeypatch, sent, answer)
    genres = [f"g{i}" for i in range(8)]
    orders = set()
    for _ in range(12):
        got = daily_line._ask_model("brief", "", genres, 3, [], "")
        share = {g: p["maxItems"] for g, p in sent[-1]["format"]["properties"].items()}
        assert sum(share.values()) == 3 and set(share) <= set(genres)
        assert sorted((x["group"], x["text"]) for x in got) == sorted(
            (g, f"A line for {g} number {n}?") for g, k in share.items() for n in range(k))
        orders.add(tuple(share))
    assert len(orders) > 1                                         # a new order, not always the first genres
    assert daily_line.slots(["a", "b"], 5, rng=__import__("random").Random(1)) in ({"a": 3, "b": 2}, {"b": 3, "a": 2})


def test_suggest_writes_with_the_larger_model_and_falls_back_when_it_is_missing(monkeypatch):
    sent = []
    _fake_model(monkeypatch, sent)
    daily_line._ask_model("brief", "food", KINDS, 3, [], "")
    assert [p["model"] for p in sent] == ["larger"]
    sent.clear()
    _fake_model(monkeypatch, sent, missing=("larger",))
    daily_line._ask_model("brief", "food", KINDS, 3, [], "")
    assert [p["model"] for p in sent] == ["larger", "everyday"]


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


def test_todays_line_stays_put_when_drafts_are_accepted_or_another_line_goes(client, monkeypatch):
    """The day's line was the pool's hash modulo its size, so every accepted
    draft (or any line removed) moved it to another line mid-day."""
    before = _view(client)["picks"]
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": t, "group": "food"} for t in (
        "Which spice could you not live without?", "Sweet or savoury breakfast?", "Favourite market stall?",
        "What did your grandmother always cook?", "Where would you go for one perfect dinner?",
        "Ask about the best picnic they remember.")])
    _q(client, {"do": "suggest", "group": "food", "count": 6})
    code, got = _q(client, {"do": "accept", "ids": "all"})
    assert code == 200 and got["counts"]["food"] == 9
    assert {g: p["id"] for g, p in got["picks"].items()} == {g: p["id"] for g, p in before.items()}
    other = next(r for r in client.get("/tabs/openers/rows").get_json()["rows"]
                 if r["id"] not in {p["id"] for p in before.values()})
    got = _q(client, {"do": "remove", "id": other["id"]})[1]
    assert {g: p["id"] for g, p in got["picks"].items()} == {g: p["id"] for g, p in before.items()}


def test_worked_out_line_does_not_move_when_the_pool_grows():
    pool = [{"id": f"r-{i}"} for i in range(40)]
    moved = sum(daily_line._worked_out(pool[:n], d, "b", "") != daily_line._worked_out(pool[:n + 1], d, "b", "")
                for n in range(10, 39) for d in ("2026-12-01", "2026-12-02", "2026-12-03"))
    assert moved < 15                                   # only when the newcomer wins its lot (~1 in n), not always


def test_shuffle_goes_through_every_line_before_one_comes_back(client):
    seen = [_view(client)["picks"]["food"]["id"]]
    for _ in range(2):
        seen.append(_q(client, {"do": "shuffle", "group": "food"})[1]["picks"]["food"]["id"])
    assert len(set(seen)) == 3                          # food has three lines: all three, no repeat
    again = _q(client, {"do": "shuffle", "group": "food"})[1]["picks"]["food"]["id"]
    assert again != seen[-1]                            # round again, never the one showing


def test_a_genre_name_answered_as_a_line_is_dropped(client, monkeypatch):
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [
        {"text": "Travel.", "group": "travel"}, {"text": "food", "group": "food"},
        {"text": "Which train ride would you take again?", "group": "travel"}])
    got = _q(client, {"do": "suggest", "group": "", "count": 3})[1]
    assert [d["text"] for d in got["drafts"]] == ["Which train ride would you take again?"]


def test_any_shows_examples_under_their_genre_and_the_request_leads(monkeypatch):
    sent = []
    _fake_model(monkeypatch, sent, lambda p: {g: [] for g in p["format"]["properties"]})
    pool = [{"id": f"r-{i}", "text": f"Line {i}?", "group": g} for i, g in enumerate(["food"] * 20 + ["travel"] * 2)]
    examples = daily_line._examples(pool, labelled=True)
    assert len(examples) <= daily_line.EXAMPLES and sum(e["group"] == "travel" for e in examples) == 2
    daily_line._ask_model("brief", "", KINDS, 3, examples, "for a first date")
    system, user = sent[0]["messages"][0]["content"], sent[0]["messages"][1]["content"]
    assert "exactly this many in each" in system
    assert "food:\n- Line" in user and "travel:\n- Line" in user and "[food]" not in user
    assert "for a first date" in system and system.index("for a first date") < system.index("Write 3 NEW")


def test_a_line_added_today_waits_for_tomorrow_and_cannot_move_todays_line(client, monkeypatch):
    """Each line drew its own lot and the highest showed, so a line added by
    the form (not an accepted draft, which pinned the day) won the day ~1 time
    in n and replaced the line already on the card mid-day."""
    import datetime
    import types

    from assistant.db import playground as pdb
    real = daily_line.day_of
    # the fixture's lines were written "yesterday": the day under test is tomorrow
    monkeypatch.setattr(daily_line, "day_of", lambda b, now=None: real(
        b, now or datetime.datetime.now() + datetime.timedelta(days=1)))
    before = {g: p["id"] for g, p in _view(client)["picks"].items()}
    clock = pdb.time.time() + 86400
    monkeypatch.setattr(pdb, "time", types.SimpleNamespace(time=lambda: clock))
    for i in range(40):
        client.post("/tabs/openers/rows", json={"data": {"line": f"Which dish number {i} would you cook?",
                                                         "kind": "food"}})
    got = _view(client)
    assert got["counts"]["food"] == 43
    assert {g: p["id"] for g, p in got["picks"].items()} == before
    assert _q(client, {"do": "shuffle", "group": "food"})[0] == 200          # Shuffle still reaches them


@pytest.mark.parametrize("raw, out", [
    ("Sea or mountains, if you had to pick one", "Sea or mountains, if you had to pick one?"),
    ("Tea or coffee", "Tea or coffee?"),
    ("Ask about tea or coffee", "Ask about tea or coffee."),
    ("Swap your best or worst holiday story", "Swap your best or worst holiday story."),
])
def test_a_this_or_that_is_a_question_without_naming_any_tabs_words(raw, out):
    assert daily_line.tidy(raw) == out
    assert "sea" not in daily_line._ASKS                       # a tab's own words do not belong in the block


def test_the_phone_declares_what_its_daily_line_reads():
    """`moreOpen` was declared in the period grid, not the daily line that
    reads it: the phone would not have built."""
    swift = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    start = swift.index("struct PlayDailyLine: View {")
    end = swift.find("\nstruct ", start + 10)
    body = swift[start:end if end > 0 else None]
    for name in ("moreOpen", "short", "writing", "request"):
        assert f"@State private var {name}" in body, name
    assert "@State private var moreOpen" not in swift[swift.index("struct PlayPeriodGrid"):start]
    assert 'accessibilityIdentifier("pg-daily-short")' in body and "pick.isNull" in body


def test_follow_ups_are_written_once_a_day_for_the_line_showing(client, monkeypatch):
    calls = []

    def model(about, line, count):
        calls.append(line)
        return ["what got you into it", "Who taught you?", "What would you change about it?", "a fourth"]
    monkeypatch.setattr(daily_line, "_ask_follow_ups", model)
    pick = _view(client)["picks"]["food"]
    code, got = _q(client, {"do": "followups", "id": pick["id"]})
    assert code == 200 and calls == [pick["text"]]
    assert got["follow"][pick["id"]] == ["What got you into it?", "Who taught you?", "What would you change about it?"]
    _q(client, {"do": "followups", "id": pick["id"]})                # the day's are shown again, not rewritten
    assert len(calls) == 1 and _view(client)["follow"][pick["id"]][1] == "Who taught you?"
    assert _q(client, {"do": "followups", "id": "r-nope"})[0] == 400


def test_the_tab_words_its_own_hint():
    from assistant.playground.spec import TabSpec
    t = TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], "hint": "Who with, or what for?"}]})
    assert t.blocks[0].hint == "Who with, or what for?"


def test_a_form_follows_a_daily_line_only_of_its_own_records(fresh_calendar):
    from assistant.playground.spec import TabSpec
    form = {"type": "form", "id": "add", "action": "rows.add", "fields": ["line", "kind"], "follow": "today"}
    TabSpec.model_validate({**TAB, "blocks": [*TAB["blocks"], form]})
    with pytest.raises(ValidationError, match="follow names a daily line"):
        TabSpec.model_validate({**TAB, "blocks": [*TAB["blocks"], {**form, "follow": "nope"}]})
    from assistant.api.server import create_app
    c = create_app().test_client()
    c.put("/tabs/openers", json={**TAB, "blocks": [*TAB["blocks"], form]})
    assert c.get("/tabs/openers/view").get_json()["data"]["add"] == {"follow_field": "kind", "follow_block": "today"}


def test_or_try_offers_other_lines_and_use_makes_one_todays(client):
    got = _view(client)
    others = got["more"]["food"]
    assert len(others) == 2 and got["picks"]["food"]["id"] not in {x["id"] for x in others}
    assert _view(client)["more"] == got["more"]                     # the same on every read and device
    code, after = _q(client, {"do": "pick", "group": "food", "id": others[0]["id"]})
    assert code == 200 and after["picks"]["food"]["id"] == others[0]["id"]
    assert others[0]["id"] not in {x["id"] for x in after["more"]["food"]}
    assert _q(client, {"do": "pick", "group": "travel", "id": others[0]["id"]})[0] == 400   # not that genre's


def test_a_model_writing_gets_a_minute_on_both_clients(monkeypatch):
    """Follow-ups took 12.6s with the larger model; the phone gave up at 5s and
    said the hub was unreachable (Gil's screenshot, 2026-12-08)."""
    from assistant.playground import client as pc
    waits = []

    class R:
        status_code = 200

        def json(self):
            return {}
    import requests
    monkeypatch.setattr(requests, "request", lambda m, u, json=None, headers=None, timeout=None: waits.append(timeout[1]) or R())
    c = pc.TabClient(timeout=15)
    monkeypatch.setattr(c, "targets", lambda: [("http://hub", {})])
    for do in ("followups", "suggest", "shuffle"):
        c.call("POST", "/tabs/x/blocks/b/query", {"do": do})
    assert waits == [60, 60, 15]
    store = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundStore.swift").read_text()
    assert '["suggest", "followups"].contains(req.body?["do"] as? String ?? "")' in store
    assert "timeout: writing ? 60 : nil" in store
