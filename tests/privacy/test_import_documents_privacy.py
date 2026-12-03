"""The importer's document visibility fails closed (R-22, ADR-066): a document is public
only when allowed, naming at least one person, and every person it names is in the bundle
and public; a page is public only when every document using it is; a public document whose
page is not public closes."""

from __future__ import annotations

from test_import_gedcom import DEAD
from test_import_media import image, media_bundle, sha


def docs_bundle(tmp_path, documents, media=()):
    return media_bundle(tmp_path, list(media), status_overrides=DEAD, documents=documents)[0]


def vis(bundle):
    return {d["id"]: d["visibility"] for d in bundle.documents}


def test_a_document_needs_public_ok_persons_and_all_of_them_public(tmp_path):
    pages = [image(tmp_path, f"{n}.png", (n, n, n)) for n in range(1, 6)]
    bundle = docs_bundle(
        tmp_path,
        [
            {"id": "ok", "pages": [pages[0]], "persons": ["I1"], "public_ok": True},
            {"id": "no-flag", "pages": [pages[1]], "persons": ["I1"]},
            {"id": "no-persons", "pages": [pages[2]], "public_ok": True},
            {"id": "living", "pages": [pages[3]], "persons": ["I1", "I3"], "public_ok": True},
            {"id": "unknown", "pages": [pages[4]], "persons": ["I1", "I9"], "public_ok": True},
        ],
    )
    assert vis(bundle) == {
        "ok": "public",
        "no-flag": "family",
        "no-persons": "family",
        "living": "family",
        "unknown": "family",
    }
    page_vis = {m["sha256"]: m["visibility"] for m in bundle.media}
    assert page_vis[sha(pages[0])] == "public"
    assert {page_vis[sha(p)] for p in pages[1:]} == {"family"}


def test_a_page_shared_with_a_family_document_closes_the_public_one(tmp_path):
    shared = image(tmp_path, "s.png", (1, 2, 3))
    bundle = docs_bundle(
        tmp_path,
        [
            {"id": "pub", "pages": [shared], "persons": ["I1"], "public_ok": True},
            {"id": "fam", "pages": [shared], "persons": ["I3"]},
        ],
    )
    assert vis(bundle) == {"pub": "family", "fam": "family"}
    assert bundle.media[0]["visibility"] == "family"


def test_a_public_document_on_a_family_media_page_closes(tmp_path):
    page = image(tmp_path, "p.png", (1, 2, 3))
    bundle = docs_bundle(
        tmp_path,
        [{"id": "pub", "pages": [page], "persons": ["I1"], "public_ok": True}],
        media=[{"path": page, "kind": "document", "persons": ["I3"]}],
    )
    assert vis(bundle) == {"pub": "family"}
