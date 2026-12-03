"""`kinship import gedcom` claims (R-22, ADR-066): the config's `evidence` becomes the
bundle's claims, citing persons, documents and online records by address."""

from __future__ import annotations

import pytest
from test_import_gedcom import DEAD, setup
from test_import_media import image, media_bundle

from kinship.build import build
from kinship.importer import ImportFailure, import_gedcom


def claims_bundle(tmp_path, evidence, **cfg):
    page = image(tmp_path, "page.png", (1, 2, 3))
    documents = [{"id": "A-1", "pages": [page], "persons": ["I1"], "public_ok": True}]
    return media_bundle(
        tmp_path, [], status_overrides=DEAD, documents=documents, evidence=evidence, **cfg
    )


def test_claim_records(tmp_path):
    bundle, summary = claims_bundle(
        tmp_path,
        [
            {
                "id": "@C-1@",
                "text": {"en": "Ivan was a miller."},
                "persons": ["I1", "I1", "I9"],
                "subject": ["I1"],
                "status": "corroborated",
                "confidence": "high",
                "documents": ["A-1", "A-9"],
                "independence_groups": [["A-1", "A-9", "A-1"], ["A-9"]],
                "research": "corrected",
                "source_type": "family",
                "date": ["1901", "MAR 1905"],
                "links": [
                    {"title": {"en": "Index card"}, "url": "https://example.org/1"},
                    {"url": "https://example.org/1"},
                    {"url": "http://example.org/2"},
                ],
                "found_on": "2026-11-02",
                "public_ok": True,
            }
        ],
    )
    (claim,) = bundle.claims
    assert claim == {
        "id": "C-1",
        "text": {"en": "Ivan was a miller."},
        "persons": ["I1"],
        "status": "corroborated",
        "documents": ["A-1"],
        "visibility": "family",  # cites an unknown person and document
        "confidence": "high",
        "independence_groups": [["A-1"]],
        "research": "corrected",
        "source_type": "family",
        "subject": ["I1"],
        "date": claim["date"],
        "links": [
            {"url": "https://example.org/1", "title": {"en": "Index card"}},
            {"url": "http://example.org/2"},
        ],
        "found_on": "2026-11-02",
    }
    assert claim["date"]["quality"] == "between"
    assert bundle.manifest["counts"]["claims"] == 1 and summary["claims"] == 1
    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    built = build(tmp_path / "bundle", tmp_path / "dist", site)
    assert built.public and built.family


def test_no_evidence_key_writes_no_claims_file(tmp_path):
    out = tmp_path / "bundle"
    import_gedcom(setup(tmp_path, status_overrides=DEAD), out)
    assert not (out / "evidence.json").exists()


@pytest.mark.parametrize(
    "evidence, message",
    [
        (
            [{"id": "C-1", "text": {"en": "x"}, "status": "hypothesis", "persons": ["I1"]}] * 2,
            "duplicate claim id",
        ),
        (
            [{"id": "C-1", "text": {"en": "x"}, "status": "hypothesis", "subject": ["I2"]}],
            "subject not among its persons",
        ),
        (
            [
                {
                    "id": "C-1",
                    "text": {"en": "x"},
                    "status": "hypothesis",
                    "links": [{"url": "https://example.org", "title": {"en": " "}}],
                }
            ],
            "blank link title",
        ),
    ],
)
def test_bad_claims_stop_the_import_and_write_nothing(tmp_path, evidence, message):
    out = tmp_path / "bundle"
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, evidence=evidence), out)
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()
