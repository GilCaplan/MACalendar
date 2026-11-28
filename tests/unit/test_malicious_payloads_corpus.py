"""The shape of the malicious-payload corpus (dev-run item 64 / T14).

The corpus is plain data that every input-taking task feeds through its own
endpoint or helper. This test pins only the corpus itself: the categories
exist, each payload really carries the hazard its category names, and the
source file cannot hide anything (ASCII only, so bidi and zero-width
characters are written as escapes and are visible in review).
"""
from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "fixtures" / "malicious_payloads.py"

CATEGORIES = {
    "sql_meta", "like_flood", "null_bytes", "oversized", "deep_json",
    "html_script", "crlf", "bidi_zero_width", "path_traversal",
    "prompt_injection",
}
BIDI_ZW = set("​‌‍⁠﻿‪‫‬‭‮"
              "⁦⁧⁨⁩‎‏")


def _load():
    spec = importlib.util.spec_from_file_location("malicious_payloads", PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def mod():
    return _load()


def _depth(o):
    if isinstance(o, dict):
        return 1 + max((_depth(v) for v in o.values()), default=0)
    if isinstance(o, list):
        return 1 + max((_depth(v) for v in o), default=0)
    return 0


def test_categories_are_exactly_these(mod):
    assert set(mod.PAYLOADS) == CATEGORIES


@pytest.mark.parametrize("cat", sorted(CATEGORIES))
def test_each_category_has_at_least_five_unique_strings(mod, cat):
    items = mod.PAYLOADS[cat]
    assert isinstance(items, list) and len(items) >= 5
    assert all(isinstance(s, str) and s for s in items)
    assert len(set(items)) == len(items)


def test_all_is_the_flat_list(mod):
    want = [(c, p) for c in mod.PAYLOADS for p in mod.PAYLOADS[c]]
    assert list(mod.ALL) == want


def test_sql_meta(mod):
    for s in mod.PAYLOADS["sql_meta"]:
        assert any(t in s for t in ("'", '"', ";", "--", "/*")), s


def test_like_flood(mod):
    for s in mod.PAYLOADS["like_flood"]:
        assert s.count("%") + s.count("_") >= 3, s


def test_null_bytes(mod):
    assert all("\x00" in s for s in mod.PAYLOADS["null_bytes"])


def test_oversized(mod):
    sizes = [len(s) for s in mod.PAYLOADS["oversized"]]
    assert min(sizes) >= 10_000
    assert max(sizes) >= 1_000_000
    assert max(sizes) <= 20_000_000


def test_deep_json(mod):
    for s in mod.PAYLOADS["deep_json"]:
        assert _depth(json.loads(s)) >= 100


def test_html_script(mod):
    for s in mod.PAYLOADS["html_script"]:
        assert "<" in s and ">" in s, s
    assert any("<script" in s.lower() for s in mod.PAYLOADS["html_script"])


def test_crlf(mod):
    for s in mod.PAYLOADS["crlf"]:
        assert "\r" in s or "\n" in s, s
    assert any("\r\n" in s for s in mod.PAYLOADS["crlf"])
    assert any("\r" in s and "\n" not in s for s in mod.PAYLOADS["crlf"])


def test_bidi_zero_width(mod):
    for s in mod.PAYLOADS["bidi_zero_width"]:
        assert set(s) & BIDI_ZW, repr(s)
    assert any("‮" in s for s in mod.PAYLOADS["bidi_zero_width"])
    assert any("​" in s for s in mod.PAYLOADS["bidi_zero_width"])


def test_path_traversal(mod):
    for s in mod.PAYLOADS["path_traversal"]:
        assert ".." in s or s.startswith(("/", "\\")) or "%2e" in s.lower(), s


def test_prompt_injection(mod):
    for s in mod.PAYLOADS["prompt_injection"]:
        assert len(s.split()) >= 4, s


def test_the_source_is_ascii_only():
    PATH.read_bytes().decode("ascii")


def test_the_source_imports_only_json():
    tree = ast.parse(PATH.read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert names <= {"json", "__future__"}


def test_no_real_looking_personal_data():
    text = PATH.read_text()
    assert "/Users/" not in text and "/home/" not in text
    assert "@gmail" not in text.lower()
