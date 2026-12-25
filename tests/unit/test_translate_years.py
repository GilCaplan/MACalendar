"""Hebrew years in letters are arithmetic: the model wrote 21 of 128 wrong."""
import pytest

from assistant.features.translate import checks
from assistant.features.translate.chain import translate_document
from assistant.features.translate.languages.hebrew_years import to_digits
from assistant.features.translate.translators import Translator


@pytest.mark.parametrize("text, want", [
    ('חוק שוויון זכויות, התשנ"ח-1988', "חוק שוויון זכויות, 5758-1988"),
    ("התשמ״ג – 1982", "5743 – 1982"),
    ("תש''ע", "5770"),
    ('ה\'תשפ"ז', "5787"),
    ('לשנת הלימודים תשט"ז', "לשנת הלימודים 5716"),
    ('בתשע"א', "ב-5771"),
    ('מהתשס"ה', "מ-5765"),
    ('תש"ן ותש"ך', "5750 ו-5720"),
    ('תרח"צ', "5698"),                       # out of order on purpose: the usual spelling
    ('כ"ג באדר ב\' התשע"א', "23 באדר ב' 5771"),
    ("ה' באייר", "5 באייר"),
    ('ט"ז בטבת', "16 בטבת"),
])
def test_years_and_days_in_letters_become_digits(text, want):
    assert to_digits(text) == want


@pytest.mark.parametrize("text", [
    'תמ"א 38', 'תנ"ך', 'תב"ע', 'ת"ש', 'תקשי"ר', 'רשת"ב', 'תש"ר', 'ט"ו בשבט', "ט' באב", "סעיף ה' לחוק",
    'מ"מ', 'עו"ד', 'התמ"ת', "כיתה ג' בבית הספר", 'כ"ט בנובמבר',
])
def test_abbreviations_holidays_and_clauses_are_left_alone(text):
    assert to_digits(text) == text


def test_a_wrong_year_fails_the_number_check():
    said = to_digits('חוק החזקת תעודת זהות והצגתה, התשמ"ג – 1982')
    assert checks.problems(said, "Identity Card Possession Law, 5743 – 1982", "en") == []
    assert "numbers" in checks.problems(said, "Identity Card Possession Law, 5742 – 1982", "en")


def test_the_model_is_sent_the_digits_and_retried_over_a_wrong_year():
    class Model(Translator):
        name, asked = "m", []

        def translate(self, batch, src, tgt, notes=None):
            self.asked += batch
            return ["The Civil Service Law, 5719-1959" if notes else "The Civil Service Law, 5739-1959"] * len(batch)

    res = translate_document('חוק שירות המדינה, התשי"ט-1959'.encode(), Model(), src="he", tgt="en")
    assert Model.asked == ["חוק שירות המדינה, 5719-1959"] * 2
    assert res.data.decode().strip() == "The Civil Service Law, 5719-1959" and not res.flagged
