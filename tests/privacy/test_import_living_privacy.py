"""The importer's living status fails closed (R-22, ADR-066): a person without a passed
status is living, so family-only, whatever their records say, unless the config turns the
date rule on; the rule never overrides a passed status."""

from __future__ import annotations

from test_import_gedcom import DEAD, imported, people


def test_a_person_without_a_status_is_living_even_with_a_death_record(tmp_path):
    bundle = imported(tmp_path)
    assert {p["visibility"] for p in bundle.persons} == {"family"}
    assert {f["visibility"] for f in bundle.families} == {"family"}


def test_passed_statuses_decide_visibility(tmp_path):
    bundle = imported(tmp_path, status_overrides=DEAD)
    vis = {pid: p["visibility"] for pid, p in people(bundle).items()}
    assert vis == {"I1": "public", "I2": "public", "I3": "family", "I5": "public"}
    families = {f["id"]: f["visibility"] for f in bundle.families}
    assert families == {"F1": "public", "F2": "public"}  # public partners; children apart


def test_the_date_rule_applies_only_when_turned_on_and_never_over_a_status(tmp_path):
    bundle = imported(tmp_path, living_years=100, status_overrides={"I1": "living"})
    vis = {pid: p["visibility"] for pid, p in people(bundle).items()}
    assert vis["I1"] == "family"  # passed status beats the death record
    assert vis["I2"] == "public"  # death record, no status passed
    assert vis["I3"] == "family"  # born 1960, no death record
    assert vis["I5"] == "public"
