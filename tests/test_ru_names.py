"""Russian naming rules of the importer (R-22, ADR-066), on invented names."""

from __future__ import annotations

import pytest

from kinship import ru_names as rn


def person(pid, sex, given, surname=None, lang="ru"):
    n = {"lang": lang, "type": "birth", "given": given}
    if surname:
        n["surname"] = surname
    return {"id": pid, "sex": sex, "names": [n]}


def test_transliteration():
    assert rn.translit_ru("Хаим-Нохим Щёлкин") == "Khaim-Nokhim Shchyolkin"
    assert rn.translit_ru("ТЕСТОВ Юлия") == "TESTOV Yuliya"
    assert rn.translit_ru("Подъячий Ильич") == "Podyachiy Ilich"


def test_gender_forms():
    f = rn.surname_for
    assert f("Тестов", "female", "male") == "Тестова"
    assert f("Шаблонская", "male", "female") == "Шаблонский"
    assert f("Пробинер", "female", "male") == "Пробинер"
    assert (f("Testov", "female", "male"), f("Probova", "male", "female")) == ("Testova", "Probov")
    assert f("Тестов", "unknown", "male") is None  # gendered surname, sex unknown
    assert f("Пробинович", "unknown", "male") == "Пробинович"
    assert f("Пробин", "female", "male") == "Пробина"  # -ин declines for a woman
    assert f("Пробина", "male", "female") is None  # but not back
    for ambiguous in ("Probin", "Тестовой", "Пробный"):
        assert f(ambiguous, "female", "male") is None, ambiguous
    assert f("Пробин", "male", "male") == "Пробин"
    assert f("Лев", "female", "male") == "Лев"  # short stem: not the -ев suffix


def test_feminine_surnames():
    ps = [
        {
            "id": "W",
            "sex": "female",
            "names": [
                {"lang": "ru", "type": "married", "surname": "Тестов"},
                {"lang": "ru", "type": "birth", "surname": "Пробин"},
                {"lang": "en", "type": "married", "surname": "Testov"},
            ],
        },
        {
            "id": "X",
            "sex": "female",
            "names": [{"lang": "ru", "type": "birth", "surname": "Пробный"}],
        },
        {"id": "M", "sex": "male", "names": [{"lang": "ru", "type": "birth", "surname": "Тестов"}]},
    ]
    assert rn.feminine_surnames(ps, ["ru"]) == ["W"]
    assert [n["surname"] for n in ps[0]["names"]] == ["Тестова", "Пробина", "Testov"]
    assert ps[1]["names"][0]["surname"] == "Пробный"


def test_split_patronymics():
    ps = [
        {
            "id": "A",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Иван Петрович", "surname": "Тестов"},
                {"lang": "en", "type": "birth", "given": "Ivan Petrovich"},
            ],
        },
        {
            "id": "B",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Мира Пробова"},  # old style: kept
                {"lang": "ru", "type": "variant", "given": "Ильич"},  # nothing before it
                {"lang": "ru", "type": "birth", "given": "Анна Ивановна", "patronymic": "П"},
            ],
        },
    ]
    assert rn.split_patronymics(ps, ["ru"]) == ["A"]
    assert ps[0]["names"][0] == {
        "lang": "ru",
        "type": "birth",
        "given": "Иван",
        "patronymic": "Петрович",
        "surname": "Тестов",
    }
    assert ps[0]["names"][1]["given"] == "Ivan Petrovich"
    assert [n["given"] for n in ps[1]["names"]] == ["Мира Пробова", "Ильич", "Анна Ивановна"]


def test_inferred_surnames_follow_fathers_never_mothers():
    ps = [
        person("G", "male", "Абрам"),
        person("F", "male", "Лазарь"),
        person("M", "female", "Хана"),
        person("S", "male", "Арон", "Тестов"),
        person("D", "female", "Анна"),
    ]
    parents = {"F": ["G"], "S": ["F", "M"], "D": ["F", "M"]}
    children = {"G": ["F"], "F": ["S", "D"], "M": ["S", "D"]}
    filled = rn.infer_surnames(ps, parents, children, ["father_to_child", "children_to_father"])
    by = {p["id"]: p["names"][0].get("surname") for p in ps}
    assert by == {"G": "Тестов", "F": "Тестов", "M": None, "S": "Тестов", "D": "Тестова"}
    assert filled == ["D", "F", "G"]


