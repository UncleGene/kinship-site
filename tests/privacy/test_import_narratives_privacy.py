"""The importer's narrative visibility fails closed (R-22, ADR-066, ADR-013, ADR-028): a
text is public only when allowed, a finding, addressed to no readers, and every person and
document it names is in the bundle and public. A namesake pair is written only between a
non-public and a public person who share a full name."""

from __future__ import annotations

import pytest
from test_import_gedcom import DEAD, setup
from test_import_media import image, media_bundle
from test_import_narratives import EN_NAMESAKE, RU_NAMESAKE, TEXT

from kinship.importer import ImportFailure, import_gedcom
from kinship.validate import load_bundle


def test_narrative_visibility(tmp_path):
    page = image(tmp_path, "p.png", (1, 2, 3))
    bundle, _ = media_bundle(
        tmp_path,
        [],
        status_overrides=DEAD,
        documents=[
            {"id": "A-pub", "pages": [page], "persons": ["I1"], "public_ok": True},
            {"id": "A-fam", "pages": [image(tmp_path, "q.png", (4, 5, 6))], "persons": ["I3"]},
        ],
        narratives=[
            {"id": "ok", **TEXT, "persons": ["I1"], "documents": ["A-pub"], "public_ok": True},
            {"id": "no-refs", **TEXT, "public_ok": True},
            {"id": "no-flag", **TEXT, "persons": ["I1"]},
            {"id": "question", **TEXT, "kind": "question", "public_ok": True},
            {"id": "readers", **TEXT, "readers": ["I1"], "public_ok": True},
            {"id": "living", **TEXT, "persons": ["I1", "I3"], "public_ok": True},
            {"id": "unknown-person", **TEXT, "persons": ["I9"], "public_ok": True},
            {
                "id": "family-doc",
                **TEXT,
                "text": {"en": "See [the original](doc:A-fam)."},
                "inline_documents": True,
                "documents": ["A-fam"],
                "public_ok": True,
            },
            {"id": "unknown-doc", **TEXT, "documents": ["A-9"], "public_ok": True},
        ],
    )
    vis = {n["id"]: n["visibility"] for n in bundle.narratives}
    assert vis == {
        "ok": "public",
        "no-refs": "public",  # public_ok alone decides, as on the site
        "no-flag": "family",
        "question": "family",
        "readers": "family",
        "living": "family",
        "unknown-person": "family",
        "family-doc": "family",
        "unknown-doc": "family",
    }
    assert bundle.narratives[-2]["inline_documents"] is True


def test_namesake_pairs_join_only_a_non_public_and_a_public_person_of_one_name(tmp_path):
    # I6 (Ivan Testov) is living; I1 (Ivan Testov) public; I3 (Petr Testov) living
    cfg = {"en": EN_NAMESAKE, "ru": RU_NAMESAKE, "status_overrides": {**DEAD, "I6": "living"}}
    import_gedcom(setup(tmp_path, shares_name_with="all", **cfg), tmp_path / "a")
    pairs = {p["id"]: p.get("shares_name_with") for p in load_bundle(tmp_path / "a").persons}
    assert pairs == {"I1": None, "I2": None, "I3": None, "I5": None, "I6": ["I1"]}
    # once I6 is deceased (public), a reviewed pair no longer holds and stops the import
    dead = {**cfg, "status_overrides": {**DEAD, "I6": "deceased"}}
    with pytest.raises(ImportFailure, match="I6 is public"):
        import_gedcom(setup(tmp_path, shares_name_with={"I6": ["I1"]}, **dead), tmp_path / "b")
    assert not (tmp_path / "b").exists()
