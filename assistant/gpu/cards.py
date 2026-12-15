"""The graphics cards this computer has, read live.

NVIDIA only, through ``nvidia-smi`` — the one tool that reports per-card free
memory on every OS ollama runs on. A Mac (one GPU shared with the CPU) and a
computer with no NVIDIA card get ``[]`` and a ``kind()`` saying why, and every
caller treats ``[]`` as "nothing to choose".

A card that has fallen off the bus is not listed: nvidia-smi reports the ones
it can reach and complains on stderr about the rest, and a missing card is
exactly one that must not be sent work.
"""
from __future__ import annotations

import platform
import shutil
import subprocess
import threading
import time
from collections.abc import Callable

FIELDS = ("index", "uuid", "name", "memory.total", "memory.used", "memory.free",
          "temperature.gpu", "power.draw", "power.limit", "utilization.gpu")
KEYS = ("index", "uuid", "name", "total_mib", "used_mib", "free_mib",
        "temp_c", "power_w", "limit_w", "util")
MAX_AGE_S = 5.0

_cache: dict = {"at": 0.0, "cards": []}
_lock = threading.Lock()


def _num(text: str):
    text = text.strip()
    try:
        return round(float(text)) if "." in text else int(text)
    except ValueError:
        return None                                # "[N/A]", "[Unknown Error]"


def parse(out: str) -> list[dict]:
    """nvidia-smi's csv (noheader, nounits) -> one dict per card it reached."""
    cards = []
    for line in out.splitlines():
        cells = [c.strip() for c in line.split(",")]
        if len(cells) != len(FIELDS):
            continue
        card = dict(zip(KEYS, cells))
        for k in KEYS:
            if k not in ("uuid", "name"):
                card[k] = _num(card[k])
        if card["index"] is None or not card["uuid"].startswith("GPU-"):
            continue
        cards.append(card)
    return cards


def _smi() -> str:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ""
    try:
        got = subprocess.run([exe, f"--query-gpu={','.join(FIELDS)}",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return got.stdout or ""


def read(max_age: float = MAX_AGE_S, runner: Callable[[], str] | None = None) -> list[dict]:
    """The cards now, at most ``max_age`` seconds old. ``runner`` is a test's
    stand-in for nvidia-smi."""
    if runner is not None:
        return parse(runner())
    with _lock:
        if time.time() - _cache["at"] < max_age:
            return [dict(c) for c in _cache["cards"]]
    cards = parse(_smi())
    with _lock:
        _cache.update(at=time.time(), cards=cards)
    return [dict(c) for c in cards]


def kind(cards: list[dict] | None = None) -> str:
    """'nvidia' with cards to choose from; 'apple' on a Mac, whose one GPU
    ollama always uses; 'none' otherwise (the model runs on the CPU, or on a
    card nvidia-smi cannot see)."""
    if cards:
        return "nvidia"
    if platform.system() == "Darwin":
        return "apple"
    return "none"
