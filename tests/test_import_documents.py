"""`kinship import gedcom` documents (R-22, ADR-066): multi-page records from the config,
their pages stored as scanned-page media unless the media list already has them."""

from __future__ import annotations

import pytest
from test_import_gedcom import DEAD, setup
from test_import_media import image, media_bundle, sha

from kinship.build import build
from kinship.importer import ImportFailure, import_gedcom


def test_documents_records_and_pages(tmp_path):
    p1, p2 = image(tmp_path, "p1.png", (1, 1, 1)), image(tmp_path, "p2.jpg", (2, 2, 2))
    photo = image(tmp_path, "photo.png", (3, 3, 3))
    bundle, summary = media_bundle(
        tmp_path,
        [{"path": photo, "persons": ["I1"]}],
        status_overrides=DEAD,
        documents=[
            {
                "id": "@A-1@",
                "pages": [p1, p2, p1],
                "persons": ["I1", "I2", "I9"],
                "principals": ["I2", "I3", "I2"],
                "title": {"en": "Record"},
                "transcription": {"ru": "Текст"},
                "archive_ref": "F. 1, op. 2",
                "source_url": "https://example.org/a1",
                "date": "12 DEC 1910",
                "place": {"en": "Testovsk"},
                "research": "new",
                "type": "marriage_record",
                "found_on": "2026-11-01",
            },
            {"id": "A-2", "pages": [photo], "persons": ["I1"], "date": {"text": "winter 1911"}},
        ],
    )
    docs = {d["id"]: d for d in bundle.documents}
    a1 = docs["A-1"]
    assert a1["media"] == [sha(p1), sha(p2)]
    assert a1["persons"] == ["I1", "I2"] and a1["principals"] == ["I2"]
    assert a1["visibility"] == "family"  # names someone not in the bundle
    assert a1["place"] == {"text": {"en": "Testovsk"}}
    assert a1["type"] == "marriage_record" and a1["research"] == "new"
    assert a1["found_on"] == "2026-11-01" and a1["date"]["quality"] == "exact"
    assert docs["A-2"]["date"] == {"text": "winter 1911"}
    assert docs["A-2"]["media"] == [sha(photo)]
    pages = {m["sha256"]: m for m in bundle.media}
    assert pages[sha(photo)]["kind"] == "photo"  # a listed item keeps its record
    assert pages[sha(p2)] == {
        "sha256": sha(p2),
        "kind": "document",
        "mime": "image/jpeg",
        "visibility": "family",
    }
    assert bundle.manifest["counts"]["documents"] == 2
    assert summary["documents_unknown_persons"] == ["I9"]
    assert (tmp_path / "bundle" / "files" / sha(p2)).exists()
    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    built = build(tmp_path / "bundle", tmp_path / "dist", site)
    assert built.public and built.family


@pytest.mark.parametrize(
    "page, message",
    [("absent.png", "page cannot be read"), ("a.txt", "media types the site rejects")],
)
def test_bad_pages_stop_the_import_and_write_nothing(tmp_path, page, message):
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    docs = [{"id": "A-1", "pages": [str(tmp_path / page)]}]
    out = tmp_path / "bundle"
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, documents=docs), out)
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()


@pytest.mark.parametrize(("public_ok", "expected"), [(True, "public"), (False, "family")])
def test_an_excerpt_of_a_page_goes_where_its_page_goes(tmp_path, public_ok, expected):
    """ADR-069: an excerpt (a document crop) of a page listed only in `documents` takes the
    page's visibility, never more; it is not one of the document's pages."""
    page, cut = image(tmp_path, "order.png", (4, 4, 4)), image(tmp_path, "item.png", (5, 5, 5))
    bundle, _ = media_bundle(
        tmp_path,
        [{"path": cut, "kind": "document", "crop_of": page}],
        status_overrides=DEAD,
        documents=[{"id": "A-1", "pages": [page], "persons": ["I1"], "public_ok": public_ok}],
    )
    media = {m["sha256"]: m for m in bundle.media}
    assert media[sha(cut)]["crop_of"] == sha(page)
    assert media[sha(cut)]["visibility"] == media[sha(page)]["visibility"] == expected
    assert bundle.documents[0]["media"] == [sha(page)]


def test_an_excerpt_of_a_file_in_no_document_stops_the_import(tmp_path):
    cut = image(tmp_path, "item.png", (5, 5, 5))
    with pytest.raises(ImportFailure, match="original not in the media list"):
        media_bundle(
            tmp_path,
            [{"path": cut, "kind": "document", "crop_of": str(tmp_path / "elsewhere.png")}],
            status_overrides=DEAD,
        )
