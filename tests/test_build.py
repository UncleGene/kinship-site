"""Public pages (R-10), Russian and English trees (R-12), sitemap, `kinship build`."""

from __future__ import annotations

import json
import re

import pytest

from kinship.build import BuildError
from kinship.cli import main
from pages import Page, all_pages, built, page
from synthetic import build_site, site_path, write_bundle

PUBLIC = ["I1", "I2", "I3", "I6"]


def test_every_public_person_has_a_page_in_each_language(tmp_path):
    urls = {u for u in all_pages(built(tmp_path)) if "/person/" in u}
    expected = {f"/person/{p}/" for p in PUBLIC} | {f"/en/person/{p}/" for p in PUBLIC}
    assert urls == expected


def test_every_public_person_is_two_clicks_from_home(tmp_path):
    """ADR-030: the home no longer lists everyone; the surname index it links does."""
    out = built(tmp_path)
    for home, prefix in (("/", ""), ("/en/", "/en")):
        assert f"{prefix}/surnames/" in Page(page(out, home)).hrefs()
        index = Page(page(out, f"{prefix}/surnames/")).hrefs()
        for pid in PUBLIC:
            assert f"{prefix}/person/{pid}/" in index


def test_public_home_is_a_landing_without_audiences_or_a_list_of_everyone(tmp_path):
    """ADR-012: audiences are never used in the public part; ADR-030: the home is a
    landing (search, where the family begins, surnames, findings, photographs)."""
    html = page(built(tmp_path), "/en/")
    assert "/audience/" not in html
    assert '<div class="people">' not in html
    main = html[html.index("<main") :]
    headings = re.findall(r"<h2>([^<]+)</h2>", main)
    assert headings == [
        "Where the family begins",
        "Surnames",
        "Findings",
        "Photographs and documents",
    ]


def test_where_the_family_begins_shows_the_earliest_couple_and_their_descendants(tmp_path):
    html = page(built(tmp_path), "/en/")
    founders = html[html.index('<ul class="founders">') :]
    founders = founders[: founders.index("</ul>")]
    # I1 and I2 have no parents; public descendants: I3 (I4 is family-only); I6's only
    # child is family-only, so I6 is not a founder in the public part
    assert re.findall(r'href="/en/person/(I\d)/"', founders) == ["I1", "I2"]
    assert "Descendants: 1" in founders


def test_every_internal_link_resolves(tmp_path):
    site = built(tmp_path)
    pages = {**all_pages(site), **all_pages(site, family=True)}
    for url, html in pages.items():
        for href in Page(html).hrefs():
            if href.startswith(("http://", "https://", "#")):
                continue
            path, _, fragment = href.partition("#")
            exists = path in pages or (site / path.lstrip("/")).is_file()
            assert exists, f"{url} links to missing {href}"
            if fragment and path.endswith("/tree/"):  # names a person in the tree's data
                data = json.loads((site / path.strip("/") / "data.json").read_text("utf-8"))
                assert fragment in {p.get("id") for p in data["people"]}, f"{url}: {href}"
            elif fragment:  # a section link must land on an element with that id
                assert f'id="{fragment}"' in pages[path], f"{url} links to missing {href}"


def test_pages_are_well_formed(tmp_path):
    site = built(tmp_path)
    for url, html in {**all_pages(site), **all_pages(site, family=True)}.items():
        assert html.startswith("<!doctype html>"), url
        assert Page(html).errors == [], url


def test_lang_attribute_follows_the_language_tree(tmp_path):
    site = built(tmp_path)
    for url, html in {**all_pages(site), **all_pages(site, family=True)}.items():
        english = url.startswith(("/en/", "/family/en/"))
        assert Page(html).html_lang == ("en" if english else "ru"), url


def test_each_page_links_its_counterpart(tmp_path):
    out = built(tmp_path)
    ru = Page(page(out, "/person/I1/"))
    en = Page(page(out, "/en/person/I1/"))
    assert ("/en/person/I1/", "en") in [(h, a.get("hreflang")) for h, a in ru.links]
    assert ("/person/I1/", "ru") in [(h, a.get("hreflang")) for h, a in en.links]


def test_person_page_shows_names_events_and_place(tmp_path):
    out = built(tmp_path)
    ru = page(out, "/person/I3/")
    assert "Иван Петрович Вересков" in ru
    assert "около 1880" in ru
    assert "Учитель сельской школы." in ru
    en = page(out, "/en/person/I1/")
    assert "2 March 1850 O.S. (14 March 1850 N.S.)" in en
    assert "Olkhovka village (now Olkhovka)" in en
    assert "miller" in en


def test_person_page_shows_name_variants_in_its_own_language_only(tmp_path):
    site = built(tmp_path)
    html = page(site, "/person/I2/")  # ADR-023: no transliterations on the Russian page
    assert "Анна Сомова" in html and "Анна Верескова" in html
    assert "Anna Vereskova" not in html[html.index("<main") :]
    assert "Anna Vereskova" in page(site, "/en/person/I2/")


