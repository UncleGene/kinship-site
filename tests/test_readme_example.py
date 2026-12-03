"""The README's walkthrough runs as written on examples/minimal, outside the checkout (M5)."""

from __future__ import annotations

import json
import re
import shlex
import shutil
from pathlib import Path

from kinship.cli import main

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
EXAMPLE = ROOT / "examples" / "minimal"


def _block(language: str, marker: str) -> str:
    blocks = re.findall(rf"```{language}\n(.*?)```", README, re.S)
    (found,) = [b for b in blocks if marker in b]
    return found


def test_the_readme_config_is_the_example_config():
    shown = json.loads(_block("json", '"config_version"'))
    assert shown == json.loads((EXAMPLE / "config.json").read_text(encoding="utf-8"))


def test_the_readme_commands_build_the_example(tmp_path, monkeypatch, capsys):
    work = tmp_path / "my-tree"  # outside the checkout, as the README asks
    shutil.copytree(EXAMPLE, work)
    monkeypatch.chdir(work)
    lines = _block("sh", "kinship import gedcom").splitlines()
    commands = [shlex.split(line) for line in lines if line.strip()]
    assert all(c[0] == "kinship" for c in commands)
    for command in commands:
        if command[1] != "serve":  # the preview blocks; it is tested on its own
            assert main(command[1:]) == 0, command
    assert capsys.readouterr().out.splitlines()[-1].startswith("PASS")
    site = work / "dist" / "site"
    assert (site / "person" / "I1" / "index.html").is_file()  # passed as deceased: public
    assert not (site / "person" / "I3").exists()  # no status: living, family area only
    assert (site / "family" / "person" / "I3" / "index.html").is_file()
