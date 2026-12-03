"""Published media without embedded metadata (R-05, ADR-011).

Images are decoded, turned upright by their EXIF orientation and re-encoded from bare
pixels, so no EXIF, XMP, IPTC, ICC profile, comment or thumbnail survives. PDFs are
rendered page by page and rebuilt by `_pdf`, which writes only pages and JPEG images.
Any other type, and any encrypted or unreadable file, stops the build (ADR-002).

Published files are named by the hash of the stripped output. Each image larger than a
size also gets a smaller JPEG copy at that size, made from the stripped output (`publish_sizes`):
a thumbnail for cards and a web size for pages, so pages need not load the full scan.
"""

from __future__ import annotations

import hashlib
import io
import warnings
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
from PIL import Image, ImageOps

JPEG_QUALITY = 90
PDF_DPI = 200
PDF_MAX_SIDE = 4000  # pixels, longest side of a rendered page

# mime -> (Pillow formats accepted as that type, published extension)
IMAGE_TYPES = {
    "image/jpeg": ({"JPEG", "MPO"}, "jpg"),
    "image/png": ({"PNG"}, "png"),
}
PDF = "application/pdf"
# longest side in pixels of the smaller copies of each image
SIZES = {"thumb": 480, "web": 1600}


class MediaError(Exception):
    """A media file cannot be published without its metadata; nothing was written."""


def _bare(image: Image.Image, mode: str) -> Image.Image:
    """The pixels of image in mode, with none of its metadata (info, palette text, EXIF)."""
    image = image.convert(mode) if image.mode != mode else image
    return Image.frombytes(mode, image.size, image.tobytes())


def _jpeg(image: Image.Image) -> bytes:
    mode = "L" if image.mode == "L" else "RGB"  # CMYK and YCbCr become RGB
    buf = io.BytesIO()
    _bare(image, mode).save(buf, format="JPEG", quality=JPEG_QUALITY)
    return buf.getvalue()


# PNG modes kept as they are (16-bit grayscale keeps its depth); others become RGB(A).
PNG_MODES = {"1": "L", "L": "L", "LA": "LA", "RGB": "RGB", "RGBA": "RGBA", "I;16": "I;16"}


def _png(image: Image.Image) -> bytes:
    mode = PNG_MODES.get(image.mode) or ("RGBA" if image.has_transparency_data else "RGB")
    buf = io.BytesIO()
    _bare(image, mode).save(buf, format="PNG")
    return buf.getvalue()


def _strip_image(source: Path, formats: set[str], ext: str) -> bytes:
    # Pillow only warns between one and two times its pixel limit; stop there too (ADR-002).
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(source) as image:
            if image.format not in formats:
                raise ValueError(f"content is {image.format}, not the declared type")
            image.load()  # the first frame only: further frames (MPO, APNG) are not published
            upright = ImageOps.exif_transpose(image)
            return _jpeg(upright) if ext == "jpg" else _png(upright)


def _strip_pdf(source: Path) -> bytes:
    pdf = pdfium.PdfDocument(source)
    try:
        if pdfium_raw.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
            raise ValueError("PDF is encrypted")
        if len(pdf) == 0:
            raise ValueError("PDF has no pages")
        pages = []
        for index in range(len(pdf)):
            page = pdf[index]
            try:
                width, height = page.get_size()
                scale = min(PDF_DPI / 72, PDF_MAX_SIDE / max(width, height))
                bitmap = page.render(scale=scale, may_draw_forms=False)
                image = bitmap.to_pil().convert("RGB")
                pages.append((width, height, _jpeg(image), image.size))
            finally:
                page.close()
    finally:
        pdf.close()
    return _pdf(pages)


