"""Narratives rendered as findings (ADR-013, ADR-022); research marks by founder line
(ADR-041)."""

from __future__ import annotations

import re

from pages import Page, built, page


def test_public_findings_on_person_document_and_index_pages(tmp_path):
    site = built(tmp_path)
    person = page(site, "/person/I1/")
    # ADR-071: narratives no longer shown on person pages; they remain on document and index pages
    assert "Пётр держал мельницу." not in person
    assert "Пётр держал мельницу." in page(site, "/document/D1/")
    index = page(site, "/findings/")
    assert "Мельница" in index and "О селе Ольховка." in index  # N3 refers to nobody
    assert "Семья переехала." not in index  # N2 refers to the family-only I4
    assert "/findings/" in Page(page(site, "/")).hrefs()


def test_family_area_shows_every_finding(tmp_path):
    site = built(tmp_path)
    # ADR-071: branch narratives are not on person pages; personal letters (readers) are
    # N2 is a branch narrative (persons, no readers): not on I4's page
    assert "Семья переехала." not in page(site, "/family/person/I4/")
    index = page(site, "/family/en/findings/")
    for title in ("The mill", "The move", "The village"):
        assert title in index


def no_narratives(data, files):
    del data["narratives.json"]
    data["manifest.json"]["counts"].pop("narratives", None)


def test_no_findings_page_without_narratives_or_marks(tmp_path):
    def none(data, files):
        no_narratives(data, files)
        for record in (*data["persons.json"], *data["evidence.json"]):
            record.pop("research", None)

    site = built(tmp_path, none)
    assert not (site / "findings").exists() and "/findings/" not in page(site, "/")


def test_marked_people_are_grouped_by_founder_line(tmp_path):
    def marks(data, files):
        no_narratives(data, files)  # the page exists for the marks alone
        persons = {p["id"]: p for p in data["persons.json"]}
        persons["I3"]["research"] = "new"  # a descendant of the founders I1 and I2
        persons["I6"]["research"] = "new"  # a public parent whose child is not public

    site = built(tmp_path, marks)
    html = page(site, "/en/findings/")
    assert "/en/findings/" in Page(page(site, "/en/")).hrefs()
    groups = html[html.index('id="branches"') :]
    assert "By family branch" in groups and "Where the family begins" not in groups
    line, other = groups.split("Other people")
    assert 'id="line-1"' in line and "/en/person/I1/" in line and "/en/person/I3/" in line
    assert "/en/person/I6/" in other and "/en/person/I6/" not in line
    # once as founder, then in each week of his finds: found 9, corrected about 3 November
    assert line.count('href="/en/person/I1/"') == 3
    assert "updated" in line  # I1's marked claim C1, under I1


def test_a_narrative_comes_first_in_its_line_and_is_named_on_the_home_page(tmp_path):
    site = built(tmp_path)
    html = page(site, "/findings/")
    line = html[html.index('id="line-1"') :]
    line = line[: line.index("</section>")]
    narrative, marked = line.index("Пётр держал мельницу."), line.index('class="marked"')
    assert narrative < marked  # N1, on I1: narratives first
    top = html[: html.index('id="branches"')]
    assert "О селе Ольховка." in top and "Пётр держал мельницу." not in top  # N3: nobody

    # without weekly summaries the home page keeps the findings teasers (ADR-051)
    def no_weeks(data, files):
        for n in data["narratives.json"]:
            n.pop("week_of", None)

    assert '<a href="/findings/#line-1">' in page(built(tmp_path / "plain", no_weeks), "/")


def person(base, pid, given, surname, en_given, en_surname, research=None):
    record = {
        **base,
        "id": pid,
        "names": [
            {"lang": "ru", "type": "birth", "given": given, "surname": surname},
            {"lang": "en", "type": "birth", "given": en_given, "surname": en_surname},
        ],
    }
    record.pop("research", None)
    if research:
        record["research"] = research
    return record


def test_a_person_of_two_lines_is_listed_in_both_and_a_narrative_linked_from_the_other(
    tmp_path,
):
    """I3 (founders I1 and I2) marries I7, daughter of a second founder I8; their child
    I9 descends from both lines. A narrative about I7, I8 and I9 is written out in the
    second line, which holds all three, and linked from the first."""

    def merge(data, files):
        persons = data["persons.json"]
        base = next(p for p in persons if p["id"] == "I3")
        persons += [
            person(base, "I7", "Ольга", "Лозина", "Olga", "Lozina"),
            person(base, "I8", "Павел", "Лозин", "Pavel", "Lozin"),
            person(base, "I9", "Пётр", "Вересков", "Pyotr", "Vereskov", "new"),
        ]
        data["families.json"] += [
            {"id": "F8", "partners": ["I8"], "children": ["I7"], "visibility": "public"},
            {"id": "F9", "partners": ["I3", "I7"], "children": ["I9"], "visibility": "public"},
        ]
        data["narratives.json"].append(
            {
                "id": "N9",
                "title": {"ru": "Лозины", "en": "The Lozins"},
                "text": {"ru": "Род Лозиных.", "en": "The Lozin family."},
                "persons": ["I7", "I8", "I9"],
                "documents": [],
                "kind": "finding",
                "visibility": "public",
            }
        )
        counts = data["manifest.json"]["counts"]
        counts["persons"] += 3
        counts["families"] += 2
        counts["narratives"] += 1

    site = built(tmp_path, merge)
    html = page(site, "/findings/")
    first = html[html.index('id="line-1"') :]
    first, second = first[: first.index('id="line-2"')], first[first.index('id="line-2"') :]
    for line in (first, second):  # in both lines' lists of marked people
        assert "/person/I9/" in line[line.index('class="marked"') :]
    assert "Род Лозиных." in second and "Род Лозиных." not in first
    assert 'href="/findings/#finding-N9"' in first  # linked from the other line


