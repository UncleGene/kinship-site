"""ADR-028, ADR-033, ADR-041: research markers stay in the family area except on public
persons and claims; narratives written for particular readers and non-finding narratives
stay there too; a claim's subject and source type may be public."""

from __future__ import annotations

import json

import pytest

from kinship.public import make_public
from kinship.validate import load_bundle
from synthetic import build_site, write_bundle


def site_for(tmp_path, mutate=None):
    return make_public(load_bundle(write_bundle(tmp_path, mutate)))


def claim(site, cid):
    return next(c for c in site.claims if c["id"] == cid)


def test_research_markers_stay_only_on_public_persons_and_claims(tmp_path):
    site = site_for(tmp_path)
    assert site.persons["I1"]["research"] == "new"  # the public I1, kept (ADR-041)
    assert claim(site, "C1")["research"] == "corrected"  # the public C1, kept
    for family in site.families:  # F2 new; public families carry fixed fields only
        assert "research" not in vars(family)
    # the public portrait new, and the public D1 new (ADR-033): still dropped
    assert [m for m in site.media if "research" in m] == []
    assert [d for d in site.documents if "research" in d] == []
    assert len(site.media) == 4 and [d["id"] for d in site.documents] == ["D1"]


def mark_living(data, files):
    """The living I4 marked new, and a public-visibility claim about I4 marked new; both
    dated, so the week section is covered too (ADR-045)."""
    i4 = next(p for p in data["persons.json"] if p["id"] == "I4")
    i4.update(research="new", found_on="2026-11-10")
    data["evidence.json"].append(
        {
            "id": "C9",
            "text": {"ru": "Мария переехала в Ольховку.", "en": "Maria moved to Olkhovka."},
            "persons": ["I4"],
            "status": "single-source",
            "documents": [],
            "research": "new",
            "found_on": "2026-11-10",
            "visibility": "public",
        }
    )
    data["manifest.json"]["counts"]["claims"] += 1


def test_marks_on_records_that_are_not_public_stay_out(tmp_path):
    site = site_for(tmp_path, mark_living)
    assert "I4" not in site.persons and "C9" not in {c["id"] for c in site.claims}
    out = tmp_path / "out"
    build_site(tmp_path / "bundle", out)
    public = (out / "site" / "findings" / "index.html").read_text(encoding="utf-8")
    assert "/person/I1/" in public and "Мария" not in public and "Ольховку" not in public
    family = (out / "site" / "family" / "findings" / "index.html").read_text(encoding="utf-8")
    assert "/family/person/I4/" in family and "Ольховку" in family  # the same marks, family
    week = family[family.index('class="week"', family.index('id="branches"')) :]
    assert "Ольховку" in week[: week.index("</section>")]  # in its week, in its branch (ADR-054)


def test_narrative_written_for_readers_is_not_public(tmp_path):
    """ADR-033: N4 is a public finding about the public I1, written for the living I4."""
    site = site_for(tmp_path)
    assert "N4" not in {n["id"] for n in site.narratives}
    assert not [n for n in site.narratives if "readers" in n]


def test_readers_field_is_dropped_even_if_a_narrative_passes():
    """Defence in depth: were the readers rule removed, the field would still not pass."""
    from kinship import public

    record = {"id": "N9", "readers": ["I4"], "research": "new", "kind": "finding"}
    assert public._public_copy(record) == {"id": "N9", "kind": "finding"}


@pytest.mark.parametrize("kind", ["question", "status", "checked-no-result"])
def test_only_findings_are_public_narratives(tmp_path, kind):
    def mutate(data, files):
        data["narratives.json"][0]["kind"] = kind
        data["narratives.json"][2]["kind"] = kind  # N3 refers to nobody

    ids = {n["id"] for n in site_for(tmp_path, mutate).narratives}
    assert not ids & {"N1", "N3"}, ids


def test_findings_with_or_without_kind_stay_public(tmp_path):
    # N1 says kind finding; N3 has no kind, which means finding.
    assert {"N1", "N3"} <= {n["id"] for n in site_for(tmp_path).narratives}


def test_claim_subject_and_source_type_are_public(tmp_path):
    c1 = claim(site_for(tmp_path), "C1")
    assert c1["subject"] == ["I1"]
    assert c1["source_type"] == "family"


