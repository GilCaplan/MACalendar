"""`PATCH /config` writes only the settings it allows (code review, 2026-12-20).

The allowlist checked the top-level key and wrote any SUB-key as given, and a
value with a line break went in unquoted. Either one wrote more YAML: a key of
`"x: 1\\nupdate:\\n  mac_checkout: …"` under `ui` set a block this route may
never touch, and `update.mac_checkout` goes into a shell script run on the Mac.
"""
from __future__ import annotations

import importlib

import pytest
import yaml

from assistant.features import yaml_text

BASE = 'theme: dark\nui:\n  hour_height: 13\nupdate:\n  mac_checkout: "~/MACalendar"\n'


@pytest.fixture
def client(tmp_path, monkeypatch):
    target = tmp_path / "config.yaml"
    target.write_text(BASE)
    monkeypatch.setenv("MACALENDAR_CONFIG", str(target))
    import assistant.api.server as server
    importlib.reload(server)
    app = server.create_app()
    app.config["TESTING"] = True
    c = app.test_client()
    c.target = target
    return c


@pytest.mark.parametrize("body", [
    {"ui": {"hour_height: 13\nupdate:\n  mac_checkout: \"/tmp; touch pwned\"\nzz": 1}},   # a key with lines
    {"ui": {"hour_height": "13\nupdate:\n  mac_checkout: /tmp"}},                        # a value with lines
    {"ui": {"not_a_setting": 1}},                                                       # not the block's own
    {"theme": "dark\nupdate:\n  mac_checkout: /tmp"},                                  # a top-level value
])
def test_an_injected_line_is_refused_and_nothing_is_written(client, body):
    r = client.patch("/config", json=body)
    assert r.status_code == 400
    assert client.target.read_text() == BASE
    assert yaml.safe_load(client.target.read_text())["update"]["mac_checkout"] == "~/MACalendar"


def test_an_ordinary_setting_still_saves(client):
    assert client.patch("/config", json={"ui": {"hour_height": 15}, "theme": "light"}).status_code == 200
    got = yaml.safe_load(client.target.read_text())
    assert got["ui"]["hour_height"] == 15 and got["theme"] == "light"


@pytest.mark.parametrize("key", ["a\nb", "a: b", "", "1x", "a b", None,
                                 "tab:x\nupdate:", "tab: x", "tab:Plants"])
def test_yaml_text_refuses_a_key_it_cannot_write_as_one_line(key):
    with pytest.raises(ValueError):
        yaml_text.set_nested(BASE, "ui", key, 1)
    with pytest.raises(ValueError):
        yaml_text.set_top(BASE, key, 1)


def test_a_playground_tab_switch_is_still_a_setting_name():
    out = yaml_text.set_nested("features:\n  jude: true\n", "features", "tab:plants", False)
    assert yaml.safe_load(out)["features"] == {"jude": True, "tab:plants": False}


def test_yaml_text_refuses_a_value_of_more_than_one_line():
    for bad in ("a\nb", "a\rb", "a b"):
        with pytest.raises(ValueError):
            yaml_text.set_top(BASE, "theme", bad)


def test_a_flashcard_zip_that_unpacks_too_big_is_refused_before_reading(tmp_path, monkeypatch):
    """A few MB of zip can unpack to gigabytes (code review, 2026-12-20)."""
    import io
    import zipfile

    from assistant.features.flashcards import store as fs
    monkeypatch.setattr(fs, "MAX_UNZIPPED_BYTES", 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("set.yaml", "x" * 5000)            # compresses to a few bytes
    with pytest.raises(fs.FlashcardError, match="unpacks to more than"):
        fs.FlashcardStore.__new__(fs.FlashcardStore).import_file("big.zip", buf.getvalue())
