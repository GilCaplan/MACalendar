"""Ask answers in the language asked, and leaves names alone (T27; Gil,
2026-12-21: "keep events and that kind of stuff as is and only translate
around it just make sure placement is correct"). The model answers in English;
names, days and times are taken out by code and the words around them are put
into Hebrew. A translation that loses or changes one is never shown: the
English is. The model is faked."""
from __future__ import annotations

import re

import pytest

from assistant.features.ask import chat, facts, tongue
from assistant.features.ask import settings as ask_settings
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
    ("\u05d9\u05e9 [#4] [#2] [#3], \u05d5\u05d0\u05d6 [#1].", "not in its place"),       # two names swapped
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
    given = [m["content"] for m in facts.history(st, cid) if m["role"] == "assistant"]
    assert given == ["You have Dentist."]


def test_a_translation_that_never_comes_out_right_leaves_the_english(st, db):  # noqa: F811
    call, sent = _with_translator(_tool("events", **TUESDAY), {"content": "You have Dentist from 09:00 to 09:30."},
                                  translate=lambda marked: "\u05d9\u05e9 \u05e8\u05d5\u05e4\u05d0 \u05e9\u05d9\u05e0\u05d9\u05d9\u05dd")
    _cid, a = _ask_at(st, db, "\u05de\u05d4 \u05d9\u05e9 \u05d1\u05d9\u05d5\u05dd \u05e9\u05dc\u05d9\u05e9\u05d9?", call)
    assert a["text"] == "You have Dentist from 09:00 to 09:30." and a["english"] == ""
    assert len([p for p in sent if p["messages"][0]["content"] == tongue.ASK_HEBREW]) == tongue.INTO_TRIES
    again = sent[-1]["messages"]
    assert len(again) == 2 and "Copy every [#n] mark" in again[-1]["content"]          # afresh, told what was wrong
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
    assert ask_settings.checked_settings({"tongue": "hebrew"}) == {"tongue": "hebrew"}
    with pytest.raises(ValueError, match="tongue is one of"):
        ask_settings.checked_settings({"tongue": "klingon"})


def test_a_question_that_asks_for_hebrew_takes_the_same_way(st, db):  # noqa: F811
    call, sent = _with_translator({"content": "Pottery on Monday."})
    _cid, a = _ask_at(st, db, "what's on today? answer in Hebrew", call)
    assert a["text"].startswith("\u200f") and a["english"] == "Pottery on Monday."
    st.set_settings({"tongue": "english"})                                            # English set wins
    assert tongue.target(ask_settings.settings(st), "what's on today? answer in Hebrew") is None


def test_numbers_are_kept_whole_and_a_plain_sentence_is_not_told_about_marks():
    marked, kept = tongue.lock("You had a 3-hour session and 2 to-dos.", [])
    assert marked == "You had a [#1]-hour session and [#2] to-dos." and kept == ["\u20683\u2069", "\u20682\u2069"]
    call, sent = _model({"content": "\u05e0\u05e4\u05d2\u05e9\u05ea\u05dd."})
    assert tongue.translated(Cfg, "small", call, "See you soon.", [], "Hebrew", "hebrew") == "\u200f\u05e0\u05e4\u05d2\u05e9\u05ea\u05dd."
    assert sent[0]["messages"][0]["content"] == tongue.ASK_HEBREW_PLAIN


def test_every_answer_is_told_to_keep_names_in_their_own_language():
    assert "Never translate a name." in chat.system_prompt(ask_settings.DEFAULTS, NOW)


# ---------------------------------------------------------------- other languages
@pytest.mark.parametrize("asked, english", [
    ("hello", True), ("todos?", True), ("free friday?", True), ("What do I have tomorrow? Answer in Spanish.", True),
    ("Was habe ich morgen?", False), ("Qu'est-ce que j'ai demain ?", False), ("\u00bfQu\u00e9 tengo ma\u00f1ana?", False),
    ("\u0427\u0442\u043e \u0443 \u043c\u0435\u043d\u044f \u0437\u0430\u0432\u0442\u0440\u0430?", False),
])
def test_what_counts_as_english(asked, english):
    assert tongue.is_english(asked) is english


