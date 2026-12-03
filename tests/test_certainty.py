"""Uncertain persons (contract 1.10.0, ADR-070): a research lead, a possible relative or a
person of unclear kinship is marked as such on their page, beside every link to them and in
search results; the mark is allowed only on a person in no family."""

from __future__ import annotations

import json

from test_import_gedcom import DEAD, imported, people

from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import write_bundle

NOTE = {"ru": "Тот же уезд, родство не найдено.", "en": "Same district, no kinship found."}


def add_uncertain(data, files=None):
    """P8, a deceased candidate in no family (invented)."""
    data["persons.json"].append(
        {
            "id": "P8",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Ефим", "surname": "Луговой"},
                {"lang": "en", "type": "birth", "given": "Efim", "surname": "Lugovoy"},
            ],
            "sex": "male",
            "research": "new",
            "certainty": "candidate",
            "certainty_note": NOTE,
            "visibility": "public",
        }
    )
    data["manifest.json"]["counts"]["persons"] += 1


def test_person_page_states_the_uncertainty_and_its_reason(tmp_path):
    site = built(tmp_path, add_uncertain)
    for url, label, reason in (
        ("/family/en/person/P8/", "possible relative", NOTE["en"]),
        ("/family/person/P8/", "возможный родственник", NOTE["ru"]),
    ):
        html = page(site, url)
        notice = html[html.index('class="uncertain-notice"') :]
        notice = notice[: notice.index("</div>")]
        assert label in notice and ("not proven" in notice or "не доказано" in notice)
        assert reason in notice
    assert "uncertain-notice" not in page(site, "/family/en/person/I1/")


def test_links_to_an_uncertain_person_carry_the_tag(tmp_path):
    html = page(built(tmp_path, add_uncertain), "/family/en/surnames/")
    link = html.index('href="/family/en/person/P8/"')
    after = html[link : link + 300]
    assert '<span class="tag tag-uncertain">possible relative</span>' in after
    # and only theirs: a person of the tree has no such tag
    assert html.count("tag-uncertain") == 1


def test_search_results_tag_an_uncertain_person(tmp_path):
    site = built(tmp_path, add_uncertain)
    entries = json.loads((site / "family/en/search/index.json").read_text(encoding="utf-8"))
    by_url = {e["u"]: e for e in entries}
    assert by_url["/family/en/person/P8/"]["q"] == "possible relative"
    assert "q" not in by_url["/family/en/person/I1/"]


def test_the_mark_is_allowed_only_on_a_person_in_no_family(tmp_path):
    def mark_i1(data, files):
        next(p for p in data["persons.json"] if p["id"] == "I1")["certainty"] = "lead"

    try:
        load_bundle(write_bundle(tmp_path, mark_i1))
    except BundleError as exc:
        messages = [str(i) for i in exc.issues]
    else:
        raise AssertionError("a family member marked uncertain passed validation")
    assert any("certainty lead is allowed only on a person in no family" in m for m in messages)


def test_a_reason_without_a_mark_stops_validation(tmp_path):
    def note_only(data, files):
        add_uncertain(data)
        del data["persons.json"][-1]["certainty"]

    try:
        load_bundle(write_bundle(tmp_path, note_only))
    except BundleError as exc:
        assert any("certainty" in str(i) for i in exc.issues)
    else:
        raise AssertionError("certainty_note without certainty passed validation")


def test_importer_passes_the_mark_and_reason_of_an_extra_person(tmp_path):
    bundle = imported(
        tmp_path,
        status_overrides=DEAD,
        extra_persons=[
            {
                "id": "P1",
                "names": [{"lang": "en", "type": "birth", "given": "Vera"}],
                "status": "deceased",
                "certainty": "lead",
                "certainty_note": NOTE,
            }
        ],
    )
    p1 = people(bundle)["P1"]
    assert (p1["certainty"], p1["certainty_note"], p1["research"]) == ("lead", NOTE, "new")
