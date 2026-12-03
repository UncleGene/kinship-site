"""Bundle contract validation (R-01) and fail-closed visibility (R-02)."""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from kinship.validate import BundleError, load_bundle, load_site
from synthetic import IMAGES, add_namesake, bundle_data, site_path, write_bundle


def build(tmp_path, mutate=None):
    return write_bundle(tmp_path, mutate)


def errors_of(tmp_path, mutate) -> list[str]:
    with pytest.raises(BundleError) as exc:
        load_bundle(build(tmp_path, mutate))
    return [str(issue) for issue in exc.value.issues]


def assert_error(tmp_path, mutate, *fragments: str) -> None:
    messages = errors_of(tmp_path, mutate)
    assert any(all(f in m for f in fragments) for m in messages), messages


def person(data, pid):
    return next(p for p in data["persons.json"] if p["id"] == pid)


# --- R-01: contract and versions -------------------------------------------------


def test_synthetic_bundle_is_valid(tmp_path):
    bundle = load_bundle(build(tmp_path))
    assert len(bundle.persons) == 6
    assert len(bundle.claims) == 2
    assert bundle.warnings == []


def test_newer_minor_of_accepted_major_is_accepted(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["schema_version"] = "1.9.3"

    load_bundle(build(tmp_path, mutate))


@pytest.mark.parametrize("version", ["2.0.0", "3.4.5"])
def test_unaccepted_major_stops_the_build(tmp_path, version):
    def mutate(data, files):
        data["manifest.json"]["schema_version"] = version

    assert_error(tmp_path, mutate, "manifest.json", version, "accepted major")


def test_malformed_version_stops_the_build(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["schema_version"] = "v0.1"

    assert_error(tmp_path, mutate, "manifest.json", "schema_version")


def test_missing_manifest_stops_the_build(tmp_path):
    def mutate(data, files):
        del data["manifest.json"]

    assert_error(tmp_path, mutate, "manifest.json", "missing")


def test_missing_required_file_stops_the_build(tmp_path):
    def mutate(data, files):
        del data["persons.json"]

    assert_error(tmp_path, mutate, "persons.json", "missing")


def test_invalid_json_names_the_file(tmp_path):
    def mutate(data, files):
        data["families.json"] = "[{"

    assert_error(tmp_path, mutate, "families.json", "JSON")


def test_unknown_field_is_rejected(tmp_path):
    def mutate(data, files):
        person(data, "I1")["nickname"] = "x"

    assert_error(tmp_path, mutate, "persons.json", "[I1]", "nickname")


def test_missing_child_reference_names_family_and_id(tmp_path):
    def mutate(data, files):
        data["families.json"][0]["children"].append("I99")

    assert_error(tmp_path, mutate, "families.json", "[F1]", "I99")


@pytest.mark.parametrize(
    ("file", "edit", "missing"),
    [
        (
            "media.json",
            lambda d: d["media.json"][0]["depicted"].append(
                {"person_id": "I77", "visibility": "public"}
            ),
            "I77",
        ),
        ("documents.json", lambda d: d["documents.json"][0]["persons"].append("I88"), "I88"),
        ("documents.json", lambda d: d["documents.json"][0]["media"].append("0" * 64), "0" * 64),
        ("evidence.json", lambda d: d["evidence.json"][0]["documents"].append("D9"), "D9"),
        ("evidence.json", lambda d: d["evidence.json"][0]["persons"].append("I66"), "I66"),
    ],
)
def test_every_cross_reference_is_checked(tmp_path, file, edit, missing):
    assert_error(tmp_path, lambda data, files: edit(data), file, missing)


def test_duplicate_ids_are_rejected(tmp_path):
    def mutate(data, files):
        data["persons.json"].append(dict(person(data, "I1")))
        data["manifest.json"]["counts"]["persons"] = 7

    assert_error(tmp_path, mutate, "persons.json", "duplicate", "I1")


def test_file_content_must_match_its_hash(tmp_path):
    def mutate(data, files):
        sha = data["media.json"][0]["sha256"]
        files[sha] = b"tampered"

    assert_error(tmp_path, mutate, "files/", "hash")


def test_referenced_file_must_exist(tmp_path):
    def mutate(data, files):
        del files[data["media.json"][1]["sha256"]]

    assert_error(tmp_path, mutate, "files/", "missing")


def test_a_document_page_typed_photo_is_a_warning_by_id_only(tmp_path):
    def mutate(data, files):
        page = data["documents.json"][0]["media"][0]  # D1's scan
        next(m for m in data["media.json"] if m["sha256"] == page)["kind"] = "photo"

    warnings = [str(w) for w in load_bundle(build(tmp_path, mutate)).warnings]
    assert warnings == ["documents.json [D1]: a page is media typed photo; check it is the scan"]


def test_unreferenced_file_is_a_warning_not_an_error(tmp_path):
    def mutate(data, files):
        raw = b"orphan"
        files[hashlib.sha256(raw).hexdigest()] = raw

    bundle = load_bundle(build(tmp_path, mutate))
    assert any("not referenced" in str(w) for w in bundle.warnings)


def test_evidence_layer_is_optional(tmp_path):
    def mutate(data, files):
        del data["evidence.json"]
        del data["manifest.json"]["counts"]["claims"]

    assert load_bundle(build(tmp_path, mutate)).claims == []


def test_empty_evidence_layer_is_valid(tmp_path):
    def mutate(data, files):
        data["evidence.json"] = []
        data["manifest.json"]["counts"]["claims"] = 0

    assert load_bundle(build(tmp_path, mutate)).claims == []


def test_bundle_without_public_records_is_valid(tmp_path):
    def mutate(data, files):
        for name in (
            "persons.json",
            "families.json",
            "media.json",
            "documents.json",
            "evidence.json",
        ):
            for record in data[name]:
                record["visibility"] = "family"
                for depicted in record.get("depicted", []):
                    depicted["visibility"] = "family"

    load_bundle(build(tmp_path, mutate))


def test_counts_must_match_when_given(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["counts"]["persons"] = 5

    assert_error(tmp_path, mutate, "manifest.json", "counts", "persons")


def test_ids_must_be_url_safe(tmp_path):
    def mutate(data, files):
        person(data, "I6")["id"] = "I 6"

    assert_error(tmp_path, mutate, "persons.json", "I 6")


# --- R-13: dates ---------------------------------------------------------------------


def event_date(data, pid, index=0):
    return person(data, pid)["events"][index]["date"]


@pytest.mark.parametrize(
    "date",
    [
        {"text": "between 1890 and 1895", "quality": "between", "from": "1890"},
        {"text": "before 1860", "quality": "before", "from": "1860"},
        {"text": "1890", "from": "1890"},
        {"text": "1890", "quality": "exact", "from": "1890-13"},
        {"text": "1890", "quality": "exact", "from": "1890-02-30x"},
        {"text": "x", "quality": "exact", "from": "1890", "julian": {"from": "1889-12-20"}},
        {"text": "", "quality": "exact", "from": "1890"},
    ],
)
def test_malformed_dates_are_rejected(tmp_path, date):
    def mutate(data, files):
        person(data, "I6")["events"][0]["date"] = date

    assert_error(tmp_path, mutate, "persons.json", "[I6]")


def test_range_must_not_end_before_it_starts(tmp_path):
    def mutate(data, files):
        event_date(data, "I6").update({"from": "1896", "to": "1895"})

    assert_error(tmp_path, mutate, "persons.json", "[I6]", "1896", "1895")


def test_partial_dates_compare_by_their_bounds(tmp_path):
    def mutate(data, files):
        event_date(data, "I6").update({"from": "1895-06", "to": "1895"})

    load_bundle(build(tmp_path, mutate))


def test_text_only_date_is_valid(tmp_path):
    def mutate(data, files):
        person(data, "I6")["events"][0]["date"] = {"text": "в царствование Николая II"}

    load_bundle(build(tmp_path, mutate))


# --- R-02: fail-closed visibility --------------------------------------------------


VISIBILITY_TARGETS = [
    ("persons.json", lambda d: person(d, "I1")),
    ("families.json", lambda d: d["families.json"][0]),
    ("media.json", lambda d: d["media.json"][0]),
    ("media.json", lambda d: d["media.json"][0]["depicted"][0]),
    ("documents.json", lambda d: d["documents.json"][0]),
    ("evidence.json", lambda d: d["evidence.json"][0]),
]


@pytest.mark.parametrize(("file", "target"), VISIBILITY_TARGETS)
@pytest.mark.parametrize(
    "value",
    ["Public", " public", "public ", "Family", "family:", "family:vereskov", "private", ""],
)
def test_unknown_visibility_stops_the_build(tmp_path, file, target, value):
    def mutate(data, files):
        target(data)["visibility"] = value

    assert_error(tmp_path, mutate, file, "visibility")


@pytest.mark.parametrize(("file", "target"), VISIBILITY_TARGETS)
def test_missing_visibility_stops_the_build(tmp_path, file, target):
    def mutate(data, files):
        del target(data)["visibility"]

    assert_error(tmp_path, mutate, file, "visibility")


@pytest.mark.parametrize(("file", "target"), VISIBILITY_TARGETS)
def test_family_visibility_is_valid_everywhere(tmp_path, file, target):
    def mutate(data, files):
        record = target(data)
        record["visibility"] = "family"
        for m in data["media.json"]:  # a crop is never more public than its original
            if "crop_of" in m and m["crop_of"] == record.get("sha256"):
                m["visibility"] = "family"

    load_bundle(build(tmp_path, mutate))


@pytest.mark.parametrize("value", [None, 1, ["public"], {"public": True}])
def test_non_string_visibility_stops_the_build(tmp_path, value):
    def mutate(data, files):
        person(data, "I2")["visibility"] = value

    assert_error(tmp_path, mutate, "persons.json", "[I2]", "visibility")


# --- Review hardening: exact matching, duplicates, unreadable files ----------------


@pytest.mark.parametrize(("file", "target"), VISIBILITY_TARGETS)
@pytest.mark.parametrize("value", ["public\n", "public\r\n", "\tpublic", "family\n", "public\x00"])
def test_control_characters_in_visibility_stop_the_build(tmp_path, file, target, value):
    def mutate(data, files):
        target(data)["visibility"] = value

    assert_error(tmp_path, mutate, file, "visibility")


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: person(d, "I6").update(id="I6\n"),
        lambda d: d["media.json"][2].update(sha256=d["media.json"][2]["sha256"] + "\n"),
        lambda d: d["manifest.json"].update(schema_version="0.1.0\n"),
        lambda d: event_date(d, "I6").update({"from": "1890\n"}),
    ],
)
def test_trailing_newline_is_never_accepted(tmp_path, edit):
    errors_of(tmp_path, lambda data, files: edit(data))


def test_duplicate_json_keys_are_rejected(tmp_path):
    def mutate(data, files):
        text = json.dumps(data["persons.json"], ensure_ascii=False)
        data["persons.json"] = text.replace(
            '"visibility": "family"',
            '"visibility": "family", "visibility": "public"',
        )

    assert_error(tmp_path, mutate, "persons.json", "duplicate key", "visibility")


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read unreadable files")
def test_unreadable_file_is_reported_not_raised(tmp_path):
    bundle = build(tmp_path)
    target = bundle / "persons.json"
    target.chmod(0)
    try:
        with pytest.raises(BundleError) as exc:
            load_bundle(bundle)
    finally:
        target.chmod(0o644)
    assert any("persons.json" in str(i) and "cannot read" in str(i) for i in exc.value.issues)


@pytest.mark.parametrize(
    ("file", "edit"),
    [
        (
            "families.json",
            lambda d: d["families.json"][0]["events"][0]["date"].update(
                {"quality": "between", "from": "1876", "to": "1875"}
            ),
        ),
        (
            "media.json",
            lambda d: d["media.json"][0].update(
                date={"text": "x", "quality": "between", "from": "1901", "to": "1900"}
            ),
        ),
        (
            "documents.json",
            lambda d: d["documents.json"][0]["date"].update(
                {"quality": "between", "from": "1851", "to": "1850"}
            ),
        ),
    ],
)
def test_ranges_are_checked_in_every_file(tmp_path, file, edit):
    assert_error(tmp_path, lambda data, files: edit(data), file, "is after")


def test_julian_range_is_checked(tmp_path):
    def mutate(data, files):
        event_date(data, "I1")["julian"] = {"from": "1850-03-02", "to": "1850-03-01"}

    assert_error(tmp_path, mutate, "persons.json", "[I1]", "julian from")


@pytest.mark.parametrize(
    ("value", "julian", "valid"),
    [
        ("1891-02-29", False, False),
        ("1891-04-31", False, False),
        ("1900-02-29", False, False),
        ("1900-02-29", True, True),
        ("1892-02-29", False, True),
    ],
)
def test_impossible_days_are_rejected(tmp_path, value, julian, valid):
    def mutate(data, files):
        date = {"text": value, "quality": "exact", "from": value}
        if julian:
            date = {
                "text": value,
                "quality": "exact",
                "from": "1900-03-14",
                "calendar": "julian",
                "julian": {"from": value},
            }
        person(data, "I6")["events"][0]["date"] = date

    if valid:
        load_bundle(build(tmp_path, mutate))
    else:
        assert_error(tmp_path, mutate, "persons.json", "[I6]", "does not exist")


# --- Contract 0.2.0 -------------------------------------------------------------------


def test_documents_file_is_optional(tmp_path):
    def mutate(data, files):
        del data["documents.json"]
        del data["evidence.json"]
        del data["narratives.json"]
        del data["manifest.json"]["counts"]["documents"]
        del data["manifest.json"]["counts"]["claims"]
        del data["manifest.json"]["counts"]["narratives"]
        data["media.json"] = [m for m in data["media.json"] if m["kind"] == "photo"]
        data["manifest.json"]["counts"]["media"] = 3

    bundle = load_bundle(build(tmp_path, mutate))
    assert bundle.documents == []
    assert len(bundle.warnings) == 2  # the two scans are now unreferenced files


# --- Contract 0.3.0: shares_name_with (ADR-010) ----------------------------------------


def test_namesake_listing_a_public_person_with_a_shared_name_is_valid(tmp_path):
    def mutate(data, files):
        add_namesake(data)

    bundle = load_bundle(build(tmp_path, mutate))
    assert person({"persons.json": bundle.persons}, "I7")["shares_name_with"] == ["I1"]


def test_shares_name_with_on_a_public_person_is_an_error(tmp_path):
    def mutate(data, files):
        person(data, "I3")["shares_name_with"] = ["I1"]

    assert_error(tmp_path, mutate, "[I3]", "shares_name_with", "only on non-public")


def test_shares_name_with_listing_a_non_public_person_is_an_error(tmp_path):
    def mutate(data, files):
        add_namesake(data)
        person(data, "I7")["shares_name_with"] = ["I4"]

    assert_error(tmp_path, mutate, "[I7]", "I4", "not a public person")


def test_shares_name_with_listing_an_unknown_person_is_an_error(tmp_path):
    def mutate(data, files):
        add_namesake(data)
        person(data, "I7")["shares_name_with"] = ["I99"]

    assert_error(tmp_path, mutate, "[I7]", "unknown person I99")


def test_shares_name_with_without_a_shared_full_name_is_an_error(tmp_path):
    def mutate(data, files):
        add_namesake(data)
        person(data, "I7")["shares_name_with"] = ["I3"]  # Иван Вересков, not Пётр

    assert_error(tmp_path, mutate, "[I7]", "I3", "no full name")


def test_shared_full_name_is_compared_with_case_and_yo_folded(tmp_path):
    def mutate(data, files):
        add_namesake(data)
        for name in person(data, "I7")["names"]:
            if name["lang"] == "ru":
                name["given"] = name["given"].replace("ё", "е").upper()

    load_bundle(build(tmp_path, mutate))


def test_stale_pair_fails_when_the_public_person_becomes_non_public(tmp_path):
    def mutate(data, files):
        add_namesake(data)
        person(data, "I1")["visibility"] = "family"

    assert_error(tmp_path, mutate, "[I7]", "I1", "not a public person")


def test_shares_name_with_never_reaches_any_page(tmp_path):
    from kinship.public import make_public
    from synthetic import build_site

    def mutate(data, files):
        add_namesake(data)

    bundle_path = build(tmp_path, mutate)
    assert "I7" not in make_public(load_bundle(bundle_path)).persons
    build_site(bundle_path, tmp_path / "out")
    for page in (tmp_path / "out" / "site").rglob("*.html"):
        assert "shares_name_with" not in page.read_text(encoding="utf-8")


@pytest.mark.parametrize("listed", [[], ["I1", "I1"]])
def test_shares_name_with_must_be_a_non_empty_list_of_unique_ids(tmp_path, listed):
    def mutate(data, files):
        add_namesake(data)
        person(data, "I7")["shares_name_with"] = listed

    assert_error(tmp_path, mutate, "persons.json", "[I7]")


def test_person_listing_themselves_is_an_error(tmp_path):
    def mutate(data, files):
        add_namesake(data)
        person(data, "I7")["shares_name_with"] = ["I7"]

    assert_error(tmp_path, mutate, "[I7]", "not a public person")


# --- Contract 1.0.0 (ADR-037); narratives (ADR-012, ADR-013) ---------------------------


@pytest.mark.parametrize("version", ["0.6.0", "0.3.0"])
def test_a_0x_bundle_is_refused_with_how_to_fix_it(tmp_path, version):
    def mutate(data, files):
        data["manifest.json"]["schema_version"] = version

    assert_error(tmp_path, mutate, "manifest.json", "predates contract 1.0.0", "set to 1.0.0")


@pytest.mark.parametrize("field", ["title", "branches"])
def test_presentation_fields_are_no_longer_in_the_manifest(tmp_path, field):
    def mutate(data, files):
        data["manifest.json"][field] = {"ru": "x"} if field == "title" else []

    assert_error(tmp_path, mutate, "manifest.json", field)


def test_person_branches_are_no_longer_in_the_contract(tmp_path):
    def mutate(data, files):
        person(data, "I1")["branches"] = ["vereskov"]

    assert_error(tmp_path, mutate, "persons.json", "[I1]", "branches")


def test_narratives_are_loaded(tmp_path):
    ids = [n["id"] for n in load_bundle(build(tmp_path)).narratives]
    assert ids == ["N1", "N2", "N3", "N4", "N5", "N6", "N7"]


def test_narratives_file_is_optional(tmp_path):
    def mutate(data, files):
        del data["narratives.json"]
        del data["manifest.json"]["counts"]["narratives"]

    assert load_bundle(build(tmp_path, mutate)).narratives == []


@pytest.mark.parametrize(("field", "value"), [("persons", "I99"), ("documents", "D99")])
def test_narrative_references_must_exist(tmp_path, field, value):
    def mutate(data, files):
        data["narratives.json"][0][field].append(value)

    assert_error(tmp_path, mutate, "narratives.json", "[N1]", value)


def test_claim_without_persons_is_valid(tmp_path):
    def mutate(data, files):
        data["evidence.json"][0]["persons"] = []
        del data["evidence.json"][0]["subject"]

    load_bundle(build(tmp_path, mutate))


# --- Site configuration (ADR-012) -------------------------------------------------------


def site_errors(tmp_path, mutate_site) -> list[str]:
    def mutate(data, files):
        mutate_site(data["site.json"])

    bundle_path = build(tmp_path, mutate)
    with pytest.raises(BundleError) as exc:
        load_site(site_path(bundle_path), load_bundle(bundle_path))
    return [str(issue) for issue in exc.value.issues]


def test_synthetic_site_configuration_is_valid(tmp_path):
    bundle_path = build(tmp_path)
    site = load_site(site_path(bundle_path), load_bundle(bundle_path))
    assert site.title["en"] == "The Vereskov family" and site.retired == ()


def test_retired_audiences_are_accepted_and_reported(tmp_path):
    """ADR-033: a site configuration written for 0.5.0 still loads; audiences are ignored."""

    def mutate(data, files):
        data["site.json"]["audiences"] = [{"id": "a", "title": {"en": "A"}, "roots": ["I99"]}]

    bundle_path = build(tmp_path, mutate)
    site = load_site(site_path(bundle_path), load_bundle(bundle_path))
    assert site.retired == ("audiences",)


def test_unknown_site_field_is_rejected(tmp_path):
    def mutate_site(site):
        site["branches"] = []

    assert any("branches" in m for m in site_errors(tmp_path, mutate_site))


def test_missing_site_configuration_stops(tmp_path):
    bundle_path = build(tmp_path)
    with pytest.raises(BundleError, match="missing"):
        load_site(tmp_path / "nowhere.json", load_bundle(bundle_path))


# --- Contract 0.5.0: research markers, claim subjects, narrative kinds (ADR-028) --------

NEW_IN_0_5 = (
    ("persons.json", "research"),
    ("families.json", "research"),
    ("evidence.json", "research"),
    ("evidence.json", "source_type"),
    ("evidence.json", "subject"),
    ("narratives.json", "kind"),
)


def test_bundle_without_the_fields_added_in_0_5_is_valid(tmp_path):
    def mutate(data, files):
        for file, field in NEW_IN_0_5:
            for record in data[file]:
                record.pop(field, None)

    bundle_path = build(tmp_path, mutate)
    load_site(site_path(bundle_path), load_bundle(bundle_path))


def test_synthetic_bundle_uses_every_new_field():
    """Keeps the fixture exercising every 0.5.0 field, so the public filter is tested."""
    data = bundle_data(dict.fromkeys(IMAGES, "0" * 64))
    for file, field in NEW_IN_0_5:
        assert any(field in record for record in data[file]), (file, field)


@pytest.mark.parametrize(
    ("file", "field", "value"),
    [
        ("persons.json", "research", "corrected"),
        ("families.json", "research", "old"),
        ("evidence.json", "research", "found"),
        ("evidence.json", "source_type", "oral"),
        ("evidence.json", "subject", []),
        ("narratives.json", "kind", "note"),
        ("narratives.json", "readers", []),
        ("media.json", "research", "corrected"),
        ("documents.json", "research", "corrected"),
        ("media.json", "crop_of", "not-a-hash"),
    ],
)
def test_new_fields_accept_only_their_values(tmp_path, file, field, value):
    def mutate(data, files):
        data[file][0][field] = value

    assert_error(tmp_path, mutate, file, field)


def test_claim_subject_must_be_among_its_persons(tmp_path):
    def mutate(data, files):
        data["evidence.json"][0]["subject"] = ["I2"]

    assert_error(tmp_path, mutate, "evidence.json", "[C1]", "subject I2")


# --- Contract 0.6.0: readers, crops, media and document markers, surname base (ADR-033)

NEW_IN_0_6 = (
    ("narratives.json", "readers"),
    ("media.json", "crop_of"),
    ("media.json", "research"),
    ("documents.json", "research"),
)


def test_bundle_without_the_fields_added_in_0_6_is_valid(tmp_path):
    def mutate(data, files):
        for file, field in NEW_IN_0_6:
            for record in data[file]:
                record.pop(field, None)
        for person in data["persons.json"]:
            for name in person["names"]:
                name.pop("surname_base", None)

    bundle_path = build(tmp_path, mutate)
    load_site(site_path(bundle_path), load_bundle(bundle_path))


def test_synthetic_bundle_uses_every_0_6_field():
    """Keeps the fixture exercising every 0.6.0 field, so the public filter is tested."""
    data = bundle_data(dict.fromkeys(IMAGES, "0" * 64))
    for file, field in NEW_IN_0_6:
        assert any(field in record for record in data[file]), (file, field)
    assert any("surname_base" in n for p in data["persons.json"] for n in p["names"])


def test_narrative_audiences_are_removed(tmp_path):
    def mutate(data, files):
        data["narratives.json"][0]["audiences"] = ["vereskov"]

    assert_error(tmp_path, mutate, "narratives.json", "audiences")


def test_narrative_readers_must_be_persons(tmp_path):
    def mutate(data, files):
        data["narratives.json"][3]["readers"] = ["I4", "I99"]

    assert_error(tmp_path, mutate, "narratives.json", "[N4]", "unknown person I99")


def test_surname_base_needs_a_surname(tmp_path):
    def mutate(data, files):
        name = data["persons.json"][1]["names"][1]
        del name["surname"]

    assert_error(tmp_path, mutate, "persons.json", "surname")


def crop(data):
    return next(m for m in data["media.json"] if "crop_of" in m)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d, c: c.update(crop_of="f" * 64), "names no other media item"),
        (lambda d, c: c.update(crop_of=c["sha256"]), "names no other media item"),
        (lambda d, c: c.update(kind="document"), "differ in kind"),
        (
            lambda d, c: c.update(crop_of=d["documents.json"][0]["media"][0]),
            "differ in kind",
        ),
        (
            lambda d, c: next(m for m in d["media.json"] if m["sha256"] == c["crop_of"]).update(
                crop_of=d["media.json"][1]["sha256"]
            ),
            "itself a crop",
        ),
        (
            lambda d, c: next(m for m in d["media.json"] if m["sha256"] == c["crop_of"]).update(
                visibility="family"
            ),
            "a public crop of a non-public original",
        ),
    ],
)
def test_a_crop_names_a_photo_it_is_cut_from(tmp_path, change, message):
    def mutate(data, files):
        change(data, crop(data))

    assert_error(tmp_path, mutate, "media.json", message)


