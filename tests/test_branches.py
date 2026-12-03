"""ADR-046: the site organised by research roots' branches."""

from __future__ import annotations

import re

from pages import built, page, reader_panel
from synthetic import add_roots


def test_without_roots_the_home_page_keeps_where_the_family_begins(tmp_path):
    html = page(built(tmp_path), "/")
    assert "С кого начинается семья" in html and "Ветви семьи" not in html
    assert not (built(tmp_path / "again") / "site" / "branch").exists()


def test_the_home_page_shows_a_card_per_branch_named_by_the_roots_parents(tmp_path):
    out = built(tmp_path, add_roots)
    family = page(out, "/family/")
    cards = family[family.index('class="branch-cards"') :]
    cards = cards[: cards.index("</ul>")]
    titles = re.findall(r'<h3><a href="([^"]+)">([^<]+)</a></h3>', cards)
    assert titles == [("/family/branch/1/", "Вересков"), ("/family/branch/2/", "Лозина")]
    assert "С кого начинается семья" not in family
    assert "/family/person/I4/" not in cards  # the root is not named on the card (ADR-063)


def test_a_branch_holds_the_root_ancestors_their_descendants_and_partners(tmp_path):
    html = page(built(tmp_path, add_roots), "/family/branch/1/")
    people = html[html.index('id="people"') :]
    for pid in ("I1", "I2", "I3", "I4", "I5"):  # I5: the root's husband
        assert f"/family/person/{pid}/" in people, pid
    assert "/family/person/I6/" not in people  # the husband's mother: his own branch


def test_a_narrative_anchored_to_two_roots_is_written_once_and_linked_from_the_other(tmp_path):
    out = built(tmp_path, add_roots)
    first, second = page(out, "/family/branch/1/"), page(out, "/family/branch/2/")
    assert 'id="finding-N1"' in first and 'id="finding-N1"' not in second
    assert 'href="/family/findings/#finding-N1"' in second


def test_the_findings_page_groups_by_branch(tmp_path):
    html = page(built(tmp_path, add_roots), "/family/findings/")
    branches = html[html.index('id="branches"') :]
    assert re.findall(r'<h3><a href="(/family/branch/\d/)">', branches)[0] == "/family/branch/1/"
    assert 'id="finding-N1"' in branches[: branches.index('id="line-2"')]


def test_a_branch_page_shows_its_dated_findings_by_week(tmp_path):
    html = page(built(tmp_path, add_roots), "/family/en/branch/1/")
    week = html[html.index('id="line-1-week-2026-11-09"') :]
    week = week[: week.index("</section>")]
    assert "/family/en/person/I1/" in week  # I1, found 9 November, in the Vereskov branch
    other = page(built(tmp_path / "b", add_roots), "/family/en/branch/2/")
    assert "/family/en/person/I1/" not in other  # not of the Lozina branch


def test_the_public_home_shows_branch_cards_from_public_parents(tmp_path):
    html = page(built(tmp_path, add_roots), "/")
    cards = html[html.index('class="branch-cards"') :]
    cards = cards[: cards.index("</ul>")]
    assert re.findall(r'<h3><a href="([^"]+)">([^<]+)</a></h3>', cards) == [
        ("/branch/1/", "Вересков"),
        ("/branch/2/", "Лозина"),
    ]
    assert "С кого начинается семья" not in html


def test_a_public_root_is_an_ordinary_person_on_public_pages(tmp_path):
    def mutate(data, files):
        add_roots(data)
        data["manifest.json"]["roots"] = ["I3", "I5"]  # I3: public and deceased
        data["narratives.json"][0]["roots"] = ["I3"]

    out = built(tmp_path, mutate)
    public = page(out, "/branch/1/")
    assert "/person/I3/" in public and "Исследование ведётся от" not in public
    assert re.search(
        r'class="node[^"]* self"[^>]*href="/family/person/I3/"', page(out, "/family/branch/1/")
    )


def test_a_branch_page_shows_the_tree_of_the_roots_parents(tmp_path):
    """ADR-049: centred on the root's parents, their parents above, their children with
    the root marked in one row, the children's families folded."""
    from pages import built, page
    from synthetic import add_roots

    html = page(built(tmp_path, lambda d, f: add_roots(d)), "/family/en/branch/1/")
    tree = html[html.index('<div class="hourglass"') : html.index('<aside class="panel"')]
    rows = tree.split('<section class="hg-me">')
    assert "<h3>The branch&#39;s parents</h3>" in rows[0] and "/family/en/person/I3/" in rows[0]
    assert "<h3>Their parents</h3>" in rows[0] and "/family/en/person/I1/" in rows[0]
    assert re.search(r'class="node[^"]* self"', rows[1])  # the root, framed and unnamed
    assert "Their children&#39;s families: 1" in rows[1]


def test_a_branch_page_opens_the_panel_on_both_marked_parents(tmp_path):
    """Like a person page opening on its own person (ADR-049): a branch's marked parents
    show in the panel together when the page opens."""

    def mutate(data, files):
        add_roots(data)
        data["manifest.json"]["roots"] = ["I3"]  # parents I1 (marked new) and I2
        for n in data["narratives.json"]:
            n.pop("roots", None)
        next(p for p in data["persons.json"] if p["id"] == "I2")["research"] = "new"

    site = built(tmp_path, mutate)
    opened = reader_panel(site / "family/branch/1/index.html", "I1")["openAtStart"]
    assert opened == ["/family/person/I1/", "/family/person/I2/"]


