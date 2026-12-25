"""Translation jobs: a file in, a translated file out, run one at a time in the
background so a 40-page document never blocks the API or a voice command.

The rows and the files are `store.py`; a job left `running` by an API restart is
picked up again, and the translation cache makes the resume cheap. A job may hold
several documents, or only some pages of one: `projects.py`. A `draft` waits to
be started.
"""
from __future__ import annotations

import json
import logging
import pathlib
import re
import shutil
import threading
import time

from assistant.exceptions import GpuUnavailableError
from assistant.features.translate import languages, markup
from assistant.features.translate.convert import convert, page_count
from assistant.features.translate.errors import JobError
from assistant.features.translate.store import JobStore, put
from assistant.features.translate.style import Style

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3        # a file that crashes the process is not retried for ever
RESUME_WAIT = 30        # seconds before a job whose model stopped answering is taken up again


def make_translator(cfg, cache_path):
    from assistant.features.translate.translators import Cached, Ollama
    return Cached(Ollama(cfg.translate.model, url=cfg.ollama.base_url), cache_path)


def picture_sent(store: JobStore, jid: str) -> bytes | None:
    """The picture sent, when the job is one whole picture: what a picture
    coming back is drawn the size of."""
    from assistant.features.translate import projects
    from assistant.features.translate.formats.image import IMAGES
    j = store.get(jid)
    if not j or not projects.whole(j) or projects.format_of(j) not in IMAGES:
        return None
    return projects.part_path(store, jid, projects.parts(j)[0]).read_bytes()


NO_TEXT_PDF = ("Nothing was translated: these pages are pictures (a scan or a photo), and there is "
               "no text in them that could be read.")


class _Deleted(Exception):
    """The job was deleted while it ran: stop, there is nobody to finish it for."""


def _unreachable() -> tuple[type, ...]:
    import requests
    return (requests.ConnectionError, requests.Timeout)


def _alive(store: JobStore, jid: str) -> dict:
    j = store.get(jid)
    if j is None:
        raise _Deleted
    return j


PAUSED = "Paused: the graphics cards are under strain. It goes on by itself when they calm down"
PAUSE_POLL = 5.0


def hold(store: JobStore, jid: str, cfg) -> None:
    """Wait, between two passages, while the pause file exists. Its note is up
    while it waits and gone after; deleting the job ends the wait."""
    path = getattr(cfg.translate, "pause_file", "") or ""
    flag = pathlib.Path(path).expanduser() if path else None
    if flag is None or not flag.exists():
        return
    was = (store.get(jid) or {}).get("notes") or []
    store.update(jid, notes=[PAUSED, *[n for n in was if n != PAUSED]])
    logger.info("translate %s: paused while %s exists", jid, flag)
    while flag.exists():
        _alive(store, jid)
        time.sleep(PAUSE_POLL)
    now = (store.get(jid) or {}).get("notes") or []
    store.update(jid, notes=[n for n in now if n != PAUSED])


def _as_pictured(style: Style, j: dict) -> Style:
    """A picture keeps the look of the picture: the usual fonts (David, Times)
    are a document's, and a phone's screenshot came back in them (Gil,
    2026-12-22). Its letters are drawn in the plain face its own resemble."""
    from assistant.features.translate import projects
    from assistant.features.translate.formats.image import IMAGES
    from assistant.features.translate.style import ORIGINAL_FONT
    if projects.format_of(j) not in IMAGES:
        return style
    import dataclasses
    return dataclasses.replace(style, fonts={code: ORIGINAL_FONT for code in style.fonts}, defaults=False)


