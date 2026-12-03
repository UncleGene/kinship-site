"""ADR-049 addenda: a marked person's panel counts the records of its own part and links to
their page's lists. A family-only document naming a public person is neither counted in a
public panel nor listed on the public page, and no placeholder gets a panel entry."""

from __future__ import annotations

import re

from pages import built, page, public_files


def detail(html: str, pid: str) -> str:
    start = html.index(f'<section class="detail" id="p-{pid}">')
    return html[start : html.index("</section>", start)]


def test_a_family_only_record_never_reaches_a_public_panel(tmp_path):
    def mutate(data, files):
        d2 = next(d for d in data["documents.json"] if d["id"] == "D2")  # family-only
        d2["persons"].append("I1")  # I1 is public and marked new

    def count(panel: str) -> int:
        return int(re.search(r">Records: (\d+)</a>", panel)[1])

    plain = built(tmp_path / "plain")
    site = built(tmp_path / "mutated", mutate)
    public_page = page(site, "/en/person/I1/")
    public = detail(public_page, "I1")
    assert count(public) == count(detail(page(plain, "/en/person/I1/"), "I1"))
    listed = sum(
        public_page.split(f'id="{k}"')[1].split("<h2")[0].count("<li")
        for k in ("documents", "photos")
        if f'id="{k}"' in public_page
    )
    assert count(public) == listed  # counts exactly what the public page lists
    assert "Certificate" not in public_page and "/D2/" not in public_page
    family_page = page(site, "/family/en/person/I1/")
    assert (
        count(detail(family_page, "I1"))
        == count(detail(page(plain, "/family/en/person/I1/"), "I1")) + 1
    )
    assert '<a href="/family/en/document/D2/"' in family_page.split('id="documents"')[1]


def test_no_placeholder_gets_a_panel_entry(tmp_path):
    site = built(tmp_path)
    public_ids = {p.parent.name for p in (site / "person").glob("*/index.html")}
    for f in public_files(site):
        if f.suffix == ".html":
            text = f.read_text(encoding="utf-8")
            assert set(re.findall(r'<section class="detail" id="p-([^"]+)">', text)) <= public_ids
