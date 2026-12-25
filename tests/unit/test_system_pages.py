"""The published system pages (MACTranslate, MAChat, MACPhotos) describe this code."""
from __future__ import annotations

import json
import re

import pytest

from scripts.system_pages import PAGES, ROOT, page, to_site

NAMES = ("mactranslate", "machat", "macphotos")


def _content(name: str) -> dict:
    text = (PAGES / f"{name}.html").read_text(encoding="utf-8")
    return json.loads(re.search(r"window\.SYSTEM = (\{.*?\n\});", text, re.S).group(1))


@pytest.mark.parametrize("name", NAMES)
def test_every_file_it_names_is_there_and_every_example_has_every_step(name):
    s = _content(name)
    for step, files in page(PAGES / f"{name}.html")["steps"].items():
        for f in files:
            assert (ROOT / f).exists(), f"{name}, {step}: {f} is gone. Correct the page and its commit."
    assert all(len(x["at"]) == len(s["steps"]) for x in s["examples"])
    assert re.fullmatch(r"[0-9a-f]{8,}", s["commit"])


def test_the_numbers_are_the_code_s():
    from assistant.config import PhotosConfig
    from assistant.features.ask import chat
    from assistant.photos import objects
    text = {n: json.dumps(_content(n), ensure_ascii=False) for n in NAMES}
    assert f"At most {chat.MAX_ROUNDS} rounds" in text["machat"]
    assert f"fills {chat.FOLD_AT:.0%} of" in text["machat"]
    assert f"the top {objects.VERIFY_TOP} are checked" in text["macphotos"]
    assert f"Shows {PhotosConfig().k} photos" in text["macphotos"]


def test_the_copy_for_the_website_is_a_whole_page_in_its_colours(tmp_path):
    to_site(tmp_path)
    s = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert s.startswith("<!DOCTYPE html>") and s.count("<body>") == 1 and "--bg:#0B1220" in s
    assert "prefers-color-scheme: dark" not in s[:s.index("<body>")]
    assert (tmp_path / "machat.html").exists() and 'href="machat.html"' in s
