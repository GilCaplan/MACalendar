"""The document's brief: what it is, and how its easily-mistaken words are
translated in it. A word only the whole document explains came out in its
everyday sense, three different ways: each passage was translated alone.
The documents here are invented (a league table: "ניקוד" is points,
"מחזור" a round)."""
from assistant.features.translate import brief

DOC = "טבלת הליגה\nמחזור קבוצה ניקוד\nמכבי הכפר 12 31\nהורדת ניקוד"


def test_the_answer_is_held_to_the_document():
    answer = ("SUBJECT: A football league table\n"
              "TERM: ניקוד = points\n"
              "TERM: מחזור = round\n"
              "* TERM: **אצטדיון** = stadium\n"        # not in the document: dropped
              "TERM: קבוצה = קבוצה\n"                          # translated as itself: dropped
              "TERM: points = ניקוד\n")                     # the wrong way round: dropped
    got = brief.parse(answer, DOC, "he", "en")
    assert got.subject == "A football league table"
    assert got.terms == {"ניקוד": "points", "מחזור": "round"}


def test_a_passage_is_told_only_the_terms_it_holds():
    got = brief.Brief("league", {"ניקוד": "points", "מחזור": "round"})
    assert got.told("הורדת ניקוד") == "ניקוד = points"
    assert got.told("והניקוד הכולל") == "ניקוד = points"        # a prefix letter is still the word
    assert got.told("ניקודים") == ""                             # another word that starts the same
    assert got.told("שער ניצחון") == ""


def test_one_question_about_the_start_of_the_document():
    asked = []

    def ask(q, length=120):
        asked.append((q, length))
        return "SUBJECT: league\nTERM: ניקוד = points"
    got = brief.make(DOC.splitlines() * 2000, "he", "en", ask)
    assert len(asked) == 1 and asked[0][1] > 120 and len(asked[0][0]) < brief.SAMPLE + 2000
    assert got.terms == {"ניקוד": "points"}
    assert brief.make([], "he", "en", ask) == brief.Brief() and len(asked) == 1


def test_bold_markdown_does_not_hide_a_term():
    got = brief.parse("**SUBJECT:** league\n**TERM:** ניקוד = **points**\n- **TERM: מחזור** = round",
                      DOC, "he", "en")
    assert got.subject == "league"
    assert got.terms == {"ניקוד": "points", "מחזור": "round"}


def test_a_settled_abbreviation_keeps_its_meaning():
    got = brief.parse("SUBJECT: league\nTERM: ניקוד = score\nTERM: מחזור = round", DOC, "he", "en",
                      known={"ניקוד"})
    assert got.terms == {"מחזור": "round"}


def test_one_long_passage_is_cut_not_skipped():
    asked = []

    def ask(q, length=120):
        asked.append(q)
        return "SUBJECT: league\nTERM: ניקוד = points"
    got = brief.make(["ניקוד " * 3000], "he", "en", ask)
    assert len(asked) == 1 and len(asked[0]) < brief.SAMPLE + 2000
    assert got.subject == "league"


def test_a_term_is_a_translation_not_a_gloss():
    got = brief.parse("SUBJECT: league\nTERM: מחזור = round (of matches)", DOC, "he", "en")
    assert got.terms == {"מחזור": "round"}
