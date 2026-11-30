"""Each kind of Jewish day has its own colour, the whole day (2026-11-30).

Gil: "a different colour per type … Hanukkah is like a normal day … Pesach,
the first day and the last day are like Chag … Rosh Hashanah is Chag, which is
like Shabbat … for the whole day … but allow events to be made for those days
without it being blocked." So the DISPLAY kind is new and separate, and what
gates the engine (`day_kind`, the Q60 switches) is untouched.
"""
from __future__ import annotations

import datetime as dt

import pytest

from assistant import observance as ob


@pytest.mark.parametrize("day,kind", [
    ("2026-09-12", "chag"),            # Rosh Hashanah
    ("2026-09-21", "chag"),            # Yom Kippur: a fast, drawn as chag
    ("2026-09-27", "chol_hamoed"),     # Sukkot
    ("2026-10-03", "chag"),            # Shmini Atzeret (Israel)
    ("2026-09-14", "fast_minor"),      # Tzom Gedalia
    ("2027-08-12", "fast_major"),      # Tisha B'Av
    ("2026-12-06", "festive"),         # Chanukah, a weekday
    ("2026-12-05", "shabbat"),         # Shabbat Chanukah is drawn as Shabbat
    ("2027-02-21", "festive"),         # Purim
    ("2027-04-22", "chag"),            # first day of Pesach
    ("2027-05-25", "festive"),         # Lag BaOmer
    ("2026-11-24", "ordinary"),        # a Tuesday
])
def test_each_day_is_drawn_as_its_kind(day, kind):
    assert ob.display_kind(dt.date.fromisoformat(day)) == kind


def test_an_israeli_national_day_is_its_own_kind():
    found = [d for d in (dt.date(2027, 5, 1) + dt.timedelta(n) for n in range(30))
             if ob.display_kind(d) == "national"]
    assert found, "Yom HaAtzmaut / Yom HaZikaron fall in this window"


def test_colouring_blocks_nothing_new():
    """Chanukah, Purim, the fasts, chol hamoed: bookable as before; only
    Shabbat and chag keep the Q60 default."""
    for day in ("2026-12-06", "2027-02-21", "2026-09-14", "2027-08-12", "2026-09-27"):
        assert not ob.default_kept_off(dt.date.fromisoformat(day)), day
    for day in ("2026-09-12", "2026-09-26"):
        assert ob.default_kept_off(dt.date.fromisoformat(day)), day


def test_every_row_carries_its_display_kind_and_colour():
    rows = ob.days_info(dt.date(2026, 9, 10), dt.date(2026, 9, 15))
    by = {r["date"]: r for r in rows}
    assert by["2026-09-12"]["display_kind"] == "chag"
    assert by["2026-09-12"]["color"] == ob.DEFAULT_DAY_COLORS["chag"]
    assert by["2026-09-15"]["display_kind"] == "ordinary" and by["2026-09-15"]["color"] == ""


def test_a_colour_override_from_config_wins_and_junk_is_ignored(monkeypatch):
    from assistant import config as cfgmod
    real = cfgmod.load_config()
    cfg = real.model_copy(deep=True)
    cfg.hebrew_calendar.day_colors = {"chag": "#123456", "festive": "red", "nope": "#000000"}
    monkeypatch.setattr(cfgmod, "load_config", lambda *a, **k: cfg)
    colors = ob.day_colors()
    assert colors["chag"] == "#123456"
    assert colors["festive"] == ob.DEFAULT_DAY_COLORS["festive"] and "nope" not in colors


def test_the_legend_names_every_coloured_kind():
    assert [k for k, _ in ob.DISPLAY_KINDS] == list(ob.DEFAULT_DAY_COLORS)


def test_with_tinting_off_no_row_carries_a_colour(monkeypatch):
    monkeypatch.setattr(ob, "tinting", lambda: False)
    rows = ob.days_info(dt.date(2026, 9, 10), dt.date(2026, 9, 15))
    assert {r["color"] for r in rows} == {""}
    assert {r["display_kind"] for r in rows} >= {"chag"}     # the kind still says what it is
