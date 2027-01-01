import json
import subprocess
import sys
from pathlib import Path

from kinship.build import build

ROOT = Path(__file__).resolve().parents[2]


def test_pages_artifact_keeps_only_public_sample_urls(tmp_path):
    subprocess.run(
        [sys.executable, str(ROOT / "examples" / "demo" / "make_bundle.py"), str(tmp_path)],
        check=True,
    )
    dist = tmp_path / "dist"
    build(tmp_path / "bundle", dist, tmp_path / "site.json")
    site = dist / "site"
    artifact = tmp_path / "pages"

    subprocess.run(
        [
            sys.executable,
            str(ROOT / ".github" / "scripts" / "stage_pages_demo.py"),
            str(site),
            str(artifact),
            "/kinship-site",
        ],
        check=True,
    )

    assert "Velesa Miraveld" in (site / "family" / "person" / "I11" / "index.html").read_text()
    assert (site / "family" / "person" / "I11" / "report" / "index.html").is_file()
    assert {p.relative_to(artifact) for p in artifact.rglob("*") if p.is_file()} == {
        p.relative_to(site)
        for p in site.rglob("*")
        if p.is_file() and p.relative_to(site).parts[0] != "family"
    }

    lev = (artifact / "person" / "I9" / "index.html").read_text()
    assert 'class="node private"' in lev
    assert "private person" in lev
    assert "Velesa Miraveld" not in lev
    assert "private recollection" not in lev
    assert not (artifact / "person" / "I11").exists()
    assert not (artifact / "document" / "D4").exists()

    assert (artifact / "ru" / "branch" / "2" / "index.html").is_file()
    assert (artifact / "award" / "A1" / "index.html").is_file()
    assert list((artifact / "photo").glob("*/index.html"))
    birth = (artifact / "document" / "D1" / "index.html").read_text()
    assert "Full page" in birth
    letter = (artifact / "document" / "D3" / "index.html").read_text()
    assert ".pdf" in letter
    home = (artifact / "index.html").read_text()
    assert 'href="/kinship-site/"' in home
    assert 'href="/kinship-site/favicon.svg"' in home
    search = (artifact / "search" / "index.html").read_text()
    assert 'data-index="/kinship-site/search/index.json"' in search
    entries = json.loads((artifact / "search" / "index.json").read_text())
    assert any(entry["u"] == "/kinship-site/person/I9/" for entry in entries)
    assert all(entry["u"].startswith("/kinship-site/") for entry in entries)
    assert not any("Miraveld" in entry["t"] for entry in entries)
    russian = json.loads((artifact / "ru" / "search" / "index.json").read_text())
    assert russian and all(entry["u"].startswith("/kinship-site/ru/") for entry in russian)
    for tree in ("tree", "ru/tree"):
        people = json.loads((artifact / tree / "data.json").read_text())["people"]
        urls = [p[key] for p in people for key in ("u", "i") if key in p]
        assert any("/media/" in url for url in urls)
        assert all(url.startswith("/kinship-site/") for url in urls)
        assert not any("Miraveld" in p["n"] for p in people)
