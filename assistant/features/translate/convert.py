"""One kind of file into another, and pages as pictures: LibreOffice, pdfium and
the picture formats. What each kind can come back as is `allowed_outputs`."""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import tempfile
from typing import TYPE_CHECKING

from assistant.features.translate.errors import JobError
from assistant.features.translate.style import HERE

if TYPE_CHECKING:
    from assistant.features.translate.store import JobStore

LEGACY = {"doc": "docx", "odt": "docx", "rtf": "docx", "odp": "pptx", "ods": "xlsx",
          "xls": "xlsx", "ppt": "pptx"}
EXT = {"docx": "docx", "pptx": "pptx", "xlsx": "xlsx", "pdf": "pdf", "txt": "txt"}
OUT_FORMATS = ("same", "pdf", "docx", "txt", "png", "jpg")


def allowed_outputs(fmt: str) -> tuple[str, ...]:
    """What each input can come back as. Checked when the job is CREATED, so a
    wrong choice is refused at once instead of after the whole translation."""
    from assistant.features.translate.formats.image import IMAGES
    base = LEGACY.get(fmt, fmt)
    pictures = ("png", "jpg")
    if base in IMAGES:
        return ("same", "pdf", "txt", *pictures)
    return {"docx": ("same", "pdf", "txt", "docx", *pictures), "pptx": ("same", "pdf", "txt", "pptx", *pictures),
            "xlsx": ("same", "pdf", "txt", "xlsx", *pictures), "pdf": ("same", "txt", "pdf", *pictures),
            "txt": ("same", "docx", "pdf", "txt", *pictures)}.get(base, ("same",))


def convert(data: bytes, from_ext: str, to_ext: str, soffice: str = "soffice") -> bytes:
    """LibreOffice, headless, in a throwaway profile (a shared profile makes a
    second conversion wait on the first, or fail, while the GUI's is open).
    A picture to or from pages is drawn here, without LibreOffice."""
    from assistant.features.translate.formats import image
    if from_ext in image.IMAGES and to_ext == "pdf":
        return image.to_pdf(data)
    if to_ext in image.IMAGES:
        return image.from_pdf(data if from_ext == "pdf" else convert(data, from_ext, "pdf", soffice), to_ext)
    if not shutil.which(soffice):
        raise JobError("LibreOffice is not installed on the main computer, so this "
                       "format cannot be opened or made here.")
    with tempfile.TemporaryDirectory(prefix="translate-") as tmp:
        src = pathlib.Path(tmp) / f"in.{from_ext}"
        src.write_bytes(data)
        r = subprocess.run([soffice, "--headless", f"-env:UserInstallation=file://{tmp}/profile",
                            "--convert-to", to_ext, "--outdir", tmp, str(src)],
                           capture_output=True, timeout=300, env={**os.environ, **_fonts(tmp)})
        out = pathlib.Path(tmp) / f"in.{to_ext}"
        if r.returncode or not out.exists():
            raise JobError(f"LibreOffice could not turn this {from_ext} into {to_ext}.")
        return out.read_bytes()


def _fonts(tmp: str) -> dict[str, str]:
    """Where this LibreOffice alone finds the fonts that ship here. A computer without
    David drew it in some other font, wider or narrower: the preview, a PDF made
    from Word, and the count of pages a translation is fitted to were all off."""
    system = os.environ.get("FONTCONFIG_FILE", "/etc/fonts/fonts.conf")
    if not pathlib.Path(system).exists():                # a Mac or Windows finds fonts its own way
        return {}
    ours = "".join(f'<alias binding="same"><family>{a}</family><accept><family>{b}</family></accept></alias>'
                   for a, b in (("David", "David Libre"), ("FrankRuehl", "Frank Ruhl Libre")))
    conf = pathlib.Path(tmp) / "fonts.conf"
    conf.write_text(f'<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
                    f'<dir>{HERE}</dir>{ours}<include>{system}</include></fontconfig>')
    return {"FONTCONFIG_FILE": str(conf)}


def preview_pdf(store: JobStore, jid: str, side: str, soffice: str = "soffice") -> pathlib.Path:
    """A PDF of the source or the result, for the page previews; made once."""
    j = store.get(jid)
    if side == "source":
        from assistant.features.translate.projects import source_pdf
        return source_pdf(store, jid, soffice)
    p = store.result_path(jid)
    if p is None:
        raise JobError("The translation is not ready yet.")
    ext = j["result_ext"]
    if ext == "pdf":
        return p
    cached = store.dir(jid) / f"preview-{side}.pdf"
    if not cached.exists() or cached.stat().st_mtime < p.stat().st_mtime:
        cached.write_bytes(convert(p.read_bytes(), ext, "pdf", soffice))
    return cached


def page_count(pdf: bytes | pathlib.Path) -> int:
    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf_read import PDFIUM_LOCK
    with PDFIUM_LOCK:
        try:
            doc = pdfium.PdfDocument(pdf)
        except pdfium.PdfiumError as e:
            raise JobError("This PDF cannot be opened (is it password-protected?).") from e
        n = len(doc)
        doc.close()
    return n


def render_page(pdf_path: pathlib.Path, page: int, width: int = 900) -> tuple[bytes, int]:
    """(PNG of one page, number of pages)."""
    import io

    import pypdfium2 as pdfium

    from assistant.features.translate.formats.pdf_read import PDFIUM_LOCK
    with PDFIUM_LOCK:                       # pdfium is not thread-safe (QA C2)
        try:
            doc = pdfium.PdfDocument(str(pdf_path))
        except pdfium.PdfiumError as e:
            raise JobError("This PDF cannot be opened (is it password-protected?).") from e
        n = len(doc)
        if not 0 <= page < n:
            doc.close()
            raise JobError(f"There is no page {page + 1}; the document has {n}.")
        pg = doc[page]
        img = pg.render(scale=width / pg.get_width()).to_pil()
        doc.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), n
