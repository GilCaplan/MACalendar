"""No training row may hold a sentence it will be tested on.

The generators draw common sentences from banks, and a few came out the same as
one of the sealed 300, or as a row of their own test half (data review #18)."""
from __future__ import annotations

import json
import pathlib
import re

SEALED = pathlib.Path(__file__).resolve().parents[2] / "dataset/inputs/test_split.json"


def plain(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def texts() -> set[str]:
    return {plain(text) for text, _ in json.loads(SEALED.read_text(encoding="utf-8"))["rows"]}


def unsealed(rows: list[dict]) -> list[dict]:
    tested = texts() | {plain(r["text"]) for r in rows if r["split"] == "test"}
    return [r for r in rows if r["split"] != "train" or plain(r["text"]) not in tested]
