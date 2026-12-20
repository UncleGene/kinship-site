"""`kinship import gedcom` narratives and namesake pairs (R-22, ADR-066): findings texts
from the config, and reviewed pairs of a non-public and a public person sharing a name."""

from __future__ import annotations

import pytest
from test_import_gedcom import DEAD, EN, RU, setup
from test_import_media import media_bundle

from kinship.build import build
from kinship.importer import ImportFailure, import_gedcom
from kinship.validate import load_bundle

TEXT = {"title": {"en": "Week"}, "text": {"en": "Found a record."}}
# a living I6 sharing a full name with the public I1
EN_NAMESAKE = EN.replace("0 TRLR", "0 @I6@ INDI\n1 NAME Ivan /Testov/\n1 SEX M\n0 TRLR")
RU_NAMESAKE = RU.replace("0 TRLR", "0 @I6@ INDI\n1 NAME Иван /Тестов/\n1 SEX M\n0 TRLR")


def test_narrative_records(tmp_path):
    bundle, summary = media_bundle(
        tmp_path,
        [],
        status_overrides=DEAD,
        roots=["I3"],
        narratives=[
            {
                "id": "@N-1@",
                **TEXT,
                "persons": ["I1", "I1"],
                "kind": "finding",
                "roots": ["I3"],
                "week_of": "2026-11-16",
                "public_ok": True,
            },
            {"id": "N-2", **TEXT, "kind": "question", "readers": ["I3"], "persons": ["I9"]},
        ],
    )
    n1, n2 = bundle.narratives
    assert n1 == {
        "id": "N-1",
        **TEXT,
        "persons": ["I1"],
        "documents": [],
        "visibility": "public",
        "kind": "finding",
        "roots": ["I3"],
        "week_of": "2026-11-16",
    }
    assert n2["persons"] == [] and n2["readers"] == ["I3"] and n2["visibility"] == "family"
    assert bundle.manifest["counts"]["narratives"] == 2 and summary["narratives"] == 2
    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    built = build(tmp_path / "bundle", tmp_path / "dist", site)
    assert built.public and built.family


def test_namesake_pairs_reviewed_all_and_candidates(tmp_path):
    living = {**DEAD, "I6": "living"}
    cfg = {"en": EN_NAMESAKE, "ru": RU_NAMESAKE, "status_overrides": living}
    out = tmp_path / "a"
    summary = import_gedcom(setup(tmp_path, **cfg), out)
    assert summary["shares_name_with"] == 0
    assert summary["shares_name_candidates"] == [["I6", "I1"]]
    for name, reviewed in (("b", {"@I6@": ["I1"]}), ("c", "all")):
        out = tmp_path / name
        summary = import_gedcom(setup(tmp_path, shares_name_with=reviewed, **cfg), out)
        assert summary["shares_name_with"] == 1 and summary["shares_name_candidates"] == []
        bundle = load_bundle(out)
        i6 = next(p for p in bundle.persons if p["id"] == "I6")
        assert i6["shares_name_with"] == ["I1"]


@pytest.mark.parametrize(
    "cfg, message",
    [
        ({"narratives": [{"id": "N", **TEXT}] * 2}, "duplicate narrative id"),
        ({"narratives": [{"id": "N", **TEXT, "readers": ["I3", "@I3@"]}]}, "repeated readers"),
        ({"narratives": [{"id": "N", **TEXT, "readers": ["I9"]}]}, "readers not in the bundle"),
        ({"narratives": [{"id": "N", **TEXT, "roots": ["I3"]}]}, "not in the bundle roots"),
        ({"narratives": [{"id": "N", **TEXT, "week_of": "2026-11-17"}]}, "not a Monday"),
        (
            {
                "narratives": [
                    {
                        "id": "N",
                        **TEXT,
                        "text": {"ru": "[Источник](doc:missing)"},
                        "inline_documents": True,
                        "documents": ["missing"],
                    }
                ]
            },
            "unknown inline document missing",
        ),
        ({"shares_name_with": {"I9": ["I1"]}}, "I9: unknown person"),
        ({"shares_name_with": {"I1": ["I2"]}}, "I1 is public"),
        ({"shares_name_with": {"I3": ["I6"]}}, "not a public person"),
        ({"shares_name_with": {"I3": ["I1"]}}, "share no full name"),
    ],
)
def test_bad_narratives_and_pairs_stop_the_import(tmp_path, cfg, message):
    out = tmp_path / "bundle"
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, status_overrides=DEAD, **cfg), out)
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()