def test_a_family_crop_of_a_public_original_is_valid(tmp_path):
    def mutate(data, files):
        crop(data)["visibility"] = "family"

    load_bundle(build(tmp_path, mutate))


# --- Contract 1.1.0: found dates, weekly summaries, public versions, confirmed (ADR-044)

NEW_IN_1_1 = (
    ("persons.json", "found_on"),
    ("families.json", "found_on"),
    ("media.json", "found_on"),
    ("media.json", "found_on_quality"),
    ("documents.json", "found_on"),
    ("evidence.json", "found_on"),
    ("evidence.json", "found_on_quality"),
    ("narratives.json", "found_on"),
    ("narratives.json", "week_of"),
    ("narratives.json", "public_version_of"),
)


def test_a_1_0_bundle_is_still_valid(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["schema_version"] = "1.0.0"
        for file, field in NEW_IN_1_1:
            for record in data[file]:
                record.pop(field, None)
        for doc in data["documents.json"]:
            if doc.get("research") == "confirmed":
                del doc["research"]

    bundle_path = build(tmp_path, mutate)
    load_site(site_path(bundle_path), load_bundle(bundle_path))


def test_synthetic_bundle_uses_every_1_1_field():
    """Keeps the fixture exercising every 1.1.0 field, so the public filter is tested."""
    data = bundle_data(dict.fromkeys(IMAGES, "0" * 64))
    for file, field in NEW_IN_1_1:
        assert any(field in record for record in data[file]), (file, field)
    assert any(d.get("research") == "confirmed" for d in data["documents.json"])


@pytest.mark.parametrize(
    ("file", "field", "value"),
    [
        ("persons.json", "found_on", "2026-11-9"),
        ("evidence.json", "found_on", "9 November 2026"),
        ("media.json", "found_on_quality", "about"),
        ("narratives.json", "week_of", "2026-W45"),
        ("narratives.json", "public_version_of", "not an id"),
        ("persons.json", "research", "confirmed"),
        ("families.json", "research", "confirmed"),
        ("media.json", "research", "confirmed"),
    ],
)
def test_1_1_fields_accept_only_their_values(tmp_path, file, field, value):
    def mutate(data, files):
        data[file][0][field] = value

    assert_error(tmp_path, mutate, file, field)


def test_found_quality_needs_a_found_date(tmp_path):
    def mutate(data, files):
        del data["evidence.json"][0]["found_on"]

    assert_error(tmp_path, mutate, "evidence.json", "found_on")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("found_on", "2026-02-30", "found_on is not a calendar day"),
        ("week_of", "2026-11-31", "week_of is not a calendar day"),
        ("week_of", "2026-11-03", "week_of is not a Monday"),
    ],
)
def test_found_and_week_dates_are_real_days(tmp_path, field, value, message):
    def mutate(data, files):
        data["narratives.json"][5][field] = value  # N6

    assert_error(tmp_path, mutate, "narratives.json", "[N6]", message)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda n: n.update(public_version_of="N99"), "names no other narrative"),
        (lambda n: n.update(public_version_of="N7"), "names no other narrative"),
        (lambda n: n.update(visibility="family"), "a public version must be public"),
        (lambda n: n.update(public_version_of="N1"), "original of a public version must be family"),
    ],
)
def test_a_public_version_links_a_public_text_to_its_family_original(tmp_path, change, message):
    def mutate(data, files):
        change(data["narratives.json"][6])  # N7

    assert_error(tmp_path, mutate, "narratives.json", "[N7]", message)


