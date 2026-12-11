"""How a PDF's text is read: faults found by reading real translated papers and
Hebrew government documents next to their originals."""
import pytest

from assistant.features.translate import checks
from assistant.features.translate.chain import translate_document
from assistant.features.translate.formats.pdf import Char, _respace, _text, group_lines, turn_brackets


def row(text, x=0.0, y=700.0, size=10.0, letter=5.0, gap=3.0, font="F"):
    """Characters drawn left to right, one `letter` wide, a space a `gap`."""
    out = []
    for c in text:
        w = gap if c == " " else letter
        out.append(Char(c, (x, y, x + w, y + 7), x, y, size, font, False, False, (0, 0, 0)))
        x += w + (0 if c == " " else 0.5)
    return out


def texts(chars):
    return [_text(ln) for ln in group_lines(chars)]


LEFT = ["deep networks are", "harder to train so", "we present a way to", "ease the training of", "networks much deeper",
        "than those used now"]
RIGHT = ["the figure shows the", "training error that", "a plain network has", "on a small data set", "with many layers in",
         "it as depth goes up"]


def columns(n, gutter=22.0):
    out = []
    for i in range(n):
        left = row(LEFT[i], 50, 700 - 12 * i)
        out += left + row(RIGHT[i], 50 + 112 + gutter - 8, 700 - 12 * i)
    return out


def test_two_columns_of_a_paper_are_not_read_across():
    got = texts(columns(6))
    assert sorted(got) == sorted(LEFT + RIGHT)


def test_one_wide_space_in_a_paragraph_is_not_a_column():
    got = texts(row("one line with a", 50, 700) + row("wide space in it", 50 + 100, 700)
                + row("and the next line runs on below it", 50, 688))
    assert len(got) == 2


def test_clause_numbers_are_not_a_column_of_their_own():
    chars = []
    for i in range(6):
        chars += row(f"2.1.{i}", 50, 700 - 12 * i) + row("the manager signs each", 90, 700 - 12 * i)
    assert all(t.startswith("2.1.") and t.endswith("each") for t in texts(chars))


def hebrew_with_shifted_spaces():
    """"הליך של מכרז" as the producer wrote it: each space has no width and
    stands on the far side of the next word's first letter."""
    out, x = [], 400.0
    for word in ("הליך", "של", "מכרז"):
        for i, c in enumerate(word):
            x -= 5.5
            out.append(Char(c, (x, 700, x + 5, 707), x, 700, 13.0, "F", False, False, (0, 0, 0)))
            if i == 0 and word != "הליך":
                out.append(Char(" ", (x - 0.2, 700, x - 0.2, 700), x - 0.2, 700, 1.0, "F", False, False, (0, 0, 0)))
        x -= 3.5
    return out


def test_spaces_stored_on_the_wrong_side_of_a_letter_are_put_right():
    assert texts(hebrew_with_shifted_spaces()) == ["הליך של מכרז"]


def test_a_tight_line_keeps_the_spaces_it_stores():
    chars = row("the filled out form", gap=0.0)
    assert _respace(sorted(chars, key=lambda c: c.x)) == sorted(chars, key=lambda c: c.x)
    assert texts(chars) == ["the filled out form"]


def visual(text, y):
    return row(text[::-1], 50, y)                      # a Hebrew line as it lies on the page


@pytest.mark.parametrize("as_seen", [True, False])
def test_brackets_open_and_close_whichever_way_the_file_stores_them(as_seen):
    said = "(החלטת ממשלה מיום ראשון)"
    page = []
    for i in range(4):
        drawn = said if not as_seen else said.translate(str.maketrans("()", ")("))
        page += visual(drawn, 700 - 20 * i)
    lines = group_lines(page)
    turn_brackets([lines])
    assert {_text(ln) for ln in lines} == {said}


def test_a_model_stuck_on_one_word_is_caught_and_the_original_kept():
    stuck = "העולם " + "ישיים " * 30
    assert "repeats" in checks.problems("The world will little note what we say here", stuck, "he")
    assert "repeats" in checks.problems("See paragraphs 12 and 15 of it", "(12) and (15) " + "(1) " * 20, "en")
    assert "repeats" not in checks.problems("no, no, no, no, no, no", "לא, לא, לא, לא, לא, לא", "he")

    class Stuck:
        name = "stuck"

        def translate(self, batch, src, tgt, notes=None):
            return [stuck] * len(batch)

    res = translate_document(b"The world will little note what we say here", Stuck(), src="en", tgt="he")
    assert "The world will little note" in res.data.decode() and res.flagged[0]["fix"] == "source kept"