def test_a_german_question_gets_german_around_the_name_as_stored(st, db):  # noqa: F811
    def german(marked):
        return re.sub(r"[A-Za-z]+", "wort", marked)
    call, sent = _with_translator(_tool("events", **TUESDAY), {"content": "You have Dentist from 09:00 to 09:30."},
                                  translate=german)

    def both(cfg, payload):                                # the German translator is asked in its own words
        if payload["messages"][0]["content"].startswith("Translate to everyday German"):
            sent.append(payload)
            return {"content": german(payload["messages"][-1]["content"])}
        return call(cfg, payload)
    _cid, a = _ask_at(st, db, "Was habe ich morgen?", both)
    asked = sent[-1]["messages"]
    assert 'everyday German' in asked[0]["content"] and "Dentist" not in asked[-1]["content"]
    assert "\u2068Dentist\u2069" in a["text"] and not a["text"].startswith("\u200f")   # left to right, the name kept
    assert a["english"] == "You have Dentist from 09:00 to 09:30."


def test_a_name_read_only_in_the_glance_is_kept_as_stored(st, db):  # noqa: F811
    """T27 lab, 2026-12-22: answered from the days in front of it, with no look-up,
    the German answer had their Pottery and Water the ferns put into German:
    only looked-up names were kept. Every name it was shown is kept now."""
    def german(marked):
        return re.sub(r"[A-Za-z]+", "wort", marked)
    call, sent = _with_translator({"content": "Today you have Pottery, and Water the ferns is still open."}, translate=german)

    def both(cfg, payload):
        if payload["messages"][0]["content"].startswith("Translate to everyday German"):
            sent.append(payload)
            return {"content": german(payload["messages"][-1]["content"])}
        return call(cfg, payload)
    _cid, a = _ask_at(st, db, "Was habe ich heute?", both)
    marked = sent[-1]["messages"][-1]["content"]
    assert "Pottery" not in marked and "ferns" not in marked
    assert "\u2068Pottery\u2069" in a["text"] and "\u2068Water the ferns\u2069" in a["text"]


def test_a_cyrillic_translation_with_latin_words_left_in_is_refused():
    marked, kept = tongue.lock("You have Dentist at 09:00.", ["Dentist"], days=False)
    assert tongue.unlock("\u0423 \u0432\u0430\u0441 [#1] \u0432 [#2].", marked, kept, "cyrillic")[0]
    assert tongue.unlock("\u0423 \u0432\u0430\u0441 [#1] at [#2].", marked, kept, "cyrillic")[1] == "a word was left in another language"


def test_things_of_different_kinds_may_change_places_as_the_language_orders_them():
    """T27 bench, 2026-12-22: "a [2]-hour [Yoga] event" is "an event [Yoga] of [2]
    hours" in Hebrew; the English order was required, and right translations
    were thrown away. Two names, or two times, still may not swap."""
    marked, kept = tongue.lock("You have a 2-hour Yoga event, then Dentist.", ["Yoga", "Dentist"])
    assert marked == "You have a [#1]-hour [#2] event, then [#3]."
    he, wrong = tongue.unlock("\u05d9\u05e9 \u05dc\u05da \u05d0\u05d9\u05e8\u05d5\u05e2 [#2] \u05e9\u05dc [#1] \u05e9\u05e2\u05d5\u05ea, \u05d5\u05d0\u05d6 [#3].", marked, kept)
    assert not wrong and he.index("Yoga") < he.index("2") < he.index("Dentist")
    _he, wrong = tongue.unlock("\u05d9\u05e9 \u05dc\u05da \u05d0\u05d9\u05e8\u05d5\u05e2 [#3] \u05e9\u05dc [#1] \u05e9\u05e2\u05d5\u05ea, \u05d5\u05d0\u05d6 [#2].", marked, kept)
    assert "not in its place" in wrong


@pytest.mark.parametrize("asked, named", [
    ("Was habe ich am Dienstag?", "German"), ("¿Qué tengo el martes?", "Spanish"),
    ("Qu'est-ce que j'ai mardi ?", "French"), ("Что у меня во вторник?", "Russian"),
    ("ماذا لدي يوم الثلاثاء؟", "Arabic"), ("Cosa ho domani?", "Italian"), ("O que tenho hoje?", "Portuguese"),
    ("¿Hay alguna fiesta judía en el próximo mes?", "Spanish"), ("que deberia hacer primero hoy", "Spanish"),
    ("Y a-t-il une fete le mois prochain", "French"), ("c'è una festa il mese prossimo", "Italian"),
    ("Quando estou livre na próxima semana?", "Portuguese"), ("Is er volgende week een feestdag", "Dutch"),
    ("Welche Aufgaben sind überfällig?", "German"), ("Yarın ne var?", "Turkish"),
])
def test_the_language_is_named_not_shown_the_question(asked, named):
    """Given the question to say which language, the translator translated the
    question in place of the answer ("What do I have on Tuesday?", T27 bench)."""
    assert tongue.language_of(asked) == named
    assert tongue.target({"tongue": "same"}, asked)[0] in (named, "Hebrew")