# --- Contract 1.2.0: research roots (ADR-046), event versions (ADR-047)


def strip_1_2(data, files):
    data["manifest.json"].pop("roots", None)
    for n in data["narratives.json"]:
        n.pop("roots", None)
    for file in ("persons.json", "families.json"):
        for record in data[file]:
            record["events"] = [e for e in record.get("events", []) if not e.get("alternative")]
            for e in record["events"]:
                e.pop("status", None)


def test_a_1_1_bundle_is_still_valid(tmp_path):
    def mutate(data, files):
        strip_1_2(data, files)
        data["manifest.json"]["schema_version"] = "1.1.0"

    load_bundle(build(tmp_path, mutate))


def test_synthetic_bundle_uses_every_1_2_event_field():
    """Keeps the fixture exercising the event marks, so the public filter is tested."""
    data = bundle_data(dict.fromkeys(IMAGES, "0" * 64))
    events = [e for p in data["persons.json"] for e in p.get("events", [])]
    assert any(e.get("alternative") for e in events)
    assert {"hypothesis", "conflicting"} <= {e.get("status") for e in events}


@pytest.mark.parametrize(
    ("field", "value"), [("alternative", False), ("status", "probable"), ("status", "disputed")]
)
def test_event_marks_accept_only_their_values(tmp_path, field, value):
    def mutate(data, files):
        person(data, "I2")["events"][1][field] = value

    assert_error(tmp_path, mutate, "persons.json", "[I2]", field)


