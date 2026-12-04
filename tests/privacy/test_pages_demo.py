import json
import shutil
import subprocess
import sys
from pathlib import Path

from kinship.build import build
from kinship.importer import import_gedcom

ROOT = Path(__file__).resolve().parents[2]


def test_pages_artifact_keeps_only_public_sample_urls(tmp_path, monkeypatch):
    example = tmp_path / "example"
    shutil.copytree(ROOT / "examples" / "minimal", example)
    monkeypatch.chdir(example)
    import_gedcom("config.json", "bundle", "site.json")
    build("bundle", "dist", "site.json")

    subprocess.run(
        [
            sys.executable,
            str(ROOT / ".github" / "scripts" / "stage_pages_demo.py"),
            "dist/site",
            "pages",
            "/kinship-site",
        ],
        check=True,
    )

    artifact = example / "pages"
    assert (example / "dist" / "site" / "family" / "person" / "I3" / "index.html").is_file()
    assert {p.relative_to(artifact) for p in artifact.rglob("*") if p.is_file()} == {
        p.relative_to(example / "dist" / "site")
        for p in (example / "dist" / "site").rglob("*")
        if p.is_file() and "family" not in p.relative_to(example / "dist" / "site").parts
    }
    home = (artifact / "index.html").read_text()
    assert 'href="/kinship-site/"' in home
    assert 'href="/kinship-site/favicon.svg"' in home
    search = (artifact / "search" / "index.html").read_text()
    assert 'data-index="/kinship-site/search/index.json"' in search
    entries = json.loads((artifact / "search" / "index.json").read_text())
    assert {entry["u"] for entry in entries} == {
        "/kinship-site/person/I1/",
        "/kinship-site/person/I2/",
    }
