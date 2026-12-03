"""Masthead, breadcrumbs and thumbnail cards (UX redesign, ADR-021)."""

from __future__ import annotations

import re

from pages import built, page
from synthetic import add_roots


def crumbs(html: str) -> list[str]:
    trail = html[
        html.index('<nav class="crumbs"') : html.index("</nav>", html.index('class="crumbs"'))
    ]
    return re.findall(r'<li>(?:<a href="([^"]+)">|<span aria-current="page">)', trail)


def test_pages_but_homes_persons_and_branches_have_a_breadcrumb_trail_ending_at_itself(
    tmp_path,
):
    site = built(tmp_path, add_roots)
    assert crumbs(page(site, "/en/document/D1/")) == ["/en/", "/en/documents/", ""]
    assert crumbs(page(site, "/family/person/I1/report/")) == [
        "/family/",
        "/family/person/I1/",
        "",
    ]
    # homes need none; person and branch pages pin their name and section bar instead
    for url in ("/", "/family/", "/person/I1/", "/family/person/I1/", "/branch/1/"):
        assert 'class="crumbs"' not in page(site, url), url


def test_person_and_branch_pages_pin_their_name_and_section_bar(tmp_path):
    site = built(tmp_path, add_roots)
    for url in ("/family/en/person/I1/", "/family/en/branch/1/"):
        html = page(site, url)
        pinned = html[html.index('<header class="pinned">') : html.index("</header>")]
        assert "<h1>" in pinned and 'class="page-nav"' in pinned, url
        assert "<h1>" not in html[html.index("</header>") :], url
    assert '<header class="pinned">' not in page(site, "/en/document/D1/")


def test_every_section_bar_links_only_sections_its_page_has(tmp_path):
    site = built(tmp_path, add_roots)
    bars = 0
    for path in site.rglob("index.html"):
        html = path.read_text(encoding="utf-8")
        # the height script comes exactly with a pinned block (ADR-063)
        assert ('<header class="pinned">' in html) == ("--pinned" in html), path
        if 'class="page-nav"' not in html:
            continue
        bars += 1
        start = html.index('class="page-nav"')
        anchors = re.findall(r'href="#([^"]+)"', html[start : html.index("</nav>", start)])
        assert len(anchors) > 1, path  # one section needs no bar
        for anchor in anchors:
            assert f'id="{anchor}"' in html, (path, anchor)
    person = page(site, "/family/en/person/I1/")
    start = person.index('class="page-nav"')
    bar = person[start : person.index("</nav>", start)]
    assert {"#diagram", "#overview", "#documents", "#photos"} <= set(
        re.findall(r'href="(#[^"]+)"', bar)
    )
    assert bars > 4


def test_no_page_says_where_the_research_starts(tmp_path):
    """The maintainer, 2026-11-19: no "research root" line anywhere (ADR-063)."""
    site = built(tmp_path, add_roots)
    for url in ("/family/", "/family/en/", "/family/branch/1/", "/family/en/branch/1/"):
        html = page(site, url)
        assert "Исследование ведётся от" not in html and "Research root" not in html, url


def test_site_title_is_a_masthead_link_apart_from_the_sections(tmp_path):
    html = page(built(tmp_path), "/en/")
    assert '<a class="brand" href="/en/">' in html
    sections = html[html.index('<nav aria-label="Sections">') :]
    assert 'href="/en/surnames/"' in sections and 'class="brand"' not in sections


def test_documents_and_photos_are_cards_with_thumbnails(tmp_path):
    site = built(tmp_path)
    for url, kind in (
        ("/documents/", "cards"),
        ("/photos/", "cards"),
        ("/person/I1/", "cards rows"),
    ):
        cards = page(site, url).split(f'<ul class="{kind}">', 1)[1]
        assert '<img src="/media/' in cards.split("</ul>", 1)[0], url


def with_reading(data, files):
    data["documents.json"][0]["transcription"] = {"ru": "Родился Пётр.", "en": "Pyotr was born."}


def test_document_page_shows_the_scan_first_with_its_reading_beside_it(tmp_path):
    assert '<div class="scan">' in page(built(tmp_path / "plain"), "/en/document/D1/")
    html = page(built(tmp_path / "read", with_reading), "/en/document/D1/")
    main = html[html.index("<h1>") :]
    assert main.index('<div class="scan') < main.index("<h2>People mentioned</h2>")
    assert '<div class="scan with-reading">' in main  # D1 has a transcription
    assert main.index("<img") < main.index('<section class="reading">')
    assert '<p class="sub">' in main and "op. 1" in main[: main.index('<div class="scan')]
