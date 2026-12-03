"""R-13 date, name and place formatting in Russian and English."""

from __future__ import annotations

import pytest

from kinship.fmt import (
    Localized,
    date_sort_key,
    format_date,
    format_name,
    format_place,
    pick,
    sort_key,
)

ORDER = ["ru", "en"]


@pytest.mark.parametrize(
    ("date", "ru", "en"),
    [
        ({"text": "1921", "quality": "exact", "from": "1921"}, "1921", "1921"),
        ({"text": "-", "quality": "exact", "from": "1850-03"}, "март 1850", "March 1850"),
        (
            {"text": "-", "quality": "exact", "from": "1850-03-14"},
            "14 марта 1850",
            "14 March 1850",
        ),
        ({"text": "-", "quality": "about", "from": "1880"}, "около 1880", "about 1880"),
        ({"text": "-", "quality": "about", "from": "1880-05"}, "около мая 1880", "about May 1880"),
        (
            {"text": "-", "quality": "estimated", "from": "1880"},
            "ориентировочно 1880",
            "estimated 1880",
        ),
        ({"text": "-", "quality": "before", "to": "1860"}, "до 1860", "before 1860"),
        (
            {"text": "-", "quality": "before", "to": "1860-01"},
            "до января 1860",
            "before January 1860",
        ),
        (
            {"text": "-", "quality": "after", "from": "1905-11-07"},
            "после 7 ноября 1905",
            "after 7 November 1905",
        ),
        (
            {"text": "-", "quality": "between", "from": "1890", "to": "1895"},
            "между 1890 и 1895",
            "between 1890 and 1895",
        ),
        (
            {"text": "-", "quality": "between", "from": "1890-03", "to": "1895-05"},
            "между мартом 1890 и маем 1895",
            "between March 1890 and May 1895",
        ),
    ],
)
def test_gregorian_dates_in_both_languages(date, ru, en):
    assert format_date(date, "ru") == ru
    assert format_date(date, "en") == en


def test_julian_date_shows_as_written_and_gregorian():
    date = {
        "text": "2 March 1850 (Julian)",
        "quality": "exact",
        "from": "1850-03-14",
        "calendar": "julian",
        "julian": {"from": "1850-03-02"},
    }
    assert format_date(date, "ru") == "2 марта 1850 по ст. ст. (14 марта 1850 по н. ст.)"
    assert format_date(date, "en") == "2 March 1850 O.S. (14 March 1850 N.S.)"


def test_julian_between_keeps_both_bounds():
    date = {
        "text": "-",
        "quality": "between",
        "from": "1890-01-13",
        "to": "1890-01-20",
        "calendar": "julian",
        "julian": {"from": "1890-01-01", "to": "1890-01-08"},
    }
    assert format_date(date, "en") == (
        "between 1 January 1890 and 8 January 1890 O.S. "
        "(between 13 January 1890 and 20 January 1890 N.S.)"
    )


def test_julian_calendar_without_as_written_bounds_marks_gregorian():
    date = {"text": "-", "quality": "exact", "from": "1850-03-14", "calendar": "julian"}
    assert format_date(date, "ru") == "14 марта 1850 по н. ст."
    assert format_date(date, "en") == "14 March 1850 N.S."


def test_julian_bounds_missing_a_needed_bound_fall_back_to_gregorian():
    date = {
        "text": "-",
        "quality": "between",
        "from": "1890",
        "to": "1895",
        "calendar": "julian",
        "julian": {"from": "1890"},
    }
    assert format_date(date, "en") == "between 1890 and 1895 N.S."


def test_text_only_date_is_shown_verbatim():
    assert format_date({"text": "в царствование Николая I"}, "en") == "в царствование Николая I"


def test_partial_year_is_never_shown_as_a_full_date():
    shown = format_date({"text": "-", "quality": "about", "from": "1890"}, "en")
    assert "January" not in shown and "01" not in shown


def test_name_with_patronymic():
    name = {"lang": "ru", "type": "birth", "given": "Иван", "patronymic": "Петрович"}
    assert format_name({**name, "surname": "Вересков"}) == "Иван Петрович Вересков"


def test_name_with_only_a_surname_or_only_a_given_name():
    assert format_name({"lang": "ru", "type": "married", "surname": "Лозина"}) == "Лозина"
    assert format_name({"lang": "en", "type": "birth", "given": "Olga"}) == "Olga"


def test_pick_prefers_the_page_language_then_the_manifest_order():
    assert pick({"ru": "мельник", "en": "miller"}, "en", ORDER) == Localized("miller", "en")
    assert pick({"ru": "мельник"}, "en", ORDER) == Localized("мельник", "ru")
    assert pick({"de": "Müller"}, "en", ORDER) == Localized("Müller", "de")


def test_place_shows_modern_name_when_it_differs():
    place = {
        "text": {"ru": "село Ольховка", "en": "Olkhovka village"},
        "modern": {"ru": "Ольховка", "en": "Olkhovka"},
    }
    assert format_place(place, "en", ORDER) == (
        Localized("Olkhovka village", "en"),
        Localized("Olkhovka", "en"),
    )


def test_place_without_modern_name_or_with_the_same_name():
    assert format_place({"text": {"ru": "Тверь"}}, "ru", ORDER) == (Localized("Тверь", "ru"), None)
    same = {"text": {"ru": "Тверь"}, "modern": {"ru": "Тверь"}}
    assert format_place(same, "ru", ORDER) == (Localized("Тверь", "ru"), None)


def test_russian_collation_puts_yo_right_after_ye():
    names = ["Жуков", "Ёлкин", "Елисеев", "ежов", "Абрамов"]
    assert sorted(names, key=sort_key) == ["Абрамов", "ежов", "Елисеев", "Ёлкин", "Жуков"]


def test_date_sort_key_uses_the_earliest_possible_bound():
    dates = [
        {"text": "-", "quality": "exact", "from": "1890-05"},
        {"text": "-", "quality": "before", "to": "1890"},
        {"text": "-", "quality": "between", "from": "1885", "to": "1895"},
        {"text": "-", "quality": "exact", "from": "1890"},
    ]
    assert [date_sort_key(d) for d in sorted(dates, key=date_sort_key)] == [
        "1885",
        "1890",
        "1890",
        "1890-05",
    ]


def test_date_without_bounds_sorts_last():
    assert date_sort_key({"text": "в молодости"}) > date_sort_key(
        {"text": "-", "quality": "exact", "from": "2099"}
    )
