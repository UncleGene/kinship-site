"""An excerpt of a document page goes only where its page goes (ADR-069, ADR-033)."""

from __future__ import annotations

from test_document_excerpts import excerpts

from kinship.validate import load_bundle
from pages import built, page, public_files
from synthetic import write_bundle


def test_an_excerpt_of_a_family_page_stays_in_the_family_area(tmp_path):
    def mutate(data, files):
        excerpts((7, 77, 177), doc="D2", visibility="family")(data, files)

    bundle = load_bundle(write_bundle(tmp_path / "b", mutate))
    excerpt = bundle.media[-1]["sha256"]
    site = built(tmp_path, mutate)
    assert all(excerpt[:16] not in f.name for f in public_files(site))
    assert excerpt[:16] in page(site, "/family/en/document/D2/")


def test_an_excerpt_drops_out_when_a_family_document_shares_its_page(tmp_path):
    """D1's page is public, but family-only D2 also uses it, so the page and D1 are
    withheld (ADR-033); the page's public excerpt must go with them."""

    def mutate(data, files):
        excerpts((7, 77, 177))(data, files)
        d1, d2 = data["documents.json"][:2]
        d2["media"].append(d1["media"][0])

    bundle = load_bundle(write_bundle(tmp_path / "b", mutate))
    excerpt = bundle.media[-1]["sha256"]
    assert bundle.media[-1]["visibility"] == "public"
    site = built(tmp_path, mutate)
    assert all(excerpt[:16] not in f.name for f in public_files(site))
    assert not (site / "en" / "document" / "D1").exists()
    assert excerpt[:16] in page(site, "/family/en/document/D1/")
