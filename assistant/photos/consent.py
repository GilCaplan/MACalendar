"""Consent: the only door between Photo Finder and a user's files.

Nothing is read before the user grants a source (DECISION.md):

- a **folder** on a desktop exists as a source only because the user picked it
  and said yes; `allowed()` answers whether ONE file is inside a granted folder,
  and the indexer asks before it opens anything;
- the **phone's photo library** is a source at the access level the OS
  reported (`full`, `limited` or `denied`), re-reported by the phone on each
  launch; the phone sends only what that permission lets it read;
- **pause** stops every read at once, without forgetting anything.

Settings the user may change live in their own store; the machine's
`photos:` config section gives the starting values and the floors.
"""
from __future__ import annotations

import os

from assistant.photos.store import PhotoStore

FOLDER = "folder"
PHONE = "phone"
KINDS = (FOLDER, PHONE)
PHONE_ACCESS = ("full", "limited", "denied")
READABLE = ("granted", "full", "limited")


class ConsentError(ValueError):
    """A refused source. The message is fixed text: it never echoes the input."""


def _config():
    from assistant.config import PhotosConfig, load_config
    try:
        return load_config().photos
    except Exception:
        return PhotosConfig()


def _store_root() -> str:
    from assistant.users import paths
    return os.path.realpath(paths.root())


def _refused_folder(real: str) -> str | None:
    if not os.path.isabs(real) or real == os.path.sep:
        return "Pick a folder, not the whole disk."
    if not os.path.isdir(real):
        return "That folder does not exist on this machine."
    if real == os.path.realpath(os.path.expanduser("~")):
        return "Pick a folder of photos, not the whole home folder."
    root = _store_root()
    if real == root or real.startswith(root + os.sep) or root.startswith(real + os.sep):
        return "The assistant's own data folder cannot be a photo source."
    return None


def add_folder(store: PhotoStore, path: str, *, consent: bool, label: str = "",
               device: str = "") -> dict:
    """Grant one folder the user picked. `consent` must be an explicit True."""
    if consent is not True:
        raise ConsentError("A folder is added only when you agree to let it be read.")
    if not isinstance(path, str) or not path.strip() or "\x00" in path:
        raise ConsentError("Pick a folder, not the whole disk.")
    real = os.path.realpath(os.path.expanduser(path.strip()))
    problem = _refused_folder(real)
    if problem:
        raise ConsentError(problem)
    for s in store.sources():
        if s["kind"] == FOLDER and s["path"] == real:
            return s
    return store.add_source(FOLDER, label=(label or os.path.basename(real))[:80],
                            path=real, device=device[:80], access="granted")


def set_phone(store: PhotoStore, access: str, *, device: str, label: str = "") -> dict:
    """Record what the phone's OS permission allows, as the phone reported it."""
    if access not in PHONE_ACCESS:
        raise ConsentError("Photo access must be full, limited or denied.")
    if not isinstance(device, str) or not device.strip():
        raise ConsentError("The phone must say which device it is.")
    device = device.strip()[:80]
    for s in store.sources():
        if s["kind"] == PHONE and s["device"] == device:
            return store.set_access(s["id"], access)
    return store.add_source(PHONE, label=(label or "Phone photos")[:80],
                            device=device, access=access)


def paused(store: PhotoStore) -> bool:
    return store.setting("paused", "0") == "1"


def set_paused(store: PhotoStore, value: bool) -> None:
    store.set_setting("paused", "1" if value else "0")


def readable(source: dict | None) -> bool:
    return bool(source) and source["access"] in READABLE


def allowed(store: PhotoStore, path: str) -> dict | None:
    """The granted folder source holding `path`, or None. Resolves links, so a
    symlink inside a granted folder that points outside it is NOT allowed."""
    if paused(store) or not isinstance(path, str) or "\x00" in path:
        return None
    real = os.path.realpath(path)
    for s in store.sources():
        if s["kind"] != FOLDER or not readable(s) or not s["path"]:
            continue
        if real == s["path"] or real.startswith(s["path"].rstrip(os.sep) + os.sep):
            return s
    return None


def phone_source(store: PhotoStore, device: str) -> dict | None:
    """The phone source for `device` if its permission lets it send anything."""
    if paused(store):
        return None
    for s in store.sources():
        if s["kind"] == PHONE and s["device"] == device and readable(s):
            return s
    return None


# ---------------------------------------------------------------- settings

#: The settings a user may change, and their bounds. `min_examples` has a
#: floor of 5: the user may make auto-tagging MORE careful, never less.
SETTINGS = {
    "k": (1, 200),
    "session_length": (1, 50),
    "min_examples": (5, 500),
}
FLAGS = ("text_ranking", "hide_shirtless")


def settings(store: PhotoStore) -> dict:
    cfg = _config()
    out = {}
    for key, (lo, hi) in SETTINGS.items():
        raw = store.setting(key)
        try:
            out[key] = max(lo, min(int(raw), hi)) if raw is not None else getattr(cfg, key)
        except ValueError:
            out[key] = getattr(cfg, key)
    for key in FLAGS:
        raw = store.setting(key)
        out[key] = getattr(cfg, key) if raw is None else raw == "1"
    out["paused"] = paused(store)
    out["false_tag_target"] = cfg.false_tag_target
    return out


def update_settings(store: PhotoStore, changes: dict) -> dict:
    if not isinstance(changes, dict):
        raise ConsentError("Settings must be an object.")
    for key, value in changes.items():
        if key in SETTINGS:
            lo, hi = SETTINGS[key]
            if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
                raise ConsentError(f"{key} must be a whole number from {lo} to {hi}.")
            store.set_setting(key, str(value))
        elif key in FLAGS:
            if not isinstance(value, bool):
                raise ConsentError(f"{key} must be true or false.")
            store.set_setting(key, "1" if value else "0")
        elif key == "paused":
            if not isinstance(value, bool):
                raise ConsentError("paused must be true or false.")
            set_paused(store, value)
        else:
            raise ConsentError("That is not a Photo Finder setting.")
    return settings(store)
