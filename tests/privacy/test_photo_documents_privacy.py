"""Photographs typed as documents join the public photos index, search and home page (contract
1.6.0, ADR-064): a family-only one must reach none of them."""

from __future__ import annotations

from pages import built, page


def test_a_family_only_headstone_or_photo_stays_off_public_photo_lists(tmp_path):
    for kind in ("photo", "headstone"):

        def mutate(data, files, kind=kind):
            data["documents.json"][0]["type"] = "photo"  # D1: public, so the index exists
            data["documents.json"][1]["type"] = kind  # D2: family only

        site = built(tmp_path / kind, mutate)
        family = page(site, "/family/en/photos/")
        assert "/family/en/document/D2/" in family, kind
        for url in ("/photos/", "/en/photos/", "/", "/en/"):
            html = page(site, url)
            assert "/D2/" not in html and "/family/" not in html, (kind, url)
            assert 'id="headstones"' not in html, (kind, url)
        for index in ("search/index.json", "en/search/index.json"):
            assert "/D2/" not in (site / index).read_text(encoding="utf-8"), (kind, index)
