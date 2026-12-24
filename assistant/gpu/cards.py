"""The devices a model can run on, on THIS computer, read live.

Gil, 2026-12-15: "also support the integrated cpu and other types of gpu's
or cpu's" — and every reading is this computer's own: a phone, a Mac and a PC
each choose for their own hardware, and none of it changes which device reads
a command.

    kind      how it was found        what drives it
    nvidia    nvidia-smi              CUDA
    amd       /sys/class/drm (Linux)  ROCm when this ollama has it, else Vulkan
    intel     /sys/class/drm (Linux)  Vulkan
    apple     a Mac on Apple silicon  Metal (one GPU, always used)
    cpu       always                  never a language model

Discrete and integrated are both listed; an integrated GPU's memory is the
computer's RAM, so its free memory is what the RAM has free. A device the
installed ollama cannot drive (no Vulkan in this build, no driver file) is
listed with the reason and cannot be chosen; so is a Vulkan device beside a
graphics card, because the one model server drives one of the two (`ollama.py`).

A card that has fallen off the bus is not listed: none of the readers can
reach it, and a missing card is exactly one that must not be sent work.
"""
from __future__ import annotations

import glob
import os
import platform
import shutil
import subprocess
import threading
import time
from collections.abc import Callable

FIELDS = ("index", "uuid", "name", "memory.total", "memory.used", "memory.free",
          "temperature.gpu", "power.draw", "power.limit", "utilization.gpu", "pci.bus_id")
KEYS = ("index", "uuid", "name", "total_mib", "used_mib", "free_mib",
        "temp_c", "power_w", "limit_w", "util", "pci")
MAX_AGE_S = 5.0
VENDORS = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}
#: An AMD GPU with this little memory of its own is the one built into the
#: processor (an APU's carve-out is 512 MB–2 GB; a discrete card has more).
APU_VRAM_MIB = 2048
ICDS = {"amd": "radeon_icd", "intel": "intel_icd"}
ICD_DIRS = ("/usr/share/vulkan/icd.d", "/etc/vulkan/icd.d")

_cache: dict = {"at": 0.0, "devices": []}
_lock = threading.Lock()


def _num(text):
    text = str(text).strip()
    try:
        return round(float(text)) if "." in text else int(text)
    except ValueError:
        return None                                # "[N/A]", "[Unknown Error]"


# -- NVIDIA ---------------------------------------------------------------------

def parse(out: str) -> list[dict]:
    """nvidia-smi's csv (noheader, nounits) -> one device per card it reached."""
    cards = []
    for line in out.splitlines():
        cells = [c.strip() for c in line.split(",")]
        # without the bus id too: a reading taken before it was asked for
        if len(cells) not in (len(FIELDS), len(FIELDS) - 1):
            continue
        card = dict(zip(KEYS, cells))
        for k in KEYS:
            if k in card and k not in ("uuid", "name", "pci"):
                card[k] = _num(card[k])
        if card["index"] is None or not card["uuid"].startswith("GPU-"):
            continue
        slot = _slot(card.pop("pci", ""))
        if slot:
            card["slot"] = slot
        card.update(id=card["uuid"], kind="nvidia", integrated=False, backend="cuda",
                    usable=True, why="", ordinal=len(cards))
        cards.append(card)
    return cards


def number(card: dict) -> int:
    """The number a program gives this card: CUDA counts only the cards that answer.
    nvidia-smi keeps a dead card's place, so with card 0 off the bus the one left was
    asked for as 1 and every load failed (2026-12-24)."""
    return int(card.get("ordinal", card["index"]))


def _slot(bus_id: str) -> str:
    """nvidia-smi's "00000000:02:00.0" as the kernel writes it, "0000:02:00.0"."""
    dom, _, rest = bus_id.strip().partition(":")
    try:
        return f"{int(dom, 16):04x}:{rest.lower()}" if rest else ""
    except ValueError:
        return ""


def displays(root: str = "/sys/class/drm") -> set[str]:
    """The PCI slots of the cards a screen is plugged into (Linux).

    Gil, 2026-12-20: the app's own work goes first to "what the dp is
    connected to". The kernel lists every output as cardN-<connector>, a link
    to a folder INSIDE its card's (cardN/cardN-DP-1), with a status of
    "connected" when a screen is on it; the card's own device link is the PCI
    slot. Empty where there are no such files (a Mac, Windows), which reads as
    "no card known to drive the screen"."""
    found = set()
    for out in glob.glob(os.path.join(root, "card[0-9]*-*")):
        if _read(os.path.join(out, "status")) == "connected":
            card = os.path.dirname(os.path.realpath(out))
            found.add(os.path.basename(os.path.realpath(os.path.join(card, "device"))))
    return found


