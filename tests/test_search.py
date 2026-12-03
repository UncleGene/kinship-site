"""Surname index and client-side search (R-16, ADR-014)."""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kinship.views import search_fold
from pages import ROOT, Page, built, page
from synthetic import add_roots


def surnames(html: str) -> list[str]:
    return [
        line[line.index(">") + 1 : line.index("</h2>")]
        for line in html.splitlines()
        if "<h2" in line
    ]


def test_surname_index_follows_russian_order_and_lists_every_surname_borne(tmp_path):
    html = page(built(tmp_path), "/surnames/")
    # Anna's married name, Верескова, is listed under its base form (ADR-033)
    assert surnames(html) == ["Вересков", "Лозина", "Сомова"]
    married = html.index(">Вересков</h2>")
    birth = html.index(">Сомова</h2>")
    assert html.index('href="/person/I2/"', married) < html.index("</section>", married)
    assert html.index('href="/person/I2/"', birth) < html.index("</section>", birth)


def test_family_surname_index_includes_living_relatives(tmp_path):
    html = page(built(tmp_path), "/family/en/surnames/")
    assert "Lozin" in surnames(html) and "/family/en/person/I5/" in Page(html).hrefs()


def index(site: Path, url: str) -> list[dict[str, str]]:
    return json.loads((site / url.lstrip("/")).read_text(encoding="utf-8"))


def test_search_index_has_every_name_variant_and_lives_in_its_part(tmp_path):
    site = built(tmp_path)
    public = index(site, "/search/index.json")
    pyotr = next(e for e in public if e["u"] == "/person/I1/")
    assert "петр вересков" in pyotr["k"] and "pyotr vereskov" in pyotr["k"]
    assert not [e for e in public if "мария" in e["k"]]  # family-only I4
    family = index(site, "/family/en/search/index.json")
    assert any(e["u"] == "/family/en/person/I4/" for e in family)
    assert (site / "family" / "search" / "search.js").is_file()


