"""Three more generic blocks (T9, DECISION.md "Public machinery, private
tabs"): two texts side by side moving one section a day, a done mark per day
with its streak, and records grouped with a count, a sum and a bar. Each names
only fields of its own tab; the server resolves what it shows. Invented tabs."""
from __future__ import annotations

import datetime

import pytest
from pydantic import ValidationError

from assistant.playground.spec import TabSpec

TODAY = datetime.date.today()
PHRASES = {"name": "phrasebook", "label": "Phrasebook",
           "fields": [{"key": "here", "type": "text"}, {"key": "there", "type": "text"},
                      {"key": "on", "type": "date"}],
           "blocks": [{"type": "text_pair", "id": "pair", "left": "here", "right": "there", "per_day": 2,
                       "start": (TODAY - datetime.timedelta(days=1)).isoformat()}]}
WALKS = {"name": "walks", "label": "Walks", "fields": [{"key": "on", "type": "date"}],
         "blocks": [{"type": "day_marks", "id": "marks", "field": "on", "days": 14, "label": "Walked"}]}
SPENDING = {"name": "spending", "label": "Spending",
            "fields": [{"key": "kind", "type": "choice", "choices": ["food", "fuel"]},
                       {"key": "amount", "type": "number"}],
            "blocks": [{"type": "table", "id": "by_kind", "group_by": "kind", "sum": "amount"}]}


@pytest.fixture
def client(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.mark.parametrize("tab, change, why", [
    (PHRASES, {"left": "on"}, "left names a text field"),
    (PHRASES, {"right": "missing"}, "right names a text field"),
    (PHRASES, {"start": "soon"}, "YYYY-MM-DD"),
    (WALKS, {"field": "nope"}, "day_marks names a date field"),
    (SPENDING, {"sum": "kind"}, "sum names a number field"),
    (SPENDING, {"group_by": "amount"}, "group_by names"),
])
def test_each_block_names_only_fields_of_the_right_type(tab, change, why):
    bad = {**tab, "blocks": [{**tab["blocks"][0], **change}]}
    with pytest.raises(ValidationError, match=why):
        TabSpec.model_validate(bad)


def _day(n: int) -> str:
    return (TODAY - datetime.timedelta(days=n)).isoformat()


def test_the_pair_moves_one_section_a_day(client):
    client.put("/tabs/phrasebook", json=PHRASES)
    for i in range(5):
        client.post("/tabs/phrasebook/rows", json={"data": {"here": f"line {i}", "there": f"ligne {i}"}})
    got = client.get("/tabs/phrasebook/view").get_json()["data"]["pair"]
    assert got["index"] == 2 and got["total"] == 5 and not got["finished"]   # day two, two a day
    assert [r["data"]["here"] for r in got["items"]] == ["line 2", "line 3"]


def test_marks_show_each_day_and_the_streak_and_toggle_through_rows(client):
    client.put("/tabs/walks", json=WALKS)
    for n in (1, 2, 4):
        client.post("/tabs/walks/rows", json={"data": {"on": _day(n)}})
    got = client.get("/tabs/walks/view").get_json()["data"]["marks"]
    assert len(got["days"]) == 14 and got["days"][-1]["date"] == TODAY.isoformat()
    assert got["streak"] == 2                                   # today not yet done keeps the run
    assert [d["date"] for d in got["days"] if d["done"]] == [_day(4), _day(2), _day(1)]
    client.post("/tabs/walks/rows", json={"data": {"on": TODAY.isoformat()}})
    assert client.get("/tabs/walks/view").get_json()["data"]["marks"]["streak"] == 3


def test_the_table_groups_counts_and_sums(client):
    client.put("/tabs/spending", json=SPENDING)
    for kind, amount in (("food", 12), ("fuel", 40), ("food", 8.5), (None, 3)):
        client.post("/tabs/spending/rows", json={"data": {"kind": kind, "amount": amount}})
    got = client.get("/tabs/spending/view").get_json()["data"]["by_kind"]["groups"]
    assert [(g["key"], g["count"], g["sum"]) for g in got] == [("", 1, 3), ("food", 2, 20.5), ("fuel", 1, 40)]
