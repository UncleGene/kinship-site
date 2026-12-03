"""Kinship labels relative to a root (R-11, ADR-017), on an invented family."""

from __future__ import annotations

from typing import NamedTuple

import pytest

from kinship.fmt import catalogue
from kinship.kinship import kinship_labels


class H(NamedTuple):
    partners: tuple[str, ...]
    children: tuple[str, ...]


SEX = {
    "GGGF": "male", "GGF": "male", "GGM": "female", "GF": "male", "GM": "female",
    "GU": "male", "GUW": "female", "GUC": "male", "GUCW": "female", "GUCC": "female",
    "F": "male", "M": "female", "F2": "female", "M2": "male", "U": "male", "UW": "female",
    "C": "male", "CW": "female", "CS": "male", "C2": "female",
    "ROOT": "male", "SIS": "female", "SH": "male", "N": "female", "HS": "female",
    "HB": "male", "UNK": "unknown", "W": "female", "S": "male", "SW": "female",
    "GS": "male", "D": "female", "WF": "male", "WM": "female", "WB": "male",
    "WBW": "female", "WEX": "male",
    "WGF": "male", "STRANGER": "male",
}  # fmt: skip
PERSONS = {pid: {"id": pid, "sex": sex} for pid, sex in SEX.items()}
FAMILY = [
    H(("GGGF",), ("GGF",)),
    H(("GGF", "GGM"), ("GF", "GU")),
    H(("GU", "GUW"), ("GUC",)),
    H(("GUC", "GUCW"), ("GUCC",)),
    H(("GF", "GM"), ("F", "U")),
    H(("U", "UW"), ("C", "C2")),
    H(("C", "CW"), ("CS",)),
    H(("F", "M"), ("ROOT", "SIS", "UNK")),
    H(("F", "F2"), ("HS",)),
    H(("M2", "M"), ("HB",)),
    H(("HB", "C2"), ()),  # a cousin married to a half-brother stays a cousin
    H(("SIS", "SH"), ("N",)),
    H(("ROOT", "W"), ("S", "D")),
    H(("S", "SW"), ("GS",)),
    H(("WGF",), ("WF",)),
    H(("WF", "WM"), ("W", "WB")),
    H(("WB", "WBW"), ()),
    H(("WEX", "W"), ()),  # the wife's earlier husband
]
EXPECTED = {  # pid: (Russian, English)
    "M": ("мать", "mother"),
    "F": ("отец", "father"),
    "GM": ("бабушка", "grandmother"),
    "GGF": ("прадед", "great-grandfather"),
    "GGGF": ("отец прадеда", "father of the great-grandfather"),
    "GU": ("двоюродный дед", "great-uncle"),
    "GUW": ("жена двоюродного деда", "wife of the great-uncle"),
    "GUC": ("двоюродный дядя", "first cousin once removed"),
    "GUCC": ("троюродная сестра", "second cousin"),
    "U": ("дядя", "uncle"),
    "UW": ("жена дяди", "wife of the uncle"),
    "C": ("двоюродный брат", "first cousin"),
    "C2": ("двоюродная сестра", "first cousin"),
    "CS": ("двоюродный племянник", "first cousin once removed"),
    "SIS": ("сестра", "sister"),
    "UNK": ("брат или сестра", "sibling"),
    "HS": ("единокровная сестра", "half-sister"),
    "HB": ("единоутробный брат", "half-brother"),
    "SH": ("зять", "brother-in-law"),
    "N": ("племянница", "niece"),
    "W": ("жена", "wife"),
    "S": ("сын", "son"),
    "D": ("дочь", "daughter"),
    "SW": ("невестка", "daughter-in-law"),
    "GS": ("внук", "grandson"),
    "WF": ("тесть", "father-in-law"),
    "WM": ("тёща", "mother-in-law"),
    "WB": ("шурин", "brother-in-law"),
    "WBW": ("жена шурина", "wife of the brother-in-law"),
    "WEX": ("муж жены", "husband of the wife"),
    "WGF": ("дед жены", "grandfather of the wife"),
    "GF": ("дед", "grandfather"),
    "GGM": ("прабабушка", "great-grandmother"),
    "F2": ("жена отца", "wife of the father"),
    "M2": ("муж матери", "husband of the mother"),
    "CW": ("жена двоюродного брата", "wife of the first cousin"),
    "GUCW": ("жена двоюродного дяди", "wife of the first cousin once removed"),
}


