"""Upload events and to-dos from a JSON file (TASKS 68) — the Mac's "+".

Pick a file or paste JSON, press Upload; the API (`POST /upload`) checks and
creates each item and answers per item, which this dialog shows as plain
text. The format is `assistant/upload/FORMAT.md`; nothing here parses or
validates beyond "is it readable", because the server is the one judge.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

#: The same cap the server enforces, so a too-big file is refused here first.
MAX_BYTES = 1024 * 1024


def _post(path: str, raw: bytes, port: int, headers: dict, timeout: float) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=raw, method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}
    except (OSError, ValueError):
        return 0, {"error": "The server isn't answering."}


def post_upload(raw: bytes, port: int, headers: dict) -> tuple[int, dict]:
    """POST the JSON to the local API. (status, answer) — never raises."""
    return _post("/upload", raw, port, headers, 30)


def post_draft(words: str, port: int, headers: dict) -> tuple[int, dict]:
    """Draft with AI (T24): the words to `POST /upload/draft`, which writes
    a file and applies nothing. (status, answer) — never raises. A model
    call takes a while, so it is given longer than an upload."""
    raw = json.dumps({"text": words, "source": "mac"}).encode("utf-8")
    return _post("/upload/draft", raw, port, headers, 180)


def summarise_draft(status: int, answer: dict) -> str:
    """What the draft came to, in plain words: how many items, and anything
    the upload would refuse or the person should check before uploading."""
    if status != 200:
        return "No draft: " + str(answer.get("error") or f"the server answered {status}.")
    n = int(answer.get("count") or 0)
    if not n:
        return "The AI found nothing to add in that. Say a day, a time, or a thing to do."
    lines = [f"Drafted {n} item{'s' if n != 1 else ''}. Read it, edit it if you like, then Upload."]
    lines += [str(p) for p in answer.get("problems") or []]
    lines += [str(w) for w in answer.get("warnings") or []]
    return "\n".join(lines)


#: a changed field as a person names it
_FIELD_WORDS = {"start_time": "start", "end_time": "end", "due_date": "due date", "list_name": "list",
                "reminder_minutes": "reminder", "recurrence": "repeat", "recurrence_end": "repeat end",
                "recur_days": "weekdays", "description": "notes"}


def summarise(status: int, answer: dict) -> str:
    """What to tell the person, in plain words."""
    if status != 200:
        return "Not uploaded: " + str(answer.get("error") or f"the server answered {status}.")
    lines = [f"{answer.get('created', 0)} added, {answer.get('updated', 0)} updated, "
             f"{answer.get('skipped', 0)} already there, {answer.get('errors', 0)} with problems."]
    for r in answer.get("results", []):
        which = f"{'Event' if r.get('kind') == 'event' else 'To-do'} {int(r.get('index', 0)) + 1}"
        if r.get("status") == "error":
            lines.append(f"{which}: {r.get('error', '')}")
        elif r.get("status") == "updated":              # the same object, changed (2026-12-08)
            lines.append(f"{which}: updated {', '.join(_FIELD_WORDS.get(f, f) for f in r.get('changed') or [])}.")
        elif int(r.get("instances") or 0) > 1:
            s = f"{which} repeats: {int(r['instances'])} events in its series"
            if int(r.get("already_there") or 0):
                s += f", {int(r['already_there'])} already on the calendar"
            lines.append(s + ".")
        elif r.get("why"):
            lines.append(f"{which}: {r['why']}.")
    return "\n".join(lines)


class UploadDialog(QDialog):
    #: (status, answer) from a draft, delivered on the GUI thread
    _drafted = pyqtSignal(int, dict)

    def __init__(self, parent=None, *, port: int = 8080, headers: dict | None = None,
                 post=post_upload, draft=post_draft):
        super().__init__(parent)
        self.setWindowTitle("Upload events and to-dos")
        self._port, self._headers, self._post, self._draft = port, headers or {}, post, draft
        lay = QVBoxLayout(self)
        hint = QLabel("Choose a JSON file, or paste JSON below. Or say what to add and "
                      "press Draft with AI: it writes the JSON here for you to check.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(hint)
        ask = QHBoxLayout()
        self.ask = QLineEdit()
        self.ask.setPlaceholderText("e.g. dentist Tuesday 3pm, call the bank, gym every Sunday 7am")
        self.ask.setMaxLength(4000)
        self.draft_button = QPushButton("Draft with AI")
        ask.addWidget(self.ask, 1)
        ask.addWidget(self.draft_button)
        lay.addLayout(ask)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText('{"version": 1, "events": [...], "todos": [...]}')
        lay.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.choose_button = QPushButton("Choose file…")
        self.copy_button = QPushButton("Copy format")
        self.upload_button = QPushButton("Upload")
        self.upload_button.setDefault(True)
        row.addWidget(self.choose_button)
        row.addWidget(self.copy_button)
        row.addStretch(1)
        row.addWidget(self.upload_button)
        lay.addLayout(row)
        self.result = QLabel("")
        self.result.setTextFormat(Qt.TextFormat.PlainText)     # server text is never markup
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.result)
        self.choose_button.clicked.connect(lambda: self.choose_file())
        self.copy_button.clicked.connect(lambda: self.copy_format())
        self.upload_button.clicked.connect(lambda: self.upload())
        self.draft_button.clicked.connect(lambda: self.draft())
        self.ask.returnPressed.connect(lambda: self.draft())
        self._drafted.connect(self._show_draft)
        self.resize(520, 420)

    def copy_format(self) -> None:
        """The JSON format (assistant/upload/FORMAT.md) onto the clipboard.
        It ships beside this app, so this works with the server away too."""
        from PyQt6.QtWidgets import QApplication

        from assistant.upload.schema import FORMAT_PATH
        try:
            QApplication.clipboard().setText(FORMAT_PATH.read_text(encoding="utf-8"))
        except OSError:
            self.result.setText("The format could not be read.")
            return
        self.result.setText("The format is copied.")

    def choose_file(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Choose a JSON file", "",
                                                  "JSON (*.json);;All files (*)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                raw = f.read(MAX_BYTES + 1)
        except OSError:
            self.result.setText("That file could not be read.")
            return
        if len(raw) > MAX_BYTES:
            self.result.setText("That file is larger than 1 MB.")
            return
        self.text.setPlainText(raw.decode("utf-8", errors="replace"))

    def upload(self) -> None:
        raw = self.text.toPlainText().encode("utf-8")
        if not raw.strip():
            self.result.setText("Choose a file or paste JSON first.")
            return
        if len(raw) > MAX_BYTES:
            self.result.setText("That is larger than 1 MB.")
            return
        self.result.setText(summarise(*self._post(raw, self._port, self._headers)))

    def draft(self) -> None:
        """The words to the model, on a thread (a call takes seconds); the
        JSON lands in the box, and nothing is uploaded until Upload."""
        words = self.ask.text().strip()
        if not words:
            self.result.setText("Say what to add first.")
            return
        self.draft_button.setEnabled(False)
        self.result.setText("Drafting…")

        def run():
            self._drafted.emit(*self._draft(words, self._port, self._headers))
        threading.Thread(target=run, daemon=True).start()

    def _show_draft(self, status: int, answer: dict) -> None:
        self.draft_button.setEnabled(True)
        if status == 200 and answer.get("count"):
            self.text.setPlainText(str(answer.get("json") or ""))
        self.result.setText(summarise_draft(status, answer))
