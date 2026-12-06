"""The Mac window shows a person's words as TEXT, never as markup (TASKS 64).

Qt reads a string as HTML whenever it LOOKS like HTML: a QLabel's default
format is AutoText and a tooltip is always rich-text detected. A title such
as `<img src=...>` or `<a href=...>`, synced from the phone, an upload or a
shared calendar, would then draw an image, a link or styled text instead of
the words. This builds the real CalendarWindow on scratch data whose every
title is such a payload, visits every view and panel, and checks every widget:

- a label whose text holds the RAW payload must be PlainText (a label that
  escapes it shows `&lt;b&gt;`, which is fine);
- a tooltip may not hold the raw payload (tooltips have no plain mode: escape);
- a rich text box may not have turned it into a real image.

Scratch stores only (conftest); nothing leaves the process.
"""
from __future__ import annotations

import ast
import datetime
import os
import pathlib
import re

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")

#: Looks like markup to Qt; the img src is unique so a rendered one is findable.
PAYLOAD = '<b>HX</b><img src="hostile-img"><a href="file:///x">go</a>'
RAW = '<img src="hostile-img">'


@pytest.fixture
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _seed():
    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.db import CalendarDB
    from assistant.occasions import store as occasions
    from assistant.users import paths
    db = CalendarDB(paths.resolve(os.environ["MACALENDAR_DB"]))
    t = datetime.date.today()
    for d, s, e, rec in [(t, "09:00", "10:00", None), (t + datetime.timedelta(days=1), "13:00", "14:00", None),
                         (t + datetime.timedelta(days=2), "07:00", "08:00", "weekly")]:
        kw = {"recurrence": rec} if rec else {}
        db.create_event(CalendarIntent(title=f"ev {PAYLOAD}", date=d.isoformat(), start_time=s,
                                       end_time=e, location=PAYLOAD, description=PAYLOAD, **kw))
    tid = db.create_todo(f"todo {PAYLOAD}", due_date=t.isoformat(), notes=PAYLOAD)
    db.create_todo(f"undated {PAYLOAD}", list_name="general")
    db.create_subtask(tid, f"sub {PAYLOAD}")
    course = db.create_course("100", f"course {PAYLOAD}", "#8b5cf6", [])
    db.create_assignment(course, f"hw {PAYLOAD}", (t + datetime.timedelta(days=3)).isoformat())
    timer = db.create_timer(f"timer {PAYLOAD}", hourly_rate=10)
    db.create_timer_session(timer, f"session {PAYLOAD}")
    db.create_counter(f"counter {PAYLOAD}", price_per_unit=1)
    occasions.add({"kind": "birthday", "title": f"occ {PAYLOAD}", "calendar": "gregorian",
                   "month": t.month, "day": t.day})


def _findings(root) -> list[str]:
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QAbstractButton, QLabel, QTextEdit, QWidget
    out = []
    for w in [root] + root.findChildren(QWidget):
        name = f"{type(w).__name__}({w.objectName() or '-'})"
        if isinstance(w, QLabel) and RAW in w.text() \
                and w.textFormat() != Qt.TextFormat.PlainText:
            out.append(f"label {name} renders markup: {w.textFormat().name}")
        if RAW in (w.toolTip() or ""):
            out.append(f"tooltip on {name} holds raw markup")
        if isinstance(w, QTextEdit) and 'src="hostile-img"' in w.toHtml():
            out.append(f"text box {name} turned the payload into an image")
        if isinstance(w, QAbstractButton) and RAW in w.text() and "<" in w.text() \
                and type(w).__name__ not in ("QPushButton", "QToolButton", "QCheckBox", "QRadioButton"):
            out.append(f"custom button {name} shows raw markup")
    return out