@pytest.mark.parametrize("picked, named, script", [
    ("spanish", "Spanish", "latin"), ("german", "German", "latin"), ("french", "French", "latin"),
    ("russian", "Russian", "cyrillic"), ("arabic", "Arabic", "arabic")])
def test_the_measured_languages_can_be_picked_whatever_the_question_is_in(picked, named, script):
    """Offered once measured: 291-299 of 300 answers each came out translated with every
    name, time and number in place (T27 bench, 2026-12-22). English and Hebrew were all."""
    assert ask_settings.TONGUES[picked] == named
    assert tongue.target({"tongue": picked}, "what do I have tomorrow?") == (named, script)
    assert ask_settings.checked_settings({"tongue": picked}) == {"tongue": picked}


def test_the_phone_lists_the_languages_in_the_hubs_order():
    from tests.unit._ios_sources import ios_source
    assert 'opts["tongue_order"]' in ios_source("PlaygroundChat.swift")
    from assistant.features.ask import view
    got = view._options({"tabs": {}}, [])
    assert got["tongue_order"][:3] == ["same", "english", "hebrew"] and set(got["tongue_order"]) == set(got["tongues"])


def test_each_language_is_translated_by_its_best_model_when_it_can_be(monkeypatch):
    """Gil, 2026-12-22: "whatever model is best per translation configuration".
    The answering model writes the English; the language's best translates it,
    when installed with room on a card, else the answering model does."""
    monkeypatch.setattr(tongue, "INTO_BEST", {"hebrew": ("best:1", "next:2")})
    free = lambda m: ""                                                    # noqa: E731
    full = lambda m: "no room" if m == "best:1" else ""                     # noqa: E731
    assert tongue.into_model(None, "Hebrew", "answering:1", ["best:1", "next:2"], free) == "best:1"
    assert tongue.into_model(None, "Hebrew", "answering:1", ["best:1", "next:2"], full) == "next:2"
    assert tongue.into_model(None, "Hebrew", "answering:1", [], free) == "answering:1"
    assert tongue.into_model(None, "Hebrew", "next:2", ["best:1", "next:2"], full) == "next:2"
    assert tongue.into_model(None, "German", "answering:1", ["best:1"], free) == "answering:1"


def test_a_model_chosen_by_hand_translates_too(monkeypatch):
    monkeypatch.setattr(tongue, "INTO_BEST", {"hebrew": ("best:1",)})
    used = []
    monkeypatch.setattr(tongue, "translated", lambda cfg, by, *a: used.append(by) or "")
    for setting, want in (("auto", "best:1"), ("mine:1", "mine:1")):
        into = tongue.into(None, {"tongue": "hebrew", "model": setting}, "what is on today?", "mine:1", None,
                          have=["best:1"], blocked=lambda m: "")
        into("text", [])
        assert used[-1] == want


def test_old_chats_go_to_recently_deleted_unless_pinned_or_filed(tmp_path, monkeypatch):
    """Gil, 2026-12-22: "every week we clean up all the chats ... configurable for
    the user in the settings of the tab". Keep chats: a chat quiet that long goes
    to Recently deleted (30 days to bring it back); pinned or filed chats stay."""
    import datetime as dt

    from assistant.features.ask import view
    from assistant.features.ask.store import Store
    keep_st = Store(str(tmp_path / "ask.db"))
    old = (dt.datetime.now() - dt.timedelta(days=9)).isoformat(timespec="seconds")
    ids = {name: keep_st.new_chat(name) for name in ("quiet", "pinned", "filed", "fresh", "busy")}
    with keep_st._conn() as c:
        for name in ("quiet", "pinned", "filed", "busy"):
            c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (old, ids[name]))
    keep_st.pin(ids["pinned"], True)
    keep_st.move([ids["filed"]], keep_st.new_folder("Kept"))
    keep_st.add_turn(ids["busy"], "assistant", "", status="thinking")
    with keep_st._conn() as c:
        c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (old, ids["busy"]))
    assert ask_settings.settings(keep_st)["keep"] == "week"
    keep_st.set_settings({"keep": "forever"})
    view.panel(keep_st)
    assert keep_st.counts()["deleted"] == 0
    keep_st.set_settings({"keep": "week"})
    view.panel(keep_st)
    gone = {r["id"] for r in keep_st.listing(deleted=True, limit=50)[0]}
    assert gone == {ids["quiet"]}
    assert keep_st.restore([ids["quiet"]]) == 1
    import pytest
    with pytest.raises(ValueError):
        ask_settings.checked_settings({"keep": "daily"})
