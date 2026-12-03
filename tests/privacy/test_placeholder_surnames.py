"""Placeholders show only a surname public relatives already show (ADR-020, R-03)."""

from __future__ import annotations

from kinship.public import Placeholder, make_public, surname_stem
from kinship.validate import load_bundle
from pages import all_pages, built, public_files
from synthetic import write_bundle


def placeholders(tmp_path, mutate=None) -> list[Placeholder]:
    site = make_public(load_bundle(write_bundle(tmp_path, mutate)))
    return [m for f in site.families for m in f.partners + f.children if isinstance(m, Placeholder)]


def test_feminine_and_transliterated_forms_share_a_stem():
    assert surname_stem("Верескова") == surname_stem("Вересков") == "вересков"
    assert surname_stem("Vereskova") == surname_stem("Vereskov")
    assert surname_stem("Лозина") == surname_stem("Лозин")
    assert surname_stem("Белозерская") == surname_stem("Белозерский")
    assert surname_stem("Ёлкина") == surname_stem("Елкин")
    assert surname_stem("Сомова") != surname_stem("Вересков")
    assert surname_stem("Ева") != surname_stem("Ев")  # too short to fold


def test_a_child_sharing_a_public_parents_surname_shows_it(tmp_path):
    shown = {p.surnames for p in placeholders(tmp_path)}
    assert (("en", "Vereskova"), ("ru", "Верескова")) in shown  # I4, daughter of public I3
    assert any(("ru", "Лозин") in s for s in shown)  # I5, son of public I6


def unrelated_surname(data, files):
    """I4's surnames become one no public relative bears."""
    i4 = next(p for p in data["persons.json"] if p["id"] == "I4")
    for n in i4["names"]:
        if "surname" in n:
            n["surname"] = "Тайнова" if n["lang"] == "ru" else "Tainova"


def test_a_surname_no_public_relative_shows_stays_hidden(tmp_path):
    site = built(tmp_path, unrelated_surname)
    for f in public_files(site):
        text = f.read_text(encoding="utf-8", errors="replace")
        assert "Тайнов" not in text and "Tainov" not in text, f
    assert any("скрытое лицо" in html for html in all_pages(site).values())


def test_given_names_of_placeholders_never_appear(tmp_path):
    for f in public_files(built(tmp_path)):
        text = f.read_text(encoding="utf-8", errors="replace")
        for given in ("Мария", "Maria", "Дмитрий", "Dmitry"):
            assert given not in text, (f, given)


def test_a_married_surname_shown_only_by_a_non_public_family_stays_hidden(tmp_path):
    # I4's married name Лозина comes from the family-only F3; her public relative I3 is a
    # Вересков, so the married name must not be chosen even though I6 is a public Лозина
    # (I6 is not in a public family with I4)
    shown = [p.surnames for p in placeholders(tmp_path) if ("ru", "Верескова") in p.surnames]
    assert shown and all(("ru", "Лозина") not in s for s in shown)