def labels(root: str, lang: str, family=FAMILY, persons=PERSONS) -> dict[str, str]:
    return kinship_labels(root, persons, family, catalogue(lang)["kinship"], persons)


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_labels_relative_to_a_male_root(lang):
    got = labels("ROOT", lang)
    want = {pid: pair[lang == "en"] for pid, pair in EXPECTED.items()}
    assert got == want  # the root and the unrelated stranger have no label


def test_female_root_has_her_husbands_family_terms():
    persons = {
        "R": {"sex": "female"},
        "HUSB": {"sex": "male"},
        "HM": {"sex": "female"},
        "HBRO": {"sex": "male"},
        "HSIS": {"sex": "female"},
    }
    family = [H(("R", "HUSB"), ()), H(("HM",), ("HUSB", "HBRO", "HSIS"))]
    assert labels("R", "ru", family, persons) == {
        "HUSB": "муж",
        "HM": "свекровь",
        "HBRO": "деверь",
        "HSIS": "золовка",
    }


def test_unknown_sex_takes_the_neutral_form():
    persons = {"R": {"sex": "male"}, "P": {"sex": "unknown"}, "K": {"sex": "unknown"}}
    family = [H(("P",), ("R",)), H(("R",), ("K",))]
    assert labels("R", "ru", family, persons) == {"P": "родитель", "K": "ребёнок"}
    assert labels("R", "en", family, persons) == {"P": "parent", "K": "child"}


def test_pedigree_collapse_takes_the_closest_relationship():
    # cousins' children married: their child is the root's grandchild and also a
    # more distant relative through the other side
    persons = {p: {"sex": "male"} for p in ("A", "R", "B", "C", "X", "G")}
    family = [H(("A",), ("R", "B")), H(("B",), ("C",)), H(("R",), ("X",)), H(("X", "C"), ("G",))]
    got = labels("R", "en", family, persons)
    assert got["G"] == "grandson" and got["C"] == "nephew" and got["X"] == "son"


def test_catalogues_label_the_same_terms():
    ru, en = catalogue("ru")["kinship"], catalogue("en")["kinship"]
    assert ru.keys() == en.keys()


def test_more_relations_and_edge_cases():
    persons = {p: {"sex": "male"} for p in ("A", "R", "SIB", "NEP", "GN", "C", "CO")}
    persons |= {"PU": {"sex": "unknown"}, "Q": {"sex": "female"}, "ONE": {"sex": "male"}}
    persons |= {"GGG": {"sex": "male"}, "GG": {"sex": "male"}}
    persons |= {"G": {"sex": "male"}, "FA": {"sex": "male"}, "GGU": {"sex": "male"}}
    family = [
        H(("GGG",), ("GG", "GGU")),  # GGU: a great-grandparent's brother
        H(("GG",), ("G",)),
        H(("G",), ("FA",)),
        H(("FA", "PU"), ("R", "SIB")),
        H(("PU", "Q"), ("A",)),  # half-sibling through a parent of unknown sex
        H(("FA",), ("ONE",)),  # a sibling with one known parent counts as full
        H(("SIB",), ("NEP",)),
        H(("NEP",), ("GN",)),
        H(("G",), ("U2",)),
        H(("U2",), ("C",)),
        H(("R", "C"), ()),  # a cousin married to the root is their spouse (ADR-031)
        H(("R", "CO"), ()),
    ]
    persons |= {"U2": {"sex": "male"}}
    got = labels("R", "ru", family, persons)
    assert got["GGU"] == "двоюродный прадед"
    assert got["A"] == "единокровный или единоутробный брат"
    assert got["ONE"] == "брат"
    assert got["GN"] == "внучатый племянник"
    assert got["C"] == "муж"
    assert got["CO"] == "муж"


def test_relatives_of_a_spouse_of_unknown_sex_are_composed():
    persons = {"R": {"sex": "male"}, "SP": {"sex": "unknown"}, "SPF": {"sex": "male"}}
    family = [H(("R", "SP"), ()), H(("SPF",), ("SP",))]
    assert labels("R", "ru", family, persons)["SPF"] == "отец супруга или супруги"
    assert labels("R", "en", family, persons)["SPF"] == "father of the spouse"