def test_inference_stops_when_uncertain_or_off():
    ps = [
        person("F", "male", "Лев"),
        person("A", "male", "Ян", "Тестов"),
        person("B", "male", "Ян", "Пробин"),
    ]
    assert (
        rn.infer_surnames(ps, {"A": ["F"], "B": ["F"]}, {"F": ["A", "B"]}, ["children_to_father"])
        == []
    )
    assert rn.infer_surnames(ps, {}, {}, []) == []
    ps = [person("C", "female", "Анна"), person("F", "male", "Иван", "Тестов")]
    ps += [person("F2", "male", "Пётр", "Пробин")]
    assert rn.infer_surnames(ps, {"C": ["F", "F2"]}, {}, ["father_to_child"]) == []  # two fathers


def test_english_follows_the_russian_form():
    ps = [
        {
            "id": "F",
            "sex": "male",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Яков", "surname": "Пробин"},
                {"lang": "en", "type": "birth", "given": "Yakov", "surname": "Probin"},
            ],
        },
        {
            "id": "D",
            "sex": "female",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Ольга"},
                {"lang": "en", "type": "birth", "given": "Olga"},
            ],
        },
    ]
    rn.infer_surnames(ps, {"D": ["F"]}, {}, ["father_to_child"])
    assert [n["surname"] for n in ps[1]["names"]] == ["Пробина", "Probina"]


def test_transliterations_per_type_and_mislabelled():
    ps = [
        {
            "id": "A",
            "names": [
                {"lang": "en", "type": "birth", "given": "Anna", "surname": "Testova"},
                {"lang": "en", "type": "married", "surname": "Пробин"},
            ],
        },
        {"id": "B", "names": [{"lang": "ru", "type": "birth", "given": "Юлия"}]},
        {
            "id": "C",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Юлия"},
                {"lang": "en", "type": "birth", "given": "Julia"},
            ],
        },
    ]
    assert rn.add_transliterations(ps, "ru", "en") == 2
    assert {"lang": "ru", "type": "married", "surname": "Пробин"} in ps[0]["names"]
    assert {"lang": "en", "type": "married", "surname": "Probin"} in ps[0]["names"]
    assert {"lang": "en", "type": "birth", "given": "Yuliya"} in ps[1]["names"]
    assert [n["given"] for n in ps[2]["names"] if n["lang"] == "en"] == ["Julia"]
    with pytest.raises(rn.NameRuleError):
        rn.add_transliterations(ps, "uk", "en")


def test_surname_bases():
    ps = [
        {
            "id": "W",
            "sex": "female",
            "names": [
                {"lang": "ru", "type": "birth", "surname": "Тестова"},
                {"lang": "en", "type": "birth", "surname": "Testova"},
                {"lang": "ru", "type": "married", "surname": "Пробина"},  # ambiguous: left
                {"lang": "ru", "type": "variant", "surname": "Шаблонская", "surname_base": "Ш-Х"},
            ],
        },
        {"id": "M", "sex": "male", "names": [{"lang": "ru", "type": "birth", "surname": "Тестов"}]},
    ]
    assert rn.surname_bases(ps, ["ru", "en"])[0] == ["W"]
    assert [n.get("surname_base") for n in ps[0]["names"]] == ["Тестов", "Testov", None, "Ш-Х"]

    def man(i, s):
        return {"id": i, "sex": "male", "names": [{"lang": "en", "type": "birth", "surname": s}]}

    def woman(i, s):
        return {"id": i, "sex": "female", "names": [{"lang": "en", "type": "birth", "surname": s}]}

    ps = [
        man("M1", "Shablonsky"),
        man("M2", "Shablonsky"),
        man("M3", "Shablonskiy"),
        woman("W", "Shablonskaya"),
        man("R1", "Probayev"),
        woman("R2", "Probaeva"),
        man("X", "Shablonskikh"),
    ]
    ids, families = rn.surname_bases(ps, ["en"])
    assert ids == ["M3", "R2", "W"]  # men written differently get it too
    assert [p["names"][0].get("surname_base") for p in ps] == [
        None,
        None,
        "Shablonsky",
        "Shablonsky",
        None,
        "Probayev",
        None,
    ]
    assert families == {"en": {"Shablonsky": ["Shablonskiy"], "Probayev": ["Probaev"]}}
