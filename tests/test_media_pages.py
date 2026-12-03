"""Document and photo pages (R-14) in both parts and languages."""

from __future__ import annotations

import io

from pages import Page, all_pages, built, page
from synthetic import add_media, pdf_with_metadata, two_tone


def test_document_page_shows_its_record_and_pages(tmp_path):
    def mutate(data, files):
        doc = data["documents.json"][0]
        doc["transcription"] = {"ru": "Родился Пётр.", "en": "Pyotr was born."}
        doc["source_url"] = "https://archive.example.org/f1/op1/d1"

    site = built(tmp_path, mutate)
    html = page(site, "/en/document/D1/")
    parsed = Page(html)
    assert "Birth record: Pyotr Vereskov" in html  # type and main person (ADR-052)
    assert "Synthetic archive, f. 1, op. 1, d. 1, l. 1" in html
    assert "Pyotr was born." in html
    assert "1850" in html
    assert "/en/person/I1/" in parsed.hrefs()
    assert "https://archive.example.org/f1/op1/d1" in parsed.hrefs()
    images = [(h, a) for h, a in parsed.links if a.get("alt") == "Page 1"]
    assert images and images[0][0].startswith("/media/")


def test_pdf_page_is_linked_not_embedded(tmp_path):
    def mutate(data, files):
        sha = add_media(data, files, pdf_with_metadata(), "application/pdf", kind="document")
        data["documents.json"][0]["media"].append(sha)

    hrefs = Page(page(built(tmp_path, mutate), "/en/document/D1/")).hrefs()
    assert any(h.startswith("/media/") and h.endswith(".pdf") for h in hrefs)


def test_person_page_links_their_documents_and_photos(tmp_path):
    site = built(tmp_path)
    hrefs = Page(page(site, "/en/person/I1/")).hrefs()
    assert "/en/document/D1/" in hrefs
    assert any(h.startswith("/en/photo/") for h in hrefs)  # the portrait depicting I1


def test_photo_page_shows_image_caption_and_depicted_in_the_family_area(tmp_path):
    site = built(tmp_path)
    pages = {u: h for u, h in all_pages(site, family=True).items() if "/family/en/photo/" in u}
    family_photo = next(h for h in pages.values() if "Ivan and little Masha" in h)
    hrefs = Page(family_photo).hrefs()
    assert "Family photo" in family_photo
    assert {"/family/en/person/I3/", "/family/en/person/I4/"} <= set(hrefs)
    assert any(h.startswith("/media/") for h in hrefs)  # public file, linked from the family


def test_index_pages_list_documents_and_photos_in_each_language(tmp_path):
    site = built(tmp_path)
    assert "/en/document/D1/" in Page(page(site, "/en/documents/")).hrefs()
    assert "/document/D1/" in Page(page(site, "/documents/")).hrefs()
    assert len([h for h in Page(page(site, "/photos/")).hrefs() if "/photo/" in h]) == 2
    family_docs = Page(page(site, "/family/en/documents/")).hrefs()
    assert {"/family/en/document/D1/", "/family/en/document/D2/"} <= set(family_docs)


def test_titles_are_escaped_in_alt_title_and_body(tmp_path):
    def mutate(data, files):
        portrait = data["media.json"][1]
        portrait["title"] = {"ru": 'Пётр "<b>&', "en": 'Pyotr "<b>&'}

    site = built(tmp_path, mutate)
    html = next(
        h for u, h in all_pages(site).items() if u.startswith("/en/photo/") and "Pyotr" in h
    )
    assert "<b>" not in html
    assert 'alt="Pyotr &#34;&lt;b&gt;&amp;"' in html
    assert "<title>Pyotr &#34;&lt;b&gt;&amp; ·" in html


def test_public_photo_with_a_living_person_keeps_its_file_and_date(tmp_path):
    def mutate(data, files):
        data["media.json"][0]["date"] = {"text": "1975", "quality": "exact", "from": "1975"}

    site = built(tmp_path, mutate)
    html = next(h for u, h in all_pages(site).items() if u.startswith("/en/photo/") and "1975" in h)
    assert "Ivan and little Masha" not in html and "Family photo" not in html
    assert any(h.startswith("/media/") for h in Page(html).hrefs())
    assert "/en/person/I3/" in Page(html).hrefs()


def test_an_uncategorised_item_is_published_nowhere(tmp_path):
    """ADR-030: an item typed as a document page but in no document record has an
    unreliable type, so it gets no page, no file and no search entry in either part."""
    added = []

    def loose(data, files):
        buf = io.BytesIO()
        two_tone((44, 22)).save(buf, "PNG")
        added.append(add_media(data, files, buf.getvalue(), "image/png", "public", "document"))
        data["media.json"][-1]["depicted"] = [{"person_id": "I1", "visibility": "public"}]

    def media_files(site):
        return sorted(p.relative_to(site).as_posix() for p in site.rglob("media/*"))

    baseline = built(tmp_path / "a")
    site = built(tmp_path / "b", loose)
    assert media_files(site) == media_files(baseline)  # no file for it
    for path in site.rglob("*"):
        if path.suffix in (".html", ".json"):
            assert added[0] not in path.read_text(encoding="utf-8"), path


def test_the_landing_shows_one_photo_per_set_of_depicted_people(tmp_path):
    added = []

    def copies(data, files):
        for size in ((40, 20), (30, 15)):  # the same people twice, as a copy or a crop would
            buf = io.BytesIO()
            two_tone(size).save(buf, "PNG")
            added.append(add_media(data, files, buf.getvalue(), "image/png", "public", "photo"))
            data["media.json"][-1]["depicted"] = [  # a set no fixture photo has
                {"person_id": "I1", "visibility": "public"},
                {"person_id": "I3", "visibility": "public"},
            ]

    site = built(tmp_path, copies)
    home = page(site, "/en/")
    strip = home[home.index('<ul class="cards">') :]
    strip = strip[: strip.index("</ul>")]
    photos = page(site, "/en/photos/")
    assert all(f"/en/photo/{sha}/" in photos for sha in added)  # the index keeps both
    assert sum(f"/en/photo/{sha}/" in strip for sha in added) == 1
