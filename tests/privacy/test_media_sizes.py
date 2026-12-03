"""Smaller copies of published images: a thumbnail for cards and a web size for pages.
They carry no metadata (R-05) and sit beside their full file, so a non-public image's copies
are under /family/ only (R-07)."""

from __future__ import annotations

import io
import re

from PIL import Image

from kinship.gate import ALLOWED_IMAGE_INFO
from kinship.media import SIZES, _resized
from pages import page, public_files
from synthetic import SECRET_NAME, SECRET_PLACE, _exif, add_media, build_site, write_bundle


def big_jpeg() -> bytes:
    """A 2400 x 1200 JPEG carrying EXIF with invented secrets."""
    image = Image.linear_gradient("L").resize((2400, 1200)).convert("RGB")
    buf = io.BytesIO()
    image.save(buf, format="JPEG", exif=_exif())
    return buf.getvalue()


def build_with_big_photo(tmp_path, visibility):
    added = {}

    def mutate(data, files):
        added["sha"] = add_media(data, files, big_jpeg(), "image/jpeg", visibility, "photo")

    out = tmp_path / "build"
    built = build_site(write_bundle(tmp_path, mutate), out)
    return out / "site", added["sha"], built.media[added["sha"]]


def image_at(site, url):
    data = (site / url.lstrip("/")).read_bytes()
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        return data, image.size, set(image.info) - ALLOWED_IMAGE_INFO, len(image.getexif())


def test_public_photo_is_shown_at_web_size_and_carded_as_a_thumbnail(tmp_path):
    site, sha, full = build_with_big_photo(tmp_path, "public")
    html = page(site, f"/en/photo/{sha}/")
    shown = re.search(rf'<a href="{re.escape(full)}"><img src="([^"]+)"', html)
    assert shown and shown[1] != full and not shown[1].startswith("/family/")
    data, size, extra, exif = image_at(site, shown[1])
    assert max(size) == SIZES["web"] and not extra and not exif
    assert SECRET_NAME.encode() not in data and SECRET_PLACE.encode() not in data

    cards = page(site, "/en/photos/")
    thumb = re.search(rf'<a href="/en/photo/{sha}/"><img src="([^"]+)"', cards)[1]
    assert thumb not in (full, shown[1])
    data, size, extra, exif = image_at(site, thumb)
    assert max(size) == SIZES["thumb"] and not extra and not exif


def test_family_photo_copies_stay_in_the_family_area(tmp_path):
    site, sha, full = build_with_big_photo(tmp_path, "family")
    assert full.startswith("/family/media/")
    html = page(site, f"/family/en/photo/{sha}/")
    shown = re.search(rf'<a href="{re.escape(full)}"><img src="([^"]+)"', html)[1]
    cards = page(site, "/family/en/photos/")
    thumb = re.search(rf'<a href="/family/en/photo/{sha}/"><img src="([^"]+)"', cards)[1]
    copies = {shown, thumb}
    assert len(copies) == 2 and all(u.startswith("/family/media/") for u in copies)
    public = {"/" + p.relative_to(site).as_posix() for p in public_files(site)}
    names = {u.rsplit("/", 1)[1] for u in copies}
    assert not [u for u in public if u.rsplit("/", 1)[1] in names]


def test_small_image_is_its_own_thumbnail(tmp_path):
    """The fixture's 8 x 8 images fit every size: cards use the full file, no copy is made."""
    out = tmp_path / "build"
    built = build_site(write_bundle(tmp_path), out)
    cards = page(out / "site", "/en/photos/")
    srcs = set(re.findall(r'<img src="([^"]+)"', cards))
    assert srcs and srcs <= set(built.media.values())


def test_transparent_and_16_bit_images_become_plain_jpegs():
    for mode, fill in (("RGBA", (10, 20, 30, 0)), ("LA", (0, 0)), ("I;16", 40000)):
        buf = io.BytesIO()
        Image.new(mode, (1000, 500), fill).save(buf, format="PNG")
        small = _resized(buf.getvalue(), SIZES["thumb"])
        with Image.open(io.BytesIO(small)) as image:
            assert image.format == "JPEG" and image.size == (480, 240), mode
            pixel = image.convert("L").getpixel((0, 0))
            # transparent areas on white; 16-bit gray scaled, not clipped to white
            expected = 255 if mode != "I;16" else 40000 // 256
            assert abs(pixel - expected) <= 2, (mode, pixel)