def node_search(site: Path, script: str, index_url: str, query: str) -> list[str]:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("node is required in CI to test the search script")
        pytest.skip("node is needed to run the search script")
    code = (
        "const s = require(process.argv[1]); const e = require(process.argv[2]);"
        "console.log(JSON.stringify(s.search(e, process.argv[3]).map((x) => x.u)));"
    )
    args = [str(site / script.lstrip("/")), str(site / index_url.lstrip("/")), query]
    result = subprocess.run([node, "-e", code, *args], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize("query", ["Vereskov Pyotr", "ВЕРЕСКОВ петр", "Пётр", "olkhovka"])
def test_search_finds_a_person_in_either_alphabet(tmp_path, query):
    site = built(tmp_path)
    assert "/person/I1/" in node_search(site, "/search/search.js", "/search/index.json", query)


def test_search_finds_documents_by_archive_reference(tmp_path):
    site = built(tmp_path)
    hits = node_search(site, "/search/search.js", "/en/search/index.json", "op. 1")
    assert "/en/document/D1/" in hits


def test_search_page_points_at_its_own_index(tmp_path):
    html = page(built(tmp_path), "/family/en/search/")
    assert 'data-index="/family/en/search/index.json"' in html
    assert 'src="/family/search/search.js"' in html


PARITY = [
    "Weiß",
    "ΣΊΣΥΦΟΣ",
    "Ёлкин  Пётр",
    "İstanbul",
    "Anna\u00a0Maria",
    "ǅemal",
    "ﬁle",
    "a\x85b\x1cc\ufeffd\u2028e\u3000f",
]


def test_search_script_folds_queries_exactly_like_the_index():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("node is required in CI to test the search script")
        pytest.skip("node is needed to run the search script")
    script = Path(__file__).parents[1] / "src" / "kinship" / "static" / "search.js"
    code = (
        "const s = require(process.argv[1]);"
        "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(s.fold)));"
    )
    args = [str(script), json.dumps(PARITY)]
    result = subprocess.run([node, "-e", code, *args], capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == [search_fold(t) for t in PARITY]


def test_people_without_a_surname_are_listed_last(tmp_path):
    def mutate(data, files):
        data["persons.json"][0]["names"] = [{"lang": "ru", "type": "birth", "given": "Пётр"}]

    html = page(built(tmp_path, mutate), "/surnames/")
    assert surnames(html)[-1] == "Без фамилии"


def test_a_person_entry_carries_life_years_branches_and_other_names(tmp_path):
    """A result tells namesakes apart (external audit, 2026-11-17; ADR-062)."""
    site = built(tmp_path, add_roots)
    public = index(site, "/en/search/index.json")
    anna = next(e for e in public if e["u"] == "/en/person/I2/")
    assert (anna["c"], anna["y"], anna["b"]) == ("p", "?–1930", ["Vereskov"])
    assert anna["n"] == ["Анна Сомова", "Анна Верескова"]  # the title is not repeated
    assert {e["c"] for e in public if "/document/" in e["u"]} == {"d"}
    assert {e["c"] for e in public if "/photo/" in e["u"]} == {"f"}


def test_public_entries_name_only_the_branches_the_public_home_shows(tmp_path):
    site = built(tmp_path, add_roots)
    home = page(site, "/en/")
    for entry in index(site, "/en/search/index.json"):
        for branch in entry.get("b", []):
            assert f">{branch}</a></h3>" in home
        assert not [n for n in entry.get("n", []) if "Мария" in n]  # family-only I4


def node_for(script: str, jsdom: bool = False) -> str:
    """Node, failing in CI and skipping elsewhere when it (or jsdom) is missing."""
    node = shutil.which("node")
    if node is None or (jsdom and not (ROOT / "node_modules" / "jsdom").is_dir()):
        if os.environ.get("CI"):
            pytest.fail("node and `npm ci` are required in CI to test the search script")
        pytest.skip(f"node{' and `npm ci`' if jsdom else ''} needed to test {script}")
    return node


def node_script(code: str, *args: str) -> str:
    script = ROOT / "src" / "kinship" / "static" / "search.js"
    run = subprocess.run(
        [node_for("search.js"), "-e", code, str(script), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout


def test_the_matched_name_is_shown_only_when_the_title_does_not_match():
    entry = {"t": "Anna Vereskova", "n": ["Анна Сомова", "Анна Верескова"]}
    code = (
        "const s = require(process.argv[1]); const e = JSON.parse(process.argv[2]);"
        "console.log(JSON.stringify(['сомова', 'Vereskova', 'анна', 'olkhovka']"
        ".map((q) => s.matchedName(e, q))));"
    )
    assert json.loads(node_script(code, json.dumps(entry))) == [
        "Анна Сомова",
        None,
        "Анна Сомова",
        None,
    ]


def test_results_are_grouped_by_kind_and_cut_per_group():
    hits = [{"c": "d", "u": "d1"}] + [{"c": "p", "u": f"p{i}"} for i in range(4)]
    code = (
        "const s = require(process.argv[1]);"
        "console.log(JSON.stringify(s.groups(JSON.parse(process.argv[2]), 3)));"
    )
    groups = json.loads(node_script(code, json.dumps(hits)))
    assert [(g["index"], g["total"], len(g["shown"])) for g in groups] == [(0, 4, 3), (1, 1, 1)]


def typed(site: Path, url: str, *steps: str) -> dict:
    script = str(ROOT / "tests" / "search_typing.cjs")
    args = [node_for("search_typing.cjs", jsdom=True), script, str(site), url, json.dumps(steps)]
    run = subprocess.run(args, capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(run.stdout)


def test_typing_on_the_search_page_shows_grouped_results_and_a_spoken_count(tmp_path):
    result = typed(built(tmp_path, add_roots), "/en/search/", "type:Сомова")
    assert result["headings"] == ["People (1)"]
    assert result["links"] == ["/en/person/I2/"]
    assert result["items"] == ["Anna Vereskova ?–1930 (Анна Сомова) Vereskov"]
    assert result["status"] == "Found: 1" and result["all"] == [] and not result["dropdown"]


def test_documents_and_photos_show_under_their_own_headings(tmp_path):
    result = typed(built(tmp_path), "/en/search/", "type:Vereskov Pyotr")
    assert result["headings"] == ["People (1)", "Documents (1)"]
    assert result["links"] == ["/en/person/I1/", "/en/document/D1/"]


def test_typing_in_the_home_box_opens_a_dropdown_cut_to_five_per_kind(tmp_path):
    def many(data, files):
        add_roots(data)
        for i in range(6):
            person = copy.deepcopy(data["persons.json"][0])
            person["id"] = f"I9{i}"
            data["persons.json"].append(person)
        data["manifest.json"]["counts"]["persons"] = len(data["persons.json"])

    # copies of Pyotr in no family are withheld from the public part (ADR-050): the family home
    site = built(tmp_path, many)
    entries = index(site, "/family/en/search/index.json")
    total = len([e for e in entries if "pyotr" in e["k"]])  # 7 people and his documents
    result = typed(site, "/family/en/", "type:Pyotr")
    assert result["dropdown"] and result["open"] and result["headings"][0] == "People (7)"
    assert len([u for u in result["links"] if "/person/" in u]) == 5
    assert total > 7 and result["status"] == f"Found: {total}"
    assert result["all"] == [["/family/en/search/?q=Pyotr", f"All results ({total})"]]


def test_one_letter_shows_nothing_and_clears_an_earlier_query(tmp_path):
    site = built(tmp_path)
    assert typed(site, "/en/", "type:P")["links"] == []
    result = typed(site, "/en/", "type:Py", "type:P")
    assert result["links"] == [] and result["status"] == ""


def test_the_dropdown_closes_on_escape_and_on_a_click_elsewhere(tmp_path):
    site = built(tmp_path)
    escaped = typed(site, "/en/", "type:Pyotr", "escape")
    assert not escaped["open"] and escaped["focus"] == "input"
    assert not typed(site, "/en/", "type:Pyotr", "click-outside")["open"]


def test_losing_focus_without_a_target_keeps_the_dropdown_for_the_click(tmp_path):
    """Safari moves focus to nothing when a link is clicked; closing then would swallow
    the click on a result."""
    assert typed(built(tmp_path), "/en/", "type:Pyotr", "blur")["open"]


def test_arrow_keys_move_through_the_dropdown(tmp_path):
    site = built(tmp_path)
    assert typed(site, "/en/", "type:Pyotr", "down")["focus"] == "/en/person/I1/"
    assert typed(site, "/en/", "type:Pyotr", "down", "down")["focus"] == "/en/document/D1/"
    assert typed(site, "/en/", "type:Pyotr", "down", "up")["focus"] == "input"
