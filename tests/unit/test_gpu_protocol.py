"""The one protocol for models on graphics cards (assistant/gpu/protocol.py),
rule by rule, on invented cards: what fits, where it goes, what leaves, what a
game does, and what is said when nothing has room."""
from __future__ import annotations

import pytest

from assistant.gpu import keeper, placement, protocol
from assistant.gpu.protocol import Held, World, plan

A, B = "GPU-aaaa", "GPU-bbbb"
#: MiB each invented model needs. "cmd" is the one commands use.
NEED = {"cmd": 6000, "mid": 9000, "large": 12000, "split": 20000, "giant": 60000}


def world(a=15900, b=15900, *, held=(), games=None, off=(), screen=B, total=16300, cards=(A, B)):
    """Two 16 GB cards, the screen on the second, with a and b MiB free."""
    free, games = {A: a, B: b}, games or {}
    devs = [{"id": i, "index": n, "kind": "nvidia", "name": f"Card {i[-1].upper()}", "usable": True, "display": i == screen,
             "total_mib": total, "free_mib": free[i], "backend": "cuda"} for n, i in enumerate(cards)]
    floor = {i: 1024 + (1536 if i == screen else 0) + (2048 if i in games else 0) for i in cards}
    return World(cards=devs, floor=floor, games=games, off=set(off), command="cmd",
                 held=[Held(*h) for h in held], need=lambda m: NEED.get(m, 0))


CMD_ON_A = ("cmd", A, "9999")


# ---------------------------------------------------------------- how much
LLAMA = {"general.architecture": "l", "l.block_count": 32, "l.attention.head_count": 32,
         "l.attention.head_count_kv": 8, "l.embedding_length": 4096}


def test_context_memory_matches_what_ollama_reserved():
    """Read off its log on 2026-12-21: 1024 MiB for an 8B at 8192, and 1024
    (plus a 64 MiB draft layer) for a 27B hybrid at 16384."""
    assert protocol.kv_mib(LLAMA, 8192) == 1024
    assert protocol.kv_mib(LLAMA, 16384) == 2048
    hybrid = {"general.architecture": "q", "q.block_count": 65, "q.attention.head_count": 24,
              "q.attention.head_count_kv": 4, "q.attention.key_length": 256, "q.attention.value_length": 256,
              "q.full_attention_interval": 4}
    assert protocol.kv_mib(hybrid, 16384) == 1024


def test_a_sliding_window_layer_counts_its_window_not_the_context():
    g = {"general.architecture": "g", "g.block_count": 2, "g.attention.head_count": 16,
         "g.attention.head_count_kv": [8, 1], "g.attention.key_length": 512, "g.attention.value_length": 512,
         "g.attention.key_length_swa": 256, "g.attention.value_length_swa": 256,
         "g.attention.sliding_window": 1024, "g.attention.sliding_window_pattern": [True, False]}
    assert protocol.kv_mib(g, 8192) == (1024 * 8 * 512 * 2 + 8192 * 1 * 1024 * 2) // 2**20
    assert protocol.kv_mib({"general.architecture": "x"}, 8192) is None


def test_a_longer_context_needs_more_and_is_counted_before_loading():
    size = 5 * 2**30
    assert protocol.need_mib(size, LLAMA, 32768) - protocol.need_mib(size, LLAMA, 8192) == 3072
    assert protocol.need_mib(size, None, 8192) > 5 * 1024


# ---------------------------------------------------------------- where
def test_one_card_when_it_fits_and_not_the_command_models():
    assert plan(world(), "cmd").where == A                      # not the screen's card
    p = plan(world(a=9900, held=[CMD_ON_A]), "mid")
    assert p.where == B and p.evict == ()                       # beside the command model would slow commands


def test_split_only_when_no_card_holds_it_and_both_stay_loaded():
    p = plan(world(a=10300, b=15500, held=[CMD_ON_A]), "split")
    assert p.where == "all" and p.evict == ()
    assert dict(p.shares)[A] < dict(p.shares)[B] and abs(sum(dict(p.shares).values()) - 20000) < 3


def test_each_card_must_have_room_for_its_own_part():
    """Enough in total is not enough: a part would eat the screen's reserve."""
    w = world(a=15900, b=5200)
    assert sum(c["free_mib"] for c in w.cards) > 20000 and plan(w, "split").where == "none"


def test_a_loaded_model_stays_where_it_is():
    p = plan(world(a=500, held=[CMD_ON_A]), "cmd")
    assert p.where == A and p.evict == ()


def test_least_recently_used_leaves_first_and_the_command_model_last():
    held = [CMD_ON_A, ("old", B, "2026-01-01"), ("new", B, "2026-02-01")]
    NEED.update(old=6000, new=6000)
    p = plan(world(a=1500, b=3900, held=held), "mid")
    assert [h.model for h in p.evict] == ["old", "new"] and p.where == B
    p = plan(world(a=9900, b=9900, held=[CMD_ON_A, ("mid", B, "1")]), "split")
    assert p.where == "all" and "mid" in [h.model for h in p.evict]


def test_only_what_had_to_leave_leaves():
    """The older model is on the card the new one does not go to: it is kept."""
    NEED.update(tiny=2000)
    held = [("tiny", A, "1"), ("large", B, "2")]
    p = plan(world(a=6000, b=3900, held=held), "large2" if NEED.setdefault("large2", 12000) else "")
    assert p.where == B and [h.model for h in p.evict] == ["large"]


