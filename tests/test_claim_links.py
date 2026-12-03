"""Contract 1.7.0 (ADR-065): a claim may cite online records by address (`links`) instead
of documents held in the bundle; the site shows them with the claim."""

from __future__ import annotations

import pytest

from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import write_bundle

CARD = "https://records.example.org/card/12345"


def linked(*links: dict, documents: tuple[str, ...] = ()):
    def mutate(data, files):
        data["evidence.json"].append(
            {
                "id": "C3",
                "text": {"ru": "Пётр служил в армии.", "en": "Pyotr served in the army."},
                "persons": ["I1"],
                "status": "single-source",
                "documents": list(documents),
                "links": list(links),
                "visibility": "public",
            }
        )
        data["manifest.json"]["counts"]["claims"] += 1

    return mutate


def claims_of(html: str) -> str:
    return html[html.index('id="overview"') :]


def test_a_claim_citing_only_a_link_is_public_with_its_link(tmp_path):
    site = built(tmp_path, linked({"url": CARD, "title": {"ru": "Карточка", "en": "Index card"}}))
    for url, label, title in (
        ("/en/person/I1/", "Online", "Index card"),
        ("/person/I1/", "В сети", "Карточка"),
    ):
        claims = claims_of(page(site, url))
        assert "Pyotr served in the army." in claims or "Пётр служил в армии." in claims
        assert f'{label}: <a href="{CARD}" rel="noopener noreferrer nofollow">' in claims
        assert f">{title}</a>" in claims


def test_a_link_without_a_title_reads_as_its_host(tmp_path):
    site = built(tmp_path, linked({"url": CARD}))
    assert f'<a href="{CARD}" rel="noopener noreferrer nofollow">records.example.org</a>' in (
        claims_of(page(site, "/en/person/I1/"))
    )


def test_links_follow_the_documents_of_a_claim(tmp_path):
    site = built(tmp_path, linked({"url": CARD}, documents=("D1",)))
    claims = claims_of(page(site, "/en/person/I1/"))
    assert claims.index('href="/en/document/D1/"') < claims.index(f'href="{CARD}"')


@pytest.mark.parametrize(
    "link",
    [
        {"url": "ftp://records.example.org/x"},
        {"url": "records.example.org"},
        {"title": {"en": "x"}},
    ],
)
def test_a_malformed_link_stops_validation(tmp_path, link):
    with pytest.raises(BundleError):
        load_bundle(write_bundle(tmp_path, linked(link)))


def test_an_empty_link_list_stops_validation(tmp_path):
    with pytest.raises(BundleError):
        load_bundle(write_bundle(tmp_path, linked()))
