"""Contract 1.14.0 (ADR-072): a document not shown to be about the family is marked as a
rejected match, as unproven or as background on its page and wherever the site lists, finds or
cites it."""

from __future__ import annotations

import json
from html import unescape
from importlib import resources

import pytest
from test_import_gedcom import DEAD
from test_import_media import image, media_bundle

from kinship.fmt import catalogue
from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import write_bundle

REJECTED = '<span class="tag tag-uncertain">rejected match</span>'


def add_unrelated(data, files=None, relevance="rejected", visibility="family"):
    """D8, a record of a namesake that names nobody in the bundle, cited by a new claim and
    a finding (invented)."""
    source = data["documents.json"][0]
    data["documents.json"].append(
        {
            "id": "D8",
            "title": {"ru": "Список жителей Камышина", "en": "Kamyshino residents list"},
            "media": source["media"],
            "persons": [],
            "relevance": relevance,
            "visibility": visibility,
        }
    )
    data["evidence.json"].append(
        {
            "id": "C-D8",
            "text": {"ru": "Однофамилец, не родственник.", "en": "A namesake, no relative."},
            "status": "hypothesis",
            "research": "new",
            "persons": ["I1"],
            "documents": ["D8"],
            "visibility": "family",
        }
    )
    data["narratives.json"].append(
        {
            "id": "N-D8",
            "kind": "finding",
            "title": {"ru": "Однофамилец", "en": "A namesake"},
            "text": {"ru": "Список проверен.", "en": "The list was examined."},
            "persons": ["I1"],
            "documents": ["D8"],
            "visibility": "family",
        }
    )
    counts = data["manifest.json"]["counts"]
    for key, file in (
        ("documents", "documents.json"),
        ("claims", "evidence.json"),
        ("narratives", "narratives.json"),
    ):
        counts[key] = len(data[file])


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_every_value_has_a_label_and_a_sentence(lang):
    text = resources.files("kinship").joinpath("schema/bundle-v1.schema.json").read_text("utf-8")
    fields = json.loads(text)["$defs"]["documents"]["items"]["properties"]
    values = set(fields["relevance"]["enum"])
    assert set(catalogue(lang)["relevance"]) == values
    assert set(catalogue(lang)["relevance_notice"]) == values


@pytest.mark.parametrize("value", ["rejected", "unproven", "background"])
def test_document_page_states_it_under_the_title(tmp_path, value):
    site = built(tmp_path, lambda data, files: add_unrelated(data, relevance=value))
    for url, lang in (("/family/en/document/D8/", "en"), ("/family/document/D8/", "ru")):
        html = unescape(page(site, url))
        after = html[html.index("</h1>") :]
        notice = after[: after.index("</div>")]
        assert 'role="note"' in notice
        assert catalogue(lang)["relevance"][value] in notice
        assert catalogue(lang)["relevance_notice"][value] in notice
    assert "uncertain-notice" not in page(site, "/family/en/document/D1/")


def test_lists_and_citations_carry_the_label(tmp_path):
    site = built(tmp_path, add_unrelated)
    html = page(site, "/family/en/documents/")
    link = html.index('href="/family/en/document/D8/"')
    assert REJECTED in html[link : html.index("</li>", link)]
    assert html.count(REJECTED) == 1  # and only that document
    html = page(site, "/family/en/person/I1/")
    links = html.split('<a href="/family/en/document/D8/">')[1:]
    assert links  # the claim's citation
    for rest in links:
        assert rest.split("</a>", 1)[1].lstrip().startswith(REJECTED)
    html = page(site, "/family/en/findings/")
    rest = html.split('<a href="/family/en/document/D8/">', 1)[1]
    assert rest.split("</a>", 1)[1].lstrip().startswith(REJECTED)


def test_the_home_page_labels_a_marked_photograph(tmp_path):
    def mutate(data, files):
        add_unrelated(data)
        data["documents.json"][-1]["type"] = "photo"

    html = page(built(tmp_path, mutate), "/family/en/")
    link = html.index('href="/family/en/document/D8/"')
    assert REJECTED in html[link : html.index("</li>", link)]


def test_the_printed_report_labels_a_cited_document(tmp_path):
    def mutate(data, files):
        add_unrelated(data)
        data["evidence.json"][-1]["status"] = "corroborated"

    site = built(tmp_path, mutate)
    reports = [p.read_text("utf-8") for p in (site / "family/en").rglob("*.html")]
    captions = [h for h in reports if "<figcaption" in h and "Kamyshino residents list" in h]
    assert captions
    for html in captions:
        start = html.index("Kamyshino residents list", html.index("<figcaption"))
        assert html[start:].split("Kamyshino residents list", 1)[1].lstrip().startswith(REJECTED)


def test_search_results_carry_the_label(tmp_path):
    site = built(tmp_path, add_unrelated)
    entries = json.loads((site / "family/en/search/index.json").read_text(encoding="utf-8"))
    by_url = {e["u"]: e for e in entries}
    assert by_url["/family/en/document/D8/"]["q"] == "rejected match"
    assert "q" not in by_url["/family/en/document/D1/"]


def test_a_marked_document_links_no_person(tmp_path):
    def mutate(data, files):
        data["documents.json"][0]["relevance"] = "background"  # D1 names I1

    with pytest.raises(BundleError) as caught:
        load_bundle(write_bundle(tmp_path, mutate))
    assert "relevance background is allowed only on a document with no persons" in str(caught.value)


def test_importer_passes_the_mark(tmp_path):
    scan = image(tmp_path, "scan.png", (1, 2, 3))
    bundle, _ = media_bundle(
        tmp_path,
        [],
        status_overrides=DEAD,
        documents=[{"id": "A-1", "pages": [scan], "relevance": "rejected", "public_ok": True}],
    )
    doc = bundle.documents[0]
    assert (doc["relevance"], doc["visibility"]) == ("rejected", "family")
