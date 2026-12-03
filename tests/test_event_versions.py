"""ADR-047: event versions in the family area. Other versions fold with the other facts,
conflicting versions show in full with the records' disagreement, which marks the person
on trees; a hypothesis shows as probable and does not mark them."""

from __future__ import annotations

import re

from pages import built, page


def head(html: str) -> str:
    return html[html.index('<dl class="facts fixed"') : html.index("</dl>")]


def other_facts(html: str) -> str:
    start = html.index('<details class="more-facts">')
    return html[start : html.index("</details>", start)]


def test_other_versions_fold_with_the_other_facts(tmp_path):
    html = page(built(tmp_path), "/family/en/person/I1/")
    assert "1847" not in head(html)  # the preferred birth stays on top
    assert "1850" in head(html)
    assert re.search(r"<dt>Birth \(other version\)</dt><dd>1847</dd>", other_facts(html))
    assert "Zarechye farmstead · probably" in other_facts(html)


def test_conflicting_versions_show_in_full_and_mark_the_tree(tmp_path):
    html = page(built(tmp_path), "/family/en/person/I6/")
    assert "1960; 1963 · the records disagree" in head(html)
    assert re.search(r'class="node[^"]*is-questioned[^"]*"[^>]*data-id="I6"', html)
    detail = html[html.index('id="p-I6"') :]
    assert "Death: 1960; 1963 · the records disagree" in detail[: detail.index("</section>")]


def test_life_years_use_the_preferred_or_most_likely_version(tmp_path):
    out = built(tmp_path)
    assert re.search(
        r'data-id="I1"[^>]*>.*?<span class="years">1850–1921</span>',
        page(out, "/family/en/person/I1/"),
    )
    assert re.search(
        r'data-id="I6"[^>]*>.*?<span class="years">1890–1960</span>',
        page(out, "/family/en/person/I6/"),
    )


def test_a_hypothesis_does_not_mark_the_tree(tmp_path):
    html = page(built(tmp_path), "/family/en/person/I1/")
    node = re.search(r'class="(node[^"]*)"[^>]*data-id="I1"', html)
    assert node and "is-questioned" not in node[1]


def test_an_other_version_never_gives_life_years(tmp_path):
    """I2's preferred birth is "before 1860", with no first year: a dated other version must
    not fill the gap."""

    def mutate(data, files):
        i2 = next(p for p in data["persons.json"] if p["id"] == "I2")
        alt = {
            "type": "birth",
            "alternative": True,
            "date": {"text": "1858", "quality": "exact", "from": "1858"},
        }
        i2["events"].insert(1, alt)

    html = page(built(tmp_path, mutate), "/family/en/person/I2/")
    years = re.search(r'data-id="I2"[^>]*>.*?<span class="years">([^<]*)</span>', html)
    assert years and years[1] == "?–1930"
