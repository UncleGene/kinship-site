"""GEDCOM reading and dates for the importer (R-22), ported with the exporter's cases."""

from __future__ import annotations

import pytest

from kinship.gedcom import claim_date, convert_date, kids, latest_year, load, value


@pytest.mark.parametrize(
    "text, expected",
    [
        ("12 DEC 1916", {"text": "12 DEC 1916", "quality": "exact", "from": "1916-12-12"}),
        ("DEC 1916", {"text": "DEC 1916", "quality": "exact", "from": "1916-12"}),
        ("1916", {"text": "1916", "quality": "exact", "from": "1916"}),
        ("ABT 1900", {"text": "ABT 1900", "quality": "about", "from": "1900"}),
        ("EST 1900", {"text": "EST 1900", "quality": "estimated", "from": "1900"}),
        ("BEF 1849", {"text": "BEF 1849", "quality": "before", "to": "1849"}),
        ("AFT 1890", {"text": "AFT 1890", "quality": "after", "from": "1890"}),
        (
            "BET 1871 AND 1874",
            {"text": "BET 1871 AND 1874", "quality": "between", "from": "1871", "to": "1874"},
        ),
        ("sometime", {"text": "sometime"}),
        ("", None),
    ],
)
def test_gedcom_dates_convert(text, expected):
    assert convert_date(text) == expected


def test_a_julian_day_keeps_its_julian_form_and_gets_its_gregorian_bounds():
    assert convert_date("@#DJULIAN@ 12 DEC 1910") == {
        "text": "@#DJULIAN@ 12 DEC 1910",
        "calendar": "julian",
        "julian": {"from": "1910-12-12"},
        "quality": "exact",
        "from": "1910-12-25",
    }


def test_after_has_no_upper_bound():
    assert latest_year(convert_date("AFT 1890")) is None
    assert latest_year(convert_date("BET 1871 AND 1874")) == 1874
    assert latest_year(convert_date("sometime in 1880")) == 1880


def test_several_claim_dates_span_their_bounds():
    assert claim_date(["1871", "MAY 1874", "1872"]) == {
        "text": "1871; MAY 1874; 1872",
        "quality": "between",
        "from": "1871",
        "to": "1874-05",
    }
    assert claim_date("nothing datable") is None


def test_records_join_concatenated_lines(tmp_path):
    path = tmp_path / "t.ged"
    path.write_text(
        "\ufeff0 HEAD\n0 @I1@ INDI\n1 PLAC Upper\n2 CONC  Testovsk\n0 TRLR\n", encoding="utf-8"
    )
    person = load(path)["I1"]
    assert person["tag"] == "INDI"
    assert value(person, "PLAC") == "Upper Testovsk"
    assert kids(person, "BIRT") == []
