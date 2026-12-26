"""Event categories → colours.

Every event gets a category (Work, Study, Meeting, Social, Family, Prayer,
Fitness, Health, Errand, Meal, Travel, Personal) from a small deterministic
classifier over its title / attendees / location / description: category
keyword lists (English + the user's Hebrew/Israeli terms), names from the
personal vocabulary count as Social/Meeting, and unknown → Personal (the
"default if unsure" category). Each category has a colour and a secondary
shade; when two events sit next to each other on the same day with the same
colour, the second one takes the shade so neighbours are never identical.

Users can add/remove/rename categories, change colours and keywords. What they
changed is stored as rows in their calendar file (DEVQA Q99, `db/categories.py`),
so it reaches a replica like the events it colours. A categories.json (the old
store, or a fixture a board points MACALENDAR_CATEGORIES at) is TAKEN IN when
it appears or changes, and never written or moved.
"""

from __future__ import annotations

import json
import os
import re
import threading
from typing import Any

from assistant.sync import is_replica as _is_replica

# MACALENDAR_CATEGORIES: scratch override for tests (see MACALENDAR_DB).
CATEGORIES_PATH = os.environ.get("MACALENDAR_CATEGORIES") or os.path.expanduser("~/.assistant_tools/categories.json")


def _categories_path():
    """`CATEGORIES_PATH` for the bound user (assistant/users); unchanged when none."""
    from assistant.users import paths as _users_paths
    return _users_paths.resolve(CATEGORIES_PATH)

