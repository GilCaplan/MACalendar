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
    day = reading.reading_day(datetime.datetime.now(), 6).isoformat()    # before 06:00 it is still yesterday's
    body = {**TAB, "blocks": [{**TAB["blocks"][0], "start": day}, TAB["blocks"][1]]}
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
    with pytest.raises(ValueError):
        _block(then=["../secret"])
    got = reading.today(pathlib.Path("/nonexistent"), _block(then=["Nowhere"]), 0)
    assert got["items"] == []


def _write(root, work, lines):
    for lang in ("en", "xx"):
        d = root / lang / "G"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{work}.md").write_text("".join(f"[{work} {ref}] {lang} {ref}\n" for ref in lines), encoding="utf-8")


def test_a_work_numbered_by_passage_alone_reads_one_passage_a_day(tmp_path):
    _write(tmp_path, "Flat", ["1", "2", "3"])
    b = _block(work="Flat")
    got = reading.today(tmp_path, b, 0, now=datetime.datetime(2030, 1, 2, 9))
    assert [(i["id"], i["data"]["en"]) for i in got["items"]] == [("2:1", "en 2")]
    assert got["heading"] == "2 of 3"


def test_begin_starts_mid_work_and_daf_numbering_names_amudim(tmp_path):
    _write(tmp_path, "Tractate", ["3:1", "4:1", "5:1", "6:1"])
    b = _block(work="Tractate", numbering="daf", begin="2b")
    day = lambda d: reading.today(tmp_path, b, 0, now=datetime.datetime(2030, 1, d, 9))  # noqa: E731
    assert day(1)["heading"] == "2b of 3" and day(1)["items"][0]["data"]["en"] == "en 4:1"
    assert day(2)["heading"] == "3a of 3"           # counts what the plan reads (2026-12-05)
    assert day(4)["finished"]
    assert reading.today(tmp_path, _block(work="Tractate", begin="5"), 0,
                         now=datetime.datetime(2030, 1, 1, 9))["items"][0]["data"]["en"] == "en 5:1"
    missing = reading.today(tmp_path, _block(work="Tractate", begin="9"), 0, now=datetime.datetime(2030, 1, 1, 9))
    assert missing["items"] == [] and "9 is not a chapter of Tractate" in missing["heading"]


def test_a_reading_that_moves_by_the_date_must_name_its_start():
    with pytest.raises(Exception, match="start date"):
        _block(start="")
    assert _block(start="", on_missed="wait").start == ""            # waits on marks: no date needed
    with pytest.raises(Exception, match="begin"):
        _block(begin="chapter two")


def test_the_parity_cases_cover_every_shape_and_build():
    """The phone's ReadingDay.swift is held to these on a Mac
    (scripts/reading_parity.py); here, that they still build and differ."""
    from scripts import reading_parity
    got, flat = reading_parity.cases()
    assert len(got) == len(reading_parity.BLOCKS) * len(reading_parity.NOWS)
    headings = {c["expect"]["heading"] for c in got}
    assert {"2a of 4", "Finished: all 3 read.", "9 is not a chapter of Code, Laws A."} <= headings
    assert any(h.startswith("Flat Book") for h in headings)


def test_a_missed_day_is_read_later_and_its_mark_shows_late(fresh_calendar, corpus, monkeypatch):
    """Gil, 2026-12-03: tap a past day in the marks to read that day's section,
    mark it, and see it in another shade: read, but late. Before the start it
    says when it starts."""
    from assistant.api.server import create_app
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: corpus / "texts")
    api = create_app().test_client()
    today = reading.reading_day(datetime.datetime.now(), 6)
    start = today - datetime.timedelta(days=1)
    body = {**TAB, "blocks": [{**TAB["blocks"][0], "start": start.isoformat()},
                              {**TAB["blocks"][1], "reads": "read"}]}
    assert api.put("/tabs/daily", json=body).status_code == 200
    got = api.post("/tabs/daily/blocks/read/query", json={"date": start.isoformat()}).get_json()
    assert [i["data"]["xx"] for i in got["items"]] == ["uno", "dos"] and got["on"] == start.isoformat()
    early = api.post("/tabs/daily/blocks/read/query",
                     json={"date": (start - datetime.timedelta(days=3)).isoformat()}).get_json()
    assert early["items"] == [] and early["heading"].startswith("Starts")
    api.post("/tabs/daily/rows", json={"data": {"day": start.isoformat()}})    # marked today: a day late
    api.post("/tabs/daily/rows", json={"data": {"day": today.isoformat()}})    # on its own day
    days = {d["date"]: d for d in api.get("/tabs/daily/view").get_json()["data"]["done"]["days"]}
    assert days[start.isoformat()]["late"] is True and days[today.isoformat()]["late"] is False
    marks = api.get("/tabs/daily/view").get_json()["data"]["done"]
    assert marks["reads"] == "read" and "amber" in marks["info"]
    assert api.post("/tabs/daily/blocks/read/query", json={"date": "soon"}).status_code == 400


def test_the_reading_plan_is_read_and_changed_from_the_screen(fresh_calendar, corpus, monkeypatch):
    """Gil, 2026-12-03: controls in the app for where I am and what comes next,
    above all when a new book is loaded and the old one dropped."""
    from assistant.api.server import create_app
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: corpus / "texts")
    root = corpus / "texts"
    for lang, word in (("en", "next"), ("xx", "siguiente")):
        (root / lang / "Group" / "Next Book.md").write_text(f"[Next Book 1:1] {word}\n", encoding="utf-8")
    api = create_app().test_client()
    assert api.put("/tabs/daily", json=TAB).status_code == 200
    plan = api.get("/tabs/daily/reading/read").get_json()
    assert [w["name"] for w in plan["works"]] == ["Sample Book"] and plan["chapters"] == ["1", "2"]
    r = api.post("/tabs/daily/reading/read", json={"works": ["Next Book", "Sample Book"], "begin": "1",
                                                   "start": "2030-02-01"})
    assert r.status_code == 200
    plan = api.get("/tabs/daily/reading/read").get_json()
    assert [w["name"] for w in plan["works"]] == ["Next Book", "Sample Book"]
    assert (plan["begin"], plan["start"]) == ("1", "2030-02-01")
    assert api.post("/tabs/daily/reading/read", json={"works": ["../x"]}).status_code == 400
    assert api.post("/tabs/daily/reading/read", json={"works": []}).status_code == 400
    assert api.get("/tabs/daily/reading/nope").status_code == 404