def test_an_alternative_follows_an_event_of_its_type(tmp_path):
    def mutate(data, files):
        person(data, "I2")["events"].insert(0, {"type": "burial", "alternative": True})

    assert_error(tmp_path, mutate, "[I2]", "alternative burial comes before any burial event")


def test_an_alternative_is_never_conflicting(tmp_path):
    def mutate(data, files):
        alt = {"type": "death", "alternative": True, "status": "conflicting"}
        person(data, "I2")["events"].append(alt)

    assert_error(tmp_path, mutate, "[I2]", "an alternative cannot be conflicting")


def test_family_events_are_checked_too(tmp_path):
    def mutate(data, files):
        data["families.json"][0]["events"].insert(0, {"type": "divorce", "alternative": True})

    assert_error(tmp_path, mutate, "families.json", "[F1]", "alternative divorce comes before")


def test_roots_are_persons_and_spouses_may_both_be_roots(tmp_path):
    def spouses(data, files):
        data["manifest.json"]["roots"] = ["I1", "I2"]  # husband and wife (F1)

    load_bundle(build(tmp_path / "ok", spouses))

    def unknown(data, files):
        data["manifest.json"]["roots"] = ["I1", "I99"]

    assert_error(tmp_path / "unknown", unknown, "manifest.json", "unknown person I99")


