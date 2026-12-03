"""The documents index by branch is a new public page: it lists public documents only and
names no root (maintainer, 2026-11-17; ADR-046)."""

from __future__ import annotations

from pages import built, page
from synthetic import add_roots


def test_the_public_branch_view_lists_no_family_only_document(tmp_path):
    site = built(tmp_path, add_roots)
    family = page(site, "/family/documents/branches/")
    assert "/family/document/D2/" in family  # the family-only document, in the family area
    for url in ("/documents/branches/", "/en/documents/branches/", "/documents/"):
        html = page(site, url)
        assert "/D2/" not in html and "/family/" not in html, url
        assert "/person/I4/" not in html and "/person/I5/" not in html, url  # living roots
