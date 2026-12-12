"""A derived claim (contract 1.12.0) may rest on a claim less visible than itself: the public
model names only public claims it rests on, so a family-only claim's ID and text reach no
public file, while the family area links it."""

from __future__ import annotations

from kinship.public import make_public
from kinship.validate import load_bundle
from pages import built, page, public_files
from synthetic import write_bundle

FAMILY_TEXT = "A certificate about Maria."  # C2, family only (synthetic bundle)


def derived_on_family_claim(data, files):
    data["evidence.json"].append(
        {
            "id": "C3",
            "text": {"en": "Pyotr's daughter, if the certificate is hers."},
            "persons": ["I1"],
            "status": "hypothesis",
            "kind": "derived",
            "depends_on": ["C2"],
            "documents": [],
            "visibility": "public",
        }
    )
    data["manifest.json"]["counts"]["claims"] += 1


def test_the_public_model_names_no_family_only_claim(tmp_path):
    bundle = load_bundle(write_bundle(tmp_path, derived_on_family_claim))
    public = {c["id"]: c for c in make_public(bundle).claims}
    assert "C2" not in public
    assert public["C3"]["kind"] == "derived" and "depends_on" not in public["C3"]


def test_a_family_only_dependency_reaches_no_public_file(tmp_path):
    site = built(tmp_path, derived_on_family_claim)
    public_page = page(site, "/en/person/I1/")
    assert "Pyotr&#39;s daughter" in public_page
    assert "Rests on" not in public_page
    for path in public_files(site):
        if path.suffix in {".html", ".json", ".js", ".xml", ".txt"}:
            text = path.read_text(encoding="utf-8")
            assert "claim-C2" not in text and FAMILY_TEXT not in text, path
    family = page(site, "/family/en/person/I1/")
    assert f'Rests on: <a href="/family/en/person/I4/#claim-C2">{FAMILY_TEXT}</a>' in family
