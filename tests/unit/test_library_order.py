"""The library in Sefaria's order (Gil, 2026-12-05: "should have everything by
hierarchy ... look at the sefaria website to see the order"). Every level had
sorted A to Z: Chasidut first, and the Torah read Deuteronomy, Exodus, Genesis.
An invented folder of empty files under the public section names."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from assistant.playground import library, library_order  # noqa: E402

LAYOUT = {
    "": ["Chasidut/", "Halakhah/", "Mishnah/", "Talmud/", "Tanakh/", "Reference/", "Tosefta/", "Midrash/"],
    "Tanakh": ["Rishonim on Tanakh/", "Writings/", "Torah/", "Prophets/", "Targum/"],
    "Tanakh/Torah": ["Deuteronomy", "Exodus", "Genesis", "Leviticus", "Numbers"],
    "Mishnah": ["Seder Tahorot/", "Acharonim on Mishnah/", "Seder Moed/", "Seder Zeraim/", "Rishonim on Mishnah/"],
    "Mishnah/Seder Moed": ["Mishnah Yoma", "Mishnah Shabbat", "Mishnah Chagigah", "Mishnah Eruvin", "Mishnah Shekalim"],
    "Talmud": ["Yerushalmi/", "Bavli/"],
}


@pytest.fixture
def root(tmp_path):
    for path, names in LAYOUT.items():
        for n in names:
            d = tmp_path / "en" / path
            d.mkdir(parents=True, exist_ok=True)
            if n.endswith("/"):
                (d / n[:-1]).mkdir(exist_ok=True)
                (d / n[:-1] / "keep.md").write_text("[x 1:1] x\n", encoding="utf-8")
            else:
                (d / f"{n}.md").write_text(f"[{n} 1:1] x\n", encoding="utf-8")
    return tmp_path


def _level(root, path):
    got = library.browse(root, path)
    return [f["name"] for f in got["folders"]] + [w["name"] for w in got["works"] if w["name"] != "keep"]


@pytest.mark.parametrize("path, order", [
    ("", ["Tanakh", "Mishnah", "Tosefta", "Talmud", "Midrash", "Halakhah", "Chasidut", "Reference"]),
    ("Tanakh", ["Torah", "Prophets", "Writings", "Targum", "Rishonim on Tanakh"]),
    ("Tanakh/Torah", ["Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy"]),
    ("Mishnah", ["Seder Zeraim", "Seder Moed", "Seder Tahorot", "Rishonim on Mishnah", "Acharonim on Mishnah"]),
    ("Mishnah/Seder Moed", ["Mishnah Shabbat", "Mishnah Eruvin", "Mishnah Shekalim", "Mishnah Yoma",
                            "Mishnah Chagigah"]),
    ("Talmud", ["Bavli", "Yerushalmi"]),
])
def test_each_level_is_in_sefarias_order(root, path, order):
    assert _level(root, path) == order


def test_a_name_not_listed_follows_the_listed_ones_a_to_z():
    names = ["Zebra Notes", "Genesis", "Apple Notes", "Rishonim on Something", "Exodus"]
    assert sorted(names, key=library_order.key) == ["Genesis", "Exodus", "Apple Notes", "Zebra Notes",
                                                    "Rishonim on Something"]


def test_the_pc_plan_dialog_browses_by_section_and_adds_a_book(root):
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from assistant.calendar_ui.playground import blocks
    dlg = blocks.ReadingPlanDialog({"works": []}, lambda q: [], browse=lambda p: library.browse(root, p))
    dlg.show()
    top = [dlg.tree.topLevelItem(i).text(0).split("   ")[0] for i in range(dlg.tree.topLevelItemCount())]
    assert top[:4] == ["Tanakh", "Mishnah", "Tosefta", "Talmud"]
    tanakh = dlg.tree.topLevelItem(0)
    tanakh.setExpanded(True)
    app.processEvents()
    torah = tanakh.child(0)
    torah.setExpanded(True)
    app.processEvents()
    assert [torah.child(i).text(0) for i in range(torah.childCount())][:2] == ["Genesis", "Exodus"]
    dlg.tree.itemDoubleClicked.emit(torah.child(0), 0)
    assert [dlg.part(i)["work"] for i in range(dlg.parts.topLevelItemCount())] == ["Genesis"]


def test_the_phone_plan_shows_where_and_browses_to_pick():
    import pathlib
    ios = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Playground"
    blocks_src = (ios / "PlaygroundBlocks.swift").read_text(encoding="utf-8")
    lib = (ios / "LibraryView.swift").read_text(encoding="utf-8")
    assert 'Text(verbatim: w["where"].string)' in blocks_src and '"plan-browse-library"' in blocks_src
    assert "var onPick: ((PlayValue) -> Void)? = nil" in lib and "if let onPick {" in lib
