"""The GPU guard's rules: how much room each card keeps, which card a job tries
first, and when a busy card should pause background work.

These are the decisions a guard makes on a computer with more than one card,
written so the computer is DETECTED rather than described: the cards come from
the driver, the screen's card from the kernel and the driver, the preferred
card from the cards' own sizes, and every threshold from an environment
variable with a default. Nothing here names a card model, a port or an index.

Every function takes its readings as arguments, so a test runs them on invented
cards. `read()` is the one function that asks the driver (NVML, through ctypes;
no extra package), and `python -m assistant.gpu.guard status` prints what it
sees and what the rules conclude, changing nothing.

The rules:

  ROOM (floor). A card keeps MARGIN_MIB free; the card the screen is on keeps
  DESKTOP_MIB more; a card running a game (a graphics program of GAME_MIB or
  more that is not a model server) keeps GAME_MIB_FREE more; and the card that
  holds the app's own model keeps room for it when it is not loaded.

  ORDER. First fit wins: the preferred card (the largest, the faster of two
  the same size, unless MACALENDAR_GPU_PREFERRED names another) when it has PLENTY_MIB to spare over
  its floor; then the other cards that fit; then the preferred card on a tight
  fit. A card with a game on it goes after every card without one.

  SPLIT. A model split across cards is refused while any card has a game on it.

  GAME PAUSE. Background work on a card with a game pauses once the card has
  been busy (>= UTIL_BUSY %) or near its power limit (>= GAME_POWER of it) for
  GAME_SUSTAIN samples in a row, sooner than the ordinary SUSTAIN.

  MISSING. A card present at start-up and absent now is a fault: no new work
  starts until it is dealt with.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field

#: Processes that draw the desktop itself, not a game.
DESKTOP_PROCS = frozenset({"gnome-shell", "Xwayland", "Xorg", "mutter-x11-fram",
                           "kwin_wayland", "gnome-remote-de", "plasmashell", "sway"})
#: A desktop process holding at least this much on a card means the screen is there.
DESKTOP_SEEN_MIB = 128
PREFIX = "MACALENDAR_GPU_"


def _env(name: str, default, cast):
    raw = os.environ.get(PREFIX + name)
    if raw in (None, ""):
        return default
    try:
        return cast(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Limits:
    """Every threshold, each overridable as MACALENDAR_GPU_<NAME>."""
    margin_mib: int = 1024          # every card keeps this free
    desktop_mib: int = 1536         # the screen's card keeps this more
    game_mib: int = 768             # a graphics program this big is a game
    game_mib_free: int = 2048       # a card with a game keeps this more
    plenty_mib: int = 2048          # the preferred card goes first with this to spare
    app_model_mib: int = 6144       # room the app's own model needs when it is not loaded
    util_busy: int = 85             # % utilisation that counts as busy
    sustain: int = 12               # samples busy before ordinary work pauses
    game_sustain: int = 3           # samples busy before work beside a game pauses
    game_power: float = 0.85        # fraction of the power limit that counts as near it

    @classmethod
    def from_env(cls) -> Limits:
        base = cls()
        return cls(**{f: _env(f.upper(), getattr(base, f), type(getattr(base, f)))
                      for f in base.__dataclass_fields__})


@dataclass
class Card:
    """One card as the driver reports it. MiB and watts."""
    index: int
    total: int
    free: int
    util: int = 0
    power: float = 0.0
    limit: float = 0.0
    min_limit: float = 0.0          # the lowest power limit the card accepts
    slot: str = ""                  # PCI slot, as the kernel writes it


@dataclass
class Reading:
    cards: dict[int, Card]
    display: set[int] = field(default_factory=set)              # cards the screen is on
    games: dict[int, list[tuple[str, int]]] = field(default_factory=dict)   # card -> [(name, MiB)]


# -- which card is which ------------------------------------------------------------

def preferred(cards: dict[int, Card]) -> int | None:
    """The card work tries first: MACALENDAR_GPU_PREFERRED when it names a card
    that is there, else the one with the most memory, counted in whole GiB so
    two "16 GB" cards a few MiB apart tie; ties go to the higher power limit
    (the faster card), then the lower index."""
    if not cards:
        return None
    chosen = _env("PREFERRED", None, int)
    if chosen in cards:
        return chosen
    return min(cards, key=lambda i: (-round(cards[i].total / 1024), -cards[i].limit, i))


def missing(at_start: set[int], now: set[int]) -> list[int]:
    """Cards seen at start-up that the driver no longer reports."""
    return sorted(at_start - now)


def playing(r: Reading, i: int) -> str:
    """What game is on card i, in words ('' for none)."""
    return ", ".join(f"{n} {m / 1024:.1f} GB" for n, m in r.games.get(i, []))


# -- room ------------------------------------------------------------------------------

def floor_mib(r: Reading, i: int, lim: Limits, *, app_card: int | None = None,
              app_loaded: bool = True) -> int:
    """MiB card i keeps free (ROOM)."""
    room = lim.margin_mib
    if i in r.display:
        room += lim.desktop_mib
    if r.games.get(i):
        room += lim.game_mib_free
    if i == app_card and not app_loaded:
        room += lim.app_model_mib
    return room


def card_order(r: Reading, need_of: Callable[[int], int], lim: Limits,
               floor_of: Callable[[int], int] | None = None) -> list[int]:
    """Cards to try for a job needing need_of(i) MiB on card i, best first (ORDER).
    Cards it doesn't fit come last, so a 'why not' can still name them."""
    floor_of = floor_of or (lambda i: floor_mib(r, i, lim))
    first = preferred(r.cards)

    def key(i: int):
        spare = r.cards[i].free - need_of(i) - floor_of(i)
        if spare < 0:
            tier = 3
        elif i == first:
            tier = 0 if spare >= lim.plenty_mib else 2
        else:
            tier = 1
        return (bool(r.games.get(i)), tier, i)

    return sorted(r.cards, key=key)


