"""The published system pages (engine, MACTranslate, MAChat, MACPhotos) describe this code."""
from __future__ import annotations

import json
import re

import pytest

from scripts.system_pages import PAGES, ROOT, page, to_site

NAMES = sorted(p.stem for p in PAGES.glob("*.html") if "window.SYSTEM" in p.read_text(encoding="utf-8"))


def _content(name: str) -> dict:
    text = (PAGES / f"{name}.html").read_text(encoding="utf-8")
    return json.loads(re.search(r"window\.SYSTEM = (\{.*?\n\});", text, re.S).group(1))


def _kit(name: str, part: str) -> str:
    k = next(k for k in _content(name)["kit"] if k["name"] == part)
    return " ".join([k["short"], *k["more"], *k["tech"]])


def test_the_four_systems_with_a_model_have_a_page():
    assert {"engine", "mactranslate", "machat", "macphotos"} <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_every_file_it_names_is_there_and_every_picture_can_be_drawn(name):
    s = _content(name)
    for step, files in page(PAGES / f"{name}.html")["steps"].items():
        for f in files:
            assert (ROOT / f).exists(), f"{name}, {step}: {f} is gone. Correct the page and its commit."
    viewer = (PAGES / "system.js").read_text(encoding="utf-8")
    drawn = set(re.findall(r"^    (\w+): (?:f|\(\)) =>", viewer, re.M))
    for x in s["examples"]:
        steps = x.get("steps", s["steps"])
        assert {f["v"] for f in x["frames"]} <= drawn
        assert all(0 <= f["s"] < len(steps) == 6 for f in x["frames"])
    icons = {k["icon"] for k in [*s["kit"], *(k for x in s["examples"] for k in x.get("kit", []))]} | {st["icon"] for x in s["examples"] for st in [*s["steps"], *x.get("steps", [])]}
    assert all(re.search(rf"\b{i}: 'M", viewer) for i in icons), icons
    assert all(len(k) == 4 for k in [s["kit"], *(x["kit"] for x in s["examples"] if "kit" in x)]) and re.fullmatch(r"[0-9a-f]{8,}", s["commit"])


@pytest.mark.parametrize("name", NAMES)
def test_every_page_can_be_reached_from_every_other(name):
    assert f"'{name}.html'" in (PAGES / "system.js").read_text(encoding="utf-8")


def test_the_numbers_and_lists_are_the_code_s():
    from assistant.config import GpuConfig, OllamaConfig, PhotosConfig
    from assistant.engine.llmjudge import llmjudge
    from assistant.features.ask import chat, tools
    from assistant.features.translate import languages
    from assistant.gpu import guard, keeper
    from assistant.photos import imaging, objects
    text = {n: json.dumps(_content(n), ensure_ascii=False) for n in NAMES}
    assert f"{chat.MAX_ROUNDS} rounds at most" in text["machat"]
    assert f"fold at {chat.FOLD_AT:.0%}" in text["machat"]
    assert f"{len(tools.TOOLS)} look-ups" in text["machat"]
    asked = [v for k, v in chat.TONGUES.items() if k != "same"]
    assert f"in {len(asked)}" in _kit("machat", "Languages") and all(t in _kit("machat", "Languages") for t in asked)
    assert all(languages.name(c) in _kit("mactranslate", "Languages") for c in languages.OFFERED)
    assert f"top {objects.VERIFY_TOP} looked at twice" in text["macphotos"]
    assert f"{PhotosConfig().k} shown" in text["macphotos"]
    kinds = _kit("macphotos", "Files").lower()
    assert all(e.strip(".") in kinds for e in imaging.EXTENSIONS if e not in (".jpeg", ".heif", ".tif"))
    limits = guard.Limits()
    assert f"{limits.margin_mib / 1024:g} GB kept free" in text["engine"]
    assert f"{limits.desktop_mib / 1024:g} GB more for the screen, {limits.game_mib_free / 1024:g} more in a game" in text["engine"]
    assert f"every {keeper.EVERY_S:g} seconds" in text["engine"]
    assert f"{GpuConfig().keep_loaded.rstrip('m')} minutes, yours to change" in text["engine"]
    assert f"{llmjudge.MAX_REENTRIES} retries at most" in text["engine"]
    assert OllamaConfig().model == "llama3.1:8b" and "Llama 3.1 8B" in text["engine"]


def test_the_other_tabs_count_as_the_code_does():
    from assistant.engine.label import train
    from assistant.features.flashcards import cardformat, fsrs
    from assistant.jude import followup
    text, viewer = json.dumps(_content("tabs"), ensure_ascii=False), (PAGES / "system.js").read_text(encoding="utf-8")
    weights = re.search(r"const W = \[(.*?)\]", viewer).group(1)
    assert tuple(float(w) for w in weights.split(",")) == fsrs.W and f"Math.min({fsrs.MAX_DAYS}," in viewer
    assert f"back in {fsrs.RELEARN_MINUTES} minutes" in text and len(cardformat.TYPES) == 7 and "Seven kinds" in text
    assert f"count {train.PERSONAL_WEIGHT} times" in text and f"Needs {train.MIN_PERSONAL_TO_JUDGE} answers" in text
    assert f"lose {train.GENERIC_TOLERANCE * 100:g} points" in text
    assert f"reuses {followup.MAX_SOURCES} of them" in text


@pytest.mark.parametrize("name", NAMES)
def test_every_word_is_in_english(name):
    """Gil, 2026-12-25: all information in English. Another language is drawn (~~~~), and written only as an
    output the reader picks; the first one offered is English."""
    s = _content(name)
    outs = s.pop("outs", [])
    assert not outs or outs[0]["name"] == "English"
    assert not re.search(r"[\u0370-\u06ff]", json.dumps([s, outs[:1]], ensure_ascii=False))


def test_the_languages_to_pick_are_the_ones_the_app_offers():
    from assistant.features.ask import chat
    from assistant.features.translate import languages
    offered = {n: {o["name"] for o in _content(n)["outs"]} for n in ("mactranslate", "machat")}
    assert offered["mactranslate"] == {languages.name(c) for c in languages.OFFERED}
    assert offered["machat"] == {v for k, v in chat.TONGUES.items() if k != "same"}


@pytest.mark.parametrize("name", NAMES)
def test_each_system_has_its_own_picture_at_more_and_technical(name):
    s = _content(name)
    for x in s["examples"]:
        inside = x.get("inside") or s["inside"]
        ids = {st["id"] for st in x.get("steps", s["steps"])}
        assert len(inside) == 2
        for part in inside:
            lit = set(" ".join(re.findall(r'data-on="([^"]*)"', json.dumps(part, ensure_ascii=False).replace('\\"', '"'))).split())
            assert lit <= ids, f"{name}, {part['title']}: no step called {lit - ids}"


def test_machat_shows_every_look_up():
    from assistant.features.ask import tools
    assert len(_content("machat")["inside"][0]["pick"]) == len(tools.TOOLS)


def test_no_page_says_only_one_computer_has_an_engine():
    s = (PAGES / "explorer.html").read_text(encoding="utf-8")
    assert not re.search(r"no parser|contains a parser|thin client", s, re.I)


def test_the_copy_for_the_website_is_a_whole_page_in_its_colours(tmp_path):
    to_site(tmp_path)
    s = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert s.startswith("<!DOCTYPE html>") and s.count("<body>") == 1 and "--bg:#0B1220" in s
    assert "prefers-color-scheme: dark" not in s[:s.index("<body>")]
    assert all((tmp_path / f"{n}.html").exists() for n in NAMES) and 'href="machat.html"' in s