def test_a_parent_cycle_in_malformed_records_does_not_crash():
    # found by fuzzing: without the guard, the composed label finds no anchor and raises
    persons = {p: {"sex": "male"} for p in ("P0", "P1", "P2", "P3", "P4")}
    family = [
        H(("P1", "P3"), ("P2",)),
        H(("P2",), ("P1",)),
        H(("P1",), ("P1", "P4")),
        H(("P4",), ("P1", "P0")),
    ]
    got = labels("P0", "en", family, persons)
    assert got["P4"] == "father"


def test_labels_do_not_depend_on_the_order_they_are_asked_for():
    # R's wife C has another husband A, who has another partner B: B is two marriages away
    persons = {"R": {"sex": "male"}, "C": {"sex": "female"}}
    persons |= {"A": {"sex": "male"}, "B": {"sex": "female"}}
    family = [H(("R", "C"), ()), H(("A", "C"), ()), H(("A", "B"), ())]
    terms = catalogue("en")["kinship"]
    forward = kinship_labels("R", persons, family, terms, ["A", "B", "C"])
    backward = kinship_labels("R", persons, family, terms, ["C", "B", "A"])
    assert forward == backward == {"C": "wife", "A": "husband of the wife"}


class E(NamedTuple):
    partners: tuple[str, ...]
    children: tuple[str, ...]
    events: tuple[dict, ...]


def test_divorce_makes_spouse_and_in_law_labels_former():
    persons = {
        "R": {"sex": "female"},
        "X": {"sex": "male"},
        "S": {"sex": "male"},
        "SX": {"sex": "female"},
        "XF": {"sex": "male"},
        "W": {"sex": "male"},
    }
    divorce = ({"type": "divorce"},)
    family = [
        E(("R", "X"), ("S",), divorce),  # R's marriage to X ended
        E(("S", "SX"), (), divorce),  # her son's marriage ended
        E(("XF",), ("X",), ()),
        E(("R", "W"), (), ()),  # her current husband
    ]
    ru = labels("R", "ru", family, persons)
    assert ru["X"] == "бывший муж" and ru["W"] == "муж"
    assert ru["SX"] == "бывшая невестка"
    assert ru["XF"] == "бывший свёкор"
    assert labels("R", "en", family, persons)["SX"] == "former daughter-in-law"


def test_a_spouse_who_is_also_a_cousin_is_labelled_spouse():
    """The closest-relationship rule applies between relatives; one's own spouse is
    'spouse' even when also a first cousin (found on the real bundle, 2026-11-08)."""
    persons = {
        p: {"sex": s}
        for p, s in {"G": "male", "A": "male", "B": "female", "R": "male", "C": "female"}.items()
    }
    family = [
        E(("G",), ("A", "B"), ()),  # brother and sister
        E(("A",), ("R",), ()),
        E(("B",), ("C",), ()),  # R and C are first cousins
        E(("R", "C"), (), ()),  # and married
    ]
    assert labels("R", "en", family, persons)["C"] == "wife"
    assert labels("C", "en", family, persons)["R"] == "husband"
    assert labels("R", "ru", family, persons)["C"] == "жена"


def test_a_divorced_spouse_who_is_also_a_cousin_is_a_former_spouse():
    persons = {
        p: {"sex": s}
        for p, s in {"G": "male", "A": "male", "B": "female", "R": "male", "C": "female"}.items()
    }
    family = [
        E(("G",), ("A", "B"), ()),
        E(("A",), ("R",), ()),
        E(("B",), ("C",), ()),
        E(("R", "C"), (), ({"type": "divorce"},)),
    ]
    assert labels("R", "en", family, persons)["C"] == "former wife"


def test_the_roots_wife_who_was_also_his_brothers_wife():
    persons = {
        p: {"sex": s}
        for p, s in {"F": "male", "R": "male", "B": "male", "W": "female", "K": "male"}.items()
    }
    family = [
        E(("F",), ("R", "B"), ()),  # brothers
        E(("B", "W"), ("K",), ()),  # W was the brother's wife first
        E(("R", "W"), (), ()),  # then the root's
    ]
    got = labels("R", "en", family, persons)
    assert got["W"] == "wife" and got["K"] == "nephew"
