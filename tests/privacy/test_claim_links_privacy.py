"""Claim links (contract 1.7.0, ADR-065) travel with their claim: a family-only claim's
link reaches no public file, and it shows in the family area."""

from __future__ import annotations

from pages import built, page, public_files

LINK = "https://records.example.org/card/family-only-778"


def test_a_family_only_claims_link_reaches_no_public_file(tmp_path):
    def mutate(data, files):
        c2 = next(c for c in data["evidence.json"] if c["id"] == "C2")  # family only
        c2["links"] = [{"url": LINK, "title": {"ru": "Карточка", "en": "Index card"}}]

    site = built(tmp_path, mutate)
    assert LINK in page(site, "/family/en/person/I4/")
    for path in public_files(site):
        if path.suffix in {".html", ".json", ".js", ".xml", ".txt"}:
            assert "family-only-778" not in path.read_text(encoding="utf-8"), path
