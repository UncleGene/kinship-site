"""The importer's claim visibility fails closed (R-22, ADR-066): a claim is public only
when allowed, citing at least one person or document, and every person and document it
cites is in the bundle and public."""

from __future__ import annotations

from test_import_claims import claims_bundle
from test_import_gedcom import DEAD
from test_import_media import image, media_bundle


def claim(cid, **fields):
    return {"id": cid, "text": {"en": "x"}, "status": "corroborated", **fields}


def test_claim_visibility(tmp_path):
    bundle, _ = claims_bundle(
        tmp_path,
        [
            claim("ok-person", persons=["I1"], public_ok=True),
            claim("ok-document", documents=["A-1"], public_ok=True),
            claim("ok-links-only", links=[{"url": "https://example.org"}], public_ok=True),
            claim("no-flag", persons=["I1"]),
            claim("living", persons=["I1", "I3"], public_ok=True),
            claim("unknown-person", persons=["I1", "I9"], public_ok=True),
            claim("unknown-document", documents=["A-1", "A-9"], public_ok=True),
        ],
    )
    vis = {c["id"]: c["visibility"] for c in bundle.claims}
    assert vis == {
        "ok-person": "public",
        "ok-document": "public",
        "ok-links-only": "family",  # cites no person and no document
        "no-flag": "family",
        "living": "family",
        "unknown-person": "family",
        "unknown-document": "family",
    }


def test_a_claim_citing_a_family_document_is_family(tmp_path):
    page = image(tmp_path, "p2.png", (9, 9, 9))
    bundle, _ = media_bundle(
        tmp_path,
        [],
        status_overrides=DEAD,
        documents=[{"id": "A-2", "pages": [page], "persons": ["I3"]}],
        evidence=[claim("c", persons=["I1"], documents=["A-2"], public_ok=True)],
    )
    assert bundle.claims[0]["visibility"] == "family"
