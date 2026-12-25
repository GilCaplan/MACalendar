"""Translate — the Mac/PC panel. Contract: `calendar_ui/feature_panel.py`.

A client of the API like every other surface: it uploads, polls, previews and
downloads through `/translate*` on the hub (or this machine's own API), and
never translates in the window's process: what was sent goes on there with the
tab, or the whole window, closed. Every request runs off the UI
thread; the answer comes back through a signal.

    [ Document | Text ]   Translate: English ⇄ Hebrew, either way / English → Hebrew / … [Languages]
                          output:    Same format / PDF / Word / Text / Picture (PNG, JPEG)
                          look:      Fonts (a menu, one section per language offered,
                                     the translation's first), text size, signatures
    Document: drop files or Choose…: they make a project, shown page by page
              (`translate_pages.py`). Leave pages out, add or reorder documents,
              press Translate. The projects are on the left; on the right the
              source and translated page side by side, zoomed together, Save as…,
              and every sentence with its translation — edit one and the file
              is rebuilt with your words (no model call). Above them the chain's
              steps, live, and the progress bar with the time left; beside them
              the chosen sentence's trail (`translate_trail.py`).
    Text:     paste, Translate, the answer beside it (right to left for Hebrew).
"""

from __future__ import annotations

import datetime
import json
import os
import threading

from PyQt6.QtCore import QEvent, QObject, QRect, QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QGuiApplication, QPixmap, QTextOption
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui import styles
from assistant.calendar_ui.feature_panel import FeaturePanel
from assistant.calendar_ui.scrollbars import own_scrollbars
from assistant.calendar_ui.translate_pages import ZOOMS, DraftPanel, PagePreview
from assistant.calendar_ui.translate_trail import bar_text, problems, strip_html, time_left, trail_html
from assistant.features.translate import languages
from assistant.features.translate.convert import LEGACY, allowed_outputs
from assistant.features.translate.projects import placeable

SAID_FOR = 9000                # how long a message stays before the usual line comes back, in ms
LEFT_ALONE = "Leave it to the translator"
PLACE_NAMES = {"L": "Left", "C": "Centre", "R": "Right"}
OUTPUTS = [("Same format", "same"), ("PDF", "pdf"), ("Word", "docx"), ("Text", "txt"),
           ("Picture (PNG)", "png"), ("Picture (JPEG)", "jpg")]
STATUS = {"draft": "not translated yet", "queued": "waiting", "running": "translating", "done": "done", "failed": "failed"}
FILTER = ("Documents and pictures (*.pdf *.docx *.pptx *.xlsx *.txt *.doc *.odt *.rtf *.odp *.ods"
          " *.png *.jpg *.jpeg *.heic *.heif *.webp *.tif *.tiff *.bmp *.gif);;All files (*)")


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

    def options(self) -> dict:
        """The languages, directions, fonts and sizes the main computer offers."""
        return self._call("GET", "/translate/options")

    def set_usual(self, values: dict) -> dict:
        """What every new translation starts with, on every screen."""
        return self._call("PUT", "/translate/usual", json=values)

    def restyle(self, jid, look: dict):
        return self._call("PATCH", f"/translate/jobs/{jid}", json=look)["job"]

    def upload(self, path, look=None):
        """A new project with this document in it; nothing is translated yet."""
        with open(path, "rb") as f:
            return self._call("POST", "/translate/jobs", timeout=120,
                              files={"file": (os.path.basename(path), f)},
                              data={"start": "0", **({**look, "fonts": json.dumps(look["fonts"])} if look else {})}
                              )["job"]

    def add_part(self, jid, path):
        with open(path, "rb") as f:
            return self._call("POST", f"/translate/jobs/{jid}/parts", timeout=120,
                              files={"file": (os.path.basename(path), f)})["job"]

    def parts(self, jid):
        return self._call("GET", f"/translate/jobs/{jid}/parts", timeout=300)["parts"]

    def arrange(self, jid, parts):
        return self._call("PATCH", f"/translate/jobs/{jid}", json={"parts": parts})["job"]

    def part_page(self, jid, part, n, width=160):
        return self._call("GET", f"/translate/jobs/{jid}/parts/{part}/page/{n}", raw=True, timeout=180,
                          params={"width": width}).content

    def start(self, jid, src, tgt, out, look, join=True):
        return self._call("POST", f"/translate/jobs/{jid}/start", timeout=120,
                          json={"src": src or "auto", "tgt": tgt or "auto", "out": out, "join": join, **look})["jobs"]

    def retry(self, jid):
        return self._call("POST", f"/translate/jobs/{jid}/retry")["job"]

    def delete(self, jid):
        return self._call("DELETE", f"/translate/jobs/{jid}")

    def result(self, jid) -> bytes:
        return self._call("GET", f"/translate/jobs/{jid}/result", raw=True, timeout=120).content

    def segments(self, jid):
        return self._call("GET", f"/translate/jobs/{jid}/segments")["segments"]

    def edit(self, jid, i, text):
        return self._call("PATCH", f"/translate/jobs/{jid}/segments/{i}", json={"text": text})["job"]

    def place(self, jid, i, place):
        """`place`: left, centre, right or auto."""
        return self._call("PATCH", f"/translate/jobs/{jid}/segments/{i}", json={"place": place})["job"]

    def set_meaning(self, jid, short, meaning):
        return self._call("PATCH", f"/translate/jobs/{jid}/terms", json={"short": short, "meaning": meaning})["job"]

    def page(self, jid, n, side, width=700):
        r = self._call("GET", f"/translate/jobs/{jid}/page/{n}", raw=True, timeout=180,
                       params={"side": side, "width": width})
        return r.content, int(r.headers.get("X-Pages", "1"))

    def text(self, text, src, tgt):
        """Hand the text over; the answer is read with `latest_text`."""
        return self._call("POST", "/translate/text",
                          json={"text": text, "src": src or "auto", "tgt": tgt or "auto"})

    def latest_text(self):
        return self._call("GET", "/translate/text")


class _Bridge(QObject):
    """Carries a background answer back to the UI thread."""
    answered = pyqtSignal(object, object, object)     # callback, result, error


def _palette(dark: bool) -> dict:
    """The panel's colours, from the app's own tokens (styles.py)."""
    acc = styles.get_accent()
    t = styles.accent_tokens(acc)
    return {
        "accent": acc, "on_accent": t["on_accent"],
        "soft": t["accent_soft_dark" if dark else "accent_soft_light"],
        "card": styles.D_GRAY_LIGHT if dark else styles.WHITE,
        "bg": styles.D_WHITE if dark else styles.GRAY_LIGHT,
        "well": styles.D_GRAY_LIGHT if dark else styles.GRAY_BG,     # behind a white page
        "line": styles.D_GRAY_BORDER if dark else styles.GRAY_BORDER,
        "muted": styles.D_GRAY_TEXT if dark else styles.GRAY_TEXT,
        "text": styles.D_GRAY_DARK if dark else styles.GRAY_DARK,
        "ok": "#3fb27f" if dark else "#1f8a5b",
        "bad": styles.DESTRUCTIVE_DARK if dark else styles.DESTRUCTIVE,
        "warn_bg": "rgba(245, 165, 36, 0.16)" if dark else "rgba(245, 165, 36, 0.20)",
    }


def _local_options() -> dict:
    """What this computer's own settings offer, until the main one has answered."""
    from assistant.config import load_config
    return languages.options(load_config())


