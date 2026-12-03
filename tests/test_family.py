"""Family area pages (R-11, ADR-004) in Russian and English (R-12)."""

from __future__ import annotations

from pages import Page, all_pages, built, page

EVERYONE = ["I1", "I2", "I3", "I4", "I5", "I6"]


def test_every_person_has_a_family_page_and_report_in_each_language(tmp_path):
    """ADR-032: no predefined readers; every person's page is their reader view."""
    urls = {
        u
        for u in all_pages(built(tmp_path), family=True)
        if "/person/" in u or "/audience/" in u or u in ("/family/", "/family/en/")
    }
    expected = {"/family/", "/family/en/"}
    for prefix in ("/family", "/family/en"):
        expected |= {f"{prefix}/person/{p}/" for p in EVERYONE}
        expected |= {f"{prefix}/person/{p}/report/" for p in EVERYONE}
    assert urls == expected  # no audience or separate reader pages


def test_living_person_has_a_family_page_and_no_public_page(tmp_path):
    site = built(tmp_path)
    assert "Мария" in page(site, "/family/person/I4/")
    assert not (site / "person" / "I4").exists()


def test_family_home_does_not_list_reports_or_audiences(tmp_path):
    """ADR-030: the home is a landing; each person's page links their own report."""
    site = built(tmp_path)
    for home in ("/family/", "/family/en/"):
        html = page(site, home)
        assert "/audience/" not in html
        assert "/report/" not in html
    for pid in EVERYONE:
        assert f"/family/person/{pid}/report/" in Page(page(site, f"/family/person/{pid}/")).hrefs()


def test_everyone_is_in_the_family_surname_index(tmp_path):
    site = built(tmp_path)
    assert "/family/surnames/" in Page(page(site, "/family/")).hrefs()
    assert 'href="/family/person/I2/"' in page(site, "/family/surnames/")


def test_family_pages_link_relatives_without_placeholders(tmp_path):
    site = built(tmp_path)
    ivan = page(site, "/family/en/person/I3/")
    assert 'href="/family/en/person/I4/"' in ivan
    assert "private person" not in ivan
    maria = page(site, "/family/en/person/I4/")
    assert 'href="/family/en/person/I5/"' in maria  # F3 is a family-only family


def test_family_pages_link_home_and_counterpart_inside_the_family_area(tmp_path):
    site = built(tmp_path)
    ru = Page(page(site, "/family/person/I4/"))
    assert "/family/" in ru.hrefs()
    assert ("/family/en/person/I4/", "en") in [(h, a.get("hreflang")) for h, a in ru.links]