def test_person_page_labels_a_nickname_as_one(tmp_path):
    def mutate(data, files):
        data["persons.json"][2]["names"] += [
            {"lang": "ru", "type": "nickname", "given": "Ваня"},
            {"lang": "en", "type": "nickname", "given": "Vanya"},
        ]

    site = built(tmp_path, mutate)
    assert "Ваня (прозвище)" in page(site, "/person/I3/")
    assert "Vanya (nickname)" in page(site, "/en/person/I3/")


def test_text_missing_in_the_page_language_falls_back_with_a_lang_attribute(tmp_path):
    def mutate(data, files):
        data["persons.json"][2]["summary"] = {"ru": "Учитель сельской школы."}

    html = page(built(tmp_path, mutate), "/en/person/I3/")
    assert '<span lang="ru">Учитель сельской школы.</span>' in html


def test_parents_and_family_link_to_relatives(tmp_path):
    out = built(tmp_path)
    child = Page(page(out, "/en/person/I3/"))
    assert {"/en/person/I1/", "/en/person/I2/"} <= set(child.hrefs())
    parent = page(out, "/en/person/I1/")
    assert 'href="/en/person/I2/"' in parent and 'href="/en/person/I3/"' in parent
    assert "Marriage" in parent and "1875" in parent


def test_no_sitemap_without_base_url(tmp_path):
    assert not (built(tmp_path) / "sitemap.xml").exists()


def test_sitemap_lists_every_page_under_the_base_url(tmp_path):
    out = built(tmp_path, base_url="https://example.org/")
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    for url in all_pages(out):
        assert f"<loc>https://example.org{url}</loc>" in sitemap
    assert "example.org//" not in sitemap


@pytest.mark.parametrize(
    "base_url", ["example.org", "ftp://example.org", "https://x.org/?q=1", "https://x.org/kin"]
)
def test_bad_base_url_is_rejected_before_writing(tmp_path, base_url):
    with pytest.raises(BuildError):
        build_site(write_bundle(tmp_path), tmp_path / "build", base_url=base_url)
    assert not (tmp_path / "build").exists()


def test_cli_build_writes_the_site(tmp_path, capsys):
    bundle = write_bundle(tmp_path)
    assert (
        main(
            [
                "build",
                "--bundle",
                str(bundle),
                "--site",
                str(site_path(bundle)),
                "--out",
                str(tmp_path / "build"),
            ]
        )
        == 0
    )
    assert "ok" in capsys.readouterr().out
    assert (tmp_path / "build" / "site" / "index.html").is_file()


def test_cli_build_reports_an_invalid_bundle(tmp_path, capsys):
    def mutate(data, files):
        data["persons.json"][0]["visibility"] = "Public"

    bundle = write_bundle(tmp_path, mutate)
    assert (
        main(
            [
                "build",
                "--bundle",
                str(bundle),
                "--site",
                str(site_path(bundle)),
                "--out",
                str(tmp_path / "build"),
            ]
        )
        == 1
    )
    assert "error:" in capsys.readouterr().err
    assert not (tmp_path / "build").exists()


def test_events_are_sorted_by_earliest_possible_date(tmp_path):
    def mutate(data, files):
        events = data["persons.json"][2]["events"]
        events.reverse()  # death first in the bundle
        events.insert(0, {"type": "residence", "place": {"text": {"ru": "Тверь"}}})

    html = page(built(tmp_path, mutate), "/en/person/I3/")
    facts = html[html.index('<dl class="facts fixed"') :]
    assert facts.index("<dt>Birth</dt>") < facts.index("<dt>Death</dt>")
    assert '<dd title="about 1880">' in facts and '<dd title="1941">' in facts
    assert facts.index("<dt>Death</dt>") < facts.index("<dt>Residence</dt>")  # folded below


def test_each_part_links_its_own_shared_stylesheet(tmp_path):
    """One cached stylesheet per part instead of inline CSS on every page."""
    site = built(tmp_path)
    for url, prefix in (("/en/", ""), ("/family/en/", "/family")):
        html = page(site, url)
        assert "<style>" not in html.split("</head>")[0]
        href = re.search(r'<link rel="stylesheet" href="([^"]+)">', html)[1]
        assert re.fullmatch(rf"{prefix}/site-[0-9a-f]{{12}}\.css", href)
        assert (site / href.lstrip("/")).is_file()


def test_surname_lists_use_their_own_class(tmp_path):
    """The surname index lists keep the browser's list layout; the `.people` column rules
    are for a container, so the lists carry their own class for the tap-target rule."""
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path), out)
    html = (out / "site" / "family" / "surnames" / "index.html").read_text()
    assert '<ul class="name-list">' in html and '<ul class="people">' not in html
