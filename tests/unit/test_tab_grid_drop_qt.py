"""The grid, the drop zone and the many-list editor on the Mac, by real
input, through the Ranker description: a header click sorts, the Columns menu
keeps its ticks, Copy puts the rows on the clipboard, a dropped file goes up,
and an edited ranking says "Unsaved changes" until Save. Invented tables, the
scratch Ranker store, the Flask test client."""
from __future__ import annotations

import io
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl  # noqa: E402
from PyQt6.QtGui import QDropEvent, QGuiApplication  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QTableWidget  # noqa: E402

from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.calendar_ui.playground.table_blocks import Drop, Grid  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def api(fresh_calendar, tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_RANKER", str(tmp_path / "ranker.json"))
    from assistant.api.server import create_app
    return create_app().test_client()


def _panel(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}

    def raw(method, path, files):
        r = api.open(path, method=method, data={p: (io.BytesIO(b), n) for p, (n, b) in files},
                     content_type="multipart/form-data")
        return r.status_code, r.data
    p = TabPanel("ranker", "Ranker", TabClient(transport=go, raw=raw), sync=True)
    p.resize(1000, 900)
    p.show()
    p.reload()
    return p


def _seed(api):
    rows = [{"Id": str(i), "Name": n, "Score": s} for i, (n, s) in enumerate(
        [("Alder", 30), ("Birch", 90), ("Cedar", 60)], 1)]
    api.put("/ranker/table", json={"table": {"filename": "t.csv", "columns": [
        {"name": "Id", "label": "Id"}, {"name": "Name", "label": "Name"}, {"name": "Score", "label": "Score"}],
        "rows": rows}, "table_at": 5000.0})
    api.put("/ranker/presets/Best", json={"key": "Id", "derived": [], "filters": [], "show": [],
                                          "criteria": [{"column": "Score", "better": "higher", "weight": 1}]})


def click(w):
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def _column(g: QTableWidget, label: str) -> list[str]:
    j = next(c for c in range(g.columnCount()) if g.horizontalHeaderItem(c).text() == label)
    return [g.item(r, j).text() for r in range(g.rowCount())]


def test_a_header_click_sorts_and_copy_takes_the_rows_as_shown(qapp, api):
    _seed(api)
    p = _panel(api)
    g = p.findChild(QTableWidget, "pg_grid_table")
    assert _column(g, "Name") == ["Birch", "Cedar", "Alder"]          # best first
    head = g.horizontalHeader()
    j = next(c for c in range(g.columnCount()) if g.horizontalHeaderItem(c).text() == "Name")
    QTest.mouseClick(head.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(head.sectionViewportPosition(j) + 5, 5))
    assert sorted(_column(g, "Name")) in (_column(g, "Name"), _column(g, "Name")[::-1])
    click(p.findChild(QPushButton, "pg_grid_copy"))
    copied = QGuiApplication.clipboard().text().splitlines()
    assert copied[0].split("\t")[:3] == ["#", "Score", "Id"] and len(copied) == 4
    assert "Score: 100" in g.item(0, 0).toolTip() or "Score: " in g.item(1, 0).toolTip()


def test_the_columns_menu_keeps_its_ticks(qapp, api):
    _seed(api)
    p = _panel(api)
    grid = p.findChildren(Grid)[0]
    grid.cols_btn.click()
    menu = grid.columns_menu
    name = next(a for a in menu.actions() if a.text() == "Name")
    name.trigger()                                        # untick Name, then the menu closes
    menu.hide()
    from assistant.features.ranker import store
    assert store.load()["presets"]["Best"]["show"] == ["Id", "Score"]
    labels = [p.findChild(QTableWidget, "pg_grid_table").horizontalHeaderItem(c).text()
              for c in range(p.findChild(QTableWidget, "pg_grid_table").columnCount())]
    assert "Name" not in labels and p.findChild(type(grid.cols_btn), "pg_grid_columns").text() == "Columns: 1 of 2 ▾"


def test_a_dropped_csv_is_ranked(qapp, api, tmp_path):
    api.put("/ranker/presets/Best", json={"key": "Id", "derived": [], "filters": [], "show": [],
                                          "criteria": [{"column": "Score", "better": "higher", "weight": 1}]})
    p = _panel(api)
    assert p.findChild(QLabel, "pg_grid_empty") is not None
    f = tmp_path / "rows.csv"
    f.write_text("Id,Score\n1,5\n2,9\n")
    drop = p.findChildren(Drop)[0]
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(f))])
    ev = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier)
    drop.dropEvent(ev)
    assert p.findChild(QLabel, "pg_drop_status").text() == "rows.csv · 2 rows · 2 columns"
    assert _column(p.findChild(QTableWidget, "pg_grid_table"), "Id") == ["2", "1"]
    other = tmp_path / "notes.docx"
    other.write_bytes(b"x")
    drop = p.findChildren(Drop)[0]
    drop.send_paths([str(other)])
    assert "Can't read notes.docx" in p.findChild(QLabel, "pg_drop_said").text()


def test_an_edited_ranking_says_unsaved_until_save(qapp, api):
    _seed(api)
    p = _panel(api)
    assert p.findChild(QLabel, "pg_le_dirty").text() == ""
    click(p.findChildren(QPushButton, "pg_le_add")[1])              # a condition
    assert p.findChild(QLabel, "pg_le_dirty").text() == "Unsaved changes"
    filters = p.findChildren(QTableWidget, "pg_le_table")[1]
    col = filters.cellWidget(0, 0)
    assert isinstance(col, QComboBox)
    col.setCurrentIndex(col.findData("Score"))
    filters.item(0, 2).setText("50")
    click(p.findChild(QPushButton, "pg_le_save"))
    from assistant.features.ranker import store
    assert store.load()["presets"]["Best"]["filters"] == [{"column": "Score", "op": ">=", "value": "50"}]
    assert _column(p.findChild(QTableWidget, "pg_grid_table"), "Name") == ["Birch", "Cedar"]
    assert p.findChild(QLabel, "pg_le_dirty").text() == ""
