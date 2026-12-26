"""The GPU rules Gil settled (2026-12-21), as things that happen to a computer:
the app's own code on a pretend machine (`gpu_machine`), told as stories and then
as thousands of random turns, each checked against the rules."""
from __future__ import annotations

import pytest
import requests

from assistant.gpu import placement, protocol
from tests.unit.gpu_machine import BASE, CMD, FILES, Machine


@pytest.fixture
def pc(monkeypatch, tmp_path):
    return Machine(monkeypatch, tmp_path)


A, B = "GPU-aaaa", "GPU-bbbb"                      # the screen is on B


# ------------------------------------------------------------------ stories
def test_a_command_then_the_big_model_both_stay(pc):
    assert pc.call(CMD) is None and pc.where(CMD) == {A}
    assert pc.call("wide") is None and pc.where("wide") == {A, B}
    assert pc.where(CMD) == {A} and pc.call(CMD) is None
    assert len(pc.loads) == 2                       # nothing was loaded twice


def test_a_game_on_the_other_card_never_touches_the_command_model(pc):
    pc.call(CMD)
    for size in (2000, 9000, 14900):
        pc.games[B] = size
        pc.keep()
        assert pc.where(CMD) == {A} and pc.call(CMD) is None
    assert pc.loads == [CMD] and not pc.unloads


def test_that_holds_when_nobody_told_the_app_where_the_command_model_is(pc):
    """After an update, or another program's call: the driver says which card."""
    pc.load(CMD, 0)
    pc.games[B] = 14900
    pc.keep()
    assert pc.where(CMD) == {A} and not pc.unloads


def test_a_game_sends_a_split_model_away_and_it_comes_back_after(pc):
    pc.call(CMD)
    pc.call("wide")
    pc.games[B] = 3000
    pc.keep()
    assert not pc.where("wide") and pc.where(CMD) == {A}
    said = pc.call("wide")
    assert said and "a game" in said and "wide needs" in said
    pc.games.clear()
    assert pc.call("wide") is None and pc.where("wide") == {A, B}


def test_a_small_game_with_margin_leaves_the_split_alone(pc):
    pc.total = {A: 24000, B: 24000}
    pc.call("wide")
    pc.games[B] = 1500
    pc.keep()
    assert pc.where("wide")


def test_a_game_on_the_command_models_card_moves_it(pc):
    pc.call(CMD)
    pc.games[A] = 9000
    pc.keep()
    pc.keep()
    assert pc.where(CMD) == {B} and pc.call(CMD) is None


def test_games_on_both_cards_leave_nothing_and_it_comes_back(pc):
    pc.call(CMD)
    pc.games.update({A: 14000, B: 14000})
    pc.keep()
    assert not pc.where(CMD) and "a game" in (pc.call(CMD) or "")
    pc.games.clear()
    pc.keep()
    assert pc.where(CMD)


def test_a_card_drops_off_and_comes_back(pc):
    pc.call(CMD)
    pc.call("wide")
    pc.drop(A)
    assert pc.call(CMD) is None and pc.where(CMD) == {B}
    said = pc.call("wide")
    assert said and "Card B" in said and pc.where(CMD) == {B}    # refused, and nothing was thrown out for it
    pc.gone.clear()
    assert pc.call("wide") is None
    pc.drop(A)
    pc.drop(B)
    assert "no graphics card is answering" in (pc.call(CMD) or "")


def test_a_card_switched_off_gets_nothing(pc):
    pc.settings(off=[A])
    assert pc.call(CMD) is None and pc.where(CMD) == {B}
    assert pc.call("wide") and not pc.where("wide")              # not even half of a split
    pc.settings(off=[A, B])
    assert "switched off in Settings" in pc.call(CMD)


def test_switching_a_card_off_clears_it(pc):
    pc.call(CMD)
    pc.call("wide")
    pc.settings(off=[A])
    pc.keep()
    pc.keep()
    assert not pc.where("wide") and pc.where(CMD) == {B}


def test_a_split_is_a_split_even_where_one_card_could_hold_it(pc):
    """An ollama that sees both cards put a 9 GB model whole on the screen's card
    when a split was planned (2026-12-21, on real cards)."""
    pc.settings(mode="manual", models={"mid": "all"})
    pc.call("mid")
    assert pc.where("mid") == {A, B} and all(pc.free(i) >= pc.floor(i) for i in (A, B))


def test_what_a_split_takes_on_each_card_is_the_drivers_word(pc):
    """A guess at it counted a game on a card as part of the model there."""
    pc.call("wide")
    pc.games[B] = 1000
    held = next(h for h in placement.world(BASE).held if h.model == "wide")
    assert dict(held.parts) == pc.mem["wide"]


def test_a_loaded_model_is_never_loaded_again_by_a_second_call(pc):
    """The card is a LOAD option: another one, or none, loads the model anew."""
    pc.settings(mode="manual", models={"mid": "all", CMD: B})
    for _ in range(3):
        assert pc.call(CMD) is None and pc.call("mid") is None
        pc.keep()
    assert sorted(pc.loads) == sorted([CMD, "mid"])


