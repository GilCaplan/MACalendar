"""Translate — the Mac/PC panel. Contract: `calendar_ui/feature_panel.py`.

A client of the API like every other surface: it uploads, polls, previews and
downloads through `/translate*` on the hub (or this machine's own API), and
never translates in the window's process. Every request runs off the UI
thread; the answer comes back through a signal.

    [ Document | Text ]   direction: Auto / English → Hebrew / Hebrew → English
                          output:    Same format / PDF / Word / Text
    Document: drop a file or Choose…; the jobs on the left; on the right the
              source and translated page side by side, page by page, Save as…,
              and every sentence with its translation — edit one and the file
              is rebuilt with your words (no model call).
    Text:     paste, Translate, the answer beside it (right to left for Hebrew).
"""

from __future__ import annotations

import os
import threading

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui.feature_panel import FeaturePanel
from assistant.features.translate.detect import detect_language

DIRECTIONS = [("Auto", None, None), ("English → Hebrew", "en", "he"), ("Hebrew → English", "he", "en")]
OUTPUTS = [("Same format", "same"), ("PDF", "pdf"), ("Word", "docx"), ("Text", "txt")]
STATUS = {"queued": "waiting", "running": "translating", "done": "done", "failed": "failed"}
FILTER = "Documents (*.pdf *.docx *.pptx *.xlsx *.txt *.doc *.odt *.rtf *.odp *.ods);;All files (*)"


class TranslateClient:
    """The `/translate*` routes, over HTTP. Raises RuntimeError with a sentence."""

    def __init__(self, base: str, api_key: str = "") -> None:
        self.base = base.rstrip("/")
        self.headers = {"X-API-Key": api_key} if api_key else {}

    @classmethod
    def for_this_machine(cls) -> TranslateClient:
        from assistant.client_route import hub_for_commands
        from assistant.config import load_config
        cfg = load_config()
        hub = hub_for_commands(cfg)
        if hub:
            return cls(hub, getattr(cfg.sync, "api_key", "") or "")
        return cls(f"http://127.0.0.1:{cfg.api.port}", cfg.api.key or "")

    def _call(self, method, path, *, raw=False, timeout=60, **kw):
        import requests
        try:
            r = requests.request(method, self.base + path, headers=self.headers,
                                 timeout=(3, timeout), **kw)
        except requests.exceptions.RequestException as e:
            raise RuntimeError("The main computer isn't reachable right now.") from e
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", "")
            except ValueError:
                msg = ""
            raise RuntimeError(msg or f"The main computer answered {r.status_code}.")
        return r if raw else r.json()

    def jobs(self):
        return self._call("GET", "/translate/jobs")["jobs"]

    def upload(self, path, src, tgt, out):
        with open(path, "rb") as f:
            return self._call("POST", "/translate/jobs", timeout=120,
                              files={"file": (os.path.basename(path), f)},
                              data={"src": src or "auto", "tgt": tgt or "auto", "out": out})["job"]

    def delete(self, jid):
        return self._call("DELETE", f"/translate/jobs/{jid}")

    def result(self, jid) -> bytes:
        return self._call("GET", f"/translate/jobs/{jid}/result", raw=True, timeout=120).content

    def segments(self, jid):
        return self._call("GET", f"/translate/jobs/{jid}/segments")["segments"]

    def edit(self, jid, i, text):
        return self._call("PATCH", f"/translate/jobs/{jid}/segments/{i}", json={"text": text})["job"]

    def page(self, jid, n, side, width=700):
        r = self._call("GET", f"/translate/jobs/{jid}/page/{n}", raw=True, timeout=180,
                       params={"side": side, "width": width})
        return r.content, int(r.headers.get("X-Pages", "1"))

    def text(self, text, src, tgt):
        return self._call("POST", "/translate/text", timeout=600,
                          json={"text": text, "src": src or "auto", "tgt": tgt or "auto",
                                "source": "mac"})


class _Bridge(QObject):
    """Carries a background answer back to the UI thread."""
    answered = pyqtSignal(object, object, object)     # callback, result, error


class DropZone(QLabel):
    dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__("Drop a document here — PDF, Word, PowerPoint, Excel or text")
        self.setObjectName("translateDrop")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAcceptDrops(True)
        self.setMinimumHeight(64)
        self.setStyleSheet("#translateDrop { border: 2px dashed palette(mid); border-radius: 8px;"
                           " padding: 12px; }")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)