def test_question_text_reaches_no_public_file(tmp_path):
    """End to end: a public question's text is in the family area only."""
    marker = "Synthetic question marker"

    def mutate(data, files):
        n3 = data["narratives.json"][2]
        n3["kind"] = "question"
        n3["text"] = {"ru": marker, "en": marker}

    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, mutate), out)
    site = out / "site"
    public = [p for p in site.rglob("*") if p.is_file() and "family" not in p.parts]
    family = [p for p in site.rglob("*") if p.is_file() and "family" in p.parts]
    assert not [p for p in public if marker.encode() in p.read_bytes()]
    assert [p for p in family if marker.encode() in p.read_bytes()]


def test_no_research_marker_reaches_a_public_search_index(tmp_path):
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path), out)
    for index in (out / "site").rglob("*.json"):
        if "family" in index.parts:
            continue
        text = json.dumps(json.loads(index.read_text(encoding="utf-8")))
        assert '"research"' not in text and '"readers"' not in text, index


def test_public_marks_show_only_for_public_persons_and_claims(tmp_path):
    """End to end: the public I1 (new) and C1 (corrected) carry marks on public pages;
    documents and photos, whose markers the public model drops, carry none."""
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path), out)
    site = out / "site"
    person = (site / "person" / "I1" / "index.html").read_text(encoding="utf-8")
    assert "обновлено" in person
    findings = (site / "findings" / "index.html").read_text(encoding="utf-8")
    assert 'class="tag tag-new"' in findings and "обновлено" in findings
    for index in ("documents", "photos"):  # cards: markup only, the stylesheet names it too
        html = (site / index / "index.html").read_text(encoding="utf-8")
        assert 'class="tag tag-new"' not in html, index


def unlinked_found(data, files):
    """A public person found by the research, with no family record, related to the public
    I3 only by a family-only claim that also names the living I4 (ADR-043)."""
    base = next(p for p in data["persons.json"] if p["id"] == "I3")
    data["persons.json"].append(
        {
            **base,
            "id": "I7",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Фёдор", "surname": "Ракитин"},
                {"lang": "en", "type": "birth", "given": "Fyodor", "surname": "Rakitin"},
            ],
            "research": "new",
        }
    )
    data["evidence.json"].append(
        {
            "id": "C9",
            "text": {"ru": "Фёдор служил у Ивана.", "en": "Fyodor worked for Ivan."},
            "persons": ["I7", "I3", "I4"],
            "status": "single-source",
            "documents": [],
            "visibility": "family",
        }
    )
    counts = data["manifest.json"]["counts"]
    counts["persons"] += 1
    counts["claims"] += 1


def test_a_family_only_record_places_a_public_person_but_publishes_only_the_link(tmp_path):
    site = site_for(tmp_path, unlinked_found)
    assert site.links == {"I7": frozenset({"I3"})}  # public ends only: never the living I4
    assert all(pid in site.persons for k, v in site.links.items() for pid in {k, *v})
    out = tmp_path / "out"
    build_site(tmp_path / "bundle", out)
    html = (out / "site" / "findings" / "index.html").read_text(encoding="utf-8")
    line = html[html.index('id="line-1"') :].split('<section class="line"')[0]
    assert "/person/I7/" in line and 'id="other"' not in html  # placed with I3's line
    assert "служил" not in html and "Мария" not in html  # the record itself stays out
    family = (out / "site" / "family" / "findings" / "index.html").read_text(encoding="utf-8")
    line = family[family.index('id="line-1"') :].split('<section class="line"')[0]
    assert "/family/person/I7/" in line  # the family side too


def test_a_public_version_stands_in_for_its_family_original_only_on_public_pages(tmp_path):
    """ADR-044: N7 is the public text of the family N6, minus N6's family-only sentence.
    Public pages show N7 and never N6's text or ID; the family area shows N6 only."""
    family_only = "Тётя помнит мельницу."
    assert [n["id"] for n in site_for(tmp_path).narratives if n["id"] in ("N6", "N7")] == ["N7"]
    out = tmp_path / "out"
    build_site(tmp_path / "bundle", out)
    site = out / "site"
    public = [p for p in site.rglob("*") if p.is_file() and "family" not in p.parts]
    assert not [p for p in public if family_only.encode() in p.read_bytes()]
    assert 'id="finding-N7"' in (site / "findings" / "index.html").read_text(encoding="utf-8")
    family = (site / "family" / "findings" / "index.html").read_text(encoding="utf-8")
    assert family_only in family and 'id="finding-N7"' not in family


def test_public_version_link_is_dropped_even_if_a_narrative_passes():
    """Defence in depth: the link names a family narrative, so it never leaves the model."""
    from kinship import public

    record = {"id": "N7", "public_version_of": "N6", "kind": "finding"}
    assert public._public_copy(record) == {"id": "N7", "kind": "finding"}
