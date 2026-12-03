"""A child's birth on each parent's page, and a child's death and burial when the child
died under 18 (maintainer, 2026-11-18): a page is the person's biography."""

from __future__ import annotations

import re

from pages import built, page


def head(html: str) -> str:
    """The folded other facts at the top of a person page."""
    more = html[html.index('<details class="more-facts">') :]
    return more[: more.index("</details>")]


def rows(html: str) -> list[str]:
    return [re.sub(r"<[^>]+>", "", dt) for dt in re.findall(r"<dt>(.*?)</dt>", head(html))]


def child(pid: str, born: dict, *more: dict) -> dict:
    return {
        "id": pid,
        "names": [
            {"lang": "ru", "type": "birth", "given": "Фёдор", "surname": "Вересков"},
            {"lang": "en", "type": "birth", "given": "Fyodor", "surname": "Vereskov"},
        ],
        "sex": "male",
        "events": [{"type": "birth", "date": born}, *more],
        "visibility": "public",
    }


def exact(year: str) -> dict:
    return {"text": year, "quality": "exact", "from": year}


def with_children(*children: dict):
    def mutate(data, files):
        data["persons.json"].extend(children)
        data["manifest.json"]["counts"]["persons"] += len(children)
        f1 = next(f for f in data["families.json"] if f["id"] == "F1")
        f1["children"] += [c["id"] for c in children]

    return mutate


def test_a_parent_page_lists_each_child_birth_in_both_languages(tmp_path):
    site = built(tmp_path)
    assert "Birth of son (Ivan Vereskov)" in rows(page(site, "/family/en/person/I1/"))
    assert "Рождение сына (Иван Петрович Вересков)" in rows(page(site, "/family/person/I2/"))
    assert "Birth of son (Ivan Vereskov)" in rows(page(site, "/en/person/I1/"))  # public child


def test_a_child_who_died_young_shows_death_and_burial_on_the_parent_page(tmp_path):
    burial = {"type": "burial", "date": exact("1890")}
    young = child("I8", exact("1885"), {"type": "death", "date": exact("1890")}, burial)
    site = built(tmp_path, with_children(young))
    facts = rows(page(site, "/family/en/person/I1/"))
    assert "Birth of son (Fyodor Vereskov)" in facts
    assert "Death of son (Fyodor Vereskov)" in facts
    assert "Burial of son (Fyodor Vereskov)" in facts


def test_a_grown_child_death_or_a_vague_age_stays_off_the_parent_page(tmp_path):
    grown = child("I8", exact("1885"), {"type": "death", "date": exact("1903")})
    vague = child(
        "I9",
        {"text": "about 1885", "quality": "about", "from": "1885"},
        {"type": "burial", "date": exact("1890")},
    )
    after = child(
        "I10",
        exact("1885"),
        {"type": "death", "date": {"text": "after 1890", "quality": "after", "from": "1890"}},
    )
    site = built(tmp_path, with_children(grown, vague, after))
    facts = rows(page(site, "/family/en/person/I1/"))
    assert [f for f in facts if f.startswith(("Death of", "Burial of"))] == []
    assert "Death of son (Ivan Vereskov)" not in facts  # I3 died at about 61


def test_seventeen_is_young_and_eighteen_is_not(tmp_path):
    seventeen = child(
        "I8",
        {"text": "1885", "quality": "exact", "from": "1885-06-01"},
        {"type": "death", "date": {"text": "1903", "quality": "exact", "from": "1903-05-31"}},
    )
    eighteen = child(
        "I9",
        {"text": "1885", "quality": "exact", "from": "1885-06-01"},
        {"type": "death", "date": {"text": "1903", "quality": "exact", "from": "1903-06-01"}},
    )
    facts = rows(page(built(tmp_path, with_children(seventeen, eighteen)), "/family/en/person/I1/"))
    assert [f for f in facts if f.startswith("Death of")] == ["Death of son (Fyodor Vereskov)"]
    assert sum(f.startswith("Birth of son (Fyodor") for f in facts) == 2


def test_an_earlier_birth_version_keeps_a_death_from_being_proven_young(tmp_path):
    older = child("I8", exact("1885"), {"type": "death", "date": exact("1900")})
    older["events"].append(
        {"type": "birth", "date": exact("1880"), "status": "conflicting"}  # 20 at death
    )
    facts = rows(page(built(tmp_path, with_children(older)), "/family/en/person/I1/"))
    assert [f for f in facts if f.startswith("Death of")] == []


def test_an_exact_young_death_shows_a_vaguely_dated_burial_too(tmp_path):
    young = child(
        "I8",
        exact("1885"),
        {"type": "death", "date": exact("1890")},
        {"type": "burial", "date": {"text": "about 1890", "quality": "about", "from": "1890"}},
    )
    facts = rows(page(built(tmp_path, with_children(young)), "/family/en/person/I1/"))
    assert "Death of son (Fyodor Vereskov)" in facts
    assert "Burial of son (Fyodor Vereskov)" in facts


def test_before_and_between_bound_a_death_and_a_before_birth_proves_nothing(tmp_path):
    before = child(
        "I8",
        exact("1885"),
        {"type": "death", "date": {"text": "before 1895", "quality": "before", "to": "1895"}},
    )
    between = child(
        "I9",
        exact("1886"),
        {
            "type": "death",
            "date": {"text": "1890–1910", "quality": "between", "from": "1890", "to": "1910"},
        },
    )
    unbounded = child(
        "I10",
        {"text": "before 1885", "quality": "before", "to": "1885"},
        {"type": "death", "date": exact("1890")},
    )
    facts = rows(
        page(built(tmp_path, with_children(before, between, unbounded)), "/family/en/person/I1/")
    )
    assert [f for f in facts if f.startswith("Death of")] == ["Death of son (Fyodor Vereskov)"]


def test_a_daughter_and_a_child_of_unknown_sex_in_russian(tmp_path):
    daughter, unknown = child("I8", exact("1885")), child("I9", exact("1887"))
    daughter["sex"] = "female"
    unknown["sex"] = "unknown"
    facts = rows(page(built(tmp_path, with_children(daughter, unknown)), "/family/person/I1/"))
    assert "Рождение дочери (Фёдор Вересков)" in facts
    assert "Рождение ребёнка (Фёдор Вересков)" in facts
