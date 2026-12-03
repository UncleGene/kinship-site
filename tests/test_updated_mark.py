"""A finding's mark, new or corrected, reads "new" or "updated" with its week while recent,
and the claim has no mark after (ADR-055). The fixture's newest find is 2026-11-10, so the
window opens on Monday 2026-10-19, three weeks before that find's week."""

from __future__ import annotations

import pytest

from pages import built, page

LABELS = {"corrected": ("updated", "обновлено"), "new": ("new", "новое")}
MARKS = pytest.mark.parametrize("research", sorted(LABELS))


def found(day: str | None, quality: str | None = None, research: str = "corrected"):
    def mutate(data, files):
        claim = next(c for c in data["evidence.json"] if c["id"] == "C1")  # about I1
        claim["research"] = research
        claim.pop("found_on_quality", None)
        claim.pop("found_on", None)
        if day:
            claim["found_on"] = day
        if quality:
            claim["found_on_quality"] = quality

    return mutate


def marks(site, lang: str = "en") -> str:
    prefix = "/en" if lang == "en" else ""
    html = page(site, f"{prefix}/person/I1/")
    return html[html.index('class="changes') :]


@MARKS
@pytest.mark.parametrize("day", ["2026-11-03", "2026-10-19"])
def test_a_recent_finding_shows_its_mark_with_its_week(tmp_path, day, research):
    site = built(tmp_path, found(day, research=research))
    en, ru = LABELS[research]
    monday = {"2026-11-03": ("2 November", "2 ноября"), "2026-10-19": ("19 October", "19 октября")}
    assert f">{en}, week of {monday[day][0]} 2026<" in marks(site)
    assert f">{ru}, неделя с {monday[day][1]} 2026<" in marks(site, "ru")


@MARKS
def test_an_older_finding_has_no_mark(tmp_path, research):
    site = built(tmp_path, found("2026-10-18", research=research))  # Sunday before the window
    en, ru = LABELS[research]
    assert f">{en}" not in marks(site) and f">{ru}" not in marks(site, "ru")
    assert "Pyotr was born in 1850." in marks(site)  # the claim itself stays


@MARKS
@pytest.mark.parametrize("day,quality", [("2026-10-01", "approximate"), (None, None)])
def test_a_finding_of_unknown_age_shows_its_mark_alone(tmp_path, day, quality, research):
    site = built(tmp_path, found(day, quality, research))
    en, ru = LABELS[research]
    assert f">{en}<" in marks(site) and "week of" not in marks(site)
    assert f">{ru}<" in marks(site, "ru")


def test_no_mark_names_the_tree(tmp_path):
    site = built(tmp_path, found("2026-11-03"))
    for lang, word in (("en", "tree"), ("ru", "древ")):
        tags = [s.split("<")[0] for s in marks(site, lang).split('class="tag')[1:]]
        assert tags and not any(word in t for t in tags), tags


def test_a_later_confirmation_moves_the_window(tmp_path):
    """Confirmations are research weeks too (ADR-044): a newer one ends an older label."""

    def later(data, files):
        found("2026-11-03")(data, files)
        data["evidence.json"].append(
            {
                "id": "C9",
                "text": {"ru": "Пётр жил в деревне.", "en": "Pyotr lived in the village."},
                "persons": ["I1"],
                "status": "corroborated",
                "documents": [],
                "research": "confirmed",
                "found_on": "2026-12-28",
                "visibility": "public",
            }
        )
        data["manifest.json"]["counts"]["claims"] += 1

    site = built(tmp_path, later)
    assert ">confirms what was known<" in marks(site) and ">updated" not in marks(site)
