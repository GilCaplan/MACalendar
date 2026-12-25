"""A picture (a photo, a screenshot, a scan saved as an image) as pages, and
pages back as a picture.

A picture is translated as a PDF of one page holding it, so it goes through the
same steps as a scanned PDF (`scan.py` reads it, `pdf_draw.py` draws the
translation over it). Coming back, the translated page is drawn as a picture
again: the same size as the one sent, in its own format unless another was
chosen. Any other document can come back as a picture too: its pages, one
under the other.
"""
from __future__ import annotations

import io

from assistant.features.translate.errors import JobError

# What each picture format is called here, and what Pillow calls it.
IMAGES = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP", "tiff": "TIFF", "bmp": "BMP",
          "gif": "GIF", "heic": "HEIF"}
# What a picture can be SAVED as: the rest come back as PNG (HEIC needs an
# encoder few machines have; a GIF has 256 colours, too few for a page).
SAVES = {"png", "jpg", "webp", "tiff", "bmp"}
MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "tiff": "image/tiff",
        "bmp": "image/bmp", "gif": "image/gif", "heic": "image/heic"}

# A small picture is laid on a larger page, so the reader (which looks at 300
# dots per inch) sees its letters bigger: up to three times, on a page no
# longer than LONG inches. A photo larger than that keeps its own pixels.
LONG = 11.0
LEAST_DPI, MOST_DPI = 100, 300
OUT_DPI = 150          # a document (not a picture) drawn as a picture
TALLEST = 30000        # pixels: pages stacked into one picture are drawn smaller past this


def detect(data: bytes) -> str | None:
    """Which picture format the bytes are, or None."""
    head = data[:16]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head.startswith(b"BM"):
        return "bmp"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1", b"hevc"):
        return "heic"
    return None


def _open(data: bytes):
    from PIL import Image
    if detect(data) == "heic":
        import pillow_heif
        pillow_heif.register_heif_opener()
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:  # noqa: BLE001 — Pillow raises many kinds for a broken file
        raise JobError("This picture cannot be opened (is the file whole?).") from e
    return im


def frames(data: bytes) -> list:
    """Every frame (a TIFF may hold several pages; an animated GIF is read
    once), upright as it was shot, on white paper."""
    from PIL import Image, ImageOps
    im = _open(data)
    out = []
    count = getattr(im, "n_frames", 1) if detect(data) == "tiff" else 1
    for i in range(count):
        im.seek(i)
        f = ImageOps.exif_transpose(im)
        if f.mode in ("RGBA", "LA", "PA") or (f.mode == "P" and "transparency" in f.info):
            f = f.convert("RGBA")
            paper = Image.new("RGB", f.size, "white")
            paper.paste(f, mask=f.getchannel("A"))
            f = paper
        out.append(f.convert("L" if f.mode in ("1", "L", "I;16") else "RGB"))
    return out


def dpi(size: tuple[int, int]) -> float:
    """How many of its pixels make an inch on the page it is laid on."""
    return min(MOST_DPI, max(LEAST_DPI, max(size) / LONG))


def to_pdf(data: bytes) -> bytes:
    """A PDF with one page per frame, each page nothing but the picture
    (stored without loss, so the reader sees what was sent)."""
    import zlib

    import pikepdf
    pdf = pikepdf.new()
    for f in frames(data):
        w, h = f.size
        d = dpi(f.size)
        pw, ph = w * 72 / d, h * 72 / d
        pic = pikepdf.Stream(pdf, zlib.compress(f.tobytes(), 6), Type=pikepdf.Name.XObject,
                             Subtype=pikepdf.Name.Image, Width=w, Height=h, BitsPerComponent=8,
                             Filter=pikepdf.Name.FlateDecode,
                             ColorSpace=pikepdf.Name.DeviceGray if f.mode == "L" else pikepdf.Name.DeviceRGB)
        page = pikepdf.Dictionary(
            Type=pikepdf.Name.Page, MediaBox=[0, 0, pw, ph],
            Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Pic=pic)),
            Contents=pdf.make_stream(f"q {pw:.4f} 0 0 {ph:.4f} 0 0 cm /Pic Do Q".encode()))
        pdf.pages.append(pikepdf.Page(page))
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def from_pdf(pdf: bytes, fmt: str, like: bytes | None = None) -> bytes:
    """The pages as a picture in `fmt`. `like`: the picture that was sent, whose
    size the pages are drawn back at; otherwise OUT_DPI, the pages one under
    the other (a TIFF keeps them as pages)."""
    import pypdfium2 as pdfium
    from PIL import Image

    from assistant.features.translate.formats.pdf_read import PDFIUM_LOCK
    sizes = [f.size for f in frames(like)] if like else []
    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf)
        pages = []
        for i, page in enumerate(doc):
            w, h = page.get_size()
            scale = sizes[i][0] / w if i < len(sizes) else OUT_DPI / 72
            pages.append(page.render(scale=scale).to_pil().convert("RGB"))
        doc.close()
    fmt = fmt if fmt in SAVES else "png"
    buf = io.BytesIO()
    if fmt == "tiff" and len(pages) > 1:
        pages[0].save(buf, "TIFF", save_all=True, append_images=pages[1:], compression="tiff_deflate")
        return buf.getvalue()
    tall = sum(p.height for p in pages)
    if tall > TALLEST:
        k = TALLEST / tall
        pages = [p.resize((max(1, round(p.width * k)), max(1, round(p.height * k))), Image.LANCZOS) for p in pages]
    sheet = pages[0]
    if len(pages) > 1:
        sheet = Image.new("RGB", (max(p.width for p in pages), sum(p.height for p in pages)), "white")
        y = 0
        for p in pages:
            sheet.paste(p, (0, y))
            y += p.height
    sheet.save(buf, IMAGES[fmt], **({"quality": 92} if fmt in ("jpg", "webp") else {}))
    return buf.getvalue()
