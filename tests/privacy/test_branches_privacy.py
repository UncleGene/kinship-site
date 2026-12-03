"""ADR-046: research roots' branches on public pages. The same groups as the family area,
public persons only; a branch is named from public parents only and never names its root;
a branch with no public parent is not public; no family-only narrative is anchored there.
ADR-049: a branch page's tree labels no card and marks no root on public pages, and is
centred on the root's birth family only when that record is public."""

from __future__ import annotations

import re

from kinship.public import make_public
from kinship.validate import load_bundle
from pages import built, public_files
from synthetic import add_roots, build_site, write_bundle


def site_for(tmp_path, mutate=add_roots):
    return make_public(load_bundle(write_bundle(tmp_path, mutate)))


def person(data, pid):
    return next(p for p in data["persons.json"] if p["id"] == pid)


def test_public_branches_hold_public_persons_and_never_their_root(tmp_path):
    site = make_public(load_bundle(write_bundle(tmp_path, add_roots)))
    assert [(b.parents, b.root) for b in site.branches] == [(("I3",), None), (("I6",), None)]
    for b in site.branches:
        assert b.members <= site.persons.keys()
    assert site.branches[0].members == {"I1", "I2", "I3"}


def test_a_branch_is_named_from_public_parents_only(tmp_path):
    def mutate(data, files):
        add_roots(data)
        data["manifest.json"]["roots"] = ["I3", "I5"]
        data["narratives.json"][0]["roots"] = ["I3"]
        person(data, "I2")["visibility"] = "family"  # I3's mother

    site = site_for(tmp_path, mutate)
    assert site.branches[0].parents == ("I1",)


def test_a_branch_with_no_public_parent_is_not_public(tmp_path):
    def mutate(data, files):
        add_roots(data)
        person(data, "I6")["visibility"] = "family"  # I5's only parent

    site = site_for(tmp_path, mutate)
    assert [b.parents for b in site.branches] == [("I3",)]


def test_no_family_only_narrative_is_anchored_on_public_pages(tmp_path):
    def mutate(data, files):
        add_roots(data)
        data["narratives.json"][4]["roots"] = ["I4"]  # N5, a family-only question

    site = site_for(tmp_path, mutate)
    assert site.branches[0].narratives == {"N1"}


def test_public_branch_pages_name_no_root(tmp_path):
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, add_roots), out)
    site = out / "site"
    public = [
        p for p in site.rglob("*") if p.is_file() and "family" not in p.relative_to(site).parts
    ]
    branch = [p for p in public if "branch" in p.relative_to(site).parts]
    assert len(branch) == 4  # two branches, two languages
    for marker in ("Исследование ведётся от", "Research root", "/person/I4/", "/person/I5/"):
        assert not [p for p in public if marker.encode() in p.read_bytes()], marker
    family = (site / "family" / "en" / "branch" / "1" / "index.html").read_text(encoding="utf-8")
    assert re.search(r'class="node[^"]* self"', family)  # the family area frames the root


def public_tree(site, url):
    html = (site / url.strip("/") / "index.html").read_text(encoding="utf-8")
    if '<div class="hourglass"' not in html:
        return None
    return html[html.index('<div class="hourglass"') : html.index('<aside class="panel"')]


def test_a_public_branch_tree_labels_no_card_and_marks_no_root(tmp_path):
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, add_roots), out)
    site = out / "site"
    for url in ("/branch/1/", "/en/branch/1/", "/branch/2/", "/en/branch/2/"):
        tree = public_tree(site, url)
        assert tree and 'class="node' in tree, url
        assert '<span class="label">' not in tree, url
        assert " self" not in tree and "Research root" not in tree, url
    family = public_tree(site, "/family/en/branch/1/")
    assert re.search(r'class="node[^"]* self"', family)  # framed in the family area only


def test_no_public_branch_tree_from_a_family_only_birth_family(tmp_path):
    def mutate(data, files):
        add_roots(data)
        next(f for f in data["families.json"] if f["id"] == "F2")["visibility"] = "family"

    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, mutate), out)
    site = out / "site"
    assert public_tree(site, "/en/branch/1/") is None
    assert public_tree(site, "/family/en/branch/1/")


def unlinked(data, pid, visibility, given):
    data["persons.json"].append(
        {
            "id": pid,
            "names": [{"lang": "ru", "type": "birth", "given": given, "surname": "Ольхов"}],
            "sex": "male",
            "visibility": visibility,
        }
    )
    data["manifest.json"]["counts"]["persons"] += 1