@pytest.mark.parametrize(
    ("roots", "pair"),
    [
        (["I1", "I3"], "I1 and I3"),  # father and son
        (["I4", "I1"], "I4 and I1"),  # granddaughter and grandfather
        (["I3", "X1"], "I3 and X1"),  # half-siblings: one shared parent
    ],
)
def test_roots_are_never_blood_relatives(tmp_path, roots, pair):
    def mutate(data, files):
        data["persons.json"].append({**person(data, "I5"), "id": "X1", "visibility": "family"})
        data["manifest.json"]["counts"]["persons"] += 1
        data["families.json"].append(
            {"id": "FX", "partners": ["I1"], "children": ["X1"], "visibility": "family"}
        )
        data["manifest.json"]["counts"]["families"] += 1
        data["manifest.json"]["roots"] = roots

    assert_error(tmp_path, mutate, "manifest.json", f"roots {pair} are blood relatives")


def test_a_narratives_roots_are_manifest_roots(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["roots"] = ["I1"]
        data["narratives.json"][0]["roots"] = ["I1", "I6"]

    assert_error(tmp_path, mutate, "narratives.json", "[N1]", "root I6 is not in manifest.roots")


def test_the_conflicting_versions_of_an_event_follow_one_another(tmp_path):
    def mutate(data, files):
        i6 = person(data, "I6")
        i6["events"].insert(2, {"type": "burial"})  # between the two conflicting deaths

    assert_error(tmp_path, mutate, "[I6]", "conflicting versions of a death event must follow")


def _descriptions(node, inside_retired=False):
    """Every schema description, with whether it sits inside a field marked retired."""
    if isinstance(node, dict):
        desc = node.get("description")
        retired = inside_retired or (isinstance(desc, str) and desc.startswith("Retired"))
        if isinstance(desc, str):
            yield desc, retired
        for key, value in node.items():
            if key != "description":
                yield from _descriptions(value, retired)
    elif isinstance(node, list):
        for value in node:
            yield from _descriptions(value, inside_retired)


@pytest.mark.parametrize("name", ["bundle-v1.schema.json", "import-config-v1.schema.json"])
def test_schema_descriptions_never_present_audiences_as_current(name):
    """Site audiences are retired (ADR-032): no description may offer them as family-area
    grouping, or a producer would infer access boundaries the family area does not have."""
    from importlib import resources

    schema = json.loads((resources.files("kinship") / "schema" / name).read_text("utf-8"))
    stale = [
        d
        for d, retired in _descriptions(schema)
        if "audience" in d.lower() and not retired and "retired" not in d.lower()
    ]
    assert stale == []