def _smi(fields: tuple[str, ...] = FIELDS) -> str:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ""
    try:
        got = subprocess.run([exe, f"--query-gpu={','.join(fields)}",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return got.stdout or ""


#: said of a card the driver has given up on
RESTART = "stopped working, restart the computer to get it back"


def _given_up() -> set[int]:
    """The cards the driver says nothing can use until a reset or a reboot.

    One card that falls off the bus takes the others with it: they still answer
    nvidia-smi with their memory free, but no program can start on them, and a
    model sent there ran on the processor (2026-12-21). Asked on its own: an
    older driver does not know the field and would refuse the whole question."""
    out = _smi(("index", "gpu_recovery_action"))
    said = [line.split(",") for line in out.splitlines()]
    return {int(c[0]) for c in said
            if len(c) == 2 and c[0].strip().isdigit() and c[1].strip() in ("Reboot", "Reset")}


# -- AMD and Intel, from the kernel's own files (Linux) -------------------------

def _read(path: str) -> str:
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def _mib(path: str):
    v = _num(_read(path))
    return None if v is None else v // 2**20


def _pci_name(slot: str, kind: str, integrated: bool) -> str:
    """'AMD <model>' from lspci's line, or a plain description without it."""
    exe = shutil.which("lspci")
    if exe:
        try:
            out = subprocess.run([exe, "-s", slot], capture_output=True, text=True,
                                 timeout=2).stdout
            # "0a:00.0 VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] Model (rev c1)"
            name = out.split(": ", 1)[1].split(" (rev")[0].strip() if ": " in out else ""
            if "]" in name:
                name = name.rsplit("]", 1)[1].strip()
            if name:
                return f"{'AMD' if kind == 'amd' else 'Intel'} {name}"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return f"{'AMD' if kind == 'amd' else 'Intel'} {'integrated ' if integrated else ''}graphics"


def ram_available_mib() -> int | None:
    for line in _read("/proc/meminfo").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    return None


def ollama_lib() -> str | None:
    """The folder holding the installed ollama's GPU backends (cuda_*, rocm,
    vulkan), found next to its binary."""
    from assistant.host.supervisor import ollama_path
    exe = ollama_path()
    if not exe:
        return None
    real = os.path.realpath(exe)
    for cand in (os.path.join(os.path.dirname(os.path.dirname(real)), "lib", "ollama"),
                 os.path.join(os.path.dirname(real), "lib", "ollama")):
        if os.path.isdir(cand):
            return cand
    return None


def _icd(kind: str) -> str | None:
    for d in ICD_DIRS:
        got = sorted(glob.glob(os.path.join(d, ICDS[kind] + "*.json")))
        if got:
            return got[0]
    return None


def sysfs(root: str = "/sys/class/drm", lib: str | None = "", icd=None,
          ram=None) -> list[dict]:
    """AMD and Intel GPUs, discrete and integrated (NVIDIA is nvidia-smi's).
    ``lib``, ``icd`` and ``ram`` are tests' stand-ins for the ollama install,
    the Vulkan driver files and the free RAM."""
    lib = ollama_lib() if lib == "" else lib
    icd = icd or _icd
    ram = ram or ram_available_mib
    seen, found = set(), []
    for card in sorted(glob.glob(os.path.join(root, "card[0-9]*"))):
        dev = os.path.join(card, "device")
        kind = VENDORS.get(_read(os.path.join(dev, "vendor")))
        slot = os.path.basename(os.path.realpath(dev))
        if kind not in ("amd", "intel") or slot in seen:
            continue
        seen.add(slot)
        vram = _mib(os.path.join(dev, "mem_info_vram_total"))
        hint = _read(os.path.join(dev, "product_name"))
        if kind == "amd":
            integrated = vram is None or vram <= APU_VRAM_MIB
            label = hint or _pci_name(slot, kind, integrated)
        else:
            # product_name is amdgpu's file; i915 and xe have none, so an Arc
            # card is told from its PCI name, not from a file that is never there.
            label = hint or _pci_name(slot, kind, False)
            integrated = not any(w in label for w in ("Arc", "DG2", "Battlemage"))
            if integrated and label.endswith(" graphics"):
                label = "Intel integrated graphics"
        d = {"id": f"{kind}-{slot}", "uuid": f"{kind}-{slot}", "kind": kind, "slot": slot,
             "integrated": integrated, "name": label,
             "temp_c": None, "power_w": None}
        if integrated:
            gtt = _mib(os.path.join(dev, "mem_info_gtt_total"))
            d["total_mib"] = ((vram or 0) + (gtt or 0)) or None
            free = ram()
            d["free_mib"] = (min(free, d["total_mib"]) if free is not None and d["total_mib"]
                             else free)
        else:
            used = _mib(os.path.join(dev, "mem_info_vram_used"))
            d["total_mib"] = vram
            d["free_mib"] = None if vram is None or used is None else vram - used
        hw = sorted(glob.glob(os.path.join(dev, "hwmon", "hwmon*")))
        if hw:
            t = _num(_read(os.path.join(hw[0], "temp1_input")))
            p = _num(_read(os.path.join(hw[0], "power1_average"))
                     or _read(os.path.join(hw[0], "power1_input")))
            d["temp_c"] = None if t is None else t // 1000
            # An integrated GPU's sensor reads the whole processor package
            # (57 W "on the iGPU" while it idled, 2026-12-15): not its own.
            d["power_w"] = None if p is None or integrated else round(p / 1e6)
        d["util"] = _num(_read(os.path.join(dev, "gpu_busy_percent")))
        found.append(d)
    # Which of its vendor's devices it is, in PCI order: Vulkan and ROCm both
    # number a vendor's devices that way. The cardN names follow probe order
    # (and sort card10 before card2), so the order is the slot's.
    found.sort(key=lambda x: x["slot"])
    for kind in ("amd", "intel"):
        for n, d in enumerate(x for x in found if x["kind"] == kind):
            d["index"] = n
    for d in found:
        _how(d, lib, icd)
    return found


def _how(d: dict, lib: str | None, icd) -> None:
    """What drives this device in the installed ollama, or why nothing can."""
    backends = set(os.listdir(lib)) if lib and os.path.isdir(lib) else set()
    if d["kind"] == "amd" and not d["integrated"] and any(b.startswith("rocm") for b in backends):
        d.update(backend="rocm", usable=True, why="")
        return
    if "vulkan" not in backends:
        d.update(backend="vulkan", usable=False, why="the installed Ollama has no Vulkan support")
    elif not icd(d["kind"]):
        d.update(backend="vulkan", usable=False,
                 why=f"no Vulkan driver for {d['kind'].upper()} is installed")
    else:
        d.update(backend="vulkan", usable=True, why="")


# -- Apple and the processor -------------------------------------------------------

def _sysctl(key: str) -> str:
    try:
        return subprocess.run(["sysctl", "-n", key], capture_output=True, text=True,
                              timeout=2).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def apple() -> list[dict]:
    """A Mac on Apple silicon: one GPU, sharing the computer's memory, which
    the ordinary ollama always uses — so it is chosen, never pinned."""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return []
    total = _num(_sysctl("hw.memsize"))
    return [{"id": "apple", "uuid": "apple", "kind": "apple", "integrated": True, "index": 0,
             "name": (_sysctl("machdep.cpu.brand_string") or "Apple silicon") + " GPU",
             "total_mib": None if total is None else total // 2**20, "free_mib": None,
             "temp_c": None, "power_w": None,
             "backend": "metal", "usable": True, "why": "", "base": True}]


def cpu() -> dict:
    """The processor: every model can run on it (slowly), on any computer."""
    name = ""
    for line in _read("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            name = line.split(":", 1)[1].strip()
            break
    if not name and platform.system() == "Darwin":
        name = _sysctl("machdep.cpu.brand_string")
    total = None
    for line in _read("/proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            total = int(line.split()[1]) // 1024
    if total is None and platform.system() == "Darwin":
        b = _num(_sysctl("hw.memsize"))
        total = None if b is None else b // 2**20
    try:
        load = round(os.getloadavg()[0] / (os.cpu_count() or 1) * 100)
    except (OSError, AttributeError):                 # Windows has no load average
        load = None
    return {"id": "cpu", "kind": "cpu", "name": name or platform.processor() or "Processor",
            "cores": os.cpu_count(), "total_mib": total, "free_mib": ram_available_mib(),
            "util": None if load is None else min(load, 100)}


#: the libraries the one server uses when any device has them
STRONG = ("cuda", "rocm", "metal")


def _one_server(devices: list[dict]) -> list[dict]:
    """The one model server drives the graphics cards by their own library, and
    then no Vulkan device: with both it would see every card twice."""
    if any(d["backend"] in STRONG and d["usable"] for d in devices):
        for d in devices:
            if d["backend"] not in STRONG and d["usable"]:
                d.update(usable=False, why="models run on this computer's graphics card instead")
    return devices


# -- all of them -----------------------------------------------------------------------

def read(max_age: float = MAX_AGE_S, runner: Callable[[], str] | None = None) -> list[dict]:
    """Every GPU this computer has, at most ``max_age`` seconds old: NVIDIA,
    AMD, Intel, Apple. ``runner`` is a test's stand-in for nvidia-smi (and
    then only NVIDIA is read)."""
    if runner is not None:
        return parse(runner())
    with _lock:
        if time.time() - _cache["at"] < max_age:
            return [dict(c) for c in _cache["devices"]]
    devices = parse(_smi())
    if platform.system() == "Linux":
        try:
            devices += sysfs()
        except Exception:
            pass
    devices = _one_server(devices + apple())
    if any(d.get("kind") == "nvidia" for d in devices):
        gone = _given_up()
        for d in devices:
            if d.get("kind") == "nvidia" and d["index"] in gone:
                d.update(usable=False, why=RESTART)
    if platform.system() == "Linux":
        try:
            screen = displays()
        except Exception:
            screen = set()
        for d in devices:
            d["display"] = d.get("slot") in screen
    with _lock:
        _cache.update(at=time.time(), devices=devices)
    return [dict(c) for c in devices]


def forget() -> None:
    """The next read is a fresh one."""
    with _lock:
        _cache["at"] = 0.0


def kind(cards: list[dict] | None = None) -> str:
    """'gpu' when this computer has a GPU to choose; 'none' otherwise."""
    return "gpu" if cards else "none"
