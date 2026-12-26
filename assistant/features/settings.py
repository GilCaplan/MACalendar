"""Which features you have switched off — the one piece of shared state.

Stored in `config.yaml` under `features:`, a plain `name -> bool` map. The Mac
reads it directly; the phone reads it over `GET /features` and caches it, so
the tab bar still draws on a train.

## Why one map and not three flags

There were three systems: iOS `UserDefaults` (`showCourseworkTab`), the Mac's
`ui.show_coursework`, and `jude.enabled` in a third block again — with no
mapping between them, no key at all for Teach, and an iOS comment admitting
*"mirrors the Mac's config.yaml but isn't synced from it"*. So "show tab X"
meant three different things and hiding a tab on the phone left it showing on
the Mac.

A map keyed by feature name means adding a feature adds no config schema, and
the key is the same string the API, the registry and both clients already use.

## Legacy keys are READ, once, and then stop mattering

`ui.show_coursework`, `ui.show_workout` and `ui.show_timer` are still honoured
as the initial value when `features:` has no entry for that name, so nobody's
existing config.yaml silently turns three tabs back on. The first write moves
it into `features:` and the old key is ignored from then on.
"""

from __future__ import annotations

import copy
import os
import threading

import yaml

from assistant.features import yaml_text

_lock = threading.Lock()

#: Old `ui:` keys, read only when `features:` has nothing to say about a name.
_LEGACY_UI_KEYS = {
    "coursework": "show_coursework",
    "workout": "show_workout",
    "timer": "show_timer",
}


def config_path() -> str:
    """The repo's config.yaml, resolved absolutely.

    NOT relative to the working directory: the assistant is launched from
    Finder, where the working directory is not something to depend on — the
    same reason `Integration.root()` resolves against the repo.
    """
    override = os.environ.get("MACALENDAR_CONFIG")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    here = os.path.dirname(os.path.abspath(__file__))       # assistant/features
    return os.path.normpath(os.path.join(here, "..", "..", "config.yaml"))


#: (path, mtime, size) -> what it held. Every tab asks on its own, eight times
#: as Settings opens; parsing config.yaml each time was most of building it.
_cache: dict[tuple, dict] = {}


def _read() -> dict:
    path = config_path()
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
        if key not in _cache:
            with open(path) as f:
                data = yaml.safe_load(f) or {}
            _cache.clear()
            _cache[key] = data
        return copy.deepcopy(_cache[key])
    except (OSError, yaml.YAMLError):
        # A missing or unreadable config must not blank the tab bar: every
        # feature falls back to its own default, which is "visible" for all
        # but Jude.
        return {}


def is_visible(name: str, default: bool = True) -> bool:
    data = _read()
    features = data.get("features")
    if isinstance(features, dict) and name in features:
        return bool(features[name])
    legacy = _LEGACY_UI_KEYS.get(name)
    if legacy:
        ui = data.get("ui")
        if isinstance(ui, dict) and legacy in ui:
            return bool(ui[legacy])
    return default


_jewish: dict = {}


def jewish_on() -> bool:
    """Settings ▸ "Jewish features" (`config.jewish_in`), worked out once per
    change of config.yaml: every event drawn asks."""
    path = config_path()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        return True
    if _jewish.get("stamp") != stamp:
        from assistant.config import jewish_in
        _jewish.update(stamp=stamp, on=jewish_in(_read()))
    return _jewish["on"]


def is_explicit(name: str) -> bool:
    """Has anyone actually CHOSEN this feature's visibility?

    The distinction is load-bearing, and its absence was a real bug. A client
    refreshing from `GET /features` cannot otherwise tell "the Mac says off"
    from "the Mac has no opinion and is quoting the default back at you" — so
    a phone that had Jude switched ON had it switched off again by a Mac that
    had never been asked about Jude at all. Its own config.yaml had no
    `features:` block; `visible: false` was just `default_visible`.

    Explicit means the `features:` map has the key, or the legacy `ui.show_*`
    key it migrated from is present. Anything else is a default, and a default
    must never overwrite somebody's choice.
    """
    data = _read()
    features = data.get("features")
    if isinstance(features, dict) and name in features:
        return True
    legacy = _LEGACY_UI_KEYS.get(name)
    ui = data.get("ui")
    return bool(legacy and isinstance(ui, dict) and legacy in ui)