def _pdf(pages: list[tuple[float, float, bytes, tuple[int, int]]]) -> bytes:
    """A PDF of full-page RGB JPEG images and nothing else: no info, metadata, text or IDs."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    add(b"")  # 1: catalog, filled in last
    add(b"")  # 2: page tree, filled in last
    kids = []
    for width, height, jpeg, (px_w, px_h) in pages:
        image = add(
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
            b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n%s\nendstream"
            % (px_w, px_h, len(jpeg), jpeg)
        )
        draw = b"q %.4f 0 0 %.4f 0 0 cm /Im0 Do Q" % (width, height)
        content = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(draw), draw))
        kids.append(
            add(
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.4f %.4f] "
                b"/Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>"
                % (width, height, image, content)
            )
        )
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    refs = b" ".join(b"%d 0 R" % k for k in kids)
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (refs, len(kids))

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def _pdf_first_page(source: Path) -> bytes:
    """The first page of a PDF as a JPEG without metadata (a preview for print)."""
    pdf = pdfium.PdfDocument(source)
    try:
        page = pdf[0]
        try:
            width, height = page.get_size()
            scale = min(PDF_DPI / 72, PDF_MAX_SIDE / max(width, height))
            image = page.render(scale=scale, may_draw_forms=False).to_pil().convert("RGB")
        finally:
            page.close()
    finally:
        pdf.close()
    return _jpeg(image)


def _flat(image: Image.Image) -> Image.Image:
    """The image in L or RGB for JPEG: transparency on white, 16-bit gray scaled to 8 bits."""
    if image.mode == "I;16":
        return image.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    if image.mode in ("LA", "RGBA", "P") or image.has_transparency_data:
        rgba = image.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, rgba).convert("RGB")
    return image if image.mode in ("L", "RGB") else image.convert("RGB")


def _resized(data: bytes, side: int) -> bytes | None:
    """A JPEG of the image no longer than side on either edge, or None if it already fits."""
    with Image.open(io.BytesIO(data)) as image:
        if max(image.size) <= side:
            return None
        image.draft("RGB", (side, side))  # a JPEG decodes at a reduced scale: much faster
        small = _flat(image)
        small.thumbnail((side, side), Image.Resampling.LANCZOS)
        return _jpeg(small)


def publish_sizes(
    media: list[dict[str, Any]], site: Path, urls: dict[str, str]
) -> dict[str, dict[str, str]]:
    """Write a smaller copy of every published image at each of SIZES, beside its full file
    (so under /family/ exactly when the full file is); return sha -> size name -> URL. A size
    the image already fits is its full file."""
    sizes: dict[str, dict[str, str]] = {}
    for record in media:
        sha = record["sha256"]
        if record["mime"] not in IMAGE_TYPES or sha not in urls:
            continue
        full = urls[sha]
        data = (site / full.lstrip("/")).read_bytes()
        prefix = full[: full.index("/media/")]
        sizes[sha] = {}
        for name, side in SIZES.items():
            small = _resized(data, side)
            if small is None:
                sizes[sha][name] = full
                continue
            url = f"{prefix}/media/{hashlib.sha256(small).hexdigest()}.jpg"
            (site / url.lstrip("/")).write_bytes(small)
            sizes[sha][name] = url
    return sizes


def publish_previews(
    media: list[dict[str, Any]], files: Path, site: Path, family_prefix: str, wanted: set[str]
) -> dict[str, str]:
    """Write a first-page JPEG of each wanted PDF under family_prefix only, for the printable
    report (ADR-029); return sha -> URL. Called after publish(), which has already checked
    every PDF (encryption, pages)."""
    urls = {}
    for record in media:
        if record["mime"] != PDF or record["sha256"] not in wanted:
            continue
        data = _pdf_first_page(files / record["sha256"])
        url = f"{family_prefix}/media/{hashlib.sha256(data).hexdigest()}.jpg"
        target = site / url.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        urls[record["sha256"]] = url
    return urls


def strip(source: Path, mime: str) -> tuple[bytes, str]:
    """Return the published bytes of source and their extension, or raise ValueError."""
    if mime in IMAGE_TYPES:
        formats, ext = IMAGE_TYPES[mime]
        return _strip_image(source, formats, ext), ext
    if mime == PDF:
        return _strip_pdf(source), "pdf"
    raise ValueError(f"unsupported type {mime}; only JPEG, PNG and PDF are published")


def publish(
    media: list[dict[str, Any]], files: Path, site: Path, public: set[str], family_prefix: str
) -> dict[str, str]:
    """Write every media file, stripped, into site; return source sha256 -> URL path.

    Media in `public` go to /media/; all others only under family_prefix + /media/ (R-07).
    """
    urls = {}
    for record in media:
        sha = record["sha256"]
        try:
            data, ext = strip(files / sha, record["mime"])
        except Exception as exc:  # any decoder failure is a stop, never a skip (ADR-002)
            raise MediaError(f"media {sha} ({record['mime']}) cannot be published: {exc}") from exc
        prefix = "" if sha in public else family_prefix
        url = f"{prefix}/media/{hashlib.sha256(data).hexdigest()}.{ext}"
        target = site / url.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        urls[sha] = url
    return urls
