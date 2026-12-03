"""R-03 public filter, ADR-008 placeholders, ADR-009 public family records only."""

from __future__ import annotations

import dataclasses
import json

import pytest

from kinship import public
from kinship.public import Placeholder, PrivacyError, make_public
from kinship.validate import load_bundle
from synthetic import write_bundle

NON_PUBLIC_STRINGS = ["Мария", "Maria", "Дмитрий", "Dmitry", "Справка", "Certificate"]


def site_for(tmp_path, mutate=None):
    return make_public(load_bundle(write_bundle(tmp_path, mutate)))


def family(site, fid):
    return next(f for f in site.families if f.id == fid)


def add_person(data, pid, visibility="family"):
    data["persons.json"].append(
        {
            "id": pid,
            "names": [{"lang": "ru", "type": "birth", "given": f"Имя{pid}"}],
            "sex": "unknown",
            "visibility": visibility,
        }
    )
    data["manifest.json"]["counts"]["persons"] += 1


def add_family(data, fid, partners, children, visibility="public", events=None):
    record = {"id": fid, "partners": partners, "children": children, "visibility": visibility}
    if events:
        record["events"] = events
    data["families.json"].append(record)
    data["manifest.json"]["counts"]["families"] += 1


def placeholders(members):
    return [m for m in members if isinstance(m, Placeholder)]


# --- Records -----------------------------------------------------------------------


def test_only_public_person_records_are_kept(tmp_path):
    assert set(site_for(tmp_path).persons) == {"I1", "I2", "I3", "I6"}


def test_placeholder_type_carries_only_an_id_and_shared_surnames():
    # ADR-008, amended by ADR-020: no attribute of the source record but a surname that
    # public relatives in the same public family already show
    assert [f.name for f in dataclasses.fields(Placeholder)] == ["id", "surnames"]


def test_public_model_contains_no_non_public_text_or_id(tmp_path):
    dump = json.dumps(dataclasses.asdict(site_for(tmp_path)), ensure_ascii=False, default=str)
    for text in NON_PUBLIC_STRINGS:
        assert text not in dump
    for source_id in ('"I4"', '"I5"', '"F3"', '"D2"', '"C2"'):
        assert source_id not in dump


# --- Placeholders (ADR-008) ----------------------------------------------------------


def test_family_only_child_becomes_an_anonymous_placeholder(tmp_path):
    f2 = family(site_for(tmp_path), "F2")
    assert f2.partners == ("I3",)
    [child] = f2.children
    assert isinstance(child, Placeholder)
    assert child.id.startswith("private-")
    assert "I4" not in child.id


def test_family_only_family_record_never_appears(tmp_path):
    site = site_for(tmp_path)
    assert "F3" not in {f.id for f in site.families}
    maria = family(site, "F2").children[0]
    dmitry = family(site, "F4").children[0]
    for f in site.families:
        members = set(f.partners) | set(f.children)
        assert not {maria, dmitry} <= members


def test_hidden_relationship_between_public_persons_stays_hidden(tmp_path):
    def mutate(data, files):
        data["families.json"][0]["visibility"] = "family"  # F1: I1 + I2 -> I3

    site = site_for(tmp_path, mutate)
    assert "F1" not in {f.id for f in site.families}
    for f in site.families:
        assert not ({"I1", "I3"} <= set(f.partners) | set(f.children))


def test_descendants_through_public_records_become_placeholders(tmp_path):
    def mutate(data, files):
        add_person(data, "I7")
        add_family(data, "F5", ["I4"], ["I7"])

    site = site_for(tmp_path, mutate)
    maria = family(site, "F2").children[0]
    f5 = family(site, "F5")
    assert f5.partners == (maria,)
    assert len(placeholders(f5.children)) == 1


def test_partner_placeholder_hides_family_events_and_in_laws(tmp_path):
    def mutate(data, files):
        for pid in ("I8", "I9", "I10"):
            add_person(data, pid)
        add_family(
            data,
            "F6",
            ["I6", "I8"],
            [],
            events=[
                {"type": "marriage", "date": {"text": "1915", "quality": "exact", "from": "1915"}}
            ],
        )
        add_family(data, "F7", ["I9", "I10"], ["I8"])

    site = site_for(tmp_path, mutate)
    f6 = family(site, "F6")
    assert f6.partners[0] == "I6"
    assert isinstance(f6.partners[1], Placeholder)
    assert f6.events == ()
    assert "F7" not in {f.id for f in site.families}


def test_public_family_keeps_its_events(tmp_path):
    assert family(site_for(tmp_path), "F1").events[0]["type"] == "marriage"


