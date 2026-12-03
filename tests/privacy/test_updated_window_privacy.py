"""ADR-055: the public part counts its "updated" window back from its own newest public
find, so a later family-only find never changes what public pages show."""

from __future__ import annotations

from pages import built, page


def hidden_later_find(data, files):
    c1 = next(c for c in data["evidence.json"] if c["id"] == "C1")  # public, corrected, I1
    c1["found_on"] = "2026-11-03"
    c1.pop("found_on_quality", None)
    data["evidence.json"].append(
        {
            "id": "C9",
            "text": {"ru": "Пётр служил писарем.", "en": "Pyotr served as a clerk."},
            "persons": ["I1"],
            "status": "single-source",
            "documents": [],
            "research": "new",
            "found_on": "2026-12-28",  # nine weeks later, family only
            "visibility": "family",
        }
    )
    data["manifest.json"]["counts"]["claims"] += 1


def test_a_family_only_find_does_not_move_the_public_window(tmp_path):
    site = built(tmp_path, hidden_later_find)
    public = page(site, "/en/person/I1/")
    assert ">updated, week of 2 November 2026<" in public
    assert "2026-12-28" not in public and "28 December" not in public
    family = page(site, "/family/en/person/I1/")
    assert "Pyotr served as a clerk." in family  # the hidden find is there, and in its part
    assert "updated, week of 2 November" not in family  # C1 is outside the family window
