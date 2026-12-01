"""A to-do's SECOND tag (DEVQA Q100, Gil 2026-11-30).

"Allow secondary tag if the probability without looking at the primary tag is
high enough (can finetune this threshold) and default on." The first tag is
decided as before (rules, then the model); a second is added only when
another tag's OWN one-vs-rest score reaches `todo.second_tag_threshold`.
A stand-in model with fixed scores; the live palette is the scratch store's.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from assistant.config import LabelsConfig, TodoConfig
from assistant.engine.label import model as lm


class _Model:
    def __init__(self, scores, tags=None):
        self._scores, self._tags = scores, tags

    def class_scores(self, text, base_url=None):
        return dict(self._scores)

    def predict_tags(self, text, base_url=None):
        return (self._tags, 0.9) if self._tags else None


def _cfg(**todo):
    """Switched ON (the default is off until 72d): these test the rule itself."""
    return SimpleNamespace(labels=LabelsConfig(model_task=True),
                           todo=TodoConfig(**{"second_tag": True, **todo}))


@pytest.fixture(autouse=True)
def _palette(monkeypatch):
    monkeypatch.setattr(lm, "_live_tags", lambda names: [n for n in names
                                                         if n in ("Errands", "Work", "Groceries")])
    monkeypatch.setattr(lm, "_use_configured_ollama", lambda cfg: None)


def test_a_likely_second_tag_is_added_by_its_own_score(monkeypatch):
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model({"Errands": 0.4, "Work": 0.72}))
    tags, who = lm.tags_for("printer ink for the office", ["Errands"], _cfg())
    assert tags == ["Errands", "Work"] and who == "rule"


def test_below_the_threshold_there_is_no_second(monkeypatch):
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model({"Errands": 0.9, "Work": 0.55}))
    assert lm.tags_for("x", ["Errands"], _cfg())[0] == ["Errands"]


def test_the_threshold_is_the_users(monkeypatch):
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model({"Errands": 0.9, "Work": 0.55}))
    assert lm.tags_for("x", ["Errands"], _cfg(second_tag_threshold=0.5))[0] == ["Errands", "Work"]


def test_switched_off_only_the_first(monkeypatch):
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model({"Errands": 0.9, "Work": 0.95}))
    assert lm.tags_for("x", ["Errands"], _cfg(second_tag=False))[0] == ["Errands"]


def test_the_second_is_never_the_first_and_never_a_deleted_tag(monkeypatch):
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model({"Errands": 0.99, "Travel": 0.98, "Work": 0.3}))
    assert lm.tags_for("x", ["Errands"], _cfg())[0] == ["Errands"]   # Travel is not in the palette


def test_the_model_answering_first_still_gets_at_most_two(monkeypatch):
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model(
        {"Groceries": 0.9, "Errands": 0.8, "Work": 0.7}, tags=["Groceries", "Errands", "Work"]))
    tags, who = lm.tags_for("x", [], _cfg())
    assert tags == ["Groceries", "Errands"] and who == "model"


def test_no_first_tag_no_second(monkeypatch):
    """The model abstained and the rules said nothing: no tag at all, never a
    lone 'second'."""
    monkeypatch.setattr(lm, "_cached", lambda kind: _Model({"Work": 0.99}, tags=None))
    assert lm.tags_for("x", [], _cfg())[0] == []


def test_the_default_is_on_at_0_6_and_bounded():
    t = TodoConfig()
    assert t.second_tag is False and t.second_tag_threshold == 0.6   # off until 72d proves out
    with pytest.raises(ValueError):
        TodoConfig(second_tag_threshold=1.5)


def test_a_model_that_cannot_score_never_costs_the_first_tag(monkeypatch):
    class _Broken(_Model):
        def class_scores(self, text, base_url=None):
            raise RuntimeError("no vector")
    monkeypatch.setattr(lm, "_cached", lambda kind: _Broken({}, tags=["Errands"]))
    assert lm.tags_for("x", [], _cfg())[0] == ["Errands"]
