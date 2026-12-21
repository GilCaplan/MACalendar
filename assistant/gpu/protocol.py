"""The one protocol for every model call on this computer's graphics cards.

Agreed with Gil on 2026-12-21, after five separate pieces had each been deciding
part of it. This module DECIDES and touches nothing: it is given what the
computer has right now (`World`) and answers where one model goes (`Plan`).
`placement.py` reads the world, carries the plan out and remembers what was
measured; `keeper.py` applies the same rules between calls.

FITS. A model fits when ALL of it can be in graphics memory with every card's
reserve still free: its file, the context memory for its one fixed context
size, and working room. One layer in ordinary memory is "does not fit": a
language model never runs on the processor.

  reserve   MARGIN_MIB on every card, more on the screen's card, more again on
            a card with a game on it (`guard.Limits`, the guard's own numbers)
  context   one size per model for the whole app (`context_for`). Ollama takes
            the memory when it loads the model, so it does not grow with the
            conversation, and asking for another size would reload the model

WHERE, first that fits:
  1. where it is already loaded, unless a game has come to that card and its
     reserve is gone (a split model leaves; one on a card with no game stays)
  2. one card: without a game first, then one the command model is not on,
     then one without the screen, then the roomiest
  3. split over all the cards, each with room for ITS OWN share
  4. the same after letting go of loaded models, the least recently used
     first and the command model last
  5. a device that shares the computer's memory (an integrated GPU, an Apple
     chip)
  6. nowhere: the reason, in words. The caller queues or says so.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.gpu.cards import RESTART

#: a context size for a model nobody gave one
DEFAULT_CONTEXT = 8192
#: working room beside the file and the context: the compute buffers
WORK_MIB = 512
WORK_PART = 0.10
#: a model's context memory when its description does not say: a part of its file
UNKNOWN_KV_PART = 0.15


@dataclass(frozen=True)
class Held:
    """A model in memory. ``where`` is a device id, or "all" for a split (and
    for one nobody could find). ``last`` orders them by use."""
    model: str
    where: str
    last: str = ""
    parts: tuple[tuple[str, int], ...] = ()             # MiB on each device, as the driver says

    def on(self, cards: list[dict]) -> set[str]:
        """The devices it is on: as seen, else the one named, else any."""
        if self.parts:
            return {i for i, _m in self.parts}
        return {c["id"] for c in cards if self.where in ("all", c["id"])}


@dataclass
class World:
    cards: list[dict]                                   # cards.read()
    floor: dict[str, int] = field(default_factory=dict)       # device id -> MiB kept free
    games: dict[str, str] = field(default_factory=dict)       # device id -> what is playing
    held: list[Held] = field(default_factory=list)
    off: set[str] = field(default_factory=set)
    need: Callable[[str], int] = lambda m: 0            # MiB for a model, 0 unknown
    command: str = ""                                   # the model your commands use
    split: Callable[[str], int] | None = None           # MiB a split of it was seen to take, 0 unknown

    def split_need(self, model: str) -> int:
        """A split takes more than the same model on one card: every card has
        working room of its own (a 9 GB model took 1.3 GB more on two). Not added
        to the first guess, which for a large model already covers it: that would
        send the command model away for nothing."""
        return (self.split(model) if self.split else 0) or self.need(model)


@dataclass(frozen=True)
class Plan:
    where: str                                          # device id | "all" | "none"
    why: str
    evict: tuple[Held, ...] = ()
    shares: tuple[tuple[str, int], ...] = ()            # a split: (device id, MiB)


# ------------------------------------------------------------------ how much
def kv_mib(info: dict, ctx: int) -> int | None:
    """The context memory a model takes at ``ctx`` tokens, from its own
    description (`/api/show` model_info); None when that does not say.

    Not every layer keeps a context: a hybrid keeps one on every nth layer
    only, and a sliding-window layer keeps at most its window. Counting every
    layer in full said 4 GB for a model that takes 1."""
    arch = info.get("general.architecture")
    get = lambda k: info.get(f"{arch}.{k}")             # noqa: E731
    layers, heads, kv_heads = get("block_count"), get("attention.head_count"), get("attention.head_count_kv")
    if not (isinstance(layers, int) and layers > 0 and heads):
        return None
    each = kv_heads if isinstance(kv_heads, list) else [kv_heads or heads] * layers
    if any(not isinstance(n, int) for n in each):
        return None
    head = heads if isinstance(heads, int) else max(heads)
    key = get("attention.key_length") or (get("embedding_length") or 0) // max(1, head)
    value = get("attention.value_length") or key
    if not key:
        return None
    every = get("full_attention_interval") or 1
    slides, window = get("attention.sliding_window_pattern"), get("attention.sliding_window")
    small = (get("attention.key_length_swa") or key) + (get("attention.value_length_swa") or value)
    total = 0
    for i, n in enumerate(each[:layers]):
        if every > 1 and (i + 1) % every:
            continue
        if isinstance(slides, list) and window and i < len(slides) and slides[i]:
            total += min(ctx, window) * n * small * 2
        else:
            total += ctx * n * (key + value) * 2        # 16-bit numbers
    return total // 2**20


def need_mib(size_bytes: int, info: dict | None, ctx: int) -> int:
    """All a model needs on the cards: file, context, working room."""
    file = size_bytes / 2**20
    kv = kv_mib(info, ctx) if info else None
    if kv is None:
        kv = file * UNKNOWN_KV_PART
    return int(file * (1 + WORK_PART) + kv + WORK_MIB)


def gb(mib: int) -> str:
    return f"{max(0, mib) / 1024:.1f} GB"


# ------------------------------------------------------------------ where
def _split_cards(w: World) -> list[dict]:
    return [c for c in w.cards if c.get("kind") == "nvidia" and c.get("usable", True)]


def _off(w: World) -> bool:
    """A device a split would use is switched off."""
    return any(c["id"] in w.off for c in w.cards if c.get("usable", True))


def split_shares(w: World, need: int, free: dict[str, int]) -> list[tuple[str, int]] | None:
    """Each card's part of a model split over all of them, or None when it may
    not be. Ollama divides by free memory, so the parts are worked out the same
    way, and EACH must leave its card's reserve: 12 GB on one card and 2 GB on
    the other is not 7 and 7."""
    cards = _split_cards(w)
    if len(cards) < 2 or _off(w):
        return None
    total = sum(max(0, free[c["id"]]) for c in cards)
    if not total:
        return None
    parts = [(c["id"], need * max(0, free[c["id"]]) // total) for c in cards]
    return parts if all(free[i] - part >= w.floor.get(i, 0) for i, part in parts) else None


def unsafe(w: World, h: Held) -> str:
    """Why a loaded model must leave where it is, or "": its card was switched
    off, or a game came to it. Nothing else moves a model: loading is slow."""
    on = h.on(_split_cards(w) if h.where == "all" else w.cards)
    for c in w.cards:
        if c["id"] in on and c["id"] in w.off:
            return f"{c['name']} was switched off"
    for c in w.cards:
        i = c["id"]
        if i in on and i in w.games and (c.get("free_mib") or 0) < w.floor.get(i, 0):
            return f"{w.games[i]} is running on {c['name']} and the model leaves it too little room"
    return ""


def _freed(w: World, free: dict[str, int], h: Held) -> dict[str, int]:
    """Free memory once ``h`` is let go."""
    out, need = dict(free), w.need(h.model)
    if h.parts:
        for i, m in h.parts:
            if i in out:
                out[i] += m
        return out
    if h.where in out:
        out[h.where] += need
    elif h.where == "all":
        cards = _split_cards(w)
        # its part on each card: what is used there beside the models known to be there
        alone = {c["id"]: sum(w.need(x.model) for x in w.held if x.where == c["id"]) for c in cards}
        used = {c["id"]: max(0, (c.get("total_mib") or 0) - (c.get("free_mib") or 0) - alone[c["id"]])
                for c in cards}
        total = sum(used.values()) or 1
        for i, u in used.items():
            out[i] += need * u // total
    return out


def _fit(w: World, model: str, need: int, free: dict[str, int], choice: str, held: list[Held]) -> Plan | None:
    """One card, else a split, for ``need`` MiB with ``free`` on each device."""
    names = {c["id"]: c["name"] for c in w.cards}
    home = {h.where for h in held if h.model == w.command and model != w.command}

    def order(c: dict):
        i = c["id"]
        return (i in w.games, i in home, bool(c.get("display")), w.floor.get(i, 0) - free[i])
    singles = [c for c in w.cards if not c.get("integrated") and not c.get("base") and c["id"] not in w.off
               and c.get("usable", True) and choice in ("auto", c["id"])
               and free[c["id"]] - need >= w.floor.get(c["id"], 0)]
    if choice != "all" and singles:
        c = min(singles, key=order)
        return Plan(c["id"], f"fits on {c['name']} (needs {gb(need)}, {gb(free[c['id']])} free)")
    if choice in ("auto", "all"):
        parts = split_shares(w, w.split_need(model), free)
        if parts:
            said = " + ".join(f"{gb(p)} on {names[i]}" for i, p in parts)
            lead = "you chose a split" if choice == "all" else "too big for one card"
            return Plan("all", f"{lead}: {said}", shares=tuple(parts))
    return None


def plan(w: World, model: str, choice: str = "auto") -> Plan:
    """Where ``model`` runs now. ``choice`` is the person's: "auto", a device
    id, or "all" for a split. One that cannot be followed says why and the
    automatic order is used."""
    need = w.need(model)
    names = {c["id"]: c["name"] for c in w.cards}
    lead = ""
    if choice not in ("auto", "all"):
        c = next((c for c in w.cards if c["id"] == choice), None)
        if c is None:
            lead, choice = "the device you chose isn't connected, so ", "auto"
        elif not c.get("usable", True):
            lead, choice = f"{c['name']} can't be used here ({c.get('why')}), so ", "auto"
        elif choice in w.off:
            lead, choice = f"{c['name']} is switched off, so ", "auto"
        elif c.get("base"):
            return Plan(choice, f"you chose {c['name']}")
    if choice == "all" and _off(w):
        lead, choice = "a split would use a card you switched off, so ", "auto"

    free = {c["id"]: c.get("free_mib") or 0 for c in w.cards}
    held, leaving = list(w.held), []
    for h in [h for h in held if h.model == model]:
        elsewhere = choice != "auto" and h.where != choice
        switched_off = h.where in w.off or (h.where == "all" and _off(w))
        why = unsafe(w, h)
        if not elsewhere and not switched_off and not why:
            on = "" if h.where == "all" else f" on {names.get(h.where, h.where)}"
            return Plan(h.where, lead + "already loaded" + on, tuple(leaving))
        leaving.append(h)
        held.remove(h)
        free = _freed(w, free, h)

    if not need:                        # its size could not be read: nothing can be promised
        return Plan("none", lead + f"the size of {model} could not be read")

    # -- as things are, then letting go of what is loaded, one at a time
    others = sorted(held, key=lambda h: (h.model == w.command, h.last))
    for n in range(len(others) + 1):
        if n:
            free = _freed(w, free, others[n - 1])
            held = [h for h in held if h is not others[n - 1]]
        got = _fit(w, model, need, free, choice, held)
        if got:
            gone = leaving + _needed(w, model, need, choice, others[:n], held, leaving)
            return Plan(got.where, lead + got.why, tuple(gone), got.shares)
    for c in w.cards:
        if (c.get("integrated") or c.get("base")) and c["id"] not in w.off and c.get("usable", True) \
                and (c.get("base") or (c.get("free_mib") or 0) >= need + w.floor.get(c["id"], 0)):
            return Plan(c["id"], lead + f"{c['name']} shares the computer's memory and has room", tuple(leaving))
    if choice != "auto":
        there = "the cards together" if choice == "all" else names[choice]
        auto = plan(w, model)
        if auto.where != "none":
            return Plan(auto.where, f"it doesn't fit on {there} now, so {auto.why}", auto.evict, auto.shares)
    return Plan("none", lead + why_not(w, model, need))


def _needed(w: World, model: str, need: int, choice: str, gone: list[Held], held: list[Held],
            leaving: list[Held]) -> list[Held]:
    """Of the models let go in turn, those that really had to be: one on a
    card the model does not go to in the end is kept."""
    keep = list(gone)
    for h in gone:
        rest = [x for x in keep if x is not h]
        free = {c["id"]: c.get("free_mib") or 0 for c in w.cards}
        for x in [*leaving, *rest]:
            free = _freed(w, free, x)
        if _fit(w, model, need, free, choice, held):
            keep = rest
    return keep


def why_not(w: World, model: str, need: int) -> str:
    """Why nothing can run ``model`` now, as a person is told it."""
    cards = [c for c in w.cards if c.get("usable", True)]
    if not cards:
        stopped = next((c for c in w.cards if c.get("why") == RESTART), None)
        return f"{stopped['name']} {RESTART}" if stopped else "no graphics card is answering"
    on = [c for c in cards if c["id"] not in w.off]
    if not on:
        return "every graphics card is switched off in Settings ▸ GPU"
    free = ", ".join(f"{c['name']} has {gb((c.get('free_mib') or 0) - w.floor.get(c['id'], 0))} to spare" for c in on)
    said = f"{model} needs {gb(need)} and {free}"
    if w.games:
        said += f" ({', '.join(sorted(set(w.games.values())))} is running)"
    return said
