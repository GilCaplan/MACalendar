"""Ask answers in the language asked, and leaves names alone (T27; Gil,
2026-12-21: "keep events and that kind of stuff as is and only translate
around it just make sure placement is correct"). The model answers in English;
names, days and times are taken out by code and the words around them are put
into Hebrew. A translation that loses or changes one is never shown: the
English is. The model is faked."""
from __future__ import annotations

import re

import pytest

from assistant.features.ask import chat, tongue
from tests.unit.test_ask import NOW, Cfg, _ask_at, _model, _tool, db, st  # noqa: F401

TUESDAY = {"from": "2031-03-04", "to": "2031-03-04"}


def _hebrew_words(marked: str) -> str:
    """A translator that does it right: every English word becomes a Hebrew one, marks and numbers kept."""
    return re.sub(r"[A-Za-z]+", "\u05de\u05d9\u05dc\u05d4", marked)


def _with_translator(*replies, translate=_hebrew_words):
    """The answering replies in turn; a call that asks for Hebrew is answered by `translate`."""
    call, sent = _model(*replies)

    def both(cfg, payload):
        if payload["messages"][0]["content"] == tongue.ASK_HEBREW:
            sent.append(payload)
            return {"content": translate(payload["messages"][-1]["content"])}
        return call(cfg, payload)
    return both, sent


# ---------------------------------------------------------------- lock and unlock
def test_names_days_and_times_are_taken_out_and_come_back_as_they_were():
    marked, kept = tongue.lock("Dentist on Tuesday, 4 March from 09:00 to 09:30, then Yoga.", ["Dentist", "Yoga"])
    assert marked == "[#1] on [#2] [#3], then [#4]."
    assert kept[0] == "\u2068Dentist\u2069" and kept[3] == "\u2068Yoga\u2069"          # held together inside Hebrew
    he, wrong = tongue.unlock("\u05d9\u05e9 [#1] [#2] [#3], \u05d5\u05d0\u05d6 [#4].", marked, kept)
    assert not wrong and he.startswith("\u200f") and "Dentist" in he and "09:00\u201309:30" in he


@pytest.mark.parametrize("said, wrong", [
    ("\u05d9\u05e9 [#2] [#1] [#3], \u05d5\u05d0\u05d6 [#4].", "not in its place"),       # two swapped
    ("\u05d9\u05e9 [#1] [#2], \u05d5\u05d0\u05d6 [#4].", "not in its place"),             # one lost
    ("\u05d9\u05e9 [#1] [#2] [#3] 5, \u05d5\u05d0\u05d6 [#4].", "number changed"),          # a number made up
    ("\u05d9\u05e9 [#1] [#2] [#3], then [#4].", "another language"),                   # a word left in English
])
def test_a_translation_that_moved_or_changed_anything_is_refused(said, wrong):
    marked, kept = tongue.lock("Dentist on Tuesday, 4 March from 09:00 to 09:30, then Yoga.", ["Dentist", "Yoga"])
    he, why = tongue.unlock(said, marked, kept)
    assert he == "" and wrong in why


# ---------------------------------------------------------------- the whole way
def test_a_hebrew_question_is_answered_in_hebrew_around_the_names(st, db):  # noqa: F811
    call, sent = _with_translator(_tool("events", **TUESDAY), {"content": "You have Dentist from 09:00 to 09:30."})
    _cid, a = _ask_at(st, db, "\u05de\u05d4 \u05d9\u05e9 \u05d1\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9?", call)
    assert a["status"] == "done" and a["text"].startswith("\u200f")
    assert "\u2068Dentist\u2069" in a["text"] and "09:00\u201309:30" in a["text"]   # the name as stored, never translated
    assert a["english"].startswith("You have Dentist")
    asked = sent[-1]["messages"][-1]["content"]
    assert "Dentist" not in asked and "[#1]" in asked                                  # the model never saw the name
    assert any(s["say"] == "Putting it into Hebrew" for s in a["trace"])


def test_the_model_is_given_back_the_english_it_wrote(st, db):  # noqa: F811
    call, sent = _with_translator(_tool("events", **TUESDAY), {"content": "You have Dentist."}, {"content": "Nothing else."})
    cid, _a = _ask_at(st, db, "\u05de\u05d4 \u05d9\u05e9 \u05d1\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9?", call)
    given = [m["content"] for m in chat._history(st, cid) if m["role"] == "assistant"]
    assert given == ["You have Dentist."]


def test_a_translation_that_never_comes_out_right_leaves_the_english(st, db):  # noqa: F811
    call, sent = _with_translator(_tool("events", **TUESDAY), {"content": "You have Dentist from 09:00 to 09:30."},
                                  translate=lambda marked: "\u05d9\u05e9 \u05e8\u05d5\u05e4\u05d0 \u05e9\u05d9\u05e0\u05d9\u05d9\u05dd")
    _cid, a = _ask_at(st, db, "\u05de\u05d4 \u05d9\u05e9 \u05d1\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9?", call)
    assert a["text"] == "You have Dentist from 09:00 to 09:30." and a["english"] == ""
    assert len([p for p in sent if p["messages"][0]["content"] == tongue.ASK_HEBREW]) == chat.INTO_TRIES
    assert "Wrong:" in sent[-1]["messages"][-1]["content"]                             # the second try is told what was wrong
    assert any("stays in English" in m for s in a["trace"] for m in s.get("more") or [])


def test_answers_in_english_or_hebrew_whatever_the_question(st, db):  # noqa: F811
    st.set_settings({"tongue": "english"})
    call, sent = _with_translator({"content": "Pottery on Monday."})
    _cid, a = _ask_at(st, db, "\u05de\u05d4 \u05d9\u05e9 \u05d4\u05d9\u05d5\u05dd?", call)
    assert a["text"] == "Pottery on Monday." and not any(p["messages"][0]["content"] == tongue.ASK_HEBREW for p in sent)
    st.set_settings({"tongue": "hebrew"})
    call, sent = _with_translator({"content": "Pottery on Monday."})
    _cid, a = _ask_at(st, db, "what's on today?", call)
    assert a["text"].startswith("\u200f") and a["english"] == "Pottery on Monday."
    assert "Answer in English" in sent[0]["messages"][-1]["content"]


def test_answers_in_is_one_of_three():
    assert chat.checked_settings({"tongue": "hebrew"}) == {"tongue": "hebrew"}
    with pytest.raises(ValueError, match="tongue is one of"):
        chat.checked_settings({"tongue": "klingon"})
