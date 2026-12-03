"""The public tree (the hourglass since ADR-048, the charts of ADR-015 before) shows
non-public persons only as unlinked placeholders and follows the public model through
them (R-15, ADR-008)."""

from __future__ import annotations

from pages import Page, built, page


def through_placeholder(data, files):
    """A public child (I40) of the family-only I4, through a public family record."""
    data["persons.json"].append(
        {
            "id": "I40",
            "names": [{"lang": "ru", "type": "birth", "given": "Фёдор", "surname": "Лозин"}],
            "sex": "male",
            "events": [
                {"type": "death", "date": {"text": "1955", "quality": "exact", "from": "1955"}}
            ],
            "visibility": "public",
        }
    )
    data["families.json"].append(
        {"id": "G9", "partners": ["I4"], "children": ["I40"], "visibility": "public"}
    )
    data["manifest.json"]["counts"]["persons"] += 1
    data["manifest.json"]["counts"]["families"] += 1


def tree(html: str) -> str:
    return html[html.index('<div class="hourglass"') : html.index('<aside class="panel"')]


def test_placeholder_in_a_public_tree_has_no_link_name_or_dates(tmp_path):
    shown = tree(page(built(tmp_path), "/en/person/I3/"))
    assert 'class="node private' in shown
    private = shown[shown.index('class="node private') :]
    private = private[: private.index("</span>", private.index('<span class="who">'))]
    assert "href" not in private and "data-id" not in private and "1950" not in private
    assert "Maria" not in shown and "Мария" not in shown


def test_public_tree_continues_through_a_placeholder(tmp_path):
    site = built(tmp_path, through_placeholder)
    up = Page(tree(page(site, "/en/person/I40/"))).hrefs()
    assert {"/en/person/I3/", "/en/person/I1/", "/en/person/I2/"} <= set(up)
    html = page(site, "/en/person/I40/")
    assert "Maria" not in html and "Мария" not in html


def test_public_trees_never_link_into_the_family_area(tmp_path):
    site = built(tmp_path, through_placeholder)
    for url in ("/person/I1/", "/en/person/I3/", "/en/person/I40/"):
        assert not [h for h in Page(page(site, url)).hrefs() if "/family/" in h]
