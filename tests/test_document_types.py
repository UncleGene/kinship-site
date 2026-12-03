"""Contract 1.4.0 (ADR-052): a document's type and main persons."""

from __future__ import annotations

import json
import re
from importlib import resources

import pytest

from kinship.fmt import catalogue
from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import add_roots, write_bundle


def schema_types() -> list[str]:
    text = resources.files("kinship").joinpath("schema/bundle-v1.schema.json").read_text("utf-8")
    return json.loads(text)["$defs"]["documents"]["items"]["properties"]["type"]["enum"]


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_every_document_type_has_a_label(lang):
    assert set(catalogue(lang)["document_type"]) == set(schema_types())


def test_a_principal_must_be_among_the_documents_persons(tmp_path):
    def mutate(data, files):
        data["documents.json"][0]["principals"] = ["I6"]  # D1 names I1 only

    with pytest.raises(BundleError) as caught:
        load_bundle(write_bundle(tmp_path, mutate))
    assert "principal I6 is not among the document's persons" in str(caught.value)


def test_a_document_is_titled_by_its_type_and_main_persons_in_each_language(tmp_path):
    def mutate(data, files):
        d1 = data["documents.json"][0]
        d1.update(type="marriage_record", persons=["I1", "I2"], principals=["I1", "I2"])

    site = built(tmp_path, mutate)
    assert "<h1>Запись о браке: Пётр Вересков и " in page(site, "/document/D1/")
    assert "<h1>Marriage record: Pyotr Vereskov and " in page(site, "/en/document/D1/")


def test_without_main_persons_the_exporters_title_stays(tmp_path):
    def mutate(data, files):
        data["documents.json"][0].pop("principals")

    assert "<h1>Parish register entry" in page(built(tmp_path, mutate), "/en/document/D1/")


def test_a_persons_own_records_come_first_on_their_page(tmp_path):
    def mutate(data, files):
        d1 = data["documents.json"][0]
        other = {k: v for k, v in d1.items() if k not in ("type", "principals")}
        # sorts before D1's title and only mentions I1; D1 has I1 as its main person
        other.update(id="D3", title={"ru": "Акт", "en": "Act"}, persons=["I1", "I2"])
        other["principals"] = ["I2"]
        data["documents.json"].insert(0, other)  # listed first in the bundle
        data["manifest.json"]["counts"]["documents"] += 1

    html = page(built(tmp_path, mutate), "/en/person/I1/")
    docs = html[html.index('id="documents"') :]
    assert docs.index("/en/document/D1/") < docs.index("/en/document/D3/")


def test_by_branch_a_document_is_placed_by_its_main_persons(tmp_path):
    def mutate(data, files):
        add_roots(data)
        d1 = data["documents.json"][0]
        d1["persons"] = ["I1", "I6"]  # I6 is of the other branch, but only mentioned

    html = page(built(tmp_path, mutate), "/family/documents/branches/")
    first, second = html.index('id="b-1"'), html.index('id="b-2"')
    assert "/family/document/D1/" in html[first:second]
    assert "/family/document/D1/" not in html[second:]


def test_three_main_persons_are_joined_with_commas_and_and(tmp_path):
    def mutate(data, files):
        d1 = data["documents.json"][0]
        d1.update(type="census", persons=["I1", "I2", "I3"], principals=["I1", "I2", "I3"])

    html = page(built(tmp_path, mutate), "/en/document/D1/")
    assert re.search(r"<h1>Census: Pyotr Vereskov, [^<,]+ and [^<,]+</h1>", html)
