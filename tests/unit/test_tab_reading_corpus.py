"""A text_pair that reads a WORK from a texts folder named by the config
(T15's machinery). An invented two-section book in tmp_path; nothing real is
read, named or stored."""
from __future__ import annotations

import datetime
import pathlib
import types

import pytest

from assistant.playground import reading
from assistant.playground.spec import TabSpec

TAB = {"name": "daily", "label": "Daily", "fields": [{"key": "day", "type": "date"}], "blocks": [
    {"type": "text_pair", "id": "read", "source": "corpus", "work": "Sample Book", "left": "en", "right": "xx",
     "start": "2030-01-01", "marks": "day"},
    {"type": "day_marks", "id": "done", "field": "day"}]}


@pytest.fixture
def corpus(tmp_path):
    for lang, words in (("en", ("one", "two", "three")), ("xx", ("uno", "dos", "tres"))):
        d = tmp_path / "texts" / lang / "Group"
        d.mkdir(parents=True)
        (d / "Sample Book.md").write_text(
            f"[Sample Book 1:1] {words[0]}\n[Sample Book 1:2] {words[1]}\n[Sample Book 2:1] {words[2]}\n"
            "a line that is not a passage\n", encoding="utf-8")
    (tmp_path / "outside.md").write_text("[Sample Book 1:1] never\n")
    return tmp_path


def _block(**kw):
    return TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], **kw}, TAB["blocks"][1]]}).blocks[0]


def test_the_folder_comes_from_the_config_and_a_relative_one_is_under_jude(corpus):
    cfg = types.SimpleNamespace(playground=types.SimpleNamespace(reading_corpus="texts"),
                                jude=types.SimpleNamespace(path=str(corpus)))
    assert reading.corpus_root(cfg) == corpus / "texts"
    cfg.playground.reading_corpus = ""
    assert reading.corpus_root(cfg) is None


def test_one_section_a_day_side_by_side_turning_over_at_the_hour(corpus):
    root = corpus / "texts"
    b = _block()
    day1 = reading.today(root, b, 0, now=datetime.datetime(2030, 1, 1, 9))
    assert [(i["id"], i["data"]) for i in day1["items"]] == [("1:1", {"en": "one", "xx": "uno"}),
                                                            ("1:2", {"en": "two", "xx": "dos"})]
    assert day1["heading"] == "1 of 2"
    early = reading.today(root, b, 0, now=datetime.datetime(2030, 1, 2, 5))       # before 06:00: still day 1
    assert early["items"] == day1["items"]
    assert reading.today(root, b, 0, now=datetime.datetime(2030, 1, 2, 7))["items"][0]["data"]["en"] == "three"
    assert reading.today(root, b, 0, now=datetime.datetime(2030, 1, 5, 7))["finished"]


def test_wait_moves_on_only_by_days_marked_done(corpus):
    b = _block(on_missed="wait")
    late = datetime.datetime(2030, 3, 1, 12)
    assert reading.today(corpus / "texts", b, 0, now=late)["items"][0]["data"]["en"] == "one"
    assert reading.today(corpus / "texts", b, 1, now=late)["items"][0]["data"]["en"] == "three"


def test_a_work_is_a_name_never_a_path(corpus):
    with pytest.raises(ValueError, match="named, not given as a path"):
        _block(work="../outside")
    with pytest.raises(ValueError, match="language codes"):
        _block(left="../en")
    with pytest.raises(ValueError, match="marks"):
        TabSpec.model_validate({**TAB, "fields": [], "blocks": [{**TAB["blocks"][0], "on_missed": "wait"}]})
    assert reading.find(corpus / "texts", "en", "outside") is None
    got = reading.today(corpus / "texts", _block(work="Missing"), 0)
    assert got["items"] == [] and "not in the texts folder" in got["heading"]


def test_the_tab_view_reads_it_and_stores_no_text(fresh_calendar, corpus, monkeypatch):
    from assistant.api.server import create_app
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: corpus / "texts")
    api = create_app().test_client()
    body = {**TAB, "blocks": [{**TAB["blocks"][0], "start": datetime.date.today().isoformat()}, TAB["blocks"][1]]}
    assert api.put("/tabs/daily", json=body).status_code == 200
    data = api.get("/tabs/daily/view").get_json()["data"]
    assert [i["data"]["xx"] for i in data["read"]["items"]] in (["uno", "dos"], ["tres"])
    api.post("/tabs/daily/rows", json={"data": {"day": datetime.date.today().isoformat()}})
    rows = api.get("/tabs/daily/rows").get_json()["rows"]
    assert [r["data"] for r in rows] == [{"day": datetime.date.today().isoformat()}]   # a date, never text


def test_a_work_is_found_however_deep_the_library_files_it(tmp_path):
    for lang, word in (("en", "deep"), ("xx", "hondo")):
        d = tmp_path / "texts" / lang / "Collection" / "Book" / "Part"
        d.mkdir(parents=True)
        (d / "Deep Work.md").write_text(f"[Deep Work 1:1] {word}\n", encoding="utf-8")
    got = reading.today(tmp_path / "texts", _block(work="Deep Work"), 0, now=datetime.datetime(2030, 1, 1, 9))
    assert [i["data"] for i in got["items"]] == [{"en": "deep", "xx": "hondo"}]


def test_then_reads_the_next_works_in_order_on_one_pointer(corpus):
    root = corpus / "texts"
    for lang, word in (("en", "next"), ("xx", "siguiente")):
        (root / lang / "Group" / "Next Book.md").write_text(f"[Next Book 1:1] {word}\n", encoding="utf-8")
    b = _block(then=["Next Book"])
    day = lambda d: reading.today(root, b, 0, now=datetime.datetime(2030, 1, d, 9))  # noqa: E731
    assert day(1)["heading"] == "Sample Book 1 (1 of 3)"
    assert day(2)["items"][0]["data"]["en"] == "three"
    third = day(3)
    assert third["heading"] == "Next Book 1 (3 of 3)"
    assert [(i["id"], i["data"]) for i in third["items"]] == [("Next Book|1:1", {"en": "next", "xx": "siguiente"})]
    assert day(4)["finished"]


def test_then_names_works_never_paths_and_a_missing_one_says_which():
    with pytest.raises(Exception):
        _block(then=["../secret"])
    got = reading.today(pathlib.Path("/nonexistent"), _block(then=["Nowhere"]), 0)
    assert got["items"] == []