class RtlDelegate(QStyledItemDelegate):
    """Lays a right-to-left cell (Hebrew, Arabic) out that way, so its full stop and brackets land
    on the right side; an item view otherwise draws every cell left to right."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        rtl = languages.reads_rtl(index.data() or "")
        option.direction = Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        # LEADING edge: Qt mirrors a non-absolute AlignLeft to the right in a
        # right-to-left cell (and AlignRight to the left — the first try put
        # Hebrew back on the left this way).
        option.displayAlignment = Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter

    def createEditor(self, parent, option, index):
        ed = QPlainTextEdit(parent)                    # sentences run over several lines
        ed.setObjectName("translateCell")
        ed.setFrameShape(QFrame.Shape.NoFrame)
        ed.document().setDocumentMargin(6)
        if languages.reads_rtl(index.data() or ""):
            ed.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        return ed

    def setEditorData(self, ed, index):
        ed.setPlainText(index.data() or "")
        ed.selectAll()

    def setModelData(self, ed, model, index):
        text = " ".join(ed.toPlainText().split())
        if text and text != index.data():
            model.setData(index, text)

    def updateEditorGeometry(self, ed, option, index):
        box = QRect(option.rect)
        box.setHeight(max(box.height(), 3 * ed.fontMetrics().lineSpacing() + 16))
        room = ed.parentWidget().height() if ed.parentWidget() else box.bottom()
        if box.bottom() > room:                        # the last rows: opens upwards
            box.moveBottom(max(box.height(), room))
        ed.setGeometry(box)

    def eventFilter(self, ed, e):
        """Enter keeps the correction, Escape drops it; a sentence has no line breaks."""
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commitData.emit(ed)
            self.closeEditor.emit(ed)
            return True
        return super().eventFilter(ed, e)


class DropZone(QFrame):
    """The drop target, with the Choose button inside it; lights up while a
    file is dragged over it."""
    dropped = pyqtSignal(list)

    def __init__(self, choose: QPushButton):
        super().__init__()
        self.setObjectName("translateDrop")
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        self.title = QLabel("Drop documents here")
        self.title.setObjectName("translateDropTitle")
        self.hint = QLabel("PDF, Word, PowerPoint, Excel, text or a picture. The layout is kept.")
        self.hint.setObjectName("translateMuted")
        self.hint.setWordWrap(True)
        for w in (self.title, self.hint):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(w)
        lay.addWidget(choose, 0, Qt.AlignmentFlag.AlignHCenter)

    def _hot(self, on: bool) -> None:
        self.setProperty("hot", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hot(True)

    def dragLeaveEvent(self, e):
        self._hot(False)

    def dropEvent(self, e):
        self._hot(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)


FORMAT_NAME = {"docx": "Word", "pptx": "PowerPoint", "xlsx": "Excel", "pdf": "PDF", "txt": "Text",
               "doc": "Word", "odt": "Writer", "rtf": "RTF", "odp": "Impress", "ods": "Calc",
               "png": "PNG picture", "jpg": "JPEG picture", "heic": "Photo", "webp": "WebP picture",
               "tiff": "TIFF picture", "bmp": "BMP picture", "gif": "GIF picture"}


def when(stamp: float) -> str:
    """"14:05" today, else "9 Dec 14:05": tells two translations of one file apart."""
    t = datetime.datetime.fromtimestamp(stamp)
    return f"{t:%H:%M}" if t.date() == datetime.date.today() else f"{t.day} {t:%b %H:%M}"


class JobCard(QWidget):
    """One job in the list: its name, a coloured status, progress while it runs."""

    def __init__(self, job: dict, colors: dict):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        name = QLabel(job["name"])
        name.setObjectName("translateJobName")
        name.setToolTip(job["name"])
        lay.addWidget(name)
        row = QHBoxLayout()
        row.setSpacing(6)
        status = QLabel(STATUS.get(job["status"], job["status"]))
        color = {"done": colors["ok"], "failed": colors["bad"], "running": colors["accent"]}.get(
            job["status"], colors["muted"])
        status.setStyleSheet(f"color: {color}; font-weight: 600;")
        row.addWidget(status)
        bits = []
        if len(job.get("parts") or []) > 1:
            bits.append(f"{len(job['parts'])} documents")
        if job.get("src") and job.get("tgt"):
            bits.append(f"{languages.name(job['src'])} → {languages.name(job['tgt'])}")
        fmt = job.get("result_ext") or job.get("fmt") or ""
        if fmt in FORMAT_NAME:
            bits.append(FORMAT_NAME[fmt])
        if job.get("created"):
            bits.append(when(job["created"]))
        meta = QLabel(" · ".join(bits))
        meta.setObjectName("translateMuted")
        meta.setWordWrap(True)
        meta.setToolTip(meta.text())
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(meta)
        if job["status"] == "running":
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(4)
            bar.setMaximum(max(1, job["total"]))
            bar.setValue(job["done"])
            lay.addWidget(bar)


class TranslateView(FeaturePanel):
    feature_name = "translate"

    def __init__(self, db=None, config=None, dark: bool = True, client=None) -> None:
        super().__init__()
        self._db = db
        self._client = client
        self._filling_look = False                     # the boxes are being set, not chosen
        self._segs: list[dict] = []                    # the sentences on show, for their trails
        self._lang_names: dict[str, str] = {}
        self._asked_options = False                    # the main computer's, asked once
        self._dark = dark
        self._bridge = _Bridge()
        self._bridge.answered.connect(lambda cb, res, err: cb(res, err))
        self._jobs: dict[str, dict] = {}
        self._current: str | None = None
        self._page = 0
        self._filling = False
        self._shown: tuple | None = None          # (job, status) whose pages were last loaded
        self._terms_of: tuple[str, list] = ("", [])        # the job the abbreviations belong to, and they
        self._table_job: str | None = None        # the job the sentence table belongs to
        self._list_sig: tuple | None = None       # what the job list shows, to skip redraws
        self._steady = {0: "", 1: ""}             # per screen: the line below when there is no news
        self._reopened: list | None = None        # a finished one whose pages are being chosen again
        self._counts = {"source": 1, "result": 1}      # pages on each side
        self._thumbs: dict[tuple, bytes] = {}     # (job, document, page) -> its small picture
        self._parts_of: tuple | None = None       # the draft whose pages are on show
        self._zoom = 0                            # index into ZOOMS, for both pages

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        seg = QFrame()
        seg.setObjectName("translateSegment")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.mode_doc = QPushButton("Documents")
        self.mode_text = QPushButton("Text")
        self._modes = QButtonGroup(self)
        for i, b in enumerate((self.mode_doc, self.mode_text)):
            b.setCheckable(True)
            b.setObjectName("translateSegButton")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self._modes.addButton(b, i)
            sl.addWidget(b)
        self.mode_doc.setChecked(True)
        self.mode_doc.clicked.connect(lambda: self._mode(0))
        self.mode_text.clicked.connect(lambda: self._mode(1))
        bar.addWidget(seg)
        bar.addStretch(1)
        self.direction = QComboBox()
        self.direction.setToolTip("What it is translated into. Either way: the language you wrote is found and "
                                  "it comes back in the other one. Languages ▾ picks which languages these are")
        self.direction.currentIndexChanged.connect(self._direction_picked)
        self.output = QComboBox()
        for shown, value in OUTPUTS:
            self.output.addItem(shown, value)
        self.output.currentIndexChanged.connect(self._output_changed)
        self.output.setToolTip("Which kind of file the translation comes back as")
        self._dir_label = QLabel("Translate")
        self._out_label = QLabel("Output")
        self._dir_label.setObjectName("translateMuted")
        bar.addWidget(self._dir_label)
        bar.addWidget(self.direction)
        bar.addWidget(self._languages_button())        # beside what it changes, in both modes
        # How the file looks is chosen now and then, so it folds away: seven
        # boxes in the header ran off a small window (UI critique, 2026-12-24)
        self.options_btn = QPushButton("Options ▾")
        self.options_btn.setCheckable(True)
        self.options_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.options_btn.setToolTip("The translated file: its kind, fonts, text size, signatures and names")
        self.options_btn.toggled.connect(self._show_options)
        bar.addWidget(self.options_btn)
        root.addLayout(bar)
        root.addWidget(self._build_look())
        self._options: dict = {}
        self._usual_seen = self._direction_set = False
        self._offer(_local_options())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_document())
        self.stack.addWidget(self._build_text())
        root.addWidget(self.stack, 1)

        self._news = QTimer(self)
        self._news.setSingleShot(True)
        self._adding = ""                 # the "Adding…" line an upload clears when done
        self._news.timeout.connect(lambda: self.status.setText(self._steady[self.stack.currentIndex()]))
        self.status = QLabel("")
        self.status.setObjectName("translateStatus")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self._poll = QTimer(self)
        self._poll.setInterval(1000)
        self._poll.timeout.connect(self.reload)
        self._text_poll = QTimer(self)
        self._text_poll.setInterval(700)
        self._text_poll.timeout.connect(self._load_text)
        self.apply_theme(dark)

    # ------------------------------------------------------------ building
    def _languages_button(self) -> QPushButton:
        """Which languages to translate between: the measured ones, two or more
        (Gil, 2026-12-22). Beside the direction, which it changes: kept with the
        document's look it was out of sight in Text mode."""
        self.langs_btn = QPushButton("Languages")
        self.langs_btn.setObjectName("translateLanguages")
        self.langs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.langs_btn.setToolTip("The languages you translate between, here and on the phone")
        self.langs_menu = QMenu(self.langs_btn)
        self.langs_menu.aboutToShow.connect(self._fill_languages)
        self.langs_btn.setMenu(self.langs_menu)
        return self.langs_btn

    def _build_look(self) -> QWidget:
        """Fonts and text size for the files sent next; remembered on this
        computer. "Apply look" sets a finished translation again with them."""
        from assistant.calendar_ui.thinking_panel import FlowLayout
        self.look = QFrame()
        self.look.setObjectName("translateCard")
        self.look.hide()                               # until Options is pressed
        self.look_fields = FlowLayout(self.look, spacing=12)     # wraps; the rest filled by `_offer`
        self.look_fields.setContentsMargins(12, 10, 12, 10)
        self.look_fields.addWidget(self._pair(self._out_label, self.output))
        self.font_boxes: dict[str, QComboBox] = {}     # language code -> its font (kept off screen: the menu sets them)
        self.fonts_btn = QPushButton("Fonts")
        self.fonts_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fonts_btn.setToolTip("The font each language is set in, in the translated file")
        self.fonts_menu = QMenu(self.fonts_btn)
        self.fonts_menu.aboutToShow.connect(self._fill_fonts)
        self.fonts_btn.setMenu(self.fonts_menu)
        self.size, self.signatures, self.names = QComboBox(), QComboBox(), QComboBox()
        return self.look

    @staticmethod
    def _pair(name: QLabel, box: QComboBox) -> QWidget:
        """A choice and its name, kept together when the row wraps."""
        pair = QWidget()
        pair.setObjectName("translatePair")
        row = QHBoxLayout(pair)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        name.setObjectName("translateMuted")
        row.addWidget(name)
        row.addWidget(box)
        return pair

    def _show_options(self, on: bool) -> None:
        self.options_btn.setText("Options ▴" if on else "Options ▾")
        self.look.setVisible(on and self.stack.currentIndex() == 0)

    def _offer(self, options: dict) -> None:
        """Build the choices from what is on offer: no language, font or size is
        named in this file. What was chosen before stays chosen."""
        if not options or options == self._options:
            return
        was = self.direction.currentData()
        if options.get("usual") and not self._usual_seen:   # the main computer's first answer
            self._usual_seen = True
            if not self._direction_set:                             # one picked meanwhile stays
                was = [options["usual"].get("src"), options["usual"].get("tgt")]
            options = self._moved_from_window(options)
        self._options = options
        self.direction.blockSignals(True)
        self.direction.clear()
        for d in options["directions"]:
            self.direction.addItem(d["label"], [d["src"], d["tgt"]])
        self.direction.setCurrentIndex(max(0, self.direction.findData(was)))
        self.direction.blockSignals(False)

        while self.look_fields.count() > 1:            # the first, the kind of file, stays
            w = self.look_fields.takeAt(1).widget()
            if w is not self.fonts_btn:                # kept: it lives as long as the panel
                w.deleteLater()
        for box in self.font_boxes.values():           # off screen, so not in the layout
            box.deleteLater()
        self.font_boxes = {}
        defaults = options["defaults"]                 # the usual look, kept on the main computer

        def field(text: str, key: str, items: list, default, tip: str, shown: bool = True) -> QComboBox:
            name, box = QLabel(text), QComboBox(self.look)
            box.setToolTip(tip)
            for label, value in items:
                box.addItem(label, value)
            box.setCurrentIndex(max(0, box.findData(default)))
            box.currentIndexChanged.connect(lambda _i, k=key, b=box: self._look_changed(k, b))
            box.label = name
            if shown:
                self.look_fields.addWidget(self._pair(name, box))
            else:
                box.hide()
                name.deleteLater()
            return box
        self._lang_names = {lang["code"]: lang["name"] for lang in options["languages"]}
        for lang in options["languages"]:
            code, name = lang["code"], lang["name"]
            self.font_boxes[code] = field(
                f"{name} font", f"font/{code}", [(f["label"], f["id"]) for f in lang["fonts"]],
                defaults["fonts"][code], f"The font {name} text is set in", shown=False)
        self.look_fields.addWidget(self.fonts_btn)
        self.size = field("Text size", "size",
                          [("Match the original" if k == 1 else f"{round(k * 100)}%", k) for k in options["sizes"]],
                          float(defaults["size"]),
                          "Match the original: the letters look as big as they did, whatever the font")
        self.signatures = field("Signatures", "signatures", [(o["label"], o["id"]) for o in options.get(
                                "signatures") or [{"label": "Keep as they are", "id": "keep"}]],
                                defaults.get("signatures", "keep"),
                                "Handwritten signatures are never translated. Keep them in the translation as "
                                "they are, or take them out")
        self.names = field("Names", "names", [(o["label"], o["id"]) for o in options.get(
                           "names") or [{"label": "As written", "id": "keep"}]],
                           defaults.get("names", "keep"),
                           "Names of people, companies, brands and products: as the original writes them, or "
                           "in the translation's own letters. Every other word is translated either way")
        self._direction_changed()

    def _font_order(self) -> list[str]:
        """The language being translated into first, then the one it comes
        from (its names and quotes stay in the text), then the rest."""
        src, tgt = self.direction.currentData() or [None, None]
        return sorted(self.font_boxes, key=lambda c: (c != tgt, c != src, list(self.font_boxes).index(c)))

    def _direction_changed(self, _i: int = 0) -> None:
        """The Fonts button names the font of each language, in `_font_order`."""
        self.fonts_btn.setText("Fonts: " + " · ".join(
            self.font_boxes[c].currentText() for c in self._font_order()[:2]))
        self.fonts_btn.setToolTip("The font each language is set in, in the translated file:\n" + "\n".join(
            f"{self._lang_names.get(c, c)}: {self.font_boxes[c].currentText()}" for c in self._font_order()))

    def _fill_fonts(self) -> None:
        """One section per language, its fonts to choose from."""
        self.fonts_menu.clear()
        src, tgt = self.direction.currentData() or [None, None]
        for code in self._font_order():
            box, name = self.font_boxes[code], self._lang_names.get(code, code)
            role = " · the translation" if code == tgt else " · words kept from the original" if code == src else ""
            self.fonts_menu.addSection(name + role)
            for i in range(box.count()):
                a = self.fonts_menu.addAction(box.itemText(i))
                a.setCheckable(True)
                a.setChecked(i == box.currentIndex())
                # by code, not the box: a new answer from the main computer replaces the boxes
                a.triggered.connect(lambda _c=False, c=code, k=i: self.font_boxes[c].setCurrentIndex(k)
                                    if c in self.font_boxes else None)

    def _fill_languages(self) -> None:
        """A tick for every language that may be picked, ticked when it is."""
        self.langs_menu.clear()
        chosen = list((self._options or {}).get("chosen") or [])
        for lang in (self._options or {}).get("offered") or []:
            a = self.langs_menu.addAction(lang["name"])
            a.setCheckable(True)
            a.setChecked(lang["code"] in chosen)
            a.triggered.connect(lambda on, c=lang["code"]: self._language_ticked(c, on))

    def _language_ticked(self, code: str, on: bool) -> None:
        order = [lang["code"] for lang in self._options.get("offered") or []]
        chosen = set(self._options.get("chosen") or [])
        chosen = chosen | {code} if on else chosen - {code}
        picked = [c for c in order if c in chosen]
        if len(picked) < 2:
            self._say("Keep at least two languages to translate between.")
            return
        self._options = {**self._options, "chosen": picked}
        self._bg(lambda: self.client().set_usual({"languages": picked}),
                 lambda _r, err: self._say(str(err)) if err else
                 self._bg(lambda: self.client().options(), self._options_done))

    def _options_done(self, options, err) -> None:
        if not err:
            self._offer(options)

    def _look(self) -> dict:
        return {"fonts": {code: box.currentData() for code, box in self.font_boxes.items()},
                "size": self.size.currentData(),
                **({"signatures": self.signatures.currentData()} if self.signatures.count() else {}),
                **({"names": self.names.currentData()} if self.names.count() else {})}

    def _usual_look(self) -> dict:
        """The look a new document starts with: the usual one, which the main
        computer keeps for every screen (the phone starts there too)."""
        d = self._options["defaults"]

        def was(box, default):
            return default if box.findData(default) >= 0 else box.itemData(0)
        return {"fonts": {c: was(b, d["fonts"][c]) for c, b in self.font_boxes.items()},
                "size": was(self.size, float(d["size"])),
                "signatures": was(self.signatures, d.get("signatures", "keep")),
                "names": was(self.names, d.get("names", "keep"))}

    def _moved_from_window(self, options: dict) -> dict:
        """Once: the look this window used to keep in its own settings goes to
        the main computer, so nothing chosen before is lost."""
        saved = QSettings("MACalendar", "translate")
        if saved.value("moved_to_hub", False, type=bool):
            return options
        d = options["defaults"]
        mine = {"fonts": {c: saved.value(f"font/{c}") for c in d["fonts"] if saved.value(f"font/{c}")}}
        for key in ("signatures", "names"):
            if saved.value(key):
                mine[key] = saved.value(key)
        if saved.value("size"):
            mine["size"] = float(saved.value("size"))
        saved.setValue("moved_to_hub", True)
        if not mine["fonts"]:
            mine.pop("fonts")
        if not mine:
            return options
        self._bg(lambda: self.client().set_usual(mine), lambda _r, _e: None)
        return {**options, "defaults": {**d, **mine, "fonts": {**d["fonts"], **mine.get("fonts", {})}}}

    def _save_usual(self, values: dict) -> None:
        """A choice made here becomes the usual one, here and on the phone."""
        d = self._options["defaults"]
        self._options = {**self._options, "defaults": {**d, **{k: v for k, v in values.items() if k != "fonts"},
                                                       "fonts": {**d["fonts"], **values.get("fonts", {})}}}
        self._bg(lambda: self.client().set_usual(values), lambda _r, err: err and self._say(str(err)))

    def _direction_picked(self, _i: int = 0) -> None:
        self._direction_set = True
        src, tgt = self.direction.currentData() or [None, None]
        self._save_usual({"src": src or "auto", "tgt": tgt or "auto"})
        self._direction_changed()

    def _show_look(self, j: dict) -> None:
        """The boxes show the look of the document that is open."""
        usual, style = self._usual_look(), j.get("style") or {}
        self._filling_look = True
        for code, box in self.font_boxes.items():
            box.setCurrentIndex(max(0, box.findData((style.get("fonts") or {}).get(code) or usual["fonts"][code])))
        self._direction_changed()
        self.size.setCurrentIndex(max(0, self.size.findData(style.get("size", usual["size"]))))
        self.signatures.setCurrentIndex(max(0, self.signatures.findData(style.get("signatures", "keep"))))
        self.names.setCurrentIndex(max(0, self.names.findData(style.get("names", "keep"))))
        if j["status"] != "draft":
            self._offer_outputs([("pdf" if len(j.get("parts") or []) > 1 or any(
                p["pages"] is not None for p in j.get("parts") or []) else j["fmt"])], j.get("out_fmt"))
        self._filling_look = False

    def _offer_outputs(self, kinds: list[str], wanted: str | None = None) -> None:
        """Only what these files can come back as. PDF or Word for a Word file;
        a PDF cannot come back as Word."""
        can = [o for o in OUTPUTS if all(o[1] in allowed_outputs(k) and LEGACY.get(k, k) != o[1] for k in kinds)]
        wanted = wanted or self.output.currentData()
        if [v for _, v in can] != [self.output.itemData(i) for i in range(self.output.count())]:
            self.output.blockSignals(True)
            self.output.clear()
            for shown, value in can:
                self.output.addItem(shown, value)
            self.output.blockSignals(False)
        if self.output.findData(wanted) < 0 and wanted not in (LEGACY.get(k, k) for k in kinds):
            name = next(shown for shown, v in OUTPUTS if v == wanted)
            self._say(f"This cannot come back as {name}; it comes back in its own format unless you choose another.")
        self.output.blockSignals(True)
        self.output.setCurrentIndex(max(0, self.output.findData(wanted)))
        self.output.blockSignals(False)

    def _output_changed(self, _i: int = 0) -> None:
        if not self._filling_look:
            self._offer_look()

    def _look_changed(self, key: str, box: QComboBox) -> None:
        if self._filling_look:
            return
        v = box.currentData()
        self._save_usual({"fonts": {key[5:]: v}} if key.startswith("font/") else {key: v})
        if key.startswith("font/"):
            self._direction_changed()
        self._offer_look()

    def _offer_look(self) -> None:
        """Apply look is offered when the translation on show has another look."""
        j, look = self._jobs.get(self._current), self._look()
        other = False
        if j and j["status"] == "done" and (j.get("out_fmt") or "same") != self.output.currentData():
            other = True
        elif j and j["status"] == "done" and j.get("result_ext") != "txt" and j.get("style"):
            used = {c: f for c, f in look["fonts"].items() if c in (j["src"], j["tgt"])}
            other = j["style"]["size"] != look["size"] or j["style"].get("signatures", "keep") != look.get(
                "signatures", "keep") or j["style"].get("names", "keep") != look.get("names", "keep") or any(
                j["style"]["fonts"].get(c, self._options["defaults"]["fonts"][c]) != f for c, f in used.items())
        self.look_btn.setVisible(other)

    def _apply_look(self) -> None:
        jid, look = self._current, {**self._look(), "out": self.output.currentData()}
        if not jid:
            return
        self.look_btn.setEnabled(False)
        self._say("Setting the document again in this look…")

        def then(_res, err):
            self.look_btn.setEnabled(True)
            if err:
                self._say(str(err))
            else:
                self.reload()
        self._bg(lambda: self.client().restyle(jid, look), then)

    def _build_document(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 8, 0)
        ll.setSpacing(10)
        self.choose = QPushButton("Choose files…")
        self.choose.setObjectName("translatePrimary")
        self.choose.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose.clicked.connect(self._choose)
        self.drop = DropZone(self.choose)
        self.drop.dropped.connect(self._upload_paths)
        ll.addWidget(self.drop)
        lab = QLabel("Projects")
        lab.setObjectName("translateCaption")
        ll.addWidget(lab)
        self.job_list = QListWidget()
        self.job_list.setObjectName("translateJobs")
        own_scrollbars(self.job_list)
        self.job_list.setMinimumWidth(240)
        self.job_list.setSpacing(2)
        self.job_list.currentItemChanged.connect(self._picked)
        ll.addWidget(self.job_list, 1)
        self.jobs_empty = QLabel("Nothing here yet. Drop one or more documents above to start.")
        self.jobs_empty.setObjectName("translateMuted")
        self.jobs_empty.setWordWrap(True)
        ll.addWidget(self.jobs_empty)
        split.addWidget(left)

        self.detail = QStackedWidget()
        intro = QLabel("Pick a translation on the left to see the original and the translated "
                       "pages side by side, and every sentence with its translation.")
        intro.setObjectName("translateMuted")
        intro.setWordWrap(True)
        intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.addWidget(intro)

        detail = QWidget()
        d = QVBoxLayout(detail)
        d.setContentsMargins(8, 0, 0, 0)
        d.setSpacing(10)
        head = QHBoxLayout()
        self.job_title = QLabel("")
        self.job_title.setObjectName("translateJobTitle")
        head.addWidget(self.job_title, 1)
        self.progress = QProgressBar()
        self.progress.setObjectName("translateProgress")
        self.progress.setMinimumWidth(320)
        self.progress.setTextVisible(True)           # where it is, and the time left (translate_trail.bar_text)
        self.progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress.setFixedHeight(20)
        self.progress.hide()
        head.addWidget(self.progress)
        self.look_btn = QPushButton("Apply changes")
        self.look_btn.setToolTip("Make this file again with the fonts, size, signatures and output chosen above. "
                                 "Nothing is translated again.")
        self.look_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.look_btn.clicked.connect(self._apply_look)
        self.look_btn.hide()
        head.addWidget(self.look_btn)
        self.pages_btn = QPushButton("Change pages…")
        self.pages_btn.setToolTip("Leave pages out, or add documents, and translate it again. "
                                  "What was translated already is not translated twice.")
        self.pages_btn.clicked.connect(self._reopen)
        self.retry_btn = QPushButton("Try again")
        self.retry_btn.setObjectName("translatePrimary")
        self.retry_btn.setToolTip("Translate it again with the same settings. "
                                  "What was translated already is not translated twice.")
        self.retry_btn.clicked.connect(self._retry)
        self.retry_btn.hide()
        head.addWidget(self.retry_btn)
        self.save_btn = QPushButton("Save as…")
        self.save_btn.setObjectName("translatePrimary")
        self.save_btn.clicked.connect(self._save)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._delete)
        for b in (self.pages_btn, self.save_btn, self.delete_btn):
            b.setEnabled(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            head.addWidget(b)
        d.addLayout(head)
        self.steps_label = QLabel()                  # what the chain did, step by step (translate_trail.strip_html)
        self.steps_label.setObjectName("translateSteps")
        self.steps_label.setWordWrap(True)
        self.steps_label.setTextFormat(Qt.TextFormat.RichText)
        self.steps_label.hide()
        d.addWidget(self.steps_label)

        upper = QWidget()
        up = QVBoxLayout(upper)
        up.setContentsMargins(0, 0, 0, 0)
        up.setSpacing(10)
        pages = QHBoxLayout()
        pages.setSpacing(12)
        self.src_img = PagePreview("Original")
        self.dst_img = PagePreview("Translation")
        pages.addWidget(self.src_img, 1)
        pages.addWidget(self.dst_img, 1)
        for here, other in ((self.src_img, self.dst_img), (self.dst_img, self.src_img)):
            here.zoom_step.connect(lambda by, at, p=here: self._zoom_to(self._zoom + by, p.under(at)))
            here.zoom_toggle.connect(lambda at, p=here: self._zoom_at(p, at))
            here.moved.connect(other.move_to)
        up.addLayout(pages, 1)
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("‹ Previous")
        self.next_btn = QPushButton("Next ›")
        self.page_label = QLabel("")
        self.page_label.setObjectName("translateMuted")
        self.prev_btn.clicked.connect(lambda: self._turn(-1))
        self.next_btn.clicked.connect(lambda: self._turn(1))
        nav.addStretch(1)
        for x in (self.prev_btn, self.page_label, self.next_btn):
            nav.addWidget(x)
        nav.addStretch(1)
        self.prev_btn.setEnabled(False)                # until a page is there to turn from
        self.next_btn.setEnabled(False)
        self.zoom_out, self.zoom_in = QPushButton("−"), QPushButton("+")
        self.zoom_label = QPushButton("Fit")
        self.zoom_label.setToolTip("Show the whole page")
        for b, tip, go in ((self.zoom_out, "Zoom out", lambda: self._zoom_by(-1)),
                           (self.zoom_label, "Show the whole page", lambda: self._zoom_to(0)),
                           (self.zoom_in, "Zoom in", lambda: self._zoom_by(1))):
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumWidth(36)
            b.clicked.connect(lambda _c=False, f=go: f())
            nav.addWidget(b)
        self.zoom_out.setEnabled(False)
        nav.setContentsMargins(0, 0, 0, 8)
        up.addLayout(nav)
        lower = QWidget()
        low = QVBoxLayout(lower)
        low.setContentsMargins(0, 0, 0, 0)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.list_btns = []
        for k, name in enumerate(("Sentences", "Abbreviations")):
            b = QPushButton(name)
            b.setObjectName("translateSegButton")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=k: self._show_list(k))
            head.addWidget(b)
            self.list_btns.append(b)
        self.list_hint = QLabel()
        self.list_hint.setObjectName("translateMuted")
        self.list_hint.setWordWrap(True)
        head.addWidget(self.list_hint, 1)
        low.addLayout(head)
        self.table = QTableWidget(0, 2)
        self.table.setObjectName("translateTable")
        self.table.setHorizontalHeaderLabels(["Original", "Translation"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setWordWrap(True)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setItemDelegate(RtlDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.table.itemChanged.connect(self._edited)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._offer_places)
        self.terms_table = QTableWidget(0, 3)
        self.terms_table.setObjectName("translateTable")
        self.terms_table.setHorizontalHeaderLabels(["Abbreviation", "Stands for here", "How it was settled"])
        for k, how in enumerate((QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.Stretch,
                                 QHeaderView.ResizeMode.ResizeToContents)):
            self.terms_table.horizontalHeader().setSectionResizeMode(k, how)
        self.terms_table.verticalHeader().hide()
        self.terms_table.setShowGrid(False)
        self.terms_table.setAlternatingRowColors(True)
        self.terms_table.setItemDelegate(RtlDelegate(self.terms_table))
        self.terms_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.terms_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.terms_table.cellClicked.connect(lambda row, _col: self._offer_meanings(row))
        self.lists = QStackedWidget()
        self.lists.addWidget(self.table)
        self.lists.addWidget(self.terms_table)
        self.trail_view = QTextBrowser()             # how the chosen sentence was translated
        self.trail_view.setObjectName("translateTrail")
        self.trail_view.setOpenLinks(False)
        self.trail_view.setMinimumWidth(260)
        self.trail_view.setPlaceholderText("Click a sentence to see how it was translated, step by step.")
        self.table.currentCellChanged.connect(lambda row, *_: self._show_trail(row))
        beside = QSplitter(Qt.Orientation.Horizontal)
        beside.setChildrenCollapsible(True)
        beside.addWidget(self.lists)
        beside.addWidget(self.trail_view)
        beside.setStretchFactor(0, 3)
        beside.setStretchFactor(1, 2)
        low.addWidget(beside, 1)
        self._show_list(0)
        for b in self.list_btns:
            b.hide()
        tall = QSplitter(Qt.Orientation.Vertical)      # drag the line between them for a taller page
        tall.setChildrenCollapsible(True)
        tall.addWidget(upper)
        tall.addWidget(lower)
        tall.setStretchFactor(0, 3)
        tall.setStretchFactor(1, 2)
        d.addWidget(tall, 1)
        self.detail.addWidget(detail)
        self.draft = DraftPanel()
        self.draft.add.connect(self._choose)
        self.draft.delete.connect(self._delete)
        self.draft.start.connect(self._start)
        self.draft.arranged.connect(self._arrange)
        self.draft.back.connect(self._back)
        self.draft.refused.connect(self._say)
        self.draft.kinds_changed.connect(lambda: self._offer_outputs(self.draft.kinds()))
        self.draft.look_at.connect(self._look_closely)
        self.detail.addWidget(self.draft)
        split.addWidget(self.detail)
        split.setStretchFactor(1, 1)
        split.setSizes([290, 900])
        lay.addWidget(split)
        return w

    def _build_text(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        cols = QHBoxLayout()
        cols.setSpacing(12)

        def card(caption_attr: str, caption: str):
            f = QFrame()
            f.setObjectName("translateCard")
            v = QVBoxLayout(f)
            v.setContentsMargins(12, 10, 12, 12)
            v.setSpacing(6)
            lab = QLabel(caption)
            lab.setObjectName("translateCaption")
            setattr(self, caption_attr, lab)
            v.addWidget(lab)
            return f, v

        left, lv = card("text_in_caption", "Original")
        self.text_in = QPlainTextEdit()
        self.text_in.setObjectName("translateEditor")
        self.text_in.setPlaceholderText("Paste or type text to translate (up to 5,000 characters)")
        self.text_in.textChanged.connect(self._text_changed)
        lv.addWidget(self.text_in, 1)
        right, rv = card("text_out_caption", "Translation")
        self.text_out = QPlainTextEdit()
        self.text_out.setObjectName("translateEditor")
        self.text_out.setReadOnly(True)
        self.text_out.setPlaceholderText("The translation appears here")
        rv.addWidget(self.text_out, 1)
        cols.addWidget(left, 1)
        cols.addWidget(right, 1)
        outer.addLayout(cols, 1)

        row = QHBoxLayout()
        self.text_count = QLabel("")
        self.text_count.setObjectName("translateMuted")
        row.addWidget(self.text_count)
        row.addStretch(1)
        self.text_swap = QPushButton("⇄ Swap")
        self.text_swap.setToolTip("Put the translation on the left and translate it back")
        self.text_swap.clicked.connect(self._swap)
        self.text_copy = QPushButton("Copy translation")
        self.text_copy.clicked.connect(self._copy)
        self.text_go = QPushButton("Translate")
        self.text_go.setObjectName("translatePrimary")
        self.text_go.clicked.connect(self._translate_text)
        for b in (self.text_swap, self.text_copy, self.text_go):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        self.text_copy.setEnabled(False)
        outer.addLayout(row)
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
        """News: something happened. It stays a while whatever the poll brings."""
        self.status.setText(text or self._steady[self.stack.currentIndex()])
        self._news.start(SAID_FOR if text else 0)

    def _state(self, text: str, screen: int = 0) -> None:
        """How things stand: shown whenever there is no news."""
        self._steady[screen] = text
        if not self._news.isActive() and self.stack.currentIndex() == screen:
            self.status.setText(text)

    def _quiet(self) -> None:
        self._news.stop()
        self.status.setText(self._steady[self.stack.currentIndex()])

    def _choice(self):
        src, tgt = self.direction.currentData()
        return src, tgt, self.output.currentData() or "same"

    @staticmethod
    def _align(edit: QPlainTextEdit) -> None:
        """Right-to-left text from the right, any other from the left."""
        rtl = languages.reads_rtl(edit.toPlainText())
        direction = Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        if edit.layoutDirection() != direction:
            edit.setLayoutDirection(direction)
        opt = edit.document().defaultTextOption()
        if opt.textDirection() != direction:
            opt.setTextDirection(direction)
            opt.setAlignment(Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft)
            opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            edit.document().setDefaultTextOption(opt)

    def _mode(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        self.mode_doc.setChecked(i == 0)
        self.mode_text.setChecked(i == 1)
        self.options_btn.setVisible(i == 0)             # a pasted text has no file to set
        self._show_options(self.options_btn.isChecked())
        self._quiet()

    # ------------------------------------------------------------ text
    def _text_changed(self) -> None:
        self._align(self.text_in)
        n = len(self.text_in.toPlainText())
        lang = languages.identify(self.text_in.toPlainText(), self.font_boxes)
        self.text_in_caption.setText(f"Original · {languages.name(lang)}" if lang else "Original")
        self.text_count.setText(f"{n:,} / 5,000 characters" if n else "")

    def _translate_text(self) -> None:
        text = self.text_in.toPlainText()
        if not text.strip():
            self._say("Paste or type some text on the left first.")
            return
        src, tgt, _ = self._choice()
        self.text_go.setEnabled(False)
        self.text_go.setText("Translating…")
        self._say("")
        self._bg(lambda: self.client().text(text, src, tgt), self._text_state)

    def _load_text(self) -> None:
        """The last text and its answer, from the main computer: what was sent
        before the tab, the window or the other device was closed."""
        self._bg(lambda: self.client().latest_text(), self._text_state)

    def _text_state(self, res, err) -> None:
        job = (res or {}).get("job")
        if err:
            self._text_poll.stop()
            self._text_idle()
            self._say(str(err))
            return
        if not job:
            return
        here = self.text_in.toPlainText()
        if not here.strip():                         # opened again: put the text back
            self.text_in.setPlainText(res["text"])
        elif here.strip() != res["text"].strip() and not self._text_poll.isActive() \
                and self.text_go.isEnabled():
            return                                   # something newer is being typed
        if job["status"] in ("queued", "running"):
            self.text_go.setEnabled(False)
            self.text_go.setText("Translating…")
            if not self._text_poll.isActive():
                self._text_poll.start()
            return
        self._text_poll.stop()
        self._text_idle()
        if job["status"] == "failed":
            self._say(job["error"])
            return
        res = {"translation": res["translation"], "tgt": job["tgt"], "flagged": job["flagged"]}
        self.text_out.setPlainText(res["translation"])
        self._align(self.text_out)
        self.text_out_caption.setText(f"Translation · {languages.name(res['tgt'])}")
        self.text_copy.setEnabled(True)
        n = len(res.get("flagged") or [])
        self._state(f"{n} line{'s were' if n != 1 else ' was'} repaired after a check; read "
                    f"{'them' if n != 1 else 'it'} before using the text." if n else "", 1)

    def _text_idle(self) -> None:
        self.text_go.setEnabled(True)
        self.text_go.setText("Translate")

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text_out.toPlainText())
        self._say("Copied.")

    def _swap(self) -> None:
        out = self.text_out.toPlainText()
        if not out:
            return
        self.text_in.setPlainText(out)
        self.text_out.clear()
        self.text_out_caption.setText("Translation")
        self._state("", 1)
        self.text_copy.setEnabled(False)
        i = self.direction.currentIndex()
        if i in (1, 2):
            self.direction.setCurrentIndex(3 - i)

    # ------------------------------------------------------------ documents
    def _choose(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Translate documents", "", FILTER)
        if paths:
            self._upload_paths(paths)

    def _upload_paths(self, paths: list) -> None:
        """Into the project on show if it has not been translated yet, else a
        new one. A file that is refused leaves the others in."""
        look, cur = self._usual_look(), self._jobs.get(self._current)
        into = cur["id"] if cur and cur["status"] == "draft" else None
        self._adding = f"Adding {len(paths)} document{'s' * (len(paths) != 1)}…"
        self._say(self._adding)

        def send():
            jid, refused = into, []
            for p in paths:
                try:
                    jid = (self.client().add_part(jid, p) if jid else self.client().upload(p, look))["id"]
                except (RuntimeError, OSError) as e:
                    refused.append(f"{os.path.basename(p)}: {e}")
            return jid, refused, len(paths) - len(refused) if into else 0
        self._bg(send, self._uploaded)

    def _uploaded(self, res, err) -> None:
        if err:
            self._say(str(err))
            return
        jid, refused, joined = res
        if jid:
            self._current, self._parts_of, self._reopened = jid, None, None
        if refused:
            self._say(" ".join(refused))
        elif joined:
            self._say("Added to this project. To translate them apart, choose “A translation for each” below.")
        elif self.status.text() == self._adding:
            # Only "Adding…" is cleared: a poll may already have drawn the new
            # project and said something about it (CI, 2026-12-19: "cannot come
            # back as Word" wiped by this line when the poll came first).
            self._quiet()
        self.reload()

    # ------------------------------------------------------------ a project before it is translated
    def _show_draft(self, j: dict) -> None:
        self.detail.setCurrentIndex(2)
        key = (j["id"], j["updated"])
        if self._parts_of == key:
            return
        if self._parts_of is None or self._parts_of[0] != j["id"]:
            self.draft.show_parts(j["name"], [], _palette(self._dark)["accent"])
            self.draft.hint.setText("Opening the pages…")
            self.draft.go.setEnabled(False)
        self._parts_of = key
        self.draft.back_btn.setVisible(self._reopened is not None)
        self._bg(lambda: self.client().parts(j["id"]), lambda r, e: self._parts_done(r, e, key, j["name"]))

    def _parts_done(self, parts, err, key, name) -> None:
        if key != self._parts_of:
            return
        if err:
            self._say(str(err))
            self._parts_of = None
            return
        if self._reopened is not None:
            self._reopened = parts
        self._draw_parts(name, parts, key[0])

    def _draw_parts(self, name: str, parts: list, jid: str) -> None:
        self.draft.show_parts(name, parts, _palette(self._dark)["accent"])
        cards = {c.part["id"]: c for c in self.draft.cards}

        def draw(todo):
            """One page at a time, so leaving the project stops the rest."""
            if not todo or self._parts_of is None or self._parts_of[0] != jid:
                return
            (pid, n), rest = todo[0], todo[1:]
            cached = self._thumbs.get((jid, pid, n))

            def done(png, e):
                card = cards.get(pid)
                if png and card in self.draft.cards:
                    self._thumbs[(jid, pid, n)] = png
                    pm = QPixmap()
                    pm.loadFromData(png)
                    card.set_page(n, pm)
                    draw(rest)
            if cached:
                done(cached, None)
            else:
                self._bg(lambda: self.client().part_page(jid, pid, n, 220), done)
        draw([(p["id"], n) for p in parts for n in range(p["count"])])

    def _arrange(self, parts: list) -> None:
        jid = self._current
        if self._reopened is not None:                 # only on screen until Translate is pressed
            known = {c.part["id"]: c.part for c in self.draft.cards}
            same = [p["id"] for p in parts] == list(known)
            self._reopened = [{**known[p["id"]], "pages": p["pages"]} for p in parts]
            if not same:
                self._draw_parts(self._jobs[jid]["name"], self._reopened, jid)
            return

        def then(job, err):
            if err:
                self._say(str(err))
                self._parts_of = None
            elif [c["id"] for c in parts] == [c.part["id"] for c in self.draft.cards] and self._current == jid:
                self._parts_of = (jid, job["updated"])          # pages only: already drawn that way
            self.reload()
        self._bg(lambda: self.client().arrange(jid, parts), then)

    def _start(self, join: bool) -> None:
        jid, (src, tgt, out), look = self._current, self._choice(), self._look()
        parts = self.draft.choices()
        self.draft.go.setEnabled(False)

        def send():
            self.client().arrange(jid, parts)                    # what is on screen is what is translated
            return self.client().start(jid, src, tgt, out, look, join)

        def then(_jobs, err):
            self.draft.go.setEnabled(True)
            if err:
                self._say(str(err))
            else:
                self._parts_of = self._reopened = None
                self._say("Translating. You can leave this tab; it goes on.")
            self.reload()
        self._bg(send, then)

    def _retry(self) -> None:
        jid = self._current
        self.retry_btn.setEnabled(False)

        def then(_job, err):
            self.retry_btn.setEnabled(True)
            self._say(str(err) if err else "Trying again. It goes on from where it stopped.")
            self.reload()
        self._bg(lambda: self.client().retry(jid), then)

    def _reopen(self) -> None:
        """Back to choosing pages, for a translation that has finished."""
        j = self._jobs.get(self._current)
        if j:
            self._reopened, self._parts_of = [], None
            self._show_job(j, refresh=True)

    def _back(self) -> None:
        self._reopened = self._parts_of = None
        self._show_job(self._jobs[self._current], refresh=True)

    def _look_closely(self, part: int, page: int) -> None:
        jid, name = self._current, next(c.part["name"] for c in self.draft.cards if c.part["id"] == part)

        def then(png, err):
            if err:
                self._say(str(err))
                return
            pm = QPixmap()
            pm.loadFromData(png)
            self.closer = QDialog(self)
            self.closer.setWindowTitle(f"{name}, page {page + 1}")
            lay = QVBoxLayout(self.closer)
            view = PagePreview("Double-click to zoom in and out, or turn the wheel with Ctrl held. Drag to move.")
            lay.addWidget(view)
            close = QPushButton("Close")
            close.clicked.connect(self.closer.close)
            lay.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
            self.closer.view, at = view, [0]

            def step(by, p):
                held = view.under(p)
                at[0] = max(0, min(len(ZOOMS) - 1, at[0] + by))
                view.set_zoom(ZOOMS[at[0]], held)
            view.zoom_step.connect(step)
            view.zoom_toggle.connect(lambda p: step(-at[0] if at[0] else 3, p))
            self.closer.resize(760, 900)
            self.closer.show()
            view.setPixmap(pm)
        self._bg(lambda: self.client().part_page(jid, part, page, 2400), then)

    # ------------------------------------------------------------ zoom
    def _zoom_by(self, step: int) -> None:
        self._zoom_to(self._zoom + step)

    def _zoom_at(self, preview: PagePreview, at) -> None:
        """A double click: in, at that spot; or back to the whole page."""
        if self._zoom:
            self._zoom_to(0)
            return
        held = preview.under(at)
        if held:
            self._zoom_to(ZOOMS.index(2.0), held)

    def _zoom_to(self, i: int, held: tuple | None = None) -> None:
        i = max(0, min(len(ZOOMS) - 1, i))
        if i == self._zoom:
            return
        self._zoom = i
        for p in (self.src_img, self.dst_img):
            p.set_zoom(ZOOMS[i], held)
        self.zoom_label.setText("Fit" if not i else f"{round(ZOOMS[i] * 100)}%")
        self.zoom_out.setEnabled(i > 0)
        self.zoom_in.setEnabled(i < len(ZOOMS) - 1)
        self._load_pages()                             # drawn again at this size, so it is sharp

    def reload(self) -> None:
        """THE contract verb: re-read the jobs and redraw."""
        if not self._asked_options:
            self._asked_options = True
            self._bg(lambda: self.client().options(), self._options_done)
        self._bg(lambda: self.client().jobs(), self._jobs_done)

    def _jobs_done(self, jobs, err) -> None:
        if err:
            # keep trying, slowly: one dropped answer used to stop polling for
            # good, and the panel never noticed the main computer came back (QA C21)
            self._say(str(err))
            self._poll.setInterval(5000)
            if not self._poll.isActive():
                self._poll.start()
            return
        self._jobs = {j["id"]: j for j in jobs}
        sig = tuple((j["id"], j["name"], j["status"], j["done"], j["total"]) for j in jobs) + (self._current,)
        if sig != self._list_sig:                 # rebuilt only when it changed: keeps the scroll
            self._list_sig = sig
            colors = _palette(self._dark)
            bar = self.job_list.verticalScrollBar().value()
            self.job_list.blockSignals(True)
            self.job_list.clear()
            for j in jobs:
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, j["id"])
                card = JobCard(j, colors)
                item.setSizeHint(card.sizeHint())
                self.job_list.addItem(item)
                self.job_list.setItemWidget(item, card)
                if j["id"] == self._current:
                    self.job_list.setCurrentItem(item)
            self.job_list.blockSignals(False)
            self.job_list.verticalScrollBar().setValue(bar)
        self.jobs_empty.setVisible(not jobs)
        busy = any(j["status"] in ("queued", "running") for j in jobs)
        self._poll.setInterval(1000)
        if busy and not self._poll.isActive():
            self._poll.start()
        elif not busy:
            self._poll.stop()
        cur = self._jobs.get(self._current)
        if cur:
            # pages reload when the job's STATE changes, not on every progress
            # tick (a render a second while a job ran: QA C21)
            self._show_job(cur, refresh=self._shown != (cur["id"], cur["status"]))
        else:
            self.detail.setCurrentIndex(0)

    def _picked(self, item, _prev=None) -> None:
        if item is None:
            return
        self._current = item.data(Qt.ItemDataRole.UserRole)
        self._reopened = None
        self._page = 0
        self._counts = {"source": 1, "result": 1}
        self._quiet()
        self._show_job(self._jobs[self._current], refresh=True)

    def _show_job(self, j: dict, refresh: bool) -> None:
        if refresh:
            self._shown = (j["id"], j["status"])
            self._show_look(j)
        if j["status"] == "draft" or self._reopened is not None:
            if j["status"] == "draft":
                self._table_job = None
            self._state("")
            self._show_draft(j)
            return
        self.detail.setCurrentIndex(1)
        self.job_title.setText(j["name"])
        self._offer_look()
        # a finished file being made again (a correction, another look) stays up
        # until the new one is there
        ready = bool(j.get("result_ext")) and j["status"] != "failed"
        done = j["status"] == "done"
        self.save_btn.setEnabled(ready)
        self.delete_btn.setEnabled(True)
        self.pages_btn.setEnabled(j["status"] in ("done", "failed"))
        self.retry_btn.setVisible(j["status"] == "failed")
        self.retry_btn.setEnabled(True)
        steps = j.get("steps") or []
        self.steps_label.setVisible(bool(steps))
        if steps:
            self.steps_label.setText(strip_html(steps, _palette(self._dark)))
        if j["status"] in ("queued", "running"):
            self.progress.show()
            translating = any(s["id"] == "translate" and s["state"] != "waiting" for s in steps)
            busy = j["status"] == "running" and not (j["total"] and (translating or not steps))
            self.progress.setMaximum(0 if busy else (j["total"] or 1))       # 0: busy, no end known
            self.progress.setValue(j["done"] if not busy else 0)
            self.progress.setFormat(bar_text(j))
        if j["status"] in ("queued", "running") and not ready:
            self.dst_img.setText(
                (f"Translating: {j['done']:,} of {j['total']:,} paragraphs."
                 + (f" {left[:1].upper()}{left[1:]}." if (left := time_left(j)) else "") if j["total"] else
                 "Waiting its turn." if j["status"] == "queued" else
                 next((n + "." for n in j["notes"] if n.startswith("Reading")), "Reading the document…"))
                + "\nYou can leave this tab or close the window; it goes on.")
        if j["status"] not in ("queued", "running"):
            self.progress.hide()
        if j["status"] == "failed":
            self._state(j["error"])
        elif done:
            notes, n = list(j["notes"]), len(j["flagged"])
            kept = sum(f.get("fix") == "source kept" for f in j["flagged"])
            if n - kept:
                notes.append(f"{n - kept} sentence{'s' * (n - kept != 1)} did not pass a check; read "
                             f"{'them' if n - kept != 1 else 'it'} in the list, where they are marked")
            if kept:
                notes.append(f"{kept} sentence{'s' * (kept != 1)} could not be translated and stayed as "
                             f"{'they were' if kept != 1 else 'it was'}")
            self._state("  ·  ".join(x[:1].upper() + x[1:].rstrip(". ") for x in notes))
        else:
            self._state("This is the file as it was; the new one is being made." if ready else "")
        for preview, what, code in ((self.src_img, "Original", j.get("src")), (self.dst_img, "Translation", j.get("tgt"))):
            preview.caption.setText(f"{what} · {languages.name(code)}" if code else what)
        if refresh:
            self._fill_terms(j)
            self.prev_btn.setEnabled(False)
            self.next_btn.setEnabled(False)
            self._load_pages()
            if ready:
                jid = j["id"]
                self._bg(lambda: self.client().segments(jid),
                         lambda segs, e: self._segments_done(segs, e, jid))
            else:
                # another job's sentences must not stay on screen, editable
                # (an edit there was sent to the NEW job with the old row's index)
                self._filling = True
                self.table.setRowCount(0)
                self._table_job = None
                self._segs = []
                self.trail_view.clear()
                self._filling = False

    def _load_pages(self) -> None:
        j = self._jobs.get(self._current)
        if not j:
            return
        jid, n = j["id"], self._page
        self.prev_btn.setEnabled(n > 0)
        wide = self.src_img.wanted_width()
        self._bg(lambda: self.client().page(jid, n, "source", wide),
                 lambda r, e: self._page_done("source", r, e, (jid, n)))
        if j.get("result_ext") and j["status"] != "failed":
            self._bg(lambda: self.client().page(jid, n, "result", wide),
                     lambda r, e: self._page_done("result", r, e, (jid, n)))
        elif j["status"] == "failed":
            self.dst_img.setText(j["error"] or "It could not be translated.")

    def _page_done(self, side: str, res, err, asked=None) -> None:
        preview = self.src_img if side == "source" else self.dst_img
        if asked is not None and asked != (self._current, self._page):
            return                     # an answer for a page no longer on screen (QA C21)
        if err:
            # one side may be longer: a translation can run on to another page
            over = self._page >= self._counts[side] > 0 and self._page < self._pages
            preview.setText("No more pages here." if over else str(err))
            return
        png, self._counts[side] = res
        pm = QPixmap()
        pm.loadFromData(png)
        preview.setPixmap(pm)
        self.page_label.setText(f"Page {self._page + 1} of {self._pages}")
        self.prev_btn.setEnabled(self._page > 0)
        self.next_btn.setEnabled(self._page + 1 < self._pages)

    @property
    def _pages(self) -> int:
        return max(self._counts.values())

    def _turn(self, step: int) -> None:
        self._page = max(0, min(self._pages - 1, self._page + step))
        self._load_pages()

    def _segments_done(self, segs, err, jid=None) -> None:
        if err:
            self._say(str(err))
            return
        if jid is not None and jid != self._current:
            return
        self._table_job = jid or self._current
        self._segs = segs
        self.trail_view.clear()
        colors = _palette(self._dark)
        warn = QColor(245, 165, 36, 50 if self._dark else 60)
        self._filling = True
        self.table.setRowCount(len(segs))
        for r, s in enumerate(segs):
            a = QTableWidgetItem(s["source"])
            a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            b = QTableWidgetItem(s["target"])
            b.setData(Qt.ItemDataRole.UserRole, s["i"])
            if s["problems"]:
                b.setToolTip("Did not pass a check: " + problems(s["problems"]) + ". "
                             "Click it to see what happened; double-click to correct it.")
                b.setBackground(warn)
            if s["edited"]:
                b.setToolTip("Your correction")
                b.setForeground(QColor(colors["ok"]))
            if s.get("place") in PLACE_NAMES:
                b.setToolTip((b.toolTip() + "\n" if b.toolTip() else "")
                             + f"Moved to the {PLACE_NAMES[s['place']].lower()} of the page")
            self.table.setItem(r, 0, a)
            self.table.setItem(r, 1, b)
        self.table.resizeRowsToContents()
        self._filling = False

    def _offer_places(self, pos) -> None:
        """Right-click a sentence: where it stands on the page. Only where the
        file is drawn as pages; a Word, slide or sheet file keeps its own layout."""
        row, j = self.table.rowAt(pos.y()), self._jobs.get(self._table_job) or {}
        if not 0 <= row < len(self._segs) or not j or j.get("status") != "done" or not placeable(j):
            return
        seg, menu = self._segs[row], QMenu(self)
        menu.addSection("Place on the page")
        for code, name in (("", "Automatic"), *PLACE_NAMES.items()):
            act = menu.addAction(name)
            act.setCheckable(True)
            act.setChecked((seg.get("place") or "") == code)
            act.triggered.connect(lambda _=False, c=code: self._place(seg["i"], c))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _place(self, i: int, code: str) -> None:
        jid = self._table_job                          # the job the TABLE belongs to
        word = {"L": "left", "C": "centre", "R": "right"}.get(code, "auto")
        self._say("Moving the sentence…")
        self._bg(lambda: self.client().place(jid, i, word),
                 lambda r, e: self._say(str(e)) if e else self.reload())

    def _show_trail(self, row: int) -> None:
        j = self._jobs.get(self._current) or {}
        if self._filling or not 0 <= row < len(self._segs):
            return
        self.trail_view.setHtml(trail_html(self._segs[row], j.get("src"), j.get("tgt"),
                                           {**_palette(self._dark), "warn": "#f5a524"}))

    # ------------------------------------------------------ abbreviations
    def _show_list(self, which: int) -> None:
        self.lists.setCurrentIndex(which)
        self.list_btns[which].setChecked(True)
        self.list_hint.setText(("Double-click a sentence's translation to correct it; the file is rebuilt with your words.",
                                "Click one to say what it stands for here; its sentences are translated again.")[which])

    def _fill_terms(self, j: dict) -> None:
        terms = j.get("terms") or []
        self._terms_of = (j["id"], terms)
        self.list_btns[1].setText(f"Abbreviations ({len(terms)})" if terms else "Abbreviations")
        for b in self.list_btns:                       # one list needs no switch
            b.setVisible(bool(terms))
            bold = b.font()
            bold.setBold(True)                         # the chosen one is bold: room for it either way
            b.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(b.text()) + 36)
        if not terms and self.lists.currentIndex():
            self._show_list(0)
        self.terms_table.setRowCount(len(terms))
        for r, t in enumerate(terms):
            gloss = t["gloss"] if t["gloss"] != t["meaning"] else ""
            how = {"document": "explained in the document", "you": "your choice"}.get(
                t["why"], "from the word lists" if t["told"] else "the translator knows it")
            for k, text in enumerate((t["short"], (t["meaning"] or LEFT_ALONE) + f" ({gloss})" * bool(gloss), how)):
                it = QTableWidgetItem(text)
                it.setToolTip(f"In {t['count']} sentence{'s' * (t['count'] != 1)}")
                self.terms_table.setItem(r, k, it)

    def _offer_meanings(self, row: int) -> None:
        jid, terms = self._terms_of
        if not 0 <= row < len(terms) or jid != self._current:
            return
        t = terms[row]
        menu = QMenu(self)
        for text in dict.fromkeys((t["meaning"], *t["options"])):
            if text:
                a = menu.addAction(text.replace("&", "&&"))
                a.setCheckable(True)
                a.setChecked(text == t["meaning"])
                a.triggered.connect(lambda _c=False, m=text: self._mean(jid, t, m))
        menu.addSeparator()
        menu.addAction("Something else…").triggered.connect(lambda: self._ask_meaning(jid, t))
        a = menu.addAction(LEFT_ALONE)
        a.setCheckable(True)
        a.setChecked(not t["meaning"])
        a.triggered.connect(lambda: self._mean(jid, t, ""))
        box = self.terms_table.visualItemRect(self.terms_table.item(row, 1))
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.terms_table.viewport().mapToGlobal(box.bottomLeft()))
        self._menu = menu

    def _ask_meaning(self, jid: str, t: dict) -> None:
        text, ok = QInputDialog.getText(self, t["short"], f"What does {t['short']} stand for in this document?",
                                        text=t["meaning"])
        if ok and text.strip():
            self._mean(jid, t, text.strip())

    def _mean(self, jid: str, t: dict, meaning: str) -> None:
        if meaning == t["meaning"] and (t["told"] or not meaning):      # nothing new to say
            return
        self._say(f"Translating the sentences with {t['short']} again…")
        self._bg(lambda: self.client().set_meaning(jid, t["short"], meaning),
                 lambda r, e: self._say(str(e)) if e else self.reload())

    def _edited(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 1 or not self._table_job:
            return
        # the job the TABLE belongs to, never merely the one selected now
        jid, i, text = self._table_job, item.data(Qt.ItemDataRole.UserRole), item.text()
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
        if QMessageBox.question(self, "Delete", f"Delete {j['name']} and its translation?") \
                != QMessageBox.StandardButton.Yes:
            return
        jid = j["id"]
        self._current = self._shown = self._parts_of = None
        self.table.setRowCount(0)
        self.src_img.clear()
        self.dst_img.clear()
        self.detail.setCurrentIndex(0)
        self._bg(lambda: self.client().delete(jid),
                 lambda r, e: self._say(str(e)) if e else self.reload())

    # ------------------------------------------------------------ contract
    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.reload()
        self._load_text()

    def apply_theme(self, dark: bool) -> None:
        """The panel's own pieces, from the app's tokens; standard widgets
        follow the app stylesheet."""
        self._dark = dark
        c = _palette(dark)
        self.setStyleSheet(f"""
            QWidget#translatePair {{ background: transparent; }}
            QLabel#translateMuted {{ color: {c['muted']}; }}
            QLabel#translateCaption {{ color: {c['muted']}; font-size: 12px; font-weight: 600;
                                      letter-spacing: 0.3px; }}
            QLabel#translateJobTitle {{ font-size: 15px; font-weight: 600; }}
            QLabel#translateJobName {{ font-weight: 600; }}
            QLabel#translateStatus {{ color: {c['muted']}; }}
            QLabel#translateDropTitle {{ font-size: 14px; font-weight: 600; }}
            QFrame#translateSegment {{ background: {c['card']}; border: 1px solid {c['line']};
                                      border-radius: 8px; }}
            QPushButton#translateSegButton {{ border: none; border-radius: 6px; padding: 5px 14px;
                                             background: transparent; color: {c['muted']}; }}
            QPushButton#translateSegButton:checked {{ background: {c['accent']}; color: {c['on_accent']};
                                                     font-weight: 600; }}
            QPushButton#translatePrimary {{ background: {c['accent']}; color: {c['on_accent']};
                                           border: none; border-radius: 6px; padding: 6px 16px;
                                           font-weight: 600; }}
            QPushButton#translatePrimary:disabled {{ background: {c['line']}; color: {c['muted']}; }}
            QFrame#translateDrop {{ border: 2px dashed {c['line']}; border-radius: 10px;
                                   background: {c['card']}; }}
            QFrame#translateDrop[hot="true"] {{ border-color: {c['accent']}; background: {c['soft']}; }}
            QFrame#translateCard {{ border: 1px solid {c['line']}; border-radius: 10px;
                                   background: {c['card']}; }}
            QPlainTextEdit#translateEditor {{ border: none; background: transparent; font-size: 14px; }}
            QLabel#translatePageImage {{ background: {c['well']}; border: 1px solid {c['line']};
                                        border-radius: 8px; color: {c['muted']}; }}
            QScrollArea#translatePageArea, QScrollArea#translateParts,
            QScrollArea#translateParts > QWidget > QWidget {{ background: transparent; }}
            QListWidget#translateThumbs {{ border: none; background: transparent; color: {c['text']}; }}
            QListWidget#translateJobs {{ border: none; background: transparent; }}
            QListWidget#translateJobs::item {{ border-radius: 8px; }}
            QListWidget#translateJobs::item:selected {{ background: {c['soft']}; }}
            QTableWidget#translateTable {{ border: 1px solid {c['line']}; border-radius: 8px;
                                         background: {c['bg']}; alternate-background-color: {c['card']};
                                         color: {c['text']}; }}
            QTextBrowser#translateTrail {{ border: 1px solid {c['line']}; border-radius: 8px;
                                         background: {c['bg']}; color: {c['text']}; padding: 4px; }}
            QFrame#translateDrop QLabel, QFrame#translateCard QLabel, QListWidget#translateJobs QLabel {{ background: transparent; }}
        """)
        if self._jobs:
            self._jobs_done(list(self._jobs.values()), None)

    def apply_ui_config(self, ui) -> None:
        pass