# name, primary colour, alternate shade, keywords (lower-case, substring match on word boundaries)
DEFAULTS: list[dict[str, Any]] = [
    {"name": "Work", "color": "#3b82f6", "alt": "#1d4ed8", "keywords": [
        "work", "office", "shift", "night shift", "job", "client", "standup", "stand-up", "sprint", "deploy",
        "interview", "netivim", "ta session", "teaching", "tutoring", "checkpoint", "hw checking", "grading", "grades"]},
    {"name": "Study", "color": "#8b5cf6", "alt": "#6d28d9", "keywords": [
        "class", "lecture", "seminar", "course", "exam", "test", "quiz", "homework", "hw", "study", "studying", "lab",
        "tutorial", "haxaga", "tavlin", "nlp", "robotics", "ethics", "diffusion", "cognition", "eurovision", "euroteq",
        "moed", "bagrut", "project meeting", "thesis", "semester", "technion", "university", "campus", "office hours"]},
    {"name": "Meeting", "color": "#f59e0b", "alt": "#b45309", "keywords": [
        "meeting", "meet", "call", "zoom", "sync", "1:1", "one on one", "catch up", "catch-up", "review", "demo",
        "presentation", "planning", "talk with", "chat with", "discussion"]},
    # The three seudot and their relatives scattered across three categories —
    # "Shabbat lunch" scored Social, "kiddush" and "seudah shlishit" scored
    # Prayer, "melave malka" matched nothing and fell to Personal. One weekly
    # fixture in three colours. Multi-word keywords score highest (2.0 + 0.2
    # per word) so "shabbat lunch" beats the bare "lunch" that sent it to
    # Social, and the phrases here are specific enough not to steal an
    # ordinary weekday meal.
    {"name": "Shabbat Meal", "color": "#c084fc", "alt": "#8b5cf6", "keywords": [
        "shabbat meal", "shabbat lunch", "shabbat dinner", "shabbos meal",
        "shabbos lunch", "shabbos dinner", "friday night dinner",
        "friday night meal", "shabbat seudah", "seudah", "seuda", "seudat",
        "seudah shlishit", "shalosh seudos", "shalosh seudot", "kiddush",
        "melave malka", "melaveh malka", "melava malka", "chag meal",
        "yom tov meal", "yom tov lunch", "chag lunch", "chag dinner",
        "break-fast", "break fast", "seudat mitzvah"]},
    {"name": "Social", "color": "#ec4899", "alt": "#be185d", "keywords": [
        "dinner", "lunch", "coffee", "drinks", "beer", "pub", "bar", "party", "pregame", "pizza", "bbq", "barbecue",
        "hangout", "hang out", "movie", "cinema", "concert", "show", "game night", "bowling", "birthday", "bday",
        "wedding", "sheva brachot", "date", "kems", "french bakery", "golda", "friends", "with"]},
    {"name": "Family", "color": "#f97316", "alt": "#c2410c", "keywords": [
        "family", "ima", "abba", "mom", "mum", "dad", "sister", "brother", "saba", "savta", "grandma", "grandpa",
        "aunt", "uncle", "cousin", "parents", "home", "visit", "tamar"]},
    {"name": "Prayer", "color": "#14b8a6", "alt": "#0f766e", "keywords": [
        "shacharit", "mincha", "maariv", "minyan", "shul", "synagogue", "beit knesset", "kiddush", "havdalah",
        "shabbat", "shabbos", "tfila", "tefilla", "davening", "daven", "shiur", "limud", "torah", "daf yomi",
        "chavruta", "kabbalat", "seudah", "megillah", "selichot", "chag", "erev", "motzei", "kippur", "rosh hashanah",
        "sukkot", "pesach", "purim", "chanukah", "shavuot", "yahrzeit", "leyning", "kol nidre", "fast"]},
    # The training vocabulary was the biggest single gap in this list: a third
    # of the calendar fell through to Personal, and twelve of those thirteen
    # events were runs — "Easy 8 km", "Long 11 km", "Easy 5 km + strides".
    # The words a runner actually writes down are distances, paces and session
    # types, and none of them were here.
    {"name": "Fitness", "color": "#22c55e", "alt": "#15803d", "keywords": [
        "gym", "workout", "run", "running", "jog", "swim", "swimming", "tennis", "football", "soccer", "basketball",
        "cycling", "bike", "ride", "hike", "yoga", "pilates", "training", "race", "sportplex", "match", "pushups",
        # distance and session shorthand
        "km", "k run", "5k", "10k", "half marathon", "marathon", "mile", "miles",
        "easy run", "long run", "recovery run", "shakeout", "strides", "tempo",
        "threshold", "intervals", "interval", "fartlek", "time trial", "reps",
        "400m", "800m", "1000m", "400 m", "800 m", "1000 m", "1k reps",
        "hill repeats", "negative split", "speed", "speed session", "w/u", "c/d",
        # strength and the words this plan uses for it
        "calisthenics", "lifting", "squat", "squats", "deadlift", "bench",
        "pull-up", "pull-ups", "push-up", "push-ups", "core", "mobility",
        "stretch", "stretching", "warm-up", "cool-down", "cooldown"]},
    {"name": "Health", "color": "#ef4444", "alt": "#b91c1c", "keywords": [
        "doctor", "dentist", "dental", "clinic", "kupat cholim", "maccabi", "clalit", "meuhedet", "appointment",
        "checkup", "check-up", "blood test", "vaccine", "physio", "therapy", "pharmacy", "hospital", "optician"]},
    {"name": "Errand", "color": "#a16207", "alt": "#713f12", "keywords": [
        "pick up", "pickup", "drop off", "package", "parcel", "post office", "bank", "leumi", "hapoalim", "misrad",
        "bituach leumi", "rav-kav", "groceries", "shopping", "supermarket", "super", "shuk", "laundry", "car",
        "garage", "mechanic", "haircut", "barber", "repair", "return"]},
    {"name": "Meal", "color": "#eab308", "alt": "#a16207", "keywords": [
        "breakfast", "brunch", "meal", "eat", "cook", "cooking", "bake", "restaurant", "shnitzel", "schnitzel",
        "trattoria", "food"]},
    {"name": "Travel", "color": "#06b6d4", "alt": "#0e7490", "keywords": [
        "flight", "fly", "flying", "airport", "train", "bus", "drive to", "trip", "travel", "hotel", "vacation",
        "holiday", "abroad", "check-in", "checkin", "taxi", "gett", "uber", "ben gurion"]},
    # Dog walking (Gil, 2026-09-24): his most frequent recurring event, spread
    # over Social, Personal and Family because no category fit. Generic
    # phrases only here — the dogs' and owners' names are his, and live in his
    # own categories.json as added keywords, never in the repo. No bare "dog":
    # "hot dogs" is a meal.
    {"name": "Dog walking", "color": "#84cc16", "alt": "#4d7c0f", "keywords": [
        "walk the dog", "walk the dogs", "walk dog", "walk dogs", "dog walk", "dog walking",
        "dog sitting", "dogsitting", "dog-sitting", "pet sitting", "petsitting", "dog park",
        # 2026-10-10 (Gil: manual "walk my dog" landed in Social): the
        # everyday wordings — mined from the label set's TRAIN half, where
        # these missed 730 of 1,560 Dog walking rows.
        "walk my dog", "walk my dogs", "walking the dog", "walking the dogs", "walking my dog",
        "with the dog", "with the dogs", "take the dog", "dog walker", "dog's walk", "dog hike",
        "dog daycare", "dog training", "dog's evening", "dog's afternoon", "dog's morning",
        "pack walk", "puppy", "pet sitter", "canicross", "obedience class", "recall training"]},
    {"name": "Personal", "color": "#64748b", "alt": "#475569", "keywords": []},   # default
]

