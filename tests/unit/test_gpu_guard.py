"""The GPU guard's rules (assistant/gpu/guard.py), on invented cards.

Nothing here asks a driver: every reading is built in the test, so the rules
are checked on cards that are not the ones they were written on."""
from __future__ import annotations

import pytest

from assistant.gpu import guard
from assistant.gpu.guard import Card, Limits, Reading

LIM = Limits()


def two(free_a=14000, free_b=14000, total_a=16000, total_b=8000, **kw) -> Reading:
    """Card 0: the larger, faster one. Card 1: a smaller one."""
    return Reading(cards={0: Card(0, total_a, free_a, limit=300),
                          1: Card(1, total_b, free_b, limit=150)}, **kw)


# -- configuration --------------------------------------------------------------------

def test_every_threshold_can_be_set_from_the_environment(monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_DESKTOP_MIB", "3000")
    monkeypatch.setenv("MACALENDAR_GPU_GAME_MIB", "900")
    lim = Limits.from_env()
    assert lim.desktop_mib == 3000 and lim.game_mib == 900
    assert lim.margin_mib == Limits().margin_mib                 # the rest keep their defaults


def test_a_bad_value_keeps_the_default(monkeypatch):
    monkeypatch.setenv("MACALENDAR_GPU_GAME_MIB", "soon")
    assert Limits.from_env().game_mib == Limits().game_mib


# -- room --------------------------------------------------------------------------------

def test_the_screen_and_a_game_each_keep_more_room():
    r = two(display={1}, games={0: [("game", 3000)]})
    assert guard.floor_mib(r, 1, LIM) == LIM.margin_mib + LIM.desktop_mib
    assert guard.floor_mib(r, 0, LIM) == LIM.margin_mib + LIM.game_mib_free


def test_status_says_so_when_there_is_no_driver(monkeypatch):
    def boom(**_kw):
        raise OSError("libnvidia-ml.so.1: cannot open shared object file")
    monkeypatch.setattr(guard, "read", boom)
    assert guard.status().startswith("no NVIDIA driver reading")


@pytest.mark.parametrize("word", ["5070", "5060", "Ti", "gilbuntu", "/home/"])
def test_the_module_names_no_particular_machine(word):
    from pathlib import Path
    assert word not in Path(guard.__file__).read_text()
