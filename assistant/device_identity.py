"""Which machine this is, by the name a person knows it by.

`source` (`mac` | `ios` | `test`) is a ROUTING category: it labels the trace,
the vocabulary corrections and the command memory, and it must not change.
Display code used to turn it into a name — "not ios" became "Mac" — so a Linux
PC hub showed every command it read as done by "Mac" (TASKS item 62). Names
come from here instead:

* this machine: `device.name` / `device.platform` in config.yaml when someone
  set them (the installer's question or Settings ▸ Server), otherwise
  AUTOMATIC — the ComputerName on macOS, the host name elsewhere, and the
  platform the OS reports. Nothing to set, so an unattended install works.
* another device: the label it enrolled with (`model_protocol` registry).

The name is per machine and never in a tracked file: config.yaml is
gitignored and the registry lives under ~/.assistant_tools.
"""
from __future__ import annotations

import os
import platform as _platform
import re
import socket
import subprocess

#: platform.system() -> the word a person uses.
PLATFORMS = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Windows"}
#: A platform word -> the drawn icon (calendar_ui/icons, Q84: no emoji).
ICONS = {"Mac": "mac", "Linux": "linux", "Windows": "windows",
         "iPhone": "iphone", "iPad": "iphone"}
#: The categories `source` takes for a phone or tablet.
_HANDHELD = {"ios": "iPhone", "iphone": "iPhone", "phone": "iPhone", "ipad": "iPad"}
MAX_NAME = 64
_CONTROL = re.compile(r"[\x00-\x1f\x7f​-‏‪-‮⁦-⁩]")


def clean_name(raw) -> str:
    """A name as it may be stored and shown: text only, no control, zero-width
    or bidi-override characters (a name is rendered in every surface, and one
    that reorders the text around it is a display injection), whitespace
    collapsed, at most MAX_NAME characters. "" when nothing is left."""
    if not isinstance(raw, str):
        return ""
    spaced = re.sub(r"[\t\r\n\v\f]", " ", raw)          # a line break is a gap, not glue
    return " ".join(_CONTROL.sub("", spaced).split())[:MAX_NAME].strip()


def platform_label(system: str | None = None) -> str:
    system = system or _platform.system()
    return PLATFORMS.get(system, system or "Computer")


def automatic_name(system: str | None = None) -> str:
    """The name the OS already knows this machine by. Never empty."""
    if (system or _platform.system()) == "Darwin":
        try:
            got = subprocess.run(["scutil", "--get", "ComputerName"],
                                 capture_output=True, text=True, timeout=2)
            if got.returncode == 0 and clean_name(got.stdout):
                return clean_name(got.stdout)
        except (OSError, subprocess.TimeoutExpired):
            pass
    host = socket.gethostname() or _platform.node() or "MACalendar server"
    return clean_name(host.removesuffix(".local")) or "MACalendar server"


def _configured() -> dict:
    """The `device:` block of config.yaml, re-read only when the file changes
    (Settings writes it while the API keeps running)."""
    from assistant import config_store
    path = config_store.CONFIG_PATH
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return {}
    if _cache.get("stamp") != (path, stamp):
        import yaml
        try:
            with open(path) as f:
                block = (yaml.safe_load(f) or {}).get("device") or {}
        except (OSError, yaml.YAMLError, AttributeError):
            block = {}
        _cache.update(stamp=(path, stamp), block=block if isinstance(block, dict) else {})
    return _cache["block"]


_cache: dict = {}


def this_device() -> dict:
    """{"name", "platform", "automatic"} for the machine this runs on.
    `automatic` is False when someone chose the name."""
    block = _configured()
    name = clean_name(block.get("name"))
    plat = clean_name(block.get("platform")) or platform_label()
    return {"name": name or automatic_name(), "platform": plat, "automatic": not name}


def label(source: str | None, device_label: str = "") -> str:
    """What a record should say did it. The device's own label wins; without
    one, a phone is "iPhone" and anything from the desktop category is THIS
    machine, because the desktop client only ever talks to the API beside it."""
    name = clean_name(device_label)
    if name:
        return name
    src = (source or "").strip().lower()
    if src in _HANDHELD:
        return _HANDHELD[src]
    if src == "test":
        return "test"
    if src in ("", "mac", "macos", "desktop", "laptop"):
        return this_device()["name"]
    return clean_name(source) or this_device()["name"]


def icon(source: str | None = None, platform: str | None = None) -> str:
    """The drawn icon for a record: by platform when known, else by source."""
    if platform:
        return ICONS.get(platform, "monitor")
    src = (source or "").strip().lower()
    if src in _HANDHELD:
        return ICONS[_HANDHELD[src]]
    return ICONS.get(this_device()["platform"], "monitor")