#: Per-category event defaults (DEVQA Q51, read by `assistant/event_defaults.py`):
#: minutes an event of this category lasts when no end was said, and minutes
#: between a chained event of this category and the one before it. Absent
#: means "use the global setting" — no built-in category carries either.
DURATION_FIELDS = ("default_minutes", "chain_gap_minutes")
#: (lowest, highest) each field accepts — the same bounds as `EventsConfig`.
#: A length of 0 is refused because `fill_defaults` reads end == start as "no
#: end said", so it would silently mean an hour.
_BOUNDS = {"default_minutes": (5, 24 * 60), "chain_gap_minutes": (0, 24 * 60)}

#: "leave this field alone" for `upsert`, distinct from None ("clear it").
_UNSET: Any = object()


def _minutes_or_none(field: str, value: Any) -> int | None:
    """A stored value read back leniently: out of range or not a number is
    treated as absent (the global applies), never as an error."""
    if value is None or isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    lo, hi = _BOUNDS[field]
    return n if lo <= n <= hi else None


def _check_minutes(field: str, value: Any) -> int:
    """A value being WRITTEN, checked strictly: a bad one is a ValueError."""
    lo, hi = _BOUNDS[field]
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{field} must be a whole number of minutes")
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number of minutes") from None
    if isinstance(value, float) and value != n:
        raise ValueError(f"{field} must be a whole number of minutes")
    if not lo <= n <= hi:
        raise ValueError(f"{field} must be between {lo} and {hi} minutes")
    return n


_lock = threading.RLock()
_cache: dict[str, Any] | None = None
_mtime: tuple | float = -1.0


def _store():
    """The calendar these categories belong to (the bound user's)."""
    from assistant.db import get_db
    return get_db()


def _take_in_file(db) -> None:
    """A categories FILE that appeared or changed since it was last read is
    the user's word: it replaces what is stored. Remembered by (size, mtime)
    so an unchanged file is read once. A replica never takes one in: its
    categories arrive from the hub, and its own old file would push stale
    copies back. The file itself is never written, moved or deleted."""
    path = str(_categories_path())
    try:
        st = os.stat(path)
    except OSError:
        return
    stamp = f"{st.st_size}:{st.st_mtime_ns}"
    if db.category_import_stamp(path) == stamp:
        return
    if _is_replica():
        db.set_category_import_stamp(path, stamp)
        return
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if not isinstance(doc, dict):
            raise ValueError("not a categories document")
    except Exception:                    # noqa: BLE001 — a broken file is skipped, as before
        doc = None
    if doc is not None:
        db.save_category_doc(doc)
    db.set_category_import_stamp(path, stamp)


def _user_doc() -> dict[str, Any]:
    db = _store()
    _take_in_file(db)
    return db.category_doc()


#: gone with Settings ▸ "Jewish features"; an event already in one keeps it
JEWISH = ("Shabbat Meal", "Prayer")