def place(r: Reading, need: int, lim: Limits, *,
          floor_of: Callable[[int], int] | None = None,
          allowed: Callable[[int], bool] = lambda _i: True) -> tuple[int | None, str]:
    """The card a job of `need` MiB goes on, or None and why not."""
    floor_of = floor_of or (lambda i: floor_mib(r, i, lim))
    for i in card_order(r, lambda _i: need, lim, floor_of):
        if allowed(i) and r.cards[i].free - need >= floor_of(i):
            return i, ""
    free = ", ".join(f"card {i} {r.cards[i].free}" for i in sorted(r.cards))
    return None, f"needs {need} MiB on a card; free {free}"


def split_refused(r: Reading) -> str:
    """Why a model may not be split over the cards right now ('' when it may)."""
    busy = [f"card {i}: {playing(r, i)}" for i in sorted(r.cards) if r.games.get(i)]
    return "a game is running: " + "; ".join(busy) if busy else ""


# -- pausing beside a game -------------------------------------------------------------

def game_signs(r: Reading, lim: Limits, cards_with_jobs: set[int]) -> dict[int, str]:
    """{card: why} for each card with a game AND a job of ours that is busy or near
    its power limit in THIS sample."""
    out = {}
    for i, c in r.cards.items():
        if not r.games.get(i) or i not in cards_with_jobs:
            continue
        if c.util >= lim.util_busy:
            out[i] = f"card {i} busy while a game runs ({playing(r, i)})"
        elif c.limit and c.power >= lim.game_power * c.limit:
            out[i] = f"card {i} near its power limit while a game runs ({playing(r, i)})"
    return out


class GamePause:
    """Counts samples per card; says which cards' work to pause (GAME PAUSE)."""

    def __init__(self, lim: Limits):
        self.lim = lim
        self.runs: dict[int, int] = {}

    def step(self, r: Reading, cards_with_jobs: set[int]) -> dict[int, str]:
        now = game_signs(r, self.lim, cards_with_jobs)
        self.runs = {i: self.runs.get(i, 0) + 1 for i in now}
        return {i: why for i, why in now.items() if self.runs[i] >= self.lim.game_sustain}


# -- the driver ------------------------------------------------------------------------

_NVML = None
_PROC_STRIDE = 24               # sizeof(nvmlProcessInfo_t): pid, MiB, two ids


def _nvml():
    import ctypes
    global _NVML
    if _NVML is None:
        lib = ctypes.CDLL("libnvidia-ml.so.1")
        if lib.nvmlInit_v2() != 0:
            raise RuntimeError("NVML did not start")
        _NVML = lib
    return _NVML


