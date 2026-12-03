"""Contract 1.6.0 (ADR-064): documents typed `photo` or `headstone` are listed with the
photos, headstones in a group of their own; their pages and citations stay documents'."""

from __future__ import annotations

import json

from pages import built, page


def typed(d1: str | None = None, d2: str | None = None):
    def mutate(data, files):
        for doc, kind in zip(data["documents.json"], (d1, d2), strict=True):
            if kind:
                doc["type"] = kind

    return mutate


def section(html: str, start: str, end: str) -> str:
    html = html[html.index(start) :]
    return html[: html.index(end)] if end in html else html


def test_a_photo_typed_document_is_listed_with_the_photos(tmp_path):
    site = built(tmp_path, typed(d1="photo"))
    photos = page(site, "/en/photos/")
    assert "/en/document/D1/" in photos
    assert "<h1>Photo: Pyotr Vereskov</h1>" in page(site, "/en/document/D1/")
    person = page(site, "/en/person/I1/")
    assert "/en/document/D1/" in section(person, 'id="photos"', "</main>")
    assert 'id="documents"' not in person  # D1 was his only record
    # no records left in the public part: no documents index or menu link
    assert not (site / "en" / "documents").exists()
    assert 'href="/en/documents/"' not in person and 'href="/en/photos/"' in person


def test_a_photo_typed_document_keeps_its_page_and_citations(tmp_path):
    site = built(tmp_path, typed(d1="photo"))
    doc = page(site, "/en/document/D1/")
    crumbs = section(doc, 'class="crumbs"', "</nav>")
    assert 'href="/en/photos/"' in crumbs and "/documents/" not in crumbs  # its way up
    person = page(site, "/en/person/I1/")
    assert "/en/document/D1/" in section(person, 'id="overview"', "</main>")  # C1 cites D1


def test_headstones_form_their_own_group_after_the_photos(tmp_path):
    site = built(tmp_path, typed(d2="headstone"))
    photos = page(site, "/family/en/photos/")
    group = section(photos, '<h2 id="headstones">Headstones</h2>', "</main>")
    assert "/family/en/document/D2/" in group
    assert "/family/en/photo/" in photos[: photos.index('id="headstones"')]  # photos first
    assert "/family/en/document/D2/" not in page(site, "/family/en/documents/")
    person = page(site, "/family/en/person/I4/")
    own = section(person, 'id="photos"', "</main>")
    assert '<h3 id="headstones">Headstones</h3>' in own and "/family/en/document/D2/" in own
    assert '<a href="#photos">Photos (2)</a>' in person  # a photo of her and the headstone


def test_search_groups_photo_typed_documents_with_the_photos(tmp_path):
    site = built(tmp_path, typed(d1="photo", d2="headstone"))
    for index in ("en/search/index.json", "family/en/search/index.json"):
        entries = json.loads((site / index).read_text(encoding="utf-8"))
        kinds = {e["u"].split("/")[-2]: e["c"] for e in entries if "/document/" in e["u"]}
        assert set(kinds.values()) == {"f"}, index


def test_photos_index_without_headstones_has_no_group(tmp_path):
    photos = page(built(tmp_path, typed(d1="photo")), "/en/photos/")
    assert 'id="headstones"' not in photos


def test_the_home_page_counts_photo_typed_documents_as_photos(tmp_path):
    site = built(tmp_path, typed(d1="photo"))
    plain = page(built(tmp_path / "plain"), "/en/")
    home = page(site, "/en/")
    before = int(plain.split('href="/en/photos/">')[1].split("(")[1].split(")")[0])
    assert f'href="/en/photos/">All photographs ({before + 1})' in home
    assert 'href="/en/documents/"' not in home  # D1 was the only public record