def test_the_command_model_put_back_lets_nothing_go(monkeypatch, tmp_path):
    """It was looked at while the chat's model was still loading: the card looked free."""
    pc = Machine(monkeypatch, tmp_path, totals=(16300,), screen=0)
    assert pc.call("mid") is None
    with placement.only_if_free():
        assert "without letting another model go" in pc.call(CMD)
    assert pc.where("mid") and not pc.unloads
    assert pc.call(CMD) is None                     # a command still makes room


def test_a_server_that_is_away_is_an_error_not_a_refusal(pc):
    pc.dead = True
    with pytest.raises(requests.ConnectionError):
        pc.call(CMD)


def test_choices_per_model_are_followed_or_said(pc):
    pc.settings(mode="manual", models={CMD: B, "mid": "all"})
    assert pc.call(CMD) is None and pc.where(CMD) == {B}
    assert pc.call("mid") is None and pc.where("mid") == {A, B}
    pc.settings(mode="manual", models={CMD: B, "large": B})
    r = placement.decide("wide", BASE)
    assert r.where == "all"
    pc.settings(mode="manual", models={"wide": A})
    assert "doesn't fit on Card A" in placement.decide("wide", BASE).why


def test_a_load_bigger_than_was_worked_out_is_not_tried_for_ever(pc):
    pc.off_rate = 1.2
    pc.other[A], pc.other[B] = 5200, 9000
    said = pc.call("mid")
    assert said is None or "needs" in said
    assert len(pc.sent) <= 1


# ------------------------------------------------------------------ random turns
def _could_ever(pc: Machine, model: str) -> bool:
    """With every model let go, is there a place for it by the rules?"""
    need = max(protocol.need_mib(FILES[model] * 2**20, None, placement.context_for(model)), pc.takes(model))
    off = set(placement.load()["off"])
    on = [i for i in pc.on() if i not in off]
    free = {i: pc.free(i) + sum(w.get(i, 0) for w in pc.mem.values()) for i in pc.on()}
    if any(free[i] - need >= pc.floor(i) + 200 for i in on):
        return True
    if len(pc.on()) < 2 or off & set(pc.on()):
        return False
    total = sum(free.values())
    return all(free[i] - need * free[i] / total >= pc.floor(i) + 200 for i in free)


@pytest.mark.parametrize("seed", range(40))
def test_random_turns_keep_every_rule(monkeypatch, tmp_path, seed):
    pc = Machine(monkeypatch, tmp_path, seed=seed, totals=((16300, 16300), (24000, 12000), (16300,),
                                                           (16300, 16300, 24000))[seed % 4],
                 screen=(1, 0, 0, 2)[seed % 4])
    rnd, log = pc.rnd, []
    models = [CMD, CMD, "embed", "mid", "large", "wide"]
    for turn in range(120):
        what = rnd.choice(["call"] * 8 + ["game", "game", "quit", "quit", "other", "drop", "back", "back",
                                          "off", "on", "on", "keep", "keep"])
        dev = rnd.choice(pc.ids)
        log.append((what, dev))
        about = f"seed {seed} turn {turn}: {log[-8:]} mem={pc.mem} games={pc.games} other={pc.other}"
        if what == "call":
            model = rnd.choice(models)
            log[-1] = (what, model)
            before = {k: dict(w) for k, w in pc.mem.items()}
            games_before = dict(pc.games)
            could = _could_ever(pc, model)
            loads = len(pc.loads)
            said = pc.call(model)
            off = set(placement.load()["off"])
            assert not (said and could), f"refused though it fits: {said}; {about}"
            assert not said or said.startswith("No graphics card can take the model now"), f"{said}; {about}"
            if said is None and len(pc.loads) > loads:
                for i in pc.where(model):
                    assert pc.free(i) >= pc.floor(i) - 100, f"{model} ate the reserve of {i}; {about}"
                    assert i not in off, f"{model} is on a card switched off; {about}"
            if said is not None:
                lost = [k for k in before if k not in pc.mem and k != model
                        and not any(i in games_before or i in off for i in before[k])]
                assert not lost, f"threw out {lost} and still refused; {about}"
            if said is None and before.get(model) and not pc.games and not off:
                assert len(pc.loads) == loads, f"{model} was loaded again; {about}"
        elif what == "game":
            pc.games[dev] = min(rnd.choice([1500, 4000, 9000, 14000]), pc.free(dev))
        elif what == "quit":
            pc.games.pop(dev, None)
        elif what == "other":
            pc.other[dev] = 0
            pc.other[dev] = min(rnd.choice([0, 0, 1000, 4000]), pc.free(dev))
        elif what == "drop" and rnd.random() < 0.4:
            pc.drop(dev)
        elif what == "back":
            pc.gone.discard(dev)
        elif what == "off" and rnd.random() < 0.5:
            pc.settings(off=sorted({*placement.load()["off"], dev}))
        elif what == "on":
            pc.settings(off=[i for i in placement.load()["off"] if i != dev])
        elif what == "keep":
            before = {k: dict(w) for k, w in pc.mem.items()}
            pc.keep()
            for m, on in before.items():
                if m not in pc.mem:
                    off = placement.load()["off"]
                    assert any(pc.games.get(i) or i in off for i in on), f"the keeper let {m} go with no game on its card; {about}"