class TranslateView(FeaturePanel):
    feature_name = "translate"

    def __init__(self, db=None, config=None, dark: bool = True, client=None) -> None:
        super().__init__()
        self._db = db
        self._client = client
        self._bridge = _Bridge()
        self._bridge.answered.connect(lambda cb, res, err: cb(res, err))
        self._jobs: dict[str, dict] = {}
        self._current: str | None = None
        self._page = 0
        self._pages = 1
        self._filling = False
        self._shown: tuple | None = None          # (job, status, updated) last drawn

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        bar = QHBoxLayout()
        title = QLabel("Translate")
        title.setObjectName("panelTitle")
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        bar.addWidget(title)
        bar.addSpacing(12)
        self.mode_doc = QPushButton("Document")
        self.mode_text = QPushButton("Text")
        for b in (self.mode_doc, self.mode_text):
            b.setCheckable(True)
            bar.addWidget(b)
        self.mode_doc.setChecked(True)
        self.mode_doc.clicked.connect(lambda: self._mode(0))
        self.mode_text.clicked.connect(lambda: self._mode(1))
        bar.addStretch(1)
        self.direction = QComboBox()
        self.direction.addItems([d[0] for d in DIRECTIONS])
        self.output = QComboBox()
        self.output.addItems([o[0] for o in OUTPUTS])
        bar.addWidget(QLabel("Direction"))
        bar.addWidget(self.direction)
        bar.addWidget(QLabel("Output"))
        bar.addWidget(self.output)
        root.addLayout(bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_document())
        self.stack.addWidget(self._build_text())
        root.addWidget(self.stack, 1)

        self.status = QLabel("")
        self.status.setObjectName("translateStatus")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self._poll = QTimer(self)
        self._poll.setInterval(1000)
        self._poll.timeout.connect(self.reload)

    # ------------------------------------------------------------ building
    def _build_document(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.drop = DropZone()
        self.drop.dropped.connect(self._upload_paths)
        top.addWidget(self.drop, 1)
        self.choose = QPushButton("Choose…")
        self.choose.clicked.connect(self._choose)
        top.addWidget(self.choose)
        lay.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.job_list = QListWidget()
        self.job_list.setMinimumWidth(220)
        self.job_list.currentItemChanged.connect(self._picked)
        split.addWidget(self.job_list)

        detail = QWidget()
        d = QVBoxLayout(detail)
        d.setContentsMargins(8, 0, 0, 0)
        head = QHBoxLayout()
        self.job_title = QLabel("Choose a document to translate.")
        self.job_title.setStyleSheet("font-weight: 600;")
        head.addWidget(self.job_title, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(180)
        self.progress.hide()
        head.addWidget(self.progress)
        self.save_btn = QPushButton("Save as…")
        self.save_btn.clicked.connect(self._save)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._delete)
        for b in (self.save_btn, self.delete_btn):
            b.setEnabled(False)
            head.addWidget(b)
        d.addLayout(head)

        pages = QHBoxLayout()
        self.src_img = QLabel()
        self.dst_img = QLabel()
        for lab in (self.src_img, self.dst_img):
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setMinimumHeight(260)
            lab.setStyleSheet("background: palette(base); border-radius: 6px;")
            pages.addWidget(lab, 1)
        d.addLayout(pages, 3)
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("◀")
        self.next_btn = QPushButton("▶")
        self.page_label = QLabel("")
        self.prev_btn.clicked.connect(lambda: self._turn(-1))
        self.next_btn.clicked.connect(lambda: self._turn(1))
        nav.addStretch(1)
        for x in (self.prev_btn, self.page_label, self.next_btn):
            nav.addWidget(x)
        nav.addStretch(1)
        d.addLayout(nav)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Original", "Translation (double-click to correct)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setWordWrap(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.table.itemChanged.connect(self._edited)
        d.addWidget(self.table, 2)
        split.addWidget(detail)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)
        return w

    def _build_text(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        self.text_in = QPlainTextEdit()
        self.text_in.setPlaceholderText("Paste or type text to translate")
        self.text_in.textChanged.connect(lambda: self._align(self.text_in))
        left.addWidget(self.text_in, 1)
        self.text_go = QPushButton("Translate")
        self.text_go.clicked.connect(self._translate_text)
        left.addWidget(self.text_go)
        lay.addLayout(left, 1)
        self.text_out = QPlainTextEdit()
        self.text_out.setReadOnly(True)
        lay.addWidget(self.text_out, 1)
        return w

    # ------------------------------------------------------------ plumbing
    def client(self) -> TranslateClient:
        if self._client is None:
            self._client = TranslateClient.for_this_machine()
        return self._client

    def _bg(self, fn, then) -> None:
        """Run `fn()` off the UI thread; `then(result, error)` back on it."""
        def work():
            try:
                res, err = fn(), None
            except Exception as e:                      # noqa: BLE001 — shown to the user
                res, err = None, e
            self._bridge.answered.emit(then, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _say(self, text: str) -> None:
        self.status.setText(text)

    def _choice(self):
        _, src, tgt = DIRECTIONS[self.direction.currentIndex()]
        return src, tgt, OUTPUTS[self.output.currentIndex()][1]

    @staticmethod
    def _align(edit: QPlainTextEdit) -> None:
        rtl = detect_language(edit.toPlainText()) == "he"
        edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl
                                else Qt.LayoutDirection.LeftToRight)

    def _mode(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        self.mode_doc.setChecked(i == 0)
        self.mode_text.setChecked(i == 1)

    # ------------------------------------------------------------ text
    def _translate_text(self) -> None:
        text = self.text_in.toPlainText()
        if not text.strip():
            return
        src, tgt, _ = self._choice()
        self.text_go.setEnabled(False)
        self._say("Translating…")
        self._bg(lambda: self.client().text(text, src, tgt), self._text_done)

    def _text_done(self, res, err) -> None:
        self.text_go.setEnabled(True)
        if err:
            self._say(str(err))
            return
        self.text_out.setPlainText(res["translation"])
        self._align(self.text_out)
        n = len(res.get("flagged") or [])
        self._say(f"Translated {res['src']} → {res['tgt']}."
                  + (f" {n} line(s) need a look." if n else ""))

    # ------------------------------------------------------------ documents
    def _choose(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Translate a document", "", FILTER)
        if paths:
            self._upload_paths(paths)

    def _upload_paths(self, paths: list) -> None:
        src, tgt, out = self._choice()
        self._say(f"Sending {len(paths)} file(s)…")

        def send():
            return [self.client().upload(p, src, tgt, out) for p in paths]
        self._bg(send, self._uploaded)

    def _uploaded(self, jobs, err) -> None:
        if err:
            self._say(str(err))
            return
        self._say("")
        self._current = jobs[-1]["id"]
        self.reload()

    def reload(self) -> None:
        """THE contract verb: re-read the jobs and redraw."""
        self._bg(lambda: self.client().jobs(), self._jobs_done)

    def _jobs_done(self, jobs, err) -> None:
        if err:
            self._say(str(err))
            self._poll.stop()
            return
        self._jobs = {j["id"]: j for j in jobs}
        self.job_list.blockSignals(True)
        self.job_list.clear()
        for j in jobs:
            pct = f" {int(100 * j['done'] / j['total'])}%" if j["status"] == "running" and j["total"] else ""
            item = QListWidgetItem(f"{j['name']}\n{STATUS.get(j['status'], j['status'])}{pct}"
                                   + (f" · {j['src']} → {j['tgt']}" if j["tgt"] else ""))
            item.setData(Qt.ItemDataRole.UserRole, j["id"])
            self.job_list.addItem(item)
            if j["id"] == self._current:
                self.job_list.setCurrentItem(item)
        self.job_list.blockSignals(False)
        busy = any(j["status"] in ("queued", "running") for j in jobs)
        if busy and not self._poll.isActive():
            self._poll.start()
        elif not busy:
            self._poll.stop()
        cur = self._jobs.get(self._current)
        if cur:
            self._show_job(cur, refresh=self._shown != (cur["id"], cur["status"], cur["updated"]))

    def _picked(self, item, _prev=None) -> None:
        if item is None:
            return
        self._current = item.data(Qt.ItemDataRole.UserRole)
        self._page = 0
        self._show_job(self._jobs[self._current], refresh=True)

    def _show_job(self, j: dict, refresh: bool) -> None:
        self._shown = (j["id"], j["status"], j["updated"])
        self.job_title.setText(j["name"])
        done = j["status"] == "done"
        self.save_btn.setEnabled(done)
        self.delete_btn.setEnabled(True)
        if j["status"] in ("queued", "running"):
            self.progress.show()
            self.progress.setMaximum(max(1, j["total"]))
            self.progress.setValue(j["done"])
        else:
            self.progress.hide()
        if j["status"] == "failed":
            self._say(j["error"])
        elif done:
            notes = list(j["notes"])
            if j["flagged"]:
                notes.append(f"{len(j['flagged'])} sentence(s) were repaired; "
                             "they are marked in the list below.")
            self._say(" ".join(notes))
        if refresh:
            self._load_pages()
            if done:
                self._bg(lambda jid=j["id"]: self.client().segments(jid), self._segments_done)

    def _load_pages(self) -> None:
        j = self._jobs.get(self._current)
        if not j:
            return
        jid, n = j["id"], self._page
        self._bg(lambda: self.client().page(jid, n, "source"),
                 lambda r, e: self._page_done(self.src_img, r, e))
        if j["status"] == "done":
            self._bg(lambda: self.client().page(jid, n, "result"),
                     lambda r, e: self._page_done(self.dst_img, r, e))
        else:
            self.dst_img.clear()
            self.dst_img.setText("The translation appears here when it is ready.")

    def _page_done(self, label: QLabel, res, err) -> None:
        if err:
            label.setText(str(err))
            return
        png, self._pages = res
        pm = QPixmap()
        pm.loadFromData(png)
        label.setPixmap(pm.scaled(label.width() or 400, label.height() or 300,
                                  Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation))
        self.page_label.setText(f"page {self._page + 1} of {self._pages}")
        self.prev_btn.setEnabled(self._page > 0)
        self.next_btn.setEnabled(self._page + 1 < self._pages)

    def _turn(self, step: int) -> None:
        self._page = max(0, min(self._pages - 1, self._page + step))
        self._load_pages()

    def _segments_done(self, segs, err) -> None:
        if err:
            self._say(str(err))
            return
        self._filling = True
        self.table.setRowCount(len(segs))
        for r, s in enumerate(segs):
            a = QTableWidgetItem(s["source"])
            a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            b = QTableWidgetItem(s["target"])
            b.setData(Qt.ItemDataRole.UserRole, s["i"])
            for it, txt in ((a, s["source"]), (b, s["target"])):
                if detect_language(txt) == "he":
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if s["problems"]:
                b.setToolTip("Repaired: " + ", ".join(s["problems"]))
                b.setBackground(Qt.GlobalColor.darkYellow)
            if s["edited"]:
                b.setToolTip("Your correction")
            self.table.setItem(r, 0, a)
            self.table.setItem(r, 1, b)
        self.table.resizeRowsToContents()
        self._filling = False

    def _edited(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 1 or not self._current:
            return
        jid, i, text = self._current, item.data(Qt.ItemDataRole.UserRole), item.text()
        self._say("Rebuilding the document with your correction…")
        self._bg(lambda: self.client().edit(jid, i, text),
                 lambda r, e: self._say(str(e)) if e else self.reload())

    def _save(self) -> None:
        j = self._jobs.get(self._current)
        if not j or j["status"] != "done":
            return
        stem = os.path.splitext(j["name"])[0]
        suggested = f"{stem} ({j['tgt']}).{j['result_ext']}"
        path, _ = QFileDialog.getSaveFileName(self, "Save the translation",
                                              os.path.join(os.path.expanduser("~"), suggested))
        if not path:
            return
        jid = j["id"]

        def fetch():
            data = self.client().result(jid)
            with open(path, "wb") as f:
                f.write(data)
            return path
        self._bg(fetch, lambda p, e: self._say(str(e) if e else f"Saved {p}."))

    def _delete(self) -> None:
        j = self._jobs.get(self._current)
        if not j:
            return
        if QMessageBox.question(self, "Delete", f"Delete the translation of {j['name']}?") \
                != QMessageBox.StandardButton.Yes:
            return
        jid = j["id"]
        self._current = None
        self.table.setRowCount(0)
        self.src_img.clear()
        self.dst_img.clear()
        self._bg(lambda: self.client().delete(jid),
                 lambda r, e: self._say(str(e)) if e else self.reload())

    # ------------------------------------------------------------ contract
    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.reload()

    def apply_theme(self, dark: bool) -> None:
        pass                                  # standard widgets follow the app stylesheet

    def apply_ui_config(self, ui) -> None:
        pass
