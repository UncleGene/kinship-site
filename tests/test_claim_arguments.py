"""Contract 1.8.0 (ADR-068): an open claim may carry arguments for and against, lists of
plain-text points per language; the importer passes them through (config 1.1.0)."""

from __future__ import annotations

import pytest
from test_import_claims import claims_bundle

from kinship.importer import ImportFailure
from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import write_bundle

ARGUMENTS = {"for": {"ru": ["Довод"], "en": ["A point"]}, "against": {"en": ["Another"]}}


def argued(status: str, arguments: object):
    def mutate(data, files):
        data["evidence.json"].append(
            {
                "id": "C3",
                "text": {"ru": "Пётр служил в армии.", "en": "Pyotr served in the army."},
                "persons": ["I1"],
                "status": status,
                "documents": [],
                "arguments": arguments,
                "visibility": "family",
            }
        )
        data["manifest.json"]["counts"]["claims"] += 1

    return mutate


@pytest.mark.parametrize("status", ["hypothesis", "unresolved"])
def test_an_open_claim_may_carry_arguments(tmp_path, status):
    bundle = load_bundle(write_bundle(tmp_path, argued(status, ARGUMENTS)))
    assert next(c for c in bundle.claims if c["id"] == "C3")["arguments"] == ARGUMENTS


@pytest.mark.parametrize(
    "status", ["strongly-corroborated", "corroborated", "single-source", "contradicted"]
)
def test_arguments_on_a_settled_claim_stop_validation(tmp_path, status):
    with pytest.raises(BundleError):
        load_bundle(write_bundle(tmp_path, argued(status, ARGUMENTS)))


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"for": {}},
        {"for": {"en": []}},
        {"for": {"en": [""]}},
        {"for": {"en": "one text"}},
        {"for": {"english": ["x"]}},
        {"neutral": {"en": ["x"]}},
    ],
)
def test_malformed_arguments_stop_validation(tmp_path, arguments):
    with pytest.raises(BundleError):
        load_bundle(write_bundle(tmp_path, argued("hypothesis", arguments)))


def claim(status: str) -> dict:
    return {
        "id": "C-1",
        "text": {"en": "Ivan was a miller."},
        "persons": ["I1"],
        "status": status,
        "public_ok": True,
        "arguments": ARGUMENTS,
    }


def test_the_importer_passes_arguments_through(tmp_path):
    bundle, _ = claims_bundle(tmp_path, [claim("hypothesis")])
    assert bundle.claims[0]["arguments"] == ARGUMENTS
    assert bundle.claims[0]["visibility"] == "public"


def test_the_importer_stops_on_arguments_of_a_settled_claim(tmp_path):
    with pytest.raises(ImportFailure):
        claims_bundle(tmp_path, [claim("corroborated")])


def test_arguments_show_stacked_under_the_claim_in_each_language(tmp_path):
    """Display "For", then "Against", under the claim."""
    sides = {"for": {"ru": ["Довод один", "Довод два"], "en": ["First point", "Second"]},
             "against": {"ru": ["Возражение"]}}  # fmt: skip

    def public(data, files):
        argued("unresolved", sides)(data, files)
        data["evidence.json"][-1]["visibility"] = "public"

    site = built(tmp_path, public)
    ru = page(site, "/person/I1/")
    assert (
        '<div class="arguments"><div class="side"><strong>За</strong><ul><li>Довод один</li>'
        '<li>Довод два</li></ul></div><div class="side"><strong>Против</strong><ul>'
        "<li>Возражение</li></ul></div></div>"
    ) in ru
    en = page(site, "/en/person/I1/")
    assert "<strong>For</strong><ul><li>First point</li><li>Second</li></ul>" in en
    # a side written only in Russian keeps its language on the English page
    assert '<strong>Against</strong><ul lang="ru"><li>Возражение</li></ul>' in en


def test_arguments_follow_the_claim_to_its_document_page_and_the_printed_report(tmp_path):
    def public(data, files):
        argued("hypothesis", ARGUMENTS)(data, files)
        data["evidence.json"][-1].update(visibility="public", documents=["D1"])

    site = built(tmp_path, public)
    for url in ("/en/document/D1/", "/family/en/person/I1/report/", "/family/en/person/I1/"):
        assert "<strong>For</strong><ul><li>A point</li></ul>" in page(site, url), url
