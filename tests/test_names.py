"""Full-name variants shared by validation (ADR-010) and the leak scanner (R-04)."""

from __future__ import annotations

from kinship.names import fold, full_names


def test_fold_ignores_case_yo_and_spacing():
    assert fold("  ПЁТР   вересков ") == "петр вересков"
    assert fold("Pyotr VERESKOV") == "pyotr vereskov"


def test_full_names_are_given_plus_surname_and_the_rendered_patronymic_form():
    person = {
        "names": [
            {"lang": "ru", "type": "birth", "given": "Анна", "surname": "Сомова"},
            {
                "lang": "ru",
                "type": "married",
                "given": "Анна",
                "patronymic": "Ивановна",
                "surname": "Верескова",
            },
            {"lang": "en", "type": "married", "given": "Anna", "surname": "Vereskova"},
            {"lang": "ru", "type": "variant", "given": "Анюта"},
            {"lang": "ru", "type": "variant", "surname": "Сомова"},
        ]
    }
    assert full_names(person) == {
        "анна сомова",
        "анна верескова",
        "анна ивановна верескова",
        "anna vereskova",
    }