def test_a_marked_person_sharing_no_record_with_a_line_stays_apart(tmp_path):
    def alone(data, files):
        base = next(p for p in data["persons.json"] if p["id"] == "I3")
        data["persons.json"].append(
            person(base, "I7", "Фёдор", "Ракитин", "Fyodor", "Rakitin", "new")
        )
        data["manifest.json"]["counts"]["persons"] += 1

    site = built(tmp_path, alone)
    html = page(site, "/findings/")
    other = html[html.index('id="other"') :]
    assert "/person/I7/" in other and "/person/I7/" not in html[: html.index('id="other"')]


def confirmed(data, files):
    """A public claim confirming what the tree says about I2, the founder's wife (ADR-044)."""
    data["evidence.json"].append(
        {
            "id": "C9",
            "text": {"ru": "Анна была из Сомовых.", "en": "Anna was born a Somova."},
            "persons": ["I2"],
            "status": "corroborated",
            "documents": ["D1"],
            "research": "confirmed",
            "found_on": "2026-11-09",
            "visibility": "public",
        }
    )
    data["manifest.json"]["counts"]["claims"] += 1


def test_a_confirmed_claim_is_labelled_but_is_no_finding(tmp_path):
    site = built(tmp_path, confirmed)
    assert '<span class="tag">подтверждает известное</span>' in page(site, "/person/I2/")
    for findings in ("/findings/", "/family/findings/"):  # in its week only (ADR-045)
        html = page(site, findings)
        week = html[html.index('id="line-1-week-2026-11-09"') :]
        week = week[: week.index("</section>")]  # its week inside the branch (ADR-054)
        assert "Анна была из Сомовых." in week.split("Подтверждает известное")[1]
        assert html.count("Анна была из Сомовых.") == 1
    html = page(site, "/family/person/I1/")  # I2 is on I1's tree
    panel = html[html.index('id="panel"') : html.index("</aside>")]
    legend = panel[panel.index('<p class="legend">') : panel.index("</p>")]
    assert re.findall(r'tag-(\w+)">[^<]+</span> (\d+)', legend)[0] == ("new", "1")  # I1 only


def test_confirmed_marks_alone_make_no_findings_page(tmp_path):
    def only_confirmed(data, files):
        no_narratives(data, files)
        for record in (*data["persons.json"], *data["evidence.json"]):
            record.pop("research", None)
        confirmed(data, files)

    site = built(tmp_path, only_confirmed)
    assert not (site / "findings").exists() and not (site / "family" / "findings").exists()


def weeks_of(html: str) -> str:
    return html[html.index('id="weeks"') : html.index('id="branches"')]


def test_dated_findings_come_by_week_inside_their_line_newest_first(tmp_path):
    """ADR-045, ADR-054: I1 found on 9 November (new) and C1 corrected about 3 November
    (approximate), each in its week inside I1's line, earlier weeks folded; the summary of
    the week of 2 November names no branch, so it sits in the whole-week block."""
    site = built(tmp_path)
    html = page(site, "/en/findings/")
    line = html[html.index('id="line-1"') :]
    latest, older = line.split('<details class="older">', 1)
    assert 'id="line-1-week-2026-11-09"' in latest and "Week of 9 November 2026" in latest
    assert "found 9 November 2026" in latest and "tag-new" in latest
    assert "Earlier weeks (1)" in older and 'id="line-1-week-2026-11-02"' in older
    assert "found on or after 3 November 2026" in older and "Pyotr was born in 1850." in older
    whole = weeks_of(html)
    assert 'id="week-2026-11-02"' in whole and 'id="finding-N7"' in whole
    assert html.count('id="finding-N7"') == 1
    family = page(site, "/family/findings/")
    assert family.count('id="finding-N6"') == 1 and "найдено не раньше 3 ноября 2026" in family


def test_an_undated_finding_shows_by_branch_only(tmp_path):
    def undated(data, files):
        data["evidence.json"][0].pop("found_on")  # C1
        data["evidence.json"][0].pop("found_on_quality")

    html = page(built(tmp_path, undated), "/en/findings/")
    assert "Pyotr was born in 1850." not in weeks_of(html)
    assert "Pyotr was born in 1850." in html[html.index('id="branches"') :]


def test_no_week_section_without_dates(tmp_path):
    def undated(data, files):
        for file in ("persons.json", "evidence.json", "narratives.json"):
            for record in data[file]:
                for field in ("found_on", "found_on_quality", "week_of", "public_version_of"):
                    record.pop(field, None)

    html = page(built(tmp_path, undated), "/en/findings/")
    assert 'id="weeks"' not in html and 'id="branches"' in html
