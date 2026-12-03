"""ADR-054: the findings page grouped by branch first, research weeks inside each branch;
summaries naming no shown branch in a whole-week block above the branches."""

from __future__ import annotations

from pages import built, page
from synthetic import add_roots


def section(html: str, anchor: str) -> str:
    start = html.index(f'id="{anchor}"')
    end = html.find('<section class="line"', start + 1)
    return html[start : end if end > 0 else len(html)]


def summary(nid: str, roots: list[str] | None, visibility: str = "family") -> dict:
    n = {
        "id": nid,
        "title": {"ru": f"Сводка {nid}", "en": f"Summary {nid}"},
        "text": {"ru": f"Текст {nid}.", "en": f"Text {nid}."},
        "persons": ["I1"],
        "documents": ["D1"],
        "week_of": "2026-11-09",
        "found_on": "2026-11-15",
        "visibility": visibility,
    }
    if roots:
        n["roots"] = roots
    return n


def with_summaries(*narratives: dict):
    def mutate(data, files):
        add_roots(data)
        data["narratives.json"].extend(narratives)
        data["manifest.json"]["counts"]["narratives"] += len(narratives)

    return mutate


def test_a_branch_holds_its_own_weeks_newest_first(tmp_path):
    html = page(built(tmp_path, add_roots), "/family/en/findings/")
    first, second = section(html, "line-1"), section(html, "line-2")
    week = first[first.index('id="line-1-week-2026-11-09"') :]
    assert "/family/en/person/I1/" in week  # I1, found 9 November, in the Vereskov branch
    assert "/family/en/person/I1/" not in second.split("<details")[0]
    assert html.index('id="line-1"') < html.index('id="line-1-week-2026-11-09"')


def test_a_summary_with_no_branch_sits_in_the_whole_week_block(tmp_path):
    html = page(built(tmp_path, add_roots), "/family/en/findings/")
    whole = html[html.index('id="weeks"') : html.index('id="branches"')]
    assert 'id="finding-N6"' in whole  # the week of 2 November names no root
    assert "/family/en/person/" not in whole  # summaries only, people sit in their branch


def test_a_branch_summary_shows_in_each_of_its_branches_only(tmp_path):
    site = built(tmp_path, with_summaries(summary("N9", ["I4"]), summary("N10", ["I4", "I5"])))
    html = page(site, "/family/en/findings/")
    first, second = section(html, "line-1"), section(html, "line-2")
    assert "Summary N9" in first and "Summary N9" not in second
    assert "Summary N10" in first and "Summary N10" in second
    whole = html[html.index('id="weeks"') : html.index('id="branches"')]
    assert "Summary N9" not in whole and "Summary N10" not in whole


def test_undated_marked_people_follow_the_weeks_in_their_branch(tmp_path):
    def undated(data, files):
        add_roots(data)
        next(p for p in data["persons.json"] if p["id"] == "I1").pop("found_on")

    html = page(built(tmp_path, undated), "/family/en/findings/")
    first = section(html, "line-1")
    assert first.rindex("/family/en/person/I1/") > first.rindex('class="week"')  # after them


def test_the_home_page_labels_each_summary_with_its_branch(tmp_path):
    site = built(tmp_path, with_summaries(summary("N9", ["I4"], "public")))
    home = page(site, "/en/")
    week = home[home.index('class="week"') :]
    week = week[: week.index("</section>")]
    assert "Summary N9" in week
    assert '<a href="/en/findings/#line-1-week-2026-11-09">' in week  # its branch's week


def test_a_dated_record_in_an_otherwise_quiet_line_is_not_lost(tmp_path):
    """Without roots, a founder line with no marked person still holds a person's dated
    confirmation: the record shows once, in its week (ADR-045, ADR-054)."""

    def quiet_line(data, files):
        for pid, given, sex in (
            ("I20", "Gleb", "male"),
            ("I21", "Vera", "female"),
            ("I22", "Ilya", "male"),
        ):
            data["persons.json"].append(
                {
                    "id": pid,
                    "names": [
                        {"lang": "ru", "type": "birth", "given": given, "surname": "Tikhov"},
                        {"lang": "en", "type": "birth", "given": given, "surname": "Tikhov"},
                    ],
                    "sex": sex,
                    "events": [
                        {
                            "type": "birth",
                            "date": {"text": "1860", "quality": "exact", "from": "1860"},
                        }
                    ],
                    "visibility": "public",
                }
            )
        data["families.json"].append(
            {"id": "F9", "partners": ["I20", "I21"], "children": ["I22"], "visibility": "public"}
        )
        data["evidence.json"].append(
            {
                "id": "C9",
                "text": {"ru": "Вера подтверждена.", "en": "Vera confirmed."},
                "persons": ["I21"],
                "status": "corroborated",
                "documents": ["D1"],
                "research": "confirmed",
                "found_on": "2026-11-09",
                "visibility": "public",
            }
        )
        counts = data["manifest.json"]["counts"]
        counts["persons"] += 3
        counts["families"] += 1
        counts["claims"] += 1

    site = built(tmp_path, quiet_line)
    for url in ("/en/findings/", "/family/en/findings/"):
        assert page(site, url).count("Vera confirmed.") == 1, url