def test_no_surface_draws_a_title_as_markup(app, monkeypatch, tmp_path):
    from assistant import users
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    monkeypatch.setenv("MACALENDAR_SESSIONS", str(tmp_path / "sessions.json"))
    monkeypatch.setenv("MACALENDAR_SESSION_FILE", str(tmp_path / "session.json"))
    _seed()
    users.set_process_default(None)

    class _Pipeline:
        current_view = "month"

        def __getattr__(self, name):
            return lambda *a, **k: None

    w = CalendarWindow(config=load_config().model_copy(deep=True))
    w._pipeline = _Pipeline()
    w.resize(1400, 900)
    w.show()
    found: dict[str, list[str]] = {}
    for mode in list(w._CALENDAR_MODES) + list(getattr(w, "_panels", {}).keys()):
        w._set_view(mode)
        for _ in range(3):
            app.processEvents()
        bad = _findings(w)
        if bad:
            found[mode] = sorted(set(bad))
    w.close()
    assert not found, "a title was drawn as markup:\n" + "\n".join(
        f"{m}: {line}" for m, lines in found.items() for line in lines)


# -- markup written in code around a value ----------------------------------------

_TAG = re.compile(r"<(b|i|u|a|span|br|font|p|small|div|qt|img)\b", re.I)
_ESCAPING = {"esc", "escape", "_escape", "e", "html", "fmt_hhmm", "len", "int", "round"}
#: (file, expression) reviewed safe: sizes, theme colours, text from the code
#: itself (the sign-in guides, the provider list), or already escaped.
_REVIEWED = {
    ("account_panel.py", "pal['muted']"), ("account_panel.py", "seen"),
    ("connected_calendars.py", "title"),                     # PROVIDERS, a constant
    ("connected_calendars.py", "g['summary']"), ("connected_calendars.py", "g['time']"),
    ("connected_calendars.py", "g['done']"),                 # guides(), constants
    ("users_dialogs.py", "' · admin' if me['role'] == 'admin' else ''"),
    ("week_view.py", "self._font_size"), ("week_view.py", "self._icon_html()"),
    ("week_view.py", "self._title_html"), ("week_view.py", "sub_size"),  # escaped at 129
    ("sources.py", "theme.accent"),
    ("day_view.py", "self._art"),         # icons drawn by icons.html, no user text
}


def _escaped(node) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Call):
        f = node.func
        return (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) in _ESCAPING
    return False


def test_no_label_wraps_markup_around_an_unescaped_value():
    """A label or tooltip whose f-string carries tags is rich text, so every
    value put inside it must be escaped (`plain.esc`), or be on the reviewed
    list above. A name from a synced calendar, a device, another server or the
    model reached a bold label unescaped in five places before this."""
    root = pathlib.Path(__file__).resolve().parents[2] / "assistant"
    bad = []
    for p in sorted(root.rglob("*.py")):
        src = p.read_text(encoding="utf-8")
        if "PyQt6" not in src:
            continue
        for n in ast.walk(ast.parse(src)):
            if not (isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.JoinedStr)):
                continue
            f = n.func
            if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) not in \
                    ("QLabel", "setText", "setToolTip", "setHtml"):
                continue
            lit = "".join(v.value for v in n.args[0].values if isinstance(v, ast.Constant))
            if not _TAG.search(lit):
                continue
            for v in n.args[0].values:
                if isinstance(v, ast.FormattedValue) and not _escaped(v.value) \
                        and (p.name, ast.unparse(v.value)) not in _REVIEWED:
                    bad.append(f"{p.relative_to(root.parent)}:{n.lineno} {{{ast.unparse(v.value)}}}")
    assert not bad, "markup around an unescaped value (wrap it in plain.esc):\n" + "\n".join(bad)


def test_a_tooltip_shows_its_text_verbatim():
    from PyQt6.QtCore import Qt

    from assistant.calendar_ui.plain import tip
    got = tip('<b>x</b> & "y"\nnext')
    assert "<b>x</b>" not in got and "&lt;b&gt;x&lt;/b&gt; &amp;" in got and "<br>" in got
    assert Qt.mightBeRichText(got), "escaped text must be read as rich, or the entities show"
    assert tip("") == ""
