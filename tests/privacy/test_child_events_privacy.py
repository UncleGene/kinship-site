"""A hidden child's birth never reaches a public parent's page (R-03): public pages build
children's events from public children only."""

from __future__ import annotations

import re

from pages import built, page, public_files


def test_a_family_only_child_birth_stays_off_the_public_parent_page(tmp_path):
    site = built(tmp_path)  # I3 is public; their daughter I4 is family-only, born 1950
    public = page(site, "/en/person/I3/")
    assert "Birth of daughter" not in public and "1950" not in public
    family = page(site, "/family/en/person/I3/")
    assert re.search(r'<dt>Birth of daughter \(<a href="/family/en/person/I4/">', family)
    for f in public_files(site):
        if f.suffix == ".html":
            text = f.read_text()
            assert "Birth of daughter" not in text and "Рождение дочери" not in text, f