def set_visible(name: str, on: bool) -> None:
    """Write one flag, preserving everything else in the file — INCLUDING the
    comments.

    This used to be load → mutate → `yaml.dump`, and the docstring said it
    preserved "everything else in the file". It preserved every VALUE and
    destroyed every COMMENT, which is why nobody noticed: flipping the
    Coursework tab from the phone rewrote config.yaml and took with it the
    notes explaining what each block is for. config.yaml is gitignored, so
    there was nothing to restore from.

    It is a TEXT edit now (`yaml_text.set_nested`): find the line, change the
    line, leave every other byte alone. The write is still atomic — a partial
    write would corrupt the file the assistant boots from.
    """
    with _lock:
        path = config_path()
        try:
            with open(path) as f:
                text = f.read()
        except OSError:
            text = ""
        updated = yaml_text.set_nested(text, "features", name, bool(on))
        # Parse before replacing: a text edit that produced something YAML
        # cannot read would leave the assistant unable to boot, and the whole
        # point of editing text is that the file keeps working.
        # Not an `assert`: `python -O` strips those, and this check is what
        # stops a bad edit reaching the file.
        try:
            parsed = yaml.safe_load(updated) or {}
            reads_back = bool(parsed.get("features", {}).get(name)) == bool(on)
        except Exception:                       # noqa: BLE001
            reads_back = False
        if not reads_back:
            raise ValueError(f"refusing to write config.yaml: the edit for "
                             f"{name!r} did not read back correctly")
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            f.write(updated)
        os.replace(tmp, path)      # atomic: never a half-written config


# ------------------------------------------------------------- the MAC colour
#: MAC is drawn in ONE colour in every tab's name, on every device (Gil,
#: 2026-12-22: "I want them all to be the same color though" — and "can edit in
#: settings"). `tabs: mac_colour:` in config.yaml; Settings ▸ Tabs changes it.
DEFAULT_MAC_COLOUR = "#f59e0b"
_HEX = __import__("re").compile(r"^#[0-9a-fA-F]{6}$")


_mac_cache: dict = {}


def mac_colour() -> str:
    """Read once per change of config.yaml: every sidebar row asks on each
    restyle, and a parse per row made switching tabs lag."""
    path = config_path()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None)
    if _mac_cache.get("stamp") != stamp:
        got = _read().get("tabs") or {}
        value = got.get("mac_colour") if isinstance(got, dict) else None
        _mac_cache["stamp"] = stamp
        _mac_cache["value"] = (value.lower() if isinstance(value, str) and _HEX.match(value)
                               else DEFAULT_MAC_COLOUR)
    return _mac_cache["value"]


def set_mac_colour(value: str) -> None:
    """The colour MAC is drawn in; "" goes back to the default. A text edit
    that must read back, as `set_visible` is."""
    value = (value or "").lower()
    if value and not _HEX.match(value):
        raise ValueError("a colour is written #rrggbb")
    with _lock:
        path = config_path()
        try:
            with open(path) as f:
                text = f.read()
        except OSError:
            text = ""
        updated = yaml_text.set_nested(text, "tabs", "mac_colour", value)
        try:
            reads_back = ((yaml.safe_load(updated) or {}).get("tabs") or {}).get("mac_colour") == value
        except Exception:                       # noqa: BLE001
            reads_back = False
        if not reads_back:
            raise ValueError("refusing to write config.yaml: the MAC colour did not read back correctly")
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            f.write(updated)
        os.replace(tmp, path)
