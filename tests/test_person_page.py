"""Public person pages are reader views like the family area's (ADR-021, ADR-048): fixed
head facts, then the family on the hourglass."""

from __future__ import annotations

import re

from pages import built, page


def sibling(data, files):
    data["persons.json"].append(
        {
            "id": "I7",
            "names": [{"lang": "ru", "type": "birth", "given": "Степан", "surname": "Вересков"}],
            "sex": "male",
            "visibility": "public",
        }
    )
    data["families.json"][0]["children"].append("I7")  # F1: I1 and I2
    data["families.json"].append(
        {"id": "F9", "partners": ["I1"], "children": ["I8"], "visibility": "public"}
    )
    data["persons.json"].append(
        {
            "id": "I8",
            "names": [{"lang": "ru", "type": "birth", "given": "Фома", "surname": "Вересков"}],
            "sex": "male",
            "visibility": "public",
        }
    )
    data["manifest.json"]["counts"]["persons"] += 2
    data["manifest.json"]["counts"]["families"] += 1


def me_row(html: str) -> str:
    """The hourglass row of the person with their brothers, sisters and spouses."""
    start = html.index('<section class="hg-me">')
    return html[start : html.index("</section>", start)]


def test_head_facts_come_first(tmp_path):
    html = page(built(tmp_path), "/en/person/I1/")
    main = html[html.index("<h1>") :]
    assert '<dt>Birth</dt><dd title="2 March 1850' in main
    assert main.index('<dl class="facts fixed"') < main.index('<div class="hourglass"')
    assert '<p class="sub">' not in main
    assert "<dt>Also known as</dt>" not in main  # his only other name is the Russian one


def test_parents_above_and_siblings_beside_the_person(tmp_path):
    html = page(built(tmp_path, sibling), "/person/I3/")
    tree = html[html.index('<div class="hourglass"') : html.index('<aside class="panel"')]
    assert "/person/I1/" in tree[: tree.index('<section class="hg-me">')]
    row = me_row(html)
    assert "/person/I7/" in row and "/person/I8/" in row  # full and half


def private_half_sibling(data, files):
    """I3's father I1 has a second, family-only partner P1 and a family-only child P2."""
    for pid, given, sex in (("P1", "Марфа", "female"), ("P2", "Фёкла", "female")):
        data["persons.json"].append(
            {
                "id": pid,
                "names": [{"lang": "ru", "type": "birth", "given": given, "surname": "Верескова"}],
                "sex": sex,
                "visibility": "family",
            }
        )
    data["families.json"].append(
        {"id": "F8", "partners": ["I1", "P1"], "children": ["P2"], "visibility": "public"}
    )
    data["manifest.json"]["counts"]["persons"] += 2
    data["manifest.json"]["counts"]["families"] += 1


def test_a_private_half_sibling_appears_once_as_a_placeholder(tmp_path):
    site = built(tmp_path, private_half_sibling)
    row = me_row(page(site, "/person/I3/"))
    hidden = re.findall(r'<span class="node private.*?<span class="who">[^<]*</span>', row)
    assert len(hidden) == 1 and "&lt;скрыто&gt; Верескова" in hidden[0]
    assert "брат или сестра" in hidden[0]  # the neutral term: no sex shown (ADR-048)
    assert "Фёкла" not in row and "/person/P2/" not in row
    family = page(site, "/family/person/I3/")  # the family is on the tree (ADR-035)
    tree = family[family.index('id="tree"') : family.index('id="panel"')]
    assert 'href="/family/person/P2/" data-id="P2"' in tree


def test_claims_only_naming_a_person_fold_apart_on_their_page(tmp_path):
    """ADR-057: a person page lists its own claims; one that only names them (they are not
    among its subjects) folds under "together with relatives"."""

    def mention(data, files):
        c1 = next(c for c in data["evidence.json"] if c["id"] == "C1")  # about I1
        c1["persons"] = ["I1", "I3"]  # I3 is named, not a subject

    site = built(tmp_path, mention)
    son = page(site, "/en/person/I3/")
    claims = son[son.index('<h2 id="overview">') :]
    shared = claims[claims.index('<details class="shared">') :]
    assert "Together with relatives: 1" in shared and "Pyotr was born in 1850." in shared
    assert "Pyotr was born in 1850." not in claims[: claims.index('<details class="shared">')]
    father = page(site, "/en/person/I1/")
    own = father[father.index('<h2 id="overview">') :]
    assert "Pyotr was born in 1850." in own and '<details class="shared">' not in own