def test_ancestor_placeholders_do_not_bring_siblings(tmp_path):
    def mutate(data, files):
        for p in data["persons.json"]:
            if p["id"] in ("I1", "I2"):
                p["visibility"] = "family"
        add_person(data, "I11")
        data["families.json"][0]["children"].append("I11")

    f1 = family(site_for(tmp_path, mutate), "F1")
    assert len(placeholders(f1.partners)) == 2
    assert f1.children == ("I3",)


def test_placeholders_follow_public_members_and_are_ordered_by_id(tmp_path):
    def mutate(data, files):
        for pid in ("I13", "I14", "I15"):
            add_person(data, pid)
        add_person(data, "I16", visibility="public")
        data["families.json"][1]["children"] = ["I13", "I4", "I16", "I14", "I15"]

    children = family(site_for(tmp_path, mutate), "F2").children
    assert children[0] == "I16"
    ids = [c.id for c in children[1:]]
    assert len(ids) == 4
    assert ids == sorted(ids)


def test_same_bundle_gives_same_placeholders(tmp_path):
    first = site_for(tmp_path / "a")
    second = site_for(tmp_path / "b")
    assert first == second


def test_changed_bundle_gives_unrelated_placeholder_ids(tmp_path):
    def mutate(data, files):
        data["persons.json"][0]["occupations"] = [{"ru": "кузнец", "en": "smith"}]

    before = site_for(tmp_path / "a").placeholder_ids
    after = site_for(tmp_path / "b", mutate).placeholder_ids
    assert before and after
    assert before.isdisjoint(after)


def test_placeholder_id_colliding_with_a_source_id_stops_the_build(tmp_path, monkeypatch):
    monkeypatch.setattr(public, "_placeholder_id", lambda key, source_id: "I1")
    with pytest.raises(PrivacyError, match="collides"):
        site_for(tmp_path)


# --- Media, documents, claims ----------------------------------------------------------


def test_photo_with_non_public_person_loses_title_and_caption(tmp_path):
    site = site_for(tmp_path)
    group = next(m for m in site.media if any(d["person_id"] == "I3" for d in m["depicted"]))
    assert "title" not in group and "caption" not in group
    assert [d["person_id"] for d in group["depicted"]] == ["I3"]


def test_depicted_entry_marked_public_for_a_family_only_person_counts_as_non_public(tmp_path):
    def mutate(data, files):
        portrait = data["media.json"][1]
        portrait["title"] = {"ru": "Пётр с внучкой", "en": "Pyotr with a granddaughter"}
        portrait["depicted"].append({"person_id": "I4", "visibility": "public"})

    site = site_for(tmp_path, mutate)
    portrait = next(m for m in site.media if any(d["person_id"] == "I1" for d in m["depicted"]))
    assert "title" not in portrait
    assert [d["person_id"] for d in portrait["depicted"]] == ["I1"]


def test_non_public_media_is_dropped(tmp_path):
    site = site_for(tmp_path)
    assert all(m["visibility"] == "public" for m in site.media)
    assert len(site.media) == 4  # two photos, a crop of one and a public scan


def test_public_document_and_claim_are_kept(tmp_path):
    site = site_for(tmp_path)
    assert [d["id"] for d in site.documents] == ["D1"]
    assert [c["id"] for c in site.claims] == ["C1"]


def test_document_listing_a_non_public_person_is_withheld_with_its_files_and_claims(tmp_path):
    def mutate(data, files):
        data["documents.json"][0]["persons"].append("I4")

    site = site_for(tmp_path, mutate)
    assert site.documents == ()
    assert site.claims == ()
    assert all(m["kind"] != "document" for m in site.media)


def test_document_with_a_non_public_page_is_withheld(tmp_path):
    def mutate(data, files):
        private = next(m for m in data["media.json"] if m["visibility"] == "family")
        data["documents.json"][0]["media"].append(private["sha256"])

    assert site_for(tmp_path, mutate).documents == ()


def test_claim_listing_a_non_public_person_is_withheld(tmp_path):
    def mutate(data, files):
        data["evidence.json"][0]["persons"].append("I5")

    assert site_for(tmp_path, mutate).claims == ()


# --- Review findings -------------------------------------------------------------------


