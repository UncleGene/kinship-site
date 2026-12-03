"""`kinship import gedcom` names (R-22, ADR-066): decided name forms, documented
patronymics, and the Russian rules run through the config, on invented names."""

from __future__ import annotations

import pytest
from test_import_gedcom import DEAD, EN, RU, imported, people, setup

from kinship.importer import ImportFailure, import_gedcom
from kinship.validate import load_bundle


def names(bundle, pid):
    return people(bundle)[pid]["names"]


def test_name_overrides_replace_add_and_order(tmp_path):
    overrides = {
        "@I1@": [
            {"lang": "en", "type": "variant", "given": "Vanya"},
            {
                "lang": "ru",
                "type": "birth",
                "given": "Иван",
                "patronymic": "Петрович",
                "surname": "Тестов",
            },
        ],
        "P1": [{"lang": "en", "type": "variant", "given": "Vera"}],
    }
    extra = [{"id": "P1", "names": [{"lang": "en", "type": "birth", "given": "Vera"}]}]
    bundle = imported(tmp_path, name_overrides=overrides, extra_persons=extra)
    i1 = names(bundle, "I1")
    assert [n for n in i1 if n["lang"] == "ru"] == [overrides["@I1@"][1]]  # the tree's replaced
    assert i1[0]["type"] == "birth" and i1[-1] == overrides["@I1@"][0]
    assert {"lang": "en", "type": "variant", "given": "Vera"} in names(bundle, "P1")


def test_documented_patronymics_and_conflicts(tmp_path):
    ru = RU.replace("1 NAME Пётр /Тестов/", "1 NAME Пётр Лазарев /Тестов/")
    out = tmp_path / "bundle"
    summary = import_gedcom(
        setup(
            tmp_path,
            ru=ru,
            status_overrides=DEAD,
            patronymics={"I1": {"ru": ["Петрович", "Петров"]}, "I3": {"ru": "Иванович"}},
        ),
        out,
    )
    assert summary["documented_patronymics"] == ["I1", "I3"]
    assert summary["patronymic_conflicts"] == [
        "I3 ru: tree given name 'Пётр Лазарев' holds a patronymic, documented Иванович"
    ]
    bundle = load_bundle(out)
    i1 = [n for n in names(bundle, "I1") if n["lang"] == "ru"]
    assert i1[0]["patronymic"] == "Петрович"
    assert {
        "lang": "ru",
        "given": "Иван",
        "surname": "Тестов",
        "type": "variant",
        "patronymic": "Петров",
    } in i1
    i3 = next(n for n in names(bundle, "I3") if n["lang"] == "ru")
    assert (i3["given"], i3["patronymic"]) == ("Пётр", "Иванович")


def test_russian_rules_through_the_config(tmp_path):
    en = EN.replace("1 NAME Petr /Testov/", "1 NAME Petr")
    ru = RU.replace("1 NAME Пётр /Тестов/", "1 NAME Пётр").replace(
        "1 NAME Анна /Тестова/", "1 NAME Анна Ивановна /Тестов/"
    )
    out = tmp_path / "bundle"
    summary = import_gedcom(
        setup(
            tmp_path,
            en=en,
            ru=ru,
            status_overrides=DEAD,
            split_patronymics=["ru"],
            feminine_surnames=["ru"],
            infer_surnames=["father_to_child"],
            surname_bases=["ru", "en"],
        ),
        out,
    )
    assert summary["split_patronymics"] == ["I2"]
    assert summary["feminised_surnames"] == ["I2"]
    assert summary["inferred_surnames"] == ["I3"]  # Petr from his father Boris (F2)
    assert summary["surname_bases"] == ["I2"]
    bundle = load_bundle(out)
    anna = next(n for n in names(bundle, "I2") if n["lang"] == "ru" and n["type"] == "birth")
    assert anna == {
        "lang": "ru",
        "type": "birth",
        "given": "Анна",
        "patronymic": "Ивановна",
        "surname": "Тестова",
        "surname_base": "Тестов",
    }
    assert {n["lang"]: n.get("surname") for n in names(bundle, "I3")} == {
        "en": "Testov",
        "ru": "Тестов",
    }


@pytest.mark.parametrize(
    "cfg, message",
    [
        (
            {"name_overrides": {"I9": [{"lang": "en", "type": "birth", "given": "X"}]}},
            "unknown person",
        ),
        (
            {"name_overrides": {"I1": [{"lang": "de", "type": "birth", "given": "X"}]}},
            "language not in",
        ),
        (
            {"name_overrides": {"I1": [{"lang": "en", "type": "birth", "given": ""}]}},
            "empty name part",
        ),
        (
            {"name_overrides": {"I1": [{"lang": "en", "type": "birth", "patronymic": "X"}]}},
            "needs given name or surname",
        ),
        (
            {
                "name_overrides": {
                    "I1": [{"lang": "en", "type": "variant", "given": "V", "surname_base": "T"}]
                }
            },
            "surname_base needs a surname",
        ),
        ({"patronymics": {"I9": {"ru": "Иванович"}}}, "patronymics: unknown person"),
        ({"transliterate": {"from": "en", "to": "ru"}}, "only ru -> en"),
    ],
)
def test_bad_name_options_stop_the_import(tmp_path, cfg, message):
    out = tmp_path / "bundle"
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, **cfg), out)
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()