def test_one_card_or_three_work_by_the_same_rules():
    assert plan(world(cards=(A,)), "large").where == A
    assert plan(world(cards=(A,)), "split").where == "none"
    w = world()
    w.cards.append({**w.cards[0], "id": "GPU-cccc", "name": "Card C", "free_mib": 15900})
    w.floor["GPU-cccc"] = 1024
    NEED["wide"] = 34000
    assert plan(w, "wide").where == "all" and len(plan(w, "wide").shares) == 3


# ---------------------------------------------------------------- a game
def test_a_game_moves_a_split_model_off_unless_there_is_margin():
    split = ("split", "all", "1")
    tight = world(a=2200, b=900, held=[split], games={B: "a game"})
    assert "a game" in protocol.unsafe(tight, tight.held[0])
    roomy = world(a=6000, b=6000, held=[split], games={B: "a game"})
    assert protocol.unsafe(roomy, roomy.held[0]) == ""


def test_the_command_model_stays_on_the_card_without_the_game():
    w = world(a=300, b=200, held=[CMD_ON_A], games={B: "a game"})
    assert protocol.unsafe(w, w.held[0]) == "" and plan(w, "cmd").evict == ()


def test_the_command_model_on_the_games_card_moves_to_the_other():
    w = world(a=15900, b=400, held=[("cmd", B, "9")], games={B: "a game"})
    p = plan(w, "cmd")
    assert p.where == A and [h.where for h in p.evict] == [B]


def test_new_work_goes_to_the_card_without_the_game():
    assert plan(world(games={A: "a game"}), "mid").where == B


# ---------------------------------------------------------------- nowhere
def test_why_not_says_what_is_needed_what_there_is_and_the_game():
    p = plan(world(a=3000, b=3000, games={B: "a game 9.0 GB"}), "large")
    assert p.where == "none"
    for said in ("large needs 11.7 GB", "Card A has 1.9 GB to spare", "a game 9.0 GB is running"):
        assert said in p.why
    assert "switched off in Settings" in plan(world(off=(A, B)), "cmd").why
    assert "no graphics card is answering" in plan(world(cards=()), "cmd").why


# ---------------------------------------------------------------- between calls
@pytest.fixture
def kept(monkeypatch):
    monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)
    monkeypatch.setattr(keeper, "_tried", {"at": 0.0})
    gone, loaded = [], []
    monkeypatch.setattr(placement, "let_go", lambda held, base: gone.extend(h.model for h in held))
    monkeypatch.setattr(keeper, "_load", lambda m, base: loaded.append(m))
    return gone, loaded


def test_the_keeper_lets_a_split_model_go_when_a_game_starts(kept):
    gone, loaded = kept
    w = world(a=2200, b=900, held=[CMD_ON_A, ("split", "all", "1")], games={B: "a game"})
    did = keeper.step("u", seen=w, now=1000)
    assert gone == ["split"] and loaded == [] and "a game" in did[0]


def test_the_keeper_brings_the_command_model_back_only_into_free_room(kept):
    gone, loaded = kept
    keeper.step("u", seen=world(), now=1000)
    keeper.step("u", seen=world(), now=1010)                 # not hammered when a load fails
    assert loaded == ["cmd"]
    full = world(a=2000, b=2000, held=[("split", "all", "1")])
    keeper.step("u", seen=full, now=5000)
    assert loaded == ["cmd"] and gone == []                       # nothing pushed out for it


def test_a_device_whose_commands_go_to_a_hub_does_not_hold_the_model_ready(kept):
    """The Mac loaded the 5.6 GB command model again every half hour for commands
    the PC was answering (2026-12-25)."""
    _gone, loaded = kept
    assert keeper.step("u", seen=world(), now=1000, keep_ready=False) == [] and loaded == []


# ---------------------------------------------------------------- a command with no card
def test_a_command_no_card_can_take_is_saved_and_says_why():
    from assistant import engine
    from assistant.config import load_config
    from assistant.engine.state import EngineState
    from assistant.exceptions import GpuUnavailableError
    from assistant.intent.memory import get_memory
    said = "No graphics card can take the model now: a game is running"
    out = engine._parse_error_response(EngineState(raw_text="lunch then a walk", text="lunch then a walk",
                                                   source="test"), load_config(), GpuUnavailableError(said))
    assert out["message"].startswith(said) and "I saved this command" in out["message"]
    row = next(p for p in map(dict, get_memory().pending()) if p["id"] == out["pending_id"])
    assert row["reason"] == said
    get_memory().resolve_pending(out["pending_id"], "dismissed")


def test_a_helpers_card_counts_as_room_for_a_command(monkeypatch):
    from assistant.config import load_config
    from assistant.engine import llm
    from assistant.model_hosts import router, store
    monkeypatch.setattr(placement, "blocked", lambda m, base: "a game is running")
    monkeypatch.setattr(router, "plan", lambda m, base: [(store.LOCAL, base, {})])
    assert llm.unavailable(load_config()) == "a game is running"
    monkeypatch.setattr(router, "plan", lambda m, base: [(store.LOCAL, base, {}), ("h1", "http://h", {})])
    assert llm.unavailable(load_config()) == ""


def test_a_split_goes_by_what_a_split_was_seen_to_take():
    """It takes more than the same model on one card, so one that only just
    fitted by the one-card figure ran past a card's reserve."""
    cards = [{"id": i, "name": i, "kind": "nvidia", "total_mib": 16000, "free_mib": 6000} for i in "ab"]
    w = protocol.World(cards=cards, floor={"a": 1000, "b": 1000}, need=lambda m: 9500)
    assert protocol.plan(w, "m").where == "all"
    w.split = lambda m: 10500
    assert protocol.plan(w, "m").where == "none"
