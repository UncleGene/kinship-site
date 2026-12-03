"""Published media carry no embedded metadata (R-05, ADR-011), and non-public media are
published only under /family/ (R-07). Every test reads the published file back."""

from __future__ import annotations

import hashlib
import io
import json

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
import pytest
from PIL import Image, ImageOps

from kinship.cli import main
from kinship.media import MediaError
from synthetic import (
    JPEG_STRIP_ONLY,
    SECRET_NAME,
    SECRET_PLACE,
    add_media,
    build_site,
    encrypted_pdf,
    jpeg_with_metadata,
    pdf_with_metadata,
    png_with_metadata,
    site_path,
    tiff,
    two_tone,
    write_bundle,
)

SECRETS = (SECRET_NAME.encode(), SECRET_PLACE.encode())


def publish_one(tmp_path, raw, mime, visibility="public", kind="photo"):
    """Build the synthetic bundle plus one media file; return (site, published bytes, url)."""
    added = {}

    def mutate(data, files):
        added["sha"] = add_media(data, files, raw, mime, visibility, kind)

    out = tmp_path / "build"
    built = build_site(write_bundle(tmp_path, mutate), out)
    url = built.media[added["sha"]]
    return out / "site", (out / "site" / url.lstrip("/")).read_bytes(), url


def jpeg_markers(data: bytes) -> set[int]:
    """The marker codes of a JPEG's segments up to the start of scan."""
    markers, i = {0xD8}, 2
    while i < len(data):
        assert data[i] == 0xFF, f"bad segment at {i}"
        marker = data[i + 1]
        markers.add(marker)
        if marker == 0xDA:
            return markers
        i += 2 + int.from_bytes(data[i + 2 : i + 4], "big")
    raise AssertionError("no start of scan")


def assert_no_secrets(data: bytes) -> None:
    for secret in SECRETS:
        assert secret not in data


# --- Images ---------------------------------------------------------------------------


@pytest.mark.parametrize("visibility", ["public", "family"])
def test_jpeg_loses_exif_gps_xmp_iptc_icc_and_comment(tmp_path, visibility):
    _, data, url = publish_one(tmp_path, jpeg_with_metadata(), "image/jpeg", visibility)
    assert url.endswith(".jpg")
    assert jpeg_markers(data) <= JPEG_STRIP_ONLY  # no APP1 EXIF/XMP, APP2 ICC, APP13, COM
    assert_no_secrets(data)
    with Image.open(io.BytesIO(data)) as image:
        assert not image.getexif()
        assert "icc_profile" not in image.info and "comment" not in image.info


