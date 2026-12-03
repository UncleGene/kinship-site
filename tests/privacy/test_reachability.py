"""Every published file is reachable within its part, and nothing is far from home (R-14);
public photo pages never name living people (R-03)."""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path

import pytest

from kinship.public import make_public
from kinship.render import render_public
from kinship.validate import load_bundle
from pages import Page, all_pages, built, page
from synthetic import write_bundle


def crawl(site: Path, home: str) -> dict[str, int]:
    """Click depth of every page and file reachable from home, without leaving its part or
    its language: links to the same page in another language (hreflang) are not followed."""
    family = home.startswith("/family/")
    pages = all_pages(site, family=family)
    depth = {home: 0}
    queue = deque([home])
    while queue:
        url = queue.popleft()
        for href, attrs in Page(pages[url]).links:
            if (
                "hreflang" in attrs
                or href.startswith(("http://", "https://", "#"))
                or href in depth
            ):
                continue
            if not family and href.startswith("/family/"):
                raise AssertionError(f"{url} links into the family area: {href}")
            depth[href] = depth[url] + 1
            if href in pages:
                queue.append(href)
    return depth


def published(site: Path, family: bool) -> set[str]:
    root = site / "family" if family else site
    files = {"/" + p.relative_to(site).as_posix() for p in (root / "media").glob("*")}
    pages = set(all_pages(site, family=family))
    return files | pages


@pytest.mark.parametrize("home", ["/", "/en/"])
def test_every_public_page_and_file_is_reachable_from_home(tmp_path, home):
    site = built(tmp_path)
    depth = crawl(site, home)
    lang_pages = {u for u in published(site, family=False) if u.startswith(home) or "/media/" in u}
    if home == "/":
        lang_pages = {u for u in lang_pages if not u.startswith("/en/")}
    missing = lang_pages - set(depth)
    assert not missing, missing


@pytest.mark.parametrize("home", ["/family/", "/family/en/"])
def test_every_family_page_and_file_is_reachable_from_the_family_home(tmp_path, home):
    site = built(tmp_path)
    depth = crawl(site, home)
    wanted = {u for u in published(site, family=True) if u.startswith(home) or "/media/" in u}
    if home == "/family/":
        wanted = {u for u in wanted if not u.startswith("/family/en/")}
    missing = wanted - set(depth)
    assert not missing, missing


def test_person_document_and_photo_pages_are_at_most_three_clicks_from_home(tmp_path):
    depth = crawl(built(tmp_path), "/")
    for url, clicks in depth.items():
        if url.startswith(("/person/", "/document/", "/photo/")):
            assert clicks <= 3, (url, clicks)


def photo_pages(site: Path, family: bool = False) -> dict[str, str]:
    return {u: h for u, h in all_pages(site, family=family).items() if "/photo/" in u}


def test_public_photo_of_a_living_relative_names_nobody_living(tmp_path):
    site = built(tmp_path)
    for url, html in photo_pages(site).items():
        assert "Маша" not in html and "Masha" not in html, url  # title naming Maria (I4)
        assert "Мария" not in html and "Maria" not in html, url
        assert 'class="private"' not in html, url  # no placeholder among depicted
    family = page(site, "/family/en/")  # the family area keeps the title
    assert "/family/en/photos/" in Page(family).hrefs()
    titles = "".join(photo_pages(site, family=True).values())
    assert "Ivan and little Masha" in titles


def test_non_public_documents_and_media_have_no_public_page(tmp_path):
    site = built(tmp_path)
    urls = set(all_pages(site))
    assert "/document/D2/" not in urls and "/en/document/D2/" not in urls
    assert "/document/D2/" in {u.removeprefix("/family") for u in all_pages(site, family=True)}


def test_crawl_does_not_cross_languages(tmp_path):
    """A page reachable only through the language switcher counts as unreachable."""
    for url, html in {
        "/": '<a href="/x/">x</a>',
        "/x/": '<a href="/en/x/" hreflang="en">English</a>',
        "/en/": "<p>no links</p>",
        "/en/x/": "<p>x</p>",
    }.items():
        target = tmp_path / url.strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
    assert "/en/x/" not in crawl(tmp_path, "/")
    assert "/en/x/" not in crawl(tmp_path, "/en/")


def test_page_of_a_withheld_document_gets_no_public_photo_page(tmp_path):
    def mutate(data, files):
        data["documents.json"][0]["persons"].append("I4")  # withholds D1 and its page

    site = built(tmp_path, mutate)
    scan = json.loads((tmp_path / "bundle" / "documents.json").read_text("utf-8"))[0]["media"][0]
    assert not [u for u in all_pages(site) if scan in u]
    assert not [u for u in all_pages(site, family=True) if scan in u]  # still a document page
    for html in all_pages(site).values():
        assert "/family/" not in "".join(Page(html).hrefs())


def test_public_renderer_refuses_a_shown_file_it_has_no_url_for(tmp_path):
    bundle = load_bundle(write_bundle(tmp_path))
    with pytest.raises(RuntimeError, match="was not published in this area"):
        render_public(make_public(bundle), tmp_path / "out", {"en": "T"}, {})
