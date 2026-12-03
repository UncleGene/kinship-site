"""Home page as an entry point (ADR-021)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from pages import built, page
from synthetic import add_roots

ROOT = Path(__file__).resolve().parents[1]


def with_intro(data, files):
    data["site.json"]["intro"] = {
        "ru": "История семьи из Ольховки.",
        "en": "A family from Olkhovka.",
    }


def test_intro_shows_when_configured_and_not_otherwise(tmp_path):
    html = page(built(tmp_path / "a", with_intro), "/en/")
    assert '<p class="lede">A family from Olkhovka.</p>' in html
    assert 'class="lede"' not in page(built(tmp_path / "b"), "/en/")


def test_home_offers_search_and_surnames_with_counts(tmp_path):
    site = built(tmp_path)
    html = page(site, "/")
    assert '<form class="search-box" action="/search/" method="get" role="search"' in html
    assert 'data-index="/search/index.json"' in html and 'src="/search/search.js"' in html
    assert '<label for="home-q">' in html and 'name="q"' in html
    assert '<a href="/surnames/#s1">Вересков <span class="years">3</span></a>' in html
    family = page(site, "/family/")
    assert 'action="/family/search/"' in family
    assert 'data-index="/family/search/index.json"' in family
    assert 'src="/family/search/search.js"' in family


def test_home_lists_life_years_beside_each_name(tmp_path):
    html = page(built(tmp_path), "/en/")
    assert '/en/person/I1/">Pyotr Vereskov</a> <span class="years">1850–1921</span>' in html


def test_the_surname_index_lists_life_years_beside_each_name(tmp_path):
    """Namesakes are told apart by their years, as on the home page (external audit,
    2026-11-17), in the surname index and a branch's list of people."""
    site = built(tmp_path, add_roots)
    pyotr = '/person/I1/">Pyotr Vereskov</a> <span class="years">1850–1921</span>'
    assert pyotr in page(site, "/en/surnames/")
    branch = page(site, "/family/en/branch/1/")
    assert pyotr in branch[branch.index('id="people"') :]  # a branch lists its people alike


def query(site, url: str, q: str) -> dict:
    node = shutil.which("node")
    if node is None or not (ROOT / "node_modules" / "jsdom").is_dir():
        if os.environ.get("CI"):
            pytest.fail("node and `npm ci` are required in CI")
        pytest.skip("needs node and `npm ci`")
    script = str(ROOT / "tests" / "search_query.cjs")
    run = subprocess.run(
        [node, script, str(site), url, q], capture_output=True, text=True, check=True, cwd=ROOT
    )
    return json.loads(run.stdout)


def test_search_page_runs_the_query_from_the_home_page(tmp_path):
    result = query(built(tmp_path), "/en/search/", "Vereskov Pyotr")
    result.pop("langs")
    assert result == {
        "value": "Vereskov Pyotr",
        "links": ["/en/person/I1/", "/en/document/D1/"],
        "injected": 0,
    }  # D1 titled by him (ADR-052)


def test_the_language_link_on_a_search_page_keeps_the_query(tmp_path):
    """Switching language on a search page repeats the search there (external audit,
    2026-11-17): the counterpart link carries the query once it has run."""
    result = query(built(tmp_path), "/en/search/", "Vereskov Pyotr")
    assert result["langs"] == ["/search/?q=Vereskov%20Pyotr"]


def test_a_hostile_query_stays_text(tmp_path):
    hostile = '<img src=x onerror="document.title=1">'
    result = query(built(tmp_path), "/search/", hostile)
    assert result["value"] == hostile and result["injected"] == 0 and result["links"] == []
