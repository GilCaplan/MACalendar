"""Ask's settings: what can be chosen, what is kept, and what is refused."""
from __future__ import annotations

from assistant.features.ask import looks as _looks
from assistant.features.ask import tools as _tools
from assistant.features.ask.personas import PERSONAS

LENGTHS = {
    "short": ("Answer in one to three sentences.", 250),
    "normal": ("Answer in one short paragraph.", 600),
    "detailed": ("Answer fully: walk through what you found and what stands out.", 1500),
}
#: Settings ▸ "Answers in" (T27): the question's own language, or always one
TONGUES = {"same": "Same as my question", "english": "English", "hebrew": "Hebrew",
           # measured before they were offered (T27 bench, 2026-12-22): 291-299 of 300 answers each
           # came out translated with every name, time and number in place
           "spanish": "Spanish", "german": "German", "french": "French", "russian": "Russian", "arabic": "Arabic"}
#: the alphabet each one is written in, for the check that nothing was left in another
SCRIPT_OF = {"spanish": "latin", "german": "latin", "french": "latin", "russian": "cyrillic", "arabic": "arabic"}
#: Settings ▸ "Keep chats": a chat left this long since its last message goes to
#: Recently deleted (and from there for good after `store.KEEP_DELETED_DAYS`).
#: Pinned chats and chats put in a folder are kept on purpose and never go
#: (Gil, 2026-12-22: "every week we clean up all the chats ... configurable").
KEEPS = {"week": ("1 week", 7), "month": ("1 month", 30), "3months": ("3 months", 91),
         "year": ("1 year", 365), "forever": ("Until I delete them", 0)}
DEFAULTS = {"model": "auto", "length": "normal", "persona": "plain", "traits": "", "tongue": "same", "keep": "week",
            "tabs": dict(_tools.DEFAULT_TABS), "looks": _looks.DEFAULTS,
            "files_on": True, "files_at": ""}     # chats kept as files on the hub too (files.py, T35)
TRAITS_MAX = 300


def _looks_moved(store) -> dict:
    """The saved settings, the answer's old default look let go of once. Answers
    lost their box by default (Gil's pick A, 2026-12-22), but a change to ANY
    look used to save every part, so "box" sat saved for anyone who had touched
    one and the new default never reached them. A saved look equal to the old
    default cannot be told from one never chosen, so it follows the new one."""
    saved = store.settings()
    looks = saved.get("looks")
    if saved.get("looks_v") != _looks.VERSION and isinstance(looks, dict):
        looks = {k: v for k, v in looks.items() if not (k == "answer" and v == _looks.OLD_ANSWER)}
        store.set_settings({"looks": looks, "looks_v": _looks.VERSION})
        saved = {**saved, "looks": looks}
    return saved


def settings(store) -> dict:
    """The tab's settings, defaults filled in, values checked."""
    s = {**DEFAULTS, **_looks_moved(store)}
    s["tabs"] = {**_tools.DEFAULT_TABS, **(s.get("tabs") if isinstance(s.get("tabs"), dict) else {})}
    s["looks"] = _looks.filled(s.get("looks"))
    if s["length"] not in LENGTHS:
        s["length"] = DEFAULTS["length"]
    if s["persona"] not in PERSONAS:
        s["persona"] = DEFAULTS["persona"]
    if s["tongue"] not in TONGUES:
        s["tongue"] = DEFAULTS["tongue"]
    if s["keep"] not in KEEPS:
        s["keep"] = DEFAULTS["keep"]
    if not isinstance(s.get("files_on"), bool):
        s["files_on"] = DEFAULTS["files_on"]
    if not isinstance(s.get("files_at"), str):
        s["files_at"] = ""
    return s


def checked_settings(values: dict) -> dict:
    """A settings change from a screen, or ValueError in fixed words."""
    out = {}
    if "length" in values:
        if values["length"] not in LENGTHS:
            raise ValueError("length is one of: " + ", ".join(LENGTHS))
        out["length"] = values["length"]
    if "persona" in values:
        if values["persona"] not in PERSONAS:
            raise ValueError("persona is one of: " + ", ".join(PERSONAS))
        out["persona"] = values["persona"]
    if "looks" in values:
        out["looks"] = _looks.checked(values["looks"])
    if "tongue" in values:
        if values["tongue"] not in TONGUES:
            raise ValueError("tongue is one of: " + ", ".join(TONGUES))
        out["tongue"] = values["tongue"]
    if "keep" in values:
        if values["keep"] not in KEEPS:
            raise ValueError("keep is one of: " + ", ".join(KEEPS))
        out["keep"] = values["keep"]
    if "files_on" in values:
        if not isinstance(values["files_on"], bool):
            raise ValueError("files_on is true or false")
        out["files_on"] = values["files_on"]
    if "files_at" in values:
        from assistant.features.ask import files as _files
        out["files_at"] = _files.checked_place(values["files_at"])
    if "traits" in values:
        t = " ".join(str(values["traits"] or "").split())
        if len(t) > TRAITS_MAX:
            raise ValueError(f"traits is at most {TRAITS_MAX} characters")
        out["traits"] = t
    if "model" in values:
        m = str(values["model"] or "")
        if m != "auto" and not (0 < len(m) <= 80 and all(c.isalnum() or c in ".:-_/" for c in m)):
            raise ValueError("model is auto or an installed model's name")
        out["model"] = m
    if "tabs" in values:
        tabs = values["tabs"]
        if not isinstance(tabs, dict) or set(tabs) - set(_tools.TABS) \
                or not all(isinstance(v, bool) for v in tabs.values()):
            raise ValueError("tabs maps " + ", ".join(_tools.TABS) + " to true or false")
        out["tabs"] = tabs
    return out
