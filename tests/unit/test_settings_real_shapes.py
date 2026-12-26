"""The settings dialog against the shapes Gil's Mac actually has.

The dialog crashed the live app on open — not with a traceback in a log, but
with SIGABRT: PyQt6 turns an unhandled exception inside a slot into qFatal(),
so an AttributeError raised while building the dialog takes the whole calendar
process (and, via the launcher, the API and the HUD) down with it.

    AttributeError: 'Pipeline' object has no attribute '_confirmer'

`Pipeline._confirmer` was deleted in e3ea4f6 ("Delete the Mac's dead half"),
when parsing and execution moved into the API process — but the dialog kept
reading it, and BOTH settings suites' `_Pipeline` doubles had invented one, so
the suites stayed green while the real app aborted. That is the whole lesson of
this file: **the doubles here are deliberately no more capable than the real
objects.** `_StrictPipeline` raises AttributeError for anything the real
Pipeline does not have, so the next attribute the dialog invents fails here
rather than on Gil's screen.

The rest is the same class of failure, from the other real store:

* his config.yaml predates the notifications and observance work, so it has
  NO `notifications:`, `observance:` or `engine:` section — the dialog must
  open against the pydantic defaults and the save must CREATE those sections;
* ~/.assistant_tools/categories.json is hand-editable and merged over the
  defaults, so a row can carry a null colour, a colour Qt cannot parse, a
  non-ascii name, or a duplicate of another row's name. A bad row must degrade
  to the default dot / Default lead, never abort the dialog.
"""
from __future__ import annotations

import json
import queue

import pytest

pytest.importorskip("PyQt6")

import yaml  # noqa: E402
from PyQt6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QPushButton,
    QWidget,
)

from assistant import config_store  # noqa: E402
from assistant.actions.calendar import categories as categories_mod  # noqa: E402
from assistant.calendar_ui.settings_dialog import open_settings  # noqa: E402
from assistant.config import load_config  # noqa: E402
from assistant.tts.speaker import Speaker  # noqa: E402
from tests.unit._settings_driver import drive_settings  # noqa: E402

# A faithful trim of the live config.yaml: the sections it HAS, and none of the
# three it does not. Anything the dialog reads out of notifications/observance/
# engine therefore comes from the pydantic defaults, and saving has to create
# those sections rather than assume them.
REAL_SHAPED_CONFIG = """\
hotkey:
  modifiers: [ctrl]
  key: "j"

stt_engine: "mlx"

ollama:
  model: "llama3.1:8b"

confirmation_level: 0
verify_fast_path: true
self_check_apply: false

audio:
  review_before_send: true
  review_seconds: 3

tts:
  mute: false
  voice: "Samantha"
  rate: 200

nlu:
  event_keywords: [meeting, appointment, activity]

theme: "dark"  # "light" | "dark" - default theme on startup

ui:
  font_month: 19
  accent_color: "#f5a524"
  show_timer: true
  show_workout: false
  show_coursework: false
  thinking_auto_open: true  # a key pydantic does not declare — must be ignored

hebrew_calendar:
  display_mode: "both"
  show_holidays: true
  israel_holidays: true
"""