def test_the_public_other_relatives_page_lists_public_people_only(tmp_path):
    def mutate(data, files):
        add_roots(data)
        unlinked(data, "I9", "public", "Ефим")
        unlinked(data, "I10", "family", "Захар")  # family-only, in no branch

    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, mutate), out)
    site = out / "site"
    others = (site / "branch" / "other" / "index.html").read_text(encoding="utf-8")
    assert "/person/I9/" in others and "Ефим" in others
    assert "I10" not in others and "Захар" not in others
    assert "Другие родственники вне ветвей: 1</h2>" in others
    assert ">Другие родственники вне ветвей: 1</a>" in (site / "index.html").read_text("utf-8")
    assert (site / "family" / "person" / "I10" / "index.html").exists()


def test_public_panels_open_on_public_people_only(tmp_path):
    """The panel's opening list (the page's own person, or a branch's parents) never holds
    a placeholder or a root on public pages."""
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, add_roots), out)
    site = out / "site"
    public = {p.parent.name for p in (site / "person").glob("*/index.html")}
    opened = set()
    for f in site.rglob("*.html"):
        if "family" in f.relative_to(site).parts:
            continue
        for value in re.findall(r'data-open="([^"]*)"', f.read_text(encoding="utf-8")):
            opened |= set(value.split())
    assert opened and opened <= public
    assert not opened & {"I4", "I5"}  # the roots


def test_a_public_person_tied_only_through_hidden_people_is_withheld(tmp_path):
    """ADR-050: I23 is public but tied to the branches only through the family-only X1, so
    no public page names or links him; the family area keeps him."""
    from test_branches import nearest_and_withheld

    site = built(tmp_path, nearest_and_withheld)
    assert not (site / "person" / "I23").exists()
    for f in public_files(site):
        text = f.read_text(encoding="utf-8", errors="replace")
        assert "Игнат" not in text and "/person/I23/" not in text, f
    assert (site / "family" / "person" / "I23" / "index.html").exists()
    assert (site / "person" / "I21" / "index.html").exists()  # tied through public people


def test_a_public_branch_never_rests_on_a_hidden_tie(tmp_path):
    """I23 is one link from branch 1 through the family-only X1 and one link from branch 2
    through his public father I31: over all records the tie goes to branch 1, but publicly
    only branch 2 is reachable, so the public part lists him there, never under branch 1."""
    from test_branches import nearest_and_withheld

    def mutate(data, files):
        nearest_and_withheld(data, files)
        data["persons.json"].append(
            {
                "id": "I31",
                "names": [{"lang": "ru", "type": "birth", "given": "Фрол", "surname": "Ольхов"}],
                "sex": "male",
                "visibility": "public",
            }
        )
        data["families.json"] += [  # I31 marries I6 (branch 2) and is I23's father
            {"id": "G5", "partners": ["I31", "I6"], "children": [], "visibility": "public"},
            {"id": "G6", "partners": ["I31"], "children": ["I23"], "visibility": "public"},
        ]
        data["manifest.json"]["counts"]["persons"] += 1
        data["manifest.json"]["counts"]["families"] += 2

    site = built(tmp_path, mutate)
    assert (site / "person" / "I23" / "index.html").exists()  # tied publicly: shown
    branch1 = (site / "en" / "branch" / "1" / "index.html").read_text(encoding="utf-8")
    branch2 = (site / "en" / "branch" / "2" / "index.html").read_text(encoding="utf-8")
    assert "/en/person/I23/" not in branch1 and "/en/person/I23/" in branch2
    family1 = (site / "family" / "en" / "branch" / "1" / "index.html").read_text("utf-8")
    assert "/family/en/person/I23/" in family1  # nearest over all records


def test_a_record_with_no_one_else_is_no_tie(tmp_path):
    """A person alone in their only family record has no family link: not withheld."""

    def mutate(data, files):
        add_roots(data)
        data["persons.json"].append(
            {
                "id": "I40",
                "names": [{"lang": "ru", "type": "birth", "given": "Тит", "surname": "Ольхов"}],
                "sex": "male",
                "visibility": "public",
            }
        )
        data["families.json"].append(
            {"id": "G8", "partners": ["I40"], "children": [], "visibility": "public"}
        )
        data["manifest.json"]["counts"]["persons"] += 1
        data["manifest.json"]["counts"]["families"] += 1

    site = built(tmp_path, mutate)
    assert "/en/person/I40/" in (site / "en" / "branch" / "other" / "index.html").read_text("utf-8")


def test_without_roots_nothing_is_withheld(tmp_path):
    from kinship.public import withhold

    bundle = load_bundle(write_bundle(tmp_path))
    assert withhold(bundle) is bundle


def test_the_scanner_treats_a_withheld_person_as_non_public(tmp_path):
    """A second layer: even if a withheld person reached a public file, the build's leak
    scanner would stop it (ADR-050)."""
    import pytest
    from test_branches import nearest_and_withheld

    from kinship.leaks import LeakError, scan

    bundle = load_bundle(write_bundle(tmp_path, nearest_and_withheld))
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<p>Игнат Ольхов</p>", encoding="utf-8")
    with pytest.raises(LeakError):
        scan(site, bundle, frozenset())
