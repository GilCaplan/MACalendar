"""The texts folder a book at a time: search by name, send one work in one
language. An invented library in tmp_path; nothing real is read or named."""
from __future__ import annotations

import json

import pytest

from assistant.playground import reading


@pytest.fixture
def api(fresh_calendar, tmp_path, monkeypatch):
    root = tmp_path / "texts"
    for lang in ("en", "xx"):
        d = root / lang / "Law" / "Code" / "Part One"
        d.mkdir(parents=True)
        (d / "Code, Sample Laws.md").write_text("[Code, Sample Laws 1:1] text\n", encoding="utf-8")
    note = root / "xx" / "Law" / "Commentary"
    note.mkdir(parents=True)
    (note / "Notes on Code, Sample Laws.md").write_text("[Notes 1:1] n\n", encoding="utf-8")
    (tmp_path / "Secret.md").write_text("outside the folder\n")
    (root / "titles.json").write_text(json.dumps({
        "works": {"Code, Sample Laws": "קוד, הִלְכוֹת דוגמה"},
        "folders": {"Law": "דין", "Code": "קוד", "Part One": "חלק א"}}), encoding="utf-8")
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: root)
    from assistant.api.server import create_app
    return create_app().test_client()


def test_search_finds_by_name_and_folder_the_work_before_its_commentary(api):
    got = api.get("/library?q=sample code").get_json()
    assert got["folder"] is True
    assert [w["name"] for w in got["works"]] == ["Code, Sample Laws", "Notes on Code, Sample Laws"]
    assert got["works"][0]["languages"] == ["en", "xx"] and got["works"][0]["where"] == "Law / Code / Part One"
    assert got["works"][1]["languages"] == ["xx"]
    assert [w["name"] for w in api.get("/library?q=part one").get_json()["works"]] == ["Code, Sample Laws"]


def test_a_work_is_sent_by_name_and_never_by_path(api):
    r = api.get("/library/en/Code, Sample Laws")
    assert r.status_code == 200 and r.get_data(as_text=True) == "[Code, Sample Laws 1:1] text\n"
    assert api.get("/library/en/Secret").status_code == 404
    assert api.get("/library/en/../../Secret").status_code == 404
    assert api.get("/library/EN/Code, Sample Laws").status_code == 404


def test_no_folder_set_lists_nothing_and_says_so(api, monkeypatch):
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: None)
    assert api.get("/library?q=x").get_json() == {"works": [], "folder": False}
    assert api.get("/library/en/Code, Sample Laws").status_code == 404


def test_a_hebrew_search_finds_the_work_and_every_answer_names_it_in_hebrew(api):
    got = api.get("/library?q=הלכות").get_json()["works"]            # pointed in the title, not in the query
    assert [w["name"] for w in got] == ["Code, Sample Laws"] and got[0]["he"] == "קוד, הִלְכוֹת דוגמה"
    assert [w["name"] for w in api.get("/library?q=חלק").get_json()["works"]] == ["Code, Sample Laws"]


def test_browse_walks_the_folders_by_name_with_hebrew_and_counts(api):
    top = api.get("/library/browse").get_json()
    assert top["folders"] == [{"name": "Law", "he": "דין", "works": 2}] and top["works"] == []
    part = api.get("/library/browse?path=Law/Code/Part One").get_json()
    assert part["he_path"] == "דין / קוד / חלק א"
    assert [(w["name"], w["he"], w["languages"]) for w in part["works"]] == [
        ("Code, Sample Laws", "קוד, הִלְכוֹת דוגמה", ["en", "xx"])]
    assert api.get("/library/browse?path=../..").status_code == 404
    assert api.get("/library/browse?path=Law/Nowhere").status_code == 404