# Hand-edited categories.json, merged over the built-in defaults by
# categories._load(). Every entry here is a shape the dot-drawing or the
# per-category combo used to be assumed away.
ODD_CATEGORIES = {
    "categories": [
        # Overrides a BUILT-IN category's colour with null. QColor(None) raises
        # TypeError — this is the entry that would abort the dialog.
        {"name": "Work", "color": None},
        # A colour Qt cannot parse: QColor() is constructed but invalid, so the
        # brush would be drawn with an undefined colour.
        {"name": "Bad Colour", "color": "not-a-colour"},
        # Non-ascii, spaces and an emoji in a name used verbatim as a widget
        # objectName and as a YAML mapping key on save.
        {"name": "Café Meetings ☕", "color": "#ff8800"},
        # No colour key at all.
        {"name": "No Colour Key"},
        # Blank name — categories._load() drops it; asserted so a change there
        # does not quietly start producing a nameless row.
        {"name": "   ", "color": "#123456"},
        # The same new name twice: categories._load() snapshots its index
        # before the merge loop, so BOTH are appended and all_categories()
        # really does return two rows called "Duplicated".
        {"name": "Duplicated", "color": "#111111"},
        {"name": "Duplicated", "color": "#222222"},
    ]
    # …plus MANY more, appended below.
    + [{"name": f"Custom {i}", "color": "#3366aa"} for i in range(30)],
    "removed": [],
}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def real_config(tmp_path):
    """A real AppConfig parsed from a real-shaped config.yaml (scratch copy)."""
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(REAL_SHAPED_CONFIG)
    cfg = load_config(str(cfg_file))
    # The premise of every test below.
    raw = yaml.safe_load(REAL_SHAPED_CONFIG)
    assert "notifications" not in raw
    assert "observance" not in raw
    assert "engine" not in raw
    return cfg, cfg_file


