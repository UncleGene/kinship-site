"""The importer's living status fails closed (R-22, ADR-066): a person without a passed
status is living, so family-only, whatever their records say, unless the config turns the
date rule on; the rule never overrides a passed status."""

from __future__ import annotations

from test_import_gedcom import DEAD, EN, RU, imported, people, setup

from kinship.build import build
from kinship.importer import import_gedcom
from kinship.public import Placeholder, make_public
from kinship.validate import load_bundle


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


# A living partner's family: public when a partner is public, the living partner and
# child placeholders (R-03), the couple's events and their names kept off public pages.
LIVING_MARRIAGE = """0 @I7@ INDI
1 NAME Oleg /Zarechny/
1 SEX M
0 @I8@ INDI
1 NAME Mila /Zarechnaya/
1 SEX F
0 @F3@ FAM
1 HUSB @I7@
1 WIFE @I2@
1 CHIL @I8@
1 MARR
2 DATE 7 MAR 1983
0 TRLR
"""


LIVING_MARRIAGE_RU = """0 @I7@ INDI
1 NAME Олег /Заречный/
1 SEX M
0 @I8@ INDI
1 NAME Мила /Заречная/
1 SEX F
0 TRLR
"""


def test_a_family_with_a_living_partner_is_public_without_the_partner_or_events(tmp_path):
    en = EN.replace("0 TRLR\n", LIVING_MARRIAGE)
    ru = RU.replace("0 TRLR\n", LIVING_MARRIAGE_RU)
    title = {"en": "T", "ru": "Т"}
    config = setup(tmp_path, en=en, ru=ru, status_overrides=DEAD, site={"title": title})
    import_gedcom(config, tmp_path / "bundle", tmp_path / "site.json")
    bundle = load_bundle(tmp_path / "bundle")
    assert next(f for f in bundle.families if f["id"] == "F3")["visibility"] == "public"

    f3 = next(f for f in make_public(bundle).families if f.id == "F3")
    assert f3.partners[0] == "I2" and isinstance(f3.partners[1], Placeholder)
    assert len(f3.children) == 1 and isinstance(f3.children[0], Placeholder)
    assert f3.events == ()

    build(tmp_path / "bundle", tmp_path / "dist", tmp_path / "site.json")
    site = tmp_path / "dist" / "site"
    files = [p for p in site.rglob("*") if p.is_file()]
    public = [p for p in files if "family" not in p.relative_to(site).parts]
    text = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in public)
    assert (site / "person" / "I2" / "index.html").exists()
    names = ("Oleg", "Zarechn", "Mila", "Олег", "Заречн", "Мила")
    for secret in ("1983", "person/I7", "person/I8", *names):
        assert secret not in text, secret