def run_job(store: JobStore, jid: str, translator, cfg) -> None:
    from assistant.features.translate.chain import TranslateError, translate_document
    j = store.get(jid)
    if j is None:
        return
    before = j["done"] or 0                # how far an interrupted run had got

    def progress(done: int, total: int) -> None:
        _alive(store, jid)
        # Getting further than the last run did is not "crashing on this file":
        # a long document can live through any number of restarts.
        more = {"attempts": 0} if done > before else {}
        store.update(jid, done=done, total=total, **more)
        hold(store, jid, cfg)

    def reading(page: int, of: int) -> None:
        _alive(store, jid)
        store.update(jid, notes=[f"Reading the scan: page {page} of {of}"])
        hold(store, jid, cfg)

    attempts = (j.get("attempts") or 0) + 1
    if attempts > MAX_ATTEMPTS:
        store.update(jid, status="failed", error="This document stopped the translator several "
                     "times, so it was set aside. Try exporting it again as PDF or Word.")
        return
    edits_at_start = j.get("edits") or 0
    store.update(jid, status="running", error="", done=0, total=0, attempts=attempts, steps=[])

    def steps(now: list[dict]) -> None:
        _alive(store, jid)
        store.update(jid, steps=now)
    try:
        from assistant.features.translate import projects
        from assistant.features.translate.projects import assemble
        soffice = cfg.translate.soffice
        data, fmt = assemble(store, jid, soffice)
        res = translate_document(
            data, translator, src=j["src"] or None, tgt=j["tgt"] or None,
            batch=cfg.translate.batch, overrides=store.overrides(jid), places=store.places(jid),
            style=_as_pictured(Style.load(json.dumps(j["style"])), j),
            among=languages.active(cfg, store.usual().get("languages")), fmt=fmt, progress=progress,
            reading=reading, meant=j["meant"], steps=steps,
            pages=lambda b, ext: page_count(convert(b, ext, "pdf", soffice)) if shutil.which(soffice) else 0)
        if not res.unique:
            # handing the same pages back as "done" said a scan had been translated
            why = next((m.group(1) for n in res.notes if (m := re.search(r"a scan, not translated \((.+)\)", n))), "")
            if why:
                raise JobError(f"Nothing was translated: this is a scan, and {why} on the main computer.")
            raise JobError(NO_TEXT_PDF if fmt == "pdf" else "There is no text to translate in this document.")
        out, ext = res.data, fmt
        want = j["out_fmt"]
        like = picture_sent(store, jid)
        if want == "same" and like:
            from assistant.features.translate.formats.image import SAVES
            sent = projects.format_of(j)
            want = sent if sent in SAVES else "png"       # a HEIC or GIF comes back as PNG
        if want == "txt" and ext != "txt":
            # document order, every paragraph (the unique pairs lost repeats: QA C18)
            out, ext = "\n\n".join(markup.plain(t) for t in res.ordered).encode(), "txt"
        elif like and ext == "pdf" and want in ("png", "jpg", "webp", "tiff", "bmp"):
            from assistant.features.translate.formats.image import from_pdf
            out, ext = from_pdf(out, want, like=like), want       # the size it was sent at
        elif want not in ("same", ext):
            out, ext = convert(out, ext, want, soffice), want
        put(store.dir(jid) / f"result.{ext}", out)
        for old in store.dir(jid).glob("preview-result.pdf"):
            old.unlink()
        flagged_by_src = {}
        plain_to_src = {markup.plain(s): s for s, _ in res.pairs}
        for f_ in res.flagged:
            s = plain_to_src.get(f_["source"])
            if s:
                flagged_by_src[s] = f_["problems"]
        store.save_segments(jid, res.pairs, flagged_by_src, res.trails)
        now = store.get(jid)
        again = (now.get("edits") or 0) != edits_at_start      # corrected while we ran
        store.update(jid, status="queued" if again else "done", src=res.src, tgt=res.tgt,
                     result_ext=ext, flagged=res.flagged, notes=res.notes, terms=res.terms, engine=translator.name,
                     done=res.unique, total=res.unique, attempts=0)
    except _Deleted:
        return
    except GpuUnavailableError as e:
        # no card has room: not the job's fault, so it costs it no attempt
        store.update(jid, status="queued", error="", attempts=0,
                     notes=[f"{e}. It starts by itself when there is room; delete it to stop waiting"])
        time.sleep(RESUME_WAIT)
    except (JobError, TranslateError) as e:
        store.update(jid, status="failed", error=str(e), attempts=0)
    except _unreachable() as e:
        # the model stopped answering even after its own retries: back in the
        # queue, to resume from the saved answers; `attempts` caps it
        store.update(jid, status="queued", error="", notes=[
            f"The translator was not answering ({type(e).__name__}); it will go on from where it stopped"])
        time.sleep(RESUME_WAIT)
    except Exception as e:                               # noqa: BLE001 — a job never kills the worker
        store.update(jid, status="failed", attempts=0,
                     error=f"Translation failed: {type(e).__name__}: {e}"[:400])


class Worker:
    """The background threads of one store: each picks its oldest queued job,
    runs it, repeats, and sleeps when there is nothing to do. No client is part
    of it — the Mac and the phone send a job and look in on it, and it goes on
    whatever they do. Two lanes: files, behind everything else on the model;
    and pasted texts, so a sentence never waits for a 40-page document."""

    _workers: dict[str, Worker] = {}
    _guard = threading.Lock()

    def __init__(self, store: JobStore, translator_factory, cfg):
        self.store, self.factory, self.cfg = store, translator_factory, cfg
        from assistant.features.translate.formats import scan
        scan.keep_on_disk(store.path.with_suffix(".scans"))     # a restart does not read a scan again
        self.lanes = {}
        for kind in ("file", "text"):
            wake = threading.Event()
            t = threading.Thread(target=self._loop, args=(kind, wake), name=f"translate-{kind}", daemon=True)
            self.lanes[kind] = (t, wake)
            t.start()

    @classmethod
    def for_store(cls, store: JobStore, translator_factory, cfg) -> Worker:
        with cls._guard:
            w = cls._workers.get(str(store.path))
            if w is None or not all(t.is_alive() for t, _ in w.lanes.values()):
                w = cls._workers[str(store.path)] = cls(store, translator_factory, cfg)
            return w

    def poke(self) -> None:
        for _, wake in self.lanes.values():
            wake.set()

    def _loop(self, kind: str, wake: threading.Event) -> None:
        from assistant import model_protocol
        translator = None
        level = model_protocol.LIVE if kind == "text" else model_protocol.BACKGROUND
        while True:
            jid = None
            try:
                jid = self.store.next_queued(kind)
                if jid is None:
                    wake.wait(30)
                    wake.clear()
                    continue
                translator = translator or self.factory()
                with model_protocol.at_priority(level):
                    run_job(self.store, jid, translator, self.cfg)
            except Exception:                        # noqa: BLE001 — the lane outlives any one job
                logger.exception("translate %s lane: job %s", kind, jid)
                wake.wait(10)