def test_family_linking_only_untraversed_placeholders_never_appears(tmp_path):
    def mutate(data, files):
        for pid in ("SA", "SB", "S1", "S2"):
            add_person(data, pid)
        add_person(data, "PB", visibility="public")
        add_family(data, "G1", ["I6", "SA"], [])
        add_family(data, "G2", ["PB", "SB"], [])
        add_family(data, "H", ["S1", "S2"], ["SA", "SB"])

    site = site_for(tmp_path, mutate)
    assert "H" not in {f.id for f in site.families}
    spouse_a = placeholders(family(site, "G1").partners)[0]
    spouse_b = placeholders(family(site, "G2").partners)[0]
    for f in site.families:
        assert not {spouse_a, spouse_b} <= set(f.partners) | set(f.children)
        has_parents_or_siblings = bool(f.partners) or len(f.children) >= 2
        assert has_parents_or_siblings, f"degenerate family {f.id}"


def test_married_family_only_persons_from_different_public_families_stay_apart(tmp_path):
    """R-03: their placeholders never appear together in any public family."""

    def mutate(data, files):
        add_person(data, "I20")
        data["families.json"][0]["children"].append("I20")  # F1, public
        add_family(data, "M1", ["I20", "I5"], [], visibility="family")  # I5: F4

    site = site_for(tmp_path, mutate)
    assert "M1" not in {f.id for f in site.families}
    [from_f1] = [c for c in placeholders(family(site, "F1").children)]
    [from_f4] = placeholders(family(site, "F4").children)
    for f in site.families:
        assert not {from_f1, from_f4} <= set(f.partners) | set(f.children), f.id


def test_public_manifest_is_allowlisted(tmp_path):
    """No counts (they reveal non-public totals), no generator, no presentation (ADR-012)."""
    manifest = site_for(tmp_path).manifest
    assert manifest == {"schema_version": "1.7.0", "languages": ["ru", "en"]}


# --- Narratives and records without references (ADR-013) ------------------------------


def narrative_ids(site):
    return [n["id"] for n in site.narratives]


def test_narratives_are_public_only_with_public_references(tmp_path):
    # N1: public person and document; N2: lists the family-only I4; N3: no references
    assert narrative_ids(site_for(tmp_path)) == ["N1", "N3", "N7"]


def test_narrative_citing_a_withheld_document_is_withheld(tmp_path):
    def mutate(data, files):
        data["narratives.json"][0]["documents"] = ["D2"]

    assert "N1" not in narrative_ids(site_for(tmp_path, mutate))


def test_family_narrative_without_references_stays_out(tmp_path):
    def mutate(data, files):
        data["narratives.json"][2]["visibility"] = "family"

    assert "N3" not in narrative_ids(site_for(tmp_path, mutate))


def test_public_claim_without_persons_is_kept(tmp_path):
    def mutate(data, files):
        data["evidence.json"][0]["persons"] = []
        del data["evidence.json"][0]["subject"]

    assert "C1" in {c["id"] for c in site_for(tmp_path, mutate).claims}


def test_document_sharing_a_page_with_a_withheld_document_is_withheld(tmp_path):
    def mutate(data, files):
        data["documents.json"][1]["media"].append(data["documents.json"][0]["media"][0])

    site = site_for(tmp_path, mutate)
    assert site.documents == ()
    assert all(m["kind"] != "document" for m in site.media)


def test_claim_with_a_withheld_document_in_an_independence_group_is_withheld(tmp_path):
    def mutate(data, files):
        data["evidence.json"][0]["independence_groups"] = [["D1"], ["D2"]]

    assert site_for(tmp_path, mutate).claims == ()


def test_crop_of_a_withheld_original_is_dropped(tmp_path):
    """ADR-033: a crop goes only where its original goes. Here the original is also a page
    of the family-only D2, so it is withheld, and so is the crop."""

    def mutate(data, files):
        crop = next(m for m in data["media.json"] if "crop_of" in m)
        data["documents.json"][1]["media"].append(crop["crop_of"])

    site = site_for(tmp_path, mutate)
    assert not [m for m in site.media if "crop_of" in m]


def test_original_loses_its_caption_when_a_crop_shows_a_living_person(tmp_path):
    """ADR-033: a crop is part of its original. A living person tagged only on the crop is
    in the original too, so the original's title and caption are withheld (R-03)."""
    seen = {}

    def mutate(data, files):
        crop = next(m for m in data["media.json"] if "crop_of" in m)
        original = next(m for m in data["media.json"] if m["sha256"] == crop["crop_of"])
        original["depicted"] = [{"person_id": "I3", "visibility": "public"}]
        crop["depicted"].append({"person_id": "I4", "visibility": "family"})
        seen["original"] = original["sha256"]
        assert "title" in original and "caption" in original

    site = site_for(tmp_path, mutate)
    original = next(m for m in site.media if m["sha256"] == seen["original"])
    assert "title" not in original and "caption" not in original
    assert "I4" not in json.dumps(site.media)
