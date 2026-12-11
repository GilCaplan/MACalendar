"""The Translate panel, driven by real clicks against a stand-in client (no
network, no model). Invented documents and text."""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QImage  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui.translate_view import TranslateView  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _png() -> bytes:
    from PyQt6.QtCore import QBuffer, QIODevice
    img = QImage(40, 56, QImage.Format.Format_RGB32)
    img.fill(QColor("#ffffff"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


class FakeClient:
    def __init__(self):
        self.calls = []
        self.job = {"id": "j1", "name": "plan.docx", "status": "done", "done": 2, "total": 2,
                    "src": "en", "tgt": "he", "result_ext": "docx", "flagged": [], "notes": [],
                    "error": "", "updated": 1.0,
                    "style": {"fonts": {"en": "times", "he": "david"}, "size": 1.0}}
        self.segs = [{"i": 0, "source": "Weekly plan", "target": "תוכנית שבועית",
                      "problems": [], "edited": False},
                     {"i": 1, "source": "See you at 10", "target": "נתראה ב-10",
                      "problems": ["marks"], "edited": False}]

    def options(self):
        from assistant.features.translate import languages
        from tests.unit.test_translate_languages import settings
        return languages.options(settings(*self.offered))

    offered = ("en", "he")

    def jobs(self):
        self.calls.append(("jobs",))
        return [self.job]

    def upload(self, path, src, tgt, out, look=None):
        self.calls.append(("upload", os.path.basename(path), src, tgt, out))
        self.look = look
        return self.job

    def restyle(self, jid, look):
        self.calls.append(("restyle", jid, look))
        self.job = dict(self.job, style=look, updated=2.0)
        return self.job

    def segments(self, jid):
        return self.segs

    def page(self, jid, n, side, width=700):
        self.calls.append(("page", side, n))
        return _png(), 2

    def edit(self, jid, i, text):
        self.calls.append(("edit", i, text))
        return self.job

    def text(self, text, src, tgt):
        self.calls.append(("text", text, src, tgt))
        self.pasted = {"job": {"status": "running", "error": "", "src": "en", "tgt": "he", "flagged": []},
                       "text": text, "translation": ""}
        return self.pasted

    pasted = {"job": None, "text": "", "translation": ""}

    def latest_text(self):
        if self.pasted["job"]:                                # done by the next look
            self.pasted = {**self.pasted, "job": {**self.pasted["job"], "status": "done"},
                           "translation": "בוקר טוב"}
        return self.pasted

    def result(self, jid):
        return b"PK..."

    def delete(self, jid):
        self.calls.append(("delete", jid))
        return {"ok": True}


def _settle(qapp, until, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        qapp.processEvents()
        if until():
            return
        time.sleep(0.01)
    raise AssertionError("panel never got there")


def test_text_mode_translates_and_lays_hebrew_out_right_to_left(qapp):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    QTest.mouseClick(v.mode_text, Qt.MouseButton.LeftButton)
    assert v.stack.currentIndex() == 1 and v.mode_text.isChecked() and not v.mode_doc.isChecked()
    v.direction.setCurrentIndex(1)                            # English → Hebrew
    QTest.keyClicks(v.text_in, "Good morning")
    QTest.mouseClick(v.text_go, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: v.text_out.toPlainText() == "בוקר טוב")
    assert ("text", "Good morning", "en", "he") in fake.calls
    assert v.text_out.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert v.text_out.document().defaultTextOption().alignment() & Qt.AlignmentFlag.AlignRight
    assert v.text_in.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert not v.output.isVisible()                           # output format is for documents
    QTest.mouseClick(v.text_swap, Qt.MouseButton.LeftButton)   # translate it back
    assert v.text_in.toPlainText() == "בוקר טוב" and v.direction.currentIndex() == 2
    assert v.text_in.layoutDirection() == Qt.LayoutDirection.RightToLeft


def test_a_job_shows_both_pages_and_its_sentences(qapp, tmp_path):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    v.output.setCurrentIndex(1)                               # PDF
    doc = tmp_path / "plan.docx"
    doc.write_bytes(b"PK")
    v.drop.dropped.emit([str(doc)])                           # what a drop delivers
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert ("upload", "plan.docx", None, None, "pdf") in fake.calls
    _settle(qapp, lambda: v.src_img.pixmap() is not None and not v.src_img.pixmap().isNull()
            and v.dst_img.pixmap() is not None and not v.dst_img.pixmap().isNull())
    assert v.page_label.text() == "Page 1 of 2"
    assert v.save_btn.isEnabled() and not v.prev_btn.isEnabled() and v.next_btn.isEnabled()
    he = v.table.item(0, 1)
    assert he.text() == "תוכנית שבועית"
    from PyQt6.QtWidgets import QStyleOptionViewItem
    opt = QStyleOptionViewItem()
    v.table.itemDelegate().initStyleOption(opt, v.table.model().index(0, 1))
    assert opt.direction == Qt.LayoutDirection.RightToLeft      # the full stop lands on the right
    v.table.itemDelegate().initStyleOption(opt, v.table.model().index(0, 0))
    assert opt.direction == Qt.LayoutDirection.LeftToRight
    assert "Repaired" in v.table.item(1, 1).toolTip()
    QTest.mouseClick(v.next_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("page", "result", 1) in fake.calls)
    _settle(qapp, lambda: v.page_label.text() == "Page 2 of 2")


def test_correcting_a_sentence_sends_it(qapp, tmp_path):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    v.table.item(1, 1).setText("נתראה בעשר")                   # what committing an edit does
    _settle(qapp, lambda: ("edit", 1, "נתראה בעשר") in fake.calls)


def test_switching_to_another_job_never_leaves_its_sentences_editable(qapp):
    """QA C21: after picking a failed job, the previous job's sentences stayed
    on screen and an edit there was sent to the NEW job with the old index."""
    fake = FakeClient()
    failed = dict(fake.job, id="j2", name="broken.pdf", status="failed", error="It failed.")
    fake.jobs = lambda: [fake.job, failed]
    v = TranslateView(client=fake)
    v.resize(1000, 700)
    v.show()
    v._current = "j1"
    v.reload()
    _settle(qapp, lambda: v.table.rowCount() == 2)
    v.job_list.setCurrentRow(1)                                # pick the failed job
    _settle(qapp, lambda: v.table.rowCount() == 0)
    assert "It failed." in v.dst_img.image.text()
    assert not any(c[0] == "edit" for c in fake.calls)


def test_fonts_and_size_go_with_the_file_and_can_be_changed_after(qapp, tmp_path):
    fake = FakeClient()
    v = TranslateView(client=fake)
    v.resize(1100, 700)
    v.show()
    assert v._look() == {"fonts": {"en": "times", "he": "david"}, "size": 1.0}     # the defaults
    doc = tmp_path / "plan.docx"
    doc.write_bytes(b"PK")
    v.drop.dropped.emit([str(doc)])
    _settle(qapp, lambda: v.table.rowCount() == 2)
    assert fake.look == v._look() and not v.look_btn.isVisible()
    v.font_boxes["he"].setCurrentIndex(v.font_boxes["he"].findData("arial"))
    v.size.setCurrentIndex(v.size.findData(1.25))
    assert v.look_btn.isVisible()                             # the document on show has another look
    QTest.mouseClick(v.look_btn, Qt.MouseButton.LeftButton)
    _settle(qapp, lambda: ("restyle", "j1", {"fonts": {"en": "times", "he": "arial"}, "size": 1.25}) in fake.calls)
    _settle(qapp, lambda: not v.look_btn.isVisible())
    assert TranslateView(client=fake)._look()["fonts"]["he"] == "arial"               # remembered
    v.font_boxes["he"].setCurrentIndex(0)
    v.size.setCurrentIndex(v.size.findData(1.0))
    QTest.mouseClick(v.mode_text, Qt.MouseButton.LeftButton)
    assert not v.look.isVisible()                             # a pasted text has no font


def test_a_text_sent_before_the_window_closed_is_there_when_it_opens(qapp):
    fake = FakeClient()
    fake.text("Good morning", None, None)                      # sent, then the window was closed
    v = TranslateView(client=fake)
    v.show()
    _settle(qapp, lambda: v.text_out.toPlainText() == "בוקר טוב")
    assert v.text_in.toPlainText() == "Good morning" and v.text_go.isEnabled()
