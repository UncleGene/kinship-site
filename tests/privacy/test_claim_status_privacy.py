"""Claims that say the tree is wrong never reach public output (ADR-019, ADR-068, R-17);
open claims and their arguments go where R-03 sends them."""

from __future__ import annotations

import re

import pytest

from kinship.leaks import LeakError
from kinship.public import make_public
from kinship.validate import load_bundle
from pages import built, page, public_files
from synthetic import write_bundle


def public_claim(status: str, text: str):
    """A public claim about the public I1 citing the public D1: R-03 alone would keep it."""

    def mutate(data, files):
        data["evidence.json"].append(
            {
                "id": "C9",
                "text": {"ru": f"{text} ru", "en": f"{text} en"},
                "persons": ["I1"],
                "status": status,
                "documents": ["D1"],
                "visibility": "public",
            }
        )
        data["manifest.json"]["counts"]["claims"] += 1

    return mutate


def test_claim_contradicting_the_tree_stays_in_the_family_area(tmp_path):
    site = built(tmp_path, public_claim("contradicted", "STATUSMARKER"))
    for f in public_files(site):
        assert "STATUSMARKER" not in f.read_text(encoding="utf-8", errors="replace"), f
    assert "STATUSMARKER ru" in page(site, "/family/person/I1/")


@pytest.mark.parametrize(
    "status", ["strongly-corroborated", "corroborated", "single-source", "hypothesis", "unresolved"]
)
def test_other_statuses_are_public(tmp_path, status):
    site = built(tmp_path, public_claim(status, "KEPTMARKER"))
    assert "KEPTMARKER ru" in page(site, "/person/I1/")
    assert "KEPTMARKER ru" in page(site, "/document/D1/")


def test_public_claim_text_naming_a_living_person_stops_the_build(tmp_path):
    out = tmp_path / "build"
    with pytest.raises(LeakError) as caught:
        built(tmp_path, public_claim("corroborated", "Мария Верескова"))
    assert "I4" in str(caught.value) and not out.exists()


def dated_claim(status: str, visibility: str):
    """A claim about the public I1 dated 1777, a year no fixture uses (ADR-060)."""

    def mutate(data, files):
        public_claim(status, "DATEDMARKER")(data, files)
        claim = data["evidence.json"][-1]
        claim.update(
            visibility=visibility, date={"text": "1777", "quality": "exact", "from": "1777"}
        )

    return mutate


@pytest.mark.parametrize(
    ("status", "visibility"),
    [("corroborated", "family"), ("contradicted", "public")],
)
def test_a_hidden_claims_date_stays_in_the_family_area(tmp_path, status, visibility):
    """ADR-060: a claim's date goes only where the claim goes."""
    site = built(tmp_path, dated_claim(status, visibility))
    for f in public_files(site):
        assert "1777" not in f.read_text(encoding="utf-8", errors="replace"), f
    assert '<span class="when">1777</span>' in page(site, "/family/person/I1/")


def test_a_public_claims_date_is_public(tmp_path):
    site = built(tmp_path, dated_claim("corroborated", "public"))
    assert '<span class="when">1777</span>' in page(site, "/person/I1/")


ARGUMENTS = {
    "for": {"ru": ["ЗА-МЕТКА"], "en": ["FOR-POINT"]},
    "against": {"ru": ["ПРОТИВ-МЕТКА"], "en": ["AGAINST-POINT"]},
}


def argued_claim(status: str, visibility: str):
    """An open claim about the public I1 with arguments for and against (ADR-068)."""

    def mutate(data, files):
        public_claim(status, "ARGUEDMARKER")(data, files)
        data["evidence.json"][-1].update(visibility=visibility, arguments=ARGUMENTS)

    return mutate


@pytest.mark.parametrize("status", ["hypothesis", "unresolved"])
def test_a_public_open_claim_keeps_its_arguments(tmp_path, status):
    public = make_public(load_bundle(write_bundle(tmp_path, argued_claim(status, "public"))))
    assert next(c for c in public.claims if c["id"] == "C9")["arguments"] == ARGUMENTS


def test_a_family_claims_arguments_stay_out_of_the_public_part(tmp_path):
    public = make_public(load_bundle(write_bundle(tmp_path, argued_claim("hypothesis", "family"))))
    assert "C9" not in {c["id"] for c in public.claims}
    site = built(tmp_path / "site", argued_claim("hypothesis", "family"))
    for f in public_files(site):
        text = f.read_text(encoding="utf-8", errors="replace")
        assert "FOR-POINT" not in text and "ЗА-МЕТКА" not in text, f


@pytest.mark.parametrize("status", ["hypothesis", "unresolved"])
def test_a_public_open_claim_marks_its_person_in_question_on_public_pages(tmp_path, status):
    """ADR-068 with ADR-059: an open claim on public pages marks its person as in the family
    area; one that contradicts the tree never does."""
    html = page(built(tmp_path, public_claim(status, "QMARK")), "/person/I1/")
    assert re.search(r'class="node[^"]*is-questioned[^"]*"[^>]*data-id="I1"', html)


def test_a_contradicting_claim_marks_no_one_on_public_pages(tmp_path):
    html = page(built(tmp_path, public_claim("contradicted", "QMARK")), "/person/I1/")
    assert not re.search(r'class="node[^"]*is-questioned[^"]*"[^>]*data-id="I1"', html)


def test_a_public_argument_naming_a_living_person_stops_the_build(tmp_path):
    """ADR-068: argument text is checked by the leak scanner like claim text."""

    def mutate(data, files):
        argued_claim("hypothesis", "public")(data, files)
        data["evidence.json"][-1]["arguments"] = {"for": {"ru": ["Мария Верескова"]}}

    with pytest.raises(LeakError) as caught:
        built(tmp_path, mutate)
    assert "I4" in str(caught.value)
