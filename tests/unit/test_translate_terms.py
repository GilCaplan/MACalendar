"""What an abbreviation stands for in a document: settled once, told only where
it is needed. The word lists and the model are stand-ins; how well the real ones
choose is measured, not tested."""
from __future__ import annotations

import sqlite3

import pytest

from assistant.features.translate.chain import translate_document
from assistant.features.translate.terms.lists import SCHEMA, Lists
from assistant.features.translate.terms.settle import explained, fits, found, settle
from assistant.features.translate.translators import Cached, Pseudo

ROWS = [('קב"ט', "קצין ביטחון", "Chief security officer"), ('קב"ט', "קו ביקורת טלפוני", ""),
        ('צה"ל', "צבא ההגנה לישראל", "Israel Defense Forces")]


@pytest.fixture
def lists(tmp_path):
    path = tmp_path / "terms.db"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    from assistant.features.translate import languages
    fold = languages.get("he").fold
    for n, (short, meaning, gloss) in enumerate(ROWS):
        db.execute("INSERT INTO short VALUES ('he', 'en', ?, ?, ?, ?, '', 'test')", (fold(short), n, meaning, gloss))
    db.commit()
    db.close()
    return Lists(str(path))


class Model:
    """Answers as it is told to; keeps what it was asked."""

    def __init__(self, knows="", choice="1"):
        self.knows, self.choice, self.asked = knows, choice, []

    def __call__(self, q):
        self.asked.append(q)
        return self.choice if "number only" in q else self.knows if "words it abbreviates" in q else "A memo."


def test_an_abbreviation_is_found_with_what_is_joined_to_its_front():
    assert found('פנו לקב"ט היום', "he") == [[("", 'לקב"ט'), ("ל", 'קב"ט')]]
    assert found("Ask the PM about it", "en") == []            # English ones stay as they are
    assert found('הוא אמר "שלום" והלך', "he") == []


def test_letters_must_fit_the_words():
    assert fits('קב"ט', "קצין ביטחון", "he") and not fits('קב"ט', "מנהל הגן", "he")


def test_one_it_does_not_know_is_chosen_from_the_list_and_told(lists):
    ask = Model(knows="קצין בטיחות", choice="1")
    terms = settle(['פנו לקב"ט היום', "שלום לכולם"], "he", "en", lists, ask)
    assert terms.told('פנו לקב"ט היום') == 'קב"ט = קצין ביטחון (Chief security officer)'
    assert terms.told("שלום לכולם") == ""
    assert terms.dump()[0]["options"] == ["קו ביקורת טלפוני"]


def test_one_it_knows_is_listed_but_not_told(lists):
    for said in ("צבא ההגנה לישראל", "צבא הגנה לישראל"):
        terms = settle(['חייל בצה"ל'], "he", "en", lists, Model(knows=said))
        assert terms.told('חייל בצה"ל') == "" and terms.dump()[0]["meaning"] == "צבא ההגנה לישראל"


def test_an_everyday_one_is_not_explained_even_when_the_model_is_asked_and_fails(lists):
    terms = settle(['חייל בצה"ל'], "he", "en", lists, Model(knows="?"))
    assert terms.told('חייל בצה"ל') == "" and len(terms.dump()) == 1


def test_none_of_the_list_means_nothing_is_said(lists):
    terms = settle(['סעיף קב"ט'], "he", "en", lists, Model(choice="0"))
    assert terms.dump() == [] and terms.told('סעיף קב"ט') == ""


def test_what_the_document_explains_wins_and_needs_no_question(lists):
    text = 'קו ביקורת טלפוני (קב"ט) פתוח תמיד'
    assert explained('קב"ט', [text], "he") == "קו ביקורת טלפוני"
    ask = Model()
    terms = settle([text, 'התקשרו לקב"ט'], "he", "en", lists, ask)
    assert terms.dump()[0]["why"] == "document" and not ask.asked


def test_your_own_meaning_wins_and_leaving_it_alone_can_be_undone(lists):
    ask = Model()
    terms = settle(['פנו לקב"ט'], "he", "en", lists, ask, {'קב"ט': "קצין בטיחות"})
    assert terms.told('פנו לקב"ט') == 'קב"ט = קצין בטיחות' and not ask.asked
    terms = settle(['פנו לקב"ט'], "he", "en", lists, ask, {'קב"ט': ""})
    assert terms.told('פנו לקב"ט') == ""
    assert [t["short"] for t in terms.dump()] == ['קב"ט'] and terms.dump()[0]["options"]


def test_without_the_lists_only_the_documents_own_words_count(tmp_path):
    none = Lists(str(tmp_path / "missing.db"))
    assert settle(['פנו לקב"ט'], "he", "en", none, Model()).dump() == []


def test_another_meaning_translates_only_its_own_sentences_again(lists, tmp_path):
    class Engine(Pseudo):
        def __init__(self):
            self.name, self.sent, self._told = "stand-in", [], lambda i: ""

        def use_terms(self, told):
            self._told = told

        def ask(self, q):
            return "1" if "number only" in q else "?"

        def translate(self, batch, src, tgt, notes=None):
            self.sent += [(s, self._told(s)) for s in batch]
            return super().translate(batch, src, tgt, notes)

    engine, text = Engine(), 'פנו לקב"ט היום.\n\nהגן פתוח בכל יום.'.encode()

    def run(meant=None):
        engine.sent.clear()
        return translate_document(text, Cached(engine, tmp_path / "c.db"), src="he", tgt="en", lists=lists, meant=meant)
    assert run().terms[0]["short"] == 'קב"ט' and len(engine.sent) == 2
    run()
    assert engine.sent == []
    run({'קב"ט': "קצין בטיחות"})
    assert engine.sent == [('פנו לקב"ט היום.', 'קב"ט = קצין בטיחות')]


def test_only_an_abbreviation_in_the_list_takes_a_meaning(tmp_path):
    from assistant.features.translate.errors import JobError
    from assistant.features.translate.store import JobStore
    store = JobStore(tmp_path / "translations.db")
    jid = store.create("a.txt", b"x", "txt")
    store.update(jid, status="done", terms=[{"short": 'קב"ט', "meaning": "קצין ביטחון"}])
    with pytest.raises(JobError):
        store.set_meaning(jid, "אחר", "משהו")
    store.set_meaning(jid, 'קב"ט', " קצין בטיחות ")
    assert store.get(jid)["meant"] == {'קב"ט': "קצין בטיחות"} and store.get(jid)["status"] == "queued"
