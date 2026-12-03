"""ADR-054: public pages place a weekly summary only under a branch shown there, so a
branch hidden from the public part is never revealed by where a summary sits."""

from __future__ import annotations

from pages import built, page, public_files
from synthetic import add_roots


def hidden_second_branch(data, files):
    """Branch 2 (root I5) has I6 as its only parent; with I6 family-only it is not shown
    publicly. N9 is a public summary of branch 2 alone, N10 of both branches."""
    add_roots(data)
    for p in data["persons.json"]:
        if p["id"] == "I6":
            p["visibility"] = "family"
    for f in data["families.json"]:
        if f["id"] == "F4":
            f["visibility"] = "family"
    base = {
        "persons": ["I1"],
        "documents": ["D1"],
        "week_of": "2026-11-09",
        "found_on": "2026-11-15",
        "visibility": "public",
    }
    data["narratives.json"] += [
        {
            **base,
            "id": "N9",
            "title": {"ru": "Сводка ветви два", "en": "Branch two summary"},
            "text": {"ru": "Только вторая ветвь.", "en": "Branch two only."},
            "roots": ["I5"],
        },
        {
            **base,
            "id": "N10",
            "title": {"ru": "Сводка двух ветвей", "en": "Two branches summary"},
            "text": {"ru": "Обе ветви.", "en": "Both branches."},
            "roots": ["I4", "I5"],
        },
    ]
    data["manifest.json"]["counts"]["narratives"] += 2


def test_a_summary_of_a_hidden_branch_goes_to_the_whole_week_block(tmp_path):
    site = built(tmp_path, hidden_second_branch)
    public = page(site, "/en/findings/")
    assert 'id="line-2"' not in public  # branch 2 is not shown publicly
    whole = public[public.index('id="weeks"') : public.index('id="branches"')]
    assert "Branch two summary" in whole
    first = public[public.index('id="line-1"') :]
    assert "Branch two summary" not in first
    assert "Two branches summary" in first and "Two branches summary" not in whole
    family = page(site, "/family/en/findings/")
    second = family[family.index('id="line-2"') :]
    assert "Branch two summary" in second  # the family area shows it in its branch


def test_public_findings_carry_no_root_or_hidden_branch_anchor(tmp_path):
    site = built(tmp_path, hidden_second_branch)
    for f in public_files(site):
        if f.suffix == ".html":
            text = f.read_text()
            assert "line-2-week" not in text, f
            assert "/branch/2/" not in text, f
