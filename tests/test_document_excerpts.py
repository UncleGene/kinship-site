"""Contract 1.8.0 (ADR-069): a crop of kind document is an excerpt of a document page; a
page with excerpts shows them instead of itself, each opening the full page."""

from __future__ import annotations

import pytest
from PIL import Image

from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import add_media, write_bundle


def _png(rgb: tuple[int, int, int]) -> bytes:
    import io

    buf = io.BytesIO()
    Image.new("RGB", (30, 12), rgb).save(buf, "PNG")
    return buf.getvalue()


def excerpts(*colours, doc: str = "D1", visibility: str = "public"):
    """Excerpts of the first page of `doc`, in this order."""

    def mutate(data, files):
        original = next(d for d in data["documents.json"] if d["id"] == doc)["media"][0]
        for rgb in colours:
            add_media(data, files, _png(rgb), "image/png", visibility, kind="document")
            data["media.json"][-1]["crop_of"] = original

    return mutate


def test_a_page_with_excerpts_shows_them_each_opening_the_full_page(tmp_path):
    site = built(tmp_path, excerpts((200, 10, 10), (10, 200, 10)))
    html = page(site, "/en/document/D1/")
    pages = html[html.index('class="pages"') : html.index("</div>", html.index('class="pages"'))]
    full = pages[pages.index("Full page") - 200 :].split('href="')[1].split('"')[0]
    assert pages.count("<figure>") == 2  # the two excerpts, not the whole page
    assert pages.count(f'<a href="{full}"><img') == 2
    assert "Full page: Page 1" in pages


def test_an_excerpts_alt_text_says_it_is_an_excerpt_of_its_page(tmp_path):
    two = built(tmp_path / "two", excerpts((200, 10, 10), (10, 200, 10)))
    assert 'alt="Excerpt 1 of page 1"' in page(two, "/en/document/D1/")
    assert 'alt="Excerpt 2 of page 1"' in page(two, "/en/document/D1/")
    assert 'alt="Фрагмент 2 страницы 1"' in page(two, "/document/D1/")
    one = built(tmp_path / "one", excerpts((200, 10, 10)))
    assert 'alt="Excerpt of page 1"' in page(one, "/en/document/D1/")
    assert 'alt="Фрагмент страницы 1"' in page(one, "/document/D1/")


def test_a_page_without_excerpts_shows_whole(tmp_path):
    html = page(built(tmp_path), "/en/document/D1/")
    assert "Full page" not in html


def test_an_excerpt_is_the_documents_thumbnail_and_no_photo(tmp_path):
    def mutate(data, files):
        excerpts((200, 10, 10))(data, files)

    bundle = load_bundle(write_bundle(tmp_path / "b", mutate))
    excerpt = bundle.media[-1]["sha256"]
    site = built(tmp_path, mutate)
    assert excerpt[:16] in page(site, "/en/documents/")  # the thumbnail is cut from it
    assert excerpt not in page(site, "/en/photos/")
    assert not (site / "en" / "photo" / excerpt).exists()


def loose_page(data, files):
    """D2's page leaves its document: a loose item, no page to excerpt."""
    excerpts((200, 10, 10), doc="D2", visibility="family")(data, files)
    data["documents.json"][1]["media"] = data["documents.json"][0]["media"]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda d, f: (excerpts((200, 10, 10))(d, f), d["media.json"][-1].update(kind="photo")),
            "differ in kind",
        ),
        (loose_page, "no document page"),
        (excerpts((200, 10, 10), doc="D2"), "non-public original"),
    ],
)
def test_a_malformed_excerpt_stops_validation(tmp_path, mutate, message):
    with pytest.raises(BundleError, match=message):
        load_bundle(write_bundle(tmp_path, mutate))


def test_the_printed_report_shows_a_cited_pages_first_excerpt(tmp_path):
    """ADR-069 with ADR-029: a new claim's evidence image is the page's first excerpt."""

    def mutate(data, files):
        excerpts((200, 10, 10))(data, files)

    bundle = load_bundle(write_bundle(tmp_path / "b", mutate))
    excerpt, whole = bundle.media[-1]["sha256"], bundle.documents[0]["media"][0]
    from kinship.family import report_scans

    assert excerpt in report_scans(bundle) and whole not in report_scans(bundle)