@pytest.fixture
def odd_categories(tmp_path, monkeypatch, fresh_calendar):
    """Point the category store at the hand-edited file and clear its cache.

    CATEGORIES_PATH is a module constant read at import time (see
    tests/conftest.py), so the env var is too late here — the attribute is
    patched instead, and the mtime cache reset either side.
    """
    path = tmp_path / "categories.json"
    path.write_text(json.dumps(ODD_CATEGORIES, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(categories_mod, "CATEGORIES_PATH", str(path))
    monkeypatch.setattr(categories_mod, "_cache", None)
    monkeypatch.setattr(categories_mod, "_mtime", -1.0)
    yield path
    categories_mod._cache, categories_mod._mtime = None, -1.0


# ── doubles that are no more capable than the real objects ───────────


class _StrictPipeline:
    """assistant.pipeline.Pipeline's surface, and nothing the real one lacks.

    `_tts` is the REAL Speaker. Everything the window merely wires up is a
    no-op callable — but any *attribute* the dialog reaches for that the real
    Pipeline does not define raises, exactly as it does on Gil's Mac.
    """

    #: what the real Pipeline has and the dialog is allowed to touch
    _REAL_ATTRS = {"_tts", "status_queue", "config", "registry", "trigger",
                   "health_check", "speak"}

    def __init__(self, cfg):
        self._tts = Speaker(cfg.tts)
        self.status_queue: queue.Queue = queue.Queue()

    def __getattr__(self, name):
        if name in self._REAL_ATTRS:
            return lambda *a, **k: None
        raise AttributeError(f"'Pipeline' object has no attribute {name!r}")


class _Btn:
    def __init__(self):
        self.visible = True

    def setVisible(self, visible):
        self.visible = visible


class _Window(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self._pipeline = _StrictPipeline(cfg)
        self._config = cfg
        self._dark = cfg.theme == "dark"
        self._view_mode = "month"
        self._view_btn_coursework = _Btn()
        self._view_btn_workout = _Btn()
        self._view_btn_timer = _Btn()

    def show_toast(self, *_):
        pass

    def refresh_calendar(self):
        pass

    def _apply_ui_config(self):
        pass

    def _apply_theme(self, _dark):
        pass

    def _set_view(self, _mode):
        pass


def _drive(interact, failures):
    """The real dialog, handed over by `open_settings` (`_settings_driver`)."""
    drive_settings(interact, failures)


def _click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier,
                     QPoint(8, widget.height() // 2))


# ── the tests ────────────────────────────────────────────────────────


def test_the_store_cleans_the_odd_file(odd_categories):
    """Since categories are rows (DEVQA Q99), the odd file is TAKEN IN through
    a validating model: none of its bad shapes reaches anything that draws."""
    cats = categories_mod.all_categories()
    by_name: dict[str, list] = {}
    for c in cats:
        by_name.setdefault(c["name"], []).append(c)
    assert by_name["Work"][0]["color"] == "#3b82f6"     # null = the built-in's colour
    assert "Bad Colour" not in by_name                  # not a colour: the entry is dropped
    assert "Café Meetings ☕" in by_name
    assert len(by_name["Duplicated"]) == 1              # names are unique now; the last wins
    assert by_name["Duplicated"][0]["color"] == "#222222"
    assert "   " not in by_name and "" not in by_name   # blank name dropped
    assert len(cats) > 40                               # MANY categories


@pytest.fixture
def odd_rows_shown(monkeypatch):
    """The odd shapes handed STRAIGHT to the dialog, past the store that now
    cleans them: the dialog must survive them whatever path they come by."""
    rows = [dict(c, keywords=list(c["keywords"])) for c in categories_mod.DEFAULTS]
    by = {c["name"]: c for c in rows}
    for c in ODD_CATEGORIES["categories"]:
        name = str(c.get("name", "")).strip()
        if not name:
            continue
        if name in by:
            by[name].update(c)
        else:
            rows.append({"name": name, "color": c.get("color"), "alt": c.get("color"),
                         "keywords": [], "custom": True})
    monkeypatch.setattr(categories_mod, "_load", lambda: {"categories": rows, "removed": []})
    return rows


def test_dialog_opens_with_the_real_pipeline_and_a_sectionless_config(
        app, real_config, odd_rows_shown):
    """The crash, as a test: no `_confirmer`, no notifications/observance
    sections, and a category file full of bad rows — the dialog still opens."""
    cfg, _ = real_config
    window = _Window(cfg)
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        auto = next(cb for cb in dlg.findChildren(QCheckBox)
                    if cb.text().startswith("Auto-approve"))
        # Sourced from config.confirmation_level (0), NOT from the pipeline.
        seen["auto"] = auto.isChecked()
        # Defaults stood in for the three absent sections.
        seen["observance"] = dlg.findChild(QCheckBox, "observance_enabled_cb").isChecked()
        seen["notif"] = dlg.findChild(QCheckBox, "notif_enabled_cb").isChecked()
        lead = dlg.findChild(QComboBox, "notif_default_lead_combo")
        seen["lead"] = (lead.currentText(), lead.currentData())
        # Every odd row still rendered, at Default.
        for name in ("Work", "Bad Colour", "Café Meetings ☕", "No Colour Key",
                     "Duplicated", "Custom 29"):
            combo = dlg.findChild(QComboBox, f"notif_cat_lead_{name}")
            assert combo is not None, f"category row {name!r} missing"
            seen[f"row:{name}"] = combo.currentText()
        # The duplicate collapsed to a single row rather than two combos
        # fighting over one objectName.
        seen["dup_rows"] = len(dlg.findChildren(QComboBox, "notif_cat_lead_Duplicated"))
        dlg.reject()

    _drive(interact, failures)
    open_settings(window)                    # must not raise → must not qFatal
    if failures:
        raise failures[0]

    assert seen["auto"] is True              # confirmation_level: 0
    assert seen["observance"] is True        # ObservanceConfig default
    assert seen["notif"] is True             # NotificationsConfig default
    assert seen["lead"] == ("Off", 0)        # default_lead_minutes: 0
    assert seen["dup_rows"] == 1
    for name in ("Work", "Bad Colour", "Café Meetings ☕", "No Colour Key",
                 "Duplicated", "Custom 29"):
        assert seen[f"row:{name}"] == "Default"


def test_saving_creates_the_sections_the_live_config_never_had(
        app, real_config, odd_categories, monkeypatch):
    """Save against a config with no notifications/observance section: both are
    created, category_leads lands as a mapping, and a non-ascii category name
    survives the round-trip as a YAML key."""
    cfg, cfg_file = real_config
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg_file): real(updates, path))
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(cfg_file))

    window = _Window(cfg)
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        # The per-category rows sit in a fold that starts closed (2026-10-01):
        # open it as a person would, then use the row.
        _click(dlg.findChild(QWidget, "section_header_notifications"))
        fold = dlg.findChild(QWidget, "subfold_reminders_by_category")
        if not fold.isChecked():
            _click(fold)
        cafe = dlg.findChild(QComboBox, "notif_cat_lead_Café Meetings ☕")
        assert cafe.isVisibleTo(dlg), "the row is still folded away"
        assert cafe is not None, "the non-ascii category has no row"
        QTest.keyClicks(cafe, "M")                  # → "Muted" (0)
        seen["cafe"] = (cafe.currentText(), cafe.currentData())
        auto = next(cb for cb in dlg.findChildren(QCheckBox)
                    if cb.text().startswith("Auto-approve"))
        _click(auto)                                # on → off
        seen["auto_after_click"] = auto.isChecked()
        save = dlg.save_button
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert seen["cafe"] == ("Muted", 0)
    assert seen["auto_after_click"] is False

    data = yaml.safe_load(cfg_file.read_text())
    # Sections that did not exist before the save.
    assert data["notifications"]["enabled"] is True
    assert data["notifications"]["default_lead_minutes"] == 0
    assert data["notifications"]["category_leads"] == {"Café Meetings ☕": 0}
    assert data["observance"]["enabled"] is True
    assert data["engine"]["confirm_transcript"] is False
    # The one setting the auto-approve checkbox really drives.
    assert data["confirmation_level"] == 1
    assert cfg.confirmation_level == 1            # and in memory
    # Untouched neighbours and comments survive.
    assert data["hebrew_calendar"]["display_mode"] == "both"
    assert '# "light" | "dark" - default theme on startup' in cfg_file.read_text()


def test_a_pathological_category_list_does_not_abort_the_dialog(
        app, real_config, monkeypatch):
    """Entries categories._load() would never emit, in case something else
    does: a non-dict row, a None name, a name that is only whitespace."""
    cfg, _ = real_config
    monkeypatch.setattr(categories_mod, "all_categories", lambda: [
        "not a dict",
        None,
        {"name": None, "color": "#ffffff"},
        {"name": "  ", "color": "#ffffff"},
        {"color": "#ffffff"},                       # no name key at all
        {"name": "Survivor", "color": "#00ff00"},
    ])

    window = _Window(cfg)
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        seen["survivor"] = dlg.findChild(QComboBox, "notif_cat_lead_Survivor") is not None
        seen["rows"] = len([c for c in dlg.findChildren(QComboBox)
                            if (c.objectName() or "").startswith("notif_cat_lead_")])
        dlg.reject()

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert seen["survivor"] is True
    assert seen["rows"] == 1        # only the one usable entry got a row


def test_a_config_missing_a_brand_new_field_still_saves(app, real_config, monkeypatch):
    """The calendar GUI does not reload itself.

    So it can be running a config module from BEFORE a setting existed while
    lazily importing `settings_dialog` fresh from disk the moment Settings is
    opened. Gil hit exactly that on 2026-09-18: a new `agenda_card` checkbox
    raised `"NotificationsConfig" object has no field "agenda_card"` on a machine
    whose config.yaml had just been written perfectly well, and the dialog
    reported it as "Could not save config.yaml".

    A config object that refuses an unknown field must not turn a successful save
    into a failed one — the value is already on disk by then, and a restart picks
    it up.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QMessageBox
    cfg, cfg_path = real_config

    # The dialog catches its own exceptions and shows them, so the failure is a
    # MESSAGE BOX rather than a traceback. Record instead of display.
    shown: list = []
    monkeypatch.setattr(QMessageBox, "critical",
                        staticmethod(lambda *a, **k: shown.append(a[2] if len(a) > 2 else a)))

    class _Strict:
        """Refuses anything it was not born with, the way pydantic does."""
        __slots__ = ("enabled", "default_lead_minutes", "respect_observance",
                     "speak", "sound", "category_leads")

        def __init__(self):
            self.enabled = True
            self.default_lead_minutes = 0
            self.respect_observance = True
            self.speak = False
            self.sound = True
            self.category_leads = {}

    cfg.notifications = _Strict()                 # no `agenda_card`, on purpose
    window = _Window(cfg)
    failures: list = []

    def interact(dlg):
        save = dlg.save_button
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert not shown, (
        "saving with a config that lacks a newly-added field must not report an "
        f"error — it showed: {shown}")


def test_settings_tabs_has_an_account_switch_that_hides_the_tab(
        app, real_config, odd_categories, monkeypatch):
    """Settings › Tabs is drawn from the feature registry (Gil, 2026-09-28:
    "add account to tabs as an additional toggle on settings"), so Account is
    there beside Timer, and unticking it + Save hides it through `features:`."""
    cfg, cfg_file = real_config
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg_file): real(updates, path))
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(cfg_file))
    monkeypatch.setenv("MACALENDAR_CONFIG", str(cfg_file))
    from assistant.features import registry as feats

    window = _Window(cfg)
    window._view_btn_account = _Btn()
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        names = {cb.objectName() for cb in dlg.findChildren(QCheckBox)
                 if cb.objectName().startswith("tab_cb_")}
        seen["names"] = names
        box = dlg.findChild(QCheckBox, "tab_cb_account")
        seen["before"] = box.isChecked()
        _click(box)
        save = dlg.save_button
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert {"tab_cb_account", "tab_cb_timer", "tab_cb_coursework"} <= seen["names"]
    assert "tab_cb_calendar" not in seen["names"]          # pinned: no switch
    assert seen["before"] is True
    assert yaml.safe_load(cfg_file.read_text())["features"]["account"] is False
    assert not feats.get("account").visible()
    assert window._view_btn_account.visible is False


def test_settings_tabs_lists_the_persons_own_tabs_by_itself(
        app, real_config, odd_categories, monkeypatch):
    """Gil, 2026-12-02: the Tabs list "should auto get updated with new
    tabs". Each of the person's tabs has a switch; unticking one + Save asks
    the hub to hide it, and an untouched one is left alone."""
    cfg, cfg_file = real_config
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(cfg_file))
    monkeypatch.setenv("MACALENDAR_CONFIG", str(cfg_file))

    class _Tabs:
        listed = [("plants", "Plants", True), ("books", "Books", False)]
        switched: list = []

        def set_visible(self, name, on):
            self.switched.append((name, on))

    window = _Window(cfg)
    window._custom_tabs = _Tabs()
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        plants = dlg.findChild(QCheckBox, "tab_cb_custom_plants")
        books = dlg.findChild(QCheckBox, "tab_cb_custom_books")
        seen["labels"] = (plants.text(), books.text())
        seen["before"] = (plants.isChecked(), books.isChecked())
        _click(plants)
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert seen["labels"] == ("Show Plants tab", "Show Books tab")
    assert seen["before"] == (True, False)
    assert window._custom_tabs.switched == [("plants", False)]


def test_emoji_in_titles_is_one_setting_in_two_places(app, real_config, odd_categories, monkeypatch):
    """TASKS 51: Gil asked for the switch under Easter egg AND under
    Assistant. Two combos, one value: changing either moves the other, and
    the save writes `title_emoji.count` (a section the live config lacks)."""
    cfg, cfg_file = real_config
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg_file): real(updates, path))
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(cfg_file))
    window = _Window(cfg)
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        here = dlg.findChild(QComboBox, "title_emoji")
        there = dlg.findChild(QComboBox, "title_emoji_egg")
        assert here is not None and there is not None
        seen["start"] = (here.currentText(), there.currentText())
        QTest.keyClicks(here, "T")                  # → "Two"
        seen["moved"] = (here.currentData(), there.currentData())
        save = dlg.save_button
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    assert seen["start"] == ("None", "None")
    assert seen["moved"] == (2, 2)
    assert yaml.safe_load(cfg_file.read_text())["title_emoji"]["count"] == 2
    assert cfg.title_emoji.count == 2


def test_which_kinds_of_emoji_is_chosen_in_a_dialog_and_saved(app, real_config, odd_categories, monkeypatch):
    """The kinds (Gil, 2026-10-01): a "Which kinds…" button opens one switch
    per kind; unticking Food and pressing OK, then Save, writes food: false."""
    cfg, cfg_file = real_config
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg_file): real(updates, path))
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(cfg_file))
    window = _Window(cfg)
    failures: list = []
    seen: dict = {}

    def in_kinds():
        try:
            from PyQt6.QtWidgets import QDialogButtonBox
            d = next(w for w in QApplication.topLevelWidgets()
                     if w.objectName() == "title_emoji_kinds_dialog" and w.isVisible())
            food = d.findChild(QCheckBox, "title_emoji_kind_food")
            seen["food_before"] = food.isChecked()
            _click(food)
            ok = d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
            QTest.mouseClick(ok, Qt.MouseButton.LeftButton)
        except Exception as e:                      # surfaced after the dialog closes
            failures.append(e)

    def interact(dlg):
        btn = dlg.findChild(QPushButton, "title_emoji_kinds")
        assert btn is not None
        QTimer.singleShot(150, in_kinds)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        save = dlg.save_button
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    assert seen["food_before"] is True
    data = yaml.safe_load(cfg_file.read_text())["title_emoji"]
    assert data["food"] is False and data["animals"] is True
    assert cfg.title_emoji.food is False


# -- Jewish features: off for a new install, one switch to turn it on ------

def test_a_new_install_ships_with_jewish_features_off():
    """Gil, 2026-10-02: "the whole Jewish thing off by default and then user
    can put it on". config.example.yaml is what a new Mac copies: every part
    reads as off, and is on in the file for when the switch is turned on."""
    import pathlib

    import yaml

    from assistant.config import AppConfig, load_config
    path = pathlib.Path(__file__).resolve().parents[2] / "config.example.yaml"

    def parts(c):
        return [c.hebrew_calendar.display_mode != "english", c.hebrew_calendar.show_holidays,
                c.hebrew_calendar.show_shabbat_times, c.observance.enabled, c.occasions.parasha,
                c.occasions.by_name["jewish"], c.title_emoji.jewish, c.notifications.respect_observance]
    assert not any(parts(load_config(str(path))))
    ex = yaml.safe_load(path.read_text())
    ex["hebrew_calendar"]["enabled"] = True
    assert all(parts(AppConfig(**ex)))


def test_a_file_older_than_the_switch_keeps_what_it_had():
    from assistant.config import jewish_in
    off = {"hebrew_calendar": {"display_mode": "english", "show_holidays": False, "show_shabbat_times": False},
           "observance": {"enabled": False}}
    assert jewish_in({}) and not jewish_in(off)
    assert jewish_in({**off, "observance": {"enabled": True}})


def test_the_jewish_calendar_switch_sets_every_part(app, real_config, odd_categories, monkeypatch):
    from PyQt6.QtWidgets import QCheckBox
    cfg, cfg_file = real_config
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg_file): real(updates, path))
    monkeypatch.setattr(config_store, "CONFIG_PATH", str(cfg_file))
    cfg.hebrew_calendar.show_holidays = True                 # whatever the fixture's file says
    window = _Window(cfg)
    failures: list = []

    def interact(dlg):
        master = dlg.findChild(QCheckBox, "jewish_calendar_cb")
        assert master.isChecked()                       # the suite's config has it on
        master.setChecked(False)
        assert not dlg.findChild(QCheckBox, "observance_enabled_cb").isChecked()
        assert not dlg.findChild(QCheckBox, "occasions_parasha").isChecked()
        master.setChecked(True)
        assert dlg.findChild(QCheckBox, "shabbat_lines_cb").isChecked()
        master.setChecked(False)
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    from assistant.calendar_ui.settings_dialog import open_settings
    open_settings(window)
    if failures:
        raise failures[0]
    import yaml
    data = yaml.safe_load(cfg_file.read_text())
    assert data["hebrew_calendar"]["enabled"] is False
    assert data["hebrew_calendar"]["show_holidays"] is True         # its own line, for when it comes back
    assert load_config(str(cfg_file)).hebrew_calendar.show_holidays is False


def test_test_audio_on_a_computer_with_no_voice_says_so(app, real_config, monkeypatch):
    """The PC hub has no `say`: Test Audio used to fail silently in a thread.
    Now it goes through the Speaker and the window says why nothing plays."""
    import subprocess

    from assistant.tts import speaker
    monkeypatch.setattr(speaker.shutil, "which", lambda name: None)
    started: list = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a))
    cfg, _ = real_config
    toasts: list = []
    window = _Window(cfg)
    window.show_toast = lambda msg, *a: toasts.append(msg)
    failures: list = []

    def interact(dlg):
        mute = next(cb for cb in dlg.findChildren(QCheckBox) if cb.text() == "Mute voice output")
        mute.setChecked(False)
        test = next(b for b in dlg.findChildren(QPushButton) if b.text() == "Test Audio")
        _click(test)
        dlg.reject()

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    assert toasts == ["This computer has no voice for replies; they show on screen."]
    assert started == []


def test_the_speaker_never_raises_where_say_is_missing(monkeypatch):
    """`Popen` of a missing program raises; out of a Qt slot that aborts the app."""
    from assistant.config import TTSConfig
    from assistant.tts import speaker
    monkeypatch.setattr(speaker.shutil, "which", lambda name: "/usr/bin/say")

    def missing(*a, **k):
        raise FileNotFoundError("say")
    monkeypatch.setattr(speaker.subprocess, "Popen", missing)
    monkeypatch.setattr(speaker.subprocess, "run", missing)
    s = speaker.Speaker(TTSConfig(mute=False))
    s.speak("hello")
    s.speak_sync("hello")
    monkeypatch.setattr(speaker.shutil, "which", lambda name: None)
    assert speaker.available() is False


def test_with_jewish_features_off_nothing_jewish_is_left(tmp_path, monkeypatch, fresh_calendar):
    """Gil, 2026-12-26: "anything including animations, shabbat times, macjude etc"."""
    import datetime

    from assistant import observance
    from assistant.actions.calendar.questions import clock_and_feasts
    from assistant.features import registry
    from assistant.features.ask import tools
    from assistant.magic import words
    from assistant.stt import vocab_onboarding
    path = tmp_path / "config.yaml"
    monkeypatch.setenv("MACALENDAR_CONFIG", str(path))
    raw = yaml.safe_load(REAL_SHAPED_CONFIG)
    raw["features"], raw["jude"] = {"jude": True}, {"enabled": True}

    def seen(on):
        raw.setdefault("hebrew_calendar", {})["enabled"] = on
        path.write_text(yaml.safe_dump(raw) + f"# {on}\n")
        cfg = load_config()
        day = datetime.date(2026, 12, 21)
        packs = vocab_onboarding.payload(type("V", (), {"entries": []})())
        offered = [t["function"]["name"] for t in tools.offered({"calendar": True})]
        return {
            "MACJude": next(f for f in registry.all_features() if f.name == "jude").visible() and cfg.jude.enabled,
            "Shabbat kept off": observance.is_enabled(),
            "day colours": cfg.hebrew_calendar.tint_days,
            "days by name": cfg.occasions.by_name["jewish"],
            "animations": words.summoned("menorah")[0] == ["menorah"],
            "word packs": any(p["id"] == "chagim" for p in packs["presets"]),
            "categories": categories_mod.get("Prayer") is not None,
            "voice": clock_and_feasts("shabbat", day).startswith("Shabbat starts"),
            "chat": "day_info" in offered,
        }
    assert all(seen(True).values()), seen(True)
    assert not any(seen(False).values()), seen(False)
    assert words.summoned("dog")[0] and categories_mod.get("Work")      # everything else stays