def test_a_branch_panel_prints_no_empty_kinship_label(tmp_path):
    """A branch page has no reader, so its boxes carry no kinship label: the panel shows
    no label line rather than the word None (external audit, 2026-11-17)."""

    def mutate(data, files):
        add_roots(data)
        data["manifest.json"]["roots"] = ["I3"]
        for n in data["narratives.json"]:
            n.pop("roots", None)
        next(p for p in data["persons.json"] if p["id"] == "I2")["research"] = "new"

    html = page(built(tmp_path, mutate), "/family/branch/1/")
    store = html[html.index('class="details-store"') :]
    assert 'id="p-I2"' in store
    assert "None" not in store
    assert '<p class="small"></p>' not in store


def test_other_relatives_open_a_page_of_the_people_in_no_branch(tmp_path):
    def mutate(data, files):
        add_roots(data)
        data["persons.json"].append(
            {
                "id": "I9",
                "names": [{"lang": "ru", "type": "birth", "given": "Ефим", "surname": "Ольхов"}],
                "sex": "male",
                "visibility": "public",
            }
        )
        data["manifest.json"]["counts"]["persons"] += 1

    site = built(tmp_path, mutate)
    home = page(site, "/en/")
    assert '<a href="/en/branch/other/">Other relatives: 1 in no branch</a>' in home
    others = page(site, "/en/branch/other/")
    assert "/en/person/I9/" in others and "/en/person/I1/" not in others
    assert "Other relatives: 1 in no branch</h2>" in others
    # the family home lists no one outside the branches; they stay findable by surname
    # (ADR-050)
    assert "branch/other" not in page(site, "/family/en/")
    assert not (site / "family" / "en" / "branch" / "other").exists()
    assert "/family/en/person/I9/" in page(site, "/family/en/surnames/")


def test_with_roots_an_unlinked_person_is_not_placed_by_shared_records(tmp_path):
    """ADR-046: under roots, a marked person in no family record stays with the other
    relatives even when they share a document with a branch member (the ADR-043
    placement applies only without roots)."""

    def mutate(data, files):
        add_roots(data)
        data["persons.json"].append(
            {
                "id": "I9",
                "names": [{"lang": "ru", "type": "birth", "given": "Ефим", "surname": "Ольхов"}],
                "sex": "male",
                "visibility": "public",
                "research": "new",
            }
        )
        data["manifest.json"]["counts"]["persons"] += 1
        data["documents.json"][0]["persons"].append("I9")  # D1, about I1 of branch 1

    html = page(built(tmp_path, mutate), "/en/findings/")
    other = html[html.index('id="other"') :]
    assert "/en/person/I9/" in other
    assert "/en/person/I9/" not in html[html.index('id="line-1"') : html.index('id="other"')]


def nearest_and_withheld(data, files):
    """I21 is the father of I20, who married I6 (branch 2): public all the way, so I21
    joins branch 2. I23 is the public father of X1, a family-only partner of I3 (branch
    1): his only tie runs through X1, so the public part withholds him."""
    add_roots(data)

    def person(pid, given, visibility="public"):
        data["persons.json"].append(
            {
                "id": pid,
                "names": [{"lang": "ru", "type": "birth", "given": given, "surname": "Ольхов"}],
                "sex": "male",
                "visibility": visibility,
            }
        )
        data["manifest.json"]["counts"]["persons"] += 1

    def family(fid, partners, children):
        data["families.json"].append(
            {"id": fid, "partners": partners, "children": children, "visibility": "public"}
        )
        data["manifest.json"]["counts"]["families"] += 1

    person("I20", "Ефим")
    person("I21", "Савва")
    person("X1", "Захар", "family")
    person("I23", "Игнат")
    family("G1", ["I20", "I6"], [])
    family("G2", ["I21"], ["I20"])
    family("G3", ["I3", "X1"], [])
    family("G4", ["I23"], ["X1"])


def test_people_outside_the_branches_join_the_nearest(tmp_path):
    site = built(tmp_path, nearest_and_withheld)
    assert "/family/en/person/I21/" in page(site, "/family/en/branch/2/")
    assert "/family/en/person/I23/" in page(site, "/family/en/branch/1/")
    assert "/en/person/I21/" in page(site, "/en/branch/2/")


def test_a_branch_page_details_only_marked_people(tmp_path):
    """ADR-058 opens a person page on its own person; a branch page centres on a person it
    does not open, so it carries details for marked people only, in both parts."""
    site = built(tmp_path, lambda d, f: add_roots(d))
    for url in ("/family/branch/1/", "/branch/1/"):
        html = page(site, url)
        for pid in re.findall(r'<section class="detail" id="p-([^"]+)"', html):
            marks = re.search(rf'data-id="{pid}" data-marks="([^"]*)"', html)
            assert marks and marks.group(1).strip(), (url, pid)
