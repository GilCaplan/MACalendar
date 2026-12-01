"""The code atlas as a playground source (T16's machinery): tracked files
only, each on every dimension once, summed by fixed queries; a description
and the screen only NAME a dimension. Invented tabs, an invented repository in
tmp_path, the Flask test client."""
from __future__ import annotations

import subprocess

import pytest

from assistant.playground import atlas
from assistant.playground.client import TabClient, request_for
from assistant.playground.spec import TabSpec

TAB = {"name": "sizes", "label": "Sizes", "blocks": [
    {"type": "query_table", "id": "q", "source": "code_files", "group_by": "platform",
     "picks": ["layer", "language"]}]}


@pytest.fixture
def repo(tmp_path):
    files = {"assistant/features/timer/routes.py": "a\nb\n", "assistant/calendar_ui/timer_view.py": "x\n" * 5,
             "MACalendar-iOS/MACalendar-iOS/Features/Timer/TimerView.swift": "s\n" * 7,
             "tests/unit/test_x.py": "t\n", "notes.md": "n\n" * 3, "secret.txt": "never\n"}
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    (tmp_path / ".gitignore").write_text("secret.txt\n")
    git = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    git("add", ".")
    git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "x")
    return tmp_path


def test_every_tracked_file_is_in_exactly_one_group_of_each_dimension(repo):
    totals = set()
    for dim in atlas.DIMENSIONS:
        got = atlas.query(dim, root=repo)
        totals.add((sum(g["count"] for g in got["groups"]), sum(g["sum"] for g in got["groups"])))
    assert totals == {(6, 2 + 5 + 7 + 1 + 3)}           # .gitignore counted, the ignored file never
    plat = {g["key"]: g["sum"] for g in atlas.query("platform", root=repo)["groups"]}
    assert plat == {"desktop": 5, "iPhone": 7, "shared": 6}
    feat = {g["key"]: g["count"] for g in atlas.query("feature", {"layer": "interface"}, root=repo)["groups"]}
    assert feat == {"timer": 2}


def test_only_named_dimensions_reach_the_query(repo):
    with pytest.raises(ValueError, match="group by one of") as e:
        atlas.query("path; DROP TABLE files", root=repo)
    assert "DROP" not in str(e.value)
    with pytest.raises(ValueError, match="pick only on"):
        atlas.query("layer", {"lines > 0 OR 1": "1"}, root=repo)
    got = atlas.query("layer", {"platform": "x' OR '1'='1"}, root=repo)
    assert got["groups"] == []                            # a value is a ? parameter, never SQL


def test_a_query_table_names_only_its_sources_dimensions():
    with pytest.raises(ValueError, match="groups and picks by"):
        TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], "group_by": "path"}]})
    with pytest.raises(ValueError, match="needs an id"):
        TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], "id": ""}]})
    assert TabSpec.model_validate(TAB).blocks[0].measure == "lines"
    assert request_for("sizes", "block.query", {"group_by": "layer", "where": {"platform": "iPhone"}}, "q") == (
        "POST", "/tabs/sizes/blocks/q/query", {"group_by": "layer", "where": {"platform": "iPhone"}})


def test_the_screen_re_reads_with_its_picks_through_the_tab(fresh_calendar, repo, monkeypatch):
    from assistant.api.server import create_app
    monkeypatch.setattr(atlas, "ROOT", repo)
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    api.put("/tabs/sizes", json=TAB)
    data = tabs.view("sizes")["data"]["q"]
    assert set(data["options"]) == {"layer", "language"} and data["group_by"] == "platform"
    got = tabs.act("sizes", "block.query", {"group_by": "language", "where": {"layer": "interface"}}, "q")
    assert {g["key"]: g["sum"] for g in got["groups"]} == {"Python": 5, "Swift": 7}
    # a pick the block does not offer is dropped; a group-by it does not know is refused
    got = tabs.act("sizes", "block.query", {"group_by": "layer", "where": {"feature": "timer"}}, "q")
    assert got["where"] == {}
    r = api.post("/tabs/sizes/blocks/q/query", json={"group_by": "path"})
    assert r.status_code == 400 and "path" not in r.get_json()["error"]