def read(desktop_procs: frozenset[str] = DESKTOP_PROCS, lim: Limits | None = None) -> Reading:
    """The cards, the screen's card and any game, from the NVIDIA driver.

    The screen's card is the one the desktop draws on (a desktop process holding
    DESKTOP_SEEN_MIB there) or one the kernel shows a connected screen on
    (`cards.displays`). A game is any other graphics process of game_mib or more
    that is neither a compute process nor a model server."""
    import ctypes

    class Mem(ctypes.Structure):
        _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
                    ("used", ctypes.c_ulonglong)]

    class Util(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    class Pci(ctypes.Structure):
        _fields_ = [("busIdLegacy", ctypes.c_char * 16), ("domain", ctypes.c_uint),
                    ("bus", ctypes.c_uint), ("device", ctypes.c_uint),
                    ("pciDeviceId", ctypes.c_uint), ("pciSubSystemId", ctypes.c_uint),
                    ("busId", ctypes.c_char * 32)]

    from assistant.gpu.cards import _slot

    lim = lim or Limits.from_env()
    lib = _nvml()
    n = ctypes.c_uint()
    lib.nvmlDeviceGetCount_v2(ctypes.byref(n))
    cards, handles = {}, []
    for i in range(n.value):
        h = ctypes.c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) != 0:
            continue
        handles.append((i, h))
        mem, util, pci = Mem(), Util(), Pci()
        power, limit, lo, hi = (ctypes.c_uint() for _ in range(4))
        lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(mem))
        lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(util))
        lib.nvmlDeviceGetPowerUsage(h, ctypes.byref(power))
        lib.nvmlDeviceGetEnforcedPowerLimit(h, ctypes.byref(limit))
        lib.nvmlDeviceGetPowerManagementLimitConstraints(h, ctypes.byref(lo), ctypes.byref(hi))
        slot = (_slot(pci.busId.decode(errors="ignore"))
                if lib.nvmlDeviceGetPciInfo_v3(h, ctypes.byref(pci)) == 0 else "")
        cards[i] = Card(index=i, total=mem.total >> 20, free=mem.free >> 20, util=util.gpu,
                        power=power.value / 1000, limit=limit.value / 1000,
                        min_limit=lo.value / 1000, slot=slot)

    desk: dict[int, int] = {}
    games: dict[int, list[tuple[str, int]]] = {}
    compute: set[int] = set()
    for fn_name, graphics in (("nvmlDeviceGetComputeRunningProcesses_v3", False),
                              ("nvmlDeviceGetGraphicsRunningProcesses_v3", True)):
        for i, h in handles:
            count = ctypes.c_uint(128)
            buf = ctypes.create_string_buffer(128 * _PROC_STRIDE)
            if getattr(lib, fn_name)(h, ctypes.byref(count), buf) != 0:
                continue
            for k in range(count.value):
                o = k * _PROC_STRIDE
                pid = int.from_bytes(buf.raw[o:o + 4], "little")
                mib = int.from_bytes(buf.raw[o + 8:o + 16], "little") >> 20
                if mib >= 1 << 40:              # "not available"
                    mib = 0
                if not graphics:
                    compute.add(pid)
                    continue
                name, cgroup = _proc(pid)
                if name in desktop_procs:
                    desk[i] = desk.get(i, 0) + mib
                elif mib >= lim.game_mib and pid not in compute and "ollama" not in cgroup:
                    games.setdefault(i, []).append((name, mib))

    display = {i for i, m in desk.items() if m >= DESKTOP_SEEN_MIB}
    try:
        from assistant.gpu.cards import displays
        screen = displays()
        display |= {i for i, c in cards.items() if c.slot and c.slot in screen}
    except Exception:  # noqa: BLE001 — the driver's view alone still counts
        pass
    return Reading(cards=cards, display=display, games=games)


def _proc(pid: int) -> tuple[str, str]:
    try:
        with open(f"/proc/{pid}/comm") as f:
            name = f.read().strip()
        with open(f"/proc/{pid}/cgroup") as f:
            return name, f.read()
    except OSError:
        return "", ""


def status() -> str:
    """What the guard sees and concludes, in a few lines. Reads; changes nothing."""
    lim = Limits.from_env()
    try:
        r = read(lim=lim)
    except Exception as e:  # noqa: BLE001
        return f"no NVIDIA driver reading: {e}"
    first = preferred(r.cards)
    lines = []
    for i, c in sorted(r.cards.items()):
        tags = [t for t, on in (("preferred", i == first), ("screen", i in r.display),
                                (f"game: {playing(r, i)}", bool(r.games.get(i)))) if on]
        lines.append(f"card {i}: {c.free}/{c.total} MiB free, floor {floor_mib(r, i, lim)} MiB, "
                     f"{c.power:.0f}/{c.limit:.0f} W (min {c.min_limit:.0f})"
                     + (f"  [{', '.join(tags)}]" if tags else ""))
    order = card_order(r, lambda _i: 0, lim)
    lines.append(f"order for a small job: {order}")
    refused = split_refused(r)
    lines.append("split across cards: " + (f"refused, {refused}" if refused else "allowed"))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["status"]:
        sys.exit("usage: python -m assistant.gpu.guard status")
    print(status())
