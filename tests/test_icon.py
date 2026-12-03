"""The site icon is drawn in code and served at the site
root for both parts, linked from every page, without embedded metadata (R-05)."""

from __future__ import annotations

import io

from PIL import Image

from kinship import icon
from pages import built


def test_every_page_links_the_icon_served_at_the_root(tmp_path):
    site = built(tmp_path)
    assert sorted(p.name for p in site.iterdir() if p.is_file() and p.name in icon.NAMES) == (
        sorted(icon.NAMES)
    )
    pages = list(site.rglob("index.html"))
    assert any("family" in p.parts for p in pages) and len(pages) > 10
    for p in pages:
        html = p.read_text(encoding="utf-8")
        for href in ("/favicon.svg", "/favicon.ico", "/apple-touch-icon.png"):
            assert f'href="{href}"' in html, (p, href)


def test_the_icon_images_carry_no_metadata_and_are_reproducible():
    files = icon.files()
    touch = Image.open(io.BytesIO(files["apple-touch-icon.png"]))
    assert touch.size == (180, 180) and touch.info == {}
    ico = Image.open(io.BytesIO(files["favicon.ico"]))
    assert ico.ico.sizes() == {(16, 16), (32, 32), (48, 48)}
    assert icon.files() == files  # the same bytes every build
    assert files["favicon.svg"].startswith(b"<svg ") and b"<metadata" not in files["favicon.svg"]
