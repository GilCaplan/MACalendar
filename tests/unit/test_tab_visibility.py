"""The person's own tabs have a Show switch like the built-in ones: GET /tabs
lists every tab with `visible`, PATCH /tabs/<name>/visible writes the hub's
`features:` map (key `tab:<name>`), the Mac's sidebar leaves a hidden one out
and Settings ▸ Tabs lists a switch per tab by itself. Invented tabs, the
Flask test client, a scratch config.yaml."""
from __future__ import annotations

import os

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

PLANTS = {"name": "plants", "label": "Plants", "fields": [{"key": "name"}],
          "blocks": [{"type": "list", "id": "all"}]}


@pytest.fixture
def api(fresh_calendar, tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("features:\n  jude: true\n")
    monkeypatch.setenv("MACALENDAR_CONFIG", str(cfg))
    from assistant.api.server import create_app
    client = create_app().test_client()
    client.cfg = cfg
    assert client.put("/tabs/plants", json=PLANTS).status_code < 300
    return client


def test_a_tab_is_listed_visible_and_can_be_hidden_and_shown(api):
    assert api.get("/tabs").get_json()["tabs"][0]["visible"] is True
    r = api.patch("/tabs/plants/visible", json={"visible": False})
    assert r.status_code == 200
    assert yaml.safe_load(api.cfg.read_text())["features"] == {"jude": True, "tab:plants": False}
    listed = api.get("/tabs").get_json()["tabs"]
    assert [(t["name"], t["visible"]) for t in listed] == [("plants", False)]   # still listed
    api.patch("/tabs/plants/visible", json={"visible": True})
    assert api.get("/tabs").get_json()["tabs"][0]["visible"] is True


def test_the_switch_refuses_an_unknown_tab_and_a_non_boolean(api):
    assert api.patch("/tabs/ghost/visible", json={"visible": False}).status_code == 404
    assert api.patch("/tabs/plants/visible", json={"visible": "no"}).status_code == 400
    assert "tab:" not in api.cfg.read_text()


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_mac_sidebar_leaves_a_hidden_tab_out_but_settings_still_lists_it(qapp, api):
    from tests.unit.test_tab_renderer_qt import _Window

    from assistant.calendar_ui.playground.host import CustomTabs
    from assistant.playground.client import TabClient

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    w = _Window()
    host = CustomTabs(w, TabClient(transport=go), sync=True)
    host.refresh()
    assert host.modes() == [("Plants", "plants")] and host.listed == [("plants", "Plants", True)]
    host.set_visible("plants", False)
    assert host.modes() == [] and "plants" not in w._panels
    assert host.listed == [("plants", "Plants", False)]
    host.set_visible("plants", True)
    assert host.modes() == [("Plants", "plants")]
