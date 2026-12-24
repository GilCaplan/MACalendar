"""Where tab descriptions come from: two kinds, one list (DECISION.md, "The
end state").

* **Built-in tabs** ship with the app: a description per file in `builtin/`,
  named after the built-in it describes. They are part of the code, reviewed
  like it, and bundled with each client, so a tab bar draws with no server.
* **The user's own tabs** are rows in their calendar file (`custom_tabs`),
  never in this repository.

Both pass the same validation; a file or a row that does not validate is
skipped with its reason, never drawn.
"""
from __future__ import annotations

import logging
import pathlib

from pydantic import ValidationError

from assistant.playground.spec import RESERVED, TabSpec

logger = logging.getLogger(__name__)

BUILTIN_DIR = pathlib.Path(__file__).parent / "builtin"
#: built-ins whose hand-built screen is RETIRED: the shipped description is
#: the tab itself (the phone's `PlaygroundStore.retired` lists the same), so
#: no "(described)" twin is listed beside it
RETIRED = frozenset({"teach", "coursework", "timer", "tasks"})
#: built-ins whose MAC screen is the description while the phone keeps its
#: hand-built one on purpose: Ranker ranks on a phone with no Mac (DEVQA Q90),
#: and a workout is logged live on a phone with no Mac (its WorkoutStore),
#: which a description drawing the hub's answers cannot do. On the phone the
#: description is still the optional "(described)" twin.
MAC_RETIRED = frozenset({"ranker", "workout"})


def bundled(folder: pathlib.Path | None = None) -> tuple[list[TabSpec], list[dict]]:
    """(valid built-in descriptions, [{name, why}] skipped), by order then name.
    A file must be named after the built-in it describes."""
    good, skipped = [], []
    for path in sorted((folder or BUILTIN_DIR).glob("*.json")):
        try:
            spec = TabSpec.model_validate_json(path.read_text(encoding="utf-8"),
                                               context={"builtin": True})
        except (OSError, ValidationError, ValueError) as e:
            why = (str(e.errors()[0].get("msg", "not a tab")) if isinstance(e, ValidationError)
                   else "not a tab").removeprefix("Value error, ")
            logger.warning("Built-in tab file %s skipped: %s", path.name, why)
            skipped.append({"name": path.stem, "why": why})
            continue
        if spec.name != path.stem or spec.name not in RESERVED:
            logger.warning("Built-in tab file %s skipped: it must describe the built-in it is named for",
                           path.name)
            skipped.append({"name": path.stem, "why": "a built-in file describes the built-in it is named for"})
            continue
        good.append(spec)
    good.sort(key=lambda s: (s.order, s.name))
    return good, skipped


def builtin(name: str, folder: pathlib.Path | None = None) -> TabSpec | None:
    return next((s for s in bundled(folder)[0] if s.name == name), None)


def find(db, name: str) -> TabSpec | None:
    """The description a name means: a built-in's shipped file, else the user's row."""
    if name in RESERVED:
        return builtin(name)
    return db.custom_tab(name)