def _load() -> dict[str, Any]:
    """Merged categories: defaults + what the user changed (added/removed/edited)."""
    global _cache, _mtime
    with _lock:
        db = _store()
        _take_in_file(db)
        # keyed on the FILE as well as what it holds: two users' stores can
        # hold the same counts, and one must never be handed the other's
        from assistant.features.settings import jewish_on
        m = (str(db.path), db.category_stamp(), jewish_on())
        if _cache is not None and m == _mtime:
            return _cache
        data = {"categories": [dict(c, keywords=list(c["keywords"])) for c in DEFAULTS], "removed": []}
        user = db.category_doc()
        by = {c["name"]: c for c in data["categories"]}
        for c in user.get("categories", []):
            name = str(c.get("name", "")).strip()
            if not name:
                continue
            if name in by:
                target = by[name]
                target.update({k: v for k, v in c.items() if k in ("color", "alt", "keywords", "name")})
            else:
                target = {"name": name, "color": c.get("color", "#64748b"),
                          "alt": c.get("alt", c.get("color", "#475569")),
                          "keywords": list(c.get("keywords", [])), "custom": True}
                data["categories"].append(target)
            # The two per-category event defaults (DEVQA Q51). Absent = follow
            # the global setting.
            for k in DURATION_FIELDS:
                v = _minutes_or_none(k, c.get(k))
                if v is not None:
                    target[k] = v
        removed = set(user.get("removed", []))
        gone = removed if m[2] else {*removed, *JEWISH}
        data["categories"] = [c for c in data["categories"] if c["name"] not in gone or c["name"] == "Personal"]
        data["removed"] = sorted(removed)
        _cache, _mtime = data, m
        return data


def _save(data: dict[str, Any]) -> None:
    global _cache, _mtime
    with _lock:
        _store().save_category_doc(data)
        _cache = None; _mtime = -1.0


# ------------------------------------------------------------------ public

def all_categories() -> list[dict[str, Any]]:
    return [dict(c) for c in _load()["categories"]]


def get(name: str) -> dict[str, Any] | None:
    for c in _load()["categories"]:
        if c["name"].lower() == (name or "").lower():
            return dict(c)
    return None


def upsert(name: str, color: str | None = None, alt: str | None = None,
           keywords: list[str] | None = None, add_keywords: list[str] | None = None,
           default_minutes: Any = _UNSET, chain_gap_minutes: Any = _UNSET) -> dict[str, Any]:
    """Add or edit a category. Colours and keywords: None = leave alone.

    `default_minutes` / `chain_gap_minutes` (DEVQA Q51) are three-way, because
    "back to the global" has to be sayable: leave the argument out to keep
    what is stored, pass None to clear it (the global setting applies again),
    pass a number to set it. Validated before anything is written."""
    name = name.strip()
    if not name:
        raise ValueError("category name required")
    if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("color must be #rrggbb")
    durations = {}
    for field, value in (("default_minutes", default_minutes),
                         ("chain_gap_minutes", chain_gap_minutes)):
        if value is not _UNSET:
            durations[field] = None if value is None else _check_minutes(field, value)
    user = _user_doc()
    user.setdefault("categories", []); user.setdefault("removed", [])
    entry = next((c for c in user["categories"] if c.get("name", "").lower() == name.lower()), None)
    if entry is None:
        entry = {"name": name}; user["categories"].append(entry)
    if color: entry["color"] = color
    if alt: entry["alt"] = alt
    if keywords is not None: entry["keywords"] = [k.strip().lower() for k in keywords if k.strip()]
    if add_keywords:
        base = get(name) or {}
        entry["keywords"] = sorted(set(entry.get("keywords", base.get("keywords", []))) | {k.strip().lower() for k in add_keywords if k.strip()})
    for field, value in durations.items():
        if value is None:
            entry.pop(field, None)
        else:
            entry[field] = value
    if name in user["removed"]:
        user["removed"].remove(name)
    _save(user)
    return get(name) or entry


def remove(name: str) -> bool:
    if name.lower() == "personal":
        return False
    data = _load()
    if not any(c["name"].lower() == name.lower() for c in data["categories"]):
        return False
    user = _user_doc()
    user.setdefault("categories", []); user.setdefault("removed", [])
    user["categories"] = [c for c in user["categories"] if c.get("name", "").lower() != name.lower()]
    if name not in user["removed"]:
        user["removed"].append(name)
    _save(user)
    return True


