"""Tree-change lists stay in the family area (R-11, ADR-017). Public kinship labels, from
public structure only since ADR-048, are tested in test_public_hourglass_privacy."""

from __future__ import annotations

from pages import built, public_files


def test_tree_change_list_stays_in_the_family_area(tmp_path):
    def claim(data, files):
        data["evidence.json"].append(
            {
                "id": "C9",
                "text": {"ru": "CLAIMMARKER ru", "en": "CLAIMMARKER en"},
                "persons": ["I3"],  # public, on the diagram of the root I1
                "status": "contradicted",
                "documents": ["D1"],
                "visibility": "family",
            }
        )
        data["manifest.json"]["counts"]["claims"] += 1

    site = built(tmp_path, claim)
    for f in public_files(site):
        text = f.read_text(encoding="utf-8", errors="replace")
        for leaked in ("CLAIMMARKER", "расхождение с древом", "differs from the tree"):
            assert leaked not in text, (f, leaked)
    relatives = site / "family" / "person" / "I1" / "index.html"
    assert "CLAIMMARKER ru" in relatives.read_text(encoding="utf-8")
