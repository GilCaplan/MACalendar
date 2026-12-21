"""What the NVIDIA driver says of the cards: how full, which one the screen is on,
whether a game is running, and which process holds what. And the RESERVE each
card keeps free, which `protocol.py` plans by.

The computer is DETECTED, never described: nothing here names a card model or
an index, and every threshold is an environment variable with a default.
`python -m assistant.gpu.guard status` prints what it sees and changes nothing.

  RESERVE. A card keeps MARGIN_MIB free; the card the screen is on keeps
  DESKTOP_MIB more; a card running a game (a graphics program of GAME_MIB or
  more that is not a model server) keeps GAME_MIB_FREE more.
"""
from __future__ import annotations

import os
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
    computing: dict[int, dict[int, int]] = field(default_factory=dict)      # card -> {pid: MiB}


def playing(r: Reading, i: int) -> str:
    """What game is on card i, in words ('' for none)."""
    return ", ".join(f"{n} {m / 1024:.1f} GB" for n, m in r.games.get(i, []))


# -- room ------------------------------------------------------------------------------

def floor_mib(r: Reading, i: int, lim: Limits) -> int:
    """MiB card i keeps free (RESERVE)."""
    return (lim.margin_mib + (lim.desktop_mib if i in r.display else 0)
            + (lim.game_mib_free if r.games.get(i) else 0))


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
    computing: dict[int, dict[int, int]] = {}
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
                    computing.setdefault(i, {})[pid] = mib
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
    return Reading(cards=cards, display=display, games=games, computing=computing)


def _proc(pid: int) -> tuple[str, str]:
    try:
        with open(f"/proc/{pid}/comm") as f:
            name = f.read().strip()
        with open(f"/proc/{pid}/cgroup") as f:
            return name, f.read()
    except OSError:
        return "", ""


def status() -> str:
    """What is seen, a line a card. Reads; changes nothing."""
    lim = Limits.from_env()
    try:
        r = read(lim=lim)
    except Exception as e:  # noqa: BLE001
        return f"no NVIDIA driver reading: {e}"
    lines = []
    for i, c in sorted(r.cards.items()):
        tags = [t for t, on in (("screen", i in r.display),
                                (f"game: {playing(r, i)}", bool(r.games.get(i)))) if on]
        lines.append(f"card {i}: {c.free}/{c.total} MiB free, floor {floor_mib(r, i, lim)} MiB, "
                     f"{c.power:.0f}/{c.limit:.0f} W (min {c.min_limit:.0f})"
                     + (f"  [{', '.join(tags)}]" if tags else ""))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["status"]:
        sys.exit("usage: python -m assistant.gpu.guard status")
    print(status())
