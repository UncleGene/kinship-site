"""The interactive family tree: its data, layouts and behaviour (R-15, R-19, ADR-073)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from pages import ROOT, Page, built, page


def node(script: str, *args: str) -> dict:
    """Run a Node test script; skip locally without the packages, fail in CI."""
    found = shutil.which("node")
    if found is None or not (ROOT / "node_modules" / "jsdom").is_dir():
        if os.environ.get("CI"):
            pytest.fail("node and `npm ci` are required in CI for the tree tests")
        pytest.skip("run `npm ci` (Node) to enable the tree tests")
    command = [found, str(ROOT / "tests" / script), *args]
    result = subprocess.run(command, capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(result.stdout)


def data(site: Path, url: str) -> dict:
    return json.loads((site / url.strip("/") / "data.json").read_text(encoding="utf-8"))


def names(tree: dict, places: list[int]) -> list[str]:
    return [tree["people"][i].get("id", "hidden") for i in places]


def test_every_part_and_language_links_to_its_own_tree(tmp_path):
    site = built(tmp_path)
    for prefix in ("", "/en", "/family", "/family/en"):
        assert f"{prefix}/tree/" in Page(page(site, f"{prefix}/")).hrefs()
        assert f"{prefix}/tree/#I3" in Page(page(site, f"{prefix}/person/I3/")).hrefs()


def test_the_data_holds_the_family_with_fathers_first_and_children_by_birth(tmp_path):
    def mutate(files, _):
        family = next(f for f in files["families.json"] if "I3" in f["children"])
        family["partners"].reverse()
        elder = {
            "id": "I30",
            "names": [{"lang": "ru", "type": "birth", "given": "Глеб", "surname": "Вересков"}],
            "sex": "male",
            "events": [
                {"type": "birth", "date": {"text": "1801", "quality": "exact", "from": "1801"}},
                {"type": "death", "date": {"text": "1870", "quality": "exact", "from": "1870"}},
            ],
            "visibility": "public",
        }
        files["persons.json"].append(elder)
        family["children"].append("I30")
        files["manifest.json"]["counts"]["persons"] += 1

    tree = data(built(tmp_path, mutate), "/family/tree/")
    family = next(f for f in tree["families"] if "I30" in names(tree, f["c"]))
    assert names(tree, family["p"]) == ["I1", "I2"]
    assert names(tree, family["c"])[0] == "I30"


def test_layouts_keep_cards_apart_and_show_the_nearest_relatives():
    result = node("tree_layout.cjs")
    assert result["people"] > 150 and result["most"] > 60  # a family worth testing on
    assert (result["overlaps"], result["missing"]) == (0, 0)
    assert result["fans"] == result["people"]


def test_reader_moves_through_the_tree(tmp_path):
    site = built(tmp_path)
    steps = ["open", "view:pedigree", "view:fan", "view:family", "back", "back", "find:Anna"]
    got = node("tree_page.cjs", str(site), "/family/en/tree/#I3", json.dumps(steps))
    first, pedigree, fan, family, back, again, found = got["states"]
    assert first["shown"] and not first["failed"]
    assert first["pressed"] == ["Family"] and "/family/en/person/I3/" in first["links"]
    assert {"/family/en/person/I1/", "/family/en/person/I4/"} <= set(first["links"])
    assert first["tabstops"] == 1  # the arrow keys move between cards
    assert pedigree["hash"] == "#I3/pedigree" and pedigree["cards"]
    assert fan["hash"] == "#I3/fan" and fan["places"] == 3 and not fan["cards"]
    assert family["hash"] == "#I3"
    assert back["pressed"] == ["Fan chart"] and again["pressed"] == ["Pedigree"]
    assert "Anna" in found["chosen"][0]
    assert got["violations"] == []


def test_branches_fold_and_the_tree_is_redrawn_around_a_chosen_person(tmp_path):
    site = built(tmp_path)
    tree = data(site, "/family/en/tree/")
    place = next(i for i, p in enumerate(tree["people"]) if p["id"] == "I3")
    steps = ["open", f"handle:parents:{place}", f"handle:parents:{place}", "key:ArrowUp", "root"]
    states = node("tree_page.cjs", str(site), "/family/en/tree/#I3", json.dumps(steps))["states"]
    whole, folded, unfolded, above, redrawn = states
    assert len(folded["cards"]) < len(whole["cards"]) == len(unfolded["cards"])
    assert [f"parents:{place}", "false"] in folded["handles"]
    assert above["chosen"] != whole["chosen"]
    assert redrawn["hash"] in ("#I1", "#I2") and redrawn["chosen"] == above["chosen"]


def test_an_unknown_address_opens_the_starting_person(tmp_path):
    got = node("tree_page.cjs", str(built(tmp_path)), "/en/tree/#nobody%ZZ/fan", '["open"]')
    assert got["states"][0]["shown"] and got["states"][0]["chosen"]


def run(site: Path, url: str, *steps: str) -> list[dict]:
    return node("tree_page.cjs", str(site), url, json.dumps(steps))["states"]


def test_research_marks_are_words_on_cards_and_in_the_fan(tmp_path):
    """Colour or a dashed edge alone would not tell everyone (WCAG 1.4.1)."""
    site = built(tmp_path)
    people = {p["id"]: p for p in data(site, "/family/en/tree/")["people"] if "id" in p}
    marks = people["I1"]["m"]  # I3's father
    cards, fan = run(site, "/family/en/tree/#I3", "open", "view:fan")
    words = {"new": "new", "questioned": "in question"}
    father = next(t for t in fan["titles"] if t.startswith(people["I1"]["n"]))
    assert marks and all(words[m] in cards["tags"] and words[m] in father for m in marks)


def test_keyboard_keeps_its_place(tmp_path):
    site = built(tmp_path)
    url = "/family/en/tree/#I3"
    focused, redrawn, moved = run(site, url, "focus", "enter", "key:ArrowUp")
    assert "tree-card" in focused["focus"] and redrawn["focus"] == "tree-stage"
    assert moved["chosen"] != redrawn["chosen"]
    _, _, clicked = run(site, url, "open", "drag", "card:Anna")  # no pointer: detail is 0
    assert "Anna" in clicked["chosen"][0]


def test_other_links_on_the_page_leave_the_tree_alone(tmp_path):
    before, after = run(built(tmp_path), "/family/en/tree/#I3/pedigree", "open", "skip")
    assert after["hash"] == "#main"
    assert (after["cards"], after["pressed"]) == (before["cards"], before["pressed"])


def test_folding_the_chosen_person_away_chooses_the_centre(tmp_path):
    site = built(tmp_path)
    place = next(
        i for i, p in enumerate(data(site, "/family/en/tree/")["people"]) if p["id"] == "I3"
    )
    steps = ("open", "card:Anna", f"handle:parents:{place}")
    opened, chosen, folded = run(site, "/family/en/tree/#I3", *steps)
    assert chosen["chosen"] != opened["chosen"] == folded["chosen"]
    assert folded["tabstops"] == 1


def test_search_says_what_it_found(tmp_path):
    some, none = run(built(tmp_path), "/family/en/tree/", "type:Anna", "type:qqq")
    assert some["found"].startswith("Found: ") and none["found"] == "Nobody found"