def classify(title: str, attendees: str | list | None = None, location: str = "", description: str = "") -> str:
    """Best category name for an event. Deterministic, keyword-scored; 'Personal' if unsure.

    The title counts for more than everything else. It used to count the same,
    which let a note about *when* outvote the statement of *what*: the running
    plan appends observance notes to the description, so "Threshold 9 km" with
    "Erev Shabbat" underneath scored Prayer — the same title landed in two
    different categories depending on which day it fell on.
    """
    def _clean(x) -> str:
        return " " + re.sub(r"[^\w\s'-]", " ", str(x or "").lower()) + " "

    title_text = _clean(title)
    rest = _clean(" ".join(str(x or "") for x in (location, description)))
    att = attendees if isinstance(attendees, list) else [a for a in str(attendees or "").split(",") if a.strip()]
    if att:
        rest = rest[:-1] + " with " + " ".join(att).lower() + " "
    text = title_text + rest
    best, best_score = "Personal", 0.0
    scores: dict[str, float] = {}
    phrase_hit = False          # did any category match a multi-word phrase?
    # A hit in the title is worth more than a hit anywhere else. TITLE_WEIGHT
    # of 2 means a single title keyword beats a single one in a description,
    # while two supporting words in a description can still carry a title that
    # says nothing.
    TITLE_WEIGHT = 3.0
    for c in _load()["categories"]:
        score = 0.0
        for kw in c.get("keywords", []):
            if not kw:
                continue
            k = " " + kw.lower() + " " if " " in kw else None
            for haystack, weight in ((title_text, TITLE_WEIGHT), (rest, 1.0)):
                if k and k in haystack:
                    score += (2.0 + 0.2 * len(kw.split())) * weight
                    phrase_hit = True
                elif re.search(rf"(?<![\w'-]){re.escape(kw.lower())}(?![\w'-])", haystack):
                    score += (1.5 if len(kw) > 3 else 1.0) * weight
        # Generic "with <name>" is a weak Social signal; a real Social keyword beats it.
        if c["name"] == "Social" and score and re.search(r"\bwith\b", text) and score <= 1.0:
            score = 0.6
        scores[c["name"]] = score
        if score > best_score:
            best, best_score = c["name"], score

    # "Shabbat dinner with Ima" scored Social 2.5 against Shabbat Meal 2.4:
    # "dinner" plus the bare word "with", against a phrase that names the
    # occasion exactly. A generic "with" should not outweigh a specific
    # multi-word match, so it is withdrawn once one exists — the guard above
    # only fires when Social has nothing else at all.
    if phrase_hit and best == "Social" and re.search(r"\bwith\b", text):
        social = scores.get("Social", 0.0) - 1.0
        rival = max((v for k, v in scores.items() if k != "Social"), default=0.0)
        if rival > social:
            best = next(k for k, v in scores.items() if v == rival and k != "Social")
            best_score = rival
    # Names of people alone (vocab) → Social unless something stronger matched
    if best_score == 0:
        words = {w.lower() for w in re.findall(r"[a-zA-Z][a-zA-Z'-]+", title or "")}
        if words & set(people_words()):
            return "Social"
    return best


def people_words() -> list[str]:
    """The user's single capitalised vocabulary words, lower-cased — who
    `classify` treats as a person. Its own function because the phone runs
    `classify` too (`GET /categories/rules`), and a copy of this rule there
    would drift from the one here."""
    try:
        from assistant.stt.vocab import get_vocab
        return sorted({e.word.lower() for e in get_vocab().entries
                       if len(e.word.split()) == 1 and e.word[:1].isupper()})
    except Exception:
        return []


def color_for(category: str) -> tuple[str, str]:
    c = get(category) or get("Personal") or DEFAULTS[-1]
    return c["color"], c.get("alt", c["color"])


def pick_color(category: str, neighbour_colors: list[str]) -> str:
    """Primary colour unless an adjacent event already uses it → alternate shade."""
    primary, alt = color_for(category)
    taken = {c.lower() for c in neighbour_colors if c}
    if primary.lower() not in taken:
        return primary
    if alt.lower() not in taken:
        return alt
    # both taken: nudge lightness so it is still visibly different
    r, g, b = int(primary[1:3], 16), int(primary[3:5], 16), int(primary[5:7], 16)
    r, g, b = (min(255, int(x * 0.7 + 60)) for x in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"
