"""The bundle producer guide's example (docs/bundles.md) validates, builds and gates (M5)."""

from __future__ import annotations

import shutil
from pathlib import Path

from kinship.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "bundle"


def test_the_minimal_bundle_example_validates_builds_and_gates(tmp_path, monkeypatch, capsys):
    work = tmp_path / "producer"
    shutil.copytree(EXAMPLE, work)
    monkeypatch.chdir(work)
    paths = ["--bundle", "bundle", "--site", "site.json"]
    assert main(["validate", *paths]) == 0
    assert main(["build", *paths, "--out", "dist"]) == 0
    assert main(["gate", "dist", *paths]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("PASS")
    site = work / "dist" / "site"
    assert (site / "person" / "P1" / "index.html").is_file()  # public
    assert not (site / "person" / "P2").exists()  # family: never public
    assert (site / "family" / "person" / "P2" / "index.html").is_file()
