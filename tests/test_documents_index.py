"""The documents index by year and by research root's branch (maintainer, 2026-11-17)."""

from __future__ import annotations

import re

from pages import built, page
from synthetic import add_roots


def groups(html: str) -> list[tuple[str, list[str]]]:
    """Each group's heading and the document IDs listed under it, in page order."""
    main = html[html.index("<h1") :]
    parts = re.split(r'<h2 id="[^"]+">([^<]+)</h2>', main)[1:]
    return [
        (heading, re.findall(r'href="[^"]*/document/([^/"]+)/"', body))
        for heading, body in zip(parts[::2], parts[1::2], strict=True)
    ]


def test_documents_are_listed_by_year_with_undated_ones_last(tmp_path):
    def mutate(data, files):
        d3 = {
            **data["documents.json"][0],
            "id": "D3",
            "date": {"text": "1907", "quality": "exact", "from": "1907"},
        }
        d4 = {
            **data["documents.json"][0],
            "id": "D4",
            "date": {"text": "1849", "quality": "exact", "from": "1849-05"},
        }
        data["documents.json"] += [d3, d4]
        data["manifest.json"]["counts"]["documents"] = 4

    html = page(built(tmp_path, mutate), "/family/en/documents/")
    assert groups(html) == [
        ("1849", ["D4"]),
        ("1850", ["D1"]),
        ("1907", ["D3"]),
        ("Undated", ["D2"]),
    ]


def test_without_roots_there_is_no_branch_view_and_no_switch(tmp_path):
    site = built(tmp_path)
    assert not (site / "documents" / "branches").exists()
    assert not (site / "family" / "documents" / "branches").exists()
    assert "/documents/branches/" not in page(site, "/family/documents/")


def test_by_branch_a_document_shows_under_every_branch_it_names_and_others_last(tmp_path):
    def mutate(data, files):
        add_roots(data)
        base = {k: v for k, v in data["documents.json"][0].items() if k != "principals"}
        both = {**base, "id": "D3", "persons": ["I1", "I6"]}
        nobody = {**base, "id": "D4", "persons": []}
        data["documents.json"] += [both, nobody]
        data["manifest.json"]["counts"]["documents"] = 4

    site = built(tmp_path, mutate)
    html = page(site, "/family/documents/branches/")
    found = dict(groups(html))
    assert list(found) == ["Вересков", "Лозина", "Другие родственники"]
    assert "D3" in found["Вересков"] and "D3" in found["Лозина"]
    assert "D1" in found["Вересков"] and "D1" not in found["Лозина"]
    assert found["Другие родственники"] == ["D4"]
    # the two views link to each other; the current one is not a link
    year = page(site, "/family/documents/")
    assert '<a href="/family/documents/branches/">По ветвям</a>' in year
    assert '<span aria-current="page">По годам</span>' in year
    assert '<a href="/family/documents/">По годам</a>' in html
