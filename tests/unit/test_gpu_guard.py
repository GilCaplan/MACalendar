"""The GPU guard's rules (assistant/gpu/guard.py), on invented cards.

Nothing here asks a driver: every reading is built in the test, so the rules
are checked on cards that are not the ones they were written on."""
from __future__ import annotations

import pytest

from assistant.gpu import guard
from assistant.gpu.guard import Card, GamePause, Limits, Reading

LIM = Limits()


def two(free_a=14000, free_b=14000, total_a=16000, total_b=8000, **kw) -> Reading:
    """Card 0: the larger, faster one. Card 1: a smaller one."""
    return Reading(cards={0: Card(0, total_a, free_a, limit=300),
                          1: Card(1, total_b, free_b, limit=150)}, **kw)


# -- configuration --------------------------------------------------------------------

def test_every_threshold_can_be_set_from_the_environment(monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_DESKTOP_MIB", "3000")
    monkeypatch.setenv("MACALENDAR_GPU_GAME_POWER", "0.5")
    lim = Limits.from_env()
    assert lim.desktop_mib == 3000 and lim.game_power == 0.5
    assert lim.plenty_mib == Limits().plenty_mib                 # the rest keep their defaults


def test_a_bad_value_keeps_the_default(monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_GAME_SUSTAIN", "soon")
    assert Limits.from_env().game_sustain == Limits().game_sustain


# -- which card ------------------------------------------------------------------------

def test_the_preferred_card_is_the_largest():
    assert guard.preferred(two(total_a=8000, total_b=16000).cards) == 1


def test_two_cards_of_one_size_prefer_the_faster():
    r = Reading(cards={0: Card(0, 16303, 9000, limit=150), 1: Card(1, 16311, 9000, limit=300)})
    assert guard.preferred(r.cards) == 1
    r.cards[0].limit = 300
    assert guard.preferred(r.cards) == 0                         # a full tie: the lower index


def test_the_environment_can_name_the_preferred_card(monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_PREFERRED", "1")
    assert guard.preferred(two().cards) == 1
    monkeypatch.setenv("MACALENDAR_GPU_PREFERRED", "7")          # not a card here: ignored
    assert guard.preferred(two().cards) == 0
    assert guard.preferred({}) is None


def test_a_card_gone_since_start_up_is_missing():
    assert guard.missing({0, 1}, {0}) == [1]
    assert guard.missing({0, 1}, {0, 1}) == []
    assert guard.missing({0}, {0, 1}) == []                     # a new card is not a fault


# -- room --------------------------------------------------------------------------------

def test_the_screen_and_a_game_each_keep_more_room():
    r = two(display={1}, games={0: [("game", 3000)]})
    assert guard.floor_mib(r, 1, LIM) == LIM.margin_mib + LIM.desktop_mib
    assert guard.floor_mib(r, 0, LIM) == LIM.margin_mib + LIM.game_mib_free


def test_the_apps_card_keeps_room_for_its_model_only_when_it_is_not_loaded():
    r = two()
    assert guard.floor_mib(r, 0, LIM, app_card=0, app_loaded=True) == LIM.margin_mib
    assert guard.floor_mib(r, 0, LIM, app_card=0, app_loaded=False) == \
        LIM.margin_mib + LIM.app_model_mib
    assert guard.floor_mib(r, 1, LIM, app_card=0, app_loaded=False) == LIM.margin_mib


# -- order ---------------------------------------------------------------------------------

def test_the_preferred_card_goes_first_when_it_has_plenty():
    assert guard.card_order(two(), lambda _i: 4000, LIM) == [0, 1]


def test_on_a_tight_fit_the_other_card_goes_first():
    # card 0: 8500 - 6000 - 1024 = 1476 spare (< plenty); card 1 fits (776 spare)
    r = two(free_a=8500, free_b=7800)
    assert guard.card_order(r, lambda _i: 6000, LIM)[0] == 1
    r = two(free_a=7400, free_b=7800)
    assert guard.card_order(r, lambda _i: 6000, LIM) == [1, 0]


def test_a_card_with_a_game_goes_after_every_other():
    r = two(games={0: [("game", 3000)]})
    assert guard.card_order(r, lambda _i: 1000, LIM) == [1, 0]


def test_place_says_why_when_nothing_fits():
    card, why = guard.place(two(free_a=3000, free_b=2000), 4000, LIM)
    assert card is None and "needs 4000 MiB" in why and "card 0 3000" in why


def test_place_honours_a_card_the_caller_rules_out():
    card, _ = guard.place(two(), 4000, LIM, allowed=lambda i: i != 0)
    assert card == 1


def test_no_split_across_cards_while_a_game_runs():
    assert guard.split_refused(two()) == ""
    assert "game" in guard.split_refused(two(games={1: [("game", 2048)]}))


# -- pausing beside a game -------------------------------------------------------------

def test_work_beside_a_busy_game_pauses_after_the_short_count():
    gp = GamePause(LIM)
    r = two(games={1: [("game", 3000)]})
    r.cards[1].util = 95
    got = [gp.step(r, {1}) for _ in range(LIM.game_sustain)]
    assert got[:-1] == [{}] * (LIM.game_sustain - 1) and 1 in got[-1]


def test_a_calm_sample_starts_the_count_again():
    gp = GamePause(LIM)
    r = two(games={1: [("game", 3000)]})
    for util in (95, 95, 10, 95, 95):
        r.cards[1].util = util
        out = gp.step(r, {1})
    assert out == {}                                             # never three in a row


def test_near_the_power_limit_counts_as_busy_and_a_game_alone_never_pauses():
    r = two(games={1: [("game", 3000)]})
    r.cards[1].power = 140                                        # 93% of 150 W
    assert 1 in guard.game_signs(r, LIM, {1})
    assert guard.game_signs(r, LIM, {0}) == {}                    # no job of ours on that card


def test_status_says_so_when_there_is_no_driver(monkeypatch):
    def boom(**_kw):
        raise OSError("libnvidia-ml.so.1: cannot open shared object file")
    monkeypatch.setattr(guard, "read", boom)
    assert guard.status().startswith("no NVIDIA driver reading")


@pytest.mark.parametrize("word", ["5070", "5060", "Ti", "gilbuntu", "/home/"])
def test_the_module_names_no_particular_machine(word):
    from pathlib import Path
    assert word not in Path(guard.__file__).read_text()
