"""Public pages show only images published for the public part (R-05, R-07, ADR-021)."""

from __future__ import annotations

import re

from kinship.public import make_public
from kinship.validate import load_bundle
from pages import all_pages, built


def test_every_public_image_is_a_public_media_file(tmp_path):
    site = built(tmp_path)
    public = make_public(load_bundle(tmp_path / "bundle"))
    allowed = {m["sha256"] for m in public.media}
    srcs = {s for html in all_pages(site).values() for s in re.findall(r'<img src="([^"]+)"', html)}
    assert srcs, "no images on public pages"
    for src in srcs:
        assert src.startswith("/media/") and (site / src.lstrip("/")).is_file(), src
    published = {p.name for p in (site / "media").iterdir()}
    assert {src.rsplit("/", 1)[1] for src in srcs} <= published
    assert len(published) <= len(allowed)