def test_png_loses_text_xmp_exif_and_icc(tmp_path):
    _, data, url = publish_one(tmp_path, png_with_metadata(), "image/png")
    assert url.endswith(".png")
    assert_no_secrets(data)
    chunks, i = set(), 8
    while i < len(data):
        length = int.from_bytes(data[i : i + 4], "big")
        chunks.add(data[i + 4 : i + 8])
        i += 12 + length
    assert chunks <= {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"}, chunks


def test_rotated_jpeg_keeps_its_visual_orientation(tmp_path):
    source = jpeg_with_metadata(orientation=6)  # displayed rotated 90° clockwise
    _, data, _ = publish_one(tmp_path, source, "image/jpeg")
    with Image.open(io.BytesIO(source)) as original:
        expected = ImageOps.exif_transpose(original).convert("RGB")
    with Image.open(io.BytesIO(data)) as published:
        assert published.size == expected.size == (20, 40)
        top, bottom = published.getpixel((10, 5)), published.getpixel((10, 35))
    assert top[0] > 150 and top[2] < 100, top  # red, the original left half
    assert bottom[2] > 150 and bottom[0] < 100, bottom  # blue, the original right half


def test_published_image_keeps_its_pixels(tmp_path):
    raw = io.BytesIO()
    two_tone().save(raw, format="PNG")
    _, data, _ = publish_one(tmp_path, raw.getvalue(), "image/png")
    with Image.open(io.BytesIO(data)) as published:
        assert published.convert("RGB").tobytes() == two_tone().tobytes()


def test_sixteen_bit_grayscale_png_keeps_its_depth(tmp_path):
    raw = io.BytesIO()
    Image.new("I;16", (4, 4), 40000).save(raw, format="PNG")
    _, data, _ = publish_one(tmp_path, raw.getvalue(), "image/png")
    with Image.open(io.BytesIO(data)) as published:
        assert published.mode == "I;16" and published.getpixel((0, 0)) == 40000


def test_palette_png_with_transparency_keeps_it(tmp_path):
    image = Image.new("P", (4, 4), 1)
    image.putpalette([0, 0, 0, 200, 30, 30])
    raw = io.BytesIO()
    image.save(raw, format="PNG", transparency=1)
    _, data, _ = publish_one(tmp_path, raw.getvalue(), "image/png")
    with Image.open(io.BytesIO(data)) as published:
        assert published.mode == "RGBA" and published.getpixel((0, 0)) == (200, 30, 30, 0)


def test_animated_png_publishes_its_first_frame_only(tmp_path):
    frames = [Image.new("RGB", (4, 4), c) for c in ((200, 0, 0), (0, 0, 200))]
    raw = io.BytesIO()
    frames[0].save(raw, format="PNG", save_all=True, append_images=frames[1:])
    _, data, _ = publish_one(tmp_path, raw.getvalue(), "image/png")
    with Image.open(io.BytesIO(data)) as published:
        assert getattr(published, "n_frames", 1) == 1
        assert published.convert("RGB").getpixel((0, 0)) == (200, 0, 0)


def test_image_over_the_decompression_bomb_limit_stops_the_build(tmp_path, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 500)  # the 40x20 fixture is 800 pixels
    with pytest.raises(MediaError, match="decompression bomb"):
        publish_one(tmp_path, jpeg_with_metadata(), "image/jpeg")


# --- PDFs -----------------------------------------------------------------------------


@pytest.mark.parametrize("visibility", ["public", "family"])
def test_pdf_loses_info_xmp_text_annotations_and_attachments(tmp_path, visibility):
    _, data, url = publish_one(tmp_path, pdf_with_metadata(pages=2), "application/pdf", visibility)
    assert url.endswith(".pdf")
    assert_no_secrets(data)
    for key in (b"/Info", b"/Metadata", b"/EmbeddedFile", b"/Annots", b"/Font", b"/ID"):
        assert key not in data, key
    pdf = pdfium.PdfDocument(data)
    assert len(pdf) == 2
    assert not any(pdf.get_metadata_dict().values())
    assert pdf.count_attachments() == 0
    for index in range(len(pdf)):
        page = pdf[index]
        assert page.get_textpage().get_text_range() == ""
        assert pdfium_raw.FPDFPage_GetAnnotCount(page.raw) == 0
        assert page.get_size() == (200, 100)


def test_rebuilt_pdf_shows_the_rendered_page(tmp_path):
    _, data, _ = publish_one(tmp_path, pdf_with_metadata(), "application/pdf")
    pdf = pdfium.PdfDocument(data)
    rendered = pdf[0].render(scale=1).to_pil().convert("L")
    assert rendered.getextrema()[0] < 100  # the drawn text is now pixels


def test_rotated_pdf_page_keeps_its_orientation(tmp_path):
    _, data, _ = publish_one(tmp_path, pdf_with_metadata(rotate=90), "application/pdf")
    page = pdfium.PdfDocument(data)[0]
    assert page.get_size() == (100, 200)
    image = page.render(scale=1).to_pil()
    assert image.size == (100, 200)


@pytest.mark.parametrize(
    "raw",
    [encrypted_pdf(user_password=False), encrypted_pdf(user_password=True)],
    ids=["owner-password-only", "user-password"],
)
def test_encrypted_pdf_stops_the_build_naming_the_record(tmp_path, raw):
    with pytest.raises(MediaError, match=r"media [0-9a-f]{64} \(application/pdf\)"):
        publish_one(tmp_path, raw, "application/pdf")
    assert not (tmp_path / "build").exists()


def test_malformed_pdf_stops_the_build(tmp_path):
    with pytest.raises(MediaError, match="application/pdf"):
        publish_one(tmp_path, b"%PDF-1.4\nnot a pdf\n", "application/pdf")


# --- Types ----------------------------------------------------------------------------


def test_tiff_stops_the_build_as_unsupported(tmp_path):
    with pytest.raises(MediaError, match="unsupported type image/tiff"):
        publish_one(tmp_path, tiff(), "image/tiff")


def test_content_that_is_not_the_declared_type_stops_the_build(tmp_path):
    with pytest.raises(MediaError, match="not the declared type"):
        publish_one(tmp_path, tiff(), "image/jpeg")


def test_cli_reports_a_media_error_and_writes_nothing(tmp_path, capsys):
    bundle = write_bundle(tmp_path, lambda d, f: add_media(d, f, tiff(), "image/tiff"))
    assert (
        main(
            [
                "build",
                "--bundle",
                str(bundle),
                "--site",
                str(site_path(bundle)),
                "--out",
                str(tmp_path / "out"),
            ]
        )
        == 1
    )
    assert "unsupported type image/tiff" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


# --- Placement and addressing ---------------------------------------------------------


def test_media_are_named_by_the_hash_of_the_stripped_output(tmp_path):
    _, data, url = publish_one(tmp_path, jpeg_with_metadata(), "image/jpeg")
    assert url == f"/media/{hashlib.sha256(data).hexdigest()}.jpg"


def test_non_public_media_are_only_under_family_and_in_the_manifest(tmp_path):
    out = tmp_path / "build"
    built = build_site(write_bundle(tmp_path), out)
    site = out / "site"
    manifest = json.loads((out / "protected-paths.json").read_text(encoding="utf-8"))
    bundle = json.loads((tmp_path / "bundle" / "media.json").read_text(encoding="utf-8"))
    visibility = {m["sha256"]: m["visibility"] for m in bundle}
    assert set(built.media) == set(visibility)
    for sha, url in built.media.items():
        assert (site / url.lstrip("/")).is_file()
        if visibility[sha] == "public":
            assert url.startswith("/media/"), url
        else:
            assert url.startswith("/family/media/"), url
            assert url in manifest["files"]
    on_disk = {"/" + p.relative_to(site).as_posix() for p in site.rglob("media/*")}
    assert on_disk == set(built.media.values())


def test_public_media_on_a_withheld_document_stay_in_the_family_area(tmp_path):
    def mutate(data, files):
        doc = next(d for d in data["documents.json"] if d["id"] == "D1")
        doc["persons"].append("I4")  # a non-public person withholds D1 and its page (R-03)

    out = tmp_path / "build"
    built = build_site(write_bundle(tmp_path, mutate), out)
    page = json.loads((tmp_path / "bundle" / "documents.json").read_text(encoding="utf-8"))[0]
    assert built.media[page["media"][0]].startswith("/family/media/")


def test_two_builds_publish_identical_media(tmp_path):
    def mutate(data, files):
        add_media(data, files, jpeg_with_metadata(6), "image/jpeg")
        add_media(data, files, pdf_with_metadata(), "application/pdf", kind="document")

    first = build_site(write_bundle(tmp_path / "a", mutate), tmp_path / "a" / "out")
    second = build_site(write_bundle(tmp_path / "b", mutate), tmp_path / "b" / "out")
    assert first.media == second.media
    for url in first.media.values():
        a = (tmp_path / "a" / "out" / "site" / url.lstrip("/")).read_bytes()
        assert a == (tmp_path / "b" / "out" / "site" / url.lstrip("/")).read_bytes()
